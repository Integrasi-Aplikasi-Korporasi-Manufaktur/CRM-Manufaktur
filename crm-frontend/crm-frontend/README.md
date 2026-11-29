# CRM Frontend: PT Panata Jaya Mandiri (Kelompok 7)

Tampilan web modul CRM. Dibuat dengan HTML + JavaScript biasa dan Tailwind CSS (lewat CDN),
tanpa proses build dan tanpa `npm install`. Semua data diambil dari backend CRM (`/v1`).

## Cara menjalankan

Backend harus sudah jalan di port 8000. Lalu, dari folder `crm-frontend`:

```bash
python -m http.server 5500
```

Buka `http://localhost:5500` (laptop), atau port 5500 lewat tab PORTS (Codespaces).

### Khusus GitHub Codespaces
Di tab **PORTS**, klik kanan port **8000**, pilih **Port Visibility**, lalu **Public**.
Tanpa ini browser tidak diizinkan memanggil API dari halaman frontend.

Alamat API dideteksi otomatis:
- Codespaces: `https://nama-5500.app.github.dev` memanggil `https://nama-8000.app.github.dev/v1`
- Laptop: `http://localhost:5500` memanggil `http://localhost:8000/v1`

Jika berbeda, ubah di halaman **Pengaturan**.

## Halaman

| Halaman | Isi |
|---|---|
| Dashboard | Penjualan, pesanan per status, penjualan per sales, lead, komplain terbuka, filter tanggal |
| Pelanggan | Daftar, cari, tambah, ubah, aktif/nonaktif, kontak PIC, quotation & pesanan pelanggan |
| Lead | Tambah, ubah, pindah tahap, jadikan pelanggan, buat quotation dari lead |
| Quotation | Buat dengan banyak produk; diskon otomatis dari Keuangan, kirim, setujui/tolak, buat sales order |
| Sales Order | Jalur status, konfirmasi (cek kredit), kirim ulang data yang gagal, riwayat status, komplain |
| Komplain | Catat, filter, perbarui (non-kualitas), teruskan ke SCM |
| Pengaturan | Alamat API, kunci panel simulasi, tes koneksi |

## Panel simulasi (untuk demo)

Di detail Sales Order dan halaman Komplain ada tombol **Simulasi SCM/Keuangan**.
Tombol ini mengirim permintaan yang sama seperti aplikasi SCM/Keuangan asli
(`PATCH .../status` + header `X-API-Key`), sehingga alur lengkap bisa didemokan
walaupun modul kelompok lain belum siap.

## Struktur

```
crm-frontend/
├── index.html          # kerangka: menu samping, modal, notifikasi
├── css/app.css         # gaya tambahan (tombol, tabel, jalur status)
└── js/
    ├── app.js          # router (#/halaman)
    ├── config.js       # alamat API & kunci simulasi
    ├── api.js          # pemanggil API + pesan error
    ├── ui.js           # format Rupiah, label status, modal, notifikasi
    └── pages/          # satu file per halaman
```
