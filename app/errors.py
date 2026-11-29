"""Bentuk error bersama (kontrak antar modul):
    {"error": {"code": "...", "message": "...", "request_id": "..."}}
Field "detail" tetap disertakan untuk frontend CRM. Payload tidak valid = 400.
Header X-Request-ID dari pemanggil diteruskan kembali di respons."""
import uuid

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.services.errors import ExternalServiceError

DEFAULT_CODES = {
    400: "BAD_REQUEST", 401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED", 409: "CONFLICT", 422: "BUSINESS_RULE", 503: "PARTNER_UNAVAILABLE",
}


def _respond(request: Request, status_code: int, code: str, message: str, detail, headers=None):
    request_id = getattr(request.state, "request_id", "")
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "request_id": request_id}, "detail": detail},
        headers=headers,
    )


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request.state.request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        code = DEFAULT_CODES.get(exc.status_code, "HTTP_ERROR")
        detail = exc.detail
        if isinstance(detail, dict) and detail.get("code"):
            code, detail = detail["code"], detail.get("message") or detail["code"]
        if isinstance(exc, ExternalServiceError) and exc.upstream_code:
            code = str(exc.upstream_code)
        return _respond(request, exc.status_code, code, str(detail), detail, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid_payload(request: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {"loc": [], "msg": "payload tidak valid"}
        message = f"{'.'.join(str(part) for part in first['loc'])}: {first['msg']}"
        return _respond(request, 400, "PAYLOAD_INVALID", message, jsonable_encoder(exc.errors()))
