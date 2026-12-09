"""Dashboard CRM dan data performa sales untuk HRM (perhitungan komisi).

Endpoint (semua diawali /v1):
    GET /dashboard/summary          ringkasan untuk halaman Dashboard
    GET /sales-performance          omzet + komisi per sales per bulan -> dipakai HRM
    GET /sales-commissions          nama lain endpoint di atas (sama persis)

Definisi angka (cantumkan di laporan):
    - total_sales  : jumlah nilai pesanan yang sudah CONFIRMED atau lebih,
                     berdasarkan tanggal konfirmasi.
    - total_paid   : jumlah nilai pesanan COMPLETED (lunas), berdasarkan tanggal lunas.
    - konversi lead: WON / (WON + LOST) x 100%. Lead yang masih NEW/NEGOTIATION
                     tidak dihitung karena belum ada hasil akhirnya.
    - komisi (HRM) : HRM menunggu "total komisi per karyawan per periode" dari CRM
                     (proposal HRM, Tabel 2.3). CRM mengirim omzet pesanan yang sudah
                     LUNAS dan total komisinya = omzet x COMMISSION_RATE_PERCENT.
                     Persentasenya ASUMSI SIMULASI (bawaan 1%) dan belum disepakati;
                     HRM tetap bisa memakai total_sales jika ingin menghitung sendiri.
                     sales_id = kode karyawan HRM (EMP-xxx).
"""
import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from app.clock import local_date, utc_day_bounds
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import config
from app.database import get_db
from app.enums import (
    ComplaintPriority, ComplaintStatus, LeadStage, QuotationStatus, SalesOrderStatus, SourceModule,
)
from app.models import Complaint, Customer, Lead, Quotation, SalesOrder
from app.schemas.report import (
    CommissionOrder,
    CommissionRow,
    DashboardSummary,
    HrmCommissionItem,
    HrmCommissionReport,
    LeadConversion,
    SalesPerformanceReport,
    SalesPerformanceRow,
    SalesWorkloadRow,
)
from app.security import get_calling_module
from app.services import finance_client, hrm_client
from app.services.http import check_mock_failure

router = APIRouter(tags=["Dashboard & Laporan"])


def _date_range(date_from: date | None, date_to: date | None):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=400, detail="date_from tidak boleh setelah date_to")
    # Batas hari mengikuti WIB (hari yang dilihat pengguna), disimpan sebagai UTC.
    start = utc_day_bounds(date_from)[0] if date_from else None
    end = utc_day_bounds(date_to)[1] if date_to else None

    def in_range(value: datetime | None) -> bool:
        if value is None:
            return False
        if value.tzinfo is None:  # data lama sebelum normalisasi UTC
            value = value.replace(tzinfo=timezone.utc)
        return (start is None or value >= start) and (end is None or value < end)

    return in_range


@router.get("/dashboard/summary", response_model=DashboardSummary)
def dashboard_summary(
    date_from: date | None = Query(default=None, description="YYYY-MM-DD"),
    date_to: date | None = Query(default=None, description="YYYY-MM-DD"),
    db: Session = Depends(get_db),
):
    """Ringkasan kinerja: penjualan, pesanan per status, komplain terbuka,
    penjualan per sales, dan konversi lead. Tanpa tanggal = semua data."""
    in_range = _date_range(date_from, date_to)
    names = hrm_client.get_sales_name_map()

    orders = db.query(SalesOrder).all()
    confirmed = [
        o for o in orders
        if o.status not in {SalesOrderStatus.DRAFT, SalesOrderStatus.CANCELLED} and in_range(o.confirmed_at)
    ]
    paid = [o for o in orders if o.status == SalesOrderStatus.COMPLETED and in_range(o.completed_at)]
    created = [o for o in orders if in_range(o.created_at)]

    orders_by_status = {s.value: 0 for s in SalesOrderStatus}
    for order in created:
        orders_by_status[order.status.value] += 1

    per_sales: dict[int, list[SalesOrder]] = defaultdict(list)
    for order in confirmed:
        per_sales[order.sales_id].append(order)
    sales_performance = sorted(
        (
            SalesPerformanceRow(
                sales_id=sales_id,
                sales_name=names.get(sales_id),
                order_count=len(items),
                total_sales=sum(o.total_amount for o in items),
            )
            for sales_id, items in per_sales.items()
        ),
        key=lambda row: row.total_sales,
        reverse=True,
    )

    open_complaints = db.query(Complaint).filter(Complaint.status != ComplaintStatus.RESOLVED).all()
    by_priority = {p.value: 0 for p in ComplaintPriority}
    for complaint in open_complaints:
        by_priority[complaint.priority.value] += 1

    leads = [lead for lead in db.query(Lead).all() if in_range(lead.created_at)]
    count = {stage: sum(1 for lead in leads if lead.stage == stage) for stage in LeadStage}
    closed = count[LeadStage.WON] + count[LeadStage.LOST]
    conversion = round(count[LeadStage.WON] / closed * 100, 1) if closed else 0.0

    return DashboardSummary(
        date_from=date_from,
        date_to=date_to,
        total_sales=sum(o.total_amount for o in confirmed),
        total_paid=sum(o.total_amount for o in paid),
        total_orders=len(created),
        orders_by_status=orders_by_status,
        open_complaints=len(open_complaints),
        open_complaints_by_priority=by_priority,
        sales_performance=sales_performance,
        lead_conversion=LeadConversion(
            total_leads=len(leads),
            new=count[LeadStage.NEW],
            negotiation=count[LeadStage.NEGOTIATION],
            won=count[LeadStage.WON],
            lost=count[LeadStage.LOST],
            conversion_rate=conversion,
        ),
    )


@router.get(
    "/sales-performance",
    response_model=SalesPerformanceReport,
    tags=["Integrasi HRM"],
)
@router.get(
    "/sales-commissions",
    response_model=SalesPerformanceReport,
    tags=["Integrasi HRM"],
)
def sales_performance(
    period: str = Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="Bulan, format YYYY-MM"),
    sales_id: str | None = None,
    db: Session = Depends(get_db),
):
    """Omzet dan komisi per sales dalam satu bulan, untuk perhitungan komisi oleh HRM.
    Hanya pesanan COMPLETED (sudah lunas) yang tanggal lunasnya ada di bulan tersebut.
    Sales dari HRM yang tidak punya penjualan tetap muncul dengan nilai 0."""
    year, month = map(int, period.split("-"))
    in_range = _date_range(date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1]))
    names = hrm_client.get_sales_name_map()
    rate = config.COMMISSION_RATE_PERCENT

    orders = [
        o for o in db.query(SalesOrder).filter(SalesOrder.status == SalesOrderStatus.COMPLETED).all()
        if in_range(o.completed_at)
    ]
    grouped: dict[int, list[SalesOrder]] = defaultdict(list)
    for order in orders:
        grouped[order.sales_id].append(order)

    sales_ids = set(names) | set(grouped)
    if sales_id is not None:
        sales_ids = {sales_id}

    rows = []
    for sid in sorted(sales_ids):
        items = sorted(grouped.get(sid, []), key=lambda o: o.completed_at)
        rows.append(
            CommissionRow(
                sales_id=sid,
                sales_name=names.get(sid),
                completed_orders=len(items),
                total_sales=sum(o.total_amount for o in items),
                commission_rate_percent=rate,
                commission_amount=round(sum(o.total_amount for o in items) * rate / 100),
                orders=[
                    CommissionOrder(
                        sales_order_id=o.id,
                        order_number=o.order_number,
                        customer_name=o.customer.name if o.customer else None,
                        total_amount=o.total_amount,
                        completed_at=o.completed_at,
                    )
                    for o in items
                ],
            )
        )

    return SalesPerformanceReport(
        period=period,
        basis="Pesanan berstatus COMPLETED (lunas) dengan tanggal lunas di periode ini",
        commission_rate_percent=rate,
        sales=rows,
    )


@router.get("/sales/komisi", response_model=HrmCommissionReport, tags=["Integrasi HRM"])
def hrm_commissions(
    periode: str = Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="Bulan, format YYYY-MM"),
    db: Session = Depends(get_db),
    caller: SourceModule = Depends(get_calling_module),
):
    """Diambil HRM untuk payroll (GET /v1/sales/komisi?periode=YYYY-MM, wajib token HRM).
    Angkanya sama dengan /sales-commissions, hanya nama field mengikuti kode HRM.
    Sales tanpa pesanan lunas di periode itu tidak dimasukkan."""
    if caller != SourceModule.HRM:
        raise HTTPException(status_code=403, detail="Hanya modul HRM yang boleh mengambil komisi")
    report = sales_performance(period=periode, sales_id=None, db=db)
    return HrmCommissionReport(
        periode=periode,
        items=[
            HrmCommissionItem(
                kode_karyawan=str(row.sales_id), nama=row.sales_name,
                total_komisi=row.commission_amount, jumlah_deal=row.completed_orders,
            )
            for row in report.sales if row.completed_orders
        ],
    )


def _mock_aging(db: Session, as_of: date) -> dict:
    """Aging tiruan dari pesanan yang sudah diinvoice (hanya untuk mode mock)."""
    buckets = ("0-30", "31-60", "61-90", ">90")
    totals = dict.fromkeys(buckets, 0)
    customers: dict[str, dict] = {}
    for order in db.query(SalesOrder).filter(SalesOrder.outstanding_amount > 0).all():
        due = order.invoice_due_date or as_of
        days = (as_of - due).days
        bucket = "0-30" if days <= 30 else "31-60" if days <= 60 else "61-90" if days <= 90 else ">90"
        row = customers.setdefault(order.customer.code, {
            "customer_id": order.customer.code, "buckets_minor": dict.fromkeys(buckets, 0),
            "overdue_minor": 0, "outstanding_minor": 0,
        })
        row["buckets_minor"][bucket] += order.outstanding_amount
        row["outstanding_minor"] += order.outstanding_amount
        totals[bucket] += order.outstanding_amount
        if due < as_of:
            row["overdue_minor"] += order.outstanding_amount
    return {"as_of": as_of.isoformat(), "buckets_minor": totals, "customers": list(customers.values())}


@router.get("/finance/aging", tags=["Integrasi Keuangan"])
def finance_aging(as_of: date | None = None, customer_id: int | None = None,
                  db: Session = Depends(get_db)):
    """Umur piutang per pelanggan, dibaca dari Keuangan (GET /v1/reports/aging)."""
    day = as_of or local_date()
    if config.USE_MOCK_SERVICES:
        check_mock_failure("FINANCE")
        data = _mock_aging(db, day)
    else:
        data = finance_client.get_aging(day.isoformat())
    names = {c.code: c.name for c in db.query(Customer).all()}
    rows = [{**row, "customer_name": names.get(row.get("customer_id"))} for row in data.get("customers", [])]
    if customer_id is not None:
        customer = db.get(Customer, customer_id)
        if customer is None:
            raise HTTPException(status_code=404, detail=f"Pelanggan dengan id {customer_id} tidak ditemukan")
        rows = [row for row in rows if row.get("customer_id") == customer.code]
    return {**data, "customers": rows, "currency": "IDR"}


@router.get("/sales-workload", response_model=list[SalesWorkloadRow])
def sales_workload(db: Session = Depends(get_db)):
    """Berapa yang sedang ditangani tiap sales, sebagai bahan pertimbangan pembagian lead."""
    names = hrm_client.get_sales_name_map()
    quotations = db.query(Quotation).all()
    orders = db.query(SalesOrder).all()
    ordered = {o.quotation_id for o in orders}
    quoted_leads = {q.lead_id for q in quotations if q.lead_id}
    quoted_customers = {q.customer_id for q in quotations}

    work = defaultdict(lambda: {"customers": set(), "open_leads": 0, "pending_quotations": 0, "open_orders": 0})

    def add(sales_id, company: str, kind: str):
        row = work[str(sales_id)]
        row["customers"].add(company.strip().lower())
        row[kind] += 1

    for lead in db.query(Lead).all():
        waiting_quotation = (
            lead.stage == LeadStage.WON and lead.id not in quoted_leads
            and lead.customer_id not in quoted_customers
        )
        if lead.stage in {LeadStage.NEW, LeadStage.NEGOTIATION} or waiting_quotation:
            add(lead.sales_id, lead.company_name, "open_leads")
    for q in quotations:
        if q.status in {QuotationStatus.DRAFT, QuotationStatus.SENT} or (
            q.status == QuotationStatus.APPROVED and q.id not in ordered
        ):
            add(q.sales_id, q.customer.name, "pending_quotations")
    for order in orders:
        if order.status not in {SalesOrderStatus.COMPLETED, SalesOrderStatus.CANCELLED}:
            add(order.sales_id, order.customer.name, "open_orders")

    rows = [
        SalesWorkloadRow(
            sales_id=sid, sales_name=names.get(sid),
            active_customers=len(work[sid]["customers"]) if sid in work else 0,
            **{k: (work[sid][k] if sid in work else 0) for k in ("open_leads", "pending_quotations", "open_orders")},
        )
        for sid in set(names) | set(work)
    ]
    return sorted(rows, key=lambda r: (-r.active_customers, r.sales_id))
