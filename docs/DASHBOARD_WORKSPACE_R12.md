# R12 — Dashboard Workspace

## Pengguna

- **Ringkasan:** shortcut servis terlambat, jadwal hari ini, invoice belum lunas, verifikasi invoice, keuangan bulan ini. Shortcut mengatur ulang filter terkait.
- **Pekerjaan servis:** ketik nomor tiket/nama pelanggan/mesin/keluhan, pilih status, teknisi (huruf besar/kecil disatukan), jadwal aktif hari ini/terlambat/mendatang/belum dijadwalkan, rentang tanggal, urutkan jadwal/pelanggan/teknisi/estimasi/terbaru, atau pilih jumlah per halaman. Ringkasan pekerjaan aktif/terlambat/hari ini/selesai mencakup semua data, bukan hasil filter. Jadwal lampau tidak otomatis berarti pekerjaan selesai. Pilih status untuk menyimpan dan memuat ulang daftar. Tombol edit dan foto selalu mengacu ID tiket.
- **Pelanggan:** pencarian nama/PIC/kontak/alamat/catatan, urut nama/terbaru dan pagination.
- **Penawaran & invoice:** tab Piutang invoice, Dokumen aktif, Tempat sampah. Piutang tetap menggunakan filter server (reset ditambahkan). Dokumen aktif dan arsip punya filter jenis/sumber/tanggal, pencarian, urutan dan pagination. Total piutang tidak berubah karena filter daftar dokumen yang terpisah. Hapus/pulihkan tetap mengikuti aturan pembayaran dan identitas.
- **Keuangan:** periode cepat, filter server, ukuran halaman 10/25/50/100, ekspor seluruh hasil filter, bukan halaman. Urutan transaksi backend tetap terbaru.
- **Pengingat:** semua entri dari snapshot, pencarian, status, jadwal lengkap WIB, sortir dan pagination. Snapshot belum memuat aturan pengulangan; pengubahan melalui Telegram.
- **VPS & sistem:** status lebih mudah dibaca, indikator snapshot lama; refresh manual. **Pengaturan:** form konfigurasi dan autentikasi tetap dipertahankan, tidak menambahkan filter yang tidak diperlukan untuk jumlah akun kecil.
- Sidebar default terbuka pada desktop untuk pengguna baru; pilihan pengguna sebelumnya dipertahankan. Filter lokal bertahan selama halaman aplikasi masih terbuka, reset saat hard refresh. Tidak ada pencatatan bisnis dari filter.

## Engineer

Install VPS baru melalui tag v1.14.0-rc.3 setelah publikasi. VPS produksi R10.1 menggunakan selective patch `scripts/deploy_dashboard_r12_vps.sh` (staging, hash gate, backup, regression, restart dashboard, rollback source). Jangan menjalankan fresh installer pada VPS lama. Agent/Nextcloud config dan database tidak dimodifikasi. Empat daftar lokal mengambil seluruh data dari API, baru memfilter dan memaginasi di browser; bukan server-side pagination. Untuk volume sangat besar, tahap berikutnya adalah pagination/filter backend berindeks. Pengingat sekarang menggunakan seluruh snapshot, tidak lagi limit 100; tidak menjamin snapshot segar. Tidak ada perubahan schema. Versi runtime lama dapat tetap terlihat pada selective upgrade; cache key aset diperbarui. Uji browser desktop/mobile aktual dan data produksi setelah deployment.
CI includes headless Chromium interactions on mocked synthetic API (filter, pagination, edit ID, status update, document tab/archive/restore identity, finance filters and mobile reachability); not actual production browser or data.
