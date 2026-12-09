"""Client untuk modul SCM.

Selama USE_MOCK_SERVICES=true, data diambil dari data tiruan di bawah.
Saat integrasi, isi SCM_BASE_URL di .env (sampai prefix /v1/scm) dan set
USE_MOCK_SERVICES=false.

Kontrak SCM (Kelompok 8, Tabel 3.4 proposal SCM) yang dipakai CRM:
    GET  {SCM_BASE_URL}/products                    katalog + harga + stok produk jadi
    GET  {SCM_BASE_URL}/products/{id}               id = kode produk, mis. "OIL-001"
    POST {SCM_BASE_URL}/production-requests         CRM mengirim pesanan
    GET  {SCM_BASE_URL}/production-requests/{id}    status: MATERIAL_READY, PRODUCED, SHIPPED
    POST {SCM_BASE_URL}/quality-complaints          CRM mengirim komplain kualitas
    GET  {SCM_BASE_URL}/quality-complaints/{id}     status: RECEIVED, INVESTIGATING, RESOLVED

SCM hanya memanggil balik CRM untuk status SHIPPED (PATCH /v1/crm/orders/{id}/status).
Status kesiapan bahan dan status komplain TIDAK dikirim SCM, jadi CRM membacanya
sendiri lewat dua GET di atas (get_production_request, get_quality_complaint).

Bentuk produk yang dipakai CRM (hasil _normalize_product):
    {"id": "OIL-001", "sku": "OIL-001", "name": "...", "specification": "...",
     "unit": "pcs", "price": 45000, "stock": 2500, "is_active": true}
"""
from app.config import SCM_BASE_URL, USE_MOCK_SERVICES
from app.services.http import check_mock_failure, get_json, post_json

# Katalog tiruan mengikuti empat kategori filter di proposal SCM
# (filter oli, udara, bahan bakar, hidraulik). Kode produk berbentuk teks.
MOCK_PRODUCTS = [
    {"id": "OIL-001", "sku": "OIL-001", "name": "Filter Oli",
     "specification": "Diameter 76 mm, ulir M20x1.5",
     "unit": "pcs", "price": 45_000, "stock": 2500, "is_active": True},
    {"id": "AIR-001", "sku": "AIR-001", "name": "Filter Udara",
     "specification": "Elemen kertas, untuk mobil MPV 1.500 cc",
     "unit": "pcs", "price": 185_000, "stock": 800, "is_active": True},
    {"id": "FUL-001", "sku": "FUL-001", "name": "Filter Bahan Bakar",
     "specification": "Inline, tekanan kerja 5 bar",
     "unit": "pcs", "price": 95_000, "stock": 1500, "is_active": True},
    {"id": "HYD-002", "sku": "HYD-002", "name": "Filter Hidraulik Heavy Duty",
     "specification": "Tekanan kerja 350 bar, untuk alat berat",
     "unit": "pcs", "price": 1_250_000, "stock": 120, "is_active": True},
    {"id": "HYD-003", "sku": "HYD-003", "name": "Filter Hidraulik Kompak",
     "specification": "Tekanan kerja 210 bar",
     "unit": "pcs", "price": 320_000, "stock": 0, "is_active": True},  # stok 0: uji produk yang harus diproduksi dulu
    {"id": "OIL-000", "sku": "OIL-000", "name": "Filter Oli (seri lama)",
     "specification": "Seri lama, tidak diproduksi lagi",
     "unit": "pcs", "price": 120_000, "stock": 5, "is_active": False},  # nonaktif: uji produk yang tidak dijual lagi
]

# Status tiruan di sisi SCM, bisa diubah tes untuk mensimulasikan SCM bekerja.
#   MOCK_PRODUCTION_STATUS["PR-SO-..."] = {"status": "PRODUCED"}
MOCK_PRODUCTION_STATUS: dict[str, dict] = {}
MOCK_COMPLAINT_STATUS: dict[str, dict] = {}


def _first(raw: dict, *keys):
    for key in keys:
        value = raw.get(key)
        if value not in (None, ""):
            return value
    return None


def _normalize_product(raw: dict) -> dict:
    """Ubah satu produk SCM ke bentuk yang dipakai CRM.
    SCM menyebut: kode, kategori, harga jual simulasi, finished_stock."""
    pid = _first(raw, "id", "product_id", "code", "kode", "sku", "product_code")
    price = _first(raw, "price", "selling_price", "harga_jual", "unit_price", "harga")
    stock = _first(raw, "stock", "finished_stock", "stok", "stok_produk_jadi")
    if "is_active" in raw:
        active = bool(raw["is_active"])
    else:
        status = _first(raw, "status")
        active = True if status is None else str(status).upper() in {"ACTIVE", "AKTIF"}
    return {
        "id": str(pid),
        "sku": str(_first(raw, "sku", "code", "kode", "product_code") or pid),
        "name": _first(raw, "name", "nama", "product_name") or str(pid),
        "specification": _first(raw, "specification", "spesifikasi", "category", "kategori"),
        "unit": _first(raw, "unit", "satuan"),
        "price": int(round(float(price))) if price is not None else 0,
        "stock": int(stock) if stock is not None else None,
        "is_active": active,
    }


def _as_list(data) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("data", "products", "items", "results"):
            if isinstance(data.get(key), list):
                return data[key]
    return []


def get_products() -> list[dict]:
    """Daftar produk beserta harga, spesifikasi, dan stok."""
    if USE_MOCK_SERVICES:
        check_mock_failure("SCM")
        return MOCK_PRODUCTS
    return [_normalize_product(p) for p in _as_list(get_json("SCM", SCM_BASE_URL, "/products") or [])]


def get_product(product_id: str) -> dict | None:
    """Satu produk. None jika tidak ditemukan."""
    if USE_MOCK_SERVICES:
        check_mock_failure("SCM")
        return next((p for p in MOCK_PRODUCTS if p["id"] == str(product_id)), None)
    raw = get_json("SCM", SCM_BASE_URL, f"/products/{product_id}")
    return _normalize_product(raw) if raw else None


# ---------------------------------------------------------------------------
# Permintaan produksi
# ---------------------------------------------------------------------------
def _production_payload(payload: dict) -> dict:
    """Format permintaan produksi menurut proposal SCM:
        {"order_id": "ORD-001", "product_id": "OIL-001", "quantity": 100,
         "requested_date": "2026-12-10"}
    Pesanan CRM bisa berisi beberapa produk, jadi daftar lengkap tetap dikirim
    di "items". Bentuk datar (product_id + quantity) hanya diisi bila pesanan
    berisi satu produk, karena SCM menerima satu produk per permintaan."""
    items = payload.get("items", [])
    body = {
        "order_id": payload["order_number"],
        "sales_order_id": payload["sales_order_id"],
        "order_number": payload["order_number"],
        "customer_id": payload.get("customer_id"),
        "customer_code": payload.get("customer_code"),
        "customer_name": payload.get("customer_name"),
        "requested_date": payload.get("required_date"),
        "requested_at": payload.get("requested_at"),
        "items": items,
    }
    if len(items) == 1:
        body["product_id"] = items[0]["product_id"]
        body["quantity"] = items[0]["quantity"]
    return body


def create_production_request(payload: dict, request_id: str) -> dict:
    """Kirim pesanan ke SCM (POST /production-requests).
    Mengembalikan {"production_request_id": "...", "status": "..."}.

    Jika bahan sudah cukup saat pesanan masuk, SCM menjawab status MATERIAL_READY di balasan ini
    dan sengaja TIDAK mengirim callback (CRM masih menunggu balasan), jadi CRM membacanya di sini."""
    if USE_MOCK_SERVICES:
        check_mock_failure("SCM")
        return {"production_request_id": f"PR-{payload['order_number']}"}
    raw = post_json("SCM", SCM_BASE_URL, "/production-requests", _production_payload(payload), request_id)
    ref = _first(raw, "production_request_id", "id", "request_id", "production_request_no")
    status = _first(raw, "status", "state")
    return {"production_request_id": str(ref) if ref is not None else None,
            "status": str(status).upper() if status else None, "raw": raw}


def get_production_request(reference_id: str) -> dict | None:
    """Baca status pesanan di SCM (GET /production-requests/{id}).

    Mengembalikan {"status": "MATERIAL_READY"|"PRODUCED"|"SHIPPED", "shipment_no": ...,
    "shipped_at": ..., "shipped_qty": ...} atau None jika SCM tidak mengenalnya."""
    if USE_MOCK_SERVICES:
        check_mock_failure("SCM")
        return {"production_request_id": reference_id,
                **MOCK_PRODUCTION_STATUS.get(reference_id, {"status": "MATERIAL_READY"})}
    raw = get_json("SCM", SCM_BASE_URL, f"/production-requests/{reference_id}")
    if raw is None:
        return None
    return {
        "production_request_id": reference_id,
        "status": str(_first(raw, "status", "state") or "").upper(),
        "shipment_no": _first(raw, "shipment_no"),
        "shipped_at": _first(raw, "shipped_at"),
        "shipped_qty": _first(raw, "shipped_qty", "shipped_quantity"),
    }


# ---------------------------------------------------------------------------
# Komplain kualitas
# ---------------------------------------------------------------------------
def forward_quality_complaint(payload: dict, request_id: str) -> dict:
    """Teruskan komplain kualitas ke SCM (POST /quality-complaints).
    Mengembalikan {"quality_complaint_id": "..."}."""
    if USE_MOCK_SERVICES:
        check_mock_failure("SCM")
        return {"quality_complaint_id": f"QC-{payload['complaint_number']}"}
    raw = post_json("SCM", SCM_BASE_URL, "/quality-complaints", payload, request_id)
    ref = _first(raw, "quality_complaint_id", "id", "complaint_id")
    return {"quality_complaint_id": str(ref) if ref is not None else None, "raw": raw}


def get_quality_complaint(reference_id: str) -> dict | None:
    """Baca status penanganan komplain di SCM (GET /quality-complaints/{id}).

    Mengembalikan {"status": "RECEIVED"|"INVESTIGATING"|"RESOLVED", "note": ...}
    atau None jika SCM tidak mengenalnya."""
    if USE_MOCK_SERVICES:
        check_mock_failure("SCM")
        return {"quality_complaint_id": reference_id,
                **MOCK_COMPLAINT_STATUS.get(reference_id, {"status": "RECEIVED"})}
    raw = get_json("SCM", SCM_BASE_URL, f"/quality-complaints/{reference_id}")
    if raw is None:
        return None
    return {
        "quality_complaint_id": reference_id,
        "status": str(_first(raw, "status", "state") or "").upper(),
        "decision": str(_first(raw, "decision") or "").upper() or None,
        "note": _first(raw, "note", "notes", "resolution_note", "resolution"),
    }
