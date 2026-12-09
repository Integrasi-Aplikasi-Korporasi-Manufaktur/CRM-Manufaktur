"""Migrasi ringan untuk SQLite.

`Base.metadata.create_all()` hanya membuat tabel yang BELUM ada. Jika crm.db lama
sudah ada, kolom baru (hasil penyesuaian kontrak integrasi) tidak ikut ditambahkan
dan aplikasi error. Fungsi di bawah menambahkan kolom yang kurang secara otomatis
agar crm.db lama tetap bisa dipakai tanpa harus dihapus.

Catatan: perubahan tipe kolom sales_id / product_id (angka -> teks) tidak perlu
migrasi, karena SQLite menyimpan nilai apa adanya dan CRM membacanya sebagai teks.
"""
from datetime import datetime, timezone

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from app.clock import WIB

# {tabel: {kolom: definisi SQL}}
NEW_COLUMNS = {
    "sales_orders": {
        "invoice_number": "VARCHAR(50)",
        "payment_term_days": "INTEGER NOT NULL DEFAULT 30",
        "required_date": "DATE",
        "production_status": "VARCHAR(30)",
        "shipment_no": "VARCHAR(50)",
        "payment_status": "VARCHAR(20)",
        "paid_amount": "INTEGER NOT NULL DEFAULT 0",
        "paid_at": "DATETIME",
        "advance_amount": "INTEGER NOT NULL DEFAULT 0",
        "advance_reference": "VARCHAR(50)",
        "advance_received_at": "DATETIME",
        "dp_required": "BOOLEAN NOT NULL DEFAULT 0",
        "invoice_date": "DATE",
        "invoice_due_date": "DATE",
        "invoice_total": "INTEGER",
        "outstanding_amount": "INTEGER",
        "finance_approval_id": "VARCHAR(50)",
        "advance_refund_requested_on": "DATE",
    },
    "manpower_requests": {
        "period": "VARCHAR(7)",
    },
    "complaints": {
        "scm_status": "VARCHAR(30)",
        "decision": "VARCHAR(30)",
        "credit_amount": "INTEGER",
        "credit_note_id": "VARCHAR(50)",
        "lot_no": "VARCHAR(50)",
        "scm_decision": "VARCHAR(30)",
        "credit_issued_on": "DATE",
        "finance_approval_id": "VARCHAR(50)",
        "sync_status": "VARCHAR(30) NOT NULL DEFAULT 'SYNCED'",
        "sync_error": "TEXT",
    },
}


# Kolom datetime yang ditulis versi lama memakai jam lokal server (WIB).
_STAMP_COLUMNS = {
    "customers": ("created_at", "updated_at"),
    "leads": ("closed_at", "created_at", "updated_at"),
    "quotations": ("created_at", "updated_at"),
    "manpower_requests": ("created_at", "updated_at"),
    "sales_orders": ("created_at", "updated_at", "paid_at", "advance_received_at",
                     "confirmed_at", "completed_at"),
    "sales_order_status_history": ("changed_at",),
    "complaints": ("created_at", "updated_at", "resolved_at"),
    "credit_checks": ("checked_at",),
}


def to_utc_text(value: str, local_tz: timezone) -> str | None:
    """Ubah stempel tanpa zona menjadi UTC berzona. Stempel berzona dikembalikan apa adanya.

    Dipisah dari SQL agar bisa diuji: SQLite tidak punya fungsi konversi zona.
    """
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if moment.tzinfo is not None or value.endswith("+00:00") or value.endswith("Z"):
        return value
    # Lebar tetap (microsecond selalu ada) supaya urutan teks = urutan waktu.
    return moment.replace(tzinfo=local_tz).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f+00:00")


def utc_normalize(engine: Engine, local_tz: timezone = WIB) -> list[str]:
    """Sekali jalan: stempel lama (jam lokal server) diubah menjadi UTC berzona.

    Idempoten karena stempel yang sudah berzona dilewati. Tabel kosong tidak disentuh.
    """
    converted = []
    inspector = inspect(engine)
    existing = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, columns in _STAMP_COLUMNS.items():
            if table not in existing:
                continue
            present = {c["name"] for c in inspector.get_columns(table)}
            for column in columns:
                if column not in present:
                    continue
                rows = conn.execute(
                    text(f"SELECT rowid, {column} FROM {table} WHERE {column} IS NOT NULL")
                ).fetchall()
                for rowid, value in rows:
                    fixed = to_utc_text(value, local_tz)
                    if fixed and fixed != value:
                        conn.execute(
                            text(f"UPDATE {table} SET {column} = :v WHERE rowid = :r"),
                            {"v": fixed, "r": rowid},
                        )
                        converted.append(f"{table}.{column}")
    return converted


def ensure_columns(engine: Engine) -> list[str]:
    """Tambahkan kolom yang belum ada. Mengembalikan daftar kolom yang ditambahkan."""
    added = []
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, columns in NEW_COLUMNS.items():
            if table not in existing_tables:
                continue  # tabel baru dibuat penuh oleh create_all
            present = {c["name"] for c in inspector.get_columns(table)}
            for column, definition in columns.items():
                if column not in present:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}"))
                    added.append(f"{table}.{column}")
    return added
