# Kurama DL

[![Build][badge]][ci]

[badge]: https://github.com/muhammad1505/Kuramanime/actions/workflows/build.yml/badge.svg
[ci]: https://github.com/muhammad1505/Kuramanime/actions/workflows/build.yml

Aplikasi Android untuk memakai mesin `kurama-dl.py` v3.0 tanpa terminal.
Hanya untuk sideload dan pemakaian pribadi, bukan untuk Google Play.

- UI: Kotlin + Jetpack Compose, Material 3, bahasa Indonesia, tema terang/gelap,
  ikon launcher adaptif, dan tampilan yang ringkas.
- Mesin: Python 3.11 lewat Chaquopy. Logika unduh/resolver tetap di Python.
- `minSdk 26`, `compileSdk`/`targetSdk 35`, `applicationId id.local.kuramadl`.
- ABI: `arm64-v8a` saja. Emulator x86_64 tidak lagi dipaketkan agar APK
  lebih kecil; build emulator dapat menambahkan ABI itu sementara.

## Fitur

- Pencarian anime, detail anime dengan cover, daftar episode, dan pilihan mirror.
- Penemuan domain otomatis: redirector resmi dicoba lebih dulu, lalu halaman
  tautan resmi, dan pemindaian domain versi sebagai cadangan terakhir.
- Unduhan paralel dengan resume `.part`/`.state`, pembatalan cepat, batas
  kecepatan, dan fallback ke single-stream.
- Penanganan MEGA (maksimal 6 koneksi, minta link baru saat 403, pesan kuota 509)
  dan dekripsi lewat library Python.
- Pusat unduhan satu layar: progres aktif, riwayat terbaru, dan antrean gagal
  beserta alasan kegagalan; riwayat bisa dicari, dihapus, dan diekspor.
- Preferensi kualitas dan sumber dihormati. Jika `MKV 480p` tidak tersedia,
  engine memakai MKV resolusi terdekat dan mencatat alasan penggantinya.
- Pemeriksaan daftar episode langganan berjalan paralel (maksimal 4) agar
  puluhan langganan tidak menunggu satu per satu.
- Bot Telegram sebagai kendali: cari anime, lihat detail/cover, mulai unduh,
  cek status, lihat riwayat/antrean, coba ulang, batalkan, cek langganan, dan
  ubah pengaturan bawaan. Hanya Chat ID pemilik yang dilayani; token tidak
  pernah ditampilkan kembali.
- WorkManager tiap 15 menit, foreground service `dataSync`, dan notifikasi Android.
- Penyimpanan default `Download/KuramaDL/<judul anime>` lewat MediaStore
  (Android 10+). Android 8–9 memakai folder yang sama setelah pengguna
  menekan Default dan menyetujui dialog izin penyimpanan; tanpa izin, file
  tetap di folder privat aplikasi. Folder lain bisa dipilih manual lewat SAF.
  Tidak ada `MANAGE_EXTERNAL_STORAGE`, dan izin tidak pernah diminta otomatis
  saat aplikasi dibuka.
- Log aktivitas lengkap: keluaran engine, alasan mirror gagal, error worker
  Android, dan traceback; bisa difilter dan diekspor.
- Pengaturan lengkap, token Telegram/webhook yang tidak ditampilkan kembali,
  backup/restore ZIP, serta backup Android yang tidak menyertakan token secara bawaan.
- `allowBackup=false`; token hanya berada di penyimpanan privat aplikasi.
- Tag `v*` otomatis membuat GitHub Release berisi APK signed dan `SHA256SUMS`.

## Struktur singkat

```
app/src/main/java/id/local/kuramadl/   UI, storage, worker, jembatan engine
app/src/main/python/engine/            mesin Python + api.py
kurama-dl.py                           launcher CLI Termux
tests/test_engine.py                   uji engine tanpa jaringan nyata
```

Data aplikasi berada di `filesDir/engine/` (`config.json`, `subscriptions.json`,
`history.json`, `failed.json`, `backups/`). Format JSON tetap sama dengan skrip
agar backup lama bisa diimpor.

## Prasyarat build

- JDK 17 (disarankan) atau JDK 21.
- Android SDK Platform 35, Build-Tools 35.0.0, dan platform-tools.
- `ANDROID_HOME` diarahkan ke SDK, atau buat `local.properties` berisi
  `sdk.dir=/path/ke/Android/Sdk`.
- Koneksi internet untuk dependensi Gradle dan wheel Python Chaquopy.
- Ruang disk sekitar 2 GB untuk cache build pertama.

Versi yang dipakai proyek:

| Komponen | Versi |
| --- | --- |
| Android Gradle Plugin | 8.9.2 |
| Gradle (wrapper) | 8.13 |
| Kotlin | 2.1.10 |
| Compose BOM | 2025.02.00 |
| Chaquopy | 17.2.0 |
| Python | 3.11 |

## Build debug

```bash
./gradlew assembleDebug
```

Hasil: `app/build/outputs/apk/debug/app-debug.apk`.

## Build release dan tanda tangan

Release bawaan dibangun **unsigned** karena keystore tidak boleh masuk repo.
Buat keystore pribadi di luar repo, misalnya:

```bash
keytool -genkeypair -v \
  -keystore "$HOME/kurama-release.jks" \
  -alias kurama \
  -keyalg RSA -keysize 4096 -validity 10000
```

Build release:

```bash
./gradlew assembleRelease
```

Tanda tangani APK dengan `apksigner` dari Build-Tools 35.0.0:

```bash
"$ANDROID_HOME/build-tools/35.0.0/apksigner" sign \
  --ks "$HOME/kurama-release.jks" \
  --ks-key-alias kurama \
  --out "kurama-dl-1.0.2.apk" \
  app/build/outputs/apk/release/app-release-unsigned.apk
```

Verifikasi tanda tangan:

```bash
"$ANDROID_HOME/build-tools/35.0.0/apksigner" verify --print-certs \
  kurama-dl-1.0.2.apk
```

Simpan keystore dan kata sandinya baik-baik. Update aplikasi harus memakai
keystore yang sama; jika hilang, aplikasi harus di-uninstall (data aplikasi
ikut hilang) sebelum versi baru bisa dipasang.

CI juga bisa menandatangani APK release otomatis bila repository secrets
berikut diisi: `KEYSTORE_BASE64` (isi file `.jks` yang di-encode base64),
`KEYSTORE_PASSWORD`, `KEY_ALIAS`, dan `KEY_PASSWORD`. Tanpa secret tersebut,
build cabang hanya menghasilkan `app-release-unsigned.apk`; job publikasi
pada tag `v*` sengaja berhenti agar tidak menerbitkan APK unsigned. Secret
tidak ditulis ke log dan keystore tidak pernah masuk repo.

## Cara pasang

Lewat ADB:

```bash
adb install -r kurama-dl-1.0.2.apk
```

Atau salin APK ke perangkat, buka file APK, dan izinkan pemasangan dari sumber
tidak dikenal untuk aplikasi pengelola file. Perangkat harus Android 8.0+
(API 26) dengan ABI `arm64-v8a`.

## Uji engine

```bash
python3 -m venv .venv
.venv/bin/pip install -r tests/requirements.txt
.venv/bin/python -m unittest discover -s tests -q
```

Suite memakai server HTTP lokal dan MEGA tiruan (AES-CTR), tanpa jaringan nyata.
Skenario yang dicakup: unduh paralel penuh, resume setelah putus, pembatalan,
server yang mengabaikan `Range`, respons 503, MEGA 403 yang meminta link baru,
respons 509, callback progres, kontrak JSON API, pengaturan/token, backup/restore,
preferensi kualitas `MKV`/`MP4`, ekstraksi cover, perintah bot Telegram, serta CLI
`--version` dan `--help`.

## Catatan rilis 1.0.1

- Pencarian tidak lagi bergantung pada satu domain: redirector resmi dicoba
  lebih dulu, lalu halaman tautan resmi, dan pemindaian domain versi.
- Ikon launcher adaptif baru dan tampilan layar yang lebih ringkas: kartu,
  label status, serta navigasi bawah yang konsisten.
- Versi `versionCode` dinaikkan agar update bisa dipasang di atas versi 1.0.

## Catatan rilis 1.0.2

- Layar Unduhan kini memuat progres aktif, riwayat terbaru, dan antrean gagal
  dalam satu tempat; tab Gagal/Riwayat terpisah dihapus.
- Riwayat bisa dicari, dihapus satu per satu, dibersihkan, dan diekspor.
- Preferensi langganan `MKV`/`MP4` tidak lagi diam-diam diganti format lain.
  Jika kualitas persis tidak tersedia, engine memakai format yang sama dengan
  resolusi terdekat dan mencatat alasan penggantian di log.
- Detail anime menampilkan cover dari situs.
- Log lebih lengkap: alasan mirror gagal, error worker Android, dan traceback
  ikut tersimpan serta bisa difilter dan diekspor.
- Bot Telegram bisa mencari, melihat detail, memulai unduhan, membatalkan,
  mencoba ulang, memeriksa langganan, dan mengubah pengaturan bawaan.
  Notifikasi perangkat tetap memakai notifikasi Android.
- Pengaturan baru: verifikasi media, kendali bot Telegram, dan pesan uji.
- Penyimpanan default `Download/KuramaDL/<judul anime>` lewat MediaStore pada
  Android 10+. Android 8–9 meminta izin penyimpanan secara manual saat pengguna
  menekan Default; folder pilihan lewat SAF tetap tersedia.
- APK lebih kecil karena hanya memaketkan `arm64-v8a`; emulator `x86_64`
  tidak lagi disertakan.
- Tag rilis otomatis menerbitkan GitHub Release berisi APK signed dan
  `SHA256SUMS`.

## Status verifikasi

| Bagian | Status |
| --- | --- |
| Engine Python (42 tes) | Sudah diuji, lulus di lokal dan CI |
| CLI Termux (`kurama-dl.py`) | Sudah diuji `--version`/`--help` |
| API pengaturan, token, backup/restore | Sudah diuji, termasuk simulasi restart proses |
| Preferensi kualitas langganan | Ada regression test `MKV 480p` vs `MP4 480p`; lulus |
| Perintah bot Telegram (parsing) | Diuji tanpa jaringan Telegram; lulus |
| Penemuan domain situs | Sudah dicoba lokal dengan jaringan nyata; fallback diuji tanpa jaringan nyata |
| Kompilasi Kotlin/Compose | Sudah diuji lewat CI GitHub Actions, lulus |
| Build APK debug/release unsigned | Sudah diuji lewat CI, lulus |
| Tanda tangan APK | Sudah diuji di CI; sertifikat SHA-256 `1B:12:08:8F:CE:02:1E:BC:0C:ED:B7:20:F9:1B:D1:86:ED:AA:BF:08:C1:A1:A1:DE:DA:AF:1A:73:B4:F4:BC:C2`; pemasangan belum diuji |
| Publikasi GitHub Release | Job tag `v*` ditambahkan; belum dijalankan sampai rilis 1.0.2 |
| Bot Telegram nyata (getUpdates/kirim pesan) | **Belum diuji**; butuh token dan chat nyata |
| Runtime Chaquopy dan wheel `cryptography` | **Belum diuji di perangkat** |
| UI, WorkManager, notifikasi | **Belum diuji di perangkat** |
| Penyimpanan `Download/KuramaDL`, izin manual Android 8–9, SAF | Dikompilasi lewat CI; **belum diuji di perangkat** |
| Resolver mirror dan MEGA nyata | **Belum diuji**; hanya tiruan lokal |

Ukuran artefak 1.0.1 sebagai pembanding (masih memuat `x86_64`):

- `app-debug.apk`: sekitar 48,7 MiB.
- `app-release-unsigned.apk`: sekitar 45,6 MiB.
- `app-release-signed.apk`: sekitar 45,6 MiB.

Build 1.0.2 hanya memaketkan `arm64-v8a`. Artefak signed dari CI berukuran
31.093.368 byte (sekitar 29,7 MiB), turun sekitar 35% dari 1.0.1. SHA-256
APK rilis dicantumkan di `SHA256SUMS` pada halaman GitHub Release.

Jangan menganggap APK siap dibagikan sebelum dipasang dan diuji di perangkat.

## Batasan saat ini

- R8/minify dimatikan karena aturan keep Chaquopy belum diverifikasi.
- Hanya `arm64-v8a`; `armeabi-v7a` dan `x86_64` tidak dipaketkan.
- Polling bot memakai WorkManager, sehingga Android dapat menundanya saat
  hemat baterai atau pembatasan latar belakang.
- Belum ada uji instrumented untuk SAF, WorkManager, atau notifikasi.
- Build APK divalidasi di CI, belum dijalankan atau dipasang di perangkat.
