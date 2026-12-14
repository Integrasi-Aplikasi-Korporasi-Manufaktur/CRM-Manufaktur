"""Tes otomatis alur lengkap CRM: dari lead sampai pesanan lunas.

Jalankan dari folder crm-backend:
    python tests/e2e_flow.py

Skrip ini memakai database terpisah (e2e_test.db) yang dihapus di akhir,
jadi data di crm.db TIDAK tersentuh. Semua modul lain memakai mode mock.
"""
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TEST_DB = ROOT / "e2e_test.db"
if TEST_DB.exists():
    TEST_DB.unlink()

# Harus di-set SEBELUM app diimpor
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"
os.environ["USE_MOCK_SERVICES"] = "true"
os.environ["MOCK_FAIL_MODULES"] = ""
# nilai di bawah dipatok agar hasil tes tidak bergantung pada isi .env di laptop
os.environ.update({
    "CRM_OAUTH_CLIENT_SECRET_SCM_KEL8": "rahasia-scm-uji",
    "CRM_OAUTH_CLIENT_SECRET_KEUANGAN": "rahasia-keu-uji",
    "CRM_OAUTH_CLIENT_SECRET_HRM_KEL12": "rahasia-hrm-uji",
    "DP_THRESHOLD_AMOUNT": "50000000", "DP_PERCENT": "30", "COMMISSION_RATE_PERCENT": "1.0",
})

from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.security import ensure_oauth_clients, issue_token  # noqa: E402
from app.services import finance_client, hrm_client, scm_client  # noqa: E402

# angka diskon tiruan dibuat tetap agar total di tes mudah dihitung
finance_client.MOCK_DISCOUNT_TIERS = []
finance_client.MOCK_DISCOUNT_BY_PRODUCT = {"AIR-001": 10}

Base.metadata.create_all(bind=engine)
with SessionLocal() as _db:
    ensure_oauth_clients(_db)
    SCM = {"Authorization": f"Bearer {issue_token(_db, 'scm_kel8', 'rahasia-scm-uji', 'client_credentials')['access_token']}"}
    FINANCE = {"Authorization": f"Bearer {issue_token(_db, 'keuangan', 'rahasia-keu-uji', 'client_credentials')['access_token']}"}
    HRM = {"Authorization": f"Bearer {issue_token(_db, 'hrm_kel12', 'rahasia-hrm-uji', 'client_credentials')['access_token']}"}

results = {"ok": 0, "fail": 0}


def check(name: str, condition: bool, response=None):
    if condition:
        results["ok"] += 1
        print(f"  [OK]    {name}")
    else:
        results["fail"] += 1
        detail = ""
        if response is not None:
            detail = f"\n          -> HTTP {response.status_code}: {response.text[:300]}"
        print(f"  [GAGAL] {name}{detail}")


def section(title: str):
    print(f"\n=== {title} ===")


def simulate_down(*modules: str):
    config.MOCK_FAIL_MODULES = set(modules)


def make_approved_quotation(c, customer_id, items, sales_id="EMP-005"):
    r = c.post("/v1/quotations", json={"customer_id": customer_id, "sales_id": sales_id, "items": items})
    assert r.status_code == 201, r.text
    qid = r.json()["id"]
    c.patch(f"/v1/quotations/{qid}/status", json={"status": "SENT"})
    c.patch(f"/v1/quotations/{qid}/status", json={"status": "APPROVED"})
    return r.json()


def main():
    with TestClient(app) as c:
        # ------------------------------------------------------------------
        section("1. Lead -> Deal -> Pelanggan")
        r = c.post("/v1/leads", json={
            "company_name": "PT Uji Coba Otomotif", "contact_name": "Rudi",
            "phone": "0812-0000-1111", "email": "rudi@ujicoba.co.id",
            "estimated_value": 20_000_000, "sales_id": "EMP-005",
        })
        check("Buat lead -> 201, tahap NEW", r.status_code == 201 and r.json()["stage"] == "NEW", r)
        lead_id = r.json()["id"]
        r = c.patch(f"/v1/leads/{lead_id}/stage", json={"stage": "WON"})
        check("Lompat NEW -> WON ditolak (400)", r.status_code == 400, r)
        c.patch(f"/v1/leads/{lead_id}/stage", json={"stage": "NEGOTIATION"})
        r = c.patch(f"/v1/leads/{lead_id}/stage", json={"stage": "WON"})
        check("NEGOTIATION -> WON berhasil", r.status_code == 200 and r.json()["stage"] == "WON", r)
        r = c.post(f"/v1/leads/{lead_id}/convert", json={
            "customer_type": "B2B", "address": "Jl. Uji No. 1", "credit_limit": 50_000_000,
        })
        check("Konversi lead -> pelanggan baru", r.status_code == 200 and r.json()["credit_limit"] == 50_000_000, r)
        customer_id = r.json()["id"]

        # ------------------------------------------------------------------
        section("2. Quotation")
        r = c.post("/v1/quotations", json={
            "customer_id": customer_id, "sales_id": "EMP-005", "lead_id": lead_id,
            "items": [
                {"product_id": "HYD-002", "quantity": 10},                     # 12.500.000
                {"product_id": "AIR-001", "quantity": 20},  # diskon 10% -> 3.330.000
            ],
        })
        check("Buat quotation -> 201 DRAFT", r.status_code == 201 and r.json()["status"] == "DRAFT", r)
        q = r.json()
        check("Total quotation = 15.830.000", q["total"] == 15_830_000, r)
        check("Diskon = 370.000", q["discount_total"] == 370_000, r)
        r = c.patch(f"/v1/quotations/{q['id']}/status", json={"status": "APPROVED"})
        check("DRAFT -> APPROVED langsung ditolak", r.status_code == 400, r)
        c.patch(f"/v1/quotations/{q['id']}/status", json={"status": "SENT"})
        r = c.put(f"/v1/quotations/{q['id']}", json={"notes": "ubah"})
        check("Edit quotation SENT ditolak", r.status_code == 400, r)
        r = c.patch(f"/v1/quotations/{q['id']}/status", json={"status": "APPROVED"})
        check("SENT -> APPROVED", r.status_code == 200 and r.json()["status"] == "APPROVED", r)

        # ------------------------------------------------------------------
        section("3. Sales Order + cek kredit + perintah produksi")
        r = c.post("/v1/sales-orders", json={"quotation_id": q["id"]})
        check("Buat sales order -> 201 DRAFT", r.status_code == 201 and r.json()["status"] == "DRAFT", r)
        order = r.json()
        oid = order["id"]
        check("Item & total tersalin dari quotation",
              len(order["items"]) == 2 and order["total_amount"] == 15_830_000, r)
        r = c.post("/v1/sales-orders", json={"quotation_id": q["id"]})
        check("Quotation yang sama dua kali ditolak (409)", r.status_code == 409, r)

        simulate_down("FINANCE")
        r = c.post(f"/v1/sales-orders/{oid}/confirm")
        check("Keuangan mati saat cek kredit -> 503, tetap DRAFT", r.status_code == 503, r)
        simulate_down()
        check("Status masih DRAFT", c.get(f"/v1/sales-orders/{oid}").json()["status"] == "DRAFT")

        r = c.post(f"/v1/sales-orders/{oid}/confirm")
        body = r.json()
        check("Konfirmasi -> CONFIRMED", r.status_code == 200 and body["status"] == "CONFIRMED", r)
        check("Pelanggan baru -> DP wajib, belum dikirim ke SCM (bukan error sinkron)",
              body["dp_required"] and body["dp_pending"] and body["production_request_id"] is None
              and body["sync_status"] == "SYNCED", r)
        r = c.patch(f"/v1/sales-orders/{oid}/status", json={"status": "IN_PRODUCTION"}, headers=SCM)
        check("SCM mulai produksi sebelum DP -> 422 DP_REQUIRED",
              r.status_code == 422 and r.json()["error"]["code"] == "DP_REQUIRED", r)
        check("Nominal DP wajib = 30% dari total (4.749.000)", body["dp_amount_required"] == 4_749_000, r)
        r = c.post(f"/v1/sales-orders/{oid}/advance", json={"amount": 1_000})
        check("DP wajib selain 30% ditolak (422 DP_AMOUNT_INVALID)",
              r.status_code == 422 and r.json()["error"]["code"] == "DP_AMOUNT_INVALID", r)
        r = c.post(f"/v1/sales-orders/{oid}/advance", json={})
        body = r.json()
        check("DP dicatat -> pesanan otomatis dikirim ke SCM",
              body.get("advance_reference") and body.get("production_request_id") and not body["dp_pending"]
              and body.get("sync_status") == "SYNCED", r)
        r = c.post(f"/v1/sales-orders/{oid}/confirm")
        check("Konfirmasi dua kali ditolak (409)", r.status_code == 409, r)

        # ------------------------------------------------------------------
        section("4. SCM & Keuangan mengubah status (aturan pemilik)")
        url = f"/v1/sales-orders/{oid}/status"
        r = c.patch(url, json={"status": "IN_PRODUCTION"})
        check("Tanpa token -> 401", r.status_code == 401, r)
        r = c.patch(url, json={"status": "IN_PRODUCTION"}, headers={"Authorization": "Bearer salah"})
        check("Token salah -> 401", r.status_code == 401, r)
        r = c.patch(url, json={"status": "IN_PRODUCTION"}, headers=FINANCE)
        check("Keuangan ubah ke IN_PRODUCTION -> 403", r.status_code == 403, r)
        r = c.patch(url, json={"status": "COMPLETED"}, headers=SCM)
        check("SCM ubah ke COMPLETED -> 403", r.status_code == 403, r)
        r = c.patch(url, json={"status": "CONFIRMED"}, headers=SCM)
        check("SCM ubah ke CONFIRMED (milik CRM) -> 403", r.status_code == 403, r)
        r = c.patch(url, json={"status": "COMPLETED"}, headers=FINANCE)
        check("Keuangan COMPLETED langsung dari CONFIRMED -> 409", r.status_code == 409, r)
        r = c.patch(url, json={"status": "IN_PRODUCTION", "note": "Mulai produksi"}, headers=SCM)
        check("SCM -> IN_PRODUCTION", r.status_code == 200 and r.json()["status"] == "IN_PRODUCTION", r)
        r = c.patch(url, json={"status": "IN_PRODUCTION"}, headers=SCM)
        check("Kirim ulang status sama -> 200 (aman)", r.status_code == 200, r)
        r = c.patch(url, json={"status": "READY_TO_SHIP"}, headers=SCM)
        check("SCM -> READY_TO_SHIP", r.status_code == 200, r)

        simulate_down("FINANCE")
        r = c.patch(url, json={"status": "SHIPPED"}, headers=SCM)
        body = r.json()
        check("SHIPPED tetap tersimpan walau Keuangan mati",
              r.status_code == 200 and body["status"] == "SHIPPED", r)
        check("sync_status PENDING & invoice_id kosong",
              body["sync_status"] == "PENDING" and body["invoice_id"] is None, r)
        r = c.patch(url, json={"status": "COMPLETED"}, headers=FINANCE)
        check("COMPLETED sebelum invoice tercatat -> 409", r.status_code == 409, r)
        r = c.post(f"/v1/sales-orders/{oid}/retry-sync")
        check("Retry saat Keuangan masih mati -> tetap PENDING", r.json()["sync_status"] == "PENDING", r)
        r = c.get("/v1/sales-orders", params={"sync_status": "PENDING"})
        check("Filter sync_status=PENDING menemukan pesanan", any(o["id"] == oid for o in r.json()), r)
        simulate_down()
        r = c.post(f"/v1/sales-orders/{oid}/retry-sync")
        body = r.json()
        check("Retry berhasil -> invoice_id terisi & SYNCED",
              body["invoice_id"] and body["sync_status"] == "SYNCED", r)

        r = c.patch(url, json={"status": "COMPLETED", "note": "Lunas"}, headers=FINANCE)
        body = r.json()
        check("Keuangan -> COMPLETED", r.status_code == 200 and body["status"] == "COMPLETED", r)
        check("completed_at terisi", body["completed_at"] is not None, r)
        history = [h["to_status"] for h in body["status_history"]]
        check("Riwayat status lengkap 6 tahap",
              history == ["DRAFT", "CONFIRMED", "IN_PRODUCTION", "READY_TO_SHIP", "SHIPPED", "COMPLETED"], r)
        check("Riwayat mencatat modul pelaku",
              [h["changed_by"] for h in body["status_history"]]
              == ["CRM", "CRM", "SCM", "SCM", "SCM", "FINANCE"], r)

        # ------------------------------------------------------------------
        section("5. Cek kredit ditolak & jalur pintas stok")
        big = make_approved_quotation(c, customer_id, [{"product_id": "HYD-002", "quantity": 41}])  # 51.250.000
        r = c.post("/v1/sales-orders", json={"quotation_id": big["id"]})
        big_order = r.json()["id"]
        r = c.post(f"/v1/sales-orders/{big_order}/confirm")
        check("Pesanan > limit kredit ditolak (422 CREDIT_LIMIT_EXCEEDED)",
              r.status_code == 422 and r.json()["error"]["code"] == "CREDIT_LIMIT_EXCEEDED", r)

        small = make_approved_quotation(c, customer_id, [{"product_id": "OIL-001", "quantity": 10}])  # 450.000
        small_order = c.post("/v1/sales-orders", json={"quotation_id": small["id"]}).json()["id"]
        simulate_down("SCM")
        r = c.post(f"/v1/sales-orders/{small_order}/confirm")
        body = r.json()
        check("SCM mati -> tetap CONFIRMED tapi PENDING",
              body["status"] == "CONFIRMED" and body["sync_status"] == "PENDING", r)
        simulate_down()
        r = c.post(f"/v1/sales-orders/{small_order}/retry-sync")
        check("Retry perintah produksi -> SYNCED",
              r.json()["sync_status"] == "SYNCED" and r.json()["production_request_id"], r)
        r = c.patch(f"/v1/sales-orders/{small_order}/status", json={"status": "READY_TO_SHIP"}, headers=SCM)
        check("Jalur pintas CONFIRMED -> READY_TO_SHIP", r.status_code == 200, r)

        # ------------------------------------------------------------------
        section("6. Komplain")
        r = c.post("/v1/complaints", json={
            "sales_order_id": oid, "category": "QUALITY", "description": "Tanpa nomor lot"})
        check("Komplain kualitas tanpa lot_no ditolak (400)", r.status_code == 400, r)
        r = c.post("/v1/complaints", json={"lot_no": "LOT-2026-11-014",
            "sales_order_id": oid, "category": "QUALITY", "priority": "HIGH",
            "description": "Kampas rem cepat aus setelah 2 minggu",
        })
        body = r.json()
        check("Komplain kualitas otomatis diteruskan ke SCM",
              r.status_code == 201 and body["forwarded_to_scm"] and body["scm_reference_id"], r)
        cid = body["id"]
        r = c.patch(f"/v1/complaints/{cid}", json={"status": "RESOLVED"})
        check("CRM tidak boleh ubah status komplain yang ditangani SCM (409)", r.status_code == 409, r)
        r = c.patch(f"/v1/crm/complaints/{cid}/status", json={"status": "IN_PROGRESS"}, headers=FINANCE)
        check("Keuangan tidak boleh callback komplain (403)", r.status_code == 403, r)
        r = c.patch(f"/v1/crm/complaints/{cid}/status", json={"status": "IN_PROGRESS", "note": "Dicek QC"}, headers=SCM)
        check("SCM -> IN_PROGRESS", r.status_code == 200 and r.json()["status"] == "IN_PROGRESS", r)
        r = c.patch(f"/v1/crm/complaints/{cid}/status",
                    json={"status": "REPLACEMENT_SENT", "note": "Pengganti dikirim"}, headers=SCM)
        check("SCM -> REPLACEMENT_SENT", r.status_code == 200, r)
        r = c.patch(f"/v1/crm/complaints/{cid}/status", json={"status": "RESOLVED"}, headers=SCM)
        check("SCM -> RESOLVED, resolved_at terisi", r.json().get("resolved_at") is not None, r)
        r = c.patch(f"/v1/crm/complaints/{cid}/status", json={"status": "IN_PROGRESS"}, headers=SCM)
        check("Komplain RESOLVED tidak bisa diubah (409)", r.status_code == 409, r)

        r = c.post("/v1/complaints", json={
            "sales_order_id": oid, "category": "DELIVERY", "description": "Barang datang terlambat 3 hari",
        })
        delivery_id = r.json()["id"]
        check("Komplain pengiriman tidak diteruskan ke SCM", r.json()["forwarded_to_scm"] is False, r)
        r = c.patch(f"/v1/complaints/{delivery_id}", json={"status": "RESOLVED", "resolution_note": "Diberi potongan ongkir"})
        check("CRM menyelesaikan komplain pengiriman", r.json()["status"] == "RESOLVED", r)

        simulate_down("SCM")
        r = c.post("/v1/complaints", json={
            "sales_order_id": small_order, "category": "QUALITY", "lot_no": "LOT-A", "description": "Filter oli bocor",
        })
        body = r.json()
        check("SCM mati -> komplain tersimpan, forward_error terisi",
              r.status_code == 201 and not body["forwarded_to_scm"] and body["forward_error"], r)
        simulate_down()
        r = c.post(f"/v1/complaints/{body['id']}/forward")
        check("Teruskan ulang ke SCM berhasil", r.status_code == 200 and r.json()["forwarded_to_scm"], r)

        # ------------------------------------------------------------------
        section("7. Endpoint untuk modul lain")
        r = c.get(f"/v1/customers/{customer_id}")
        check("GET /customers/{id} berisi limit kredit & kontak",
              r.json()["credit_limit"] == 50_000_000 and len(r.json()["contacts"]) == 1, r)
        r = c.get("/v1/sales-orders", params={"customer_id": customer_id})
        check("GET /sales-orders berisi item yang dibeli",
              all(len(o["items"]) > 0 for o in r.json()), r)
        period = f"{datetime.now():%Y-%m}"
        r = c.get("/v1/sales-performance", params={"period": period}, headers=HRM)
        row = next((s for s in r.json().get("sales", []) if s["sales_id"] == "EMP-005"), None)
        check("Performa sales untuk HRM: sales 1 omzet lunas 15.830.000",
              row is not None and row["total_sales"] == 15_830_000 and row["completed_orders"] == 1, r)
        r = c.get("/v1/sales-performance", params={"period": "2026-13"})
        check("Format periode salah ditolak (400)", r.status_code == 400, r)

        # ------------------------------------------------------------------
        section("8. Dashboard")
        r = c.get("/v1/dashboard/summary")
        d = r.json()
        check("Dashboard bisa dibuka", r.status_code == 200, r)
        check("total_paid = 15.830.000", d.get("total_paid") == 15_830_000, r)
        check("total_sales = 15.830.000 + 450.000",
              d.get("total_sales") == 15_830_000 + 450_000, r)
        check("Pesanan per status: COMPLETED 1, READY_TO_SHIP 1, DRAFT 1",
              d["orders_by_status"]["COMPLETED"] == 1
              and d["orders_by_status"]["READY_TO_SHIP"] == 1
              and d["orders_by_status"]["DRAFT"] == 1, r)
        check("Komplain terbuka = 1", d.get("open_complaints") == 1, r)
        check("Konversi lead 100% (1 WON, 0 LOST)",
              d["lead_conversion"]["won"] == 1 and d["lead_conversion"]["conversion_rate"] == 100.0, r)
        check("Penjualan per sales berisi sales 1",
              any(s["sales_id"] == "EMP-005" for s in d["sales_performance"]), r)

        # ------------------------------------------------------------------
        section("9. Kontrak SCM: endpoint /crm/orders, status milik SCM, termin")
        q9 = make_approved_quotation(c, customer_id, [{"product_id": "OIL-001", "quantity": 100}])  # 4.500.000
        r = c.post("/v1/sales-orders", json={
            "quotation_id": q9["id"], "payment_term_days": 45, "required_date": "2026-12-10",
        })
        o9 = r.json()
        check("Termin 45 hari & tanggal kebutuhan tersimpan",
              r.status_code == 201 and o9["payment_term_days"] == 45 and o9["required_date"] == "2026-12-10", r)
        r = c.post(f"/v1/sales-orders/{o9['id']}/confirm")
        check("Konfirmasi pesanan -> CONFIRMED", r.status_code == 200 and r.json()["status"] == "CONFIRMED", r)
        ref = o9["order_number"]
        scm_url = f"/v1/crm/orders/{ref}/status"       # alamat yang ditulis proposal SCM
        SCM_BEARER = SCM

        r = c.get(f"/v1/sales-orders/{ref}")
        check("Pesanan bisa dibuka lewat nomor pesanan (bukan hanya id)", r.status_code == 200 and r.json()["id"] == o9["id"], r)
        r = c.patch(scm_url, json={"order_id": ref, "status": "MATERIAL_READY"}, headers=SCM)
        check("SCM MATERIAL_READY -> IN_PRODUCTION via /crm/orders/{nomor}/status",
              r.status_code == 200 and r.json()["status"] == "IN_PRODUCTION"
              and r.json()["production_status"] == "MATERIAL_READY", r)
        r = c.patch(scm_url, json={"status": "PRODUCED"}, headers=SCM_BEARER)
        check("SCM PRODUCED -> READY_TO_SHIP, autentikasi Bearer diterima",
              r.status_code == 200 and r.json()["status"] == "READY_TO_SHIP", r)
        r = c.patch(scm_url, json={"status": "PRODUCED"}, headers={"Authorization": "Bearer salah"})
        check("Bearer salah -> 401", r.status_code == 401, r)
        r = c.patch(scm_url, json={
            "order_id": ref, "status": "SHIPPED", "shipped_qty": 100,
            "shipped_at": "2026-12-12", "shipment_no": "SHP-001",
        }, headers=SCM)
        body = r.json()
        check("SCM SHIPPED (payload lengkap seperti proposal SCM) diterima",
              r.status_code == 200 and body["status"] == "SHIPPED", r)
        check("shipment_no tersimpan & invoice otomatis terbit",
              body["shipment_no"] == "SHP-001" and body["invoice_id"] and body["invoice_number"]
              and body["payment_status"] == "UNPAID" and body["invoice_total"] == 4_995_000
              and body["outstanding_amount"] == 4_995_000, r)
        check("Catatan riwayat memuat nomor pengiriman",
              "SHP-001" in (body["status_history"][-1]["note"] or ""), r)
        invoice_no = body["invoice_number"]

        # ------------------------------------------------------------------
        section("10. Kontrak Keuangan: callback pembayaran invoice")
        pay_url = f"/api/v1/external/invoices/{invoice_no}/payment-callback"   # alamat di proposal Keuangan
        r = c.post(pay_url, json={"status": "PAID"})
        check("Callback tanpa kunci -> 401", r.status_code == 401, r)
        r = c.post(pay_url, json={"status": "PAID"}, headers=SCM)
        check("Callback dari SCM -> 403 (hanya Keuangan)", r.status_code == 403, r)
        r = c.post("/api/v1/external/invoices/TIDAK-ADA/payment-callback", json={"status": "PAID"}, headers=FINANCE)
        check("Invoice tidak dikenal -> 404", r.status_code == 404, r)
        r = c.post(pay_url, json={"sales_order_id": ref, "status": "PARTIAL", "paid_minor": 1_000_000,
                                    "outstanding_minor": 3_995_000, "currency": "IDR"}, headers=FINANCE)
        check("Pembayaran sebagian dicatat, pesanan tetap SHIPPED",
              r.status_code == 200 and r.json()["payment_status"] == "PARTIAL"
              and r.json()["paid_amount"] == 1_000_000 and r.json()["status"] == "SHIPPED", r)
        r = c.post(pay_url, json={"sales_order_id": ref, "status": "PARTIAL", "paid_minor": 1_000_000,
                                    "outstanding_minor": 3_995_000}, headers=FINANCE)
        check("Callback PARTIAL diulang tidak menggandakan pembayaran", r.json()["paid_amount"] == 1_000_000, r)
        r = c.post(pay_url, json={"sales_order_id": "SO-LAIN", "status": "PAID"}, headers=FINANCE)
        check("sales_order_id tidak cocok -> 409", r.status_code == 409, r)
        r = c.post(pay_url, json={"sales_order_id": ref, "status": "PAID", "paid_minor": 3_995_000,
                                    "outstanding_minor": 0},
                   headers={**FINANCE, "Idempotency-Key": f"invoice:{ref}:payment:1"})
        body = r.json()
        check("Lunas (PAID) -> pesanan COMPLETED, completed_at & paid_at terisi",
              r.status_code == 200 and body["status"] == "COMPLETED"
              and body["completed_at"] and body["paid_at"], r)
        check("paid_amount = total dibayar, sisa 0",
              body["paid_amount"] == 4_995_000 and body["outstanding_amount"] == 0, r)
        history_len = len(body["status_history"])
        r = c.post(pay_url, json={"sales_order_id": ref, "status": "PARTIAL", "paid_minor": 1_000_000,
                                    "outstanding_minor": 3_995_000}, headers=FINANCE)
        check("Callback lama yang terlambat tidak memundurkan status lunas",
              r.json()["payment_status"] == "PAID" and r.json()["paid_amount"] == 4_995_000, r)
        r = c.post(pay_url, json={"status": "PAID"}, headers=FINANCE)
        check("Callback PAID dikirim ulang aman (riwayat tidak bertambah)",
              r.status_code == 200 and len(r.json()["status_history"]) == history_len, r)
        r = c.patch(f"/sales-orders/{ref}/status", json={"status": "COMPLETED"}, headers=FINANCE)
        check("PATCH /sales-orders/{id}/status tanpa /v1 (alamat Keuangan) juga jalan", r.status_code == 200, r)
        r = c.post(f"/v1/invoices/{invoice_no}/payment-callback", json={"status": "PAID"}, headers=FINANCE)
        check("Callback pembayaran tidak dilayani di /v1/invoices/{no}/payment-callback", r.status_code == 404, r)

        # ------------------------------------------------------------------
        section("11. SCM melompat maju & CRM membaca status SCM")
        q11 = make_approved_quotation(c, customer_id, [{"product_id": "OIL-001", "quantity": 10}])
        o11 = c.post("/v1/sales-orders", json={"quotation_id": q11["id"]}).json()
        c.post(f"/v1/sales-orders/{o11['id']}/confirm")
        url11 = f"/v1/sales-orders/{o11['order_number']}/status"
        r = c.patch(url11, json={"status": "SHIPPED", "shipment_no": "SHP-011"}, headers=SCM)
        check("SCM melapor SHIPPED langsung dari CONFIRMED -> diterima (SCM hanya kirim SHIPPED)",
              r.status_code == 200 and r.json()["status"] == "SHIPPED" and r.json()["invoice_id"], r)
        check("Riwayat mencatat lompatan",
              "Melompat" in (r.json()["status_history"][-1]["note"] or ""), r)
        r = c.patch(url11, json={"status": "IN_PRODUCTION"}, headers=SCM)
        check("Mundur SHIPPED -> IN_PRODUCTION tetap ditolak (409)", r.status_code == 409, r)
        r = c.patch(url11, json={"status": "TIDAK_ADA"}, headers=SCM)
        check("Status tidak dikenal -> 400", r.status_code == 400, r)

        q12 = make_approved_quotation(c, customer_id, [{"product_id": "OIL-001", "quantity": 5}])
        o12 = c.post("/v1/sales-orders", json={"quotation_id": q12["id"]}).json()
        conf12 = c.post(f"/v1/sales-orders/{o12['id']}/confirm").json()
        pr12 = conf12["production_request_id"]
        r = c.post(f"/v1/sales-orders/{o12['id']}/sync-scm")
        check("sync-scm: SCM masih MATERIAL_READY -> IN_PRODUCTION",
              r.status_code == 200 and r.json()["status"] == "IN_PRODUCTION"
              and r.json()["production_status"] == "MATERIAL_READY", r)
        scm_client.MOCK_PRODUCTION_STATUS[pr12] = {"status": "PRODUCED"}
        r = c.post(f"/v1/sales-orders/{o12['id']}/sync-scm")
        check("sync-scm: SCM PRODUCED -> READY_TO_SHIP", r.json()["status"] == "READY_TO_SHIP", r)
        scm_client.MOCK_PRODUCTION_STATUS[pr12] = {"status": "SHIPPED", "shipment_no": "SHP-012"}
        r = c.post(f"/v1/sales-orders/{o12['id']}/sync-scm")
        check("sync-scm: SCM SHIPPED -> SHIPPED + invoice terbit + nomor kirim",
              r.json()["status"] == "SHIPPED" and r.json()["invoice_id"] and r.json()["shipment_no"] == "SHP-012", r)
        r = c.post(f"/v1/sales-orders/{o12['id']}/sync-scm")
        check("sync-scm diulang aman (status tidak berubah)", r.status_code == 200 and r.json()["status"] == "SHIPPED", r)
        simulate_down("SCM")
        r = c.post(f"/v1/sales-orders/{o12['id']}/sync-scm")
        check("sync-scm saat SCM mati -> 503", r.status_code == 503, r)
        simulate_down()

        # ------------------------------------------------------------------
        section("12. Komplain: status SCM dibaca CRM")
        r = c.post("/v1/complaints", json={
            "sales_order_id": o12["id"], "category": "QUALITY", "lot_no": "LOT-B", "description": "Filter oli bocor di sambungan",
        })
        cmp_id, cmp_ref = r.json()["id"], r.json()["scm_reference_id"]
        r = c.post(f"/v1/complaints/{cmp_id}/sync-scm")
        check("sync-scm komplain: RECEIVED -> tetap OPEN, scm_status dicatat",
              r.status_code == 200 and r.json()["status"] == "OPEN" and r.json()["scm_status"] == "RECEIVED", r)
        scm_client.MOCK_COMPLAINT_STATUS[cmp_ref] = {"status": "INVESTIGATING", "note": "Sedang dicek QC"}
        r = c.post(f"/v1/complaints/{cmp_id}/sync-scm")
        check("sync-scm komplain: INVESTIGATING -> IN_PROGRESS + catatan",
              r.json()["status"] == "IN_PROGRESS" and "Sedang dicek QC" in (r.json()["resolution_note"] or ""), r)
        r = c.patch(f"/v1/crm/complaints/{cmp_id}/status", json={"status": "RESOLVED"}, headers=SCM)
        check("Callback SCM RESOLVED tetap diterima", r.status_code == 200 and r.json()["status"] == "RESOLVED", r)
        r = c.post(f"/v1/complaints/{cmp_id}/sync-scm")
        check("sync-scm setelah RESOLVED tidak memundurkan status", r.json()["status"] == "RESOLVED", r)
        r = c.post("/v1/complaints", json={
            "sales_order_id": o12["id"], "category": "QUALITY", "lot_no": "LOT-C", "description": "Kemasan filter rusak",
        })
        r = c.patch(f"/v1/crm/complaints/{r.json()['id']}/status", json={"status": "INVESTIGATING"}, headers=SCM)
        check("Callback pakai nama status SCM (INVESTIGATING) -> IN_PROGRESS",
              r.status_code == 200 and r.json()["status"] == "IN_PROGRESS", r)

        r = c.post("/v1/complaints", json={"sales_order_id": o12["id"], "category": "QUALITY",
                                            "lot_no": "LOT-F", "description": "Seal filter sobek"})
        k = r.json()
        for sent, stored in (("DIPROSES", "IN_PROGRESS"), ("PENGGANTIAN_DIKIRIM", "REPLACEMENT_SENT"),
                             ("SELESAI", "RESOLVED")):
            r = c.patch(f"/v1/crm/complaints/{k['complaint_number']}/status",
                        json={"status": sent, "decision": "PENGGANTIAN"}, headers=SCM)
            check(f"PATCH /v1/crm/complaints/{{nomor}}/status: {sent} -> {stored}",
                  r.status_code == 200 and r.json()["status"] == stored and r.json()["lot_no"] == "LOT-F", r)

        # ------------------------------------------------------------------
        section("13. Kontrak HRM: kode karyawan EMP-xxx & komisi")
        r = c.get("/v1/sales-staff")
        check("Daftar sales memakai kode EMP-xxx (teks)",
              r.status_code == 200 and all(str(e["id"]).startswith("EMP-") for e in r.json()), r)
        r = c.post("/v1/leads", json={"company_name": "PT Kode Teks", "estimated_value": 1, "sales_id": "EMP-006"})
        check("Lead dengan sales_id EMP-006 diterima", r.status_code == 201 and r.json()["sales_id"] == "EMP-006", r)
        r = c.post("/v1/leads", json={"company_name": "PT Sales Tak Dikenal", "estimated_value": 1, "sales_id": "EMP-999"})
        check("sales_id yang tidak ada di HRM ditolak (400)", r.status_code == 400, r)
        r = c.get("/v1/sales-commissions", params={"period": period}, headers=HRM)
        rate = config.COMMISSION_RATE_PERCENT
        row = next((x for x in r.json().get("sales", []) if x["sales_id"] == "EMP-005"), None)
        check("GET /sales-commissions (nama lain sales-performance) berisi komisi",
              r.status_code == 200 and row is not None
              and row["commission_amount"] == round(row["total_sales"] * rate / 100)
              and r.json()["commission_rate_percent"] == rate, r)
        r2 = c.get("/v1/sales-performance", params={"period": period}, headers=HRM)
        check("sales-performance dan sales-commissions sama persis", r2.json() == r.json(), r2)

        # ------------------------------------------------------------------
        section("14. DP (uang muka) -> Keuangan /customer-advances")
        q14 = make_approved_quotation(c, customer_id, [{"product_id": "OIL-001", "quantity": 20}])  # 900.000
        o14 = c.post("/v1/sales-orders", json={"quotation_id": q14["id"]}).json()
        r = c.post(f"/v1/sales-orders/{o14['id']}/advance", json={"amount": 300_000})
        check("DP pada pesanan DRAFT ditolak (409)", r.status_code == 409, r)
        c.post(f"/v1/sales-orders/{o14['id']}/confirm")
        r = c.post(f"/v1/sales-orders/{o14['id']}/advance", json={"amount": 5_000_000})
        check("DP melebihi total pesanan ditolak (422 DP_AMOUNT_INVALID)",
              r.status_code == 422 and r.json()["error"]["code"] == "DP_AMOUNT_INVALID", r)
        r = c.post(f"/v1/sales-orders/{o14['id']}/advance", json={"amount": 0})
        check("DP bernilai 0 ditolak (400)", r.status_code == 400, r)
        r = c.post(f"/v1/sales-orders/{o14['id']}/advance", json={"amount": 300_000})
        body = r.json()
        check("DP dicatat & dikirim ke Keuangan (advance_reference terisi, SYNCED)",
              r.status_code == 200 and body["advance_amount"] == 300_000
              and body["advance_reference"] and body["sync_status"] == "SYNCED", r)
        r = c.post(f"/v1/sales-orders/{o14['id']}/advance", json={"amount": 100_000})
        check("DP kedua pada pesanan yang sama ditolak (satu pesanan satu DP, 409)", r.status_code == 409, r)

        q14b = make_approved_quotation(c, customer_id, [{"product_id": "OIL-001", "quantity": 10}])  # 450.000
        o14b = c.post("/v1/sales-orders", json={"quotation_id": q14b["id"]}).json()
        c.post(f"/v1/sales-orders/{o14b['id']}/confirm")
        simulate_down("FINANCE")
        r = c.post(f"/v1/sales-orders/{o14b['id']}/advance", json={"amount": 100_000})
        body = r.json()
        check("Keuangan mati -> DP tetap tersimpan di CRM tapi PENDING",
              r.status_code == 200 and body["advance_amount"] == 100_000
              and body["advance_reference"] is None and body["sync_status"] == "PENDING", r)
        simulate_down()
        r = c.post(f"/v1/sales-orders/{o14b['id']}/retry-sync")
        check("Kirim ulang -> DP tercatat di Keuangan, SYNCED",
              r.json()["advance_reference"] and r.json()["sync_status"] == "SYNCED", r)

        q14c = make_approved_quotation(c, customer_id, [{"product_id": "OIL-001", "quantity": 5}])
        o14c = c.post("/v1/sales-orders", json={"quotation_id": q14c["id"]}).json()
        c.post(f"/v1/sales-orders/{o14c['id']}/confirm")
        r = c.patch(f"/v1/sales-orders/{o14c['order_number']}/status", json={"status": "SHIPPED"}, headers=SCM)
        shipped14 = r.json()
        r = c.post(f"/v1/sales-orders/{o14c['id']}/advance", json={"amount": 50_000})
        check("DP setelah SHIPPED (invoice sudah terbit) ditolak (409)", r.status_code == 409, r)

        # ------------------------------------------------------------------
        section("15. Keputusan komplain & credit note -> Keuangan /credit-notes")
        r = c.post("/v1/complaints", json={"sales_order_id": shipped14["id"], "category": "QUALITY", "lot_no": "LOT-D",
                                            "description": "Filter oli bocor lagi"})
        qc = r.json()
        dec = f"/v1/complaints/{qc['id']}/decision"
        r = c.patch(dec, json={"decision": "POTONGAN_HARGA", "credit_amount": 100_000})
        check("Sebelum SCM memutuskan -> 409", r.status_code == 409, r)
        r = c.patch(f"/v1/crm/complaints/{qc['id']}/status",
                    json={"status": "DIPROSES", "decision": "PENGGANTIAN"}, headers=SCM)
        check("Keputusan SCM tersimpan", r.json()["scm_decision"] == "PENGGANTIAN", r)
        r = c.patch(dec, json={"decision": "POTONGAN_HARGA"})
        check("POTONGAN_HARGA keputusan SCM PENGGANTIAN tanpa note ditolak (422 CREDIT_NOTE_NOTE_REQUIRED)",
              r.status_code == 422 and r.json()["error"]["code"] == "CREDIT_NOTE_NOTE_REQUIRED", r)
        r = c.patch(dec, json={"decision": "POTONGAN_HARGA", "note": "Barang tidak diganti"})
        check("POTONGAN_HARGA tanpa credit_amount ditolak (422 CREDIT_NOTE_AMOUNT_INVALID)",
              r.status_code == 422 and r.json()["error"]["code"] == "CREDIT_NOTE_AMOUNT_INVALID", r)
        r = c.patch(dec, json={"decision": "POTONGAN_HARGA", "credit_amount": 99_000_000,
                               "note": "Barang tidak diganti"})
        check("Potongan melebihi total pesanan ditolak (422 CREDIT_NOTE_AMOUNT_INVALID)",
              r.status_code == 422 and r.json()["error"]["code"] == "CREDIT_NOTE_AMOUNT_INVALID", r)
        r = c.patch(dec, json={"decision": "TIDAK_ADA"})
        check("Keputusan tidak dikenal ditolak (400)", r.status_code == 400, r)

        r = c.post("/v1/complaints", json={"sales_order_id": shipped14["id"], "category": "DELIVERY",
                                            "description": "Barang datang terlambat"})
        r = c.patch(f"/v1/complaints/{r.json()['id']}/decision", json={"decision": "POTONGAN_HARGA", "credit_amount": 10_000})
        check("Potongan harga untuk komplain non-kualitas ditolak (400)", r.status_code == 400, r)

        no_inv = c.post("/v1/complaints", json={"sales_order_id": o14["id"], "category": "QUALITY", "lot_no": "LOT-E",
                                                "description": "Kemasan filter penyok"}).json()
        r = c.patch(f"/v1/complaints/{no_inv['id']}/decision", json={"decision": "POTONGAN_HARGA", "credit_amount": 10_000})
        check("Pesanan belum punya invoice -> credit note belum bisa dibuat (409)", r.status_code == 409, r)

        r = c.patch(dec, json={"decision": "DITOLAK"})
        check("Staf tidak boleh menimpa keputusan SCM (409)", r.status_code == 409, r)
        r = c.patch(dec, json={"decision": "POTONGAN_HARGA", "credit_amount": 100_000})
        check("SCM PENGGANTIAN: potongan tanpa alasan ditolak (422 CREDIT_NOTE_NOTE_REQUIRED)",
              r.status_code == 422 and r.json()["error"]["code"] == "CREDIT_NOTE_NOTE_REQUIRED", r)
        r = c.patch(dec, json={"decision": "PENGGANTIAN", "note": "Kirim barang pengganti"})
        check("Keputusan PENGGANTIAN tersimpan tanpa credit note",
              r.status_code == 200 and r.json()["decision"] == "PENGGANTIAN" and r.json()["credit_note_id"] is None, r)

        simulate_down("FINANCE")
        r = c.patch(dec, json={"decision": "POTONGAN_HARGA", "credit_amount": 100_000, "note": "Disepakati pelanggan"})
        body = r.json()
        check("Keuangan mati -> keputusan tersimpan, credit_note_error terisi",
              r.status_code == 200 and body["decision"] == "POTONGAN_HARGA" and body["credit_amount"] == 100_000
              and body["credit_note_id"] is None and body["credit_note_error"], r)
        simulate_down()
        r = c.post(f"/v1/complaints/{qc['id']}/credit-note")
        check("Kirim ulang -> credit note terbit (credit_note_id terisi)",
              r.status_code == 200 and r.json()["credit_note_id"], r)
        r = c.patch(dec, json={"decision": "LAINNYA"})
        check("Keputusan tidak bisa diubah setelah credit note terbit (409)", r.status_code == 409, r)
        r = c.post(f"/v1/complaints/{qc['id']}/credit-note")
        check("Credit note tidak bisa dikirim dua kali (400)", r.status_code == 400, r)

        # ------------------------------------------------------------------
        section("16. Permintaan tenaga kerja -> HRM")
        job = {"position": "Staf Sales", "department": "Sales", "quantity": 2,
               "estimated_salary": 6_500_000, "reason": "Ekspansi distributor", "requested_by": "Budi"}
        r = c.post("/v1/manpower-requests", json=job)
        mp = r.json()
        check("Permintaan dibuat & otomatis terkirim ke HRM (BELUM_CEK)",
              r.status_code == 201 and mp["sent_to_hrm"] and mp["hrm_reference_id"]
              and mp["hrm_status"] == "BELUM_CEK" and mp["request_code"].startswith("MR-CRM-"), r)
        check("Biaya per bulan = jumlah x estimasi gaji (13.000.000)", mp["total_monthly_cost"] == 13_000_000, r)
        r = c.post("/v1/manpower-requests", json={**job, "quantity": 0})
        check("Jumlah orang 0 ditolak (400)", r.status_code == 400, r)
        r = c.post("/v1/manpower-requests", json={**job, "estimated_salary": 0})
        check("Estimasi gaji 0 ditolak (400)", r.status_code == 400, r)

        hrm_client.MOCK_MANPOWER_STATUS[mp["hrm_reference_id"]] = {"status": "OPEN", "finance_reference": "FIN-BGT-001"}
        r = c.post(f"/v1/manpower-requests/{mp['id']}/sync-hrm")
        check("Baca dari HRM: anggaran disetujui -> OPEN + referensi Keuangan",
              r.status_code == 200 and r.json()["hrm_status"] == "OPEN" and r.json()["finance_reference"] == "FIN-BGT-001", r)

        simulate_down("HRM")
        r = c.post("/v1/manpower-requests", json={**job, "position": "Admin Penjualan", "quantity": 1})
        down = r.json()
        check("HRM mati -> permintaan tersimpan, belum terkirim, send_error terisi",
              r.status_code == 201 and down["sent_to_hrm"] is False and down["send_error"], r)
        r = c.post(f"/v1/manpower-requests/{down['id']}/sync-hrm")
        check("Baca status sebelum terkirim ditolak (422 MANPOWER_NOT_SENT)",
              r.status_code == 422 and r.json()["error"]["code"] == "MANPOWER_NOT_SENT", r)
        r = c.get("/v1/manpower-requests", params={"sent_to_hrm": "false"})
        check("Filter sent_to_hrm=false menemukan permintaan tertunda", any(x["id"] == down["id"] for x in r.json()), r)
        simulate_down()
        r = c.post(f"/v1/manpower-requests/{down['id']}/send")
        check("Kirim ulang setelah HRM pulih -> terkirim",
              r.status_code == 200 and r.json()["sent_to_hrm"] and r.json()["hrm_reference_id"], r)
        r = c.post(f"/v1/manpower-requests/{down['id']}/send")
        check("Kirim ulang yang sudah terkirim ditolak (422 MANPOWER_ALREADY_SENT)",
              r.status_code == 422 and r.json()["error"]["code"] == "MANPOWER_ALREADY_SENT", r)
        ref_down = c.get(f"/v1/manpower-requests/{down['id']}").json()["hrm_reference_id"]
        hrm_client.MOCK_MANPOWER_STATUS[ref_down] = {"status": "REJECTED"}
        r = c.post(f"/v1/manpower-requests/{down['id']}/sync-hrm")
        check("Baca dari HRM: anggaran ditolak -> REJECTED", r.json()["hrm_status"] == "REJECTED", r)
        r = c.get("/v1/manpower-requests", params={"hrm_status": "rejected"})
        check("Filter hrm_status=REJECTED", [x["id"] for x in r.json()] == [down["id"]], r)
        simulate_down("HRM")
        r = c.post(f"/v1/manpower-requests/{mp['id']}/sync-hrm")
        check("Baca status saat HRM mati -> 503", r.status_code == 503, r)
        simulate_down()
        r = c.get("/v1/manpower-requests/9999")
        check("Permintaan tidak ada -> 404", r.status_code == 404, r)

    with TestClient(app) as c:
        section("17. Kontrak bersama: DP > 50 juta, error, alamat & akses mitra")
        cust_code = c.get(f"/v1/customers/{customer_id}").json()["code"]
        check("GET /customers/{kode} tanpa /v1 tanpa kunci -> 401", c.get(f"/customers/{cust_code}").status_code == 401)
        r = c.get(f"/customers/{cust_code}", headers=HRM)
        check("GET /customers/{kode} tanpa /v1 berisi credit_limit_minor & IDR",
              r.status_code == 200 and r.json()["credit_limit_minor"] == 50_000_000 and r.json()["currency"] == "IDR", r)
        c.put(f"/v1/customers/{customer_id}", json={"credit_limit": 500_000_000})
        qb = make_approved_quotation(c, customer_id, [{"product_id": "HYD-002", "quantity": 41}])
        ob = c.post("/v1/sales-orders", json={"quotation_id": qb["id"]}).json()
        r = c.post(f"/v1/sales-orders/{ob['id']}/confirm")
        check("Pelanggan lama, pesanan > Rp50 juta -> tetap wajib DP",
              r.json()["dp_pending"] and r.json()["production_request_id"] is None, r)
        simulate_down("FINANCE")
        c.post(f"/v1/sales-orders/{ob['id']}/advance", json={"amount": 15_375_000})
        check("DP belum sampai Keuangan -> belum boleh produksi",
              c.get(f"/v1/sales-orders/{ob['id']}").json()["production_request_id"] is None)
        simulate_down()
        r = c.post(f"/v1/sales-orders/{ob['id']}/retry-sync")
        check("Retry: DP terkirim lalu pesanan diteruskan ke SCM",
              r.json()["advance_reference"] and r.json()["production_request_id"], r)
        check("GET /sales-orders/{nomor} tanpa /v1 tanpa kunci -> 401",
              c.get(f"/sales-orders/{ob['order_number']}").status_code == 401)
        r = c.get(f"/sales-orders/{ob['order_number']}", headers={**HRM, "X-Request-ID": "uji-123"})
        check("GET /sales-orders/{nomor} tanpa /v1 (ber-kunci), X-Request-ID diteruskan",
              r.status_code == 200 and r.headers.get("X-Request-ID") == "uji-123", r)
        r = c.get("/v1/customers/9999")
        check("Bentuk error bersama {error: {code, message, request_id}}",
              r.json()["error"]["code"] == "NOT_FOUND" and r.json()["error"]["request_id"], r)
        r = c.get("/v1/finance/aging")
        check("Aging piutang bisa dibaca",
              r.status_code == 200 and r.json()["currency"] == "IDR" and "buckets_minor" in r.json(), r)
        simulate_down("FINANCE")
        r = c.get("/v1/finance/aging")
        check("Aging saat Keuangan mati -> 503", r.status_code == 503, r)
        simulate_down()

        section("18. HRM mengambil komisi: /oauth/token + /v1/sales/komisi")
        url_k = f"/v1/sales/komisi?periode={datetime.now():%Y-%m}"
        check("Tanpa token -> 401", c.get(url_k).status_code == 401)
        r = c.post("/oauth/token", json={"client_id": "hrm_kel12", "client_secret": "salah", "grant_type": "client_credentials"})
        check("Secret salah -> 401", r.status_code == 401, r)
        check("grant_type kosong -> 400", c.post("/oauth/token", json={"client_id": "hrm_kel12", "client_secret": "rahasia-hrm-uji"}).status_code == 400)
        r = c.post("/oauth/token", json={"client_id": "hrm_kel12", "client_secret": "rahasia-hrm-uji", "grant_type": "client_credentials"})
        check("HRM mendapat token (body JSON)", r.status_code == 200 and r.json()["access_token"], r)
        bearer = {"Authorization": f"Bearer {r.json()['access_token']}"}
        r = c.post("/oauth/token", data={"client_id": "hrm_kel12", "client_secret": "rahasia-hrm-uji", "grant_type": "client_credentials"})
        check("Body form juga diterima", r.status_code == 200, r)
        r = c.get(url_k, headers=bearer)
        items = r.json().get("items", [])
        check("Komisi berisi kode_karyawan, total_komisi, jumlah_deal",
              r.status_code == 200 and items and {"kode_karyawan", "total_komisi", "jumlah_deal"} <= set(items[0])
              and items[0]["kode_karyawan"].startswith("EMP-"), r)
        check("Modul lain tidak boleh mengambil komisi (403)", c.get(url_k, headers=SCM).status_code == 403)
        r = c.patch(f"/v1/sales-orders/{ob['id']}/status", json={"status": "IN_PRODUCTION"}, headers=bearer)
        check("Token HRM tidak bisa mengubah status pesanan (403)", r.status_code == 403, r)

        section("19. Callback pembayaran wajib Bearer token")
        c.patch(f"/v1/sales-orders/{ob['id']}/status", json={"status": "SHIPPED"}, headers=SCM)
        body = c.get(f"/v1/sales-orders/{ob['id']}").json()
        url_cb = f"/api/v1/external/invoices/{body['invoice_number']}/payment-callback"
        payload = {"invoice_no": body["invoice_number"], "sales_order_id": body["order_number"], "status": "PAID",
                   "paid_minor": body["invoice_total"], "outstanding_minor": 0, "currency": "IDR"}
        key = {"Idempotency-Key": f"invoice:{body['order_number']}"}
        check("Tanpa token ditolak (401)", c.post(url_cb, json=payload, headers=key).status_code == 401)
        check("Token salah tetap 401",
              c.post(url_cb, json=payload, headers={**key, "Authorization": "Bearer salah"}).status_code == 401)
        r = c.patch(f"/v1/sales-orders/{ob['id']}/status", json={"status": "COMPLETED"})
        check("Endpoint lain tetap wajib kunci (401)", r.status_code == 401, r)
        r = c.post(url_cb, json=payload, headers={**key, **FINANCE})
        check("Bearer token Keuangan -> pesanan COMPLETED", r.status_code == 200 and r.json()["status"] == "COMPLETED", r)

    with TestClient(app) as c:
        section("20. Diskon dari Keuangan (angka contoh mode latihan)")
        finance_client.MOCK_DISCOUNT_TIERS = [(500, 10), (100, 5)]
        finance_client.MOCK_DISCOUNT_BY_PRODUCT = {}
        before = len(c.get("/v1/quotations").json())
        for qty, pct in ((99, 0), (100, 5), (500, 10)):
            r = c.post("/v1/quotations/preview", json={"customer_id": customer_id,
                       "items": [{"product_id": "OIL-001", "quantity": qty, "discount_percent": 90}]})
            check(f"Preview {qty} pcs -> diskon {pct}% (isian manual diabaikan)",
                  r.status_code == 200 and r.json()["items"][0]["discount_percent"] == pct
                  and r.json()["total"] == 45_000 * qty - 45_000 * qty * pct // 100, r)
        check("Preview tidak menyimpan quotation", len(c.get("/v1/quotations").json()) == before)
        simulate_down("FINANCE")
        r = c.post("/v1/quotations", json={"customer_id": customer_id, "sales_id": "EMP-005",
                   "items": [{"product_id": "OIL-001", "quantity": 100}]})
        check("Keuangan mati -> quotation tidak disimpan (503)",
              r.status_code == 503 and len(c.get("/v1/quotations").json()) == before, r)
        simulate_down()

        section("21. Beban sales")
        def load_of(code):
            return next(x for x in c.get("/v1/sales-workload").json() if x["sales_id"] == code)
        a = load_of("EMP-006")
        for name in ("PT Beban Satu", "PT Beban Satu", "PT Beban Dua"):
            c.post("/v1/leads", json={"company_name": name, "sales_id": "EMP-006"})
        b = load_of("EMP-006")
        check("Lead berjalan +3, customer aktif +2 (perusahaan sama dihitung sekali)",
              b["open_leads"] == a["open_leads"] + 3 and b["active_customers"] == a["active_customers"] + 2)
        lid = c.get("/v1/leads", params={"search": "PT Beban Dua"}).json()[0]["id"]
        c.patch(f"/v1/leads/{lid}/stage", json={"stage": "LOST"})
        check("Lead gagal tidak dihitung lagi", load_of("EMP-006")["active_customers"] == a["active_customers"] + 1)

        section("22. Callback status tenaga kerja dari HRM")
        mp = c.post("/v1/manpower-requests", json={"position": "Staf Sales", "quantity": 1,
                    "estimated_salary": 6_000_000}).json()
        url_m = f"/v1/manpower-requests/{mp['hrm_reference_id']}/status"
        check("Tanpa token -> 401", c.patch(url_m, json={"status": "OPEN"}).status_code == 401)
        check("SCM tidak boleh (403)", c.patch(url_m, json={"status": "OPEN"}, headers=SCM).status_code == 403)
        r = c.patch(url_m, json={"status": "open", "finance_reference": "FIN-9"}, headers=HRM)
        check("HRM mengirim OPEN -> tersimpan", r.json()["hrm_status"] == "OPEN" and r.json()["finance_reference"] == "FIN-9", r)
        r = c.patch(f"/v1/manpower-requests/{mp['request_code']}/status",
                    json={"finance_budget_status": "REJECTED", "hiring_status": "OPEN"}, headers=HRM)
        check("Bentuk kolom HRM juga diterima, bisa pakai kode CRM", r.json()["hrm_status"] == "REJECTED", r)
        check("Body tanpa status ditolak (400)", c.patch(url_m, json={}, headers=HRM).status_code == 400)

    with TestClient(app) as c:
        section("23. Nomor dokumen unik (aman walau database direset)")
        import re
        from app.database import SessionLocal
        from app.models import Complaint, ManpowerRequest, SalesOrder
        pat = {"SO": r"^SO-\d{6}-([A-Z2-9]{6})-\d{4}$", "CMP": r"^CMP-\d{6}-([A-Z2-9]{6})-\d{4}$",
               "MR-CRM": r"^MR-CRM-\d{6}-([A-Z2-9]{6})-\d{4}$"}
        with SessionLocal() as db:
            orders = [o.order_number for o in db.query(SalesOrder).all()]
            complaints = [x.complaint_number for x in db.query(Complaint).all()]
            requests = [x.request_code for x in db.query(ManpowerRequest).all()]
        check("Semua nomor pesanan berformat SO-BULAN-TOKEN-NOMOR dan tidak ada yang kembar",
              orders and all(re.match(pat["SO"], n) for n in orders) and len(set(orders)) == len(orders))
        check("Nomor komplain berformat CMP-BULAN-TOKEN-NOMOR", complaints and all(re.match(pat["CMP"], n) for n in complaints))
        check("Kode permintaan tenaga kerja berformat MR-CRM-BULAN-TOKEN-NOMOR", requests and all(re.match(pat["MR-CRM"], n) for n in requests))
        tokens = {re.match(pat[k], n).group(1) for k, vals in (("SO", orders), ("CMP", complaints), ("MR-CRM", requests)) for n in vals}
        check("Semua nomor dokumen memakai satu token instance yang sama", len(tokens) == 1)

    engine.dispose()
    if TEST_DB.exists():
        TEST_DB.unlink()

    total = results["ok"] + results["fail"]
    print(f"\nHASIL: {results['ok']}/{total} lolos, {results['fail']} gagal")
    sys.exit(1 if results["fail"] else 0)


if __name__ == "__main__":
    main()
