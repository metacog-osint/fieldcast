"""HF absorption lane: NOAA SWPC D-Region Absorption Predictions (D-RAP).

Source: https://services.swpc.noaa.gov/text/drap_global_frequencies.txt (NOAA SWPC, US government, public domain).
Product page: https://www.swpc.noaa.gov/products/d-region-absorption-predictions-d-rap

What the number is (SWPC's own description): the highest frequency affected by 1 dB of absorption in the D region,
caused by solar X-ray flux, solar energetic particle (proton) events, or both. The model is driven by one-minute GOES
X-ray flux and five-minute GOES proton flux. HF radio below that frequency loses at least 1 dB on a path through that
point; 0.0 means no modelled absorption at 1 dB. X-ray absorption only happens on the sunlit side of Earth, so the
valley reads 0.0 at night whatever the Sun is doing; proton absorption is confined to high latitudes.

What it is not: D-RAP is about HF radio (3-30 MHz) and LF navigation, not GPS. GPS signals (L band, 1.2-1.6 GHz)
pass through the D region essentially unaffected. FieldCast carries it as context for HF voice and data links and as a
sign of an active Sun (a strong X-ray flare); it does not feed the RTK outlook.

The text file is a grid of 2 degrees latitude (89 to -89) by 4 degrees longitude (-178 to 178), measured from the
file itself on 6 Dec 2026 (the product page describes a coarser 5 by 15 degree table). Stdlib only.
"""
from __future__ import annotations

import datetime as dt
import math
import re
import urllib.request

URL = "https://services.swpc.noaa.gov/text/drap_global_frequencies.txt"
UA = "tic-fieldcast/0.1 (research; +https://theintelligence.company)"
# Red River Valley box: Hallock MN (48.8N) to Fargo-Moorhead (46.9N) and south to Wahpeton (46.3N); -97.5 to -96.5.
# Grid cells whose centres fall in 45-50N, 100-94W cover it: latitudes 45, 47, 49 and longitudes -98, -94.
VALLEY = {"lat": (45.0, 50.0), "lon": (-100.0, -94.0), "name": "Red River Valley (45-50N, 100-94W grid cells)"}


def parse(text: str) -> dict:
    head = {}
    for line in text.splitlines():
        if not line.startswith("#"):
            continue
        m = re.match(r"#\s*([A-Za-z\- ]+?)\s*:\s*(.*)$", line)
        if m:
            head[m.group(1).strip().lower()] = m.group(2).strip()
    valid = None
    m = re.search(r"(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})\s*UTC", head.get("product valid at", ""))
    if m:
        valid = dt.datetime.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc)
    lons, lats, grid = None, [], []
    for line in text.splitlines():
        if line.startswith("#") or not line.strip() or set(line.strip()) == {"-"}:
            continue
        if "|" in line:
            lat_s, vals = line.split("|", 1)
            row = [float(v) for v in vals.split()]
            if lons is not None and len(row) != len(lons):
                raise ValueError(f"D-RAP row {lat_s.strip()} has {len(row)} values, expected {len(lons)}")
            lats.append(float(lat_s))
            grid.append(row)
        elif lons is None:
            lons = [float(v) for v in line.split()]
    if not lons or not grid:
        raise ValueError("D-RAP grid not found")
    return {
        "valid_at": valid,
        "recovery": head.get("estimated recovery time") or None,
        "xray_message": head.get("x-ray message") or None,
        "xray_warning": head.get("x-ray warning") or None,
        "proton_message": head.get("proton message") or None,
        "proton_warning": head.get("proton warning") or None,
        "lats": lats, "lons": lons, "grid": grid,
    }


def summarise(p: dict, box: dict = VALLEY) -> dict:
    cells = [(p["grid"][i][j], la, lo) for i, la in enumerate(p["lats"]) for j, lo in enumerate(p["lons"])
             if box["lat"][0] <= la <= box["lat"][1] and box["lon"][0] <= lo <= box["lon"][1]]
    if not cells:
        raise ValueError("no D-RAP grid cells in the box")
    vmax = max(cells)
    peak = max(max(row) for row in p["grid"])
    # The background grid is flat at its peak over a wide sunlit patch, so report the centre of the peak cells.
    tied = [(la, lo) for la, row in zip(p["lats"], p["grid"]) for lo, v in zip(p["lons"], row) if v == peak]
    sx = sum(math.cos(math.radians(lo)) for _, lo in tied)
    sy = sum(math.sin(math.radians(lo)) for _, lo in tied)
    gmax = (peak, round(sum(la for la, _ in tied) / len(tied)), round(math.degrees(math.atan2(sy, sx))), len(tied))
    affected = sum(1 for row in p["grid"] for v in row if v > 0)
    total = sum(len(r) for r in p["grid"])
    return {
        "valid_at": p["valid_at"].strftime("%Y-%m-%dT%H:%M:%SZ") if p["valid_at"] else None,
        "valley": {"name": box["name"], "haf_mhz": vmax[0], "cells": len(cells)},
        "global_max": {"haf_mhz": gmax[0], "lat": gmax[1], "lon": gmax[2], "cells_at_peak": gmax[3]},
        "global_share_affected": round(affected / total, 3),
        "recovery": p["recovery"],
        "xray_message": p["xray_message"], "xray_warning": p["xray_warning"],
        "proton_message": p["proton_message"], "proton_warning": p["proton_warning"],
    }


def collect(now: dt.datetime, fetch=None) -> dict:
    if fetch is None:
        def fetch(url):
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8", "replace")
    s = summarise(parse(fetch(URL)))
    age = None
    if s["valid_at"]:
        age = round((now - dt.datetime.strptime(s["valid_at"], "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=dt.timezone.utc)).total_seconds() / 60, 1)
    return {
        "lane": "drap",
        "fetched_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "age_minutes": age,
        "stale": age is None or age > 30,  # SWPC updates the grid every few minutes
        **s,
        "source": {
            "publisher": "NOAA Space Weather Prediction Center (SWPC)",
            "product": "D-Region Absorption Predictions (D-RAP), global 1 dB tabular values",
            "url": URL,
            "about_url": "https://www.swpc.noaa.gov/products/d-region-absorption-predictions-d-rap",
            "licence": "US government work, public domain",
        },
    }
