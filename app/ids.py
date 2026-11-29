"""Tipe ID untuk data milik modul lain.

Modul lain memakai kode berupa teks, bukan angka:
    - HRM  : kode karyawan  "EMP-001"
    - SCM  : kode produk    "OIL-001"
CRM hanya menyimpan kode itu apa adanya (sebagai teks). Tipe di bawah ini
menerima teks maupun angka dari klien, lalu selalu mengubahnya jadi teks,
sehingga data lama yang memakai angka (misalnya sales_id=1) tetap bisa dibaca.
"""
from typing import Annotated

from pydantic import BeforeValidator


def _to_text(value):
    if isinstance(value, bool):  # True/False bukan ID yang sah
        raise ValueError("ID tidak boleh berupa true/false")
    if isinstance(value, (int, str)):
        text = str(value).strip()
        if not text:
            raise ValueError("ID tidak boleh kosong")
        return text
    return value


ExtId = Annotated[str, BeforeValidator(_to_text)]
