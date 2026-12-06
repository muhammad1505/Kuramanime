"""Satu pintu masuk Kotlin -> mesin Python.

Semua fungsi mengembalikan **string JSON** dengan bentuk tetap:

    {"ok": true,  "data": ...}
    {"ok": false, "error": "PesanError: rincian"}

Callback yang diberikan Kotlin (objek dengan metode ``onEvent(String)``)
menerima tiga jenis kejadian:

    {"type": "log",          "message": "..."}
    {"type": "progress",     "label": "...", "done": 1, "total": 2,
                             "percent": 50.0, "final": false}
    {"type": "notification", "title": "...", "message": "..."}

Tidak ada fungsi di sini yang menulis ke stdout atau menunggu input().
"""

import contextlib
import json
import threading
import traceback

from engine import kurama_dl as core

_LOG_LIMIT = 400
_LOGS = []
_LOGS_LOCK = threading.Lock()
_CALLBACK = None
_CONFIG = {"config_dir": "", "download_dir": ""}


def _to_json(payload):
    return json.dumps(payload, ensure_ascii=False, default=str)


def _send(payload):
    callback = _CALLBACK
    if callback is None:
        return
    try:
        callback.callAttr("onEvent", _to_json(payload))
    except Exception:
        # Callback yang mati (mis. activity ditutup) tidak boleh
        # menggagalkan unduhan.
        pass


def _log(message):
    text = str(message)
    with _LOGS_LOCK:
        _LOGS.append(text)
        if len(_LOGS) > _LOG_LIMIT:
            del _LOGS[: len(_LOGS) - _LOG_LIMIT]
    _send({"type": "log", "message": text})


def _progress(event):
    _send(event)


def _notify(title, message):
    _send({"type": "notification", "title": str(title), "message": str(message)})


def _file_ready(payload):
    """Satu file selesai ditulis; Kotlin yang memindahkannya ke SAF."""
    _send(dict(payload, type="file"))


def _guard(work):
    try:
        return _to_json({"ok": True, "data": work()})
    except Exception as error:
        return _to_json(
            {
                "ok": False,
                "error": f"{type(error).__name__}: {error}",
                "trace": traceback.format_exc(limit=3),
            }
        )


def configure(config_dir, download_dir, callback=None):
    """Pasang callback dan arahkan data + folder kerja ke filesDir."""
    global _CALLBACK
    _CALLBACK = callback
    info = core.configure_runtime(
        config_dir=config_dir,
        download_dir=download_dir,
        emit=_log,
        progress=_progress,
        notifier=_notify,
        android=True,
        file_sink=_file_ready,
    )
    _CONFIG["config_dir"] = info["config_dir"]
    _CONFIG["download_dir"] = info["download_dir"]
    return _to_json({"ok": True, "data": info})


def version():
    return _to_json(
        {
            "ok": True,
            "data": {
                "app": core.APP_NAME,
                "version": core.VERSION,
                "android": core.ANDROID,
                "config_dir": _CONFIG["config_dir"],
                "download_dir": _CONFIG["download_dir"],
            },
        }
    )


def search(query, page=1):
    """Cari anime. Hasil: {"results": [...], "page": 1, "has_next": bool}."""

    def work():
        results = core.search_anime(str(query), page=int(page))
        if results is None:
            raise RuntimeError(
                "Pencarian gagal: situs tidak bisa dihubungi atau menolak."
            )
        return {
            "results": list(results),
            "page": int(getattr(results, "page", page) or page),
            "has_next": bool(getattr(results, "has_next", False)),
        }

    return _guard(work)


def anime_info(url):
    """Judul + seluruh episode dari halaman anime."""

    def work():
        info = core.fetch_anime_info(str(url))
        if not info:
            raise RuntimeError("Info anime tidak bisa diambil.")
        return {
            "anime_id": info.get("anime_id", ""),
            "title": info.get("title", ""),
            "url": info.get("url", ""),
            "episodes": [
                {"episode": number, "url": link}
                for number, link in info.get("episodes", [])
            ],
        }

    return _guard(work)


def episode_links(url):
    """Daftar mirror unduhan untuk satu halaman episode."""
    return _guard(lambda: core.extract_links_from_episode(str(url)) or [])


def logs(since=0):
    """Ambil potongan log terakhir (index berbasis jumlah baris)."""
    with _LOGS_LOCK:
        items = list(_LOGS[int(since):])
    return _to_json({"ok": True, "data": items})


def stop():
    """Batalkan unduhan yang sedang berjalan."""
    core.request_stop()
    return _to_json({"ok": True, "data": "stop requested"})


def clear_stop():
    core.clear_stop()
    return _to_json({"ok": True, "data": "stop cleared"})


class _StdoutBridge:
    '''Menyalurkan print() dari orkestrasi engine ke log aplikasi.'''

    def __init__(self, sink):
        self._sink = sink
        self._buffer = ''

    def write(self, text):
        self._buffer += text
        while '\n' in self._buffer:
            line, self._buffer = self._buffer.split('\n', 1)
            if line.strip():
                self._sink(line.rstrip())
        return len(text)

    def flush(self):
        if self._buffer.strip():
            self._sink(self._buffer.rstrip())
        self._buffer = ''

    def isatty(self):
        return False


_JOB_LOCK = threading.Lock()


def run_download(request_json):
    '''Unduh daftar episode (blocking; dipanggil worker Android).'''
    if not _JOB_LOCK.acquire(blocking=False):
        return _to_json({"ok": False, "error": 'Pekerjaan lain masih berjalan.'})
    try:
        def work():
            request = json.loads(request_json or '{}')
            selected = []
            for index, item in enumerate(request.get('episodes') or [], start=1):
                item = item or {}
                url = str(item.get('url') or '').strip()
                if not url:
                    continue
                try:
                    number = int(item.get('episode') or index)
                except (TypeError, ValueError):
                    number = index
                selected.append((number, url))
            if not selected:
                raise ValueError('Tidak ada episode yang dipilih.')

            core.clear_stop()
            # print() di orkestrasi engine ikut jadi baris log aplikasi.
            with contextlib.redirect_stdout(_StdoutBridge(_log)):
                done, failed = core.download_episodes(
                    selected,
                    anime_title=str(request.get('title') or ''),
                    quality_pref=request.get('quality') or None,
                    source_pref=request.get('source') or None,
                    ask_folder=False,
                    skip_existing=bool(request.get('skip_existing', True)),
                    base_dir=core.DOWNLOAD_DIR,
                )
            return {
                'done': done,
                'failed': failed,
                'cancelled': bool(getattr(core, '_DOWNLOAD_CANCELLED', False)),
                'reason': core.download_failure_reason(''),
            }

        return _guard(work)
    finally:
        _JOB_LOCK.release()


def watch_subscriptions():
    '''Pengganti `--watch`: cek langganan lalu unduh episode baru.'''
    if not _JOB_LOCK.acquire(blocking=False):
        return _to_json({"ok": False, "error": 'Pekerjaan lain masih berjalan.'})
    try:
        def work():
            core.clear_stop()
            with contextlib.redirect_stdout(_StdoutBridge(_log)):
                core.check_subscriptions(auto=True)
            return {
                'cancelled': bool(getattr(core, '_DOWNLOAD_CANCELLED', False)),
                'reason': core.download_failure_reason(''),
            }

        return _guard(work)
    finally:
        _JOB_LOCK.release()
