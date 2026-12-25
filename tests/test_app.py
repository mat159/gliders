import io
import os
import tempfile
import unittest
import zipfile

TMP = tempfile.mkdtemp()
os.environ.update(DATA_DIR=TMP, TERRAIN_ENABLED="0", WATCH_DIR=os.path.join(TMP, "watch"), WATCH_INTERVAL="0", AUTH_USER="", AUTH_PASS="")

from fastapi.testclient import TestClient  # noqa: E402

from app import db, igc, importer, main, region, watcher  # noqa: E402
from tests.sample import flight, ground  # noqa: E402


class Analysis(unittest.TestCase):
    def test_phases(self):
        r = igc.analyze(flight())
        self.assertTrue(r["ok"])
        self.assertEqual(r["h"]["date"], "2026-07-01")
        self.assertAlmostEqual(r["relH"], 600, delta=35)
        self.assertEqual(r["launch"], "hol za samolotem")
        self.assertEqual(len(r["thermals"]), 1)
        k = r["thermals"][0]
        self.assertEqual(k["dir"], "lewo")
        self.assertAlmostEqual(k["avg"], 2.0, delta=.15)
        self.assertAlmostEqual(k["turns"], 12, delta=1.5)

    def test_wind_from_west(self):
        w = igc.analyze(flight())["wind"]
        self.assertAlmostEqual(w["from"], 270, delta=8)
        self.assertAlmostEqual(w["v"], 14.4, delta=1.5)

    def test_right_turn(self):
        self.assertEqual(igc.analyze(flight(turn=1))["thermals"][0]["dir"], "prawo")

    def test_dip_during_tow_is_not_release(self):
        self.assertAlmostEqual(igc.analyze(flight(tow_dip=True))["relH"], 600, delta=35)

    def test_manual_release(self):
        r = igc.analyze(flight(), release=36100)
        self.assertEqual(r["rel"], 36100)

    def test_out_and_return(self):
        x = igc.analyze(flight())["xc"]
        self.assertGreater(x["d"], 25000)
        self.assertGreater(x["oar"]["d"], 8000)
        self.assertEqual(len(x["p"]), 7)

    def test_midnight(self):
        r = igc.analyze(flight(start=86000))
        self.assertGreater(r["t1"], 86400)
        self.assertEqual(r["sum"]["good"], 1)

    def test_rejects(self):
        self.assertIn("kołowanie", igc.analyze(ground())["why"])
        self.assertFalse(igc.analyze(b"to nie jest IGC")["ok"])
        self.assertFalse(igc.analyze(b"\x00\xff\xfe" * 500)["ok"])

    def test_dates(self):
        self.assertEqual(igc._date("HFDTEDATE:130826,01"), "2026-08-13")
        self.assertIsNone(igc._date("HFDTE009926"))


class Region(unittest.TestCase):
    def test_snap(self):
        b = region.snap(51.587, 17.662, 51.791, 18.096)
        self.assertEqual(b, (51.4, 17.6, 52.0, 18.2))
        self.assertTrue(region.KEY.match(region.key_of(b)))
        self.assertTrue(region.KEY.match(region.key_of(region.snap(-33.5, -70.9, -33.1, -70.2))))


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(main.app)
        cls.c = cls.ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def setUp(self):
        with db.conn() as c:
            for t in ("flights", "places", "imports"):
                c.execute(f"DELETE FROM {t}")

    def up(self, raw, name="lot.igc"):
        r = self.c.post("/api/upload", files={"files": (name, raw)})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_upload_and_duplicates(self):
        self.assertEqual(self.up(flight())[0]["result"], "ok")
        self.assertEqual(self.up(flight())[0]["result"], "dup")
        self.assertEqual(self.up(flight(start=36040))[0]["result"], "dup")  # drugi rejestrator
        self.assertEqual(self.up(flight(start=46000))[0]["result"], "ok")
        self.assertEqual(self.up(ground())[0]["result"], "skip")
        self.assertEqual(len(self.c.get("/api/flights").json()["flights"]), 2)
        self.assertEqual(len(self.c.get("/api/imports").json()), 5)

    def test_zip(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("a/1.igc", flight())
            z.writestr("a/2.IGC", flight(date="020726"))
            z.writestr("czytaj.txt", "nic")
        self.assertEqual([r["result"] for r in self.up(b.getvalue(), "loty.zip")], ["ok", "ok"])
        self.assertEqual(self.up(b"PK zepsute", "x.zip")[0]["result"], "fail")

    def test_other_pilot(self):
        self.up(flight(pilot="Łukasz Próbny"))
        self.up(flight(date="020726", pilot="Lukasz Prbny"))  # rejestrator zgubił polskie litery
        self.up(flight(date="030726", pilot="Anna Inna"))
        f = self.c.get("/api/flights").json()["flights"]
        self.assertEqual([x["mine"] for x in f], [True, True, False])
        self.c.patch(f"/api/flights/{f[2]['id']}", json={"mine": True})
        self.up(flight(date="040726", pilot="Anna Inna"))
        self.assertTrue(self.c.get("/api/flights").json()["flights"][3]["mine"])

    def test_edit_and_trash(self):
        fid = self.up(flight(), "Mój lot ąę.igc")[0]["id"]
        d = self.c.patch(f"/api/flights/{fid}", json={"release": 36200, "notes": " wiatr ", "place": "Testowo"}).json()
        self.assertEqual((d["rel"], d["manual"], d["notes"], d["place"]), (36200, True, "wiatr", "Testowo"))
        self.assertFalse(self.c.patch(f"/api/flights/{fid}", json={"auto_release": True}).json()["manual"])
        self.assertEqual(self.c.patch(f"/api/flights/{fid}", json={"release": 5}).status_code, 400)
        r = self.c.get(f"/api/flights/{fid}/igc")
        self.assertEqual(r.content, flight())
        self.assertEqual(self.c.delete(f"/api/trash/{fid}").status_code, 404)  # najpierw kosz
        self.c.delete(f"/api/flights/{fid}")
        self.assertIn("koszu", self.up(flight())[0]["detail"])
        self.c.post(f"/api/trash/{fid}/restore")
        self.assertEqual(len(self.c.get("/api/flights").json()["flights"]), 1)
        self.c.delete(f"/api/flights/{fid}")
        self.assertEqual(self.c.delete(f"/api/trash/{fid}").status_code, 200)
        self.assertEqual(self.c.get(f"/api/flights/{fid}").status_code, 404)

    def test_place_shared_by_airfield(self):
        a = self.up(flight())[0]["id"]
        self.c.patch(f"/api/flights/{a}", json={"place": "Testowo"})
        self.up(flight(date="050726"))
        self.assertEqual({f["place"] for f in self.c.get("/api/flights").json()["flights"]}, {"Testowo"})

    def test_upgrade_keeps_manual_release(self):
        fid = self.up(flight())[0]["id"]
        self.c.patch(f"/api/flights/{fid}", json={"release": 36200})
        with db.conn() as c:
            c.execute("UPDATE flights SET version=0, summary='{}'")
        importer.upgrade()
        self.assertEqual(self.c.get(f"/api/flights/{fid}").json()["rel"], 36200)

    def test_region_without_network_and_bad_paths(self):
        r = self.c.get("/api/region", params=dict(s=51.6, w=17.6, n=51.8, e=18)).json()
        self.assertFalse(r["terrain"])
        self.assertEqual(self.c.get("/api/region", params=dict(s=0, w=0, n=60, e=60)).status_code, 400)
        self.assertEqual(self.c.get("/api/region/..%2F..%2Fetc/sat.jpg").status_code, 404)

    def test_backup(self):
        self.up(flight())
        self.assertTrue(self.c.get("/api/backup").content.startswith(b"SQLite format 3"))

    def test_auth(self):
        main.AUTH_USER, main.AUTH_PASS = "pilot", "tajne"
        try:
            self.assertEqual(self.c.get("/api/flights").status_code, 401)
            self.assertEqual(self.c.get("/healthz").status_code, 200)
            self.assertEqual(self.c.get("/api/flights", auth=("pilot", "tajne")).status_code, 200)
            self.assertEqual(self.c.get("/api/flights", auth=("pilot", "nie")).status_code, 401)
        finally:
            main.AUTH_USER = main.AUTH_PASS = ""

    def test_watch_folder(self):
        os.makedirs(watcher.WATCH_DIR, exist_ok=True)
        p = watcher.WATCH_DIR / "nowy.igc"
        p.write_bytes(flight())
        self.assertEqual(watcher.scan(), 0)  # plik jest za świeży
        os.utime(p, (1, 1))
        self.assertEqual(watcher.scan(), 1)
        self.assertTrue((watcher.WATCH_DIR / "imported" / "nowy.igc").exists())


if __name__ == "__main__":
    unittest.main()
