"""Autentikasi untuk endpoint yang dipanggil modul lain.

Inbound final: hanya ``Authorization: Bearer <token>`` hasil
``POST /oauth/token`` (OAuth 2.0 client credentials). CRM menentukan
"siapa yang memanggil" dari token, BUKAN dari isi body, sehingga satu
modul tidak bisa mengaku sebagai modul lain. Scope ditegakkan dari
method HTTP: GET -> ``read``, selainnya -> ``write``.
"""
import base64
import hashlib
import json
import secrets
from datetime import timedelta

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app import config
from app.clock import utcnow
from app.database import get_db
from app.enums import SourceModule
from app.models import OAuthClient, OAuthToken, PartnerIdempotency

_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 16384, 8, 1


def _hash_secret(secret: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(secret.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32)
    return ":".join(["scrypt", str(_SCRYPT_N), str(_SCRYPT_R), str(_SCRYPT_P),
                     base64.b64encode(salt).decode(), base64.b64encode(digest).decode()])


def _verify_secret(secret: str, stored: str) -> bool:
    try:
        _, n, r, p, salt_b64, digest_b64 = stored.split(":")
        digest = hashlib.scrypt(secret.encode(), salt=base64.b64decode(salt_b64),
                                n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return secrets.compare_digest(digest, base64.b64decode(digest_b64))


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def ensure_oauth_clients(db: Session) -> None:
    """Seed/upsert client dari config; hanya hash scrypt yang disimpan."""
    for client_id, entry in config.OAUTH_CLIENTS.items():
        row = db.get(OAuthClient, client_id)
        if row is None:
            db.add(OAuthClient(client_id=client_id, secret_hash=_hash_secret(entry["secret"]),
                               scopes=entry["scopes"], module=entry["module"]))
        else:
            row.secret_hash, row.scopes, row.module = _hash_secret(entry["secret"]), entry["scopes"], entry["module"]
    db.commit()


def issue_token(db: Session, client_id: str, client_secret: str, grant_type: str | None = None) -> dict:
    if grant_type is not None and grant_type != "client_credentials":
        raise HTTPException(status_code=400, detail="grant_type harus client_credentials")
    row = db.get(OAuthClient, client_id)
    if row is None or not _verify_secret(client_secret, row.secret_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Client ID atau secret salah")
    token = secrets.token_urlsafe(32)
    ttl = config.PARTNER_TOKEN_TTL_SECONDS
    db.add(OAuthToken(token_hash=_token_hash(token), client_id=client_id,
                      expires_at=utcnow() + timedelta(seconds=ttl)))
    db.commit()
    return {"access_token": token, "token_type": "Bearer", "expires_in": ttl, "scope": row.scopes}


def _bearer_token(authorization: str | None) -> str | None:
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token.strip():
            return token.strip()
    return None


def _caller_from_oauth(db: Session, token: str, required_scope: str) -> SourceModule | None:
    """(module) jika token dikenal; None jika tidak dikenal. Scope kurang -> 403."""
    record = db.get(OAuthToken, _token_hash(token))
    if record is None:
        return None
    if record.expires_at.tzinfo is None:
        from datetime import timezone
        record.expires_at = record.expires_at.replace(tzinfo=timezone.utc)
    if record.expires_at <= utcnow():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token kedaluwarsa")
    client = db.get(OAuthClient, record.client_id)
    if client is None:
        return None
    if required_scope not in client.scopes.split():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Scope {required_scope} wajib")
    return SourceModule(client.module)


def _extract_key(x_api_key: str | None, authorization: str | None) -> str | None:
    if x_api_key:
        return x_api_key
    return _bearer_token(authorization)


def get_calling_module(
    request: Request,
    db: Session = Depends(get_db),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> SourceModule:
    required_scope = "read" if request.method == "GET" else "write"
    token = _bearer_token(authorization)
    if token:
        caller = _caller_from_oauth(db, token, required_scope)
        if caller is not None:
            return caller
    key = _extract_key(x_api_key, authorization)
    if not key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Header Authorization: Bearer wajib diisi untuk endpoint integrasi",
        )
    for module_name, expected in config.INCOMING_API_KEYS.items():
        if expected and secrets.compare_digest(key.encode(), expected.encode()):
            return SourceModule(module_name)
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="Kunci API tidak valid"
    )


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
    db: Session = Depends(get_db),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> SourceModule:
    """Khusus callback pembayaran: sama dengan endpoint integrasi lain, kecuali
    ALLOW_UNAUTH_FINANCE_CALLBACK=true dan request sama sekali tanpa kunci."""
    if config.ALLOW_UNAUTH_FINANCE_CALLBACK and caller_is_unauthenticated(request):
        return SourceModule.FINANCE
    return get_calling_module(request, db, x_api_key, authorization)
