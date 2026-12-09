"""Daftar nilai status yang baku.

Nilai (kode) memakai bahasa Inggris huruf besar agar seragam dengan modul lain.
Ubah di sini saja kalau kontrak API bersama menyepakati kode yang berbeda.
"""
from enum import Enum


class CustomerType(str, Enum):
    B2B = "B2B"
    DISTRIBUTOR = "DISTRIBUTOR"


class LeadStage(str, Enum):
    NEW = "NEW"                  # Baru
    NEGOTIATION = "NEGOTIATION"  # Negosiasi
    WON = "WON"                  # Deal
    LOST = "LOST"                # Gagal


class QuotationStatus(str, Enum):
    DRAFT = "DRAFT"        # Draft (satu-satunya status yang boleh diedit)
    SENT = "SENT"          # Terkirim
    APPROVED = "APPROVED"  # Disetujui
    REJECTED = "REJECTED"  # Ditolak


class SalesOrderStatus(str, Enum):
    DRAFT = "DRAFT"                  # Draft          -> diubah CRM
    CONFIRMED = "CONFIRMED"          # Confirmed      -> diubah CRM
    IN_PRODUCTION = "IN_PRODUCTION"  # Diproduksi     -> diubah SCM
    READY_TO_SHIP = "READY_TO_SHIP"  # Siap Kirim     -> diubah SCM
    SHIPPED = "SHIPPED"              # Dikirim        -> diubah SCM (memicu invoice)
    COMPLETED = "COMPLETED"          # Selesai        -> diubah Keuangan
    CANCELLED = "CANCELLED"          # Dibatalkan     -> diubah CRM (hanya tahap aman, tanpa DP/invoice/produksi)


class SourceModule(str, Enum):
    """Modul yang melakukan perubahan (dicatat di riwayat status)."""
    CRM = "CRM"
    SCM = "SCM"
    FINANCE = "FINANCE"
    HRM = "HRM"


class SyncStatus(str, Enum):
    SYNCED = "SYNCED"    # Semua data sudah terkirim ke modul lain
    PENDING = "PENDING"  # Ada pengiriman yang gagal, perlu dicoba ulang
    PENDING_APPROVAL = "PENDING_APPROVAL"  # menunggu keputusan approval Keuangan (202)
    APPROVED = "APPROVED"                  # approval Keuangan disetujui
    REJECTED = "REJECTED"                  # approval Keuangan ditolak


class ComplaintCategory(str, Enum):
    QUALITY = "QUALITY"    # Kualitas produk -> diteruskan ke SCM
    DELIVERY = "DELIVERY"  # Pengiriman
    SERVICE = "SERVICE"    # Pelayanan
    OTHER = "OTHER"


class ComplaintPriority(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class ComplaintStatus(str, Enum):
    OPEN = "OPEN"                          # Baru dibuat
    IN_PROGRESS = "IN_PROGRESS"            # Diproses
    REPLACEMENT_SENT = "REPLACEMENT_SENT"  # Penggantian Dikirim
    RESOLVED = "RESOLVED"                  # Selesai


class ComplaintDecision(str, Enum):
    """Keputusan penanganan komplain.
    POTONGAN_HARGA ditulis persis seperti di proposal Keuangan (bagian 2.7): keputusan ini
    memicu credit note ke Keuangan (POST /v1/credit-notes), tanpa refund tunai.
    DITOLAK / PENGGANTIAN / POTONGAN_HARGA = tiga keputusan SCM di kontrak bersama.
    LAINNYA dipakai untuk komplain non-kualitas."""
    DITOLAK = "DITOLAK"                # klaim ditolak
    PENGGANTIAN = "PENGGANTIAN"        # barang pengganti (ditangani SCM)
    POTONGAN_HARGA = "POTONGAN_HARGA"  # memotong piutang lewat credit note
    LAINNYA = "LAINNYA"
