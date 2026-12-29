"""Fixed station and day lists for the storm-replay test. The project's notes record these as set on 29 Oct 2026,
before scoring; no public timestamp shows it. Do not edit."""

BANDS = {
    "valley": ["ndfa", "ndhi", "mndn", "mnhk"],
    "twincities": ["mnok", "mnka"],
    "cornbelt": ["iaam", "iamd", "nedr"],
}
STATIONS = [s for band in BANDS.values() for s in band]

STORM = ["2024-05-08", "2024-05-09", "2024-05-10", "2024-05-11", "2024-05-12", "2024-05-13", "2024-05-14"]
STORM_PEAK = ["2024-05-10", "2024-05-11"]
QUIET = ["2024-04-24", "2024-04-25", "2024-05-22", "2024-06-12"]
G2 = ["2024-06-07", "2024-08-17", "2024-08-28", "2025-04-05", "2025-05-17", "2025-05-29", "2025-08-09", "2025-09-01"]
REPLICATION = ["2024-10-10", "2024-10-11"]
DAYS = STORM + QUIET + G2 + REPLICATION

ELEV_MASK_DEG = 30.0
WINDOW_S = 300
MIN_ROT_PER_WINDOW = 5
MIN_SATS = 4
DISTURBED_ROTI = 0.5  # TECU/min, on the station median
MW_JUMP_CYCLES = 4.0
ROT_SLIP_TECU_MIN = 20.0
MAX_GAP_S = 45.0
