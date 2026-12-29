"""GPS NANU lane: satellite outage notices (Notice Advisory to NAVSTAR Users).

Source: the NANUs issued by the US Coast Guard Navigation Center (NAVCEN) for the GPS Master Control Station,
read from CelesTrak's mirror (celestrak.org/GPS/NANU/<year>/), which keeps every message as plain text. NAVCEN's own
site refuses scripted requests (HTTP 403), so the lane reads the mirror and credits both. NANUs are US government
works.

The lane turns the messages into outages: active now, scheduled, and ended in the last 7 days.

Rules, from the NANU types CelesTrak documents (celestrak.org/GPS/NANU/description.php):
- A message whose REFERENCE NANU names an earlier message supersedes it (FCSTSUMM, FCSTCANC, FCSTRESCD,
  FCSTEXTD, UNUSABLE and DECOM all reference the message they close, move or extend).
- Open outage types: FCSTDV, FCSTMX, FCSTUUFN, FCSTRESCD, FCSTEXTD (scheduled) and UNUSUFN (unscheduled). One
  that no later message supersedes is still in force.
- Closed outage types, with exact times: FCSTSUMM, UNUSABLE, UNUNOREF.
- FCSTCANC cancels its reference and is not an outage itself.
- DECOM removes a satellite from the constellation; it closes every outage of that satellite that began before it.
  A satellite can return to service and be decommissioned again, so each DECOM counts and not only the first.
- Other notices (GENERAL, LEAPSEC, LAUNCH, USABINIT, DECOM) are listed as notices.

The lane reads the index of this year and of last year. CelesTrak may not have made a new year's index in the first
weeks of January, so a 404 for it is accepted until 31 January and named in the output. Any other failure of either
index stops the lane, and the page then keeps its last good copy: a missing index could hide an open outage.

Stdlib only. Times are stored as UTC ISO 8601 strings ending in Z.
"""
from __future__ import annotations

import datetime as dt
import html
import os
import re
import time
import urllib.error
import urllib.request

BASE = "https://celestrak.org/GPS/NANU/"
UA = "tic-fieldcast/0.1 (research; +https://theintelligence.company)"
OPEN_TYPES = {"FCSTDV", "FCSTMX", "FCSTUUFN", "FCSTRESCD", "FCSTEXTD", "UNUSUFN"}
CLOSED_TYPES = {"FCSTSUMM", "UNUSABLE", "UNUNOREF"}
NOTICE_TYPES = {"GENERAL", "LEAPSEC", "LAUNCH", "USABINIT", "DECOM"}
# Only these types close, move or extend the message they reference; a GENERAL notice that names an outage doesn't.
SUPERSEDING_TYPES = {"FCSTSUMM", "FCSTCANC", "FCSTRESCD", "FCSTEXTD", "UNUSABLE", "DECOM"}
RECENT_DAYS = 7
NOTICE_DAYS = 30

TYPE_TEXT = {
    "FCSTDV": "scheduled orbit adjustment (delta-V)",
    "FCSTMX": "scheduled maintenance",
    "FCSTUUFN": "scheduled, until further notice",
    "FCSTRESCD": "scheduled outage, rescheduled",
    "FCSTEXTD": "scheduled outage, extended until further notice",
    "UNUSUFN": "unscheduled, until further notice",
    "FCSTSUMM": "scheduled outage, final times",
    "UNUSABLE": "unscheduled outage, final times",
    "UNUNOREF": "unscheduled outage, resolved before notice",
}

ROW = re.compile(r"<tr[^>]*>\s*<td>(\d{7})</td>\s*<td>(.*?)</td>\s*<td>([A-Z]+)</td>", re.S | re.I)
HREF = re.compile(r'href="([^"]+)"')
FIELD = re.compile(r"^\s*(?:1\.\s+)?([A-Z][A-Z ]+?):\s*(.*?)\s*$", re.M)
MONTHS = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}


def iso(t: dt.datetime | None) -> str | None:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def _safe_url(u: str) -> str | None:
    """Only links on celestrak.org are kept (FC-S1): a javascript: or off-site href from the index is dropped."""
    return u if u.startswith("https://celestrak.org/") else None


def parse_index(page: str) -> list[dict]:
    """Rows of a CelesTrak year index: number, subject, type, url, bad flag."""
    rows = []
    for num, cell, typ in ROW.findall(page):
        m = HREF.search(cell)
        subject = html.unescape(re.sub(r"<[^>]+>", "", cell)).strip()
        rows.append({
            "number": num,
            "subject": subject.replace("[BAD]", "").replace("[CORRECTED]", "").strip(),
            "type": typ.upper(),
            "url": _safe_url(urllib.request.urljoin(BASE, m.group(1))) if m else None,
            "bad": "[BAD]" in subject,
        })
    return rows


def _when(date_s: str | None, hhmm: str | None) -> dt.datetime | None:
    """'03 DEC 2026' + '1600' -> datetime UTC; None for UFN or N/A."""
    if not date_s or not hhmm or not re.fullmatch(r"\d{4}", hhmm.strip()):
        return None
    m = re.fullmatch(r"(\d{1,2})\s+([A-Z]{3})\s+(\d{4})", date_s.strip().upper())
    if not m or m.group(2) not in MONTHS:
        return None
    h, mi = int(hhmm[:2]), int(hhmm[2:])
    if h == 24 and mi == 0:  # some messages write midnight as 2400
        return dt.datetime(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)), tzinfo=dt.timezone.utc) + dt.timedelta(days=1)
    return dt.datetime(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)), h, mi, tzinfo=dt.timezone.utc)


def _dtg(s: str | None) -> dt.datetime | None:
    """NANU DTG '251657Z NOV 2026' -> datetime UTC."""
    m = re.fullmatch(r"(\d{2})(\d{2})(\d{2})Z\s+([A-Z]{3})\s+(\d{4})", (s or "").strip().upper())
    if not m or m.group(4) not in MONTHS:
        return None
    try:
        return dt.datetime(int(m.group(5)), MONTHS[m.group(4)], int(m.group(1)), int(m.group(2)), int(m.group(3)),
                           tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def parse_message(text: str) -> dict:
    """Fields of one NANU text. GENERAL and other free-text messages carry only number, type and text."""
    f = {k.strip(): v for k, v in FIELD.findall(text)}
    num = f.get("NANU NUMBER") or (re.search(r"\(NANU\)\s+(\d{7})", text) or [None, None])[1]
    typ = (f.get("NANU TYPE") or (re.search(r"NANU TYPE:\s*([A-Z]+)", text) or [None, ""])[1]).upper()
    subj = re.search(r"^SUBJ:\s*(.+)$", text, re.M)
    ref = f.get("REFERENCE NANU", "")
    msg = {
        "number": num,
        "type": typ,
        "subject": subj.group(1).strip() if subj else None,
        "issued": iso(_dtg(f.get("NANU DTG"))),
        "reference": ref if re.fullmatch(r"\d{7}", ref) else None,
        "svn": f.get("SVN") if (f.get("SVN") or "").isdigit() else None,
        "prn": str(int(f["PRN"])) if (f.get("PRN") or "").isdigit() else None,
        "start": iso(_when(f.get("START CALENDAR DATE"), f.get("START TIME ZULU"))),
        "stop": iso(_when(f.get("STOP CALENDAR DATE"), f.get("STOP TIME ZULU"))),
    }
    if typ in NOTICE_TYPES and typ != "DECOM" or not msg["subject"]:
        body = re.sub(r"\s+", " ", text.split("POC:")[0])
        msg["text"] = body.strip()[:600]
    return msg


def _t(s: str | None) -> dt.datetime | None:
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc) if s else None


def classify(messages: list[dict], now: dt.datetime) -> dict:
    """Outages active now, scheduled, ended in the last RECENT_DAYS days; notices from the last NOTICE_DAYS."""
    by_num = {m["number"]: m for m in messages if m.get("number")}
    superseded: dict[str, str] = {}
    for m in messages:
        if m.get("reference") and m["reference"] in by_num and m["type"] in SUPERSEDING_TYPES:
            superseded[m["reference"]] = m["number"]
    decom: dict[str, list[dt.datetime]] = {}
    for m in messages:
        if m["type"] == "DECOM" and m.get("svn"):
            when = _t(m.get("start")) or _t(m.get("issued"))
            if when:
                decom.setdefault(m["svn"], []).append(when)

    active, scheduled, recent, notices = [], [], [], []
    for m in sorted(messages, key=lambda x: x.get("number") or ""):
        typ, start, stop = m["type"], _t(m.get("start")), _t(m.get("stop"))
        row = {k: m.get(k) for k in ("number", "type", "svn", "prn", "start", "stop", "issued", "subject")}
        row["meaning"] = TYPE_TEXT.get(typ, typ)
        row["until_further_notice"] = stop is None
        if typ in OPEN_TYPES and m["number"] not in superseded:
            if start and any(when >= start for when in decom.get(m.get("svn"), [])):
                continue  # satellite removed from the constellation after the outage began; closed by DECOM
            if start and start > now:
                scheduled.append(row)
            elif stop is None or stop > now:
                active.append(row)
            elif stop and now - stop <= dt.timedelta(days=RECENT_DAYS):
                row["note"] = "ended as scheduled; no final-times message yet"
                recent.append(row)
        elif typ in CLOSED_TYPES and stop and dt.timedelta(0) <= now - stop <= dt.timedelta(days=RECENT_DAYS):
            recent.append(row)
        elif typ in NOTICE_TYPES:
            when = _t(m.get("issued")) or start
            if when and dt.timedelta(0) <= now - when <= dt.timedelta(days=NOTICE_DAYS):
                row["text"] = m.get("text")
                notices.append(row)
    return {"active": active, "scheduled": scheduled, "recent": recent, "notices": notices}


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def collect(now: dt.datetime, cache_dir: str, fetch=_get, pause: float = 0.3) -> dict:
    """Read this year's and last year's indexes, fetch each message once (messages never change; cached on disk)."""
    os.makedirs(cache_dir, exist_ok=True)
    rows = parse_index(fetch(f"{BASE}{now.year - 1}/"))
    if not rows:
        raise ValueError(f"the {now.year - 1} index holds no notices")
    missing_index = None
    try:
        rows += parse_index(fetch(f"{BASE}{now.year}/"))
    except urllib.error.HTTPError as e:
        if e.code != 404 or now.month != 1:
            raise
        missing_index = now.year
        print(f"nanu: CelesTrak has no index for {now.year} yet; reading {now.year - 1} only")
    messages = []
    for r in rows:
        if r["bad"] or not r["url"]:
            continue
        path = os.path.join(cache_dir, f"nanu.{r['number']}.txt")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        else:
            text = fetch(r["url"])
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            time.sleep(pause)
        m = parse_message(text)
        m["number"] = m["number"] or r["number"]
        m["type"] = m["type"] or r["type"]
        m["subject"] = m["subject"] or r["subject"]
        m["url"] = r["url"]
        messages.append(m)
    out = classify(messages, now)
    for group in out.values():
        for row in group:
            row["url"] = next((m["url"] for m in messages if m["number"] == row["number"]), None)
    latest = max((m["number"] for m in messages), default=None)
    return {
        "lane": "nanu",
        "fetched_at": iso(now),
        "messages_read": len(messages),
        "latest_nanu": latest,
        "covers_from": f"{now.year - 1}-01-01",
        "missing_index": missing_index,
        **out,
        "source": {
            "publisher": "US Coast Guard Navigation Center (NAVCEN), for the GPS Master Control Station",
            "via": "CelesTrak NANU archive (celestrak.org/GPS/NANU/)",
            "url": "https://celestrak.org/GPS/NANU/",
            "origin_url": "https://www.navcen.uscg.gov/",
            "licence": "US government work, public domain",
        },
    }
