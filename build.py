#!/usr/bin/env python3
"""Static site builder for example.org.

Renders Markdown from content/public and content/leader into a static site
under site/. Python stdlib only. Run:  python build.py
"""

import calendar as _calendar
import datetime as _dt
import html
import json
import re
import shutil
from pathlib import Path
from urllib.parse import quote

BASE = Path(__file__).resolve().parent
CONTENT = BASE / "content"
STATIC = BASE / "static"
SITE = BASE / "site"

SITE_TITLE = "Cub Scout Pack 123"
SITE_ORIGIN = "https://example.org"
OG_IMAGE_URL = f"{SITE_ORIGIN}/img/hero-bg.jpg"
LOGO_URL = f"{SITE_ORIGIN}/pack123-logo.png"
FACEBOOK_URL = "https://www.facebook.com/examplepack"
ORG_EMAIL = "contact@example.com"

# Unique public meta descriptions (~150 characters), used only in <head>.
PUBLIC_DESCRIPTIONS = {
    "index": "Cub Scout Pack 123 in Example Community, Anytown, USA — adventure, friendship, and outdoor fun for boys and girls in kindergarten through 5th grade.",
    "join": "Join Cub Scout Pack 123 in Example Community, Anytown, USA. Boys and girls in kindergarten through 5th grade are welcome to visit a meeting before they apply.",
    "calendar": "See Cub Scout Pack 123's 2026–2027 calendar of pack meetings and events in Example Community, Anytown, USA. Meetings are most Mondays, 6:30–7:30 PM.",
    "about": "Cub Scout Pack 123 is a family pack in Example Community, Anytown, USA, chartered by the Example Community POA. Dens serve youth from kindergarten through 5th grade.",
    "leaders": "Meet the parent volunteers who lead Cub Scout Pack 123 in Example Community, Anytown, USA, including the Cubmaster, committee, and den leaders for 2026–2027.",
    "resources": "Download Cub Scout Pack 123's parent packet, policy letter, and annual plan, plus helpful links for families in Example Community, Anytown, USA.",
    "contact": "Contact Cub Scout Pack 123 in Example Community, Anytown, USA. Email contact@example.com or visit a Monday pack meeting, 6:30–7:30 PM, September through May.",
    "events/bike-rodeo": "Pack 123's August Bike Rodeo in Example Community, Anytown, USA — Cub Scouts practice bike safety, skills, and fun courses before school starts.",
    "events/blue-and-gold": "Celebrate the year with Cub Scout Pack 123's Blue & Gold Banquet and Crossover at the Community Hall in Example Community, Anytown, USA, in late winter.",
    "events/camp-ross": "Cub Scout Pack 123 returns to Example Camp at Example Reservation, August 1–7, 2027, for resident camp for Rising Webelos and Arrow of Light Scouts from Anytown, USA.",
    "events/campouts": "Join Cub Scout Pack 123 campouts in Example Community, Anytown, USA — a Campfire Kickoff in September, plus fall and spring family campouts for Scouts and parents.",
    "events/cops-and-bobbers": "Cops & Bobbers is Cub Scout Pack 123's early-June fishing morning with Example Community Police at the marina in Anytown, USA — open to neighborhood kids too.",
    "events/day-camp": "Example District Day Camp, June 14–18, 2027, is a week of crafts, games, and outdoor skills for Cub Scouts from Pack 123 and packs across Anytown, USA.",
    "events/fishing-scout-skills": "Cub Scout Pack 123's Fishing & Scout Skills Day in April is a spring outdoor day in the Anytown, USA area, open to friends who want to try Scouting.",
    "events/fun-run": "Pack 123's Halloween Spooky Fun Run is a family run along the Example Community paths in Anytown, USA, usually with the October pack meeting. Costumes welcome!",
    "events/july-4th-parade": "Cub Scout Pack 123 marches with the flags in the Example Community, Anytown, USA Independence Day parade — a favorite community tradition each July.",
    "events/lock-in": "Pack 123's Lock-In & Movie Night is a January overnight at the Community Hall in Example Community, Anytown, USA, with popcorn, a movie, games, and sleeping bags.",
    "events/paddle-craft-day": "Cub Scout Pack 123's Paddle Craft Day teaches paddling and water safety at the Example Community kayak launch in Anytown, USA, usually in July or August.",
    "events/pinewood-derby": "The Pinewood Derby is Cub Scout Pack 123's November race in Example Community, Anytown, USA. Every Scout designs, builds, and races a wooden car.",
    "events/rain-gutter-regatta": "Pack 123's Rank Up & Rain Gutter Regatta in late May is the end-of-year pack meeting in Example Community, Anytown, USA, with boat races and den rank advancements.",
    "events/scouting-for-food": "Scouting for Food is Cub Scout Pack 123's November food drive in Example Community, Anytown, USA, collecting donations for neighbors in need.",
    "events/stem-day": "STEM Day is Cub Scout Pack 123's March science and engineering afternoon near Pi Day at the Community Hall in Example Community, Anytown, USA.",
    "events/ten-commandments-hike": "Pack 123 joins the Example District Ten Commandments Hike in February, walking historic downtown Example City, a short trip from Example Community, Anytown, USA.",
    "events/trunk-or-treat": "Cub Scout Pack 123 hosts a decorated trunk at the Example Community, Anytown, USA community Trunk or Treat in late October. Costumes and candy welcome.",
}

# Shows a read-only banner when the signed-in leader is a `viewer` role.
DEMO_SCRIPT = """<script>
(function(){fetch('/pack123/whoami',{credentials:'same-origin'})
  .then(function(r){return r.ok?r.json():null;})
  .then(function(d){if(d&&d.role==='viewer'){
    var b=document.createElement('div');
    b.setAttribute('style','background:#f2a900;color:#1c1e21;text-align:center;font-weight:700;padding:8px 14px');
    b.textContent='DEMO ACCESS \\u2014 read-only. Restricted documents are hidden.';
    document.body.insertBefore(b,document.body.firstChild);}})
  .catch(function(){});})();
</script>"""

VID_SCRIPT = """<script>
(function(){try{if(location.protocol!=="https:")return;if(document.cookie.split(";").some(function(c){return c.trim().indexOf("p123_vid=")==0;}))return;var id=(crypto.randomUUID&&crypto.randomUUID())||"xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g,function(c){var r=Math.random()*16|0;return(c=="x"?r:(r&3|8)).toString(16);});document.cookie="p123_vid="+id+"; Path=/; Max-Age=31536000; SameSite=Lax; Secure";}catch(e){}})();
</script>"""

# (href, label) pairs. Explicit hrefs let the nav include hub-served pages
# (e.g. /pack123/recordings) that have no static file.
PUBLIC_NAV = [
    ("/index.html", "Home"),
    ("/join.html", "Join"),
    ("/calendar.html", "Calendar"),
    ("/about.html", "About"),
    ("/leaders.html", "Leaders"),
    ("/resources.html", "Resources"),
    ("/contact.html", "Contact"),
]

LEADER_NAV = [
    ("/pack123/", "Leader Home"),
    ("/pack123/calendar.html", "Calendar"),
    ("/pack123/library", "Library"),
    ("/pack123/upload", "Upload"),
    ("/pack123/recordings", "Recordings"),
    ("/pack123/actions", "Action Items"),
    ("/pack123/payments.html", "Payments"),
    ("/pack123/event-expenses.html", "Event Expenses"),
    ("/pack123/minutes.html", "Minutes"),
    ("/pack123/playbooks.html", "Playbooks"),
    ("/pack123/handover.html", "Handover"),
    ("/pack123/retention.html", "Retention"),
    ("/pack123/logout", "Logout"),
]

PUBLIC_TITLES = {
    "index": "Home", "join": "Join Pack 123", "calendar": "2026–2027 Calendar",
    "about": "About Pack 123", "leaders": "Meet Our Leaders", "resources": "Resources", "contact": "Contact",
}
EVENT_TITLES = {'campouts': 'Campouts & Campfire Kickoff', 'pinewood-derby': 'Pinewood Derby', 'fun-run': 'Halloween Spooky Fun Run', 'scouting-for-food': 'Scouting for Food', 'blue-and-gold': 'Blue & Gold Banquet & Crossover', 'july-4th-parade': '4th of July Parade', 'trunk-or-treat': 'Trunk or Treat', 'lock-in': 'Lock-In & Movie Night', 'stem-day': 'STEM Day', 'fishing-scout-skills': 'Fishing & Scout Skills Day', 'rain-gutter-regatta': 'Rain Gutter Regatta', 'camp-ross': 'Example Camp Summer Camp', 'day-camp': 'Day Camp', 'cops-and-bobbers': 'Cops & Bobbers', 'paddle-craft-day': 'Paddle Craft Day'}

LEADER_TITLES = {
    "index": "Leader Area", "minutes": "Meeting Minutes",
    "playbooks": "Event Playbooks", "handover": "Role Handover",
    "retention": "Records Retention", "payments": "Payments",
    "event-expenses": "Event Expenses",
}


def inline(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)\{\.btn\}", r'<a class="btn" href="\2">\1</a>', text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    return text


def _fold(summary: str, inner_md: str, open_: bool = False) -> str:
    """Collapsible section (simplify 2026-11-11): detail stays one click away."""
    return (f'<details class="fold"{" open" if open_ else ""}><summary>{inline(summary)}</summary>'
            f'<div class="fold-body">{render_md(inner_md)}</div></details>')


def render_md(md: str) -> str:
    # ":::details Summary text" ... ":::"  (or ":::details-open") -> <details class="fold">
    if ":::details" in md:
        out_parts, buf, lines_ = [], [], md.split("\n")
        i = 0
        while i < len(lines_):
            m = re.match(r"^:::details(-open)?\s+(.*)$", lines_[i].strip())
            if m:
                if buf:
                    out_parts.append(render_md("\n".join(buf)))
                    buf = []
                inner = []
                i += 1
                while i < len(lines_) and lines_[i].strip() != ":::":
                    inner.append(lines_[i])
                    i += 1
                out_parts.append(_fold(m.group(2), "\n".join(inner), bool(m.group(1))))
                i += 1
                continue
            buf.append(lines_[i])
            i += 1
        if buf:
            out_parts.append(render_md("\n".join(buf)))
        return "\n".join(out_parts)
    lines = md.split("\n")
    out, i, n = [], 0, len(md.split("\n"))
    while i < n:
        raw = lines[i]
        s = raw.strip()
        if not s:
            i += 1
            continue
        if s.startswith("```"):
            i += 1
            buf = []
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            out.append("<pre><code>" + html.escape("\n".join(buf)) + "</code></pre>")
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", s)
        if m:
            lvl = len(m.group(1))
            out.append(f"<h{lvl}>{inline(m.group(2))}</h{lvl}>")
            i += 1
            continue
        if re.match(r"^-{3,}$", s):
            out.append("<hr>")
            i += 1
            continue
        if s.startswith("|") and i + 1 < n and re.match(r"^\|[\s:|-]+\|$", lines[i + 1].strip()):
            header = [c.strip() for c in s.strip("|").split("|")]
            i += 2
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            th = "".join(f"<th>{inline(c)}</th>" for c in header)
            trs = "".join(
                "<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rows
            )
            out.append(
                f'<div class="table-wrap"><table><thead><tr>{th}</tr></thead>'
                f"<tbody>{trs}</tbody></table></div>"
            )
            continue
        if s.startswith(">"):
            buf = []
            while i < n and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip()[1:].strip())
                i += 1
            out.append("<blockquote>" + inline(" ".join(buf)) + "</blockquote>")
            continue
        if re.match(r"^[-*]\s+", s):
            buf = []
            while i < n and re.match(r"^[-*]\s+", lines[i].strip()):
                buf.append(lines[i].strip()[2:].strip())
                i += 1
            out.append("<ul>" + "".join(f"<li>{inline(b)}</li>" for b in buf) + "</ul>")
            continue
        if re.match(r"^\d+\.\s+", s):
            buf = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                buf.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            out.append("<ol>" + "".join(f"<li>{inline(b)}</li>" for b in buf) + "</ol>")
            continue
        buf = [s]
        i += 1
        while i < n and lines[i].strip() and not re.match(
            r"^(#{1,6}\s|[-*]\s|\d+\.\s|>\s|\||```|-{3,}$)", lines[i].strip()
        ):
            buf.append(lines[i].strip())
            i += 1
        out.append("<p>" + inline(" ".join(buf)) + "</p>")
    return "\n".join(out)


# Leader static pages share the dashboard theme (theme.css body.p123s rules).
THEME_LINK = '<link rel="stylesheet" href="/pack123/theme/theme.css">\n'
BODY_CLASS = ' class="p123s"'


def _canonical_url(rel_path: str) -> str:
    """Public canonical URL. Home is the site root; other pages keep their filename."""
    rel = (rel_path or "").lstrip("/")
    if rel in ("", "index.html"):
        return SITE_ORIGIN + "/"
    return SITE_ORIGIN + "/" + rel


def _full_title(title: str, rel_path: str, leader: bool) -> str:
    if leader:
        return f"{title} · {SITE_TITLE}"
    rel = (rel_path or "").lstrip("/")
    if rel in ("", "index.html"):
        return "Cub Scout Pack 123 · Example Community, Anytown, USA"
    return f"{title} · Cub Scout Pack 123 (Anytown, USA)"


def _strip_tags(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_DATE_RANGE = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?)\.?\s+(\d{1,2})\s*[–—-]\s*(\d{1,2}),?\s+(20[12]\d)\b",
    re.I,
)
_DATE_ONE = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?)\.?\s+(\d{1,2}),?\s+(20[12]\d)\b",
    re.I,
)


def _parse_event_dates(text: str):
    """Return (start, end) ISO dates when the page states a specific day; else None."""
    if not text:
        return None
    m = _DATE_RANGE.search(text)
    if m:
        month = _MONTHS[m.group(1).lower().rstrip(".")]
        year, d1, d2 = int(m.group(4)), int(m.group(2)), int(m.group(3))
        if d1 > d2 or d1 < 1 or d2 > 31:
            return None
        return f"{year:04d}-{month:02d}-{d1:02d}", f"{year:04d}-{month:02d}-{d2:02d}"
    m = _DATE_ONE.search(text)
    if m:
        month = _MONTHS[m.group(1).lower().rstrip(".")]
        year, d1 = int(m.group(3)), int(m.group(2))
        if d1 < 1 or d1 > 31:
            return None
        iso = f"{year:04d}-{month:02d}-{d1:02d}"
        return iso, None
    return None


def _event_location(md: str):
    """Build a schema.org Place from the page's Where box or location stats, nothing invented."""
    where = re.search(r"<h3>Where</h3>\s*<p>(.*?)</p>", md or "", re.S | re.I)
    raw = _strip_tags(where.group(1)) if where else ""

    def from_address_text(raw_text: str):
        """Parse 'Name 123 Street City, ST ZIP' when that pattern is actually present."""
        tail = re.search(
            r"^(.*),\s*([A-Z]{2})\s+(\d{5})(?:-\d{4})?$",
            raw_text.strip(),
        )
        if not tail:
            return None
        before, region, postal = tail.group(1).strip(), tail.group(2), tail.group(3)
        numbered = re.search(r"^(.*?)(\d{2,5}\s+.+)$", before)
        if not numbered:
            return {
                "@type": "Place",
                "name": before,
                "address": {
                    "@type": "PostalAddress",
                    "addressLocality": before.split(",")[-1].strip() if "," in before else before,
                    "addressRegion": region,
                    "postalCode": postal,
                    "addressCountry": "US",
                },
            }
        name = numbered.group(1).strip(" ,")
        street_and_city = numbered.group(2).strip()
        parts = street_and_city.split()
        if len(parts) < 2:
            return None
        suffixes = {
            "st", "street", "ave", "avenue", "dr", "drive", "rd", "road",
            "hwy", "highway", "blvd", "ln", "lane", "way", "pkwy", "parkway",
            "ct", "court", "cir", "circle", "pl", "place",
        }
        # One-word city, unless the previous token is not a street suffix
        # (e.g. "San Antonio") and isn't itself a suffix.
        city_words = 1
        if (
            len(parts) >= 3
            and not parts[-2][0].isdigit()
            and parts[-2].lower().rstrip(".") not in suffixes
        ):
            city_words = 2
        city = " ".join(parts[-city_words:])
        street = " ".join(parts[:-city_words])
        if not street or not street[0].isdigit():
            return None
        loc = {"@type": "Place", "name": name or street_and_city}
        loc["address"] = {
            "@type": "PostalAddress",
            "streetAddress": street,
            "addressLocality": city,
            "addressRegion": region,
            "postalCode": postal,
            "addressCountry": "US",
        }
        return loc

    dated = re.compile(
        r"\b(January|February|March|April|May|June|July|August|September|"
        r"October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|"
        r"Oct|Nov|Dec|Early|Mid|Late|Spring|Summer|Winter|Fall|Usually|"
        r"TBD|ranks)\b",
        re.I,
    )

    if raw:
        structured = from_address_text(raw)
        if structured:
            return structured
        vague = re.search(
            r"\b(TBD|to be determined|will be confirmed|posted in Scoutbook|"
            r"see the calendar|recent years|typical site)\b",
            raw,
            re.I,
        )
        if not vague and len(raw) <= 120:
            return {"@type": "Place", "name": raw}

    for a, b in re.findall(r'class="hp-stat"><b>(.*?)</b>(.*?)</div>', md or "", re.S):
        name, detail = _strip_tags(a), _strip_tags(b)
        if dated.search(name):
            continue
        if not re.search(
            r"Inn|Park|Marina|Reservation|Harbor|Drive|Dr\b|"
            r"School|Church|Launch|Hwy|Highway",
            name + " " + detail,
            re.I,
        ):
            continue
        label = name
        if detail and detail.lower() not in label.lower():
            label = f"{name}, {detail}"
        # "Example Town (typical site)" -> structured locality when we can.
        loc = {"@type": "Place", "name": name}
        dm = re.search(r"^([A-Za-z .']+),\s*([A-Z]{2})\b(?:\s*\(([^)]+)\))?$", detail)
        if dm:
            loc["address"] = {
                "@type": "PostalAddress",
                "addressLocality": dm.group(1).strip(),
                "addressRegion": dm.group(2),
                "addressCountry": "US",
            }
            if dm.group(3):
                loc["description"] = dm.group(3).strip()
        else:
            loc["name"] = label
        return loc

    if raw:
        return {"@type": "Place", "name": raw}
    return None



def _event_schema(title: str, description: str, url: str, md: str):
    """Event JSON-LD only when the page itself states a specific calendar date."""
    dates = _parse_event_dates(md)
    if not dates:
        return None
    start, end = dates
    data = {
        "@context": "https://schema.org",
        "@type": "Event",
        "name": title,
        "startDate": start,
        "url": url,
        "description": description,
        "organizer": {
            "@type": "Organization",
            "name": SITE_TITLE,
            "url": SITE_ORIGIN + "/",
        },
    }
    if end:
        data["endDate"] = end
    loc = _event_location(md)
    if loc:
        data["location"] = loc
    return data


def _organization_schema():
    return {
        "@context": "https://schema.org",
        "@type": "NGO",
        "name": SITE_TITLE,
        "url": SITE_ORIGIN + "/",
        "logo": LOGO_URL,
        "email": ORG_EMAIL,
        "address": {
            "@type": "PostalAddress",
            "streetAddress": "123 Main St",
            "addressLocality": "Anytown",
            "addressRegion": "USA",
            "postalCode": "00000",
            "addressCountry": "US",
        },
        "areaServed": [
            {"@type": "Place", "name": "Example Community, Anytown, USA"},
            {"@type": "AdministrativeArea", "name": "Anytown, USA"},
        ],
        "sameAs": [FACEBOOK_URL],
    }


def _json_ld_tag(data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("<", "\\u003c").replace("</", "<\\/")
    return f'<script type="application/ld+json">{payload}</script>'


def _seo_head(title: str, rel_path: str, description: str, is_event: bool, schema) -> str:
    url = _canonical_url(rel_path)
    esc_title = html.escape(title, quote=True)
    esc_desc = html.escape(description or "", quote=True)
    og_type = "event" if is_event else "website"
    parts = [
        f'<meta name="description" content="{esc_desc}">',
        f'<link rel="canonical" href="{html.escape(url, quote=True)}">',
        f'<meta property="og:title" content="{esc_title}">',
        f'<meta property="og:description" content="{esc_desc}">',
        f'<meta property="og:url" content="{html.escape(url, quote=True)}">',
        f'<meta property="og:image" content="{html.escape(OG_IMAGE_URL, quote=True)}">',
        f'<meta property="og:type" content="{og_type}">',
        f'<meta property="og:site_name" content="{html.escape(SITE_TITLE, quote=True)}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{esc_title}">',
        f'<meta name="twitter:description" content="{esc_desc}">',
        f'<meta name="twitter:image" content="{html.escape(OG_IMAGE_URL, quote=True)}">',
    ]
    if schema:
        parts.append(_json_ld_tag(schema))
    return "\n".join(parts)


def page(title: str, body: str, nav_html: str, css_href: str, leader: bool,
         rel_path: str = "", description: str = "", schema=None) -> str:
    robots = (
        '<meta name="robots" content="noindex, nofollow, noarchive, nosnippet">'
        if leader
        else '<meta name="robots" content="index, follow">'
    )
    full_title = _full_title(title, rel_path, leader)
    seo = ""
    if not leader:
        is_event = bool(schema and schema.get("@type") == "Event")
        seo = _seo_head(full_title, rel_path, description, is_event, schema)
    demo = DEMO_SCRIPT if leader else ""
    portal_btn = (
        '<a class="portal-link" href="/pack123/logout">Logout</a>'
        if leader
        else '<a class="portal-link" href="/pack123/">Leader Portal</a>'
    )
    seo_block = (seo + "\n") if seo else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{robots}
<title>{html.escape(full_title)}</title>
{seo_block}<link rel="stylesheet" href="{css_href}">
<link rel="icon" href="/favicon.ico?v=2" sizes="any"><link rel="icon" type="image/png" sizes="32x32" href="/favicon-32.png?v=2"><link rel="apple-touch-icon" href="/apple-touch-icon.png?v=2">
{THEME_LINK if leader else ""}</head>
<body{BODY_CLASS if leader else ""}>
<header class="site-header">
  <div class="wrap">
    <a class="brand" href="{'/pack123/' if leader else '/'}">{SITE_TITLE}{' &middot; Leaders' if leader else ''}</a>
    <button type="button" class="nav-toggle" aria-expanded="false" aria-controls="site-nav">Menu</button>
    <nav id="site-nav">{nav_html}</nav>
    {portal_btn}
  </div>
</header>
<main class="wrap">
{body}
</main>
<footer class="site-footer">
  <div class="wrap">
    Cub Scout Pack 123 &middot; Example Community, Example State &middot;
    <a href="mailto:contact@example.com">contact@example.com</a>
  </div>
</footer>
{demo}
{VID_SCRIPT}
{NAV_TOGGLE_JS}
<noscript><style>.site-header nav{{display:flex!important}}.nav-toggle{{display:none!important}}</style></noscript>
</body>
</html>
"""



# Leader nav (simplify 2026-11-11): a few primary links, the rest under "More".
LEADER_PRIMARY = {"/pack123/", "/pack123/calendar.html", "/pack123/library", "/pack123/payments.html", "/pack123/actions"}


def _nav_html(nav_defs, leader):
    if not leader:
        return "".join(f'<a href="{href}">{html.escape(label)}</a>' for href, label in nav_defs)
    prim = [(h, l) for h, l in nav_defs if h in LEADER_PRIMARY]
    rest = [(h, l) for h, l in nav_defs if h not in LEADER_PRIMARY and h != "/pack123/logout"]
    out = "".join(f'<a href="{h}">{html.escape(l)}</a>' for h, l in prim)
    if rest:
        out += ('<details class="nav-more"><summary>More</summary><div class="nav-more-menu">'
                + "".join(f'<a href="{h}">{html.escape(l)}</a>' for h, l in rest)
                + '<a href="/pack123/logout">Logout</a></div></details>')
    return out


NAV_TOGGLE_JS = """<script>
(function(){var b=document.querySelector('.nav-toggle');if(!b)return;var h=b.closest('.site-header');
b.addEventListener('click',function(){var o=h.classList.toggle('nav-open');b.setAttribute('aria-expanded',o?'true':'false');});})();
</script>"""


def build_section(src_dir: Path, out_dir: Path, css_href: str, leader: bool, nav_defs, titles=None, url_prefix=""):
    out_dir.mkdir(parents=True, exist_ok=True)
    md_files = sorted(f for f in src_dir.glob("*.md") if not f.name.startswith("."))
    titles = titles or {}
    nav_html = _nav_html(nav_defs, leader)
    for f in md_files:
        txt = f.read_text(encoding="utf-8")
        # Raw-HTML pages: first line "<!--raw-->" skips Markdown rendering.
        body = txt if txt.startswith("<!--raw-->") else render_md(txt)
        title = titles.get(f.stem, f.stem.replace("-", " ").title())
        if not leader and f.stem == "calendar" and src_dir == CONTENT / "public":
            body = _public_calendar_inject(body)
        rel_path = f"{url_prefix}{f.stem}.html"
        desc_key = f"{url_prefix}{f.stem}".rstrip("/")
        description = PUBLIC_DESCRIPTIONS.get(desc_key, "")
        schema = None
        if not leader:
            if desc_key == "index":
                schema = _organization_schema()
            elif url_prefix.startswith("events/"):
                schema = _event_schema(
                    title, description, _canonical_url(rel_path), txt
                )
        (out_dir / (f.stem + ".html")).write_text(
            page(title, body, nav_html, css_href, leader,
                 rel_path=rel_path, description=description, schema=schema),
            encoding="utf-8",
        )
    return nav_html



def _iso_date(path: Path) -> str:
    return _dt.date.fromtimestamp(path.stat().st_mtime).isoformat()


def _write_robots_txt():
    """Origin robots.txt. If Cloudflare managed robots.txt is enabled, it prepends
    its content-signals block; the lines below still allow search indexing, keep
    the AI-training signal as search=yes / ai-train=no, and hide private paths.
    """
    body = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /pack123/\n"
        "Disallow: /woodbadge/\n"
        "Disallow: /share/\n"
        "Content-signal: search=yes, ai-train=no, use=reference\n"
        "\n"
        f"Sitemap: {SITE_ORIGIN}/sitemap.xml\n"
    )
    (SITE / "public" / "robots.txt").write_text(body, encoding="utf-8")


def _write_sitemap() -> int:
    """Public pages and linked public PDFs only. Excludes /pack123/*, /woodbadge/*, /share/*."""
    public = SITE / "public"
    urls = []  # (loc, lastmod, src_path)

    # Source markdown mtimes when we can find them; else the built file.
    md_root = CONTENT / "public"
    for html_file in sorted(public.rglob("*.html")):
        rel = html_file.relative_to(public).as_posix()
        # never list leader output (it lives under site/leader, but be defensive)
        if rel.startswith("pack123/") or rel.startswith("leader/"):
            continue
        loc = _canonical_url(rel)
        md = md_root / rel.replace(".html", ".md")
        lastmod = _iso_date(md if md.is_file() else html_file)
        urls.append((loc, lastmod))

    # Top-level /files/*.pdf are published public documents (parent packet,
    # policy letter, annual plan, and role handovers linked from public pages).
    # Do not include videos or nested paths.
    files_dir = public / "files"
    if files_dir.is_dir():
        for pdf in sorted(files_dir.glob("*.pdf")):
            loc_path = "/files/" + pdf.name
            urls.append((_canonical_url(loc_path.lstrip("/")), _iso_date(pdf)))

    # Deduplicate by loc, keep first (html first, then pdfs)
    seen = set()
    unique = []
    for loc, lastmod in urls:
        if loc in seen:
            continue
        seen.add(loc)
        unique.append((loc, lastmod))
    unique.sort(key=lambda x: (x[0] != SITE_ORIGIN + "/", x[0]))

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for loc, lastmod in unique:
        lines.append("  <url>")
        lines.append(f"    <loc>{html.escape(loc, quote=True)}</loc>")
        lines.append(f"    <lastmod>{lastmod}</lastmod>")
        lines.append("  </url>")
    lines.append("</urlset>")
    lines.append("")
    (public / "sitemap.xml").write_text("\n".join(lines), encoding="utf-8")
    return len(unique)



def main():
    # Editable, leader-only event actuals: regenerate before the page build.
    from tools.event_expenses import render as render_event_expenses
    render_event_expenses()
    # Clear the output directory IN PLACE (keep the directory inode) so a
    # Docker bind-mount of `site/` stays valid across rebuilds.
    if SITE.exists():
        for child in SITE.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    else:
        SITE.mkdir(parents=True)

    # shared stylesheet (public path)
    assets = SITE / "public" / "assets"
    assets.mkdir(parents=True)
    shutil.copy(STATIC / "style.css", assets / "style.css")
    # Leader theme (served by Caddy at /pack123/theme/*) + site icons at the
    # public root. The rebuild above wipes site/, so re-copy every build.
    # Source: static/theme (sync from raspberry-pi-hub/hub/theme on deploy).
    theme_src = STATIC / "theme"
    if theme_src.is_dir():
        shutil.copytree(theme_src, SITE / "leader" / "theme", dirs_exist_ok=True)
        for icon in ("favicon.ico", "favicon-32.png", "apple-touch-icon.png", "pack123-logo.png"):
            if (theme_src / icon).exists():
                shutil.copy(theme_src / icon, SITE / "public" / icon)

    # public images (homepage graphics)
    if (STATIC / "img").is_dir():
        shutil.copytree(STATIC / "img", SITE / "public" / "img")

    # downloadable documents (public)
    if (BASE / "files").is_dir():
        shutil.copytree(BASE / "files", SITE / "public" / "files")

    build_section(
        CONTENT / "public", SITE / "public", "/assets/style.css",
        leader=False, nav_defs=PUBLIC_NAV, titles=PUBLIC_TITLES,
    )
    # Event detail pages: content/public/events/*.md -> /events/*.html
    if (CONTENT / "public" / "events").is_dir():
        build_section(
            CONTENT / "public" / "events", SITE / "public" / "events", "/assets/style.css",
            leader=False, nav_defs=PUBLIC_NAV, titles=EVENT_TITLES, url_prefix="events/",
        )

    (SITE / "leader").mkdir(parents=True, exist_ok=True)
    leader_nav = build_section(
        CONTENT / "leader", SITE / "leader", "/assets/style.css",
        leader=True, nav_defs=LEADER_NAV, titles=LEADER_TITLES,
    )
    _build_calendar(leader_nav, "/assets/style.css")

    _version_file_links()
    _write_robots_txt()
    sitemap_count = _write_sitemap()

    pages = sorted(str(p.relative_to(SITE)) for p in SITE.rglob("*.html"))
    print(f"Built {len(pages)} page(s) into {SITE}")
    print(f"Wrote sitemap.xml with {sitemap_count} URL(s)")
    for p in pages:
        print(f"  {p}")


def _build_calendar(nav_html, css_href):
    """Render month grids for Pack events + Anytown school dates."""
    src = BASE / "data" / "calendar.json"
    if not src.exists():
        return
    data = json.loads(src.read_text(encoding="utf-8"))
    byday = {}

    def _span(s, e):
        a = _dt.date.fromisoformat(s[:10])
        b = _dt.date.fromisoformat(e[:10])
        while a <= b:
            yield a
            a += _dt.timedelta(days=1)

    for ev in data.get("pack_events", []):
        for d in _span(ev["start"], ev["end"]):
            byday.setdefault(d, []).append(("pack", ev))
    for ev in data.get("school_dates", []):
        for d in _span(ev["start"], ev["end"]):
            byday.setdefault(d, []).append(("school", ev))

    today = _dt.date.today()
    upcoming = sorted(
        (ev for ev in data.get("pack_events", []) if (ev.get("end") or ev["start"])[:10] >= today.isoformat()),
        key=lambda ev: ev["start"],
    )[:6]
    up_items = []
    for ev in upcoming:
        d, t = _fmt_when(ev)
        up_items.append(
            f'<li class="up-item"><span class="up-date">{html.escape(d)}</span>'
            f'<span class="up-title">{html.escape(ev["title"])}</span>'
            + (f'<span class="up-time">{html.escape(t)}</span>' if t else "") + "</li>"
        )
    parts = [
        "<h1>Pack Calendar</h1>",
        f'<p class="lead-sm">Synced {html.escape(data.get("generated", ""))} from Scouting America '
        "and Example County Public Schools. <em>Always confirm details in Scoutbook Plus.</em></p>",
        "<h2>Coming up</h2>",
        '<ul class="up-list">' + ("".join(up_items) or '<li class="up-item">No upcoming Pack events in the feed.</li>') + "</ul>",
        "<h2>Month by month</h2>",
        '<p class="legend"><span class="chip pack">Pack activity</span> '
        '<span class="chip school">Anytown schools</span></p>',
    ]
    # Every month the data covers (summer + next-year camp included), not a fixed Aug-Jun.
    _all = [ev for k in ("pack_events", "school_dates") for ev in data.get(k, [])]
    if _all:
        lo = min(_dt.date.fromisoformat(ev["start"][:10]) for ev in _all)
        hi = max(_dt.date.fromisoformat((ev.get("end") or ev["start"])[:10]) for ev in _all)
    else:
        lo = hi = _dt.date.today()
    months = []
    y, m = lo.year, lo.month
    while (y, m) <= (hi.year, hi.month):
        months.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    cal = _calendar.Calendar(firstweekday=6)
    dows = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    past = [(y, m) for (y, m) in months if (y, m) < (today.year, today.month)]
    if past:
        parts.append(
            f'<details class="fold cal-past"><summary>Past months <small>{len(past)}</small></summary><div class="fold-body">'
        )
    for y, m in months:
        if past and (y, m) == (today.year, today.month) or (past and (y, m) > past[-1] and (y, m) == next((x for x in months if x > past[-1]), None)):
            parts.append("</div></details>")
            past = []
        n_items = sum(len(v) for k, v in byday.items() if k.year == y and k.month == m)
        is_open = " open" if (y, m) == (today.year, today.month) else ""
        parts.append(
            f'<details class="fold cal-fold-month"{is_open}><summary>{_calendar.month_name[m]} {y}'
            f' <small>{n_items} item{"s" if n_items != 1 else ""}</small></summary><div class="fold-body">'
        )
        parts.append('<div class="cal">')
        parts.append('<div class="cal-week cal-head">' +
                     "".join(f'<div class="cal-dow">{d}</div>' for d in dows) + "</div>")
        for week in cal.monthdatescalendar(y, m):
            parts.append('<div class="cal-week">')
            for day in week:
                if day.month != m:
                    parts.append('<div class="cal-day out"></div>')
                    continue
                items = byday.get(day, [])
                chips = []
                for kind, ev in items[:4]:
                    extra = ""
                    if kind == "pack" and ev.get("start_time") and not ev.get("all_day"):
                        extra = f' <span class="t">{ev["start_time"]}</span>'
                    chips.append(f'<span class="chip {kind}">{html.escape(ev["title"])}{extra}</span>')
                if len(items) > 4:
                    chips.append(f'<span class="chip more">+{len(items) - 4} more</span>')
                parts.append(
                    f'<div class="cal-day"><div class="cal-num">{day.day}</div>'
                    + "".join(chips) + "</div>"
                )
            parts.append("</div>")
        parts.append("</div></div></details>")
    if past:
        parts.append("</div></details>")
    (SITE / "leader" / "calendar.html").write_text(
        page("Calendar", "\n".join(parts), nav_html, css_href, True), encoding="utf-8"
    )


PACK_ICS_HTTPS = "https://api.scouting.org/advancements/events/calendar/83214"


def _cal_cfg():
    p = BASE / "calendar_config.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _fmt_when(ev):
    s = _dt.datetime.fromisoformat(ev["start"]) if "T" in ev["start"] else _dt.date.fromisoformat(ev["start"])
    e = _dt.datetime.fromisoformat(ev["end"]) if "T" in ev.get("end", "") else _dt.date.fromisoformat(ev.get("end", ev["start"])[:10])
    sd, ed = (s.date() if isinstance(s, _dt.datetime) else s), (e.date() if isinstance(e, _dt.datetime) else e)
    d = sd.strftime("%a %b %-d")
    if ed > sd:
        d += "–" + (ed.strftime("%-d") if ed.month == sd.month else ed.strftime("%b %-d"))
    t = "" if ev.get("all_day") or not isinstance(s, _dt.datetime) else s.strftime("%-I:%M %p")
    return d, t


def _collapse_district(evs):
    """Collapse registration variants (Adult Leader / SPL / Shift N ...) into one row per event+date."""
    out, idx = [], {}
    for ev in evs:
        t = ev["title"]
        base, _, var = t.rpartition(" - ")
        if not base or base.strip() == "Example District":
            base, var = t, ""
        base = re.sub(r"\s*-\s*Shift \d+$", "", base)
        if var.startswith("Shift") or var.lower().split(" 20")[0] in base.lower():
            var = ""
        key = (base.lower(), ev["start"][:10])
        if key in idx:
            g = idx[key]
            if var and var not in g["variants"]:
                g["variants"].append(var)
            g["end"] = max(g["end"], ev["end"])
            continue
        g = dict(ev, title=base.strip(), variants=[var] if var and var.lower() not in base.lower() else [])
        idx[key] = g
        out.append(g)
    return out


def _event_rows(evs, kind=None, label=None):
    rows = []
    for ev in evs:
        d, when = _fmt_when(ev)
        title = html.escape(ev["title"])
        if ev.get("url"):
            title = f'<a href="{html.escape(ev["url"])}">{title}</a>'
        meta = " · ".join(html.escape(x) for x in [when, ev.get("location", "")] if x)
        var = ""
        if ev.get("variants"):
            var = '<div class="cal-ev-var">Includes: ' + html.escape(", ".join(ev["variants"])) + "</div>"
        fk = _feed_key(ev)
        fl = _feed_label(fk)
        rows.append(
            f'<li class="cal-ev cal-ev-feed-{fk}"><span class="cal-ev-date">{html.escape(d)}</span>'
            f'<div class="cal-ev-body"><span class="cal-badge cal-badge-feed-{fk}">{fl}</span> '
            f'<strong>{title}</strong>{var}<div class="cal-ev-meta">{meta}</div></div></li>'
        )
    return chr(10).join(rows) or '<li class="cal-ev cal-empty">No upcoming events right now — check back soon.</li>'




def _feed_key(ev):
    """pack | lion | tiger | wolf | bear | webelos | aol"""
    src = (ev.get("source") or "").lower()
    if src.startswith("den:"):
        return src.split(":", 1)[1]
    den = (ev.get("den") or "").lower()
    for k in ("lion", "tiger", "wolf", "bear", "webelos", "aol"):
        if k in den or k in src:
            return k
    return "pack"


def _feed_label(key):
    return {
        "pack": "Pack", "lion": "Lion", "tiger": "Tiger", "wolf": "Wolf",
        "bear": "Bear", "webelos": "Webelos", "aol": "AOL",
    }.get(key, key.title())


def _pack_month_grids(evs):
    """One month at a time for desktop Pack calendar; JS left/right to page."""
    if not evs:
        return '<p class="cal-empty">No Pack events in the feed right now — check back soon.</p>'
    byday = {}
    def _span(s, e):
        a = _dt.date.fromisoformat(s[:10])
        b = _dt.date.fromisoformat((e or s)[:10])
        while a <= b:
            yield a
            a += _dt.timedelta(days=1)
    for ev in evs:
        for d in _span(ev["start"], ev.get("end") or ev["start"]):
            byday.setdefault(d, []).append(ev)
    lo = min(byday)
    hi = max(byday)
    today = _dt.date.today()
    months = []
    y, m = lo.year, lo.month
    while (y, m) <= (hi.year, hi.month):
        months.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    # Default visible month: current if in range, else nearest
    cur = (today.year, today.month)
    if cur not in months:
        # pick first month >= today, else last
        later = [x for x in months if x >= cur]
        cur = later[0] if later else months[-1]
    cal = _calendar.Calendar(firstweekday=6)
    dows = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    parts = [
        '<div class="cal-pager" data-cal-pager>',
        '<div class="cal-pager-bar">',
        '<button type="button" class="btn ghost cal-pager-btn" data-cal-pager-prev aria-label="Previous month">‹</button>',
        f'<h3 class="cal-pager-label" data-cal-pager-label>{_calendar.month_name[cur[1]]} {cur[0]}</h3>',
        '<button type="button" class="btn ghost cal-pager-btn" data-cal-pager-next aria-label="Next month">›</button>',
        '</div>',
        '<div class="cal-months">',
    ]
    for y, m in months:
        active = " is-active" if (y, m) == cur else ""
        hidden = "" if (y, m) == cur else " hidden"
        parts.append(
            f'<div class="cal-month{active}" data-cal-month="{y}-{m:02d}"{hidden}>'
            f'<div class="cal pub-cal">'
        )
        parts.append('<div class="cal-week cal-head">' +
                     "".join(f'<div class="cal-dow">{d}</div>' for d in dows) + "</div>")
        for week in cal.monthdatescalendar(y, m):
            parts.append('<div class="cal-week">')
            for day in week:
                if day.month != m:
                    parts.append('<div class="cal-day out"></div>')
                    continue
                items = byday.get(day, [])
                chips = []
                for ev in items[:5]:
                    title = html.escape(ev["title"])
                    if ev.get("url"):
                        title = f'<a href="{html.escape(ev["url"])}">{title}</a>'
                    tm = ""
                    if not ev.get("all_day") and "T" in ev.get("start", ""):
                        try:
                            tm = _dt.datetime.fromisoformat(ev["start"]).strftime("%-I:%M%p").lower()
                            tm = f'<span class="t">{tm}</span> '
                        except Exception:
                            tm = ""
                    fk = _feed_key(ev)
                    chips.append(f'<div class="chip feed-{fk}" title="{_feed_label(fk)}">{tm}{title}</div>')
                if len(items) > 5:
                    chips.append(f'<div class="chip more">+{len(items) - 5} more</div>')
                if day == today:
                    today_cls = " today"
                elif day < today:
                    today_cls = " past"
                else:
                    today_cls = ""
                parts.append(
                    f'<div class="cal-day{today_cls}"><div class="cal-num">{day.day}</div>'
                    + "".join(chips) + "</div>"
                )
            parts.append("</div>")
        parts.append("</div></div>")
    parts.append("</div></div>")
    # pager script (also works if Pack tab shown later)
    parts.append("""<script>
(function(){
  var root=document.querySelector("[data-cal-pager]");
  if(!root) return;
  var months=[].slice.call(root.querySelectorAll("[data-cal-month]"));
  var label=root.querySelector("[data-cal-pager-label]");
  var prev=root.querySelector("[data-cal-pager-prev]");
  var next=root.querySelector("[data-cal-pager-next]");
  function idx(){return months.findIndex(function(m){return m.classList.contains("is-active");});}
  function show(i){
    if(i<0||i>=months.length) return;
    months.forEach(function(m,j){
      var on=j===i;
      m.classList.toggle("is-active",on);
      if(on) m.removeAttribute("hidden"); else m.setAttribute("hidden","");
    });
    var id=months[i].getAttribute("data-cal-month").split("-");
    var names=["","January","February","March","April","May","June","July","August","September","October","November","December"];
    if(label) label.textContent=names[+id[1]]+" "+id[0];
    if(prev) prev.disabled=i===0;
    if(next) next.disabled=i===months.length-1;
  }
  if(prev) prev.addEventListener("click",function(){show(idx()-1);});
  if(next) next.addEventListener("click",function(){show(idx()+1);});
  show(Math.max(0, idx()));
})();
</script>""")
    return chr(10).join(parts)


def _public_calendar_inject(body):
    """Add live Pack + Example District sections and Subscribe UI to the public calendar page."""
    src = BASE / "data" / "calendar.json"
    if not src.exists():
        return body
    data = json.loads(src.read_text(encoding="utf-8"))
    https = data.get("feeds", {}).get("pack") or _cal_cfg().get("pack_ics_url") or PACK_ICS_HTTPS
    webcal = "webcal://" + https.split("://", 1)[1]
    gcal = "https://calendar.google.com/calendar/r?cid=" + webcal
    today = _dt.date.today().isoformat()
    up = lambda evs: sorted((e for e in evs if (e.get("end") or e["start"])[:10] >= today), key=lambda e: e["start"])
    pack_all = sorted(data.get("pack_events", []), key=lambda e: e["start"])
    pack = up(pack_all)
    try:
        upd = _dt.datetime.fromisoformat(data["as_of"]).strftime("%b %-d, %Y at %-I:%M %p ET")
    except Exception:
        upd = data.get("generated", "")
    dens_cfg = _cal_cfg().get("den_calendars") or []
    den_checks = []
    for den in dens_cfg:
        key = html.escape(den.get("key") or "")
        name = html.escape(den.get("name") or key)
        url = html.escape(den.get("ics_url") or "")
        den_checks.append(
            f'<label class="cal-sub-den"><input type="checkbox" data-den-key="{key}" '
            f'data-den-url="{url}" data-den-name="{name}"> {name}</label>'
        )
    dens_html = "\n".join(den_checks)
    pack_https = html.escape(https)
    pack_webcal = html.escape(webcal)
    sub = f"""<div class="cal-sub">
<p class="cal-sub-lead"><strong>Subscribe</strong> — Pack calendar is always included. Optionally add your den(s):</p>
<div class="cal-sub-dens" id="cal-sub-dens">
<label class="cal-sub-den cal-sub-den-pack"><input type="checkbox" checked disabled> Pack 123 (always on)</label>
{dens_html}
</div>
<div class="cal-sub-actions">
<button type="button" class="btn" id="cal-sub-apple">Subscribe (Apple / Outlook)</button>
<button type="button" class="btn" id="cal-sub-google">Add to Google Calendar</button>
<button type="button" class="btn" id="cal-sub-copy">Copy link(s)</button>
</div>
<p class="cal-note" id="cal-sub-note">Pack feed: {pack_https}</p>
<p class="cal-note">Subscribing is read-only and updates automatically (usually daily). RSVPs still happen in Scoutbook.</p>
<details class="cal-help"><summary>How do I subscribe?</summary>
<div class="cal-help-grid">
<div><h4>iPhone</h4><ol><li>Pick Pack (always) and any dens above, then tap <b>Subscribe (Apple / Outlook)</b>.</li><li>If asked, choose <b>Calendar</b> → <b>Subscribe</b>.</li><li>Or: <b>Settings → Apps → Calendar → Calendar Accounts → Add Account → Other → Add Subscribed Calendar</b>, paste each link, tap <b>Next</b>, then <b>Save</b>.</li></ol><p><i>Tip: pick iCloud so it shows on your other Apple devices.</i></p></div>
<div><h4>Android / Google</h4><ol><li>Pick your dens, then tap <b>Add to Google Calendar</b> (opens one tab per feed — allow pop-ups).</li><li>Or copy links → on a computer: Google Calendar → <b>+</b> next to Other calendars → <b>From URL</b>.</li></ol></div>
<div><h4>Mac</h4><ol><li>Pick dens → <b>Subscribe (Apple / Outlook)</b>, or <b>Calendar → File → New Calendar Subscription</b> and paste each link.</li></ol></div>
<div><h4>PC (Windows)</h4><ul><li><b>Outlook:</b> Subscribe / paste each link under Add calendar → Subscribe from web.</li><li><b>Google Calendar:</b> use Add to Google Calendar or From URL for each selected feed.</li></ul></div>
</div></details>
<script>
(function(){{
  var packHttps={json.dumps(https)};
  var packWebcal={json.dumps(webcal)};
  function selected(){{
    var dens=[].slice.call(document.querySelectorAll("#cal-sub-dens input[data-den-url]:checked"));
    return [{{name:"Pack 123", https:packHttps, webcal:packWebcal}}].concat(dens.map(function(el){{
      var u=el.getAttribute("data-den-url");
      return {{name:el.getAttribute("data-den-name"), https:u, webcal:u.replace(/^https:/,"webcal:")}};
    }}));
  }}
  function note(){{
    var n=document.getElementById("cal-sub-note");
    if(!n) return;
    n.textContent=selected().map(function(f){{return f.name+": "+f.https;}}).join(" · ");
  }}
  document.querySelectorAll("#cal-sub-dens input[data-den-url]").forEach(function(el){{
    el.addEventListener("change", note);
  }});
  note();
  var apple=document.getElementById("cal-sub-apple");
  if(apple) apple.addEventListener("click", function(){{
    selected().forEach(function(f,i){{ setTimeout(function(){{ location.href=f.webcal; }}, i*400); }});
  }});
  var g=document.getElementById("cal-sub-google");
  if(g) g.addEventListener("click", function(){{
    selected().forEach(function(f){{
      window.open("https://calendar.google.com/calendar/r?cid="+encodeURIComponent(f.webcal), "_blank", "noopener");
    }});
  }});
  var c=document.getElementById("cal-sub-copy");
  if(c) c.addEventListener("click", function(){{
    var text=selected().map(function(f){{return f.https;}}).join("\\n");
    (navigator.clipboard?navigator.clipboard.writeText(text):Promise.reject()).then(function(){{
      c.textContent="Copied!"; setTimeout(function(){{c.textContent="Copy link(s)";}},1500);
    }}, function(){{
      prompt("Copy these calendar links:", text);
    }});
  }});
}})();
</script>
</div>"""

    # Pack live listings as a second tab panel (Year panel is in calendar.md).
    grids = _pack_month_grids(pack_all)
    pack_panel = f"""<section class="hp-sec cal-panel" id="cal-panel-pack" data-cal-panel="pack" hidden>
<p class="cal-updated">Updated {html.escape(upd)}</p>
<p class="cal-legend-feeds" aria-label="Calendar colors"><span class="cal-leg feed-pack">Pack</span><span class="cal-leg feed-lion">Lion</span><span class="cal-leg feed-tiger">Tiger</span><span class="cal-leg feed-wolf">Wolf</span><span class="cal-leg feed-bear">Bear</span><span class="cal-leg feed-webelos">Webelos</span><span class="cal-leg feed-aol">AOL</span></p>
<details class="fold cal-sub-fold"><summary>Subscribe on your phone or computer <small>Apple, Google, Outlook</small></summary><div class="fold-body">{sub}</div></details>
<div class="cal-pack-grid" aria-label="Pack calendar month view">{grids}</div>
<ul class="cal-list cal-pack-list">{_event_rows(pack, "pack", "Pack")}</ul>
</section>
<script>
(function(){{
  var tabs=document.querySelectorAll("[data-cal-tab]");
  var panels=document.querySelectorAll("[data-cal-panel]");
  function show(name){{
    tabs.forEach(function(b){{
      var on=b.getAttribute("data-cal-tab")===name;
      b.classList.toggle("is-active",on);
      b.classList.toggle("ghost",!on);
      b.setAttribute("aria-selected",on?"true":"false");
    }});
    panels.forEach(function(p){{
      var on=p.getAttribute("data-cal-panel")===name;
      p.classList.toggle("is-active",on);
      if(on) p.removeAttribute("hidden"); else p.setAttribute("hidden","");
    }});
    try{{ history.replaceState(null,"","#"+name); }}catch(e){{}}
  }}
  tabs.forEach(function(b){{ b.addEventListener("click",function(){{ show(b.getAttribute("data-cal-tab")); }}); }});
  var hash=(location.hash||"").replace(/^#/,"");
  if(hash==="pack"||hash==="year") show(hash); else show("year");
}})();
</script>
"""
    marker = '<section class="hp-cta">'
    if marker in body:
        body = body.replace(marker, pack_panel + marker, 1)
    else:
        body = body + pack_panel
    # Strip any leftover accordion markup from older builds
    body = re.sub(r'<details class="cal-fold"[^>]*>.*?</details>', '', body, flags=re.S)
    return body


def _version_file_links():
    """Append ?v=<mtime> to /files/*.pdf and /assets/style.css links so cached
    copies refresh when a document or the stylesheet changes (CDN cache-busting)."""
    files_dir = SITE / "public" / "files"
    css = SITE / "public" / "assets" / "style.css"
    versions = {}
    if files_dir.is_dir():
        versions = {f.name: int(f.stat().st_mtime) for f in files_dir.iterdir() if f.is_file()}
    css_v = int(css.stat().st_mtime) if css.exists() else 0

    def repl_files(m):
        name = m.group(1)
        return f'href="/files/{name}?v={versions[name]}"' if name in versions else m.group(0)

    for html_file in SITE.rglob("*.html"):
        text = html_file.read_text(encoding="utf-8")
        new = re.sub(r'href="/files/([^"?]+)"', repl_files, text)
        if css_v:
            new = new.replace('href="/assets/style.css"', f'href="/assets/style.css?v={css_v}"')
        if new != text:
            html_file.write_text(new, encoding="utf-8")


if __name__ == "__main__":
    main()
