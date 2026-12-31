#!/usr/bin/env python3
"""Organize the dropped Pack documents into leader-library categories.

Reads:  "Leader Portal Documents/Pack123 docs/"
Writes: portal/leader-files/<category>/ + manifest.json/csv

Excludes Windows junk (DerbyMagic installers), .DS_Store, and non-document types.
"""

import csv
import json
import re
import shutil
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
SOURCES = [
    BASE.parent / "Leader Portal Documents" / "Pack123 docs",
    BASE.parent / "Pack123 Notes",
]
DEST = BASE / "leader-files"

KEEP_EXT = None  # keep every file
SKIP_NAMES = {".ds_store"}  # macOS metadata only

# Never ingest medical information (per Pack policy).
SKIP_KEYWORDS = ["medical form", "med form", "ahmr", "health form"]

# Order matters (first match wins). Matched against the full relative path so
# subfolders categorize correctly.
RULES = [
    ("treasurer", ["treasurer", "receipt", "reimburse", "cash box", "storefront",
                   "deposit", "invoice", "payment"]),
    ("popcorn", ["popcorn", "trails end", "trails-end"]),
    ("software-tools", ["derbymagic", ".exe", "driver", "vcredist"]),
    ("pinewood-derby", ["pinewood", "pwd", "derby"]),
    ("blue-and-gold", ["blue and gold", "blue & gold", "crossover", "rank achievement"]),
    ("annual-planning", ["annual plan", "annual planning", "planning forum", "program year"]),
    ("playbooks", ["playbook", "game plan", "run of show"]),
    ("handover", ["handover", "turnover", "role guide", "roles and responsibilities"]),
    ("forms-waivers", ["waiver", "release", "permission slip"]),
    ("rosters-membership", ["roster", "registered scout", "positions", "leader tracker",
                            "paperwork by den", "organizational", "roles"]),
    ("finance", ["budget", "dues", "commission", "inventory", "cost breakdown",
                 "scout account", "dues owed", "financial"]),
    ("committee-meetings", ["committee", "key 3"]),
    ("pack-meetings", ["pack meeting", "court of honor", "program meeting"]),
    ("calendars-planning", ["calendar", "planning"]),
    ("recruitment-marketing", ["welcome flyer", "flyer", "getting started", "recruit"]),
    ("program-resources", ["song book", "skit", "ceremon", "campfire", "uniform",
                           "scout shop", "at-home", "adventure", "den meeting", "den annual"]),
    ("events", ["campout", "day camp", "scout night", "joti", "fred nats", "webelos",
                "roundtable", "campsgiving", "example airfield", "wintoree", "example district",
                "holiday", "overnight", "passport", "torsk", "raingutter", "regatta"]),
]
SENSITIVE = {"treasurer", "finance", "forms-waivers", "rosters-membership"}


def slug(name: str) -> str:
    if "." in name:
        stem, ext = name.rsplit(".", 1)
        ext = "." + ext
    else:
        stem, ext = name, ""
    stem = re.sub(r"[^A-Za-z0-9._ -]", "", stem).strip()
    stem = re.sub(r"\s+", "-", stem)
    stem = re.sub(r"-{2,}", "-", stem).strip("-")
    return (stem or "file") + ext


def category(name: str, rel: str = "") -> str:
    hay = re.sub(r"[-_]+", " ", (rel or name).lower())
    for cat, keys in RULES:
        if any(re.sub(r"[-_]+", " ", k) in hay for k in keys):
            return cat
    return "historical"


def main():
    srcs = [s for s in SOURCES if s.is_dir()]
    if not srcs:
        raise SystemExit(f"no source dirs found: {SOURCES}")
    # Non-destructive: never delete existing files (portal uploads + metadata live here).
    DEST.mkdir(parents=True, exist_ok=True)

    manifest = []
    skipped = []
    added = 0
    for src in srcs:
        for path in sorted(src.rglob("*")):
            if not path.is_file():
                continue
            if path.name.lower() in SKIP_NAMES:
                continue
            rel = str(path.relative_to(src))
            hay = re.sub(r"[-_]+", " ", rel.lower())
            if any(re.sub(r"[-_]+", " ", k) in hay for k in SKIP_KEYWORDS):
                skipped.append(rel)
                continue
            cat = category(path.name, rel)
            outdir = DEST / cat
            outdir.mkdir(parents=True, exist_ok=True)
            target = outdir / slug(path.name)
            if target.exists():
                manifest.append({
                    "category": cat, "file": target.name, "source_root": src.name,
                    "source": rel, "bytes": target.stat().st_size,
                    "sensitive": cat in SENSITIVE,
                })
                continue
            n = 1
            while target.exists():
                target = outdir / f"{target.stem}-{n}{target.suffix}"
                n += 1
            shutil.copy2(path, target)
            added += 1
            manifest.append({
                "category": cat,
                "file": target.name,
                "source_root": src.name,
                "source": rel,
                "bytes": path.stat().st_size,
                "sensitive": cat in SENSITIVE,
            })

    (DEST / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    with (DEST / "manifest.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["category", "file", "source_root", "source", "bytes", "sensitive"])
        w.writeheader()
        w.writerows(manifest)

    counts = Counter(m["category"] for m in manifest)
    print(f"indexed {len(manifest)} source files ({added} newly added) from {len(srcs)} source(s)")
    for k, v in sorted(counts.items()):
        print(f"  {k}: {v}")
    if skipped:
        print(f"skipped {len(skipped)} medical file(s): {skipped}")


if __name__ == "__main__":
    main()
