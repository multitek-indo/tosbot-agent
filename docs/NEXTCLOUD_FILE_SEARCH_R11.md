# R11 — Nextcloud File Search

Pencarian live nama file dan folder via [WebDAV SEARCH resmi Nextcloud](https://docs.nextcloud.com/server/stable/developer_manual/client_apis/WebDAV/search.html). Tidak membaca SQL internal, tidak mengunduh isi dokumen, tidak membuat public share, tidak mengubah file. Tidak mengirim query atau metadata hasil ke model eksternal. Telegram tetap menerima pesan pencarian dan hasil (cloud chat). Gunakan akun khusus non-admin dengan akses baca folder yang memang diizinkan. R11.1 memberikan fungsi pencarian yang sama kepada owner privat dan seluruh anggota trusted group eksplisit, dengan aturan mention atau reply asli bot yang sudah berlaku. Grup lain tidak memiliki akses pencarian ini. Hasil metadata terlihat oleh seluruh anggota trusted group; tautan tetap memerlukan izin Nextcloud masing-masing.

## Konfigurasi pada VPS Agent

Buat akun Nextcloud khusus, misalnya `tosbot-search`, bagikan folder yang diizinkan sebagai view-only, dan buat app password dari pengaturan pribadi Security/Sessions. Jangan gunakan akun superadmin atau password utama. Login sebagai akun tersebut untuk memastikan share sudah diterima dan nama folder benar.

Buat /etc/tosbot-ai/nextcloud-search.json (root + grup runtime, mode 0640):

```json
{
  "enabled": true,
  "base_url": "https://cloud.example.com",
  "username": "tosbot-search",
  "folder": ""
}
```

base_url adalah origin HTTPS saja, tanpa /remote.php atau trailing path. folder kosong berarti seluruh file yang dapat dibaca oleh akun tersebut; gunakan nama folder di root akun (misalnya Dokumen Kantor) untuk mempersempit. Simpan app password saja di /etc/tosbot-ai/nextcloud-search.password dengan mode 0640, root dan grup runtime Agent. Tidak ada token di Git. Jangan tampilkan isi kedua file dalam log publik. TLS tetap diverifikasi, redirect tidak diikuti. Konfigurasi dibaca ulang setiap permintaan.

Uji dari VPS menggunakan service user yang sebenarnya:

```bash
sudo -u tosbot-ai env PYTHONPATH=/opt/tosbot-ai/src /opt/tosbot-ai/venv/bin/python -m tosbot_ai.nextcloud_search --check --query invoice
```

Jika service berjalan dengan user lain, sesuaikan. CLI hanya mencetak status dan jumlah kandidat. HTTP 207 valid dengan nol kandidat berarti search merespons, bukan bukti akses seluruh folder. 401/403: cek app password, hak akun dan kebijakan proxy. 404/405: cek scope, WebDAV dan proxy/tunnel yang mungkin memblokir SEARCH. TLS gagal: perbaiki sertifikat atau DNS, jangan nonaktifkan verifikasi.

## Penggunaan Telegram

- Cari file invoice PT Contoh
- Cari folder manual di Nextcloud
- File penawaran ada di mana?
- /carifile LK-1900B
- /carifolder administrasi
- /nextcloudstatus

Nama, lokasi, waktu modifikasi dan ukuran bila tersedia, serta tombol tautan internal file ID. Penerima harus login dan memiliki hak akses Nextcloud. Tidak ada public share. Maksimal lima hasil ditampilkan dari maksimal 16 respons server; kata kunci cocok dengan nama (semua token), bukan isi. File/folder difilter pada query server dan diverifikasi kembali pada hasil; pencarian luas tetap dibatasi. Tanggal yang disebut dalam query saat ini kata nama, bukan filter metadata. Tidak ada fuzzy search, OCR, download Telegram, atau pencarian isi pada tahap ini. Pola bahasa lokal tidak mencakup seluruh variasi bahasa. Fitur ini tidak menyentuh konfigurasi Intelligence atau DB bisnis. Untuk mematikan ubah enabled menjadi false.

CI memakai respons WebDAV sintetis dan ACL Telegram; server nyata perlu diuji dengan akun dan folder yang disetujui. Tidak ada kredensial atau file perusahaan di repository.

Untuk VPS R8/R9.2 yang telah menggunakan selective upgrade, gunakan script `scripts/deploy_nextcloud_r11_vps.sh` dari commit yang telah lulus CI. Script memeriksa baseline bot.py dan menjalankan tes staging, backup source, restart dan rollback Agent saja. Tidak mengubah DB. Setelah modul terpasang, jalankan `sudo bash scripts/setup_nextcloud_search.sh` dari checkout yang sama untuk membuat konfigurasi interaktif. Password dimasukkan tersembunyi di terminal, bukan ke perintah shell atau chat. Script menolak menimpa konfigurasi yang sudah ada. Jika probe gagal, konfigurasi tetap tersimpan agar engineer dapat mengoreksinya secara privat. Jangan jalankan installer fresh pada VPS lama.

## R11.1 — Trusted group

Gunakan `@nama_bot Cari file invoice`, `/carifile@nama_bot invoice`, atau reply langsung pada pesan bot dalam topik yang sama. Tidak perlu whitelist ID anggota satu per satu; gunakan konfigurasi `TELEGRAM_GROUPS_ENABLED=true`, `TELEGRAM_TRUSTED_GROUP_ADMIN=true` dan tepat satu `TELEGRAM_ALLOWED_GROUP_IDS` yang sudah ditetapkan. Pencarian menggunakan akun dan scope yang sama seperti privat; metadata dibalas di grup/topik peminta, tidak ke chat owner. Pengaturan Nextcloud tidak perlu diulang. Upgrade selektif R11 melalui `scripts/deploy_nextcloud_group_r111_vps.sh <reviewed-commit>` dengan staging dan backup dua source. Fitur berikutnya mengikuti kebijakan trusted group ini; tidak mengubah otorisasi modul lain pada patch ini.
