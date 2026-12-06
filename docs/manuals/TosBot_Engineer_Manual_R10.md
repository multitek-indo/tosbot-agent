# TosBot — Engineer Manual Book

**Edisi 01 · 6 Desember 2026 · Bahasa Indonesia**

| Agent | Dashboard | Acuan |
| --- | --- | --- |
| v1.14.0-rc.1 | v0.4.0-rc.1 | [Release resmi (prerelease)](https://github.com/multitek-indo/tosbot-agent/releases/tag/v1.14.0-rc.1), commit `71ed78c` |

> Edisi web lengkap dari buku panduan R10. Penomoran halaman cetak diganti navigasi bab; identitas host produksi dianonimkan. [Kembali ke indeks manual](README.md).

## Cara membaca buku

Gunakan urutan bab sesuai kebutuhan. Contoh pelanggan, transaksi, token dan alamat bersifat ilustratif. Jalankan tindakan perubahan data hanya pada data yang memang hendak diubah. Nama tombol merujuk pada source R10; tampilan VPS yang dikustomisasi dapat berbeda.
Batas versi: R1–R9.2 sudah terpasang di VPS produksi lama berdasarkan log deployment; R10 adalah sumber instalasi baru. Tidak ada klaim bahwa UI Telegram, browser, dan Full Knowledge Base telah lulus semua pengujian aktual.

## Daftar isi


1. [Arsitektur, sumber data dan versi](#bab-01)
2. [Persiapan dan instalasi VPS baru](#bab-02)
3. [Konfigurasi Telegram, AI dan aset PDF](#bab-03)
4. [Dashboard, bridge dan akses HTTPS](#bab-04)
5. [Knowledge Base Full: model dan WebDAV](#bab-05)
6. [Akses owner, grup dan administrasi Linux](#bab-06)
7. [Operasi harian dan acceptance test](#bab-07)
8. [Backup konsisten dan verifikasi](#bab-08)
9. [Restore, migrasi dan cutover](#bab-09)
10. [Upgrade, rollback dan release GitHub](#bab-10)
11. [Troubleshooting service dan jaringan](#bab-11)
12. [Troubleshooting data, AI dan Knowledge Base](#bab-12)
13. [Benchmark R9 dan serah terima](#bab-13)


## Konvensi

Perintah dalam kotak kode dapat disalin. Nilai contoh yang perlu diganti dijelaskan di sekitarnya. Teks “Simpan” dan “Batal” merujuk pada tombol antarmuka. Untuk panduan teknis, blok perintah diasumsikan dijalankan via SSH, bukan melalui bot.
Rilis: https://github.com/multitek-indo/tosbot-agent/releases/tag/v1.14.0-rc.1

## Bab 01

### Arsitektur, sumber data dan versi

Arsitektur terdiri dari Agent Telegram yang melakukan polling keluar dan Dashboard FastAPI pada localhost. Keduanya menggunakan SQLite terpisah. Source Git bukan direktori runtime.

| Komponen | Path / unit |
| --- | --- |
| Agent runtime | /opt/tosbot-ai/src/tosbot_ai/<br>/opt/tosbot-ai/venv/bin/python |
| Agent config & DB | /etc/tosbot-ai/tosbot.env<br>/var/lib/tosbot-ai/tosbot.sqlite3 |
| Agent PDF/checkpoint | /var/lib/tosbot-ai/documents/<br>/var/lib/tosbot-ai/tosbot-conversation.sqlite3 |
| Dashboard | /opt/tosbot-dashboard/app/<br>/etc/tosbot-dashboard/dashboard.env<br>/var/lib/tosbot-dashboard/dashboard.sqlite3 |
| Snapshot | /var/lib/tosbot-dashboard/import/tosbot_snapshot.sqlite3 |
| Unit inti | tosbot-ai.service; tosbot-dashboard.service; tosbot-dashboard-sync.service/.timer |
| Knowledge (Full) | /opt/tosbot-semantic/; /etc/tosbot-ai/intelligence.json; data di /var/lib/tosbot-ai/ |
| Unit Full | tosbot-knowledge-sync.service/.timer; tosbot-semantic-index.service/.timer |
| Akses admin | /etc/tosbot-ai/admin-auth.json; trusted-groups.json; allowed-services.txt; /var/lib/tosbot-ai-admin/ |

**Alur data**

Telegram → Brain/AI → validasi intent → Agent SQLite atau API bridge Dashboard. Snapshot Agent → Dashboard (satu arah sekitar 2 menit). R8 menulis pembayaran melalui API Dashboard yang sama dengan web; cash/payment/draft commit bersama. Dashboard menyimpan arsip, piutang dan pengaitan pembayaran; snapshot bukan database utama Agent.
Agent v1.14.0-rc.1 / Dashboard v0.4.0-rc.1 adalah versi kanonis. VPS VPS produksi lama menjalankan hotfix selektif R1–R9.2 sehingga label versi dan beberapa source dapat berbeda. Jangan menganggap keduanya byte-identik.

> Rujukan source: docs/PRODUCTION_MASTER.md; docs/R10_RELEASE_CANDIDATE.md; docs/TELEGRAM_BUSINESS_R8.md. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 02

### Persiapan dan instalasi VPS baru

Gunakan Ubuntu 24.04 dengan systemd, SSH/sudo, Internet keluar, ruang disk untuk data dan backup. Rekomendasi awal 2 vCPU/4 GB RAM untuk core; kapasitas Full harus disesuaikan beban OCR/indexing (kode semantik memerlukan 10 GiB disk bebas saat indexing). Ini rekomendasi, bukan minimum yang dibenchmark.

**Preflight**


```bash
hostnamectl
cat /etc/os-release
free -h
df -h /
df -i /
timedatectl
sudo apt-get update
sudo apt-get install -y git ca-certificates curl
```


**Checkout tag terverifikasi (VPS kosong)**


```bash
git clone --branch v1.14.0-rc.1 \
  https://github.com/multitek-indo/tosbot-agent.git
cd tosbot-agent
git rev-parse HEAD
cat VERSION dashboard/VERSION
```

Expected: 71ed78caafebdc2c5bf85628a05d328b4bcfcb98; versi 1.14.0-rc.1 dan 0.4.0-rc.1. Detached HEAD normal. Jika tidak cocok, hentikan dan cek tag.

**Pilih satu mode**


```bash
# Core: tanpa OCR dan semantic service
sudo bash scripts/install_production.sh --core-only
# ATAU Full (lihat Bab 5 sebelum menjalankan)
sudo bash scripts/install_production.sh /path/to/multilingual-e5-small
```

Installer membuat user, venv, direktori, unit dan database dashboard. Agent tidak langsung polling sebelum konfigurasi. Full memeriksa checksum model sebelum memasang. Tidak perlu menjalankan install.sh atau dashboard/install.sh lagi setelah unified installer.
Jangan jalankan pada VPS produksi lama atau instalasi lain yang sudah ada. Jika muncul Existing installation, berhenti; jangan hapus /opt atau /var/lib untuk melewati guard. Bila gagal sebagian, simpan log dan pulihkan secara terencana; gunakan VM baru untuk mengulang uji.

> Rujukan source: scripts/install_production.sh; docs/R10_RELEASE_CANDIDATE.md. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 03

### Konfigurasi Telegram, AI dan aset PDF

Buat bot lewat BotFather. Gunakan token berbeda untuk VPS independen; satu token tidak boleh dipoll oleh dua instance. Edit env secara privat, jangan menyalin nilai nyata ke Git atau chat.

```bash
sudoedit /etc/tosbot-ai/tosbot.env
TELEGRAM_BOT_TOKEN=ISI_TOKEN_BOTFATHER
TELEGRAM_OWNER_ID=0
GROQ_API_KEY=ISI_KEY_GROQ
GROQ_MODEL=openai/gpt-oss-120b
GROQ_BASE_URL=https://api.groq.com/openai/v1
GEMINI_API_KEY=ISI_KEY_GEMINI
GEMINI_MODEL=gemini-3.1-flash-lite
GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
AI_PRIMARY=groq
AI_TIMEOUT=40
TZ=Asia/Jakarta
TELEGRAM_GROUPS_ENABLED=false
TELEGRAM_GROUP_OPERATIONS_ENABLED=false
TELEGRAM_TRUSTED_GROUP_ADMIN=false
```

Contoh placeholder, jangan mengganti seluruh env dengan blok ini. Kosongkan key Gemini bila tidak dipakai. Nama model adalah default tag, bukan jaminan provider saat pemasangan. Owner 0 untuk onboarding: start Agent dengan token valid, kirim /myid di chat pribadi, isi ID numerik yang benar, restart.

```bash
sudo systemctl start tosbot-ai
sudo systemctl status tosbot-ai --no-pager
# Setelah TELEGRAM_OWNER_ID diset:
sudo systemctl restart tosbot-ai
```


**Identitas perusahaan dan PDF**

Isi COMPANY_NAME, COMPANY_ADDRESS, COMPANY_PHONE, COMPANY_EMAIL, COMPANY_BANK, COMPANY_ACCOUNT, COMPANY_ACCOUNT_NAME, COMPANY_SIGNER dan COMPANY_CITY sesuai kebutuhan. Aset PDF privat di /opt/tosbot-ai/assets/; TOSBOT_OFFER_SIGNATURE_PATH default /opt/tosbot-ai/assets/offer-signature.png. Gunakan aset resmi sendiri sesuai assets/README.md. Penawaran dapat gagal jika tanda tangan belum tersedia. Jangan commit aset privat.

```bash
sudo /opt/tosbot-ai/venv/bin/python \
  /opt/tosbot-ai/scripts/doctor.py --test-api
```

Cek izin env root:tosbot-ai 0640. Doctor dengan --test-api menggunakan API nyata/kuota. Jangan membagikan output sensitif. Setelah bot hidup uji /help dan satu pertanyaan natural.

> Rujukan source: .env.example; docs/TECHNICIAN_GUIDE_ID.md; assets/README.md. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 04

### Dashboard, bridge dan akses HTTPS

Dashboard berjalan di 127.0.0.1:8765. Buat akun dan konfigurasi bridge setelah installer selesai. Jangan membuka port aplikasi ke Internet tanpa kontrol akses dan HTTPS.

**Akun dan integrasi**


```bash
sudo -u tosbot-dashboard \
  /opt/tosbot-dashboard/venv/bin/python \
  /opt/tosbot-dashboard/scripts/set_password.py
sudo bash /opt/tosbot-dashboard/scripts/connect_telegram.sh
sudo systemctl start tosbot-dashboard-sync.service
curl -fsS http://127.0.0.1:8765/healthz
```

Expected: status ok, version 0.4.0-rc.1 pada fresh install. Password minimal 10 karakter. Script connect menyamakan token internal dashboard dan Agent; --configure-only hanya restart dashboard, tidak reload Agent aktif. Gunakan opsi tersebut hanya saat mengatur bridge sebelum polling.

| Konfigurasi | Keterangan |
| --- | --- |
| DASHBOARD_BRIDGE_TOKEN | Dashboard env; jangan cetak nilainya. |
| TOSBOT_DASHBOARD_BRIDGE_TOKEN | Agent env; harus sesuai token Dashboard. |
| TOSBOT_DASHBOARD_URL | URL loopback lokal sesuai konfigurasi. |
| DASHBOARD_COOKIE_SECURE | true untuk HTTPS; false hanya selama uji HTTP lokal/tunnel terkontrol. |

**Akses dari workstation**


```bash
# Jalankan di workstation, ganti user dan host VPS
ssh -N -L 8765:127.0.0.1:8765 USER@HOST_VPS
```

Buka http://127.0.0.1:8765 untuk uji melalui SSH tunnel. Jika cookie secure menolak login HTTP, pakai HTTPS atau sementara set false untuk uji terbatas lalu kembalikan true. Untuk produksi, konfigurasi reverse proxy/Cloudflare Tunnel menuju http://127.0.0.1:8765 dan domain HTTPS milik Anda. DNS, sertifikat, tunnel credentials tidak disediakan installer.

```bash
sudo systemctl status tosbot-dashboard --no-pager
sudo systemctl list-timers --all | grep tosbot
sudo ss -lntp | grep 8765
```

Cek login, menu, data bridge dari Telegram dan sinkronisasi aktual. Status active saja belum membuktikan API atau UI berhasil.

> Rujukan source: dashboard/scripts/connect_telegram.sh; dashboard/install.sh; docs/R10_RELEASE_CANDIDATE.md. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 05

### Knowledge Base Full: model dan WebDAV

Full mode menambahkan OCR, venv ONNX, model multilingual-e5-small dan timer knowledge. File model tidak ada di Git; provenance model asli belum tercatat. Ambil salinan terpercaya secara privat dan verifikasi checksum, jangan mengunduh model acak.

```bash
# Dari clone tag, ganti path model dengan direktori asli
MANIFEST="$PWD/semantic/model-manifest/SHA256SUMS"
(cd /path/to/multilingual-e5-small && sha256sum --strict -c "$MANIFEST")
# Hanya pada VPS kosong:
sudo bash scripts/install_production.sh /path/to/multilingual-e5-small
```

Model wajib berisi onnx/model.onnx, onnx/tokenizer.json dan onnx/config.json sesuai manifest. Jika salah satu FAIL, hentikan. Jangan mengedit manifest hanya agar lolos. Core yang sudah terpasang tidak boleh ditimpa dengan Full installer; perlu migrasi terpisah.

**Konfigurasi WebDAV lokal**


```bash
sudoedit /etc/tosbot-ai/intelligence.json
```


```json
{
  "enabled": true, "ai_enabled": false, "source": "webdav",
  "dav_url": "https://HOST/remote.php/dav/files/USER/FOLDER/",
  "dav_user": "USER",
  "dav_password_file": "/etc/tosbot-ai/knowledge-password",
  "max_age_hours": 26
}
```


```bash
sudo install -o root -g tosbot-ai -m 0640 /dev/null \
  /etc/tosbot-ai/knowledge-password
sudoedit /etc/tosbot-ai/knowledge-password
sudo bash scripts/enable_knowledge.sh
```

Perintah install /dev/null di atas hanya untuk membuat file BARU; jangan jalankan jika sudah berisi password. Isi password/app password melalui editor. DAV URL wajib HTTPS tanpa user/password/query/fragment pada URL; path /remote.php/dav/files/.

```bash
sudo systemctl status tosbot-knowledge-sync.timer \
  tosbot-semantic-index.timer --no-pager
sudo journalctl -u tosbot-knowledge-sync.service -n 60 --no-pager
sudo journalctl -u tosbot-semantic-index.service -n 60 --no-pager
```

Periksa /kbstatus dan kueri /kb dengan merek/model mesin. Indeks semantik dibangun dari knowledge index yang siap. Retrieval lokal memakai bukti, bukan mengirim isi manual ke AI eksternal pada mode intelligence lokal. Full mode belum lulus fresh VM acceptance; catat hasil nyata.

> Rujukan source: scripts/enable_knowledge.sh; deployment/intelligence.example.json; semantic/model-manifest/SHA256SUMS. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 06

### Akses owner, grup dan administrasi Linux

Kebijakan akses produksi VPS produksi lama tidak diubah oleh release. Instalasi baru dimulai dengan izin grup dan root nonaktif. Administrator dashboard mempunyai izin aplikasi, bukan akses root Linux.

**Owner dan grup**

1. Validasi owner ID lewat /myid di chat pribadi. Jangan menebak ID atau memasukkan ID orang lain.
2. Untuk grup, aktifkan group joining via BotFather, gunakan ID negatif grup yang disetujui pada TELEGRAM_ALLOWED_GROUP_IDS dan TELEGRAM_GROUPS_ENABLED=true. Gunakan /groupid sesuai panduan lama untuk onboarding terkontrol.
3. Aktifkan TELEGRAM_GROUP_OPERATIONS_ENABLED hanya bila read-only diagnostics diperlukan dan allowlist sudah terisi. Restart Agent setelah perubahan. Uji mention/reply dan pesan tidak teralamatkan.
4. Trusted group merupakan pilihan eksplisit: seluruh anggota grup yang diizinkan dapat menggunakan fungsi bisnis dan root tanpa autentikasi individual. Jangan aktifkan untuk grup umum; ikuti TRUSTED_GROUP_SETUP.md dengan file root-only terpisah dan satu ID yang diverifikasi.

**Administrasi privat (opsional)**


```bash
sudo /usr/local/sbin/tosbot-ai-admin-ctl setup
# Nonaktifkan root pribadi jika tidak diperlukan:
sudo /usr/local/sbin/tosbot-ai-admin-ctl disable
sudo visudo -cf /etc/sudoers.d/tosbot-ai
```

Setup TOTP hanya melalui SSH. /rootlogin, /auth KODE, /sudo PERINTAH, /approve TOKEN dan /exit adalah alur admin yang berwenang. Sesi root pribadi sekitar 5 menit; konfirmasi perintah tertentu 90 detik. /sh berjalan sebagai shell terbatas sesuai izin. Utamakan SSH untuk perubahan OS dan recovery.

| File | Izin yang diharapkan |
| --- | --- |
| tosbot.env / dashboard.env | root:grup service; 0640 |
| admin-auth.json / trusted-groups.json | root-only 0600 |
| /etc/sudoers.d/tosbot-ai | 0440, validasi visudo |
| allowed-services.txt | Root-managed, batasi unit yang boleh dikelola |

Jangan menyalin rahasia TOTP, deploy key, token lama atau izin trusted group ke VPS baru tanpa peninjauan. Untuk menonaktifkan trusted group, ubah flag env dan enabled=false pada file grup lalu restart; disable root pribadi tidak menonaktifkan trusted group.

> Rujukan source: TRUSTED_GROUP_SETUP.md; docs/TECHNICIAN_GUIDE_ID.md; .env.example. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 07

### Operasi harian dan acceptance test

Lakukan pemeriksaan berurutan: status service → health → data → interaksi aktual. Simpan hasil yang disamarkan dan waktu uji. Unit knowledge hanya ada pada Full.

```bash
sudo systemctl is-active tosbot-ai tosbot-dashboard \
  tosbot-dashboard-sync.timer
sudo systemctl list-timers --all | grep tosbot
curl -fsS http://127.0.0.1:8765/healthz
sudo journalctl -u tosbot-ai --since "30 min ago" --no-pager
sudo systemctl show tosbot-ai -p MainPID -p MemoryCurrent -p NRestarts
free -h; df -h /; df -i /
/opt/tosbot-ai/venv/bin/python -m pip check
/opt/tosbot-dashboard/venv/bin/python -m pip check
```


**Pemeriksaan data read-only**


```bash
# Dari clone R10, dengan service aktif dan snapshot tersedia
sudo python3 scripts/verify_production.py
```

Script rekonsiliasi memeriksa kedua sumber kas, dokumen, pekerjaan, briefing, PDF dan service. Pada core-only, pemeriksaan timer Full dapat gagal karena memang tidak dipasang; jangan menandai core rusak hanya karena timer opsional tidak ada. Periksa kode dan opsi --help sebelum menggunakan pada deployment berbeda. Cek snapshot terlambat, invoice belum diverifikasi dan review secara terpisah.

**Acceptance manual pada lingkungan uji**


| Pemeriksaan | Kriteria |
| --- | --- |
| Telegram owner dan grup | Owner benar, grup hanya sesuai izin, reply/mention sesuai. |
| Invoice/finance | Draft, konfirmasi, pembatalan, total dan laporan cocok. |
| R8 pembayaran | Tidak ada kas sebelum save; retry tidak ganda; link kas lama tidak menambah kas. |
| Dokumen dan pengingat | Archive/restore, sync, snooze dan pengulangan benar. |
| Full knowledge | Indeks siap; hasil manual sesuai model. |
| Dashboard | Login, foto, ekspor, modal, tombol, refresh. |

Jadwal rekomendasi: cek service/log/disk setiap hari; backup mingguan atau sesuai RPO; uji restore bulanan; backup & acceptance sebelum/sesudah upgrade. Jangan menguji perubahan finansial fiktif di produksi.

> Rujukan source: scripts/verify_production.py; docs/RELIABILITY_R5.md; docs/R10_RELEASE_CANDIDATE.md. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 08

### Backup konsisten dan verifikasi

Backup mencakup data, konfigurasi dan aset privat. Contoh downtime terencana berikut mencakup unit yang ada pada Core maupun Full. Hentikan pekerjaan eksternal, terminal dan perubahan dari teknisi lain terlebih dahulu. Pastikan ruang disk cukup.

```bash
sudo bash <<'BACKUP'
set -Eeuo pipefail
umask 077
install -d -m 700 /root/tosbot-backups
B="/root/tosbot-backups/full-$(date -u +%Y%m%dT%H%M%SZ).tar.gz"
units=(tosbot-dashboard-sync.timer tosbot-knowledge-sync.timer
       tosbot-semantic-index.timer tosbot-dashboard-sync.service
       tosbot-knowledge-sync.service tosbot-semantic-index.service
       tosbot-dashboard.service tosbot-ai.service)
active=()
resume(){
  for ((i=${#active[@]}-1;i>=0;i--)); do
    systemctl start "${active[i]}" || echo "CHECK ${active[i]}" >&2
  done
}
trap resume EXIT
for unit in "${units[@]}"; do
  if systemctl is-active --quiet "$unit"; then
    active+=("$unit"); systemctl stop "$unit"
  fi
done
paths=()
for p in etc/tosbot-ai etc/tosbot-dashboard var/lib/tosbot-ai \
  var/lib/tosbot-dashboard var/lib/tosbot-ai-admin var/lib/tosbot-terminal \
  opt/tosbot-ai/assets opt/tosbot-ai/src opt/tosbot-dashboard/app \
  opt/tosbot-dashboard/vendor; do
  [[ ! -e /$p ]] || paths+=("$p")
done
tar -C / -czf "$B" "${paths[@]}"
tar -tzf "$B" >/dev/null
sha256sum "$B" > "$B.sha256"
echo "$B"
BACKUP
```

Contoh ini menyimpan source aktif dan data standar, tetapi tidak mencakup semua path kustom, model, venv, systemd drop-in, sudoers, tunnel/SSH dan OS. Inventarisasi konfigurasi tambahan secara terpisah, termasuk versi paket, commit dan checksum. Periksa kembali service/timer yang sebelumnya aktif.
Arsip berisi token, password hash, data pelanggan dan dokumen. Simpan root-only, enkripsi saat off-host. Checksum dan tar list bukan bukti restore berhasil. Uji restore di lingkungan terisolasi.

> Rujukan source: docs/TECHNICIAN_GUIDE_ID.md; docs/RELIABILITY_R5.md. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 09

### Restore, migrasi dan cutover

Restore dapat mengganti data setelah titik backup. Tetapkan recovery point, lakukan backup kondisi terkini dan dapatkan persetujuan pemilik data. Jangan menimpa DB produksi secara langsung dari arsip.

**Staging restore (contoh arsip terpercaya)**


```bash
sudo -i
cd /root/tosbot-backups
# Sesuaikan nama file backup asli
B=full-YYYYMMDDTHHMMSSZ.tar.gz
sha256sum -c "$B.sha256"
tar -tzf "$B"
STAGE=$(mktemp -d /root/tosbot-restore-XXXXXX)
tar -xzf "$B" -C "$STAGE" --no-same-owner
printf "%s\n" "$STAGE"
```

1. Pastikan arsip berasal dari sumber tepercaya dan staging memiliki database serta direktori data yang dibutuhkan. Uji PRAGMA quick_check pada salinan; cocokkan versi source dan tabel archive, invoice_payments, finance_voids, reminder_rules serta draft pembayaran jika ada.
2. Hentikan semua writer, timer dan service terkait; jangan gabungkan file SQLite/WAL/SHM dari waktu yang berbeda. Simpan direktori produksi dengan nama cadangan unik.
3. Pulihkan set direktori data Agent dan Dashboard yang konsisten (termasuk PDF/foto/snapshot). Gunakan ownership dan permission sesuai service; tinjau env, unit dan aset secara selektif. Jangan menimpa auth, trusted group atau konfigurasi host baru tanpa pemeriksaan.
4. Mulai service kembali, cek health, sinkronisasi, log dan rekonsiliasi. Lakukan uji user; simpan staging/cadangan hingga disetujui. Bila copy gagal, jangan start sebelum direktori lama dipulihkan.

**Migrasi VPS**

Install tujuan pada versi kompatibel tanpa memulai polling. Stop sumber, ambil backup final, transfer terenkripsi, restore dan cek owner/group scope, path PDF, identitas serta bridge. Aktifkan tujuan hanya setelah sumber tidak polling. Jika cutover gagal, stop tujuan sebelum sumber dihidupkan; rekonsiliasi data baru terlebih dahulu.
Jangan downgrade database begitu saja. Code lama dapat menampilkan kembali dokumen arsip atau transaksi voided; rollback harus kompatibel atau diperbaiki maju. Jangan menyalin token polling yang sama ke dua mesin aktif.

> Rujukan source: docs/TECHNICIAN_GUIDE_ID.md; docs/DOCUMENT_ARCHIVE.md; docs/BUSINESS_WORKFLOW_R3.md. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 10

### Upgrade, rollback dan release GitHub

Upgrade runtime kustom menggunakan patch selektif, bukan unified installer. R10 telah dipublikasikan sebagai prerelease resmi; main dan tag adalah source kanonis, bukan salinan seluruh konfigurasi VPS.

**Alur perubahan yang dapat diaudit**

1. Identifikasi versi, source hash dan backup manifest terakhir. Cek perubahan lokal tanpa menimpa. Ambil backup konsisten dan tentukan kompatibilitas schema.
2. Di clone terpisah, checkout tag/commit target. Review diff dan pengujian. Siapkan staging salinan runtime aktual; validasi AST/syntax, dependency dan regression.
3. Hanya instal file yang sesuai baseline hash; restart unit terdampak. Jalankan health, rekonsiliasi dan uji fungsi yang berubah.
4. Jika startup gagal, rollback source dari backup yang cocok. Jika data/schema baru sudah digunakan, jangan downgrade membabi buta; gunakan forward fix atau restore yang telah disetujui.

```bash
git status --short
git fetch origin --tags
git show v1.14.0-rc.1:VERSION
git log -1 --oneline origin/main
# Dari clone R10, cek heuristic public release
python3 scripts/check_public_release.py
```


**GitHub dan histori ops**

PR #16 merged, commit 71ed78caafebdc2c5bf85628a05d328b4bcfcb98. Release v1.14.0-rc.1 bukan stable/latest; publikasi CI 47590263639 lulus. Branch ops lama adalah histori deployment yang dipin commit; pertahankan bila diperlukan untuk rollback/audit. Jangan merge seluruh branch ops hanya untuk membersihkan banner Compare & pull request.
Rilis berikutnya: feature branch, PR, CI regression + fresh-core, review data privat, tag baru pada commit teruji, release notes dan publikasi. Workflow publish-r10-rc1 khusus merge R10; jangan menganggap rilis berikutnya otomatis dibuat. Jangan force-push atau memindahkan tag publik.
Tag lama tetap tersedia. Jangan menjalankan git reset --hard atau installer fresh pada runtime. Source backup hotfix tidak menggantikan backup database.

> Rujukan source: .github/workflows/ci.yml; docs/R10_RELEASE_CANDIDATE.md; docs/RELEASE_NOTES_V1_14_RC1.md. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 11

### Troubleshooting service dan jaringan

Tentukan dulu lapisan yang gagal. Periksa log sejak kejadian, bukan sekadar warning lama. Hindari restart berulang dan jangan menghapus database untuk menghilangkan pesan error.

```bash
sudo systemctl status tosbot-ai tosbot-dashboard -l --no-pager
sudo journalctl -u tosbot-ai -b -n 100 --no-pager
sudo journalctl -u tosbot-dashboard -b -n 100 --no-pager
curl -fsS http://127.0.0.1:8765/healthz
sudo systemctl show tosbot-ai -p MainPID -p NRestarts
getent ahosts api.telegram.org
getent ahosts api.groq.com
getent ahosts generativelanguage.googleapis.com
timedatectl
```


| Gejala | Diagnosis dan tindakan |
| --- | --- |
| Service gagal start | Cek env, path /home/tosbot, Python, permission, disk, systemd. Jika Pillow Permission denied pada fresh installer, pastikan tag R10; cek import sebagai user service. Jangan chmod 777. |
| Bot diam | Cek token, owner, /myid, konektivitas keluar, log polling. |
| Bot diam di grup | Allowlist, mention, reply bot asli, group joining, privacy mode, trusted flag; jangan memperluas akses sembarang. |
| Telegram 409 | Cari instance polling/webhook lain. Hentikan duplikasi sebelum start. |
| Telegram 429 / 502 / timeout | Kurangi request, cek DNS/TLS dan upstream; jangan rotate token sembarang. |
| Dashboard 502 | Health localhost, service, tunnel/HTTPS. Jika localhost ok, fokus reverse proxy. |
| Login berulang | HTTPS, cookie secure dan sesi. Reset password via set_password.py jika diperlukan. |
| Permission / root ditolak | Cek user, path, allowlist dan sesi TOTP. Gunakan SSH untuk perbaikan. |
| Git SSH gagal | Cek key yang benar, permission dan akses. Clone public bisa via HTTPS tanpa key tulis. |

HTTP root API yang bukan 200 tidak selalu menunjukkan koneksi gagal. Log mungkin mengandung data sensitif; redaksi sebelum mengirim laporan. Warning LangSmith asyncio.iscoroutinefunction pada Python 3.14 tidak memblokir tes yang telah lulus.

> Rujukan source: docs/TECHNICIAN_GUIDE_ID.md; scripts/install_production.sh. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 12

### Troubleshooting data, AI dan Knowledge Base

Jika status service baik tetapi data salah, telusuri sumber dan filter. Jangan menganggap semua masalah sebagai AI. Backend dan sinkronisasi memiliki aturan tersendiri.

```bash
sudo journalctl -u tosbot-dashboard-sync.service -n 80 --no-pager
sudo systemctl status tosbot-dashboard-sync.timer --no-pager
# Saat Agent aktif:
sudo systemctl start tosbot-dashboard-sync.service
```


| Gejala | Pemeriksaan dan perbaikan |
| --- | --- |
| Snapshot gagal/stale | Cek Agent aktif, DB path, disk, timer, log sync dan WAL/SHM. Read-only sandbox belum tervalidasi saat koneksi WAL terakhir ditutup. Jangan hapus WAL/SHM atau longgarkan sandbox; cek saat Agent aktif. |
| Bridge 401 / bot tidak lihat data | Cek service dan kesesuaian token secara privat; connect_telegram.sh bila perlu, lalu cek restart dan health. |
| Piutang Rp0 / review | Cek filter, invoice belum diverifikasi, duplicate identity, receipt berubah/voided. Verifikasi saldo hanya dengan bukti. Jangan repair DB manual. |
| Pembayaran tak tersimpan | Cek rancangan 15 menit, source snapshot, saldo berubah, receipt telah terkait. Retry tombol lama atau periksa Histori; jangan membuat pemasukan ganda. |
| PDF gagal / PO salah | Cek company profile, aset tanda tangan, izin output, disk, draft dan versi. PO dan nomor internal berbeda. |
| AI 401/403/404 | Doctor --test-api; cek model, endpoint, key/izin. Nama model yang tersedia belum tentu mendukung endpoint bot. |
| AI 429 | Cooldown mengikuti Retry-After atau default 60 detik. Groq-first fallback ke Gemini; reset saat restart. Tidak menambah kuota. |
| KB kosong | /kbstatus, konfigurasi WebDAV, checksum, password file, OCR dan timer semantic; cek ruang disk. Model/merek harus tepat. |
| SQLite locked/corrupt | Backup konsisten, koordinasikan penghentian writer, quick_check salinan, restore teruji. Jangan hapus DB/WAL. |

R9.2 hanya memvalidasi bukti permintaan/jam dan sejumlah pola semantik, bukan konversi semua tanggal/jam. Jangan memaksa model membuat aksi yang belum jelas. Pengiriman pengingat ambigu sengaja tidak diulang otomatis untuk menghindari ganda.

> Rujukan source: docs/RELIABILITY_R5.md; docs/R9_PROVIDER_RELIABILITY.md; docs/R9_ACTION_EVIDENCE.md; docs/PRODUCTION_MASTER.md. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 13

### Benchmark R9 dan serah terima

Benchmark R9 memakai kalimat sintetis dan AI.understand, bukan database produksi atau eksekusi Engine. Jalankan di waktu rendah beban dan perhatikan biaya/kuota provider.

```bash
# Dari clone tag R10; gunakan output baru setiap run
sudo mkdir -p -m 700 /root/tosbot-benchmark-r9
sudo env PYTHONPATH=/opt/tosbot-ai/src \
  /opt/tosbot-ai/venv/bin/python scripts/benchmark_nlu.py \
  --fixtures scripts/benchmark_nlu_cases.json \
  --provider gemini --ids N05,R04,R01,R02,R03 \
  --delay 30 --stop-after-errors 2 \
  --output /root/tosbot-benchmark-r9/retest-$(date +%s).json
```

Full: ganti --ids ... dengan --suite full; --provider both menguji masing-masing provider. Quick: --suite quick. Bedakan mismatch, error API dan not_attempted. Jangan menyatakan targeted 5/5 sebagai 100% seluruh 38 kasus. Benchmark menggunakan kredensial dari service aktif tanpa mencetak key.

**Bukti penerimaan dan batasnya**


| Bukti | Hasil |
| --- | --- |
| VPS R9.2 | 33 regression lulus, 5/5 service/timer aktif. Gemini targeted retest 5/5, median 1.203 ms (1,203 detik). |
| R10 PR dan main CI | Python 3.12/3.14 + fresh Ubuntu core lulus. Fresh source, import, sync fixture WAL aktif, bridge, PDF, schema dan guard instalasi lama. |
| Release | v1.14.0-rc.1 · commit 71ed78c, prerelease resmi. |
| Masih perlu uji | Full ONNX/WebDAV, Telegram polling, UI browser, keseluruhan Groq/Gemini versi terbaru, retrieval dan sync WAL tertutup. |

**Serah terima**

Catat host, tag/commit, versi runtime, mode Core/Full, daftar unit, lokasi backup, tanggal uji restore, status bridge/knowledge, domain, pemilik akses dan residual issue. Jangan mencatat kredensial dalam dokumen serah terima biasa.
https://github.com/multitek-indo/tosbot-agent/actions/runs/47590263639
https://github.com/multitek-indo/tosbot-agent/blob/v1.14.0-rc.1/docs/R10_RELEASE_CANDIDATE.md
https://github.com/multitek-indo/tosbot-agent/blob/v1.14.0-rc.1/docs/TECHNICIAN_GUIDE_ID.md
https://github.com/multitek-indo/tosbot-agent/blob/v1.14.0-rc.1/docs/R9_ACTION_EVIDENCE.md
Panduan ini mengutamakan R10; README/panduan historis versi 1.13.1 dapat berisi instruksi legacy. Gunakan hanya bagian yang kompatibel dan jangan menjalankan installer lama sebagai prosedur upgrade.
