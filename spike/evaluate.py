"""Score the pre-registered tests T1-T4 and draw the figures.

Reads results/daily.csv, results/windows/*.csv and the GFZ Kp file. Writes results/verdict.md,
results/band_daily.csv, results/fig_may2024.png and results/fig_g2_days.png.

Usage: python -I evaluate.py <data_dir> <results_dir>
"""
import csv
import datetime as dt
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

BAND_LABEL = {"valley": "Red River Valley (55–57°)", "twincities": "Twin Cities area (53.5°)",
              "cornbelt": "Iowa–Nebraska (49–50.5°)"}
COLOR = {"valley": "#2a78d6", "twincities": "#eb6834", "cornbelt": "#1baf7a"}  # reference slots 1-3
SURFACE, INK, INK2, GRID, KPGRAY = "#fcfcfb", "#0b0b0b", "#52514e", "#e6e5e0", "#8a8983"


def read_kp(path: Path) -> dict:
    kp = {}
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        p = line.split()
        t = dt.datetime(int(p[0]), int(p[1]), int(p[2]), int(float(p[3])))
        if t.year >= 2024:
            kp[t] = float(p[7])
    return kp


def kp_bin(t: dt.datetime) -> dt.datetime:
    return t.replace(hour=(t.hour // 3) * 3, minute=0, second=0, microsecond=0)


def main(data: str, results: str) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    res = Path(results)
    kp = read_kp(Path(data) / "kp" / "Kp_ap_since_1932.txt")
    daily = [r for r in csv.DictReader(open(res / "daily.csv", encoding="utf-8")) if r["status"] == "ok"]

    # band share per day = mean of the band's station shares that day
    by = defaultdict(list)
    for r in daily:
        by[(r["band"], r["date"])].append(float(r["share"]))
    band_share = {k: sum(v) / len(v) for k, v in by.items()}
    n_st = {k: len(v) for k, v in by.items()}

    def bs(band, days):
        vals = [band_share[(band, d)] for d in days if (band, d) in band_share]
        return sum(vals) / len(vals) if vals else float("nan")

    with open(res / "band_daily.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "category", "max_kp"] + [f"{b}_share" for b in config.BANDS] + [f"{b}_stations" for b in config.BANDS])
        for d in config.DAYS:
            day = dt.date.fromisoformat(d)
            mk = max(v for t, v in kp.items() if t.date() == day)
            cat = next(c for c, lst in (("quiet", config.QUIET), ("g2", config.G2), ("replication", config.REPLICATION), ("storm", config.STORM)) if d in lst)
            w.writerow([d, cat, round(mk, 2)] + [round(band_share.get((b, d), float("nan")), 4) for b in config.BANDS] + [n_st.get((b, d), 0) for b in config.BANDS])

    quiet_v = bs("valley", config.QUIET)
    peak_v = bs("valley", config.STORM_PEAK)
    oct_v = bs("valley", config.REPLICATION)

    def t1(x):
        ratio = x / quiet_v if quiet_v > 0 else float("inf")
        return x >= 0.05 and ratio >= 10, ratio

    t1_pass, t1_ratio = t1(peak_v)
    t1b_pass, t1b_ratio = t1(oct_v)
    quiet_each = {d: band_share.get(("valley", d), float("nan")) for d in config.QUIET}
    t2_pass = all(v <= 0.02 for v in quiet_each.values())

    # T3: valley disturbed windows on 10-11 May, share inside Kp>=5 bins or the bin after
    hot_bins = set()
    for t, v in kp.items():
        if v >= 4.67:  # Kp 5- and above
            hot_bins.add(t)
            hot_bins.add(t + dt.timedelta(hours=3))
    dist_times, inside = [], 0
    for st in config.BANDS["valley"]:
        for d in config.STORM_PEAK:
            p = res / "windows" / f"{st}_{d}.csv"
            if not p.exists():
                continue
            for r in csv.DictReader(open(p, encoding="utf-8")):
                if float(r["median"]) > config.DISTURBED_ROTI:
                    t = dt.datetime.strptime(r["utc"], "%Y-%m-%dT%H:%M")
                    dist_times.append(t)
                    inside += kp_bin(t) in hot_bins
    t3_frac = inside / len(dist_times) if dist_times else float("nan")
    t3_pass = t3_frac >= 0.8

    g2_v, g2_c, g2_t = bs("valley", config.G2), bs("cornbelt", config.G2), bs("twincities", config.G2)
    quiet_c = bs("cornbelt", config.QUIET)
    t4_ratio = g2_v / g2_c if g2_c > 0 else float("inf")
    t4_quiet_ok = abs(quiet_v - quiet_c) <= 0.01
    t4_pass = g2_v >= 0.01 and t4_ratio >= 2 and t4_quiet_ok

    # ---- figure 1: 8-14 May 2024
    series = {b: defaultdict(list) for b in config.BANDS}
    for b, sts in config.BANDS.items():
        for st in sts:
            for d in config.STORM:
                p = res / "windows" / f"{st}_{d}.csv"
                if not p.exists():
                    continue
                for r in csv.DictReader(open(p, encoding="utf-8")):
                    series[b][dt.datetime.strptime(r["utc"], "%Y-%m-%dT%H:%M")].append(float(r["median"]))
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": GRID,
                         "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2})
    fig, (ax0, ax1) = plt.subplots(2, 1, figsize=(10, 5.6), sharex=True, gridspec_kw={"height_ratios": [1, 2.6]},
                                   facecolor=SURFACE)
    t0, t1_ = dt.datetime(2024, 5, 8), dt.datetime(2024, 5, 15)
    kts = sorted(t for t in kp if t0 <= t < t1_)
    ax0.bar([t + dt.timedelta(hours=1.5) for t in kts], [kp[t] for t in kts], width=0.115, color=KPGRAY, edgecolor=SURFACE, linewidth=1)
    ax0.set_ylim(0, 9.5)
    ax0.set_yticks([0, 3, 5, 7, 9])
    ax0.set_ylabel("Kp")
    ax0.axhline(5, color=GRID, lw=1, zorder=0)
    ax0.text(t0 + dt.timedelta(hours=2), 5.3, "storm level (Kp 5)", color=INK2, fontsize=8)
    for b in config.BANDS:
        ts = sorted(series[b])
        ax1.plot(ts, [sum(series[b][t]) / len(series[b][t]) for t in ts], color=COLOR[b], lw=1.6, label=BAND_LABEL[b])
    ax1.axhline(config.DISTURBED_ROTI, color=INK2, lw=1, ls=(0, (4, 3)))
    ax1.text(t0 + dt.timedelta(hours=2), config.DISTURBED_ROTI + 0.04, "disturbed (0.5 TECU/min)", color=INK2, fontsize=8)
    ax1.set_ylabel("ROTI, station median (TECU/min)")
    ax1.set_xlim(t0, t1_)
    ax1.set_ylim(bottom=0)
    ax1.xaxis.set_major_locator(mdates.DayLocator())
    ax1.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax1.legend(loc="upper right", frameon=False, labelcolor=INK)
    for ax in (ax0, ax1):
        ax.set_facecolor(SURFACE)
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    fig.suptitle("May 2024 storm: ionospheric irregularity over the valley vs Iowa–Nebraska", x=0.01, ha="left",
                 color=INK, fontsize=11, fontweight="bold")
    fig.text(0.01, 0.005, "UTC. ROTI from NOAA CORS 30-s GPS data, satellites ≥30°, band mean of station medians per 5 min. "
             "Kp: GFZ Potsdam (CC BY 4.0).", color=INK2, fontsize=7.5)
    fig.tight_layout(rect=(0, 0.02, 1, 0.96))
    fig.savefig(res / "fig_may2024.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)

    # ---- figure 2: disturbed share by band, quiet and G2 days
    days = config.QUIET + config.G2 + config.STORM_PEAK + config.REPLICATION
    fig, ax = plt.subplots(figsize=(10, 3.8), facecolor=SURFACE)
    xs = range(len(days))
    off = {"valley": -0.22, "twincities": 0.0, "cornbelt": 0.22}
    for b in config.BANDS:
        ys = [100 * band_share.get((b, d), float("nan")) for d in days]
        ax.bar([x + off[b] for x in xs], ys, width=0.2, color=COLOR[b], edgecolor=SURFACE, linewidth=1, label=BAND_LABEL[b])
    ax.set_yscale("symlog", linthresh=1)
    ax.set_yticks([0, 1, 10, 100])
    ax.set_yticklabels(["0", "1%", "10%", "100%"])
    ax.set_xticks(list(xs))
    ax.set_xticklabels([dt.date.fromisoformat(d).strftime("%d %b\n%Y") for d in days], fontsize=7)
    groups = [("Quiet", 0, len(config.QUIET)), ("G2 (max Kp 6)", len(config.QUIET), len(config.QUIET) + len(config.G2)),
              ("May storm", len(config.QUIET) + len(config.G2), len(config.QUIET) + len(config.G2) + 2),
              ("Oct storm", len(days) - 2, len(days))]
    for name, a, z in groups:
        ax.text((a + z - 1) / 2, 210, name, ha="center", color=INK2, fontsize=8)
        if a:
            ax.axvline(a - 0.5, color=GRID, lw=1)
    ax.set_ylim(0, 300)
    ax.set_ylabel("Share of 5-min windows disturbed")
    ax.set_facecolor(SURFACE)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.legend(loc="upper left", bbox_to_anchor=(0, -0.22), ncol=3, frameon=False, labelcolor=INK)
    fig.suptitle("Disturbed share by day and latitude band", x=0.01, ha="left", color=INK, fontsize=11, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(res / "fig_g2_days.png", dpi=150, facecolor=SURFACE)
    plt.close(fig)

    # ---- verdict
    def pct(x):
        return f"{100 * x:.1f}%"

    def mark(ok):
        return "PASS" if ok else "FAIL"

    first = min(dist_times) if dist_times else None
    last = max(dist_times) if dist_times else None
    lines = [
        "# Storm-replay verdict (generated by spike/evaluate.py)",
        "",
        f"| Test | Result | Numbers |",
        "|---|---|---|",
        f"| T1 storm shows (10–11 May 2024) | {mark(t1_pass)} | valley {pct(peak_v)} disturbed; quiet mean {pct(quiet_v)}; ratio {t1_ratio:.0f}× |",
        f"| T1b replication (10–11 Oct 2024) | {mark(t1b_pass)} | valley {pct(oct_v)}; ratio {t1b_ratio:.0f}× |",
        f"| T2 quiet stays quiet | {mark(t2_pass)} | " + ", ".join(f"{d} {pct(v)}" for d, v in quiet_each.items()) + " |",
        f"| T3 timing | {mark(t3_pass)} | {pct(t3_frac)} of {len(dist_times)} valley disturbed windows in Kp ≥5 bins or the bin after; first {first} UTC, last {last} UTC |",
        f"| T4 latitude (G2 days) | {mark(t4_pass)} | valley {pct(g2_v)}, Twin Cities {pct(g2_t)}, Corn Belt {pct(g2_c)}; ratio {t4_ratio:.1f}×; quiet valley {pct(quiet_v)} vs Corn Belt {pct(quiet_c)} |",
        "",
        f"Decision rule: go if T1 and T2 pass -> **{'GO' if (t1_pass and t2_pass) else 'NO-GO'}**. "
        f"Latitude claim: **{'keep' if t4_pass else 'remove'}**.",
    ]
    (res / "verdict.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print()
    print(open(res / "band_daily.csv", encoding="utf-8").read())


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
