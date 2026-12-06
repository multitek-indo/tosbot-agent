# TosBot — User Manual Book

**Edisi 01 · 6 Desember 2026 · Bahasa Indonesia**

| Agent | Dashboard | Acuan |
| --- | --- | --- |
| v1.14.0-rc.1 | v0.4.0-rc.1 | [Release resmi (prerelease)](https://github.com/multitek-indo/tosbot-agent/releases/tag/v1.14.0-rc.1), commit `71ed78c` |

> Edisi web lengkap dari buku panduan R10. Penomoran halaman cetak diganti navigasi bab; identitas host produksi dianonimkan. [Kembali ke indeks manual](README.md).

## Cara membaca buku

Gunakan urutan bab sesuai kebutuhan. Contoh pelanggan, transaksi, token dan alamat bersifat ilustratif. Jalankan tindakan perubahan data hanya pada data yang memang hendak diubah. Nama tombol merujuk pada source R10; tampilan VPS yang dikustomisasi dapat berbeda.
Batas versi: R1–R9.2 sudah terpasang di VPS produksi lama berdasarkan log deployment; R10 adalah sumber instalasi baru. Tidak ada klaim bahwa UI Telegram, browser, dan Full Knowledge Base telah lulus semua pengujian aktual.

## Daftar isi


1. [Orientasi dan akses aplikasi](#bab-01)
2. [Telegram: pelanggan, servis dan sistem](#bab-02)
3. [Telegram: membuat dokumen PDF](#bab-03)
4. [Keuangan: pencatatan dan laporan](#bab-04)
5. [Dashboard: pelanggan dan pekerjaan servis](#bab-05)
6. [Invoice: status, saldo awal dan konversi](#bab-06)
7. [Pembayaran invoice di Dashboard](#bab-07)
8. [Pembayaran invoice di Telegram](#bab-08)
9. [Arsip dokumen dan penghapusan](#bab-09)
10. [Pengingat, briefing dan Knowledge Base](#bab-10)
11. [Pengaturan dan penanganan kendala](#bab-11)
12. [Skenario latihan dan referensi](#bab-12)


## Konvensi

Perintah dalam kotak kode dapat disalin. Nilai contoh yang perlu diganti dijelaskan di sekitarnya. Teks “Simpan” dan “Batal” merujuk pada tombol antarmuka. Untuk panduan teknis, blok perintah diasumsikan dijalankan via SSH, bukan melalui bot.
Rilis: https://github.com/multitek-indo/tosbot-agent/releases/tag/v1.14.0-rc.1

## Bab 01

### Orientasi dan akses aplikasi

TosBot menghubungkan percakapan Telegram dengan data bisnis dan administrasi VPS. Dashboard adalah tempat pengelolaan data terstruktur; Telegram adalah kanal percakapan dan tindakan yang diizinkan.

**Memulai di Telegram**

1. Buka bot yang telah dibuat engineer melalui BotFather. Jangan memasukkan token bot ke percakapan.
2. Kirim /help atau /start. Untuk onboarding, /myid menunjukkan ID yang diserahkan kepada engineer. Akses penuh diberikan pada ID owner yang dikonfigurasi.
3. Untuk grup yang diizinkan, mention @username_bot atau reply ke pesan asli bot. Grup biasa tidak sama dengan trusted group.
4. Ketik kebutuhan dalam bahasa natural. Bila bot meminta detail, lengkapi data dan periksa rancangan sebelum konfirmasi.

**Memulai di Dashboard**

1. Buka alamat HTTPS dashboard yang diberikan administrator. Untuk instalasi VPS produksi lama, alamat yang digunakan adalah https://dashboard.example.com.
2. Login dengan akun dashboard. Arahkan kursor ke sidebar atau klik tombol menu untuk menyematkan/membuka navigasi.
3. Pilih Ringkasan untuk melihat indikator dan arus kas, atau menu yang sesuai dengan pekerjaan. Klik Keluar setelah selesai.

| Kanal | Data utama dan peran |
| --- | --- |
| Telegram | Owner/trusted group: membuat dokumen, mengajukan transaksi, pengingat, baca data servis, pembayaran invoice terverifikasi. |
| Dashboard | Pelanggan, tiket, foto, dokumen, piutang, pembayaran, koreksi, pengaturan akun. |
| Sinkronisasi | Dokumen, kas dan pengingat Agent disalin berkala ke Dashboard (sekitar 2 menit). Pembayaran R8 tersimpan langsung di backend Dashboard. |

Perbedaan data sesaat bukan selalu bug. Snapshot berumur lebih dari 5 menit perlu diperiksa. Dashboard bukan terminal root dan bukan saldo rekening bank.

> Rujukan source: dashboard/app/static/index.html; README.md; docs/TELEGRAM_BUSINESS_R8.md. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 02

### Telegram: pelanggan, servis dan sistem

Gunakan chat pribadi owner untuk pekerjaan bisnis dan pemeriksaan server. Jangan menyebarkan output internal atau foto pelanggan ke grup yang tidak sesuai.

| Contoh Telegram | Fungsi |
| --- | --- |
| /help atau /bantuan | Daftar bantuan bot. |
| daftar pelanggan | Membaca data pelanggan Dashboard. |
| status servis #2 | Melihat rincian tiket berdasarkan ID. Ganti 2 dengan ID aktual. |
| foto servis #2 | Mengirim foto tiket yang ditemukan, bila akses bridge aktif. |
| /status atau /server | Ringkasan keadaan VPS. |
| /disk atau /storage | Kapasitas penyimpanan. |
| /ram atau /memori | Memori RAM (slash command dapat bertabrakan dengan fitur memori privat; gunakan /ram untuk RAM). |
| cek status nginx | Status service jika unit valid dan diizinkan. |
| /terminal | Bantuan terminal untuk engineer yang berwenang. |

**Cara membaca hasil**

1. Cocokkan nomor tiket dan nama pelanggan sebelum meneruskan foto. Jika ID salah, ulangi dengan ID yang benar.
2. Pembuatan dan perubahan pelanggan, pekerjaan servis, teknisi, jadwal serta foto dilakukan di Dashboard. Permintaan Telegram untuk data ini terutama bersifat baca saja.
3. Untuk pengecekan VPS, prioritaskan permintaan baca saja. Perubahan sistem, penghapusan file dan pemulihan dilakukan engineer lewat SSH.
AI memahami bahasa natural, tetapi tidak dijamin mengerti semua typo dan bahasa daerah. Gunakan nomor tiket/model mesin yang lengkap bila hasil terlalu umum. Di trusted group, riwayat dan proposal dapat digunakan bersama anggota yang diizinkan.

> Rujukan source: README.md; docs/TECHNICIAN_GUIDE_ID.md; src/tosbot_ai/business_bridge.py. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 03

### Telegram: membuat dokumen PDF

Penawaran dan invoice dapat dibuat dari percakapan. Bot mengumpulkan data sebagai draft dan menghasilkan PDF setelah konfirmasi yang sesuai.

**Contoh percakapan (data fiktif)**


**Buat invoice untuk PT Demo, PIC Pak Contoh,**


**2 unit servis Mesin A, harga Rp750.000 per unit,**

PO customer PO-DEMO-001.
 
Koreksi harga item pertama menjadi Rp800.000.
Ralat PO customer menjadi PO-DEMO-002.
Sudah sesuai, buat PDF.
1. Kirim detail jenis dokumen, pelanggan, PIC, alamat, item, kuantitas, harga dan nomor PO jika ada.
2. Jawab pertanyaan bot untuk data yang kurang. Jangan menebak informasi pelanggan atau harga.
3. Periksa draft: jumlah item × harga, diskon, total, nomor invoice, nomor PO, informasi pembayaran dan identitas perusahaan. Dalam contoh setelah koreksi, total sebelum diskon Rp1.600.000.
4. Konfirmasi hanya setelah benar. Simpan PDF yang dikirim. Jika belum benar, koreksi dulu; /batal membatalkan draft, bukan dokumen yang sudah terbit.

**Memakai kembali dokumen final**


**Buat invoice untuk PT Demo seperti kemarin,**

jumlah 3 unit, PO baru PO-DEMO-003.
Memori dokumen bekerja pada riwayat dokumen final dan scope chat yang sesuai. Nomor invoice/PO lama, diskon, tanggal PO dan catatan lama tidak otomatis disalin. Harga historis perlu diperiksa. Fungsi ini mengacu pada source kanonis; runtime lama yang dikustomisasi bisa berbeda.
PO adalah nomor pesanan pelanggan, bukan nomor invoice internal. Penawaran dapat membutuhkan aset tanda tangan. PDF final lama tidak otomatis berubah jika Anda membuat draft baru.

> Rujukan source: README.md; docs/TECHNICIAN_GUIDE_ID.md; src/tosbot_ai/engine.py. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 04

### Keuangan: pencatatan dan laporan

Pencatatan keuangan membedakan uang yang benar-benar diterima/dibayar dari nilai invoice dan rencana. Jangan mencatat pembayaran invoice sebagai pemasukan umum jika akan ditautkan ke invoice.

**Telegram: transaksi satu klik**

Catat pengeluaran bensin 50 ribu hari ini.
Catat pemasukan servis 1,5 juta tanggal 4 Desember 2026.
1. Baca rancangan nominal, jenis, kategori, tanggal dan keterangan. Belum ada transaksi ketika rancangan ditampilkan.
2. Tekan Simpan untuk mencatat atau Batal untuk menolak. Proposal berlaku sekitar 15 menit. Ketik transaksi tertunda untuk menampilkan ulang rancangan aktif.
3. Jika hasil pengiriman tidak pasti, periksa histori atau tekan tombol yang sama; jangan mencatat ulang dengan permintaan baru.

**Dashboard: Keuangan**

1. Klik + Catat transaksi; pilih Pemasukan/Pengeluaran, isi nominal rupiah bulat, tanggal, kategori dan keterangan. Simpan.
2. Gunakan Periode cepat, Bulan dan tahun, atau rentang tanggal. Pilih jenis, sumber, kategori persis dan cari keterangan. Klik Terapkan filter. Reset filter untuk kembali.
3. Unduh PDF atau Unduh Excel setelah filter benar. Ringkasan dan ekspor mencakup semua hasil filter, bukan hanya halaman tabel.
4. Klik Koreksi pada transaksi Dashboard yang tidak terkunci oleh hubungan invoice. Baris Telegram adalah read-only di web; jangan membuat baris baru untuk menutupi kesalahan.

| Istilah | Makna |
| --- | --- |
| Pemasukan | Uang masuk yang tercatat. |
| Pengeluaran | Uang keluar yang tercatat. |
| Selisih arus kas | Pemasukan − pengeluaran, bukan saldo rekening. |
| Nilai invoice terbit | Nilai dokumen aktif, bukan pemasukan atau piutang. |

Ringkasan keuangan bulan November 2026.
Tampilkan pengeluaran 1 sampai 5 Desember 2026.
Jadikan laporan tadi PDF.
Laporan lanjutan mempertahankan filter periode yang didukung. Jika ragu, sebutkan kembali periode lengkap. Batas ekspor PDF 5.000 baris dan XLSX 50.000 baris; persempit filter bila ditolak.

> Rujukan source: docs/BUSINESS_DATA_FIXES.md; docs/AI_CONTEXT_R2.md; dashboard/app/static/app.js. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 05

### Dashboard: pelanggan dan pekerjaan servis

Pada R10.1, Ringkasan menampilkan pelanggan aktif, pekerjaan berjalan/selesai, nilai invoice aktif, nilai penawaran aktif, piutang terverifikasi, pembayaran terlacak (termasuk saldo awal), dan piutang lewat jatuh tempo, selain arus kas enam bulan dan kondisi VPS. Klik Segarkan jika ingin memuat ulang data. Penawaran dan invoice di tempat sampah tidak dihitung. Penghapusan penawaran tidak mengurangi nilai invoice. Pembayaran terlacak bukan total arus kas. Peringatan invoice belum diverifikasi, perlu diperiksa atau sumber hilang menunjukkan bahwa angka piutang belum lengkap. Baca [tambahan R10.1](../BUSINESS_OVERVIEW_R101.md).

**Mendaftarkan pelanggan**

1. Masuk Pelanggan, klik + Tambah pelanggan. Isi nama perusahaan, PIC, telepon, email dan alamat sesuai formulir.
2. Simpan, pastikan nama tidak menjadi duplikat. Gunakan Edit untuk memperbarui kontak yang berubah.

**Pekerjaan servis**

1. Masuk Pekerjaan servis, klik + Buat pekerjaan (atau + Order servis dari Ringkasan). Pilih pelanggan, isi mesin/model, masalah, teknisi, tanggal jadwal bila diketahui dan estimasi.
2. Klik Simpan. Catat ID tiket untuk pencarian dan percakapan Telegram. Edit untuk memperbaiki rincian; gunakan dropdown status untuk mencatat kemajuan.
3. Klik tombol Foto untuk melihat atau mengunggah dokumentasi pekerjaan. Gunakan foto yang benar pada tiket yang sesuai. Maksimum 8 foto, JPG/PNG/WebP hingga 5 MB per file; disimpan ulang sebagai JPEG.

| Status servis | Kapan dipakai |
| --- | --- |
| Baru | Tiket baru, belum dijadwalkan. |
| Dijadwalkan | Kunjungan/pekerjaan sudah dijadwalkan. |
| Dalam proses | Pekerjaan sedang dikerjakan. |
| Menunggu sparepart | Pekerjaan tertahan komponen. |
| Selesai | Pekerjaan sudah ditutup. |
| Dibatalkan | Pekerjaan tidak dilanjutkan. |

Estimasi biaya servis bukan pemasukan aktual. Menyelesaikan tiket tidak otomatis membuat invoice. Jangan menandai selesai hanya untuk menghilangkan tiket dari ringkasan.

> Rujukan source: README.md; dashboard/app/static/app.js; docs/PROACTIVE_R4.md. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 06

### Invoice: status, saldo awal dan konversi

Buka Penawaran & invoice. Bagian atas menunjukkan piutang, bagian bawah menampilkan seluruh dokumen aktif. Gunakan filter pelanggan/nomor invoice dan status lalu Terapkan.

| Status atau filter | Makna |
| --- | --- |
| Semua | Seluruh invoice aktif. |
| Belum diverifikasi | Saldo historis belum diketahui; tidak masuk jumlah piutang terverifikasi. |
| Belum lunas | Invoice terverifikasi, belum menerima pembayaran. |
| Sebagian dibayar | Ada pembayaran tetapi masih memiliki sisa. |
| Lunas | Sisa tagihan nol. |
| Perlu diperiksa | Identitas/saldo atau pemasukan terkait bermasalah; periksa sumber. |
| Semua belum lunas | Belum lunas dan sebagian dibayar. |
| Lewat jatuh tempo | Sisa positif dan tanggal jatuh tempo telah lewat. |

**Verifikasi saldo awal**

1. Untuk invoice lama yang benar-benar digunakan, klik Verifikasi saldo. Masukkan total pembayaran yang sudah diterima hingga awal pelacakan, termasuk 0 bila benar belum dibayar.
2. Isi Jatuh tempo jika diketahui, kemudian Simpan. Jangan menebak atau menyamakan belum diverifikasi dengan belum lunas.

| Nilai contoh Rp1.500.000 | Saldo awal dibayar | Sisa |
| --- | --- | --- |
| Belum lunas | Rp0 | Rp1.500.000 |
| Sebagian dibayar | Rp500.000 | Rp1.000.000 |
| Lunas | Rp1.500.000 | Rp0 |

**Membuat invoice dari penawaran**

Pada + Buat dokumen pilih penawaran atau invoice, isi data/item dan simpan. Penawaran Dashboard dapat dikonversi satu kali lewat Buat invoice; tinjau item, PO dan jatuh tempo. Penawaran dari snapshot Telegram tidak dapat dikonversi karena item asli tidak tersedia.
Saldo awal tidak membuat pemasukan baru. Piutang terverifikasi, lewat jatuh tempo dan dibayar terlacak adalah indikator pelacakan invoice, bukan laporan kas. Hapus dokumen percobaan sebelum verifikasi.

> Rujukan source: docs/BUSINESS_WORKFLOW_R3.md; dashboard/app/receivables.py; dashboard/app/static/app.js. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 07

### Pembayaran invoice di Dashboard

Pembayaran invoice tercatat terpusat di Dashboard. Tentukan dahulu apakah uang telah tercatat sebagai pemasukan, agar kas tidak ganda.

**A. Pembayaran belum pernah dicatat**

1. Pilih invoice aktif terverifikasi dengan sisa positif, klik Catat pembayaran.
2. Pada Apakah pembayaran sudah tercatat?, pilih Belum, catat pemasukan baru.
3. Isi Nominal (Rp), Tanggal pembayaran dan Catatan. Nominal harus positif dan tidak melebihi sisa tagihan.
4. Klik Simpan; periksa sisa invoice, Histori dan Keuangan. Pemasukan baru dan pembayaran tersimpan dalam satu transaksi backend.

**B. Pembayaran sudah dicatat sebagai pemasukan**

1. Pilih Sudah, hubungkan pemasukan lama. Isi Keterangan/kategori, rentang tanggal, nominal persis (opsional), dan sumber Dashboard atau Telegram.
2. Klik Cari pemasukan. Pilih hasil yang tepat; gunakan Sebelumnya/Berikutnya untuk pencarian historis. Nominal dan tanggal mengikuti pemasukan terpilih.
3. Klik Simpan. Sisa tagihan berkurang, tetapi jumlah kas tidak bertambah lagi. Jangan pilih uang yang telah termasuk saldo awal.

| Contoh invoice Rp1.500.000 | Pembayaran | Dampak |
| --- | --- | --- |
| Kas baru Rp500.000 | Sisa Rp1.000.000 | Kas +Rp500.000 |
| Tautkan kas lama Rp500.000 | Sisa Rp1.000.000 | Kas +Rp0 |

**Koreksi pembayaran**

Klik Histori → Koreksi / batal pada pembayaran aktif, isi alasan dan simpan. Jika pembayaran membuat kas baru, kas terkait dikeluarkan dari laporan. Jika hanya mengaitkan pemasukan lama, uang aslinya tetap tercatat. Periksa kembali piutang dan arus kas. Jangan membatalkan transaksi nyata hanya untuk menghapus invoice.
Satu pemasukan lama dialokasikan utuh ke satu invoice. Pembagian satu penerimaan ke beberapa invoice belum didukung; jangan menduplikasi baris. Jika status Perlu diperiksa, cek perubahan sumber/nominal sebelum mencatat pembayaran lanjutan.

> Rujukan source: docs/BUSINESS_WORKFLOW_R3.md; docs/HISTORICAL_PAYMENT_SEARCH.md; dashboard/app/receivables.py. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 08

### Pembayaran invoice di Telegram

R8 memungkinkan pembayaran melalui Telegram dengan pemilihan invoice dan konfirmasi tombol. Tidak ada kas atau pembayaran yang ditulis sebelum tombol Simpan pembayaran ditekan.

**Catat pembayaran invoice INV/DEMO/001**

sebesar 500 ribu hari ini.
1. Kirim instruksi pembayaran nyata dengan nomor invoice/nama pelanggan, nominal dan tanggal. Jika tanggal tidak disebut, rancangan memakai hari ini; selalu periksa.
2. Pilih invoice yang benar dari daftar, maksimal lima kandidat. Invoice harus aktif, terverifikasi dan sisa tagihan mencukupi.
3. Bot menampilkan pemasukan yang cocok nominal dan tanggalnya. Pilih Hubungkan pemasukan bila uang sudah tercatat, atau Belum tercatat — pemasukan baru jika memang belum.
4. Periksa rancangan akhir: nomor, pelanggan, tanggal, nominal, sisa sebelum/sesudah dan apakah kas bertambah. Tekan Simpan pembayaran atau Batal.
5. Periksa tanda terima dan data Dashboard. Bila respons tidak pasti, tekan tombol lama lagi untuk memeriksa hasil; jangan memulai transaksi ganda.

**Bila proses tidak dapat dilanjutkan**


| Pesan/kondisi | Tindakan |
| --- | --- |
| Belum diverifikasi | Verifikasi saldo di Dashboard terlebih dahulu. |
| Lebih dari 5 kandidat | Sebutkan nomor invoice yang lebih spesifik atau gunakan Dashboard. |
| Snapshot belum terbaru | Tunggu sync normal dan cek dashboard; hubungi engineer bila terus gagal. |
| Rancangan kedaluwarsa | Buat ulang setelah memeriksa apakah pembayaran sebelumnya sudah tersimpan. |
| Saldo/daftar pemasukan berubah | Batalkan rancangan lama, periksa ulang lalu buat rancangan baru. |
| Pemasukan tercatat beda tanggal | Gunakan pencarian historis Dashboard; jangan memilih kas baru secara sembarang. |

Rancangan berlaku 15 menit dan terikat chat. Telegram belum mendukung verifikasi saldo awal, koreksi/batal pembayaran yang sudah tersimpan, split payment, atau konversi tiket menjadi invoice.

> Rujukan source: docs/TELEGRAM_BUSINESS_R8.md; dashboard/app/payment_drafts.py. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 09

### Arsip dokumen dan penghapusan

Hapus pada menu Penawaran & invoice memindahkan dokumen ke tempat sampah. Penghapusan logis menjaga PDF, nomor dan histori asli tetap tersedia untuk pemulihan.

**Membersihkan dokumen percobaan**

1. Buka Penawaran & invoice. Cari invoice yang dimaksud di daftar piutang atau Semua dokumen; cocokkan nomor, sumber, pelanggan dan nilai.
2. Klik Hapus. Isi alasan, misalnya Dokumen percobaan. Periksa nomor sekali lagi, lalu klik Hapus dokumen.
3. Dokumen hilang dari daftar aktif dan tidak dihitung dalam nilai invoice terbit, piutang aktif atau statistik dokumen bridge.
4. Klik Tempat sampah untuk melihat dokumen yang diarsipkan; pilih Pulihkan bila keliru. Pastikan dokumen kembali ke daftar aktif.
Apa yang berubah dan tidak berubah?

| Aspek | Efek |
| --- | --- |
| Daftar aktif dan statistik | Dokumen arsip tidak dihitung. |
| PDF asli dan nomor | Tetap disimpan. |
| Sinkronisasi Telegram | Dokumen dengan identitas yang sama tetap tersembunyi di Dashboard. |
| Histori database Telegram | Tidak dihapus; fungsi reuse dapat masih merujuk dokumen lama. |
| Pemasukan dan pengeluaran | Tidak dihapus otomatis. |
| Invoice yang telah dibayar | Diblokir jika saldo awal dibayar positif atau ada pembayaran aktif. |

**Jika salah hapus atau ditolak**

Pulihkan dokumen bila ternyata benar-benar digunakan. Jika terdapat pembayaran, periksa Histori dan bukti transaksi; koreksi hanya kesalahan yang nyata. Untuk invoice resmi yang telah dikirim ke pelanggan, ikuti prosedur pembatalan/revisi administrasi perusahaan, bukan mengandalkan tombol Hapus sebagai pembatalan legal.
Fitur hapus permanen, bulk delete, dan pembersihan histori asli Telegram tidak tersedia pada release ini. Tempat sampah bukan backup off-site.

> Rujukan source: docs/DOCUMENT_ARCHIVE.md; dashboard/app/document_archive.py; dashboard/app/static/app.js. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 10

### Pengingat, briefing dan Knowledge Base

Pengingat membantu jadwal pribadi/chat. Briefing menggabungkan pekerjaan, piutang dan kas. Knowledge Base memerlukan sumber yang sudah diindeks; fitur memori lokal dapat digunakan secara terpisah.

**Pengingat di Telegram**

Ingatkan besok jam 9 bayar listrik.
Ingatkan setiap hari jam 7 pagi cek pekerjaan servis.
Ingatkan setiap Jumat jam 3 sore follow-up pelanggan.

**Daftar pengingat**

Periksa jadwal WIB dan pengulangan. Geser 30 menit/Geser 1 hari mengubah jadwal berikutnya (termasuk ritme berulang). Batalkan pengingat menghentikannya. Pada notifikasi berulang, Ingatkan lagi 30 menit membuat pengingat tambahan tanpa menggeser rutinitas. Jika hanya menyebut besok tanpa jam, ulangi permintaan lengkap dengan jam. Dashboard Pengingat hanya-baca.

**Ringkasan bisnis harian**

Agenda hari ini.
Ringkasan bisnis hari ini.

**Aktifkan ringkasan harian jam 07:00**


**Status ringkasan harian**


**Nonaktifkan ringkasan harian**

Penjadwalan briefing hanya untuk owner pribadi. Ringkasan bulanan mengikuti bulan kalender (dapat mencakup transaksi bertanggal kemudian); lewat jadwal kunjungan bukan ukuran SLA. Pengiriman tidak dijamin tepat waktu saat bot mati atau sibuk.

**Memori dan pencarian manual mesin (owner pribadi)**


| Perintah | Kegunaan |
| --- | --- |
| /ingat kode_mesin \| JACK C6 | Menyimpan fakta bernama. |
| /memori kode_mesin | Mencari fakta yang tersimpan. |
| /lupa kode_mesin | Menghapus fakta bernama secara langsung. |
| /kb JACK C6 E01 | Mencari cuplikan referensi lokal. |
| /manual JACK C6 | Mencari manual berdasarkan model. |
| /sparepart JACK C6 atau /errorcode JACK C6 E01 | Mencari sparepart/kode error; beri merek dan model lengkap. |
| /kbstatus | Memeriksa kesiapan indeks. |

Jangan simpan password/OTP/token dalam memori. Cuplikan manual bukan jaminan diagnosis; cocokkan model dan dokumentasi resmi. Full Knowledge Base memerlukan konfigurasi engineer.

> Rujukan source: docs/REMINDER_R7.md; docs/PROACTIVE_R4.md; src/tosbot_ai/intelligence.py; docs/R9_ACTION_EVIDENCE.md. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 11

### Pengaturan dan penanganan kendala

Gunakan menu Pengaturan untuk administrasi aplikasi web. Perubahan konfigurasi sistem, token dan aset PDF resmi merupakan tanggung jawab engineer.

**Pengaturan dan sistem**

1. Pengaturan → Identitas perusahaan: ubah nama perusahaan, klik Simpan nama perusahaan.
2. Logo dashboard: pilih PNG/JPEG maksimum 2 MB, unggah. Logo ini hanya untuk sidebar/login; aset penawaran/invoice berbeda.
3. Ganti password saya: gunakan minimal 10 karakter, sesi keluar otomatis. Administrator berwenang dapat menambah, reset atau menghapus akun lain. Akun web bukan akun root.
4. VPS & sistem: lihat CPU, RAM, disk, uptime, service dan umur snapshot. Segarkan untuk membaca kondisi terbaru; tidak ada eksekusi shell dari web.

**Kendala umum pengguna**


| Kendala | Langkah pertama |
| --- | --- |
| Bot tidak membalas | Coba /help di chat owner; cek koneksi; laporkan jam dan pesan terakhir. |
| Tombol tidak berlaku | Mungkin rancangan kedaluwarsa/berubah. Cek hasil dan tampilkan ulang. |
| Rp0 piutang, ada invoice | Cek jumlah belum diverifikasi dan filter; verifikasi berdasarkan bukti. |
| Invoice tidak muncul | Periksa filter, tempat sampah, sinkronisasi dan sumber. |
| Data belum sinkron | Segarkan setelah siklus sinkronisasi; laporkan jika >5 menit. |
| AI salah nilai/tanggal | Jangan tekan Simpan; koreksi atau Batal, tulis ulang detail. |
| Dashboard tampilan lama | Ctrl+Shift+R; bila tetap salah, hubungi engineer. |
| AI sedang mencapai batas | Kurangi pengulangan permintaan; coba setelah provider pulih. |

Saat melapor, sertakan waktu WIB, fitur, nomor dokumen/tiket yang relevan, hasil yang diharapkan, dan pesan error yang sudah disamarkan. Jangan kirim token atau data pelanggan yang tidak diperlukan.

> Rujukan source: dashboard/app/static/settings.js; dashboard/app/static/app.js; docs/R9_PROVIDER_RELIABILITY.md. Seluruh path merujuk pada tag v1.14.0-rc.1.

## Bab 12

### Skenario latihan dan referensi

Checklist ini ditujukan untuk lingkungan uji atau data dummy yang disetujui. Jangan menambah transaksi palsu ke pembukuan aktif untuk sekadar mencoba fitur.

| Uji | Hasil yang diperiksa |
| --- | --- |
| /help, /status | Bot membalas dan server sesuai. |
| Tiket uji dan foto | Pelanggan, status, jadwal, gambar benar. |
| Draft invoice lalu /batal | Tidak ada PDF final atau dokumen aktif baru. |
| Buat transaksi preview → Batal | Tidak ada perubahan laporan kas. |
| Invoice uji → pembayaran baru | Kas dan sisa sesuai nominal. |
| Hubungkan pemasukan lama | Sisa turun; kas tidak bertambah. |
| Hapus → Pulihkan dokumen uji | Daftar dan total aktif berubah lalu kembali. |
| Pengingat sekali/berulang | Jadwal tepat; snooze dan pembatalan sesuai. |
| Laporan PDF/Excel | Filter, total, rentang dan sumber sesuai. |
| Knowledge Base (Full) | Hasil menyebut model dan bukti yang relevan. |

**Rujukan yang mengikat versi**

Source resmi dan petunjuk fitur: tag v1.14.0-rc.1, commit 71ed78caafebdc2c5bf85628a05d328b4bcfcb98. Baca catatan versi R10 lebih dahulu; beberapa dokumen historis R3 dan README masih memuat uraian lama sebelum R6/R8. Manual ini memprioritaskan source dan perubahan yang lebih baru.
https://github.com/multitek-indo/tosbot-agent/blob/v1.14.0-rc.1/docs/R10_RELEASE_CANDIDATE.md
https://github.com/multitek-indo/tosbot-agent/blob/v1.14.0-rc.1/docs/RELEASE_NOTES_V1_14_RC1.md
https://github.com/multitek-indo/tosbot-agent/blob/v1.14.0-rc.1/docs/DOCUMENT_ARCHIVE.md
https://github.com/multitek-indo/tosbot-agent/blob/v1.14.0-rc.1/docs/TELEGRAM_BUSINESS_R8.md
https://github.com/multitek-indo/tosbot-agent/blob/v1.14.0-rc.1/docs/REMINDER_R7.md
Batas kelulusan: pengujian otomatis dan targeted retest telah lulus. Uji pengguna menyeluruh pada Telegram dan browser produksi belum terdokumentasi lengkap.
