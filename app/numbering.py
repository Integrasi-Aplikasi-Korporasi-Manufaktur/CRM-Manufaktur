"""Nomor dokumen yang dikirim ke modul lain (pesanan, komplain, permintaan tenaga kerja).

Format: AWALAN-TANGGAL-KODE, mis. SO-20261209-7K3F. Kode 4 karakter diacak, jadi nomor tidak
pernah berulang walau database CRM direset. Nomor urut lama (SO-202612-0001) bisa bentrok dengan
data yang masih tersimpan di Keuangan dan SCM (DP, invoice, pesanan produksi) setelah reset.
Huruf/angka yang mudah tertukar (0, O, 1, I) tidak dipakai agar mudah dibaca dan diketik.
"""
import secrets

from app.clock import local_date

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # 32 karakter
CODE_LENGTH = 4


def unique_number(db, model, column, prefix: str) -> str:
    """Buat nomor baru yang belum dipakai di tabel `model` (kolom `column`)."""
    while True:
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
        number = f"{prefix}-{local_date():%Y%m%d}-{code}"
        if db.query(model).filter(getattr(model, column) == number).first() is None:
            return number
