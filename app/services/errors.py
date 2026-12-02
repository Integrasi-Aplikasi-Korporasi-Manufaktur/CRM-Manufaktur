"""Error standar ketika modul lain (HRM/SCM/Keuangan) gagal dihubungi atau menolak."""
from fastapi import HTTPException, status


class ExternalServiceError(HTTPException):
    def __init__(self, module: str, reason: str, *, upstream_status: int | None = None,
                 upstream_body=None):
        rejected = upstream_status is not None and 400 <= upstream_status < 500
        super().__init__(
            status_code=upstream_status if rejected else status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(f"Modul {module} menolak permintaan: {reason}"
                    if rejected
                    else f"Modul {module} tidak dapat dihubungi: {reason}. Silakan coba lagi nanti."),
        )
        self.module = module
        self.reason = reason
        # Diisi jika modul lain SEMPAT menjawab tetapi menolak (HTTP 4xx/5xx)
        self.upstream_status = upstream_status
        self.upstream_body = upstream_body

    @property
    def upstream_code(self) -> str | None:
        """Kode error dari modul lain, mis. CREDIT_LIMIT_EXCEEDED, jika ada."""
        body = self.upstream_body
        if not isinstance(body, dict):
            return None
        err = body.get("error")
        if isinstance(err, dict):
            return err.get("code")
        if isinstance(err, str):
            return err
        detail = body.get("detail")
        if isinstance(detail, dict):
            return detail.get("code")
        return body.get("code")
