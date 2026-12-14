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
#   HRM      : <host>/api/v1/external   (atau sesuai kesepakatan)
#   Keuangan : <host>/v1       (POST /credit-checks, POST /invoices, ...)
# Jadi isi BASE_URL sampai prefix tersebut.
# ---------------------------------------------------------------------------


def _base_url(prefix: str, suffix: str) -> str:
    full = os.getenv(f"{prefix}_BASE_URL", "").strip().rstrip("/")
    if full:
        return full if full.endswith(suffix) else full + suffix
    link = os.getenv(f"{prefix}_NGROK_URL", "").strip().rstrip("/")
    return f"{link}{suffix}" if link else ""

HRM_BASE_URL = _base_url("HRM", "/api/v1/external")
SCM_BASE_URL = _base_url("SCM", "/v1/scm")
FINANCE_BASE_URL = _base_url("FINANCE", "/v1")

# Endpoint hitung diskon di Keuangan. Kosongkan env untuk mematikan pemanggilan (diskon 0%).
FINANCE_DISCOUNT_PATH = os.getenv("FINANCE_DISCOUNT_PATH", "/discounts/calculate").strip()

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
# Autentikasi KELUAR (CRM memanggil modul lain): semua mitra OAuth 2.0
# client credentials — tukar CLIENT_ID + CLIENT_SECRET di TOKEN_URL menjadi
# Bearer token, lalu dipakai otomatis (cache sampai expires_in, ulang saat 401).
# ---------------------------------------------------------------------------


def _root_of(base_url: str) -> str:
    """http://host:8000/v1/scm        -> http://host:8000
    http://host:8000/api/v1/external -> http://host:8000   (HRM)"""
    return re.sub(r"(/api)?/v1(/.*)?$", "", base_url)


def _outgoing(prefix: str, base_url: str, default_client_id: str = "") -> dict:
    return {
        "mode": "oauth",
        "client_id": os.getenv(f"{prefix}_CLIENT_ID", "") or default_client_id,
        "client_secret": os.getenv(f"{prefix}_CLIENT_SECRET", "") or "demo",
        "token_url": os.getenv(f"{prefix}_TOKEN_URL", "") or (
            f"{_root_of(base_url)}/oauth/token" if base_url else ""
        ),
    }


OUTGOING_AUTH = {
    "HRM": _outgoing("HRM", HRM_BASE_URL, "kel7_crm"),
    "SCM": _outgoing("SCM", SCM_BASE_URL, "crm_kel7"),
    "FINANCE": _outgoing("FINANCE", FINANCE_BASE_URL, "crm-kel7"),
}

# ---------------------------------------------------------------------------
# Callback pembayaran dari Keuangan
# Kode Keuangan saat ini mengirim callback TANPA header Authorization. Bawaan CRM tetap
# menolaknya (401). Untuk demo di jaringan sendiri, set true agar HANYA alamat callback
# pembayaran yang boleh tanpa kunci (dengan syarat nomor invoice, sales_order_id, dan
# Idempotency-Key harus cocok). Matikan lagi setelah Keuangan mengirim token.
# ---------------------------------------------------------------------------
ALLOW_UNAUTH_FINANCE_CALLBACK = os.getenv("ALLOW_UNAUTH_FINANCE_CALLBACK", "false").lower() == "true"

# ---------------------------------------------------------------------------
# Client OAuth yang diterbitkan CRM (POST /oauth/token). Secret plaintext
# hanya dibaca dari env saat seed startup lalu disimpan sebagai hash scrypt
# di tabel oauth_clients; env kosong -> "demo". Nama env per client:
# CRM_OAUTH_CLIENT_SECRET_<CLIENT_ID_UPPER>. Env lama
# CRM_OAUTH_HRM_CLIENT_SECRET tetap diterima untuk hrm_kel12.
# ---------------------------------------------------------------------------
def _oauth_secret(client_id: str) -> str:
    legacy = os.getenv("CRM_OAUTH_HRM_CLIENT_SECRET", "") if client_id == "hrm_kel12" else ""
    return os.getenv(f"CRM_OAUTH_CLIENT_SECRET_{client_id.upper()}") or legacy or "demo"


OAUTH_CLIENTS = {
    cid: {"module": module, "scopes": scopes, "secret": _oauth_secret(cid)}
    for cid, module, scopes in [
        ("hrm_kel12", "HRM", "read write"),
        ("keuangan", "FINANCE", "write"),
        ("scm_kel8", "SCM", "write"),
    ]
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
