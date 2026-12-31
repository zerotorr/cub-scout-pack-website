#!/usr/bin/env python3
"""Bundle software files into per-software subfolders, preserving the original tree.

Moves the flattened software-tools/ files into software-tools/<software>/<original
subpath>/ using the source folder structure, then re-keys metadata. Does NOT
re-add duplicates (it only relocates the files we already have).
"""

import json
import os
import shutil
from pathlib import Path

BASE = Path(__file__).resolve().parent
LIB = BASE / "leader-files"
ST = LIB / "software-tools"
SRC = BASE.parent / "Leader Portal Documents" / "Pack123 docs"
META = LIB / "metadata.json"

BUNDLES = [(SRC / "Pinewood Derby" / "DerbyMagic", "DerbyMagic")]


def source_map(src_tree: Path):
    m = {}
    if not src_tree.is_dir():
        return m
    for root, _dirs, fns in os.walk(src_tree):
        for fn in fns:
            m.setdefault(fn, os.path.relpath(os.path.join(root, fn), src_tree))
    return m


def main():
    for src_tree, name in BUNDLES:
        relmap = source_map(src_tree)
        moved = 0
        for f in list(ST.iterdir()):
            if not f.is_file():
                continue
            rel = relmap.get(f.name, f.name)
            dest = ST / name / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                dest = dest.with_name(f"{dest.stem}-dup{dest.suffix}")
            shutil.move(str(f), str(dest))
            moved += 1
        print(f"moved {moved} file(s) into software-tools/{name}/...")

    # basename -> new relative path under LIB
    by_name = {}
    for root, _dirs, fns in os.walk(ST):
        for fn in fns:
            by_name.setdefault(fn, os.path.relpath(os.path.join(root, fn), LIB))

    meta = json.loads(META.read_text(encoding="utf-8")) if META.exists() else {}
    new_meta = {}
    for key, val in meta.items():
        if key.startswith("software-tools/"):
            base = key.split("/")[-1]
            new_meta[by_name.get(base, key)] = val
        else:
            new_meta[key] = val
    for root, _dirs, fns in os.walk(ST):
        for fn in fns:
            rel = os.path.relpath(os.path.join(root, fn), LIB)
            if rel not in new_meta:
                new_meta[rel] = {"tag": "Pinewood Derby",
                                 "description": f"DerbyMagic software file: {fn}",
                                 "summary_v": 2}
    META.write_text(json.dumps(new_meta, indent=2), encoding="utf-8")
    print(f"metadata entries: {len(new_meta)}")


if __name__ == "__main__":
    main()
