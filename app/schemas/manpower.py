"""Bentuk data untuk Permintaan Tenaga Kerja ke HRM."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ManpowerCreate(BaseModel):
    """Isi permintaan menurut proposal HRM (2.4.1): posisi, departemen, jumlah orang,
    dan estimasi gaji."""
    position: str = Field(min_length=2, max_length=100, description="Posisi yang dibutuhkan")
    department: str = Field(default="Sales", min_length=2, max_length=100)
    quantity: int = Field(gt=0, le=100, description="Jumlah orang")
    estimated_salary: int = Field(gt=0, description="Estimasi gaji per orang per bulan (Rp)")
    reason: str = Field(default="Permintaan tenaga kerja dari CRM", min_length=3)
    requested_by: str | None = Field(default=None, max_length=100, description="Nama peminta di CRM")
    period: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
                               description="Bulan kebutuhan YYYY-MM. Kosong = bulan ini")


class ManpowerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    request_code: str
    position: str
    department: str
    quantity: int
    estimated_salary: int
    total_monthly_cost: int = 0   # jumlah orang x estimasi gaji (dinilai Keuangan per bulan)
    reason: str | None
    requested_by: str | None
    period: str | None
    sent_to_hrm: bool
    hrm_reference_id: str | None
    hrm_status: str | None        # BELUM_CEK / OPEN / REJECTED / CLOSED (dari HRM)
    finance_reference: str | None
    created_at: datetime
    updated_at: datetime
    # Tidak disimpan: hanya muncul jika pengiriman ke HRM barusan gagal
    send_error: str | None = None


class ManpowerStatusCallback(BaseModel):
    """Dikirim HRM (wajib token HRM). Boleh "status" saja, atau pasangan
    finance_budget_status + hiring_status seperti nama kolom HRM."""
    model_config = ConfigDict(extra="ignore")

    status: str | None = None
    finance_budget_status: str | None = None
    hiring_status: str | None = None
    finance_reference: str | None = None

    @field_validator("status", "finance_budget_status", "hiring_status", mode="before")
    @classmethod
    def _upper(cls, value):
        return value.strip().upper() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _has_status(self):
        if not (self.status or self.finance_budget_status or self.hiring_status):
            raise ValueError("isi status, atau finance_budget_status / hiring_status")
        return self
