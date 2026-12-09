"""API Permintaan Tenaga Kerja ke HRM.

Proposal HRM (bagian 2.4.1): "Kebutuhan tenaga kerja berasal dari SCM atau CRM. Kedua sistem
tersebut mengirim permintaan tenaga kerja (manpower request) ke HRM melalui API, berisi posisi,
departemen, jumlah orang, dan estimasi gaji. HRM menyimpan permintaan dengan status anggaran
BELUM_CEK, lalu meminta persetujuan anggaran ke sistem Keuangan. Jika anggaran disetujui,
lowongan dibuka dengan status OPEN. Jika ditolak, status anggaran menjadi REJECTED dan peminta
dapat melihatnya melalui API."

Endpoint (semua diawali /v1), dipakai frontend CRM:
    GET   /manpower-requests               daftar permintaan (+ filter)
    POST  /manpower-requests               buat permintaan, otomatis dikirim ke HRM
    GET   /manpower-requests/{id}          detail
    POST  /manpower-requests/{id}/send     kirim ulang jika sebelumnya gagal
    POST  /manpower-requests/{id}/sync-hrm baca hasil persetujuan anggaran dari HRM

CRM memanggil HRM:  POST {HRM_BASE_URL}{HRM_MANPOWER_PATH}  dan  GET .../{id}
HRM belum menulis nama endpoint ini; HRM_MANPOWER_PATH bisa diubah di .env.

Penanganan gangguan: jika HRM tidak bisa dihubungi, permintaan tetap tersimpan
(sent_to_hrm = false, send_error terisi) lalu dikirim ulang lewat /send. X-Request-ID dan
Idempotency-Key yang sama dipakai di setiap percobaan agar tidak membuat permintaan ganda.
"""
from datetime import datetime

from app.clock import local_date
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.instance import instance_token
from app.enums import SourceModule
from app.models import ManpowerRequest
from app.schemas.manpower import ManpowerCreate, ManpowerOut, ManpowerStatusCallback
from app.security import get_calling_module, replay_idempotent, store_idempotent
from app.services import hrm_client
from app.services.errors import ExternalServiceError

router = APIRouter(tags=["Permintaan Tenaga Kerja (HRM)"])


def _get_or_404(db: Session, request_id: int) -> ManpowerRequest:
    item = db.get(ManpowerRequest, request_id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Permintaan tenaga kerja dengan id {request_id} tidak ditemukan")
    return item


def _generate_code(db: Session) -> str:
    """Format: MR-CRM-202611-ABCDEF-0001 (token instance + nomor urut per bulan)."""
    prefix = f"MR-CRM-{local_date():%Y%m}-{instance_token(db)}-"
    seq = db.query(ManpowerRequest).filter(ManpowerRequest.request_code.like(f"{prefix}%")).count() + 1
    code = f"{prefix}{seq:04d}"
    while db.query(ManpowerRequest).filter(ManpowerRequest.request_code == code).first():
        seq += 1
        code = f"{prefix}{seq:04d}"
    return code


def _to_out(item: ManpowerRequest, send_error: str | None = None) -> ManpowerOut:
    out = ManpowerOut.model_validate(item)
    out.total_monthly_cost = item.quantity * item.estimated_salary
    out.send_error = send_error
    return out


def _send_to_hrm(item: ManpowerRequest) -> str | None:
    """Kirim ke HRM. Mengembalikan pesan error atau None."""
    payload = {
        "request_code": item.request_code,
        "position": item.position,
        "department": item.department,
        "quantity": item.quantity,
        "estimated_salary": item.estimated_salary,
        "reason": item.reason if item.reason and len(item.reason) >= 3 else "Permintaan tenaga kerja dari CRM",
        "period": item.period or f"{item.created_at:%Y-%m}",
    }
    try:
        result = hrm_client.create_manpower_request(payload, request_id=f"manpower-request:{item.request_code}")
    except ExternalServiceError as exc:
        return f"Pengiriman ke HRM gagal: {exc.upstream_code or exc.reason}. Coba lagi lewat POST /manpower-requests/{item.id}/send"
    ref = result.get("manpower_request_id")
    if not ref:
        return "Pengiriman ke HRM: respons tidak berisi id permintaan"
    item.sent_to_hrm = True
    item.hrm_reference_id = str(ref)
    item.hrm_status = result.get("status") or "BELUM_CEK"
    item.finance_reference = result.get("finance_reference")
    return None


@router.get("/manpower-requests", response_model=list[ManpowerOut])
def list_manpower_requests(
    hrm_status: str | None = Query(default=None, description="BELUM_CEK, OPEN, REJECTED, atau CLOSED"),
    sent_to_hrm: bool | None = None,
    db: Session = Depends(get_db),
):
    query = db.query(ManpowerRequest)
    if hrm_status is not None:
        query = query.filter(ManpowerRequest.hrm_status == hrm_status.upper())
    if sent_to_hrm is not None:
        query = query.filter(ManpowerRequest.sent_to_hrm == sent_to_hrm)
    return [_to_out(i) for i in query.order_by(ManpowerRequest.id.desc()).all()]


@router.post("/manpower-requests", response_model=ManpowerOut, status_code=status.HTTP_201_CREATED)
def create_manpower_request(payload: ManpowerCreate, db: Session = Depends(get_db)):
    """Buat permintaan tenaga kerja lalu langsung kirim ke HRM.
    Jika HRM gagal dihubungi, permintaan tetap tersimpan dan send_error terisi."""
    item = ManpowerRequest(
        request_code=_generate_code(db),
        position=payload.position.strip(),
        department=payload.department.strip(),
        quantity=payload.quantity,
        estimated_salary=payload.estimated_salary,
        reason=payload.reason,
        requested_by=payload.requested_by,
        period=payload.period or f"{local_date():%Y-%m}",
        sent_to_hrm=False,
    )
    db.add(item)
    db.commit()
    db.refresh(item)

    error = _send_to_hrm(item)
    db.commit()
    db.refresh(item)
    return _to_out(item, error)


@router.get("/manpower-requests/{request_id}", response_model=ManpowerOut)
def get_manpower_request(request_id: int, db: Session = Depends(get_db)):
    return _to_out(_get_or_404(db, request_id))


@router.post("/manpower-requests/{request_id}/send", response_model=ManpowerOut)
def resend_manpower_request(request_id: int, db: Session = Depends(get_db)):
    """Kirim ulang ke HRM jika pengiriman sebelumnya gagal."""
    item = _get_or_404(db, request_id)
    if item.sent_to_hrm:
        raise HTTPException(status_code=422, detail={"code": "MANPOWER_ALREADY_SENT",
                                                    "message": "Permintaan ini sudah terkirim ke HRM"})
    error = _send_to_hrm(item)
    db.commit()
    db.refresh(item)
    if error:
        raise ExternalServiceError("HRM", error)
    return _to_out(item)


@router.post("/manpower-requests/{request_id}/sync-hrm", response_model=ManpowerOut)
def sync_manpower_status(request_id: int, db: Session = Depends(get_db)):
    """Baca hasil persetujuan anggaran dari HRM (BELUM_CEK -> OPEN atau REJECTED).
    HRM tidak memanggil balik CRM; proposal HRM menyatakan peminta membacanya lewat API."""
    item = _get_or_404(db, request_id)
    if not item.sent_to_hrm or not item.hrm_reference_id:
        raise HTTPException(status_code=422, detail={"code": "MANPOWER_NOT_SENT",
                                                    "message": "Permintaan ini belum terkirim ke HRM"})

    data = hrm_client.get_manpower_request(item.hrm_reference_id)  # 503 jika HRM mati
    if data is None:
        raise HTTPException(status_code=404, detail="HRM tidak mengenal permintaan ini")
    if data.get("status"):
        item.hrm_status = data["status"]
    if data.get("finance_reference"):
        item.finance_reference = str(data["finance_reference"])
    db.commit()
    db.refresh(item)
    return _to_out(item)


@router.patch("/manpower-requests/{ref}/status", response_model=ManpowerOut, tags=["Integrasi HRM"])
def update_status_by_hrm(
    ref: str,
    payload: ManpowerStatusCallback,
    request: Request,
    db: Session = Depends(get_db),
    caller: SourceModule = Depends(get_calling_module),
):
    """Callback dari HRM saat status anggaran/lowongan berubah.
    {ref} = request_code HRM (yang dikembalikan saat CRM mengirim) atau kode CRM (MR-CRM-...).
    Idempotency-Key (opsional): key sama + payload sama -> respons tersimpan,
    key sama + payload beda -> 409 IDEMPOTENCY_CONFLICT."""
    if caller != SourceModule.HRM:
        raise HTTPException(status_code=403, detail="Hanya modul HRM yang boleh mengirim status permintaan")
    idem_key = request.headers.get("Idempotency-Key")
    cached = replay_idempotent(db, idem_key, payload.model_dump(mode="json"))
    if cached is not None:
        return cached
    item = (
        db.query(ManpowerRequest)
        .filter((ManpowerRequest.hrm_reference_id == ref) | (ManpowerRequest.request_code == ref))
        .first()
    )
    if item is None:
        raise HTTPException(status_code=404, detail=f"Permintaan tenaga kerja '{ref}' tidak ditemukan")
    item.hrm_status = payload.status or hrm_client.combine_manpower_status(payload.model_dump())
    if payload.finance_reference:
        item.finance_reference = payload.finance_reference
    db.commit()
    db.refresh(item)
    body = _to_out(item).model_dump(mode="json")
    store_idempotent(db, idem_key, payload.model_dump(mode="json"), body)
    db.commit()
    return body
