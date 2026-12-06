"""Kendali Kurama DL lewat bot Telegram (long polling).

Modul ini hanya memakai Telegram Bot API dan engine yang sama. Token tidak
pernah dikirim ke Kotlin, tidak ditulis ke log, dan hanya chat ID pemilik
yang dilayani. Perintah yang memulai pekerjaan berat mengembalikan aksi
untuk dijalankan WorkManager di sisi Android.
"""

import json
import os
import re
import time

import requests

from engine import kurama_dl as core

MAX_MESSAGE = 3800
MAX_EPISODES = 50
_SEARCH_CACHE = {}
_INFO_CACHE = {}


def _settings():
    return core.load_settings()


def _owner():
    settings = _settings()
    return (
        bool(settings.get("telegram_control")),
        str(settings.get("notify_telegram_token") or "").strip(),
        str(settings.get("notify_telegram_chat") or "").strip(),
    )


def _offset_path():
    return os.path.join(core.CONFIG_DIR, "telegram_offset.json")


def _load_offset():
    try:
        with open(_offset_path(), "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return int(data.get("offset", 0))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return 0


def _save_offset(offset):
    try:
        os.makedirs(core.CONFIG_DIR, exist_ok=True)
        temp = _offset_path() + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump({"offset": int(offset)}, handle)
        os.replace(temp, _offset_path())
    except OSError:
        pass


def _api(token, method, payload, timeout=35):
    url = f"https://api.telegram.org/bot{token}/{method}"
    try:
        response = requests.post(url, json=payload, timeout=timeout)
    except requests.exceptions.RequestException as error:
        # Jangan sertakan URL (berisi token) di pesan error.
        raise RuntimeError(
            f"Telegram tidak bisa dihubungi ({type(error).__name__})."
        ) from None
    try:
        data = response.json()
    except ValueError:
        raise RuntimeError(
            f"Respons Telegram tidak valid (HTTP {response.status_code})."
        ) from None
    if not data.get("ok"):
        description = str(data.get("description") or "permintaan ditolak")
        raise RuntimeError(f"Telegram: {description}")
    return data.get("result")


def _chunks(text):
    text = str(text or "").strip()
    while text:
        if len(text) <= MAX_MESSAGE:
            yield text
            return
        cut = text.rfind("\n", 0, MAX_MESSAGE)
        if cut < 1000:
            cut = MAX_MESSAGE
        yield text[:cut].rstrip()
        text = text[cut:].lstrip()


def send_message(token, chat_id, text, preview=False):
    for chunk in _chunks(text):
        _api(
            token,
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": chunk,
                "disable_web_page_preview": not preview,
            },
        )


def send_photo(token, chat_id, photo, caption=""):
    try:
        _api(
            token,
            "sendPhoto",
            {
                "chat_id": chat_id,
                "photo": photo,
                "caption": str(caption or "")[:1000],
            },
        )
        return True
    except RuntimeError:
        return False


def send_to_owner(text):
    """Dipakai sisi Kotlin untuk memberi tahu kegagalan aksi bot."""
    enabled, token, chat = _owner()
    if not enabled or not token or not chat:
        return {"sent": False, "reason": "bot tidak aktif"}
    send_message(token, chat, text)
    return {"sent": True}


def _command(text):
    if not text.startswith("/"):
        return "", ""
    head, _, rest = text.partition(" ")
    command = head[1:].split("@", 1)[0].lower()
    return command, rest.strip()


def _episode_spec(spec, available):
    available = sorted(set(int(number) for number in available))
    if not spec:
        return []
    picked = []
    for part in re.split(r"[,\s]+", spec.strip()):
        if not part:
            continue
        lower = part.lower()
        if lower in ("semua", "all", "*"):
            numbers = available
        elif re.fullmatch(r"\d+", part):
            numbers = [int(part)]
        elif re.fullmatch(r"\d+\s*-\s*\d+", part):
            start_text, end_text = re.split(r"\s*-\s*", part, maxsplit=1)
            start, end = int(start_text), int(end_text)
            if start > end:
                start, end = end, start
            numbers = list(range(start, end + 1))
        else:
            continue
        for number in numbers:
            if number in available and number not in picked:
                picked.append(number)
    return sorted(picked)[:MAX_EPISODES]


def _episode_from_url(url):
    match = re.search(r"/episode/(\d+)", url or "", re.IGNORECASE)
    return int(match.group(1)) if match else 0


def _format_results(query, results):
    lines = [f'Hasil pencarian "{query}":', ""]
    for index, item in enumerate(results[:8], start=1):
        lines.append(f"{index}. {item.get('title') or item.get('url')}")
        meta = " · ".join(
            part for part in (
                item.get("type"), item.get("status"), item.get("meta")
            ) if part
        )
        if meta:
            lines.append(f"   {meta}")
    lines.extend([
        "",
        "Balas /info <nomor> untuk detail episode.",
        "Balas /unduh <nomor> <pilihan> untuk mengunduh, mis. /unduh 1 1-3.",
    ])
    return "\n".join(lines)


def _format_info(info):
    episodes = info.get("episodes") or []
    first = episodes[0][0] if episodes else "-"
    last = episodes[-1][0] if episodes else "-"
    lines = [
        info.get("title") or info.get("url") or "Anime",
        f"Episode: {len(episodes)} ({first}–{last})",
        f"URL: {info.get('url') or '-'}",
        "",
        "Unduh: /unduh <nomor> <pilihan>, mis. /unduh 1 1-3",
        "Pilihan: 3, 1-8, 1,3,5-7, atau semua.",
    ]
    if info.get("cover"):
        lines.append(f"Cover: {info['cover']}")
    return "\n".join(lines)


def _request_for(info, selected, settings):
    episodes = [
        {"episode": number, "url": url}
        for number, url in info.get("episodes", [])
        if number in selected
    ]
    if not episodes:
        return None
    return {
        "title": info.get("title") or "",
        "skip_existing": True,
        "quality": settings.get("quality") or core.DEFAULT_SUB_QUALITY,
        "source": settings.get("source") or core.DEFAULT_SUB_SOURCE,
        "episodes": episodes,
    }


def _help_text():
    return (
        "Kurama DL — kendali bot\n"
        "\n"
        "Cari & unduh:\n"
        "/cari <judul> — cari anime\n"
        "/info <nomor|url> — detail + daftar episode\n"
        "/unduh <nomor> <pilihan> — unduh dari hasil /info\n"
        "/unduh <url> [pilihan] — unduh episode/anime/link langsung\n"
        "\n"
        "Manajemen:\n"
        "/status — ringkasan unduhan & data\n"
        "/riwayat — unduhan terakhir\n"
        "/antrean — item gagal\n"
        "/retry — coba ulang antrean\n"
        "/batal — batalkan unduhan aktif\n"
        "/cek — periksa langganan sekarang\n"
        "/langganan — daftar langganan\n"
        "/tambah <url> — tambah langganan\n"
        "/hapus <key> — hapus langganan\n"
        "/pengaturan — ringkasan pengaturan\n"
        "/set kualitas|sumber|mode <nilai> — ubah bawaan\n"
        "\n"
        "Hanya chat ID pemilik yang dilayani. Notifikasi perangkat tetap "
        "memakai notifikasi Android."
    )


def _handle(chat, text, token, settings):
    command, args = _command(text)
    if not command:
        send_message(
            token, chat,
            "Kirim /help untuk daftar perintah.",
        )
        return []

    if command in ("start", "help", "bantuan"):
        send_message(token, chat, _help_text())
        return []

    if command in ("cari", "search"):
        query = args.strip()
        if not query:
            send_message(token, chat, "Contoh: /cari naruto")
            return []
        results = core.search_anime(query)
        if not results:
            send_message(token, chat, "Tidak ada hasil atau pencarian gagal.")
            return []
        _SEARCH_CACHE[chat] = [dict(item) for item in results]
        send_message(token, chat, _format_results(query, results))
        return []

    if command in ("info", "detail"):
        if not args:
            send_message(token, chat, "Contoh: /info 1 atau /info <url>")
            return []
        if args.startswith(("http://", "https://")):
            anime_url = args.split()[0]
        else:
            try:
                index = int(args.split()[0])
            except ValueError:
                send_message(token, chat, "Nomor hasil tidak valid.")
                return []
            results = _SEARCH_CACHE.get(chat) or []
            if not 1 <= index <= len(results):
                send_message(token, chat, "Nomor tidak ada. Cari ulang dulu.")
                return []
            anime_url = results[index - 1].get("url") or ""
        info = core.fetch_anime_info(anime_url)
        if not info:
            send_message(token, chat, "Info anime tidak bisa diambil.")
            return []
        _INFO_CACHE[chat] = info
        caption = _format_info(info)
        if info.get("cover"):
            send_photo(token, chat, info["cover"], info.get("title") or "")
            send_message(token, chat, caption)
        else:
            send_message(token, chat, caption)
        return []

    if command in ("unduh", "download"):
        if not args:
            send_message(token, chat, "Contoh: /unduh 1 1-3 atau /unduh <url>")
            return []

        if args.startswith(("http://", "https://")):
            parts = args.split(maxsplit=1)
            url = parts[0]
            spec = parts[1] if len(parts) > 1 else ""
            if core.is_episode_page_url(url):
                number = _episode_from_url(url)
                title = core.fetch_anime_title_for_url(url)
                info = {
                    "title": title or "Episode",
                    "url": url,
                    "episodes": [(number, url)] if number else [],
                }
                _INFO_CACHE[chat] = info
                selected = [number] if number else []
            elif core.is_anime_page_url(url):
                info = core.fetch_anime_info(url)
                if not info:
                    send_message(token, chat, "Daftar episode tidak bisa diambil.")
                    return []
                _INFO_CACHE[chat] = info
                available = [number for number, _ in info.get("episodes", [])]
                if not spec:
                    send_message(
                        token, chat,
                        f"Tersedia {len(available)} episode. "
                        "Balas /unduh <url> <pilihan>, mis. 1-3.",
                    )
                    return []
                selected = _episode_spec(spec, available)
            else:
                request = {
                    "title": "Unduhan langsung",
                    "direct_url": url,
                    "quality": settings.get("quality") or core.DEFAULT_SUB_QUALITY,
                    "source": settings.get("source") or core.DEFAULT_SUB_SOURCE,
                }
                send_message(token, chat, "Unduhan langsung dikirim ke aplikasi.")
                return [{"type": "download", "request": request}]
        else:
            parts = args.split(maxsplit=1)
            try:
                index = int(parts[0])
            except ValueError:
                send_message(token, chat, "Format: /unduh <nomor> <pilihan>")
                return []
            spec = parts[1] if len(parts) > 1 else ""
            info = _INFO_CACHE.get(chat)
            if not info:
                send_message(token, chat, "Gunakan /info <nomor> dulu.")
                return []
            results = _SEARCH_CACHE.get(chat) or []
            if results and 1 <= index <= len(results):
                info = core.fetch_anime_info(results[index - 1]["url"])
                if not info:
                    send_message(token, chat, "Info anime tidak bisa diambil.")
                    return []
                _INFO_CACHE[chat] = info
            available = [number for number, _ in info.get("episodes", [])]
            if not spec:
                send_message(
                    token, chat,
                    f"Tersedia {len(available)} episode. "
                    "Contoh: /unduh 1 1-3 atau /unduh 1 semua.",
                )
                return []
            selected = _episode_spec(spec, available)

        if not selected:
            send_message(token, chat, "Tidak ada episode valid yang dipilih.")
            return []

        request = _request_for(info, selected, settings)
        if request is None:
            send_message(token, chat, "Episode tidak ditemukan di info anime.")
            return []
        numbers = ", ".join(str(number) for number in selected)
        send_message(
            token, chat,
            f"Unduhan dikirim ke aplikasi: {info.get('title')} "
            f"episode {numbers}.",
        )
        return [{"type": "download", "request": request}]

    if command in ("status",):
        history = core.load_history()
        subscriptions = core.load_subscriptions()
        lines = [
            "Status Kurama DL",
            f"Riwayat: {len(history)} unduhan",
            f"Langganan: {len(subscriptions)} anime",
            f"Antrean gagal: {core.failed_count()} item",
        ]
        if history:
            latest = sorted(
                history.values(), key=lambda item: item.get("time", ""),
                reverse=True,
            )[0]
            lines.append(
                f"Terakhir: {latest.get('title') or latest.get('url')} "
                f"({latest.get('time') or '-'})"
            )
        lines.append(
            "Pekerjaan berat berjalan di latar belakang; "
            "notifikasi Android tetap aktif."
        )
        send_message(token, chat, "\n".join(lines))
        return []

    if command in ("riwayat", "history"):
        entries = sorted(
            core.load_history().values(),
            key=lambda item: item.get("time", ""),
            reverse=True,
        )[:10]
        if not entries:
            send_message(token, chat, "Belum ada riwayat.")
            return []
        lines = ["Riwayat terakhir:"]
        for index, item in enumerate(entries, start=1):
            lines.append(
                f"{index}. {item.get('title') or item.get('url')}"
            )
            detail = " · ".join(
                part for part in (
                    item.get("quality"), item.get("source"), item.get("time")
                ) if part
            )
            if detail:
                lines.append(f"   {detail}")
        send_message(token, chat, "\n".join(lines))
        return []

    if command in ("antrean", "gagal", "failed"):
        items = sorted(
            core.load_failed_queue().items(),
            key=lambda pair: pair[1].get("time", ""),
        )
        if not items:
            send_message(token, chat, "Antrean gagal kosong.")
            return []
        lines = [f"Antrean gagal ({len(items)} item):"]
        for index, (_key, item) in enumerate(items[:10], start=1):
            label = item.get("title") or item.get("url") or "-"
            episode = item.get("episode")
            if episode:
                label += f" ep {episode}"
            lines.append(f"{index}. {label}")
            lines.append(
                f"   {item.get('reason') or 'tanpa alasan'} "
                f"({item.get('attempts', 1)}x)"
            )
        if len(items) > 10:
            lines.append(f"… dan {len(items) - 10} item lain.")
        lines.append("Balas /retry untuk mencoba ulang semua.")
        send_message(token, chat, "\n".join(lines))
        return []

    if command in ("retry", "ulang"):
        send_message(token, chat, "Antrean gagal akan dicoba ulang di aplikasi.")
        return [{"type": "retry"}]

    if command in ("batal", "cancel", "stop"):
        send_message(token, chat, "Permintaan batal dikirim ke aplikasi.")
        return [{"type": "cancel"}]

    if command in ("cek", "check"):
        send_message(token, chat, "Pemeriksaan langganan dimulai di aplikasi.")
        return [{"type": "check"}]

    if command in ("langganan", "subscriptions"):
        items = core.sorted_subscription_items(core.load_subscriptions())
        if not items:
            send_message(token, chat, "Belum ada langganan.")
            return []
        lines = [f"Langganan ({len(items)} anime):"]
        for index, (key, sub) in enumerate(items, start=1):
            lines.append(
                f"{index}. {sub.get('title') or key} "
                f"[{sub.get('quality') or '-'} via {sub.get('source') or '-'}]"
            )
            lines.append(
                f"   Episode {sub.get('last_episode', '?')} → "
                f"{sub.get('latest_episode', '?')} · "
                f"mode {sub.get('mode') or 'auto'} · key {key}"
            )
        lines.append("Hapus: /hapus <key>")
        send_message(token, chat, "\n".join(lines))
        return []

    if command in ("tambah", "subscribe"):
        url = args.split()[0] if args else ""
        if not url.startswith(("http://", "https://")):
            send_message(token, chat, "Contoh: /tambah <url anime>")
            return []
        anime_url = core.normalize_anime_url(url) or url
        info = core.fetch_anime_info(anime_url)
        if not info or not info.get("episodes"):
            send_message(token, chat, "Daftar episode tidak bisa diambil.")
            return []
        subscriptions = core.load_subscriptions()
        key = str(info.get("anime_id") or anime_url)
        if key in subscriptions:
            send_message(token, chat, "Anime ini sudah ada di langganan.")
            return []
        latest = info["episodes"][-1][0]
        subscriptions[key] = {
            "anime_id": info.get("anime_id") or "",
            "title": info.get("title") or anime_url,
            "url": anime_url,
            "last_episode": latest,
            "latest_episode": latest,
            "quality": settings.get("quality") or core.DEFAULT_SUB_QUALITY,
            "source": settings.get("source") or core.DEFAULT_SUB_SOURCE,
            "mode": settings.get("default_sub_mode") or "auto",
            "max_episodes": int(settings.get("default_sub_max_episodes") or 0),
            "added_at": core.now_text(),
            "last_checked": "",
        }
        if not core.save_subscriptions(subscriptions):
            send_message(token, chat, "Gagal menyimpan langganan.")
            return []
        send_message(
            token, chat,
            f"Langganan ditambahkan: {info.get('title')} "
            f"(episode terakhir {latest}).",
        )
        return []

    if command in ("hapus", "unsubscribe"):
        key = args.split()[0] if args else ""
        subscriptions = core.load_subscriptions()
        removed = subscriptions.pop(key, None) if key in subscriptions else None
        if removed is None:
            send_message(token, chat, "Key langganan tidak ditemukan.")
            return []
        if not core.save_subscriptions(subscriptions):
            send_message(token, chat, "Gagal menyimpan langganan.")
            return []
        send_message(
            token, chat,
            f"Langganan dihapus: {removed.get('title') or key}.",
        )
        return []

    if command in ("pengaturan", "settings"):
        lines = [
            "Pengaturan Kurama DL",
            f"Kualitas bawaan: {settings.get('quality')}",
            f"Sumber bawaan: {settings.get('source')}",
            f"Mode langganan: {settings.get('default_sub_mode')}",
            f"Koneksi paralel: {settings.get('threads')}",
            f"Batas kecepatan: {settings.get('speed_limit_kb')} KB/s",
            f"Notifikasi Android: {'aktif' if settings.get('notify_enabled') else 'nonaktif'}",
            "Ubah: /set kualitas|sumber|mode <nilai>",
        ]
        send_message(token, chat, "\n".join(lines))
        return []

    if command in ("set",):
        parts = args.split(maxsplit=1)
        if len(parts) != 2:
            send_message(
                token, chat,
                "Contoh: /set kualitas MKV 720p, /set sumber Extra 1, "
                "/set mode auto",
            )
            return []
        field, value = parts[0].lower(), parts[1].strip()
        current = core.load_settings()
        if field in ("kualitas", "quality"):
            match = next(
                (item for item in core.SUBSCRIPTION_QUALITIES
                 if item.lower() == value.lower()),
                None,
            )
            if not match:
                send_message(
                    token, chat,
                    "Kualitas tidak valid. Pilihan: "
                    + ", ".join(core.SUBSCRIPTION_QUALITIES),
                )
                return []
            current["quality"] = match
            core.DEFAULT_SUB_QUALITY = match
        elif field in ("sumber", "source"):
            match = next(
                (item for item in core.SUBSCRIPTION_SOURCES
                 if item.lower() == value.lower()),
                None,
            )
            if not match:
                send_message(
                    token, chat,
                    "Sumber tidak valid. Pilihan: "
                    + ", ".join(core.SUBSCRIPTION_SOURCES),
                )
                return []
            current["source"] = match
            core.DEFAULT_SUB_SOURCE = match
        elif field == "mode":
            if value.lower() not in ("auto", "notify", "off"):
                send_message(token, chat, "Mode harus auto, notify, atau off.")
                return []
            current["default_sub_mode"] = value.lower()
        else:
            send_message(token, chat, "Field harus kualitas, sumber, atau mode.")
            return []
        if not core.save_settings(current):
            send_message(token, chat, "Gagal menyimpan pengaturan.")
            return []
        core.SETTINGS.update(current)
        send_message(token, chat, f"Pengaturan disimpan: {field} = {value}.")
        return []

    send_message(token, chat, "Perintah tidak dikenal. Kirim /help.")
    return []


def poll(timeout=25):
    """Ambil update Telegram sekali; kembalikan aksi untuk Android."""
    enabled, token, chat = _owner()
    if not enabled:
        return {"enabled": False, "reason": "kendali bot nonaktif", "actions": []}
    if not token or not chat:
        return {
            "enabled": False,
            "reason": "token atau chat ID belum diatur",
            "actions": [],
        }

    offset = _load_offset()
    updates = _api(
        token,
        "getUpdates",
        {
            "offset": offset,
            "timeout": max(0, int(timeout)),
            "allowed_updates": ["message"],
        },
        timeout=max(10, int(timeout) + 10),
    )

    actions = []
    handled = 0
    for update in updates or []:
        update_id = int(update.get("update_id") or 0)
        if update_id:
            offset = max(offset, update_id + 1)
        message = update.get("message") or {}
        incoming_chat = str((message.get("chat") or {}).get("id") or "")
        if incoming_chat != str(chat):
            continue
        text = str(message.get("text") or "").strip()
        if not text:
            continue
        handled += 1
        try:
            actions.extend(_handle(incoming_chat, text, token, _settings()))
        except Exception as error:
            try:
                send_message(
                    token, chat,
                    f"Perintah gagal: {type(error).__name__}: {error}"[:900],
                )
            except Exception:
                pass
            core.log_event(
                "TELEGRAM",
                f"Perintah gagal: {type(error).__name__}: {error}",
            )

    if updates:
        _save_offset(offset)
    return {
        "enabled": True,
        "handled": handled,
        "offset": offset,
        "actions": actions,
    }
