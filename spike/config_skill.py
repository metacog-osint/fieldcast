"""Fixed settings for the forecast-skill hindcast. The project's notes record these as set on 3 Dec 2026, before
scoring; no public timestamp shows it. Do not edit."""
import datetime as dt

VALLEY = ["ndfa", "ndhi", "mndn", "mnhk"]
FIRST_DAY = dt.date(2024, 1, 2)
LAST_DAY = dt.date(2025, 12, 31)
DAYS = [(FIRST_DAY + dt.timedelta(n)).isoformat() for n in range((LAST_DAY - FIRST_DAY).days + 1)]

MIN_STATIONS_PER_WINDOW = 2
MIN_VALID_WINDOWS = 200      # per station, for the station to count toward the day
MIN_STATIONS_PER_DAY = 2
E1_WINDOWS = 12              # one hour
E2_WINDOWS = 36              # three hours
WATCH = 0.30                 # S2 threshold on P_mid
THRESHOLDS = [0.20, 0.30, 0.50]
BINS = [(0.0, 0.10), (0.10, 0.25), (0.25, 0.50), (0.50, 1.01)]
