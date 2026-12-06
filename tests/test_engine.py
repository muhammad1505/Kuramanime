"""Uji engine kurama-dl tanpa jaringan nyata.

Semua trafik HTTP diarahkan ke server lokal di 127.0.0.1 yang meniru:
Range penuh, server yang mengabaikan Range, 503, 509, koneksi putus di
tengah, dan MEGA tiruan (AES-128-CTR) yang mulai menolak dengan 403 lalu
memberi link baru.

Jalankan dari root repo:
    python3 -m venv .venv
    .venv/bin/pip install -r tests/requirements.txt
    .venv/bin/python -m unittest discover -s tests -v
"""

import collections
import contextlib
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY_ROOT = os.path.join(ROOT, "app", "src", "main", "python")
ENGINE_PATH = os.path.join(PY_ROOT, "engine", "kurama_dl.py")
LAUNCHER = os.path.join(ROOT, "kurama-dl.py")

ENGINE = None
TMP_ROOT = None
SERVER = None
BASE = ""

PARALLEL_SIZE = 4 * 1024 * 1024 + 64 * 1024  # di atas PARALLEL_MIN_SIZE
SMALL_SIZE = 1024 * 1024


def _pattern(size):
    """Payload deterministik tanpa RNG mahal."""
    block = bytes(range(256))
    return (block * (size // 256 + 1))[:size]


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    payload = _pattern(PARALLEL_SIZE)
    mega_cipher = b""
    seen = None          # list of (path, query, range_header)
    flaky_left = 1       # sisa respons /resume yang harus diputus

    def log_message(self, *args):
        pass

    # ---------- util ----------
    def _record(self):
        path, _, query = self.path.partition("?")
        self.seen.append((path, query, self.headers.get("Range")))
        return path, query

    def _body(self, path):
        if path.startswith("/mega"):
            return self.mega_cipher
        return self.payload

    def _send_slice(self, data, start, end, total, status=206):
        self.send_response(status)
        self.send_header("Content-Type", "application/octet-stream")
        if status == 206:
            self.send_header(
                "Content-Range", f"bytes {start}-{end}/{total}"
            )
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        self.wfile.write(data[start:end + 1])

    def _send_full(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _range_bounds(self, data):
        raw = self.headers.get("Range") or ""
        if not raw.startswith("bytes="):
            return None
        start_s, _, end_s = raw[len("bytes="):].partition("-")
        start = int(start_s or 0)
        end = int(end_s) if end_s else len(data) - 1
        return start, min(end, len(data) - 1)

    def _probe(self):
        return self.headers.get("Range") == "bytes=0-511"

    def _abort_midway(self, data):
        total = len(data)
        half = total // 2
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(total))
        self.end_headers()
        self.wfile.write(data[:half])
        try:
            self.wfile.flush()
        except OSError:
            pass
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.connection.close()
        except OSError:
            pass
        self.close_connection = True

    # ---------- routing ----------
    def do_GET(self):
        path, query = self._record()
        data = self._body(path)

        if path == "/reject503":
            if self._probe():
                self._send_slice(data, 0, 511, len(data))
            elif self.headers.get("Range"):
                self.send_response(503)
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                self._send_full(data)
            return

        if path == "/norange":
            # Probe dijawab 206 (supaya engine memilih paralel), tapi
            # permintaan bagian berikutnya sengaja mengabaikan Range.
            if self._probe():
                self._send_slice(data, 0, 511, len(data))
            else:
                self._send_full(data)
            return

        if path == "/resume" and not self._probe():
            with _LOCK:
                left = type(self).flaky_left
                if left > 0:
                    type(self).flaky_left = left - 1
                    abort = True
                else:
                    abort = False
            if abort:
                self._abort_midway(data)
                return

        if path == "/slow":
            if self._probe():
                self._send_slice(data, 0, 511, len(data))
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            step = 16 * 1024
            try:
                for offset in range(0, len(data), step):
                    self.wfile.write(data[offset:offset + step])
                    self.wfile.flush()
                    time.sleep(0.02)
            except OSError:
                pass
            return

        if path == "/mega":
            if query == "v=1" and not self._probe():
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

        if path == "/mega509":
            if not self._probe():
                self.send_response(509)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

        bounds = self._range_bounds(data)
        if bounds is None:
            self._send_full(data)
        else:
            start, end = bounds
            self._send_slice(data, start, end, len(data))


_LOCK = threading.Lock()


def setUpModule():
    global ENGINE, TMP_ROOT, SERVER, BASE
    TMP_ROOT = tempfile.mkdtemp(prefix="kurama-test-")
    os.environ["KURAMA_DL_CONFIG"] = TMP_ROOT

    if PY_ROOT not in sys.path:
        sys.path.insert(0, PY_ROOT)
    if ENGINE is None:
        # Impor sebagai paket supaya engine.api memakai modul yang sama
        # (state global tidak terduplikasi).
        ENGINE = importlib.import_module("engine.kurama_dl")

    _Handler.seen = []
    _Handler.flaky_left = 1
    _Handler.payload = _pattern(PARALLEL_SIZE)
    _Handler.mega_cipher = bytes(PARALLEL_SIZE)

    SERVER = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    SERVER.daemon_threads = True
    thread = threading.Thread(target=SERVER.serve_forever, daemon=True)
    thread.start()
    BASE = f"http://127.0.0.1:{SERVER.server_address[1]}"


def tearDownModule():
    if SERVER is not None:
        SERVER.shutdown()
        SERVER.server_close()
    shutil.rmtree(TMP_ROOT, ignore_errors=True)


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.base = BASE
        self.mod = ENGINE
        self.engine_test_dir = tempfile.mkdtemp(dir=TMP_ROOT)
        _Handler.seen.clear()
        _Handler.flaky_left = 1
        self.mod.SETTINGS["parallel"] = True
        self.mod.SETTINGS["threads"] = 4
        self.mod.SETTINGS["speed_limit_kb"] = 0
        self.mod.SETTINGS["verify_media"] = False
        self.mod.SETTINGS["notify_downloads"] = False
        if hasattr(self.mod, "clear_stop"):
            self.mod.clear_stop()

    # ---------- helpers ----------
    def _download(self, path, name="out.mkv", folder=None):
        folder = folder or self.engine_test_dir
        return self.mod.download_file(
            self.base + path, folder, custom_name=name
        )

    def _read(self, name="out.mkv", folder=None):
        folder = folder or self.engine_test_dir
        with open(os.path.join(folder, name), "rb") as handle:
            return handle.read()

    def _saw_range_start(self, start):
        return any(
            rng and rng.startswith(f"bytes={start}-")
            for _path, _query, rng in _Handler.seen
        )

    # ---------- skenario ----------
    def test_parallel_full_download(self):
        """Unduh paralel penuh: banyak Range, file identik, sisa bersih."""
        ok = self._download("/full", "par.mkv")
        self.assertTrue(ok)
        self.assertEqual(self._read("par.mkv"), _Handler.payload)
        ranges = [rng for _p, _q, rng in _Handler.seen if rng]
        self.assertGreaterEqual(len(ranges), 3, "harus ada beberapa Range")
        leftovers = [
            name for name in os.listdir(self.engine_test_dir)
            if name.endswith((".part", ".state"))
        ]
        self.assertEqual(leftovers, [])

    def test_resume_after_disconnect(self):
        """Putus di tengah lalu lanjutkan hanya dari byte yang tersisa."""
        # Jalur paralel punya retry internal yang menutupi putus koneksi,
        # jadi skenario resume diuji pada single-stream.
        self.mod.SETTINGS["parallel"] = False
        ok = self._download("/resume", "resume.mkv")
        self.assertFalse(ok, "percobaan pertama harus gagal")
        part = os.path.join(self.engine_test_dir, "resume.mkv.part")
        self.assertTrue(os.path.exists(part))
        already = os.path.getsize(part)
        self.assertGreater(already, 0)

        _Handler.seen.clear()
        ok = self._download("/resume", "resume.mkv")
        self.assertTrue(ok)
        self.assertEqual(self._read("resume.mkv"), _Handler.payload)
        self.assertTrue(
            self._saw_range_start(already),
            f"harus minta Range mulai byte {already}; "
            f"terlihat: {[r for _p, _q, r in _Handler.seen]}",
        )
        served = [
            rng for _p, _q, rng in _Handler.seen if rng
            and not rng.startswith("bytes=0-511")
        ]
        self.assertTrue(served)
        self.assertEqual(
            os.path.exists(part), False, ".part harus hilang setelah sukses"
        )

    def test_file_sink_called_once_after_success(self):
        """Hook penyimpanan Android menerima file yang sudah final."""
        seen = []
        self.mod.configure_runtime(file_sink=seen.append)
        try:
            ok = self._download("/full", "sink.mkv")
        finally:
            self.mod._FILE_SINK = None

        self.assertTrue(ok)
        self.assertEqual(len(seen), 1, f"harus sekali, dapat {seen}")
        payload = seen[0]
        self.assertEqual(payload["name"], "sink.mkv")
        self.assertEqual(payload["size"], len(_Handler.payload))
        self.assertTrue(os.path.isabs(payload["path"]))
        self.assertTrue(payload["path"].endswith("sink.mkv"))
        self.assertFalse(os.path.exists(payload["path"] + ".part"))

    def test_cancel_is_fast(self):
        """Pembatalan lewat stop event berhenti cepat dan menyimpan .part."""
        self.assertTrue(
            hasattr(self.mod, "request_stop"),
            "engine belum punya request_stop() (jalur Android)",
        )
        folder = self.engine_test_dir
        result = {}

        def worker():
            result["ok"] = self.mod.download_file(
                self.base + "/slow", folder, custom_name="slow.mkv"
            )

        thread = threading.Thread(target=worker)
        started = time.time()
        thread.start()
        time.sleep(0.4)
        self.mod.request_stop()
        thread.join(timeout=10)
        elapsed = time.time() - started
        thread.join(timeout=1)
        self.assertFalse(thread.is_alive(), "thread tidak berhenti")
        self.assertFalse(result.get("ok"))
        self.assertLess(elapsed, 5.0, "pembatalan terlalu lambat")
        self.assertIn("Dibatalkan", self.mod.download_failure_reason())
        self.assertTrue(
            os.path.exists(os.path.join(folder, "slow.mkv.part")),
            ".part harus disimpan untuk dilanjutkan",
        )

    def test_ignore_range_falls_back_to_single_stream(self):
        """Server mengabaikan Range: paralel batal, single-stream jalan."""
        ok = self._download("/norange", "norange.mkv")
        self.assertTrue(ok)
        self.assertEqual(self._read("norange.mkv"), _Handler.payload)

    def test_503_falls_back_to_single_stream(self):
        ok = self._download("/reject503", "rej.mkv")
        self.assertTrue(ok)
        self.assertEqual(self._read("rej.mkv"), _Handler.payload)

    def test_mega_403_refreshes_link_and_decrypts(self):
        """MEGA: link lama 403, minta link baru, lanjut, lalu dekripsi."""
        payload = _pattern(SMALL_SIZE)
        key = bytes(range(16))
        iv = bytes(range(16, 32))
        from cryptography.hazmat.primitives.ciphers import (
            Cipher, algorithms, modes,
        )

        encryptor = Cipher(algorithms.AES(key), modes.CTR(iv)).encryptor()
        _Handler.mega_cipher = encryptor.update(payload) + encryptor.finalize()

        calls = {"n": 0}

        def fake_resolve(url, session=None, filename_hint=None, referer=None):
            calls["n"] += 1
            query = "v=1" if calls["n"] == 1 else "v=2"
            return {
                "url": f"{self.base}/mega?{query}",
                "headers": {},
                "filename": "mega.mkv",
                "size": SMALL_SIZE,
                "decrypt": {"key": key, "iv": iv},
                "note": "MEGA uji",
            }

        original = self.mod.resolve_download_source
        self.mod.resolve_download_source = fake_resolve
        try:
            ok = self.mod.download_file(
                "https://mega.test/mock", self.engine_test_dir,
                custom_name="mega.mkv",
            )
        finally:
            self.mod.resolve_download_source = original

        self.assertTrue(ok, "unduh MEGA tiruan harus berhasil")
        self.assertEqual(calls["n"], 2, "harus minta link baru sekali")
        self.assertEqual(self._read("mega.mkv"), payload)
        leftovers = [
            name for name in os.listdir(self.engine_test_dir)
            if ".mega" in name or name.endswith(".dec.part")
        ]
        self.assertEqual(leftovers, [])

    def test_mega_509_reports_quota(self):
        def fake_resolve(url, session=None, filename_hint=None, referer=None):
            return {
                "url": f"{self.base}/mega509?v=1",
                "headers": {},
                "filename": "quota.mkv",
                "size": SMALL_SIZE,
                "decrypt": {"key": bytes(16), "iv": bytes(range(16))},
            }

        original = self.mod.resolve_download_source
        self.mod.resolve_download_source = fake_resolve
        try:
            ok = self.mod.download_file(
                "https://mega.test/quota", self.engine_test_dir,
                custom_name="quota.mkv",
            )
        finally:
            self.mod.resolve_download_source = original

        self.assertFalse(ok)
        self.assertIn("Kuota", self.mod.download_failure_reason())

    def test_quality_preference_keeps_format(self):
        """MKV 480p tidak boleh diam-diam menjadi MP4 480p."""
        links = [
            {"label": "Extra 1", "quality": "MP4 480p", "url": "mp4-480"},
            {"label": "Extra 1", "quality": "MKV 720p", "url": "mkv-720"},
            {"label": "Extra 2", "quality": "MKV 1080p", "url": "mkv-1080"},
        ]
        chosen = self.mod.choose_subscription_link(links, "MKV 480p", "Extra 1")
        self.assertEqual(chosen["quality"], "MKV 720p")
        self.assertEqual(chosen["url"], "mkv-720")

    def test_quality_exact_and_source_preference(self):
        links = [
            {"label": "Extra 2", "quality": "MKV 480p", "url": "mkv-480-extra2"},
            {"label": "Extra 1", "quality": "MKV 480p", "url": "mkv-480-extra1"},
            {"label": "Extra 1", "quality": "MKV 720p", "url": "mkv-720"},
        ]
        chosen = self.mod.choose_subscription_link(links, "MKV 480p", "Extra 1")
        self.assertEqual(chosen["url"], "mkv-480-extra1")

    def test_quality_note_explains_substitution(self):
        chosen = {"label": "Extra 2", "quality": "MKV 720p", "url": "x"}
        note = self.mod.mirror_choice_note(
            chosen, quality_pref="MKV 480p", source_pref="Extra 1"
        )
        self.assertIn("MKV 480p", note)
        self.assertIn("MKV 720p", note)
        self.assertIn("Extra 1", note)

    def test_extract_anime_cover_prefers_poster(self):
        html = """
        <html><head>
          <meta property="og:image" content="/og.jpg">
        </head><body>
          <div class="anime__details__pic__mobile set-bg"
               data-setbg="https://cdn.test/poster.jpg"></div>
        </body></html>
        """
        cover = self.mod.extract_anime_cover(
            html, "https://v20.kuramanime.ing/anime/1/contoh"
        )
        self.assertEqual(cover, "https://cdn.test/poster.jpg")

    def test_extract_anime_cover_relative_fallback(self):
        html = """
        <html><head>
          <meta property="og:image" content="/images/og.jpg">
        </head></html>
        """
        cover = self.mod.extract_anime_cover(
            html, "https://v20.kuramanime.ing/anime/1/contoh"
        )
        self.assertEqual(cover, "https://v20.kuramanime.ing/images/og.jpg")


class _FakeResults(list):
    page = 2
    has_next = True


class _Callback:
    """Tiruan objek Java yang dipanggil engine lewat callAttr()."""

    def __init__(self):
        self.events = []

    def callAttr(self, name, payload):
        self.events.append(json.loads(payload))


class ApiTest(unittest.TestCase):
    """Kontrak JSON yang dipakai Kotlin (app/src/main/python/engine/api.py)."""

    PATH_NAMES = (
        "CONFIG_DIR", "CONFIG_FILE", "SUBSCRIPTION_FILE", "HISTORY_FILE",
        "FAILED_FILE", "LOCK_FILE", "LOG_DIR", "LOG_FILE", "BACKUP_DIR",
        "DOWNLOAD_DIR", "FULL_BACKUP_FILES",
    )
    FLAG_NAMES = ("ANDROID", "NON_INTERACTIVE")
    RUNTIME_NAMES = (
        "DEFAULT_SUB_QUALITY", "DEFAULT_SUB_SOURCE", "DOWNLOAD_THREADS",
    )

    def setUp(self):
        self.mod = ENGINE
        self.saved = {name: getattr(self.mod, name) for name in self.PATH_NAMES}
        self.saved_flags = {name: getattr(self.mod, name) for name in self.FLAG_NAMES}
        self.saved_runtime = {
            name: getattr(self.mod, name) for name in self.RUNTIME_NAMES
        }
        self.saved_settings = dict(self.mod.SETTINGS)
        self.api = importlib.import_module("engine.api")
        self.dir = tempfile.mkdtemp(dir=TMP_ROOT)
        self.out = tempfile.mkdtemp(dir=TMP_ROOT)

    def tearDown(self):
        self.mod._EMITTER = None
        self.mod._PROGRESS = None
        self.mod._NOTIFIER = None
        self.mod.clear_stop()
        for name, value in self.saved.items():
            setattr(self.mod, name, value)
        for name, value in self.saved_flags.items():
            setattr(self.mod, name, value)
        for name, value in self.saved_runtime.items():
            setattr(self.mod, name, value)
        self.mod.SETTINGS.clear()
        self.mod.SETTINGS.update(self.saved_settings)
        self.api._CALLBACK = None

    def test_site_candidates_include_dynamic_seeds(self):
        """Resolver mencoba redirector resmi sebelum domain versi lama."""
        self.mod.SETTINGS["site_url"] = ""
        candidates = self.mod.site_candidates()
        self.assertIn("https://s0.kuramalink.app", candidates)
        self.assertIn("https://b1.kuramalink.my.id", candidates)
        self.assertIn("https://kuramanime.ing", candidates)
        self.assertLess(
            candidates.index("https://s0.kuramalink.app"),
            candidates.index("https://kuramanime.com"),
        )

    def test_probe_site_rejects_non_kuramanime_and_challenge(self):
        """Domain lain atau halaman tantangan tidak dianggap situs aktif."""
        old_get = self.mod.requests.get

        class Response:
            def __init__(self, text, url):
                self.text = text
                self.url = url

            def raise_for_status(self):
                return None

        try:
            self.mod.requests.get = lambda *a, **k: Response(
                "<title>Situs lain</title>", "https://contoh.test/"
            )
            self.assertEqual(self.mod.probe_site_base("https://contoh.test"), "")
            self.mod.requests.get = lambda *a, **k: Response(
                "Just a moment...", "https://v20.kuramanime.ing/"
            )
            self.assertEqual(
                self.mod.probe_site_base("https://kuramanime.ing"), ""
            )
            self.mod.requests.get = lambda *a, **k: Response(
                "<title>Kuramanime</title>", "https://v20.kuramanime.ing/"
            )
            self.assertEqual(
                self.mod.probe_site_base("https://kuramanime.ing"),
                "https://v20.kuramanime.ing",
            )
        finally:
            self.mod.requests.get = old_get

    def test_configure_and_version(self):
        payload = json.loads(self.api.configure(self.dir, self.out))
        self.assertTrue(payload["ok"])
        info = json.loads(self.api.version())["data"]
        self.assertEqual(info["config_dir"], os.path.abspath(self.dir))
        self.assertTrue(info["android"])
        self.assertEqual(info["version"], "3.0")

    def test_configure_applies_saved_settings_and_maintenance(self):
        """Pengaturan di disk dipakai sejak awal, termasuk perawatan data."""
        with open(
            os.path.join(self.dir, "config.json"), "w", encoding="utf-8"
        ) as handle:
            json.dump(
                {
                    "quality": "MKV 480p",
                    "source": "MEGA",
                    "threads": 2,
                    "notify_enabled": True,
                    "history_days": 1,
                    "part_max_age_days": 1,
                },
                handle,
            )
        with open(
            os.path.join(self.dir, "history.json"), "w", encoding="utf-8"
        ) as handle:
            json.dump(
                {
                    "lama": {
                        "url": "https://contoh.test/lama",
                        "title": "Lama",
                        "time": "2000-01-01 00:00:00",
                    }
                },
                handle,
            )
        stale = os.path.join(self.out, "stale.part")
        with open(stale, "wb") as handle:
            handle.write(b"x")
        old = time.time() - 3 * 86400
        os.utime(stale, (old, old))

        payload = json.loads(self.api.configure(self.dir, self.out))
        self.assertTrue(payload["ok"], payload)
        self.assertEqual(self.mod.SETTINGS["quality"], "MKV 480p")
        self.assertEqual(self.mod.DEFAULT_SUB_QUALITY, "MKV 480p")
        self.assertEqual(self.mod.DEFAULT_SUB_SOURCE, "MEGA")
        self.assertEqual(self.mod.DOWNLOAD_THREADS, 2)
        self.assertTrue(self.mod.SETTINGS["notify_enabled"])
        self.assertEqual(
            self.mod.SETTINGS["download_dir"], os.path.abspath(self.out)
        )
        self.assertEqual(self.mod.load_history(), {})
        self.assertFalse(os.path.exists(stale))

    def test_errors_come_back_as_json_not_exceptions(self):
        self.api.configure(self.dir, self.out)
        payload = json.loads(self.api.anime_info(""))
        self.assertFalse(payload["ok"])
        self.assertIn("error", payload)

    def test_search_shape_and_callback_plumbing(self):
        callback = _Callback()
        self.api.configure(self.dir, self.out, callback)

        original = self.api.core.search_anime
        self.api.core.search_anime = lambda query, page=1: _FakeResults(
            [{"title": "Naruto", "url": "https://x/anime/1"}]
        )
        try:
            payload = json.loads(self.api.search("naruto"))
        finally:
            self.api.core.search_anime = original

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["page"], 2)
        self.assertTrue(payload["data"]["has_next"])
        self.assertEqual(payload["data"]["results"][0]["title"], "Naruto")

        # engine.emit() harus sampai ke callback sebagai {"type": "log"}.
        self.api.core.emit("halo dari engine")
        logs = [e for e in callback.events if e.get("type") == "log"]
        self.assertTrue(any("halo dari engine" in e["message"] for e in logs))


    def test_run_download_relays_counts_and_prints(self):
        """Job unduhan Android: pilihan episode, hasil, dan print() jadi log."""
        callback = _Callback()
        self.api.configure(self.dir, self.out, callback)
        calls = {}

        def fake_download(selected, **kwargs):
            calls["selected"] = selected
            calls["kwargs"] = kwargs
            print("[i] baris orkestrasi")
            return 2, 1

        original = self.api.core.download_episodes
        self.api.core.download_episodes = fake_download
        try:
            payload = json.loads(
                self.api.run_download(
                    json.dumps(
                        {
                            "title": "Naruto",
                            "episodes": [
                                {"episode": 1, "url": "https://x/ep/1"},
                                {"episode": 2, "url": "https://x/ep/2"},
                            ],
                        },
                        ensure_ascii=False,
                    )
                )
            )
        finally:
            self.api.core.download_episodes = original

        self.assertTrue(payload["ok"], payload)
        self.assertEqual(payload["data"]["done"], 2)
        self.assertEqual(payload["data"]["failed"], 1)
        self.assertEqual(
            calls["selected"],
            [(1, "https://x/ep/1"), (2, "https://x/ep/2")],
        )
        self.assertFalse(calls["kwargs"]["ask_folder"])
        self.assertTrue(calls["kwargs"]["skip_existing"])
        self.assertEqual(calls["kwargs"]["anime_title"], "Naruto")

        logs = [e["message"] for e in callback.events if e.get("type") == "log"]
        self.assertTrue(
            any("baris orkestrasi" in line for line in logs), logs
        )

    def test_run_download_rejects_empty_selection(self):
        self.api.configure(self.dir, self.out)
        payload = json.loads(self.api.run_download(json.dumps({"episodes": []})))
        self.assertFalse(payload["ok"])
        self.assertIn("episode", payload["error"].lower())

    def test_direct_download_request(self):
        """URL langsung memakai download_file, bukan extract_links_from_episode."""
        self.api.configure(self.dir, self.out)
        calls = {}

        def fake_download(url, folder, custom_name=None):
            calls["url"] = url
            calls["folder"] = folder
            calls["name"] = custom_name
            return True

        original = self.api.core.download_file
        self.api.core.download_file = fake_download
        try:
            payload = json.loads(
                self.api.run_download(
                    json.dumps(
                        {
                            "title": "Uji",
                            "filename": "langsung.mkv",
                            "direct": {"url": "https://contoh.test/file.mkv"},
                        }
                    )
                )
            )
        finally:
            self.api.core.download_file = original

        self.assertTrue(payload["ok"], payload)
        self.assertEqual(payload["data"]["done"], 1)
        self.assertEqual(payload["data"]["failed"], 0)
        self.assertEqual(calls["url"], "https://contoh.test/file.mkv")
        self.assertEqual(calls["name"], "langsung.mkv")
        self.assertTrue(calls["folder"].startswith(os.path.abspath(self.out)))

        history = json.loads(self.api.history())["data"]
        self.assertEqual(history["total"], 1)
        self.assertEqual(
            history["items"][0]["url"], "https://contoh.test/file.mkv"
        )

    def test_direct_download_failure_enters_failed_queue(self):
        """Link langsung yang gagal bisa dicoba ulang dari layar antrean."""
        self.api.configure(self.dir, self.out)
        original = self.api.core.download_file
        self.api.core.download_file = lambda *args, **kwargs: False
        try:
            payload = json.loads(
                self.api.run_download(
                    json.dumps(
                        {
                            "title": "Uji gagal",
                            "direct": {"url": "https://contoh.test/gagal.mkv"},
                        }
                    )
                )
            )
        finally:
            self.api.core.download_file = original

        self.assertTrue(payload["ok"], payload)
        self.assertEqual(payload["data"]["done"], 0)
        self.assertEqual(payload["data"]["failed"], 1)
        failed = json.loads(self.api.failed_queue())["data"]
        self.assertEqual(failed["total"], 1)
        self.assertEqual(failed["items"][0]["kind"], "direct")
        self.assertIn("langsung", failed["items"][0]["reason"].lower())

    def test_subscription_crud_via_api(self):
        """Tambah/ubah/hapus langganan tanpa input() atau terminal."""
        self.api.configure(self.dir, self.out)
        request = {
            "url": "https://contoh.test/anime/123/contoh",
            "anime_id": "123",
            "title": "Contoh",
            "latest_episode": 12,
            "last_episode": 10,
            "quality": "MKV 1080p",
            "source": "Extra 1",
            "mode": "notify",
            "max_episodes": 2,
        }
        payload = json.loads(
            self.api.subscription_add(json.dumps(request))
        )
        self.assertTrue(payload["ok"], payload)
        self.assertTrue(payload["data"]["added"])
        self.assertEqual(payload["data"]["item"]["mode"], "notify")

        listing = json.loads(self.api.subscriptions())
        self.assertEqual(listing["data"]["total"], 1)
        item = listing["data"]["items"][0]
        self.assertEqual(item["key"], "123")
        self.assertEqual(item["last_episode"], 10)
        self.assertEqual(item["quality"], "MKV 1080p")

        updated = json.loads(
            self.api.subscription_update(
                json.dumps({"key": "123", "mode": "auto", "max_episodes": 0})
            )
        )
        self.assertTrue(updated["ok"], updated)
        self.assertEqual(updated["data"]["item"]["mode"], "auto")

        removed = json.loads(self.api.subscription_remove("123"))
        self.assertTrue(removed["ok"], removed)
        self.assertTrue(removed["data"]["removed"])
        listing = json.loads(self.api.subscriptions())
        self.assertEqual(listing["data"]["total"], 0)

    def test_history_failed_and_options_via_api(self):
        """Layar riwayat/antrean membaca format JSON lama tanpa mengubahnya."""
        self.api.configure(self.dir, self.out)
        self.mod.mark_downloaded(
            "https://contoh.test/episode/3",
            title="Contoh",
            quality="MKV 720p",
            source="Extra 1",
            folder="/tmp/contoh",
        )
        self.mod.queue_failed(
            "https://contoh.test/episode/4",
            title="Contoh",
            episode=4,
            reason="Semua mirror gagal",
        )

        history = json.loads(self.api.history())["data"]
        self.assertEqual(history["total"], 1)
        self.assertEqual(history["items"][0]["title"], "Contoh")
        exported = json.loads(self.api.history_export())["data"]["text"]
        self.assertIn("downloads", exported)

        failed = json.loads(self.api.failed_queue())["data"]
        self.assertEqual(failed["total"], 1)
        self.assertEqual(failed["items"][0]["attempts"], 1)
        self.assertIn("mirror", failed["items"][0]["reason"].lower())

        options = json.loads(self.api.options())["data"]
        self.assertIn("MKV 720p", options["qualities"])
        self.assertIn("Extra 1", options["sources"])
        self.assertIn("threads", options)

    def test_history_and_failed_removal_via_api(self):
        """Layar Unduhan bisa menghapus satu entri atau membersihkan semua."""
        self.api.configure(self.dir, self.out)
        self.mod.mark_downloaded(
            "https://contoh.test/episode/1",
            title="Satu",
            quality="MKV 720p",
        )
        self.mod.mark_downloaded(
            "https://contoh.test/episode/2",
            title="Dua",
            quality="MP4 480p",
        )
        self.mod.queue_failed(
            "https://contoh.test/episode/3",
            title="Tiga",
            episode=3,
            reason="uji",
        )
        self.mod.queue_failed(
            "https://contoh.test/episode/4",
            title="Empat",
            episode=4,
            reason="uji",
        )

        history = json.loads(self.api.history())["data"]
        key = history["items"][0]["key"]
        removed = json.loads(self.api.history_remove(key))
        self.assertTrue(removed["data"]["removed"], removed)
        self.assertEqual(
            json.loads(self.api.history())["data"]["total"], 1
        )

        failed = json.loads(self.api.failed_queue())["data"]
        failed_key = failed["items"][0]["key"]
        removed = json.loads(self.api.failed_remove(failed_key))
        self.assertTrue(removed["data"]["removed"], removed)
        self.assertEqual(
            json.loads(self.api.failed_queue())["data"]["total"], 1
        )

        cleared = json.loads(self.api.failed_clear())
        self.assertEqual(cleared["data"]["cleared"], 1)
        self.assertEqual(
            json.loads(self.api.failed_queue())["data"]["total"], 0
        )
        cleared = json.loads(self.api.history_clear())
        self.assertEqual(cleared["data"]["cleared"], 1)
        self.assertEqual(json.loads(self.api.history())["data"]["total"], 0)

    def test_log_client_writes_to_activity_log(self):
        self.api.configure(self.dir, self.out)
        payload = json.loads(
            self.api.log_client("DownloadWorker java.lang.IllegalStateException: uji")
        )
        self.assertTrue(payload["ok"], payload)
        tail = json.loads(self.api.log_tail(100))["data"]["lines"]
        self.assertTrue(
            any("IllegalStateException" in line for line in tail),
            tail[-10:],
        )

    def test_telegram_poll_stops_when_disabled(self):
        """Tanpa kendali bot, polling tidak menghubungi Telegram."""
        self.api.configure(self.dir, self.out)
        settings = self.mod.load_settings()
        settings["telegram_control"] = False
        settings["notify_telegram_token"] = ""
        settings["notify_telegram_chat"] = ""
        self.mod.save_settings(settings)
        self.mod.SETTINGS.update(settings)

        payload = json.loads(self.api.telegram_poll(1))
        self.assertTrue(payload["ok"], payload)
        self.assertFalse(payload["data"]["enabled"])
        self.assertEqual(payload["data"]["actions"], [])

        notify = json.loads(self.api.telegram_notify("uji"))
        self.assertTrue(notify["ok"], notify)
        self.assertFalse(notify["data"]["sent"])

    def test_telegram_test_requires_token(self):
        self.api.configure(self.dir, self.out)
        settings = self.mod.load_settings()
        settings["notify_telegram_token"] = ""
        settings["notify_telegram_chat"] = ""
        self.mod.save_settings(settings)
        self.mod.SETTINGS.update(settings)

        payload = json.loads(self.api.telegram_test())
        self.assertFalse(payload["ok"], payload)
        self.assertIn("Token", payload["error"])

    def test_log_tail_and_export(self):
        self.api.configure(self.dir, self.out)
        self.mod.log_event("UJI", "baris log untuk layar")
        self.mod.flush_log_buffer()
        tail = json.loads(self.api.log_tail(50))
        self.assertTrue(tail["ok"], tail)
        self.assertTrue(
            any("baris log untuk layar" in line for line in tail["data"]["lines"])
        )
        exported = json.loads(self.api.log_export())["data"]
        self.assertIn("baris log untuk layar", exported["text"])

    def test_settings_roundtrip_and_tokens_masked(self):
        """Layar Atur menyimpan nilai; token tidak dikirim balik."""
        self.api.configure(self.dir, self.out)
        request = {
            "quality": "MKV 1080p",
            "source": "Extra 2",
            "threads": 3,
            "parallel": False,
            "site_url": "https://contoh.test/",
            "notify_enabled": True,
            "notify_downloads": False,
            "telegram_token": "RAHASIA-UJI",
            "telegram_chat": "12345",
            "webhook": "https://contoh.test/hook",
            "folder_template": "{anime}/{quality}",
            "file_template": "{anime} - {episode}",
            "history_days": 30,
            "min_free_mb": 500,
            "speed_limit_kb": 128,
            "part_max_age_days": 7,
            "default_sub_mode": "notify",
            "default_sub_max_episodes": 2,
            "retry_max_attempts": 9,
            "retry_backoff_minutes": 15,
        }
        self.mod._SITE_BASE_CACHE.update(
            url="https://lama.test", time=time.time()
        )
        saved = json.loads(self.api.settings_save(json.dumps(request)))
        self.assertTrue(saved["ok"], saved)
        data = saved["data"]
        self.assertEqual(data["quality"], "MKV 1080p")
        self.assertEqual(data["threads"], 3)
        self.assertEqual(self.mod._SITE_BASE_CACHE["url"], "")
        self.assertEqual(data["site_url"], "https://contoh.test")
        self.assertTrue(data["telegram_token_set"])
        self.assertTrue(data["webhook_set"])
        self.assertNotIn("RAHASIA-UJI", json.dumps(saved))
        self.assertEqual(self.mod.DEFAULT_SUB_QUALITY, "MKV 1080p")
        self.assertEqual(self.mod.DEFAULT_SUB_SOURCE, "Extra 2")
        self.assertEqual(self.mod.DOWNLOAD_THREADS, 3)

        with open(self.mod.CONFIG_FILE, encoding="utf-8") as handle:
            stored = json.load(handle)
        self.assertEqual(stored["notify_telegram_token"], "RAHASIA-UJI")

        # Token kosong berarti "tidak diubah", bukan menghapus.
        kept = json.loads(
            self.api.settings_save(json.dumps({"threads": 4}))
        )
        self.assertTrue(kept["data"]["telegram_token_set"])
        with open(self.mod.CONFIG_FILE, encoding="utf-8") as handle:
            self.assertEqual(
                json.load(handle)["notify_telegram_token"], "RAHASIA-UJI"
            )

        cleared = json.loads(
            self.api.settings_save(
                json.dumps({"clear_telegram_token": True})
            )
        )
        self.assertFalse(cleared["data"]["telegram_token_set"])
        with open(self.mod.CONFIG_FILE, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["notify_telegram_token"], "")

        rejected = json.loads(
            self.api.settings_save(json.dumps({"site_url": "ftp://salah"}))
        )
        self.assertFalse(rejected["ok"])
        rejected = json.loads(
            self.api.settings_save(json.dumps({"webhook": "ftp://salah"}))
        )
        self.assertFalse(rejected["ok"])

    def test_backup_redacts_tokens_and_restore_keeps_local(self):
        """Backup membuang token; restore menyimpan token lokal."""
        self.api.configure(self.dir, self.out)
        self.api.settings_save(
            json.dumps(
                {
                    "quality": "MKV 1080p",
                    "telegram_token": "RAHASIA-UJI",
                    "webhook": "https://contoh.test/hook",
                }
            )
        )

        created = json.loads(self.api.backup_create("{}"))
        self.assertTrue(created["ok"], created)
        self.assertFalse(created["data"]["includes_secrets"])
        path = created["data"]["path"]
        with zipfile.ZipFile(path) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            config = json.loads(archive.read("config.json"))
        self.assertTrue(manifest["redacted"])
        self.assertNotIn("notify_telegram_token", config)
        self.assertNotIn("notify_webhook", config)
        self.assertFalse(config["telegram_control"])
        self.assertIn("config.json", manifest["files"])

        full = json.loads(
            self.api.backup_create(json.dumps({"include_secrets": True}))
        )
        self.assertTrue(full["ok"], full)
        with zipfile.ZipFile(full["data"]["path"]) as archive:
            config = json.loads(archive.read("config.json"))
        self.assertEqual(config["notify_telegram_token"], "RAHASIA-UJI")

        # Ubah pengaturan setelah backup, lalu pulihkan backup lama.
        self.api.settings_save(json.dumps({"quality": "MKV 480p"}))
        restored = json.loads(
            self.api.backup_restore(json.dumps({"path": path}))
        )
        self.assertTrue(restored["ok"], restored)
        self.assertEqual(restored["data"]["settings"]["quality"], "MKV 1080p")
        with open(self.mod.CONFIG_FILE, encoding="utf-8") as handle:
            stored = json.load(handle)
        self.assertEqual(stored["quality"], "MKV 1080p")
        self.assertEqual(stored["notify_telegram_token"], "RAHASIA-UJI")
        self.assertEqual(stored["notify_webhook"], "https://contoh.test/hook")

        outside = json.loads(
            self.api.backup_restore(json.dumps({"path": "/etc/hosts"}))
        )
        self.assertFalse(outside["ok"])
        self.assertIn("folder data", outside["error"])


class TelegramBotTest(unittest.TestCase):
    """Perintah bot dipisah dari jaringan agar bisa diuji tanpa Telegram."""

    def setUp(self):
        self.bot = importlib.import_module("engine.telegram_bot")

    def test_episode_spec_supports_ranges_and_all(self):
        self.assertEqual(
            self.bot._episode_spec("1-3,5", [1, 2, 3, 4, 5, 6]),
            [1, 2, 3, 5],
        )
        self.assertEqual(self.bot._episode_spec("semua", [1, 2]), [1, 2])
        self.assertEqual(self.bot._episode_spec("9", [1, 2]), [])
        self.assertEqual(self.bot._episode_spec("3-1", [1, 2, 3]), [1, 2, 3])

    def test_command_strips_bot_username(self):
        self.assertEqual(
            self.bot._command("/cari@kurama_bot naruto"),
            ("cari", "naruto"),
        )
        self.assertEqual(self.bot._command("bukan perintah"), ("", ""))

    def test_info_includes_cover_and_download_hint(self):
        text = self.bot._format_info(
            {
                "title": "Contoh",
                "url": "https://contoh.test/anime/1",
                "cover": "https://contoh.test/poster.jpg",
                "episodes": [(1, "u1"), (2, "u2")],
            }
        )
        self.assertIn("Contoh", text)
        self.assertIn("https://contoh.test/poster.jpg", text)
        self.assertIn("/unduh", text)


class BridgeTest(unittest.TestCase):
    """Kontrak yang dipakai aplikasi Android: callback, path, tanpa prompt."""

    PATH_NAMES = (
        "CONFIG_DIR", "CONFIG_FILE", "SUBSCRIPTION_FILE", "HISTORY_FILE",
        "FAILED_FILE", "LOCK_FILE", "LOG_DIR", "LOG_FILE", "BACKUP_DIR",
        "DOWNLOAD_DIR", "FULL_BACKUP_FILES",
    )
    FLAG_NAMES = ("ANDROID", "NON_INTERACTIVE")
    RUNTIME_NAMES = (
        "DEFAULT_SUB_QUALITY", "DEFAULT_SUB_SOURCE", "DOWNLOAD_THREADS",
    )

    def setUp(self):
        self.mod = ENGINE
        self.saved = {name: getattr(self.mod, name) for name in self.PATH_NAMES}
        self.saved_flags = {name: getattr(self.mod, name) for name in self.FLAG_NAMES}
        self.saved_runtime = {
            name: getattr(self.mod, name) for name in self.RUNTIME_NAMES
        }
        self.saved_settings = dict(self.mod.SETTINGS)
        self.dir = tempfile.mkdtemp(dir=TMP_ROOT)
        self.out = tempfile.mkdtemp(dir=TMP_ROOT)

    def tearDown(self):
        m = self.mod
        m._EMITTER = None
        m._PROGRESS = None
        m._NOTIFIER = None
        m.clear_stop()
        for name, value in self.saved.items():
            setattr(m, name, value)
        for name, value in self.saved_flags.items():
            setattr(m, name, value)
        for name, value in self.saved_runtime.items():
            setattr(m, name, value)
        m.SETTINGS.clear()
        m.SETTINGS.update(self.saved_settings)

    def _configure(self, **kwargs):
        return self.mod.configure_runtime(
            config_dir=self.dir, download_dir=self.out, android=True, **kwargs
        )

    def test_hooks_redirect_paths_output_and_progress(self):
        logs, events = [], []
        info = self._configure(emit=logs.append, progress=events.append)

        self.assertEqual(info["config_dir"], os.path.abspath(self.dir))
        self.assertTrue(self.mod.CONFIG_FILE.startswith(os.path.abspath(self.dir)))
        self.assertTrue(self.mod.NON_INTERACTIVE)
        self.assertFalse(self.mod.is_interactive())

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            ok = self.mod.download_file(
                BASE + "/full", self.out, custom_name="hook.mkv"
            )
        self.assertTrue(ok)
        self.assertEqual(buffer.getvalue(), "", "engine menulis ke stdout")
        self.assertTrue(logs, "log harus lewat callback")
        self.assertTrue(any("[+]" in line for line in logs))

        progress = [e for e in events if e.get("type") == "progress"]
        self.assertTrue(progress, "harus ada event progres")
        self.assertEqual(progress[-1]["total"], len(_Handler.payload))
        self.assertGreater(progress[-1]["done"], 0)
        self.assertTrue(any(e.get("final") for e in progress))

    def test_notifier_hook_replaces_shell_channels(self):
        notices = []
        self._configure(notifier=lambda title, body: notices.append((title, body)))
        self.assertIn("Android", self.mod.notification_channels_available())
        self.mod.SETTINGS["notify_enabled"] = True
        sent = self.mod.notify("Judul", "Pesan")
        self.assertEqual(notices, [("Judul", "Pesan")])
        self.assertIn("android", sent)
        self.assertNotIn("termux", sent)
        self.assertNotIn("desktop", sent)

    def test_backup_restore_without_terminal(self):
        m = self.mod
        self._configure()
        self.assertTrue(m.save_settings({"threads": 3, "quality": "MKV 1080p"}))
        subs = {
            "https://situs/anime/uji": {
                "title": "Uji", "url": "https://situs/anime/uji",
                "mode": "auto", "last_episode": 0,
            }
        }
        with open(m.SUBSCRIPTION_FILE, "w", encoding="utf-8") as handle:
            json.dump(subs, handle)

        path = os.path.join(self.dir, "backup.zip")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(m.create_full_backup(path))
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
        self.assertIn("manifest.json", names)
        self.assertIn("subscriptions.json", names)

        # Tanpa terminal, backup kedua tidak boleh menimpa tanpa izin.
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(m.create_full_backup(path))

        os.remove(m.SUBSCRIPTION_FILE)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(m.restore_full_backup(path, interactive=True))
        with open(m.SUBSCRIPTION_FILE, encoding="utf-8") as handle:
            self.assertIn("https://situs/anime/uji", json.load(handle))


class CliTest(unittest.TestCase):
    """Pastikan pemakaian CLI lama tetap jalan."""

    def _run(self, *args):
        env = dict(os.environ)
        env["KURAMA_DL_CONFIG"] = TMP_ROOT
        return subprocess.run(
            [sys.executable, LAUNCHER, *args],
            capture_output=True, text=True, timeout=120, env=env,
        )

    def test_version(self):
        result = self._run("--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("3.0", result.stdout)

    def test_help(self):
        result = self._run("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--url", result.stdout)

    def test_engine_runs_directly(self):
        """Berkas engine juga masih bisa dijalankan langsung."""
        env = dict(os.environ)
        env["KURAMA_DL_CONFIG"] = TMP_ROOT
        result = subprocess.run(
            [sys.executable, ENGINE_PATH, "--version"],
            capture_output=True, text=True, timeout=120, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("3.0", result.stdout)

    def test_settings_json_roundtrip(self):
        """Format config tetap JSON datar yang bisa diimpor aplikasi."""
        path = os.path.join(TMP_ROOT, "config.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"threads": 3, "quality": "MKV 1080p"}, handle)
        result = self._run("--stats")
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["threads"], 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
