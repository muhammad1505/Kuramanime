#!/usr/bin/env python3
# =========================================================
# KURAMA ANIME DOWNLOADER
# Python downloader + ekstraktor link halaman episode
# v1.3: ekstraktor baca tombol per kualitas (Extra/kDrive/MEGA, dst)
#       + menu diagnosa halaman untuk debug
# v1.4: link pixeldrain (/u/ dan /d/) otomatis diubah ke link unduh
#       langsung; respons JSON (folder/error) ditangani
# v1.5: tombol unduhan Kuramanime dimuat lewat JavaScript. Script kini
#       mengikuti alur token situs (data-kk -> process.env -> token ->
#       POST ber-authorization) sehingga tombol Extra/kDrive/MEGA
#       ikut terbaca, bukan hanya halaman HTML awal.
# v1.6: menu 2 bisa menerima URL halaman detail anime; script
#       menampilkan daftar episode lalu lanjut ke episode pilihan.
# v1.7: manajemen langganan anime (tambah/hapus/lihat/ubah preferensi)
#       + cek update episode baru dan download otomatis. Data disimpan
#       di ~/.kurama-dl/subscriptions.json.
# v1.8: download paralel multi-koneksi (HTTP Range) dengan fallback
#       single-stream, plus resolver langsung untuk pixeldrain,
#       Dropbox, transfer.it, kDrive, kTurbo, dan MEGA (dekripsi
#       AES-CTR). Kecepatan dan dukungan mirror jauh lebih lengkap.
# v1.9: unduhan yang terputus dilanjutkan otomatis (HTTP Range resume).
#       File sementara .part tidak lagi dihapus saat gagal, sehingga
#       percobaan berikutnya hanya mengunduh sisa byte saja. Menu 2 kini
#       otomatis memakai subfolder sesuai judul anime. Preferensi
#       langganan (kualitas/sumber) dipilih lewat nomor.
# v2.0: menu utama dirapikan. Satu menu Download dengan auto-deteksi URL
#       episode/anime vs link langsung, menu Pengaturan (folder, kualitas/
#       sumber default, mode unduh, bersihkan .part), dan diagnosa
#       dipindah ke submenu Bantuan & diagnosa.
# v2.1: pencarian anime langsung dari aplikasi, pilihan beberapa episode
#       (3 / 1-8 / 1,3,5-7), pemilihan mirror otomatis, dan fallback antar
#       mirror saat link mati. Unduhan yang berhasil dicatat di
#       ~/.kurama-dl/history.json. Mode CLI: --url, --check, --episodes.
# v2.2: hasil pencarian membaca semua kartu (desktop & mobile), dan hasil
#       yang dipilih bisa langsung ditambahkan ke langganan tanpa unduh.
# v2.3: nama folder anime memakai spasi, navigasi halaman hasil pencarian
#       (n/p), langganan cepat dari daftar hasil (s<nomor>), dan menu
#       Riwayat unduhan. Riwayat lama bisa dihapus otomatis lewat
#       Pengaturan (7/30/90 hari).
# v2.4: domain situs dideteksi otomatis (redirect + simpan di config) dan
#       URL domain lama diganti saat fetch, jadi langganan lama tetap
#       jalan walau domain berganti. Filter tipe/status di hasil
#       pencarian, plus menu rapikan nama folder lama agar memakai spasi.
# v2.5: folder unduhan root memakai spasi (Anime Downloads). Folder lama
#       "Anime_Downloads" dirapikan otomatis saat aplikasi dijalankan,
#       termasuk path di riwayat dan nilai di config.
# v2.6: log aktivitas lengkap tersimpan otomatis (rotasi 2 MB, lihat/
#       cari/export/bersihkan lewat menu Log), plus import/export data
#       langganan JSON dengan mode gabung/perbarui/ganti dan backup
#       otomatis. Tersedia juga lewat CLI untuk backup terjadwal.
# v2.7: antrean gagal + retry otomatis, lock anti-instance ganda,
#       notifikasi (Termux/desktop/Telegram/webhook), cek ruang disk,
#       pembersihan .part lama, dan verifikasi media opsional (ffprobe).
# v2.8: template nama folder/file, mode per langganan (auto/notify/off
#       + batas episode), statistik & laporan, serta backup/restore
#       lengkap dalam satu file ZIP.
# v2.9: batch URL dari file teks, resolver tambahan (MediaFire, Google
#       Drive, Gofile, Acefile, Krakenfiles), batas kecepatan, dan mode
#       pantau `--watch` untuk cron/Termux.
# v3.0: menu utama dirapikan, dokumentasi CLI diperbarui, dan semua fitur
#       di atas disatukan. Data langganan lama tetap kompatibel.
# =========================================================

import os
import re
import sys
import json
import argparse
import atexit
import time
import math
import base64
import struct
import random
import string
import shutil
import threading
import subprocess
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
from urllib.parse import (
    parse_qsl,
    quote,
    unquote,
    urlencode,
    urljoin,
    urlparse,
    urlunparse,
)

try:
    import requests
except ImportError:
    print("Modul requests belum terinstall!")
    print("Install dengan: pip install requests")
    sys.exit(1)

try:
    from tqdm import tqdm
except ImportError:
    # tqdm hanya untuk progress bar di terminal. Di Android progres dikirim
    # lewat callback, jadi tanpa tqdm pun engine tetap jalan.
    tqdm = None

try:
    from bs4 import BeautifulSoup
except ImportError:
    print("Modul beautifulsoup4 belum terinstall!")
    print("Install dengan: pip install beautifulsoup4")
    sys.exit(1)


# ============ JEMBATAN EMBED (Android) ============
#
# Saat dipakai dari aplikasi, engine tidak boleh menulis ke stdout atau
# menunggu input(). Jembatan ini sengaja tipis: kalau tidak ada callback
# yang dipasang, semua perilaku tetap sama seperti versi CLI.

ANDROID = False
_EMITTER = None
_PROGRESS = None
_NOTIFIER = None
# Dipanggil setelah satu file benar-benar selesai (dipakai app Android
# untuk menyalin hasilnya ke folder pilihan pengguna lewat SAF).
_FILE_SINK = None
_STOP = threading.Event()
_PROGRESS_MIN_INTERVAL = 0.4
_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def emit(*args, **kwargs):
    """Pengganti print() di jalur engine.

    Tanpa listener: menulis ke stdout persis seperti print() supaya
    keluaran CLI tidak berubah. Dengan listener: mengirim satu baris teks.
    """
    if _EMITTER is None:
        print(*args, **kwargs)
        return
    text = " ".join(str(arg) for arg in args)
    text = _ANSI_RE.sub("", text).rstrip()
    if not text.strip():
        return
    try:
        _EMITTER(text)
    except Exception:
        pass


def request_stop():
    """Minta unduhan berhenti (tombol Batal di aplikasi)."""
    _STOP.set()


def clear_stop():
    """Hapus permintaan batal sebelum memulai pekerjaan baru."""
    _STOP.clear()


def stop_requested():
    return _STOP.is_set()


class _ProgressBar:
    """Pengganti tqdm saat progres dikirim ke aplikasi."""

    def __init__(self, total=None, initial=0, desc="", **kwargs):
        self.total = total
        self.done = int(initial or 0)
        self.desc = desc or ""
        self._last = 0.0

    def update(self, amount=1):
        if not amount:
            return
        self.done += amount
        now = time.time()
        if now - self._last < _PROGRESS_MIN_INTERVAL:
            return
        self._last = now
        self._report()

    def _report(self, final=False):
        if _PROGRESS is None:
            return
        try:
            _PROGRESS(
                {
                    "type": "progress",
                    "label": self.desc,
                    "done": self.done,
                    "total": self.total,
                    "percent": (
                        round(self.done / self.total * 100, 1)
                        if self.total
                        else None
                    ),
                    "final": final,
                }
            )
        except Exception:
            pass

    def close(self):
        self._report(final=True)

    def __enter__(self):
        self._report()
        return self

    def __exit__(self, *exc_info):
        self.close()
        return False


class _NullBar:
    """Tanpa tqdm dan tanpa callback: progres tidak ditampilkan."""

    def __init__(self, **kwargs):
        pass

    def update(self, amount=1):
        pass

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _bar(**kwargs):
    """tqdm di terminal, callback progres di aplikasi."""
    if _PROGRESS is not None:
        return _ProgressBar(**kwargs)
    if tqdm is None:
        return _NullBar(**kwargs)
    return tqdm(**kwargs)


def configure_runtime(
    config_dir=None,
    download_dir=None,
    emit=None,
    progress=None,
    notifier=None,
    android=False,
    file_sink=None,
):
    """Siapkan mesin untuk dipakai tanpa terminal.

    Semua argumen opsional; tanpa argumen tidak ada yang berubah. Path
    diturunkan ulang di sini supaya jembatan tidak bergantung pada urutan
    environment variable.
    """
    global ANDROID, _EMITTER, _PROGRESS, _NOTIFIER, _FILE_SINK, NON_INTERACTIVE
    global CONFIG_DIR, CONFIG_FILE, HISTORY_FILE, FAILED_FILE, LOCK_FILE
    global LOG_DIR, LOG_FILE, BACKUP_DIR, SUBSCRIPTION_FILE, DOWNLOAD_DIR
    global FULL_BACKUP_FILES

    if android:
        ANDROID = True
        NON_INTERACTIVE = True
    if emit is not None:
        _EMITTER = emit
    if progress is not None:
        _PROGRESS = progress
    if notifier is not None:
        _NOTIFIER = notifier
    if file_sink is not None:
        _FILE_SINK = file_sink

    if config_dir:
        CONFIG_DIR = os.path.abspath(config_dir)
        SUBSCRIPTION_FILE = os.path.join(CONFIG_DIR, "subscriptions.json")
        CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
        HISTORY_FILE = os.path.join(CONFIG_DIR, "history.json")
        FAILED_FILE = os.path.join(CONFIG_DIR, "failed.json")
        LOCK_FILE = os.path.join(CONFIG_DIR, "kurama-dl.lock")
        LOG_DIR = os.path.join(CONFIG_DIR, "logs")
        LOG_FILE = os.path.join(LOG_DIR, "kurama-dl.log")
        BACKUP_DIR = os.path.join(CONFIG_DIR, "backups")
        # FULL_BACKUP_FILES dihitung saat import; ikut dipindahkan supaya
        # backup/restore memakai folder data aplikasi.
        FULL_BACKUP_FILES = (
            ("config.json", CONFIG_FILE),
            ("subscriptions.json", SUBSCRIPTION_FILE),
            ("history.json", HISTORY_FILE),
            ("failed.json", FAILED_FILE),
        )
        state = globals().get("_LOG_STATE")
        if isinstance(state, dict):
            state["ready"] = False
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
        except OSError:
            pass

    if download_dir:
        DOWNLOAD_DIR = os.path.abspath(os.path.expanduser(str(download_dir)))
        SETTINGS["download_dir"] = DOWNLOAD_DIR

    return {
        "config_dir": CONFIG_DIR,
        "download_dir": DOWNLOAD_DIR,
        "android": ANDROID,
    }


# ================= CONFIG =================

APP_NAME = "KURAMA ANIME DOWNLOADER"
VERSION = "3.0"

# Alamat situs untuk fitur pencarian. Domain .ing meneruskan ke domain
# aktif (mis. v20.kuramanime.ing), jadi aman dipakai sebagai default.
DEFAULT_SITE_URL = os.environ.get(
    "KURAMA_DL_SITE", "https://kuramanime.ing"
).rstrip("/")

# Redirector resmi yang selalu diperbarui situs. Dicoba berurutan supaya
# domain yang paling stabil dipakai lebih dulu.
SITE_SEEDS = (
    "https://s0.kuramalink.app",
    "https://s2.kuramalink.app",
    "https://b1.kuramalink.my.id",
    "https://b2.kuramalink.my.id",
    "https://kuramanime.ing",
    "https://kuramanime.my",
    "https://kuramanime.site",
    "https://kuramanime.com",
)

# Halaman tautan resmi; dipakai hanya kalau semua seed di atas gagal,
# untuk menemukan redirector baru tanpa memperbarui aplikasi.
SITE_HUBS = (
    "https://shortku.in/kuramanime/",
    "https://shortku.in/kuramanime/backup/",
)

# Cadangan terakhir: domain versi biasanya naik (v20, v21, ...).
SITE_VERSION_SUFFIXES = ("kuramanime.ing", "kuramanime.blog")
SITE_VERSION_RANGE = range(1, 41)

# Cache domain aktif. Domain Kuramanime bisa berganti (mis. v20 -> v21),
# jadi alamat situs ditemukan ulang lewat redirect lalu disimpan di config.
SITE_BASE_TTL = 6 * 3600
_SITE_BASE_CACHE = {"url": "", "time": 0.0}
_SITE_BASE_LOCK = threading.Lock()

IS_TERMUX = "com.termux" in os.environ.get("PREFIX", "") or os.path.isdir(
    "/data/data/com.termux/files/usr"
)

DEFAULT_DOWNLOAD_DIR_NAME = "Anime Downloads"
LEGACY_DOWNLOAD_DIR_NAME = "Anime_Downloads"

if IS_TERMUX and os.path.isdir("/sdcard/Download"):
    DOWNLOAD_DIR = os.path.join("/sdcard/Download", DEFAULT_DOWNLOAD_DIR_NAME)
else:
    DOWNLOAD_DIR = DEFAULT_DOWNLOAD_DIR_NAME

AUTO_DOWNLOAD_DIR = DOWNLOAD_DIR

CONFIG_DIR = os.environ.get(
    "KURAMA_DL_CONFIG",
    os.path.join(os.path.expanduser("~"), ".kurama-dl"),
)
SUBSCRIPTION_FILE = os.path.join(CONFIG_DIR, "subscriptions.json")

DEFAULT_SUB_QUALITY = "MKV 720p"
DEFAULT_SUB_SOURCE = "Extra 1"

# Pilihan cepat untuk preferensi langganan (dipilih lewat nomor).
SUBSCRIPTION_QUALITIES = (
    "MKV 1080p",
    "MKV 720p",
    "MKV 480p",
    "MP4 720p",
    "MP4 480p",
    "MP4 360p",
)
SUBSCRIPTION_SOURCES = (
    "Extra 1",
    "Extra 2",
    "Extra 3",
    "kDrive",
    "kTurbo",
    "MEGA",
)

BASE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Linux; Android 10) "
        "AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9,id;q=0.8",
}

DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)

CHUNK_SIZE = 1024 * 512  # 512 KB

# Ditandai oleh download_file saat pengguna menekan Ctrl+C, supaya
# fallback antar mirror tidak lanjut mencoba mirror lain.
_DOWNLOAD_CANCELLED = False
_DOWNLOAD_ABORT_REASON = ""

# True saat berjalan lewat CLI/cron/--watch: tidak boleh menunggu input().
NON_INTERACTIVE = False


def is_interactive():
    """True hanya kalau ada terminal dan bukan mode CLI/otomatis."""
    if NON_INTERACTIVE:
        return False
    try:
        return bool(sys.stdin and sys.stdin.isatty())
    except (AttributeError, ValueError, OSError):
        return False


# Jumlah koneksi paralel. Bisa diatur lewat environment variable:
#   KURAMA_DL_THREADS=8 python3 kurama-dl.py
try:
    DOWNLOAD_THREADS = int(os.environ.get("KURAMA_DL_THREADS", "8"))
except ValueError:
    DOWNLOAD_THREADS = 8
DOWNLOAD_THREADS = max(1, min(16, DOWNLOAD_THREADS))

# File lebih kecil dari ini akan memakai single-stream (lebih sederhana).
PARALLEL_MIN_SIZE = 4 * 1024 * 1024
PARALLEL_PART_MIN = 1024 * 1024

CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
HISTORY_FILE = os.path.join(CONFIG_DIR, "history.json")
FAILED_FILE = os.path.join(CONFIG_DIR, "failed.json")
LOCK_FILE = os.path.join(CONFIG_DIR, "kurama-dl.lock")

# Log aktivitas + folder cadangan (backup langganan otomatis).
LOG_DIR = os.path.join(CONFIG_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, "kurama-dl.log")
LOG_MAX_BYTES = 2 * 1024 * 1024
LOG_BACKUPS = 3
BACKUP_DIR = os.path.join(CONFIG_DIR, "backups")

DEFAULT_SETTINGS = {
    "download_dir": "",
    "quality": DEFAULT_SUB_QUALITY,
    "source": DEFAULT_SUB_SOURCE,
    "parallel": True,
    "threads": DOWNLOAD_THREADS,
    "history_days": 0,
    "site_url": "",
    "min_free_mb": 200,
    "speed_limit_kb": 0,
    "part_max_age_days": 0,
    "verify_media": False,
    "file_template": "",
    "folder_template": "{anime}",
    "notify_enabled": False,
    "notify_downloads": True,
    "notify_termux": True,
    "notify_desktop": True,
    "notify_telegram_token": "",
    "notify_telegram_chat": "",
    "telegram_control": False,
    "notify_webhook": "",
    "default_sub_mode": "auto",
    "default_sub_max_episodes": 0,
    # Antrean gagal: 0 = tanpa batas percobaan otomatis / tanpa jeda.
    "retry_max_attempts": 5,
    "retry_backoff_minutes": 30,
}


def restrict_file_permissions(path):
    """Batasi file ke pemilik saja (config bisa berisi token Telegram)."""
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def load_settings():
    """Baca config.json; nilai yang tidak valid diabaikan."""
    settings = dict(DEFAULT_SETTINGS)
    if not os.path.exists(CONFIG_FILE):
        return settings

    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError) as err:
        emit(f"[!] Gagal membaca pengaturan: {err}")
        return settings

    if not isinstance(data, dict):
        return settings

    folder = data.get("download_dir")
    if isinstance(folder, str) and folder.strip():
        settings["download_dir"] = folder.strip()
    if data.get("quality") in SUBSCRIPTION_QUALITIES:
        settings["quality"] = data["quality"]
    if data.get("source") in SUBSCRIPTION_SOURCES:
        settings["source"] = data["source"]
    if isinstance(data.get("parallel"), bool):
        settings["parallel"] = data["parallel"]
    try:
        threads = int(data.get("threads", settings["threads"]))
    except (TypeError, ValueError):
        threads = settings["threads"]
    settings["threads"] = max(1, min(16, threads))
    try:
        history_days = int(data.get("history_days", 0))
    except (TypeError, ValueError):
        history_days = 0
    settings["history_days"] = history_days if history_days > 0 else 0
    site_url = data.get("site_url")
    if isinstance(site_url, str) and site_url.startswith(
        ("http://", "https://")
    ):
        settings["site_url"] = site_url.strip().rstrip("/")

    for key in (
        "min_free_mb",
        "speed_limit_kb",
        "part_max_age_days",
        "default_sub_max_episodes",
        "retry_max_attempts",
        "retry_backoff_minutes",
    ):
        try:
            value = int(data.get(key, settings[key]))
        except (TypeError, ValueError):
            value = settings[key]
        settings[key] = max(0, value)

    for key in (
        "verify_media",
        "notify_enabled",
        "notify_downloads",
        "notify_termux",
        "notify_desktop",
        "telegram_control",
    ):
        if isinstance(data.get(key), bool):
            settings[key] = data[key]

    for key in (
        "file_template",
        "folder_template",
        "notify_telegram_token",
        "notify_telegram_chat",
        "notify_webhook",
        "default_sub_mode",
    ):
        if isinstance(data.get(key), str):
            settings[key] = data[key].strip()

    if not settings["folder_template"]:
        settings["folder_template"] = "{anime}"
    if settings.get("default_sub_mode") not in ("auto", "notify", "off"):
        settings["default_sub_mode"] = "auto"

    if settings.get("notify_telegram_token") or settings.get("notify_webhook"):
        restrict_file_permissions(CONFIG_FILE)

    return settings


def save_settings(settings):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        temp_path = CONFIG_FILE + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as file:
            json.dump(settings, file, indent=2, ensure_ascii=False)
        restrict_file_permissions(temp_path)
        os.replace(temp_path, CONFIG_FILE)
        return True
    except OSError as err:
        emit(f"[!] Gagal menyimpan pengaturan: {err}")
        return False


SETTINGS = load_settings()
if SETTINGS["download_dir"]:
    DOWNLOAD_DIR = os.path.abspath(
        os.path.expanduser(SETTINGS["download_dir"])
    )
DEFAULT_SUB_QUALITY = SETTINGS["quality"]
DEFAULT_SUB_SOURCE = SETTINGS["source"]
DOWNLOAD_THREADS = SETTINGS["threads"]

MIRROR_KEYWORDS = [
    "extra",
    "kdrive",
    "kturbo",
    "mega",
    "gdrive",
    "drive.google",
    "mediafire",
    "pixeldrain",
    "gofile",
    "zippy",
    "mp4upload",
    "sendvid",
    "acefile",
    "file",
    "download",
    "unduh",
    "mirror",
    "server",
]

# Label tombol mirror yang dikenali (dicocokkan dari awal teks tombol)
HOST_LABEL_RE = re.compile(
    r"^(extra|kdrive|kturbo|mega|gdrive|google ?drive|mediafire|pixeldrain|"
    r"gofile|zippy|mp4upload|sendvid|acefile|krakenfiles|terabox|"
    r"buzzheavier|streamtape|doodstream|filemoon)\b",
    re.IGNORECASE,
)

# Judul grup kualitas, contoh: "MKV 480p (Softsub) — (193.67 MB)"
QUALITY_RE = re.compile(r"\b(MKV|MP4|WEBM)\s*\d{3,4}p\b", re.IGNORECASE)

URL_IN_TEXT_RE = re.compile(r"https?://[^\s'\"<>\\)]+")

# Atribut yang biasa menyimpan URL tujuan tombol
LINK_ATTRS = {
    "href",
    "data-href",
    "data-url",
    "data-link",
    "data-src",
    "data-download",
    "data-file",
    "data-target-url",
    "formaction",
}

SOCIAL_DOMAINS = (
    "discord.com",
    "discord.gg",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "youtube.com",
    "youtu.be",
    "tiktok.com",
    "t.me",
    "telegram.me",
    "wa.me",
    "whatsapp.com",
)

PIXELDRAIN_HOSTS = ("pixeldrain.com", "pixeldrain.net", "pixeldra.in")

# ============ KONFIGURASI TAUTAN DINAMIS KURAMANIME ============
# Tombol unduhan tidak ada di HTML awal. Situs memuatnya lewat JS:
#   data-kk -> /assets/js/<data-kk>.js (berisi process.env)
#   -> GET token (X-Fuck-ID) -> POST halaman episode (authorization).
# Nilai di bawah adalah cadangan jika file process.env gagal diambil.
KURAMA_STREAM_SERVER = os.environ.get("KURAMA_STREAM_SERVER", "kuramadrive")

# Konstanta authorization dari /storage/leviathan.js. Bisa dioverride
# lewat environment variable kalau situs menggantinya.
KURAMA_LOAD_AUTH = os.environ.get(
    "KURAMA_LOAD_AUTH",
    "kJuHHkaqcBFXiGMHQf6bJw8YAyDcwGD8Ur",
)

# Token API Kuramadrive (dipakai halaman kDrive/kTurbo). Bisa berubah
# kalau situs memperbarui /storage/leviathan.js; override lewat env.
KURAMA_DRIVE_AUTH = os.environ.get(
    "KURAMA_DRIVE_AUTH",
    "Dll5gl7Vo8MyAKbGotIhr5OFi8JxMo4JD0oPS",
)

KURAMA_ENV_DEFAULTS = {
    "MIX_PREFIX_AUTH_ROUTE_PARAM": "assets/",
    "MIX_AUTH_ROUTE_PARAM": "Ks6sqSgloPTlHMl.txt",
    "MIX_AUTH_KEY": "rFj8fp1nxMuNfKq",
    "MIX_AUTH_TOKEN": "ijjAwj6Jze0kscx",
    "MIX_PAGE_TOKEN_KEY": "Ub3BzhijicHXZdv",
    "MIX_STREAM_SERVER_KEY": "C2XAPerzX1BM7V9",
}

KURAMA_ENV_KEYS = tuple(KURAMA_ENV_DEFAULTS)

EPISODE_PATH_RE = re.compile(r"/episode/(\d+)", re.IGNORECASE)

# =========================================


class ResolverError(Exception):
    """Kesalahan saat mengubah link halaman menjadi link unduh langsung."""


class RangeNotSupported(Exception):
    """Server tidak mau melayani HTTP Range (atau mengabaikannya)."""


class DownloadCancelled(Exception):
    """Unduhan dihentikan lewat request_stop()."""


def _source(url, **kwargs):
    data = {
        "url": url,
        "headers": {},
        "filename": None,
        "size": None,
        "decrypt": None,
        "note": None,
    }
    data.update(kwargs)
    return data


def _b64url_decode(value):
    value = (value or "").strip()
    value += "=" * ((4 - len(value) % 4) % 4)
    return base64.urlsafe_b64decode(value)


def _mega_request_id():
    return random.randint(1, 2**31 - 1)


def _mega_api_post(session, api_url, params, payload, headers, retries=5):
    """POST ke API MEGA/transfer.it dan kembalikan objek pertama."""
    last_error = None
    for attempt in range(retries):
        request_params = dict(params or {})
        request_params["id"] = _mega_request_id()
        try:
            response = session.post(
                api_url,
                params=request_params,
                json=payload,
                headers=headers,
                timeout=(15, 60),
            )
            response.raise_for_status()
            data = response.json()
            if isinstance(data, list) and data:
                first = data[0]
                if isinstance(first, int):
                    if first in (-2, -3, -4, -6):
                        last_error = ResolverError(
                            f"server sibuk (kode {first}); mencoba lagi"
                        )
                        time.sleep(0.8 * (attempt + 1))
                        continue
                    raise ResolverError(f"API error kode {first}")
                return first
            return data
        except ResolverError:
            raise
        except (requests.RequestException, ValueError) as err:
            last_error = err
            if attempt + 1 < retries:
                time.sleep(0.8 * (attempt + 1))
                continue
            break

    raise ResolverError(f"API MEGA gagal: {last_error}")


def resolve_pixeldrain(url):
    """Ubah link halaman pixeldrain jadi endpoint unduh langsung."""
    parsed = urlparse(url)
    match = re.match(r"^/(u|d)/([A-Za-z0-9_-]+)", parsed.path)
    if not match:
        return _source(url)

    kind, node_id = match.groups()
    api = "file" if kind == "u" else "filesystem"
    return _source(
        f"https://pixeldrain.com/api/{api}/{node_id}?download",
        note="pixeldrain direct",
    )


def resolve_dropbox(url):
    """Tambahkan dl=1 supaya Dropbox mengirim isi file, bukan halaman web."""
    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query["dl"] = "1"
    return _source(
        urlunparse(parsed._replace(query=urlencode(query))),
        note="Dropbox (dl=1)",
    )


def _page_html(session, url, note):
    headers = dict(BASE_HEADERS)
    headers["Referer"] = url
    try:
        response = session.get(url, headers=headers, timeout=(15, 60))
        response.raise_for_status()
    except requests.RequestException as err:
        raise ResolverError(f"Gagal membuka halaman {note}: {err}") from err
    return response.text or ""


def resolve_mediafire(url, session, filename_hint=None):
    """Ambil link unduh langsung dari halaman MediaFire."""
    html = _page_html(session, url, "MediaFire")
    patterns = (
        r'href="(https://download[^"]*mediafire\.com/[^"]+)"',
        r'"(https://download[0-9]*\.mediafire\.com/[^"]+)"',
        r'href="(https://www\.mediafire\.com/file/[^"]+/[^"]+)"',
    )
    for pattern in patterns:
        match = re.search(pattern, html, re.IGNORECASE)
        if match:
            direct = match.group(1).replace("&amp;", "&")
            if "/file/" in direct:
                continue
            return _source(
                direct,
                headers={"Referer": url},
                note="MediaFire direct",
            )
    raise ResolverError("Link unduh MediaFire tidak ditemukan.")


def resolve_googledrive(url, session, filename_hint=None):
    """Ubah link Google Drive menjadi endpoint usercontent langsung."""
    parsed = urlparse(url)
    file_id = ""
    match = re.search(r"/file/d/([A-Za-z0-9_-]+)", parsed.path)
    if match:
        file_id = match.group(1)
    if not file_id:
        query = dict(parse_qsl(parsed.query, keep_blank_values=True))
        file_id = query.get("id", "")
    if not file_id:
        raise ResolverError("ID file Google Drive tidak ditemukan.")

    direct = (
        "https://drive.usercontent.google.com/download"
        f"?id={quote(file_id)}&export=download&confirm=t"
    )
    return _source(
        direct,
        headers={"Referer": "https://drive.google.com/"},
        note="Google Drive direct",
    )


def resolve_gofile(url, session, filename_hint=None):
    """Ambil file pertama/terbesar dari folder publik Gofile."""
    parsed = urlparse(url)
    match = re.match(r"^/d/([A-Za-z0-9_-]+)", parsed.path)
    code = match.group(1) if match else ""
    if not code:
        query = dict(parse_qsl(parsed.query, keep_blank_values=True))
        code = query.get("c", "")
    if not code:
        raise ResolverError("Kode folder Gofile tidak ditemukan.")

    api_url = f"https://api.gofile.io/contents/{quote(code)}?wt=4fd6sg89d7s6"
    try:
        response = session.get(
            api_url,
            headers={**BASE_HEADERS, "Accept": "application/json"},
            timeout=(15, 60),
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as err:
        raise ResolverError(f"API Gofile gagal: {err}") from err

    data = payload.get("data") if isinstance(payload, dict) else None
    children = data.get("children") if isinstance(data, dict) else None
    files = []
    if isinstance(children, dict):
        for item in children.values():
            if not isinstance(item, dict):
                continue
            link = item.get("link")
            if item.get("type") == "file" and link:
                files.append(item)
    if not files:
        raise ResolverError("File Gofile tidak ditemukan atau folder kosong.")

    chosen = max(files, key=lambda item: int(item.get("size") or 0))
    return _source(
        chosen["link"],
        filename=chosen.get("name") or filename_hint,
        size=int(chosen.get("size") or 0) or None,
        headers={"Referer": url},
        note="Gofile direct",
    )


def resolve_acefile(url, session, filename_hint=None):
    """Cari tombol unduh langsung di halaman Acefile."""
    html = _page_html(session, url, "Acefile")
    patterns = (
        r'href="(https?://[^"]*acefile[^"]*/download/[^"]+)"',
        r'"(https?://[^"]*dl\d*\.acefile\.co/[^"]+)"',
        r'data-url="(https?://[^"]*acefile[^"]+)"',
    )
    for pattern in patterns:
        match = re.search(pattern, html, re.IGNORECASE)
        if match:
            return _source(
                match.group(1).replace("&amp;", "&"),
                headers={"Referer": url},
                note="Acefile direct",
            )
    raise ResolverError("Link unduh Acefile tidak ditemukan.")


def resolve_krakenfiles(url, session, filename_hint=None):
    """Cari endpoint unduh di halaman Krakenfiles."""
    html = _page_html(session, url, "Krakenfiles")
    patterns = (
        r'href="(https?://[^"]*krakenfiles\.com/download/[^"]+)"',
        r'"(https?://[^"]*krakenfiles\.com/download/[^"]+)"',
        r'href="(/download/[^"]+)"',
    )
    for pattern in patterns:
        match = re.search(pattern, html, re.IGNORECASE)
        if match:
            direct = match.group(1).replace("&amp;", "&")
            direct = urljoin("https://krakenfiles.com/", direct)
            return _source(
                direct,
                headers={"Referer": url},
                note="Krakenfiles direct",
            )
    raise ResolverError("Link unduh Krakenfiles tidak ditemukan.")


def resolve_transfer_it(url, session, filename_hint=None):
    """transfer.it memakai backend MEGA, tetapi isinya tidak dienkripsi."""
    parsed = urlparse(url)
    match = re.match(r"^/t/([A-Za-z0-9_-]+)", parsed.path)
    if not match:
        raise ResolverError("Format link transfer.it tidak dikenali.")

    transfer_id = match.group(1)
    headers = dict(BASE_HEADERS)
    headers.update(
        {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": "https://transfer.it",
            "Referer": url,
        }
    )
    api_url = "https://g.api.mega.co.nz/cs"
    params = {"x": transfer_id}

    info = _mega_api_post(
        session,
        api_url,
        params,
        [{"a": "xi", "xh": transfer_id}],
        headers,
        retries=5,
    )
    transfer_name = None
    if isinstance(info, dict):
        encoded_name = info.get("t")
        if isinstance(encoded_name, str) and encoded_name:
            try:
                transfer_name = _b64url_decode(encoded_name).decode(
                    "utf-8", "replace"
                )
            except Exception:
                transfer_name = None

    listing = _mega_api_post(
        session,
        api_url,
        params,
        [{"a": "f", "c": 1, "r": 1}],
        headers,
        retries=5,
    )
    files = []
    if isinstance(listing, dict):
        for node in listing.get("f", []):
            if node.get("t") == 0 and node.get("s"):
                files.append(node)

    if not files:
        raise ResolverError("File transfer.it tidak ditemukan atau sudah dihapus.")

    node = max(files, key=lambda item: int(item.get("s", 0)))
    size = int(node.get("s", 0))
    filename = filename_hint or transfer_name or f"transferit_{transfer_id}.mkv"
    direct_url = (
        "https://g.api.mega.co.nz/cs/g"
        f"?x={quote(transfer_id)}&n={quote(node['h'])}&fn={quote(filename)}"
    )
    return _source(
        direct_url,
        filename=filename,
        size=size,
        headers={"Referer": url},
        note="transfer.it → penyimpanan MEGA",
    )


def resolve_kuramadrive(url, session, filename_hint=None):
    """Resolusi halaman kDrive/kTurbo memakai API resmi Kuramadrive."""
    parsed = urlparse(url)
    match = re.match(r"^/(kdrive|kturbo)/([A-Za-z0-9_-]+)", parsed.path)
    if not match:
        raise ResolverError("Format link kuramadrive tidak dikenali.")

    kind, file_id = match.groups()
    mode = "turbo" if kind == "kturbo" else "drive"
    page_headers = dict(BASE_HEADERS)
    page_headers["Accept"] = "text/html,application/xhtml+xml,*/*;q=0.8"

    html = ""
    try:
        page_response = session.get(
            url, headers=page_headers, timeout=(15, 60)
        )
        page_response.raise_for_status()
        html = page_response.text
    except requests.RequestException:
        html = ""

    soup = BeautifulSoup(html, "html.parser") if html else None
    filename = filename_hint
    if not filename and soup is not None:
        label = soup.select_one(".drive-file-label")
        if label is not None:
            filename = clean_text(label.get_text(" ", strip=True)) or None

    servers = []
    if soup is not None:
        for button in soup.select(".check-status"):
            servers.append(
                {
                    "domain": button.get("data-domain") or "",
                    "domain_drive": button.get("data-domain-drive") or "",
                    "label": button.get("data-label") or "",
                }
            )

    if not servers:
        if mode == "drive":
            servers = [
                {
                    "domain": "https://horikita.my.id",
                    "domain_drive": "",
                    "label": "kDrive",
                }
            ]
        else:
            servers = [
                {
                    "domain": "kuramadrive-turbo",
                    "domain_drive": "https://amiya.my.id",
                    "label": "kTurbo",
                }
            ]

    api_headers = dict(BASE_HEADERS)
    api_headers.update(
        {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {KURAMA_DRIVE_AUTH}",
            "Origin": "https://v1.kuramadrive.com",
            "Referer": url,
        }
    )

    token_url = (
        "https://v1.kuramadrive.com/api/v1/"
        f"drive/file/{file_id}/token"
    )
    try:
        token_response = session.post(
            token_url, json={}, headers=api_headers, timeout=(15, 60)
        )
        token_response.raise_for_status()
        token_data = token_response.json()
        tokens = token_data.get("data") or {}
    except Exception as err:
        raise ResolverError(f"Gagal mengambil token kuramadrive: {err}") from err

    if not tokens.get("access_token"):
        raise ResolverError("Token kuramadrive tidak berisi access_token.")

    check_url = (
        "https://v1.kuramadrive.com/api/v1/"
        f"{'turbo' if mode == 'turbo' else 'drive'}/file/{file_id}/check"
    )
    errors = []

    for server in servers:
        payload = {"gtokens": tokens}
        if server["domain"]:
            payload["domain"] = server["domain"]
        if server["domain_drive"]:
            payload["domain_drive"] = server["domain_drive"]

        try:
            check_response = session.post(
                check_url, json=payload, headers=api_headers, timeout=(15, 90)
            )
            check_response.raise_for_status()
            data = check_response.json().get("data") or {}
            raw_status = data.get("status")
            if isinstance(raw_status, dict):
                status = raw_status.get("status")
                status_headers = raw_status.get("headers") or {}
            else:
                status = raw_status
                status_headers = {}

            direct_url = data.get("url")
            if status == "ok" and direct_url and "/view/" not in direct_url:
                download_headers = {}
                if mode == "turbo":
                    download_headers["Authorization"] = (
                        f"Bearer {tokens['access_token']}"
                    )

                size = 0
                raw_length = (
                    status_headers.get("Content-Length")
                    or status_headers.get("content-length")
                )
                if raw_length and str(raw_length).isdigit():
                    size = int(raw_length)

                label = server["label"] or (
                    "kTurbo" if mode == "turbo" else "kDrive"
                )
                return _source(
                    direct_url,
                    filename=filename,
                    size=size or None,
                    headers=download_headers,
                    note=(
                        f"kTurbo ({label})"
                        if mode == "turbo"
                        else f"kDrive ({label})"
                    ),
                )

            errors.append(f"{server['label'] or server['domain']}: {status}")
        except Exception as err:
            errors.append(f"{server['label'] or server['domain']}: {err}")

    raise ResolverError(
        "Semua server kuramadrive gagal: " + "; ".join(errors)
    )


def _parse_mega_link(url):
    parsed = urlparse(url)
    fragment = parsed.fragment or ""
    path = parsed.path or ""
    file_id = None
    key = None

    if fragment.startswith("F!"):
        raise ResolverError(
            "Link folder MEGA belum didukung; gunakan link file MEGA."
        )

    if fragment.startswith("!"):
        parts = fragment[1:].split("!")
        if len(parts) >= 2:
            file_id, key = parts[0], parts[1]
        elif parts:
            file_id = parts[0]

    if not file_id:
        match = re.match(r"^/(?:file|embed)/([A-Za-z0-9_-]+)", path)
        if match:
            file_id = match.group(1)
            key = fragment.lstrip("!") or None

    if not file_id or not key:
        raise ResolverError(
            "Link MEGA tidak lengkap (file ID atau kunci dekripsi tidak ada)."
        )

    return file_id, unquote(key)


def _mega_keys(key):
    raw = _b64url_decode(key)
    if len(raw) < 32:
        raise ResolverError("Kunci MEGA tidak valid (minimal 32 byte).")

    words = list(struct.unpack(">8I", raw[:32]))
    aes_key = struct.pack(
        ">4I", *[words[index] ^ words[index + 4] for index in range(4)]
    )
    iv = struct.pack(">2I", words[4], words[5]) + b"\0" * 8
    return aes_key, iv


def decrypt_mega_attr(encoded, key):
    """Dekripsi atribut file MEGA (AES-CBC, IV nol) untuk nama file."""
    if not encoded:
        return None

    try:
        raw = _b64url_decode(encoded)
    except Exception:
        return None

    plain = None

    try:
        from Crypto.Cipher import AES

        plain = AES.new(key, AES.MODE_CBC, b"\0" * 16).decrypt(raw)
    except ImportError:
        try:
            from cryptography.hazmat.primitives.ciphers import (
                Cipher,
                algorithms,
                modes,
            )

            decryptor = Cipher(
                algorithms.AES(key), modes.CBC(b"\0" * 16)
            ).decryptor()
            plain = decryptor.update(raw) + decryptor.finalize()
        except ImportError:
            if ANDROID:
                # Android tidak punya openssl CLI; nama file dibiarkan
                # diambil dari Content-Disposition.
                return None
            openssl = shutil.which("openssl")
            if not openssl:
                return None
            try:
                process = subprocess.run(
                    [
                        openssl,
                        "enc",
                        "-d",
                        "-aes-128-cbc",
                        "-K",
                        key.hex(),
                        "-iv",
                        "00" * 16,
                        "-nopad",
                    ],
                    input=raw,
                    capture_output=True,
                    timeout=30,
                )
            except (OSError, subprocess.SubprocessError):
                return None
            if process.returncode != 0:
                return None
            plain = process.stdout

    if not plain:
        return None

    plain = plain.rstrip(b"\0")
    if not plain.startswith(b"MEGA"):
        return None

    try:
        attributes = json.loads(plain[4:].decode("utf-8", "replace"))
    except (TypeError, ValueError):
        return None

    return attributes.get("n")


def resolve_mega(url, session, filename_hint=None):
    """Resolusi link file MEGA publik + kunci dekripsi AES-CTR."""
    file_id, key = _parse_mega_link(url)
    aes_key, iv = _mega_keys(key)

    headers = dict(BASE_HEADERS)
    headers.update(
        {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": "https://mega.nz",
            "Referer": url,
        }
    )
    data = _mega_api_post(
        session,
        "https://g.api.mega.co.nz/cs",
        {},
        [{"a": "g", "g": 1, "p": file_id}],
        headers,
        retries=5,
    )

    if not isinstance(data, dict) or not data.get("g") or not data.get("s"):
        raise ResolverError(
            "MEGA tidak memberikan link unduh (file mungkin dihapus/diblokir)."
        )

    direct_url = data["g"]
    if direct_url.startswith("http://"):
        direct_url = "https://" + direct_url[len("http://") :]

    size = int(data["s"])
    filename = filename_hint
    if not filename and data.get("at"):
        try:
            filename = decrypt_mega_attr(data["at"], aes_key)
        except Exception:
            filename = None

    if not filename:
        filename = f"mega_{file_id}.mkv"

    return _source(
        direct_url,
        filename=filename,
        size=size,
        decrypt={"key": aes_key, "iv": iv, "size": size},
        note="MEGA (AES-128-CTR)",
    )


def resolve_download_source(
    url, session=None, filename_hint=None, referer=None
):
    """Ubah URL apa pun yang didukung menjadi sumber unduh langsung."""
    session = session or requests.Session()
    parsed = urlparse(url)
    host = parsed.netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]

    try:
        if host in PIXELDRAIN_HOSTS:
            return resolve_pixeldrain(url)
        if host == "transfer.it" or host.endswith(".transfer.it"):
            return resolve_transfer_it(url, session, filename_hint)
        if host == "dropbox.com" or host.endswith(".dropbox.com"):
            return resolve_dropbox(url)
        if host in ("mediafire.com", "www.mediafire.com"):
            return resolve_mediafire(url, session, filename_hint)
        if host in ("drive.google.com", "docs.google.com"):
            return resolve_googledrive(url, session, filename_hint)
        if host == "gofile.io" or host.endswith(".gofile.io"):
            return resolve_gofile(url, session, filename_hint)
        if host == "acefile.co" or host.endswith(".acefile.co"):
            return resolve_acefile(url, session, filename_hint)
        if host == "krakenfiles.com" or host.endswith(".krakenfiles.com"):
            return resolve_krakenfiles(url, session, filename_hint)
        if host.endswith("kuramadrive.com"):
            return resolve_kuramadrive(url, session, filename_hint)
        if host in ("mega.nz", "mega.co.nz", "mega.io"):
            return resolve_mega(url, session, filename_hint)
        if (
            host.endswith(".mega.nz")
            or host.endswith(".mega.co.nz")
            or host.endswith(".mega.io")
        ):
            return resolve_mega(url, session, filename_hint)
    except ResolverError:
        raise
    except Exception as err:
        raise ResolverError(f"Gagal menyiapkan {host}: {err}") from err

    return _source(url)


def clear_screen():
    os.system("cls" if os.name == "nt" else "clear")


def banner():
    print("=" * 55)
    print(f"       {APP_NAME}")
    print(f"                  v{VERSION}")
    print("=" * 55)
    print("  Python Downloader + Link Extractor | Termux / PC")
    print("=" * 55)


def safe_filename(name):
    name = unquote(name)
    name = re.sub(r'[\\/:*?"<>|]', "_", name)
    name = re.sub(r"\s+", " ", name)
    return name.strip(" .") or "anime_video"


def safe_folder_name(name):
    """Nama folder yang tetap memakai spasi; hanya buang karakter terlarang."""
    name = unquote(name)
    name = name.replace("_", " ")
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", name)
    name = re.sub(r"\s+", " ", name)
    return name.strip(" .") or "Anime"


def get_filename_from_response(response, url):
    disposition = response.headers.get("Content-Disposition", "")

    match = re.search(
        r"filename\*=UTF-8''([^;]+)",
        disposition,
        re.IGNORECASE,
    )
    if match:
        return safe_filename(unquote(match.group(1)))

    match = re.search(
        r'filename="?([^";]+)"?',
        disposition,
        re.IGNORECASE,
    )
    if match:
        return safe_filename(match.group(1))

    path = urlparse(url).path
    filename = os.path.basename(path)
    if filename:
        return safe_filename(filename)

    return "anime_video.mp4"


def resolve_unique_path(filepath):
    if not os.path.exists(filepath):
        return filepath

    base, ext = os.path.splitext(filepath)
    counter = 1
    while True:
        candidate = f"{base} ({counter}){ext}"
        if not os.path.exists(candidate):
            return candidate
        counter += 1


# Tanda dari prepare_target_path: file tujuan sudah ada dan ukurannya sama.
EXISTING_COMPLETE = object()


def prepare_target_path(folder, filename, total_size=None):
    filepath = os.path.join(folder, filename)
    if not os.path.exists(filepath):
        return filepath

    if not is_interactive():
        # Tanpa terminal (cron / --watch / --check): jangan menunggu input.
        try:
            existing_size = os.path.getsize(filepath)
        except OSError:
            existing_size = -1
        if total_size and existing_size == total_size:
            emit(f"\n[i] File sudah ada dan lengkap: {filename}; dilewati.")
            return EXISTING_COMPLETE
        new_path = resolve_unique_path(filepath)
        emit(
            f"\n[i] File sudah ada: {filename}. Mode otomatis: disimpan "
            f"sebagai {os.path.basename(new_path)}"
        )
        return new_path

    emit(f"\n[!] File sudah ada: {filename}")
    emit("1. Timpa file lama")
    emit("2. Simpan dengan nama baru otomatis")
    emit("3. Batalkan download")
    opsi = input("Pilih tindakan [1/2/3]: ").strip()

    if opsi == "1":
        return filepath
    if opsi == "2":
        new_path = resolve_unique_path(filepath)
        emit(f"[i] Nama baru: {os.path.basename(new_path)}")
        return new_path
    return None


def format_size(size):
    if size is None or size < 0:
        return "Unknown"

    val = float(size)
    units = ["B", "KB", "MB", "GB", "TB"]

    for unit in units:
        if val < 1024:
            return f"{val:.2f} {unit}"
        val /= 1024

    return f"{val:.2f} PB"


# ============ LOCK, NOTIFIKASI, DISK, TEMPLATE ============

_INSTANCE_LOCK = {"handle": None, "held": False}


def acquire_instance_lock():
    """Cegah dua instance menulis config/history bersamaan."""
    if ANDROID or fcntl is None or _INSTANCE_LOCK["held"]:
        return True

    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        handle = open(LOCK_FILE, "a+", encoding="utf-8")
    except OSError:
        return True

    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.seek(0)
        owner = handle.read().strip() or "proses lain"
        handle.close()
        emit(
            "\n[!] Aplikasi lain sedang berjalan "
            f"({owner}). Tutup dulu instance itu, atau tunggu "
            "prosesnya selesai."
        )
        emit(f"[i] Lock file: {LOCK_FILE}")
        return False

    handle.seek(0)
    handle.truncate()
    handle.write(f"PID {os.getpid()} sejak {now_text()}\n")
    handle.flush()
    _INSTANCE_LOCK["handle"] = handle
    _INSTANCE_LOCK["held"] = True
    atexit.register(release_instance_lock)
    return True


def release_instance_lock():
    handle = _INSTANCE_LOCK.get("handle")
    if handle is None:
        return
    try:
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        handle.close()
    except OSError:
        pass
    _INSTANCE_LOCK["handle"] = None
    _INSTANCE_LOCK["held"] = False


def _run_quiet(command, timeout=10):
    try:
        return subprocess.run(
            command,
            timeout=timeout,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        ).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def notify(title, message):
    """Kirim notifikasi lewat channel yang aktif; tidak pernah fatal."""
    if not SETTINGS.get("notify_enabled"):
        return []

    title = str(title or APP_NAME)
    message = str(message or "")
    sent = []

    if _NOTIFIER is not None:
        try:
            _NOTIFIER(title, message)
            sent.append("android")
        except Exception:
            pass

    if (
        not ANDROID
        and SETTINGS.get("notify_termux")
        and shutil.which("termux-notification")
    ):
        if _run_quiet(
            [
                "termux-notification",
                "--title",
                title,
                "--content",
                message,
            ]
        ):
            sent.append("termux")

    if (
        not ANDROID
        and SETTINGS.get("notify_desktop")
        and shutil.which("notify-send")
    ):
        if _run_quiet(["notify-send", title, message]):
            sent.append("desktop")

    token = SETTINGS.get("notify_telegram_token", "")
    chat = SETTINGS.get("notify_telegram_chat", "")
    if token and chat:
        try:
            response = requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                data={"chat_id": chat, "text": f"{title}\n{message}"},
                timeout=10,
            )
            if response.ok:
                sent.append("telegram")
        except requests.RequestException:
            pass

    webhook = SETTINGS.get("notify_webhook", "")
    if webhook.startswith(("http://", "https://")):
        try:
            response = requests.post(
                webhook,
                json={"title": title, "message": message},
                timeout=10,
            )
            if response.ok:
                sent.append("webhook")
        except requests.RequestException:
            pass

    return sent


def notification_channels_available():
    channels = []
    if _NOTIFIER is not None:
        channels.append("Android")
    if not ANDROID and shutil.which("termux-notification"):
        channels.append("Termux")
    if not ANDROID and shutil.which("notify-send"):
        channels.append("Desktop")
    if SETTINGS.get("notify_telegram_token") and SETTINGS.get(
        "notify_telegram_chat"
    ):
        channels.append("Telegram")
    if SETTINGS.get("notify_webhook"):
        channels.append("Webhook")
    return channels


def _existing_parent(path):
    current = os.path.abspath(path)
    while not os.path.exists(current):
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return current


def free_space_bytes(path):
    try:
        return shutil.disk_usage(_existing_parent(path)).free
    except OSError:
        return None


def check_download_space(folder, needed_bytes, interactive=True):
    """Pastikan ruang disk cukup; needed_bytes=None hanya cek cadangan."""
    reserve = max(0, int(SETTINGS.get("min_free_mb", 0))) * 1024 * 1024
    free = free_space_bytes(folder)
    if free is None:
        return True

    needed = max(0, int(needed_bytes or 0))
    if free >= needed + reserve:
        return True

    if needed:
        emit(
            f"\n[!] Ruang disk tidak cukup: butuh {format_size(needed)} "
            f"+ cadangan {format_size(reserve)}, tersedia "
            f"{format_size(free)}."
        )
    else:
        emit(
            f"\n[!] Ruang disk tersisa {format_size(free)}, di bawah "
            f"cadangan {format_size(reserve)}."
        )

    if not interactive:
        return False

    answer = input("Lanjutkan tetap? [y/N]: ").strip().lower()
    return answer in ("y", "ya", "yes")


def season_label(title):
    match = re.search(r"\bseason\s*(\d+)\b", title or "", re.IGNORECASE)
    if not match:
        match = re.search(r"\bs(\d{1,2})\b", title or "", re.IGNORECASE)
    return f"S{int(match.group(1))}" if match else "S1"


def _template_values(
    anime_title,
    episode=0,
    quality="",
    source="",
    ext="",
):
    try:
        number = int(episode or 0)
    except (TypeError, ValueError):
        number = 0
    fmt = ""
    quality_match = re.match(r"^\s*(MKV|MP4|WEBM)", quality or "", re.I)
    if quality_match:
        fmt = quality_match.group(1).lower()
    if not ext:
        ext = fmt
    return {
        "anime": anime_title or "Anime",
        "title": anime_title or "Anime",
        "episode": number,
        "ep": number,
        "season": season_label(anime_title),
        "quality": quality or "",
        "source": source or "",
        "format": fmt,
        "ext": str(ext or "").lower().lstrip("."),
    }


def render_name_template(template, values, fallback=""):
    if not template:
        return fallback
    try:
        rendered = str(template).format(**values)
    except (KeyError, IndexError, ValueError):
        return fallback
    rendered = re.sub(r"\s+", " ", rendered).strip(" .")
    return rendered or fallback


def anime_folder(anime_title, quality="", source="", base_dir=None):
    """Folder anime sesuai template; mendukung subfolder dengan '/'."""
    defaults = _template_values(anime_title, quality=quality, source=source)
    template = SETTINGS.get("folder_template") or "{anime}"
    rendered = render_name_template(
        template, defaults, fallback=safe_folder_name(anime_title)
    )
    parts = [
        safe_folder_name(part)
        for part in rendered.replace("\\", "/").split("/")
        if part.strip(" .")
    ]
    if not parts:
        parts = [safe_folder_name(anime_title)]
    return os.path.join(base_dir or DOWNLOAD_DIR, *parts)


def episode_custom_name(
    anime_title, episode, quality="", source="", template=None
):
    """Nama file dari template; None = pakai nama asli server."""
    if template is None:
        template = SETTINGS.get("file_template", "")
    if not template:
        return None
    values = _template_values(
        anime_title,
        episode=episode,
        quality=quality,
        source=source,
    )
    rendered = render_name_template(template, values)
    if not rendered:
        return None
    rendered = safe_filename(rendered)
    if rendered.endswith("."):
        rendered = rendered.rstrip(" .")
    if not rendered or rendered == "anime_video":
        return None
    return rendered


def template_preview():
    values = _template_values(
        "Contoh Anime Season 2",
        episode=5,
        quality="MKV 720p",
        source="Extra 1",
    )
    folder = SETTINGS.get("folder_template") or "{anime}"
    file_template = SETTINGS.get("file_template") or "(nama asli server)"
    print("\n=== PREVIEW TEMPLATE ===")
    print(f"Folder : {render_name_template(folder, values)}")
    print(
        "File   : "
        + (
            render_name_template(file_template, values)
            if SETTINGS.get("file_template")
            else file_template
        )
    )
    print(
        "\n[i] Placeholder: {anime} {title} {episode} {ep} {season} "
        "{quality} {source} {format} {ext}"
    )
    print("[i] Contoh padding episode: {ep:02d} -> 05")
    print("[i] Template file kosong = pakai nama asli dari server.")


def open_folder(folder_path):
    os.makedirs(folder_path, exist_ok=True)
    abs_path = os.path.abspath(folder_path)

    print("\nFolder download:")
    print(abs_path)

    try:
        if os.name == "nt":
            os.startfile(abs_path)
        elif sys.platform == "darwin":
            os.system(f'open "{abs_path}"')
        elif IS_TERMUX and shutil.which("termux-open"):
            os.system(f'termux-open "{abs_path}"')
        elif shutil.which("xdg-open"):
            os.system(f'xdg-open "{abs_path}"')
        else:
            print("[i] Buka manual folder di atas melalui file manager.")
    except Exception:
        print("[i] Gagal membuka otomatis. Folder berada di:", abs_path)


# ============ LOG AKTIVITAS ============

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_LOG_EVENT_RE = re.compile(
    r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] \[[A-Z]+\] "
)
_LOG_LOCK = threading.Lock()
_LOG_STATE = {"ready": False, "paused": 0, "buffer": ""}


def _log_timestamp():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _ensure_log_dir():
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        return True
    except OSError:
        return False


def _write_log_text(text):
    """Tulis teks ke file log; tidak pernah melempar error."""
    if not text or not _ensure_log_dir():
        return
    try:
        with open(LOG_FILE, "a", encoding="utf-8", errors="replace") as file:
            file.write(text)
    except OSError:
        pass


def _write_timestamped_lines_locked(lines):
    if not lines:
        return
    stamp = _log_timestamp()
    payload = "".join(f"[{stamp}] {line}\n" for line in lines)
    _write_log_text(payload)


def _flush_log_buffer_locked():
    text = _LOG_STATE["buffer"]
    if text:
        _LOG_STATE["buffer"] = ""
        _write_timestamped_lines_locked([text])


def flush_log_buffer():
    with _LOG_LOCK:
        _flush_log_buffer_locked()


def log_event(category, message):
    """Tulis satu entri log terstruktur (aman dari error)."""
    try:
        message = str(message).replace("\r", " ")
        if "\n" in message:
            message = message.replace("\n", "\n    ")
        line = f"[{_log_timestamp()}] [{category}] {message}\n"
    except Exception:
        return

    with _LOG_LOCK:
        _write_log_text(line)


class _TeeStream:
    """Salin output konsol ke log tanpa mengganggu tampilan terminal."""

    def __init__(self, stream):
        self.stream = stream

    def write(self, text):
        try:
            self.stream.write(text)
        except Exception:
            pass
        try:
            self._capture(text)
        except Exception:
            pass
        return len(text) if isinstance(text, str) else 0

    def _capture(self, text):
        if not isinstance(text, str) or not text:
            return
        if _LOG_STATE["paused"] > 0:
            return
        # Baris progress bar (tqdm) memakai \r dan berubah cepat;
        # jangan dimasukkan supaya log tidak membengkak. Teks dengan
        # \r\n (Windows) tetap dicatat sebagai baris biasa.
        if "\r" in text:
            if "\n" not in text:
                return
            text = text.replace("\r\n", "\n").replace("\r", "")
        text = _ANSI_ESCAPE_RE.sub("", text)
        if not text:
            return

        with _LOG_LOCK:
            _LOG_STATE["buffer"] += text
            if "\n" not in _LOG_STATE["buffer"]:
                if len(_LOG_STATE["buffer"]) > 16384:
                    _flush_log_buffer_locked()
                return

            parts = _LOG_STATE["buffer"].split("\n")
            _LOG_STATE["buffer"] = parts.pop()
            _write_timestamped_lines_locked(parts)

    def flush(self):
        try:
            self.stream.flush()
        except Exception:
            pass

    def isatty(self):
        try:
            return self.stream.isatty()
        except Exception:
            return False

    def fileno(self):
        return self.stream.fileno()

    def __getattr__(self, name):
        return getattr(self.stream, name)


def rotate_log_file():
    """Putar log lama jika melebihi batas ukuran."""
    try:
        if not os.path.exists(LOG_FILE):
            return
        if os.path.getsize(LOG_FILE) < LOG_MAX_BYTES:
            return

        os.makedirs(LOG_DIR, exist_ok=True)
        oldest = f"{LOG_FILE}.{LOG_BACKUPS}"
        if os.path.exists(oldest):
            os.remove(oldest)

        for index in range(LOG_BACKUPS - 1, 0, -1):
            source = f"{LOG_FILE}.{index}"
            target = f"{LOG_FILE}.{index + 1}"
            if os.path.exists(source):
                os.replace(source, target)
        os.replace(LOG_FILE, f"{LOG_FILE}.1")
    except OSError:
        pass


def setup_logging():
    """Pasang pencatat log (idempotent)."""
    if _LOG_STATE["ready"]:
        return

    _LOG_STATE["ready"] = True
    _ensure_log_dir()
    rotate_log_file()

    if not isinstance(sys.stdout, _TeeStream):
        sys.stdout = _TeeStream(sys.stdout)
    if not isinstance(sys.stderr, _TeeStream):
        sys.stderr = _TeeStream(sys.stderr)

    atexit.register(shutdown_logging)
    log_event(
        "SESSION",
        f"Mulai {APP_NAME} v{VERSION} | Python {sys.version.split()[0]} "
        f"| Termux={IS_TERMUX}",
    )


def shutdown_logging():
    try:
        flush_log_buffer()
        log_event("SESSION", "Aplikasi ditutup")
        rotate_log_file()
    except Exception:
        pass


def pause_logging():
    _LOG_STATE["paused"] += 1


def resume_logging():
    if _LOG_STATE["paused"] > 0:
        _LOG_STATE["paused"] -= 1


def read_log_lines():
    if not os.path.exists(LOG_FILE):
        return []
    try:
        with open(
            LOG_FILE, "r", encoding="utf-8", errors="replace"
        ) as file:
            return file.read().splitlines()
    except OSError:
        return []


def log_file_size():
    try:
        return os.path.getsize(LOG_FILE)
    except OSError:
        return 0


def file_timestamp_slug():
    return time.strftime("%Y%m%d-%H%M%S")


def default_export_path(prefix, extension):
    return os.path.join(
        os.getcwd(), f"{prefix}-{file_timestamp_slug()}.{extension}"
    )


def ask_export_path(label, default_path):
    print(f"[i] Default: {default_path}")
    value = input(f"{label} (Enter = default): ").strip()
    if not value:
        value = default_path
    value = value.strip('"').strip("'").strip()
    value = os.path.abspath(os.path.expanduser(os.path.expandvars(value)))
    if os.path.isdir(value):
        value = os.path.join(value, os.path.basename(default_path))
    return value


def confirm_overwrite(path):
    if not os.path.exists(path):
        return True
    if ANDROID:
        # Aplikasi memilih nama file sendiri lewat SAF; jangan menimpa
        # data tanpa persetujuan dan jangan menunggu input().
        return False
    answer = input(
        f"[!] File sudah ada:\n    {path}\nTimpa file ini? [y/N]: "
    ).strip().lower()
    return answer in ("y", "ya", "yes")


def write_export_text(path, lines):
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            for line in lines:
                file.write(str(line) + "\n")
        return True
    except OSError as err:
        print(f"\n[!] Gagal menulis file export: {err}")
        return False


def print_log_slice(lines, start, count):
    end = min(start + count, len(lines))
    for index in range(start, end):
        print(f"{index + 1:6d}  {lines[index]}")
    return end


def collect_log_files(include_archives=False):
    """Daftar file log dari yang paling lama ke yang terbaru."""
    files = []

    for index in range(LOG_BACKUPS, 0, -1):
        path = f"{LOG_FILE}.{index}"
        if os.path.exists(path):
            files.append(path)

    if include_archives and os.path.isdir(LOG_DIR):
        try:
            archives = sorted(
                os.path.join(LOG_DIR, name)
                for name in os.listdir(LOG_DIR)
                if name.startswith("arsip-") and name.endswith(".log")
            )
        except OSError:
            archives = []
        files.extend(archives)

    if os.path.exists(LOG_FILE):
        files.append(LOG_FILE)
    return files


def collect_log_lines(include_archives=False, events_only=False):
    """Gabungkan isi log; beri penanda nama file kalau lebih dari satu."""
    files = collect_log_files(include_archives)
    lines = []

    for path in files:
        try:
            with open(
                path, "r", encoding="utf-8", errors="replace"
            ) as file:
                content = file.read().splitlines()
        except OSError:
            continue

        if events_only:
            filtered = []
            lanjutan = False
            for line in content:
                if _LOG_EVENT_RE.match(line):
                    filtered.append(line)
                    lanjutan = True
                elif lanjutan and line.startswith("    "):
                    # Baris lanjutan dari event multi-baris.
                    filtered.append(line)
                else:
                    lanjutan = False
            content = filtered

        if len(files) > 1:
            if lines:
                lines.append("")
            lines.append(f"===== {os.path.basename(path)} =====")
        lines.extend(content)

    return lines


def export_log_file(
    path=None,
    interactive=True,
    include_archives=False,
    events_only=False,
):
    """Export log aktivitas (opsional termasuk arsip) ke file teks."""
    flush_log_buffer()
    lines = collect_log_lines(include_archives, events_only)
    if not lines:
        print("\n[!] Belum ada log untuk diekspor.")
        return False

    if path is None:
        default = default_export_path("kurama-log", "txt")
        path = ask_export_path("Lokasi file export log", default)
        if interactive and not confirm_overwrite(path):
            print("[i] Export dibatalkan.")
            return False
    else:
        path = os.path.abspath(os.path.expanduser(str(path)))
        if os.path.isdir(path):
            path = os.path.join(
                path, f"kurama-log-{file_timestamp_slug()}.txt"
            )

    if not write_export_text(path, lines):
        return False

    size = os.path.getsize(path)
    jumlah_file = len(collect_log_files(include_archives))
    print(f"\n[✓] Log diekspor: {path}")
    print(
        f"[i] {len(lines)} baris dari {jumlah_file} file · "
        f"{format_size(size)}"
    )
    log_event("LOG", f"Export log: {path} ({len(lines)} baris)")
    return True


def _prune_log_archives(keep=10):
    """Batasi jumlah file arsip log agar folder tidak terus membengkak."""
    try:
        names = sorted(
            name
            for name in os.listdir(LOG_DIR)
            if name.startswith("arsip-") and name.endswith(".log")
        )
    except OSError:
        return

    for name in names[:-keep] if keep > 0 else names:
        try:
            os.remove(os.path.join(LOG_DIR, name))
        except OSError:
            pass


def clear_activity_log(interactive=True):
    """Kosongkan log aktif; isi lama disimpan sebagai arsip."""
    flush_log_buffer()
    if not os.path.exists(LOG_FILE):
        print("\n[i] Log sudah kosong.")
        return False

    if interactive:
        answer = input(
            "\nHapus log aktivitas sekarang? [y/N]: "
        ).strip().lower()
        if answer not in ("y", "ya", "yes"):
            print("[i] Dibatalkan.")
            return False

    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        archive = os.path.join(
            LOG_DIR, f"arsip-{file_timestamp_slug()}.log"
        )
        counter = 1
        while os.path.exists(archive):
            archive = os.path.join(
                LOG_DIR,
                f"arsip-{file_timestamp_slug()}-{counter}.log",
            )
            counter += 1
        os.replace(LOG_FILE, archive)
        _prune_log_archives(keep=10)
    except OSError as err:
        print(f"\n[!] Gagal membersihkan log: {err}")
        return False

    print(f"\n[✓] Log dibersihkan. Arsip: {archive}")
    log_event("LOG", f"Log dibersihkan; arsip: {archive}")
    return True


def view_log_tail(count=100):
    lines = read_log_lines()
    if not lines:
        print("\n[i] Belum ada log aktivitas.")
        return

    count = max(1, count)
    start = max(0, len(lines) - count)
    print(
        f"\n[i] Menampilkan {len(lines) - start} baris terakhir "
        f"dari {len(lines)} baris:\n"
    )
    pause_logging()
    try:
        print_log_slice(lines, start, len(lines) - start)
    finally:
        resume_logging()


def view_log_pages(lines):
    if not lines:
        print("\n[i] Belum ada log aktivitas.")
        return

    page_size = 60
    position = 0
    pause_logging()
    try:
        while position < len(lines):
            end = min(position + page_size, len(lines))
            print(f"\n[i] Baris {position + 1}-{end} dari {len(lines)}")
            position = print_log_slice(lines, position, page_size)
            if position >= len(lines):
                break
            answer = input("\nEnter = lanjut, q = keluar: ").strip().lower()
            if answer in ("q", "quit"):
                break
    finally:
        resume_logging()


def view_log_all():
    view_log_pages(read_log_lines())


def view_log_events():
    lines = collect_log_lines(events_only=True)
    if not lines:
        print("\n[i] Belum ada event download/langganan di log.")
        return
    print(f"\n[i] {len(lines)} event penting (download/langganan):")
    view_log_pages(lines)


def search_log():
    keyword = input("Kata kunci pencarian: ").strip()
    if not keyword:
        return

    lines = read_log_lines()
    matches = [
        (index + 1, line)
        for index, line in enumerate(lines)
        if keyword.lower() in line.lower()
    ]

    if not matches:
        print(f"\n[i] Tidak ada baris yang cocok dengan '{keyword}'.")
        return

    print(f"\n[+] {len(matches)} baris cocok dengan '{keyword}':\n")
    pause_logging()
    try:
        for number, line in matches[:200]:
            print(f"{number:6d}  {line}")
        if len(matches) > 200:
            print(
                f"\n[i] ... {len(matches) - 200} hasil lain tidak "
                "ditampilkan (export tetap berisi semua hasil)."
            )
    finally:
        resume_logging()

    answer = input("\nExport hasil pencarian? [y/N]: ").strip().lower()
    if answer not in ("y", "ya", "yes"):
        return

    default = default_export_path(
        f"kurama-log-{safe_filename(keyword)}", "txt"
    )
    path = ask_export_path("Lokasi file hasil pencarian", default)
    if not confirm_overwrite(path):
        print("[i] Export dibatalkan.")
        return
    if write_export_text(path, [line for _number, line in matches]):
        print(f"\n[✓] {len(matches)} baris diekspor: {path}")
        log_event(
            "LOG", f"Export hasil pencarian '{keyword}': {path}"
        )


def handle_logs():
    while True:
        clear_screen()
        banner()
        size = log_file_size()
        lines = read_log_lines()
        all_log_files = collect_log_files(True)
        archive_count = len(all_log_files) - (
            1 if LOG_FILE in all_log_files else 0
        )
        print("\n=== LOG AKTIVITAS ===")
        print(f"[i] File   : {LOG_FILE}")
        print(f"[i] Ukuran : {format_size(size)} ({len(lines)} baris)")
        print(f"[i] Arsip  : {archive_count} file (bisa ikut diexport)")
        print("\n1. Lihat 100 baris terakhir")
        print("2. Lihat semua log (per halaman)")
        print("3. Lihat event penting (download/langganan)")
        print("4. Cari kata kunci")
        print("5. Export log")
        print("6. Bersihkan log")
        print("7. Kembali")

        choice = input("\nPilih menu: ").strip()

        if choice == "1":
            jumlah = input("Jumlah baris [100]: ").strip()
            count = int(jumlah) if jumlah.isdigit() else 100
            view_log_tail(count)
            input("\nTekan Enter untuk kembali...")
        elif choice == "2":
            view_log_all()
            input("\nTekan Enter untuk kembali...")
        elif choice == "3":
            view_log_events()
            input("\nTekan Enter untuk kembali...")
        elif choice == "4":
            search_log()
            input("\nTekan Enter untuk kembali...")
        elif choice == "5":
            print("\n1. Log aktif saja")
            print("2. Semua log (aktif + rotasi + arsip)")
            print("3. Event penting saja")
            pilih = input("Pilih [1]: ").strip() or "1"
            if pilih == "2":
                export_log_file(include_archives=True)
            elif pilih == "3":
                export_log_file(events_only=True)
            else:
                export_log_file()
            input("\nTekan Enter untuk kembali...")
        elif choice == "6":
            clear_activity_log()
            input("\nTekan Enter untuk kembali...")
        elif choice == "7":
            break
        else:
            print("\n[!] Menu tidak tersedia.")
            input("\nTekan Enter untuk kembali...")


# ============ EKSTRAKTOR HALAMAN EPISODE ============


def clean_text(text):
    return " ".join((text or "").split())


def tag_label(tag):
    label = clean_text(tag.get_text(" ", strip=True))
    if label:
        return label
    for attr in ("title", "aria-label", "data-label", "value"):
        val = tag.get(attr)
        if isinstance(val, str) and val.strip():
            return clean_text(val)
    return ""


def describe_tag(tag):
    attrs = {}
    for key, val in tag.attrs.items():
        attrs[key] = " ".join(val) if isinstance(val, list) else val
    return f"<{tag.name} {attrs}>"


def is_social_url(url):
    host = urlparse(url).netloc.lower()
    return any(host == d or host.endswith("." + d) for d in SOCIAL_DOMAINS)


def is_usable_url(url, episode_url):
    if not url.startswith(("http://", "https://")):
        return False
    if url.rstrip("/") == episode_url.rstrip("/"):
        return False
    if is_social_url(url):
        return False
    return True


def urls_from_attr(attr, value, base_url):
    if isinstance(value, list):
        value = " ".join(value)
    if not isinstance(value, str):
        return []

    value = value.strip()
    if not value or attr in ("class", "style", "id"):
        return []

    if value.startswith(("http://", "https://", "//")):
        return [urljoin(base_url, value)]

    # URL yang terselip di onclick / atribut lain, misal window.open('https://...')
    inline = [urljoin(base_url, u) for u in URL_IN_TEXT_RE.findall(value)]
    if inline:
        return inline

    if attr in LINK_ATTRS and not value.startswith(
        ("#", "javascript:", "mailto:", "tel:")
    ):
        return [urljoin(base_url, value)]

    return []


def collect_urls(tag, base_url):
    """Kumpulkan URL dari tag itu sendiri, anak-anaknya, dan <a> pembungkusnya."""
    nodes = [tag]
    parent_a = tag.find_parent("a")
    if parent_a is not None:
        nodes.append(parent_a)
    nodes.extend(tag.find_all(True))

    urls = []
    for node in nodes:
        for attr, value in node.attrs.items():
            for url in urls_from_attr(attr, value, base_url):
                url = url.rstrip(",;")
                if url not in urls:
                    urls.append(url)
    return urls


def fetch_episode_html(episode_url, session=None):
    http = session or requests
    url = adapt_site_url(episode_url)
    headers = dict(BASE_HEADERS)
    headers["Referer"] = url

    try:
        resp = http.get(url, headers=headers, timeout=(15, 30))
        resp.raise_for_status()
        return resp.text
    except requests.exceptions.RequestException:
        # Domain bisa berubah: cari domain aktif lalu coba sekali lagi.
        base = resolve_site_base(force=True)
        alt_url = adapt_site_url(episode_url, base=base)
        if alt_url == url:
            raise
        headers["Referer"] = alt_url
        resp = http.get(alt_url, headers=headers, timeout=(15, 30))
        resp.raise_for_status()
        return resp.text


def fetch_kurama_env(session, episode_url, html):
    """Ambil nama file JS (data-kk) dan konfigurasi process.env situs."""
    soup = BeautifulSoup(html, "html.parser")

    app_node = soup.find("input", {"id": "appUrl"})
    parsed = urlparse(episode_url)
    app_url = (app_node.get("value") or "").strip() if app_node else ""
    if not app_url:
        app_url = f"{parsed.scheme}://{parsed.netloc}"
    app_url = app_url.rstrip("/")

    kk_node = soup.find(attrs={"data-kk": True})
    kk = clean_text(kk_node.get("data-kk", "")) if kk_node else ""

    env = dict(KURAMA_ENV_DEFAULTS)
    if not kk:
        return app_url, env, kk

    env_url = f"{app_url}/assets/js/{kk}.js"
    headers = dict(BASE_HEADERS)
    headers["Referer"] = episode_url

    try:
        resp = session.get(env_url, headers=headers, timeout=(15, 30))
        if resp.ok:
            for key in KURAMA_ENV_KEYS:
                match = re.search(
                    rf"{re.escape(key)}\s*:\s*['\"]([^'\"]+)['\"]",
                    resp.text,
                )
                if match:
                    env[key] = match.group(1)
    except requests.exceptions.RequestException:
        pass

    return app_url, env, kk


def fetch_kurama_access_token(session, app_url, env, episode_url):
    """Minta token halaman dari endpoint auth (header X-Fuck-ID)."""
    prefix = env.get("MIX_PREFIX_AUTH_ROUTE_PARAM", "")
    route = env.get("MIX_AUTH_ROUTE_PARAM", "")
    if not route:
        return None

    token_url = f"{app_url}/{prefix}{route}"
    headers = dict(BASE_HEADERS)
    headers.update(
        {
            "Referer": episode_url,
            "X-Fuck-ID": (
                f"{env.get('MIX_AUTH_KEY', '')}:"
                f"{env.get('MIX_AUTH_TOKEN', '')}"
            ),
            "X-Request-ID": "".join(
                random.choices(string.ascii_letters + string.digits, k=6)
            ),
            "X-Request-Index": "0",
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "text/plain, */*; q=0.01",
        }
    )

    resp = session.get(token_url, headers=headers, timeout=(15, 30))
    resp.raise_for_status()

    token = resp.text.strip()
    return token or None


def fetch_dynamic_download_html(session, episode_url, initial_html):
    """Muat ulang halaman dengan token agar bagian tautan unduhan terisi."""
    emit("[i] Tautan belum ada di HTML awal. Mengikuti alur token situs...")

    soup = BeautifulSoup(initial_html, "html.parser")
    app_url, env, kk = fetch_kurama_env(session, episode_url, initial_html)

    if kk:
        emit(f"[i] Kunci halaman (data-kk): {kk}")
    else:
        emit("[!] Atribut data-kk tidak ditemukan; memakai konfigurasi cadangan.")

    token = fetch_kurama_access_token(session, app_url, env, episode_url)
    if not token:
        emit("[!] Gagal mendapatkan token akses halaman.")
        return None

    # check-episode/check-batch menentukan nomor halaman yang diminta JS.
    page = 1
    check_node = soup.find("input", {"id": "checkEp"}) or soup.find(
        "input", {"id": "checkBatch"}
    )
    check_url = (check_node.get("value") or "").strip() if check_node else ""

    if check_url:
        csrf_node = soup.find("meta", attrs={"name": "csrf-token"})
        check_headers = dict(BASE_HEADERS)
        check_headers.update(
            {
                "Referer": episode_url,
                "X-Requested-With": "XMLHttpRequest",
                "Accept": "application/json, text/javascript, */*; q=0.01",
            }
        )
        if csrf_node and csrf_node.get("content"):
            check_headers["X-CSRF-TOKEN"] = csrf_node["content"]

        try:
            check_resp = session.get(
                check_url,
                headers=check_headers,
                timeout=(15, 30),
            )
            if check_resp.ok:
                data = check_resp.json()
                if isinstance(data, str) and data.strip().isdigit():
                    page = int(data.strip())
                elif isinstance(data, int):
                    page = data
        except (ValueError, requests.exceptions.RequestException):
            pass

    params = {
        env["MIX_PAGE_TOKEN_KEY"]: token,
        env["MIX_STREAM_SERVER_KEY"]: KURAMA_STREAM_SERVER,
        "page": page,
    }
    # jQuery .load() mengirim data ini sebagai form POST, bukan header.
    payload = {
        "authorization": KURAMA_LOAD_AUTH,
        "data": "",
    }
    headers = dict(BASE_HEADERS)
    headers.update(
        {
            "Referer": episode_url,
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "text/html, */*; q=0.01",
        }
    )

    emit("[+] Meminta halaman tautan unduhan (POST + token)...")
    resp = session.post(
        episode_url,
        params=params,
        data=payload,
        headers=headers,
        timeout=(15, 60),
    )
    resp.raise_for_status()
    return resp.text


def parse_links_from_html(html, episode_url):
    """Baca tombol mirror dari HTML (halaman awal maupun hasil token)."""
    soup = BeautifulSoup(html, "html.parser")

    # Batasi ke bagian tautan unduhan supaya tombol server streaming,
    # sosial media, dan link navigasi tidak ikut terbaca.
    scope = (
        soup.find(id="downloadLinkSection")
        or soup.find(class_="anime_episode_links")
        or soup
    )

    found = []
    seen = set()

    def add(label, url, quality, info=""):
        key = (quality, url) if url else (quality, label, "nourl")
        if key in seen:
            return
        seen.add(key)
        found.append(
            {
                "label": label or "Link Tanpa Label",
                "url": url,
                "quality": quality,
                "info": info,
            }
        )

    # --- Tahap 1: tombol mirror (Extra 1, kDrive, MEGA, ...) per kualitas ---
    skip_names = {"html", "head", "body", "script", "style", "meta", "link", "title"}
    handled = set()

    for tag in scope.find_all(True):
        if tag.name in skip_names:
            continue
        if any(id(parent) in handled for parent in tag.parents):
            continue

        label = tag_label(tag)
        if not label or len(label) > 30 or not HOST_LABEL_RE.match(label):
            continue

        # Lewati pembungkus yang berisi beberapa tombol (misal <div> berisi
        # Extra 1 + kDrive + MEGA); tombolnya diproses satu per satu.
        child_labels = {
            tag_label(child)
            for child in tag.find_all(True)
            if HOST_LABEL_RE.match(tag_label(child))
        }
        if len(child_labels) >= 2:
            continue

        handled.add(id(tag))

        quality_node = tag.find_previous(string=QUALITY_RE)
        quality = clean_text(str(quality_node)) if quality_node else "Tanpa kualitas"

        urls = [u for u in collect_urls(tag, episode_url) if is_usable_url(u, episode_url)]
        if urls:
            for url in urls:
                add(label, url, quality)
        else:
            add(label, None, quality, info=describe_tag(tag))

    # --- Tahap 2: pencarian umum (kata kunci / ekstensi media) ---
    known_urls = {item["url"] for item in found if item["url"]}

    for tag in scope.find_all(["a", "button"]):
        raw_href = (
            tag.get("href")
            or tag.get("data-href")
            or tag.get("data-url")
            or tag.get("data-link")
            or ""
        ).strip()

        if not raw_href or raw_href.startswith(("#", "javascript:", "mailto:")):
            continue

        full_url = urljoin(episode_url, raw_href)
        if not is_usable_url(full_url, episode_url) or full_url in known_urls:
            continue

        label = tag_label(tag)
        combined_text = f"{label} {full_url}".lower()
        is_candidate = any(kw in combined_text for kw in MIRROR_KEYWORDS)
        has_media_ext = re.search(
            r"\.(mp4|mkv|webm|avi|m3u8|zip|rar)(\?|$)",
            full_url.lower(),
        )

        if is_candidate or has_media_ext:
            known_urls.add(full_url)
            add(label, full_url, "Lainnya")

    return found


def extract_links_from_episode(episode_url):
    episode_url = adapt_site_url(episode_url)
    emit("\n[+] Mengambil halaman episode...")

    session = requests.Session()
    session.headers.update(BASE_HEADERS)

    try:
        html = fetch_episode_html(episode_url, session=session)
    except requests.exceptions.Timeout:
        emit("[!] Koneksi timeout saat mengambil halaman.")
        return []
    except requests.exceptions.ConnectionError:
        emit("[!] Gagal terhubung ke server.")
        return []
    except requests.exceptions.HTTPError as err:
        emit(f"[!] HTTP Error: {err}")
        return []
    except Exception as err:
        emit(f"[!] Gagal memuat halaman: {err}")
        return []

    links = parse_links_from_html(html, episode_url)
    found_urls = {item["url"] for item in links if item["url"]}

    # Halaman episode biasanya hanya berisi pesan "Terjadi kesalahan..."
    # karena tautan dimuat belakangan lewat JavaScript.
    needs_dynamic = (
        not found_urls
        or "Terjadi kesalahan saat mengambil tautan unduh" in html
        or "Tautan unduh sudah tersedia" in html
    )

    if needs_dynamic:
        dynamic_html = None
        try:
            dynamic_html = fetch_dynamic_download_html(
                session,
                episode_url,
                html,
            )
        except requests.exceptions.Timeout:
            emit("[!] Timeout saat meminta tautan dinamis.")
        except requests.exceptions.ConnectionError:
            emit("[!] Gagal terhubung saat meminta tautan dinamis.")
        except requests.exceptions.HTTPError as err:
            emit(f"[!] HTTP Error saat meminta tautan dinamis: {err}")
        except Exception as err:
            emit(f"[!] Gagal memuat tautan dinamis: {err}")

        if dynamic_html:
            dynamic_links = parse_links_from_html(dynamic_html, episode_url)
            known = {
                (item["quality"], item["url"])
                if item["url"]
                else (item["quality"], item["label"], "nourl")
                for item in links
            }
            added = 0
            for item in dynamic_links:
                key = (
                    (item["quality"], item["url"])
                    if item["url"]
                    else (item["quality"], item["label"], "nourl")
                )
                if key in known:
                    continue
                known.add(key)
                links.append(item)
                added += 1

            if any(item["url"] for item in dynamic_links):
                emit(f"[+] Tautan dinamis berhasil dimuat ({added} tombol baru).")
            else:
                emit("[!] Halaman dinamis tetap tidak memuat tombol unduhan.")
                emit(
                    "[i] Episode baru biasanya butuh ~2 menit sebelum tautan "
                    "tersedia. Coba lagi setelah countdown selesai."
                )
                emit(
                    "[i] Jika tetap gagal, konstanta authorization situs "
                    "mungkin berubah. Set environment variable "
                    "KURAMA_LOAD_AUTH dengan nilai terbaru."
                )

    return links


def is_episode_page_url(url):
    """True untuk URL episode/batch, bukan halaman detail anime."""
    path = urlparse(url).path
    return bool(re.search(r"/(?:episode|batch)/[^/?#]+", path, re.IGNORECASE))


def is_anime_page_url(url):
    path = urlparse(url).path
    return bool(re.match(r"^/anime/\d+(?:/|$)", path, re.IGNORECASE))


def parse_anime_episodes_from_html(html, anime_url):
    """Parse daftar episode dari HTML halaman detail anime."""
    soup = BeautifulSoup(html, "html.parser")
    raw_urls = []

    # Daftar episode Kuramanime ada di atribut data-content (popover),
    # jadi tag <a> di dalamnya tidak ikut diparse sebagai elemen DOM.
    for tag in soup.find_all(True):
        content = tag.get("data-content")
        if not isinstance(content, str):
            continue
        for match in re.finditer(
            r"""href=['"]([^'"]*?/episode/\d+[^'"]*)['"]""",
            content,
            re.IGNORECASE,
        ):
            raw_urls.append(match.group(1))

    # Jaga-jaga kalau suatu saat daftar episode ditulis sebagai <a> biasa.
    for tag in soup.find_all("a", href=True):
        href = tag.get("href", "")
        if EPISODE_PATH_RE.search(href):
            raw_urls.append(href)

    # Fallback: URL episode absolut di mana pun dalam HTML.
    for match in re.finditer(
        r"https?://[^\"'\s<>]+/episode/\d+[^\"'\s<>]*",
        html,
        re.IGNORECASE,
    ):
        raw_urls.append(match.group(0))

    episodes = {}
    for raw_url in raw_urls:
        full_url = urljoin(anime_url, raw_url.strip().strip("'\""))
        full_url = full_url.split("#", 1)[0]
        match = EPISODE_PATH_RE.search(urlparse(full_url).path)
        if not match:
            continue
        number = int(match.group(1))
        episodes.setdefault(number, full_url)

    return sorted(episodes.items())


def extract_anime_title(html):
    """Ambil judul anime dari halaman detail."""
    soup = BeautifulSoup(html, "html.parser")

    node = soup.select_one(".anime__details__title h3")
    if node is not None:
        title = clean_text(node.get_text(" ", strip=True))
        if title:
            return title

    meta = soup.find("meta", property="og:title")
    if meta and meta.get("content"):
        title = clean_text(meta["content"])
        return re.sub(r"\s*-\s*Kuramanime\s*$", "", title, flags=re.IGNORECASE)

    return ""


def extract_anime_cover(html, page_url):
    """Ambil URL poster anime; relatif diubah menjadi absolut."""
    soup = BeautifulSoup(html, "html.parser")

    selectors = (
        ".anime__details__pic",
        ".anime__details__pic__mobile",
        ".anime__details__thumb img",
        ".anime__details__poster img",
    )
    for selector in selectors:
        for node in soup.select(selector):
            raw = (
                node.get("data-setbg")
                or node.get("data-bg")
                or node.get("data-src")
                or node.get("src")
            )
            if isinstance(raw, str) and raw.strip():
                return urljoin(page_url, raw.strip())

    meta = soup.find("meta", property="og:image")
    if meta and meta.get("content"):
        raw = str(meta["content"]).strip()
        if raw:
            return urljoin(page_url, raw)
    return ""


def get_page_number(url):
    match = re.search(r"[?&]page=(\d+)", url or "")
    return int(match.group(1)) if match else 1


def parse_episode_page_links(html, page_url):
    """Ambil link navigasi halaman daftar episode (prev/next)."""
    soup = BeautifulSoup(html, "html.parser")
    node = soup.find(id="episodeLists")
    content = node.get("data-content", "") if node else ""
    if not isinstance(content, str) or not content:
        return []

    fragment = BeautifulSoup(content, "html.parser")
    links = []
    for tag in fragment.select("a.page__link__episode"):
        href = tag.get("href")
        if href:
            links.append(urljoin(page_url, href))
    return links


def collect_anime_episodes(
    anime_url,
    session,
    first_html=None,
    max_pages=100,
):
    """Kumpulkan episode dari semua halaman daftar episode."""
    episodes = {}
    visited = set()
    page_url = anime_url
    pages = 0

    while page_url and page_url not in visited and pages < max_pages:
        visited.add(page_url)

        if pages == 0 and first_html is not None:
            html = first_html
        else:
            try:
                html = fetch_episode_html(page_url, session=session)
            except requests.exceptions.Timeout:
                if pages == 0:
                    emit("[!] Koneksi timeout saat mengambil halaman anime.")
                    return []
                emit("[!] Timeout saat memuat halaman episode berikutnya.")
                break
            except requests.exceptions.ConnectionError:
                if pages == 0:
                    emit("[!] Gagal terhubung ke server.")
                    return []
                emit("[!] Gagal terhubung saat memuat halaman episode berikutnya.")
                break
            except requests.exceptions.HTTPError as err:
                if pages == 0:
                    emit(f"[!] HTTP Error: {err}")
                    return []
                emit(f"[!] HTTP Error saat memuat halaman episode berikutnya: {err}")
                break
            except Exception as err:
                if pages == 0:
                    emit(f"[!] Gagal memuat halaman anime: {err}")
                    return []
                emit(f"[!] Gagal memuat halaman episode berikutnya: {err}")
                break

        for number, url in parse_anime_episodes_from_html(html, anime_url):
            episodes.setdefault(number, url)

        pages += 1
        current_page = get_page_number(page_url)
        next_url = None
        for link in parse_episode_page_links(html, page_url):
            if get_page_number(link) > current_page:
                next_url = link
                break
        page_url = next_url

    if pages > 1:
        emit(f"[i] {pages} halaman daftar episode dimuat.")

    if page_url and pages >= max_pages:
        emit(
            f"[!] Batas {max_pages} halaman tercapai; "
            "daftar episode mungkin belum lengkap."
        )

    return sorted(episodes.items())


def fetch_anime_episodes(anime_url, max_pages=100):
    """Ambil daftar URL episode dari seluruh halaman detail anime."""
    anime_url = adapt_site_url(anime_url)
    emit("\n[+] Mengambil daftar episode dari halaman anime...")

    session = requests.Session()
    session.headers.update(BASE_HEADERS)
    try:
        return collect_anime_episodes(anime_url, session, max_pages=max_pages)
    finally:
        session.close()


def fetch_anime_title_for_url(url):
    """Ambil judul anime dari URL episode/anime (untuk nama folder)."""
    parsed = urlparse(url)
    match = re.match(
        r"^(/anime/\d+)(?:/([^/]+))?", parsed.path, re.IGNORECASE
    )
    if not match:
        return ""

    anime_path = match.group(1)
    if match.group(2):
        anime_path += f"/{match.group(2)}"
    anime_url = adapt_site_url(
        f"{parsed.scheme}://{parsed.netloc}{anime_path}"
    )

    session = requests.Session()
    session.headers.update(BASE_HEADERS)
    try:
        html = fetch_episode_html(anime_url, session=session)
    except Exception:
        return ""
    finally:
        session.close()

    return extract_anime_title(html)


def fetch_anime_info(anime_url):
    """Ambil judul + seluruh daftar episode halaman anime."""
    anime_url = adapt_site_url(anime_url)
    emit("\n[+] Mengambil info anime...")

    with requests.Session() as session:
        session.headers.update(BASE_HEADERS)

        try:
            html = fetch_episode_html(anime_url, session=session)
        except requests.exceptions.Timeout:
            emit("[!] Koneksi timeout saat mengambil halaman anime.")
            return None
        except requests.exceptions.ConnectionError:
            emit("[!] Gagal terhubung ke server.")
            return None
        except requests.exceptions.HTTPError as err:
            emit(f"[!] HTTP Error: {err}")
            return None
        except Exception as err:
            emit(f"[!] Gagal memuat halaman anime: {err}")
            return None

        title = extract_anime_title(html) or anime_url
        cover = extract_anime_cover(html, anime_url)
        episodes = collect_anime_episodes(anime_url, session, first_html=html)

        path = urlparse(anime_url).path
        match = re.search(r"/anime/(\d+)", path, re.IGNORECASE)

        return {
            "anime_id": match.group(1) if match else "",
            "title": title,
            "url": anime_url,
            "cover": cover,
            "episodes": episodes,
        }


def site_candidates():
    """Kandidat alamat situs: config, env, redirector resmi, lalu data lama."""
    urls = []

    def add(url):
        url = (url or "").strip().rstrip("/")
        if url.startswith(("http://", "https://")) and url not in urls:
            urls.append(url)

    add(SETTINGS.get("site_url", ""))
    add(os.environ.get("KURAMA_DL_SITE", ""))
    for seed in SITE_SEEDS:
        add(seed)
    add(DEFAULT_SITE_URL)

    for sub in load_subscriptions().values():
        parsed = urlparse(sub.get("url", ""))
        if parsed.scheme in ("http", "https") and parsed.netloc:
            add(f"{parsed.scheme}://{parsed.netloc}")

    for entry in load_history().values():
        parsed = urlparse(entry.get("url", ""))
        if parsed.scheme in ("http", "https") and parsed.netloc:
            add(f"{parsed.scheme}://{parsed.netloc}")

    return urls


def probe_site_base(base):
    """Ikuti redirect satu kandidat dan verifikasi halaman Kuramanime."""
    try:
        resp = requests.get(
            base,
            headers=dict(BASE_HEADERS),
            timeout=(4, 8),
            allow_redirects=True,
        )
        resp.raise_for_status()
    except requests.exceptions.RequestException:
        return ""

    low = (resp.text or "").lower()
    if "just a moment" in low or "cf-chl" in low:
        return ""
    if "kuramanime" not in low:
        return ""

    parsed = urlparse(resp.url)
    if (
        parsed.scheme in ("http", "https")
        and "kuramanime" in parsed.netloc.lower()
    ):
        return f"{parsed.scheme}://{parsed.netloc}"
    return ""


def discover_site_from_hubs():
    """Cari redirector baru dari halaman tautan resmi (tanpa hardcode)."""
    soup = None
    for hub in SITE_HUBS:
        try:
            resp = requests.get(
                hub,
                headers=dict(BASE_HEADERS),
                timeout=(4, 8),
            )
            resp.raise_for_status()
        except requests.exceptions.RequestException:
            continue

        soup = BeautifulSoup(resp.text, "html.parser")
        seen = set()
        for link in soup.find_all("a", href=True):
            url = urljoin(hub, link["href"])
            parsed = urlparse(url)
            host = parsed.netloc.lower()
            if parsed.scheme != "https" or host in seen:
                continue
            if "kuramanime" not in host and "kuramalink" not in host:
                continue
            seen.add(host)
            found = probe_site_base(f"https://{host}")
            if found:
                emit(f"[i] Domain ditemukan lewat hub resmi: {found}")
                return found

    return ""


def scan_versioned_sites():
    """Cadangan terakhir: probe v1..v40 secara paralel, ambil yang aktif."""
    targets = []
    for suffix in SITE_VERSION_SUFFIXES:
        for number in SITE_VERSION_RANGE:
            targets.append(f"https://v{number}.{suffix}")

    pool = ThreadPoolExecutor(max_workers=8)
    try:
        futures = [pool.submit(probe_site_base, base) for base in targets]
        for future in as_completed(futures):
            found = future.result()
            if found:
                emit(f"[i] Domain aktif ditemukan lewat pemindaian versi: {found}")
                return found
    except Exception as error:
        emit(f"[!] Pemindaian domain versi gagal: {error}")
    finally:
        # Jangan tunggu probe lain selesai setelah domain ditemukan.
        pool.shutdown(wait=False, cancel_futures=True)

    return ""


def reset_site_cache():
    """Paksa pencarian domain aktif ulang setelah pengaturan situs berubah."""
    _SITE_BASE_CACHE.update(url="", time=0.0)


def resolve_site_base(force=False):
    """Temukan domain aktif; simpan supaya pemakaian berikutnya cepat.

    Pemeriksaan langganan bisa berjalan paralel. Cache diperiksa dua kali
    di dalam lock agar beberapa thread tidak memindai domain bersamaan.
    """
    now = time.time()
    cached = _SITE_BASE_CACHE["url"]
    if (
        not force
        and cached
        and now - _SITE_BASE_CACHE["time"] < SITE_BASE_TTL
    ):
        return cached

    with _SITE_BASE_LOCK:
        now = time.time()
        cached = _SITE_BASE_CACHE["url"]
        if (
            not force
            and cached
            and now - _SITE_BASE_CACHE["time"] < SITE_BASE_TTL
        ):
            return cached
        return _resolve_site_base_locked(force)


def _resolve_site_base_locked(force=False):
    now = time.time()
    cached = _SITE_BASE_CACHE["url"]
    for base in site_candidates():
        found = probe_site_base(base)
        if not found:
            continue

        _SITE_BASE_CACHE.update(url=found, time=now)
        if SETTINGS.get("site_url") != found:
            SETTINGS["site_url"] = found
            save_settings(SETTINGS)
        return found

    found = discover_site_from_hubs() or scan_versioned_sites()
    if found:
        _SITE_BASE_CACHE.update(url=found, time=now)
        if SETTINGS.get("site_url") != found:
            SETTINGS["site_url"] = found
            save_settings(SETTINGS)
        return found

    emit("[!] Tidak ada domain Kuramanime yang bisa dihubungi.")
    return cached or DEFAULT_SITE_URL


def adapt_site_url(url, base=None):
    """Ganti domain Kuramanime lama dengan domain aktif (path tetap)."""
    parsed = urlparse(url or "")
    if parsed.scheme not in ("http", "https"):
        return url
    if "kuramanime" not in parsed.netloc.lower():
        return url

    target = urlparse(base or resolve_site_base())
    if target.scheme == parsed.scheme and target.netloc == parsed.netloc:
        return url
    return urlunparse(parsed._replace(scheme=target.scheme, netloc=target.netloc))


def guess_site_base():
    """Alamat situs aktif untuk pencarian."""
    return resolve_site_base()


def parse_search_results(html, page_url):
    """Parse kartu hasil pencarian anime (judul + URL + info singkat)."""
    soup = BeautifulSoup(html, "html.parser")
    container = soup.find(id="animeList") or soup

    results = []
    seen = set()

    def add(title, url, meta="", kind="", status=""):
        url = url.split("#", 1)[0]
        if is_episode_page_url(url) or not is_anime_page_url(url):
            return
        if url in seen:
            return
        seen.add(url)
        results.append(
            {
                "title": clean_text(title) or url,
                "url": url,
                "meta": meta,
                "type": kind,
                "status": status,
            }
        )

    # Desktop memakai kartu .product__item, versi mobile memakai
    # .product__sidebar__view__item / .filter__gallery. Semua varian perlu
    # dibaca supaya hasil pencarian tidak cuma menampilkan satu kartu.
    cards = container.select(".product__item")
    if not cards:
        cards = container.select(".product__sidebar__view__item")
    if not cards:
        cards = container.select(".filter__gallery")

    if cards:
        for card in cards:
            # Di versi mobile, <a> membungkus kartu (bukan di dalamnya).
            link = card.find("a", href=True) or card.find_parent(
                "a", href=True
            )
            if not link or not link.get("href"):
                continue

            title_node = card.select_one("h5") or card.select_one(
                ".sidebar-title-h5"
            )
            title = (
                title_node.get_text(" ", strip=True)
                if title_node
                else link.get_text(" ", strip=True)
            )

            meta = []

            def add_meta(value):
                value = clean_text(value or "")
                if value and value not in meta:
                    meta.append(value)

            quality_node = card.select_one(".view")
            if quality_node:
                add_meta(quality_node.get_text(" ", strip=True))

            kinds = []
            for item in card.select(".product__item__text ul li"):
                value = clean_text(item.get_text(" ", strip=True))
                if value:
                    kinds.append(value)
                    add_meta(value)

            status = ""
            status_node = card.select_one(".d-none span")
            if status_node:
                status = clean_text(status_node.get_text(" ", strip=True))
                add_meta(status)

            kind = kinds[0] if kinds else ""
            add(
                title,
                urljoin(page_url, link["href"]),
                " · ".join(meta),
                kind=kind,
                status=status,
            )
        return results

    # Cadangan kalau struktur kartu berubah: ambil tautan anime mana pun.
    for link in container.find_all("a", href=True):
        add(
            link.get_text(" ", strip=True),
            urljoin(page_url, link["href"]),
        )
    return results


class SearchResults(list):
    """Daftar hasil pencarian plus info halaman untuk navigasi."""

    page = 1
    has_next = False


def search_has_next_page(html, page):
    """True kalau halaman hasil punya tautan ke halaman berikutnya."""
    soup = BeautifulSoup(html, "html.parser")
    nav = soup.select_one(".product__pagination") or soup

    for link in nav.find_all("a", href=True):
        query = urlparse(urljoin("https://local/", link["href"])).query
        params = dict(parse_qsl(query))
        if params.get("page") == str(page + 1):
            return True
    return False


def search_anime(keyword, page=1, base_url=None, session=None):
    """Cari anime berdasarkan judul. Return list hasil atau None jika gagal."""
    base = adapt_site_url((base_url or guess_site_base()).rstrip("/"))
    url = f"{base}/anime?{urlencode({'search': keyword, 'page': page})}"

    http = session or requests
    headers = dict(BASE_HEADERS)
    # Versi desktop menampilkan tipe (TV/Movie/ONA/OVA) di kartu, jadi
    # pencarian memakai UA desktop agar filter tipe bisa bekerja.
    headers["User-Agent"] = DESKTOP_UA
    headers["Referer"] = f"{base}/anime"

    try:
        resp = http.get(url, headers=headers, timeout=(15, 30))
        resp.raise_for_status()
    except requests.exceptions.RequestException as err:
        # Domain bisa berubah saat aplikasi berjalan: cari domain aktif
        # lalu ulangi sekali dengan path yang sama.
        active = resolve_site_base(force=True)
        alt_url = adapt_site_url(url, base=active)
        if alt_url == url:
            if isinstance(err, requests.exceptions.Timeout):
                emit("[!] Koneksi timeout saat mencari.")
            elif isinstance(err, requests.exceptions.ConnectionError):
                emit(f"[!] Gagal terhubung ke {base}.")
            else:
                emit(f"[!] HTTP Error saat mencari: {err}")
            return None

        emit(f"[i] Domain berubah; mencoba {urlparse(alt_url).netloc}...")
        try:
            resp = http.get(alt_url, headers=headers, timeout=(15, 30))
            resp.raise_for_status()
        except requests.exceptions.RequestException:
            emit(f"[!] Gagal mencari di {urlparse(alt_url).netloc}.")
            return None

    results = SearchResults(parse_search_results(resp.text, resp.url))
    results.page = page
    results.has_next = search_has_next_page(resp.text, page)
    return results


def diagnose_episode_page(episode_url):
    """Bedah halaman episode: tampilkan HTML asli tombol dan petunjuk JavaScript."""
    episode_url = adapt_site_url(episode_url)
    emit("\n[+] Mengambil halaman untuk diagnosa...")
    headers = dict(BASE_HEADERS)
    headers["Referer"] = episode_url

    try:
        resp = requests.get(episode_url, headers=headers, timeout=(15, 30))
    except Exception as err:
        emit(f"[!] Gagal memuat halaman: {err}")
        return

    html = resp.text

    out_dir = os.path.dirname(DOWNLOAD_DIR) or "."
    out_path = os.path.join(out_dir, "debug_episode.html")
    try:
        os.makedirs(out_dir, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as file:
            file.write(html)
        emit(f"[i] HTML mentah disimpan: {os.path.abspath(out_path)}")
    except OSError as err:
        emit(f"[!] Gagal menyimpan HTML: {err}")

    emit(f"\nStatus      : {resp.status_code}")
    emit(f"URL akhir   : {resp.url}")
    emit(f"Content-Type: {resp.headers.get('Content-Type', '?')}")
    emit(f"Ukuran HTML : {len(html)} karakter")

    low = html.lower()
    if "just a moment" in low or "cf-chl" in low:
        emit("[!] Indikasi halaman tantangan Cloudflare (bukan halaman asli).")

    soup = BeautifulSoup(html, "html.parser")

    label_nodes = soup.find_all(
        string=re.compile(r"^\s*(Extra\s*\d*|kDrive|kTurbo|MEGA)\s*$", re.IGNORECASE)
    )
    emit(f"\nTeks tombol (Extra/kDrive/kTurbo/MEGA) di HTML: {len(label_nodes)}")

    if not label_nodes:
        emit("[!] Tombol tidak ada di HTML awal -> kemungkinan dirender JavaScript.")

    for node in label_nodes[:4]:
        element = node.parent
        emit("\n--- tombol ---")
        emit(str(element)[:300])
        if element.parent is not None:
            emit("parent:", describe_tag(element.parent)[:200])
        emit("URL terdeteksi:", collect_urls(element, episode_url) or "tidak ada")

    metas = []
    for meta in soup.find_all("meta"):
        name = meta.get("name") or meta.get("property") or ""
        if re.search(r"token|csrf|key", name, re.IGNORECASE):
            metas.append(name)
    if metas:
        emit("\nMeta token/csrf:", ", ".join(metas))

    scripts = soup.find_all("script")
    srcs = [s.get("src") for s in scripts if s.get("src")]
    emit(f"\nScript eksternal: {len(srcs)}")
    for src in srcs[:15]:
        emit("  ", urljoin(episode_url, src))

    snippets = []
    pattern = re.compile(r"(kdrive|kturbo|download|ajax|fetch\(|axios|/api/)", re.IGNORECASE)
    for script in scripts:
        code = script.string or script.get_text() or ""
        for match in pattern.finditer(code):
            start = max(0, match.start() - 60)
            snippet = clean_text(code[start : match.end() + 100])
            if snippet not in snippets:
                snippets.append(snippet)
            if len(snippets) >= 6:
                break
        if len(snippets) >= 6:
            break

    if snippets:
        emit("\nCuplikan script inline yang relevan:")
        for snippet in snippets:
            emit("  ...", snippet)

    emit("\n[+] Mencoba memuat tautan dinamis (alur token)...")
    session = requests.Session()
    session.headers.update(BASE_HEADERS)

    try:
        dynamic_html = fetch_dynamic_download_html(session, episode_url, html)
    except Exception as err:
        emit(f"[!] Gagal memuat tautan dinamis: {err}")
        dynamic_html = None

    if dynamic_html:
        dyn_path = os.path.join(out_dir, "debug_episode_dynamic.html")
        try:
            with open(dyn_path, "w", encoding="utf-8") as file:
                file.write(dynamic_html)
            emit(f"[i] HTML dinamis disimpan: {os.path.abspath(dyn_path)}")
        except OSError as err:
            emit(f"[!] Gagal menyimpan HTML dinamis: {err}")

        dynamic_links = parse_links_from_html(dynamic_html, episode_url)
        with_url = [item for item in dynamic_links if item["url"]]
        emit(
            f"[i] Tombol dari halaman dinamis: {len(dynamic_links)} "
            f"({len(with_url)} punya URL)"
        )
        for item in dynamic_links[:10]:
            emit(f"   - [{item['label']}] {item['url'] or '(tanpa URL)'}")
        if len(dynamic_links) > 10:
            emit("   - ...")

    emit("\n[i] Kirim hasil di atas (atau isi debug_episode.html) untuk dianalisis.")


def _extension_from_content_type(content_type):
    content_type = (content_type or "").split(";")[0].strip().lower()
    return {
        "video/x-matroska": ".mkv",
        "video/matroska": ".mkv",
        "application/x-matroska": ".mkv",
        "video/mp4": ".mp4",
        "video/webm": ".webm",
        "video/quicktime": ".mov",
        "application/octet-stream": ".mkv",
    }.get(content_type, ".mkv")


def speed_limit_bytes_per_sec():
    try:
        limit_kb = int(SETTINGS.get("speed_limit_kb", 0))
    except (TypeError, ValueError):
        return 0
    return max(0, limit_kb) * 1024


def download_failure_reason(default="Semua mirror gagal"):
    if _DOWNLOAD_ABORT_REASON:
        return _DOWNLOAD_ABORT_REASON
    if _DOWNLOAD_CANCELLED:
        return "Dibatalkan pengguna"
    return default


def _throttle_download(session_bytes, started, limit_bps):
    if limit_bps <= 0 or session_bytes <= 0:
        return
    expected = session_bytes / limit_bps
    elapsed = time.time() - started
    if expected > elapsed:
        time.sleep(min(expected - elapsed, 2.0))


def verify_media_file(path):
    """Cek opsional dengan ffprobe. Return (ok, pesan) atau None jika lewati."""
    if ANDROID or not SETTINGS.get("verify_media"):
        # Di Android tidak ada ffprobe; verifikasi media dilewati.
        return None
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None

    try:
        result = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type",
                "-of",
                "json",
                path,
            ],
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as err:
        return False, f"ffprobe tidak bisa dijalankan: {err}"

    if result.returncode != 0:
        detail = (result.stderr or "").strip().splitlines()
        return False, detail[-1] if detail else "ffprobe menolak file"

    try:
        data = json.loads(result.stdout or "{}")
    except json.JSONDecodeError:
        return False, "Output ffprobe tidak valid"

    streams = data.get("streams") or []
    has_video = any(
        stream.get("codec_type") == "video" for stream in streams
    )
    if not has_video:
        return False, "Tidak ada stream video"
    try:
        duration = float((data.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0
    if duration <= 0:
        return False, "Durasi media 0 detik"
    return True, f"OK ({duration:.1f} detik)"


# os.path.splitext menganggap ". Stone - 05" (dari "Dr. Stone - 05") sebagai
# ekstensi, sehingga ".mkv" tidak ditambahkan. Karena itu ekstensi dicek
# terhadap daftar ini, bukan sekadar "ada titik".
KNOWN_FILE_EXTENSIONS = frozenset(
    {
        ".mkv", ".mp4", ".m4v", ".webm", ".mov", ".avi", ".ts", ".flv",
        ".wmv", ".mpg", ".mpeg", ".zip", ".rar", ".7z", ".srt", ".ass",
        ".ssa", ".vtt",
    }
)


def _has_file_extension(name, strict=True):
    """strict=True: hanya ekstensi dikenal. strict=False: terima juga
    ekstensi pendek alfanumerik (nama asli dari server, mis. .m2ts)."""
    ext = os.path.splitext(name or "")[1].lower()
    if ext in KNOWN_FILE_EXTENSIONS:
        return True
    return (not strict) and bool(re.fullmatch(r"\.[a-z0-9]{2,5}", ext))


def _choose_filename(source, probe, custom_name):
    if custom_name:
        filename = safe_filename(custom_name)
        strict = True
    else:
        filename = safe_filename(
            source.get("filename") or probe.get("filename") or "anime_video"
        )
        strict = False

    if not _has_file_extension(filename, strict=strict):
        # Utamakan ekstensi asli dari server, baru tebak dari Content-Type.
        ext = ""
        for candidate in (source.get("filename"), probe.get("filename")):
            if not candidate:
                continue
            candidate_ext = os.path.splitext(safe_filename(candidate))[1]
            if candidate_ext.lower() in KNOWN_FILE_EXTENSIONS:
                ext = candidate_ext.lower()
                break
        filename += ext or _extension_from_content_type(
            probe.get("content_type")
        )
    return filename


def _looks_like_error_body(first_bytes, content_type, disposition):
    head = (first_bytes or b"")[:512].lstrip().lower()

    if head.startswith((b"<!doctype", b"<html", b"<?xml")):
        return "Server mengembalikan halaman HTML, bukan file."
    if "text/html" in content_type and head.startswith(b"<"):
        return "Server mengembalikan halaman HTML, bukan file."
    if "application/json" in content_type:
        has_attachment = (
            "attachment" in (disposition or "").lower()
            or "filename=" in (disposition or "").lower()
        )
        if not has_attachment and head.startswith((b"{", b"[")):
            return "Server mengembalikan JSON, bukan file."
    return None


def _probe_source(session, source, referer=None):
    """Cek ukuran, dukungan Range, nama file, dan isi awal respons."""
    headers = dict(BASE_HEADERS)
    headers.update(source.get("headers") or {})
    headers["Accept"] = "*/*"
    headers["Accept-Encoding"] = "identity"
    if referer and "Referer" not in headers:
        headers["Referer"] = referer

    request_headers = dict(headers)
    request_headers["Range"] = "bytes=0-511"

    try:
        response = session.get(
            source["url"],
            headers=request_headers,
            stream=True,
            timeout=(15, 60),
            allow_redirects=True,
        )
    except requests.RequestException as err:
        raise ResolverError(f"Gagal terhubung ke server: {err}") from err

    try:
        if response.status_code not in (200, 206):
            response.raise_for_status()

        content_type = response.headers.get("Content-Type", "").lower()
        disposition = response.headers.get("Content-Disposition", "")
        total_size = None
        ranges = False

        if response.status_code == 206:
            ranges = True
            content_range = response.headers.get("Content-Range", "")
            match = re.search(r"/(\d+)\s*$", content_range)
            if match:
                total_size = int(match.group(1))
        else:
            raw_length = response.headers.get("Content-Length")
            if raw_length and raw_length.strip().isdigit():
                total_size = int(raw_length)

        first_bytes = b""
        for chunk in response.iter_content(chunk_size=512):
            if chunk:
                first_bytes += chunk
            if len(first_bytes) >= 512:
                break

        error_message = _looks_like_error_body(
            first_bytes, content_type, disposition
        )
        if error_message:
            raise ResolverError(error_message)

        return {
            "total": total_size if total_size and total_size > 0 else None,
            "ranges": ranges,
            "content_type": content_type,
            "disposition": disposition,
            "filename": get_filename_from_response(response, response.url),
            "first_bytes": first_bytes,
            "headers": headers,
        }
    finally:
        response.close()


def _download_single(
    session,
    url,
    filepath,
    headers,
    total_size,
    desc="Download",
    start_offset=0,
):
    request_headers = dict(headers)
    if start_offset > 0:
        request_headers["Range"] = f"bytes={start_offset}-"

    with session.get(
        url,
        headers=request_headers,
        stream=True,
        timeout=(15, 60),
        allow_redirects=True,
    ) as response:
        if response.status_code not in (200, 206):
            response.raise_for_status()

        downloaded = start_offset
        mode = "wb" if start_offset == 0 else "ab"
        limit_bps = speed_limit_bytes_per_sec()
        session_bytes = 0
        throttle_started = time.time()

        if start_offset > 0:
            content_range = response.headers.get("Content-Range", "")
            match = re.match(
                r"bytes\s+(\d+)-(\d+)/(\d+|\*)", content_range
            )
            can_resume = (
                response.status_code == 206
                and match is not None
                and int(match.group(1)) == start_offset
                and (
                    not total_size
                    or match.group(3) == "*"
                    or int(match.group(3)) == total_size
                )
            )
            if not can_resume:
                # Server menolak Range atau ukuran file berubah sejak
                # unduhan sebelumnya: mulai ulang dari awal.
                response.close()
                return _download_single(
                    session,
                    url,
                    filepath,
                    headers,
                    total_size,
                    desc=desc,
                )

        with open(filepath, mode) as file:
            with _bar(
                total=total_size if total_size else None,
                initial=downloaded,
                unit="B",
                unit_scale=True,
                unit_divisor=1024,
                desc=desc,
                ncols=80,
            ) as bar:
                for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                    if _STOP.is_set():
                        raise DownloadCancelled("Dibatalkan pengguna")
                    if not chunk:
                        continue
                    file.write(chunk)
                    downloaded += len(chunk)
                    session_bytes += len(chunk)
                    bar.update(len(chunk))
                    _throttle_download(
                        session_bytes, throttle_started, limit_bps
                    )

    if total_size and downloaded != total_size:
        raise ResolverError(
            "Ukuran file tidak lengkap "
            f"({format_size(downloaded)} / {format_size(total_size)})."
        )
    return True


PARALLEL_STATE_SUFFIX = ".state"

# MEGA: link unduh sementara bisa ditolak (403) di tengah jalan, mis. karena
# kedaluwarsa atau IP berganti. Skrip meminta link baru lalu melanjutkan dari
# progres tersimpan. Koneksi paralel dibatasi agar tidak membebani server MEGA.
MEGA_MAX_URL_REFRESH = 4
MEGA_MAX_THREADS = 6


class ParallelProgress:
    """Catat posisi tiap bagian unduhan paralel supaya bisa dilanjutkan.

    Posisi baru dicatat setelah data di-flush ke file, jadi angka yang
    tersimpan selalu <= jumlah byte yang sudah ada di file .part.
    """

    SAVE_INTERVAL = 2.0

    def __init__(self, path, total_size, part_size, positions):
        self.path = path
        self.total_size = total_size
        self.part_size = part_size
        # Semua indeks bagian sudah ada sejak awal, sehingga dict ini tidak
        # berubah ukuran saat diakses dari banyak thread.
        self.positions = dict(positions)
        self._save_lock = threading.Lock()
        self._last_save = 0.0

    @classmethod
    def create(cls, path, total_size, threads):
        part_size = max(
            PARALLEL_PART_MIN,
            math.ceil(total_size / max(1, threads * 4)),
        )
        count = math.ceil(total_size / part_size)
        positions = {index: index * part_size for index in range(count)}
        return cls(path, total_size, part_size, positions)

    @classmethod
    def load(cls, path, total_size, part_path):
        """Baca sidecar; None kalau tidak ada atau tidak cocok dengan .part."""
        try:
            with open(path, "r", encoding="utf-8") as file:
                data = json.load(file)
            if os.path.getsize(part_path) != total_size:
                return None
        except (OSError, ValueError):
            return None

        if (
            not isinstance(data, dict)
            or data.get("version") != 1
            or data.get("total") != total_size
        ):
            return None

        part_size = data.get("part_size")
        raw = data.get("positions")
        if (
            not isinstance(part_size, int)
            or part_size < 1
            or not isinstance(raw, dict)
        ):
            return None

        try:
            positions = {int(key): int(value) for key, value in raw.items()}
        except (TypeError, ValueError):
            return None

        count = math.ceil(total_size / part_size)
        if set(positions) != set(range(count)):
            return None

        progress = cls(path, total_size, part_size, positions)
        for index, position in positions.items():
            start, end = progress.part_range(index)
            if not (start <= position <= end + 1):
                return None
        return progress

    def part_range(self, index):
        start = index * self.part_size
        end = min(start + self.part_size, self.total_size) - 1
        return start, end

    def done_bytes(self):
        total = 0
        for index, position in self.positions.items():
            start, end = self.part_range(index)
            total += max(0, min(position, end + 1) - start)
        return total

    def pending_parts(self):
        return [
            index
            for index in sorted(self.positions)
            if self.positions[index] <= self.part_range(index)[1]
        ]

    def update(self, index, position):
        self.positions[index] = position
        if time.time() - self._last_save >= self.SAVE_INTERVAL:
            self.save()

    def save(self):
        if not self.path:
            return
        with self._save_lock:
            self._last_save = time.time()
            data = {
                "version": 1,
                "total": self.total_size,
                "part_size": self.part_size,
                "positions": {
                    str(index): position
                    for index, position in dict(self.positions).items()
                },
            }
            temp_path = self.path + ".tmp"
            try:
                with open(temp_path, "w", encoding="utf-8") as file:
                    json.dump(data, file)
                os.replace(temp_path, self.path)
            except OSError:
                pass

    def remove(self):
        remove_parallel_state(self.path)


def remove_parallel_state(path):
    """Hapus sidecar progres paralel (dan sisa file sementaranya)."""
    if not path:
        return
    for target in (path, path + ".tmp"):
        try:
            os.remove(target)
        except OSError:
            pass


def _download_range_worker(
    session,
    url,
    headers,
    filepath,
    progress,
    index,
    bar,
    bar_lock,
    stop_event,
    total_size,
):
    _start, end = progress.part_range(index)
    position = progress.positions[index]
    attempts = 0

    while position <= end:
        if stop_event.is_set() or _STOP.is_set():
            return

        try:
            request_headers = dict(headers)
            request_headers["Range"] = f"bytes={position}-{end}"
            with session.get(
                url,
                headers=request_headers,
                stream=True,
                timeout=(15, 60),
                allow_redirects=True,
            ) as response:
                if response.status_code == 200:
                    raise RangeNotSupported(
                        "Server mengabaikan HTTP Range."
                    )
                if response.status_code != 206:
                    response.raise_for_status()

                content_range = response.headers.get("Content-Range", "")
                match = re.match(
                    r"bytes\s+(\d+)-(\d+)/(\d+|\*)", content_range
                )
                if match:
                    if int(match.group(1)) != position:
                        raise RangeNotSupported(
                            "Server mengirim rentang byte yang salah."
                        )
                    if (
                        total_size
                        and match.group(3) != "*"
                        and int(match.group(3)) != total_size
                    ):
                        raise RangeNotSupported(
                            "Ukuran file berubah di tengah download."
                        )

                with open(filepath, "r+b") as file:
                    file.seek(position)
                    for chunk in response.iter_content(
                        chunk_size=CHUNK_SIZE
                    ):
                        # Cek stop di setiap chunk supaya Ctrl+C / error
                        # di bagian lain langsung menghentikan thread ini.
                        if stop_event.is_set() or _STOP.is_set():
                            return
                        if not chunk:
                            continue
                        remaining = end - position + 1
                        if len(chunk) > remaining:
                            chunk = chunk[:remaining]
                        file.write(chunk)
                        file.flush()
                        position += len(chunk)
                        progress.update(index, position)
                        with bar_lock:
                            bar.update(len(chunk))
                        if position > end:
                            break

                if position <= end:
                    raise ResolverError(
                        "Koneksi berhenti sebelum rentang selesai."
                    )
            return
        except RangeNotSupported:
            raise
        except KeyboardInterrupt:
            raise
        except Exception:
            attempts += 1
            if attempts >= 3 or stop_event.is_set():
                raise
            time.sleep(0.5 * attempts)


def _download_parallel(
    session,
    url,
    filepath,
    headers,
    total_size,
    threads,
    desc="Download",
    progress=None,
):
    """Unduh paralel; kalau progress diberikan, lanjutkan dari posisi itu."""
    if progress is None:
        with open(filepath, "wb") as file:
            file.truncate(total_size)
        progress = ParallelProgress.create(
            filepath + PARALLEL_STATE_SUFFIX, total_size, threads
        )
        progress.save()

    stop_event = threading.Event()
    bar_lock = threading.Lock()
    errors = []
    pending = progress.pending_parts()

    executor = ThreadPoolExecutor(max_workers=threads)
    try:
        with _bar(
            total=total_size,
            initial=progress.done_bytes(),
            unit="B",
            unit_scale=True,
            unit_divisor=1024,
            desc=desc,
            ncols=80,
        ) as bar:
            futures = [
                executor.submit(
                    _download_range_worker,
                    session,
                    url,
                    headers,
                    filepath,
                    progress,
                    index,
                    bar,
                    bar_lock,
                    stop_event,
                    total_size,
                )
                for index in pending
            ]

            for future in as_completed(futures):
                try:
                    future.result()
                except Exception as err:
                    errors.append(err)
                    stop_event.set()
    except BaseException:
        # Ctrl+C (KeyboardInterrupt) tidak lewat `except Exception` di atas,
        # jadi hentikan semua thread di sini sebelum executor ditutup.
        stop_event.set()
        try:
            executor.shutdown(wait=False, cancel_futures=True)
        except TypeError:  # Python < 3.9
            executor.shutdown(wait=False)
        raise
    finally:
        executor.shutdown(wait=True)
        progress.save()

    if _STOP.is_set():
        raise DownloadCancelled("Dibatalkan pengguna")

    if errors:
        raise errors[0]

    unfinished = progress.pending_parts()
    if unfinished:
        raise ResolverError(
            f"{len(unfinished)} bagian belum selesai diunduh."
        )

    if os.path.getsize(filepath) != total_size:
        raise ResolverError("Ukuran file hasil download tidak sesuai.")

    progress.remove()
    return True


def decrypt_mega_file(encrypted_path, decrypted_path, key, iv, total_size=None):
    """Dekripsi file MEGA (AES-128-CTR) memakai pycryptodome/cryptography/openssl."""
    encrypted_size = os.path.getsize(encrypted_path)
    progress_total = total_size or encrypted_size

    try:
        from Crypto.Cipher import AES

        decryptor = AES.new(key, AES.MODE_CTR, nonce=iv[:8], initial_value=0)
        use_method = "decrypt"
    except ImportError:
        try:
            from cryptography.hazmat.primitives.ciphers import (
                Cipher,
                algorithms,
                modes,
            )

            decryptor = Cipher(
                algorithms.AES(key), modes.CTR(iv)
            ).decryptor()
            use_method = "update"
        except ImportError:
            decryptor = None
            use_method = None

    if decryptor is not None:
        with open(encrypted_path, "rb") as source, open(
            decrypted_path, "wb"
        ) as target:
            with _bar(
                total=progress_total,
                unit="B",
                unit_scale=True,
                unit_divisor=1024,
                desc="Dekripsi",
                ncols=80,
            ) as bar:
                while True:
                    if _STOP.is_set():
                        raise DownloadCancelled("Dibatalkan pengguna")
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    if use_method == "decrypt":
                        output = decryptor.decrypt(chunk)
                    else:
                        output = decryptor.update(chunk)
                    target.write(output)
                    bar.update(len(chunk))
                if use_method == "update":
                    target.write(decryptor.finalize())
        return True

    if ANDROID:
        # Android hanya memakai library, tidak pernah shell ke openssl.
        raise ResolverError(
            "Butuh pycryptodome atau cryptography untuk mendekripsi MEGA. "
            "Install: pip install pycryptodome (atau cryptography)."
        )

    openssl = shutil.which("openssl")
    if not openssl:
        raise ResolverError(
            "Butuh pycryptodome/cryptography atau perintah openssl untuk "
            "mendekripsi MEGA. Install: pip install pycryptodome "
            "(atau pkg install openssl di Termux)."
        )

    with open(encrypted_path, "rb") as source, open(
        decrypted_path, "wb"
    ) as target:
        process = subprocess.Popen(
            [
                openssl,
                "enc",
                "-d",
                "-aes-128-ctr",
                "-K",
                key.hex(),
                "-iv",
                iv.hex(),
            ],
            stdin=subprocess.PIPE,
            stdout=target,
            stderr=subprocess.PIPE,
        )

        try:
            with _bar(
                total=progress_total,
                unit="B",
                unit_scale=True,
                unit_divisor=1024,
                desc="Dekripsi",
                ncols=80,
            ) as bar:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    process.stdin.write(chunk)
                    bar.update(len(chunk))
        finally:
            try:
                process.stdin.close()
            except (BrokenPipeError, OSError):
                pass

        stderr = process.stderr.read() if process.stderr else b""
        returncode = process.wait()
        if returncode != 0:
            raise ResolverError(
                "openssl gagal mendekripsi MEGA: "
                + stderr.decode("utf-8", "replace")[:200]
            )

    return True


def download_file(url, folder, custom_name=None, referer=None):
    global _DOWNLOAD_CANCELLED, _DOWNLOAD_ABORT_REASON

    _DOWNLOAD_CANCELLED = False
    _DOWNLOAD_ABORT_REASON = ""
    os.makedirs(folder, exist_ok=True)

    session = requests.Session()
    adapter = requests.adapters.HTTPAdapter(
        pool_connections=max(4, DOWNLOAD_THREADS + 2),
        pool_maxsize=max(4, DOWNLOAD_THREADS + 2),
        max_retries=0,
    )
    session.mount("http://", adapter)
    session.mount("https://", adapter)

    filepath = None
    temp_path = None
    encrypted_path = None
    decrypted_path = None
    completed = False
    skipped_existing = False

    try:
        emit("\n[+] Menyiapkan link download...")
        log_event("DOWNLOAD", f"Mulai: {url}")
        source = resolve_download_source(
            url,
            session=session,
            filename_hint=custom_name,
            referer=referer,
        )

        if source.get("note"):
            emit(f"[i] Sumber     : {source['note']}")
        if source["url"] != url:
            emit("[i] Link langsung:")
            emit("   ", source["url"])

        probe = _probe_source(session, source, referer=referer)
        total_size = probe["total"] or source.get("size") or 0
        filename = _choose_filename(source, probe, custom_name)

        filepath = prepare_target_path(folder, filename, total_size)
        if filepath is EXISTING_COMPLETE:
            # File yang sama persis sudah ada (mode otomatis): anggap beres.
            filepath = os.path.join(folder, filename)
            skipped_existing = True
            completed = True
            return True
        if not filepath:
            emit("\n[!] Download dibatalkan.")
            _DOWNLOAD_CANCELLED = True
            _DOWNLOAD_ABORT_REASON = "Dibatalkan pengguna"
            return False

        headers = probe["headers"]
        final_filename = os.path.basename(filepath)

        temp_path = filepath + ".part"

        if source.get("decrypt"):
            encrypted_path = filepath + ".mega.part"
            decrypted_path = filepath + ".dec.part"
            if os.path.exists(decrypted_path):
                os.remove(decrypted_path)
            download_target = encrypted_path
        else:
            download_target = temp_path

        parallel_ok = bool(
            probe["ranges"]
            and total_size >= PARALLEL_MIN_SIZE
            and SETTINGS["parallel"]
            and DOWNLOAD_THREADS > 1
            and speed_limit_bytes_per_sec() <= 0
        )
        state_path = download_target + PARALLEL_STATE_SUFFIX

        # Unduhan paralel yang terputus meninggalkan .part berukuran penuh
        # plus file progres; lanjutkan hanya kalau keduanya masih cocok.
        parallel_progress = None
        if parallel_ok and os.path.exists(download_target):
            parallel_progress = ParallelProgress.load(
                state_path, total_size, download_target
            )

        if parallel_progress is not None:
            existing_bytes = parallel_progress.done_bytes()
        elif os.path.exists(download_target):
            existing_bytes = os.path.getsize(download_target)
        else:
            existing_bytes = 0

        needed_bytes = (
            max(0, total_size - existing_bytes) if total_size else 0
        )
        if total_size and source.get("decrypt"):
            # MEGA: file terenkripsi (.mega.part) dan hasil dekripsi
            # (.dec.part) ada berdampingan sebelum yang lama dihapus.
            needed_bytes += total_size
        if not check_download_space(
            folder, needed_bytes, interactive=is_interactive()
        ):
            emit("\n[!] Download dibatalkan karena ruang disk.")
            _DOWNLOAD_CANCELLED = True
            _DOWNLOAD_ABORT_REASON = "Ruang disk tidak cukup"
            return False

        # Lanjutkan sisa unduhan sebelumnya (.part) kalau ada.
        resume_offset = 0
        if parallel_progress is not None:
            done_now = parallel_progress.done_bytes()
            emit(
                f"[i] Melanjutkan unduhan paralel: {format_size(done_now)} "
                f"({done_now / total_size * 100:.1f}%) sudah ada."
            )
        elif os.path.exists(download_target):
            resume_offset = os.path.getsize(download_target)
            if total_size and resume_offset >= total_size:
                # Ukuran sudah penuh tetapi tidak ada progres yang valid
                # (mis. file paralel berlubang): tidak aman dilanjutkan.
                os.remove(download_target)
                resume_offset = 0
            elif resume_offset > 0:
                percent = (
                    f"{resume_offset / total_size * 100:.1f}%"
                    if total_size
                    else "?"
                )
                emit(
                    f"[i] Melanjutkan unduhan: {format_size(resume_offset)} "
                    f"({percent}) sudah ada."
                )
        if parallel_progress is None:
            # File progres tanpa pasangan .part yang cocok sudah basi.
            remove_parallel_state(state_path)

        use_parallel = parallel_ok and resume_offset == 0
        parallel_threads = (
            min(DOWNLOAD_THREADS, MEGA_MAX_THREADS)
            if source.get("decrypt")
            else DOWNLOAD_THREADS
        )

        emit("\n[+] File       :", final_filename)
        emit(
            "[+] Ukuran     :",
            format_size(total_size) if total_size else "Unknown",
        )
        emit("[+] Lokasi     :", os.path.abspath(filepath))
        if source.get("decrypt"):
            emit(
                "[+] Mode       : MEGA terenkripsi (AES-128-CTR)"
                + (
                    f", {parallel_threads} koneksi"
                    if use_parallel
                    else ", single-stream"
                )
            )
        elif resume_offset:
            emit("[+] Mode       : lanjutan (single-stream)")
        elif use_parallel and parallel_progress is not None:
            emit(
                f"[+] Mode       : lanjutan paralel "
                f"({parallel_threads} koneksi)"
            )
        elif use_parallel:
            emit(f"[+] Mode       : paralel ({parallel_threads} koneksi)")
        else:
            emit("[+] Mode       : single-stream")
        emit("\n[+] Download dimulai...\n")

        start_time = time.time()

        is_mega = bool(source.get("decrypt"))
        url_refreshes = 0
        while True:
            try:
                if use_parallel:
                    _download_parallel(
                        session,
                        source["url"],
                        download_target,
                        headers,
                        total_size,
                        parallel_threads,
                        progress=parallel_progress,
                    )
                else:
                    _download_single(
                        session,
                        source["url"],
                        download_target,
                        headers,
                        total_size,
                        start_offset=resume_offset,
                    )
                break
            except KeyboardInterrupt:
                raise
            except (
                RangeNotSupported,
                requests.exceptions.HTTPError,
            ) as err:
                status = getattr(
                    getattr(err, "response", None), "status_code", None
                )

                if is_mega and status == 509:
                    raise ResolverError(
                        "Kuota transfer MEGA untuk IP ini habis (HTTP 509). "
                        "Tunggu beberapa jam atau ganti jaringan; bagian "
                        "yang sudah terunduh disimpan."
                    ) from err

                if is_mega and status == 403:
                    # Link sementara MEGA ditolak (kedaluwarsa / IP berganti).
                    # Memakai URL yang sama lagi percuma, jadi minta link
                    # baru lalu lanjutkan dari progres yang tersimpan.
                    if url_refreshes >= MEGA_MAX_URL_REFRESH:
                        raise ResolverError(
                            "MEGA terus menolak link unduh (HTTP 403) "
                            f"setelah {url_refreshes}x minta link baru. "
                            "Bagian yang sudah terunduh disimpan; coba lagi "
                            "nanti atau pakai mirror lain."
                        ) from err
                    url_refreshes += 1
                    emit(
                        "\n[!] MEGA menolak link sementara (HTTP 403). "
                        f"Meminta link baru ({url_refreshes}/"
                        f"{MEGA_MAX_URL_REFRESH}) dan melanjutkan..."
                    )
                    time.sleep(min(10, 2 * url_refreshes))
                    fresh = resolve_download_source(
                        url,
                        session=session,
                        filename_hint=custom_name,
                        referer=referer,
                    )
                    if (
                        total_size
                        and fresh.get("size")
                        and int(fresh["size"]) != int(total_size)
                    ):
                        raise ResolverError(
                            "Ukuran file MEGA berubah; unduhan dibatalkan."
                        ) from err
                    source = fresh
                    if use_parallel:
                        parallel_progress = ParallelProgress.load(
                            state_path, total_size, download_target
                        )
                        if parallel_progress is None:
                            # Progres tidak bisa dipakai: mulai bersih.
                            if os.path.exists(download_target):
                                os.remove(download_target)
                            remove_parallel_state(state_path)
                    else:
                        resume_offset = (
                            os.path.getsize(download_target)
                            if os.path.exists(download_target)
                            else 0
                        )
                    continue

                if not use_parallel:
                    raise

                # Server tidak mendukung Range dengan benar atau menolak
                # koneksi paralel (403/429/503): ulang sebagai single-stream.
                # Kegagalan jaringan (putus/timeout) sengaja TIDAK masuk
                # sini supaya .part dan progres tetap ada untuk dilanjutkan.
                emit(f"\n[!] Download paralel gagal: {err}")
                emit("[i] Mencoba single-stream...")
                if os.path.exists(download_target):
                    os.remove(download_target)
                remove_parallel_state(state_path)
                _download_single(
                    session,
                    source["url"],
                    download_target,
                    headers,
                    total_size,
                )
                break

        downloaded = os.path.getsize(download_target)
        if total_size and downloaded != total_size:
            raise ResolverError(
                "Ukuran file tidak lengkap "
                f"({format_size(downloaded)} / {format_size(total_size)})."
            )

        download_elapsed = time.time() - start_time

        if source.get("decrypt"):
            emit("\n[+] Mendekripsi file MEGA...\n")
            decrypt_mega_file(
                encrypted_path,
                decrypted_path,
                source["decrypt"]["key"],
                source["decrypt"]["iv"],
                total_size or downloaded,
            )
            if os.path.getsize(decrypted_path) != downloaded:
                raise ResolverError(
                    "Hasil dekripsi MEGA tidak sesuai ukuran aslinya."
                )
            os.replace(decrypted_path, filepath)
            decrypted_path = None
            os.remove(encrypted_path)
            encrypted_path = None
        else:
            os.replace(temp_path, filepath)
            temp_path = None

        completed = True
        elapsed = time.time() - start_time
        speed = (downloaded / download_elapsed) if download_elapsed > 0 else 0

        emit("\n" + "=" * 55)
        emit("[✓] DOWNLOAD SELESAI")
        emit("=" * 55)
        emit("File       :", final_filename)
        emit("Total      :", format_size(downloaded))
        emit("Kecepatan  :", format_size(speed) + "/s")
        emit("Waktu      :", f"{elapsed:.1f} detik")
        emit("Folder     :", os.path.abspath(folder))
        emit("=" * 55)

        verification = verify_media_file(filepath)
        if verification and not verification[0]:
            emit(
                f"\n[!] Verifikasi media: {verification[1]}. "
                "File dipertahankan; coba unduh ulang dari mirror lain "
                "kalau hasilnya tidak bisa diputar."
            )
            log_event(
                "VERIFY",
                f"Gagal verifikasi {final_filename}: {verification[1]}",
            )
            notify(
                "Verifikasi media gagal",
                f"{final_filename}: {verification[1]}",
            )
        elif verification:
            emit(f"[i] Verifikasi media: {verification[1]}")

    except ResolverError as error:
        _DOWNLOAD_ABORT_REASON = str(error)
        emit(f"\n[!] {error}")
    except requests.exceptions.Timeout:
        _DOWNLOAD_ABORT_REASON = "Koneksi timeout"
        emit("\n[!] Koneksi timeout.")
    except requests.exceptions.ConnectionError:
        _DOWNLOAD_ABORT_REASON = "Gagal terhubung ke server"
        emit("\n[!] Gagal terhubung ke server.")
    except requests.exceptions.HTTPError as error:
        _DOWNLOAD_ABORT_REASON = f"HTTP Error: {error}"
        emit(f"\n[!] HTTP Error: {error}")
    except DownloadCancelled:
        _DOWNLOAD_CANCELLED = True
        _DOWNLOAD_ABORT_REASON = "Dibatalkan pengguna"
        emit("\n[!] Download dibatalkan.")
    except KeyboardInterrupt:
        _DOWNLOAD_CANCELLED = True
        _DOWNLOAD_ABORT_REASON = "Dibatalkan pengguna"
        emit("\n[!] Download dibatalkan pengguna.")
    except Exception as error:
        _DOWNLOAD_ABORT_REASON = f"Error: {error}"
        emit(f"\n[!] Error: {error}")
    finally:
        try:
            session.close()
        except Exception:
            pass

        if not completed:
            if decrypted_path and os.path.exists(decrypted_path):
                try:
                    os.remove(decrypted_path)
                except OSError:
                    pass
            kept = [
                path
                for path in (temp_path, encrypted_path)
                if path and os.path.exists(path)
            ]
            if kept:
                emit(
                    "[i] Bagian yang sudah terunduh disimpan. "
                    "Jalankan lagi perintah yang sama untuk melanjutkan."
                )

        if skipped_existing:
            log_event("DOWNLOAD", f"Dilewati (sudah ada, lengkap): {filepath}")
        elif completed:
            log_event(
                "DOWNLOAD",
                f"Sukses: {filepath} "
                f"({format_size(os.path.getsize(filepath))})",
            )
            _announce_file_ready(filepath)
            if SETTINGS.get("notify_downloads"):
                notify(
                    "Download selesai",
                    f"{os.path.basename(filepath)} "
                    f"({format_size(os.path.getsize(filepath))})",
                )
        else:
            log_event("DOWNLOAD", f"Gagal: {url}")
            if SETTINGS.get("notify_downloads") and not _DOWNLOAD_CANCELLED:
                notify("Download gagal", url)

    return completed


def _announce_file_ready(filepath):
    """Beri tahu jembatan bahwa satu file siap dipindah ke penyimpanan.

    Hanya informasi: file tetap milik engine (dipakai riwayat/antrean),
    jadi penghapusan sumber diputuskan oleh pemanggil.
    """
    if _FILE_SINK is None:
        return
    try:
        _FILE_SINK(
            {
                "path": os.path.abspath(filepath),
                "name": os.path.basename(filepath),
                "folder": os.path.dirname(os.path.abspath(filepath)),
                "size": os.path.getsize(filepath),
            }
        )
    except Exception as error:
        # Penyimpanan tujuan bermasalah tidak boleh membatalkan unduhan.
        emit(f"[!] Gagal meneruskan file ke penyimpanan: {error}")


def prompt_folder_and_name(anime_title=None):
    if anime_title:
        folder = anime_folder(
            anime_title,
            quality=DEFAULT_SUB_QUALITY,
            source=DEFAULT_SUB_SOURCE,
        )
        print(f"[i] Folder anime: {os.path.abspath(folder)}")
    else:
        anime_name = input("Nama folder anime (Enter = default): ").strip()
        if anime_name:
            folder = os.path.join(DOWNLOAD_DIR, safe_folder_name(anime_name))
        else:
            folder = DOWNLOAD_DIR

    custom_name = input("Nama file (Enter = otomatis): ").strip()
    if custom_name:
        custom_name = safe_filename(custom_name)

    return folder, custom_name


# ============ MANAJEMEN LANGGANAN ============


def now_text():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def load_subscriptions():
    if not os.path.exists(SUBSCRIPTION_FILE):
        return {}

    try:
        with open(SUBSCRIPTION_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError) as err:
        emit(f"[!] Gagal membaca file langganan: {err}")
        return {}

    subscriptions = data.get("subscriptions", {})
    return subscriptions if isinstance(subscriptions, dict) else {}


def save_subscriptions(subscriptions):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        temp_path = SUBSCRIPTION_FILE + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as file:
            json.dump(
                {"version": 1, "subscriptions": subscriptions},
                file,
                indent=2,
                ensure_ascii=False,
            )
        os.replace(temp_path, SUBSCRIPTION_FILE)
        return True
    except OSError as err:
        emit(f"[!] Gagal menyimpan file langganan: {err}")
        return False


# ============ IMPORT / EXPORT LANGGANAN ============


def _subscription_url_signature(sub):
    path = urlparse(sub.get("url", "")).path.rstrip("/").lower()
    return path or str(sub.get("title", "")).strip().lower()


def _canonical_subscription_option(value, options, fallback):
    text = str(value or "").strip()
    for option in options:
        if option.lower() == text.lower():
            return option
    return fallback


def _subscription_int(value, default=0):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(0, number)


def _normalize_imported_subscription(entry, fallback_key):
    if not isinstance(entry, dict):
        return None

    url = entry.get("url")
    if not isinstance(url, str):
        return None
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        return None

    parsed = urlparse(url)
    path_match = re.match(r"^/anime/(\d+)", parsed.path, re.IGNORECASE)

    anime_id = entry.get("anime_id")
    if anime_id in (None, ""):
        anime_id = path_match.group(1) if path_match else ""
    anime_id = str(anime_id).strip()

    title = entry.get("title")
    if not isinstance(title, str) or not title.strip():
        title = unquote(parsed.path.rstrip("/").rsplit("/", 1)[-1])
    title = clean_text(title) or url

    last_episode = _subscription_int(entry.get("last_episode"), 0)
    latest_episode = _subscription_int(
        entry.get("latest_episode"), last_episode
    )
    mode = str(entry.get("mode") or SETTINGS.get("default_sub_mode", "auto"))
    if mode not in ("auto", "notify", "off"):
        mode = "auto"
    max_episodes = _subscription_int(entry.get("max_episodes"), 0)

    key = anime_id or str(fallback_key or "").strip() or url
    return key, {
        "anime_id": anime_id,
        "title": title,
        "url": url,
        "last_episode": last_episode,
        "latest_episode": latest_episode,
        "quality": _canonical_subscription_option(
            entry.get("quality"),
            SUBSCRIPTION_QUALITIES,
            DEFAULT_SUB_QUALITY,
        ),
        "source": _canonical_subscription_option(
            entry.get("source"),
            SUBSCRIPTION_SOURCES,
            DEFAULT_SUB_SOURCE,
        ),
        "mode": mode,
        "max_episodes": max_episodes,
        "added_at": str(entry.get("added_at") or now_text()),
        "last_checked": str(entry.get("last_checked") or ""),
    }


def _prune_backups(folder, prefix, keep=10):
    try:
        names = sorted(
            (
                name
                for name in os.listdir(folder)
                if name.startswith(prefix) and name.endswith(".json")
            ),
            reverse=True,
        )
        for name in names[keep:]:
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass
    except OSError:
        pass


def backup_subscriptions():
    """Salin subscriptions.json sebelum diubah; simpan 10 backup terakhir."""
    if not os.path.exists(SUBSCRIPTION_FILE):
        return None

    try:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        path = os.path.join(
            BACKUP_DIR, f"subscriptions-{file_timestamp_slug()}.json"
        )
        counter = 1
        while os.path.exists(path):
            path = os.path.join(
                BACKUP_DIR,
                f"subscriptions-{file_timestamp_slug()}-{counter}.json",
            )
            counter += 1
        shutil.copy2(SUBSCRIPTION_FILE, path)
        _prune_backups(BACKUP_DIR, "subscriptions-", keep=10)
        return path
    except OSError as err:
        emit(f"[!] Gagal membuat backup langganan: {err}")
        return None


def export_subscriptions(path=None, interactive=True):
    """Export semua langganan ke JSON yang bisa diimpor kembali."""
    subscriptions = load_subscriptions()
    if not subscriptions:
        emit("\n[i] Belum ada langganan untuk diekspor.")
        return False

    if path is None:
        default = default_export_path("kurama-subscriptions", "json")
        emit(f"\n[i] {len(subscriptions)} langganan siap diekspor.")
        path = ask_export_path(
            "Lokasi file export langganan", default
        )
        if interactive and not confirm_overwrite(path):
            emit("[i] Export dibatalkan.")
            return False
    else:
        path = os.path.abspath(os.path.expanduser(str(path)))
        if os.path.isdir(path):
            path = os.path.join(
                path,
                f"kurama-subscriptions-{file_timestamp_slug()}.json",
            )

    payload = {
        "app": APP_NAME,
        "app_version": VERSION,
        "format": "kurama-dl-subscriptions",
        "format_version": 1,
        "exported_at": now_text(),
        "count": len(subscriptions),
        "subscriptions": subscriptions,
    }

    temp_path = path + ".tmp"
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(temp_path, "w", encoding="utf-8") as file:
            json.dump(payload, file, indent=2, ensure_ascii=False)
        os.replace(temp_path, path)
    except (OSError, TypeError) as err:
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except OSError:
            pass
        emit(f"\n[!] Gagal mengekspor langganan: {err}")
        return False

    size = os.path.getsize(path)
    emit(f"\n[✓] {len(subscriptions)} langganan diekspor:")
    emit(f"    {path}")
    emit(f"[i] Ukuran: {format_size(size)}")
    log_event(
        "SUBSCRIPTION",
        f"Export {len(subscriptions)} langganan ke {path}",
    )
    return True


def read_subscription_import(path):
    """Baca file JSON; return (items, meta, invalid, error)."""
    path = os.path.abspath(os.path.expanduser(str(path)))
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except OSError as err:
        return None, {}, 0, f"File tidak bisa dibaca: {err}"
    except json.JSONDecodeError as err:
        return None, {}, 0, f"File bukan JSON yang valid: {err}"

    meta = {}
    if isinstance(data, dict) and isinstance(
        data.get("subscriptions"), (dict, list)
    ):
        nested = data["subscriptions"]
        if isinstance(nested, list):
            raw = {
                index: entry
                for index, entry in enumerate(nested, start=1)
            }
        else:
            raw = nested
        meta = {
            key: data.get(key)
            for key in (
                "format",
                "format_version",
                "app",
                "app_version",
                "exported_at",
                "count",
            )
            if key in data
        }
    elif isinstance(data, list):
        raw = {
            index: entry for index, entry in enumerate(data, start=1)
        }
    elif isinstance(data, dict):
        raw = data
    else:
        return None, {}, 0, "Struktur JSON tidak dikenali."

    parsed_items = {}
    invalid = 0

    for index, (raw_key, entry) in enumerate(raw.items(), start=1):
        fallback_key = raw_key if raw_key not in (None, "") else (
            f"import-{index}"
        )
        normalized = _normalize_imported_subscription(
            entry, fallback_key
        )
        if not normalized:
            invalid += 1
            continue
        key, sub = normalized
        parsed_items[key] = sub

    return list(parsed_items.items()), meta, invalid, None


def count_import_preview(items, subscriptions):
    existing_by_key = set(subscriptions.keys())
    existing_by_url = {
        _subscription_url_signature(sub)
        for sub in subscriptions.values()
    }

    new_count = 0
    duplicate_count = 0
    for key, sub in items:
        if (
            key in existing_by_key
            or _subscription_url_signature(sub) in existing_by_url
        ):
            duplicate_count += 1
        else:
            new_count += 1
    return new_count, duplicate_count


def apply_subscription_import(
    items, mode="merge", meta=None, source_path=""
):
    """Terapkan hasil import: merge (lewati), update, atau replace."""
    meta = meta or {}
    if mode not in ("merge", "update", "replace"):
        mode = "merge"

    subscriptions = load_subscriptions()

    if mode == "replace":
        result = {key: dict(sub) for key, sub in items}
        added = len(result)
        updated = 0
        skipped = 0
    else:
        result = {
            key: dict(sub) for key, sub in subscriptions.items()
        }
        existing_by_url = {
            _subscription_url_signature(sub): key
            for key, sub in result.items()
        }
        added = 0
        updated = 0
        skipped = 0

        for key, sub in items:
            signature = _subscription_url_signature(sub)
            existing_key = (
                key if key in result else existing_by_url.get(signature)
            )

            if existing_key is not None:
                if mode == "update":
                    merged = dict(sub)
                    old_added = result[existing_key].get("added_at")
                    if old_added:
                        merged["added_at"] = old_added
                    if merged == result[existing_key]:
                        skipped += 1
                    else:
                        result[existing_key] = merged
                        updated += 1
                    existing_by_url[signature] = existing_key
                else:
                    skipped += 1
                continue

            result[key] = dict(sub)
            existing_by_url[signature] = key
            added += 1

    backup_path = backup_subscriptions()
    if not save_subscriptions(result):
        return {"ok": False, "error": "Gagal menyimpan data langganan."}

    summary = {
        "ok": True,
        "added": added,
        "updated": updated,
        "skipped": skipped,
        "total": len(result),
        "backup": backup_path,
        "source": source_path,
        "meta": meta,
    }

    emit("\n[✓] Import langganan selesai.")
    if mode == "replace":
        emit(f"[i] Langganan diganti : {len(result)}")
    else:
        emit(f"[i] Baru ditambahkan : {added}")
        emit(f"[i] Diperbarui       : {updated}")
        emit(f"[i] Dilewati (duplikat): {skipped}")
    emit(f"[i] Total langganan  : {len(result)}")
    if backup_path:
        emit(f"[i] Backup data lama : {backup_path}")

    log_event(
        "SUBSCRIPTION",
        f"Import dari {source_path or '-'} (mode {mode}): "
        f"{added} baru, {updated} diperbarui, {skipped} dilewati, "
        f"total {len(result)}",
    )
    return summary


def import_subscriptions_file(path, mode="merge"):
    items, meta, invalid, error = read_subscription_import(path)
    if error:
        emit(f"\n[!] {error}")
        return {"ok": False, "error": error}
    if not items:
        message = "File tidak berisi langganan yang valid."
        emit(f"\n[!] {message}")
        return {"ok": False, "error": message}

    if invalid:
        emit(
            f"[i] {invalid} entri dilewati karena data tidak lengkap/"
            "tidak valid."
        )
    return apply_subscription_import(items, mode, meta, str(path))


def export_subscription_menu():
    export_subscriptions()


def import_subscription_menu():
    print("\n" + "-" * 55)
    print("[i] Format: file JSON hasil export aplikasi ini.")
    path = input("Lokasi file JSON langganan (Enter = batal): ").strip()
    if not path:
        return

    path = path.strip('"').strip("'").strip()
    items, meta, invalid, error = read_subscription_import(path)
    if error:
        print(f"\n[!] {error}")
        return
    if not items:
        print("\n[!] File tidak berisi langganan yang valid.")
        return

    existing = load_subscriptions()
    new_count, duplicate_count = count_import_preview(items, existing)

    print(f"\n[+] File     : {os.path.abspath(os.path.expanduser(path))}")
    if meta.get("exported_at"):
        print(f"[i] Diekspor : {meta['exported_at']}")
    if meta.get("app_version"):
        print(f"[i] Versi app: {meta['app_version']}")
    print(f"[i] Valid    : {len(items)} langganan")
    if invalid:
        print(f"[i] Dilewati : {invalid} entri tidak valid")
    print(f"[i] Saat ini : {len(existing)} langganan")
    print(f"[i] Baru     : {new_count}")
    print(f"[i] Duplikat : {duplicate_count}")

    print("\n1. Gabung (lewati yang sudah ada)")
    print("2. Gabung (perbarui yang sudah ada dari file)")
    print("3. Ganti semua langganan")
    print("4. Batal")

    pilih = input("\nPilih mode [1]: ").strip() or "1"
    if pilih == "4":
        print("[i] Dibatalkan.")
        return

    modes = {"1": "merge", "2": "update", "3": "replace"}
    mode = modes.get(pilih)
    if not mode:
        print("[!] Pilihan tidak valid.")
        return

    if mode == "replace":
        konfirmasi = input(
            f"Ganti SEMUA {len(existing)} langganan dengan "
            f"{len(items)} dari file? [y/N]: "
        ).strip().lower()
        if konfirmasi not in ("y", "ya", "yes"):
            print("[i] Dibatalkan.")
            return

    apply_subscription_import(items, mode, meta, path)


# ============ RIWAYAT UNDUHAN ============

HISTORY_LIMIT = 500


def history_key(url):
    """Kunci riwayat berbasis path agar tetap cocok walau domain berubah."""
    path = urlparse(url or "").path.rstrip("/")
    return path.lower()


def load_history():
    if not os.path.exists(HISTORY_FILE):
        return {}

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return {}

    entries = data.get("downloads", {}) if isinstance(data, dict) else {}
    return entries if isinstance(entries, dict) else {}


def save_history(entries):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        if len(entries) > HISTORY_LIMIT:
            terbaru = sorted(
                entries.items(),
                key=lambda item: item[1].get("time", ""),
            )
            entries = dict(terbaru[-HISTORY_LIMIT:])

        temp_path = HISTORY_FILE + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as file:
            json.dump(
                {"version": 1, "downloads": entries},
                file,
                indent=2,
                ensure_ascii=False,
            )
        os.replace(temp_path, HISTORY_FILE)
        return True
    except OSError as err:
        emit(f"[!] Gagal menyimpan riwayat: {err}")
        return False


def purge_old_history(days=None, quiet=True):
    """Hapus entri riwayat yang lebih tua dari jumlah hari tertentu."""
    days = SETTINGS.get("history_days", 0) if days is None else days
    if not days or days <= 0:
        return 0

    entries = load_history()
    if not entries:
        return 0

    cutoff = time.time() - days * 86400
    kept = {}
    removed = 0

    for key, entry in entries.items():
        try:
            stamp = time.mktime(
                time.strptime(entry.get("time", ""), "%Y-%m-%d %H:%M:%S")
            )
        except (ValueError, TypeError, OverflowError):
            stamp = None

        if stamp is not None and stamp < cutoff:
            removed += 1
        else:
            kept[key] = entry

    if removed:
        save_history(kept)
        if not quiet:
            emit(
                f"[i] {removed} riwayat lebih lama dari {days} hari "
                "dihapus otomatis."
            )
    return removed


def history_entry(url):
    key = history_key(url)
    return load_history().get(key) if key else None


def mark_downloaded(url, title="", quality="", source="", folder=""):
    """Catat unduhan yang berhasil supaya tidak terunduh dobel."""
    key = history_key(url)
    if not key:
        return

    entries = load_history()
    entries[key] = {
        "url": url,
        "title": title,
        "quality": quality,
        "source": source,
        "folder": folder,
        "time": now_text(),
    }
    save_history(entries)


# ============ ANTREAN GAGAL ============

FAILED_LIMIT = 500


def _failed_key(url):
    return history_key(url) or str(url).strip()


def load_failed_queue():
    if not os.path.exists(FAILED_FILE):
        return {}

    try:
        with open(FAILED_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return {}

    items = data.get("items", {}) if isinstance(data, dict) else {}
    return items if isinstance(items, dict) else {}


def save_failed_queue(items):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        if len(items) > FAILED_LIMIT:
            terbaru = sorted(
                items.items(),
                key=lambda item: item[1].get("time", ""),
            )
            items = dict(terbaru[-FAILED_LIMIT:])
        temp_path = FAILED_FILE + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as file:
            json.dump(
                {"version": 1, "items": items},
                file,
                indent=2,
                ensure_ascii=False,
            )
        os.replace(temp_path, FAILED_FILE)
        return True
    except OSError as err:
        emit(f"[!] Gagal menyimpan antrean gagal: {err}")
        return False


def queue_failed(
    url,
    title="",
    episode=0,
    folder="",
    quality="",
    source="",
    reason="",
    kind="episode",
    custom_name=None,
    subscription_key="",
):
    """Simpan episode/link yang gagal untuk dicoba lagi nanti."""
    key = _failed_key(url)
    if not key:
        return False

    items = load_failed_queue()
    previous = items.get(key, {})
    try:
        attempts = int(previous.get("attempts", 0)) + 1
    except (TypeError, ValueError):
        attempts = 1

    items[key] = {
        "url": url,
        "title": title or previous.get("title", ""),
        "episode": episode or previous.get("episode", 0),
        "folder": folder or previous.get("folder", ""),
        "quality": quality or previous.get("quality", ""),
        "source": source or previous.get("source", ""),
        "reason": reason or previous.get("reason", ""),
        "kind": kind or previous.get("kind", "episode"),
        "custom_name": custom_name or previous.get("custom_name") or "",
        "subscription_key": subscription_key
        or previous.get("subscription_key", ""),
        "attempts": attempts,
        "time": now_text(),
    }
    if save_failed_queue(items):
        log_event(
            "FAILED",
            f"Antrean: {title or url} "
            f"(ep {episode or '-'}) - {reason or 'gagal'}",
        )
        max_attempts = SETTINGS.get("retry_max_attempts", 0)
        if max_attempts and attempts == max_attempts:
            notify(
                "Antrean gagal",
                f"{title or url}"
                + (f" ep {episode}" if episode else "")
                + f" berhenti dicoba otomatis setelah {attempts}x gagal. "
                "Coba manual lewat menu Antrean gagal.",
            )
        return True
    return False


def remove_failed(url):
    key = _failed_key(url)
    items = load_failed_queue()
    if key not in items:
        return False
    items.pop(key, None)
    return save_failed_queue(items)


def failed_count():
    return len(load_failed_queue())


def _update_subscription_after_retry(entry):
    sub_key = str(entry.get("subscription_key") or "").strip()
    episode = entry.get("episode") or 0
    if not sub_key:
        return
    try:
        episode = int(episode)
    except (TypeError, ValueError):
        return
    subscriptions = load_subscriptions()
    sub = subscriptions.get(sub_key)
    if not isinstance(sub, dict):
        return
    try:
        last_episode = int(sub.get("last_episode", 0))
    except (TypeError, ValueError):
        last_episode = 0
    if episode > last_episode:
        sub["last_episode"] = episode
        sub["last_checked"] = now_text()
        save_subscriptions(subscriptions)


def retry_ready(entry):
    """Apakah item antrean boleh dicoba otomatis sekarang? (siap, alasan)."""
    try:
        attempts = max(1, int(entry.get("attempts", 1)))
    except (TypeError, ValueError):
        attempts = 1

    max_attempts = SETTINGS.get("retry_max_attempts", 0)
    if max_attempts and attempts >= max_attempts:
        return False, (
            f"sudah {attempts}x gagal (batas {max_attempts}); coba manual "
            "lewat menu Antrean gagal"
        )

    base_minutes = SETTINGS.get("retry_backoff_minutes", 0)
    if base_minutes > 0:
        # Jeda berlipat dua tiap kegagalan, maksimal 24 jam.
        wait = min(base_minutes * 2 ** (attempts - 1), 24 * 60) * 60
        try:
            last = time.mktime(
                time.strptime(entry.get("time", ""), "%Y-%m-%d %H:%M:%S")
            )
        except (ValueError, TypeError, OverflowError):
            last = 0
        remaining = last + wait - time.time()
        if remaining > 0:
            return False, f"jeda retry, sekitar {int(remaining // 60) + 1} menit lagi"

    return True, ""


def retry_failed_queue(auto=False, respect_backoff=False):
    """Coba ulang antrean gagal. Return (sukses, gagal).

    respect_backoff=True (mode --watch/--schedule): item yang masih dalam
    jeda atau sudah melewati batas percobaan dilewati. Retry manual
    (menu / --retry-failed) selalu mencoba semuanya.
    """
    items = load_failed_queue()
    if not items:
        emit("\n[i] Antrean gagal kosong.")
        return 0, 0

    emit(f"\n[+] Mencoba ulang {len(items)} item antrean gagal...")
    success = 0
    failed = 0
    deferred = 0

    for key, entry in sorted(
        items.items(), key=lambda item: item[1].get("time", "")
    ):
        url = entry.get("url", "")
        title = entry.get("title") or key
        episode = entry.get("episode") or 0

        if respect_backoff:
            ready, why = retry_ready(entry)
            if not ready:
                deferred += 1
                emit(
                    f"[i] {title}"
                    + (f" - episode {episode}" if episode else "")
                    + f": ditunda ({why})."
                )
                continue

        emit("\n" + "-" * 55)
        emit(f"[+] {title}" + (f" - episode {episode}" if episode else ""))
        emit(f"    {url}")
        emit(f"    Percobaan ke-{int(entry.get('attempts', 1)) + 1}")

        if not url:
            entry["attempts"] = int(entry.get("attempts", 1)) + 1
            entry["time"] = now_text()
            entry["reason"] = "URL kosong"
            failed += 1
            continue

        folder = entry.get("folder") or DOWNLOAD_DIR
        custom_name = entry.get("custom_name") or None
        sukses = False
        chosen = None

        if entry.get("kind") == "direct":
            sukses = download_file(url, folder, custom_name)
            if not sukses:
                entry["reason"] = download_failure_reason(
                    "Download langsung gagal"
                )
        else:
            links = extract_links_from_episode(url)
            if not links:
                entry["reason"] = "Link unduhan tidak ditemukan"
            else:
                sukses, chosen = download_with_fallback(
                    links,
                    folder,
                    referer=url,
                    quality_pref=entry.get("quality"),
                    source_pref=entry.get("source"),
                    custom_name=custom_name,
                )
                if not sukses:
                    entry["reason"] = download_failure_reason()

        if sukses:
            entry_obj = {
                "url": url,
                "title": entry.get("title", ""),
                "quality": chosen["quality"] if chosen else "",
                "source": chosen["label"] if chosen else "",
                "folder": folder,
            }
            note = mirror_choice_note(
                chosen,
                quality_pref=entry.get("quality"),
                source_pref=entry.get("source"),
            )
            if note:
                emit(f"[i] Preferensi diganti: {note}.")
                log_event(
                    "FAILED",
                    f"Retry {entry_obj['title'] or url}: {note}",
                )
            mark_downloaded(
                url,
                title=entry_obj["title"],
                quality=entry_obj["quality"],
                source=entry_obj["source"],
                folder=folder,
            )
            _update_subscription_after_retry(entry)
            items.pop(key, None)
            save_failed_queue(items)
            success += 1
            emit("[✓] Berhasil dan dihapus dari antrean.")
        else:
            try:
                entry["attempts"] = int(entry.get("attempts", 1)) + 1
            except (TypeError, ValueError):
                entry["attempts"] = 1
            entry["time"] = now_text()
            items[key] = entry
            save_failed_queue(items)
            failed += 1
            emit("[!] Masih gagal; tetap di antrean.")
            if _DOWNLOAD_CANCELLED:
                emit("[i] Dibatalkan pengguna; sisa antrean dilewati.")
                break

    emit(
        f"\n[i] Retry selesai: {success} berhasil, {failed} masih gagal"
        + (f", {deferred} ditunda." if deferred else ".")
    )
    log_event(
        "FAILED",
        f"Retry antrean: {success} berhasil, {failed} gagal, "
        f"{deferred} ditunda",
    )
    if success or failed:
        notify(
            "Antrean gagal",
            f"Retry selesai: {success} berhasil, {failed} masih gagal.",
        )
    return success, failed


def handle_failed_queue():
    items = load_failed_queue()
    if not items:
        print("\n[i] Antrean gagal kosong. Mantap!")
        return

    print(f"\n[+] {len(items)} item di antrean gagal:")
    for index, (key, entry) in enumerate(
        sorted(items.items(), key=lambda item: item[1].get("time", "")),
        start=1,
    ):
        label = entry.get("title") or key
        episode = entry.get("episode")
        if episode:
            label += f" - episode {episode}"
        print(f"\n{index}. {label}")
        print(f"   Alasan   : {entry.get('reason') or '-'}")
        print(f"   Percobaan: {entry.get('attempts', 1)}")
        if not retry_ready(entry)[0]:
            print(f"   Catatan  : {retry_ready(entry)[1]}")
        print(f"   URL      : {entry.get('url') or '-'}")

    print("\n1. Coba ulang semua")
    print("2. Hapus semua antrean")
    print("3. Kembali")
    pilih = input("Pilih [3]: ").strip() or "3"

    if pilih == "1":
        retry_failed_queue(auto=True)
    elif pilih == "2":
        konfirmasi = input("Hapus semua antrean gagal? [y/N]: ").strip()
        if konfirmasi.lower() in ("y", "ya", "yes"):
            save_failed_queue({})
            print("[✓] Antrean gagal dibersihkan.")
        else:
            print("[i] Dibatalkan.")


# ============ BACKUP LENGKAP & STATISTIK ============

FULL_BACKUP_FILES = (
    ("config.json", CONFIG_FILE),
    ("subscriptions.json", SUBSCRIPTION_FILE),
    ("history.json", HISTORY_FILE),
    ("failed.json", FAILED_FILE),
)

# Nilai rahasia di config yang tidak ikut backup kecuali diminta eksplisit.
SECRET_SETTINGS_KEYS = (
    "notify_telegram_token",
    "notify_webhook",
)


def default_backup_path():
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return os.path.join(BACKUP_DIR, f"kurama-backup-{stamp}.zip")


def _prune_backup_files(folder, prefix, suffix, keep=10):
    try:
        names = sorted(
            (
                name
                for name in os.listdir(folder)
                if name.startswith(prefix) and name.endswith(suffix)
            ),
            reverse=True,
        )
        for name in names[keep:]:
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass
    except OSError:
        pass


def create_full_backup(path=None, interactive=True, redact_secrets=False):
    """Bungkus config, langganan, riwayat, dan antrean jadi satu ZIP.

    ``redact_secrets`` membuang token Telegram/webhook dari config.json.
    Aplikasi Android memakainya sebagai bawaan agar backup yang dibagikan
    tidak membocorkan kredensial.
    """
    if path is None:
        path = default_backup_path()
    path = os.path.abspath(os.path.expanduser(str(path)))
    if os.path.isdir(path):
        path = os.path.join(path, os.path.basename(default_backup_path()))

    if interactive and not confirm_overwrite(path):
        emit("[i] Backup dibatalkan.")
        return False

    manifest = {
        "app": APP_NAME,
        "app_version": VERSION,
        "format": "kurama-dl-full-backup",
        "format_version": 1,
        "created_at": now_text(),
        "files": [],
        "redacted": False,
    }

    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        temp_path = path + ".tmp"
        with zipfile.ZipFile(
            temp_path, "w", compression=zipfile.ZIP_DEFLATED
        ) as archive:
            for name, source in FULL_BACKUP_FILES:
                if not os.path.isfile(source):
                    continue
                written = False
                if redact_secrets and name == "config.json":
                    try:
                        with open(source, "r", encoding="utf-8") as file:
                            config = json.load(file)
                    except (OSError, json.JSONDecodeError):
                        config = None
                    if isinstance(config, dict):
                        for key in SECRET_SETTINGS_KEYS:
                            config.pop(key, None)
                        # Tanpa token, kendali bot tidak bisa dipakai.
                        config["telegram_control"] = False
                        archive.writestr(
                            name,
                            json.dumps(config, indent=2, ensure_ascii=False),
                        )
                        manifest["redacted"] = True
                        written = True
                    else:
                        emit(
                            "[!] config.json tidak bisa dibaca sebagai objek "
                            "JSON; file dilewati agar token tidak bocor."
                        )
                        continue
                if not written:
                    archive.write(source, arcname=name)
                manifest["files"].append(name)
            archive.writestr(
                "manifest.json",
                json.dumps(manifest, indent=2, ensure_ascii=False),
            )
        restrict_file_permissions(temp_path)
        os.replace(temp_path, path)
    except (OSError, zipfile.BadZipFile) as err:
        try:
            if os.path.exists(path + ".tmp"):
                os.remove(path + ".tmp")
        except OSError:
            pass
        emit(f"\n[!] Gagal membuat backup lengkap: {err}")
        return False

    _prune_backup_files(BACKUP_DIR, "kurama-backup-", ".zip", keep=10)
    emit(f"\n[✓] Backup lengkap dibuat: {path}")
    emit(f"[i] Isi: {', '.join(manifest['files']) or '-'}")
    emit(f"[i] Ukuran: {format_size(os.path.getsize(path))}")
    if redact_secrets:
        emit(
            "[i] Token Telegram/webhook tidak disertakan di backup ini."
        )
    elif "config.json" in manifest["files"] and (
        SETTINGS.get("notify_telegram_token")
        or SETTINGS.get("notify_webhook")
    ):
        emit(
            "[!] Backup ini berisi token/webhook notifikasi (plaintext). "
            "Simpan hanya di tempat aman dan jangan dibagikan."
        )
    log_event("BACKUP", f"Backup lengkap: {path}")
    return True


def _read_backup_member(archive, name):
    try:
        return archive.read(name)
    except KeyError:
        return None


def restore_full_backup(path, interactive=True, preserve_secrets=False):
    """Pulihkan file dari backup ZIP; data lama diamankan dulu.

    ``preserve_secrets`` mempertahankan token Telegram/webhook yang sedang
    aktif bila backup tidak memuatnya (mis. backup Android tanpa token).
    """
    path = os.path.abspath(os.path.expanduser(str(path)))
    if not os.path.isfile(path):
        emit(f"\n[!] File backup tidak ditemukan: {path}")
        return False

    try:
        with zipfile.ZipFile(path, "r") as archive:
            manifest_raw = _read_backup_member(archive, "manifest.json")
            manifest = (
                json.loads(manifest_raw.decode("utf-8"))
                if manifest_raw
                else {}
            )
            if manifest.get("format") not in (
                None,
                "kurama-dl-full-backup",
            ):
                emit("[!] Format backup tidak dikenali.")
                return False

            contents = {}
            for name, _target in FULL_BACKUP_FILES:
                raw = _read_backup_member(archive, name)
                if raw is None:
                    continue
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as err:
                    emit(f"[!] File {name} di backup rusak: {err}")
                    return False
                contents[name] = parsed
    except (OSError, zipfile.BadZipFile) as err:
        emit(f"\n[!] Gagal membaca backup: {err}")
        return False

    if not contents:
        emit("\n[!] Backup tidak berisi file data yang dikenal.")
        return False

    if preserve_secrets and isinstance(contents.get("config.json"), dict):
        restored_config = contents["config.json"]
        for key in SECRET_SETTINGS_KEYS:
            if key not in restored_config:
                restored_config[key] = SETTINGS.get(key, "")

    if interactive and not ANDROID:
        emit(f"\n[i] Backup: {path}")
        emit(f"[i] File yang akan dipulihkan: {', '.join(contents)}")
        answer = input(
            "Timpa data saat ini dengan isi backup? [y/N]: "
        ).strip().lower()
        if answer not in ("y", "ya", "yes"):
            emit("[i] Restore dibatalkan.")
            return False

    # Amankan data saat ini dulu.
    stamp = time.strftime("%Y%m%d-%H%M%S")
    safety_dir = os.path.join(BACKUP_DIR, f"sebelum-restore-{stamp}")
    try:
        os.makedirs(safety_dir, exist_ok=True)
        for name, source in FULL_BACKUP_FILES:
            if os.path.isfile(source):
                copy_path = os.path.join(safety_dir, name)
                shutil.copy2(source, copy_path)
                if name == "config.json":
                    restrict_file_permissions(copy_path)
    except OSError as err:
        emit(f"[!] Gagal membuat cadangan pengaman: {err}")
        return False

    target_map = dict(FULL_BACKUP_FILES)
    written = []
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        for name, data in contents.items():
            target = target_map[name]
            temp_path = target + ".tmp"
            with open(temp_path, "w", encoding="utf-8") as file:
                json.dump(data, file, indent=2, ensure_ascii=False)
            if name == "config.json":
                restrict_file_permissions(temp_path)
            os.replace(temp_path, target)
            written.append(name)
    except OSError as err:
        emit(f"\n[!] Gagal memulihkan data: {err}")
        emit(f"[i] Cadangan data lama: {safety_dir}")
        return False

    emit(f"\n[✓] Restore selesai: {', '.join(written)}")
    emit(f"[i] Data lama diamankan di: {safety_dir}")
    emit("[i] Tutup lalu buka ulang aplikasi agar semua pengaturan dipakai.")
    log_event("BACKUP", f"Restore dari {path}: {', '.join(written)}")
    return True


def _walk_download_files():
    files = []
    if not os.path.isdir(DOWNLOAD_DIR):
        return files
    for root, _dirs, names in os.walk(DOWNLOAD_DIR):
        for name in names:
            path = os.path.join(root, name)
            try:
                size = os.path.getsize(path)
            except OSError:
                size = 0
            files.append((path, size))
    return files


def collect_stats():
    history = load_history()
    failed = load_failed_queue()
    subscriptions = load_subscriptions()
    files = _walk_download_files()

    total_bytes = sum(size for _path, size in files)
    media_files = [
        (path, size)
        for path, size in files
        if os.path.splitext(path)[1].lower()
        in (".mkv", ".mp4", ".webm", ".mov", ".avi", ".ts")
    ]
    partial_files = [item for item in files if item[0].endswith(".part")]

    by_source = {}
    by_quality = {}
    for entry in history.values():
        source = entry.get("source") or "Tidak diketahui"
        quality = entry.get("quality") or "Tidak diketahui"
        by_source[source] = by_source.get(source, 0) + 1
        by_quality[quality] = by_quality.get(quality, 0) + 1

    log_counts = {
        "download_ok": 0,
        "download_fail": 0,
        "subscription": 0,
        "verify_fail": 0,
        "failed_queue": 0,
    }
    for line in collect_log_lines(include_archives=True):
        if "[DOWNLOAD] Sukses" in line:
            log_counts["download_ok"] += 1
        elif "[DOWNLOAD] Gagal" in line:
            log_counts["download_fail"] += 1
        elif "[SUBSCRIPTION]" in line:
            log_counts["subscription"] += 1
        elif "[VERIFY]" in line and "Gagal" in line:
            log_counts["verify_fail"] += 1
        elif "[FAILED]" in line and "Antrean:" in line:
            log_counts["failed_queue"] += 1

    free = free_space_bytes(DOWNLOAD_DIR)
    return {
        "history": history,
        "failed": failed,
        "subscriptions": subscriptions,
        "files": files,
        "media_files": media_files,
        "partial_files": partial_files,
        "total_bytes": total_bytes,
        "by_source": by_source,
        "by_quality": by_quality,
        "log_counts": log_counts,
        "free": free,
    }


def build_stats_lines(stats=None):
    stats = stats or collect_stats()
    lines = [
        f"{APP_NAME} v{VERSION} - Laporan Statistik",
        f"Dibuat: {now_text()}",
        "",
        "== UNDUHAN ==",
        f"File di folder       : {len(stats['files'])}",
        f"File media           : {len(stats['media_files'])}",
        f"File .part           : {len(stats['partial_files'])}",
        f"Total ukuran         : {format_size(stats['total_bytes'])}",
        f"Ruang disk tersedia  : {format_size(stats['free'])}",
        f"Riwayat unduhan      : {len(stats['history'])}",
        "",
        "== LANGGANAN & ANTREAN ==",
        f"Langganan anime      : {len(stats['subscriptions'])}",
        f"Antrean gagal        : {len(stats['failed'])}",
        "",
        "== LOG ==",
        f"Download sukses      : {stats['log_counts']['download_ok']}",
        f"Download gagal       : {stats['log_counts']['download_fail']}",
        f"Event langganan      : {stats['log_counts']['subscription']}",
        f"Verifikasi gagal     : {stats['log_counts']['verify_fail']}",
        f"Masuk antrean gagal  : {stats['log_counts']['failed_queue']}",
        "",
        "== SUMBER MIRROR (RIWAYAT) ==",
    ]
    if stats["by_source"]:
        for source, count in sorted(
            stats["by_source"].items(), key=lambda item: -item[1]
        ):
            lines.append(f"{source:<20}: {count}")
    else:
        lines.append("(belum ada data)")

    lines.append("")
    lines.append("== KUALITAS (RIWAYAT) ==")
    if stats["by_quality"]:
        for quality, count in sorted(
            stats["by_quality"].items(), key=lambda item: -item[1]
        ):
            lines.append(f"{quality:<20}: {count}")
    else:
        lines.append("(belum ada data)")

    if stats["failed"]:
        lines.append("")
        lines.append("== DETAIL ANTREAN GAGAL ==")
        for key, entry in sorted(
            stats["failed"].items(),
            key=lambda item: item[1].get("time", ""),
        ):
            lines.append(
                f"- {entry.get('title') or key} "
                f"(ep {entry.get('episode') or '-'}): "
                f"{entry.get('reason') or 'gagal'}"
            )

    return lines


def show_stats(export=None, interactive=True):
    stats = collect_stats()
    for line in build_stats_lines(stats):
        print(line)

    if export is None and interactive:
        answer = input(
            "\nExport laporan ini ke file teks? [y/N]: "
        ).strip().lower()
        if answer not in ("y", "ya", "yes"):
            return True
        export = default_export_path("kurama-stats", "txt")
        path = ask_export_path("Lokasi laporan statistik", export)
        if not confirm_overwrite(path):
            print("[i] Export dibatalkan.")
            return True
    elif export == "":
        return True

    if export:
        path = os.path.abspath(os.path.expanduser(str(export)))
        if not write_export_text(path, build_stats_lines(stats)):
            return False
        print(f"\n[✓] Laporan diekspor: {path}")
        log_event("STATS", f"Laporan statistik: {path}")
    return True


def rename_folders_with_spaces():
    """Rapikan nama folder lama agar memakai spasi, bukan underscore."""
    if not os.path.isdir(DOWNLOAD_DIR):
        print("[i] Folder unduhan belum ada.")
        return

    try:
        names = sorted(os.listdir(DOWNLOAD_DIR))
    except OSError as err:
        print(f"[!] Gagal membaca folder: {err}")
        return

    planned = []
    for name in names:
        path = os.path.join(DOWNLOAD_DIR, name)
        if not os.path.isdir(path) or os.path.islink(path):
            continue

        new_name = safe_folder_name(name)
        if new_name == name:
            continue

        target = os.path.join(DOWNLOAD_DIR, new_name)
        if os.path.exists(target):
            print(f"[!] Lewati '{name}': '{new_name}' sudah ada.")
            continue
        planned.append((path, target))

    if not planned:
        print("[i] Semua nama folder sudah rapi (memakai spasi).")
        return

    print(f"\n[+] {len(planned)} folder akan dirapikan:")
    for old_path, new_path in planned:
        print(f"  - {os.path.basename(old_path)}")
        print(f"    -> {os.path.basename(new_path)}")

    konfirmasi = input("\nRename sekarang? [y/N]: ").strip().lower()
    if konfirmasi not in ("y", "ya", "yes"):
        print("[i] Dibatalkan.")
        return

    done = 0

    for old_path, new_path in planned:
        try:
            os.rename(old_path, new_path)
        except OSError as err:
            print(f"[!] Gagal rename '{os.path.basename(old_path)}': {err}")
            continue

        done += 1
        rebase_history_folders(old_path, new_path)

    print(f"[✓] {done} folder dirapikan.")


def rebase_history_folders(old_path, new_path):
    """Pindahkan path folder di riwayat setelah folder di-rename."""
    history = load_history()
    changed = False
    for entry in history.values():
        folder = entry.get("folder", "")
        if not folder:
            continue
        if folder == old_path or folder.startswith(old_path + os.sep):
            entry["folder"] = new_path + folder[len(old_path):]
            changed = True

    if changed:
        save_history(history)
        print("[i] Path folder di riwayat ikut diperbarui.")
    return changed


def migrate_legacy_download_dir():
    """Rapikan folder default lama (pakai underscore) jadi memakai spasi."""
    global DOWNLOAD_DIR

    current = os.path.abspath(DOWNLOAD_DIR)
    parent = os.path.dirname(current)
    base = os.path.basename(current)

    if base == LEGACY_DOWNLOAD_DIR_NAME:
        old_path = current
        new_path = os.path.join(parent, DEFAULT_DOWNLOAD_DIR_NAME)
    elif base == DEFAULT_DOWNLOAD_DIR_NAME and not SETTINGS.get(
        "download_dir"
    ):
        # Config kosong: folder default lama di lokasi yang sama ikut dirapikan.
        old_path = os.path.join(parent, LEGACY_DOWNLOAD_DIR_NAME)
        new_path = current
    else:
        return

    renamed = False
    if not os.path.exists(new_path):
        if os.path.isdir(old_path):
            try:
                os.rename(old_path, new_path)
            except OSError as err:
                print(f"[!] Gagal merapikan folder unduhan lama: {err}")
                return
            renamed = True
    elif os.path.exists(old_path):
        # Dua-duanya ada; jangan gabung otomatis supaya data tidak tercampur.
        return

    DOWNLOAD_DIR = new_path
    if (
        SETTINGS.get("download_dir")
        and SETTINGS["download_dir"] != new_path
    ):
        SETTINGS["download_dir"] = new_path
        save_settings(SETTINGS)
    if renamed:
        rebase_history_folders(old_path, new_path)
        print(f"[i] Folder unduhan dirapikan: {new_path}")


def show_history():
    """Tampilkan riwayat unduhan dan izinkan hapus entri."""
    purge_old_history(quiet=False)
    entries = load_history()
    if not entries:
        print("\n[i] Belum ada riwayat unduhan.")
        return

    items = sorted(
        entries.items(),
        key=lambda item: item[1].get("time", ""),
        reverse=True,
    )

    print(f"\n[+] {len(items)} riwayat unduhan (terbaru dulu):")
    for index, (key, entry) in enumerate(items, start=1):
        print(f"\n{index}. {entry.get('title') or key}")
        quality = entry.get("quality") or "-"
        source = entry.get("source") or "-"
        print(f"   Kualitas/sumber : {quality} · {source}")
        print(f"   Waktu           : {entry.get('time') or '-'}")
        print(f"   Folder          : {entry.get('folder') or '-'}")
        print(f"   URL             : {entry.get('url') or key}")

    pilih = input(
        "\nNomor yang ingin dihapus (Enter = kembali, 0 = hapus semua): "
    ).strip()
    if not pilih:
        return

    if pilih == "0":
        konfirmasi = input(
            "Hapus semua riwayat unduhan? [y/N]: "
        ).strip().lower()
        if konfirmasi in ("y", "ya", "yes"):
            save_history({})
            print("[✓] Riwayat unduhan dibersihkan.")
        else:
            print("[i] Dibatalkan.")
        return

    if not pilih.isdigit() or not (1 <= int(pilih) <= len(items)):
        print("[!] Nomor di luar jangkauan.")
        return

    key, entry = items[int(pilih) - 1]
    konfirmasi = input(
        f"Hapus riwayat '{entry.get('title') or key}'? [y/N]: "
    ).strip().lower()
    if konfirmasi not in ("y", "ya", "yes"):
        print("[i] Dibatalkan.")
        return

    entries.pop(key, None)
    if save_history(entries):
        print("[✓] Entri riwayat dihapus.")


def normalize_anime_url(url):
    """Ubah URL episode/batch/anime menjadi URL halaman detail anime."""
    parsed = urlparse(url)
    match = re.match(r"^(/anime/\d+)(?:/([^/]+))?", parsed.path, re.IGNORECASE)
    if not match:
        return None

    path = match.group(1)
    if match.group(2):
        path += f"/{match.group(2)}"
    return adapt_site_url(f"{parsed.scheme}://{parsed.netloc}{path}")


def sorted_subscription_items(subscriptions):
    return sorted(
        subscriptions.items(),
        key=lambda item: item[1].get("title", "").lower(),
    )


def select_preference(title, options, current):
    """Pilih preferensi lewat nomor; Enter = pertahankan nilai sekarang."""
    print(f"\n{title}:")
    for index, option in enumerate(options, start=1):
        marker = " (aktif)" if option.lower() == str(current).lower() else ""
        print(f"  {index}. {option}{marker}")

    while True:
        choice = input(
            f"Pilih nomor [1-{len(options)}] (Enter = {current}): "
        ).strip()
        if not choice:
            return current
        if choice.isdigit() and 1 <= int(choice) <= len(options):
            return options[int(choice) - 1]
        print("[!] Pilihan tidak valid. Masukkan nomor yang tersedia.")


SUB_MODES = (
    ("Auto download", "auto"),
    ("Notify saja", "notify"),
    ("Nonaktif", "off"),
)


def choose_subscription_mode(current="auto"):
    labels = [label for label, _value in SUB_MODES]
    values = dict(SUB_MODES)
    current_label = next(
        (label for label, value in SUB_MODES if value == current),
        "Auto download",
    )
    label = select_preference("Mode langganan", labels, current_label)
    return values[label]


def prompt_subscription_limit(current=0):
    try:
        current = max(0, int(current))
    except (TypeError, ValueError):
        current = 0
    text = input(
        f"Batas maksimal episode baru per cek [0 = semua, {current}]: "
    ).strip()
    if not text:
        return current
    if not text.isdigit():
        print("[!] Nilai tidak valid; batas lama dipakai.")
        return current
    return int(text)


def add_anime_subscription(anime_url, info=None, episode_url=""):
    """Tambah satu anime ke langganan; info bisa dipakai ulang dari pencarian."""
    info = info or fetch_anime_info(anime_url)
    if not info or not info["episodes"]:
        print("[!] Gagal mengambil daftar episode anime.")
        return False

    key = info["anime_id"] or anime_url
    subscriptions = load_subscriptions()

    if key in subscriptions:
        print(f"[i] Sudah berlangganan: {subscriptions[key].get('title', key)}")
        print("[i] Gunakan menu Ubah preferensi kalau ingin mengganti kualitas/sumber.")
        return False

    latest = info["episodes"][-1][0]
    print(f"\n[+] Anime : {info['title']}")
    print(f"[+] Episode terbaru: {latest}")

    # Kalau user menempel URL episode, pakai nomor episode itu sebagai
    # default episode terakhir yang sudah ditonton.
    default_last = latest
    episode_match = re.search(
        r"/episode/(\d+)", urlparse(episode_url or anime_url).path, re.IGNORECASE
    )
    if episode_match:
        default_last = min(int(episode_match.group(1)), latest)

    terakhir = input(
        f"Episode terakhir yang sudah ditonton [{default_last}]: "
    ).strip()
    if terakhir.isdigit():
        last_episode = min(int(terakhir), latest)
    else:
        last_episode = default_last

    quality = select_preference(
        "Kualitas favorit", SUBSCRIPTION_QUALITIES, DEFAULT_SUB_QUALITY
    )
    source = select_preference(
        "Sumber favorit", SUBSCRIPTION_SOURCES, DEFAULT_SUB_SOURCE
    )
    mode = choose_subscription_mode(
        SETTINGS.get("default_sub_mode", "auto")
    )
    max_episodes = prompt_subscription_limit(
        SETTINGS.get("default_sub_max_episodes", 0)
    )

    subscriptions[key] = {
        "anime_id": info["anime_id"],
        "title": info["title"],
        "url": anime_url,
        "last_episode": last_episode,
        "latest_episode": latest,
        "quality": quality,
        "source": source,
        "mode": mode,
        "max_episodes": max_episodes,
        "added_at": now_text(),
        "last_checked": "",
    }

    if save_subscriptions(subscriptions):
        log_event(
            "SUBSCRIPTION",
            f"Tambah: {info['title']} (episode {last_episode}, "
            f"{quality} via {source})",
        )
        print(f"\n[✓] Langganan ditambahkan: {info['title']}")
        print(f"[i] Memantau episode setelah episode {last_episode}.")
        if not source.lower().startswith("extra 1"):
            print(
                "[!] Sumber selain Extra 1 (pixeldrain) mungkin bukan "
                "direct download. Gunakan Extra 1 untuk hasil terbaik."
            )
        return True
    return False


def add_subscription():
    print("\n" + "-" * 55)
    url = input("URL anime atau URL episode: ").strip()
    if not url.startswith(("http://", "https://")):
        print("[!] URL tidak valid.")
        return

    anime_url = normalize_anime_url(url)
    if not anime_url:
        print("[!] URL bukan halaman anime/episode Kuramanime.")
        return

    add_anime_subscription(anime_url, episode_url=url)


def list_subscriptions(subscriptions=None):
    subscriptions = (
        subscriptions if subscriptions is not None else load_subscriptions()
    )

    if not subscriptions:
        print("\n[i] Belum ada langganan anime.")
        return []

    items = sorted_subscription_items(subscriptions)
    print(f"\n[+] {len(items)} langganan anime:")

    for idx, (key, sub) in enumerate(items, start=1):
        title = sub.get("title", key)
        last_episode = sub.get("last_episode", "?")
        latest_episode = sub.get("latest_episode", "?")
        quality = sub.get("quality", DEFAULT_SUB_QUALITY)
        source = sub.get("source", DEFAULT_SUB_SOURCE)
        last_checked = sub.get("last_checked") or "-"
        mode = sub.get("mode") or "auto"
        mode_label = next(
            (label for label, value in SUB_MODES if value == mode), mode
        )
        max_episodes = sub.get("max_episodes", 0) or 0

        print(f"\n{idx}. {title}")
        print(f"   Episode terakhir : {last_episode} (terbaru: {latest_episode})")
        print(f"   Preferensi       : {quality} via {source}")
        print(
            f"   Mode             : {mode_label} "
            f"(batas {max_episodes or 'semua'} episode/cek)"
        )
        print(f"   Terakhir dicek   : {last_checked}")
        print(f"   URL              : {sub.get('url', '-')}")

    return items


def remove_subscription():
    subscriptions = load_subscriptions()
    items = list_subscriptions(subscriptions)
    if not items:
        return

    pilih = input(
        "\nNomor langganan yang ingin dihapus (Enter = batal): "
    ).strip()
    if not pilih:
        return
    if not pilih.isdigit():
        print("[!] Pilihan tidak valid.")
        return

    nomor = int(pilih)
    if not (1 <= nomor <= len(items)):
        print("[!] Nomor di luar jangkauan.")
        return

    key, sub = items[nomor - 1]
    konfirmasi = input(
        f"Hapus langganan '{sub.get('title', key)}'? [y/N]: "
    ).strip().lower()
    if konfirmasi not in ("y", "ya", "yes"):
        print("[i] Dibatalkan.")
        return

    subscriptions.pop(key, None)
    if save_subscriptions(subscriptions):
        log_event(
            "SUBSCRIPTION",
            f"Hapus: {sub.get('title', key)}",
        )
        print(f"[✓] Langganan dihapus: {sub.get('title', key)}")


def edit_subscription_preferences():
    subscriptions = load_subscriptions()
    items = list_subscriptions(subscriptions)
    if not items:
        return

    pilih = input(
        "\nNomor langganan yang diubah (Enter = batal): "
    ).strip()
    if not pilih:
        return
    if not pilih.isdigit():
        print("[!] Pilihan tidak valid.")
        return

    nomor = int(pilih)
    if not (1 <= nomor <= len(items)):
        print("[!] Nomor di luar jangkauan.")
        return

    key, sub = items[nomor - 1]
    print(f"\n[i] Mengubah preferensi: {sub.get('title', key)}")

    quality = select_preference(
        "Kualitas favorit",
        SUBSCRIPTION_QUALITIES,
        sub.get("quality", DEFAULT_SUB_QUALITY),
    )
    source = select_preference(
        "Sumber favorit",
        SUBSCRIPTION_SOURCES,
        sub.get("source", DEFAULT_SUB_SOURCE),
    )
    mode = choose_subscription_mode(sub.get("mode", "auto"))
    max_episodes = prompt_subscription_limit(sub.get("max_episodes", 0))

    sub["quality"] = quality
    sub["source"] = source
    sub["mode"] = mode
    sub["max_episodes"] = max_episodes

    if save_subscriptions(subscriptions):
        mode_label = next(
            (label for label, value in SUB_MODES if value == mode), mode
        )
        log_event(
            "SUBSCRIPTION",
            f"Ubah preferensi: {sub.get('title', key)} → "
            f"{quality} via {source}, mode {mode}",
        )
        print(f"[✓] Preferensi diperbarui: {quality} via {source}")
        print(f"[i] Mode: {mode_label}, batas episode: {max_episodes or 'semua'}")


def parse_quality(text):
    """Pisahkan format dan resolusi dari teks kualitas."""
    text = (text or "").lower()
    format_match = re.search(r"\b(mkv|mp4)\b", text)
    resolution_match = re.search(r"(\d{3,4})p\b", text)
    return (
        format_match.group(1) if format_match else None,
        int(resolution_match.group(1)) if resolution_match else None,
    )


def choose_subscription_link(links, quality_pref, source_pref):
    """Pilih link yang paling cocok dengan preferensi langganan.

    Format (MKV/MP4) lebih diutamakan daripada resolusi. Kalau pengguna
    memilih "MKV 480p" dan mirror itu tidak ada, engine memakai MKV
    resolusi lain, bukan MP4 480p. Urutan cadangan:
    1. format + resolusi yang sama,
    2. format yang sama dengan resolusi terdekat,
    3. resolusi yang sama dengan format lain,
    4. resolusi tertinggi yang tersedia.
    """
    candidates = [item for item in links if item["url"]]
    if not candidates:
        return None

    quality = (quality_pref or "").strip().lower()
    source = (source_pref or "").strip().lower()
    want_format, want_resolution = parse_quality(quality)

    def match_source(item):
        return not source or item["label"].lower().startswith(source)

    def match_quality(item):
        if not quality:
            return True
        if want_format is None and want_resolution is None:
            return quality in item["quality"].lower()

        item_format, item_resolution = parse_quality(item["quality"])
        if want_format and item_format != want_format:
            return False
        if want_resolution is not None and item_resolution != want_resolution:
            return False
        return True

    def pick_group(items):
        source_items = [item for item in items if match_source(item)]
        return (source_items or items)[0]

    def resolution_of(item):
        return parse_quality(item["quality"])[1] or 0

    def format_of(item):
        return parse_quality(item["quality"])[0]

    def closest_resolution(items):
        """Resolusi terdekat; kalau seri, ambil yang lebih tinggi."""
        return min(
            items,
            key=lambda item: (
                abs(resolution_of(item) - (want_resolution or 0)),
                -resolution_of(item),
            ),
        )

    preferred = [item for item in candidates if match_quality(item)]
    if preferred:
        # Kalau hanya format yang disebut (misal "MKV"), ambil resolusi
        # tertinggi dari format tersebut.
        if quality and want_resolution is None:
            best_resolution = max(resolution_of(item) for item in preferred)
            preferred = [
                item for item in preferred
                if resolution_of(item) == best_resolution
            ]
        return pick_group(preferred)

    if quality:
        # 1) Format yang sama, resolusi terdekat. Ini yang membuat pilihan
        #    "MKV 480p" tidak diam-diam berubah menjadi MP4 480p.
        if want_format:
            same_format = [
                item for item in candidates
                if format_of(item) == want_format
            ]
            if same_format:
                best = closest_resolution(same_format)
                return pick_group(
                    [
                        item for item in same_format
                        if resolution_of(item) == resolution_of(best)
                    ]
                )

        # 2) Resolusi sama dengan format lain.
        if want_resolution is not None:
            same_resolution = [
                item for item in candidates
                if resolution_of(item) == want_resolution
            ]
            if same_resolution:
                return pick_group(same_resolution)

        # 3) Terakhir: resolusi tertinggi keseluruhan.
        best_resolution = max(resolution_of(item) for item in candidates)
        best = [
            item for item in candidates
            if resolution_of(item) == best_resolution
        ]
        return pick_group(best)

    return pick_group(candidates)


def mirror_choice_note(chosen, quality_pref=None, source_pref=None):
    """Jelaskan kalau mirror terpilih berbeda dari preferensi pengguna."""
    if not chosen:
        return ""

    quality = (quality_pref or "").strip()
    source = (source_pref or "").strip()
    actual_quality = str(chosen.get("quality") or "").strip()
    actual_source = str(chosen.get("label") or "").strip()

    notes = []
    want_format, want_resolution = parse_quality(quality)
    got_format, got_resolution = parse_quality(actual_quality)
    if quality and (
        (want_format and got_format != want_format)
        or (want_resolution is not None and got_resolution != want_resolution)
    ):
        notes.append(f"kualitas diminta {quality}, dipakai {actual_quality}")
    if source and actual_source and not actual_source.lower().startswith(
        source.lower()
    ):
        notes.append(f"sumber diminta {source}, dipakai {actual_source}")
    return "; ".join(notes)


def rank_mirror_links(links, quality_pref=None, source_pref=None):
    """Urutkan mirror: preferensi dulu, lalu resolusi tertinggi lainnya."""
    candidates = [item for item in links if item.get("url")]
    if not candidates:
        return []

    best = choose_subscription_link(candidates, quality_pref, source_pref)
    want_format, want_resolution = parse_quality(quality_pref or "")
    source = (source_pref or "").strip().lower()

    def score(item):
        item_format, item_resolution = parse_quality(item["quality"])
        if want_format is None and want_resolution is None:
            quality_match = 1
        else:
            format_ok = not want_format or item_format == want_format
            resolution_ok = (
                want_resolution is None or item_resolution == want_resolution
            )
            quality_match = 1 if format_ok and resolution_ok else 0
        format_match = (
            1 if not want_format or item_format == want_format else 0
        )
        resolution_distance = (
            abs((item_resolution or 0) - want_resolution)
            if want_resolution is not None
            else 0
        )
        source_match = (
            1 if source and item["label"].lower().startswith(source) else 0
        )
        return (
            -quality_match,
            -format_match,
            resolution_distance,
            -source_match,
            -(item_resolution or 0),
            item["label"].lower(),
        )

    ordered = []
    seen = set()

    def add(item):
        if not item:
            return
        key = (item["label"], item["url"])
        if key in seen:
            return
        seen.add(key)
        ordered.append(item)

    add(best)
    for item in sorted(candidates, key=score):
        add(item)
    return ordered


def download_with_fallback(
    links,
    folder,
    referer=None,
    quality_pref=None,
    source_pref=None,
    custom_name=None,
    first=None,
):
    """Coba mirror satu per satu sampai berhasil. Return (sukses, mirror)."""
    global _DOWNLOAD_CANCELLED

    ordered = rank_mirror_links(links, quality_pref, source_pref)
    if first and first.get("url"):
        ordered = [first] + [
            item for item in ordered if item["url"] != first["url"]
        ]

    if not ordered:
        emit("[!] Tidak ada mirror yang punya URL untuk dicoba.")
        return False, None

    total = len(ordered)
    for index, item in enumerate(ordered, start=1):
        emit(
            f"\n[i] Mirror {index}/{total}: "
            f"[{item['label']}] {item['quality']}"
        )
        _DOWNLOAD_CANCELLED = False
        if download_file(item["url"], folder, custom_name, referer=referer):
            return True, item
        if _DOWNLOAD_CANCELLED:
            emit("[i] Dibatalkan pengguna; mirror lain tidak dicoba.")
            log_event(
                "MIRROR",
                f"Dibatalkan pada [{item['label']}] {item['quality']}",
            )
            return False, item
        reason = download_failure_reason("Download mirror gagal")
        emit(
            f"[!] Mirror [{item['label']}] {item['quality']} gagal: "
            f"{reason}"
        )
        log_event(
            "MIRROR",
            f"Gagal [{item['label']}] {item['quality']}: {reason}",
        )
        if index < total:
            emit("[!] Mirror ini gagal. Mencari mirror alternatif...")

    emit(
        f"\n[!] Semua {total} mirror gagal. "
        "Cek koneksi atau coba lagi nanti."
    )
    return False, None


def check_subscriptions(auto=False):
    subscriptions = load_subscriptions()
    if not subscriptions:
        emit("\n[i] Belum ada langganan anime.")
        notify("Langganan", "Belum ada langganan anime.")
        return

    emit(f"\n[+] Memeriksa {len(subscriptions)} langganan anime...")
    updates = []
    notified = []

    active = []
    for key, sub in sorted_subscription_items(subscriptions):
        title = sub.get("title", key)
        emit(f"\n--- {title} ---")

        mode = str(sub.get("mode") or "auto").lower()
        if mode == "off":
            emit("[i] Mode langganan: nonaktif; dilewati.")
            continue

        anime_url = sub.get("url", "")
        if not anime_url:
            emit("[!] URL langganan kosong; dilewati.")
            continue
        active_url = adapt_site_url(anime_url)
        if active_url != anime_url:
            emit(f"[i] Domain lama diganti ke {urlparse(active_url).netloc}")
            sub["url"] = active_url
            anime_url = active_url
        active.append((key, sub, title, mode, anime_url))

    # Ambil daftar episode secara paralel (maksimal 4) supaya puluhan
    # langganan tidak menunggu satu per satu. Unduhan tetap berurutan agar
    # batas koneksi dan riwayat tidak berebut.
    prefetched = {}
    if len(active) > 1:
        workers = min(4, len(active))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(fetch_anime_episodes, item[4]): item[0]
                for item in active
            }
            for future in as_completed(futures):
                key = futures[future]
                try:
                    prefetched[key] = future.result()
                except Exception as error:
                    log_event(
                        "SUBSCRIPTION",
                        f"Gagal mengambil episode {key}: "
                        f"{type(error).__name__}: {error}",
                    )
                    prefetched[key] = []
    else:
        for key, _sub, _title, _mode, anime_url in active:
            prefetched[key] = fetch_anime_episodes(anime_url)

    for key, sub, title, mode, anime_url in active:
        episodes = prefetched.get(key) or []
        if not episodes:
            emit("[!] Gagal mengambil daftar episode; dilewati.")
            continue

        latest = episodes[-1][0]
        try:
            last_episode = int(sub.get("last_episode", 0))
        except (TypeError, ValueError):
            last_episode = 0

        new_episodes = [
            (number, url) for number, url in episodes if number > last_episode
        ]

        sub["latest_episode"] = latest
        sub["last_checked"] = now_text()

        if new_episodes:
            numbers = ", ".join(str(number) for number, _ in new_episodes)
            emit(f"[+] Episode baru: {numbers}")

            if mode == "notify":
                emit("[i] Mode notify: tidak mengunduh otomatis.")
                sub["last_episode"] = latest
                notified.append((title, new_episodes))
                notify(
                    f"Update: {title}",
                    f"Episode baru: {numbers} (mode notify).",
                )
                save_subscriptions(subscriptions)
                continue

            try:
                limit = int(sub.get("max_episodes", 0))
            except (TypeError, ValueError):
                limit = 0
            if limit > 0 and len(new_episodes) > limit:
                skipped = len(new_episodes) - limit
                emit(
                    f"[i] Batas {limit} episode per cek; {skipped} episode "
                    "terlama dilewati."
                )
                new_episodes = new_episodes[-limit:]

            updates.append((key, sub, new_episodes))
        else:
            emit(
                f"[i] Tidak ada update "
                f"(terakhir: {last_episode}, terbaru: {latest})."
            )

    save_subscriptions(subscriptions)
    log_event(
        "SUBSCRIPTION",
        f"Cek {len(subscriptions)} langganan: {len(updates)} update, "
        f"{len(notified)} notify",
    )

    if not updates:
        emit("\n[i] Semua langganan sudah up to date.")
        return

    emit("\n[+] Ringkasan update:")
    for key, sub, new_episodes in updates:
        numbers = ", ".join(str(number) for number, _ in new_episodes)
        emit(f"  - {sub.get('title', key)}: episode {numbers}")

    if auto or ANDROID:
        emit("\n[i] Mode otomatis: episode baru langsung diunduh.")
    else:
        pilih = input(
            "\nDownload semua episode baru sekarang? [y/N]: "
        ).strip().lower()
        if pilih not in ("y", "ya", "yes"):
            emit(
                "[i] Update tidak diunduh dan akan muncul lagi "
                "saat cek berikutnya."
            )
            notify(
                "Update langganan",
                f"{len(updates)} anime punya episode baru. "
                "Buka aplikasi untuk mengunduh.",
            )
            return

    history = load_history()
    failed_items = load_failed_queue()
    total_done = 0
    total_failed = 0

    for key, sub, new_episodes in updates:
        title = sub.get("title", key)
        emit("\n" + "=" * 55)
        emit(f"[+] {title}")
        emit("=" * 55)

        folder = anime_folder(
            title,
            quality=sub.get("quality") or DEFAULT_SUB_QUALITY,
            source=sub.get("source") or DEFAULT_SUB_SOURCE,
        )

        for number, episode_url in new_episodes:
            emit(f"\n[+] Episode {number}")
            emit(f"    {episode_url}")

            if history_key(episode_url) in history:
                emit("[i] Sudah ada di riwayat; progres dimajukan.")
                try:
                    if int(sub.get("last_episode", 0)) < number:
                        sub["last_episode"] = number
                        save_subscriptions(subscriptions)
                except (TypeError, ValueError):
                    pass
                continue

            queued = failed_items.get(_failed_key(episode_url))
            if queued and auto:
                ready, why = retry_ready(queued)
                if not ready:
                    emit(f"[i] Episode {number} ditunda: {why}.")
                    continue

            links = extract_links_from_episode(episode_url)
            if not links:
                emit(
                    "[!] Link unduhan tidak ditemukan. Episode masuk "
                    "antrean gagal."
                )
                queue_failed(
                    episode_url,
                    title=title,
                    episode=number,
                    folder=folder,
                    quality=sub.get("quality"),
                    source=sub.get("source"),
                    reason="Link unduhan tidak ditemukan",
                    subscription_key=key,
                )
                total_failed += 1
                continue

            target_name = episode_custom_name(
                title,
                number,
                quality=sub.get("quality") or DEFAULT_SUB_QUALITY,
                source=sub.get("source") or DEFAULT_SUB_SOURCE,
            )

            sukses, chosen = download_with_fallback(
                links,
                folder,
                referer=episode_url,
                quality_pref=sub.get("quality"),
                source_pref=sub.get("source"),
                custom_name=target_name,
            )

            if not sukses:
                reason = download_failure_reason()
                emit(
                    "[!] Semua mirror gagal. Episode masuk antrean gagal."
                )
                log_event(
                    "SUBSCRIPTION",
                    f"Gagal {title} episode {number}: {reason}",
                )
                queue_failed(
                    episode_url,
                    title=title,
                    episode=number,
                    folder=folder,
                    quality=sub.get("quality"),
                    source=sub.get("source"),
                    reason=reason,
                    custom_name=target_name,
                    subscription_key=key,
                )
                total_failed += 1
                if _DOWNLOAD_CANCELLED:
                    break
                continue

            note = mirror_choice_note(
                chosen,
                quality_pref=sub.get("quality"),
                source_pref=sub.get("source"),
            )
            if note:
                emit(f"[i] Preferensi diganti: {note}.")
                log_event("SUBSCRIPTION", f"{title} episode {number}: {note}")
            total_done += 1
            remove_failed(episode_url)
            mark_downloaded(
                episode_url,
                title=title,
                quality=chosen["quality"] if chosen else "",
                source=chosen["label"] if chosen else "",
                folder=folder,
            )
            sub["last_episode"] = number
            save_subscriptions(subscriptions)
            emit(f"[✓] Episode {number} selesai; progres langganan diperbarui.")

        if _DOWNLOAD_CANCELLED:
            break

    emit(
        f"\n[i] Pemeriksaan update selesai: {total_done} berhasil, "
        f"{total_failed} masuk antrean gagal."
    )
    if total_done or total_failed:
        notify(
            "Cek langganan selesai",
            f"{total_done} episode berhasil, "
            f"{total_failed} masuk antrean gagal.",
        )


def handle_subscriptions():
    while True:
        clear_screen()
        banner()
        subscriptions = load_subscriptions()

        print("\n=== LANGGANAN ANIME ===")
        print(f"[i] Total langganan: {len(subscriptions)} anime")
        print("\n1. Lihat daftar langganan")
        print("2. Tambah langganan")
        print("3. Hapus langganan")
        print("4. Ubah preferensi (kualitas/sumber)")
        print("5. Cek update & download episode baru")
        print("6. Export langganan (JSON)")
        print("7. Import langganan (JSON)")
        print("8. Kembali")

        choice = input("\nPilih menu: ").strip()

        if choice == "1":
            list_subscriptions(subscriptions)
            input("\nTekan Enter untuk kembali...")
        elif choice == "2":
            add_subscription()
            input("\nTekan Enter untuk kembali...")
        elif choice == "3":
            remove_subscription()
            input("\nTekan Enter untuk kembali...")
        elif choice == "4":
            edit_subscription_preferences()
            input("\nTekan Enter untuk kembali...")
        elif choice == "5":
            check_subscriptions()
            input("\nTekan Enter untuk kembali...")
        elif choice == "6":
            export_subscription_menu()
            input("\nTekan Enter untuk kembali...")
        elif choice == "7":
            import_subscription_menu()
            input("\nTekan Enter untuk kembali...")
        elif choice == "8":
            break
        else:
            print("\n[!] Menu tidak tersedia.")
            input("\nTekan Enter untuk kembali...")


def parse_episode_selection(text, episodes):
    """Baca pilihan '3', '1-8', atau '1,3,5-7'. None jika format salah."""
    available = dict(episodes)
    picked = []
    seen = set()

    for part in re.split(r"[,\s]+", (text or "").strip()):
        if not part:
            continue

        if part.lower() in ("semua", "all", "*"):
            numbers = sorted(available)
        elif re.fullmatch(r"\d+", part):
            numbers = [int(part)]
        elif re.fullmatch(r"\d+\s*-\s*\d+", part):
            start_text, end_text = re.split(r"\s*-\s*", part, maxsplit=1)
            start, end = int(start_text), int(end_text)
            if start > end:
                start, end = end, start
            if end - start + 1 > 500:
                print("[!] Rentang terlalu panjang (maksimal 500 episode).")
                return None
            numbers = list(range(start, end + 1))
        else:
            print(f"[!] Bagian pilihan tidak dikenali: {part}")
            return None

        for number in numbers:
            if number not in available:
                print(f"[!] Episode {number} tidak tersedia; dilewati.")
                continue
            if number in seen:
                continue
            seen.add(number)
            picked.append((number, available[number]))

    return picked


def prompt_episode_selection(episodes):
    """Tampilkan daftar episode dan minta pilihan satu/rentang/beberapa."""
    history = load_history()
    print(f"\n[+] Ditemukan {len(episodes)} episode:")
    for index, (number, url) in enumerate(episodes, start=1):
        marker = " [sudah diunduh]" if history_key(url) in history else ""
        print(f"{index}. Episode {number}{marker}")

    print(
        "\n[i] Pilih satu episode (3), rentang (1-8), "
        "beberapa (1,3,5-7), atau 'semua'."
    )
    while True:
        text = input("Pilih episode (Enter = batal): ").strip()
        if not text:
            return []

        picked = parse_episode_selection(text, episodes)
        if picked:
            return picked
        if picked is not None:
            print("[!] Tidak ada episode valid yang dipilih.")
        print("[i] Contoh: 3 | 1-8 | 1,3,5-7 | semua")


def download_episodes(
    selected,
    anime_title="",
    quality_pref=None,
    source_pref=None,
    ask_folder=True,
    custom_name=None,
    skip_existing=None,
    base_dir=None,
):
    """Unduh beberapa episode berurutan dengan fallback antar mirror."""
    if not selected:
        return 0, 0

    history = load_history()
    existing = [ep for ep in selected if history_key(ep[1]) in history]
    if existing:
        numbers = ", ".join(str(number) for number, _ in existing)
        print(f"\n[i] Sudah pernah diunduh: episode {numbers}")
        if skip_existing is None:
            answer = input("Unduh ulang juga? (y/N): ").strip().lower()
            skip_existing = answer not in ("y", "ya", "yes")
        if skip_existing:
            selected = [
                ep for ep in selected if history_key(ep[1]) not in history
            ]
            if not selected:
                print("[i] Tidak ada episode yang perlu diunduh.")
                return 0, 0

    if anime_title:
        folder = anime_folder(
            anime_title,
            quality=quality_pref or DEFAULT_SUB_QUALITY,
            source=source_pref or DEFAULT_SUB_SOURCE,
            base_dir=base_dir,
        )
        print(f"[i] Folder anime: {os.path.abspath(folder)}")
        if custom_name is None and ask_folder and len(selected) == 1:
            name_input = input("Nama file (Enter = otomatis): ").strip()
            custom_name = safe_filename(name_input) if name_input else None
    elif ask_folder:
        folder, custom_name = prompt_folder_and_name()
    else:
        folder = base_dir or DOWNLOAD_DIR

    done = 0
    failed = 0
    for index, (number, episode_url) in enumerate(selected, start=1):
        print("\n" + "=" * 55)
        print(f"[+] Episode {number} ({index}/{len(selected)})")
        print(f"    {episode_url}")
        print("=" * 55)

        links = extract_links_from_episode(episode_url)
        if not links:
            print("[!] Tautan unduhan tidak ditemukan; episode dilewati.")
            queue_failed(
                episode_url,
                title=anime_title,
                episode=number,
                folder=folder,
                quality=quality_pref or DEFAULT_SUB_QUALITY,
                source=source_pref or DEFAULT_SUB_SOURCE,
                reason="Link unduhan tidak ditemukan",
            )
            failed += 1
            continue

        if custom_name and len(selected) == 1:
            target_name = custom_name
        else:
            target_name = episode_custom_name(
                anime_title or "Anime",
                number,
                quality=quality_pref or DEFAULT_SUB_QUALITY,
                source=source_pref or DEFAULT_SUB_SOURCE,
            )

        sukses, chosen = download_with_fallback(
            links,
            folder,
            referer=episode_url,
            quality_pref=quality_pref,
            source_pref=source_pref,
            custom_name=target_name,
        )

        if sukses:
            done += 1
            note = mirror_choice_note(
                chosen,
                quality_pref=quality_pref,
                source_pref=source_pref,
            )
            if note:
                print(f"[i] Preferensi diganti: {note}.")
                log_event(
                    "DOWNLOAD",
                    f"{anime_title or 'Anime'} episode {number}: {note}",
                )
            remove_failed(episode_url)
            mark_downloaded(
                episode_url,
                title=anime_title,
                quality=chosen["quality"] if chosen else "",
                source=chosen["label"] if chosen else "",
                folder=folder,
            )
        else:
            failed += 1
            reason = download_failure_reason()
            print(f"[!] Episode {number} gagal: {reason}")
            log_event(
                "DOWNLOAD",
                f"{anime_title or 'Anime'} episode {number} gagal: {reason}",
            )
            queue_failed(
                episode_url,
                title=anime_title,
                episode=number,
                folder=folder,
                quality=quality_pref or DEFAULT_SUB_QUALITY,
                source=source_pref or DEFAULT_SUB_SOURCE,
                reason=reason,
                custom_name=target_name,
            )
            if _DOWNLOAD_CANCELLED:
                print("[i] Sisa episode dibatalkan.")
                break

    print(f"\n[i] Selesai: {done} berhasil, {failed} gagal.")
    return done, failed


def read_url_batch(path):
    """Baca daftar URL dari file teks (satu per baris, # = komentar)."""
    path = os.path.abspath(os.path.expanduser(str(path).strip().strip('"')))
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as file:
            lines = file.read().splitlines()
    except OSError as err:
        print(f"\n[!] Gagal membaca file batch: {err}")
        return None, path

    urls = []
    invalid = []
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        if not text.startswith(("http://", "https://")):
            invalid.append(text)
            continue
        urls.append(text)
    return (urls, invalid), path


def process_url_batch(
    urls,
    episodes_spec="",
    quality_pref=None,
    source_pref=None,
    direct_folder=None,
):
    """Unduh banyak URL berurutan; anime tanpa episode spec dilewati."""
    if not urls:
        return 0, 0, 0

    quality = quality_pref or DEFAULT_SUB_QUALITY
    source = source_pref or DEFAULT_SUB_SOURCE
    direct_folder = direct_folder or DOWNLOAD_DIR
    done = 0
    failed = 0
    skipped = 0

    for index, raw_url in enumerate(urls, start=1):
        url = adapt_site_url(raw_url)
        print("\n" + "=" * 55)
        print(f"[+] Batch {index}/{len(urls)}")
        print(f"    {raw_url}")
        print("=" * 55)

        if is_anime_page_url(url) and not is_episode_page_url(url):
            if not episodes_spec:
                print("[i] URL anime tanpa pilihan episode; dilewati.")
                skipped += 1
                continue
            info = fetch_anime_info(url)
            if not info or not info["episodes"]:
                print("[!] Gagal mengambil daftar episode; dilewati.")
                failed += 1
                continue
            selected = parse_episode_selection(
                episodes_spec, info["episodes"]
            )
            if not selected:
                print("[!] Pilihan episode tidak cocok; dilewati.")
                skipped += 1
                continue
            print(
                f"[i] {info['title']}: {len(selected)} episode dipilih."
            )
            batch_done, batch_failed = download_episodes(
                selected,
                info["title"],
                quality_pref=quality,
                source_pref=source,
                ask_folder=False,
                skip_existing=True,
                base_dir=direct_folder,
            )
            done += batch_done
            failed += batch_failed
            continue

        if is_episode_page_url(url):
            anime_title = fetch_anime_title_for_url(url) or "Batch"
            folder = anime_folder(
                anime_title,
                quality=quality,
                source=source,
                base_dir=direct_folder,
            )
            links = extract_links_from_episode(url)
            if not links:
                queue_failed(
                    url,
                    title=anime_title,
                    folder=folder,
                    quality=quality,
                    source=source,
                    reason="Link unduhan tidak ditemukan",
                )
                failed += 1
                continue

            custom_name = episode_custom_name(
                anime_title,
                re.search(r"/episode/(\d+)", urlparse(url).path).group(1)
                if re.search(r"/episode/(\d+)", urlparse(url).path)
                else 0,
                quality=quality,
                source=source,
            )
            sukses, chosen = download_with_fallback(
                links,
                folder,
                referer=url,
                quality_pref=quality,
                source_pref=source,
                custom_name=custom_name,
            )
            if sukses:
                done += 1
                remove_failed(url)
                mark_downloaded(
                    url,
                    title=anime_title,
                    quality=chosen["quality"] if chosen else "",
                    source=chosen["label"] if chosen else "",
                    folder=folder,
                )
            else:
                failed += 1
                queue_failed(
                    url,
                    title=anime_title,
                    folder=folder,
                    quality=quality,
                    source=source,
                    reason=download_failure_reason(),
                    custom_name=custom_name,
                )
            continue

        if download_file(url, direct_folder):
            done += 1
            remove_failed(url)
        else:
            failed += 1
            queue_failed(
                url,
                title="Batch langsung",
                folder=direct_folder,
                quality=quality,
                source=source,
                reason=download_failure_reason("Download langsung gagal"),
                kind="direct",
            )

    print(
        f"\n[i] Batch selesai: {done} berhasil, {failed} gagal, "
        f"{skipped} dilewati."
    )
    log_event(
        "BATCH",
        f"{done} berhasil, {failed} gagal, {skipped} dilewati",
    )
    notify(
        "Batch selesai",
        f"{done} berhasil, {failed} gagal, {skipped} dilewati.",
    )
    return done, failed, skipped


def handle_batch_download(path=None):
    if path is None:
        print("\n[i] File teks berisi satu URL per baris; # untuk komentar.")
        path = input("Lokasi file daftar URL (Enter = batal): ").strip()
        if not path:
            return
    parsed, path = read_url_batch(path)
    if parsed is None:
        return
    urls, invalid = parsed
    if not urls:
        print("[!] Tidak ada URL valid di file itu.")
        if invalid:
            print(f"[i] {len(invalid)} baris bukan URL dilewati.")
        return

    print(f"\n[+] {len(urls)} URL valid ditemukan:")
    for item in urls[:10]:
        print(f"  - {item}")
    if len(urls) > 10:
        print(f"  ... dan {len(urls) - 10} lagi")
    if invalid:
        print(f"[i] {len(invalid)} baris bukan URL dilewati.")

    episodes_spec = input(
        "Episode untuk URL anime (contoh 1-5, Enter = lewati): "
    ).strip()
    answer = input(
        f"Mulai unduh {len(urls)} URL sekarang? [y/N]: "
    ).strip().lower()
    if answer not in ("y", "ya", "yes"):
        print("[i] Dibatalkan.")
        return
    process_url_batch(urls, episodes_spec=episodes_spec)


SEARCH_TYPES = ("Semua", "TV", "Movie", "ONA", "OVA", "Special")
SEARCH_STATUSES = ("Semua", "SELESAI", "ONGOING")


def prompt_search_filters(filters):
    """Atur filter tipe/status hasil pencarian (berlaku di halaman ini)."""
    print("\n=== FILTER PENCARIAN ===")
    kind = select_preference(
        "Tipe anime", SEARCH_TYPES, filters.get("type") or "Semua"
    )
    status = select_preference(
        "Status", SEARCH_STATUSES, filters.get("status") or "Semua"
    )

    filters["type"] = "" if kind == "Semua" else kind
    filters["status"] = "" if status == "Semua" else status

    aktif = []
    if filters["type"]:
        aktif.append(f"tipe={filters['type']}")
    if filters["status"]:
        aktif.append(f"status={filters['status']}")
    print("[i] Filter aktif: " + (", ".join(aktif) if aktif else "semua"))


def match_search_filters(item, filters):
    if filters["type"]:
        if item.get("type", "").lower() != filters["type"].lower():
            return False
    if filters["status"]:
        if filters["status"].lower() not in item.get("status", "").lower():
            return False
    return True


def handle_anime_search(keyword=None):
    """Cari anime lalu pilih episode/tambahkan langganan tanpa buka browser."""
    base = guess_site_base()
    keyword = keyword or input("Kata kunci judul anime: ").strip()
    if not keyword:
        return
    page = 1
    filters = {"type": "", "status": ""}

    while True:
        halaman = f" (halaman {page})" if page > 1 else ""
        print(f"\n[+] Mencari \"{keyword}\" di {base}{halaman}...")
        results = search_anime(keyword, page=page, base_url=base)
        if results is None:
            return

        has_next = bool(getattr(results, "has_next", False))

        if not results:
            print("[!] Tidak ada anime yang cocok.")
            if page > 1:
                page -= 1
                continue
            keyword = input("Cari kata kunci lain (Enter = batal): ").strip()
            if not keyword:
                return
            page = 1
            continue

        visible = [
            item for item in results if match_search_filters(item, filters)
        ]
        label_parts = []
        if filters["type"]:
            label_parts.append(f"tipe={filters['type']}")
        if filters["status"]:
            label_parts.append(f"status={filters['status']}")
        filter_label = (
            " · filter: " + ", ".join(label_parts) if label_parts else ""
        )

        print(
            f"\n[+] {len(visible)} hasil "
            f"(halaman {page}){filter_label}:"
        )
        for index, item in enumerate(visible, start=1):
            meta = f" — {item['meta']}" if item["meta"] else ""
            print(f"{index}. {item['title']}{meta}")
        if not visible:
            print(
                "[!] Tidak ada hasil di halaman ini yang cocok "
                "dengan filter."
            )

        print("\n[i] s<Nomor> = langsung tambah ke langganan. Contoh: s3")
        print("[i] f = atur filter tipe/status (berlaku di halaman ini).")
        prompt = "Pilih nomor anime (Enter = batal"
        if page > 1:
            prompt += ", p = halaman sebelumnya"
        if has_next:
            prompt += ", n = halaman berikutnya"
        prompt += ", f = filter, c = cari kata kunci lain): "

        while True:
            pilih = input(prompt).strip()
            if not pilih:
                return

            perintah = pilih.lower()

            if perintah == "f":
                prompt_search_filters(filters)
                break

            if perintah == "c":
                keyword = input("Kata kunci baru: ").strip()
                if not keyword:
                    return
                page = 1
                break

            if perintah == "n":
                if not has_next:
                    print("[!] Tidak ada halaman berikutnya.")
                    continue
                page += 1
                break

            if perintah == "p":
                if page <= 1:
                    print("[!] Ini halaman pertama.")
                    continue
                page -= 1
                break

            # s<Nomor> = tambah ke langganan tanpa melewati menu unduh.
            subscribe = perintah.startswith("s") and perintah[1:].isdigit()
            nomor = perintah[1:] if subscribe else pilih
            if not nomor.isdigit() or not (
                1 <= int(nomor) <= len(visible)
            ):
                print("[!] Pilihan tidak valid.")
                continue

            anime = visible[int(nomor) - 1]
            info = fetch_anime_info(anime["url"])
            if not info:
                return
            if not info["episodes"]:
                print("[!] Daftar episode tidak terbaca di halaman itu.")
                print("[i] Coba pilih hasil lain atau tempel URL episode.")
                return

            if subscribe:
                add_anime_subscription(anime["url"], info=info)
                return

            print(f"\n[+] {info['title'] or anime['title']}")
            print(
                f"    {len(info['episodes'])} episode tersedia "
                f"(terbaru: episode {info['episodes'][-1][0]})"
            )
            print("\n1. Unduh episode")
            print("2. Tambah ke langganan")
            print("3. Batal")

            aksi = input("Pilih menu [1-3] (Enter = 1): ").strip()
            if aksi == "2":
                add_anime_subscription(anime["url"], info=info)
                return
            if aksi == "3":
                return
            if aksi and aksi != "1":
                print("[!] Pilihan tidak valid; lanjut ke unduh episode.")

            selected = prompt_episode_selection(info["episodes"])
            if selected:
                download_episodes(
                    selected,
                    info["title"] or anime["title"],
                    quality_pref=DEFAULT_SUB_QUALITY,
                    source_pref=DEFAULT_SUB_SOURCE,
                )
            return


def handle_episode_extractor(ep_url):
    ep_url = adapt_site_url(ep_url)
    anime_title = ""

    # Kalau yang dimasukkan halaman detail anime, tampilkan daftar
    # episodenya dulu lalu lanjut ke episode yang dipilih.
    if is_anime_page_url(ep_url) and not is_episode_page_url(ep_url):
        info = fetch_anime_info(ep_url)
        if not info:
            return

        episodes = info["episodes"]
        if not episodes:
            print("[!] Tidak ada episode yang terdeteksi di halaman anime.")
            print("[i] Coba tempel URL episode langsung.")
            return

        anime_title = info["title"]
        selected = prompt_episode_selection(episodes)
        if not selected:
            return

        download_episodes(
            selected,
            anime_title,
            quality_pref=DEFAULT_SUB_QUALITY,
            source_pref=DEFAULT_SUB_SOURCE,
        )
        return

    print("\n[+] Mencari judul anime untuk nama folder...")
    anime_title = fetch_anime_title_for_url(ep_url)
    if anime_title:
        print(f"[i] Judul anime: {anime_title}")
    else:
        print("[i] Judul tidak terdeteksi; nama folder akan ditanyakan.")

    links = extract_links_from_episode(ep_url)
    if not links:
        print(
            "\n[!] Tidak ditemukan tautan mirror/unduh yang terdeteksi "
            "(bisa jadi dimuat dinamis lewat JavaScript)."
        )
        print("[i] Coba menu 9 -> Diagnosa halaman episode.")
        return

    with_url = [item for item in links if item["url"]]
    print(f"\n[+] Ditemukan {len(links)} tombol ({len(with_url)} punya URL):")

    current_quality = None
    for idx, item in enumerate(links, start=1):
        if item["quality"] != current_quality:
            current_quality = item["quality"]
            print(f"\n== {current_quality} ==")
        if item["url"]:
            print(f"{idx}. [{item['label']}]")
            print(f"   -> {item['url']}")
        else:
            print(f"{idx}. [{item['label']}]  (URL tidak ada di HTML)")

    if not with_url:
        print(
            "\n[!] Tombol terbaca tapi URL-nya tidak ada di HTML "
            "(kemungkinan dibuat JavaScript saat diklik)."
        )
        print(
            "[i] Jalankan menu 9 -> Diagnosa halaman episode "
            "untuk detailnya."
        )
        return

    pilih = input(
        "\nPilih nomor link (Enter = otomatis sesuai pengaturan, 0 = batal): "
    ).strip()
    if pilih in ("0", "q"):
        return

    first = None
    if pilih:
        if not pilih.isdigit() or not (1 <= int(pilih) <= len(links)):
            print("[!] Nomor di luar jangkauan.")
            return
        first = links[int(pilih) - 1]
        if not first["url"]:
            print("[!] Tombol ini tidak punya URL di HTML. Pilih nomor lain.")
            return
    else:
        print("[i] Mirror dipilih otomatis sesuai preferensi pengaturan.")

    folder, custom_name = prompt_folder_and_name(anime_title)
    sukses, chosen = download_with_fallback(
        links,
        folder,
        referer=ep_url,
        quality_pref=DEFAULT_SUB_QUALITY,
        source_pref=DEFAULT_SUB_SOURCE,
        custom_name=custom_name,
        first=first,
    )
    if sukses:
        mark_downloaded(
            ep_url,
            title=anime_title,
            quality=chosen["quality"] if chosen else "",
            source=chosen["label"] if chosen else "",
            folder=folder,
        )


def handle_diagnose():
    print("\n" + "-" * 55)
    ep_url = input("Masukkan URL halaman episode: ").strip()
    if not ep_url.startswith(("http://", "https://")):
        print("[!] URL tidak valid.")
        return
    diagnose_episode_page(ep_url)


def cleanup_partial_files(max_age_days=0, interactive=True):
    """Hapus file .part sisa unduhan; bisa dibatasi umur tertentu."""
    if not os.path.isdir(DOWNLOAD_DIR):
        if interactive:
            emit("[i] Folder unduhan belum ada.")
        return 0

    try:
        max_age_days = max(0, int(max_age_days))
    except (TypeError, ValueError):
        max_age_days = 0
    cutoff = time.time() - max_age_days * 86400 if max_age_days else None

    partials = []
    total_size = 0
    for root, _dirs, files in os.walk(DOWNLOAD_DIR):
        for name in files:
            if not name.endswith(".part"):
                continue
            path = os.path.join(root, name)
            try:
                stat = os.stat(path)
            except OSError:
                continue
            if cutoff is not None and stat.st_mtime >= cutoff:
                continue
            partials.append((path, stat.st_size))
            total_size += stat.st_size

    if not partials:
        if interactive:
            label = (
                f" lebih lama dari {max_age_days} hari"
                if max_age_days
                else ""
            )
            emit(f"[i] Tidak ada file sementara (.part){label}.")
        return 0

    if interactive and not ANDROID:
        label = (
            f" lebih lama dari {max_age_days} hari" if max_age_days else ""
        )
        emit(
            f"\n[+] {len(partials)} file sementara{label} "
            f"({format_size(total_size)}):"
        )
        for path, size in partials[:20]:
            relative = os.path.relpath(path, DOWNLOAD_DIR)
            emit(f"  - {relative} ({format_size(size)})")
        if len(partials) > 20:
            emit(f"  ... dan {len(partials) - 20} file lainnya")

        jawab = input("Hapus file-file itu? (y/N): ").strip().lower()
        if jawab not in ("y", "ya", "yes"):
            emit("[i] Dibatalkan.")
            return 0

    removed = 0
    for path, _size in partials:
        try:
            os.remove(path)
            removed += 1
            remove_parallel_state(path + PARALLEL_STATE_SUFFIX)
        except OSError as err:
            if interactive:
                emit(f"[!] Gagal menghapus {os.path.basename(path)}: {err}")
    emit(f"[✓] {removed} file sementara dihapus.")
    if removed:
        log_event("CLEANUP", f"Hapus {removed} file .part")
    return removed


def configure_notifications():
    while True:
        clear_screen()
        banner()
        enabled = "AKTIF" if SETTINGS.get("notify_enabled") else "NONAKTIF"
        channels = notification_channels_available() or ["(belum ada)"]
        print("\n=== NOTIFIKASI ===")
        print(f"Status        : {enabled}")
        print(f"Channel       : {', '.join(channels)}")
        print(
            f"Tiap download : "
            f"{'ya' if SETTINGS.get('notify_downloads') else 'tidak'}"
        )
        print(f"Telegram chat : {SETTINGS.get('notify_telegram_chat') or '-'}")
        print(
            f"Webhook       : "
            f"{SETTINGS.get('notify_webhook') or '-'}"
        )
        print("\n1. Aktifkan / nonaktifkan")
        print("2. Kirim notifikasi tes")
        print("3. Atur token bot Telegram")
        print("4. Atur chat ID Telegram")
        print("5. Atur URL webhook")
        print("6. Notifikasi tiap download")
        print("7. Kembali")

        pilih = input("\nPilih menu: ").strip()
        if pilih == "1":
            SETTINGS["notify_enabled"] = not SETTINGS.get(
                "notify_enabled", False
            )
            if save_settings(SETTINGS):
                state = "aktif" if SETTINGS["notify_enabled"] else "nonaktif"
                print(f"[✓] Notifikasi {state}.")
            input("\nTekan Enter untuk kembali...")
        elif pilih == "2":
            if not SETTINGS.get("notify_enabled"):
                print("[!] Notifikasi masih nonaktif.")
            else:
                sent = notify(
                    "Tes notifikasi",
                    f"{APP_NAME} v{VERSION} berhasil mengirim notifikasi.",
                )
                if sent:
                    print(f"[✓] Terkirim lewat: {', '.join(sent)}")
                else:
                    print(
                        "[!] Tidak ada channel yang berhasil. Cek aplikasi "
                        "Termux/notify-send atau konfigurasi Telegram/webhook."
                    )
            input("\nTekan Enter untuk kembali...")
        elif pilih == "3":
            value = input("Token bot Telegram (Enter = batal): ").strip()
            if value:
                SETTINGS["notify_telegram_token"] = value
                if save_settings(SETTINGS):
                    print("[✓] Token Telegram disimpan.")
            input("\nTekan Enter untuk kembali...")
        elif pilih == "4":
            value = input("Chat ID Telegram (Enter = batal): ").strip()
            if value:
                SETTINGS["notify_telegram_chat"] = value
                if save_settings(SETTINGS):
                    print("[✓] Chat ID Telegram disimpan.")
            input("\nTekan Enter untuk kembali...")
        elif pilih == "5":
            value = input("URL webhook (Enter = batal): ").strip()
            if value:
                SETTINGS["notify_webhook"] = value
                if save_settings(SETTINGS):
                    print("[✓] Webhook disimpan.")
            input("\nTekan Enter untuk kembali...")
        elif pilih == "6":
            SETTINGS["notify_downloads"] = not SETTINGS.get(
                "notify_downloads", True
            )
            if save_settings(SETTINGS):
                state = (
                    "aktif" if SETTINGS["notify_downloads"] else "nonaktif"
                )
                print(f"[✓] Notifikasi tiap download {state}.")
            input("\nTekan Enter untuk kembali...")
        elif pilih == "7":
            break
        else:
            print("\n[!] Menu tidak tersedia.")
            input("\nTekan Enter untuk kembali...")


def configure_templates():
    print("\n=== TEMPLATE NAMA ===")
    print(f"Folder sekarang: {SETTINGS.get('folder_template') or '{anime}'}")
    print(
        f"File sekarang  : "
        f"{SETTINGS.get('file_template') or '(nama asli server)'}"
    )
    print("\n[i] Kosongkan file template untuk memakai nama asli server.")
    print("[i] Ketik - pada template file untuk mengosongkannya.")
    folder = input(
        f"Template folder [{SETTINGS.get('folder_template')}]: "
    ).strip()
    file_template = input(
        f"Template file [{SETTINGS.get('file_template') or '-'}]: "
    ).strip()
    if folder:
        SETTINGS["folder_template"] = folder
    if file_template:
        if file_template == "-":
            SETTINGS["file_template"] = ""
        else:
            SETTINGS["file_template"] = file_template
    if save_settings(SETTINGS):
        print("[✓] Template disimpan.")
    template_preview()


def handle_settings():
    global DOWNLOAD_DIR, DEFAULT_SUB_QUALITY, DEFAULT_SUB_SOURCE
    global DOWNLOAD_THREADS

    while True:
        clear_screen()
        banner()
        mode = "Paralel" if SETTINGS["parallel"] else "Single-stream"
        koneksi = DOWNLOAD_THREADS if SETTINGS["parallel"] else 1
        history_days = SETTINGS.get("history_days", 0)
        history_auto = f"{history_days} hari" if history_days else "Nonaktif"
        speed = SETTINGS.get("speed_limit_kb", 0)
        speed_label = f"{speed} KB/s" if speed else "Tanpa batas"
        notify_label = "Aktif" if SETTINGS.get("notify_enabled") else "Nonaktif"
        verify_label = "Aktif" if SETTINGS.get("verify_media") else "Nonaktif"
        print("\n=== PENGATURAN ===")
        print(f"1. Folder unduhan    : {os.path.abspath(DOWNLOAD_DIR)}")
        print(f"2. Kualitas default  : {DEFAULT_SUB_QUALITY}")
        print(f"3. Sumber default   : {DEFAULT_SUB_SOURCE}")
        print(f"4. Mode unduh        : {mode} ({koneksi} koneksi)")
        print(f"5. Hapus riwayat otomatis: {history_auto}")
        print(
            f"6. Template nama     : folder "
            f"{SETTINGS.get('folder_template') or '{anime}'}, file "
            f"{SETTINGS.get('file_template') or '(asli server)'}"
        )
        print(f"7. Notifikasi        : {notify_label}")
        print(f"8. Batas kecepatan   : {speed_label}")
        print(
            f"9. Ruang disk minimum: "
            f"{SETTINGS.get('min_free_mb', 0)} MB"
        )
        print(f"10. Verifikasi media : {verify_label} (ffprobe)")
        print(
            f"11. Bersihkan .part  : lebih lama dari "
            f"{SETTINGS.get('part_max_age_days', 0)} hari"
        )
        print("12. Rapikan nama folder (pakai spasi)")
        print("13. Backup lengkap (ZIP)")
        print("14. Restore backup lengkap")
        print("15. Kembali")

        choice = input("\nPilih menu: ").strip()

        if choice == "1":
            print(f"\n[i] Default otomatis: {AUTO_DOWNLOAD_DIR}")
            print("[i] Ketik 'default' untuk kembali ke folder otomatis.")
            path = input("Folder unduhan baru (Enter = batal): ").strip()
            if not path:
                continue

            if path.lower() == "default":
                DOWNLOAD_DIR = AUTO_DOWNLOAD_DIR
                SETTINGS["download_dir"] = ""
                if save_settings(SETTINGS):
                    print(f"[✓] Folder unduhan: {DOWNLOAD_DIR}")
            else:
                new_path = os.path.abspath(os.path.expanduser(path))
                try:
                    os.makedirs(new_path, exist_ok=True)
                except OSError as err:
                    print(f"[!] Folder tidak bisa dibuat: {err}")
                else:
                    DOWNLOAD_DIR = new_path
                    SETTINGS["download_dir"] = new_path
                    if save_settings(SETTINGS):
                        print(f"[✓] Folder unduhan: {new_path}")
            input("\nTekan Enter untuk kembali...")

        elif choice == "2":
            value = select_preference(
                "Kualitas default", SUBSCRIPTION_QUALITIES, DEFAULT_SUB_QUALITY
            )
            DEFAULT_SUB_QUALITY = value
            SETTINGS["quality"] = value
            if save_settings(SETTINGS):
                print(f"[✓] Kualitas default: {value}")
            input("\nTekan Enter untuk kembali...")

        elif choice == "3":
            value = select_preference(
                "Sumber default", SUBSCRIPTION_SOURCES, DEFAULT_SUB_SOURCE
            )
            DEFAULT_SUB_SOURCE = value
            SETTINGS["source"] = value
            if save_settings(SETTINGS):
                print(f"[✓] Sumber default: {value}")
            input("\nTekan Enter untuk kembali...")

        elif choice == "4":
            print("\n1. Paralel (lebih cepat, beberapa koneksi)")
            print("2. Single-stream (lebih kompatibel)")
            aktif = 1 if SETTINGS["parallel"] else 2
            pilih = input(f"Pilih mode [{aktif}]: ").strip()
            if pilih in ("1", "2"):
                SETTINGS["parallel"] = pilih == "1"

            if SETTINGS["parallel"]:
                jumlah = input(
                    f"Jumlah koneksi 1-16 [{DOWNLOAD_THREADS}]: "
                ).strip()
                if jumlah:
                    if jumlah.isdigit() and 1 <= int(jumlah) <= 16:
                        DOWNLOAD_THREADS = int(jumlah)
                        SETTINGS["threads"] = DOWNLOAD_THREADS
                    else:
                        print(
                            "[!] Jumlah koneksi harus 1-16; "
                            "nilai lama dipakai."
                        )

            if save_settings(SETTINGS):
                mode = "Paralel" if SETTINGS["parallel"] else "Single-stream"
                koneksi = DOWNLOAD_THREADS if SETTINGS["parallel"] else 1
                print(f"[✓] Mode unduh: {mode} ({koneksi} koneksi)")
            input("\nTekan Enter untuk kembali...")

        elif choice == "5":
            options = ["Nonaktif", "7 hari", "30 hari", "90 hari"]
            values = [0, 7, 30, 90]
            current = SETTINGS.get("history_days", 0)
            current_label = f"{current} hari" if current else "Nonaktif"
            label = select_preference(
                "Hapus riwayat otomatis", options, current_label
            )
            days = values[options.index(label)]
            SETTINGS["history_days"] = days
            if save_settings(SETTINGS):
                print(f"[✓] Hapus riwayat otomatis: {label}")
            if days:
                purge_old_history(days, quiet=False)
            input("\nTekan Enter untuk kembali...")

        elif choice == "6":
            configure_templates()
            input("\nTekan Enter untuk kembali...")

        elif choice == "7":
            configure_notifications()

        elif choice == "8":
            print(
                "\n[i] 0 = tanpa batas. Batas kecepatan memakai "
                "single-stream agar stabil."
            )
            value = input(
                f"Batas kecepatan KB/s [{SETTINGS.get('speed_limit_kb', 0)}]: "
            ).strip()
            if value:
                if value.isdigit():
                    SETTINGS["speed_limit_kb"] = int(value)
                    if save_settings(SETTINGS):
                        label = (
                            f"{value} KB/s"
                            if int(value)
                            else "tanpa batas"
                        )
                        print(f"[✓] Batas kecepatan: {label}")
                else:
                    print("[!] Masukkan angka KB/s.")
            input("\nTekan Enter untuk kembali...")

        elif choice == "9":
            value = input(
                f"Ruang disk minimum yang disisakan dalam MB "
                f"[{SETTINGS.get('min_free_mb', 0)}]: "
            ).strip()
            if value:
                if value.isdigit():
                    SETTINGS["min_free_mb"] = int(value)
                    if save_settings(SETTINGS):
                        print(f"[✓] Cadangan ruang disk: {value} MB")
                else:
                    print("[!] Masukkan angka MB.")
            input("\nTekan Enter untuk kembali...")

        elif choice == "10":
            SETTINGS["verify_media"] = not SETTINGS.get(
                "verify_media", False
            )
            if save_settings(SETTINGS):
                state = "aktif" if SETTINGS["verify_media"] else "nonaktif"
                print(f"[✓] Verifikasi media {state}.")
                if SETTINGS["verify_media"] and not shutil.which("ffprobe"):
                    print(
                        "[!] ffprobe belum terpasang. Install ffmpeg "
                        "(pkg install ffmpeg) agar verifikasi berjalan."
                    )
            input("\nTekan Enter untuk kembali...")

        elif choice == "11":
            days = input(
                f"Hapus .part lebih lama dari berapa hari "
                f"[{SETTINGS.get('part_max_age_days', 0)}]: "
            ).strip()
            if days:
                if days.isdigit():
                    SETTINGS["part_max_age_days"] = int(days)
                    if save_settings(SETTINGS):
                        print(f"[✓] Batas umur .part: {days} hari")
                    cleanup_partial_files(int(days), interactive=True)
                else:
                    print("[!] Masukkan angka hari.")
            else:
                cleanup_partial_files(
                    SETTINGS.get("part_max_age_days", 0), interactive=True
                )
            input("\nTekan Enter untuk kembali...")

        elif choice == "12":
            rename_folders_with_spaces()
            input("\nTekan Enter untuk kembali...")

        elif choice == "13":
            default = default_backup_path()
            path = ask_export_path("Lokasi backup lengkap", default)
            create_full_backup(path, interactive=True)
            input("\nTekan Enter untuk kembali...")

        elif choice == "14":
            path = input(
                "Lokasi file backup ZIP (Enter = batal): "
            ).strip()
            if path:
                restore_full_backup(path, interactive=True)
            input("\nTekan Enter untuk kembali...")

        elif choice == "15":
            break

        else:
            print("\n[!] Menu tidak tersedia.")
            input("\nTekan Enter untuk kembali...")


def test_connection():
    default_url = ""
    subscriptions = load_subscriptions()
    for sub in subscriptions.values():
        default_url = sub.get("url", "")
        if default_url:
            break

    prompt = (
        f"URL yang dites [{default_url}]: "
        if default_url
        else "URL yang dites: "
    )
    url = input(prompt).strip() or default_url
    if not url.startswith(("http://", "https://")):
        print("[!] URL tidak valid.")
        return

    print("[i] Menghubungi...")
    started = time.time()
    try:
        response = requests.get(
            url, headers=BASE_HEADERS, timeout=20, allow_redirects=True
        )
    except requests.RequestException as err:
        print(f"[!] Gagal terhubung: {err}")
        return
    elapsed = time.time() - started

    print(f"[✓] HTTP {response.status_code} ({elapsed:.2f} detik)")
    if response.url != url:
        print(f"[i] Dialihkan ke: {response.url}")
    print(f"[i] Ukuran respons: {format_size(len(response.content))}")


def show_about():
    subscriptions = load_subscriptions()
    failed = load_failed_queue()
    mode = "paralel" if SETTINGS["parallel"] else "single-stream"
    channels = notification_channels_available()
    print(f"\n{APP_NAME} v{VERSION}")
    print(f"[i] Python          : {sys.version.split()[0]}")
    print(f"[i] Folder unduhan  : {os.path.abspath(DOWNLOAD_DIR)}")
    print(f"[i] File pengaturan : {CONFIG_FILE}")
    print(f"[i] Data langganan  : {SUBSCRIPTION_FILE}")
    print(f"[i] Riwayat unduhan : {HISTORY_FILE}")
    print(f"[i] Antrean gagal   : {FAILED_FILE}")
    print(f"[i] Log aktivitas   : {LOG_FILE}")
    print(f"[i] Folder backup   : {BACKUP_DIR}")
    print(f"[i] Langganan       : {len(subscriptions)} anime")
    print(f"[i] Antrean gagal   : {len(failed)} item")
    koneksi = DOWNLOAD_THREADS if SETTINGS["parallel"] else 1
    print(f"[i] Mode unduh      : {mode} ({koneksi} koneksi)")
    print(
        f"[i] Cadangan disk   : "
        f"{SETTINGS.get('min_free_mb', 0)} MB"
    )
    print(
        f"[i] Notifikasi      : "
        f"{'aktif' if SETTINGS.get('notify_enabled') else 'nonaktif'} "
        f"({', '.join(channels) if channels else 'belum ada channel'})"
    )


def show_cli_help():
    print("\n=== PANDUAN CLI / OTOMATISASI ===")
    print("Download & batch:")
    print("  python3 kurama-dl.py --url <URL> --episodes 1-5")
    print("  python3 kurama-dl.py --batch daftar-url.txt --episodes 1-3")
    print("  python3 kurama-dl.py --limit-speed 500 --url <URL>")
    print("\nLangganan & antrean:")
    print("  python3 kurama-dl.py --check")
    print("  python3 kurama-dl.py --retry-failed")
    print("  python3 kurama-dl.py --watch 6h --watch-cycles 0")
    print("  python3 kurama-dl.py --schedule 01:00 --schedule-repeat")
    print("\nBackup / restore / laporan:")
    print("  python3 kurama-dl.py --backup backup.zip")
    print("  python3 kurama-dl.py --restore backup.zip")
    print("  python3 kurama-dl.py --stats laporan.txt")
    print("  python3 kurama-dl.py --export-subs subs.json")
    print("  python3 kurama-dl.py --export-log log.txt --all-logs")
    print("\nContoh cron harian (03:00):")
    print(
        "  0 3 * * * cd /path/kurama-dl && python3 kurama-dl.py "
        "--check >> /tmp/kurama.log 2>&1"
    )
    print("\n[i] Mode pantau memakai lock file agar tidak bentrok dengan")
    print("    instance lain. Tekan Ctrl+C untuk menghentikan --watch.")


def handle_help():
    while True:
        clear_screen()
        banner()
        print("\n=== BANTUAN & DIAGNOSA ===")
        print("1. Diagnosa halaman episode")
        print("2. Tes koneksi situs")
        print("3. Tentang aplikasi")
        print("4. Panduan CLI & otomatisasi")
        print("5. Kembali")

        choice = input("\nPilih menu: ").strip()

        if choice == "1":
            handle_diagnose()
            input("\nTekan Enter untuk kembali...")
        elif choice == "2":
            test_connection()
            input("\nTekan Enter untuk kembali...")
        elif choice == "3":
            show_about()
            input("\nTekan Enter untuk kembali...")
        elif choice == "4":
            show_cli_help()
            input("\nTekan Enter untuk kembali...")
        elif choice == "5":
            break
        else:
            print("\n[!] Menu tidak tersedia.")
            input("\nTekan Enter untuk kembali...")


def handle_direct_download(url):
    folder, custom_name = prompt_folder_and_name()

    referer = input("Referer URL (Enter = kosong): ").strip()
    if referer and not referer.startswith(("http://", "https://")):
        print("[!] Referer diabaikan karena format URL tidak valid.")
        referer = None

    if download_file(url, folder, custom_name, referer=referer):
        remove_failed(url)
    else:
        queue_failed(
            url,
            title=custom_name or "Download langsung",
            folder=folder,
            reason=download_failure_reason("Download langsung gagal"),
            kind="direct",
            custom_name=custom_name,
        )


def handle_download():
    print("\n" + "-" * 55)
    print("[i] Tempel URL episode/anime/link unduhan, atau ketik judul untuk mencari.")
    print("[i] Bisa juga @namafile.txt untuk batch URL.")
    value = input("URL atau kata kunci: ").strip()
    if not value:
        return

    if value.startswith("@"):
        handle_batch_download(value[1:].strip())
        return
    if os.path.isfile(os.path.expanduser(value)) and value.lower().endswith(
        (".txt", ".list", ".urls")
    ):
        handle_batch_download(value)
        return

    if not value.startswith(("http://", "https://")):
        handle_anime_search(value)
        return

    url = adapt_site_url(value)
    if is_anime_page_url(url) or is_episode_page_url(url):
        handle_episode_extractor(url)
        return

    print(
        "\n[i] Bukan halaman episode/anime Kuramanime; "
        "mencoba unduh langsung."
    )
    handle_direct_download(url)


def parse_arguments():
    parser = argparse.ArgumentParser(description=f"{APP_NAME} v{VERSION}")
    parser.add_argument(
        "--version",
        action="version",
        version=f"{APP_NAME} v{VERSION}",
    )
    parser.add_argument(
        "--url",
        help="URL episode/anime atau link unduhan langsung",
    )
    parser.add_argument(
        "--episodes",
        default="",
        help="Pilihan episode: 3, 1-8, atau 1,3,5-7",
    )
    parser.add_argument("--quality", help="Kualitas, contoh: MKV 720p")
    parser.add_argument("--source", help="Sumber, contoh: Extra 1 atau kDrive")
    parser.add_argument("--folder", help="Folder unduhan untuk mode CLI")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Unduh ulang episode yang sudah ada di riwayat (mode --url anime)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Cek langganan dan unduh episode baru tanpa konfirmasi",
    )
    parser.add_argument(
        "--export-subs",
        nargs="?",
        const="",
        default=None,
        metavar="FILE",
        help=(
            "Export langganan ke JSON lalu keluar "
            "(tanpa FILE = nama otomatis di folder saat ini)"
        ),
    )
    parser.add_argument(
        "--import-subs",
        metavar="FILE",
        help="Import langganan dari JSON (default: mode gabung)",
    )
    parser.add_argument(
        "--import-mode",
        choices=("merge", "update", "replace"),
        default="merge",
        help=(
            "Mode --import-subs: merge (lewati duplikat), update "
            "(perbarui duplikat), replace (ganti semua)"
        ),
    )
    parser.add_argument(
        "--export-log",
        nargs="?",
        const="",
        default=None,
        metavar="FILE",
        help=(
            "Export log aktivitas lalu keluar "
            "(tanpa FILE = nama otomatis di folder saat ini)"
        ),
    )
    parser.add_argument(
        "--all-logs",
        action="store_true",
        help="Sertakan log rotasi/arsip saat memakai --export-log",
    )
    parser.add_argument(
        "--events-only",
        action="store_true",
        help="Hanya export event download/langganan saat --export-log",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Coba ulang semua item di antrean gagal lalu keluar",
    )
    parser.add_argument(
        "--stats",
        nargs="?",
        const="",
        default=None,
        metavar="FILE",
        help="Tampilkan statistik; opsional simpan laporan ke FILE",
    )
    parser.add_argument(
        "--backup",
        nargs="?",
        const="",
        default=None,
        metavar="FILE",
        help=(
            "Backup lengkap (config/langganan/riwayat/antrean) ke ZIP; "
            "tanpa FILE = nama otomatis"
        ),
    )
    parser.add_argument(
        "--restore",
        metavar="FILE",
        help="Restore backup lengkap dari file ZIP",
    )
    parser.add_argument(
        "--batch",
        metavar="FILE",
        help="Unduh semua URL dari file teks (satu URL per baris)",
    )
    parser.add_argument(
        "--watch",
        metavar="INTERVAL",
        help=(
            "Pantau langganan berulang, contoh: 30m, 6h, 1d. "
            "Cocok untuk cron/Termux."
        ),
    )
    parser.add_argument(
        "--watch-cycles",
        type=int,
        default=0,
        help="Batasi jumlah siklus --watch (0 = tanpa batas)",
    )
    parser.add_argument(
        "--schedule",
        metavar="HH:MM",
        help="Tunggu sampai jam HH:MM lalu cek langganan (sekali)",
    )
    parser.add_argument(
        "--schedule-repeat",
        action="store_true",
        help="Ulangi --schedule setiap hari sampai Ctrl+C",
    )
    parser.add_argument(
        "--limit-speed",
        type=int,
        metavar="KB",
        default=None,
        help="Batas kecepatan unduh dalam KB/s (0 = tanpa batas)",
    )
    return parser.parse_args()


def parse_duration(text):
    """Ubah '30m', '6h', '1d 2h', atau angka detik jadi detik."""
    text = str(text or "").strip().lower()
    if not text:
        return None
    if text.isdigit():
        return max(1, int(text))
    pattern = re.compile(r"(\d+)\s*([smhdw])")
    matches = pattern.findall(text)
    if not matches:
        return None
    units = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
    total = 0
    for value, unit in matches:
        total += int(value) * units[unit]
    return total or None


def watch_subscriptions(interval_seconds, max_cycles=0):
    interval = max(10, int(interval_seconds))
    print(
        f"\n[i] Mode pantau aktif: cek tiap {interval} detik. "
        "Tekan Ctrl+C untuk berhenti."
    )
    cycle = 0
    try:
        while True:
            cycle += 1
            print("\n" + "=" * 55)
            print(f"[+] Siklus pantau #{cycle} - {now_text()}")
            print("=" * 55)
            check_subscriptions(auto=True)
            if failed_count():
                print(
                    f"\n[i] {failed_count()} item di antrean gagal; "
                    "mencoba ulang..."
                )
                retry_failed_queue(auto=True, respect_backoff=True)
            if max_cycles and cycle >= max_cycles:
                break
            next_time = time.strftime(
                "%Y-%m-%d %H:%M:%S",
                time.localtime(time.time() + interval),
            )
            print(f"\n[i] Siklus berikutnya: {next_time}")
            remaining = interval
            while remaining > 0:
                step = min(30, remaining)
                time.sleep(step)
                remaining -= step
    except KeyboardInterrupt:
        print("\n[i] Mode pantau dihentikan.")
    return 0


def parse_clock_time(text):
    match = re.match(r"^\s*(\d{1,2})[:.](\d{2})\s*$", str(text or ""))
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def seconds_until_clock(text):
    parsed = parse_clock_time(text)
    if not parsed:
        return None
    hour, minute = parsed
    now = time.time()
    local = time.localtime(now)
    target = time.mktime(
        (
            local.tm_year,
            local.tm_mon,
            local.tm_mday,
            hour,
            minute,
            0,
            local.tm_wday,
            local.tm_yday,
            local.tm_isdst,
        )
    )
    if target <= now + 1:
        target += 86400
    return max(1, int(target - now))


def schedule_subscription_check(at_time, repeat=False):
    print(
        f"\n[i] Jadwal cek langganan: {at_time} "
        f"({'setiap hari' if repeat else 'sekali'})."
    )
    while True:
        wait = seconds_until_clock(at_time)
        if not wait:
            print("[!] Format jam tidak valid (contoh: 01:00).")
            return 2
        target_text = time.strftime(
            "%Y-%m-%d %H:%M:%S", time.localtime(time.time() + wait)
        )
        print(f"[i] Menunggu sampai {target_text}... (Ctrl+C = batal)")
        remaining = wait
        try:
            while remaining > 0:
                step = min(60, remaining)
                time.sleep(step)
                remaining -= step
        except KeyboardInterrupt:
            print("\n[i] Jadwal dibatalkan.")
            return 0

        check_subscriptions(auto=True)
        if failed_count():
            retry_failed_queue(auto=True, respect_backoff=True)
        if not repeat:
            return 0
        print("\n[i] Selesai siklus hari ini; menunggu jadwal berikutnya.")


def run_cli(args):
    """Mode non-interaktif untuk dipanggil dari script/cron."""
    global NON_INTERACTIVE
    NON_INTERACTIVE = True

    if args.limit_speed is not None:
        SETTINGS["speed_limit_kb"] = max(0, args.limit_speed)
        print(
            f"[i] Batas kecepatan: "
            f"{args.limit_speed} KB/s"
            if args.limit_speed
            else "[i] Batas kecepatan: tanpa batas"
        )

    if args.export_subs is not None:
        path = args.export_subs or default_export_path(
            "kurama-subscriptions", "json"
        )
        return 0 if export_subscriptions(path, interactive=False) else 1

    if args.export_log is not None:
        path = args.export_log or default_export_path(
            "kurama-log", "txt"
        )
        return (
            0
            if export_log_file(
                path,
                interactive=False,
                include_archives=args.all_logs,
                events_only=args.events_only,
            )
            else 1
        )

    if args.stats is not None:
        return 0 if show_stats(
            export=args.stats, interactive=False
        ) else 1

    if args.backup is not None:
        path = args.backup or default_backup_path()
        return 0 if create_full_backup(
            path, interactive=False
        ) else 1

    needs_lock = bool(
        args.import_subs
        or args.restore
        or args.retry_failed
        or args.check
        or args.watch
        or args.schedule
        or args.batch
        or args.url
    )
    if needs_lock and not acquire_instance_lock():
        return 1

    try:
        if args.import_subs:
            summary = import_subscriptions_file(
                args.import_subs, args.import_mode
            )
            return 0 if summary.get("ok") else 1

        if args.restore:
            return 0 if restore_full_backup(
                args.restore, interactive=False
            ) else 1

        if args.retry_failed:
            success, still_failed = retry_failed_queue(auto=True)
            if still_failed and not success:
                return 1
            return 0

        quality = args.quality or DEFAULT_SUB_QUALITY
        source = args.source or DEFAULT_SUB_SOURCE

        if args.folder:
            folder = os.path.abspath(os.path.expanduser(args.folder))
        else:
            folder = DOWNLOAD_DIR

        if args.check:
            check_subscriptions(auto=True)
            return 0

        if args.watch:
            interval = parse_duration(args.watch)
            if not interval:
                print("[!] Format interval --watch tidak valid (contoh 6h).")
                return 2
            return watch_subscriptions(interval, args.watch_cycles)

        if args.schedule:
            return schedule_subscription_check(
                args.schedule, repeat=args.schedule_repeat
            )

        if args.batch:
            parsed, _path = read_url_batch(args.batch)
            if parsed is None:
                return 1
            urls, invalid = parsed
            if invalid:
                print(f"[i] {len(invalid)} baris bukan URL dilewati.")
            if not urls:
                print("[!] Tidak ada URL valid di file batch.")
                return 2
            done, failed, _skipped = process_url_batch(
                urls,
                episodes_spec=args.episodes,
                quality_pref=quality,
                source_pref=source,
                direct_folder=folder,
            )
            return 0 if failed == 0 else 1

        if not args.url:
            print("[!] Butuh --url, --check, --batch, atau --watch.")
            return 2

        url = args.url.strip()
        if not url.startswith(("http://", "https://")):
            print("[!] URL tidak valid.")
            return 2

        if not (is_anime_page_url(url) or is_episode_page_url(url)):
            if download_file(url, folder):
                remove_failed(url)
                return 0
            queue_failed(
                url,
                title="CLI langsung",
                folder=folder,
                reason=download_failure_reason("Download langsung gagal"),
                kind="direct",
            )
            return 1

        if is_anime_page_url(url) and not is_episode_page_url(url):
            info = fetch_anime_info(url)
            if not info or not info["episodes"]:
                return 1

            selected = parse_episode_selection(
                args.episodes, info["episodes"]
            )
            if not selected:
                print(
                    "[!] Pilih episode dengan --episodes "
                    "(contoh: --episodes 1-3)."
                )
                return 2

            _done, failed = download_episodes(
                selected,
                info["title"],
                quality_pref=quality,
                source_pref=source,
                ask_folder=False,
                skip_existing=not args.force,
                base_dir=folder,
            )
            return 0 if failed == 0 else 1

        # Episode tunggal: samakan dengan menu/batch (subfolder anime +
        # template nama), dan hormati --folder sebagai folder induk.
        anime_title = fetch_anime_title_for_url(url)
        episode_match = re.search(
            r"/episode/(\d+)", urlparse(url).path, re.IGNORECASE
        )
        episode_number = int(episode_match.group(1)) if episode_match else 0
        if anime_title:
            target_folder = anime_folder(
                anime_title,
                quality=quality,
                source=source,
                base_dir=folder,
            )
            target_name = episode_custom_name(
                anime_title,
                episode_number,
                quality=quality,
                source=source,
            )
        else:
            target_folder = folder
            target_name = None

        links = extract_links_from_episode(url)
        if not links:
            queue_failed(
                url,
                title=anime_title,
                episode=episode_number,
                folder=target_folder,
                quality=quality,
                source=source,
                reason="Link unduhan tidak ditemukan",
                custom_name=target_name,
            )
            return 1

        sukses, chosen = download_with_fallback(
            links,
            target_folder,
            referer=url,
            quality_pref=quality,
            source_pref=source,
            custom_name=target_name,
        )
        if sukses:
            remove_failed(url)
            mark_downloaded(
                url,
                title=anime_title,
                quality=chosen["quality"] if chosen else "",
                source=chosen["label"] if chosen else "",
                folder=target_folder,
            )
        else:
            queue_failed(
                url,
                title=anime_title,
                episode=episode_number,
                folder=target_folder,
                quality=quality,
                source=source,
                reason=download_failure_reason(),
                custom_name=target_name,
            )
        return 0 if sukses else 1
    finally:
        release_instance_lock()


def main():
    setup_logging()
    if not acquire_instance_lock():
        return
    migrate_legacy_download_dir()
    purge_old_history()
    if SETTINGS.get("part_max_age_days"):
        cleanup_partial_files(
            SETTINGS["part_max_age_days"], interactive=False
        )
    while True:
        clear_screen()
        banner()

        subscriptions = load_subscriptions()
        failed = failed_count()
        print("\n1. Download (URL, judul anime, link langsung, batch)")
        print(f"2. Langganan anime ({len(subscriptions)} terdaftar)")
        print(f"3. Antrean gagal ({failed} item)")
        print("4. Buka folder unduhan")
        print("5. Riwayat unduhan")
        print("6. Statistik & laporan")
        print("7. Log aktivitas")
        print("8. Pengaturan")
        print("9. Bantuan & diagnosa")
        print("10. Keluar")

        choice = input("\nPilih menu: ").strip()

        if choice == "1":
            handle_download()
            input("\nTekan Enter untuk kembali...")
        elif choice == "2":
            handle_subscriptions()
        elif choice == "3":
            handle_failed_queue()
            input("\nTekan Enter untuk kembali...")
        elif choice == "4":
            open_folder(DOWNLOAD_DIR)
            input("\nTekan Enter untuk kembali...")
        elif choice == "5":
            show_history()
            input("\nTekan Enter untuk kembali...")
        elif choice == "6":
            show_stats()
            input("\nTekan Enter untuk kembali...")
        elif choice == "7":
            handle_logs()
        elif choice == "8":
            handle_settings()
        elif choice == "9":
            handle_help()
        elif choice == "10":
            print("\nTerima kasih telah menggunakan downloader!")
            break
        else:
            print("\n[!] Menu tidak tersedia.")
            input("\nTekan Enter untuk kembali...")

    release_instance_lock()


def cli_main():
    """Titik masuk CLI (dipakai launcher Termux).

    Isi dan urutannya sama dengan blok `if __name__` versi lama, hanya
    dipindah ke fungsi supaya bisa dipanggil dari file launcher.
    """
    try:
        setup_logging()
        migrate_legacy_download_dir()
        arguments = parse_arguments()
        if len(sys.argv) > 1:
            return run_cli(arguments)
        main()
        return 0
    except KeyboardInterrupt:
        print("\n\nProgram dihentikan.")
        return 130


if __name__ == "__main__":
    sys.exit(cli_main())
