"""RINEX 2.11 GPS observation reader, broadcast-orbit elevation, and ROTI per 5-minute window.

ROTI (rate-of-TEC index) is the standard deviation of the rate of change of slant TEC (TECU/min) over a short
window, here 5 minutes of 30-second data. Times are GPS time, which runs 18 s ahead of UTC in 2024-2025; windows
are labelled as if GPS time were UTC, which is close enough for 5-minute windows and 3-hour Kp bins.
"""
import datetime as dt
import gzip
import math
from collections import defaultdict

import numpy as np

C = 299792458.0
F1, F2 = 1575.42e6, 1227.60e6
LAM1, LAM2 = C / F1, C / F2
LAMW = C / (F1 - F2)
K_TECU = 40.3e16 * (1 / F2**2 - 1 / F1**2)  # metres of geometry-free phase per TECU (about 0.105)
MU = 3.986005e14
OMEGA_E = 7.2921151467e-5
GPS_EPOCH = dt.datetime(1980, 1, 6)


def _d(s: str) -> float:
    s = s.strip().replace("D", "E").replace("d", "e")
    return float(s) if s else 0.0


# ---------------------------------------------------------------- broadcast ephemeris

def read_nav(path) -> dict:
    """GPS RINEX 2 navigation file -> {prn: [ephemeris dict, ...]} sorted by toe (absolute GPS seconds)."""
    with gzip.open(path, "rt", errors="replace") as f:
        for line in f:
            if "END OF HEADER" in line:
                break
        lines = [ln.rstrip("\n").ljust(80) for ln in f if ln.strip()]
    eph = defaultdict(list)
    for i in range(0, len(lines) - 7, 8):
        r = lines[i:i + 8]
        try:
            prn = int(r[0][0:2])
            v = [[_d(r[k][3 + 19 * j:22 + 19 * j]) for j in range(4)] for k in range(1, 8)]
        except ValueError:
            continue
        e = {
            "crs": v[0][1], "dn": v[0][2], "m0": v[0][3],
            "cuc": v[1][0], "e": v[1][1], "cus": v[1][2], "sqrta": v[1][3],
            "toe": v[2][0], "cic": v[2][1], "omega0": v[2][2], "cis": v[2][3],
            "i0": v[3][0], "crc": v[3][1], "omega": v[3][2], "omegadot": v[3][3],
            "idot": v[4][0], "week": v[4][2], "health": v[5][1],
        }
        if e["sqrta"] < 1000:
            continue
        e["toe_abs"] = e["week"] * 604800.0 + e["toe"]
        eph[prn].append(e)
    for prn in eph:
        eph[prn].sort(key=lambda e: e["toe_abs"])
    return eph


def sat_xyz(e: dict, t: np.ndarray) -> np.ndarray:
    """ECEF position (m) of a GPS satellite at absolute GPS times t, from one broadcast ephemeris (IS-GPS-200)."""
    a = e["sqrta"] ** 2
    tk = t - e["toe_abs"]
    n = math.sqrt(MU / a**3) + e["dn"]
    m = e["m0"] + n * tk
    ecc = e["e"]
    ea = m.copy()
    for _ in range(10):
        ea = m + ecc * np.sin(ea)
    nu = np.arctan2(math.sqrt(1 - ecc**2) * np.sin(ea), np.cos(ea) - ecc)
    phi = nu + e["omega"]
    s2, c2 = np.sin(2 * phi), np.cos(2 * phi)
    u = phi + e["cus"] * s2 + e["cuc"] * c2
    r = a * (1 - ecc * np.cos(ea)) + e["crs"] * s2 + e["crc"] * c2
    inc = e["i0"] + e["cis"] * s2 + e["cic"] * c2 + e["idot"] * tk
    xp, yp = r * np.cos(u), r * np.sin(u)
    om = e["omega0"] + (e["omegadot"] - OMEGA_E) * tk - OMEGA_E * e["toe"]
    return np.stack([
        xp * np.cos(om) - yp * np.cos(inc) * np.sin(om),
        xp * np.sin(om) + yp * np.cos(inc) * np.cos(om),
        yp * np.sin(inc),
    ], axis=-1)


def elevations(eph_list: list, t: np.ndarray, sta_xyz, lat_deg: float, lon_deg: float) -> np.ndarray:
    """Elevation (deg) of one satellite at times t, using the healthy ephemeris nearest in time."""
    eph_list = [e for e in eph_list if e["health"] == 0] or eph_list
    toes = np.array([e["toe_abs"] for e in eph_list])
    idx = np.abs(t[:, None] - toes[None, :]).argmin(axis=1)
    pos = np.empty((len(t), 3))
    for k in np.unique(idx):
        sel = idx == k
        pos[sel] = sat_xyz(eph_list[k], t[sel])
    d = pos - np.asarray(sta_xyz, dtype=float)
    la, lo = math.radians(lat_deg), math.radians(lon_deg)
    east = -math.sin(lo) * d[:, 0] + math.cos(lo) * d[:, 1]
    north = -math.sin(la) * math.cos(lo) * d[:, 0] - math.sin(la) * math.sin(lo) * d[:, 1] + math.cos(la) * d[:, 2]
    up = math.cos(la) * math.cos(lo) * d[:, 0] + math.cos(la) * math.sin(lo) * d[:, 1] + math.sin(la) * d[:, 2]
    return np.degrees(np.arctan2(up, np.hypot(east, north)))


# ---------------------------------------------------------------- observations

def read_obs(path) -> tuple[dict, dict]:
    """RINEX 2.11 observation file -> (header, {prn: {t, L1, L2, C1, P2, lli1, lli2}}), GPS satellites only."""
    header = {"types": []}
    rows = defaultdict(list)
    day_cache = {}
    with gzip.open(path, "rt", errors="replace") as f:
        for line in f:
            label = line[60:].strip()
            if label == "# / TYPES OF OBSERV":
                header["types"] += [line[6 + 6 * k:12 + 6 * k].strip() for k in range(9) if line[6 + 6 * k:12 + 6 * k].strip()]
            elif label == "APPROX POSITION XYZ":
                header["xyz"] = [float(x) for x in line[:42].split()]
            elif label == "END OF HEADER":
                break
        types = header["types"]
        nt = len(types)
        nlines = (nt + 4) // 5
        col = {name: types.index(name) for name in types}
        i_l1, i_l2 = col.get("L1"), col.get("L2")
        i_c1 = col.get("C1", col.get("P1"))
        i_p2 = col.get("P2", col.get("C2"))
        if i_l1 is None or i_l2 is None:
            raise ValueError(f"no L1/L2 in {path}")
        while True:
            line = f.readline()
            if not line:
                break
            if not line.strip():
                continue
            try:
                yy, mo, dd = int(line[1:3]), int(line[4:6]), int(line[7:9])
                hh, mi, ss = int(line[10:12]), int(line[13:15]), float(line[15:26])
                flag, n = int(line[26:29]), int(line[29:32])
            except ValueError:
                continue
            if flag > 1:
                for _ in range(n):
                    f.readline()
                continue
            sats = [line[32 + 3 * k:35 + 3 * k] for k in range(12)]
            while len([s for s in sats if s.strip()]) < n:
                cont = f.readline()
                sats += [cont[32 + 3 * k:35 + 3 * k] for k in range(12)]
            sats = [s for s in sats if s.strip()][:n]
            key = (yy, mo, dd)
            if key not in day_cache:
                day_cache[key] = (dt.datetime(2000 + yy, mo, dd) - GPS_EPOCH).total_seconds()
            t = day_cache[key] + hh * 3600 + mi * 60 + ss
            for s in sats:
                fields = []
                for _ in range(nlines):
                    fields.append(f.readline().rstrip("\n").ljust(80))
                if s[0] not in "G ":
                    continue
                rec = "".join(fl[:80] for fl in fields)

                def val(i):
                    if i is None:
                        return math.nan
                    v = rec[16 * i:16 * i + 14].strip()
                    return float(v) if v else math.nan

                def lli(i):
                    c = rec[16 * i + 14:16 * i + 15].strip()
                    return int(c) if c.isdigit() else 0

                rows[int(s[1:])].append((t, val(i_l1), val(i_l2), val(i_c1), val(i_p2), lli(i_l1), lli(i_l2)))
    data = {}
    for prn, rs in rows.items():
        a = np.array(rs)
        data[prn] = {"t": a[:, 0], "L1": a[:, 1], "L2": a[:, 2], "C1": a[:, 3], "P2": a[:, 4],
                     "lli1": a[:, 5].astype(int), "lli2": a[:, 6].astype(int)}
    return header, data


# ---------------------------------------------------------------- ROTI

def station_windows(obs: dict, eph: dict, sta_xyz, lat: float, lon: float, cfg) -> tuple[dict, dict]:
    """Per 5-minute window: per-satellite ROTI list. Returns ({window_start: [roti, ...]}, qc counts)."""
    qc = defaultdict(int)
    win = defaultdict(list)
    for prn, d in obs.items():
        if prn not in eph:
            qc["no_ephemeris"] += 1
            continue
        ok = np.isfinite(d["L1"]) & np.isfinite(d["L2"]) & (d["L1"] != 0) & (d["L2"] != 0)
        t = d["t"][ok]
        if len(t) < 2:
            continue
        gf = (d["L1"][ok] * LAM1 - d["L2"][ok] * LAM2) / K_TECU
        mw = (d["L1"][ok] - d["L2"][ok]) - (F1 * d["C1"][ok] + F2 * d["P2"][ok]) / ((F1 + F2) * LAMW)
        # A loss-of-lock flag set on most of a satellite's epochs is a receiver convention, not a slip (seen on the
        # GPS III satellites at NDFA). Ignore such a flag and rely on the Melbourne-Wubbena and rate checks.
        f1 = (d["lli1"][ok] & 1).astype(bool)
        f2 = (d["lli2"][ok] & 1).astype(bool)
        if f1.mean() > 0.5:
            f1[:] = False
            qc["lli_persistent_ignored"] += 1
        if f2.mean() > 0.5:
            f2[:] = False
            qc["lli_persistent_ignored"] += 1
        slip = f1 | f2
        el = elevations(eph[prn], t, sta_xyz, lat, lon)
        dt_s = np.diff(t)
        rot = np.diff(gf) / (dt_s / 60.0)
        dmw = np.abs(np.diff(mw))
        keep = np.ones(len(rot), dtype=bool)
        gap = dt_s > cfg.MAX_GAP_S
        lli_b = slip[1:]
        mw_b = np.isfinite(dmw) & (dmw > cfg.MW_JUMP_CYCLES)
        rot_b = np.abs(rot) > cfg.ROT_SLIP_TECU_MIN
        low = (el[1:] < cfg.ELEV_MASK_DEG) | (el[:-1] < cfg.ELEV_MASK_DEG)
        qc["rot_total"] += len(rot)
        qc["break_gap"] += int(gap.sum())
        qc["break_lli"] += int((lli_b & ~gap).sum())
        qc["break_mw"] += int((mw_b & ~gap & ~lli_b).sum())
        qc["break_rot"] += int((rot_b & ~gap & ~lli_b & ~mw_b).sum())
        keep &= ~(gap | lli_b | mw_b | rot_b | low)
        qc["rot_used"] += int(keep.sum())
        tw = (t[1:][keep] // cfg.WINDOW_S) * cfg.WINDOW_S
        r = rot[keep]
        if len(r) == 0:
            continue
        order = np.argsort(tw, kind="stable")
        tw, r = tw[order], r[order]
        starts, idx = np.unique(tw, return_index=True)
        for k, w0 in enumerate(starts):
            seg = r[idx[k]: idx[k + 1] if k + 1 < len(idx) else len(r)]
            if len(seg) >= cfg.MIN_ROT_PER_WINDOW:
                win[float(w0)].append(float(np.std(seg)))
    return win, dict(qc)


def summarise(win: dict, cfg) -> list[dict]:
    """Station metric per window: median, 75th percentile and max of satellite ROTI, and count above threshold."""
    out = []
    for w0 in sorted(win):
        v = np.array(win[w0])
        if len(v) < cfg.MIN_SATS:
            continue
        out.append({
            "window_gps": w0,
            "utc": (GPS_EPOCH + dt.timedelta(seconds=w0)).strftime("%Y-%m-%dT%H:%M"),
            "n_sats": len(v),
            "median": round(float(np.median(v)), 4),
            "p75": round(float(np.percentile(v, 75)), 4),
            "max": round(float(v.max()), 4),
            "n_over": int((v > cfg.DISTURBED_ROTI).sum()),
        })
    return out
