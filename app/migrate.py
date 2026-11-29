"""Migrasi ringan untuk SQLite.

`Base.metadata.create_all()` hanya membuat tabel yang BELUM ada. Jika crm.db lama
sudah ada, kolom baru (hasil penyesuaian kontrak integrasi) tidak ikut ditambahkan
dan aplikasi error. Fungsi di bawah menambahkan kolom yang kurang secara otomatis
agar crm.db lama tetap bisa dipakai tanpa harus dihapus.

Catatan: perubahan tipe kolom sales_id / product_id (angka -> teks) tidak perlu
migrasi, karena SQLite menyimpan nilai apa adanya dan CRM membacanya sebagai teks.
"""
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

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
    },
}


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
