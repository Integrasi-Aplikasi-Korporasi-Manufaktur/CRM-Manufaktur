"""Autentikasi untuk endpoint yang dipanggil modul lain.

Modul lain boleh mengirim kuncinya lewat salah satu cara:
    X-API-Key: <kunci modulnya>
    Authorization: Bearer <kunci modulnya>
Dua cara ini diterima karena kelompok lain memakai skema berbeda (Keuangan,
HRM, dan SCM menulis "Bearer Token", sedangkan rancangan awal CRM memakai
X-API-Key). Dua-duanya memakai kunci yang sama.

CRM menentukan "siapa yang memanggil" dari kunci ini, BUKAN dari isi body,
sehingga satu modul tidak bisa mengaku sebagai modul lain.
"""
import hashlib
import json
import secrets
import time

from fastapi import Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app import config
from app.enums import SourceModule
from app.models import PartnerIdempotency


def _extract_key(x_api_key: str | None, authorization: str | None) -> str | None:
    if x_api_key:
        return x_api_key
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token.strip():
            return token.strip()
    return None


def get_calling_module(
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> SourceModule:
    key = _extract_key(x_api_key, authorization)
    if not key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Header X-API-Key atau Authorization: Bearer wajib diisi untuk endpoint integrasi",
        )
    for module_name, expected in config.INCOMING_API_KEYS.items():
        if expected and secrets.compare_digest(key.encode(), expected.encode()):
            return SourceModule(module_name)
    issued = _issued_tokens.get(key)
    if issued and issued[1] > time.time():
        return SourceModule(issued[0])
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="Kunci API tidak valid"
    )


# ---------------------------------------------------------------------------
# Token OAuth client credentials untuk mitra (disimpan di memori; restart = minta ulang)
# ---------------------------------------------------------------------------
_issued_tokens: dict[str, tuple[str, float]] = {}


def issue_token(client_id: str, client_secret: str) -> dict:
    entry = config.PARTNER_OAUTH_CLIENTS.get(client_id)
    if not entry or not entry[1] or not secrets.compare_digest(client_secret.encode(), entry[1].encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Client ID atau secret salah")
    now = time.time()
    for old in [t for t, (_, expires) in _issued_tokens.items() if expires <= now]:
        del _issued_tokens[old]
    token = secrets.token_urlsafe(32)
    _issued_tokens[token] = (entry[0], now + config.PARTNER_TOKEN_TTL_SECONDS)
    return {"access_token": token, "token_type": "Bearer", "expires_in": config.PARTNER_TOKEN_TTL_SECONDS}


# ---------------------------------------------------------------------------
# Idempotency-Key callback mitra (Tabel C #17/#19/#23/#25)
# ---------------------------------------------------------------------------
def _payload_hash(body) -> str:
    text = json.dumps(body, sort_keys=True)  # body: dict siap-JSON (model_dump(mode="json"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def replay_idempotent(db: Session, key: str | None, payload: dict) -> dict | None:
    """Respons lama jika key + payload sama; 409 jika key sama tapi payload beda."""
    if not key:
        return None
    record = db.query(PartnerIdempotency).filter(PartnerIdempotency.key == key).first()
    if record is None:
        return None
    if record.payload_hash == _payload_hash(payload):
        return json.loads(record.response_json)
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={"code": "IDEMPOTENCY_CONFLICT",
                "message": "Idempotency-Key sudah digunakan dengan payload berbeda."},
    )


def store_idempotent(db: Session, key: str | None, payload: dict, response: dict) -> None:
    """Simpan respons sukses. Dipanggil setelah mutasi agar ikut transaksi handler."""
    if key:
        db.add(PartnerIdempotency(
            key=key, payload_hash=_payload_hash(payload), status_code=200,
            response_json=json.dumps(response, default=str),
        ))


def caller_is_unauthenticated(request: Request) -> bool:
    return not request.headers.get("x-api-key") and not request.headers.get("authorization")


def get_payment_callback_caller(
    request: Request,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> SourceModule:
    """Khusus callback pembayaran: sama dengan endpoint integrasi lain, kecuali
    ALLOW_UNAUTH_FINANCE_CALLBACK=true dan request sama sekali tanpa kunci."""
    if config.ALLOW_UNAUTH_FINANCE_CALLBACK and caller_is_unauthenticated(request):
        return SourceModule.FINANCE
    return get_calling_module(x_api_key, authorization)
