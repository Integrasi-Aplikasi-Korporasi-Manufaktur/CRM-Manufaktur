"""Cek token instance dan format ID lintas divisi tanpa database permanen."""

from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HANDLE, DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(HANDLE)
os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH}"
os.environ.pop("CRM_INSTANCE_TOKEN", None)
sys.path.insert(0, str(ROOT))

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.instance import ALPHABET, instance_token  # noqa: E402
from app.models import AppSetting  # noqa: E402
from app.routers.complaints import _generate_complaint_number  # noqa: E402
from app.routers.manpower import _generate_code  # noqa: E402
from app.routers.sales_orders import _generate_order_number  # noqa: E402


def main() -> None:
    try:
        Base.metadata.create_all(engine)
        with SessionLocal() as db:
            token = instance_token(db)
            assert re.fullmatch(f"[{ALPHABET}]{{6}}", token), token
            assert instance_token(db) == token, "token harus stabil dalam satu database"

            db.delete(db.get(AppSetting, "instance_token"))
            db.commit()
            replacement = instance_token(db)
            assert replacement != token, "reset database harus menghasilkan token baru"
            assert replacement != "", "token pengganti tidak boleh kosong"

            number = _generate_order_number(db)
            complaint = _generate_complaint_number(db)
            manpower = _generate_code(db)
            assert re.fullmatch(r"SO-\d{6}-[A-Z2-9]{6}-0001", number), number
            assert re.fullmatch(r"CMP-\d{6}-[A-Z2-9]{6}-0001", complaint), complaint
            assert re.fullmatch(r"MR-CRM-\d{6}-[A-Z2-9]{6}-0001", manpower), manpower

        os.environ["CRM_INSTANCE_TOKEN"] = "ABCDEF"
        with SessionLocal() as db:
            assert instance_token(db) == "ABCDEF"
        print("instance identity OK")
    finally:
        Path(DB_PATH).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
