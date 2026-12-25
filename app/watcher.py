"""Obserwowany folder /watch: pliki IGC i ZIP są importowane, a potem przenoszone do imported/ lub failed/."""
import logging
import os
import shutil
import threading
import time
from pathlib import Path

from . import importer

log = logging.getLogger(__name__)
WATCH_DIR = Path(os.environ.get("WATCH_DIR", "/watch"))
INTERVAL = int(os.environ.get("WATCH_INTERVAL", "300"))
MIN_AGE = 30  # młodsze pliki mogą być jeszcze zapisywane
_stop = threading.Event()


def available():
    return WATCH_DIR.is_dir() and os.access(WATCH_DIR, os.W_OK)


def _move(path, sub):
    d = WATCH_DIR / sub
    d.mkdir(exist_ok=True)
    dest, k = d / path.name, 1
    while dest.exists():
        dest, k = d / f"{path.stem}-{k}{path.suffix}", k + 1
    shutil.move(str(path), str(dest))


def scan(now=None):
    now, done = now or time.time(), 0
    if not available():
        return 0
    for p in sorted(WATCH_DIR.iterdir()):
        if _stop.is_set():
            break
        if not p.is_file() or p.name.startswith(".") or p.suffix.lower() not in (".igc", ".zip") or now - p.stat().st_mtime < MIN_AGE:
            continue
        res = importer.ingest_any(p.read_bytes(), p.name)
        _move(p, "failed" if all(r["result"] == "fail" for r in res) else "imported")
        done += 1
    return done


def _loop():
    while not _stop.wait(INTERVAL if INTERVAL > 0 else None):
        try:
            scan()
        except Exception:
            log.exception("Obserwowany folder")


def start():
    if INTERVAL > 0 and available():
        _stop.clear()
        threading.Thread(target=_loop, name="watch", daemon=True).start()


def stop():
    _stop.set()
