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
import os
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
    # Di Android stdout tidak lagi otomatis masuk file log seperti CLI.
    # Salin keluaran engine agar layar Log memuat konteks error lengkap,
    # bukan hanya baris event.
    try:
        core.log_event("APP", text)
    except Exception:
        pass
    _send({"type": "log", "message": text})


def _progress(event):
    _send(event)


def _notify(title, message):
    _send({"type": "notification", "title": str(title), "message": str(message)})


def _file_ready(payload):
    """Satu file selesai ditulis; Kotlin yang memindahkannya ke SAF."""
    _send(dict(payload, type="file"))


def _as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return int(default)


def _canonical(value, options, fallback):
    """Samakan nilai pilihan dengan daftar resmi engine (tanpa input())."""
    text = str(value or "").strip()
    for option in options:
        if option.lower() == text.lower():
            return option
    return fallback


def _subscription_item(key, sub):
    return {
        "key": str(key),
        "anime_id": str(sub.get("anime_id") or ""),
        "title": str(sub.get("title") or key),
        "url": str(sub.get("url") or ""),
        "last_episode": _as_int(sub.get("last_episode"), 0),
        "latest_episode": _as_int(sub.get("latest_episode"), 0),
        "quality": str(sub.get("quality") or ""),
        "source": str(sub.get("source") or ""),
        "mode": str(sub.get("mode") or "auto"),
        "max_episodes": _as_int(sub.get("max_episodes"), 0),
        "added_at": str(sub.get("added_at") or ""),
        "last_checked": str(sub.get("last_checked") or ""),
    }


def _settings_payload(settings):
    """Nilai pengaturan yang aman dikirim ke UI (tanpa token plaintext)."""
    mode = str(settings.get("default_sub_mode") or "auto").lower()
    if mode not in ("auto", "notify", "off"):
        mode = "auto"
    return {
        "version": core.VERSION,
        "qualities": list(core.SUBSCRIPTION_QUALITIES),
        "sources": list(core.SUBSCRIPTION_SOURCES),
        "modes": [
            {"label": "Auto unduh", "value": "auto"},
            {"label": "Notifikasi saja", "value": "notify"},
            {"label": "Nonaktif", "value": "off"},
        ],
        "quality": _canonical(
            settings.get("quality"),
            core.SUBSCRIPTION_QUALITIES,
            core.DEFAULT_SUB_QUALITY,
        ),
        "source": _canonical(
            settings.get("source"),
            core.SUBSCRIPTION_SOURCES,
            core.DEFAULT_SUB_SOURCE,
        ),
        "parallel": bool(settings.get("parallel")),
        "threads": max(1, min(16, _as_int(settings.get("threads"), 8))),
        "history_days": max(0, _as_int(settings.get("history_days"), 0)),
        "site_url": str(settings.get("site_url") or ""),
        "min_free_mb": max(0, _as_int(settings.get("min_free_mb"), 0)),
        "speed_limit_kb": max(
            0, _as_int(settings.get("speed_limit_kb"), 0)
        ),
        "part_max_age_days": max(
            0, _as_int(settings.get("part_max_age_days"), 0)
        ),
        "verify_media": bool(settings.get("verify_media")),
        "file_template": str(settings.get("file_template") or ""),
        "folder_template": str(
            settings.get("folder_template") or "{anime}"
        ),
        "notify_enabled": bool(settings.get("notify_enabled")),
        "notify_downloads": bool(settings.get("notify_downloads")),
        "telegram_token_set": bool(
            settings.get("notify_telegram_token")
        ),
        "telegram_chat": str(settings.get("notify_telegram_chat") or ""),
        "telegram_control": bool(settings.get("telegram_control")),
        "webhook_set": bool(settings.get("notify_webhook")),
        "default_sub_mode": mode,
        "default_sub_max_episodes": max(
            0, _as_int(settings.get("default_sub_max_episodes"), 0)
        ),
        "retry_max_attempts": max(
            0, _as_int(settings.get("retry_max_attempts"), 0)
        ),
        "retry_backoff_minutes": max(
            0, _as_int(settings.get("retry_backoff_minutes"), 0)
        ),
    }


def _apply_runtime_settings(settings):
    """Samakan state global engine setelah pengaturan disimpan/dipulihkan."""
    core.SETTINGS.update(settings)
    core.DEFAULT_SUB_QUALITY = settings.get(
        "quality", core.DEFAULT_SUB_QUALITY
    )
    core.DEFAULT_SUB_SOURCE = settings.get(
        "source", core.DEFAULT_SUB_SOURCE
    )
    core.DOWNLOAD_THREADS = max(
        1, min(16, _as_int(settings.get("threads"), 8))
    )
    core.reset_site_cache()


def _inside(path, root):
    try:
        return os.path.commonpath(
            [os.path.abspath(path), os.path.abspath(root)]
        ) == os.path.abspath(root)
    except ValueError:
        return False


def _guard(work):
    try:
        return _to_json({"ok": True, "data": work()})
    except Exception as error:
        detail = traceback.format_exc(limit=8)
        try:
            core.log_event(
                "ERROR",
                f"{type(error).__name__}: {error}\n{detail}",
            )
        except Exception:
            pass
        return _to_json(
            {
                "ok": False,
                "error": f"{type(error).__name__}: {error}",
                "trace": detail,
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

    # configure_runtime memindahkan CONFIG_DIR; SETTINGS masih berasal dari
    # path lama saat import. Muat ulang agar pengaturan tersimpan langsung
    # dipakai oleh unduhan/pemeriksaan pertama tanpa harus membuka layar Atur.
    settings = core.load_settings()
    settings["download_dir"] = info["download_dir"]
    _apply_runtime_settings(settings)

    # Perawatan yang sama dengan awal CLI: buang riwayat lama dan sisa .part
    # sesuai pengaturan. Berjalan sekali saat mesin pertama dipakai.
    try:
        core.purge_old_history(quiet=True)
        if settings.get("part_max_age_days"):
            core.cleanup_partial_files(
                settings["part_max_age_days"], interactive=False
            )
    except Exception as error:
        _log(f"[!] Perawatan data awal gagal: {error}")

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


def log_client(message):
    """Catat error dari sisi Kotlin (worker/Chaquopy) ke log yang sama."""
    text = str(message or "").strip()
    if not text:
        return _to_json({"ok": True, "data": ""})
    try:
        core.log_event("ANDROID", text)
    except Exception as error:
        return _to_json({"ok": False, "error": str(error)})
    return _to_json({"ok": True, "data": text})


def log_tail(limit=500):
    """Log aktivitas terakhir dari file (bertahan setelah app ditutup)."""
    def work():
        limit_value = max(1, min(2000, _as_int(limit, 500)))
        try:
            core.flush_log_buffer()
        except Exception:
            pass
        lines = core.collect_log_lines(include_archives=False)
        return {
            "lines": lines[-limit_value:],
            "total": len(lines),
        }

    return _guard(work)


def log_export():
    """Teks log lengkap untuk diekspor lewat SAF dari Kotlin."""
    def work():
        try:
            core.flush_log_buffer()
        except Exception:
            pass
        lines = core.collect_log_lines(include_archives=False)
        return {"text": "\n".join(lines), "lines": len(lines)}

    return _guard(work)


def options():
    """Pilihan kualitas/sumber dan preferensi bawaan untuk layar UI."""
    def work():
        settings = core.load_settings()
        mode = str(settings.get("default_sub_mode") or "auto").lower()
        if mode not in ("auto", "notify", "off"):
            mode = "auto"
        return {
            "qualities": list(core.SUBSCRIPTION_QUALITIES),
            "sources": list(core.SUBSCRIPTION_SOURCES),
            "modes": [
                {"label": "Auto unduh", "value": "auto"},
                {"label": "Notifikasi saja", "value": "notify"},
                {"label": "Nonaktif", "value": "off"},
            ],
            "default_quality": _canonical(
                settings.get("quality"),
                core.SUBSCRIPTION_QUALITIES,
                core.DEFAULT_SUB_QUALITY,
            ),
            "default_source": _canonical(
                settings.get("source"),
                core.SUBSCRIPTION_SOURCES,
                core.DEFAULT_SUB_SOURCE,
            ),
            "default_mode": mode,
            "default_max_episodes": max(
                0, _as_int(settings.get("default_sub_max_episodes"), 0)
            ),
            "threads": max(0, _as_int(settings.get("threads"), 8)),
            "parallel": bool(settings.get("parallel")),
            "site_url": str(settings.get("site_url") or ""),
        }

    return _guard(work)


def settings():
    """Pengaturan untuk layar Atur; token hanya dilaporkan sudah diisi."""
    return _guard(lambda: _settings_payload(core.load_settings()))


def settings_save(request_json):
    """Simpan pengaturan dari UI tanpa input(); token kosong = tidak diubah."""
    def work():
        request = json.loads(request_json or "{}")
        if not isinstance(request, dict):
            raise ValueError("Data pengaturan tidak valid.")
        current = core.load_settings()

        if "quality" in request:
            current["quality"] = _canonical(
                request.get("quality"),
                core.SUBSCRIPTION_QUALITIES,
                current["quality"],
            )
        if "source" in request:
            current["source"] = _canonical(
                request.get("source"),
                core.SUBSCRIPTION_SOURCES,
                current["source"],
            )
        if "parallel" in request and isinstance(
            request.get("parallel"), bool
        ):
            current["parallel"] = request["parallel"]
        if "threads" in request:
            current["threads"] = max(
                1, min(16, _as_int(request.get("threads"), current["threads"]))
            )

        for key in (
            "history_days",
            "min_free_mb",
            "speed_limit_kb",
            "part_max_age_days",
            "default_sub_max_episodes",
            "retry_max_attempts",
            "retry_backoff_minutes",
        ):
            if key in request:
                current[key] = max(0, _as_int(request.get(key), current[key]))

        for key in (
            "notify_enabled",
            "notify_downloads",
            "verify_media",
            "telegram_control",
        ):
            if key in request and isinstance(request.get(key), bool):
                current[key] = request[key]

        if "site_url" in request:
            site = str(request.get("site_url") or "").strip().rstrip("/")
            if site and not site.startswith(("http://", "https://")):
                raise ValueError(
                    "URL situs harus diawali http:// atau https://."
                )
            current["site_url"] = site

        if "file_template" in request:
            current["file_template"] = str(
                request.get("file_template") or ""
            ).strip()
        if "folder_template" in request:
            folder = str(request.get("folder_template") or "").strip()
            current["folder_template"] = folder or "{anime}"

        if "default_sub_mode" in request:
            mode = str(request.get("default_sub_mode") or "auto").lower()
            current["default_sub_mode"] = (
                mode if mode in ("auto", "notify", "off") else "auto"
            )
        if "telegram_chat" in request:
            current["notify_telegram_chat"] = str(
                request.get("telegram_chat") or ""
            ).strip()

        if request.get("clear_telegram_token"):
            current["notify_telegram_token"] = ""
        else:
            token = str(request.get("telegram_token") or "").strip()
            if token:
                current["notify_telegram_token"] = token
        if request.get("clear_webhook"):
            current["notify_webhook"] = ""
        else:
            webhook = str(request.get("webhook") or "").strip()
            if webhook:
                if not webhook.startswith(("http://", "https://")):
                    raise ValueError(
                        "URL webhook harus diawali http:// atau https://."
                    )
                current["notify_webhook"] = webhook

        if not core.save_settings(current):
            raise RuntimeError("Gagal menyimpan pengaturan.")
        _apply_runtime_settings(current)
        core.log_event("SETTINGS", "Pengaturan diubah dari aplikasi.")
        return _settings_payload(current)

    return _guard(work)


def backup_create(request_json="{}"):
    """Buat ZIP backup lengkap di folder privat; Kotlin mengekspornya."""
    if not _JOB_LOCK.acquire(blocking=False):
        return _to_json(
            {"ok": False, "error": "Pekerjaan lain masih berjalan."}
        )
    try:
        def work():
            request = json.loads(request_json or "{}")
            include_secrets = (
                isinstance(request, dict)
                and request.get("include_secrets") is True
            )
            path = core.default_backup_path()
            base, ext = os.path.splitext(path)
            index = 2
            while os.path.exists(path):
                path = f"{base}-{index}{ext}"
                index += 1

            ok = core.create_full_backup(
                path,
                interactive=False,
                redact_secrets=not include_secrets,
            )
            if not ok:
                raise RuntimeError(
                    "Backup gagal dibuat. Periksa log aplikasi."
                )
            return {
                "path": path,
                "name": os.path.basename(path),
                "size": os.path.getsize(path),
                "includes_secrets": include_secrets,
            }

        return _guard(work)
    finally:
        _JOB_LOCK.release()


def backup_restore(request_json):
    """Pulihkan ZIP hasil aplikasi; file disalin ke folder privat dulu."""
    if not _JOB_LOCK.acquire(blocking=False):
        return _to_json(
            {"ok": False, "error": "Pekerjaan lain masih berjalan."}
        )
    try:
        def work():
            request = json.loads(request_json or "{}")
            if not isinstance(request, dict):
                raise ValueError("Data restore tidak valid.")
            raw = str(request.get("path") or "").strip()
            if not raw:
                raise ValueError("File backup belum dipilih.")
            path = os.path.abspath(os.path.expanduser(raw))
            if not os.path.isfile(path):
                raise ValueError("File backup tidak ditemukan.")
            if not _inside(path, core.BACKUP_DIR):
                raise ValueError(
                    "File restore harus berada di folder data aplikasi."
                )

            ok = core.restore_full_backup(
                path,
                interactive=False,
                preserve_secrets=True,
            )
            if not ok:
                raise RuntimeError(
                    "Backup tidak bisa dipulihkan. Periksa log aplikasi."
                )
            settings = core.load_settings()
            _apply_runtime_settings(settings)
            result = {
                "restored": True,
                "settings": _settings_payload(settings),
            }
            if os.path.basename(path).startswith("restore-upload-"):
                try:
                    os.remove(path)
                except OSError:
                    pass
            return result

        return _guard(work)
    finally:
        _JOB_LOCK.release()


def subscriptions():
    """Daftar langganan untuk layar Langganan."""
    def work():
        entries = core.load_subscriptions()
        items = [
            _subscription_item(key, sub)
            for key, sub in core.sorted_subscription_items(entries)
        ]
        return {"items": items, "total": len(items)}

    return _guard(work)


def subscription_add(request_json):
    """Tambah langganan tanpa input(); info boleh dikirim dari layar detail."""
    def work():
        request = json.loads(request_json or "{}")
        url = str(request.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            raise ValueError("URL anime tidak valid.")

        anime_url = core.normalize_anime_url(url) or url
        anime_id = str(request.get("anime_id") or "").strip()
        title = str(request.get("title") or "").strip()
        latest_raw = request.get("latest_episode")
        latest = None if latest_raw is None else _as_int(latest_raw, 0)

        entries = core.load_subscriptions()
        key = anime_id
        if key and key in entries:
            return {
                "added": False,
                "existing": True,
                "item": _subscription_item(key, entries[key]),
            }

        info = None
        if not key or not title or latest is None:
            info = core.fetch_anime_info(anime_url)
            if not info or not info.get("episodes"):
                raise RuntimeError("Daftar episode anime tidak bisa diambil.")
            anime_id = anime_id or str(info.get("anime_id") or "")
            title = title or str(info.get("title") or anime_url)
            latest = latest if latest is not None else info["episodes"][-1][0]

        key = key or anime_id or anime_url
        if key in entries:
            return {
                "added": False,
                "existing": True,
                "item": _subscription_item(key, entries[key]),
            }

        latest = max(0, _as_int(latest, 0))
        last_value = request.get("last_episode")
        last_episode = latest if last_value is None else _as_int(
            last_value, latest
        )
        last_episode = max(0, min(last_episode, latest))

        settings = core.load_settings()
        quality = _canonical(
            request.get("quality"),
            core.SUBSCRIPTION_QUALITIES,
            settings.get("quality") or core.DEFAULT_SUB_QUALITY,
        )
        source = _canonical(
            request.get("source"),
            core.SUBSCRIPTION_SOURCES,
            settings.get("source") or core.DEFAULT_SUB_SOURCE,
        )
        mode = str(request.get("mode") or settings.get("default_sub_mode")
                   or "auto").lower()
        if mode not in ("auto", "notify", "off"):
            mode = "auto"
        max_episodes = max(0, _as_int(request.get("max_episodes"), 0))

        sub = {
            "anime_id": anime_id,
            "title": title or anime_url,
            "url": anime_url,
            "last_episode": last_episode,
            "latest_episode": latest,
            "quality": quality,
            "source": source,
            "mode": mode,
            "max_episodes": max_episodes,
            "added_at": core.now_text(),
            "last_checked": "",
        }
        entries[key] = sub
        if not core.save_subscriptions(entries):
            raise RuntimeError("Gagal menyimpan file langganan.")
        core.log_event(
            "SUBSCRIPTION",
            f"Tambah dari aplikasi: {sub['title']} "
            f"(episode {last_episode}, {quality} via {source})",
        )
        return {"added": True, "existing": False, "item": _subscription_item(key, sub)}

    return _guard(work)


def subscription_update(request_json):
    """Ubah mode/batas/kualitas/sumber satu langganan."""
    def work():
        request = json.loads(request_json or "{}")
        key = str(request.get("key") or "").strip()
        url = str(request.get("url") or "").strip()
        entries = core.load_subscriptions()

        if key not in entries:
            key = ""
            for candidate, sub in entries.items():
                if url and str(sub.get("url") or "") == url:
                    key = candidate
                    break
        if not key or key not in entries:
            raise KeyError("Langganan tidak ditemukan.")

        sub = entries[key]
        if "quality" in request:
            sub["quality"] = _canonical(
                request.get("quality"),
                core.SUBSCRIPTION_QUALITIES,
                sub.get("quality") or core.DEFAULT_SUB_QUALITY,
            )
        if "source" in request:
            sub["source"] = _canonical(
                request.get("source"),
                core.SUBSCRIPTION_SOURCES,
                sub.get("source") or core.DEFAULT_SUB_SOURCE,
            )
        if "mode" in request:
            mode = str(request.get("mode") or "auto").lower()
            sub["mode"] = mode if mode in ("auto", "notify", "off") else "auto"
        if "max_episodes" in request:
            sub["max_episodes"] = max(
                0, _as_int(request.get("max_episodes"), 0)
            )
        entries[key] = sub
        if not core.save_subscriptions(entries):
            raise RuntimeError("Gagal menyimpan file langganan.")
        core.log_event("SUBSCRIPTION", f"Ubah dari aplikasi: {sub.get('title', key)}")
        return {"updated": True, "item": _subscription_item(key, sub)}

    return _guard(work)


def subscription_remove(key):
    """Hapus satu langganan berdasarkan key dari daftar."""
    def work():
        entries = core.load_subscriptions()
        target = str(key or "").strip()
        removed = None
        if target in entries:
            removed = entries.pop(target)
        else:
            for candidate, sub in list(entries.items()):
                if str(sub.get("url") or "") == target:
                    removed = entries.pop(candidate)
                    break
        if removed is None:
            return {"removed": False}
        if not core.save_subscriptions(entries):
            raise RuntimeError("Gagal menyimpan file langganan.")
        core.log_event(
            "SUBSCRIPTION",
            f"Hapus dari aplikasi: {removed.get('title', target)}",
        )
        return {"removed": True}

    return _guard(work)


def history():
    """Riwayat unduhan, terbaru lebih dulu."""
    def work():
        entries = core.load_history()
        items = []
        for key, entry in entries.items():
            if not isinstance(entry, dict):
                continue
            items.append({
                "key": str(key),
                "url": str(entry.get("url") or ""),
                "title": str(entry.get("title") or ""),
                "quality": str(entry.get("quality") or ""),
                "source": str(entry.get("source") or ""),
                "folder": str(entry.get("folder") or ""),
                "time": str(entry.get("time") or ""),
            })
        items.sort(key=lambda item: item["time"], reverse=True)
        return {"items": items, "total": len(items)}

    return _guard(work)


def history_export():
    """JSON riwayat dengan format yang sama seperti backup skrip lama."""
    def work():
        entries = core.load_history()
        text = json.dumps(
            {"version": 1, "downloads": entries},
            indent=2,
            ensure_ascii=False,
        )
        return {"text": text, "total": len(entries)}

    return _guard(work)


def history_remove(key):
    """Hapus satu entri riwayat berdasarkan key."""
    def work():
        entries = core.load_history()
        target = str(key or "").strip()
        removed = entries.pop(target, None) if target in entries else None
        if removed is None:
            return {"removed": False}
        if not core.save_history(entries):
            raise RuntimeError("Gagal menyimpan riwayat.")
        core.log_event(
            "HISTORY",
            f"Hapus riwayat: {removed.get('title') or target}",
        )
        return {"removed": True}

    return _guard(work)


def history_clear():
    """Bersihkan seluruh riwayat unduhan (file video tidak disentuh)."""
    def work():
        total = len(core.load_history())
        if not core.save_history({}):
            raise RuntimeError("Gagal menyimpan riwayat.")
        core.log_event("HISTORY", f"Riwayat dibersihkan ({total} entri).")
        return {"cleared": total}

    return _guard(work)


def failed_queue():
    """Antrean gagal untuk layar Antrean gagal."""
    def work():
        entries = core.load_failed_queue()
        items = []
        for key, entry in entries.items():
            if not isinstance(entry, dict):
                continue
            items.append({
                "key": str(key),
                "url": str(entry.get("url") or ""),
                "title": str(entry.get("title") or ""),
                "episode": _as_int(entry.get("episode"), 0),
                "folder": str(entry.get("folder") or ""),
                "quality": str(entry.get("quality") or ""),
                "source": str(entry.get("source") or ""),
                "reason": str(entry.get("reason") or ""),
                "kind": str(entry.get("kind") or "episode"),
                "attempts": _as_int(entry.get("attempts"), 1),
                "time": str(entry.get("time") or ""),
            })
        items.sort(key=lambda item: item["time"])
        return {"items": items, "total": len(items)}

    return _guard(work)


def failed_remove(key):
    """Hapus satu item antrean gagal tanpa mencoba mengunduhnya."""
    def work():
        target = str(key or "").strip()
        items = core.load_failed_queue()
        removed = items.pop(target, None) if target in items else None
        if removed is None:
            return {"removed": False}
        if not core.save_failed_queue(items):
            raise RuntimeError("Gagal menyimpan antrean gagal.")
        core.log_event(
            "FAILED",
            f"Hapus dari antrean: {removed.get('title') or target}",
        )
        return {"removed": True}

    return _guard(work)


def failed_clear():
    """Kosongkan antrean gagal (tidak menghapus file atau riwayat)."""
    def work():
        total = len(core.load_failed_queue())
        if not core.save_failed_queue({}):
            raise RuntimeError("Gagal menyimpan antrean gagal.")
        core.log_event("FAILED", f"Antrean gagal dibersihkan ({total} item).")
        return {"cleared": total}

    return _guard(work)


def retry_failed():
    """Coba ulang semua item antrean (manual selalu mencoba semuanya)."""
    if not _JOB_LOCK.acquire(blocking=False):
        return _to_json(
            {"ok": False, "error": "Pekerjaan lain masih berjalan."}
        )
    try:
        def work():
            core.clear_stop()
            with contextlib.redirect_stdout(_StdoutBridge(_log)):
                success, failed = core.retry_failed_queue(
                    auto=False,
                    respect_backoff=False,
                )
            return {
                "success": int(success),
                "failed": int(failed),
                "cancelled": bool(getattr(core, "_DOWNLOAD_CANCELLED", False)),
                "reason": core.download_failure_reason(""),
            }

        return _guard(work)
    finally:
        _JOB_LOCK.release()


def telegram_poll(timeout=20):
    """Ambil update bot Telegram; kembalikan aksi untuk dijalankan Kotlin."""
    def work():
        from engine import telegram_bot

        return telegram_bot.poll(
            timeout=max(0, min(50, _as_int(timeout, 20)))
        )

    return _guard(work)


def telegram_notify(message):
    """Kirim pesan status ke pemilik bot tanpa membocorkan token."""
    def work():
        from engine import telegram_bot

        return telegram_bot.send_to_owner(str(message or ""))

    return _guard(work)


def telegram_test():
    """Kirim pesan uji untuk memvalidasi token dan chat ID."""
    def work():
        from engine import telegram_bot

        settings = core.load_settings()
        token = str(settings.get("notify_telegram_token") or "").strip()
        chat = str(settings.get("notify_telegram_chat") or "").strip()
        if not token:
            raise ValueError("Token bot belum diisi.")
        if not chat:
            raise ValueError("Chat ID belum diisi.")
        telegram_bot.send_message(
            token,
            chat,
            "Kurama DL terhubung. Kirim /help untuk daftar perintah.",
        )
        core.log_event("TELEGRAM", "Pesan uji terkirim.")
        return {"sent": True}

    return _guard(work)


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
            direct = request.get('direct') or {}
            direct_url = str(
                request.get('direct_url')
                or (direct.get('url') if isinstance(direct, dict) else '')
                or ''
            ).strip()
            if direct_url:
                title = str(request.get('title') or '').strip()
                custom_name = str(
                    request.get('filename')
                    or (direct.get('name') if isinstance(direct, dict) else '')
                    or ''
                ).strip() or None
                quality = request.get('quality') or core.DEFAULT_SUB_QUALITY
                source = request.get('source') or core.DEFAULT_SUB_SOURCE
                folder = core.DOWNLOAD_DIR
                if title:
                    folder = core.anime_folder(
                        title,
                        quality=quality,
                        source=source,
                        base_dir=core.DOWNLOAD_DIR,
                    )
                core.clear_stop()
                with contextlib.redirect_stdout(_StdoutBridge(_log)):
                    success = core.download_file(
                        direct_url,
                        folder,
                        custom_name=custom_name,
                    )
                cancelled = bool(
                    getattr(core, '_DOWNLOAD_CANCELLED', False)
                )
                if success:
                    core.mark_downloaded(
                        direct_url,
                        title=title,
                        quality=str(quality),
                        source=str(source),
                        folder=folder,
                    )
                elif not cancelled:
                    core.queue_failed(
                        direct_url,
                        title=title,
                        folder=folder,
                        quality=str(quality),
                        source=str(source),
                        reason=core.download_failure_reason(
                            'Download langsung gagal'
                        ),
                        kind='direct',
                        custom_name=custom_name,
                    )
                return {
                    'done': 1 if success else 0,
                    'failed': 0 if success else 1,
                    'cancelled': cancelled,
                    'reason': core.download_failure_reason(
                        'Download langsung gagal'
                    ),
                }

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
