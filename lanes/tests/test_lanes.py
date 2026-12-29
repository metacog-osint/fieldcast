"""Tests for the NANU and D-RAP lanes, on messages and a grid saved from the live sources on 6 Dec 2026.

Run from the fieldcast folder:  python -m unittest discover -s lanes/tests
"""
import datetime as dt
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import build  # noqa: E402
import drap  # noqa: E402
import forecast_test  # noqa: E402
import nanu  # noqa: E402

FIX = os.path.join(HERE, "fixtures")
UTC = dt.timezone.utc


LAST_YEAR = '<tr><td>2025999</td><td><a href="/GPS/NANU/2025/nanu.2025999.txt">x</a></td><td>GENERAL</td></tr>'
NEXT_YEAR = LAST_YEAR.replace("2025", "2027")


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

    def test_second_decommissioning_closes_a_later_outage(self):
        # SVN 51 left the constellation on 4 Aug 2025 (2025056), came back, was forecast out from 8 Jan 2026
        # (2026005) and was decommissioned again that day (2026006, which references 2026005).
        three = [nanu.parse_message(read(f"nanu.{n}.txt")) for n in ("2025056", "2026005", "2026006")]
        now = dt.datetime(2026, 12, 28, tzinfo=UTC)
        self.assertEqual(nanu.classify(three, now)["active"], [])
        # Each of the two rules is enough on its own: by satellite and date, and by reference.
        no_ref = [{**m, "reference": None} for m in three]
        self.assertEqual(nanu.classify(no_ref, now)["active"], [])
        no_svn = [{**m, "svn": None} if m["type"] == "DECOM" else m for m in three]
        self.assertEqual(nanu.classify(no_svn, now)["active"], [])

    def test_an_earlier_decommissioning_does_not_close_a_later_outage(self):
        two = [nanu.parse_message(read(f"nanu.{n}.txt")) for n in ("2025056", "2026005")]
        out = nanu.classify(two, dt.datetime(2026, 1, 8, 17, tzinfo=UTC))
        self.assertEqual([r["number"] for r in out["active"]], ["2026005"])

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
        with tempfile.TemporaryDirectory() as tmp:
            out = nanu.collect(dt.datetime(2026, 12, 6, 7, tzinfo=UTC), tmp, fetch=self.site({2025: LAST_YEAR}), pause=0)
            self.assertEqual(out["messages_read"], 107)
            self.assertEqual(out["latest_nanu"], "2026106")
            self.assertEqual(len(os.listdir(tmp)), 107)
            self.assertTrue(out["recent"][0]["url"].endswith("nanu.2026106.txt"))
            self.assertIsNone(out["missing_index"])
            self.assertEqual(out["covers_from"], "2025-01-01")

    @staticmethod
    def site(years=None):
        """A fetch that serves the saved 2026 index, the given pages or errors by year, and 404 for other years."""
        pages = {2026: read("index2026.html"), **(years or {})}

        def fetch(url):
            tail = url.rstrip("/").rsplit("/", 1)[1]
            if tail.isdigit():
                page = pages.get(int(tail), urllib.error.HTTPError(url, 404, "Not Found", None, None))
                if isinstance(page, Exception):
                    raise page
                return page
            name = url.rsplit("/", 1)[1]
            p = os.path.join(FIX, name)
            if os.path.exists(p):
                return read(name)
            num = name.split(".")[1]
            return f"NOTICE ADVISORY TO NAVSTAR USERS (NANU) {num}\nSUBJ: filler\n1.     NANU TYPE: GENERAL\n"
        return fetch

    def test_new_year_without_an_index(self):
        # CelesTrak returned 404 for the 2027 index on 29 Dec 2026.
        with tempfile.TemporaryDirectory() as tmp:
            out = nanu.collect(dt.datetime(2027, 1, 1, 0, 10, tzinfo=UTC), tmp, fetch=self.site(), pause=0)
        self.assertEqual(out["messages_read"], 106)
        self.assertEqual(out["latest_nanu"], "2026106")
        self.assertEqual(out["missing_index"], 2027)
        self.assertEqual([r["number"] for r in out["active"]], ["2026053"])  # still open on these fixtures

    def test_other_index_failures_stop_the_lane(self):
        jan, feb = dt.datetime(2027, 1, 5, tzinfo=UTC), dt.datetime(2027, 2, 1, tzinfo=UTC)
        err = lambda code: urllib.error.HTTPError("x", code, "error", None, None)  # noqa: E731
        cases = [
            (jan, {2027: err(503)}), (jan, {2027: OSError("offline")}),   # the new year's index, not a 404
            (jan, {2026: OSError("offline"), 2027: NEXT_YEAR}),           # last year's index: an open outage could hide
            (jan, {2026: err(404)}), (jan, {2026: "<html></html>", 2027: NEXT_YEAR}),
            (feb, {}),                                                    # a 404 after January means the address moved
        ]
        for now, years in cases:
            with self.subTest(now=now, years=list(years)), tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises((OSError, ValueError)):
                    nanu.collect(now, tmp, fetch=self.site(years), pause=0)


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


NODE = shutil.which("node")


@unittest.skipUnless(NODE or os.environ.get("CI"), "Node is not installed")
class PageClock(unittest.TestCase):
    """The page's own checks against the viewer's clock (lanes/static/freshness.js), run in Node."""

    def js(self, expression):
        path = os.path.join(os.path.dirname(HERE), "static", "freshness.js")
        code = f"require({json.dumps(path)}); const T = s => Date.parse(s); console.log(JSON.stringify({expression}))"
        return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)

    def test_age_and_stale_limit(self):
        built = '"2026-12-29T11:55:00Z"'
        self.assertEqual(self.js(f'Freshness.age({built}, T("2026-12-29T13:25:00Z"))'), 90)
        self.assertEqual(self.js("Freshness.STALE_MINUTES"), 90)
        self.assertEqual(self.js(f'Freshness.oldest(["2026-12-29T13:00:00Z", {built}], T("2026-12-29T19:55:00Z"))'), 480)
        self.assertTrue(self.js(f'Freshness.oldest([{built}, null], T("2026-12-29T12:00:00Z")) > Freshness.STALE_MINUTES'))
        self.assertEqual(self.js("[95, 480, 4320].map(Freshness.ageText)"), ["95 minutes", "8 hours", "3 days"])

    def test_outages_move_as_time_passes(self):
        lane = json.dumps({
            "active": [{"number": "1", "start": "2026-01-01T00:00:00Z", "stop": None}],
            "scheduled": [{"number": "2", "start": "2026-12-30T10:00:00Z", "stop": "2026-12-30T22:00:00Z"}],
            "recent": [{"number": "3", "stop": "2026-12-24T00:00:00Z"}]})
        show = "(g => ['active', 'scheduled', 'recent'].map(k => g[k].map(r => r.number).join()))"
        at = lambda when: self.js(f'{show}(Freshness.regroup({lane}, T("{when}")))')  # noqa: E731
        self.assertEqual(at("2026-12-30T09:00:00Z"), ["1", "2", "3"])
        self.assertEqual(at("2026-12-30T10:00:00Z"), ["1,2", "", "3"])
        self.assertEqual(at("2026-12-31T12:00:00Z"), ["1", "", "2"])  # 3 ended more than 7 days ago

    def test_plain_words_for_raw_status(self):
        self.assertEqual(self.js('Freshness.plain("NO NEW X-RAY FLUX FOR 2 MINUTES")'),
                         "NOAA had received no new X-ray measurement for 2 minutes (NO NEW X-RAY FLUX FOR 2 MINUTES)")
        self.assertEqual(self.js('Freshness.plain("Normal X-ray Background")'), "Normal X-ray Background")

    def test_hf_band_starts_at_3_mhz(self):
        self.assertEqual(self.js("[0, 1.4, 3, 3.1, 25].map(Freshness.reachesHF)"), [False, False, False, True, True])

    def test_page_uses_the_checks(self):
        with open(os.path.join(os.path.dirname(HERE), "page.html"), encoding="utf-8") as fh:
            page = fh.read()
        self.assertIn('src="freshness.js"', page)
        self.assertIn("Freshness.oldest([DATA.built_at, n.fetched_at], now)", page)
        self.assertIn("Freshness.oldest([DATA.built_at, d.valid_at], now)", page)


class ForecastTest(unittest.TestCase):
    """The figures the page and the README state, recomputed from the daily file."""

    def setUp(self):
        self.s = forecast_test.score(forecast_test.load())

    def test_scores(self):
        s = self.s
        self.assertEqual((s["days"], s["events"], s["first"], s["last"]), (727, 21, "2024-01-02", "2025-12-31"))
        self.assertEqual([(w["days"], w["hits"], w["false"]) for w in s["watches"]],
                         [(248, 20, 228), (185, 17, 168), (64, 10, 54)])
        self.assertEqual([(b["days"], b["events"]) for b in s["bands"]], [(310, 1), (184, 1), (169, 9), (64, 10)])
        self.assertEqual([round(s[k], 3) for k in ("skill", "roc", "brier_pairs", "brier_same_as_yesterday")],
                         [-1.498, 0.868, 0.070, 0.043])
        self.assertEqual([round(x, 2) for x in s["watches"][1]["interval"]], [0.60, 0.92])
        self.assertEqual([d["date"] for d in s["missed"]], ["2024-10-08", "2024-11-09", "2025-06-13", "2025-12-11"])

    def test_page_is_complete(self):
        page = build.frame(forecast_test.build())
        self.assertNotIn("{{", page)
        self.assertNotIn("<!--", page.split("<body>")[1])
        self.assertEqual(page.count("<path class="), 8)
        self.assertIn("false on 168 of them", page)

    def test_other_places_state_the_same_result(self):
        for name in ("lanes/page.html", "README.md"):
            with open(os.path.join(os.path.dirname(os.path.dirname(HERE)), name), encoding="utf-8") as fh:
                self.assertIn("false on 168 of 185", " ".join(fh.read().split()), name)


if __name__ == "__main__":
    unittest.main()
