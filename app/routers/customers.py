"""API Pelanggan & Kontak.

Endpoint (semua diawali /v1):
    GET    /customers                          daftar pelanggan (+ filter)
    POST   /customers                          tambah pelanggan (+ kontak)
    GET    /customers/{id}                     detail pelanggan  <- dipakai modul lain
    PUT    /customers/{id}                     ubah data pelanggan
    PATCH  /customers/{id}/status              aktifkan / nonaktifkan
    GET    /customers/{id}/contacts            daftar kontak
    POST   /customers/{id}/contacts            tambah kontak
    PUT    /customers/{id}/contacts/{cid}      ubah kontak
    DELETE /customers/{id}/contacts/{cid}      hapus kontak

Pelanggan sengaja TIDAK bisa dihapus, karena datanya dirujuk oleh quotation,
pesanan, dan invoice. Gunakan nonaktifkan sebagai gantinya.
"""
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.enums import CustomerType, SourceModule
from app.models import Contact, Customer
from app.security import get_calling_module
from app.schemas.customer import (
    ContactCreate,
    ContactOut,
    ContactUpdate,
    CustomerCreate,
    CustomerDetail,
    CustomerStatusUpdate,
    CustomerSummary,
    CustomerUpdate,
)

router = APIRouter(prefix="/customers", tags=["Pelanggan & Kontak"])
# GET /customers/{id} tanpa /v1, ditulis kontrak untuk Keuangan
compat_router = APIRouter(tags=["Kompatibilitas kontrak modul lain"])


# ---------------------------------------------------------------------------
# Fungsi bantu
# ---------------------------------------------------------------------------
def get_customer_or_404(db: Session, customer_id: int) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Pelanggan dengan id {customer_id} tidak ditemukan",
        )
    return customer


def _get_contact_or_404(customer: Customer, contact_id: int) -> Contact:
    for contact in customer.contacts:
        if contact.id == contact_id:
            return contact
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Kontak dengan id {contact_id} tidak ditemukan pada pelanggan ini",
    )


def generate_customer_code(db: Session) -> str:
    """Buat kode berurutan: CUST-001, CUST-002, ..."""
    last = db.query(Customer).order_by(Customer.id.desc()).first()
    number = (last.id + 1) if last else 1
    code = f"CUST-{number:03d}"
    # Jaga-jaga jika kode sudah terpakai
    while db.query(Customer).filter(Customer.code == code).first():
        number += 1
        code = f"CUST-{number:03d}"
    return code


def _set_as_only_primary(customer: Customer, primary: Contact) -> None:
    """Satu pelanggan hanya boleh punya satu kontak utama."""
    for contact in customer.contacts:
        contact.is_primary = contact is primary


# ---------------------------------------------------------------------------
# Pelanggan
# ---------------------------------------------------------------------------
@router.get("", response_model=list[CustomerSummary])
def list_customers(
    search: str | None = None,
    is_active: bool | None = None,
    customer_type: CustomerType | None = None,
    db: Session = Depends(get_db),
):
    """Daftar pelanggan. Filter opsional: cari nama/kode, status aktif, jenis."""
    query = db.query(Customer)
    if search:
        pattern = f"%{search}%"
        query = query.filter(or_(Customer.name.ilike(pattern), Customer.code.ilike(pattern)))
    if is_active is not None:
        query = query.filter(Customer.is_active == is_active)
    if customer_type is not None:
        query = query.filter(Customer.customer_type == customer_type)
    return query.order_by(Customer.name).all()


@router.post("", response_model=CustomerDetail, status_code=status.HTTP_201_CREATED)
def create_customer(payload: CustomerCreate, db: Session = Depends(get_db)):
    """Tambah pelanggan baru, boleh sekalian dengan daftar kontaknya."""
    data = payload.model_dump(exclude={"contacts"})
    customer = Customer(**data, code=generate_customer_code(db), is_active=True)

    for contact_data in payload.contacts:
        customer.contacts.append(Contact(**contact_data.model_dump()))

    # Pastikan tepat satu kontak utama (jika ada kontak)
    if customer.contacts:
        primary = next((c for c in customer.contacts if c.is_primary), customer.contacts[0])
        _set_as_only_primary(customer, primary)

    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer


@router.get("/{customer_id}", response_model=CustomerDetail)
def get_customer(customer_id: int, db: Session = Depends(get_db)):
    """Detail pelanggan lengkap dengan limit kredit dan kontak.
    Endpoint ini juga dipakai modul Keuangan/SCM."""
    return get_customer_or_404(db, customer_id)


@router.put("/{customer_id}", response_model=CustomerDetail)
def update_customer(
    customer_id: int, payload: CustomerUpdate, db: Session = Depends(get_db)
):
    """Ubah data pelanggan. Kirim hanya kolom yang ingin diubah."""
    customer = get_customer_or_404(db, customer_id)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=400, detail="Tidak ada data yang diubah")
    for field, value in changes.items():
        if value is None and field in {"name", "customer_type", "credit_limit"}:
            raise HTTPException(status_code=400, detail=f"Kolom {field} tidak boleh kosong")
        setattr(customer, field, value)
    db.commit()
    db.refresh(customer)
    return customer


@router.patch("/{customer_id}/status", response_model=CustomerDetail)
def update_customer_status(
    customer_id: int, payload: CustomerStatusUpdate, db: Session = Depends(get_db)
):
    """Aktifkan atau nonaktifkan pelanggan.
    Pelanggan nonaktif tidak bisa dibuatkan quotation baru."""
    customer = get_customer_or_404(db, customer_id)
    customer.is_active = payload.is_active
    db.commit()
    db.refresh(customer)
    return customer


# ---------------------------------------------------------------------------
# Kontak
# ---------------------------------------------------------------------------
@router.get("/{customer_id}/contacts", response_model=list[ContactOut])
def list_contacts(customer_id: int, db: Session = Depends(get_db)):
    customer = get_customer_or_404(db, customer_id)
    return sorted(customer.contacts, key=lambda c: (not c.is_primary, c.id))


@router.post(
    "/{customer_id}/contacts",
    response_model=ContactOut,
    status_code=status.HTTP_201_CREATED,
)
def add_contact(customer_id: int, payload: ContactCreate, db: Session = Depends(get_db)):
    customer = get_customer_or_404(db, customer_id)
    contact = Contact(**payload.model_dump())
    customer.contacts.append(contact)
    # Kontak pertama otomatis jadi kontak utama
    if contact.is_primary or len(customer.contacts) == 1:
        _set_as_only_primary(customer, contact)
    db.commit()
    db.refresh(contact)
    return contact


@router.put("/{customer_id}/contacts/{contact_id}", response_model=ContactOut)
def update_contact(
    customer_id: int,
    contact_id: int,
    payload: ContactUpdate,
    db: Session = Depends(get_db),
):
    customer = get_customer_or_404(db, customer_id)
    contact = _get_contact_or_404(customer, contact_id)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=400, detail="Tidak ada data yang diubah")

    if changes.get("name", "") is None:
        raise HTTPException(status_code=400, detail="Nama kontak tidak boleh kosong")

    make_primary = changes.pop("is_primary", None)
    for field, value in changes.items():
        setattr(contact, field, value)

    if make_primary is True:
        _set_as_only_primary(customer, contact)
    elif make_primary is False and contact.is_primary:
        raise HTTPException(
            status_code=400,
            detail="Tidak bisa melepas kontak utama. Jadikan kontak lain sebagai utama terlebih dahulu",
        )

    db.commit()
    db.refresh(contact)
    return contact


@router.delete(
    "/{customer_id}/contacts/{contact_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_contact(customer_id: int, contact_id: int, db: Session = Depends(get_db)):
    customer = get_customer_or_404(db, customer_id)
    contact = _get_contact_or_404(customer, contact_id)
    was_primary = contact.is_primary
    customer.contacts.remove(contact)  # delete-orphan -> baris ikut terhapus

    # Jika kontak utama dihapus, kontak tersisa yang paling lama jadi utama
    if was_primary and customer.contacts:
        _set_as_only_primary(customer, min(customer.contacts, key=lambda c: c.id))

    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@compat_router.get("/customers/{customer_ref}", response_model=CustomerDetail)
def get_customer_for_partner(
    customer_ref: str,
    db: Session = Depends(get_db),
    caller: SourceModule = Depends(get_calling_module),
):
    """{customer_ref} boleh kode pelanggan (CUST-001, yang dikirim CRM ke Keuangan) atau id angka.
    Alamat tanpa /v1 milik kontrak mitra: wajib Bearer token OAuth (401 tanpa token)."""
    customer = db.query(Customer).filter(Customer.code == customer_ref).first()
    if customer is None and customer_ref.isdigit():
        customer = db.get(Customer, int(customer_ref))
    if customer is None:
        raise HTTPException(status_code=404, detail=f"Pelanggan '{customer_ref}' tidak ditemukan")
    return customer
