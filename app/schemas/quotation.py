"""Bentuk data untuk Produk (dari SCM) dan Quotation."""
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.ids import ExtId

from app.enums import QuotationStatus


class Product(BaseModel):
    """Data produk dari SCM (untuk dropdown & info harga di frontend)."""
    id: ExtId
    sku: str | None = None
    name: str
    specification: str | None = None
    unit: str | None = None
    price: int
    stock: int | None = None
    is_active: bool = True


class QuotationItemIn(BaseModel):
    """Hanya produk dan jumlah. Nama & harga diambil dari SCM, diskon dihitung Keuangan,
    sehingga tidak bisa dimanipulasi dari frontend."""
    product_id: ExtId
    quantity: int = Field(gt=0)


class QuotationCreate(BaseModel):
    customer_id: int
    sales_id: ExtId
    lead_id: int | None = None
    valid_until: date | None = None
    notes: str | None = None
    items: list[QuotationItemIn] = Field(min_length=1)


class QuotationUpdate(BaseModel):
    """Hanya boleh saat status DRAFT. Jika items dikirim,
    seluruh item lama diganti dengan daftar baru."""
    sales_id: ExtId | None = None
    valid_until: date | None = None
    notes: str | None = None
    items: list[QuotationItemIn] | None = Field(default=None, min_length=1)


class QuotationStatusUpdate(BaseModel):
    status: QuotationStatus
    notes: str | None = None


class QuotationItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: ExtId
    product_name: str
    unit_price: int
    quantity: int
    discount_percent: int
    line_total: int


class QuotationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    quotation_number: str
    customer_id: int
    customer_name: str | None = None
    sales_id: ExtId
    sales_name: str | None = None
    status: QuotationStatus
    total: int
    valid_until: date | None
    created_at: datetime


class QuotationDetail(QuotationSummary):
    lead_id: int | None
    subtotal: int
    discount_total: int
    notes: str | None
    updated_at: datetime
    items: list[QuotationItemOut]


class QuotationPreviewIn(BaseModel):
    customer_id: int
    items: list[QuotationItemIn] = Field(min_length=1)


class QuotationPreviewItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: ExtId
    product_name: str
    unit_price: int
    quantity: int
    discount_percent: int
    line_total: int


class QuotationPreview(BaseModel):
    items: list[QuotationPreviewItem]
    subtotal: int
    discount_total: int
    total: int
    discount_source: str  # KEUANGAN / BELUM_TERSEDIA / CONTOH_MOCK
