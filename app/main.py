"""Titik masuk aplikasi CRM.

Jalankan:  uvicorn app.main:app --reload
Dokumentasi API otomatis:  http://localhost:8000/docs
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import models  # noqa: F401  (memastikan semua tabel terdaftar)
from app.config import FRONTEND_ORIGIN_REGEX, FRONTEND_ORIGINS, USE_MOCK_SERVICES
from app.database import Base, SessionLocal, engine
from app import errors
from app.instance import ensure_instance_token
from app.security import ensure_oauth_clients
from app.migrate import ensure_columns, utc_normalize
from app.routers import approvals, complaints, customers, leads, manpower, oauth, quotations, reports, sales_orders

API_PREFIX = "/v1"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Membuat semua tabel jika belum ada (cukup untuk SQLite di tugas ini)
    Base.metadata.create_all(bind=engine)
    ensure_columns(engine)  # tambah kolom baru jika crm.db lama masih dipakai
    utc_normalize(engine)  # stempel lama berjam lokal -> UTC berzona (idempoten)
    ensure_instance_token()  # token nomor dokumen; baru dibuat ulang setelah reset database
    with SessionLocal() as db:
        ensure_oauth_clients(db)
    yield


app = FastAPI(
    title="CRM - PT Panata Jaya Mandiri",
    description="Modul Customer Relationship Management (Kelompok 7)",
    version="1.1.0",
    lifespan=lifespan,
)

_openapi = app.openapi


def _openapi_with_oauth():
    schema = _openapi()
    schema.setdefault("components", {}).setdefault("securitySchemes", {})["OAuth2ClientCredentials"] = {
        "type": "oauth2",
        "flows": {"clientCredentials": {"tokenUrl": "/oauth/token", "scopes": {"read": "Baca data", "write": "Ubah data"}}},
    }
    return schema


app.openapi = _openapi_with_oauth

errors.install(app)  # X-Request-ID + bentuk error bersama

# Izinkan frontend terpisah memanggil API ini
app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_origin_regex=FRONTEND_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["System"])
def health_check():
    """Cek apakah server CRM hidup."""
    return {
        "status": "ok",
        "module": "CRM",
        "mock_services": USE_MOCK_SERVICES,
    }


# ---------------------------------------------------------------------------
# Router fitur. Semua endpoint bisnis memakai prefix /v1
# ---------------------------------------------------------------------------
app.include_router(customers.router, prefix=API_PREFIX)
app.include_router(leads.router, prefix=API_PREFIX)
app.include_router(quotations.router, prefix=API_PREFIX)
app.include_router(sales_orders.router, prefix=API_PREFIX)
app.include_router(complaints.router, prefix=API_PREFIX)
app.include_router(reports.router, prefix=API_PREFIX)
app.include_router(manpower.router, prefix=API_PREFIX)

# POST /oauth/token untuk mitra (HRM)
app.include_router(oauth.router)

# Alamat di luar /v1 yang ditulis kelompok lain di kontraknya
app.include_router(sales_orders.compat_router)
app.include_router(customers.compat_router)
app.include_router(approvals.router)
