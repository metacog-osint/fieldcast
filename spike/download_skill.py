"""Download valley RINEX and broadcast nav for every hindcast day (part 3). Existing files are skipped.

Usage: python -I download_skill.py <data_dir>
"""
import datetime as dt
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_skill as cs  # noqa: E402
from download import NAV_URL, OBS_URL, fetch  # noqa: E402

# geodesy.noaa.gov now answers 410 Gone for these files; the same NOAA daily broadcast file is on the CORS bucket.
NAV_URL = "https://noaa-cors-pds.s3.amazonaws.com/rinex/{y}/{doy:03d}/brdc{doy:03d}0.{yy}n.gz"


def main(data_dir: str) -> None:
    root = Path(data_dir)
    jobs = []
    for day in cs.DAYS:
        d = dt.date.fromisoformat(day)
        y, doy, yy = d.year, d.timetuple().tm_yday, f"{d.year % 100:02d}"
        jobs.append((NAV_URL.format(y=y, doy=doy, yy=yy), root / "nav" / f"brdc{doy:03d}0.{yy}n.gz"))
        for st in cs.VALLEY:
            jobs.append((OBS_URL.format(y=y, doy=doy, st=st, yy=yy),
                         root / "rinex" / str(y) / f"{doy:03d}" / f"{st}{doy:03d}0.{yy}o.gz"))
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(lambda j: fetch(*j), jobs))
    missing = [r for r in results if r.startswith("MISS")]
    print(f"{len(jobs)} files, {len(missing)} missing")
    for r in missing:
        if "brdc" in r:
            print(r)


if __name__ == "__main__":
    main(sys.argv[1])
