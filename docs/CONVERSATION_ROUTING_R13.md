# R13 — Perbaikan konteks percakapan

Private owner dan trusted group tetap mengikuti ACL yang ada. `/routecheck` menguji router lokal (tidak menghubungi Nextcloud); `/nextcloudstatus` menguji WebDAV. Pencarian file/folder biasa tetap langsung ke Nextcloud sebelum terminal/AI. Jika router R13 tidak muncul, periksa proses Agent aktif dan source yang dijalankan; log percakapan saja tidak membuktikan mengapa deployment R11.1 tidak merespons di grup.

- Halo/tes: respons langsung, putus konteks percakapan dan konfirmasi admin yang belum dijalankan; draft dokumen tetap ada.
- /batal: draft aktif dibatalkan; konteks lama LangGraph tidak dipakai lagi, termasuk setelah restart. Data yang sudah disimpan tidak berubah. Proposal transaksi/pembayaran masih harus dibatalkan dengan tombol masing-masing.
- Pengingat eksplisit: "Buatkan pengingat tanggal 8 desember 2026 jam 9 pagi untuk kirim penawaran mesin". Tanggal/jam diketahui: penyimpanan langsung, tanpa AI. Jika jam hilang pada format tanggal + untuk kegiatan, balas "09.00" dalam 5 menit, dari anggota dan topik yang sama. Jam tanpa konteks tidak mencatat apa pun. Waktu lampau ditolak. Untuk bahasa lain, AI tetap digunakan; jam numerik eksplisit dikoreksi sebelum menyimpan. Tidak mengubah pengingat lama.
- Pengingat yang menampilkan "Jadwal diubah" berasal dari tindakan callback; tombol Geser 30 menit benar-benar menggeser jadwal. Tidak perlu mengetik simpan setelah tersimpan.
- Tidak melanjutkan alat folder/ping hanya dari riwayat AI. Konfirmasi direktori lama kedaluwarsa setelah 5 menit; path lanjutan perlu eksplisit.

Batas: belum semua bahasa tanggal, waktu relatif, atau konteks multi-turn didukung secara deterministik. Riwayat legacy dan draft bisnis tetap bersifat per chat; pending pengingat baru per pengirim/topik. Reset konteks bersama di grup tidak membatalkan pengingat tersimpan. Tidak ada perubahan ACL, kredensial atau schema. Uji aktual grup dan privat sesudah selective upgrade.