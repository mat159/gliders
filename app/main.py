"""API i strona aplikacji Gliders."""
import base64
import gzip
import json
import os
import re
import secrets
import sqlite3
import tempfile
import threading
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from . import db, forecast, importer, region, watcher

STATIC = Path(__file__).parent / "static"
VERSION = (Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip()
AUTH_USER, AUTH_PASS = os.environ.get("AUTH_USER", ""), os.environ.get("AUTH_PASS", "")
MAX_UPLOAD = int(os.environ.get("MAX_UPLOAD_MB", "200")) * 1024 * 1024


@asynccontextmanager
async def lifespan(app):
    db.init()
    threading.Thread(target=importer.upgrade, name="upgrade", daemon=True).start()
    region.start()
    watcher.start()
    yield
    watcher.stop()
    region.stop()


app = FastAPI(title="Gliders", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=2000, compresslevel=5)


@app.middleware("http")
async def basic_auth(request: Request, call_next):
    if (AUTH_USER or AUTH_PASS) and request.url.path != "/healthz":
        ok, h = False, request.headers.get("authorization", "")
        if h.startswith("Basic "):
            try:
                u, _, p = base64.b64decode(h[6:]).decode().partition(":")
                ok = secrets.compare_digest(u.encode(), AUTH_USER.encode()) & secrets.compare_digest(p.encode(), AUTH_PASS.encode())
            except ValueError:
                pass
        if not ok:
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="Gliders"'})
    return await call_next(request)


@app.get("/healthz")
def healthz():
    with db.conn() as c:
        c.execute("SELECT 1 FROM flights LIMIT 1")
    return {"ok": True}


@app.get("/")
def index():
    html = (STATIC / "index.html").read_text(encoding="utf-8").replace("__VERSION__", VERSION)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


COLS = "id,filename,place,mine,release,notes,summary"


def _out(r):
    s = json.loads(r["summary"])
    return dict(s, id=r["id"], filename=r["filename"], place=r["place"], mine=bool(r["mine"]), manual=r["release"] is not None, notes=r["notes"])


def _row(c, fid, cols=COLS):
    r = c.execute(f"SELECT {cols} FROM flights WHERE id=?", (fid,)).fetchone()
    if not r:
        raise HTTPException(404, "Nie ma takiego lotu")
    return r


@app.get("/api/flights")
def flights():
    with db.conn() as c:
        rows = c.execute(f"SELECT {COLS} FROM flights WHERE hidden=0 ORDER BY date, t0").fetchall()
        trash = c.execute("SELECT COUNT(*) FROM flights WHERE hidden=1").fetchone()[0]
    out = [_out(r) for r in rows]
    for f in out:  # szczegóły są w /api/flights/{id}
        f.pop("glides", None)
    return {"version": VERSION, "flights": out, "trash": trash, "watch": watcher.available()}


@app.get("/api/flights/{fid}")
def flight(fid: int):
    with db.conn() as c:
        r = _row(c, fid, COLS + ",track")
    return dict(_out(r), track=db.unpack(r["track"]))


class Patch(BaseModel):
    place: str | None = Field(None, max_length=80)
    notes: str | None = Field(None, max_length=5000)
    mine: bool | None = None
    release: float | None = None
    auto_release: bool = False


@app.patch("/api/flights/{fid}")
def patch(fid: int, p: Patch):
    with db.LOCK:
        with db.conn() as c:
            r = _row(c, fid, "id, la, lo, summary")
            if p.place is not None and p.place.strip():
                region.name_place(c, r["la"], r["lo"], p.place.strip())
            if p.notes is not None:
                c.execute("UPDATE flights SET notes=? WHERE id=?", (p.notes.strip(), fid))
            if p.mine is not None:
                c.execute("UPDATE flights SET mine=? WHERE id=?", (int(p.mine), fid))
        if p.auto_release or p.release is not None:
            s = json.loads(r["summary"])
            if not p.auto_release and not s["t0"] <= p.release < s["t1"]:
                raise HTTPException(400, "Wyczepienie musi wypadać w czasie lotu")
            importer.reanalyze(fid, None if p.auto_release else p.release)
    return flight(fid)


@app.delete("/api/flights/{fid}")
def delete(fid: int):
    with db.LOCK, db.conn() as c:
        _row(c, fid, "id")
        c.execute("UPDATE flights SET hidden=1 WHERE id=?", (fid,))
    return {"ok": True}


@app.get("/api/trash")
def trash():
    with db.conn() as c:
        return [dict(r) for r in c.execute("SELECT id, date, reg, glider, filename FROM flights WHERE hidden=1 ORDER BY date DESC, t0 DESC")]


@app.post("/api/trash/{fid}/restore")
def restore(fid: int):
    with db.LOCK, db.conn() as c:
        _row(c, fid, "id")
        c.execute("UPDATE flights SET hidden=0 WHERE id=?", (fid,))
    return {"ok": True}


@app.delete("/api/trash/{fid}")
def purge(fid: int):
    with db.LOCK, db.conn() as c:
        if not c.execute("DELETE FROM flights WHERE id=? AND hidden=1", (fid,)).rowcount:
            raise HTTPException(404, "Tego lotu nie ma w koszu")
    return {"ok": True}


@app.get("/api/flights/{fid}/igc")
def original(fid: int):
    with db.conn() as c:
        r = _row(c, fid, "filename, igc")
    name = re.sub(r'[\\/\r\n"]', "_", r["filename"] or f"lot-{fid}.igc")
    return Response(gzip.decompress(r["igc"]), media_type="application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@app.post("/api/upload")
async def upload(files: list[UploadFile] = File(...)):
    out = []
    for f in files:
        raw = await f.read(MAX_UPLOAD + 1)
        name = (f.filename or "plik.igc").replace("\\", "/").rsplit("/", 1)[-1]
        if len(raw) > MAX_UPLOAD:
            out.append({"name": name, "result": "fail", "detail": f"plik większy niż {MAX_UPLOAD // 1048576} MB", "id": None})
            continue
        out += await run_in_threadpool(importer.ingest_any, raw, name)
    return out


@app.get("/api/imports")
def imports():
    with db.conn() as c:
        return [dict(r) for r in c.execute("SELECT ts, name, result, detail, flight_id FROM imports ORDER BY id DESC LIMIT 60")]


@app.get("/api/region")
def region_for(s: float, w: float, n: float, e: float):
    if not (-84 <= s <= n <= 84 and -180 <= w <= e <= 180 and n - s <= 8 and e - w <= 12):
        raise HTTPException(400, "Zły obszar")
    return region.load(region.snap(s, w, n, e))


@app.get("/api/region/{key}/{part}.jpg")
def region_image(key: str, part: str):
    if not region.KEY.match(key) or part not in ("sat", "wide"):
        raise HTTPException(404)
    p = region.root() / key / f"{part}.jpg"
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=2592000"})


@app.get("/api/forecast")
def forecast_for(day: date | None = None):
    if not forecast.ENABLED:
        raise HTTPException(404, "Prognoza jest wyłączona (FORECAST_ENABLED=0)")
    if day and not forecast.valid_past(day):
        raise HTTPException(400, "Archiwum prognoz obejmuje dni od 2024 r. do wczoraj")
    try:
        return forecast.load(day)
    except RuntimeError as e:
        raise HTTPException(503, str(e))


@app.get("/api/status")
def status():
    size = sum(os.path.getsize(p) for p in (db.DB_PATH, db.DB_PATH + "-wal") if os.path.exists(p))
    return {"db": size, "regions": region.size(), "terrain": region.ENABLED, "watch": watcher.available()}


@app.post("/api/regions/clear")
def regions_clear():
    region.clear()
    return {"ok": True}


@app.get("/api/backup")
def backup():
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    src, dst = sqlite3.connect(db.DB_PATH, timeout=30), sqlite3.connect(tmp)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return FileResponse(tmp, media_type="application/vnd.sqlite3", filename=f"gliders-{datetime.now():%Y%m%d-%H%M}.db",
                        background=BackgroundTask(os.unlink, tmp))


app.mount("/static", StaticFiles(directory=STATIC), name="static")
