"""List NOAA CORS stations near the Red River Valley and in the Corn Belt, with geomagnetic latitude.

Reads the station list for one day from the public NOAA CORS bucket (noaa-cors-pds on AWS, US government data),
fetches each candidate's ITRF2020 coordinate file, and writes stations.csv.

Usage: python -I find_stations.py <out_dir>
"""
import csv
import math
import re
import sys
import urllib.request
from pathlib import Path

BUCKET = "https://noaa-cors-pds.s3.amazonaws.com"
DAY = "rinex/2024/131/"  # 10 May 2024, the storm day
PREFIXES = ("nd", "mn", "ia", "ne", "sd", "ywg")
# Dipole north geomagnetic pole, epoch 2025 (IGRF), approximate.
POLE_LAT, POLE_LON = 80.8, -72.6


def get(url: str) -> str:
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def list_stations() -> list[str]:
    names, after = [], ""
    while True:
        url = f"{BUCKET}/?list-type=2&prefix={DAY}&delimiter=/&max-keys=1000" + (f"&start-after={after}" if after else "")
        t = get(url)
        prefixes = re.findall(r"<Prefix>([^<]+)</Prefix>", t)
        batch = [p.split("/")[-2] for p in prefixes if p.count("/") == 4]
        names += batch
        if "<IsTruncated>true</IsTruncated>" not in t or not batch:
            return names
        after = DAY + batch[-1] + "/"


def dms(s: str) -> float:
    d, m, sec, hemi = re.match(r"\s*(\d+)\s+(\d+)\s+([\d.]+)\s+([NSEW])", s).groups()
    v = int(d) + int(m) / 60 + float(sec) / 3600
    return -v if hemi in "SW" else v


def geomag_lat(lat: float, lon: float) -> float:
    r = math.radians
    s = math.sin(r(lat)) * math.sin(r(POLE_LAT)) + math.cos(r(lat)) * math.cos(r(POLE_LAT)) * math.cos(r(lon - POLE_LON))
    return math.degrees(math.asin(s))


def main(out_dir: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for st in list_stations():
        if not st.startswith(PREFIXES):
            continue
        try:
            t = get(f"{BUCKET}/coord/coord_20/{st}_20.coord.txt")
        except Exception as e:  # no coord file
            print("skip", st, e)
            continue
        name = re.search(r"^\s+(.+?\(" + st.upper() + r"\).*)$", t, re.M)
        lat = re.search(r"latitude\s+=\s+([^|]+?[NS])", t)
        lon = re.search(r"longitude\s+=\s+([^|]+?[EW])", t)
        x = re.search(r"X =\s+(-?[\d.]+) m", t)
        y = re.search(r"Y =\s+(-?[\d.]+) m", t)
        z = re.search(r"Z =\s+(-?[\d.]+) m", t)
        if not (lat and lon and x):
            print("no position", st)
            continue
        la, lo = dms(lat.group(1)), dms(lon.group(1))
        rows.append({
            "station": st,
            "name": name.group(1).strip() if name else "",
            "lat": round(la, 4), "lon": round(lo, 4),
            "gmlat": round(geomag_lat(la, lo), 1),
            "x": x.group(1), "y": y.group(1), "z": z.group(1),
        })
    rows.sort(key=lambda r: -r["gmlat"])
    with open(out / "stations.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(f"{r['station']}  {r['lat']:8.3f} {r['lon']:9.3f}  gm {r['gmlat']:5.1f}  {r['name']}")


if __name__ == "__main__":
    main(sys.argv[1])
