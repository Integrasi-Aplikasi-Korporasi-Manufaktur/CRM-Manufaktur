"""Client untuk modul HRM.

Selama USE_MOCK_SERVICES=true, data sales diambil dari daftar tiruan di bawah.

Mengikuti KODE ASLI HRM (repo HRM-Manufaktur):
    HRM_BASE_URL = http://<host-hrm>/api/v1/external
    POST http://<host-hrm>/oauth/token                  (HRM_AUTH_MODE=oauth, client kel7_crm)
    GET  {HRM_BASE_URL}/employees?role=sales            -> {"items": [{employee_code, full_name, status}]}
    POST {HRM_BASE_URL}/manpower-requests               request_code, requester_system, department_code,
                                                        position_title, headcount,
                                                        estimated_salary, period, reason
    GET  {HRM_BASE_URL}/manpower-requests               daftar semua permintaan. HRM tidak punya
                                                        GET per id, jadi CRM mencari request_code.

Idempotency-Key pengiriman memakai kode CRM (request_code), bukan id angka.
"""
from app.config import HRM_BASE_URL, HRM_EMPLOYEES_PATH, HRM_MANPOWER_PATH, USE_MOCK_SERVICES
from app.services.errors import ExternalServiceError
from app.services.http import check_mock_failure, get_json, post_json

# Sales tiruan, sama dengan karyawan ber-role CRM_SALES di data HRM tema manufaktur
# (dipakai juga oleh seed.py -> leads.sales_id)
MOCK_SALES = [
    {"id": "EMP-005", "name": "Rina Marlina", "email": "rina.marlina@panatajayamandiri.co.id", "is_active": True},
    {"id": "EMP-006", "name": "Doni Saputra", "email": "doni.saputra@panatajayamandiri.co.id", "is_active": True},
]

_ACTIVE_WORDS = {"AKTIF", "ACTIVE", "TRUE", "1"}


def _first(raw: dict, *keys):
    for key in keys:
        value = raw.get(key)
        if value not in (None, ""):
            return value
    return None


def _normalize_employee(raw: dict) -> dict:
    """Ubah satu data karyawan HRM ke bentuk yang dipakai CRM."""
    emp_id = _first(raw, "employee_code", "emp_code", "employee_id", "code", "id")
    if "is_active" in raw:
        active = bool(raw["is_active"])
    else:
        status = _first(raw, "status", "employment_status")
        active = True if status is None else str(status).upper() in _ACTIVE_WORDS
    return {
        "id": str(emp_id),
        "name": _first(raw, "name", "full_name", "nama") or "",
        "email": _first(raw, "email"),
        "is_active": active,
    }


def _as_list(data) -> list:
    """HRM boleh menjawab list langsung atau dibungkus {"data": [...]}."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("data", "employees", "items", "results"):
            if isinstance(data.get(key), list):
                return data[key]
    return []


def get_sales_employees() -> list[dict]:
    """Ambil daftar karyawan dengan role sales."""
    if USE_MOCK_SERVICES:
        check_mock_failure("HRM")
        return MOCK_SALES
    data = get_json("HRM", HRM_BASE_URL, HRM_EMPLOYEES_PATH, params={"role": "sales"})
    return [_normalize_employee(e) for e in _as_list(data or [])]


def get_sales_by_id(sales_id: str) -> dict | None:
    """Cari satu sales berdasarkan kode. None jika tidak ditemukan."""
    for employee in get_sales_employees():
        if employee.get("id") == str(sales_id):
            return employee
    return None


def get_sales_name_map() -> dict[str, str]:
    """{kode_sales: nama}. Jika HRM sedang mati, kembalikan {} agar
    halaman daftar tetap bisa tampil (nama sales saja yang kosong)."""
    try:
        return {e["id"]: e.get("name", "") for e in get_sales_employees()}
    except ExternalServiceError:
        return {}


# ---------------------------------------------------------------------------
# Permintaan tenaga kerja
# ---------------------------------------------------------------------------
# Status tiruan di sisi HRM, bisa diubah tes untuk mensimulasikan HRM bekerja.
#   MOCK_MANPOWER_STATUS["MPR-..."] = {"status": "OPEN", "finance_reference": "FIN-BGT-001"}
MOCK_MANPOWER_STATUS: dict[str, dict] = {}


DEPARTMENT_CODES = {"SALES": "SLS", "PENJUALAN": "SLS", "MARKETING": "SLS", "PRODUKSI": "PRD",
                    "KEUANGAN": "FIN", "HR": "HRD"}


def _manpower_payload(payload: dict) -> dict:
    department = payload["department"].strip().upper()
    return {
        "request_code": payload["request_code"],
        "requester_system": "CRM",
        "department_code": DEPARTMENT_CODES.get(department, department),
        "position_title": payload["position"],
        "headcount": payload["quantity"],
        "estimated_salary": payload["estimated_salary"],
        "period": payload["period"],
        "reason": payload["reason"],
    }


def combine_manpower_status(raw: dict) -> str | None:
    """HRM memisahkan status anggaran dan status lowongan. CRM menampilkan satu status."""
    budget = str(raw.get("finance_budget_status") or "").upper()
    if budget in {"REJECTED", "BELUM_CEK", "PENDING_APPROVAL"}:
        return budget
    status = _first(raw, "hiring_status", "status")
    return str(status).upper() if status is not None else (budget or None)


def create_manpower_request(payload: dict, request_id: str) -> dict:
    """Kirim permintaan tenaga kerja ke HRM.
    Mengembalikan {"manpower_request_id" (request_code HRM), "status", "finance_reference"}."""
    if USE_MOCK_SERVICES:
        check_mock_failure("HRM")
        return {"manpower_request_id": f"MPR-{payload['request_code']}", "status": "BELUM_CEK",
                "finance_reference": None}
    raw = post_json("HRM", HRM_BASE_URL, HRM_MANPOWER_PATH, _manpower_payload(payload), request_id)
    ref = _first(raw, "request_code", "manpower_request_id", "id")
    # Anggaran belum dinilai saat permintaan baru dibuat
    return {"manpower_request_id": str(ref) if ref is not None else None,
            "status": "BELUM_CEK", "finance_reference": None}


def get_manpower_request(reference_id: str) -> dict | None:
    """Baca hasil persetujuan anggaran/lowongan dari HRM. None jika HRM tidak mengenalnya."""
    if USE_MOCK_SERVICES:
        check_mock_failure("HRM")
        state = MOCK_MANPOWER_STATUS.get(reference_id, {"status": "BELUM_CEK"})
        return {"manpower_request_id": reference_id, "finance_reference": state.get("finance_reference"),
                "status": state["status"]}
    data = get_json("HRM", HRM_BASE_URL, HRM_MANPOWER_PATH)
    for raw in _as_list(data or []):
        if str(_first(raw, "request_code", "id")) == str(reference_id):
            return {"manpower_request_id": reference_id, "status": combine_manpower_status(raw),
                    # HRM mengirim `finance_reference`; `finance_ref` diterima sebagai toleransi
                    # untuk respons lama yang masih memakai nama kolom internal.
                    "finance_reference": _first(raw, "finance_reference", "finance_ref",
                                                "budget_reference", "reference_no")}
    return None
