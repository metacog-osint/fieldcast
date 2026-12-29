"""The forecast test page: NOAA's next-day storm probability scored against measured disturbance over one region.

    python lanes/forecast_test.py      print the tables on the page

Every figure on the page comes from lanes/forecast_test/days.csv, which holds one row for each day: NOAA's forecast for
that day (p_mid for middle latitudes, p_high for high latitudes), the stations that reported, the number of disturbed
5-minute windows, and whether the day had at least one hour of them (e1) or three (e2). The scripts in spike/ rebuild
that file from NOAA's archives (download_skill.py, run_skill.py, evaluate_skill.py). Stdlib only.
"""
from __future__ import annotations

import csv
import datetime as dt
import html
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "forecast_test", "days.csv")
TEMPLATE = os.path.join(HERE, "forecast_test", "page.html")
THRESHOLDS = (0.20, 0.30, 0.50)
WATCH = 0.30
BANDS = ((0.0, 0.10, "Below 10%"), (0.10, 0.25, "10 to 24%"), (0.25, 0.50, "25 to 49%"), (0.50, 1.01, "50% or more"))


def load(path: str = DATA) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        return [{"date": r["date"], "p": float(r["p_mid"]), "event": int(r["e1"]),
                 "windows": int(r["disturbed_windows"])} for r in csv.DictReader(fh)]


def interval(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson's 95% interval for a share."""
    p, d = hits / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return mid - half, mid + half


def brier(pairs) -> float:
    pairs = list(pairs)
    return sum((p - o) ** 2 for p, o in pairs) / len(pairs)


def score(days: list[dict]) -> dict:
    events = [d for d in days if d["event"]]
    quiet = [d for d in days if not d["event"]]
    rate = len(events) / len(days)
    watches = []
    for t in THRESHOLDS:
        up = [d for d in days if d["p"] >= t]
        hits = sum(d["event"] for d in up)
        watches.append({"threshold": t, "days": len(up), "hits": hits, "false": len(up) - hits,
                        "false_share": 1 - hits / len(up), "false_a_year": (len(up) - hits) / (len(days) / 365.25),
                        "interval": interval(hits, len(events))})
    bands = []
    for lo, hi, name in BANDS:
        b = [d for d in days if lo <= d["p"] < hi]
        bands.append({"name": name, "days": len(b), "events": sum(d["event"] for d in b),
                      "forecast": sum(d["p"] for d in b) / len(b), "observed": sum(d["event"] for d in b) / len(b)})
    by_date = {d["date"]: d["event"] for d in days}
    before = [(by_date.get((dt.date.fromisoformat(d["date"]) - dt.timedelta(1)).isoformat()), d) for d in days]
    pairs = [(y, d) for y, d in before if y is not None]
    base, all_days = brier((rate, d["event"]) for d in days), brier((d["p"], d["event"]) for d in days)
    return {
        "days": len(days), "first": days[0]["date"], "last": days[-1]["date"], "events": len(events), "rate": rate,
        "watches": watches, "bands": bands,
        "skill": 1 - all_days / base,
        "brier_pairs": brier((d["p"], d["event"]) for _, d in pairs), "brier_same_as_yesterday": brier((y, d["event"]) for y, d in pairs),
        "roc": sum((e["p"] > q["p"]) + 0.5 * (e["p"] == q["p"]) for e in events for q in quiet) / (len(events) * len(quiet)),
        "missed": [d for d in events if d["p"] < WATCH],
    }


def pct(x: float) -> str:
    return f"{100 * x:.0f}%" if x == 0 or 100 * x >= 1 else f"{100 * x:.1f}%"


def day(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}"


def table(head: list[str], rows: list[list[str]]) -> str:
    cells = lambda tag, row: "".join(f"<{tag}>{html.escape(str(c))}</{tag}>" for c in row)  # noqa: E731
    body = "".join("<tr>" + "".join(f'<td data-label="{html.escape(h)}">{html.escape(str(c))}</td>' for h, c in zip(head, r))
                   + "</tr>\n" for r in rows)
    return f"<table>\n<thead><tr>{cells('th', head)}</tr></thead>\n<tbody>\n{body}</tbody>\n</table>"


def chart(bands: list[dict]) -> str:
    """Two columns for each forecast band: the average forecast, and the share of those days that were disturbed."""
    w, h, left, foot, top = 460, 270, 44, 220, 16
    y = lambda v: foot - (foot - top) * v / 0.8  # noqa: E731
    slot, bar, out = (w - left - 8) / len(bands), 24, []
    for v in (0, 0.2, 0.4, 0.6, 0.8):
        out.append(f'<line x1="{left}" x2="{w - 8}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/>'
                   f'<text x="{left - 6}" y="{y(v) + 4:.1f}" text-anchor="end">{v:.0%}</text>')
    for i, b in enumerate(bands):
        mid = left + slot * (i + 0.5)
        for x, key, css, words in ((mid - bar - 1, "forecast", "s1", "average forecast"), (mid + 1, "observed", "s2", "days disturbed")):
            v, r = b[key], min(4, max(0.0, foot - y(b[key])))
            out.append(f'<path class="{css}" d="M{x:.1f} {foot}V{y(v) + r:.1f}q0 {-r:.1f} {r:.1f} {-r:.1f}h{bar - 2 * r:.1f}'
                       f'q{r:.1f} 0 {r:.1f} {r:.1f}V{foot}z"><title>{b["name"]}: {words} {pct(v)}</title></path>'
                       f'<text class="value" x="{x + bar / 2:.1f}" y="{y(v) - 5:.1f}" text-anchor="middle">{pct(v)}</text>')
        out.append(f'<text x="{mid:.1f}" y="{foot + 18}" text-anchor="middle">{b["name"]}</text>'
                   f'<text x="{mid:.1f}" y="{foot + 34}" text-anchor="middle" class="small">{b["days"]} days</text>')
    alt = " ".join(f"{b['name']}: average forecast {pct(b['forecast'])}, disturbed {pct(b['observed'])}." for b in bands)
    return f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(alt)}">{"".join(out)}</svg>'


def tables(s: dict) -> dict[str, tuple[list[str], list[list[str]]]]:
    n = s["events"]
    return {
        "watches": (["Warning raised at", "Days with a warning", f"Disturbed days caught, of {n}", "False alarms",
                     "Share of warnings that were false", "False alarms a year"],
                    [[pct(w["threshold"]), w["days"], w["hits"], w["false"], pct(w["false_share"]), f"{w['false_a_year']:.0f}"]
                     for w in s["watches"]]),
        "bands": (["NOAA's forecast", "Days", "Average forecast", "Disturbed days", "Share disturbed"],
                  [[b["name"], b["days"], pct(b["forecast"]), b["events"], pct(b["observed"])] for b in s["bands"]]),
        "missed": (["Day (UTC)", "NOAA's forecast", "Time disturbed"],
                   [[day(d["date"]), pct(d["p"]), f"{d['windows'] * 5 / 60:.1f} hours"] for d in s["missed"]]),
    }


def build() -> str:
    s = score(load())
    watch = next(w for w in s["watches"] if w["threshold"] == WATCH)
    low, high = s["bands"][0], s["bands"][-1]
    words = {
        "FIRST": day(s["first"]), "LAST": day(s["last"]), "DAYS": s["days"], "EVENTS": s["events"], "RATE": pct(s["rate"]),
        "WATCH": pct(WATCH), "WATCH_DAYS": watch["days"], "HITS": watch["hits"], "FALSE": watch["false"],
        "HIT_SHARE": pct(watch["hits"] / s["events"]), "FALSE_SHARE": pct(watch["false_share"]),
        "HIT_LOW": pct(watch["interval"][0]), "HIT_HIGH": pct(watch["interval"][1]), "MISSES": len(s["missed"]),
        "LOW_DAYS": low["days"], "LOW_EVENTS": low["events"], "HIGH_DAYS": high["days"], "HIGH_EVENTS": high["events"],
        "HIGH_FORECAST": pct(high["forecast"]),
        "SKILL": f"{s['skill']:.2f}".replace("-", "\u2212"), "ROC": f"{s['roc']:.2f}",
        "BRIER": f"{s['brier_pairs']:.3f}", "BRIER_YESTERDAY": f"{s['brier_same_as_yesterday']:.3f}",
        "CHART": chart(s["bands"]), **{"TABLE_" + k.upper(): table(*v) for k, v in tables(s).items()},
    }
    with open(TEMPLATE, encoding="utf-8") as fh:
        page = fh.read()
    for key, value in words.items():
        if "{{" + key + "}}" not in page:
            raise ValueError(f"the page does not use {key}")
        page = page.replace("{{" + key + "}}", str(value))
    if "{{" in page:
        raise ValueError("the page names a figure that is not computed")
    return page


if __name__ == "__main__":
    result = score(load())
    print(f"{result['days']} days, {result['events']} disturbed; skill {result['skill']:.3f}, ROC area {result['roc']:.3f}, "
          f"Brier {result['brier_pairs']:.4f} against {result['brier_same_as_yesterday']:.4f} for the day before")
    for head, rows in tables(result).values():
        print("\n" + " | ".join(head))
        for row in rows:
            print(" | ".join(map(str, row)))
