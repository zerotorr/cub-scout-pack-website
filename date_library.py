#!/usr/bin/env python3
"""Add an approximate date to each Library metadata entry.

Order of preference: explicit date in the filename (YYYY-MM-DD / M_D_YY /
year range) -> any 4-digit year -> file modified time.
"""

import datetime as dt
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
LIB = BASE / "leader-files"
META = LIB / "metadata.json"
SKIP = {"metadata.json", "manifest.json", "manifest.csv"}


def guess_date(name: str, path: Path) -> str:
    m = re.search(r"(20\d{2})[-_](20\d{2})", name)
    if m:
        return f"{m.group(1)}–{m.group(2)}"
    m = re.search(r"(20\d{2})[-_ ]?(\d{2})[-_ ]?(\d{2})", name)
    if m:
        y, mo, d = m.groups()
        if 1 <= int(mo) <= 12 and 1 <= int(d) <= 31:
            return f"{y}-{mo}-{d}"
    m = re.search(r"\b(\d{1,2})[_\-.](\d{1,2})[_\-.](\d{2})\b", name)
    if m:
        mo, d, y = m.groups()
        if 1 <= int(mo) <= 12 and 1 <= int(d) <= 31:
            return f"20{y}-{int(mo):02d}-{int(d):02d}"
    m = re.search(r"\b(20\d{2})\b", name)
    if m:
        return m.group(1)
    try:
        return dt.date.fromtimestamp(path.stat().st_mtime).isoformat()
    except OSError:
        return ""


def main():
    force = "--force" in sys.argv
    meta = json.loads(META.read_text(encoding="utf-8")) if META.exists() else {}
    count = 0
    for root, _dirs, fns in __import__("os").walk(LIB):
        for fn in fns:
            if fn in SKIP or fn.startswith("."):
                continue
            path = Path(root) / fn
            key = str(path.relative_to(LIB))
            entry = meta.setdefault(key, {})
            if entry.get("date") and not force:
                continue
            entry["date"] = guess_date(fn, path)
            count += 1
    META.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"dated {count} entries; total {len(meta)}")


if __name__ == "__main__":
    main()
