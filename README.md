# TosBot AI Agent + Operations Dashboard

[![Release](https://img.shields.io/badge/release-v1.14.0--rc.3-blue)](https://github.com/multitek-indo/tosbot-agent/releases/tag/v1.14.0-rc.3) [![CI](https://github.com/multitek-indo/tosbot-agent/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/multitek-indo/tosbot-agent/actions/workflows/ci.yml)

Asisten operasional melalui Telegram dan dashboard web untuk administrasi bisnis, keuangan, invoice, servis, pengingat, Knowledge Base dan pengelolaan VPS.

**Agent:** v1.14.0-rc.3 · **Dashboard:** v0.4.0-rc.3  
**Platform:** Ubuntu 24.04, systemd, Python, SQLite  
**Status:** kandidat R12; publikasi setelah regression dan fresh Core CI lulus. Bukan sertifikasi stable.

## 📚 Manual Book — Bahasa Indonesia

| Buku panduan | Isi | Akses |
| --- | --- | --- |
| **User Manual Book R10** | 12 bab — cara menggunakan Telegram, dashboard, pembuatan PDF, keuangan, piutang, pembayaran, pelanggan, servis, pengingat, arsip dan Knowledge Base | [Baca User Manual](docs/manuals/TosBot_User_Manual_R10.md) |
| **Engineer Manual Book R10** | 13 bab — instalasi dari VPS kosong, Core/Full, konfigurasi, integrasi, backup, restore, migrasi, upgrade dan troubleshooting | [Baca Engineer Manual](docs/manuals/TosBot_Engineer_Manual_R10.md) |

[Folder semua manual](docs/manuals/) · [Release terbaru](https://github.com/multitek-indo/tosbot-agent/releases/tag/v1.14.0-rc.3) · [Panduan instalasi R10](docs/R10_RELEASE_CANDIDATE.md) · [Catatan rilis](docs/RELEASE_NOTES_V1_14_RC3.md)

Buku panduan adalah edisi web Markdown yang dapat dibaca langsung di GitHub. Gunakan versi R10 ini sebagai acuan utama; panduan historis v1.13.1 bukan prosedur upgrade VPS yang sudah dikustomisasi.

## Fitur utama

| Modul | Kemampuan |
| --- | --- |
| Telegram AI | Bahasa natural, Groq utama / Gemini fallback, cooldown rate limit, validasi tindakan sebelum mengubah data |
| Keuangan | Pemasukan/pengeluaran, konfirmasi satu klik, filter tanggal/jenis/sumber, laporan PDF/Excel dashboard |
| Dokumen | Draft penawaran dan invoice PDF, nomor PO terpisah, memori dokumen final, konversi penawaran dashboard, tempat sampah dan pemulihan |
| Piutang | Verifikasi saldo awal, jatuh tempo, pembayaran sebagian/lunas, pengaitan pemasukan lama, histori dan koreksi |
| Pembayaran Telegram | Pilih invoice terverifikasi, pilih pemasukan baru/lama, konfirmasi Simpan/Batal; backend pembayaran bersama dashboard |
| Pelanggan dan servis | Pelanggan/PIC, pekerjaan, teknisi, jadwal, status dan foto; Telegram terutama baca saja melalui bridge |
| Pengingat | Satu kali, harian, mingguan, geser jadwal, snooze, pembatalan dan ringkasan harian |
| Knowledge Base (Full) | WebDAV privat, OCR, pencarian bukti lokal dan indeks ONNX; memori privat lokal |
| VPS | Monitoring sistem, diagnostik dan administrasi Linux sesuai izin |
| Dashboard | Login administrator, branding web, delapan indikator ringkasan (invoice, penawaran, piutang dan pembayaran terpisah), data bisnis dan statistik sistem |

Dashboard dan Agent menggunakan database SQLite terpisah. Snapshot Agent disinkronkan sekitar dua menit sekali; bridge lokal menyediakan pembacaan data dan alur pembayaran invoice terkontrol. Snapshot bukan sinkronisasi dua arah penuh.

## Instalasi baru (Ubuntu 24.04)

**Hanya VPS kosong. Jangan menjalankan installer ini pada instalasi TosBot lama.** Gunakan tag tetap agar memperoleh source yang telah diuji.

```bash
sudo apt-get update
sudo apt-get install -y git ca-certificates curl
git clone --branch v1.14.0-rc.3 https://github.com/multitek-indo/tosbot-agent.git
cd tosbot-agent
cat VERSION dashboard/VERSION
sudo bash scripts/install_production.sh --core-only
```

Untuk Full (OCR/WebDAV/semantic), **ganti** perintah instalasi Core dengan:

```bash
sudo bash scripts/install_production.sh /path/to/verified/multilingual-e5-small
```

Model harus cocok dengan [manifest checksum](semantic/model-manifest/SHA256SUMS); bobot model tidak dibundel dan tidak diunduh otomatis. Jangan menjalankan kedua mode berurutan. Baca Engineer Manual bab 5 untuk konfigurasi WebDAV dan aktivasi timer Full.

### Konfigurasi setelah instalasi

1. Buat bot lewat BotFather. Edit `/etc/tosbot-ai/tosbot.env` sesuai [contoh konfigurasi](.env.example); isi token, owner ID, Groq/Gemini dan identitas perusahaan secara privat. Gunakan token berbeda untuk VPS yang berjalan paralel.
2. Buat password administrator dashboard dan hubungkan bridge:

```bash
sudo -u tosbot-dashboard /opt/tosbot-dashboard/venv/bin/python \
  /opt/tosbot-dashboard/scripts/set_password.py
sudo bash /opt/tosbot-dashboard/scripts/connect_telegram.sh
sudo systemctl start tosbot-dashboard-sync.service
curl -fsS http://127.0.0.1:8765/healthz
```

3. Akses dashboard melalui SSH tunnel atau reverse proxy HTTPS milik Anda. Jangan mengekspos port lokal secara langsung. Uji Telegram, akun, PDF, bridge, sinkronisasi, dan fitur sebelum memakai data bisnis nyata.
4. Untuk Full: konfigurasi WebDAV privat dan jalankan `sudo bash scripts/enable_knowledge.sh` dari clone tag. Periksa `/kbstatus`. Model Full belum diuji di VPS kosong dalam CI.

## Contoh penggunaan Telegram

```text
Buat invoice untuk PT Demo, 2 unit servis @750 ribu, PO customer PO-DEMO-001.
Catat pengeluaran bensin 50 ribu hari ini.
Berapa sisa tagihan PT Demo?
Catat pembayaran invoice INV/DEMO/001 sebesar 500 ribu hari ini.
Ingatkan besok jam 9 untuk cek pekerjaan servis.
Agenda hari ini.
/ram
```

Gunakan contoh hanya sebagai ilustrasi. Cek rancangan sebelum menekan Simpan. Untuk pembayaran invoice, pilih apakah uang sudah dicatat agar tidak menggandakan pemasukan. Verifikasi saldo awal invoice historis di dashboard. Gunakan Hapus/Pulihkan untuk dokumen percobaan tanpa menghapus transaksi uang secara otomatis.

## Struktur repository

```text
src/tosbot_ai/       Agent Telegram, NLU, memori dan business bridge
dashboard/         FastAPI, UI web, database dan script sinkronisasi
deployment/        Konfigurasi contoh dan unit systemd
semantic/          Indeks semantik dan manifest model
scripts/           Installer, benchmark dan alat verifikasi
tests/             Regression tests
docs/manuals/      User Manual Book dan Engineer Manual Book R10
docs/              Catatan fitur, rilis dan histori teknis
```

## Pemeliharaan dan upgrade

- Jangan menjalankan installer fresh atau installer legacy untuk menimpa runtime produksi. Gunakan migrasi selektif yang ditinjau, backup, hash baseline, staging, regression dan rollback kompatibel schema.
- Konfigurasi dan data berada di `/etc/tosbot-ai`, `/etc/tosbot-dashboard`, `/var/lib/tosbot-ai`, `/var/lib/tosbot-dashboard`; runtime ada di `/opt`.
- Gunakan Engineer Manual untuk prosedur backup konsisten, restore, troubleshooting dan benchmark. Jangan commit kredensial, database, PDF pelanggan atau model privat.
- Script dalam [histori deployment](docs/DEPLOYMENT_HISTORY_R8_R92.md) ditujukan untuk baseline VPS tertentu. Bukan installer universal.
- [Panduan teknisi historis](docs/TECHNICIAN_GUIDE_ID.md) · [Production Master](docs/PRODUCTION_MASTER.md) · [Trusted group (opsional)](TRUSTED_GROUP_SETUP.md).

## Ringkasan bisnis R10.1

Lihat [definisi indikator dan prosedur upgrade](docs/BUSINESS_OVERVIEW_R101.md). Invoice dan penawaran aktif dihitung terpisah; tempat sampah dikecualikan. Piutang, pembayaran terlacak dan tunggakan dihitung oleh mesin piutang yang sama dengan menu dokumen. Pembayaran terlacak mencakup saldo awal, bukan jumlah pemasukan kas. Data belum terverifikasi, konflik dan snapshot lama diberi peringatan.

## Pengujian dan batasan

R10 lulus regresi Python 3.12/3.14 dan fresh Core CI pada Ubuntu 24.04. Deployment R1–R9.2 lulus staging VPS; targeted Gemini R9.2 lulus 5/5, bukan skor seluruh benchmark. Full ONNX/WebDAV, seluruh UI Telegram/browser, sinkronisasi WAL tertutup dan benchmark lengkap pada model terakhir belum tervalidasi. Dokumen arsip tidak menghapus histori asli Agent secara permanen. Pembayaran split dan jadwal pengingat arbitrer belum tersedia.

[GitHub Actions](https://github.com/multitek-indo/tosbot-agent/actions) · [Rilis dan tag](https://github.com/multitek-indo/tosbot-agent/releases) · [Issues](https://github.com/multitek-indo/tosbot-agent/issues)

## Nextcloud File Search (R11)

Pencarian metadata langsung melalui WebDAV SEARCH, terpisah dari Knowledge Base. Opsional, nonaktif tanpa konfigurasi, chat pribadi owner dan trusted group yang di-whitelist (mention/reply). [Panduan konfigurasi dan penggunaan](docs/NEXTCLOUD_FILE_SEARCH_R11.md).

## R12 — Dashboard Workspace

Pencarian, filter, pengurutan, pagination, tab dokumen, jadwal WIB, dan shortcut Ringkasan. [Panduan pengguna/engineer R12](docs/DASHBOARD_WORKSPACE_R12.md). Filter lokal untuk daftar lengkap servis/pelanggan/dokumen/pengingat; piutang dan keuangan memakai filter server. Tidak mengubah formula keuangan.

## R13 — Context routing and reminder precision

[Perbaikan konteks, pembatalan, Nextcloud dan pengingat](docs/CONVERSATION_ROUTING_R13.md). `/routecheck` memeriksa router aktual, bukan hasil tebakan AI. Pengingat dengan tanggal dan jam eksplisit memakai jadwal yang ditulis pengguna.
