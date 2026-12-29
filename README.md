# FieldCast

GNSS reliability context for RTK autosteer users in the Red River Valley, from publicly available information. A
program of The Intelligence Company (https://theintelligence.company).

Live page: https://metacog-osint.github.io/fieldcast/. The build is scheduled every hour, and GitHub runs it every few
hours in practice. The page works out the age of its data from the viewer's clock and marks a lane stale after 90
minutes.

## Lanes

| Lane | Source | What it shows |
|---|---|---|
| `nanu` | GPS NANUs from the US Coast Guard Navigation Center, via CelesTrak's archive | GPS satellite outages in force now, scheduled, and ended in the last 7 days, and the notices of the last 30 days |
| `drap` | NOAA SWPC D-Region Absorption Predictions | The highest HF frequency losing 1 dB to absorption over the valley (45-50N, 100-94W) and worldwide, with SWPC's X-ray and proton status |

D-RAP concerns HF radio and not the GPS band, and it is shown as context. Method notes are in the module docstrings of
`lanes/nanu.py` and `lanes/drap.py`. Times are stored in UTC and shown in the viewer's own time zone, with the zone
named and a Time settings menu.

A lane that fails keeps its last good copy, marked stale. CelesTrak may open a new year's list of notices some days into
January. Until then the page shows last year's notices and says so.

```bash
python lanes/build.py                          # collect both lanes; writes output/lanes.json and output/index.html
python -m unittest discover -s lanes/tests     # offline tests on saved replies
```

Standard library only. NANU texts are cached in `data/nanu/` (kept in the Actions cache between runs).

## Research scripts

`spike/` holds the storm-replay and forecast-skill scripts behind the program: dual-frequency carrier-phase TEC and
5-minute ROTI from NOAA CORS observation files (`spike/roti.py`), RTK runs on station pairs with RTKLIB
(`spike/run_rtk.py`), and evaluation against fixed thresholds (`spike/evaluate*.py`). They need numpy and matplotlib,
and the downloads are large. Nothing in `spike/` runs in the scheduled build.

The fixed values are in `spike/config*.py` and `spike/rtk.conf`. The project's notes record the thresholds as set before
the results were scored. No public timestamp shows this, because the repository's history starts on 7 December 2026,
after the tests. The notes also record one change: the RTKLIB settings in `spike/rtk.conf` were changed once, after
trials on quiet days and before any storm day was run.

## Licence

Code: GNU AGPL-3.0 (`LICENSE`). Shared files and data sources: `NOTICE`.
