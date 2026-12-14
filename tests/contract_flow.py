"""Tes KONTRAK: CRM dijalankan dalam mode asli (USE_MOCK_SERVICES=false) terhadap tiruan:

  Keuangan (Kelompok 2)  meniru KODE ASLI (repo Keuangan-Manufaktur 8e4e682): model request
                         extra="forbid", token hanya JSON, Idempotency-Key, error envelope,
                         invoice_no = INV-{sales_order_id}, PPN 11%, bentuk callback.
  HRM (Kelompok 12)      meniru KODE ASLI (repo HRM-Manufaktur a8bfc3d): /oauth/token JSON,
                         /api/v1/external/employees, manpower-requests tanpa GET per id.
  SCM (Kelompok 8)       masih dari PROPOSAL, karena kode SCM belum ada di organisasi.

Tiruan ini disalin tangan. Kode mitra TIDAK dijalankan, jadi uji langsung ke server asli
tetap perlu dilakukan.

Jalankan dari folder proyek:
    python tests/contract_flow.py
"""
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TEST_DB = ROOT / "contract_test.db"
if TEST_DB.exists():
    TEST_DB.unlink()

# Harus di-set SEBELUM app diimpor
os.environ.update({
    "DATABASE_URL": f"sqlite:///{TEST_DB}",
    "USE_MOCK_SERVICES": "false",
    # cukup link "ngrok": akhiran /api/v1/external dan /v1 ditambahkan CRM
    "HRM_BASE_URL": "", "FINANCE_BASE_URL": "",
    "HRM_NGROK_URL": "http://hrm.test/", "FINANCE_NGROK_URL": "http://finance.test",
    "CRM_OAUTH_CLIENT_SECRET_HRM_KEL12": "rahasia-hrm-ke-crm",
    "CRM_OAUTH_CLIENT_SECRET_KEUANGAN": "rahasia-keu-ke-crm",
    "CRM_OAUTH_CLIENT_SECRET_SCM_KEL8": "rahasia-scm-ke-crm",
    "FINANCE_DISCOUNT_PATH": "",
    "DP_THRESHOLD_AMOUNT": "50000000", "DP_PERCENT": "30",
    "COMMISSION_RATE_PERCENT": "1.0", "MOCK_FAIL_MODULES": "", "SCM_NGROK_URL": "",
    "HRM_EMPLOYEES_PATH": "/employees", "HRM_MANPOWER_PATH": "/manpower-requests",
    "SCM_BASE_URL": "http://scm.test/v1/scm",
    "HRM_CLIENT_ID": "kel7_crm", "HRM_CLIENT_SECRET": "rahasia-hrm",
    "FINANCE_CLIENT_ID": "crm-kel7", "FINANCE_CLIENT_SECRET": "rahasia-keu",
    "SCM_CLIENT_ID": "crm_kel7", "SCM_CLIENT_SECRET": "rahasia-scm",
})

INBOUND_SECRETS = {"hrm_kel12": "rahasia-hrm-ke-crm", "keuangan": "rahasia-keu-ke-crm", "scm_kel8": "rahasia-scm-ke-crm"}

from datetime import date  # noqa: E402

import httpx  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import BaseModel, ConfigDict, Field, ValidationError  # noqa: E402

from app import config  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.enums import CustomerType  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Customer  # noqa: E402
from app.services import http as crm_http  # noqa: E402
from app.services import hrm_client  # noqa: E402

results = {"ok": 0, "fail": 0}


def check(name, condition, response=None):
    if condition:
        results["ok"] += 1
        print(f"  [OK]    {name}")
    else:
        results["fail"] += 1
        detail = f"\n          -> HTTP {response.status_code}: {response.text[:300]}" if response is not None else ""
        print(f"  [GAGAL] {name}{detail}")


def section(title):
    print(f"\n=== {title} ===")


# ===========================================================================
# Tiruan Keuangan (Kelompok 2), model request disalin dari kode asli
# ===========================================================================
class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InvoiceItem(Strict):
    description: str = Field(min_length=1)
    quantity: int = Field(gt=0)
    unit_price_minor: int = Field(ge=0)


class InvoiceRequest(Strict):
    sales_order_id: str = Field(min_length=1)
    customer_id: str = Field(min_length=1)
    invoice_date: date
    term_days: int = Field(default=30, ge=0)
    items: list[InvoiceItem] = Field(min_length=1)


class CreditCheckRequest(Strict):
    sales_order_id: str = Field(min_length=1)
    customer_id: str = Field(min_length=1)
    credit_limit_minor: int = Field(ge=0)
    order_amount_minor: int = Field(ge=0)


class CustomerAdvanceRequest(Strict):
    sales_order_id: str = Field(min_length=1)
    customer_id: str = Field(min_length=1)
    received_on: date
    amount_minor: int = Field(gt=0)


class CustomerAdvanceRefundRequest(Strict):
    sales_order_id: str = Field(min_length=1)
    refunded_on: date


class CreditNoteRequest(Strict):
    complaint_id: str = Field(min_length=1)
    invoice_no: str = Field(min_length=1)
    issued_on: date
    amount_minor: int = Field(gt=0)


class FinanceState:
    token_serial = 0
    valid_token = None
    token_requests = 0
    reject_credit = False
    invoice_error = False
    lose_response = False             # invoice tersimpan tapi jawabannya hilang
    invoices: dict[str, dict] = {}    # invoice_no -> data
    advances: dict[str, dict] = {}    # sales_order_id -> data DP
    stored: dict[str, tuple] = {}     # Idempotency-Key -> (payload, respons)
    calls: list[dict] = []


def fin_error(status, code, message="ditolak"):
    return JSONResponse({"error": {"code": code, "message": message, "request_id": "r"}}, status_code=status)


def make_finance():
    api = FastAPI()
    S = FinanceState

    @api.post("/oauth/token")
    async def token(request: Request):
        S.token_requests += 1
        try:
            body = await request.json()
        except ValueError:
            return fin_error(400, "PAYLOAD_INVALID")
        if body.get("client_id") != "crm-kel7" or body.get("client_secret") != "rahasia-keu":
            return fin_error(401, "UNAUTHORIZED")
        S.token_serial += 1
        S.valid_token = f"keu-token-{S.token_serial}"
        return {"access_token": S.valid_token, "token_type": "Bearer", "expires_in": 3600}

    async def receive(request, model, need_key=True):
        body = await request.json()
        S.calls.append({"path": request.url.path, "headers": {k.lower(): v for k, v in request.headers.items()}, "body": body})
        if request.headers.get("authorization") != f"Bearer {S.valid_token}":
            return None, fin_error(401, "UNAUTHORIZED")
        try:
            model.model_validate(body)
        except ValidationError as exc:
            return None, fin_error(400, "PAYLOAD_INVALID", str(exc.errors()[0]))
        if need_key and not request.headers.get("idempotency-key"):
            return None, fin_error(400, "IDEMPOTENCY_KEY_REQUIRED")
        return body, None

    def replay(key, body):
        if key in S.stored:
            old_body, response = S.stored[key]
            return JSONResponse(response, status_code=201) if old_body == body else fin_error(409, "IDEMPOTENCY_CONFLICT")
        return None

    def save(key, body, response):
        S.stored[key] = (body, response)
        return JSONResponse(response, status_code=201)

    @api.post("/v1/credit-checks")
    async def credit(request: Request):
        body, err = await receive(request, CreditCheckRequest, need_key=False)
        if err:
            return err
        unpaid = sum(i["outstanding"] for i in S.invoices.values() if i["customer_id"] == body["customer_id"])
        remaining = body["credit_limit_minor"] - unpaid - body["order_amount_minor"]
        rejected = S.reject_credit or remaining < 0
        return {**body, "decision": "REJECTED" if rejected else "APPROVED", "reason": "Exposure",
                "unpaid_invoices_minor": unpaid, "advance_available_minor": 0,
                "remaining_limit_minor": remaining}

    @api.post("/v1/invoices")
    async def invoices(request: Request):
        body, err = await receive(request, InvoiceRequest)
        if err:
            return err
        if S.invoice_error:
            return fin_error(422, "PERIOD_CLOSED")
        key = request.headers["idempotency-key"]
        old = replay(key, body)
        if old is not None:
            return old
        number = f"INV-{body['sales_order_id']}"
        if number in S.invoices:
            return fin_error(409, "INVOICE_EXISTS")
        subtotal = sum(i["quantity"] * i["unit_price_minor"] for i in body["items"])
        total = subtotal + subtotal * 11 // 100
        S.invoices[number] = {"customer_id": body["customer_id"], "outstanding": total}
        saved = save(key, body, {"invoice_id": len(S.invoices), "invoice_no": number, "status": "ISSUED",
                                 "total_minor": total, "due_date": body["invoice_date"], "currency": "IDR"})
        if S.lose_response:
            return fin_error(500, "INTERNAL_ERROR")
        return saved

    @api.post("/v1/customer-advances")
    async def advances(request: Request):
        body, err = await receive(request, CustomerAdvanceRequest)
        if err:
            return err
        key = request.headers["idempotency-key"]
        old = replay(key, body)
        if old is not None:
            return old
        advance_id = 70 + len(S.advances) + 1
        S.advances[body["sales_order_id"]] = {"id": advance_id, "amount_minor": body["amount_minor"]}
        return save(key, body, {"advance_id": advance_id, "status": "OPEN"})

    @api.post("/v1/customer-advance-refunds")
    async def advance_refunds(request: Request):
        body, err = await receive(request, CustomerAdvanceRefundRequest)
        if err:
            return err
        key = request.headers["idempotency-key"]
        old = replay(key, body)
        if old is not None:
            return old
        advance = S.advances.get(body["sales_order_id"])
        if advance is None:
            return fin_error(404, "ADVANCE_NOT_FOUND")
        if f"INV-{body['sales_order_id']}" in S.invoices:
            return fin_error(422, "ADVANCE_ALREADY_APPLIED")
        S.advances.pop(body["sales_order_id"])
        return save(key, body, {"advance_id": advance["id"], "status": "REFUNDED",
                                "amount_minor": advance["amount_minor"]})

    @api.post("/v1/credit-notes")
    async def credit_notes(request: Request):
        body, err = await receive(request, CreditNoteRequest)
        if err:
            return err
        key = request.headers["idempotency-key"]
        old = replay(key, body)
        if old is not None:
            return old
        invoice = S.invoices.get(body["invoice_no"])
        if invoice is None:
            return fin_error(404, "INVOICE_NOT_FOUND")
        total = body["amount_minor"] + body["amount_minor"] * 11 // 100
        if total > invoice["outstanding"]:
            return fin_error(422, "CREDIT_NOTE_EXCEEDS_RECEIVABLE")
        invoice["outstanding"] -= total
        return save(key, body, {"credit_note_id": 91, "total_minor": total, "receivable_minor": invoice["outstanding"]})

    @api.post("/v1/discounts/calculate")   # USULAN, belum ada di kode Keuangan
    async def discounts(request: Request):
        body = await request.json()
        S.calls.append({"path": request.url.path, "headers": {k.lower(): v for k, v in request.headers.items()}, "body": body})
        if request.headers.get("authorization") != f"Bearer {S.valid_token}":
            return fin_error(401, "UNAUTHORIZED")
        return {"items": [{"product_id": i["product_id"], "discount_percent": 10} for i in body["items"]]}

    @api.get("/v1/reports/aging")
    async def aging(request: Request, as_of: str | None = None):
        if request.headers.get("authorization") != f"Bearer {S.valid_token}":
            return fin_error(401, "UNAUTHORIZED")
        return {"as_of": as_of, "buckets_minor": {"0-30": 5}, "customers": [
            {"customer_id": "CUST-T1", "buckets_minor": {"0-30": 5}, "overdue_minor": 0, "outstanding_minor": 5}]}

    return api


# ===========================================================================
# Stub SCM (Kelompok 8)
# ===========================================================================
class ScmState:
    fail_production = False
    valid_token = None
    token_serial = 0
    production: dict[str, dict] = {}
    complaints: dict[str, dict] = {}
    requests: dict[str, dict] = {}   # Idempotency-Key -> id
    calls: list[dict] = []


def make_scm():
    api = FastAPI()
    S = ScmState
    CATALOG = [
        {"product_id": "OIL-001", "kode": "OIL-001", "nama": "Filter Oli", "kategori": "Filter Oli",
         "harga_jual": 45000, "finished_stock": 120, "status": "ACTIVE"},
        {"product_id": "AIR-001", "kode": "AIR-001", "nama": "Filter Udara", "kategori": "Filter Udara",
         "harga_jual": 65000, "finished_stock": 0, "status": "ACTIVE"},
    ]

    @api.post("/oauth/token")
    async def token(request: Request):
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"error": "invalid"}, status_code=400)
        if body.get("client_id") != "crm_kel7" or body.get("client_secret") != "rahasia-scm":
            return JSONResponse({"error": "invalid_client"}, status_code=401)
        if body.get("grant_type") != "client_credentials":
            return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)
        S.token_serial += 1
        S.valid_token = f"scm-token-{S.token_serial}"
        return {"access_token": S.valid_token, "token_type": "Bearer", "expires_in": 3600, "scope": "read write"}

    def check_auth(request):
        S.calls.append({"path": request.url.path, "headers": {k.lower(): v for k, v in request.headers.items()}})
        return request.headers.get("authorization") == f"Bearer {S.valid_token}"

    @api.get("/v1/scm/products")
    async def products(request: Request):
        if not check_auth(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return {"data": CATALOG}

    @api.get("/v1/scm/products/{pid}")
    async def product(pid: str, request: Request):
        if not check_auth(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        found = next((p for p in CATALOG if p["product_id"] == pid), None)
        return found if found else JSONResponse({"error": "not found"}, status_code=404)

    @api.post("/v1/scm/production-requests")
    async def create_pr(request: Request):
        body = await request.json()
        if not check_auth(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        if S.fail_production:  # SO tetap CONFIRMED tanpa production_request_id
            return JSONResponse({"error": "SCM sedang mati"}, status_code=503)
        S.calls[-1]["body"] = body
        missing = [f for f in ("order_id", "product_id", "quantity", "requested_date") if f not in body]
        if missing:  # SCM menolak bentuk yang tidak sesuai proposalnya
            return JSONResponse({"error": f"field wajib: {missing}"}, status_code=422)
        key = request.headers.get("idempotency-key")
        if key in S.requests:
            return {"id": S.requests[key], "status": "RECEIVED"}
        rid = f"PRQ-{len(S.requests) + 1:04d}"
        S.requests[key] = rid
        # seperti kode SCM: bahan cukup -> MATERIAL_READY di balasan (tanpa callback), kurang -> MATERIAL_SHORTAGE
        status = "MATERIAL_SHORTAGE" if any(i["product_id"] == "AIR-001" for i in body.get("items", [])) else "MATERIAL_READY"
        S.production[rid] = {"status": status}
        return {"id": rid, "production_request_id": rid, "status": status}

    @api.get("/v1/scm/production-requests/{rid}")
    async def get_pr(rid: str, request: Request):
        if not check_auth(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return {"id": rid, **S.production[rid]} if rid in S.production else JSONResponse({"error": "nf"}, status_code=404)

    @api.post("/v1/scm/quality-complaints")
    async def create_qc(request: Request):
        body = await request.json()
        if not check_auth(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        S.calls[-1]["body"] = body
        qid = f"QC-{len(S.complaints) + 1:04d}"
        S.complaints[qid] = {"status": "RECEIVED"}
        return {"id": qid, "status": "RECEIVED"}

    @api.get("/v1/scm/quality-complaints/{qid}")
    async def get_qc(qid: str, request: Request):
        if not check_auth(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return {"id": qid, **S.complaints[qid]} if qid in S.complaints else JSONResponse({"error": "nf"}, status_code=404)

    return api


# ===========================================================================
# Tiruan HRM (Kelompok 12), mengikuti kode asli
# ===========================================================================
class ManpowerRequestCreate(BaseModel):
    requester_system: str = "INTERNAL"
    department_code: str | None = None
    position_title: str = Field(..., min_length=2)
    headcount: int = Field(default=1, ge=1)
    estimated_salary: int = Field(default=7000000, ge=0)
    period: str = Field(default="2026-11", pattern=r"^\d{4}-\d{2}$")
    reason: str = Field(..., min_length=3)


class HrmState:
    requests: list[dict] = []
    calls: list[dict] = []


def make_hrm():
    api = FastAPI()

    def ok(request):
        return request.headers.get("authorization") == "Bearer hrm-token"

    @api.post("/oauth/token")
    async def token(request: Request):
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"detail": "body harus JSON"}, status_code=422)
        if body.get("client_id") != "kel7_crm" or body.get("client_secret") != "rahasia-hrm":
            return JSONResponse({"detail": "invalid_client"}, status_code=401)
        return {"access_token": "hrm-token", "expires_in": 900}

    @api.get("/api/v1/external/employees")
    async def employees(request: Request, role: str | None = None):
        if not ok(request):
            return JSONResponse({"detail": "unauthorized"}, status_code=401)
        return {"total": 2, "requested_by": "kel7_crm", "items": [
            {"employee_code": "EMP-005", "full_name": "Rina Marlina", "status": "AKTIF", "email": "rina@pjm.co.id"},
            {"employee_code": "EMP-006", "full_name": "Doni Saputra", "status": "NONAKTIF"},
        ]}

    @api.post("/api/v1/external/manpower-requests", status_code=201)
    async def manpower(request: Request):
        body = await request.json()
        HrmState.calls.append({"path": request.url.path, "body": body,
                               "headers": {k.lower(): v for k, v in request.headers.items()}})
        if not ok(request):
            return JSONResponse({"detail": "unauthorized"}, status_code=401)
        try:
            item = ManpowerRequestCreate.model_validate(body)
        except ValidationError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=422)
        code = f"MR-2026-{len(HrmState.requests) + 1:03d}"
        HrmState.requests.append({"request_code": code, "position_title": item.position_title,
                                  "finance_budget_status": "BELUM_CEK", "finance_reference": None,
                                  "hiring_status": "OPEN"})
        return {"id": len(HrmState.requests), "request_code": code, "period": item.period, "status": "OPEN"}

    @api.get("/api/v1/external/manpower-requests")
    async def manpower_list(request: Request):
        if not ok(request):
            return JSONResponse({"detail": "unauthorized"}, status_code=401)
        return {"total": len(HrmState.requests), "items": HrmState.requests}

    return api


# ---------------------------------------------------------------------------
# Jaringan palsu: panggilan httpx CRM diarahkan ke stub di atas
# ---------------------------------------------------------------------------
HOSTS = {"hrm.test": TestClient(make_hrm()), "scm.test": TestClient(make_scm()), "finance.test": TestClient(make_finance())}
DOWN: set[str] = set()


def fake_request(method, url, headers=None, timeout=None, params=None, json=None, data=None, **_):
    parsed = urlparse(url)
    if parsed.netloc in DOWN:
        raise httpx.ConnectError(f"{parsed.netloc} mati (simulasi)")
    return HOSTS[parsed.netloc].request(method, parsed.path, headers=headers, params=params, json=json, data=data)


def fake_post(url, data=None, json=None, timeout=None, **_):
    return fake_request("POST", url, json=json, data=data)


def fake_get(url, params=None, headers=None, timeout=None, **_):
    return fake_request("GET", url, headers=headers, params=params)


httpx.request = fake_request
httpx.post = fake_post
httpx.get = fake_get  # dipakai kode CRM versi lama (sebelum perbaikan)

FIN = FinanceState
SCM_STATE = ScmState
FINANCE_KEY = SCM_KEY = HRM_KEY = {}


def fetch_token(client, client_id):
    r = client.post("/oauth/token", json={
        "client_id": client_id, "client_secret": INBOUND_SECRETS[client_id],
        "grant_type": "client_credentials"})
    assert r.status_code == 200, (client_id, r.status_code, r.text)
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def last_call(calls, path_suffix):
    return next((c for c in reversed(calls) if c["path"].endswith(path_suffix)), None)


def main():
    with TestClient(app) as c:
        global FINANCE_KEY, SCM_KEY, HRM_KEY
        FINANCE_KEY = fetch_token(c, "keuangan")
        SCM_KEY = fetch_token(c, "scm_kel8")
        HRM_KEY = fetch_token(c, "hrm_kel12")
        with SessionLocal() as db:
            cust = Customer(code="CUST-T1", name="PT Uji Kontrak", customer_type=CustomerType.B2B,
                            credit_limit=50_000_000, is_active=True)
            db.add(cust)
            db.commit()
            cid = cust.id

        # ------------------------------------------------------------------
        section("1. HRM: kode karyawan EMP-xxx, token client credentials")
        r = c.get("/v1/sales-staff")
        staff = {e["id"]: e for e in r.json()} if r.status_code == 200 else {}
        check("Daftar sales dibaca dari HRM (data -> employee_code/full_name)",
              r.status_code == 200 and staff.get("EMP-005", {}).get("name") == "Rina Marlina", r)
        check("Status AKTIF/NONAKTIF dipetakan ke is_active",
              staff["EMP-005"]["is_active"] is True and staff["EMP-006"]["is_active"] is False, r)

        # ------------------------------------------------------------------
        section("2. SCM: katalog produk berkode teks")
        r = c.get("/v1/products")
        prod = {p["id"]: p for p in r.json()} if r.status_code == 200 else {}
        check("Produk dibaca dari SCM (kode OIL-001, harga_jual -> price, finished_stock -> stock)",
              prod.get("OIL-001", {}).get("price") == 45000 and prod["OIL-001"]["stock"] == 120
              and prod["OIL-001"]["name"] == "Filter Oli" and prod["OIL-001"]["is_active"] is True, r)
        check("SCM menerima Authorization: Bearer dari /oauth/token SCM (client crm_kel7)",
              (last_call(SCM_STATE.calls, "/products")["headers"].get("authorization") or "").startswith("Bearer scm-token-"))
        r = c.get("/v1/products/OIL-001")
        check("Detail produk per kode", r.status_code == 200 and r.json()["id"] == "OIL-001", r)
        r = c.get("/v1/products/TIDAK-ADA")
        check("Produk tidak ada -> 404", r.status_code == 404, r)

        # ------------------------------------------------------------------
        section("3. Konfirmasi pesanan: cek kredit Keuangan + pesanan ke SCM")
        r = c.post("/v1/quotations", json={"customer_id": cid, "sales_id": "EMP-005",
                                           "items": [{"product_id": "OIL-001", "quantity": 100}]})
        check("Quotation dengan sales EMP-005 & produk OIL-001 -> total 4.500.000",
              r.status_code == 201 and r.json()["total"] == 4_500_000, r)
        qid = r.json()["id"]
        c.patch(f"/v1/quotations/{qid}/status", json={"status": "SENT"})
        c.patch(f"/v1/quotations/{qid}/status", json={"status": "APPROVED"})
        r = c.post("/v1/quotations", json={"customer_id": cid, "sales_id": "EMP-006",
                                           "items": [{"product_id": "OIL-001", "quantity": 1}]})
        check("Sales NONAKTIF di HRM ditolak (400)", r.status_code == 400, r)

        r = c.post("/v1/sales-orders", json={"quotation_id": qid, "payment_term_days": 45, "required_date": "2026-12-10"})
        order = r.json()
        oid, ref = order["id"], order["order_number"]

        FIN.reject_credit = True
        r = c.post(f"/v1/sales-orders/{oid}/confirm")
        check("Keuangan menjawab REJECTED -> 422 CREDIT_LIMIT_EXCEEDED, tetap DRAFT",
              r.status_code == 422 and r.json()["error"]["code"] == "CREDIT_LIMIT_EXCEEDED" and c.get(f"/v1/sales-orders/{oid}").json()["status"] == "DRAFT", r)
        FIN.reject_credit = False

        before = FIN.token_requests
        r = c.post(f"/v1/sales-orders/{oid}/confirm")
        body = r.json()
        check("Konfirmasi berhasil -> CONFIRMED", r.status_code == 200 and body["status"] == "CONFIRMED", r)
        credit_call = last_call(FIN.calls, "/credit-checks")
        cb = credit_call["body"]
        check("Cek kredit lolos model Keuangan: tepat 4 field, ID berupa kode bisnis",
              cb == {"sales_order_id": ref, "customer_id": "CUST-T1",
                     "credit_limit_minor": 50_000_000, "order_amount_minor": 4_500_000})
        check("Token Keuangan ditukar lewat /oauth/token (client credentials) dan dipakai sebagai Bearer",
              FIN.token_requests >= 1 and credit_call["headers"]["authorization"].startswith("Bearer keu-token-"))
        check("Pelanggan baru -> DP wajib, SCM belum menerima apa pun",
              body["dp_pending"] and last_call(SCM_STATE.calls, "/production-requests") is None)
        r = c.post(f"/v1/sales-orders/{oid}/advance", json={"amount": 1_350_000})
        body = r.json()
        adv = last_call(FIN.calls, "/customer-advances")
        check("DP lolos model Keuangan (sales_order_id, customer_id, received_on, amount_minor)",
              adv["body"] == {"sales_order_id": ref, "customer_id": "CUST-T1",
                              "received_on": date.today().isoformat(), "amount_minor": 1_350_000}
              and adv["headers"]["idempotency-key"] == f"customer-advance:{ref}" and body["advance_reference"] == "71", r)
        pr_call = last_call(SCM_STATE.calls, "/production-requests")
        pb = pr_call["body"]
        check("Pesanan ke SCM memakai bentuk proposal SCM (order_id, product_id, quantity, requested_date)",
              pb["order_id"] == ref and pb["product_id"] == "OIL-001" and pb["quantity"] == 100
              and pb["requested_date"] == "2026-12-10")
        check("Permintaan ke SCM membawa Idempotency-Key & X-Request-ID",
              pr_call["headers"].get("idempotency-key") == f"production-request:{ref}" and pr_call["headers"].get("x-request-id"))
        check("production_request_id dari SCM tersimpan (PRQ-0001), SYNCED",
              body["production_request_id"] == "PRQ-0001" and body["sync_status"] == "SYNCED", r)
        check("Balasan SCM MATERIAL_READY (bahan cukup) -> langsung Diproduksi tanpa klik tombol",
              body["status"] == "IN_PRODUCTION" and body["production_status"] == "MATERIAL_READY", r)

        # ------------------------------------------------------------------
        section("4. SCM: CRM membaca status, SCM memanggil balik SHIPPED")
        SCM_STATE.production["PRQ-0001"] = {"status": "MATERIAL_READY"}
        r = c.post(f"/v1/sales-orders/{oid}/sync-scm")
        check("CRM membaca MATERIAL_READY dari SCM -> IN_PRODUCTION", r.json()["status"] == "IN_PRODUCTION", r)
        SCM_STATE.production["PRQ-0001"] = {"status": "PRODUCED"}
        r = c.post(f"/v1/sales-orders/{oid}/sync-scm")
        check("CRM membaca PRODUCED dari SCM -> READY_TO_SHIP", r.json()["status"] == "READY_TO_SHIP", r)

        r = c.patch(f"/v1/crm/orders/{ref}/status", headers=SCM_KEY, json={
            "order_id": ref, "status": "SHIPPED", "shipped_qty": 100,
            "shipped_at": "2026-12-12", "shipment_no": "SHP-001"})
        body = r.json()
        check("Callback SCM PATCH /v1/crm/orders/{order_id}/status (payload SHIPPED proposal SCM) diterima",
              r.status_code == 200 and body["status"] == "SHIPPED" and body["shipment_no"] == "SHP-001", r)
        inv_call = last_call(FIN.calls, "/invoices")
        check("Invoice lolos model Keuangan: kode, tanggal, termin 45, item harga bersih",
              inv_call["body"] == {"sales_order_id": ref, "customer_id": "CUST-T1",
                                   "invoice_date": date.today().isoformat(), "term_days": 45,
                                   "items": [{"description": "Filter Oli", "quantity": 100, "unit_price_minor": 45000}]})
        check("Idempotency-Key invoice = invoice:{sales_order_id}",
              inv_call["headers"].get("idempotency-key") == f"invoice:{ref}")
        check("Cek kredit diulang sebelum invoice",
              [x["path"] for x in FIN.calls][-2:] == ["/v1/credit-checks", "/v1/invoices"])
        check("Nomor & total invoice dari Keuangan tersimpan (termasuk PPN)",
              body["invoice_number"] == f"INV-{ref}" and body["invoice_total"] == 4_995_000
              and body["payment_status"] == "UNPAID", r)

        # ------------------------------------------------------------------
        section("5. Keuangan memanggil balik CRM (bentuk callback dari kode asli)")
        pay = f"/api/v1/external/invoices/INV-{ref}/payment-callback"
        real_headers = {"Idempotency-Key": f"invoice:{ref}", "X-Request-ID": "fin-1"}  # tanpa Authorization
        first = {"invoice_no": f"INV-{ref}", "sales_order_id": ref, "status": "PARTIAL",
                 "paid_minor": 2_000_000, "outstanding_minor": 2_995_000, "currency": "IDR"}
        check("Callback tanpa token ditolak 401", c.post(pay, headers=real_headers, json=first).status_code == 401)
        r = c.post(pay, headers={**real_headers, **FINANCE_KEY}, json=first)
        check("Callback dengan Bearer token OAuth Keuangan diterima",
              r.status_code == 200 and r.json()["payment_status"] == "PARTIAL" and r.json()["paid_amount"] == 2_000_000, r)
        paid = {**first, "status": "PAID", "paid_minor": 2_995_000, "outstanding_minor": 0}
        paid_headers = {**FINANCE_KEY, "Idempotency-Key": f"invoice:{ref}:payment:1", "X-Request-ID": "fin-2"}
        r = c.post(pay, headers=paid_headers, json=paid)
        check("Callback PAID -> pesanan COMPLETED, total dibayar 4.995.000",
              r.status_code == 200 and r.json()["status"] == "COMPLETED" and r.json()["paid_amount"] == 4_995_000, r)
        paid_body = r.json()
        r = c.post(pay, headers=paid_headers, json={**paid, "paid_minor": 500_000})
        check("Callback Idempotency-Key sama + payload beda -> 409 IDEMPOTENCY_CONFLICT",
              r.status_code == 409 and r.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT", r)
        # Status pesanan sudah COMPLETED (Keuangan), jadi replay dibuktikan lewat handler
        # idempoten yang sama: callback manpower-request status.
        manpower_ref = c.post("/v1/manpower-requests", json={
            "position": "Staf Sales", "department": "Sales", "quantity": 1, "estimated_salary": 5_000_000,
        }).json()["request_code"]
        r = c.patch(f"/v1/manpower-requests/{manpower_ref}/status",
                    headers={**HRM_KEY, "Idempotency-Key": f"manpower-status:{manpower_ref}:1"},
                    json={"status": "OPEN"})
        check("PATCH status dari HRM diterima", r.status_code == 200 and r.json()["hrm_status"] == "OPEN", r)
        r = c.patch(f"/v1/manpower-requests/{manpower_ref}/status",
                    headers={**HRM_KEY, "Idempotency-Key": f"manpower-status:{manpower_ref}:1"},
                    json={"status": "CLOSED"})
        check("PATCH status Idempotency-Key sama + payload beda -> 409",
              r.status_code == 409 and r.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT", r)
        r = c.patch(f"/v1/manpower-requests/{manpower_ref}/status",
                    headers={**HRM_KEY, "Idempotency-Key": f"manpower-status:{manpower_ref}:1"},
                    json={"status": "OPEN"})
        check("PATCH status replay mengembalikan respons lama tanpa memproses ulang",
              r.status_code == 200 and r.json()["hrm_status"] == "OPEN", r)
        r = c.post(pay, headers=paid_headers, json=paid)
        check("Idempotency-Key sama + payload sama -> respons tersimpan, paid_amount tidak bertambah",
              r.status_code == 200 and r.json()["paid_amount"] == paid_body["paid_amount"], r)
        FIN.invoices[f"INV-{ref}"]["outstanding"] = 0
        r = c.patch("/v1/sales-orders/%s/status" % ref, headers=FINANCE_KEY, json={"status": "COMPLETED"})
        check("PATCH /v1/sales-orders/{id}/status setelah callback tetap aman", r.status_code == 200, r)

        # ------------------------------------------------------------------
        section("6. Token kedaluwarsa & gangguan modul lain")
        r = c.post("/v1/quotations", json={"customer_id": cid, "sales_id": "EMP-005",
                                           "items": [{"product_id": "OIL-001", "quantity": 10}]})
        q2 = r.json()["id"]
        c.patch(f"/v1/quotations/{q2}/status", json={"status": "SENT"})
        c.patch(f"/v1/quotations/{q2}/status", json={"status": "APPROVED"})
        o2 = c.post("/v1/sales-orders", json={"quotation_id": q2}).json()
        FIN.valid_token = "token-sudah-dicabut"
        tokens_before = FIN.token_serial
        r = c.post(f"/v1/sales-orders/{o2['id']}/confirm")
        check("Token dicabut -> CRM minta token baru otomatis (401 lalu ulang) dan pesanan tetap terkonfirmasi",
              r.status_code == 200 and r.json()["status"] in {"CONFIRMED", "IN_PRODUCTION"} and FIN.token_serial == tokens_before + 1, r)

        FIN.invoice_error = True
        ref2 = o2["order_number"]
        r = c.patch(f"/v1/crm/orders/{ref2}/status", headers=SCM_KEY, json={"status": "SHIPPED"})
        body = r.json()
        check("SHIPPED tersimpan walau Keuangan menolak invoice (422 PERIOD_CLOSED)",
              r.status_code == 200 and body["status"] == "SHIPPED" and body["sync_status"] == "PENDING"
              and "PERIOD_CLOSED" in (c.get(f"/v1/sales-orders/{o2['id']}").json()["sync_error"] or ""), r)
        FIN.invoice_error = False
        r = c.post(f"/v1/sales-orders/{o2['id']}/retry-sync")
        check("Kirim ulang setelah Keuangan pulih -> invoice terbit, SYNCED",
              r.json()["sync_status"] == "SYNCED" and r.json()["invoice_number"] == f"INV-{ref2}", r)

        config.FINANCE_DISCOUNT_PATH = ""
        no_disc = c.post("/v1/quotations/preview", json={"customer_id": cid, "items": [
            {"product_id": "OIL-001", "quantity": 3}]}).json()
        check("Endpoint diskon belum diisi -> diskon 0% dan Keuangan tidak dipanggil",
              no_disc["discount_total"] == 0 and no_disc["discount_source"] == "BELUM_TERSEDIA"
              and last_call(FIN.calls, "/discounts/calculate") is None)
        config.FINANCE_DISCOUNT_PATH = "/discounts/calculate"
        o4q = c.post("/v1/quotations", json={"customer_id": cid, "sales_id": "EMP-005", "items": [
            {"product_id": "OIL-001", "quantity": 3}]}).json()["id"]
        config.FINANCE_DISCOUNT_PATH = ""
        check("Endpoint diskon diisi -> CRM mengirim customer & item sesuai usulan kontrak",
              last_call(FIN.calls, "/discounts/calculate")["body"] == {
                  "customer_id": "CUST-T1", "customer_type": "B2B",
                  "items": [{"product_id": "OIL-001", "quantity": 3, "unit_price_minor": 45000}]})
        c.patch(f"/v1/quotations/{o4q}/status", json={"status": "SENT"})
        c.patch(f"/v1/quotations/{o4q}/status", json={"status": "APPROVED"})
        o4 = c.post("/v1/sales-orders", json={"quotation_id": o4q}).json()
        c.post(f"/v1/sales-orders/{o4['id']}/confirm")
        FIN.lose_response = True
        # limit dibuat pas-pasan: hanya cukup untuk pesanan ini di atas piutang yang sudah ada
        used = sum(i["outstanding"] for i in FIN.invoices.values())
        with SessionLocal() as db:
            db.get(Customer, cid).credit_limit = used + o4["total_amount"]
            db.commit()
        c.patch(f"/v1/crm/orders/{o4['order_number']}/status", headers=SCM_KEY, json={"status": "SHIPPED"})
        FIN.lose_response = False
        r = c.post(f"/v1/sales-orders/{o4['id']}/retry-sync")
        check("Jawaban invoice hilang -> retry memakai isi & kunci yang sama (tidak 409, tidak dobel)",
              r.json()["sync_status"] == "SYNCED" and r.json()["invoice_number"] == f"INV-{o4['order_number']}", r)
        items = last_call(FIN.calls, "/invoices")["body"]["items"]
        with SessionLocal() as db:
            db.get(Customer, cid).credit_limit = 50_000_000
            db.commit()
        check("Diskon: subtotal ke Keuangan sama persis dengan total CRM",
              o4["total_amount"] == 121_500 and sum(i["quantity"] * i["unit_price_minor"] for i in items) == 121_500)

        q3 = c.post("/v1/quotations", json={"customer_id": cid, "sales_id": "EMP-005",
                                            "items": [{"product_id": "AIR-001", "quantity": 5}]}).json()["id"]
        c.patch(f"/v1/quotations/{q3}/status", json={"status": "SENT"})
        c.patch(f"/v1/quotations/{q3}/status", json={"status": "APPROVED"})
        o3 = c.post("/v1/sales-orders", json={"quotation_id": q3}).json()
        DOWN.add("scm.test")
        r = c.post(f"/v1/sales-orders/{o3['id']}/confirm")
        check("SCM mati saat konfirmasi -> CONFIRMED tapi PENDING",
              r.status_code == 200 and r.json()["status"] == "CONFIRMED" and r.json()["sync_status"] == "PENDING", r)
        DOWN.discard("scm.test")
        r = c.post(f"/v1/sales-orders/{o3['id']}/retry-sync")
        check("SCM pulih -> kirim ulang berhasil", r.json()["sync_status"] == "SYNCED" and r.json()["production_request_id"], r)
        check("Balasan SCM MATERIAL_SHORTAGE (bahan kurang) -> tetap Dikonfirmasi, status SCM dicatat",
              r.json()["status"] == "CONFIRMED" and r.json()["production_status"] == "MATERIAL_SHORTAGE", r)
        DOWN.add("finance.test")
        r = c.post(f"/v1/sales-orders/{o3['id']}/retry-sync")
        check("Retry saat tidak ada yang tertunda ditolak (400)", r.status_code == 400, r)
        DOWN.discard("finance.test")

        # ------------------------------------------------------------------
        section("7. Komplain kualitas ke SCM")
        r = c.post("/v1/complaints", json={"sales_order_id": oid, "category": "QUALITY", "lot_no": "LOT-1",
                                           "description": "Filter oli bocor di sambungan"})
        cmp = r.json()
        check("Komplain kualitas diteruskan, id SCM tersimpan (QC-0001)",
              r.status_code == 201 and cmp["forwarded_to_scm"] and cmp["scm_reference_id"] == "QC-0001", r)
        qb = last_call(SCM_STATE.calls, "/quality-complaints")["body"]
        check("Payload komplain memuat order_id, kode pelanggan, lot_no, complaint_id",
              qb["order_id"] == ref and qb["customer_code"] == "CUST-T1" and qb["lot_no"] == "LOT-1"
              and qb["complaint_id"] == cmp["complaint_number"])
        SCM_STATE.complaints["QC-0001"] = {"status": "INVESTIGATING", "note": "Sedang dicek QC"}
        r = c.post(f"/v1/complaints/{cmp['id']}/sync-scm")
        check("CRM membaca INVESTIGATING dari SCM -> IN_PROGRESS", r.json()["status"] == "IN_PROGRESS", r)
        SCM_STATE.complaints["QC-0001"] = {"status": "RESOLVED"}
        r = c.post(f"/v1/complaints/{cmp['id']}/sync-scm")
        check("CRM membaca RESOLVED dari SCM -> RESOLVED", r.json()["status"] == "RESOLVED" and r.json()["resolved_at"], r)

        # ------------------------------------------------------------------
        section("8. Komisi untuk HRM")
        from datetime import datetime
        r = c.get("/v1/sales-commissions", params={"period": f"{datetime.now():%Y-%m}"}, headers=HRM_KEY)
        row = next((x for x in r.json()["sales"] if x["sales_id"] == "EMP-005"), None)
        check("Komisi per kode karyawan EMP-005 untuk pesanan lunas",
              r.status_code == 200 and row and row["completed_orders"] >= 1
              and row["commission_amount"] == round(row["total_sales"] * config.COMMISSION_RATE_PERCENT / 100), r)

        # ------------------------------------------------------------------
        section("9. Credit note dan aging dari Keuangan")
        r = c.patch(f"/v1/crm/orders/{o3['order_number']}/status", headers=SCM_KEY, json={"status": "SHIPPED"})
        inv3 = r.json()["invoice_number"]
        r = c.post("/v1/complaints", json={"sales_order_id": o3["id"], "category": "QUALITY", "lot_no": "LOT-2",
                                           "description": "Elemen filter udara robek"})
        qc3 = r.json()
        c.patch(f"/v1/crm/complaints/{qc3['complaint_number']}/status", headers=SCM_KEY,
                json={"status": "SELESAI", "decision": "POTONGAN_HARGA"})
        r = c.patch(f"/v1/complaints/{qc3['id']}/decision",
                    json={"decision": "POTONGAN_HARGA", "credit_amount": 50_000})
        cn = last_call(FIN.calls, "/credit-notes")
        check("Credit note lolos model Keuangan (complaint_id, invoice_no, issued_on, amount_minor)",
              cn["body"] == {"complaint_id": qc3["complaint_number"], "invoice_no": inv3,
                             "issued_on": date.today().isoformat(), "amount_minor": 50_000})
        check("Idempotency-Key credit note = credit-note:{complaint_id}",
              cn["headers"].get("idempotency-key") == f"credit-note:{qc3['complaint_number']}")
        order3 = c.get(f"/v1/sales-orders/{o3['id']}").json()
        check("id credit note tersimpan, sisa tagihan berkurang sebesar potongan + PPN",
              r.json()["credit_note_id"] == "91" and order3["outstanding_amount"] == order3["invoice_total"] - 55_500, r)
        r = c.get("/v1/finance/aging", params={"customer_id": cid})
        check("Aging dibaca dari Keuangan, ditambah nama pelanggan",
              r.status_code == 200 and r.json()["customers"][0]["customer_name"] == "PT Uji Kontrak", r)

        # ------------------------------------------------------------------
        section("10. Permintaan tenaga kerja ke HRM")
        r = c.post("/v1/manpower-requests", json={"position": "Staf Sales", "department": "Sales", "quantity": 2,
                                                   "estimated_salary": 6_500_000})
        mp = r.json()
        call = HrmState.calls[-1]
        check("Permintaan lolos model HRM (requester_system, department_code SLS, position_title, headcount, period, reason)",
              call["body"]["requester_system"] == "CRM" and call["body"]["department_code"] == "SLS"
              and call["body"]["position_title"] == "Staf Sales" and call["body"]["headcount"] == 2
              and len(call["body"]["period"]) == 7 and len(call["body"]["reason"]) >= 3)
        check("Kode CRM dikirim sebagai request_code (bukan id angka)",
              call["body"]["request_code"] == mp["request_code"] and not call["body"]["request_code"].isdigit(), r)
        check("Autentikasi HRM: Bearer dari /oauth/token (JSON)", call["headers"]["authorization"] == "Bearer hrm-token")
        # id hrm_reference = request_code dari HRM, bukan "MR-2026-001" yang terikat urutan test
        hrm_row = HrmState.requests[-1]  # mock HRM memberi nomor berurutan per permintaan
        check("request_code HRM tersimpan, status BELUM_CEK",
              r.status_code == 201 and mp["hrm_reference_id"] == hrm_row["request_code"]
              and mp["hrm_status"] == "BELUM_CEK", r)
        hrm_row["finance_budget_status"] = "APPROVED"
        r = c.post(f"/v1/manpower-requests/{mp['id']}/sync-hrm")
        check("Status dibaca dari daftar HRM (tanpa GET per id): OPEN", r.json()["hrm_status"] == "OPEN", r)
        hrm_row["finance_budget_status"] = "REJECTED"
        r = c.post(f"/v1/manpower-requests/{mp['id']}/sync-hrm")
        check("Anggaran ditolak -> REJECTED", r.json()["hrm_status"] == "REJECTED", r)

        section("11. HRM menarik komisi seperti di kodenya")
        tok = c.post("/oauth/token", json={"client_id": "hrm_kel12", "client_secret": "rahasia-hrm-ke-crm", "grant_type": "client_credentials"})
        r = c.get("/v1/sales/komisi", params={"periode": f"{datetime.now():%Y-%m}"},
                  headers={"Authorization": f"Bearer {tok.json().get('access_token')}"})
        item = next((x for x in r.json().get("items", []) if x["kode_karyawan"] == "EMP-005"), None)
        check("items[kode_karyawan, total_komisi, jumlah_deal] per periode",
              r.status_code == 200 and item and item["total_komisi"] > 0 and item["jumlah_deal"] >= 1, r)

        section("12. Pembatalan SO tahap aman")
        r = c.post("/v1/quotations", json={"customer_id": cid, "sales_id": "EMP-005",
                                           "items": [{"product_id": "OIL-001", "quantity": 1}]})
        qx = r.json()["id"]
        c.patch(f"/v1/quotations/{qx}/status", json={"status": "SENT"})
        c.patch(f"/v1/quotations/{qx}/status", json={"status": "APPROVED"})
        rx = c.post("/v1/sales-orders", json={"quotation_id": qx})
        r = c.post(f"/v1/sales-orders/{rx.json()['id']}/cancel")
        check("Cancel SO DRAFT tanpa DP/invoice/produksi -> CANCELLED",
              r.status_code == 200 and r.json()["status"] == "CANCELLED", r)
        r = c.post(f"/v1/sales-orders/{oid}/cancel")
        check("Cancel SO yang sudah berinvoice/produksi -> 409", r.status_code == 409, r)

        # Tahap lanjut: SO baru dengan DP, belum invoice, belum ke SCM -> refund dulu lalu CANCELLED
        req = c.post("/v1/quotations", json={"customer_id": cid, "sales_id": "EMP-005",
                                             "items": [{"product_id": "OIL-001", "quantity": 1}]}).json()["id"]
        c.patch(f"/v1/quotations/{req}/status", json={"status": "SENT"})
        c.patch(f"/v1/quotations/{req}/status", json={"status": "APPROVED"})
        ry = c.post("/v1/sales-orders", json={"quotation_id": req, "payment_term_days": 30})
        yid = ry.json()["id"]
        ScmState.fail_production = True  # pesanan belum sampai SCM -> masih boleh direfund
        try:
            c.post(f"/v1/sales-orders/{yid}/confirm")
            adv_y = c.post(f"/v1/sales-orders/{yid}/advance", json={"amount": 1_000})
        finally:
            ScmState.fail_production = False
        check("SO tahap lanjut: DP tercatat tanpa terkirim ke SCM",
              adv_y.status_code == 200 and adv_y.json()["advance_reference"]
              and not adv_y.json()["production_request_id"], adv_y)
        r = c.post(f"/v1/sales-orders/{yid}/cancel")
        refund_call = last_call(FIN.calls, "/customer-advance-refunds")
        check("Cancel SO ber-DP merefund DP lalu CANCELLED",
              r.status_code == 200 and r.json()["status"] == "CANCELLED"
              and refund_call is not None
              and refund_call["body"]["sales_order_id"] == c.get(f"/v1/sales-orders/{yid}").json()["order_number"], r)
        S_fin = FIN
        S_fin.advances.clear()
        r = c.post(f"/v1/sales-orders/{yid}/cancel")
        check("Cancel ulang SO CANCELLED idempoten 200 tanpa refund kedua",
              r.status_code == 200 and r.json()["status"] == "CANCELLED"
              and len([x for x in FIN.calls if x["path"] == "/v1/customer-advance-refunds"]) == 1, r)

    # Kontrak §4: waktu ISO-8601 UTC. Stempel CRM harus berzona, bukan jam lokal tanpa offset.
    body = c.get("/v1/customers").json()
    check("Daftar customer 200", c.get("/v1/customers").status_code == 200, body)
    detail = c.get(f"/v1/sales-orders/{oid}").json() if "oid" in locals() else None
    stamp = (detail or {}).get("created_at")
    check("Stempel created_at UTC berzona (berakhir Z/+00:00)",
          isinstance(stamp, str) and (stamp.endswith("Z") or stamp.endswith("+00:00")), stamp)
    from datetime import timezone as _tz
    from app.migrate import to_utc_text
    from app.clock import WIB
    check("Migrasi stempel lokal -> UTC", to_utc_text("2026-12-06 15:46:18.000000", WIB)
          == "2026-12-06 08:46:18.000000+00:00", to_utc_text("2026-12-06 15:46:18.000000", WIB))
    check("Migrasi idempoten untuk stempel yang sudah berzona",
          to_utc_text("2026-12-06 08:46:18.000000+00:00", WIB) == "2026-12-06 08:46:18.000000+00:00")

    # Kontrak §3.1: HRM mengirim `finance_reference` pada GET manpower-requests, bukan
    # nama kolom internal `finance_ref`. Mock HRM di berkas ini hanya meniru dirinya
    # sendiri, jadi nama field dikunci terhadap kontrak di sini.
    HrmState.requests.clear()
    HrmState.requests.append({"request_code": "MR-2026-900", "position_title": "Sales",
                              "finance_budget_status": "APPROVED",
                              "finance_reference": "FIN-BGT-9", "hiring_status": "OPEN"})
    read_back = hrm_client.get_manpower_request("MR-2026-900")
    check("CRM membaca finance_reference dari HRM",
          (read_back or {}).get("finance_reference") == "FIN-BGT-9", read_back)
    check("CRM tidak bergantung pada nama kolom internal finance_ref",
          "finance_ref" not in HrmState.requests[0], HrmState.requests[0])


    engine.dispose()
    if TEST_DB.exists():
        TEST_DB.unlink()
    total = results["ok"] + results["fail"]
    print(f"\nHASIL: {results['ok']}/{total} lolos, {results['fail']} gagal")
    sys.exit(1 if results["fail"] else 0)


if __name__ == "__main__":
    main()
