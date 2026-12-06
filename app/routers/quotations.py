"""API Produk (dari SCM) dan Quotation.

Endpoint (semua diawali /v1):
    GET    /products                   daftar produk dari SCM (untuk dropdown)
    GET    /products/{id}              detail produk dari SCM
    GET    /quotations                 daftar quotation (+ filter)
    POST   /quotations                 buat quotation (status DRAFT)
    GET    /quotations/{id}            detail quotation + item
    PUT    /quotations/{id}            ubah quotation (HANYA saat DRAFT)
    DELETE /quotations/{id}            hapus quotation (HANYA saat DRAFT)
    PATCH  /quotations/{id}/status     ubah status

Alur status (Subbab 2.2 proposal):
    DRAFT (Draft) -> SENT (Terkirim) -> APPROVED (Disetujui) / REJECTED (Ditolak)
    APPROVED dan REJECTED adalah status akhir.
    Quotation APPROVED akan dijadikan Sales Order di Langkah 5.

Aturan:
    - Pelanggan nonaktif tidak bisa dibuatkan quotation.
    - Nama & harga produk DISALIN dari SCM saat item disimpan, sehingga nilai
      penawaran tidak berubah walau harga master di SCM berubah kemudian.
"""
from datetime import date, datetime

from app.clock import local_date, utcnow
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.enums import LeadStage, QuotationStatus
from app.models import Customer, Lead, Quotation, QuotationItem
from app.routers.customers import get_customer_or_404
from app.routers.leads import ensure_sales_exists
from app.schemas.quotation import (
    Product,
    QuotationCreate,
    QuotationDetail,
    QuotationItemIn,
    QuotationPreview,
    QuotationPreviewIn,
    QuotationPreviewItem,
    QuotationStatusUpdate,
    QuotationSummary,
    QuotationUpdate,
)
from app.services import finance_client, hrm_client, scm_client

router = APIRouter(tags=["Quotation"])

ALLOWED_TRANSITIONS: dict[QuotationStatus, set[QuotationStatus]] = {
    QuotationStatus.DRAFT: {QuotationStatus.SENT},
    QuotationStatus.SENT: {QuotationStatus.APPROVED, QuotationStatus.REJECTED},
    QuotationStatus.APPROVED: set(),
    QuotationStatus.REJECTED: set(),
}


# ---------------------------------------------------------------------------
# Fungsi bantu
# ---------------------------------------------------------------------------
def get_quotation_or_404(db: Session, quotation_id: int) -> Quotation:
    quotation = db.get(Quotation, quotation_id)
    if quotation is None:
        raise HTTPException(
            status_code=404, detail=f"Quotation dengan id {quotation_id} tidak ditemukan"
        )
    return quotation


def _generate_quotation_number(db: Session) -> str:
    """Format: QUO-202611-0001 (nomor urut per bulan)."""
    prefix = f"QUO-{local_date():%Y%m}-"
    seq = db.query(Quotation).filter(Quotation.quotation_number.like(f"{prefix}%")).count() + 1
    number = f"{prefix}{seq:04d}"
    while db.query(Quotation).filter(Quotation.quotation_number == number).first():
        seq += 1
        number = f"{prefix}{seq:04d}"
    return number


def _ensure_customer_can_order(customer: Customer) -> None:
    if not customer.is_active:
        raise HTTPException(
            status_code=400,
            detail=f"Pelanggan {customer.name} berstatus nonaktif, tidak bisa dibuatkan quotation",
        )


def _build_items(items_in: list[QuotationItemIn], customer: Customer) -> list[QuotationItem]:
    """Ambil nama & harga dari SCM dan diskon dari Keuangan, lalu hitung total per baris."""
    product_ids = [item.product_id for item in items_in]
    if len(product_ids) != len(set(product_ids)):
        raise HTTPException(
            status_code=400,
            detail="Produk yang sama tidak boleh muncul dua kali. Gabungkan jumlahnya",
        )

    priced = []
    for item in items_in:
        product = scm_client.get_product(item.product_id)
        if product is None:
            raise HTTPException(
                status_code=400, detail=f"Produk id {item.product_id} tidak ditemukan di SCM"
            )
        if not product.get("is_active", True):
            raise HTTPException(
                status_code=400,
                detail=f"Produk {product['name']} sudah tidak dijual (nonaktif di SCM)",
            )
        priced.append({"product_id": product["id"], "product_name": product["name"],
                       "unit_price": product["price"], "quantity": item.quantity})

    discounts = finance_client.get_discounts(customer.code, customer.customer_type.value, priced)
    items = []
    for line in priced:
        percent = discounts[line["product_id"]]
        gross = line["unit_price"] * line["quantity"]
        items.append(QuotationItem(
            **line, discount_percent=percent, line_total=gross - round(gross * percent / 100),
        ))
    return items


def _recalculate_totals(quotation: Quotation) -> None:
    subtotal = sum(i.unit_price * i.quantity for i in quotation.items)
    total = sum(i.line_total for i in quotation.items)
    quotation.subtotal = subtotal
    quotation.discount_total = subtotal - total
    quotation.total = total


def _validate_lead(db: Session, lead_id: int, customer_id: int) -> None:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=400, detail=f"Lead id {lead_id} tidak ditemukan")
    if lead.stage == LeadStage.LOST:
        raise HTTPException(status_code=400, detail="Lead sudah berstatus LOST (Gagal)")
    if lead.customer_id is not None and lead.customer_id != customer_id:
        raise HTTPException(
            status_code=400,
            detail=f"Lead ini terhubung ke pelanggan id {lead.customer_id}, bukan {customer_id}",
        )


def _ensure_draft(quotation: Quotation) -> None:
    if quotation.status != QuotationStatus.DRAFT:
        raise HTTPException(
            status_code=400,
            detail=f"Quotation berstatus {quotation.status.value}. "
                   "Perubahan hanya diperbolehkan saat status DRAFT",
        )


def _to_out(quotation: Quotation, schema, sales_names: dict[str, str]):
    out = schema.model_validate(quotation)
    out.customer_name = quotation.customer.name if quotation.customer else None
    out.sales_name = sales_names.get(quotation.sales_id)
    return out


# ---------------------------------------------------------------------------
# Produk (dari SCM)
# ---------------------------------------------------------------------------
@router.get("/products", response_model=list[Product], tags=["Integrasi SCM"])
def list_products(is_active: bool | None = None):
    """Daftar produk, harga, spesifikasi, dan stok dari SCM (GET /products).
    Filter is_active: true = hanya aktif, false = hanya nonaktif, kosong = semua.
    Frontend memakai is_active=true untuk dropdown quotation."""
    products = scm_client.get_products()
    if is_active is not None:
        products = [p for p in products if p.get("is_active", True) == is_active]
    return products


@router.get("/products/{product_id}", response_model=Product, tags=["Integrasi SCM"])
def get_product(product_id: str):
    product = scm_client.get_product(product_id)
    if product is None:
        raise HTTPException(status_code=404, detail=f"Produk id {product_id} tidak ditemukan di SCM")
    return product


# ---------------------------------------------------------------------------
# Quotation
# ---------------------------------------------------------------------------
@router.post("/quotations/preview", response_model=QuotationPreview, tags=["Integrasi Keuangan"])
def preview_quotation(payload: QuotationPreviewIn, db: Session = Depends(get_db)):
    """Hitung harga (SCM) dan diskon (Keuangan) untuk ditampilkan di form. Tidak menyimpan apa pun."""
    customer = get_customer_or_404(db, payload.customer_id)
    items = _build_items(payload.items, customer)
    subtotal = sum(i.unit_price * i.quantity for i in items)
    total = sum(i.line_total for i in items)
    return QuotationPreview(
        items=[QuotationPreviewItem.model_validate(i) for i in items],
        subtotal=subtotal, discount_total=subtotal - total, total=total,
        discount_source=finance_client.discount_source(),
    )


@router.get("/quotations", response_model=list[QuotationSummary])
def list_quotations(
    status_filter: QuotationStatus | None = Query(default=None, alias="status"),
    customer_id: int | None = None,
    sales_id: str | None = None,
    db: Session = Depends(get_db),
):
    """Daftar quotation. Filter opsional: status, pelanggan, sales."""
    query = db.query(Quotation)
    if status_filter is not None:
        query = query.filter(Quotation.status == status_filter)
    if customer_id is not None:
        query = query.filter(Quotation.customer_id == customer_id)
    if sales_id is not None:
        query = query.filter(Quotation.sales_id == sales_id)
    quotations = query.order_by(Quotation.id.desc()).all()
    names = hrm_client.get_sales_name_map()
    return [_to_out(q, QuotationSummary, names) for q in quotations]


@router.post("/quotations", response_model=QuotationDetail, status_code=status.HTTP_201_CREATED)
def create_quotation(payload: QuotationCreate, db: Session = Depends(get_db)):
    """Buat quotation baru berstatus DRAFT."""
    customer = get_customer_or_404(db, payload.customer_id)
    _ensure_customer_can_order(customer)
    ensure_sales_exists(payload.sales_id)
    if payload.lead_id is not None:
        _validate_lead(db, payload.lead_id, payload.customer_id)
    if payload.valid_until is not None and payload.valid_until < local_date():
        raise HTTPException(status_code=400, detail="Tanggal berlaku tidak boleh di masa lalu")

    quotation = Quotation(
        quotation_number=_generate_quotation_number(db),
        customer_id=customer.id,
        sales_id=payload.sales_id,
        lead_id=payload.lead_id,
        valid_until=payload.valid_until,
        notes=payload.notes,
        status=QuotationStatus.DRAFT,
    )
    quotation.items = _build_items(payload.items, customer)
    _recalculate_totals(quotation)

    db.add(quotation)
    db.commit()
    db.refresh(quotation)
    return _to_out(quotation, QuotationDetail, hrm_client.get_sales_name_map())


@router.get("/quotations/{quotation_id}", response_model=QuotationDetail)
def get_quotation(quotation_id: int, db: Session = Depends(get_db)):
    quotation = get_quotation_or_404(db, quotation_id)
    return _to_out(quotation, QuotationDetail, hrm_client.get_sales_name_map())


@router.put("/quotations/{quotation_id}", response_model=QuotationDetail)
def update_quotation(quotation_id: int, payload: QuotationUpdate, db: Session = Depends(get_db)):
    """Ubah quotation. Hanya boleh saat DRAFT.
    Jika items dikirim, semua item lama diganti dan harga diambil ulang dari SCM."""
    quotation = get_quotation_or_404(db, quotation_id)
    _ensure_draft(quotation)

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=400, detail="Tidak ada data yang diubah")

    if "sales_id" in changes:
        if changes["sales_id"] is None:
            raise HTTPException(status_code=400, detail="sales_id tidak boleh kosong")
        ensure_sales_exists(changes["sales_id"])
        quotation.sales_id = changes["sales_id"]
    if "valid_until" in changes:
        if changes["valid_until"] is not None and changes["valid_until"] < local_date():
            raise HTTPException(status_code=400, detail="Tanggal berlaku tidak boleh di masa lalu")
        quotation.valid_until = changes["valid_until"]
    if "notes" in changes:
        quotation.notes = changes["notes"]
    if "items" in changes:
        if payload.items is None:
            raise HTTPException(status_code=400, detail="items tidak boleh kosong")
        quotation.items.clear()  # delete-orphan -> item lama terhapus
        db.flush()
        quotation.items.extend(_build_items(payload.items, quotation.customer))
        _recalculate_totals(quotation)

    db.commit()
    db.refresh(quotation)
    return _to_out(quotation, QuotationDetail, hrm_client.get_sales_name_map())


@router.delete("/quotations/{quotation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_quotation(quotation_id: int, db: Session = Depends(get_db)):
    """Hapus quotation. Hanya boleh saat DRAFT."""
    quotation = get_quotation_or_404(db, quotation_id)
    _ensure_draft(quotation)
    db.delete(quotation)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/quotations/{quotation_id}/status", response_model=QuotationDetail)
def update_quotation_status(
    quotation_id: int, payload: QuotationStatusUpdate, db: Session = Depends(get_db)
):
    """Ubah status: DRAFT -> SENT -> APPROVED / REJECTED."""
    quotation = get_quotation_or_404(db, quotation_id)
    current, target = quotation.status, payload.status

    if target == current:
        raise HTTPException(status_code=400, detail=f"Quotation sudah berstatus {current.value}")
    if target not in ALLOWED_TRANSITIONS[current]:
        allowed = ", ".join(s.value for s in ALLOWED_TRANSITIONS[current]) or "tidak ada (status akhir)"
        raise HTTPException(
            status_code=400,
            detail=f"Tidak bisa mengubah status dari {current.value} ke {target.value}. "
                   f"Status berikutnya yang diizinkan: {allowed}",
        )

    if target in {QuotationStatus.SENT, QuotationStatus.APPROVED}:
        _ensure_customer_can_order(quotation.customer)
    if target == QuotationStatus.APPROVED and quotation.valid_until and quotation.valid_until < local_date():
        raise HTTPException(
            status_code=400,
            detail=f"Quotation sudah kedaluwarsa sejak {quotation.valid_until}. Buat quotation baru",
        )

    quotation.status = target
    if payload.notes:
        quotation.notes = f"{quotation.notes}\n{payload.notes}" if quotation.notes else payload.notes

    db.commit()
    db.refresh(quotation)
    return _to_out(quotation, QuotationDetail, hrm_client.get_sales_name_map())
