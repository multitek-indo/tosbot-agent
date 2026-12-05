# Laporan keuangan — kandidat perubahan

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

Upgrade kandidat: gunakan branch pengembangan hanya di staging. Backup data dan
konfigurasi sesuai README; jalankan installer dashboard untuk dependensi openpyxl
dan installer agent, kemudian connect_telegram.sh sesuai panduan. Periksa CI dan
uji percakapan Groq/Gemini nyata sebelum merge atau tag. Tidak ada migrasi data.
