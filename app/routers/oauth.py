"""POST /oauth/token (OAuth 2.0 client credentials) untuk modul lain.
Body JSON ``{client_id, client_secret, grant_type}`` (form juga diterima)."""
import json
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.security import issue_token

router = APIRouter(tags=["Autentikasi mitra"])


@router.post("/oauth/token")
async def token(request: Request, db: Session = Depends(get_db)):
    raw = (await request.body()).decode("utf-8", errors="replace")
    if request.headers.get("content-type", "").startswith("application/x-www-form-urlencoded"):
        body = {key: values[0] for key, values in parse_qs(raw).items()}
    else:
        try:
            body = json.loads(raw or "{}")
        except ValueError:
            body = None
    if not isinstance(body, dict) or not body.get("client_id") or not body.get("client_secret"):
        raise HTTPException(status_code=400, detail="client_id dan client_secret wajib diisi")
    return issue_token(db, str(body["client_id"]), str(body["client_secret"]),
                       str(body["grant_type"]) if body.get("grant_type") is not None else None)
