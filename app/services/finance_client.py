"""Client untuk modul Keuangan.

Bentuk request mengikuti KODE ASLI Keuangan (repo Keuangan-Manufaktur,
src/features/order_to_cash/api.py). Semua model request Keuangan memakai
extra="forbid": field tambahan atau field yang kurang ditolak (400 PAYLOAD_INVALID).

    POST {FINANCE_BASE_URL}/credit-checks      sales_order_id, customer_id,
                                               credit_limit_minor, order_amount_minor
    POST {FINANCE_BASE_URL}/customer-advances  sales_order_id, customer_id, received_on, amount_minor
    POST {FINANCE_BASE_URL}/invoices           sales_order_id, customer_id, invoice_date, term_days,
                                               items[{description, quantity, unit_price_minor}]
    POST {FINANCE_BASE_URL}/credit-notes       complaint_id, invoice_no, issued_on, amount_minor
    GET  {FINANCE_BASE_URL}/reports/aging

ID yang dikirim adalah KODE BISNIS (teks), bukan id angka database CRM:
    sales_order_id = nomor pesanan, customer_id = kode pelanggan, complaint_id = nomor komplain.

Idempotency-Key (kontrak bersama, D13): credit-check:{sales_order_id},
customer-advance:{sales_order_id}, invoice:{sales_order_id}, credit-note:{complaint_id}.
Isi request yang diulang harus sama persis, karena itu tanggal invoice, tanggal DP, dan
tanggal credit note disimpan CRM pada percobaan pertama.

Autentikasi: FINANCE_AUTH_MODE=oauth (POST /oauth/token). Invoice ditambah PPN 11% oleh
Keuangan. Diskon sudah dipotong CRM, jadi unit_price_minor adalah harga bersih.
Nilai "_minor" sama dengan nilai Rupiah (IDR tanpa sen).
"""
from datetime import date, timedelta

from app import config
from app.config import FINANCE_BASE_URL, USE_MOCK_SERVICES
from app.services.errors import ExternalServiceError
from app.services.http import check_mock_failure, get_json, post_json


def _rupiah(value: int) -> str:
    return "Rp" + f"{value:,}".replace(",", ".")


def _first(raw: dict, *keys):
    for key in keys:
        value = raw.get(key)
        if value not in (None, ""):
            return value
    return None

def _pending_approval(raw: dict) -> int | None:
    if str(raw.get("status") or "").upper() == "PENDING" and raw.get("approval_id") is not None:
        return int(raw["approval_id"])
    return None


# ---------------------------------------------------------------------------
# Cek kredit
# ---------------------------------------------------------------------------
def _credit_payload(payload: dict) -> dict:
    return {
        "sales_order_id": payload["order_number"],
        "customer_id": payload["customer_code"],
        "credit_limit_minor": payload["credit_limit"],
        "order_amount_minor": payload["order_amount"],
    }


def _normalize_credit_answer(raw: dict) -> dict:
    """Keuangan menjawab APPROVED/REJECTED. Namanya bisa 'decision', 'status',
    atau 'approved' (true/false), jadi semuanya diterima."""
    decision = _first(raw, "approved", "decision", "status", "result")
    if decision is None:
        raise ExternalServiceError("FINANCE", "respons cek kredit tidak berisi keputusan (APPROVED/REJECTED)")
    approved = decision if isinstance(decision, bool) else str(decision).upper() in {"APPROVED", "OK", "ALLOWED", "TRUE"}
    available = _first(raw, "available_credit", "remaining_limit_minor", "remaining_limit", "available_credit_minor")
    return {
        "approved": approved,
        "available_credit": int(available) if available is not None else None,
        "reason": None if approved else (_first(raw, "reason", "message") or "limit kredit tidak cukup"),
    }


def credit_check(payload: dict) -> dict:
    if USE_MOCK_SERVICES:
        check_mock_failure("FINANCE")
        available = payload["credit_limit"] - payload["current_exposure"]
        approved = payload["order_amount"] <= available
        return {
            "approved": approved,
            "available_credit": max(available, 0),
            "reason": None if approved else (
                f"Sisa limit kredit {_rupiah(max(available, 0))} tidak cukup "
                f"untuk pesanan {_rupiah(payload['order_amount'])}"
            ),
        }
    raw = post_json("FINANCE", FINANCE_BASE_URL, "/credit-checks", _credit_payload(payload),
                    request_id=f"credit-check:{payload['order_number']}")
    return _normalize_credit_answer(raw)


# ---------------------------------------------------------------------------
# Invoice
# ---------------------------------------------------------------------------
def ppn(amount: int) -> int:
    """PPN 11% dibulatkan ke bawah, sama dengan perhitungan Keuangan."""
    return amount * 11 // 100


def _invoice_items(items: list[dict]) -> list[dict]:
    """Harga bersih per unit. Jika total baris (setelah diskon) tidak habis dibagi jumlah,
    baris dikirim sebagai 1 paket agar subtotal di Keuangan sama persis dengan CRM."""
    result = []
    for item in items:
        quantity, line_total = item["quantity"], item["line_total"]
        if line_total % quantity == 0:
            result.append({"description": item["product_name"], "quantity": quantity,
                           "unit_price_minor": line_total // quantity})
        else:
            result.append({"description": f"{item['product_name']} (paket {quantity} unit)",
                           "quantity": 1, "unit_price_minor": line_total})
    return result


def _invoice_payload(payload: dict) -> dict:
    return {
        "sales_order_id": payload["order_number"],
        "customer_id": payload["customer"]["code"],
        "invoice_date": payload["invoice_date"],
        "term_days": payload["payment_term_days"],
        "items": _invoice_items(payload["items"]),
    }


def create_invoice(payload: dict, request_id: str) -> dict:
    """Minta Keuangan menerbitkan invoice.
    Mengembalikan {"invoice_id", "invoice_no", "total_minor", "due_date",
    "status", "advance_applied_minor", "receivable_minor"}."""
    if USE_MOCK_SERVICES:
        check_mock_failure("FINANCE")
        number = f"INV-{payload['order_number']}"
        due = date.fromisoformat(payload["invoice_date"]) + timedelta(days=payload["payment_term_days"])
        total = payload["total_amount"] + ppn(payload["total_amount"])
        return {"invoice_id": number, "invoice_no": number, "total_minor": total,
                "due_date": due.isoformat(), "status": "ISSUED",
                "advance_applied_minor": 0, "receivable_minor": total}
    raw = post_json("FINANCE", FINANCE_BASE_URL, "/invoices", _invoice_payload(payload), request_id)
    invoice_id = _first(raw, "invoice_id", "id")
    invoice_no = _first(raw, "invoice_no", "invoice_number")
    return {
        "invoice_id": str(invoice_id) if invoice_id is not None else None,
        "invoice_no": str(invoice_no) if invoice_no is not None else None,
        "total_minor": raw.get("total_minor"),
        "due_date": raw.get("due_date"),
        "status": raw.get("status"),
        "advance_applied_minor": raw.get("advance_applied_minor"),
        "receivable_minor": raw.get("receivable_minor"),
        "pending_approval": _pending_approval(raw) is not None,
        "approval_id": _pending_approval(raw),
    }


# ---------------------------------------------------------------------------
# DP (uang muka) pelanggan
# ---------------------------------------------------------------------------
def _advance_payload(payload: dict) -> dict:
    return {
        "sales_order_id": payload["order_number"],
        "customer_id": payload["customer_code"],
        "received_on": payload["received_on"],
        "amount_minor": payload["amount"],
    }


def create_customer_advance(payload: dict, request_id: str) -> dict:
    """Catat DP di Keuangan. Mengembalikan {"advance_id": "..."}."""
    if USE_MOCK_SERVICES:
        check_mock_failure("FINANCE")
        return {"advance_id": f"ADV-{payload['order_number']}"}
    raw = post_json("FINANCE", FINANCE_BASE_URL, "/customer-advances", _advance_payload(payload), request_id)
    ref = _first(raw, "advance_id", "customer_advance_id", "id")
    return {"advance_id": str(ref) if ref is not None else None,
            "pending_approval": _pending_approval(raw) is not None,
            "approval_id": _pending_approval(raw)}


def refund_customer_advance(payload: dict, request_id: str) -> dict:
    """Refund DP saat SO batal. Nominal ditentukan Keuangan dari sisa DP.
    Mengembalikan {"advance_id", "status", "amount_minor"}."""
    if USE_MOCK_SERVICES:
        check_mock_failure("FINANCE")
        return {"advance_id": f"ADV-{payload['order_number']}", "status": "REFUNDED", "amount_minor": 0}
    raw = post_json(
        "FINANCE", FINANCE_BASE_URL, "/customer-advance-refunds",
        {"sales_order_id": payload["order_number"], "refunded_on": payload["refunded_on"]}, request_id,
    )
    return {"advance_id": raw.get("advance_id"), "status": raw.get("status"),
            "amount_minor": raw.get("amount_minor"),
            "pending_approval": _pending_approval(raw) is not None,
            "approval_id": _pending_approval(raw)}


# ---------------------------------------------------------------------------
# Credit note (potongan harga dari komplain kualitas). Memotong piutang, tanpa refund.
# amount_minor = nilai SEBELUM PPN; Keuangan menambahkan PPN 11% sendiri.
# ---------------------------------------------------------------------------
def _credit_note_payload(payload: dict) -> dict:
    return {
        "complaint_id": payload["complaint_number"],
        "invoice_no": payload["invoice_number"],
        "issued_on": payload["issued_on"],
        "amount_minor": payload["amount"],
    }


def create_credit_note(payload: dict, request_id: str) -> dict:
    """Terbitkan credit note di Keuangan.
    Mengembalikan {"credit_note_id", "total_minor", "receivable_minor"}."""
    if USE_MOCK_SERVICES:
        check_mock_failure("FINANCE")
        total = payload["amount"] + ppn(payload["amount"])
        outstanding = payload.get("outstanding")
        return {"credit_note_id": f"CN-{payload['complaint_number']}", "total_minor": total,
                "receivable_minor": None if outstanding is None else max(outstanding - total, 0)}
    raw = post_json("FINANCE", FINANCE_BASE_URL, "/credit-notes", _credit_note_payload(payload), request_id)
    ref = _first(raw, "credit_note_id", "credit_note_no", "id")
    return {"credit_note_id": str(ref) if ref is not None else None,
            "total_minor": raw.get("total_minor"), "receivable_minor": raw.get("receivable_minor"),
            "pending_approval": _pending_approval(raw) is not None,
            "approval_id": _pending_approval(raw)}


# ---------------------------------------------------------------------------
# Aging piutang (dibaca CRM dari Keuangan)
# ---------------------------------------------------------------------------
def get_aging(as_of: str | None = None) -> dict:
    """{"as_of", "buckets_minor", "customers": [{customer_id, buckets_minor,
    overdue_minor, outstanding_minor}]}"""
    params = {"as_of": as_of} if as_of else None
    data = get_json("FINANCE", FINANCE_BASE_URL, "/reports/aging", params=params)
    if data is None:
        raise ExternalServiceError("FINANCE", "endpoint /reports/aging tidak ditemukan")
    return data


# ---------------------------------------------------------------------------
# Diskon (dihitung Keuangan)
#
# USULAN KONTRAK, belum ada di kode Keuangan maupun repo kontrak:
#   POST {FINANCE_BASE_URL}{FINANCE_DISCOUNT_PATH}
#   kirim : {"customer_id": "CUST-001", "customer_type": "B2B",
#            "items": [{"product_id": "OIL-001", "quantity": 100, "unit_price_minor": 45000}]}
#   balas : {"items": [{"product_id": "OIL-001", "discount_percent": 5}]}
# FINANCE_DISCOUNT_PATH kosong = fitur Keuangan belum siap, diskon 0%.
# ---------------------------------------------------------------------------
# Angka mode mock hanya CONTOH untuk latihan: (jumlah minimal, persen)
MOCK_DISCOUNT_TIERS: list[tuple[int, int]] = [(500, 10), (100, 5)]
MOCK_DISCOUNT_BY_PRODUCT: dict[str, int] = {}


def discount_source() -> str:
    if USE_MOCK_SERVICES:
        return "CONTOH_MOCK"
    return "KEUANGAN" if config.FINANCE_DISCOUNT_PATH else "BELUM_TERSEDIA"


def get_discounts(customer_code: str, customer_type: str, items: list[dict]) -> dict[str, int]:
    """{product_id: persen diskon}. items: [{product_id, quantity, unit_price}]."""
    if USE_MOCK_SERVICES:
        check_mock_failure("FINANCE")
        return {
            i["product_id"]: MOCK_DISCOUNT_BY_PRODUCT.get(
                i["product_id"],
                next((pct for minimum, pct in MOCK_DISCOUNT_TIERS if i["quantity"] >= minimum), 0),
            )
            for i in items
        }
    if not config.FINANCE_DISCOUNT_PATH:
        return {i["product_id"]: 0 for i in items}
    raw = post_json("FINANCE", FINANCE_BASE_URL, config.FINANCE_DISCOUNT_PATH, {
        "customer_id": customer_code,
        "customer_type": customer_type,
        "items": [{"product_id": i["product_id"], "quantity": i["quantity"],
                   "unit_price_minor": i["unit_price"]} for i in items],
    })
    answer = {str(row.get("product_id")): row.get("discount_percent") for row in raw.get("items", [])}
    result = {}
    for item in items:
        pct = answer.get(item["product_id"])
        if not isinstance(pct, int) or not 0 <= pct <= 100:
            raise ExternalServiceError("FINANCE", f"diskon untuk produk {item['product_id']} tidak ada atau tidak valid")
        result[item["product_id"]] = pct
    return result
