"""Token instance untuk menjaga ID dokumen tetap unik lintas reset database."""

from __future__ import annotations

import os
import secrets

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import AppSetting

# Tanpa 0/O dan 1/I/L agar nomor dokumen tidak ambigu saat dibaca ulang.
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
TOKEN_LENGTH = 6
SETTING_KEY = "instance_token"


def instance_token(db: Session) -> str:
    """Token dari env (bila diisi) atau dari app_settings; dibuat sekali per database."""
    override = os.getenv("CRM_INSTANCE_TOKEN", "").strip().upper()
    if override:
        return override
    setting = db.get(AppSetting, SETTING_KEY)
    if setting is None:
        setting = AppSetting(
            key=SETTING_KEY,
            value="".join(secrets.choice(ALPHABET) for _ in range(TOKEN_LENGTH)),
        )
        db.add(setting)
        db.commit()
    return setting.value


def ensure_instance_token() -> None:
    with SessionLocal() as db:
        instance_token(db)
