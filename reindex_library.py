#!/usr/bin/env python3
"""Dedupe the Leader Library and move files to the correct category.

- Exact duplicates (same bytes) -> keep one.
- Near duplicates (same normalized name, e.g. ".pdf" + ".docx" or "... copy") -> keep one.
- Re-applies the category rules so e.g. popcorn lands in `popcorn` (not finance).
Keeper preference: category priority, then format (pdf>docx>xlsx...), then size.
"""

import hashlib
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent
LIB = BASE / "leader-files"

sys.path.insert(0, str(BASE))
from organize_leader_files import category as classify  # noqa: E402

CAT_PRIORITY = [
    "popcorn", "treasurer", "pinewood-derby", "blue-and-gold", "annual-planning",
    "playbooks", "handover", "committee-meetings", "pack-meetings",
    "calendars-planning", "program-resources", "recruitment-marketing", "events",
    "rosters-membership", "forms-waivers", "finance", "software-tools", "historical",
]
EXT_PRIORITY = [".pdf", ".docx", ".xlsx", ".pptx", ".xls", ".doc", ".csv", ".txt", ".odt"]


def cat_rank(c: str) -> int:
    return CAT_PRIORITY.index(c) if c in CAT_PRIORITY else 99


def ext_rank(name: str) -> int:
    e = Path(name).suffix.lower()
    return EXT_PRIORITY.index(e) if e in EXT_PRIORITY else 99


def norm_name(name: str) -> str:
    stem = re.sub(r"\.[A-Za-z0-9]+$", "", name)
    stem = re.sub(r"\(.*?\)", "", stem)
    stem = re.sub(r"\b(copy|final|draft|v\d+)\b", "", stem, flags=re.I)
    return re.sub(r"[^a-z0-9]", "", stem.lower())


def md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def list_files():
    out = []
    for cat in sorted(p for p in LIB.iterdir() if p.is_dir()):
        for f in sorted(cat.iterdir()):
            if f.is_file() and not f.name.startswith("."):
                out.append((cat.name, f))
    return out


def better(a, b):
    ca, pa = a
    cb, pb = b
    ka = (cat_rank(ca), ext_rank(pa.name), -pa.stat().st_size)
    kb = (cat_rank(cb), ext_rank(pb.name), -pb.stat().st_size)
    return a if ka <= kb else b


def main():
    files = list_files()
    removed = []

    # 1) exact duplicates by content hash
    by_hash = defaultdict(list)
    for item in files:
        by_hash[md5(item[1])].append(item)
    keep = []
    for group in by_hash.values():
        best = group[0]
        for g in group[1:]:
            best = better(best, g)
        keep.append(best)
        for g in group:
            if g[1] != best[1]:
                g[1].unlink()
                removed.append(str(g[1].relative_to(LIB)))

    # 2) near duplicates by normalized name
    by_name = defaultdict(list)
    for item in keep:
        by_name[norm_name(item[1].name)].append(item)
    survivors = []
    for group in by_name.values():
        best = group[0]
        for g in group[1:]:
            best = better(best, g)
        survivors.append(best)
        for g in group:
            if g[1] != best[1]:
                g[1].unlink()
                removed.append(str(g[1].relative_to(LIB)))

    # 3) conservative recategorization: only pull popcorn items into `popcorn`
    #    (never move software-tools, which lost its source-path context).
    moved = []
    for cat, f in survivors:
        want = classify(f.name, f"{cat}/{f.name}")
        if want != "popcorn" or cat == "popcorn":
            continue
        dest_dir = LIB / want
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f.name
        n = 1
        while dest.exists():
            dest = dest_dir / f"{f.stem}-{n}{f.suffix}"
            n += 1
        shutil.move(str(f), str(dest))
        moved.append(f"{cat}/{f.name} -> {want}/{dest.name}")

    print(f"removed {len(removed)} duplicate file(s)")
    for r in removed:
        print(f"  x {r}")
    print(f"moved {len(moved)} file(s) to a better category")
    for m in moved:
        print(f"  > {m}")
    remaining = list_files()
    print(f"remaining files: {len(remaining)}")


if __name__ == "__main__":
    main()
