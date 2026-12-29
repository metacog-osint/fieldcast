"""Collect FieldCast's NANU and D-RAP lanes and write output/lanes.json and output/index.html.

Run from the fieldcast folder:  python lanes/build.py
Times are stored in UTC; the page shows them in the viewer's own zone (tic-time.js, with a Time settings button).
A lane that fails keeps its last good copy, marked stale, so the page never goes blank.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import drap  # noqa: E402
import forecast_test  # noqa: E402
import nanu  # noqa: E402

ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "output")
CACHE = os.path.join(ROOT, "data", "nanu")

METHOD = {
    "nanu": (
        "GPS satellite outage notices (NANUs) issued by the US Coast Guard Navigation Center, read from CelesTrak's "
        "archive. A later notice that references an earlier one closes, moves or extends it; an outage notice that "
        "nothing later references is still in force. One satellite out of about 31 rarely matters on its own to a receiver "
        "that steers by RTK (corrected GPS, accurate to a few centimetres) and tracks several constellations."
    ),
    "drap": (
        "NOAA SWPC's D-Region Absorption Predictions: the highest radio frequency that loses at least 1 dB crossing "
        "the lowest layer of the ionosphere, from solar X-rays (sunlit side only; a low background on any day, much higher in flares) and solar proton events (high "
        "latitudes). It concerns HF radio (3-30 MHz), not GPS: GPS signals pass this layer essentially unaffected. "
        "Shown for HF radio users and as a sign of an active Sun. The regional value is the highest of the grid cells "
        "covering 45-50N, 100-94W, which hold the Red River Valley of North Dakota and Minnesota."
    ),
}


FOOTER = (
    '<footer>FieldCast is a program of <a href="https://theintelligence.company/">The Intelligence Company</a>. '
    'The <a href="https://github.com/metacog-osint/fieldcast">source code</a> is open under AGPL-3.0.</footer>'
)


def frame(page: str) -> str:
    """The parts every page shares: the icon in the head and the footer."""
    with open(os.path.join(HERE, "icon.html"), encoding="utf-8") as fh:
        return page.replace("<!--ICON-->", fh.read().strip()).replace("<!--FOOTER-->", FOOTER)


def run(now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "lanes.json")
    old = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh).get("lanes", {})
    lanes = {}
    for name, fn in (("nanu", lambda: nanu.collect(now, CACHE)), ("drap", lambda: drap.collect(now))):
        try:
            lanes[name] = fn()
        except Exception as e:
            print(f"{name}: failed: {e}", file=sys.stderr)
            if name in old:
                lanes[name] = {**old[name], "stale": True, "error": str(e)[:200]}
        if name in lanes:
            lanes[name]["method"] = METHOD[name]
    doc = {"program": "FieldCast", "built_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "lanes": lanes}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)
    with open(os.path.join(HERE, "page.html"), encoding="utf-8") as fh:
        page = fh.read()
    for name in os.listdir(os.path.join(HERE, "static")):
        shutil.copyfile(os.path.join(HERE, "static", name), os.path.join(OUT, name))
    shutil.copyfile(forecast_test.DATA, os.path.join(OUT, "forecast-test-days.csv"))
    with open(os.path.join(OUT, "forecast-test.html"), "w", encoding="utf-8") as fh:
        fh.write(frame(forecast_test.build()))
    data = json.dumps(doc).replace("</", "<\\/")
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(frame(page).replace("/*LANES_JSON*/null", data))
    return doc


if __name__ == "__main__":
    d = run()
    n, r = d["lanes"].get("nanu", {}), d["lanes"].get("drap", {})
    print(f"nanu: {n.get('messages_read')} read, latest {n.get('latest_nanu')}, active {len(n.get('active', []))}, "
          f"scheduled {len(n.get('scheduled', []))}, recent {len(n.get('recent', []))}")
    print(f"drap: valid {r.get('valid_at')}, valley {r.get('valley', {}).get('haf_mhz')} MHz, "
          f"global max {r.get('global_max', {}).get('haf_mhz')} MHz")
