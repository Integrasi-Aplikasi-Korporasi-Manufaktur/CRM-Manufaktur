"""API Komplain Produk.

Endpoint (semua diawali /v1):
  Dipakai frontend CRM:
    GET    /complaints                   daftar komplain (+ filter)
    POST   /complaints                   buat komplain (QUALITY otomatis diteruskan ke SCM)
    GET    /complaints/{id}              detail
    PATCH  /complaints/{id}              ubah prioritas / status / catatan (staf CRM)
    POST   /complaints/{id}/forward      teruskan ulang ke SCM jika sebelumnya gagal
    PATCH  /complaints/{id}/decision     putuskan penanganan (PENGGANTIAN / POTONGAN_HARGA / LAINNYA).
                                         POTONGAN_HARGA -> credit note ke Keuangan (POST /credit-notes)
    POST   /complaints/{id}/credit-note  kirim ulang credit note jika sebelumnya gagal

  Dipakai SCM (wajib Authorization: Bearer <token OAuth>):
    PATCH  /crm/complaints/{nomor}/status callback status penanganan komplain kualitas (alamat SCM)
                                         (nama status SCM RECEIVED/INVESTIGATING juga diterima)

  Dipakai frontend/CRM untuk membaca SCM:
    POST   /complaints/{id}/sync-scm     baca status terbaru dari SCM
                                         (GET /quality-complaints/{id}). Proposal SCM
                                         tidak memanggil balik CRM untuk status komplain;
                                         CRM yang membacanya.

Alur status: OPEN -> IN_PROGRESS -> REPLACEMENT_SENT -> RESOLVED
    Status hanya boleh maju (boleh melewati REPLACEMENT_SENT). RESOLVED adalah akhir.

Pembagian wewenang:
    - Komplain kualitas yang sudah diteruskan ke SCM: status diubah oleh SCM.
    - Komplain lain (pengiriman, pelayanan, dll.): status diubah oleh staf CRM.
"""
from datetime import date, datetime

from app.clock import local_date, local_now, utcnow
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session, object_session

from app.database import get_db
from app.instance import instance_token
from app.enums import ComplaintCategory, ComplaintDecision, ComplaintPriority, ComplaintStatus, SourceModule, SyncStatus
from app.models import Complaint, CreditNote
from app.routers.sales_orders import get_order_or_404
from app.schemas.complaint import (
    ComplaintCreate,
    ComplaintDecisionUpdate,
    ComplaintOut,
    ComplaintStatusCallback,
    ComplaintUpdate,
    normalize_complaint_status,
)
from app.security import get_calling_module, replay_idempotent, store_idempotent
from app.services import finance_client, scm_client
from app.services.errors import ExternalServiceError

router = APIRouter(tags=["Komplain"])

SCM_DECISIONS = {ComplaintDecision.DITOLAK, ComplaintDecision.PENGGANTIAN, ComplaintDecision.POTONGAN_HARGA}

STATUS_RANK = {
    ComplaintStatus.OPEN: 0,
    ComplaintStatus.IN_PROGRESS: 1,
    ComplaintStatus.REPLACEMENT_SENT: 2,
    ComplaintStatus.RESOLVED: 3,
}


# ---------------------------------------------------------------------------
# Fungsi bantu
# ---------------------------------------------------------------------------
def _get_complaint_or_404(db: Session, complaint_id: int) -> Complaint:
    complaint = db.get(Complaint, complaint_id)
    if complaint is None:
        raise HTTPException(status_code=404, detail=f"Komplain dengan id {complaint_id} tidak ditemukan")
    return complaint


def _resolve_complaint(db: Session, ref: str) -> Complaint:
    """{ref} boleh nomor komplain (CMP-..., dikirim CRM ke SCM sebagai complaint_id) atau id angka."""
    complaint = db.query(Complaint).filter(Complaint.complaint_number == ref).first()
    if complaint is None and ref.isdigit():
        complaint = db.get(Complaint, int(ref))
    if complaint is None:
        raise HTTPException(status_code=404, detail=f"Komplain '{ref}' tidak ditemukan")
    return complaint


def _record_scm_decision(complaint: Complaint, decision: ComplaintDecision) -> None:
    if decision not in SCM_DECISIONS:
        raise HTTPException(status_code=422, detail="Keputusan SCM harus DITOLAK, PENGGANTIAN, atau POTONGAN_HARGA")
    if complaint.scm_decision and complaint.scm_decision != decision.value:
        raise HTTPException(status_code=409, detail=f"SCM sudah memutuskan {complaint.scm_decision}")
    complaint.scm_decision = decision.value
    if not complaint.decision:
        complaint.decision = decision.value


def _generate_complaint_number(db: Session) -> str:
    """Format: CMP-202611-ABCDEF-0001 (token instance + nomor urut per bulan)."""
    prefix = f"CMP-{local_date():%Y%m}-{instance_token(db)}-"
    seq = db.query(Complaint).filter(Complaint.complaint_number.like(f"{prefix}%")).count() + 1
    number = f"{prefix}{seq:04d}"
    while db.query(Complaint).filter(Complaint.complaint_number == number).first():
        seq += 1
        number = f"{prefix}{seq:04d}"
    return number


def _to_out(complaint: Complaint, forward_error: str | None = None,
            credit_note_error: str | None = None) -> ComplaintOut:
    out = ComplaintOut.model_validate(complaint)
    order = complaint.sales_order
    out.order_number = order.order_number if order else None
    out.customer_name = order.customer.name if order and order.customer else None
    out.forward_error = forward_error
    out.credit_note_error = credit_note_error
    return out


def _apply_status(complaint: Complaint, target: ComplaintStatus, note: str | None) -> None:
    """Validasi urutan lalu ubah status. Status sama = tidak ada perubahan."""
    current = complaint.status
    if target == current:
        return
    if current == ComplaintStatus.RESOLVED:
        raise HTTPException(status_code=409, detail="Komplain sudah RESOLVED dan tidak bisa diubah lagi")
    if STATUS_RANK[target] < STATUS_RANK[current]:
        raise HTTPException(
            status_code=409,
            detail=f"Status tidak boleh mundur dari {current.value} ke {target.value}",
        )
    complaint.status = target
    if target == ComplaintStatus.RESOLVED:
        complaint.resolved_at = utcnow()
    if note:
        stamp = f"[{local_now():%Y-%m-%d %H:%M}] {note}"
        complaint.resolution_note = (
            f"{complaint.resolution_note}\n{stamp}" if complaint.resolution_note else stamp
        )


def _forward_to_scm(complaint: Complaint) -> str | None:
    """Teruskan komplain kualitas ke SCM. Mengembalikan pesan error atau None."""
    order = complaint.sales_order
    payload = {
        "complaint_id": complaint.complaint_number,
        "crm_complaint_id": complaint.id,
        "lot_no": complaint.lot_no,
        "complaint_number": complaint.complaint_number,
        "sales_order_id": order.id,
        "order_id": order.order_number,
        "order_number": order.order_number,
        "customer_id": order.customer_id,
        "customer_code": order.customer.code,
        "customer_name": order.customer.name,
        "priority": complaint.priority.value,
        "description": complaint.description,
        "items": [
            {"product_id": i.product_id, "product_name": i.product_name, "quantity": i.quantity}
            for i in order.items
        ],
        "callback_url": f"/v1/crm/complaints/{complaint.complaint_number}/status",
    }
    try:
        result = scm_client.forward_quality_complaint(
            payload, request_id=f"quality-complaint:{complaint.complaint_number}"
        )
    except ExternalServiceError as exc:
        return f"Penerusan ke SCM gagal: {exc.reason}. Coba lagi lewat POST /complaints/{complaint.id}/forward"
    complaint.forwarded_to_scm = True
    ref = result.get("quality_complaint_id") or result.get("id")
    complaint.scm_reference_id = str(ref) if ref else None
    return None


# ---------------------------------------------------------------------------
# Endpoint untuk frontend CRM
# ---------------------------------------------------------------------------
@router.get("/complaints", response_model=list[ComplaintOut])
def list_complaints(
    status_filter: ComplaintStatus | None = Query(default=None, alias="status"),
    category: ComplaintCategory | None = None,
    priority: ComplaintPriority | None = None,
    sales_order_id: int | None = None,
    customer_id: int | None = None,
    only_open: bool = False,
    db: Session = Depends(get_db),
):
    """Daftar komplain. only_open=true menampilkan yang belum RESOLVED."""
    query = db.query(Complaint)
    if status_filter is not None:
        query = query.filter(Complaint.status == status_filter)
    if only_open:
        query = query.filter(Complaint.status != ComplaintStatus.RESOLVED)
    if category is not None:
        query = query.filter(Complaint.category == category)
    if priority is not None:
        query = query.filter(Complaint.priority == priority)
    if sales_order_id is not None:
        query = query.filter(Complaint.sales_order_id == sales_order_id)
    if customer_id is not None:
        query = query.filter(Complaint.customer_id == customer_id)
    return [_to_out(c) for c in query.order_by(Complaint.id.desc()).all()]


@router.post("/complaints", response_model=ComplaintOut, status_code=status.HTTP_201_CREATED)
def create_complaint(payload: ComplaintCreate, db: Session = Depends(get_db)):
    """Buat komplain untuk satu sales order.
    Kategori QUALITY otomatis diteruskan ke SCM (POST /quality-complaints).
    Jika SCM gagal dihubungi, komplain tetap tersimpan dan forward_error terisi."""
    order = get_order_or_404(db, payload.sales_order_id)
    lot_no = (payload.lot_no or "").strip() or None
    if payload.category == ComplaintCategory.QUALITY and not lot_no:
        raise HTTPException(
            status_code=400,
            detail="lot_no wajib diisi untuk komplain kualitas (dipakai SCM menelusuri bahan dan supplier)",
        )
    complaint = Complaint(
        lot_no=lot_no,
        complaint_number=_generate_complaint_number(db),
        sales_order_id=order.id,
        customer_id=order.customer_id,
        category=payload.category,
        priority=payload.priority,
        status=ComplaintStatus.OPEN,
        description=payload.description,
        forwarded_to_scm=False,
    )
    db.add(complaint)
    db.commit()
    db.refresh(complaint)

    forward_error = None
    if complaint.category == ComplaintCategory.QUALITY:
        forward_error = _forward_to_scm(complaint)
        db.commit()
        db.refresh(complaint)
    return _to_out(complaint, forward_error)


@router.get("/complaints/{complaint_id}", response_model=ComplaintOut)
def get_complaint(complaint_id: int, db: Session = Depends(get_db)):
    return _to_out(_get_complaint_or_404(db, complaint_id))


@router.patch("/complaints/{complaint_id}", response_model=ComplaintOut)
def update_complaint(complaint_id: int, payload: ComplaintUpdate, db: Session = Depends(get_db)):
    """Staf CRM mengubah prioritas, status, atau menambah catatan."""
    complaint = _get_complaint_or_404(db, complaint_id)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=400, detail="Tidak ada data yang diubah")

    if changes.get("status") is not None and complaint.forwarded_to_scm:
        raise HTTPException(
            status_code=409,
            detail="Komplain kualitas ini sedang ditangani SCM. Statusnya diperbarui oleh SCM",
        )
    if "priority" in changes:
        if changes["priority"] is None:
            raise HTTPException(status_code=400, detail="priority tidak boleh kosong")
        complaint.priority = changes["priority"]
    note = changes.get("resolution_note")
    if changes.get("status") is not None:
        _apply_status(complaint, changes["status"], note)
    elif note:
        stamp = f"[{local_now():%Y-%m-%d %H:%M}] {note}"
        complaint.resolution_note = (
            f"{complaint.resolution_note}\n{stamp}" if complaint.resolution_note else stamp
        )

    db.commit()
    db.refresh(complaint)
    return _to_out(complaint)


@router.post("/complaints/{complaint_id}/forward", response_model=ComplaintOut)
def forward_complaint(complaint_id: int, db: Session = Depends(get_db)):
    """Teruskan ulang komplain kualitas ke SCM (jika sebelumnya gagal)."""
    complaint = _get_complaint_or_404(db, complaint_id)
    if complaint.category != ComplaintCategory.QUALITY:
        raise HTTPException(status_code=400, detail="Hanya komplain kategori QUALITY yang diteruskan ke SCM")
    if complaint.forwarded_to_scm:
        raise HTTPException(status_code=400, detail="Komplain ini sudah diteruskan ke SCM")
    error = _forward_to_scm(complaint)
    db.commit()
    db.refresh(complaint)
    if error:
        raise ExternalServiceError("SCM", error)
    return _to_out(complaint)


# ---------------------------------------------------------------------------
# Endpoint untuk SCM
# ---------------------------------------------------------------------------
@router.patch(
    "/crm/complaints/{complaint_ref}/status",
    response_model=ComplaintOut,
    tags=["Integrasi SCM & Keuangan"],
)
def update_status_by_scm(
    complaint_ref: str,
    payload: ComplaintStatusCallback,
    request: Request,
    db: Session = Depends(get_db),
    caller: SourceModule = Depends(get_calling_module),
):
    """Callback dari SCM: DIPROSES / PENGGANTIAN_DIKIRIM / SELESAI (nama Inggris juga
    diterima), beserta keputusan DITOLAK / PENGGANTIAN / POTONGAN_HARGA dan catatan.
    Idempotency-Key (opsional): key sama + payload sama -> respons tersimpan,
    key sama + payload beda -> 409 IDEMPOTENCY_CONFLICT."""
    if caller != SourceModule.SCM:
        raise HTTPException(status_code=403, detail="Hanya modul SCM yang boleh memperbarui status komplain")
    idem_key = request.headers.get("Idempotency-Key")
    cached = replay_idempotent(db, idem_key, payload.model_dump(mode="json"))
    if cached is not None:
        return cached
    complaint = _resolve_complaint(db, complaint_ref)
    if not complaint.forwarded_to_scm:
        raise HTTPException(
            status_code=409,
            detail="Komplain ini tidak sedang ditangani SCM (bukan kualitas atau belum diteruskan)",
        )
    _apply_status(complaint, payload.status, payload.note)
    if payload.decision is not None:
        _record_scm_decision(complaint, payload.decision)
    db.commit()
    db.refresh(complaint)
    body = _to_out(complaint).model_dump(mode="json")
    store_idempotent(db, idem_key, payload.model_dump(mode="json"), body)
    db.commit()
    return body


@router.post("/complaints/{complaint_id}/sync-scm", response_model=ComplaintOut, tags=["Integrasi SCM"])
def sync_scm_status(complaint_id: int, db: Session = Depends(get_db)):
    """Baca status penanganan komplain dari SCM lalu majukan status CRM.

    SCM mencatat status RECEIVED -> INVESTIGATING -> RESOLVED dan menyediakannya
    lewat GET /quality-complaints/{id}. Status yang lebih lama dari status CRM
    diabaikan (status tidak boleh mundur)."""
    complaint = _get_complaint_or_404(db, complaint_id)
    if not complaint.forwarded_to_scm or not complaint.scm_reference_id:
        raise HTTPException(status_code=400, detail="Komplain ini belum diteruskan ke SCM")

    data = scm_client.get_quality_complaint(complaint.scm_reference_id)  # 503 jika SCM mati
    if data is None:
        raise HTTPException(status_code=404, detail="SCM tidak mengenal komplain ini")

    raw = str(data.get("status") or "").upper()
    complaint.scm_status = raw or complaint.scm_status
    try:
        target = ComplaintStatus(normalize_complaint_status(raw))
    except ValueError:
        target = None  # status SCM tanpa padanan di CRM: hanya dicatat di scm_status
    if target is not None and STATUS_RANK[target] > STATUS_RANK[complaint.status]:
        _apply_status(complaint, target, data.get("note") or f"Disinkronkan dari SCM (status {raw})")
    decision = str(data.get("decision") or "").upper()
    if decision in {d.value for d in SCM_DECISIONS} and not complaint.scm_decision:
        _record_scm_decision(complaint, ComplaintDecision(decision))

    db.commit()
    db.refresh(complaint)
    return _to_out(complaint)


# ---------------------------------------------------------------------------
# Keputusan penanganan + credit note ke Keuangan
# ---------------------------------------------------------------------------
def _send_credit_note(complaint: Complaint) -> str | None:
    """Terbitkan credit note di Keuangan. Kunci credit-note:{complaint_id} dan isi request
    sama di setiap percobaan. Mengembalikan pesan error atau None."""
    order = complaint.sales_order
    complaint.credit_issued_on = complaint.credit_issued_on or local_date()
    payload = {
        "complaint_number": complaint.complaint_number,
        "invoice_number": order.invoice_number,
        "issued_on": complaint.credit_issued_on.isoformat(),
        "amount": complaint.credit_amount,
        "outstanding": order.outstanding_amount,  # dipakai mode mock
    }
    try:
        result = finance_client.create_credit_note(payload, request_id=f"credit-note:{complaint.complaint_number}")
    except ExternalServiceError as exc:
        return (f"Credit note ke Keuangan gagal: {exc.upstream_code or exc.reason}. "
                f"Coba lagi lewat POST /complaints/{complaint.id}/credit-note")
    if result.get("pending_approval"):
        complaint.finance_approval_id = str(result["approval_id"])
        complaint.sync_status = SyncStatus.PENDING_APPROVAL
        complaint.sync_error = f"Menunggu approval Keuangan #{result['approval_id']}"
        return None
    ref = result.get("credit_note_id") or result.get("id")
    if not ref:
        return "Credit note: respons Keuangan tidak berisi id credit note"
    complaint.credit_note_id = str(ref)
    if result.get("receivable_minor") is not None:
        order.outstanding_amount = result["receivable_minor"]
    object_session(complaint).add(CreditNote(
        complaint_id=complaint.id, amount=complaint.credit_amount,
        total_amount=result.get("total_minor"), issued_on=complaint.credit_issued_on,
        finance_credit_note_id=str(ref),
    ))
    return None


@router.patch("/complaints/{complaint_id}/decision", response_model=ComplaintOut, tags=["Integrasi Keuangan"])
def set_decision(complaint_id: int, payload: ComplaintDecisionUpdate, db: Session = Depends(get_db)):
    """Putuskan penanganan komplain.

    POTONGAN_HARGA (hanya komplain kualitas) memotong piutang lewat credit note di Keuangan,
    tanpa refund tunai (proposal Keuangan 2.7). Syaratnya: pesanan sudah punya invoice, dan nilai
    potongan tidak melebihi total pesanan. Jika Keuangan gagal dihubungi, keputusan tetap
    tersimpan dan credit_note_error terisi; kirim ulang lewat POST /complaints/{id}/credit-note.
    Setelah credit note terbit, keputusan tidak bisa diubah lagi."""
    complaint = _get_complaint_or_404(db, complaint_id)
    if complaint.credit_note_id:
        raise HTTPException(
            status_code=409,
            detail=f"Credit note {complaint.credit_note_id} sudah terbit di Keuangan, keputusan tidak bisa diubah",
        )

    # Komplain kualitas yang ditangani SCM: hasil investigasi datang dari SCM. CRM hanya
    # menerbitkan credit note (potongan harga, atau barang cacat yang tidak diganti).
    if complaint.forwarded_to_scm:
        if not complaint.scm_decision:
            raise HTTPException(status_code=409, detail="Menunggu keputusan SCM untuk komplain ini")
        if payload.decision == ComplaintDecision.POTONGAN_HARGA:
            if complaint.scm_decision == ComplaintDecision.DITOLAK.value:
                raise HTTPException(status_code=409, detail="SCM menolak klaim ini, tidak ada potongan harga")
            if complaint.scm_decision == ComplaintDecision.PENGGANTIAN.value and not payload.note:
                raise HTTPException(
                    status_code=422,
                    detail={"code": "CREDIT_NOTE_NOTE_REQUIRED",
                            "message": "SCM memutuskan PENGGANTIAN. Isi note alasan barang tidak diganti"},
                )
        elif payload.decision.value != complaint.scm_decision:
            raise HTTPException(status_code=409, detail=f"Keputusan SCM adalah {complaint.scm_decision}")

    error = None
    if payload.decision == ComplaintDecision.POTONGAN_HARGA:
        order = complaint.sales_order
        if complaint.category != ComplaintCategory.QUALITY:
            raise HTTPException(status_code=400, detail="Potongan harga (credit note) hanya untuk komplain kategori QUALITY")
        if not order.invoice_id:
            raise HTTPException(
                status_code=409,
                detail="Pesanan ini belum punya invoice, credit note belum bisa dibuat (potongan memotong piutang)",
            )
        if not payload.credit_amount or payload.credit_amount > order.total_amount:
            raise HTTPException(
                status_code=422,
                detail={"code": "CREDIT_NOTE_AMOUNT_INVALID",
                        "message": "credit_amount wajib diisi untuk POTONGAN_HARGA dan tidak boleh "
                                   "melebihi total pesanan"},
            )
        total_with_tax = payload.credit_amount + finance_client.ppn(payload.credit_amount)
        if order.outstanding_amount is not None and total_with_tax > order.outstanding_amount:
            raise HTTPException(
                status_code=422,
                detail={"code": "CREDIT_NOTE_EXCEEDS_RECEIVABLE",
                        "message": f"Potongan + PPN ({total_with_tax}) melebihi sisa tagihan "
                                   f"({order.outstanding_amount}). Tidak ada refund tunai"},
            )
        complaint.decision = payload.decision.value
        complaint.credit_amount = payload.credit_amount
        error = _send_credit_note(complaint)
    else:
        complaint.decision = payload.decision.value
        complaint.credit_amount = None
        complaint.credit_issued_on = None

    if payload.note:
        stamp = f"[{local_now():%Y-%m-%d %H:%M}] {payload.note}"
        complaint.resolution_note = (
            f"{complaint.resolution_note}\n{stamp}" if complaint.resolution_note else stamp
        )
    db.commit()
    db.refresh(complaint)
    return _to_out(complaint, credit_note_error=error)


@router.post("/complaints/{complaint_id}/credit-note", response_model=ComplaintOut, tags=["Integrasi Keuangan"])
def resend_credit_note(complaint_id: int, db: Session = Depends(get_db)):
    """Kirim ulang credit note ke Keuangan jika sebelumnya gagal."""
    complaint = _get_complaint_or_404(db, complaint_id)
    if complaint.decision != ComplaintDecision.POTONGAN_HARGA.value:
        raise HTTPException(status_code=400, detail="Komplain ini tidak berkeputusan POTONGAN_HARGA")
    if complaint.credit_note_id:
        raise HTTPException(status_code=400, detail="Credit note sudah terbit di Keuangan")
    error = _send_credit_note(complaint)
    db.commit()
    db.refresh(complaint)
    if error:
        raise ExternalServiceError("FINANCE", error)
    return _to_out(complaint)
