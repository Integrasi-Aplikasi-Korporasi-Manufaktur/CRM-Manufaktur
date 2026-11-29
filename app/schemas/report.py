"""Bentuk data untuk Dashboard dan laporan performa sales (untuk HRM)."""
from datetime import date, datetime

from pydantic import BaseModel

from app.ids import ExtId


class SalesPerformanceRow(BaseModel):
    sales_id: ExtId
    sales_name: str | None
    order_count: int
    total_sales: int


class LeadConversion(BaseModel):
    total_leads: int
    new: int
    negotiation: int
    won: int
    lost: int
    conversion_rate: float  # persen: won / (won + lost) * 100


class DashboardSummary(BaseModel):
    date_from: date | None
    date_to: date | None
    total_sales: int            # nilai pesanan yang sudah CONFIRMED atau lebih (dikonfirmasi dalam periode)
    total_paid: int             # nilai pesanan COMPLETED / lunas (lunas dalam periode)
    total_orders: int           # jumlah pesanan dibuat dalam periode
    orders_by_status: dict[str, int]
    open_complaints: int        # komplain yang belum RESOLVED (saat ini)
    open_complaints_by_priority: dict[str, int]
    sales_performance: list[SalesPerformanceRow]
    lead_conversion: LeadConversion


class CommissionOrder(BaseModel):
    sales_order_id: int
    order_number: str
    customer_name: str | None
    total_amount: int
    completed_at: datetime | None


class CommissionRow(BaseModel):
    sales_id: ExtId            # kode karyawan HRM (EMP-xxx)
    sales_name: str | None
    completed_orders: int
    total_sales: int           # omzet pesanan lunas
    commission_rate_percent: float
    commission_amount: int     # total komisi = total_sales x persentase (asumsi simulasi)
    orders: list[CommissionOrder]


class SalesPerformanceReport(BaseModel):
    period: str
    basis: str
    commission_rate_percent: float
    sales: list[CommissionRow]


class HrmCommissionItem(BaseModel):
    """Nama field mengikuti yang diminta kode HRM."""
    kode_karyawan: str
    nama: str | None
    total_komisi: int
    jumlah_deal: int


class HrmCommissionReport(BaseModel):
    periode: str
    currency: str = "IDR"
    items: list[HrmCommissionItem]


class SalesWorkloadRow(BaseModel):
    sales_id: ExtId
    sales_name: str | None
    active_customers: int     # perusahaan unik yang masih ditangani
    open_leads: int           # Baru/Negosiasi, atau Deal yang belum dibuatkan quotation
    pending_quotations: int   # Draft/Terkirim, atau Disetujui yang belum jadi sales order
    open_orders: int          # pesanan yang belum Selesai
