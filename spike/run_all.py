"""Compute ROTI windows for every station-day in the fixed lists.

Writes results/windows/<station>_<date>.csv (one row per 5-minute window) and results/daily.csv (one row per
station-day: valid windows, disturbed windows, share, and QC counts).

Usage: python -I run_all.py <data_dir> <results_dir>
"""
import csv
import datetime as dt
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
import roti  # noqa: E402


def category(day: str) -> str:
    if day in config.QUIET:
        return "quiet"
    if day in config.G2:
        return "g2"
    if day in config.REPLICATION:
        return "replication"
    return "storm"


def band_of(st: str) -> str:
    return next(b for b, sts in config.BANDS.items() if st in sts)


def one(job):
    data, results, st, day, lat, lon = job
    d = dt.date.fromisoformat(day)
    doy, yy = d.timetuple().tm_yday, f"{d.year % 100:02d}"
    obs_path = Path(data) / "rinex" / str(d.year) / f"{doy:03d}" / f"{st}{doy:03d}0.{yy}o.gz"
    nav_path = Path(data) / "nav" / f"brdc{doy:03d}0.{yy}n.gz"
    base = {"station": st, "band": band_of(st), "date": day, "category": category(day)}
    if not obs_path.exists() or not nav_path.exists():
        return {**base, "status": "missing"}
    try:
        hdr, obs = roti.read_obs(obs_path)
        eph = roti.read_nav(nav_path)
        win, qc = roti.station_windows(obs, eph, hdr["xyz"], lat, lon, config)
        rows = roti.summarise(win, config)
    except Exception as e:  # report, don't stop the batch
        return {**base, "status": f"error: {e}"}
    out = Path(results) / "windows" / f"{st}_{day}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    dist = sum(1 for r in rows if r["median"] > config.DISTURBED_ROTI)
    return {
        **base, "status": "ok", "valid_windows": len(rows), "disturbed_windows": dist,
        "share": round(dist / len(rows), 4) if rows else "",
        "max_median": max((r["median"] for r in rows), default=""),
        **{k: qc.get(k, 0) for k in ("rot_total", "rot_used", "break_gap", "break_lli", "break_mw", "break_rot",
                                     "lli_persistent_ignored")},
    }


def main(data: str, results: str) -> None:
    coords = {}
    with open(Path(results) / "stations.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            coords[r["station"]] = (float(r["lat"]), float(r["lon"]))
    jobs = [(data, results, st, day, *coords[st]) for day in config.DAYS for st in config.STATIONS]
    with ProcessPoolExecutor(max_workers=6) as ex:
        rows = list(ex.map(one, jobs))
    fields = ["station", "band", "date", "category", "status", "valid_windows", "disturbed_windows", "share",
              "max_median", "rot_total", "rot_used", "break_gap", "break_lli", "break_mw", "break_rot",
              "lli_persistent_ignored"]
    with open(Path(results) / "daily.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    bad = [r for r in rows if r["status"] != "ok"]
    print(f"{len(rows)} station-days, {len(bad)} not ok")
    for r in bad:
        print(r["station"], r["date"], r["status"])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
