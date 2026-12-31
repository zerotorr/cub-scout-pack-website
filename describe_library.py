#!/usr/bin/env python3
"""Generate tag + description metadata for the Leader Library.

Writes portal/leader-files/metadata.json: { "<category>/<file>": {tag, description} }.
- Tag = specific event/program (Pinewood Derby, Rain Gutter Regatta, Crossover, ...).
- Description = short human summary; receipts include the total amount.
Existing entries are preserved (so portal-added tags survive); use --force to rebuild.
"""

import json
import re
import sys
from pathlib import Path

from pypdf import PdfReader

BASE = Path(__file__).resolve().parent
LIB = BASE / "leader-files"
META = LIB / "metadata.json"

# filename/path keyword -> event/program tag (first match wins)
TAGS = [
    ("pinewood derby", ["pinewood", "pwd", "derby"]),
    ("raingutter regatta", ["raingutter", "rain gutter", "regatta"]),
    ("crossover", ["crossover"]),
    ("blue and gold", ["blue and gold", "blue & gold", "rank achievement"]),
    ("advancements", ["advancement", "rank", "badge", "belt loop", "pins", "arrow of light"]),
    ("membership / renewal", ["membership", "renewal", "registered scout", "roster", "dues owed"]),
    ("scouting for food", ["scouting for food"]),
    ("popcorn", ["popcorn", "trails end"]),
    ("treasurer / receipts", ["receipt", "invoice", "deposit", "reimburse", "payment", "treasurer"]),
    ("campout", ["campout", "camp out", "overnight"]),
    ("day camp", ["day camp"]),
    ("scout night", ["scout night", "fred nats", "frednats"]),
    ("district roundtable", ["roundtable"]),
    ("jota / joti", ["joti", "jota"]),
    ("uniforms", ["uniform", "class b", "neckerchief"]),
    ("committee meeting", ["committee", "key 3"]),
    ("pack meeting", ["pack meeting", "court of honor", "program meeting"]),
    ("planning", ["annual plan", "planning", "calendar", "program year"]),
    ("recruitment", ["welcome flyer", "flyer", "recruit", "getting started"]),
    ("program resources", ["song book", "skit", "ceremon", "campfire", "adventure"]),
    ("derby software", ["derbymagic", "driver", "vcredist"]),
]

RECEIPT_HINTS = ("receipt", "invoice", "deposit", "reimburse", "paid", "payment", "total")


def _humanize(name: str) -> str:
    stem = re.sub(r"\.[A-Za-z0-9]+$", "", name)
    stem = re.sub(r"[-_]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    return stem[:1].upper() + stem[1:]


def _tag_for(rel: str) -> str:
    hay = re.sub(r"[-_]+", " ", rel.lower())
    for tag, keys in TAGS:
        if any(k in hay for k in keys):
            return tag
    return "general"


def _pdf_text(path: Path, limit: int = 6000) -> str:
    try:
        reader = PdfReader(str(path))
        text = ""
        for page in reader.pages:
            text += (page.extract_text() or "") + "\n"
            if len(text) > limit:
                break
        return text
    except Exception:
        return ""


def _amounts(text: str):
    vals = []
    for raw in re.findall(r"\$\s?([0-9][0-9,]*(?:\.[0-9]{2})?)", text):
        try:
            vals.append(float(raw.replace(",", "")))
        except ValueError:
            pass
    return vals


def _amount_from_name(name: str):
    m = re.search(r"(\d+(?:\.\d{2}))", name)
    return float(m.group(1)) if m else None


def describe(path: Path, rel: str):
    tag = _tag_for(rel)
    text = ""
    if path.suffix.lower() == ".pdf":
        text = _pdf_text(path)
    low = (rel + " " + text[:1500]).lower()
    in_treasurer = "treasurer" in rel.lower() or "receipt" in rel.lower()
    is_receipt = in_treasurer or any(h in low for h in RECEIPT_HINTS)

    if is_receipt:
        vals = _amounts(text)
        total = max(vals) if vals else _amount_from_name(path.name)
        label = _humanize(re.sub(r"^[0-9]+(?:\.[0-9]{2})?[-_ ]*", "", path.name))
        desc = "Receipt"
        if total is not None:
            desc += f" — total ${total:,.2f}"
        if label:
            desc += f". {label}"
        return tag, desc

    if text:
        snippet = " ".join(text.split())
        snippet = snippet[:220].strip()
        if snippet:
            return tag, snippet

    kind = path.suffix.lstrip(".").upper() or "file"
    return tag, f"{_humanize(path.name)} ({kind})"


def main():
    force = "--force" in sys.argv
    existing = {}
    if META.exists():
        try:
            existing = json.loads(META.read_text(encoding="utf-8"))
        except ValueError:
            existing = {}
    meta = dict(existing)
    count = 0
    for cat_dir in sorted(p for p in LIB.iterdir() if p.is_dir()):
        for f in sorted(cat_dir.iterdir()):
            if not f.is_file() or f.name.startswith("."):
                continue
            key = f"{cat_dir.name}/{f.name}"
            if key in meta and not force:
                continue
            tag, desc = describe(f, key)
            meta[key] = {"tag": tag, "description": desc}
            count += 1
    META.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"metadata entries: {len(meta)} ({count} generated/updated)")


if __name__ == "__main__":
    main()
