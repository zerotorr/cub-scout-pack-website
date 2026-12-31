# Cub Scout Pack Website & Leader Portal

Static website and leader-portal content builder built for a Cub Scout pack, built with Grok Build / Grok Bot.

> **Sanitized Public Copy:** This is a de-branded public copy. All Scout, parent, and leader names, contact details, rosters, auth/session files, audit logs, review records, calendar feed tokens, server paths, unit numbers, unit domains, and local place names have been removed or replaced with placeholders (the pack is shown as "Pack 123" in "Anytown"). Badge and icon images are generic placeholders.

## Stack
- Python 3 static site generator (`build.py`) and calendar ingestion (`calendar_ingest.py`)
- Markdown content under `content/public/` and `content/leader/`
- Static CSS/SVG assets under `static/`

## Running Locally with Sample Data
1. Copy `calendar_config.example.json` to `calendar_config.json`.
2. Build the site:
   ```bash
   python3 build.py
   ```
3. Preview locally:
   ```bash
   python3 -m http.server 8000 --directory site/public
   ```

## License
MIT
