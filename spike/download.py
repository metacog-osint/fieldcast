"""Download the fixed RINEX observation and broadcast-nav files for the storm-replay test.

Sources: NOAA CORS on AWS (noaa-cors-pds) for observations, geodesy.noaa.gov for the daily GPS broadcast ephemeris.
Both are US government data. Existing files are skipped.

Usage: python -I download.py <data_dir>
"""
import datetime as dt
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

OBS_URL = "https://noaa-cors-pds.s3.amazonaws.com/rinex/{y}/{doy:03d}/{st}/{st}{doy:03d}0.{yy}o.gz"
NAV_URL = "https://geodesy.noaa.gov/corsdata/rinex/{y}/{doy:03d}/brdc{doy:03d}0.{yy}n.gz"


def fetch(url: str, dest: Path) -> str:
    if dest.exists() and dest.stat().st_size > 0:
        return f"have  {dest.name}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        tmp.replace(dest)
        return f"got   {dest.name} {dest.stat().st_size / 1e6:.1f} MB"
    except Exception as e:
        tmp.unlink(missing_ok=True)
        return f"MISS  {dest.name} ({e})"


def main(data_dir: str) -> None:
    root = Path(data_dir)
    jobs = []
    for day in config.DAYS:
        d = dt.date.fromisoformat(day)
        y, doy, yy = d.year, d.timetuple().tm_yday, f"{d.year % 100:02d}"
        jobs.append((NAV_URL.format(y=y, doy=doy, yy=yy), root / "nav" / f"brdc{doy:03d}0.{yy}n.gz"))
        for st in config.STATIONS:
            jobs.append((OBS_URL.format(y=y, doy=doy, st=st, yy=yy), root / "rinex" / str(y) / f"{doy:03d}" / f"{st}{doy:03d}0.{yy}o.gz"))
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(lambda j: fetch(*j), jobs))
    missing = [r for r in results if r.startswith("MISS")]
    total = sum(p.stat().st_size for p in root.rglob("*.gz"))
    print(f"{len(jobs)} files, {len(missing)} missing, {total / 1e6:.0f} MB on disk")
    for r in missing:
        print(r)


if __name__ == "__main__":
    main(sys.argv[1])
