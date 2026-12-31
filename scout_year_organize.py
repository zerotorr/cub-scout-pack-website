#!/usr/bin/env python3
"""Organize Library files into Scouting-Year subfolders within their category.

Scouting year runs Aug 1 -> Jul 31 (SY26-27 = Aug 2026..Jul 2027).
- Dated files move into <category>/SY<yy>-<yy+1>/.
- Evergreen docs (policy, bylaws, guides, templates, handbooks, uniforms,
  ceremonies, software) stay at the category root.
- Metadata keys are re-keyed to the new paths.
"""

import datetime as dt
import json
import os
import re
import shutil
from pathlib import Path

BASE = Path(__file__).resolve().parent
LIB = BASE / "leader-files"
META = LIB / "metadata.json"

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
          "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}

# Whole categories that are evergreen (no year split).
EVERGREEN_CATS = {"software-tools", "playbooks", "handover", "program-resources"}
# Filename keywords that mark a document as evergreen.
EVERGREEN_KW = [
    "policy", "bylaw", "guide", "template", "handbook", "song", "skit",
    "ceremon", "uniform", "positions", "organizational", "getting started",
    "scout shop order", "pack 123 policy",
]


def extract_ym(text: str):
    """Return (year, month) from a filename or date string, or None."""
    low = (text or "").lower()
    m = re.search(r"(20\d{2})[-_ ](\d{1,2})", low)
    if m and 1 <= int(m.group(2)) <= 12:
        return int(m.group(1)), int(m.group(2))
    years = re.findall(r"\b(20\d{2})\b", low)
    month = None
    for tok in re.findall(r"\b([a-z]{3})[a-z]*\b", low):
        if tok in MONTHS:
            month = MONTHS[tok]
            break
    if years:
        return int(years[0]), (month or 9)
    # month name directly followed by a 2-4 digit year, e.g. "oct-23"
    m = re.search(r"\b(" + "|".join(MONTHS) + r")[a-z]*[\s._-]*(\d{2,4})\b", low)
    if m:
        y = int(m.group(2))
        y = y + 2000 if y < 100 else y
        return y, MONTHS[m.group(1)]
    return None


def two_digit_range(text: str):
    """Last resort: 'SY' style '25-26' (consecutive years)."""
    m = re.search(r"(?<!\d)(\d{2})[-/](\d{2})(?!\d)", (text or "").lower())
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if b == a + 1 and 0 <= a <= 40:
            return 2000 + a, 9
    return None


def effective_date(entry: dict, path: Path) -> str:
    """Metadata date, unless it's just the file's download/mtime date."""
    d = entry.get("date", "")
    try:
        mtime = dt.date.fromtimestamp(path.stat().st_mtime).isoformat()
    except OSError:
        mtime = ""
    return "" if d == mtime else d


def scout_year(name: str, date: str, path: Path = None):
    got = extract_ym(name) or extract_ym(date)
    if not got and path is not None:
        got = two_digit_range(name)
    if not got:
        return None
    year, month = got
    if month >= 8:
        return f"SY{year % 100:02d}-{(year + 1) % 100:02d}"
    return f"SY{(year - 1) % 100:02d}-{year % 100:02d}"


def is_evergreen(cat: str, name: str) -> bool:
    if cat in EVERGREEN_CATS:
        return True
    low = name.lower()
    return any(k in low for k in EVERGREEN_KW)


def main():
    meta = json.loads(META.read_text(encoding="utf-8")) if META.exists() else {}
    moves = []
    new_meta = {}

    for root, _dirs, files in os.walk(LIB):
        rel_root = os.path.relpath(root, LIB)
        if rel_root == ".":
            # top-level metadata/manifest files
            for fn in files:
                if fn in ("metadata.json", "manifest.json", "manifest.csv"):
                    continue
            continue
        cat = rel_root.split(os.sep)[0]
        if os.sep in rel_root:
            # already inside a subfolder (e.g. an SY folder or DerbyMagic) -> leave
            for fn in files:
                key = os.path.relpath(os.path.join(root, fn), LIB)
                new_meta[key] = meta.get(key, {})
            continue

        for fn in files:
            if fn in ("metadata.json", "manifest.json", "manifest.csv"):
                continue
            key = f"{cat}/{fn}"
            entry = meta.get(key, {})
            if is_evergreen(cat, fn):
                new_meta[key] = entry
                continue
            date = entry.get("date", "")
            # Ignore the Google-Drive export date when the filename has no date.
            if extract_ym(fn) is None and date in ("2026-09-20", "2026-09-21"):
                date = ""
            sy = scout_year(fn, date, LIB / cat / fn)
            if not sy:
                new_meta[key] = entry  # undated -> leave at root
                continue
            dest_dir = LIB / cat / sy
            dest_dir.mkdir(parents=True, exist_ok=True)
            src = LIB / cat / fn
            dest = dest_dir / fn
            if dest.exists():
                dest = dest_dir / f"{Path(fn).stem}-dup{Path(fn).suffix}"
            shutil.move(str(src), str(dest))
            new_key = f"{cat}/{sy}/{dest.name}"
            new_meta[new_key] = entry
            moves.append(f"{key} -> {new_key}")

    META.write_text(json.dumps(new_meta, indent=2), encoding="utf-8")
    print(f"moved {len(moves)} file(s) into Scouting-Year folders")
    for mv in moves:
        print("  >", mv)


if __name__ == "__main__":
    main()
