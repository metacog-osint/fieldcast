"""ROTI windows for every valley station-day of the hindcast (part 3), with part 1's method unchanged.

Writes results/skill/windows/<station>_<date>.csv and results/skill/station_days.csv. Days already processed are
reused.

Usage: python -I run_skill.py <data_dir> <results_dir>
"""
import csv
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_skill as cs  # noqa: E402
import run_all  # noqa: E402

FIELDS = ["station", "date", "status", "valid_windows", "disturbed_windows"]


def one(job):
    data, out, st, day, lat, lon = job
    win = Path(out) / "windows" / f"{st}_{day}.csv"
    if win.exists():
        with open(win, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        dist = sum(1 for r in rows if float(r["median"]) > run_all.config.DISTURBED_ROTI)
        return {"station": st, "date": day, "status": "ok", "valid_windows": len(rows), "disturbed_windows": dist}
    r = run_all.one((data, out, st, day, lat, lon))
    return {k: r.get(k, "") for k in FIELDS}


def main(data: str, results: str) -> None:
    out = Path(results) / "skill"
    coords = {}
    with open(Path(results) / "stations.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            coords[r["station"]] = (float(r["lat"]), float(r["lon"]))
    jobs = [(data, str(out), st, day, *coords[st]) for day in cs.DAYS for st in cs.VALLEY]
    with ProcessPoolExecutor(max_workers=6) as ex:
        rows = list(ex.map(one, jobs, chunksize=8))
    with open(out / "station_days.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    bad = [r for r in rows if r["status"] != "ok"]
    print(f"{len(rows)} station-days, {len(bad)} not ok")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
