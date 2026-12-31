# Pack 123 calendar pull (weekday)

- **Script:** `tools/calendar_pull.sh` (wraps `calendar_ingest.py`, then `python3 build.py`)
- **Schedule:** Mon–Fri 6:15 AM America/New_York, launchd agent
  `~/Library/LaunchAgents/com.pack123.calendar-pull.plist` (label `com.pack123.calendar-pull`)
- **Log:** `logs/calendar_pull.log`
- **Feeds (public ICS, no login):** `calendar_config.json` — Pack 83214, six den calendars, Example District ScoutCal 22907
- **Output:** `raw/<pack|den-*|district>/calendar_YYYYMMDD.ics`, `data/calendar.json`, rebuilt `site/`
- **Safety:** keeps the previous `data/calendar.json` (copy in `data/calendar.json.last-good`) if the ingest fails,
  returns 0 pack events, or drops more than 50% of pack events; the reason is logged and the site is not rebuilt.
- **Lock:** runs under `.feeds.lock` via `tools/run_locked.py` (waits up to 15 min, then skips).
  The hourly cron job `fetch_scoutbook_feed.sh` is not yet wrapped in that lock (macOS blocked the crontab edit
  pending an on-screen approval); they are 5 minutes apart and the pull takes ~2 seconds.

Run by hand: `tools/calendar_pull.sh` · run via launchd now: `launchctl kickstart gui/$(id -u)/com.pack123.calendar-pull`
Disable: `launchctl bootout gui/$(id -u)/com.pack123.calendar-pull`
