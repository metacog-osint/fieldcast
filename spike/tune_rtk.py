"""Try RTK setting variants on QUIET days only (no storm day), to pick a sensible reference before the real run.

Usage: python -I tune_rtk.py <data_dir> <results_dir>
Prints usable share, fix share and fixed-solution horizontal error (p50, p95) for each variant, pair and quiet day.
"""
import csv
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_rtk  # noqa: E402

BASE = (HERE / "rtk.conf").read_text(encoding="utf-8")
VARIANTS = {
    "A cont slip0.05 (pre-reg)": {},
    "B cont slip0.15": {"pos2-slipthres": "0.15"},
    "C cont slip0.25": {"pos2-slipthres": "0.25"},
    "D hold slip0.05": {"pos2-armode": "fix-and-hold"},
    "E hold slip0.15": {"pos2-armode": "fix-and-hold", "pos2-slipthres": "0.15"},
    "F hold slip0.15 el10": {"pos2-armode": "fix-and-hold", "pos2-slipthres": "0.15", "pos1-elmask": "10"},
    "G hold slip0.15 est-iono": {"pos2-armode": "fix-and-hold", "pos2-slipthres": "0.15", "pos1-ionoopt": "est-stec"},
}
if len(sys.argv) > 3:  # optional: only the named variants
    VARIANTS = {k: v for k, v in VARIANTS.items() if k[0] in sys.argv[3]}
TUNE_DAYS = ["2024-05-22", "2024-06-13"]
TUNE_PAIRS = [("hallock-donaldson", "mnhk", "mndn", "valley"), ("councilbluffs-omaha", "iacb", "neom", "cornbelt")]


def conf_with(changes: dict) -> str:
    out = []
    for line in BASE.splitlines():
        key = line.split("=")[0].strip()
        if key in changes:
            line = f"{key:<19}={changes[key]}"
        out.append(line)
    return "\n".join(out) + "\n"


def main(data: str, results: str) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sta = {r["station"]: r for r in csv.DictReader(open(Path(results) / "stations.csv", encoding="utf-8"))}
    tmpres = Path(tempfile.mkdtemp())
    (tmpres / "stations.csv").write_text((Path(results) / "stations.csv").read_text(encoding="utf-8"), encoding="utf-8")
    for name, changes in VARIANTS.items():
        conf = tmpres / "variant.conf"
        conf.write_text(conf_with(changes), encoding="utf-8")
        run_rtk.CONF = conf
        for pair, b, r, reg in TUNE_PAIRS:
            for day in TUNE_DAYS:
                res = run_rtk.one((data, str(tmpres), pair, b, r, reg, day, sta))
                if res["status"] != "ok":
                    print(f"{name:28} {pair:20} {day} {res['status']}")
                    continue
                print(f"{name:28} {pair:20} {day}  usable {100 * res['usable_share']:5.1f}%  fix {100 * res['fix_share']:5.1f}%"
                      f"  fixed horiz p50 {res['fix_horiz_p50_cm']} cm p95 {res['fix_horiz_p95_cm']} cm")


if __name__ == "__main__":
    main(*sys.argv[1:3])
