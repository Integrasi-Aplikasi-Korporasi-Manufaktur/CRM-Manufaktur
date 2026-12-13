"""Bentuk data untuk Sales Order."""
from datetime import date, datetime

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, computed_field, field_validator

from app.enums import SalesOrderStatus, SourceModule, SyncStatus
from app.ids import ExtId

# SCM memakai nama status sendiri (proposal SCM: MATERIAL_READY, PRODUCED, SHIPPED).
# Dipetakan ke status CRM agar kedua kosakata sama-sama diterima.
STATUS_ALIASES = {
    "MATERIAL_READY": SalesOrderStatus.IN_PRODUCTION.value,  # bahan siap -> produksi berjalan
    "PRODUCED": SalesOrderStatus.READY_TO_SHIP.value,        # produksi selesai -> siap kirim
}


def normalize_order_status(value):
    """Huruf besar + terjemahkan nama status SCM. Nilai lain dibiarkan
    (jika tidak dikenal, validasi enum yang menolaknya dengan 422)."""
    if isinstance(value, str):
        key = value.strip().upper()
        return STATUS_ALIASES.get(key, key)
    return value


class SalesOrderCreate(BaseModel):
    quotation_id: int
    # Termin pembayaran: Keuangan menghitung jatuh tempo = tanggal invoice + termin
    payment_term_days: int = Field(default=30, ge=0, le=365, description="Termin bayar (hari)")
    # Tanggal barang dibutuhkan (dikirim ke SCM). Kosong = hari ini + DEFAULT_LEAD_TIME_DAYS
    required_date: date | None = None


class AdvanceCreate(BaseModel):
    """Catat DP (uang muka) pelanggan untuk satu pesanan.
    Keuangan memakai kunci customer-advance:{sales_order_id}, jadi satu pesanan = satu DP."""
    amount: int | None = Field(
        default=None, gt=0,
        description="Nilai DP (Rp). Boleh dikosongkan untuk DP wajib: dihitung otomatis (30%)",
    )


class SalesOrderStatusUpdate(BaseModel):
    """Dipakai SCM dan Keuangan (wajib X-API-Key atau Bearer).

    SCM mengirim bentuk seperti di proposalnya:
        {"order_id": "ORD-001", "status": "SHIPPED", "shipped_qty": 100,
         "shipped_at": "2026-12-12", "shipment_no": "SHP-001"}
    Field tambahan (order_id, shipped_*, shipment_no) boleh ada atau tidak.
    """
    model_config = ConfigDict(extra="ignore")

    status: SalesOrderStatus
    note: str | None = None
    order_id: str | None = None
    shipped_qty: int | None = None
    shipped_at: str | None = None
    shipment_no: str | None = None

    @field_validator("status", mode="before")
    @classmethod
    def _normalize_status(cls, value):
        return normalize_order_status(value)


class InvoicePaymentCallback(BaseModel):
    """Callback status pembayaran invoice dari Keuangan
    (POST /api/v1/external/invoices/{invoice_no}/payment-callback).

    Kode Keuangan mengirim: invoice_no, sales_order_id, status (UNPAID/PARTIAL/PAID),
    paid_minor (nilai pembayaran INI, bukan total), outstanding_minor, currency."""
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    status: str = Field(description="UNPAID, PARTIAL, PAID, atau FAILED")
    sales_order_id: str | None = None
    paid_minor: int | None = Field(default=None, ge=0)
    outstanding_minor: int | None = Field(default=None, ge=0)
    currency: str | None = None
    paid_amount: int | None = Field(
        default=None, description="Total sudah dibayar (opsional)",
        validation_alias=AliasChoices("paid_amount", "paid_amount_minor", "amount_paid"),
    )
    paid_at: datetime | None = None
    invoice_id: str | None = None
    note: str | None = None

    @field_validator("sales_order_id", "invoice_id", mode="before")
    @classmethod
    def _text(cls, value):
        return None if value is None else str(value)

    @field_validator("status", mode="before")
    @classmethod
    def _upper(cls, value):
        if not isinstance(value, str):
            return value
        key = value.strip().upper()
        return {"ISSUED": "UNPAID", "PARTIALLY_PAID": "PARTIAL"}.get(key, key)

    @field_validator("status")
    @classmethod
    def _known(cls, value):
        if value not in {"UNPAID", "PARTIAL", "PAID", "FAILED"}:
            raise ValueError("status harus UNPAID, PARTIAL, PAID, atau FAILED")
        return value


class SalesOrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: ExtId
    product_name: str
    unit_price: int
    quantity: int
    discount_percent: int
    line_total: int


class StatusHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_status: SalesOrderStatus | None
    to_status: SalesOrderStatus
    changed_by: SourceModule
    note: str | None
    changed_at: datetime


class SalesOrderOut(BaseModel):
    """Dipakai daftar pesanan, termasuk item yang dibeli
    (GET /v1/sales-orders, juga untuk modul lain)."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_number: str
    quotation_id: int
    customer_id: int
    customer_name: str | None = None
    sales_id: ExtId
    sales_name: str | None = None
    status: SalesOrderStatus
    total_amount: int
    payment_term_days: int
    required_date: date | None
    production_request_id: str | None
    production_status: str | None
    shipment_no: str | None
    invoice_id: str | None
    invoice_number: str | None
    payment_status: str | None
    paid_amount: int
    paid_at: datetime | None
    advance_amount: int
    advance_reference: str | None
    advance_received_at: datetime | None
    dp_required: bool
    dp_pending: bool
    dp_amount_required: int
    invoice_total: int | None
    invoice_due_date: date | None
    outstanding_amount: int | None
    currency: str = "IDR"
    sync_status: SyncStatus
    finance_approval_id: str | None = None
    created_at: datetime
    confirmed_at: datetime | None
    completed_at: datetime | None
    items: list[SalesOrderItemOut]

    @computed_field
    @property
    def total_amount_minor(self) -> int:
        return self.total_amount

    @computed_field
    @property
    def approval_id(self) -> int | None:
        """Id antrean approval Keuangan saat sync_status PENDING_APPROVAL."""
        try:
            return int(self.finance_approval_id) if self.finance_approval_id else None
        except ValueError:
            return None


class SalesOrderDetail(SalesOrderOut):
    sync_error: str | None
    updated_at: datetime
    status_history: list[StatusHistoryOut]
