"""Import plików IGC i paczek ZIP: analiza, wykrywanie duplikatów i lotów innych pilotów."""
import difflib
import gzip
import hashlib
import io
import logging
import os
import time
import unicodedata
import zipfile
from pathlib import PurePosixPath

from . import db, igc, region

log = logging.getLogger(__name__)
MAX_FILE = int(os.environ.get("MAX_FILE_MB", "20")) * 1024 * 1024
MAX_ZIP_FILES = 5000


def _norm(name):
    s = unicodedata.normalize("NFKD", (name or "").replace("ł", "l").replace("Ł", "L"))
    return " ".join("".join(ch for ch in s if ch.isalnum() or ch.isspace()).lower().split())


def is_mine(c, pilot):
    """Pierwszy pilot w dzienniku to właściciel; późniejsze pliki porównujemy z nazwiskami oznaczonymi już jako moje lub cudze.
    Porównanie jest przybliżone, bo rejestratory gubią polskie litery."""
    p = _norm(pilot)
    if not p:
        return True
    best, mine, known_mine = 0.0, True, False
    for r in c.execute("SELECT pilot, mine, COUNT(*) n FROM flights WHERE pilot<>'' GROUP BY pilot, mine ORDER BY n DESC"):
        known_mine = known_mine or bool(r["mine"])
        s = difflib.SequenceMatcher(None, p, _norm(r["pilot"])).ratio()
        if s > best:
            best, mine = s, bool(r["mine"])
    return mine if best >= .8 else not known_mine


def ingest(raw, name):
    """Zwraca słownik {result: ok|dup|skip|fail, detail, id}. Wynik trafia też do historii importu."""
    fid = None
    try:
        if len(raw) > MAX_FILE:
            raise ValueError(f"plik większy niż {MAX_FILE // 1048576} MB")
        result, detail, fid = _ingest(raw, name)
    except ValueError as e:
        result, detail = "fail", str(e)
    except Exception:
        log.exception("Import %s", name)
        result, detail = "fail", "nie udało się odczytać pliku"
    with db.LOCK, db.conn() as c:
        db.log_import(c, name, result, detail, fid)
    if result == "ok":
        region.enqueue(fid)
    return {"name": name, "result": result, "detail": detail, "id": fid}


def _ingest(raw, name):
    h = hashlib.sha1(raw).hexdigest()
    with db.conn() as c:
        r = c.execute("SELECT id, hidden FROM flights WHERE hash=?", (h,)).fetchone()
    if r:
        return "dup", "lot jest w koszu" if r["hidden"] else "ten lot jest już w dzienniku", r["id"]
    a = igc.analyze(raw)
    if not a["ok"]:
        return "skip", a["why"], None
    hd = a["h"]
    with db.LOCK, db.conn() as c:
        # ten sam lot z drugiego rejestratora: ten sam dzień i start w odstępie do 2 minut, w tym samym miejscu
        for r in c.execute("SELECT id, hidden, la, lo, reg FROM flights WHERE date=? AND ABS(t0-?)<120", (hd["date"], a["t0"])):
            if abs(r["la"] - a["la"]) < .02 and abs(r["lo"] - a["lo"]) < .03 and (not r["reg"] or not hd["reg"] or r["reg"] == hd["reg"]):
                return "dup", "lot jest w koszu" if r["hidden"] else "ten sam lot jest już w dzienniku", r["id"]
        mine = is_mine(c, hd["pilot"])
        summary, track = db.split(a)
        cur = c.execute(
            "INSERT INTO flights(hash,filename,igc,date,t0,reg,glider,pilot,la,lo,place,mine,version,summary,track,added) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (h, name[:200], gzip.compress(raw, 6), hd["date"], a["t0"], hd["reg"], hd["glider"], hd["pilot"], a["la"], a["lo"],
             region.known_place(c, a["la"], a["lo"]), int(mine), igc.VERSION, summary, track, time.time()))
        who = "" if mine else f", inny pilot: {hd['pilot']}"
        return "ok", f"{hd['glider'] or 'Szybowiec'}, {round((a['t1'] - a['t0']) / 60)} min{who}", cur.lastrowid


def ingest_any(raw, name):
    """Plik IGC albo ZIP z plikami IGC -> lista wyników."""
    if raw[:2] != b"PK":
        return [ingest(raw, name)]
    out = []
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            items = sorted((i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith(".igc") and "__MACOSX" not in i.filename),
                           key=lambda i: i.filename)
            if not items or len(items) > MAX_ZIP_FILES:
                return [_fail(name, "brak plików .igc w archiwum" if not items else f"więcej niż {MAX_ZIP_FILES} plików w archiwum")]
            for i in items:
                n = PurePosixPath(i.filename).name
                if i.file_size > MAX_FILE:
                    out.append(_fail(n, "plik za duży"))
                    continue
                try:
                    data = z.read(i)
                except Exception:
                    out.append(_fail(n, "uszkodzony plik w archiwum"))
                    continue
                out.append(ingest(data, n))
    except zipfile.BadZipFile:
        return [_fail(name, "to nie jest poprawne archiwum ZIP")]
    return out


def _fail(name, why):
    with db.LOCK, db.conn() as c:
        db.log_import(c, name, "fail", why)
    return {"name": name, "result": "fail", "detail": why, "id": None}


def reanalyze(fid, release=None):
    """Ponowna analiza z zapisanego oryginału, z opcjonalnym ręcznym czasem wyczepienia."""
    with db.LOCK, db.conn() as c:
        r = c.execute("SELECT igc FROM flights WHERE id=?", (fid,)).fetchone()
        a = igc.analyze(gzip.decompress(r["igc"]), release)
        if not a["ok"]:
            raise ValueError(a["why"])
        summary, track = db.split(a)
        c.execute("UPDATE flights SET release=?, version=?, summary=?, track=?, t0=?, la=?, lo=? WHERE id=?",
                  (release, igc.VERSION, summary, track, a["t0"], a["la"], a["lo"], fid))


def upgrade():
    """Po zmianie algorytmu przelicza loty zapisane starszą wersją."""
    with db.conn() as c:
        rows = c.execute("SELECT id, release FROM flights WHERE version<>?", (igc.VERSION,)).fetchall()
    for r in rows:
        try:
            reanalyze(r["id"], r["release"])
        except Exception:
            log.exception("Ponowna analiza lotu %s", r["id"])
