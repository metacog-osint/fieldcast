"""Fixed pairs and days for the RTK test. The project's notes record these as set on 29 Oct 2026, before scoring;
no public timestamp shows it. Do not edit."""

PAIRS = [  # (name, base, rover, region)
    ("hallock-donaldson", "mnhk", "mndn", "valley"),
    ("fargo-rothsay", "ndfa", "mnrt", "valley"),
    ("eyota-stewartville", "mney", "mnsv", "semn"),
    ("councilbluffs-omaha", "iacb", "neom", "cornbelt"),
]
STATIONS = sorted({s for _, b, r, _ in PAIRS for s in (b, r)})

STORM = ["2024-05-10", "2024-05-11", "2024-05-12"]
STORM_PEAK = ["2024-05-10", "2024-05-11"]
REPLICATION = ["2024-10-10", "2024-10-11"]
QUIET = ["2024-05-22", "2024-06-13", "2024-06-21", "2024-06-22"]
G2 = ["2024-06-07", "2024-08-17", "2024-08-28", "2025-04-05", "2025-05-17", "2025-05-29", "2025-08-09", "2025-09-01"]
DAYS = STORM + REPLICATION + QUIET + G2

USABLE_HORIZ_M = 0.05
SATURDAY_UTC = ("2024-05-11T10:00", "2024-05-11T13:00")
