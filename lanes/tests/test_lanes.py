"""Tests for the NANU and D-RAP lanes, on messages and a grid saved from the live sources on 6 Dec 2026.

Run from the fieldcast folder:  python -m unittest discover -s lanes/tests
"""
import datetime as dt
import glob
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import drap  # noqa: E402
import nanu  # noqa: E402

FIX = os.path.join(HERE, "fixtures")
UTC = dt.timezone.utc


def read(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as fh:
        return fh.read()


def msgs():
    return [nanu.parse_message(read(os.path.basename(p))) for p in sorted(glob.glob(os.path.join(FIX, "nanu.*.txt")))]


class NanuParse(unittest.TestCase):
    def test_index(self):
        rows = nanu.parse_index(read("index2026.html"))
        self.assertEqual(len(rows), 106)
        last = rows[-1]
        self.assertEqual((last["number"], last["type"]), ("2026106", "FCSTSUMM"))
        self.assertEqual(last["url"], "https://celestrak.org/GPS/NANU/2026/nanu.2026106.txt")
        self.assertFalse(any(r["bad"] for r in rows))

    def test_forecast_fields(self):
        m = nanu.parse_message(read("nanu.2026105.txt"))
        self.assertEqual(m["type"], "FCSTDV")
        self.assertEqual((m["svn"], m["prn"]), ("67", "6"))
        self.assertEqual(m["start"], "2026-12-03T16:00:00Z")
        self.assertEqual(m["stop"], "2026-12-04T04:00:00Z")
        self.assertEqual(m["issued"], "2026-11-25T16:57:00Z")
        self.assertIsNone(m["reference"])

    def test_ufn_has_no_stop(self):
        m = nanu.parse_message(read("nanu.2026103.txt"))
        self.assertEqual(m["type"], "UNUSUFN")
        self.assertIsNone(m["stop"])
        self.assertEqual(m["start"], "2026-11-22T09:37:00Z")

    def test_general_message(self):
        m = nanu.parse_message(read("nanu.2026079.txt"))
        self.assertEqual((m["number"], m["type"]), ("2026079", "GENERAL"))
        self.assertIn("NTS-3", m["text"])

    def test_midnight_2400(self):
        self.assertEqual(nanu._when("03 DEC 2026", "2400"), dt.datetime(2026, 12, 4, tzinfo=UTC))


class NanuClassify(unittest.TestCase):
    def test_now_6_dec(self):
        out = nanu.classify(msgs(), dt.datetime(2026, 12, 6, 7, 0, tzinfo=UTC))
        # 2026103 (UFN) closed by 2026104; 2026105 (FCSTDV) closed by 2026106 summary, which ended 4 Dec.
        self.assertEqual([r["number"] for r in out["recent"]], ["2026106"])
        # 2026053 extends 2026052 (which reschedules 2026050) until further notice and nothing in the fixtures closes
        # it, so on these fixtures alone it reads as in force.
        self.assertEqual([r["number"] for r in out["active"]], ["2026053"])
        self.assertEqual(out["scheduled"], [])

    def test_during_maintenance(self):
        only = [m for m in msgs() if m["number"] == "2026105"]
        out = nanu.classify(only, dt.datetime(2026, 12, 3, 20, 0, tzinfo=UTC))
        self.assertEqual([r["number"] for r in out["active"]], ["2026105"])
        out = nanu.classify(only, dt.datetime(2026, 12, 1, tzinfo=UTC))
        self.assertEqual([r["number"] for r in out["scheduled"]], ["2026105"])

    def test_ufn_before_close(self):
        only = [m for m in msgs() if m["number"] == "2026103"]
        out = nanu.classify(only, dt.datetime(2026, 11, 22, 12, 0, tzinfo=UTC))
        self.assertEqual([r["number"] for r in out["active"]], ["2026103"])
        self.assertTrue(out["active"][0]["until_further_notice"])

    def test_cancel_and_decom(self):
        base = {"svn": "50", "prn": "5", "issued": "2026-12-01T00:00:00Z", "subject": "x"}
        fc = {**base, "number": "2026200", "type": "FCSTMX", "reference": None,
              "start": "2026-12-10T00:00:00Z", "stop": "2026-12-10T06:00:00Z"}
        cancel = {**base, "number": "2026201", "type": "FCSTCANC", "reference": "2026200", "start": None, "stop": None}
        now = dt.datetime(2026, 12, 6, tzinfo=UTC)
        self.assertEqual(len(nanu.classify([fc], now)["scheduled"]), 1)
        self.assertEqual(nanu.classify([fc, cancel], now)["scheduled"], [])
        ufn = {**base, "number": "2026202", "type": "UNUSUFN", "reference": None, "start": "2026-11-01T00:00:00Z", "stop": None}
        dec = {**base, "number": "2026203", "type": "DECOM", "reference": None, "start": "2026-11-20T00:00:00Z", "stop": None}
        self.assertEqual(len(nanu.classify([ufn], now)["active"]), 1)
        self.assertEqual(nanu.classify([ufn, dec], now)["active"], [])

    def test_general_notice_does_not_close_an_outage(self):
        base = {"svn": "50", "prn": "5", "issued": "2026-12-01T00:00:00Z", "subject": "x"}
        ufn = {**base, "number": "2026300", "type": "UNUSUFN", "reference": None, "start": "2026-11-01T00:00:00Z", "stop": None}
        gen = {**base, "number": "2026301", "type": "GENERAL", "reference": "2026300", "start": None, "stop": None}
        out = nanu.classify([ufn, gen], dt.datetime(2026, 12, 6, tzinfo=UTC))
        self.assertEqual([r["number"] for r in out["active"]], ["2026300"])

    def test_index_links_stay_on_celestrak(self):
        page = ('<tr><td>2026999</td><td><a href="javascript:alert(1)">bad</a></td><td>GENERAL</td></tr>'
                '<tr><td>2026998</td><td><a href="https://evil.example/x">off</a></td><td>GENERAL</td></tr>')
        self.assertEqual(nanu._safe_url("https://celestrak.org/GPS/NANU/2026/a.txt"), "https://celestrak.org/GPS/NANU/2026/a.txt")
        self.assertIsNone(nanu._safe_url("javascript:alert(1)"))
        self.assertIsNone(nanu._safe_url("https://evil.example/x"))

    def test_collect_offline(self):
        pages = {"https://celestrak.org/GPS/NANU/2026/": read("index2026.html")}

        def fetch(url):
            if url in pages:
                return pages[url]
            if url.endswith("/2025/"):
                raise OSError("offline")
            name = url.rsplit("/", 1)[1]
            p = os.path.join(FIX, name)
            if os.path.exists(p):
                return read(name)
            num = name.split(".")[1]
            return f"NOTICE ADVISORY TO NAVSTAR USERS (NANU) {num}\nSUBJ: filler\n1.     NANU TYPE: GENERAL\n"

        with tempfile.TemporaryDirectory() as tmp:
            out = nanu.collect(dt.datetime(2026, 12, 6, 7, tzinfo=UTC), tmp, fetch=fetch, pause=0)
            self.assertEqual(out["messages_read"], 106)
            self.assertEqual(out["latest_nanu"], "2026106")
            self.assertEqual(len(os.listdir(tmp)), 106)
            self.assertTrue(out["recent"][0]["url"].endswith("nanu.2026106.txt"))


class Drap(unittest.TestCase):
    def setUp(self):
        self.p = drap.parse(read("drap_global_frequencies.txt"))

    def test_grid_shape(self):
        self.assertEqual(len(self.p["lons"]), 90)
        self.assertEqual(self.p["lons"][0], -178.0)
        self.assertEqual(self.p["lats"][0], 89.0)
        self.assertEqual(self.p["lats"][-1], -89.0)
        self.assertEqual(len(self.p["lats"]), 90)
        self.assertTrue(all(len(r) == 90 for r in self.p["grid"]))

    def test_header(self):
        self.assertEqual(self.p["valid_at"], dt.datetime(2026, 12, 6, 7, 9, tzinfo=UTC))
        self.assertEqual(self.p["xray_message"], "Normal X-ray Background")
        self.assertEqual(self.p["proton_message"], "Normal Proton Background")
        self.assertIsNone(self.p["xray_warning"])
        self.assertEqual(self.p["recovery"], "No Estimate")

    def test_valley_cells(self):
        s = drap.summarise(self.p)
        self.assertEqual(s["valley"]["cells"], 6)  # latitudes 45, 47, 49 by longitudes -98, -94
        self.assertEqual(s["valid_at"], "2026-12-06T07:09:00Z")
        # 07 UTC is 1 a.m. CST: the valley is in darkness, so X-ray absorption there must be zero.
        self.assertEqual(s["valley"]["haf_mhz"], 0.0)

    def test_global_max_sunlit(self):
        s = drap.summarise(self.p)
        if s["global_max"]["haf_mhz"] > 0:
            # At 07 UTC the subsolar point is near 112E, 22S in early December; the peak must be on the day side.
            self.assertGreater(s["global_max"]["lon"], 20)
            self.assertLess(s["global_max"]["lon"], 160)
            self.assertLess(s["global_max"]["lat"], 0)  # southern summer: subsolar latitude about 22S

    def test_collect_stale(self):
        out = drap.collect(dt.datetime(2026, 12, 6, 9, tzinfo=UTC), fetch=lambda u: read("drap_global_frequencies.txt"))
        self.assertTrue(out["stale"])
        out = drap.collect(dt.datetime(2026, 12, 6, 7, 15, tzinfo=UTC), fetch=lambda u: read("drap_global_frequencies.txt"))
        self.assertFalse(out["stale"])
        self.assertEqual(out["age_minutes"], 6.0)

    def test_bad_row(self):
        txt = read("drap_global_frequencies.txt").replace(" 89 |  0.0  0.0", " 89 |  0.0", 1)
        with self.assertRaises(ValueError):
            drap.parse(txt)


if __name__ == "__main__":
    unittest.main()
