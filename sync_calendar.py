#!/usr/bin/env python3
"""Sync the Pack calendar (Scouting America ICS feed) + Anytown school dates.

Writes portal/data/calendar.json, which build.py renders into the leader
dashboard calendar.

Source:  https://api.scouting.org/advancements/events/calendar/83214  (Pack 0123)
School:  2026-2027 Local Schools Calendar (PDF) — dates curated below.
"""

import datetime as dt
import json
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
FEED = "https://api.scouting.org/advancements/events/calendar/83214"
EASTERN = ZoneInfo("America/New_York")

# Key 2026-2027 Example County Public Schools dates, curated from the official
# PDF. Verify against the current district calendar each year.
ANYTOWN = [
    ("2026-07-27", "2026-07-31", "New Licensed Staff Professional Learning Week"),
    ("2026-08-03", "2026-08-07", "Staff Work / Professional Learning Week"),
    ("2026-08-05", "2026-08-06", "Open House"),
    ("2026-08-10", "2026-08-10", "No School - Staff Work Day"),
    ("2026-08-11", "2026-08-11", "Transition Day (K, 6th, 9th)"),
    ("2026-08-12", "2026-08-12", "First Day of School - All Grades"),
    ("2026-09-04", "2026-09-07", "Labor Day Break"),
    ("2026-09-21", "2026-09-21", "Holiday: Yom Kippur"),
    ("2026-10-12", "2026-10-12", "No School - Professional Learning Day"),
    ("2026-10-15", "2026-10-15", "End 1st Nine Weeks"),
    ("2026-10-16", "2026-10-16", "No School - Staff Work Day"),
    ("2026-10-19", "2026-10-19", "No School - Parent/Teacher Conferences"),
    ("2026-11-03", "2026-11-03", "Holiday: Election Day"),
    ("2026-11-11", "2026-11-11", "Holiday: Veterans Day"),
    ("2026-11-25", "2026-11-27", "Thanksgiving Break"),
    ("2026-12-18", "2026-12-18", "End 1st Semester"),
    ("2026-12-21", "2026-12-31", "Winter Break"),
    ("2027-01-01", "2027-01-01", "Winter Break"),
    ("2027-01-04", "2027-01-04", "No School - Staff Work Day"),
    ("2027-01-05", "2027-01-05", "No School - Professional Learning Day"),
    ("2027-01-06", "2027-01-06", "Second Semester Begins"),
    ("2027-01-18", "2027-01-18", "Holiday: MLK, Jr. Day"),
    ("2027-02-12", "2027-02-12", "No School - Professional Learning Day"),
    ("2027-02-15", "2027-02-15", "Holiday: President's Day"),
    ("2027-03-10", "2027-03-10", "Holiday: Eid al-Fitr"),
    ("2027-03-19", "2027-03-19", "End 3rd Nine Weeks"),
    ("2027-03-22", "2027-03-26", "Spring Break"),
    ("2027-03-29", "2027-03-29", "No School - Staff Work Day"),
    ("2027-05-26", "2027-05-26", "End 4th Nine Weeks / Last Day of School"),
]


def _unfold(text: str) -> list:
    lines = []
    for raw in text.splitlines():
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def _unescape(value: str) -> str:
    return (value.replace("\\n", "\n").replace("\\N", "\n")
            .replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\"))


def _parse_dt(value: str, tzid: str = None):
    value = value.strip()
    if value.endswith("Z"):
        when = dt.datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc)
        return when.astimezone(EASTERN)
    if "T" in value:
        when = dt.datetime.strptime(value, "%Y%m%dT%H%M%S")
        return when.replace(tzinfo=EASTERN)
    return dt.datetime.strptime(value, "%Y%m%d").replace(tzinfo=EASTERN)


def fetch_ics(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Pack123-portal/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8", "replace")


def parse_events(ics: str) -> list:
    events = []
    block = None
    for line in _unfold(ics):
        if line == "BEGIN:VEVENT":
            block = {}
            continue
        if line == "END:VEVENT":
            if block and block.get("dtstart") and block.get("summary"):
                events.append(block)
            block = None
            continue
        if block is None or ":" not in line:
            continue
        key, value = line.split(":", 1)
        name = key.split(";", 1)[0].upper()
        if name == "DTSTART":
            block["dtstart"] = _parse_dt(value, key)
        elif name == "DTEND":
            block["dtend"] = _parse_dt(value, key)
        elif name == "SUMMARY":
            block["summary"] = _unescape(value)
        elif name == "LOCATION":
            block["location"] = _unescape(value)
        elif name == "URL":
            block["url"] = value.strip()
    return events


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    ics = fetch_ics(FEED)
    events = parse_events(ics)
    pack = []
    for e in events:
        start = e["dtstart"]
        end = e.get("dtend", start)
        pack.append({
            "title": e["summary"],
            "start": start.date().isoformat(),
            "end": end.date().isoformat(),
            "start_time": start.strftime("%H:%M"),
            "all_day": start.strftime("%H:%M") == "00:00" and end.strftime("%H:%M") == "00:00",
            "location": e.get("location", ""),
            "url": e.get("url", ""),
        })
    pack.sort(key=lambda x: (x["start"], x["start_time"]))

    school = [
        {"start": s, "end": e, "title": t} for s, e, t in ANYTOWN
    ]
    out = {
        "generated": dt.date.today().isoformat(),
        "source": FEED,
        "pack_events": pack,
        "school_dates": school,
    }
    # Merge the dashboard's manual events store (2026-10-15): data/manual_events.json
    # holds Annual Plan entries that are not in the Scoutbook calendar.
    try:
        manual = json.loads((DATA / "manual_events.json").read_text(encoding="utf-8")).get("events", [])
    except (OSError, ValueError):
        manual = []
    out["pack_events"] = sorted(pack + manual, key=lambda x: (x["start"], x.get("start_time") or ""))
    (DATA / "calendar.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"synced {len(pack)} pack events + {len(school)} school dates -> data/calendar.json")


if __name__ == "__main__":
    main()
