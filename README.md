# CRM Backend: PT Panata Jaya Mandiri (Kelompok 7)

Backend modul Customer Relationship Management berbasis **FastAPI + SQLite**,
terintegrasi dengan modul HRM (Kelompok 12), SCM (Kelompok 8), dan Keuangan (Kelompok 2)
lewat REST API (JSON).

> Versi 1.3: bawaan integrasi asli, DP 30%, diskon dari Keuangan, beban sales, callback lengkap.
> Disamakan dengan repo kontrak `proposal-divisi`, kode `Keuangan-Manufaktur` (8e4e682),
> dan kode `HRM-Manufaktur` (a8bfc3d). SCM masih mengikuti proposal karena kodenya belum ada.
> **Belum diuji langsung ke server asli modul lain.**

## Cara menjalankan

```bash
python -m venv venv
# Windows: venv\Scripts\activate        Linux/Mac/Codespaces: source venv/bin/activate
pip install -r requirements.txt
# Windows: copy .env.example .env       Linux/Mac/Codespaces: cp .env.example .env
python seed.py --reset
python -m uvicorn app.main:app --reload --port 8000
```

Bawaan = **integrasi asli** (`USE_MOCK_SERVICES=false`). Isi link ngrok dan kunci di `.env`.
Untuk latihan sendiri tanpa modul lain: cukup set `USE_MOCK_SERVICES=true`.
`seed.py` mengisi lead dengan kode sales `EMP-005`/`EMP-006`; cocokkan dengan data HRM yang dipakai.

- `/health` : cek server hidup
- `/docs`   : dokumentasi API (Swagger)

Jika memakai `crm.db` lama, kolom baru ditambahkan otomatis saat server mulai.
Data lama dengan `sales_id` angka tetap terbaca, tetapi untuk demo sebaiknya
`python seed.py --reset` agar kode sales sama dengan data HRM (`EMP-005`, `EMP-006`).

## Tes otomatis

```bash
python tests/e2e_flow.py        # alur lengkap, semua modul lain memakai mock
python tests/contract_flow.py   # CRM mode asli terhadap tiruan Keuangan & HRM (meniru kode asli) dan SCM (proposal)
```

Tiruan disalin tangan dari kode mitra; kode mitra tidak dijalankan. Keduanya memakai database
terpisah sehingga `crm.db` tidak tersentuh.

## Daftar endpoint (prefix `/v1`)

### Dipakai frontend CRM
| Fitur | Endpoint |
|---|---|
| Pelanggan & kontak | `GET/POST /customers`, `GET/PUT /customers/{id}`, `PATCH /customers/{id}/status`, `GET/POST /customers/{id}/contacts`, `PUT/DELETE /customers/{id}/contacts/{cid}` |
| Lead | `GET/POST /leads`, `GET/PUT /leads/{id}`, `PATCH /leads/{id}/stage`, `POST /leads/{id}/convert` |
| Quotation | `GET/POST /quotations`, `GET/PUT/DELETE /quotations/{id}`, `PATCH /quotations/{id}/status` |
| Sales order | `GET/POST /sales-orders` (POST menerima `payment_term_days`, `required_date`), `GET /sales-orders/{id atau nomor}`, `POST /sales-orders/{id}/confirm`, `POST /sales-orders/{id}/retry-sync`, `POST /sales-orders/{ref}/sync-scm`, `POST /sales-orders/{id}/advance` (catat DP), `POST /sales-orders/{id}/cancel` (dua tahap: refund DP bila sudah tercatat) |
| Komplain | `GET/POST /complaints`, `GET/PATCH /complaints/{id}`, `POST /complaints/{id}/forward`, `POST /complaints/{id}/sync-scm`, `PATCH /complaints/{id}/decision` (keputusan; potongan harga memicu credit note), `POST /complaints/{id}/credit-note` (kirim ulang) |
| Tenaga kerja (HRM) | `GET/POST /manpower-requests`, `GET /manpower-requests/{id}`, `POST /manpower-requests/{id}/send`, `POST /manpower-requests/{id}/sync-hrm` |
| Dashboard | `GET /dashboard/summary` |
| Data dari modul lain | `GET /sales-staff` (HRM), `GET /products`, `GET /products/{kode}` (SCM) |

### Disediakan CRM untuk modul lain

`{ref}` boleh kode bisnis (nomor pesanan/komplain, kode pelanggan) atau id angka.
"Kunci" = `X-API-Key` atau `Authorization: Bearer`.

| Pemanggil | Endpoint | Kunci | Keterangan |
|---|---|---|---|
| HRM | `POST /oauth/token` | client id + secret | Menukar kredensial jadi token (1 jam) |
| HRM | `PATCH /v1/manpower-requests/{kode}/status` | wajib (HRM) | Status anggaran/lowongan; sudah diterapkan, tidak berubah di kontrak ini |
| HRM | `GET /v1/sales/komisi?periode=YYYY-MM` | wajib (HRM) | `items[kode_karyawan, nama, total_komisi, jumlah_deal]` |
| HRM | `GET /health` | - | Cek server |
| Keuangan | `POST /api/v1/external/invoices/{invoice_no}/payment-callback` | wajib* | `UNPAID`/`PARTIAL`/`PAID`/`FAILED`; `PAID` menyelesaikan pesanan |
| Keuangan | `PATCH /sales-orders/{ref}/status` | wajib (Keuangan) | `COMPLETED` |
| Keuangan | `GET /customers/{ref}`, `GET /sales-orders/{ref}` | wajib (Keuangan) | `credit_limit_minor`, termin, `currency: IDR` |
| SCM | `PATCH /sales-orders/{ref}/status` | wajib (SCM) | `IN_PRODUCTION`, `READY_TO_SHIP`, `SHIPPED`; juga `/v1/crm/orders/{ref}/status` |
| SCM | `PATCH /v1/crm/complaints/{nomor}/status` | wajib (SCM) | `DIPROSES`, `PENGGANTIAN_DIKIRIM`, `SELESAI` + `decision`: `DITOLAK`/`PENGGANTIAN`/`POTONGAN_HARGA` |

\* Lihat `ALLOW_UNAUTH_FINANCE_CALLBACK` di bagian "Menyambung ke modul asli".
Hanya 4 alamat yang dilayani tanpa `/v1`: `PATCH /sales-orders/{ref}/status`, `GET /sales-orders/{ref}`,
`GET /customers/{ref}`, dan `POST /api/v1/external/invoices/{invoice_no}/payment-callback`. Endpoint lain hanya di `/v1`
(kecuali `/oauth/token`, `/health`, dan `/api/v1/external/...`). Callback pembayaran invoice TIDAK ada di `/v1/invoices/...`.
Callback komplain SCM hanya di `/v1/crm/complaints/{nomor}/status`.
`GET /v1/sales-commissions?period=` dan `GET /v1/sales-orders` tetap ada.

### Dipanggil CRM ke modul lain

| Modul | Endpoint | Kapan | Idempotency-Key |
|---|---|---|---|
| Keuangan | `POST /oauth/token` | sebelum memanggil API Keuangan | - |
| Keuangan | `POST /v1/credit-checks` | konfirmasi pesanan **dan** sebelum invoice | `credit-check:{so}` |
| Keuangan | `POST /v1/customer-advances` | DP dicatat | `customer-advance:{so}` |
| Keuangan | `POST /v1/customer-advance-refunds` | SO dibatalkan setelah DP tercatat | `customer-advance-refund:{so}` |
| Keuangan | `POST /v1/invoices` | SCM melapor `SHIPPED` | `invoice:{so}` |
| Keuangan | `POST /v1/credit-notes` | potongan harga komplain | `credit-note:{komplain}` |
| Keuangan | `POST /v1/discounts/calculate` | isi/simpan quotation | - |
| Keuangan | `GET /v1/reports/aging` | halaman pelanggan (`GET /v1/finance/aging`) | - |
| HRM | `POST /oauth/token` | sebelum memanggil API HRM | - |
| HRM | `GET /api/v1/external/employees?role=sales` | pilih sales | - |
| HRM | `POST` & `GET /api/v1/external/manpower-requests` | minta tenaga kerja, baca status dari daftar; pass-through tanpa perubahan | `manpower-request:{kode}` |
| SCM | `GET /products`, `GET /products/{kode}` | isi quotation | - |
| SCM | `POST /production-requests` | pesanan CONFIRMED (setelah DP bila wajib) | `production-request:{so}` |
| SCM | `GET /production-requests/{id}` | baca status produksi | - |
| SCM | `POST /quality-complaints`, `GET /quality-complaints/{id}` | komplain kualitas (+ `lot_no`) | `quality-complaint:{komplain}` |

`{so}` = nomor pesanan, `{komplain}` = nomor komplain.

## Aturan bisnis
- **DP wajib 30%** dari total sebelum PPN (`DP_PERCENT`) sebelum produksi untuk pelanggan baru
  (belum punya pesanan lunas) atau pesanan > Rp50.000.000. Nominal dihitung CRM.
- **Nomor dokumen unik**: pesanan `SO-202612-ABCDEF-0001`, komplain `CMP-...`, permintaan tenaga kerja `MR-CRM-...` (token instance 6 karakter, lihat "Nomor dokumen dan token instance"). Nomor tidak berulang walau database CRM direset, jadi tidak bentrok dengan data lama di Keuangan dan SCM. Nomor lama (`SO-202612-0001`) tetap terbaca.
- **Diskon** tidak diisi manual. Dihitung Keuangan saat quotation disimpan (lihat bagian endpoint diskon di bawah).
- **Cek kredit dua kali**: saat konfirmasi (ditolak: `422 CREDIT_LIMIT_EXCEEDED`, tetap DRAFT) dan sebelum invoice (ditolak: invoice ditahan, `PENDING`).
- **Komplain kualitas** wajib `lot_no`. Keputusan datang dari SCM; CRM hanya menerbitkan credit note
  (`POTONGAN_HARGA`, atau `PENGGANTIAN` yang tidak jadi diganti dengan alasan di `note`). Nilai diisi sebelum PPN.
- **Error**: `{"error": {"code", "message", "request_id"}}` (plus `detail` untuk frontend). Payload salah: `400`.
  Aturan bisnis yang dilanggar: `422` dengan kode, mis. `DP_AMOUNT_INVALID`, `CREDIT_NOTE_AMOUNT_INVALID`,
  `MANPOWER_ALREADY_SENT`, `MANPOWER_NOT_SENT`.

## Callback yang diterima CRM
Setiap perubahan di modul lain dikirim ke CRM saat itu juga (tanpa scheduler). Tombol "Baca status" tetap
ada sebagai cadangan. Halaman UI perlu dimuat ulang untuk melihat perubahan.

| Pengirim | Endpoint | Body |
|---|---|---|
| SCM | `PATCH /sales-orders/{nomor}/status` | `{"status": "IN_PRODUCTION" / "READY_TO_SHIP" / "SHIPPED", "shipment_no": "..."}` |
| SCM | `PATCH /v1/crm/complaints/{nomor}/status` | `{"status": "DIPROSES" / "PENGGANTIAN_DIKIRIM" / "SELESAI", "decision": "DITOLAK" / "PENGGANTIAN" / "POTONGAN_HARGA", "note": "..."}` |
| Keuangan | `POST /api/v1/external/invoices/{invoice_no}/payment-callback` | `{"sales_order_id", "status", "paid_minor", "outstanding_minor", "currency"}`; status `UNPAID`/`PARTIAL`/`PAID`; `PARTIAL` = `PARTIALLY_PAID` di Keuangan |
| HRM | `PATCH /v1/manpower-requests/{request_code}/status` | `{"status": "BELUM_CEK" / "OPEN" / "REJECTED" / "FILLED" / "CLOSED", "finance_reference": "..."}` |

Kode Keuangan sudah mengirim callback pembayaran. Callback SCM dan HRM harus dibuat di aplikasi mereka.

## Endpoint diskon Keuangan
`POST /v1/discounts/calculate`, dipanggil ke `FINANCE_DISCOUNT_PATH` (default `/discounts/calculate`, relatif ke `FINANCE_BASE_URL`).

```json
{"customer_id": "CUST-001", "customer_type": "B2B",
 "items": [{"product_id": "OIL-001", "quantity": 100, "unit_price_minor": 45000}]}
```
Balasan: `{"items": [{"product_id": "OIL-001", "discount_percent": 5}]}` (bilangan bulat 0-100, semua produk). Tier: `>=500` = 10%, `>=100` = 5%, selain itu 0%. Jika path sengaja dikosongkan, diskon 0%; jika path terisi tetapi Keuangan gagal, quotation tidak disimpan.

## Menyambung ke modul asli
Isi `.env` (`USE_MOCK_SERVICES=false`). Dengan ngrok cukup isi `FINANCE_NGROK_URL`, `HRM_NGROK_URL`, `SCM_NGROK_URL`.
Jalankan `ngrok http 8000` untuk CRM dan berikan link-nya ke kelompok lain. Link ngrok membuka juga endpoint UI
yang tidak memakai login, jadi bagikan seperlunya dan matikan setelah selesai.
- Keuangan: `FINANCE_NGROK_URL` (atau `FINANCE_BASE_URL=http://<host>:8000/v1`), `FINANCE_AUTH_MODE=oauth`, `FINANCE_CLIENT_ID=crm-kel7`, secret demo dari README Keuangan.
  Di sisi Keuangan, `CRM_BASE_URL` diisi alamat CRM (bawaan mereka port 8001: `uvicorn app.main:app --port 8001 --host 0.0.0.0`).
- HRM: `HRM_NGROK_URL` (atau `HRM_BASE_URL=http://<host>:<port>/api/v1/external`), `HRM_AUTH_MODE=oauth`, `HRM_CLIENT_ID=kel7_crm`, secret demo dari data awal HRM.
  Di pengaturan mitra HRM, `base_url` CRM diisi alamat CRM (bawaan mereka port 5002).
- Karena kode Keuangan mengirim callback **tanpa token**, `.env.example` mengaktifkan
  `ALLOW_UNAUTH_FINANCE_CALLBACK=true` untuk demo (tanpa baris itu di `.env`, callback ditolak 401). Saat aktif, siapa pun di jaringan yang tahu nomor pesanan bisa
  memalsukan status lunas, jadi pakai hanya untuk demo dan minta Keuangan mengirim token.

## Nomor dokumen dan token instance

Nomor sales order, komplain, dan permintaan tenaga kerja memakai token instance 6 karakter:
`SO-202612-ABCDEF-0001`, `CMP-202612-ABCDEF-0001`, `MR-CRM-202612-ABCDEF-0001`.
Token dibuat otomatis saat database pertama kali diinisialisasi dan disimpan di tabel
`app_settings`; reset database menghasilkan token baru sehingga ID tidak dipakai ulang oleh
Keuangan, HRM, atau SCM. Untuk mempertahankan token saat restore backup, isi
`CRM_INSTANCE_TOKEN=ABCDEF` di `.env`.

## Status sales order

```
DRAFT --CRM--> CONFIRMED --SCM--> IN_PRODUCTION --SCM--> READY_TO_SHIP --SCM--> SHIPPED --Keuangan--> COMPLETED
                    \___________________SCM (stok cukup)___________/
```

- SCM juga boleh memakai namanya sendiri: `MATERIAL_READY` = IN_PRODUCTION, `PRODUCED` = READY_TO_SHIP.
- SCM boleh melaporkan status SCM yang lebih maju (CONFIRMED -> SHIPPED); riwayat mencatat lompatannya.
- Selama DP wajib belum tercatat, perubahan status dari SCM ditolak `422 DP_REQUIRED`.
- 401: kunci kosong/salah, 403: modul tidak berwenang, 409: urutan status salah.
- `Idempotency-Key` opsional di `PATCH .../status` dan callback pembayaran: key sama + payload sama -> respons lama
  (tanpa mutasi ulang), key sama + payload beda -> `409 IDEMPOTENCY_CONFLICT`.
- Jika SCM/Keuangan mati, status tetap tersimpan, `sync_status=PENDING`, lalu `POST /v1/sales-orders/{id}/retry-sync`.

## Autentikasi

| Arah | Cara |
|---|---|
| Masuk | Kunci `CRM_KEY_FOR_...` (`X-API-Key`/Bearer), atau token dari `POST /oauth/token` (HRM) |
| Keluar ke Keuangan & HRM | `*_AUTH_MODE=oauth` |
| Keluar ke SCM | `SCM_AUTH_MODE=bearer` dan `SCM_API_KEY` |

## Tentang mock (data tiruan)

`USE_MOCK_SERVICES=true` memakai jawaban buatan di `app/services/`, jadi CRM bisa diuji tanpa
modul lain. Satu file per modul, setiap fungsi punya cabang mock dan cabang API asli; router
tidak tahu mana yang dipakai.

- **HRM tiruan:** `EMP-005` Rina Marlina, `EMP-006` Doni Saputra (sama dengan data HRM tema manufaktur)
- **SCM tiruan (4 kategori filter sesuai proposal SCM):** `OIL-001` Filter Oli, `AIR-001` Filter Udara,
  `FUL-001` Filter Bahan Bakar, `HYD-002` Filter Hidraulik Heavy Duty, `HYD-003` (stok 0), `OIL-000` (nonaktif)
- **Keuangan tiruan:** cek kredit disetujui jika `nilai pesanan <= limit - pesanan berjalan`; invoice `INV-<nomor pesanan>`
- `MOCK_FAIL_MODULES=FINANCE` (atau `SCM`, `HRM`, `SCM,FINANCE`) mensimulasikan modul mati

Panel "Simulasi modul lain" di frontend mengirim permintaan **sungguhan** ke API CRM seolah dari
SCM/Keuangan, untuk demo jika modul lain belum siap.

## Struktur folder

```
crm-backend/
├── app/
│   ├── config.py, database.py, enums.py, ids.py, migrate.py, models.py, security.py, main.py
│   ├── schemas/     # bentuk JSON request/response
│   ├── routers/     # endpoint per fitur
│   └── services/    # client ke HRM, SCM, Keuangan (mock/asli) + autentikasi keluar
├── crm-frontend/
├── tests/e2e_flow.py, tests/contract_flow.py
├── seed.py
└── requirements.txt
```

## Dashboard: definisi angka
- **Penjualan**: total nilai pesanan yang sudah dikonfirmasi (CONFIRMED atau lebih), berdasarkan tanggal konfirmasi
- **Sudah lunas**: total nilai pesanan COMPLETED, berdasarkan tanggal lunas
- **Konversi lead**: Deal / (Deal + Gagal) x 100%
- **Komplain terbuka**: komplain yang belum RESOLVED, saat ini
- **Komisi (untuk HRM)**: omzet pesanan lunas per sales per bulan x `COMMISSION_RATE_PERCENT` (asumsi simulasi)

## Database
13 tabel: customers, contacts, leads, quotations, quotation_items, sales_orders, sales_order_items,
sales_order_status_history, complaints, manpower_requests, serta referensi dokumen Keuangan
credit_checks, customer_advances, credit_notes.

## Waktu dan zona waktu
Semua stempel waktu disimpan dan dikirim dalam **UTC berzona** (`2026-12-06T08:46:18Z`),
sesuai kontrak §4. `app/clock.py` adalah satu-satunya sumber waktu:

- `utcnow()` untuk kolom `created_at`, `updated_at`, `confirmed_at`, `completed_at`, `paid_at`,
  `advance_received_at`, `changed_at`, `checked_at`, `resolved_at`, `closed_at`.
- `local_date()` untuk nomor dokumen (`SO-YYYYMM-TOKEN-…`, `QUO-…`, `MR-CRM-YYYYMM-TOKEN-…`, `CMP-YYYYMM-TOKEN-…`),
  tanggal jatuh tempo, dan tanggal kirim, karena operator membaca hari WIB.
- `utc_day_bounds(day)` untuk filter `date_from`/`date_to`: batas hari mengikuti WIB,
  disimpan sebagai UTC, sehingga pesanan pukul 23:30 WIB tidak jatuh ke hari berikutnya.

Tipe kolom `UTCDateTime` menulis teks ISO berakhiran `+00:00` karena driver SQLite membuang
offset dari tipe DATETIME. Saat aplikasi menyala, `utc_normalize()` mengubah stempel lama
(jam lokal server, tanpa zona) menjadi UTC sekali jalan; pemanggilan berikutnya tidak mengubah
apa pun. `crm.db` lama tetap bisa dipakai tanpa menghapus data.

## Yang masih perlu disepakati dengan kelompok lain
- Keuangan: endpoint diskon belum dibuat; callback belum mengirim token; DP belum terlihat dipotong dari invoice di kode mereka;
  fee sales dihitung CRM.
- SCM: kode belum ada, jadi path, bentuk `production-requests`, dan callback komplain belum terverifikasi.
- Bersama: DP 30% (keputusan CRM, konfirmasi ke Keuangan), komisi 1% (asumsi), pembatalan pesanan.
- HRM & SCM: perlu membuat pengiriman callback ke CRM.
