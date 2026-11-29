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
import secrets
import time

from fastapi import Header, HTTPException, Request, status

from app import config
from app.enums import SourceModule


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
