"""Bentuk data (request & response) untuk Pelanggan dan Kontak.

Schema = "kontrak" JSON yang diterima dan dikirim API.
FastAPI otomatis menolak request yang tidak sesuai (error 422).
"""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.enums import CustomerType


# ---------------------------------------------------------------------------
# Kontak (PIC)
# ---------------------------------------------------------------------------
class ContactCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    position: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=100)
    is_primary: bool = False


class ContactUpdate(BaseModel):
    """Semua kolom opsional: kirim hanya yang mau diubah."""
    name: str | None = Field(default=None, min_length=1, max_length=100)
    position: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=100)
    is_primary: bool | None = None


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_id: int
    name: str
    position: str | None
    phone: str | None
    email: str | None
    is_primary: bool


# ---------------------------------------------------------------------------
# Pelanggan
# ---------------------------------------------------------------------------
class CustomerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    customer_type: CustomerType
    address: str | None = None
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=100)
    credit_limit: int = Field(default=0, ge=0, description="Dalam Rupiah")
    contacts: list[ContactCreate] = Field(default_factory=list)


class CustomerUpdate(BaseModel):
    """Kode pelanggan dan status aktif TIDAK diubah lewat sini.
    Status aktif punya endpoint sendiri: PATCH /customers/{id}/status
    """
    name: str | None = Field(default=None, min_length=1, max_length=150)
    customer_type: CustomerType | None = None
    address: str | None = None
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=100)
    credit_limit: int | None = Field(default=None, ge=0)


class CustomerStatusUpdate(BaseModel):
    is_active: bool


class CustomerSummary(BaseModel):
    """Versi ringkas untuk daftar pelanggan."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    customer_type: CustomerType
    phone: str | None
    email: str | None
    credit_limit: int
    is_active: bool
    currency: str = "IDR"

    @computed_field
    @property
    def credit_limit_minor(self) -> int:
        return self.credit_limit


class CustomerDetail(CustomerSummary):
    """Versi lengkap: dipakai halaman detail dan oleh modul lain
    (GET /v1/customers/{id})."""
    address: str | None
    contacts: list[ContactOut]
    created_at: datetime
    updated_at: datetime
