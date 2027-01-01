import unittest
from datetime import date, timedelta
from unittest import mock

import httpx

from tests import test_app  # noqa: F401  ustawia środowisko przed importem aplikacji
from app import forecast
from fastapi.testclient import TestClient
from app.main import app


def raw(day="2026-06-06", t=24., td=10., lapse=.0098, heat=-200., rain=0., days=1):
    """Dzień z warstwą wymieszaną do ok. 1500 m i inwersją powyżej."""
    H = {k: [] for k in forecast.FIELDS}
    H["time"] = []
    for n in range(days):
        for h in range(24):
            H["time"].append(f"{date.fromisoformat(day) + timedelta(days=n)}T{h:02d}:00")
            for k in forecast.FIELDS:
                H[k].append(10)
            i = len(H["time"]) - 1
            H["temperature_2m"][i], H["dew_point_2m"][i], H["surface_pressure"][i], H["precipitation"][i] = t, td, 1000., rain
            H["sensible_heat_flux"][i] = heat if 6 <= h <= 16 else 20.
            H["latent_heat_flux"][i] = -150.
            for p in forecast.LEVELS:
                z = (1013 - p) * 8.6
                H[f"geopotential_height_{p}hPa"][i] = z + 141
                H[f"temperature_{p}hPa"][i] = t - lapse * z + (6 if z > 1500 else 0)
                H[f"relative_humidity_{p}hPa"][i] = 50
    return {"elevation": 141., "hourly": H}


class Formulas(unittest.TestCase):
    def test_top_stops_at_inversion(self):
        d = forecast.build_days(raw(), "icon_d2")[0]
        noon = next(h for h in d["hours"] if h["h"] == 12)
        self.assertTrue(d["flyable"])
        self.assertTrue(1200 < noon["zi"] < 1900, noon["zi"])
        self.assertEqual(noon["base"], 1750)
        self.assertTrue(1.2 < noon["climb"] < 2.2)
        self.assertTrue(1300 < noon["top"] < 1700)

    def test_tuned_coefficients(self):
        c, top = forecast.climb_and_top(1.94, 1628, 1600, 12)
        self.assertAlmostEqual(c, 1.59, delta=.02)
        self.assertEqual(round(top), 1567)
        self.assertAlmostEqual(c - forecast.climb_and_top(1.94, 1628, 1600, 10)[0], .15)
        self.assertLessEqual(forecast.climb_and_top(1.5, 600, 2000, 12)[1], 750)

    def test_outside_tuned_range(self):
        self.assertIsNone(forecast.climb_and_top(.5, 1500, 1500, 12))
        self.assertIsNone(forecast.climb_and_top(2, 300, 1500, 12))

    def test_cumulus(self):
        self.assertAlmostEqual(forecast.cumulus_chance(0, 1.7), .5, delta=.01)
        self.assertGreater(forecast.cumulus_chance(500, 2), .85)
        self.assertLess(forecast.cumulus_chance(-800, 2), .06)
        self.assertLess(forecast.cumulus_chance(0, .2), .2)

    def test_no_heating_and_rain(self):
        d = forecast.build_days(raw(heat=30.), "icon_d2")[0]
        self.assertFalse(d["flyable"])
        self.assertTrue(all(h["climb"] is None for h in d["hours"]))
        d = forecast.build_days(raw(rain=1.), "icon_d2")[0]
        self.assertFalse(d["flyable"])
        self.assertTrue(all(h["top"] is None for h in d["hours"]))

    def test_missing_profile_is_not_a_weak_day(self):
        r = raw()
        for p in forecast.LEVELS:
            r["hourly"][f"temperature_{p}hPa"] = [None] * 24
        self.assertEqual(forecast.build_days(r, "icon_d2"), [])


class ForecastApi(unittest.TestCase):
    def setUp(self):
        forecast._cache.clear()
        self.c = TestClient(app)

    def get(self, fn, url="/api/forecast"):
        with mock.patch.object(httpx, "get", fn):
            return self.c.get(url)

    def answer(self, calls, first=date.today().isoformat(), **short):
        def fn(url, params, timeout):
            calls.append((url, params))
            model = params["models"]
            if short.get(model) == "fail":
                raise httpx.ConnectError("brak sieci")
            return httpx.Response(200, json=raw(day=params.get("start_date", first), days=short.get(model, 1)), request=httpx.Request("GET", url))
        return fn

    def test_d2_first_then_eu_and_cache(self):
        calls = []
        fn = self.answer(calls, icon_d2=2, icon_eu=4)
        r = self.get(fn).json()
        self.assertEqual([d["model"] for d in r["days"]], ["icon_d2", "icon_d2", "icon_eu", "icon_eu"])
        self.get(fn)
        self.assertEqual(len(calls), 2)
        self.assertEqual({(p["latitude"], p["longitude"]) for _, p in calls}, {(51.70, 17.85)})

    def test_yesterday_is_dropped(self):
        y = (date.today() - timedelta(days=1)).isoformat()
        r = self.get(self.answer([], first=y, icon_d2=2, icon_eu=3)).json()
        self.assertEqual(r["days"][0]["date"], date.today().isoformat())
        self.assertEqual(len(r["days"]), 2)

    def test_one_model_down(self):
        r = self.get(self.answer([], icon_d2="fail", icon_eu=3))
        self.assertEqual([d["model"] for d in r.json()["days"]], ["icon_eu"] * 3)

    def test_all_down(self):
        down = self.answer([], icon_d2="fail", icon_eu="fail")
        r = self.get(down)
        self.assertEqual(r.status_code, 503)
        self.assertIn("nie odpowiada", r.json()["detail"])
        self.get(self.answer([]))
        forecast._cache[""]["until"] = 0
        r = self.get(down)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["stale"])

    def test_past_day(self):
        calls = []
        r = self.get(self.answer(calls), "/api/forecast?day=2026-06-06")
        self.assertEqual(r.json()["days"][0]["date"], "2026-06-06")
        self.assertEqual(calls[0][0], forecast.PAST)
        for bad in ("2023-05-03", date.today().isoformat()):
            self.assertEqual(self.get(self.answer([]), "/api/forecast?day=" + bad).status_code, 400)
        self.assertEqual(self.c.get("/api/forecast?day=zle").status_code, 422)

    def test_disabled(self):
        with mock.patch.object(forecast, "ENABLED", False):
            self.assertEqual(self.c.get("/api/forecast").status_code, 404)


if __name__ == "__main__":
    unittest.main()
