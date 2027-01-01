"""Prognoza termiki dla Michałkowa (EPOM) z modeli ICON przez Open-Meteo.

Wzory na siłę i pułap dostrojone na ok. 4 tys. lotów z zawodów w Michałkowie i Lesznie (Soaring Spot, 2024-2026),
szansa na cumulusy na obserwacjach chmur IMGW-PIB. Poza tym rejonem nie były sprawdzane.
"""
import logging
import math
import os
import threading
import time
from datetime import date, timedelta

import httpx

log = logging.getLogger(__name__)
ENABLED = os.environ.get("FORECAST_ENABLED", "1") != "0"
PLACE = {"name": "Michałków (EPOM)", "la": 51.70, "lo": 17.85}
LIVE = "https://api.open-meteo.com/v1/forecast"
PAST = "https://historical-forecast-api.open-meteo.com/v1/forecast"
FIRST_DAY = date(2024, 1, 1)  # wcześniej archiwum nie ma profilu pionowego
TTL, RETRY, DAYS = 3600, 120, 6
HOURS = range(5, 19)  # UTC
MIDDAY = range(11, 14)  # UTC; na tych godzinach strojony jest próg dnia lotnego
LEVELS = (1000, 975, 950, 925, 900, 850, 800, 700, 600)
FIELDS = ["temperature_2m", "dew_point_2m", "surface_pressure", "sensible_heat_flux", "latent_heat_flux", "cloud_cover_low",
          "cloud_cover_mid", "cloud_cover_high", "precipitation", "wind_speed_10m", "wind_direction_10m", "wind_gusts_10m",
          "wind_speed_900hPa", "wind_direction_900hPa"] + [
    f"{v}_{p}hPa" for p in LEVELS for v in ("temperature", "geopotential_height", "relative_humidity")]
# różnica wobec zawodnika: m/s, m. Poziom klubowy to założenie, na razie zgodne z kilkunastoma własnymi kominami
PILOTS = {"klub": {"climb": -.3, "top": -110}, "zawodnik": {"climb": 0, "top": 0}}
_cache, _lock = {}, threading.Lock()


def _theta_v(t, td, p):
    e = 6.112 * math.exp(17.67 * td / (td + 243.5))
    return (t + 273.15) * (1000 / p) ** .2857 * (1 + .61 * .622 * e / (p - .378 * e))


def _dew(t, rh):
    a = math.log(max(rh, 1) / 100) + 17.67 * t / (t + 243.5)
    return 243.5 * a / (17.67 - a)


def thermal_top(ps, t, td, levels, excess=0.):
    """Wysokość nad ziemią, na której powietrze unoszone z ziemi traci wypór. levels: (hPa, m, temperatura, punkt rosy)."""
    parcel, z0, th0 = _theta_v(t, td, ps) + excess, 0, None
    for p, z, tl, tdl in levels:
        if z < 30:
            continue
        th = _theta_v(tl, tdl, p)
        if th > parcel:
            if th0 is None:
                return min(z, 50)
            return z0 + (z - z0) * (parcel - th0) / (th - th0) if th > th0 else z
        z0, th0 = z, th
    return z0


def w_star(sensible, latent, zi, t):
    """Skala prędkości konwekcji. Strumienie w konwencji ICON: ujemne oznaczają ogrzewanie powietrza."""
    heat = max(0, -sensible) + .07 * max(0, -latent)
    return (9.81 / (t + 273.15) * max(zi, 1) * heat / (1.18 * 1005)) ** (1 / 3)


def cumulus_chance(margin, ws):
    """margin: o ile metrów termika (z nadwyżką 0,5 K) sięga ponad podstawę cumulusów; ws: W*. Największe wartości z 3 godzin."""
    return 1 / (1 + math.exp(1.8 - 3.98 * margin / 1000 - 1.07 * ws))


def spread_chance(low):
    return .05 if low < 20 else .13 if low < 50 else .29 if low < 80 else .5


def climb_and_top(ws, zi, base, hour):
    """Średnie wznoszenie (m/s) i pułap (m nad ziemią) zawodnika albo None poza zakresem, na którym strojono wzory."""
    depth = min(zi, base)
    if ws < .9 or depth < 500:
        return None
    return .66 + .48 * ws - (.15 if hour < 11 else 0), min(725 + .526 * depth, 1.25 * depth)


def _hour(h, i, elevation):
    g = lambda k: h[k][i]
    try:
        ps, t, td = g("surface_pressure"), g("temperature_2m"), g("dew_point_2m")
        levels = [(p, g(f"geopotential_height_{p}hPa") - elevation, g(f"temperature_{p}hPa"),
                   _dew(g(f"temperature_{p}hPa"), g(f"relative_humidity_{p}hPa")))
                  for p in LEVELS if p <= ps - 3 and None not in (g(f"geopotential_height_{p}hPa"), g(f"temperature_{p}hPa"), g(f"relative_humidity_{p}hPa"))]
        if len(levels) < 4:
            return None
        zi = thermal_top(ps, t, td, levels)
        return {"zi": zi, "zi5": thermal_top(ps, t, td, levels, .5), "base": 125 * (t - td), "ws": w_star(g("sensible_heat_flux"), g("latent_heat_flux"), zi, t),
                "t": t, "rain": g("precipitation") or 0, "low": g("cloud_cover_low"), "mid": g("cloud_cover_mid"), "high": g("cloud_cover_high"),
                "wind": [g("wind_speed_10m"), g("wind_direction_10m"), g("wind_gusts_10m")], "aloft": [g("wind_speed_900hPa"), g("wind_direction_900hPa")]}
    except TypeError:  # brak którejś wartości w modelu
        return None


def build_days(raw, model):
    """Odpowiedź Open-Meteo -> lista dni z godzinami. Dni bez kompletu godzin są pomijane."""
    h, rows, out = raw["hourly"], {}, []
    for i, stamp in enumerate(h["time"]):
        if int(stamp[11:13]) in HOURS or int(stamp[11:13]) + 2 in HOURS:
            rows.setdefault(stamp[:10], {})[int(stamp[11:13])] = _hour(h, i, raw["elevation"])
    for day, R in rows.items():
        if any(R.get(k) is None for k in HOURS):
            continue
        hours = []
        for k in HOURS:
            r, near = R[k], [R[j] for j in (k - 2, k - 1, k) if R.get(j)]
            ct = climb_and_top(r["ws"], r["zi"], r["base"], k) if r["rain"] <= .5 else None
            cu = cumulus_chance(max(n["zi5"] - n["base"] for n in near), max(n["ws"] for n in near)) if r["base"] > 0 else 0
            hours.append({"h": k, "climb": ct and round(ct[0], 2), "top": ct and round(ct[1]), "base": round(max(0, r["base"])), "zi": round(r["zi"]), "ws": round(r["ws"], 2),
                          "cu": round(cu, 2), "spread": spread_chance(r["low"] or 0), "t": r["t"], "rain": r["rain"],
                          "low": r["low"], "mid": r["mid"], "high": r["high"], "wind": r["wind"], "aloft": r["aloft"]})
        mid = [R[k] for k in MIDDAY]
        flyable = sum(min(r["zi"], r["base"]) for r in mid) / len(mid) >= 900 and sum(r["rain"] for r in mid) <= .5 and any(x["climb"] is not None for x in hours)
        out.append({"date": day, "model": model, "flyable": flyable, "hours": hours})
    return out


def _fetch(url, model, **params):
    r = httpx.get(url, timeout=25, params={"latitude": PLACE["la"], "longitude": PLACE["lo"], "models": model, "timezone": "UTC", "hourly": ",".join(FIELDS), **params})
    r.raise_for_status()
    return build_days(r.json(), model)


def _live():
    """ICON-D2 tak daleko, jak sięga, dalej ICON-EU. Awaria jednego modelu nie zabiera drugiego."""
    days, err = {}, None
    for model in ("icon_eu", "icon_d2"):
        try:
            days.update({d["date"]: d for d in _fetch(LIVE, model, forecast_days=DAYS)})
        except (httpx.HTTPError, KeyError, ValueError) as e:
            log.warning("Prognoza %s: %s", model, type(e).__name__)
            err = e
    if not days:
        raise err or ValueError("brak danych")
    today = date.today().isoformat()  # doba w modelu liczy się od północy UTC, więc nocą pierwszy dzień bywa wczorajszy
    return [days[k] for k in sorted(days) if k >= today], err is None


def load(day=None):
    """Prognoza bieżąca albo archiwalna dla podanego dnia. Przy awarii źródła oddaje ostatnią pobraną."""
    key = day.isoformat() if day else ""
    with _lock:
        old, now = _cache.get(key), time.time()
        if old and now < old["until"]:
            return old["data"]
        try:
            if day:
                days, whole = _fetch(PAST, "icon_d2", start_date=key, end_date=key), True
            else:
                days, whole = _live()
        except (httpx.HTTPError, KeyError, ValueError) as e:
            log.warning("Prognoza: %s", type(e).__name__)
            if not old:
                raise RuntimeError("Źródło prognozy nie odpowiada. Spróbuj za kilka minut.") from e
            old["until"], old["data"] = now + RETRY, dict(old["data"], stale=True)
            return old["data"]
        data = {"place": PLACE, "pilots": PILOTS, "updated": int(now), "stale": False, "days": days}
        if len(_cache) > 40:
            _cache.clear()
        _cache[key] = {"data": data, "until": now + (7 * 86400 if day else TTL if whole else RETRY)}
        return data


def valid_past(day):
    return FIRST_DAY <= day <= date.today() - timedelta(days=1)
