"""Teren, zdjęcie satelitarne i nazwy miejsc dla sceny 3D. Pobierane raz na obszar i trzymane w /data/regions.

Na zewnątrz trafiają wyłącznie granice obszaru zaokrąglone do 0,2 stopnia, nigdy ślad lotu.
"""
import io
import json
import logging
import math
import os
import queue
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np
from PIL import Image

from . import db

log = logging.getLogger(__name__)
ENABLED = os.environ.get("TERRAIN_ENABLED", "1") != "0"
SAT_LAYER = os.environ.get("SAT_LAYER", "s2cloudless-2025")
WMS = "https://tiles.maps.eox.at/wms"
DEM = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
OVERPASS = os.environ.get("OVERPASS_URL", "https://overpass-api.de/api/interpreter")
GRID, MAX_PX, RETRY = 200, 4096, 900
KEY = re.compile(r"^-?\d+\.\d_-?\d+\.\d_-?\d+\.\d_-?\d+\.\d$")
_locks, _guard, _failed = {}, threading.Lock(), {}
_queue, _stop = queue.Queue(), threading.Event()


def root():
    return Path(db.DATA_DIR) / "regions"


def snap(s, w, n, e, margin=.05):
    f = lambda v, fn: round(fn(round(v / .2, 6)) * .2, 1)
    return (max(-84.0, f(s - margin, math.floor)), max(-180.0, f(w - margin, math.floor)),
            min(84.0, f(n + margin, math.ceil)), min(180.0, f(e + margin, math.ceil)))


def key_of(b):
    return "_".join(f"{v:.1f}" for v in b)


def _get(client, method, url, tries=3, **kw):
    err = None
    for k in range(tries):
        try:
            r = client.request(method, url, **kw)
            r.raise_for_status()
            return r
        except httpx.HTTPError as e:
            err = e
            if _stop.is_set():
                break
            time.sleep(k + 1)
    raise err


def _terrain(client, b):
    s, w, n, e = b
    wx = lambda lo, z: (lo + 180) / 360 * 2 ** z
    wy = lambda la, z: (1 - np.arcsinh(np.tan(np.radians(la))) / math.pi) / 2 * 2 ** z
    z = 11
    while z > 4 and (int(wx(e, z)) - int(wx(w, z)) + 2) * (int(wy(s, z)) - int(wy(n, z)) + 2) > 40:
        z -= 1
    x0, x1, y0, y1 = int(wx(w, z)), int(wx(e, z)) + 1, int(wy(n, z)), int(wy(s, z)) + 1
    mosaic = np.zeros(((y1 - y0 + 1) * 256, (x1 - x0 + 1) * 256))

    def tile(xy):
        x, y = xy
        a = np.asarray(Image.open(io.BytesIO(_get(client, "GET", DEM.format(z=z, x=x % 2 ** z, y=y)).content)).convert("RGB"), dtype=float)
        mosaic[(y - y0) * 256:(y - y0 + 1) * 256, (x - x0) * 256:(x - x0 + 1) * 256] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768

    with ThreadPoolExecutor(6) as ex:
        list(ex.map(tile, [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]))
    kx = math.cos(math.radians((s + n) / 2))
    wide, high = (e - w) * kx, n - s
    nx, ny = max(24, round(GRID * min(1, wide / high))), max(24, round(GRID * min(1, high / wide)))
    gx = np.clip((wx(np.linspace(w, e, nx), z) - x0) * 256 - .5, 0, mosaic.shape[1] - 1.001)
    gy = np.clip((wy(np.linspace(n, s, ny), z) - y0) * 256 - .5, 0, mosaic.shape[0] - 1.001)
    i, j = gx.astype(int), gy.astype(int)
    u, v = gx - i, (gy - j)[:, None]
    m = lambda a, c: mosaic[np.ix_(a, c)]
    h = (m(j, i) * (1 - u) + m(j, i + 1) * u) * (1 - v) + (m(j + 1, i) * (1 - u) + m(j + 1, i + 1) * u) * v
    return dict(nx=nx, ny=ny, h=np.maximum(h, -50).round().astype(int).ravel().tolist())


def _image(client, b, path, longest):
    s, w, n, e = b
    wide, high = (e - w) * math.cos(math.radians((s + n) / 2)), n - s
    px = min(longest, MAX_PX, max(1024, int(max(wide, high) * 111195 / 10)))  # Sentinel-2 ma 10 m na piksel
    W, H = max(64, round(px * min(1, wide / high))), max(64, round(px * min(1, high / wide)))
    r = _get(client, "GET", WMS, params=dict(service="WMS", version="1.1.1", request="GetMap", layers=SAT_LAYER, styles="", srs="EPSG:4326",
                                             bbox=f"{w},{s},{e},{n}", width=W, height=H, format="image/jpeg"))
    Image.open(io.BytesIO(r.content)).verify()  # serwer potrafi zwrócić błąd jako XML z kodem 200
    path.write_bytes(r.content)


def _places(client, b):
    s, w, n, e = b
    box, big = f"({s},{w},{n},{e})", max(n - s, (e - w) * .6) > 1.2
    towns = f'node[place~"^({"city|town" if big else "city|town|village"})$"]' + ("" if big else "[population]") + box + ";"
    q = f'[out:json][timeout:40];({towns}nwr[aeroway=aerodrome][name]{box};);out center tags;'
    P, A = [], []
    for o in _get(client, "POST", OVERPASS, tries=1, data={"data": q}).json().get("elements", []):
        t, c = o.get("tags", {}), o.get("center", o)
        if not t.get("name") or "lat" not in c:
            continue
        p = dict(n=t["name"][:60], la=round(c["lat"], 5), lo=round(c["lon"], 5))
        if t.get("aeroway"):
            A.append(p)
        else:
            m = re.match(r"\d+", t.get("population", "").replace(" ", ""))
            P.append(dict(p, pop=int(m[0]) if m else 0, big=t.get("place") == "city"))
    P.sort(key=lambda p: (-p["big"], -p["pop"]))
    out, gap = [], max(n - s, (e - w) * .6) * .09
    for p in P:  # największe miejscowości, rozrzedzone, żeby napisy na siebie nie wchodziły
        if len(out) < 14 and all(math.hypot(p["la"] - o["la"], (p["lo"] - o["lo"]) * .62) > gap for o in out):
            out.append(p)
    return dict(places=[dict(n=p["n"], la=p["la"], lo=p["lo"], big=p["big"] or p["pop"] > 40000) for p in out], airfields=A[:60])


def names(b, patient):
    """Nazwy miejsc osobno od terenu: serwer OpenStreetMap bywa wolny, a widok 3D nie powinien na niego czekać."""
    k = key_of(b)
    f = root() / k / "places.json"
    with _guard:
        lock = _locks.setdefault(k + "/places", threading.Lock())
    if not f.exists() and ENABLED and lock.acquire(blocking=patient):
        try:
            if not f.exists() and (patient or time.time() - _failed.get((k, "places"), 0) > RETRY):
                with httpx.Client(timeout=45 if patient else 6, headers={"User-Agent": "glider-logbook/1.0"}) as client:
                    got = _places(client, b)
                f.parent.mkdir(parents=True, exist_ok=True)
                tmp = f.with_suffix(".tmp")
                tmp.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, f)
        except Exception as ex:
            _failed[(k, "places")] = time.time()
            log.warning("Nazwy miejsc %s: %s", k, type(ex).__name__)
        finally:
            lock.release()
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def load(b, patient=False):
    """Dane obszaru; brakujące części dociąga, a gdy źródło nie odpowiada, zwraca to, co jest."""
    k = key_of(b)
    with _guard:
        lock = _locks.setdefault(k, threading.Lock())
    with lock:
        d = root() / k
        geo = {}
        if (d / "geo.json").exists():
            try:
                geo = json.loads((d / "geo.json").read_text(encoding="utf-8"))
            except ValueError:
                pass
        s, w, n, e = b
        mw, mh = max(.8, (e - w) * 1.2), max(.5, (n - s) * 1.2)
        wide = (max(-84.0, s - mh), max(-180.0, w - mw), min(84.0, n + mh), min(180.0, e + mw))
        todo = [p for p, have in (("terrain", "h" in geo), ("sat", (d / "sat.jpg").exists()), ("wide", (d / "wide.jpg").exists())) if not have and time.time() - _failed.get((k, p), 0) > RETRY]
        if todo and ENABLED:
            d.mkdir(parents=True, exist_ok=True)
            with httpx.Client(timeout=45, follow_redirects=True, headers={"User-Agent": "glider-logbook/1.0"}) as client:
                def part(p):
                    try:
                        if p == "terrain":
                            return _terrain(client, b)
                        tmp = d / f"{p}.tmp"
                        _image(client, b if p == "sat" else wide, tmp, MAX_PX if p == "sat" else 2400)
                        os.replace(tmp, d / f"{p}.jpg")
                    except Exception as ex:
                        _failed[(k, p)] = time.time()
                        log.warning("Obszar %s, %s: %s: %s", k, p, type(ex).__name__, str(ex)[:200])
                with ThreadPoolExecutor(3) as ex:
                    for r in ex.map(part, todo):
                        geo.update(r or {})
            tmp = d / "geo.tmp"
            tmp.write_text(json.dumps(geo, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, d / "geo.json")
        have = {p: (d / f"{p}.jpg").exists() for p in ("sat", "wide")}
    N = names(b, patient)
    f = lambda q: dict(s=q[0], w=q[1], n=q[2], e=q[3])
    return dict(f(b), key=k, wide=f(wide), nx=geo.get("nx", 2), ny=geo.get("ny", 2), h=geo.get("h", [0, 0, 0, 0]), terrain="h" in geo,
                sat=f"/api/region/{k}/sat.jpg" if have["sat"] else None, far=f"/api/region/{k}/wide.jpg" if have["wide"] else None,
                named=N is not None, places=(N or {}).get("places", []), airfields=(N or {}).get("airfields", []))


def near(la, lo, la2, lo2, km=3):
    return math.hypot(la - la2, (lo - lo2) * math.cos(math.radians(la))) * 111.195 <= km


def known_place(c, la, lo):
    for r in c.execute("SELECT * FROM places"):
        if near(la, lo, r["la"], r["lo"]):
            return r["name"]
    return None


def flight_box(fid):
    with db.conn() as c:
        r = c.execute("SELECT la, lo, place, track FROM flights WHERE id=?", (fid,)).fetchone()
    if not r:
        return None
    T = db.unpack(r["track"])
    la, lo = [p[1] for p in T], [p[2] for p in T]
    return snap(min(la), min(lo), max(la), max(lo)), r


def prepare(fid):
    """Pobiera obszar lotu na zapas i nadaje nazwę miejscu startu, jeśli jeszcze jej nie ma."""
    hit = flight_box(fid)
    if not hit:
        return None
    geo, r = load(hit[0], patient=True), hit[1]
    if not r["place"]:
        A = [a for a in geo["airfields"] if near(r["la"], r["lo"], a["la"], a["lo"])]
        if A:
            a = min(A, key=lambda a: math.hypot(a["la"] - r["la"], (a["lo"] - r["lo"]) * .62))
            with db.LOCK, db.conn() as c:
                if not known_place(c, r["la"], r["lo"]):
                    name_place(c, r["la"], r["lo"], a["n"])
                else:
                    c.execute("UPDATE flights SET place=? WHERE id=?", (known_place(c, r["la"], r["lo"]), fid))
    return geo


def name_place(c, la, lo, name):
    """Nazwa obowiązuje dla wszystkich lotów zaczynających się do 3 km od tego miejsca."""
    for r in c.execute("SELECT * FROM places").fetchall():
        if near(la, lo, r["la"], r["lo"]):
            c.execute("DELETE FROM places WHERE id=?", (r["id"],))
    c.execute("INSERT INTO places(la,lo,name) VALUES(?,?,?)", (la, lo, name))
    for r in c.execute("SELECT id, la, lo FROM flights").fetchall():
        if near(la, lo, r["la"], r["lo"]):
            c.execute("UPDATE flights SET place=? WHERE id=?", (name, r["id"]))


def enqueue(fid):
    if ENABLED:
        _queue.put(fid)


def _loop():
    while not _stop.is_set():
        try:
            fid = _queue.get(timeout=1)
        except queue.Empty:
            continue
        try:
            prepare(fid)
        except Exception:
            log.exception("Obszar lotu %s", fid)


def start():
    _stop.clear()
    with db.conn() as c:
        for r in c.execute("SELECT id FROM flights WHERE place IS NULL AND hidden=0").fetchall():
            enqueue(r["id"])
    threading.Thread(target=_loop, name="regions", daemon=True).start()


def stop():
    _stop.set()


def size():
    return sum(p.stat().st_size for p in root().rglob("*") if p.is_file()) if root().exists() else 0


def clear():
    shutil.rmtree(root(), ignore_errors=True)
    _failed.clear()
