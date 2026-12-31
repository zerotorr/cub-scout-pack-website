#!/bin/bash
# Weekday Pack 123 Scoutbook calendar pull (cron: Mon-Fri 6:15 AM America/New_York).
#  1. fetch pack, den-* and district ICS feeds (public URLs, no login) -> raw/<feed>/calendar_YYYYMMDD.ics
#  2. rebuild data/calendar.json (calendar_ingest.py)
#  3. sanity-check: keep the last good calendar.json if the fetch fails, returns 0 pack events,
#     or drops more than 50% of pack events versus the previous file
#  4. python3 build.py so the public and leader calendars refresh
# Runs under the shared lock .feeds.lock (same lock the hourly fetch_scoutbook_feed.sh cron entry uses).
# Log: logs/calendar_pull.log
set -uo pipefail
BASE="$(cd "$(dirname "$0")/.." && pwd)"
PY=/opt/homebrew/bin/python3; [ -x "$PY" ] || PY=python3
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH" TZ=America/New_York
LOG="$BASE/logs/calendar_pull.log"; mkdir -p "$BASE/logs"
if [ -z "${PACK123_FEEDS_LOCKED:-}" ]; then
  exec "$PY" "$BASE/tools/run_locked.py" "$BASE/.feeds.lock" --wait 900 -- "$0" "$@" >>"$LOG" 2>&1
fi
log(){ echo "$(date '+%F %T %Z') $*"; }
cd "$BASE" || exit 1
CAL=data/calendar.json; GOOD=data/calendar.json.last-good
count(){ "$PY" -c 'import json,sys
try: print(len(json.load(open(sys.argv[1])).get("pack_events") or []))
except Exception: print(-1)' "$1"; }
log "start"
[ -f "$CAL" ] && cp -p "$CAL" "$GOOD"
before=$( [ -f "$GOOD" ] && count "$GOOD" || echo 0 )
out=$("$PY" calendar_ingest.py 2>&1); rc=$?
echo "$out" | sed 's/^/  ingest: /'
after=$(count "$CAL")
reason=""
if [ $rc -ne 0 ]; then reason="ingest failed (exit $rc)"
elif [ "$after" -le 0 ]; then reason="0 pack events returned"
elif [ "$before" -gt 0 ] && [ $((after * 2)) -lt "$before" ]; then reason="pack events dropped >50% ($before -> $after)"
fi
if [ -n "$reason" ]; then
  [ -f "$GOOD" ] && cp -p "$GOOD" "$CAL"
  log "KEPT last good calendar.json ($before pack events): $reason"
  status=1
else
  log "calendar.json updated: pack events $before -> $after; $(echo "$out" | tail -1)"
  status=0
fi
if [ $status -eq 0 ]; then
  if b=$("$PY" build.py 2>&1); then log "build ok: $(echo "$b" | head -1)"; else log "BUILD FAILED"; echo "$b" | tail -20 | sed 's/^/  build: /'; status=2; fi
fi
log "done (status $status)"
exit $status
