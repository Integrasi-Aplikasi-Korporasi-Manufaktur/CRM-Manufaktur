"""Bentuk data untuk Lead & Opportunity."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.ids import ExtId

from app.enums import CustomerType, LeadStage


class SalesEmployee(BaseModel):
    """Data sales dari HRM (dipakai untuk dropdown di frontend)."""
    id: ExtId
    name: str
    email: str | None = None
    is_active: bool = True


class LeadCreate(BaseModel):
    company_name: str = Field(min_length=1, max_length=150)
    contact_name: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=100)
    source: str | None = Field(default=None, max_length=50)
    estimated_value: int = Field(default=0, ge=0)
    sales_id: ExtId = Field(description="ID karyawan sales dari HRM")
    notes: str | None = None


class LeadUpdate(BaseModel):
    """Ubah data lead. Tahap (stage) diubah lewat PATCH /leads/{id}/stage."""
    company_name: str | None = Field(default=None, min_length=1, max_length=150)
    contact_name: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=100)
    source: str | None = Field(default=None, max_length=50)
    estimated_value: int | None = Field(default=None, ge=0)
    sales_id: ExtId | None = None
    notes: str | None = None


class LeadStageUpdate(BaseModel):
    stage: LeadStage
    notes: str | None = Field(default=None, description="Misal alasan gagal")


class LeadConvert(BaseModel):
    """Konversi lead yang Deal menjadi pelanggan.

    Pilih salah satu:
    - isi existing_customer_id  -> hubungkan ke pelanggan yang sudah ada
    - isi customer_type (+ data lain) -> buat pelanggan baru dari data lead
    """
    existing_customer_id: int | None = None
    customer_type: CustomerType | None = None
    address: str | None = None
    credit_limit: int = Field(default=0, ge=0)


class LeadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_name: str
    contact_name: str | None
    phone: str | None
    email: str | None
    source: str | None
    estimated_value: int
    stage: LeadStage
    sales_id: ExtId
    sales_name: str | None = None  # diisi dari HRM
    notes: str | None
    customer_id: int | None
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime
