"""Run RTKLIB rnx2rtkp for every RTK pair-day, score usable epochs per 5-minute window, and compute rover ROTI.

Writes results/rtk/<pair>_<date>.csv (per 5-minute window: rover epochs, fixed, usable, rover median ROTI) and
results/rtk_daily.csv. Decompresses inputs to a temporary folder and deletes them after each run.

Usage: python -I run_rtk.py <data_dir> <results_dir> [pair] [date]
"""
import csv
import datetime as dt
import gzip
import math
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import config  # noqa: E402
import config_rtk as cfg  # noqa: E402
import roti  # noqa: E402

EXE = HERE.parent / "tools" / "rtklib" / "rnx2rtkp.exe"
CONF = HERE / "rtk.conf"


def paths(data: Path, st: str, day: str):
    d = dt.date.fromisoformat(day)
    doy, yy = d.timetuple().tm_yday, f"{d.year % 100:02d}"
    return (data / "rinex" / str(d.year) / f"{doy:03d}" / f"{st}{doy:03d}0.{yy}o.gz",
            data / "nav" / f"brdc{doy:03d}0.{yy}n.gz")


def ungz(src: Path, dst: Path) -> Path:
    with gzip.open(src, "rb") as fi, open(dst, "wb") as fo:
        shutil.copyfileobj(fi, fo)
    return dst


def enu_horiz(dx, dy, dz, lat, lon):
    la, lo = math.radians(lat), math.radians(lon)
    e = -math.sin(lo) * dx + math.cos(lo) * dy
    n = -math.sin(la) * math.cos(lo) * dx - math.sin(la) * math.sin(lo) * dy + math.cos(la) * dz
    return math.hypot(e, n)


def one(job):
    data, results, pair, base, rover, region, day, sta = job
    data, results = Path(data), Path(results)
    rob, nav = paths(data, rover, day)
    bob, _ = paths(data, base, day)
    head = {"pair": pair, "region": region, "date": day}
    if not (rob.exists() and bob.exists() and nav.exists()):
        return {**head, "status": "missing"}
    bx, by, bz = (float(sta[base][k]) for k in ("x", "y", "z"))
    rx, ry, rz = (float(sta[rover][k]) for k in ("x", "y", "z"))
    rlat, rlon = float(sta[rover]["lat"]), float(sta[rover]["lon"])
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        r_o = ungz(rob, tmp / "rover.obs")
        b_o = ungz(bob, tmp / "base.obs")
        n_n = ungz(nav, tmp / "brdc.nav")
        out = tmp / "sol.pos"
        cmd = [str(EXE), "-k", str(CONF), "-r", f"{bx}", f"{by}", f"{bz}", "-o", str(out), str(r_o), str(b_o), str(n_n)]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        if not out.exists():
            return {**head, "status": f"no output ({p.returncode}) {p.stderr[-200:]}"}
        sol = {}
        for line in open(out, encoding="utf-8", errors="replace"):
            if line.startswith("%") or not line.strip():
                continue
            f = line.split()
            t = dt.datetime.strptime(f[0] + " " + f[1][:8], "%Y/%m/%d %H:%M:%S")
            x, y, z, q = float(f[2]), float(f[3]), float(f[4]), int(f[5])
            sol[t] = (q, enu_horiz(x - rx, y - ry, z - rz, rlat, rlon))
    # rover epochs from the observation file
    _, obs = roti.read_obs(rob)
    epochs = sorted({float(t) for d in obs.values() for t in d["t"]})
    gps0 = roti.GPS_EPOCH
    win = defaultdict(lambda: [0, 0, 0])  # epochs, fixed, usable
    for te in epochs:
        t = gps0 + dt.timedelta(seconds=te)
        w = t.replace(minute=(t.minute // 5) * 5, second=0, microsecond=0)
        win[w][0] += 1
        s = sol.get(t.replace(microsecond=0))
        if s and s[0] == 1:
            win[w][1] += 1
            if s[1] <= cfg.USABLE_HORIZ_M:
                win[w][2] += 1
    # rover ROTI for the same day
    eph = roti.read_nav(nav)
    rw, _ = roti.station_windows(obs, eph, [rx, ry, rz], rlat, rlon, config)
    rrows = {r["utc"]: r for r in roti.summarise(rw, config)}
    out_rows = []
    for w in sorted(win):
        key = w.strftime("%Y-%m-%dT%H:%M")
        rr = rrows.get(key)
        out_rows.append({"utc": key, "epochs": win[w][0], "fixed": win[w][1], "usable": win[w][2],
                         "rover_roti": rr["median"] if rr else ""})
    dest = results / "rtk" / f"{pair}_{day}.csv"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", newline="", encoding="utf-8") as fo:
        w_ = csv.DictWriter(fo, fieldnames=list(out_rows[0]))
        w_.writeheader()
        w_.writerows(out_rows)
    n_ep = sum(v[0] for v in win.values())
    n_fix = sum(v[1] for v in win.values())
    n_use = sum(v[2] for v in win.values())
    fix_err = sorted(s[1] for s in sol.values() if s[0] == 1)
    return {**head, "status": "ok", "epochs": n_ep, "fixed": n_fix, "usable": n_use,
            "usable_share": round(n_use / n_ep, 4) if n_ep else "",
            "fix_share": round(n_fix / n_ep, 4) if n_ep else "",
            "fix_horiz_p50_cm": round(100 * fix_err[len(fix_err) // 2], 2) if fix_err else "",
            "fix_horiz_p95_cm": round(100 * fix_err[int(0.95 * (len(fix_err) - 1))], 2) if fix_err else ""}


def main(data: str, results: str, only_pair: str = "", only_day: str = "") -> None:
    sta = {r["station"]: r for r in csv.DictReader(open(Path(results) / "stations.csv", encoding="utf-8"))}
    jobs = [(data, results, name, b, r, reg, day, sta) for name, b, r, reg in cfg.PAIRS for day in cfg.DAYS
            if (not only_pair or name == only_pair) and (not only_day or day == only_day)]
    with ProcessPoolExecutor(max_workers=6) as ex:
        rows = list(ex.map(one, jobs))
    if only_pair:
        for r in rows:
            print(r)
        return
    fields = ["pair", "region", "date", "status", "epochs", "fixed", "usable", "usable_share", "fix_share",
              "fix_horiz_p50_cm", "fix_horiz_p95_cm"]
    with open(Path(results) / "rtk_daily.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        if r["status"] != "ok":
            print(r["pair"], r["date"], r["status"])
    print(f"{len(rows)} pair-days, {sum(r['status'] == 'ok' for r in rows)} ok")


if __name__ == "__main__":
    main(*sys.argv[1:])
