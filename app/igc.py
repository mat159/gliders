"""Odczyt pliku IGC i analiza lotu: start, wyczepienie, kominy, przeskoki, wiatr i trasa przelotu.

Czasy to sekundy od północy UTC dnia lotu (po północy rosną dalej ponad 86400).
"""
import math
import re

import numpy as np

VERSION = 1  # podbij po zmianie algorytmu: zapisane loty zostaną przeliczone przy starcie aplikacji
R = 6371000.0
BAND = 250  # wysokość pasma (m) w statystyce noszeń


def hav(la1, lo1, la2, lo2):
    la1, lo1, la2, lo2 = (np.radians(v) for v in (la1, lo1, la2, lo2))
    p = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
    return 2 * R * np.arcsin(np.sqrt(p))


def bearing(la1, lo1, la2, lo2):
    la1, lo1, la2, lo2 = (np.radians(v) for v in (la1, lo1, la2, lo2))
    y = np.sin(lo2 - lo1) * np.cos(la2)
    x = np.cos(la1) * np.sin(la2) - np.sin(la1) * np.cos(la2) * np.cos(lo2 - lo1)
    return np.degrees(np.arctan2(y, x))


def _date(line):
    """Pierwsza poprawna data z HFDTE130826 lub HFDTEDATE:130826,01."""
    m = re.search(r"(\d{2})(\d{2})(\d{2})", line)
    if not m:
        return None
    d, mo, y = (int(v) for v in m.groups())
    if not (1 <= d <= 31 and 1 <= mo <= 12):
        return None
    return f"{1900 + y if y >= 80 else 2000 + y}-{mo:02d}-{d:02d}"


def parse(raw):
    """Zwraca (nagłówek, tablica punktów [t, szer., dł., wys. ciśn., wys. GPS])."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("cp1250", "replace")
    head = {"date": None, "pilot": "", "glider": "", "reg": ""}
    pts, day, last = [], 0, None

    def value(line):
        v = line.split(":", 1)[1].strip() if ":" in line else ""
        return "" if v.upper() in ("NIL", "NKN", "NOT RECORDED") else v[:80]

    for line in text.splitlines():
        if line.startswith("HFDTE"):
            head["date"] = head["date"] or _date(line)
        elif line.startswith("HFPLT"):
            head["pilot"] = value(line)
        elif line.startswith("HFGTY"):
            head["glider"] = value(line)
        elif line.startswith("HFGID"):
            head["reg"] = value(line).upper()
        elif line[:1] == "B" and len(line) >= 35:
            try:
                t = int(line[1:3]) * 3600 + int(line[3:5]) * 60 + int(line[5:7]) + day
                la = (int(line[7:9]) + int(line[9:14]) / 60000) * (-1 if line[14] == "S" else 1)
                lo = (int(line[15:18]) + int(line[18:23]) / 60000) * (-1 if line[23] == "W" else 1)
                p, g = int(line[25:30]), int(line[30:35])
            except ValueError:
                continue
            if (la == 0 and lo == 0) or abs(la) > 90 or abs(lo) > 180:
                continue
            if last is not None and t < last - 43200:  # lot przez północ UTC
                day += 86400
                t += 86400
            if last is not None and t <= last:
                continue
            last = t
            pts.append((t, la, lo, p, g))
    return head, np.array(pts, dtype=float).reshape(-1, 5)


def _rejected(head, why, **kw):
    return dict(ok=False, why=why, h=head, **kw)


def analyze(raw, release=None):
    """Pełna analiza. release: ręcznie wskazany czas wyczepienia (s UTC) zamiast wykrytego."""
    head, P = parse(raw)
    n = len(P)
    if n < 10:
        return _rejected(head, "za mało punktów GPS")
    if not head["date"]:
        return _rejected(head, "brak daty lotu w pliku")
    t, la, lo = P[:, 0], P[:, 1], P[:, 2]
    pressure = np.count_nonzero(P[:, 3]) > n / 2
    alt = P[:, 3] if pressure else P[:, 4]
    idx = np.arange(n)

    def fwd(dt):
        return np.minimum(np.searchsorted(t, t + dt, "left"), n - 1)

    def back(dt):
        return np.maximum(np.searchsorted(t, t - dt, "right") - 1, 0)

    step = hav(la[:-1], lo[:-1], la[1:], lo[1:])
    d = np.concatenate([[0], np.cumsum(step)])
    a4, b4 = back(4), fwd(4)
    span = np.maximum(t[b4] - t[a4], 1)
    v, w = (d[b4] - d[a4]) / span, (alt[b4] - alt[a4]) / span
    rng, vmax = float(alt.max() - alt.min()), float(v.max() * 3.6)
    fast, moving = np.flatnonzero(v > 17), np.flatnonzero(v >= 12)
    if not len(fast) or rng < 60 or t[moving[-1]] - t[fast[0]] < 90:
        return _rejected(head, "kołowanie lub holowanie po ziemi", vmax=vmax)
    i0, i1 = int(fast[0]), int(moving[-1])

    # krążenie: suma zmian kursu w oknie 24 s
    b = bearing(la[:-1], lo[:-1], la[1:], lo[1:])
    turn = np.zeros(n)
    turn[1:-1] = (b[1:] - b[:-1] + 540) % 360 - 180
    cs = np.concatenate([[0], np.cumsum(turn)])
    s24 = cs[fwd(12) + 1] - cs[back(12)]
    circ = (np.abs(s24) > 150) & (idx > i0) & (idx < i1)

    if release is not None:
        rel = int(min(max(np.searchsorted(t, release), i0), i1 - 1))
    else:
        rel = _find_release(t, alt, d, circ, i0, i1, fwd)
    k45 = int(fwd(45)[i0])
    climb45 = float(alt[k45] - alt[i0])

    segs, s, last = [], None, None
    for i in range(rel, i1 + 1):
        if circ[i]:
            if s is None:
                s = i
            last = i
        elif s is not None and t[i] - t[last] > 15:
            if t[last] - t[s] >= 45:
                segs.append((s, last))
            s = None
    if s is not None and t[last] - t[s] >= 45:
        segs.append((s, last))

    thermals, bands = [], {}
    for x, y in segs:
        dt, gain, tot = t[y] - t[x], alt[y] - alt[x], turn[x:y + 1].sum()
        thermals.append(dict(
            t0=t[x], t1=t[y], a0=alt[x], a1=alt[y], gain=gain, avg=gain / dt, dir="prawo" if tot > 0 else "lewo",
            turns=abs(tot) / 360, la=la[x:y + 1].mean(), lo=lo[x:y + 1].mean(),
            drift=float(hav(la[x], lo[x], la[y], lo[y]) / dt), **{"from": float(bearing(la[y], lo[y], la[x], lo[x]) % 360)}))
        if gain > 50:
            for i in range(x + 1, y + 1):
                o = bands.setdefault(int((alt[i] - alt[i0]) // BAND * BAND), [0.0, 0.0])
                o[0] += alt[i] - alt[i - 1]
                o[1] += t[i] - t[i - 1]

    glides, prev = [], rel
    for x, y in segs + [(i1, i1)]:
        dt = t[x] - t[prev]
        if dt >= 60:
            dist, loss = float(hav(la[prev], lo[prev], la[x], lo[x])), alt[prev] - alt[x]
            if dist > 1500:
                glides.append(dict(t0=t[prev], t1=t[x], d=dist, loss=loss, v=dist / dt, ld=dist / loss if loss > 20 else None))
        prev = y

    good = [k for k in thermals if k["gain"] > 50]
    long_ = [k for k in good if k["t1"] - k["t0"] >= 120]
    wind = None
    if long_:
        wt = sum(k["t1"] - k["t0"] for k in long_)
        wx = sum(math.sin(math.radians(k["from"])) * k["drift"] * (k["t1"] - k["t0"]) for k in long_)
        wy = sum(math.cos(math.radians(k["from"])) * k["drift"] * (k["t1"] - k["t0"]) for k in long_)
        wind = {"v": math.hypot(wx, wy) / wt * 3.6, "from": math.degrees(math.atan2(wx, wy)) % 360, "n": len(long_)}

    gsum, gtime = sum(k["gain"] for k in good), sum(k["t1"] - k["t0"] for k in good)
    free = max(t[i1] - t[rel], 1)
    keep, lt = [], -9.0
    for i in range(i0, i1 + 1):
        if t[i] - lt >= 2 or i in (i1, rel):
            keep.append(i)
            lt = t[i]
    track = [[int(t[i]), round(la[i], 5), round(lo[i], 5), int(alt[i]), round(float(w[i]), 1), round(float(v[i]) * 3.6)] for i in keep]
    every = max(1, len(track) // 160)
    out = dict(
        ok=True, h=head, vmax=vmax, pressure=bool(pressure), t0=t[i0], t1=t[i1], start=alt[i0], rel=t[rel], relH=alt[rel] - alt[i0],
        launch="wyciągarka" if climb45 > 220 else "hol za samolotem", maxH=alt.max() - alt[i0], la=la[i0], lo=lo[i0],
        thermals=thermals, glides=glides, wind=wind, bands={str(k): x for k, x in bands.items()},
        sum=dict(free=free, circ=sum(k["t1"] - k["t0"] for k in thermals) / free, gain=gsum, avg=gsum / gtime if gtime else None,
                 best=max((k["avg"] for k in good), default=None), good=len(good), far=float(hav(la[i0], lo[i0], la, lo).max())),
        xc=_xc(t, la, lo, alt, rel, i1), profile=[[p[0], int(p[3] - alt[i0])] for p in track[::every] + [track[-1]]])
    out = _plain(out)
    out["track"] = track
    return out


def _find_release(t, alt, d, circ, i0, i1, fwd):
    f14, f40, f75 = fwd(14), fwd(40), fwd(75)
    for i in range(i0, i1):
        if alt[i] - alt[i0] < 150:
            continue
        # hol też bywa spiralą, ale leci szybciej niż szybowiec w kominie
        if circ[i] and circ[f14[i]] and (d[f40[i]] - d[i]) / max(t[f40[i]] - t[i], 1) < 28:
            return i
        if (alt[f14[i]] - alt[i]) / max(t[f14[i]] - t[i], 1) < 0.3:
            # samo osłabienie nie wystarczy: hol potrafi na chwilę zwolnić i wznosić dalej
            e = f75[i]
            if circ[i:e + 1].any() or (alt[e] - alt[i]) / max(t[e] - t[i], 1) < 0.5:
                return i
    return i0


def _xc(t, la, lo, alt, rel, i1):
    """Trasa przez 5 punktów zwrotnych, trójkąt FAI i dolot-powrót; start najwyżej 1000 m nad metą."""
    c = np.arange(rel, i1 + 1, max(1, math.ceil((i1 - rel) / 220)))
    m = len(c)
    D = hav(la[c][:, None], lo[c][:, None], la[c][None], lo[c][None])
    U = np.where(np.arange(m)[:, None] <= np.arange(m)[None], D, -np.inf)

    def layers(a):
        f = np.full(m, -np.inf)
        f[a] = 0
        out = [f]
        for _ in range(6):
            f = (f[:, None] + U).max(axis=0)
            out.append(f)
        return out

    best, ba, be = 0.0, 0, 0
    for a in range(m):
        f = np.where(alt[c[a]] - alt[c] <= 1000, layers(a)[-1], -np.inf)
        e = int(f.argmax())
        if f[e] > best:
            best, ba, be = float(f[e]), a, e
    path = [be]
    if best:
        L = layers(ba)
        for k in range(5, -1, -1):
            path.append(int((L[k] + U[:, path[-1]]).argmax()))
    path = path[::-1]

    # zamknięcie do 1 km na gęstych punktach: dla każdego startu najpóźniejsza możliwa meta
    q = np.arange(rel, i1 + 1, max(1, math.ceil((i1 - rel) / 1600)))
    kx = math.cos(math.radians(la[q[0]])) * 111195
    qx, qy, qa, qt = lo[q] * kx, la[q] * 111195, alt[q], t[q]
    end = np.full(len(q), -1.0)
    for i in range(len(q) - 1):
        hit = np.flatnonzero(((qx[i + 1:] - qx[i]) ** 2 + (qy[i + 1:] - qy[i]) ** 2 <= 1e6) & (qa[i] - qa[i + 1:] <= 1000))
        if len(hit):
            end[i] = qt[i + 1 + hit[-1]]
    reach = np.maximum.accumulate(end)
    zi = np.arange(0, m, max(1, math.ceil(m / 120)))
    z, Z = c[zi], D[np.ix_(zi, zi)]
    till = reach[np.searchsorted(qt, t[z], "right") - 1]
    fai, fp = 0.0, None
    for a in range(len(z)):
        hi_e = int(np.searchsorted(t[z], till[a], "right"))
        for b in range(a + 1, hi_e - 1):
            x, y, zz = Z[a, b], Z[b, b + 1:hi_e], Z[a, b + 1:hi_e]
            T = x + y + zz
            lo_, hi = np.minimum(np.minimum(x, y), zz), np.maximum(np.maximum(x, y), zz)
            T = np.where((lo_ >= .28 * T) | ((T >= 5e5) & (lo_ >= .25 * T) & (hi <= .45 * T)), T, 0)
            k = int(T.argmax())
            if T[k] > fai:
                fai, fp = float(T[k]), [z[a], z[b], z[b + 1 + k]]
    oar, op = 0.0, None
    for i in range(0, len(q), 2):
        if end[i] > 0:
            o = c[(t[c] > qt[i]) & (t[c] < end[i])]
            if len(o):
                dd = 2 * hav(la[q[i]], lo[q[i]], la[o], lo[o])
                k = int(dd.argmax())
                if dd[k] > oar:
                    oar, op = float(dd[k]), [q[i], o[k]]

    def pt(i):
        return [round(la[i], 5), round(lo[i], 5), t[i]]

    return dict(d=best, p=[pt(c[i]) for i in path], fai={"d": fai, "p": [pt(i) for i in fp]} if fp else None,
                oar={"d": oar, "p": [pt(i) for i in op]} if op else None, raw=best / 1000 + max(fai * .3, oar * .2) / 1000)


def _plain(o):
    """numpy -> zwykłe typy, liczby zaokrąglone do zapisu w JSON."""
    if isinstance(o, dict):
        return {k: (round(float(x), 5) if k in ("la", "lo") else _plain(x)) for k, x in o.items()}
    if isinstance(o, (list, tuple)):
        return [_plain(x) for x in o]
    if isinstance(o, (np.floating, float)):
        o = float(o)
        return int(o) if o.is_integer() else round(o, 5)
    return int(o) if isinstance(o, np.integer) else o
