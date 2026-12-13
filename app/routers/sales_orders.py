"""API Sales Order: inti integrasi CRM dengan SCM dan Keuangan.

Endpoint (diawali /v1 kecuali disebut lain):
  Dipakai frontend CRM:
    GET    /sales-orders                     daftar pesanan + item (+ filter)
    POST   /sales-orders                     buat pesanan dari quotation APPROVED
    GET    /sales-orders/{id}                detail + riwayat status
    POST   /sales-orders/{id}/confirm        DRAFT -> CONFIRMED (cek kredit ke Keuangan,
                                             lalu kirim pesanan ke SCM)
    POST   /sales-orders/{id}/retry-sync     coba ulang pengiriman yang gagal
    POST   /sales-orders/{id}/sync-scm       baca status terbaru dari SCM (GET /production-requests/{id})
    POST   /sales-orders/{id}/advance        catat DP pelanggan -> Keuangan (POST /customer-advances)

  Dipakai SCM & Keuangan (wajib X-API-Key atau Authorization: Bearer):
    PATCH  /sales-orders/{ref}/status        ubah status sesuai wewenang
    PATCH  /crm/orders/{ref}/status          nama endpoint yang ditulis SCM (sama persis)
    POST   /api/v1/external/invoices/{invoice_no}/payment-callback   status bayar invoice dari Keuangan
    Alamat tanpa /v1 yang ditulis kelompok lain juga dilayani (lihat compat_router):
    PATCH  /sales-orders/{ref}/status
    GET    /sales-orders/{id}                wajib kunci modul (401 tanpa kunci)

  {ref} boleh berupa nomor pesanan (SO-202611-0001, yang dikirim CRM ke SCM
  sebagai order_id) atau id angka.

Alur status dan pemilik perubahan (Subbab 2.4 proposal):
    DRAFT --CRM--> CONFIRMED --SCM--> IN_PRODUCTION --SCM--> READY_TO_SHIP
          --SCM--> SHIPPED --Keuangan--> COMPLETED
    Jalur pintas: CONFIRMED --SCM--> READY_TO_SHIP (jika stok sudah cukup)

    Nama status SCM juga diterima: MATERIAL_READY = IN_PRODUCTION,
    PRODUCED = READY_TO_SHIP.

    PENYESUAIAN KONTRAK: SCM hanya memanggil balik CRM untuk SHIPPED. Karena itu
    SCM boleh melaporkan status SCM yang lebih maju walau status di antaranya
    tidak pernah dikirim (mis. CONFIRMED -> SHIPPED). Mundur tetap ditolak, dan
    status milik modul lain tetap tidak bisa diubah.

    Saat SCM mengubah status menjadi SHIPPED, CRM otomatis memanggil
    POST /invoices ke Keuangan dan menyimpan invoice_id.

Penanganan gangguan (Subbab 2.6 poin 3):
    Jika SCM/Keuangan tidak bisa dihubungi saat mengirim pesanan atau invoice,
    status pesanan TETAP disimpan, sync_status = PENDING, dan pesan error
    dicatat di sync_error. Kirim ulang lewat /retry-sync. X-Request-ID dan
    Idempotency-Key yang sama dipakai di setiap percobaan agar tidak ada data ganda.
"""
from datetime import date, datetime, timedelta, timezone

from app.clock import local_date, utc_day_bounds, utcnow
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, object_session

from app import config
from app.database import get_db
from app.instance import instance_token
from app.enums import QuotationStatus, SalesOrderStatus, SourceModule, SyncStatus
from app.models import CreditCheck, CustomerAdvance, SalesOrder, SalesOrderItem, SalesOrderStatusHistory
from app.routers.quotations import get_quotation_or_404
from app.schemas.sales_order import (
    AdvanceCreate,
    InvoicePaymentCallback,
    SalesOrderCreate,
    SalesOrderDetail,
    SalesOrderOut,
    SalesOrderStatusUpdate,
    normalize_order_status,
)
from app.security import (
    caller_is_unauthenticated,
    get_calling_module,
    get_payment_callback_caller,
    replay_idempotent,
    store_idempotent,
)
from app.services import finance_client, hrm_client, scm_client
from app.services.errors import ExternalServiceError

router = APIRouter(tags=["Sales Order"])
# Alamat yang ditulis kelompok lain di luar prefix /v1 (didaftarkan di main.py)
compat_router = APIRouter(tags=["Kompatibilitas kontrak modul lain"])

S = SalesOrderStatus

# Status pesanan yang masih "berjalan" (belum lunas) -> dihitung sebagai beban kredit
OPEN_STATUSES = {S.CONFIRMED, S.IN_PRODUCTION, S.READY_TO_SHIP, S.SHIPPED}

# Modul yang berwenang mengubah KE status tertentu
STATUS_OWNER: dict[SalesOrderStatus, SourceModule] = {
    S.DRAFT: SourceModule.CRM,
    S.CONFIRMED: SourceModule.CRM,
    S.IN_PRODUCTION: SourceModule.SCM,
    S.READY_TO_SHIP: SourceModule.SCM,
    S.SHIPPED: SourceModule.SCM,
    S.COMPLETED: SourceModule.FINANCE,
    S.CANCELLED: SourceModule.CRM,
}

# Perpindahan satu langkah yang boleh dilakukan modul lain lewat PATCH /status
EXTERNAL_TRANSITIONS: dict[SalesOrderStatus, set[SalesOrderStatus]] = {
    S.CONFIRMED: {S.IN_PRODUCTION, S.READY_TO_SHIP},
    S.IN_PRODUCTION: {S.READY_TO_SHIP},
    S.READY_TO_SHIP: {S.SHIPPED},
    S.SHIPPED: {S.COMPLETED},
}

# Urutan status yang dikerjakan SCM (dipakai untuk "lompat maju")
SCM_CHAIN = [S.CONFIRMED, S.IN_PRODUCTION, S.READY_TO_SHIP, S.SHIPPED]

# Nama status SCM untuk disimpan di production_status
SCM_LABEL = {
    S.IN_PRODUCTION: "MATERIAL_READY",
    S.READY_TO_SHIP: "PRODUCED",
    S.SHIPPED: "SHIPPED",
}


# ---------------------------------------------------------------------------
# Fungsi bantu
# ---------------------------------------------------------------------------
def get_order_or_404(db: Session, order_id: int) -> SalesOrder:
    order = db.get(SalesOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail=f"Sales order dengan id {order_id} tidak ditemukan")
    return order


def resolve_order(db: Session, ref: str) -> SalesOrder:
    """Cari pesanan dari nomor pesanan (SO-...), id angka, atau id permintaan
    produksi SCM. SCM menyebut pesanan lewat order_id yang dikirim CRM saat
    permintaan produksi, yaitu nomor pesanan."""
    ref = str(ref).strip()
    order = db.query(SalesOrder).filter(SalesOrder.order_number == ref).first()
    if order is None and ref.isdigit():
        order = db.get(SalesOrder, int(ref))
    if order is None:
        order = db.query(SalesOrder).filter(SalesOrder.production_request_id == ref).first()
    if order is None:
        raise HTTPException(status_code=404, detail=f"Sales order '{ref}' tidak ditemukan")
    return order


def _generate_order_number(db: Session) -> str:
    """Format: SO-202611-ABCDEF-0001 (token instance + nomor urut per bulan)."""
    prefix = f"SO-{local_date():%Y%m}-{instance_token(db)}-"
    seq = db.query(SalesOrder).filter(SalesOrder.order_number.like(f"{prefix}%")).count() + 1
    number = f"{prefix}{seq:04d}"
    while db.query(SalesOrder).filter(SalesOrder.order_number == number).first():
        seq += 1
        number = f"{prefix}{seq:04d}"
    return number


def _record_status(order: SalesOrder, new_status: SalesOrderStatus,
                   by: SourceModule, note: str | None) -> None:
    """Ubah status + catat di sales_order_status_history (jejak audit)."""
    order.status_history.append(
        SalesOrderStatusHistory(
            from_status=order.status if order.id else None,
            to_status=new_status,
            changed_by=by,
            note=note,
        )
    )
    order.status = new_status


def _to_out(order: SalesOrder, schema, sales_names: dict[str, str]):
    out = schema.model_validate(order)
    out.customer_name = order.customer.name if order.customer else None
    out.sales_name = sales_names.get(order.sales_id)
    return out


def _items_payload(order: SalesOrder) -> list[dict]:
    return [
        {
            "product_id": i.product_id,
            "product_name": i.product_name,
            "quantity": i.quantity,
            "unit_price": i.unit_price,
            "discount_percent": i.discount_percent,
            "line_total": i.line_total,
        }
        for i in order.items
    ]


def _needs_production_request(order: SalesOrder) -> bool:
    # Selama DP wajib belum tercatat, pesanan belum dikirim ke SCM (bukan kegagalan sinkron)
    return order.status == S.CONFIRMED and not order.production_request_id and not order.dp_pending


def _is_dp_required(db: Session, order: SalesOrder) -> bool:
    """D04: pelanggan baru (belum punya pesanan lunas) atau nilai pesanan di atas batas."""
    has_completed = db.query(SalesOrder.id).filter(
        SalesOrder.customer_id == order.customer_id,
        SalesOrder.status == S.COMPLETED,
        SalesOrder.id != order.id,
    ).first()
    return has_completed is None or order.total_amount > config.DP_THRESHOLD_AMOUNT


def _check_credit(db: Session, order: SalesOrder, stage: str) -> dict:
    """Cek kredit ke Keuangan dan catat hasilnya (stage: CONFIRM atau INVOICE)."""
    customer = order.customer
    result = finance_client.credit_check({
        "customer_code": customer.code,
        "credit_limit": customer.credit_limit,
        "order_amount": order.total_amount,
        "current_exposure": _open_orders_amount(db, customer.id, order.id),  # dipakai mode mock
        "order_number": order.order_number,
    })
    order.credit_checks.append(CreditCheck(
        stage=stage,
        decision="APPROVED" if result.get("approved") else "REJECTED",
        credit_limit=customer.credit_limit,
        order_amount=order.total_amount,
        remaining_limit=result.get("available_credit"),
        reason=result.get("reason"),
    ))
    return result


def _needs_invoice(order: SalesOrder) -> bool:
    return order.status in {S.SHIPPED, S.COMPLETED} and not order.invoice_id


def _needs_advance(order: SalesOrder) -> bool:
    return (order.advance_amount or 0) > 0 and not order.advance_reference


def _send_advance(order: SalesOrder) -> str | None:
    """Catat DP di Keuangan. Kunci customer-advance:{sales_order_id} dan isi request sama
    di setiap percobaan. Mengembalikan pesan error atau None."""
    received_on = local_date(order.advance_received_at)
    payload = {
        "order_number": order.order_number,
        "customer_code": order.customer.code,
        "amount": order.advance_amount,
        "received_on": received_on.isoformat(),
    }
    try:
        result = finance_client.create_customer_advance(
            payload, request_id=f"customer-advance:{order.order_number}"
        )
    except ExternalServiceError as exc:
        return f"Pencatatan DP ke Keuangan gagal: {exc.upstream_code or exc.reason}"
    if result.get("pending_approval"):
        order.finance_approval_id = str(result["approval_id"])
        order.sync_status = SyncStatus.PENDING_APPROVAL
        order.sync_error = f"Menunggu approval Keuangan #{result['approval_id']}"
        return None
    ref = result.get("advance_id") or result.get("id")
    if not ref:
        return "Pencatatan DP: respons Keuangan tidak berisi id DP"
    order.advance_reference = str(ref)
    object_session(order).add(CustomerAdvance(
        sales_order_id=order.id, amount=order.advance_amount,
        received_on=received_on, finance_advance_id=str(ref),
    ))
    return None


def _send_production_request(order: SalesOrder) -> str | None:
    """Kirim pesanan ke SCM. Mengembalikan pesan error atau None."""
    required = order.required_date or (local_date() + timedelta(days=config.DEFAULT_LEAD_TIME_DAYS))
    payload = {
        "sales_order_id": order.id,
        "order_number": order.order_number,
        "customer_id": order.customer_id,
        "customer_code": order.customer.code,
        "customer_name": order.customer.name,
        "items": [
            {"product_id": i.product_id, "product_name": i.product_name, "quantity": i.quantity}
            for i in order.items
        ],
        "required_date": required.isoformat(),
        # Kontrak: waktu ISO-8601 UTC. Jam lokal server tidak boleh bocor ke payload lintas modul.
        "requested_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    try:
        result = scm_client.create_production_request(
            payload, request_id=f"production-request:{order.order_number}"
        )
    except ExternalServiceError as exc:
        return f"Perintah produksi ke SCM gagal: {exc.reason}"
    pr_id = result.get("production_request_id") or result.get("id")
    if not pr_id:
        return "Perintah produksi ke SCM: respons tidak berisi id permintaan produksi"
    order.production_request_id = str(pr_id)
    _apply_status_from_scm_reply(order, result.get("status"))
    return None


def _apply_status_from_scm_reply(order: SalesOrder, raw: str | None) -> None:
    """Status di balasan POST /production-requests (mis. MATERIAL_READY = bahan sudah cukup).
    Status yang belum punya padanan (MATERIAL_SHORTAGE, RECEIVED) hanya dicatat."""
    if not raw:
        return
    order.production_status = raw
    try:
        target = SalesOrderStatus(normalize_order_status(raw))
    except ValueError:
        return
    if target in {S.IN_PRODUCTION, S.READY_TO_SHIP} and order.status in SCM_CHAIN             and SCM_CHAIN.index(target) > SCM_CHAIN.index(order.status):
        _apply_external_status(order, target, SourceModule.SCM, f"Dari balasan SCM saat pesanan diterima (status {raw})")


def _send_invoice(order: SalesOrder) -> str | None:
    """Cek kredit kedua (D02) lalu minta Keuangan menerbitkan invoice.
    Mengembalikan pesan error atau None."""
    # invoice_date terisi = percobaan sebelumnya sudah sampai tahap kirim invoice dan hasilnya
    # tidak pasti. Invoice itu mungkin sudah ada di Keuangan (ikut terhitung sebagai piutang),
    # jadi cek kredit tidak diulang; request yang sama dikirim lagi (aman karena Idempotency-Key).
    if order.invoice_date is None:
        try:
            credit = _check_credit(object_session(order), order, "INVOICE")
        except ExternalServiceError as exc:
            return f"Pembuatan invoice ke Keuangan gagal: cek kredit ulang: {exc.upstream_code or exc.reason}"
        if not credit.get("approved"):
            return f"Invoice ditahan: CREDIT_LIMIT_EXCEEDED ({credit.get('reason') or 'limit kredit tidak cukup'})"
        order.invoice_date = local_date()  # sama di setiap percobaan

    payload = {
        "order_number": order.order_number,
        "customer": {"code": order.customer.code},
        "invoice_date": order.invoice_date.isoformat(),
        "payment_term_days": order.payment_term_days,
        "items": _items_payload(order),
        "total_amount": order.total_amount,
    }
    try:
        result = finance_client.create_invoice(payload, request_id=f"invoice:{order.order_number}")
    except ExternalServiceError as exc:
        if exc.upstream_status and 400 <= exc.upstream_status < 500:
            order.invoice_date = None  # ditolak tegas: tidak ada invoice, percobaan berikutnya mulai dari awal
        return f"Pembuatan invoice ke Keuangan gagal: {exc.upstream_code or exc.reason}"
    if result.get("pending_approval"):
        order.finance_approval_id = str(result["approval_id"])
        order.sync_status = SyncStatus.PENDING_APPROVAL
        order.sync_error = f"Menunggu approval Keuangan #{result['approval_id']}"
        return None
    invoice_id = result.get("invoice_id") or result.get("id")
    invoice_no = result.get("invoice_no")
    if not (invoice_id or invoice_no):
        return "Pembuatan invoice: respons Keuangan tidak berisi invoice_id"
    order.invoice_id = str(invoice_id or invoice_no)
    order.invoice_number = str(invoice_no or invoice_id)
    if result.get("due_date"):
        order.invoice_due_date = date.fromisoformat(str(result["due_date"])[:10])
    order.invoice_total = result.get("total_minor")
    receivable = result.get("receivable_minor")
    order.outstanding_amount = receivable if receivable is not None else result.get("total_minor")
    if receivable is not None and result.get("total_minor") is not None:
        order.paid_amount = max(0, int(result["total_minor"]) - int(receivable))
    status_map = {"ISSUED": "UNPAID", "PARTIALLY_PAID": "PARTIAL", "PAID": "PAID"}
    order.payment_status = status_map.get(str(result.get("status") or ""), "UNPAID")
    return None


def _update_sync_flag(order: SalesOrder, errors: list[str]) -> None:
    if errors:
        order.sync_status = SyncStatus.PENDING
        order.sync_error = "; ".join(errors)
    elif not _needs_production_request(order) and not _needs_invoice(order) and not _needs_advance(order):
        order.sync_status = SyncStatus.SYNCED
        order.sync_error = None


def _open_orders_amount(db: Session, customer_id: int, exclude_order_id: int) -> int:
    total = (
        db.query(func.coalesce(func.sum(SalesOrder.total_amount), 0))
        .filter(
            SalesOrder.customer_id == customer_id,
            SalesOrder.status.in_(OPEN_STATUSES),
            SalesOrder.id != exclude_order_id,
        )
        .scalar()
    )
    return int(total or 0)


def _check_owner(target: SalesOrderStatus, caller: SourceModule) -> None:
    owner = STATUS_OWNER[target]
    if owner == SourceModule.CRM:
        raise HTTPException(
            status_code=403,
            detail=f"Status {target.value} hanya bisa diubah oleh CRM, bukan lewat endpoint ini",
        )
    if caller != owner:
        raise HTTPException(
            status_code=403,
            detail=f"Modul {caller.value} tidak berwenang mengubah status ke {target.value}. "
                   f"Pemilik status ini adalah {owner.value}",
        )


def _can_transition(current: SalesOrderStatus, target: SalesOrderStatus, caller: SourceModule) -> bool:
    if target in EXTERNAL_TRANSITIONS.get(current, set()):
        return True
    # SCM boleh melaporkan status SCM yang lebih maju walau status di antaranya
    # tidak pernah dikirim (SCM hanya memanggil balik CRM untuk SHIPPED).
    return (
        caller == SourceModule.SCM
        and current in SCM_CHAIN
        and target in SCM_CHAIN
        and SCM_CHAIN.index(target) > SCM_CHAIN.index(current)
    )


def _apply_external_status(order: SalesOrder, target: SalesOrderStatus,
                           caller: SourceModule, note: str | None) -> None:
    """Terapkan perubahan status dari modul lain (kepemilikan sudah dicek).
    Mengirim status yang sama dengan sekarang = tidak ada perubahan (aman diulang)."""
    if order.status == target:
        return
    if caller == SourceModule.SCM and order.dp_pending:
        raise HTTPException(
            status_code=422,
            detail={"code": "DP_REQUIRED", "message": "DP wajib belum tercatat, produksi belum boleh dimulai"},
        )
    if not _can_transition(order.status, target, caller):
        raise HTTPException(
            status_code=409,
            detail=f"Tidak bisa mengubah status dari {order.status.value} ke {target.value}. "
                   "Status harus berjalan maju sesuai urutan",
        )
    if target == S.COMPLETED and not order.invoice_id:
        raise HTTPException(
            status_code=409,
            detail="Invoice pesanan ini belum tercatat di CRM, sehingga belum bisa ditandai lunas",
        )

    skipped = (
        order.status in SCM_CHAIN and target in SCM_CHAIN
        and target not in EXTERNAL_TRANSITIONS.get(order.status, set())
    )
    if skipped:
        jump = f"Melompat dari {order.status.value}: SCM melaporkan {target.value} langsung"
        note = f"{note}. {jump}" if note else jump

    _record_status(order, target, caller, note)
    if target in SCM_LABEL:
        order.production_status = SCM_LABEL[target]

    errors: list[str] = []
    if target == S.SHIPPED:
        error = _send_invoice(order)  # pemicu invoice otomatis
        if error:
            errors.append(error)
    if target == S.COMPLETED:
        order.completed_at = utcnow()
    _update_sync_flag(order, errors)


# ---------------------------------------------------------------------------
# Endpoint untuk frontend CRM
# ---------------------------------------------------------------------------
@router.get("/sales-orders", response_model=list[SalesOrderOut])
def list_sales_orders(
    status_filter: SalesOrderStatus | None = Query(default=None, alias="status"),
    customer_id: int | None = None,
    sales_id: str | None = None,
    sync_status: SyncStatus | None = None,
    date_from: date | None = Query(default=None, description="Tanggal dibuat, format YYYY-MM-DD"),
    date_to: date | None = Query(default=None, description="Tanggal dibuat, format YYYY-MM-DD"),
    db: Session = Depends(get_db),
):
    """Daftar sales order beserta produk yang dibeli.
    Endpoint ini juga bisa dibaca modul SCM, Keuangan, dan HRM."""
    query = db.query(SalesOrder)
    if status_filter is not None:
        query = query.filter(SalesOrder.status == status_filter)
    if customer_id is not None:
        query = query.filter(SalesOrder.customer_id == customer_id)
    if sales_id is not None:
        query = query.filter(SalesOrder.sales_id == sales_id)
    if sync_status is not None:
        query = query.filter(SalesOrder.sync_status == sync_status)
    if date_from is not None:
        query = query.filter(SalesOrder.created_at >= utc_day_bounds(date_from)[0])
    if date_to is not None:
        query = query.filter(
            SalesOrder.created_at < utc_day_bounds(date_to)[1]
        )
    orders = query.order_by(SalesOrder.id.desc()).all()
    names = hrm_client.get_sales_name_map()
    return [_to_out(o, SalesOrderOut, names) for o in orders]


@router.post("/sales-orders", response_model=SalesOrderDetail, status_code=status.HTTP_201_CREATED)
def create_sales_order(payload: SalesOrderCreate, db: Session = Depends(get_db)):
    """Buat sales order (status DRAFT) dari quotation yang sudah APPROVED."""
    quotation = get_quotation_or_404(db, payload.quotation_id)
    if quotation.status != QuotationStatus.APPROVED:
        raise HTTPException(
            status_code=400,
            detail=f"Quotation berstatus {quotation.status.value}. "
                   "Hanya quotation APPROVED yang bisa dijadikan sales order",
        )
    existing = db.query(SalesOrder).filter(SalesOrder.quotation_id == quotation.id).first()
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Quotation ini sudah dijadikan sales order {existing.order_number} (id {existing.id})",
        )
    if not quotation.customer.is_active:
        raise HTTPException(status_code=400, detail="Pelanggan berstatus nonaktif")

    order = SalesOrder(
        order_number=_generate_order_number(db),
        quotation_id=quotation.id,
        customer_id=quotation.customer_id,
        sales_id=quotation.sales_id,
        status=S.DRAFT,
        total_amount=quotation.total,
        payment_term_days=payload.payment_term_days,
        required_date=payload.required_date,
        sync_status=SyncStatus.SYNCED,
    )
    for item in quotation.items:
        order.items.append(
            SalesOrderItem(
                product_id=item.product_id,
                product_name=item.product_name,
                unit_price=item.unit_price,
                quantity=item.quantity,
                discount_percent=item.discount_percent,
                line_total=item.line_total,
            )
        )
    _record_status(order, S.DRAFT, SourceModule.CRM, f"Dibuat dari quotation {quotation.quotation_number}")

    db.add(order)
    db.commit()
    db.refresh(order)
    return _to_out(order, SalesOrderDetail, hrm_client.get_sales_name_map())


@router.get("/sales-orders/{order_id}", response_model=SalesOrderDetail)
def get_sales_order(order_id: str, db: Session = Depends(get_db)):
    """Detail pesanan. {order_id} boleh id angka atau nomor pesanan (SO-...)."""
    order = resolve_order(db, order_id)
    return _to_out(order, SalesOrderDetail, hrm_client.get_sales_name_map())


@router.post("/sales-orders/{order_id}/confirm", response_model=SalesOrderDetail)
def confirm_sales_order(order_id: int, db: Session = Depends(get_db)):
    """Konfirmasi pesanan:
    1. Cek sisa limit kredit ke Keuangan (POST /credit-checks).
       Ditolak -> 422 CREDIT_LIMIT_EXCEEDED. Keuangan mati -> 503. Pesanan tetap DRAFT.
    2. Ubah status menjadi CONFIRMED.
    3. Kirim pesanan ke SCM (POST /production-requests). Jika DP wajib (pelanggan baru
       atau > Rp50 juta), pengiriman ditunda sampai DP dicatat lewat /advance.
       Jika gagal, pesanan tetap CONFIRMED dengan sync_status PENDING.
    """
    order = get_order_or_404(db, order_id)
    if order.status != S.DRAFT:
        raise HTTPException(
            status_code=409,
            detail=f"Pesanan berstatus {order.status.value}. Hanya pesanan DRAFT yang bisa dikonfirmasi",
        )
    customer = order.customer
    if not customer.is_active:
        raise HTTPException(status_code=400, detail="Pelanggan berstatus nonaktif")

    # 1. Cek kredit (ExternalServiceError -> 503 otomatis, status tetap DRAFT)
    credit = _check_credit(db, order, "CONFIRM")
    if not credit.get("approved"):
        db.commit()  # hasil cek kredit yang ditolak tetap tercatat
        raise HTTPException(
            status_code=422,
            detail={
                "code": "CREDIT_LIMIT_EXCEEDED",
                "message": f"Cek kredit ditolak Keuangan: {credit.get('reason') or 'limit kredit tidak cukup'}",
            },
        )

    # 2. Konfirmasi
    order.dp_required = _is_dp_required(db, order)
    note = "Lolos cek kredit Keuangan"
    if order.dp_pending:
        note += ". DP wajib dicatat sebelum dikirim ke produksi"
    _record_status(order, S.CONFIRMED, SourceModule.CRM, note)
    order.confirmed_at = utcnow()

    # 3. Pesanan ke SCM (ditunda jika DP wajib belum ada)
    error = _send_production_request(order) if _needs_production_request(order) else None
    _update_sync_flag(order, [error] if error else [])

    db.commit()
    db.refresh(order)
    return _to_out(order, SalesOrderDetail, hrm_client.get_sales_name_map())


@router.post("/sales-orders/{order_id}/cancel", response_model=SalesOrderDetail)
def cancel_sales_order(order_id: int, db: Session = Depends(get_db)):
    """Batalkan pesanan pada dua tahap sesuai kontrak.

    Tahap aman (tanpa DP, tanpa invoice, belum dikirim ke SCM) langsung CANCELLED.
    Tahap lanjut (DP sudah tercatat) me-refund DP ke Keuangan lebih dulu; gagal refund
    berarti status tidak berubah. Invoice terbit atau produksi berjalan tidak bisa dibatalkan
    lewat endpoint ini."""
    order = get_order_or_404(db, order_id)
    if order.status == S.CANCELLED:
        return _to_out(order, SalesOrderDetail, hrm_client.get_sales_name_map())
    if order.invoice_id:
        raise HTTPException(
            status_code=409,
            detail={"code": "INVOICE_EXISTS",
                    "message": f"Invoice {order.invoice_id} sudah terbit; koreksi lewat credit note di Keuangan"},
        )
    if order.production_request_id:
        raise HTTPException(
            status_code=409,
            detail={"code": "PRODUCTION_STARTED",
                    "message": "Pesanan sudah dikirim ke SCM; SCM tidak punya endpoint pembatalan"},
        )
    if order.status not in (S.DRAFT, S.CONFIRMED):
        raise HTTPException(
            status_code=409,
            detail={"code": "INVALID_STATUS",
                    "message": f"Pesanan berstatus {order.status.value}; hanya DRAFT/CONFIRMED yang bisa dibatalkan"},
        )
    note = "Dibatalkan CRM pada tahap aman (tanpa DP, tanpa invoice, tanpa produksi)"
    if order.advance_reference:
        if order.advance_refund_requested_on is None:
            order.advance_refund_requested_on = local_date()
            db.commit()  # kunci tanggal dulu: retry lintas hari mengirim payload identik
        try:
            refund = finance_client.refund_customer_advance(
                {"order_number": order.order_number,
                 "refunded_on": order.advance_refund_requested_on.isoformat()},
                request_id=f"customer-advance-refund:{order.order_number}",
            )
        except ExternalServiceError as exc:
            raise HTTPException(
                status_code=409,
                detail={"code": "REFUND_REQUIRED",
                        "message": f"Refund DP ke Keuangan gagal ({exc.upstream_code or exc.reason}); "
                                   "status pesanan tidak diubah"},
            ) from exc
        if refund.get("pending_approval"):
            order.finance_approval_id = str(refund["approval_id"])
            order.sync_status = SyncStatus.PENDING_APPROVAL
            order.sync_error = f"Menunggu approval Keuangan #{refund['approval_id']}"
            db.commit()
            db.refresh(order)
            return _to_out(order, SalesOrderDetail, hrm_client.get_sales_name_map())
        note = "Dibatalkan CRM setelah DP direfund Keuangan"
    _record_status(order, S.CANCELLED, SourceModule.CRM, note)
    db.commit()
    db.refresh(order)
    return _to_out(order, SalesOrderDetail, hrm_client.get_sales_name_map())

@router.post("/sales-orders/{order_id}/retry-sync", response_model=SalesOrderDetail)
def retry_sync(order_id: int, db: Session = Depends(get_db)):
    """Kirim ulang pesanan ke SCM / invoice ke Keuangan yang sebelumnya gagal."""
    order = get_order_or_404(db, order_id)
    if order.sync_status not in (SyncStatus.PENDING, SyncStatus.PENDING_APPROVAL, SyncStatus.REJECTED):
        raise HTTPException(status_code=400, detail="Pesanan sudah tersinkron, tidak ada yang perlu dikirim ulang")

    errors = []
    if _needs_advance(order):  # DP dulu: produksi baru boleh dikirim setelah DP tercatat
        error = _send_advance(order)
        if error:
            errors.append(error)
    if _needs_production_request(order):
        error = _send_production_request(order)
        if error:
            errors.append(error)
    if _needs_invoice(order):
        error = _send_invoice(order)
        if error:
            errors.append(error)
    _update_sync_flag(order, errors)
    if not errors and order.sync_status == SyncStatus.PENDING:
        # Tidak ada lagi yang perlu dikirim (misal SCM sudah memproses pesanan)
        order.sync_status = SyncStatus.SYNCED
        order.sync_error = None

    db.commit()
    db.refresh(order)
    return _to_out(order, SalesOrderDetail, hrm_client.get_sales_name_map())


@router.post("/sales-orders/{order_id}/advance", response_model=SalesOrderDetail, tags=["Integrasi Keuangan"])
def record_advance(order_id: int, payload: AdvanceCreate, db: Session = Depends(get_db)):
    """Catat DP (uang muka) pelanggan lalu kirim ke Keuangan (POST /customer-advances).

    Keuangan mencatat DP sebagai liabilitas lalu memotongnya dari piutang saat invoice terbit,
    jadi DP harus dicatat SEBELUM pesanan SHIPPED. Kunci customer-advance:{sales_order_id}
    berarti satu pesanan hanya boleh punya satu DP. Jika Keuangan gagal dihubungi, DP tetap
    tersimpan di CRM, sync_status = PENDING, lalu kirim ulang lewat /retry-sync."""
    order = get_order_or_404(db, order_id)
    if order.status not in {S.CONFIRMED, S.IN_PRODUCTION, S.READY_TO_SHIP}:
        raise HTTPException(
            status_code=409,
            detail=f"Pesanan berstatus {order.status.value}. DP hanya bisa dicatat setelah CONFIRMED "
                   "dan sebelum SHIPPED (invoice sudah terbit)",
        )
    if (order.advance_amount or 0) > 0:
        raise HTTPException(status_code=409, detail="DP untuk pesanan ini sudah dicatat (satu pesanan satu DP)")
    if order.dp_required:
        amount = order.dp_amount_required
        if payload.amount is not None and payload.amount != amount:
            raise HTTPException(
                status_code=422,
                detail={"code": "DP_AMOUNT_INVALID",
                        "message": f"DP wajib {config.DP_PERCENT}% dari total pesanan, yaitu {amount}"},
            )
    else:
        amount = payload.amount
        if amount is None:
            raise HTTPException(status_code=400, detail="Isi nilai DP")
    if amount > order.total_amount:
        raise HTTPException(
            status_code=422,
            detail={"code": "DP_AMOUNT_INVALID", "message": "Nilai DP tidak boleh melebihi total pesanan"},
        )

    order.advance_amount = amount
    order.advance_received_at = utcnow()
    errors = []
    error = _send_advance(order)
    if error:
        errors.append(error)
    elif order.sync_status != SyncStatus.PENDING_APPROVAL and _needs_production_request(order):  # DP sudah ada -> lanjut ke produksi
        error = _send_production_request(order)
        if error:
            errors.append(error)
    _update_sync_flag(order, errors)

    db.commit()
    db.refresh(order)
    return _to_out(order, SalesOrderDetail, hrm_client.get_sales_name_map())


@router.post("/sales-orders/{order_ref}/sync-scm", response_model=SalesOrderDetail, tags=["Integrasi SCM"])
def sync_scm_status(order_ref: str, db: Session = Depends(get_db)):
    """Baca status pesanan dari SCM (GET /production-requests/{id}) lalu majukan
    status CRM bila SCM sudah lebih jauh.

    SCM tidak memanggil balik CRM untuk status kesiapan bahan (MATERIAL_READY)
    dan produksi selesai (PRODUCED); proposal SCM menyatakan CRM yang membacanya.
    Tombol/pemanggilan ini juga dipakai jika callback SHIPPED dari SCM gagal."""
    order = resolve_order(db, order_ref)
    if not order.production_request_id:
        raise HTTPException(status_code=400, detail="Pesanan ini belum punya permintaan produksi di SCM")

    data = scm_client.get_production_request(order.production_request_id)  # 503 jika SCM mati
    if data is None:
        raise HTTPException(status_code=404, detail="SCM tidak mengenal permintaan produksi ini")

    raw = str(data.get("status") or "").upper()
    order.production_status = raw or order.production_status
    if data.get("shipment_no"):
        order.shipment_no = str(data["shipment_no"])

    try:
        target = SalesOrderStatus(normalize_order_status(raw))
    except ValueError:
        target = None  # status SCM yang tidak punya padanan di CRM: hanya dicatat
    if (
        target in SCM_CHAIN and order.status in SCM_CHAIN
        and SCM_CHAIN.index(target) > SCM_CHAIN.index(order.status)
    ):
        _apply_external_status(order, target, SourceModule.SCM, f"Disinkronkan dari SCM (status {raw})")

    db.commit()
    db.refresh(order)
    return _to_out(order, SalesOrderDetail, hrm_client.get_sales_name_map())


# ---------------------------------------------------------------------------
# Endpoint untuk SCM & Keuangan
# ---------------------------------------------------------------------------
@router.patch(
    "/sales-orders/{order_ref}/status",
    response_model=SalesOrderDetail,
    tags=["Integrasi SCM & Keuangan"],
)
@router.patch(
    "/crm/orders/{order_ref}/status",
    response_model=SalesOrderDetail,
    tags=["Integrasi SCM & Keuangan"],
)
def update_status_by_partner(
    order_ref: str,
    payload: SalesOrderStatusUpdate,
    request: Request,
    db: Session = Depends(get_db),
    caller: SourceModule = Depends(get_calling_module),
):
    """Dipakai SCM (IN_PRODUCTION/MATERIAL_READY, READY_TO_SHIP/PRODUCED, SHIPPED)
    dan Keuangan (COMPLETED).

    - 401: kunci kosong/salah
    - 403: modul tidak berwenang atas status tujuan
    - 404: pesanan tidak ditemukan
    - 409: urutan status tidak valid
    - Mengirim status yang sama dengan status sekarang aman (tidak diproses ulang),
      sehingga modul lain boleh mencoba ulang request yang sempat timeout.
    - Idempotency-Key (opsional): key sama + payload sama -> respons tersimpan (200),
      key sama + payload beda -> 409 IDEMPOTENCY_CONFLICT.
    """
    idem_key = request.headers.get("Idempotency-Key")
    hashed_payload = payload.model_dump(mode="json")
    cached = replay_idempotent(db, idem_key, hashed_payload)
    if cached is not None:
        return cached
    order = resolve_order(db, order_ref)
    target = payload.status
    _check_owner(target, caller)

    if payload.shipment_no:
        order.shipment_no = payload.shipment_no
    note = payload.note
    if target == S.SHIPPED and (payload.shipment_no or payload.shipped_qty or payload.shipped_at):
        detail = ", ".join(
            part for part in (
                f"shipment_no {payload.shipment_no}" if payload.shipment_no else None,
                f"jumlah dikirim {payload.shipped_qty}" if payload.shipped_qty is not None else None,
                f"tanggal kirim {payload.shipped_at}" if payload.shipped_at else None,
            ) if part
        )
        note = f"{note}. {detail}" if note else detail

    _apply_external_status(order, target, caller, note)
    db.commit()
    db.refresh(order)
    response = _to_out(order, SalesOrderDetail, hrm_client.get_sales_name_map())
    body = response.model_dump(mode="json")
    db.commit()  # mutasi pesanan dulu; key yang tertahan transaksi batal tidak boleh ada
    store_idempotent(db, idem_key, hashed_payload, body)
    db.commit()
    return body


# Callback pembayaran tidak didaftarkan di `router` (prefix /v1) agar tidak lahir path
# ganda /v1/api/v1/...; satu-satunya alamat adalah versi compat di bawah.
def invoice_payment_callback(
    invoice_no: str,
    payload: InvoicePaymentCallback,
    request: Request,
    db: Session = Depends(get_db),
    caller: SourceModule = Depends(get_payment_callback_caller),
    idempotency_key: str | None = Header(default=None),
):
    """Callback status pembayaran invoice dari Keuangan.

    Keuangan menulis alamat ini di Tabel 2.4 proposalnya:
        POST /api/v1/external/invoices/{invoice_no}/payment-callback
    (juga dilayani lewat compat_router). Keuangan juga mengubah status pesanan menjadi
    COMPLETED lewat PATCH /sales-orders/{id}/status; callback ini ikut menyelesaikan
    pesanan jika invoice PAID dan pesanan sudah SHIPPED, sehingga urutan kedua panggilan
    tidak penting dan keduanya aman diulang.
    """
    if caller != SourceModule.FINANCE:
        raise HTTPException(status_code=403, detail="Hanya modul Keuangan yang boleh mengirim status pembayaran invoice")

    idem_key = idempotency_key or None
    hashed_payload = {"invoice_no": invoice_no, **payload.model_dump(mode="json")}
    cached = replay_idempotent(db, idem_key, hashed_payload)
    if cached is not None:
        return cached

    order = (
        db.query(SalesOrder)
        .filter(or_(SalesOrder.invoice_number == invoice_no, SalesOrder.invoice_id == invoice_no))
        .first()
    )
    if order is None:
        raise HTTPException(status_code=404, detail=f"Invoice '{invoice_no}' tidak dikenal CRM")

    if payload.sales_order_id and payload.sales_order_id not in {order.order_number, str(order.id)}:
        raise HTTPException(status_code=409, detail="sales_order_id tidak cocok dengan invoice ini")
    if caller_is_unauthenticated(request) and (
        payload.sales_order_id != order.order_number
        or not idempotency_key
        or not (
            idempotency_key == f"invoice:{order.order_number}"
            or idempotency_key.startswith(f"invoice:{order.order_number}:")
        )
    ):
        raise HTTPException(status_code=401, detail="Callback tanpa kunci harus membawa sales_order_id dan "
                                                    "Idempotency-Key yang cocok dengan invoice")

    # Callback bisa diulang atau datang terlambat: status lunas tidak mundur, dan pembayaran
    # hanya dijumlahkan jika sisa tagihan benar-benar berkurang.
    stale = order.payment_status == "PAID" and payload.status != "PAID"
    remaining = payload.outstanding_minor
    if remaining is not None and order.outstanding_amount is not None and remaining > order.outstanding_amount:
        stale = True
    if not stale:
        order.payment_status = payload.status
        if payload.paid_amount is not None:
            order.paid_amount = payload.paid_amount
        elif payload.paid_minor and (
            remaining is None or order.outstanding_amount is None or remaining < order.outstanding_amount
        ):
            order.paid_amount = (order.paid_amount or 0) + payload.paid_minor
        if remaining is not None:
            order.outstanding_amount = remaining
        if payload.invoice_id and not order.invoice_id:
            order.invoice_id = payload.invoice_id
        if payload.status == "PAID":
            order.outstanding_amount = 0
            order.paid_at = order.paid_at or payload.paid_at or utcnow()
            if order.status == S.SHIPPED:
                _record_status(
                    order, S.COMPLETED, SourceModule.FINANCE,
                    payload.note or "Invoice lunas (callback pembayaran Keuangan)",
                )
                order.completed_at = utcnow()

    db.commit()
    db.refresh(order)
    response = _to_out(order, SalesOrderDetail, hrm_client.get_sales_name_map())
    body = response.model_dump(mode="json")
    db.commit()  # mutasi pesanan dulu; key yang tertahan transaksi batal tidak boleh ada
    store_idempotent(db, idem_key, hashed_payload, body)
    db.commit()
    return body


# ---------------------------------------------------------------------------
# Alamat di luar /v1 yang ditulis kelompok lain (didaftarkan tanpa prefix)
# ---------------------------------------------------------------------------
compat_router.add_api_route(
    "/sales-orders/{order_ref}/status", update_status_by_partner,
    methods=["PATCH"], response_model=SalesOrderDetail,
)
compat_router.add_api_route(
    "/api/v1/external/invoices/{invoice_no}/payment-callback", invoice_payment_callback,
    methods=["POST"], response_model=SalesOrderDetail, tags=["Integrasi SCM & Keuangan"],
)


def get_sales_order_for_partner(
    order_id: str,
    db: Session = Depends(get_db),
    caller: SourceModule = Depends(get_calling_module),
):
    """Alamat tanpa /v1 milik kontrak mitra: wajib kunci modul (401 tanpa kunci)."""
    return get_sales_order(order_id, db)


compat_router.add_api_route(
    "/sales-orders/{order_id}", get_sales_order_for_partner, methods=["GET"], response_model=SalesOrderDetail,
)
