"""Score SWPC's day-one storm probabilities against valley ROTI (part 3 of the tests; settings in config_skill.py).

Writes results/skill/days.csv (one row per day) and results/skill/verdict.md.

Usage: python -I evaluate_skill.py <data_dir> <results_dir>
"""
import csv
import datetime as dt
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
import config_skill as cs  # noqa: E402

ROW = re.compile(r"^(Minor Storm|Major-severe storm)\s+(\d+)/(\d+)/(\d+)", re.I)


def read_rsga(data: Path) -> dict:
    """Day D -> (P_mid, P_high) from the report issued on D-1."""
    out = {}
    for p in sorted(data.glob("swpc/rsga_*/**/*RSGA.txt")):
        if not re.fullmatch(r"\d{8}RSGA\.txt", p.name):
            continue
        issued = dt.datetime.strptime(p.name[:8], "%Y%m%d").date()
        lat, sums = None, {}
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if s.startswith("A.") and "Middle" in s:
                lat = "mid"
            elif s.startswith("B.") and "High" in s:
                lat = "high"
            elif lat and (m := ROW.match(s)):
                sums[lat] = sums.get(lat, 0) + int(m.group(2))
        if "mid" in sums and "high" in sums:
            out[(issued + dt.timedelta(1)).isoformat()] = (sums["mid"] / 100, sums["high"] / 100)
    return out


def valley_day(win_dir: Path, day: str):
    """Count valley-disturbed windows, or None if the day doesn't qualify."""
    per_window = defaultdict(list)
    good = 0
    for st in cs.VALLEY:
        p = win_dir / f"{st}_{day}.csv"
        if not p.exists():
            continue
        with open(p, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        if len(rows) >= cs.MIN_VALID_WINDOWS:
            good += 1
        for r in rows:
            per_window[r["window_gps"]].append(float(r["median"]) > config.DISTURBED_ROTI)
    if good < cs.MIN_STATIONS_PER_DAY:
        return None, good
    n = sum(1 for v in per_window.values() if len(v) >= cs.MIN_STATIONS_PER_WINDOW and sum(v) * 2 >= len(v))
    return n, good


def brier(p, o):
    return sum((a - b) ** 2 for a, b in zip(p, o)) / len(o)


def auc(p, o):
    pos = [a for a, b in zip(p, o) if b]
    neg = [a for a, b in zip(p, o) if not b]
    if not pos or not neg:
        return float("nan")
    s = sum((x > y) + 0.5 * (x == y) for x in pos for y in neg)
    return s / (len(pos) * len(neg))


def cats(p, o, t):
    hit = sum(1 for a, b in zip(p, o) if a >= t and b)
    fa = sum(1 for a, b in zip(p, o) if a >= t and not b)
    miss = sum(1 for a, b in zip(p, o) if a < t and b)
    pod = hit / (hit + miss) if hit + miss else float("nan")
    far = fa / (hit + fa) if hit + fa else float("nan")
    return hit, fa, miss, pod, far


def block(name, p, o, days_per_year):
    clim = sum(o) / len(o)
    bs, bc = brier(p, o), brier([clim] * len(o), o)
    lines = [f"### {name}", "", f"- Days {len(o)}, events {sum(o)} (rate {clim:.3f})",
             f"- Brier {bs:.4f}, climatology {bc:.4f}, BSS {1 - bs / bc:.3f}" if bc else "- no events",
             f"- ROC area {auc(p, o):.3f}", "", "| Threshold | Hits | False alarms | Misses | POD | FAR | False alarms a year |",
             "|---|---|---|---|---|---|---|"]
    for t in cs.THRESHOLDS:
        h, fa, m, pod, far = cats(p, o, t)
        lines.append(f"| {t:.0%} | {h} | {fa} | {m} | {pod:.2f} | {far:.2f} | {fa / days_per_year:.1f} |")
    lines += ["", "| Forecast bin | Days | Mean forecast | Observed rate |", "|---|---|---|---|"]
    for lo, hi in cs.BINS:
        idx = [i for i, a in enumerate(p) if lo <= a < hi]
        if idx:
            lines.append(f"| {lo:.0%}–{min(hi, 1):.0%} | {len(idx)} | {sum(p[i] for i in idx) / len(idx):.2f} | "
                         f"{sum(o[i] for i in idx) / len(idx):.2f} |")
    return lines, bs, 1 - bs / bc if bc else float("nan")


def main(data: str, results: str) -> None:
    data, out = Path(data), Path(results) / "skill"
    fc = read_rsga(data)
    rows, no_fc, excluded = [], 0, 0
    for day in cs.DAYS:
        n, good = valley_day(out / "windows", day)
        if day not in fc:
            no_fc += 1
            continue
        if n is None:
            excluded += 1
            continue
        rows.append({"date": day, "p_mid": fc[day][0], "p_high": fc[day][1], "stations": good,
                     "disturbed_windows": n, "e1": int(n >= cs.E1_WINDOWS), "e2": int(n >= cs.E2_WINDOWS)})
    with open(out / "days.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    years = len(rows) / 365.25
    pm = [r["p_mid"] for r in rows]
    ph = [r["p_high"] for r in rows]
    e1 = [r["e1"] for r in rows]
    e2 = [r["e2"] for r in rows]
    main_lines, bs, bss = block("P_mid against E1 (primary)", pm, e1, years)
    # persistence: E1 tomorrow if E1 today, only where yesterday is in the sample
    by = {r["date"]: r["e1"] for r in rows}
    pers_p, pers_o, pm_pairs = [], [], []
    for r in rows:
        prev = (dt.date.fromisoformat(r["date"]) - dt.timedelta(1)).isoformat()
        if prev in by:
            pers_p.append(by[prev]); pers_o.append(r["e1"]); pm_pairs.append(r["p_mid"])
    bs_pers, bs_pm_pairs = brier(pers_p, pers_o), brier(pm_pairs, pers_o)
    h, fa, m, pod, far = cats(pm, e1, cs.WATCH)
    s1, s2, s3 = bss > 0, pod >= 0.5 and far <= 0.5, bs_pm_pairs < bs_pers
    v = ["# Forecast-skill hindcast: machine-written scores", "",
         f"Days scored {len(rows)}; no SWPC report on D-1: {no_fc}; excluded for station coverage: {excluded}.", "",
         "| Test | Result | Numbers |", "|---|---|---|",
         f"| S1 skill over climatology | {'PASS' if s1 else 'FAIL'} | BSS {bss:.3f} |",
         f"| S2 30% watch useful | {'PASS' if s2 else 'FAIL'} | POD {pod:.2f}, FAR {far:.2f} ({h} hits, {fa} false alarms, {m} misses) |",
         f"| S3 beats persistence | {'PASS' if s3 else 'FAIL'} | Brier {bs_pm_pairs:.4f} vs persistence {bs_pers:.4f} on {len(pers_o)} day pairs |",
         ""]
    v += main_lines + [""]
    v += block("P_mid against E2", pm, e2, years)[0] + [""]
    v += block("P_high against E1", ph, e1, years)[0] + [""]
    v += ["### Missed E1 days (P_mid below 30%)", "", "| Date | P_mid | P_high | Valley-disturbed windows |", "|---|---|---|---|"]
    v += [f"| {r['date']} | {r['p_mid']:.0%} | {r['p_high']:.0%} | {r['disturbed_windows']} |"
          for r in rows if r["e1"] and r["p_mid"] < cs.WATCH]
    (out / "verdict.md").write_text("\n".join(v) + "\n", encoding="utf-8")
    print("\n".join(v[:9]))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
