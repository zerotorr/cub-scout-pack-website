#!/usr/bin/env python3
"""Parse Caddy JSON access logs for example.org and write a summary.

Unique visitors are counted by the first-party p123_vid cookie when present,
and fall back to IP when it is not. Unit Leader's Mini / LAN / Tailscale IPs listed
in data/visitor-log/exclude-ips.txt are counted separately. Bots and health
checks are excluded from the main totals.

Run by launchd (com.pack123.visitor-log) every 15 minutes.
"""
from __future__ import annotations

import ipaddress
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
LOG_DIR = Path("/Users/<USER>/apps/pack123-private/logs/caddy")
LOG_GLOB = "cubscoutpack123-access.log*"
EXCLUDE_FILE = Path("/Users/<USER>/apps/pack123-content/data/visitor-log/exclude-ips.txt")
OUT_PATH = Path("/Users/<USER>/apps/pack123-content/data/visitor-log/summary.json")
DAYS = 30

VID_RE = re.compile(
    r"p123_vid=([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
)
NAME_RE = re.compile(r"p123_name=([^;]+)")
BOT_RE = re.compile(
    r"(bot|crawler|spider|slurp|facebookexternalhit|pingdom|uptimerobot|"
    r"headlesschrome|wget|curl|python-requests|go-http-client|httpclient|"
    r"libwww|preview|lighthouse|pagespeed|semrush|ahrefs|dotbot|yandex|"
    r"baidu|duckduckbot|bingpreview|linkedinbot|twitterbot|applebot|"
    r"googlebot|adsbot|bytespider|gptbot|chatgpt|claudebot|anthropic|"
    r"perplexity|ccbot|petalbot|ia_archiver|cloudflare-health|"
    r"monitor|scrapy|http.rb)",
    re.I,
)
ASSET_RE = re.compile(
    r"\.(?:css|js|mjs|map|png|jpe?g|gif|webp|svg|ico|woff2?|ttf|eot|"
    r"mp4|mp3|webm|pdf)(?:$|\?)",
    re.I,
)
HEALTH_PATHS = {
    "/health", "/ready", "/status",
    "/favicon.ico", "/robots.txt", "/apple-touch-icon.png", "/favicon-32.png",
}


def load_excludes():
    nets, labels = [], []
    if EXCLUDE_FILE.is_file():
        for raw in EXCLUDE_FILE.read_text().splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            try:
                nets.append(ipaddress.ip_network(line, strict=False))
                labels.append(line)
            except ValueError:
                print(f"skip bad exclude: {line}", file=sys.stderr)
    return nets, labels


def ip_in(ip_s: str, nets) -> bool:
    try:
        ip = ipaddress.ip_address(ip_s)
    except ValueError:
        return False
    return any(ip in n for n in nets)


def header(hdrs, *names):
    if not isinstance(hdrs, dict):
        return ""
    lower = {str(k).lower(): v for k, v in hdrs.items()}
    for n in names:
        v = lower.get(n.lower())
        if v:
            return v[0] if isinstance(v, list) else str(v)
    return ""


def client_ip(rec) -> str:
    req = rec.get("request") or {}
    hdrs = req.get("headers") or {}
    for cand in (
        rec.get("client_ip"),
        req.get("client_ip"),
        header(hdrs, "Cf-Connecting-IP"),
        (header(hdrs, "X-Forwarded-For") or "").split(",")[0].strip(),
        req.get("remote_ip"),
    ):
        if cand and cand not in ("", "unknown"):
            return str(cand)
    return "unknown"


def cookie_vals(cookie_hdr: str):
    vid, name = "", ""
    if cookie_hdr:
        m = VID_RE.search(cookie_hdr)
        if m:
            vid = m.group(1).lower()
        m = NAME_RE.search(cookie_hdr)
        if m:
            try:
                name = unquote(m.group(1).strip()).strip()
            except Exception:
                name = m.group(1)
            name = re.sub(r"[\x00-\x1f\x7f]", "", name)[:80]
    return vid, name


def visitor_key(vid: str, ip: str) -> str:
    return f"vid:{vid}" if vid else f"ip:{ip}"


def is_bot(ua: str, method: str, path: str) -> bool:
    if method == "HEAD":
        return True
    if not ua or ua == "-":
        return True
    if BOT_RE.search(ua):
        return True
    if path.startswith("/cdn-cgi/"):
        return True
    if path in HEALTH_PATHS:
        return True
    return False


def is_asset(path: str) -> bool:
    if ASSET_RE.search(path):
        return True
    if path.startswith(("/assets/", "/img/", "/static/", "/pack123/theme/")):
        return True
    return False


def is_leader_path(path: str) -> bool:
    return path == "/pack123" or path.startswith("/pack123/")


def bare_path(uri: str) -> str:
    p = urlparse(uri or "/")
    path = p.path or "/"
    if path != "/" and path.endswith("/"):
        path = path[:-1]
    return path


def device_from_ua(ua: str) -> str:
    if not ua:
        return "Unknown"
    ul = ua.lower()
    if "ipad" in ul:
        os_name = "iPad"
    elif "iphone" in ul or "ios" in ul:
        os_name = "iPhone"
    elif "android" in ul:
        os_name = "Android"
    elif "mac os" in ul or "macintosh" in ul:
        os_name = "macOS"
    elif "windows" in ul:
        os_name = "Windows"
    elif "cros" in ul:
        os_name = "ChromeOS"
    elif "linux" in ul:
        os_name = "Linux"
    else:
        os_name = "unknown OS"
    if "edg/" in ul or "edgios" in ul:
        browser = "Edge"
    elif "firefox/" in ul or "fxios" in ul:
        browser = "Firefox"
    elif "crios" in ul or "chrome/" in ul or "chromium" in ul:
        browser = "Chrome"
    elif "safari/" in ul and "chrome" not in ul:
        browser = "Safari"
    else:
        browser = "browser"
    return f"{browser} on {os_name}"


def et_from_ts(ts) -> datetime:
    try:
        return datetime.fromtimestamp(float(ts), tz=ET)
    except Exception:
        return datetime.now(tz=ET)


def fmt_et(dt: datetime) -> str:
    return dt.strftime("%b %-d, %Y, %-I:%M %p ET")


def iter_log_lines():
    if not LOG_DIR.is_dir():
        return
    files = sorted(LOG_DIR.glob(LOG_GLOB), key=lambda p: p.stat().st_mtime)
    for path in files:
        try:
            with path.open(encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if line:
                        yield line
        except OSError as exc:
            print(f"could not read {path}: {exc}", file=sys.stderr)


def build_summary():
    nets, labels = load_excludes()
    today = datetime.now(tz=ET).date()
    cutoff = today - timedelta(days=DAYS - 1)

    public_keys = defaultdict(set)
    portal_keys = defaultdict(set)
    local_public_keys = defaultdict(set)
    local_portal_keys = defaultdict(set)
    bots_by_day = Counter()
    page_views = Counter()
    page_uniques = defaultdict(set)
    signins = []
    last_signin_at = {}  # visitor_key -> (ts, index)

    for line in iter_log_lines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        req = rec.get("request") or {}
        host = (req.get("host") or "").split(":")[0].lower()
        if host not in ("example.org", "www.example.org"):
            continue
        dt = et_from_ts(rec.get("ts"))
        day = dt.date()
        if day < cutoff:
            continue
        method = (req.get("method") or "GET").upper()
        path = bare_path(req.get("uri") or "/")
        status = int(rec.get("status") or 0)
        hdrs = req.get("headers") or {}
        ua = header(hdrs, "User-Agent")
        vid, name = cookie_vals(header(hdrs, "Cookie"))
        ip = client_ip(rec)
        day_s = day.isoformat()
        key = visitor_key(vid, ip)
        local = ip_in(ip, nets)
        ts = float(rec.get("ts") or 0)

        if is_bot(ua, method, path):
            bots_by_day[day_s] += 1
            continue

        if method == "POST" and path == "/pack123/login" and status in (301, 302, 303, 307, 308):
            signins.append({
                "ts": ts,
                "time_et": fmt_et(dt),
                "ip": ip,
                "name": name,
                "device": device_from_ua(ua),
                "vid": vid,
                "local": local,
                "pages": [],
            })
            last_signin_at[key] = (ts, len(signins) - 1)

        if is_asset(path) or path in HEALTH_PATHS or status >= 400:
            continue

        leader = is_leader_path(path)
        if leader:
            (local_portal_keys if local else portal_keys)[day_s].add(key)
            prev = last_signin_at.get(key)
            if prev and ts >= prev[0]:
                pages = signins[prev[1]]["pages"]
                if path not in pages and path != "/pack123/login":
                    pages.append(path)
        else:
            (local_public_keys if local else public_keys)[day_s].add(key)
            if not local:
                page_views[path] += 1
                page_uniques[path].add(key)

    days = []
    d = cutoff
    while d <= today:
        s = d.isoformat()
        days.append({
            "date": s,
            "public_unique": len(public_keys[s]),
            "portal_unique": len(portal_keys[s]),
            "local_public_unique": len(local_public_keys[s]),
            "local_portal_unique": len(local_portal_keys[s]),
            "bot_hits": int(bots_by_day[s]),
        })
        d += timedelta(days=1)

    top_pages = [
        {"path": path or "/", "views": page_views[path], "unique": len(page_uniques[path])}
        for path, _ in page_views.most_common(20)
    ]

    now = datetime.now(tz=ET)
    # Most recent sign-ins first, cap at 50
    signins_out = list(reversed(signins))[:50]
    for row in signins_out:
        row["pages"] = row["pages"][:20]
        if not row.get("name"):
            row["name"] = ""

    summary = {
        "generated": now.isoformat(timespec="seconds"),
        "generated_et": now.strftime("%b %-d, %Y, %-I:%M %p ET"),
        "days": days,
        "signins": signins_out,
        "top_public_pages": top_pages,
        "local_excludes": labels,
        "window_days": DAYS,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    tmp.replace(OUT_PATH)
    return summary


def main():
    summary = build_summary()
    n_days = len(summary["days"])
    last = summary["days"][-1] if summary["days"] else {}
    print(
        f"visitor-log: wrote {OUT_PATH}  "
        f"{n_days} days  today public={last.get('public_unique', 0)} "
        f"portal={last.get('portal_unique', 0)}  "
        f"signins={len(summary['signins'])}  "
        f"at {summary['generated_et']}",
        flush=True,
    )


if __name__ == "__main__":
    main()
