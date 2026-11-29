"""Pengaturan aplikasi, dibaca dari file .env."""
import os
import re

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./crm.db")

FRONTEND_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGINS", "http://localhost:5500,http://127.0.0.1:5500,http://localhost:5173,http://localhost:3000"
    ).split(",")
    if origin.strip()
]

# Pola alamat frontend yang juga diizinkan (default: semua alamat GitHub Codespaces)
FRONTEND_ORIGIN_REGEX = os.getenv("FRONTEND_ORIGIN_REGEX", r"https://.*\.app\.github\.dev") or None

# ---------------------------------------------------------------------------
# Mode mock
# ---------------------------------------------------------------------------
# Bawaan: integrasi asli. Isi true hanya untuk latihan tanpa modul lain.
USE_MOCK_SERVICES = os.getenv("USE_MOCK_SERVICES", "false").lower() == "true"

# Untuk menguji penanganan gangguan: modul yang disimulasikan "mati"
# saat mode mock. Contoh: MOCK_FAIL_MODULES=FINANCE,SCM
MOCK_FAIL_MODULES = {
    m.strip().upper() for m in os.getenv("MOCK_FAIL_MODULES", "").split(",") if m.strip()
}

# ---------------------------------------------------------------------------
# Alamat modul lain (dipakai saat USE_MOCK_SERVICES=false)
#
# Kontrak kelompok lain menaruh endpoint di bawah prefix modulnya sendiri:
#   SCM      : <host>/v1/scm   (GET /products, POST /production-requests, ...)
#   HRM      : <host>/v1/hrm   (atau sesuai kesepakatan)
#   Keuangan : <host>/v1       (POST /credit-checks, POST /invoices, ...)
# Jadi isi BASE_URL sampai prefix tersebut.
# ---------------------------------------------------------------------------


def _base_url(prefix: str, suffix: str) -> str:
    """Cukup isi <MODUL>_NGROK_URL (link ngrok saja), akhiran path ditambahkan otomatis.
    <MODUL>_BASE_URL dipakai jika diisi (menang atas link ngrok)."""
    full = os.getenv(f"{prefix}_BASE_URL", "").strip().rstrip("/")
    if full:
        return full
    link = os.getenv(f"{prefix}_NGROK_URL", "").strip().rstrip("/")
    return f"{link}{suffix}" if link else ""


HRM_BASE_URL = _base_url("HRM", "/api/v1/external")
SCM_BASE_URL = _base_url("SCM", "/v1/scm")
FINANCE_BASE_URL = _base_url("FINANCE", "/v1")

# Endpoint hitung diskon di Keuangan BELUM ADA di kode mereka. Kosong = diskon 0%.
# Setelah Keuangan membuatnya, isi path-nya (usulan: /discounts/calculate).
FINANCE_DISCOUNT_PATH = os.getenv("FINANCE_DISCOUNT_PATH", "").strip()

# Path daftar karyawan di HRM. HRM belum menetapkan nama endpoint-nya,
# jadi dibuat bisa diubah tanpa menyentuh kode.
HRM_EMPLOYEES_PATH = os.getenv("HRM_EMPLOYEES_PATH", "/employees")

# Path permintaan tenaga kerja di HRM. Proposal HRM menyebut SCM/CRM mengirimnya lewat API
# tanpa menulis nama endpoint; SCM mengusulkan POST /v1/hrm/manpower-requests.
HRM_MANPOWER_PATH = os.getenv("HRM_MANPOWER_PATH", "/manpower-requests")

# ---------------------------------------------------------------------------
# Autentikasi MASUK (modul lain memanggil CRM)
#
# Modul lain mengirim kuncinya lewat salah satu header:
#     X-API-Key: <kunci>            atau      Authorization: Bearer <kunci>
# CRM menentukan "siapa yang memanggil" dari kunci ini, BUKAN dari isi body.
# ---------------------------------------------------------------------------
def _dev_default(value: str) -> str:
    """Kunci contoh hanya berlaku di mode mock. Di integrasi asli kunci WAJIB diisi di .env."""
    return value if USE_MOCK_SERVICES else ""


INCOMING_API_KEYS = {
    "SCM": os.getenv("CRM_KEY_FOR_SCM") or _dev_default("scm-dev-key"),
    "FINANCE": os.getenv("CRM_KEY_FOR_FINANCE") or _dev_default("finance-dev-key"),
    "HRM": os.getenv("CRM_KEY_FOR_HRM") or _dev_default("hrm-dev-key"),
}

# ---------------------------------------------------------------------------
# Autentikasi KELUAR (CRM memanggil modul lain)
#
# Tiap modul punya satu mode:
#   apikey : header X-API-Key: <..._API_KEY>                         (bawaan)
#   bearer : header Authorization: Bearer <..._API_KEY>              (token tetap/demo)
#   oauth  : tukar CLIENT_ID + CLIENT_SECRET di TOKEN_URL (OAuth 2.0 client
#            credentials) menjadi Bearer token, lalu dipakai otomatis.
#            Ini yang dipakai Keuangan (POST /oauth/token).
# ---------------------------------------------------------------------------


def _root_of(base_url: str) -> str:
    """http://host:8000/v1/scm        -> http://host:8000
    http://host:8000/api/v1/external -> http://host:8000   (HRM)"""
    return re.sub(r"(/api)?/v1(/.*)?$", "", base_url)


def _outgoing(prefix: str, base_url: str, default_mode: str = "apikey") -> dict:
    return {
        "mode": os.getenv(f"{prefix}_AUTH_MODE", default_mode).strip().lower(),
        "api_key": os.getenv(f"{prefix}_API_KEY", ""),
        "client_id": os.getenv(f"{prefix}_CLIENT_ID", ""),
        "client_secret": os.getenv(f"{prefix}_CLIENT_SECRET", ""),
        "token_url": os.getenv(f"{prefix}_TOKEN_URL", "") or (
            f"{_root_of(base_url)}/oauth/token" if base_url else ""
        ),
    }


OUTGOING_AUTH = {
    "HRM": _outgoing("HRM", HRM_BASE_URL),
    "SCM": _outgoing("SCM", SCM_BASE_URL),
    "FINANCE": _outgoing("FINANCE", FINANCE_BASE_URL),
}

# Dipertahankan agar kode/tes lama yang membaca OUTGOING_API_KEYS tetap jalan
OUTGOING_API_KEYS = {name: cfg["api_key"] for name, cfg in OUTGOING_AUTH.items()}

# ---------------------------------------------------------------------------
# Callback pembayaran dari Keuangan
# Kode Keuangan saat ini mengirim callback TANPA header Authorization. Bawaan CRM tetap
# menolaknya (401). Untuk demo di jaringan sendiri, set true agar HANYA alamat callback
# pembayaran yang boleh tanpa kunci (dengan syarat nomor invoice, sales_order_id, dan
# Idempotency-Key harus cocok). Matikan lagi setelah Keuangan mengirim token.
# ---------------------------------------------------------------------------
ALLOW_UNAUTH_FINANCE_CALLBACK = os.getenv("ALLOW_UNAUTH_FINANCE_CALLBACK", "false").lower() == "true"

# ---------------------------------------------------------------------------
# Token untuk mitra yang masuk lewat OAuth client credentials (POST /oauth/token).
# HRM memakai cara ini untuk mengambil komisi. Bawaan = nilai contoh di kode HRM.
# ---------------------------------------------------------------------------
PARTNER_OAUTH_CLIENTS = {
    os.getenv("CRM_OAUTH_HRM_CLIENT_ID", "hrm_kel12"):
        ("HRM", os.getenv("CRM_OAUTH_HRM_CLIENT_SECRET") or _dev_default("rahasia-hrm-ke-crm")),
}
PARTNER_TOKEN_TTL_SECONDS = 3600

# DP wajib sebelum produksi untuk pelanggan baru atau pesanan di atas nilai ini (D04)
DP_THRESHOLD_AMOUNT = int(os.getenv("DP_THRESHOLD_AMOUNT", "50000000"))
# Besar DP wajib, persen dari total pesanan SEBELUM PPN (dibulatkan ke atas)
DP_PERCENT = int(os.getenv("DP_PERCENT", "30"))

# ---------------------------------------------------------------------------
# Komisi sales (untuk HRM)
# HRM menunggu "total komisi per karyawan per periode" dari CRM. Persentasenya
# belum disepakati di dokumen mana pun, jadi ini ASUMSI SIMULASI dan bisa diganti.
# ---------------------------------------------------------------------------
COMMISSION_RATE_PERCENT = float(os.getenv("COMMISSION_RATE_PERCENT", "1.0"))

# Tanggal kebutuhan barang yang dikirim ke SCM jika sales tidak mengisi:
# hari ini + sekian hari.
DEFAULT_LEAD_TIME_DAYS = int(os.getenv("DEFAULT_LEAD_TIME_DAYS", "14"))
