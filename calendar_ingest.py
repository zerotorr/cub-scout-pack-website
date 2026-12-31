#!/usr/bin/env python3
"""Fetch Pack (ScoutBook) + Example District (ScoutCal) ICS -> data/calendar.json.
Usage: python3 calendar_ingest.py [--offline]   (offline = reuse today's raw/*.ics)
Config: calendar_config.json (example_scoutcal_id is the ONLY place the ScoutCal id lives)."""
import json, re, sys, urllib.request, datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo
BASE = Path(__file__).resolve().parent
CFG = json.loads((BASE / "calendar_config.json").read_text())
TZ = ZoneInfo(CFG.get("tz", "America/New_York"))
RAW = BASE / "raw"; OUT = BASE / "data" / "calendar.json"

def fetch(name, url):
    p = RAW / name / f"calendar_{dt.date.today():%Y%m%d}.ics"
    p.parent.mkdir(parents=True, exist_ok=True)
    if "--offline" not in sys.argv or not p.exists():
        data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "curl/8.5.0"}), timeout=30).read()
        if b"BEGIN:VCALENDAR" not in data: raise SystemExit(f"{name}: not ICS")
        p.write_bytes(data)
    return p.read_text(encoding="utf-8", errors="replace")

def unesc(s): return s.replace("\\n", " ").replace("\\N", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\").strip()

def parse_dt(val, params):
    if "VALUE=DATE" in params or re.fullmatch(r"\d{8}", val):
        return dt.datetime.strptime(val[:8], "%Y%m%d").date(), True
    v = val.rstrip("Z"); d = dt.datetime.strptime(v[:15], "%Y%m%dT%H%M%S")
    if val.endswith("Z"): d = d.replace(tzinfo=dt.timezone.utc)
    else:
        m = re.search(r"TZID=([^;:]+)", params)
        try: d = d.replace(tzinfo=ZoneInfo(m.group(1)) if m else TZ)
        except Exception: d = d.replace(tzinfo=TZ)
    return d.astimezone(TZ), False

def short(s, n=160):
    s = re.sub(r"<[^>]+>", " ", s); s = re.sub(r"https?://\S+", "", s)
    s = re.sub(r"\S+@\S+", "", s); s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + "…"

def parse(text, source):
    text = re.sub(r"\r?\n[ \t]", "", text); evs = []
    for blk in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.S):
        f = {}
        for line in blk.strip().splitlines():
            if ":" not in line: continue
            k, v = line.split(":", 1); name, _, params = k.partition(";")
            f.setdefault(name.upper(), (params, v.strip()))
        if "DTSTART" not in f: continue
        s, allday = parse_dt(f["DTSTART"][1], f["DTSTART"][0])
        e = parse_dt(f["DTEND"][1], f["DTEND"][0])[0] if "DTEND" in f else s
        if allday and e != s: e = e - dt.timedelta(days=1)  # DTEND exclusive
        ev = {"source": source, "uid": f.get("UID", ("", ""))[1],
              "title": unesc(f.get("SUMMARY", ("", "Event"))[1]),
              "start": s.isoformat(), "end": e.isoformat(), "all_day": allday,
              "location": unesc(f.get("LOCATION", ("", ""))[1])}
        if not allday: ev["start_time"] = s.strftime("%-I:%M %p")
        d = short(unesc(f.get("DESCRIPTION", ("", ""))[1]))  # ORGANIZER intentionally dropped
        if d: ev["description"] = d
        u = f.get("URL", ("", ""))[1]
        if u and source == "district": ev["url"] = u
        evs.append(ev)
    return sorted(evs, key=lambda x: x["start"])

def _merge_by_uid(primary, extras):
    """Keep pack events; add den-only events. Tag den source for chips."""
    seen = {e.get("uid") for e in primary if e.get("uid")}
    out = list(primary)
    for e in extras:
        uid = e.get("uid")
        if uid and uid in seen:
            continue
        if uid:
            seen.add(uid)
        out.append(e)
    return sorted(out, key=lambda x: x["start"])


def main():
    data = json.loads(OUT.read_text()) if OUT.exists() else {}
    pack = parse(fetch("pack", CFG["pack_ics_url"]), "pack")
    den_feeds = {}
    den_events = []
    for den in CFG.get("den_calendars") or []:
        key = den.get("key") or re.sub(r"[^a-z0-9]+", "-", den["name"].lower()).strip("-")
        url = den.get("ics_url")
        if not url:
            continue
        evs = parse(fetch(f"den-{key}", url), f"den:{key}")
        for e in evs:
            e["den"] = den.get("name") or key
        den_feeds[key] = url
        den_events.extend(evs)
    pack_merged = _merge_by_uid(pack, den_events)
    durl = CFG["district_ics_url_template"].format(id=CFG["example_scoutcal_id"])
    dist = parse(fetch("district", durl), "district")
    now = dt.datetime.now(TZ).replace(microsecond=0)
    data.update({"pack_events": pack_merged, "district_events": dist, "as_of": now.isoformat(),
                 "generated": now.strftime("%b %-d, %Y %-I:%M %p ET"),
                 "feeds": {"pack": CFG["pack_ics_url"], "district": durl, "dens": den_feeds},
                 "den_event_count": len(den_events),
                 "pack_only_count": len(pack)})
    data.setdefault("school_dates", [])
    OUT.parent.mkdir(exist_ok=True); OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    print(f"pack_events={len(pack_merged)} (pack_only={len(pack)} den_raw={len(den_events)}) "
          f"district_events={len(dist)} as_of={data['as_of']}")
if __name__ == "__main__": main()
