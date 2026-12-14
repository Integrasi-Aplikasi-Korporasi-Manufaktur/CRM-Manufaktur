"""Sembilan tabel database CRM (sesuai Subbab 2.5 proposal).

Perubahan integrasi: sales_id (kode HRM, mis. "EMP-001") dan product_id (kode SCM,
mis. "OIL-001") disimpan sebagai TEKS, karena kelompok lain memakai kode, bukan angka.

Catatan:
- Uang disimpan sebagai Integer dalam Rupiah (tanpa sen) agar tidak ada
  masalah pembulatan desimal di SQLite.
- Kolom *_id yang merujuk modul lain (sales_id, product_id,
  production_request_id, invoice_id) BUKAN foreign key, karena datanya ada
  di database modul lain. CRM hanya menyimpan ID-nya.
"""
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime as _DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app import config
from app.clock import utcnow
from app.database import Base

class UTCDateTime(TypeDecorator):
    """Simpan waktu sebagai UTC berzona, baca kembali sebagai datetime aware.

    SQLite tidak punya tipe zona waktu: driver-nya membuang offset sehingga nilai
    kembali naive. Tipe ini menulis teks ISO berakhiran "+00:00" (lebar tetap,
    jadi urutan dan perbandingan rentang tetap benar) lalu memulihkan zona saat dibaca.
    """

    # Teks, bukan DATETIME: driver SQLite membuang offset zona dari datetime.
    impl = String(32)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f+00:00")

    def process_result_value(self, value, dialect):
        if value is None or isinstance(value, datetime):
            return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)
        return datetime.fromisoformat(value)


DateTime = UTCDateTime()
from app.enums import (
    ComplaintCategory,
    ComplaintPriority,
    ComplaintStatus,
    CustomerType,
    LeadStage,
    QuotationStatus,
    SalesOrderStatus,
    SourceModule,
    SyncStatus,
)


def _enum(enum_cls):
    """Simpan enum sebagai teks biasa (VARCHAR), bukan tipe enum database."""
    return SAEnum(enum_cls, native_enum=False, length=30, validate_strings=True)


class TimestampMixin:
    # Diisi Python dalam UTC berzona, bukan SQLite (func.now() tanpa zona), agar
    # kolom lain seperti confirmed_at/completed_at punya bentuk yang sama.
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


# ---------------------------------------------------------------------------
# 1. customers
# ---------------------------------------------------------------------------
class Customer(TimestampMixin, Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(150))
    customer_type: Mapped[CustomerType] = mapped_column(_enum(CustomerType))
    address: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(100))
    credit_limit: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    contacts: Mapped[list["Contact"]] = relationship(
        back_populates="customer", cascade="all, delete-orphan"
    )
    quotations: Mapped[list["Quotation"]] = relationship(back_populates="customer")
    sales_orders: Mapped[list["SalesOrder"]] = relationship(back_populates="customer")


# ---------------------------------------------------------------------------
# 2. contacts (PIC pelanggan)
# ---------------------------------------------------------------------------
class Contact(TimestampMixin, Base):
    __tablename__ = "contacts"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    position: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(100))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)

    customer: Mapped["Customer"] = relationship(back_populates="contacts")


# ---------------------------------------------------------------------------
# 3. leads (calon pelanggan / opportunity)
# ---------------------------------------------------------------------------
class Lead(TimestampMixin, Base):
    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_name: Mapped[str] = mapped_column(String(150))
    contact_name: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(100))
    source: Mapped[str | None] = mapped_column(String(50))  # pameran, referensi, dll.
    estimated_value: Mapped[int] = mapped_column(Integer, default=0)
    stage: Mapped[LeadStage] = mapped_column(_enum(LeadStage), default=LeadStage.NEW)
    sales_id: Mapped[str] = mapped_column(String(30), index=True)  # kode karyawan dari HRM
    notes: Mapped[str | None] = mapped_column(Text)
    # Terisi ketika lead Deal lalu dikonversi menjadi pelanggan
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)


# ---------------------------------------------------------------------------
# 4. quotations
# ---------------------------------------------------------------------------
class Quotation(TimestampMixin, Base):
    __tablename__ = "quotations"

    id: Mapped[int] = mapped_column(primary_key=True)
    quotation_number: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id"))
    sales_id: Mapped[str] = mapped_column(String(30), index=True)  # kode karyawan dari HRM
    status: Mapped[QuotationStatus] = mapped_column(
        _enum(QuotationStatus), default=QuotationStatus.DRAFT
    )
    valid_until: Mapped[date | None] = mapped_column(Date)
    subtotal: Mapped[int] = mapped_column(Integer, default=0)
    discount_total: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str | None] = mapped_column(Text)

    customer: Mapped["Customer"] = relationship(back_populates="quotations")
    items: Mapped[list["QuotationItem"]] = relationship(
        back_populates="quotation", cascade="all, delete-orphan"
    )


# ---------------------------------------------------------------------------
# 5. quotation_items
# ---------------------------------------------------------------------------
class QuotationItem(Base):
    __tablename__ = "quotation_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    quotation_id: Mapped[int] = mapped_column(
        ForeignKey("quotations.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[str] = mapped_column(String(40))  # kode produk dari SCM
    # Salinan nama & harga saat quotation dibuat, agar tidak ikut berubah
    # ketika harga master di SCM diperbarui
    product_name: Mapped[str] = mapped_column(String(150))
    unit_price: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)
    discount_percent: Mapped[int] = mapped_column(Integer, default=0)  # 0-100
    line_total: Mapped[int] = mapped_column(Integer)

    quotation: Mapped["Quotation"] = relationship(back_populates="items")


# ---------------------------------------------------------------------------
# 6. sales_orders
# ---------------------------------------------------------------------------
class SalesOrder(TimestampMixin, Base):
    __tablename__ = "sales_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_number: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    # unique: satu quotation hanya boleh menjadi satu sales order
    quotation_id: Mapped[int] = mapped_column(ForeignKey("quotations.id"), unique=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    sales_id: Mapped[str] = mapped_column(String(30), index=True)  # kode HRM, untuk dashboard & komisi
    status: Mapped[SalesOrderStatus] = mapped_column(
        _enum(SalesOrderStatus), default=SalesOrderStatus.DRAFT, index=True
    )
    total_amount: Mapped[int] = mapped_column(Integer, default=0)

    # Referensi ke modul lain
    production_request_id: Mapped[str | None] = mapped_column(String(50))  # dari SCM
    invoice_id: Mapped[str | None] = mapped_column(String(50))             # dari Keuangan
    invoice_number: Mapped[str | None] = mapped_column(String(50), index=True)  # nomor invoice (dipakai callback Keuangan)

    # Kebutuhan kontrak Keuangan & SCM
    payment_term_days: Mapped[int] = mapped_column(Integer, default=30)  # termin -> jatuh tempo invoice
    required_date: Mapped[date | None] = mapped_column(Date)             # tanggal kebutuhan barang (ke SCM)
    production_status: Mapped[str | None] = mapped_column(String(30))    # status mentah dari SCM (MATERIAL_READY/PRODUCED/SHIPPED)
    shipment_no: Mapped[str | None] = mapped_column(String(50))          # nomor pengiriman dari SCM
    payment_status: Mapped[str | None] = mapped_column(String(20))       # UNPAID/PARTIAL/PAID/FAILED dari Keuangan
    invoice_date: Mapped[date | None] = mapped_column(Date)              # ditetapkan sekali agar retry sama persis
    invoice_due_date: Mapped[date | None] = mapped_column(Date)
    invoice_total: Mapped[int | None] = mapped_column(Integer)           # termasuk PPN, dari Keuangan
    outstanding_amount: Mapped[int | None] = mapped_column(Integer)      # sisa tagihan terakhir dari Keuangan
    paid_amount: Mapped[int] = mapped_column(Integer, default=0)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime)

    # DP (uang muka) dari pelanggan. Keuangan mencatatnya sebagai liabilitas lewat
    # POST /v1/customer-advances (kunci customer-advance:{sales_order_id}) lalu
    # memotongnya dari piutang saat invoice terbit.
    advance_amount: Mapped[int] = mapped_column(Integer, default=0)
    advance_reference: Mapped[str | None] = mapped_column(String(50))  # id DP di Keuangan
    finance_approval_id: Mapped[str | None] = mapped_column(String(50))
    advance_refund_requested_on: Mapped[date | None] = mapped_column(Date)
    advance_received_at: Mapped[datetime | None] = mapped_column(DateTime)
    # DP wajib untuk pelanggan baru atau pesanan > DP_THRESHOLD_AMOUNT
    dp_required: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")

    # Penanda sinkronisasi (Subbab 2.6 poin 3)
    sync_status: Mapped[SyncStatus] = mapped_column(
        _enum(SyncStatus), default=SyncStatus.SYNCED
    )
    sync_error: Mapped[str | None] = mapped_column(Text)

    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)

    customer: Mapped["Customer"] = relationship(back_populates="sales_orders")
    items: Mapped[list["SalesOrderItem"]] = relationship(
        back_populates="sales_order", cascade="all, delete-orphan"
    )
    status_history: Mapped[list["SalesOrderStatusHistory"]] = relationship(
        back_populates="sales_order",
        cascade="all, delete-orphan",
        order_by="SalesOrderStatusHistory.id",
    )
    complaints: Mapped[list["Complaint"]] = relationship(back_populates="sales_order")
    credit_checks: Mapped[list["CreditCheck"]] = relationship(cascade="all, delete-orphan")

    @property
    def dp_amount_required(self) -> int:
        """Nominal DP wajib (0 jika pesanan ini tidak wajib DP)."""
        if not self.dp_required:
            return 0
        return (self.total_amount * config.DP_PERCENT + 99) // 100

    @property
    def dp_pending(self) -> bool:
        """True = produksi belum boleh dimulai karena DP wajib belum tercatat di Keuangan."""
        return bool(self.dp_required) and not self.advance_reference


# ---------------------------------------------------------------------------
# 7. sales_order_items
# ---------------------------------------------------------------------------
class SalesOrderItem(Base):
    __tablename__ = "sales_order_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    sales_order_id: Mapped[int] = mapped_column(
        ForeignKey("sales_orders.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[str] = mapped_column(String(40))  # kode produk dari SCM
    product_name: Mapped[str] = mapped_column(String(150))
    unit_price: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)
    discount_percent: Mapped[int] = mapped_column(Integer, default=0)
    line_total: Mapped[int] = mapped_column(Integer)

    sales_order: Mapped["SalesOrder"] = relationship(back_populates="items")


# ---------------------------------------------------------------------------
# 8. sales_order_status_history (jejak audit integrasi)
# ---------------------------------------------------------------------------
class SalesOrderStatusHistory(Base):
    __tablename__ = "sales_order_status_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    sales_order_id: Mapped[int] = mapped_column(
        ForeignKey("sales_orders.id", ondelete="CASCADE"), index=True
    )
    from_status: Mapped[SalesOrderStatus | None] = mapped_column(_enum(SalesOrderStatus))
    to_status: Mapped[SalesOrderStatus] = mapped_column(_enum(SalesOrderStatus))
    changed_by: Mapped[SourceModule] = mapped_column(_enum(SourceModule))
    note: Mapped[str | None] = mapped_column(Text)
    changed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    sales_order: Mapped["SalesOrder"] = relationship(back_populates="status_history")


# ---------------------------------------------------------------------------
# 9. complaints
# ---------------------------------------------------------------------------
class Complaint(TimestampMixin, Base):
    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_number: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    sales_order_id: Mapped[int] = mapped_column(ForeignKey("sales_orders.id"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    category: Mapped[ComplaintCategory] = mapped_column(_enum(ComplaintCategory))
    priority: Mapped[ComplaintPriority] = mapped_column(
        _enum(ComplaintPriority), default=ComplaintPriority.MEDIUM
    )
    status: Mapped[ComplaintStatus] = mapped_column(
        _enum(ComplaintStatus), default=ComplaintStatus.OPEN, index=True
    )
    description: Mapped[str] = mapped_column(Text)
    resolution_note: Mapped[str | None] = mapped_column(Text)  # catatan tindak lanjut
    # Untuk komplain kualitas yang diteruskan ke SCM
    forwarded_to_scm: Mapped[bool] = mapped_column(Boolean, default=False)
    scm_reference_id: Mapped[str | None] = mapped_column(String(50))
    scm_status: Mapped[str | None] = mapped_column(String(30))  # status mentah dari SCM (RECEIVED/INVESTIGATING/RESOLVED)
    lot_no: Mapped[str | None] = mapped_column(String(50))     # wajib untuk komplain kualitas
    scm_decision: Mapped[str | None] = mapped_column(String(30))  # DITOLAK / PENGGANTIAN / POTONGAN_HARGA dari SCM
    credit_issued_on: Mapped[date | None] = mapped_column(Date)
    # Keputusan penanganan. POTONGAN_HARGA -> credit note ke Keuangan (kunci credit-note:{id})
    decision: Mapped[str | None] = mapped_column(String(30))
    credit_amount: Mapped[int | None] = mapped_column(Integer)
    credit_note_id: Mapped[str | None] = mapped_column(String(50))  # id credit note di Keuangan
    finance_approval_id: Mapped[str | None] = mapped_column(String(50))
    sync_status: Mapped[SyncStatus] = mapped_column(_enum(SyncStatus), default=SyncStatus.SYNCED)
    sync_error: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)

    sales_order: Mapped["SalesOrder"] = relationship(back_populates="complaints")


# ---------------------------------------------------------------------------
# 10. manpower_requests (permintaan tenaga kerja ke HRM)
#
# Proposal HRM (bagian 2.4.1): kebutuhan tenaga kerja boleh datang dari SCM atau CRM.
# Isinya posisi, departemen, jumlah orang, dan estimasi gaji. HRM menyimpannya dengan
# status anggaran BELUM_CEK, meminta persetujuan anggaran ke Keuangan, lalu lowongan
# dibuka (OPEN) atau anggaran ditolak (REJECTED). Peminta membaca hasilnya lewat API.
# ---------------------------------------------------------------------------
class ManpowerRequest(TimestampMixin, Base):
    __tablename__ = "manpower_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_code: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    position: Mapped[str] = mapped_column(String(100))
    department: Mapped[str] = mapped_column(String(100))
    quantity: Mapped[int] = mapped_column(Integer)
    estimated_salary: Mapped[int] = mapped_column(Integer)  # per orang per bulan (Rp)
    reason: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[str | None] = mapped_column(String(100))
    period: Mapped[str | None] = mapped_column(String(7))  # YYYY-MM, wajib di HRM

    sent_to_hrm: Mapped[bool] = mapped_column(Boolean, default=False)
    hrm_reference_id: Mapped[str | None] = mapped_column(String(50))
    hrm_status: Mapped[str | None] = mapped_column(String(30))        # BELUM_CEK / OPEN / REJECTED / CLOSED
    finance_reference: Mapped[str | None] = mapped_column(String(50))  # nomor referensi anggaran (Keuangan via HRM)


class PartnerIdempotency(Base):
    """Bukan tabel bisnis proposal (Subbab 2.5): menyimpan respons Idempotency-Key
    callback mitra agar request ulang (timeout) tidak diproses dua kali."""
    __tablename__ = "partner_idempotency"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    payload_hash: Mapped[str] = mapped_column(Text)
    status_code: Mapped[int] = mapped_column(Integer)
    response_json: Mapped[str] = mapped_column(Text)


# ---------------------------------------------------------------------------
# 11-13. Tabel referensi dokumen Keuangan (kontrak bersama, butir C11).
# CRM hanya menyimpan referensi; invoice dan pembayaran tetap milik Keuangan.
# ---------------------------------------------------------------------------
class CreditCheck(Base):
    __tablename__ = "credit_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    sales_order_id: Mapped[int] = mapped_column(
        ForeignKey("sales_orders.id", ondelete="CASCADE"), index=True
    )
    stage: Mapped[str] = mapped_column(String(10))        # CONFIRM atau INVOICE
    decision: Mapped[str] = mapped_column(String(10))     # APPROVED atau REJECTED
    credit_limit: Mapped[int] = mapped_column(Integer)
    order_amount: Mapped[int] = mapped_column(Integer)
    remaining_limit: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CustomerAdvance(Base):
    __tablename__ = "customer_advances"

    id: Mapped[int] = mapped_column(primary_key=True)
    sales_order_id: Mapped[int] = mapped_column(ForeignKey("sales_orders.id"), unique=True)
    amount: Mapped[int] = mapped_column(Integer)
    received_on: Mapped[date] = mapped_column(Date)
    finance_advance_id: Mapped[str] = mapped_column(String(50))


class CreditNote(Base):
    __tablename__ = "credit_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), unique=True)
    amount: Mapped[int] = mapped_column(Integer)            # sebelum PPN
    total_amount: Mapped[int | None] = mapped_column(Integer)  # setelah PPN, dari Keuangan
    issued_on: Mapped[date] = mapped_column(Date)
    finance_credit_note_id: Mapped[str] = mapped_column(String(50))


class OAuthClient(Base):
    """Client OAuth mitra; secret hanya disimpan sebagai hash scrypt."""
    __tablename__ = "oauth_clients"
    client_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    secret_hash: Mapped[str] = mapped_column(String(300), nullable=False)
    scopes: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    module: Mapped[str] = mapped_column(String(20), nullable=False)


class OAuthToken(Base):
    """Token opaque yang diterbitkan; hanya hash SHA-256 yang disimpan."""
    __tablename__ = "oauth_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AppSetting(Base):
    """Pengaturan instance yang bertahan selama database hidup.

    Dipakai untuk token instance pada nomor dokumen: reset database menghasilkan token
    baru sehingga ID lintas divisi tidak dipakai ulang.
    """

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
