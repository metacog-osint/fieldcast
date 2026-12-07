"""Download RINEX and nav files for the RTK test pairs and days (same NOAA sources as download.py).

Usage: python -I download_rtk.py <data_dir>
"""
import datetime as dt
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_rtk as cfg  # noqa: E402
from download import NAV_URL, OBS_URL, fetch  # noqa: E402


def main(data_dir: str) -> None:
    root = Path(data_dir)
    jobs = []
    for day in cfg.DAYS:
        d = dt.date.fromisoformat(day)
        y, doy, yy = d.year, d.timetuple().tm_yday, f"{d.year % 100:02d}"
        jobs.append((NAV_URL.format(y=y, doy=doy, yy=yy), root / "nav" / f"brdc{doy:03d}0.{yy}n.gz"))
        for st in cfg.STATIONS:
            jobs.append((OBS_URL.format(y=y, doy=doy, st=st, yy=yy), root / "rinex" / str(y) / f"{doy:03d}" / f"{st}{doy:03d}0.{yy}o.gz"))
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(lambda j: fetch(*j), jobs))
    got = [r for r in results if r.startswith("got")]
    missing = [r for r in results if r.startswith("MISS")]
    print(f"{len(jobs)} files: {len(got)} downloaded, {len(missing)} missing, the rest already on disk")
    for r in missing:
        print(r)


if __name__ == "__main__":
    main(sys.argv[1])
