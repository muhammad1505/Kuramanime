#!/usr/bin/env python3
"""Launcher Termux untuk KURAMA ANIME DOWNLOADER.

Kode mesin sekarang tinggal di `app/src/main/python/engine/kurama_dl.py`
supaya berkas yang sama ikut dipaketkan ke APK lewat Chaquopy. Berkas ini
dipertahankan agar perintah lama tetap berjalan apa adanya:

    python3 kurama-dl.py --help
    python3 kurama-dl.py --check
"""

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "app", "src", "main", "python"))

from engine.kurama_dl import cli_main  # noqa: E402

if __name__ == "__main__":
    sys.exit(cli_main())
