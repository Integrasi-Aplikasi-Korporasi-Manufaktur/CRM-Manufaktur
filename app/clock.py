"""Sumber waktu CRM.

Kontrak §4 mewajibkan waktu ISO-8601 UTC, jadi semua stempel disimpan sebagai
datetime UTC berzona (SQLite menulis "2026-12-06 08:46:18+00:00"). Aplikasi
tetap memakai hari WIB untuk penomoran dokumen dan filter tanggal karena
pengguna melihat tanggal lokal; pergeseran UTC dilakukan di satu tempat ini.
"""
from datetime import date, datetime, timedelta, timezone

WIB = timezone(timedelta(hours=7), "WIB")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def local_now() -> datetime:
    """Waktu WIB untuk teks yang dibaca operator (catatan komplain, preview)."""
    return utcnow().astimezone(WIB)


def local_date(value: datetime | None = None) -> date:
    """Tanggal WIB dari stempel UTC; stempel lama tanpa zona dianggap UTC."""
    moment = value or utcnow()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(WIB).date()


def utc_day_bounds(day: date) -> tuple[datetime, datetime]:
    """Rentang satu hari WIB dalam UTC, setara Asia/Jakarta.
    shortcut: WIB tanpa DST sehingga offset tetap; ubah bila zona pengguna berubah."""
    start = datetime.combine(day, datetime.min.time(), tzinfo=WIB)
    return start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc)
