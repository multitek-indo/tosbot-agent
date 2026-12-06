# R10.1 — Ringkasan bisnis

Release candidate v1.14.0-rc.2 / Dashboard 0.4.0-rc.2. Delapan indikator: pelanggan aktif, pekerjaan berjalan, pekerjaan selesai, nilai invoice aktif, nilai penawaran aktif, piutang terverifikasi, pembayaran terlacak, dan piutang lewat jatuh tempo.

Semua nominal dokumen dan piutang mencakup seluruh periode, bukan grafik kas enam bulan. Penawaran dan invoice aktif dihitung dari dua sumber (dashboard dan snapshot Telegram), tanpa arsip. Nilai penawaran termasuk penawaran yang telah dikonversi selama penawaran masih aktif: **jangan jumlahkan dengan invoice sebagai omzet**. Piutang memakai agregat report yang sama, sebelum pagination. Pembayaran terlacak mencakup saldo awal terverifikasi dan pembayaran aktif; tidak sama dengan kas masuk. Piutang overdue adalah bagian dari outstanding. Invoice belum diverifikasi atau konflik tidak dimasukkan dalam saldo terverifikasi. Akun hilang dan snapshot lama/tidak ada menimbulkan peringatan. Hapus/pulihkan dokumen lalu buka Ringkasan atau Segarkan. Tidak ada perubahan schema atau pencatatan uang.

## Instalasi dan upgrade

VPS baru: ikuti [panduan R10](R10_RELEASE_CANDIDATE.md) dengan tag v1.14.0-rc.2. VPS yang sudah menjalankan R8 dengan patch arsip: script upgrade selektif `scripts/deploy_overview_r101_vps.sh` memeriksa baseline dan melakukan staging, tes, backup source dan restart Dashboard saja. Tidak menggunakan installer fresh, tidak mengubah Agent, branding, data, atau versi paket yang terpasang. Hard refresh browser setelah pemasangan. Jika baseline berbeda, hentikan dan review; jangan melewati hash gate. Full install dan live browser belum disertifikasi.
