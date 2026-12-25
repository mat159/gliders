"""Baza SQLite: oryginał pliku IGC, wynik analizy i ustawienia. Jeden plik w katalogu /data."""
import gzip
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager

DATA_DIR = os.environ.get("DATA_DIR", "/data")
DB_PATH = os.environ.get("DB_PATH") or os.path.join(DATA_DIR, "szybowce.db")
LOCK = threading.RLock()  # import i przeliczanie zapisują pojedynczo
SCHEMA = """
CREATE TABLE IF NOT EXISTS flights (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hash TEXT UNIQUE NOT NULL, filename TEXT, igc BLOB NOT NULL,
  date TEXT NOT NULL, t0 REAL NOT NULL, reg TEXT, glider TEXT, pilot TEXT,
  la REAL, lo REAL, place TEXT,
  mine INTEGER NOT NULL DEFAULT 1, hidden INTEGER NOT NULL DEFAULT 0,
  release REAL, notes TEXT NOT NULL DEFAULT '',
  version INTEGER NOT NULL, summary TEXT NOT NULL, track BLOB NOT NULL, added REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_flights_date ON flights(date, t0);
CREATE TABLE IF NOT EXISTS places (id INTEGER PRIMARY KEY AUTOINCREMENT, la REAL NOT NULL, lo REAL NOT NULL, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS imports (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, name TEXT, result TEXT, detail TEXT, flight_id INTEGER);
"""


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        c.close()


def init():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    with conn() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA)


def pack(obj):
    return gzip.compress(json.dumps(obj, separators=(",", ":")).encode(), 6)


def unpack(blob):
    return json.loads(gzip.decompress(blob))


def split(result):
    """Wynik analizy -> (podsumowanie JSON, skompresowany ślad)."""
    r = dict(result)
    track = r.pop("track")
    return json.dumps(r, ensure_ascii=False, separators=(",", ":")), pack(track)


def log_import(c, name, result, detail, fid=None):
    c.execute("INSERT INTO imports(ts,name,result,detail,flight_id) VALUES(?,?,?,?,?)", (time.time(), name[:200], result, detail[:300], fid))
    c.execute("DELETE FROM imports WHERE id <= (SELECT MAX(id) FROM imports) - 300")
