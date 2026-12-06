# Kurama DL

[![Build][badge]][ci]

[badge]: https://github.com/muhammad1505/Kuramanime/actions/workflows/build.yml/badge.svg
[ci]: https://github.com/muhammad1505/Kuramanime/actions/workflows/build.yml

Aplikasi Android untuk memakai mesin `kurama-dl.py` v3.0 tanpa terminal.
Hanya untuk sideload dan pemakaian pribadi, bukan untuk Google Play.

- UI: Kotlin + Jetpack Compose, Material 3, bahasa Indonesia, tema terang/gelap.
- Mesin: Python 3.11 lewat Chaquopy. Logika unduh/resolver tetap di Python.
- `minSdk 26`, `compileSdk`/`targetSdk 35`, `applicationId id.local.kuramadl`.
- ABI: `arm64-v8a` dan `x86_64` (emulator).

## Fitur

- Pencarian anime, detail anime, daftar episode, dan pilihan mirror.
- Unduhan paralel dengan resume `.part`/`.state`, pembatalan, batas kecepatan,
  dan fallback ke single-stream.
- Penanganan MEGA (maksimal 6 koneksi, minta link baru saat 403, pesan kuota 509)
  dan dekripsi lewat library Python.
- Riwayat unduhan, antrean gagal, serta langganan dengan pemeriksaan berkala.
- WorkManager tiap 15 menit, foreground service `dataSync`, dan notifikasi Android.
- Penyimpanan privat aplikasi atau folder pilihan pengguna lewat SAF.
- Pengaturan lengkap, token Telegram/webhook yang tidak ditampilkan kembali,
  backup/restore ZIP, serta backup Android yang tidak menyertakan token secara bawaan.
- `allowBackup=false`; token hanya berada di penyimpanan privat aplikasi.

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
  --out "kurama-dl-1.0.apk" \
  app/build/outputs/apk/release/app-release-unsigned.apk
```

Verifikasi tanda tangan:

```bash
"$ANDROID_HOME/build-tools/35.0.0/apksigner" verify --print-certs \
  kurama-dl-1.0.apk
```

Simpan keystore dan kata sandinya baik-baik. Update aplikasi harus memakai
keystore yang sama; jika hilang, aplikasi harus di-uninstall (data aplikasi
ikut hilang) sebelum versi baru bisa dipasang.

CI juga bisa menandatangani APK release otomatis bila repository secrets
berikut diisi: `KEYSTORE_BASE64` (isi file `.jks` yang di-encode base64),
`KEYSTORE_PASSWORD`, `KEY_ALIAS`, dan `KEY_PASSWORD`. Tanpa secret tersebut,
CI hanya menghasilkan `app-release-unsigned.apk`. Secret tidak ditulis ke log
dan keystore tidak pernah masuk repo.

## Cara pasang

Lewat ADB:

```bash
adb install -r kurama-dl-1.0.apk
```

Atau salin APK ke perangkat, buka file APK, dan izinkan pemasangan dari sumber
tidak dikenal untuk aplikasi pengelola file. Perangkat harus Android 8.0+
(API 26) dengan ABI `arm64-v8a`; emulator memakai `x86_64`.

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
serta CLI `--version` dan `--help`.

## Status verifikasi

| Bagian | Status |
| --- | --- |
| Engine Python (28 tes) | Sudah diuji, lulus di lokal dan CI |
| CLI Termux (`kurama-dl.py`) | Sudah diuji `--version`/`--help` |
| API pengaturan, token, backup/restore | Sudah diuji, termasuk simulasi restart proses |
| Kompilasi Kotlin/Compose | Sudah diuji lewat CI GitHub Actions, lulus |
| Build APK debug/release unsigned | Sudah diuji lewat CI, lulus |
| Tanda tangan APK | Sudah diuji di CI; sertifikat SHA-256 `1B:12:08:8F:CE:02:1E:BC:0C:ED:B7:20:F9:1B:D1:86:ED:AA:BF:08:C1:A1:A1:DE:DA:AF:1A:73:B4:F4:BC:C2`; pemasangan belum diuji |
| Runtime Chaquopy dan wheel `cryptography` | **Belum diuji di perangkat** |
| UI, SAF, WorkManager, notifikasi | **Belum diuji di perangkat** |
| Resolver situs nyata dan MEGA nyata | **Belum diuji**; hanya tiruan lokal |

Ukuran artefak dari build CI terakhir:

- `app-debug.apk`: 51.054.053 byte (sekitar 48,7 MiB).
- `app-release-unsigned.apk`: 47.778.094 byte (sekitar 45,6 MiB).
- `app-release-signed.apk`: 47.806.413 byte (sekitar 45,6 MiB).

Jangan menganggap APK siap dibagikan sebelum dipasang dan diuji di perangkat.

## Batasan saat ini

- R8/minify dimatikan karena aturan keep Chaquopy belum diverifikasi.
- Belum ada `armeabi-v7a`; hanya `arm64-v8a` dan `x86_64`.
- Belum ada uji instrumented untuk SAF, WorkManager, atau notifikasi.
- Build APK divalidasi di CI, belum dijalankan atau dipasang di perangkat.
