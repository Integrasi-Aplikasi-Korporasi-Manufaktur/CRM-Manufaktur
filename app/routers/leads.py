"""API Lead & Opportunity + daftar sales dari HRM.

Endpoint (semua diawali /v1):
    GET    /sales-staff                daftar sales dari HRM (untuk dropdown)
    GET    /leads                      daftar lead (+ filter)
    POST   /leads                      tambah lead
    GET    /leads/{id}                 detail lead
    PUT    /leads/{id}                 ubah data lead (hanya jika belum ditutup)
    PATCH  /leads/{id}/stage           pindah tahap
    POST   /leads/{id}/convert         ubah lead Deal menjadi pelanggan

Alur tahap (Subbab 2.2 proposal):
    NEW (Baru) -> NEGOTIATION (Negosiasi) -> WON (Deal) / LOST (Gagal)
    NEW juga boleh langsung LOST (calon pelanggan mundur di awal).
    WON dan LOST adalah tahap akhir: tidak bisa diubah lagi.
"""
from datetime import datetime

from app.clock import utcnow
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.enums import LeadStage
from app.models import Contact, Customer, Lead
from app.routers.customers import generate_customer_code, get_customer_or_404
from app.schemas.customer import CustomerDetail
from app.schemas.lead import (
    LeadConvert,
    LeadCreate,
    LeadOut,
    LeadStageUpdate,
    LeadUpdate,
    SalesEmployee,
)
from app.services import hrm_client

router = APIRouter(tags=["Lead & Opportunity"])

ALLOWED_TRANSITIONS: dict[LeadStage, set[LeadStage]] = {
    LeadStage.NEW: {LeadStage.NEGOTIATION, LeadStage.LOST},
    LeadStage.NEGOTIATION: {LeadStage.WON, LeadStage.LOST},
    LeadStage.WON: set(),
    LeadStage.LOST: set(),
}
CLOSED_STAGES = {LeadStage.WON, LeadStage.LOST}


# ---------------------------------------------------------------------------
# Fungsi bantu
# ---------------------------------------------------------------------------
def _get_lead_or_404(db: Session, lead_id: int) -> Lead:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail=f"Lead dengan id {lead_id} tidak ditemukan")
    return lead


def ensure_sales_exists(sales_id: str) -> None:
    sales = hrm_client.get_sales_by_id(sales_id)
    if sales is None:
        raise HTTPException(
            status_code=400,
            detail=f"Sales dengan id {sales_id} tidak terdaftar di HRM",
        )
    if not sales.get("is_active", True):
        raise HTTPException(status_code=400, detail=f"Sales dengan id {sales_id} sudah tidak aktif")


def _to_out(lead: Lead, sales_names: dict[str, str]) -> LeadOut:
    out = LeadOut.model_validate(lead)
    out.sales_name = sales_names.get(lead.sales_id)
    return out


# ---------------------------------------------------------------------------
# Sales (dari HRM)
# ---------------------------------------------------------------------------
@router.get("/sales-staff", response_model=list[SalesEmployee], tags=["Integrasi HRM"])
def list_sales_staff():
    """Daftar karyawan sales dari HRM (GET /employees?role=sales).
    Frontend memakai ini untuk dropdown 'Sales penanggung jawab'."""
    return hrm_client.get_sales_employees()


# ---------------------------------------------------------------------------
# Lead
# ---------------------------------------------------------------------------
@router.get("/leads", response_model=list[LeadOut])
def list_leads(
    stage: LeadStage | None = None,
    sales_id: str | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
):
    """Daftar lead. Filter opsional: tahap, sales, cari nama perusahaan/kontak."""
    query = db.query(Lead)
    if stage is not None:
        query = query.filter(Lead.stage == stage)
    if sales_id is not None:
        query = query.filter(Lead.sales_id == sales_id)
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(Lead.company_name.ilike(pattern), Lead.contact_name.ilike(pattern))
        )
    leads = query.order_by(Lead.created_at.desc(), Lead.id.desc()).all()
    names = hrm_client.get_sales_name_map()
    return [_to_out(lead, names) for lead in leads]


@router.post("/leads", response_model=LeadOut, status_code=status.HTTP_201_CREATED)
def create_lead(payload: LeadCreate, db: Session = Depends(get_db)):
    """Tambah lead baru. Tahap awal selalu NEW (Baru)."""
    ensure_sales_exists(payload.sales_id)
    lead = Lead(**payload.model_dump(), stage=LeadStage.NEW)
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return _to_out(lead, hrm_client.get_sales_name_map())


@router.get("/leads/{lead_id}", response_model=LeadOut)
def get_lead(lead_id: int, db: Session = Depends(get_db)):
    lead = _get_lead_or_404(db, lead_id)
    return _to_out(lead, hrm_client.get_sales_name_map())


@router.put("/leads/{lead_id}", response_model=LeadOut)
def update_lead(lead_id: int, payload: LeadUpdate, db: Session = Depends(get_db)):
    """Ubah data lead. Lead yang sudah Deal/Gagal tidak bisa diubah."""
    lead = _get_lead_or_404(db, lead_id)
    if lead.stage in CLOSED_STAGES:
        raise HTTPException(
            status_code=400,
            detail=f"Lead sudah ditutup ({lead.stage.value}), data tidak bisa diubah",
        )
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=400, detail="Tidak ada data yang diubah")
    for field in ("company_name", "estimated_value", "sales_id"):
        if field in changes and changes[field] is None:
            raise HTTPException(status_code=400, detail=f"Kolom {field} tidak boleh kosong")
    if "sales_id" in changes:
        ensure_sales_exists(changes["sales_id"])

    for field, value in changes.items():
        setattr(lead, field, value)
    db.commit()
    db.refresh(lead)
    return _to_out(lead, hrm_client.get_sales_name_map())


@router.patch("/leads/{lead_id}/stage", response_model=LeadOut)
def update_lead_stage(lead_id: int, payload: LeadStageUpdate, db: Session = Depends(get_db)):
    """Pindah tahap lead sesuai alur: NEW -> NEGOTIATION -> WON/LOST."""
    lead = _get_lead_or_404(db, lead_id)
    current, target = lead.stage, payload.stage

    if target == current:
        raise HTTPException(status_code=400, detail=f"Lead sudah berada di tahap {current.value}")
    if target not in ALLOWED_TRANSITIONS[current]:
        allowed = ", ".join(s.value for s in ALLOWED_TRANSITIONS[current]) or "tidak ada (tahap akhir)"
        raise HTTPException(
            status_code=400,
            detail=f"Tidak bisa pindah dari {current.value} ke {target.value}. "
                   f"Tahap berikutnya yang diizinkan: {allowed}",
        )

    lead.stage = target
    if target in CLOSED_STAGES:
        lead.closed_at = utcnow()
    if payload.notes:
        lead.notes = f"{lead.notes}\n{payload.notes}" if lead.notes else payload.notes

    db.commit()
    db.refresh(lead)
    return _to_out(lead, hrm_client.get_sales_name_map())


@router.post("/leads/{lead_id}/convert", response_model=CustomerDetail)
def convert_lead(lead_id: int, payload: LeadConvert, db: Session = Depends(get_db)):
    """Ubah lead berstatus WON (Deal) menjadi pelanggan, supaya bisa dibuatkan quotation.

    - Isi existing_customer_id untuk menghubungkan ke pelanggan yang sudah ada.
    - Atau isi customer_type untuk membuat pelanggan baru dari data lead
      (nama perusahaan, telepon, email; kontak lead menjadi kontak utama).
    """
    lead = _get_lead_or_404(db, lead_id)
    if lead.stage != LeadStage.WON:
        raise HTTPException(
            status_code=400,
            detail="Hanya lead dengan tahap WON (Deal) yang bisa dikonversi menjadi pelanggan",
        )
    if lead.customer_id is not None:
        raise HTTPException(
            status_code=400,
            detail=f"Lead ini sudah terhubung ke pelanggan id {lead.customer_id}",
        )

    if payload.existing_customer_id is not None:
        customer = get_customer_or_404(db, payload.existing_customer_id)
        if not customer.is_active:
            raise HTTPException(status_code=400, detail="Pelanggan tujuan berstatus nonaktif")
    else:
        if payload.customer_type is None:
            raise HTTPException(
                status_code=400,
                detail="Isi existing_customer_id, atau customer_type untuk membuat pelanggan baru",
            )
        customer = Customer(
            code=generate_customer_code(db),
            name=lead.company_name,
            customer_type=payload.customer_type,
            address=payload.address,
            phone=lead.phone,
            email=lead.email,
            credit_limit=payload.credit_limit,
            is_active=True,
        )
        if lead.contact_name:
            customer.contacts.append(
                Contact(name=lead.contact_name, phone=lead.phone, email=lead.email, is_primary=True)
            )
        db.add(customer)
        db.flush()  # agar customer.id terisi

    lead.customer_id = customer.id
    db.commit()
    db.refresh(customer)
    return customer
