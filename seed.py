"""Mengisi database dengan data contoh untuk pengembangan dan demo.

Pemakaian:
    python seed.py           -> isi data contoh (dilewati jika sudah ada data)
    python seed.py --reset   -> hapus semua tabel, buat ulang, lalu isi data contoh

Catatan: sales_id "EMP-005" .. "EMP-005" mengikuti kode karyawan di daftar sales
tiruan (mock HRM). Saat integrasi, sesuaikan dengan kode asli dari HRM.
"""
import sys

from app import models  # noqa: F401
from app.clock import utcnow
from app.database import Base, SessionLocal, engine
from app.migrate import ensure_columns, utc_normalize
from app.enums import CustomerType, LeadStage
from app.models import Contact, Customer, Lead


def reset_database():
    Base.metadata.drop_all(bind=engine)
    print("Semua tabel dihapus.")


def seed():
    Base.metadata.create_all(bind=engine)
    ensure_columns(engine)
    utc_normalize(engine)
    db = SessionLocal()
    try:
        if db.query(Customer).count() > 0:
            print("Data sudah ada, seed dilewati. Pakai --reset untuk mengulang.")
            return

        # --- Pelanggan + kontak PIC ---
        customers = [
            Customer(
                code="CUST-001",
                name="PT Maju Motor Sejahtera",
                customer_type=CustomerType.B2B,
                address="Jl. Rungkut Industri No. 12, Surabaya",
                phone="031-8410001",
                email="purchasing@majumotor.co.id",
                credit_limit=500_000_000,
                is_active=True,
                contacts=[
                    Contact(name="Rina Kartika", position="Purchasing Manager",
                            phone="0812-3000-1111", email="rina@majumotor.co.id",
                            is_primary=True),
                    Contact(name="Agus Salim", position="Staff Gudang",
                            phone="0812-3000-2222"),
                ],
            ),
            Customer(
                code="CUST-002",
                name="CV Sinar Jaya Sparepart",
                customer_type=CustomerType.DISTRIBUTOR,
                address="Jl. Kertajaya No. 45, Surabaya",
                phone="031-5020002",
                email="order@sinarjaya.com",
                credit_limit=200_000_000,
                is_active=True,
                contacts=[
                    Contact(name="Hendra Wijaya", position="Owner",
                            phone="0813-4000-3333", email="hendra@sinarjaya.com",
                            is_primary=True),
                ],
            ),
            Customer(
                code="CUST-003",
                name="PT Otomotif Nusantara",
                customer_type=CustomerType.B2B,
                address="Kawasan Industri Pulogadung, Jakarta",
                phone="021-4600003",
                email="procurement@otonusa.co.id",
                credit_limit=750_000_000,
                is_active=True,
                contacts=[
                    Contact(name="Dewi Lestari", position="Procurement Lead",
                            phone="0811-5000-4444", email="dewi@otonusa.co.id",
                            is_primary=True),
                ],
            ),
            # Pelanggan nonaktif: dipakai untuk menguji aturan
            # "tidak boleh dibuatkan quotation baru"
            Customer(
                code="CUST-004",
                name="UD Lama Bengkel",
                customer_type=CustomerType.DISTRIBUTOR,
                address="Jl. Diponegoro No. 7, Sidoarjo",
                phone="031-8900004",
                credit_limit=50_000_000,
                is_active=False,
                contacts=[
                    Contact(name="Pak Joko", position="Pemilik",
                            phone="0857-6000-5555", is_primary=True),
                ],
            ),
        ]
        db.add_all(customers)
        db.flush()  # agar customers[...].id terisi

        # --- Lead di berbagai tahap (untuk dashboard konversi) ---
        now = utcnow()
        leads = [
            Lead(company_name="PT Baru Teknik", contact_name="Fajar",
                 phone="0812-7000-0001", source="Pameran",
                 estimated_value=80_000_000, stage=LeadStage.NEW, sales_id="EMP-005"),
            Lead(company_name="CV Roda Mas", contact_name="Lina",
                 phone="0812-7000-0002", source="Referensi",
                 estimated_value=120_000_000, stage=LeadStage.NEGOTIATION, sales_id="EMP-006"),
            Lead(company_name="PT Maju Motor Sejahtera", contact_name="Rina Kartika",
                 source="Website", estimated_value=150_000_000,
                 stage=LeadStage.WON, sales_id="EMP-005",
                 customer_id=customers[0].id, closed_at=now),
            Lead(company_name="PT Gagal Deal", contact_name="Tono",
                 source="Telepon", estimated_value=60_000_000,
                 stage=LeadStage.LOST, sales_id="EMP-005", closed_at=now,
                 notes="Harga kompetitor lebih murah"),
        ]
        db.add_all(leads)

        db.commit()
        print(f"Seed selesai: {len(customers)} pelanggan, {len(leads)} lead.")
    finally:
        db.close()


if __name__ == "__main__":
    if "--reset" in sys.argv:
        reset_database()
    seed()
