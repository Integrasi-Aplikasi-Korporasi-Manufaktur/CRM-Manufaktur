"""Bentuk data untuk Komplain Produk."""
from datetime import datetime

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from app.enums import ComplaintCategory, ComplaintDecision, ComplaintPriority, ComplaintStatus

# SCM memakai RECEIVED / INVESTIGATING / RESOLVED (proposal SCM). Dipetakan ke
# status CRM: RECEIVED = baru diterima SCM (CRM tetap OPEN), INVESTIGATING = IN_PROGRESS.
STATUS_ALIASES = {
    # Nama status di kontrak bersama
    "BARU": ComplaintStatus.OPEN.value,
    "DIPROSES": ComplaintStatus.IN_PROGRESS.value,
    "PENGGANTIAN_DIKIRIM": ComplaintStatus.REPLACEMENT_SENT.value,
    "SELESAI": ComplaintStatus.RESOLVED.value,
    "RECEIVED": ComplaintStatus.OPEN.value,
    "INVESTIGATING": ComplaintStatus.IN_PROGRESS.value,
}


def normalize_complaint_status(value):
    if isinstance(value, str):
        key = value.strip().upper()
        return STATUS_ALIASES.get(key, key)
    return value


class ComplaintCreate(BaseModel):
    sales_order_id: int
    category: ComplaintCategory
    priority: ComplaintPriority = ComplaintPriority.MEDIUM
    description: str = Field(min_length=5)
    lot_no: str | None = Field(default=None, max_length=50, description="Wajib untuk komplain QUALITY")


class ComplaintUpdate(BaseModel):
    """Dipakai staf CRM. Status komplain yang sudah diteruskan ke SCM
    tidak bisa diubah di sini (SCM yang memperbaruinya)."""
    priority: ComplaintPriority | None = None
    status: ComplaintStatus | None = None
    resolution_note: str | None = None


class ComplaintDecisionUpdate(BaseModel):
    """Keputusan penanganan komplain. POTONGAN_HARGA wajib menyertakan credit_amount
    dan memicu credit note ke Keuangan."""
    decision: ComplaintDecision
    credit_amount: int | None = Field(default=None, gt=0, description="Nilai potongan (Rp)")
    note: str | None = None


class ComplaintStatusCallback(BaseModel):
    """Dipakai SCM (wajib X-API-Key atau Bearer). Nama status SCM juga diterima."""
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    decision: ComplaintDecision | None = Field(
        default=None, validation_alias=AliasChoices("decision", "keputusan"),
        description="Hasil investigasi SCM: DITOLAK, PENGGANTIAN, atau POTONGAN_HARGA",
    )

    @field_validator("decision", mode="before")
    @classmethod
    def _upper_decision(cls, value):
        return value.strip().upper() if isinstance(value, str) else value

    status: ComplaintStatus
    note: str | None = Field(default=None, description="Catatan tindak lanjut")

    @field_validator("status", mode="before")
    @classmethod
    def _normalize_status(cls, value):
        return normalize_complaint_status(value)


class ComplaintOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    complaint_number: str
    sales_order_id: int
    order_number: str | None = None
    customer_id: int
    customer_name: str | None = None
    category: ComplaintCategory
    priority: ComplaintPriority
    status: ComplaintStatus
    description: str
    resolution_note: str | None
    forwarded_to_scm: bool
    scm_reference_id: str | None
    scm_status: str | None
    lot_no: str | None
    scm_decision: str | None
    decision: str | None
    credit_amount: int | None
    credit_note_id: str | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # Tidak disimpan di database: hanya muncul jika penerusan ke SCM barusan gagal
    forward_error: str | None = None
    # Hanya muncul jika credit note ke Keuangan barusan gagal
    credit_note_error: str | None = None
    sync_status: str | None = None
