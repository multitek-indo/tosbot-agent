# Laporan keuangan — hotfix terintegrasi di main

Dashboard: buka Keuangan, pilih hari/bulan/tahun atau rentang tanggal, jenis,
kategori, sumber dan pencarian, kemudian Terapkan filter. Total dihitung dari
seluruh hasil, tabel 100 per halaman, tombol Excel/PDF mengunduh seluruh hasil
filter (batas ekspor eksplisit: 50.000 Excel, 5.000 PDF rincian).

Telegram: setelah integrasi aktif, contoh "berkan saya pdf ringkasan keuangan di
bulan desember 2026", "bagaimana rincian keuangan di bulan desember 2026?",
"buat PDF rincian pengeluaran transportasi bulan lalu". AI NLU mengekstrak maksud,
periode/filter/format; backend menggunakan bridge read-only dan angka yang sama
dengan dashboard. Teks rincian dibatasi 20 baris dengan pemberitahuan;
PDF ringkasan menampilkan agregat per kategori, PDF rincian menampilkan transaksi.
File laporan tidak membuat invoice atau entri transaksi baru.
Snapshot yang tidak tersedia ditandai; snapshot berusia >5 menit diberi peringatan.
Sumber tetap dashboard + snapshot Telegram, bukan saldo rekening.

Instalasi baru: clone repository dan checkout commit teruji
`1268dd35d5551cb580c68e27a80c602942c0a171`, jalankan installer agent dan dashboard sesuai README,
lalu hubungkan melalui connect_telegram.sh. Tag v1.13.1 dan dashboard-v0.3.0
yang lama belum menyertakan fitur finance baru. Tidak ada migrasi database.
CI lulus pada Python 3.12 dan 3.14 (run 47543638664).

Upgrade VPS dengan modifikasi lokal: backup dan audit perbedaan dahulu;
jangan menimpa seluruh direktori agent. Master source kini mencakup komponen aktif Brain, Intelligence, OCR dan Semantic; installer lengkap dan model terverifikasi diperlukan untuk fungsi indeks. Lihat ../docs/PRODUCTION_MASTER.md. Data produksi, API key,
token, dan konfigurasi pribadi tidak boleh dimasukkan ke repo publik.
