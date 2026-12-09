"""Fungsi bantu untuk memanggil API modul lain.

Autentikasi keluar mengikuti mode tiap modul (lihat app/config.py):
    apikey -> X-API-Key
    bearer -> Authorization: Bearer <kunci tetap>
    oauth  -> Authorization: Bearer <token dari POST /oauth/token>
              (OAuth 2.0 client credentials; token disimpan sampai kedaluwarsa
               dan diminta ulang otomatis jika modul lain menjawab 401)
"""
import time
import uuid

import httpx

from app import config
from app.services.errors import ExternalServiceError

TIMEOUT_SECONDS = 20  # lewat ngrok, balasan mitra kadang lebih dari 5 detik

# {"FINANCE": (token, waktu_kedaluwarsa_epoch)}
_token_cache: dict[str, tuple[str, float]] = {}


def clear_token_cache() -> None:
    _token_cache.clear()


def check_mock_failure(module: str) -> None:
    """Saat mode mock, simulasikan modul mati jika terdaftar di MOCK_FAIL_MODULES."""
    if module in config.MOCK_FAIL_MODULES:
        raise ExternalServiceError(module, "simulasi gangguan (MOCK_FAIL_MODULES)")


# ---------------------------------------------------------------------------
# Autentikasi keluar
# ---------------------------------------------------------------------------
def _fetch_token(module: str, cfg: dict) -> tuple[str, float]:
    """Tukar client_id + client_secret menjadi Bearer token (OAuth client credentials)."""
    url = cfg["token_url"]
    if not url or not cfg["client_id"] or not cfg["client_secret"]:
        raise ExternalServiceError(
            module, f"{module}_CLIENT_ID / {module}_CLIENT_SECRET / alamat token belum diisi di .env"
        )
    form = {
        "grant_type": "client_credentials",
        "client_id": cfg["client_id"],
        "client_secret": cfg["client_secret"],
    }
    try:
        # JSON dulu: Keuangan dan HRM memakai JSON (HRM menjawab 500 jika dikirimi form)
        response = httpx.post(url, json=form, timeout=TIMEOUT_SECONDS)
        if response.status_code in (400, 415, 422):
            # Cadangan untuk server yang hanya membaca form (standar OAuth)
            response = httpx.post(url, data=form, timeout=TIMEOUT_SECONDS)
    except httpx.HTTPError as exc:
        raise ExternalServiceError(module, f"gagal mengambil token: {exc}") from exc
    if response.status_code >= 400:
        raise ExternalServiceError(
            module, f"gagal mengambil token (HTTP {response.status_code})",
            upstream_status=response.status_code,
        )
    data = response.json()
    token = data.get("access_token") or data.get("token")
    if not token:
        raise ExternalServiceError(module, "respons token tidak berisi access_token")
    expires_in = float(data.get("expires_in") or 900)
    return token, time.time() + max(expires_in - 30, 30)  # sisakan 30 detik


def _get_token(module: str, cfg: dict, force_refresh: bool = False) -> str:
    cached = _token_cache.get(module)
    if cached and not force_refresh and cached[1] > time.time():
        return cached[0]
    token, expires_at = _fetch_token(module, cfg)
    _token_cache[module] = (token, expires_at)
    return token


def _auth_headers(module: str, force_refresh: bool = False) -> dict:
    cfg = config.OUTGOING_AUTH.get(module, {})
    mode = cfg.get("mode", "apikey")
    if mode == "oauth":
        return {"Authorization": f"Bearer {_get_token(module, cfg, force_refresh)}"}
    if mode == "bearer":
        return {"Authorization": f"Bearer {cfg['api_key']}"} if cfg.get("api_key") else {}
    return {"X-API-Key": cfg["api_key"]} if cfg.get("api_key") else {}


def _headers(module: str, request_id: str | None, force_refresh: bool = False) -> dict:
    headers = {"X-Request-ID": request_id or str(uuid.uuid4()), "ngrok-skip-browser-warning": "true"}
    if request_id:
        # ID tetap untuk pengiriman yang bisa diulang -> penerima boleh menolak data ganda
        headers["Idempotency-Key"] = request_id
    headers.update(_auth_headers(module, force_refresh))
    return headers


def _send(module: str, method: str, url: str, request_id: str | None, **kwargs) -> httpx.Response:
    """Kirim satu request. Jika mode oauth dan modul lain menjawab 401,
    token diperbarui sekali lalu request diulang."""
    try:
        response = httpx.request(
            method, url, headers=_headers(module, request_id),
            timeout=TIMEOUT_SECONDS, **kwargs,
        )
        if response.status_code == 401 and config.OUTGOING_AUTH.get(module, {}).get("mode") == "oauth":
            _token_cache.pop(module, None)
            response = httpx.request(
                method, url, headers=_headers(module, request_id, force_refresh=True),
                timeout=TIMEOUT_SECONDS, **kwargs,
            )
    except httpx.HTTPError as exc:
        raise ExternalServiceError(module, str(exc)) from exc
    return response


def _body_of(response: httpx.Response):
    try:
        return response.json()
    except ValueError:
        return None


def _raise_for_error(module: str, response: httpx.Response) -> None:
    if response.status_code >= 400:
        raise ExternalServiceError(
            module, f"HTTP {response.status_code}: {response.text[:200]}",
            upstream_status=response.status_code, upstream_body=_body_of(response),
        )


# ---------------------------------------------------------------------------
# GET / POST
# ---------------------------------------------------------------------------
def get_json(module: str, base_url: str, path: str, params: dict | None = None):
    """GET ke modul lain. Mengembalikan None jika 404."""
    if not base_url:
        raise ExternalServiceError(module, f"alamat {module} belum diisi di .env")
    response = _send(module, "GET", f"{base_url}{path}", None, params=params)
    if response.status_code == 404:
        return None
    _raise_for_error(module, response)
    return response.json()


def post_json(module: str, base_url: str, path: str, payload: dict,
              request_id: str | None = None) -> dict:
    """POST ke modul lain.

    request_id dikirim sebagai header X-Request-ID DAN Idempotency-Key. Untuk
    pengiriman yang bisa dicoba ulang (invoice, permintaan produksi, komplain),
    CRM memakai ID yang SAMA di setiap percobaan, sehingga modul penerima bisa
    menolak data ganda (kontrak SCM dan Keuangan sama-sama mensyaratkan ini).
    """
    if not base_url:
        raise ExternalServiceError(module, f"alamat {module} belum diisi di .env")
    response = _send(module, "POST", f"{base_url}{path}", request_id, json=payload)
    _raise_for_error(module, response)
    return response.json() if response.content else {}
