# AGENTS.md — Aturan Proyek Kurama DL (Android)

Instruksi ini mengikat untuk semua pekerjaan di repo ini. Sumber: spesifikasi pengguna
untuk membungkus `kurama-dl.py` (v3.0) menjadi APK pemakaian pribadi.

## Batasan wajib

1. Hanya untuk sideload / pemakaian sendiri. Bukan untuk Google Play: jangan menyiapkan
   listing, jangan menyamarkan fungsi aplikasi, jangan mengaburkan kode untuk menghindari
   pemeriksaan.
2. Jangan menulis ulang logika unduh/resolver ke Kotlin. Logika tetap di Python dan hanya
   diubah seperlunya agar bisa dipanggil dari aplikasi.
3. Jangan menambah fitur di luar daftar yang diminta, dan jangan mengubah perilaku
   resolver/ekstraktor.
4. Jangan menyimpan token, kunci, atau keystore di repo. Token Telegram/webhook disimpan di
   penyimpanan privat aplikasi dan tidak ikut backup Android (`allowBackup=false`).
5. Jangan mengklaim "sudah diuji" kalau tidak benar-benar dijalankan. Tandai jelas apa yang
   tidak bisa diverifikasi (mis. resolver yang butuh link nyata atau jaringan).

## Arsitektur yang disepakati

- UI: Kotlin + Jetpack Compose, Material 3, tema terang/gelap, bahasa Indonesia.
  `applicationId: id.local.kuramadl` (boleh diganti).
- Mesin: Python via Chaquopy (versi stabil terbaru; cek ketersediaan wheel untuk
  `cryptography`/`pycryptodome` — jangan menebak). Ditaruh di modul `engine/`, satu pintu
  masuk dari Kotlin, hasil berupa JSON, progres/log lewat callback.
- Data (langganan, riwayat, antrean): file JSON di `filesDir`, format tetap sama dengan
  skrip agar backup lama bisa diimpor. Room hanya bila ada alasan kuat.
- Latar belakang: foreground service (`foregroundServiceType=dataSync`) + WorkManager untuk
  unduhan. `PeriodicWorkRequest` (minimal 15 menit) menggantikan `--watch`. Minta izin
  `POST_NOTIFICATIONS` (Android 13+). Lock instance (`fcntl`) diganti unique work
  WorkManager.
- Penyimpanan: unduh dan dekripsi di direktori privat, lalu pindahkan ke folder pilihan
  pengguna lewat SAF (`ACTION_OPEN_DOCUMENT_TREE` + `takePersistableUriPermission`) atau
  `MediaStore.Downloads`. Jangan memakai `MANAGE_EXTERNAL_STORAGE`. Pindahkan streaming
  (jangan dimuat ke memori), cocokkan ukuran, lalu hapus sisa `.part`/`.state`.
- `CONFIG_DIR` diarahkan ke `filesDir`; folder kerja unduhan ke direktori privat aplikasi.

## Aturan refaktor engine

- Audit dulu, laporkan sebelum mengubah: semua `print()`, `input()`, `sys.exit`,
  `subprocess`/`os.system`, `fcntl`, path `~/` dan `/sdcard`, serta `tqdm`.
- Pisahkan logika dari antarmuka. Fungsi inti (`download_file`, `download_with_fallback`,
  `check_subscriptions`, `retry_failed_queue`, pencarian, info anime, backup/restore) harus
  bisa dipanggil tanpa terminal: `print()` di jalur engine menjadi logger/callback, `tqdm`
  menjadi callback progres (byte selesai, total, kecepatan), `input()` menjadi parameter
  atau keputusan otomatis. `NON_INTERACTIVE` selalu `True` di Android.
- Unduhan harus bisa dibatalkan (`stop_event`) dan melaporkan progres per episode.
- Pertahankan: resume paralel (`.part`/`.state`), batas 6 koneksi untuk MEGA, minta link
  baru saat MEGA 403, pesan kuota saat 509, backoff antrean.
- Buang ketergantungan Termux/desktop (`termux-notification`, `notify-send`, `xdg-open`,
  `openssl` CLI). Notifikasi memakai notifikasi Android; dekripsi MEGA hanya lewat library.
- `kurama-dl.py` harus tetap jalan di Termux; uji CLI lama harus tetap lulus.
- Lokasi kode (Tahap 2): mesin di `app/src/main/python/engine/kurama_dl.py`, jembatan JSON
  di `app/src/main/python/engine/api.py`. `kurama-dl.py` di akar repo hanya launcher tipis
  yang memanggil `engine.kurama_dl.cli_main()` — jangan menaruh logika di sana.
- HTTPS saja; cleartext hanya untuk uji lokal lewat network security config debug.

## Cara kerja (bertahap)

Kerjakan bertahap dan berhenti di akhir tiap tahap untuk laporan singkat: apa yang diubah,
cara mengujinya, dan apa yang belum bisa diverifikasi. Jangan lompat tahap.

- Tahap 0: audit dan rencana (tanpa mengubah kode).
- Tahap 1: refaktor engine + uji engine.
- Tahap 2: scaffold Android + Chaquopy + jembatan Kotlin–Python (contoh: cari anime).
- Tahap 3: penyimpanan SAF + alur pemindahan file.
- Tahap 4: foreground service/WorkManager + notifikasi.
- Tahap 5: layar UI.
- Tahap 6: backup/restore, pengaturan, pengamanan token.
- Tahap 7: uji menyeluruh, build debug dan release (ditandatangani keystore pribadi),
  dokumentasi build.

Kalau ada keputusan yang mengubah lingkup, tanyakan satu pertanyaan singkat. Selain itu
ambil keputusan paling konservatif dan catat asumsinya.

## Uji

- Uji engine tanpa jaringan nyata memakai server HTTP lokal yang mendukung Range. Skenario
  minimal: unduh paralel penuh; putus di tengah lalu resume hanya sisa byte; pembatalan
  cepat; server mengabaikan Range atau membalas 503 lalu fallback single-stream; MEGA
  tiruan (AES-CTR) yang link-nya mulai 403 lalu minta link baru dan lanjut; respons 509
  lalu pesan kuota.
- Uji instrumented: izin SAF, pemindahan file, WorkManager (unduhan lanjut saat layar mati
  atau aplikasi ditutup), notifikasi.
- minSdk sesuai syarat Chaquopy/wheel (sekitar 26), targetSdk terbaru; ABI arm64-v8a
  (+armeabi-v7a bila ukuran wajar). Aktifkan R8 hanya bila aturan keep untuk Chaquopy
  sudah terverifikasi. Laporkan ukuran APK.

## Hasil akhir

- Proyek yang bisa dibangun dengan `./gradlew assembleRelease`, plus README singkat (build,
  tanda tangan, cara pasang).
- Daftar fitur: sudah diuji / belum diuji / tidak bisa diuji.
