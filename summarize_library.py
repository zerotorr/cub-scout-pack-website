#!/usr/bin/env python3
"""Summarize every Library document in one sentence (local LLM + vision).

- Text docs (pdf/docx/xlsx/csv/txt/odt): extract text, ask gemma4 for a one-sentence
  summary + an event/category tag.
- Images: ask gemma4 (vision) what the image is; receipts include the total.
- Writes leader-files/metadata.json incrementally; safe to re-run (batched).

Usage: python summarize_library.py [--limit N] [--force]
"""

import base64
import json
import re
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
LIB = BASE / "leader-files"
META = LIB / "metadata.json"
MODEL = "gemma4:latest"
OLLAMA = "http://127.0.0.1:11434/api/generate"
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}
SOFTWARE_EXT = {".exe", ".dll", ".inf", ".cat", ".ico", ".ini", ".xml"}
SKIP = {"metadata.json", "manifest.json", "manifest.csv"}

TEXT_PROMPT = (
    "You are cataloguing documents for a Cub Scout pack's leader library. "
    "In ONE concise sentence, say what this document is and its purpose. "
    "If it is a receipt, invoice, or financial document, include the total dollar amount. "
    "Then on a new line write 'TAG: ' followed by a short event or category label "
    "(e.g. Pinewood Derby, Rain Gutter Regatta, Crossover, Blue and Gold, Advancements, "
    "Membership/Renewal, Scouting for Food, Popcorn, Treasurer/Receipts, Committee Meeting, "
    "Planning, Recruitment, Training).\n\nDOCUMENT TEXT:\n"
)
IMAGE_PROMPT = (
    "This image belongs to a Cub Scout pack's document library. In ONE concise sentence, "
    "describe what it shows. If it is a receipt, say what was purchased and the total amount. "
    "Then on a new line write 'TAG: ' followed by a short event or category label."
)


def _llm(prompt: str, images=None, timeout=240) -> str:
    payload = {"model": MODEL, "prompt": prompt, "stream": False,
               "options": {"temperature": 0.2, "num_ctx": 8192}}
    if images:
        payload["images"] = images
    req = urllib.request.Request(OLLAMA, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode()).get("response", "").strip()


def _pdf(path: Path) -> str:
    from pypdf import PdfReader
    reader = PdfReader(str(path))
    return "\n".join((p.extract_text() or "") for p in reader.pages)[:6000]


def _docx(path: Path) -> str:
    import docx
    d = docx.Document(str(path))
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for table in d.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)[:6000]


def _pptx(path: Path) -> str:
    from pptx import Presentation
    prs = Presentation(str(path))
    out = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                out.append(shape.text_frame.text.strip())
    return "\n".join(out)[:6000]


def _xls(path: Path) -> str:
    import xlrd
    wb = xlrd.open_workbook(str(path))
    out = []
    for sh in wb.sheets():
        out.append(f"Sheet: {sh.name}")
        for r in range(min(sh.nrows, 40)):
            cells = [str(sh.cell_value(r, c)) for c in range(sh.ncols)
                     if str(sh.cell_value(r, c)).strip()]
            if cells:
                out.append(" | ".join(cells))
    return "\n".join(out)[:4000]


def _docx_images(path: Path, max_images: int = 2):
    """Extract embedded PNG/JPEG images from a .docx (for image-only documents)."""
    out = []
    try:
        with zipfile.ZipFile(path) as z:
            media = sorted(n for n in z.namelist() if n.startswith("word/media/"))
            for name in media:
                data = z.read(name)
                if data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff" or data[:4] == b"GIF8":
                    out.append(base64.b64encode(data).decode())
                if len(out) >= max_images:
                    break
    except Exception:
        pass
    return out


def _pdf_images(path: Path, max_pages: int = 2, scale: float = 2.0):
    """Render the first pages of a (scanned) PDF to base64 PNGs for vision."""
    import io
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(path))
    images = []
    for i in range(min(len(pdf), max_pages)):
        pil = pdf[i].render(scale=scale).to_pil()
        buf = io.BytesIO()
        pil.save(buf, format="PNG")
        images.append(base64.b64encode(buf.getvalue()).decode())
    return images


def _xlsx(path: Path) -> str:
    import openpyxl
    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    lines = [f"Sheets: {', '.join(wb.sheetnames)}"]
    ws = wb[wb.sheetnames[0]]
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i > 40:
            break
        cells = [str(c) for c in row if c is not None]
        if cells:
            lines.append(" | ".join(cells))
    return "\n".join(lines)[:4000]


def _csv(path: Path) -> str:
    out = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for i, line in enumerate(fh):
            if i > 40:
                break
            out.append(line.rstrip())
    return "\n".join(out)[:4000]


def _odt(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("content.xml").decode("utf-8", "replace")
        return re.sub(r"<[^>]+>", " ", xml)[:4000]
    except Exception:
        return ""


def extract(path: Path) -> str:
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            return _pdf(path)
        if ext == ".docx":
            return _docx(path)
        if ext == ".xlsx":
            return _xlsx(path)
        if ext == ".xls":
            return _xls(path)
        if ext == ".pptx":
            return _pptx(path)
        if ext == ".csv":
            return _csv(path)
        if ext == ".odt":
            return _odt(path)
        if ext in (".txt", ".md"):
            return path.read_text(encoding="utf-8", errors="replace")[:4000]
    except Exception as exc:
        return f"(could not read: {exc})"
    return ""


def parse_response(text: str):
    tag = ""
    lines = text.strip().splitlines()
    body = []
    for line in lines:
        m = re.match(r"^\s*TAG:\s*(.+)$", line, re.I)
        if m:
            tag = m.group(1).strip().strip(".")
        else:
            body.append(line)
    summary = " ".join(" ".join(body).split()).strip()
    return summary, tag


def summarize_file(path: Path):
    ext = path.suffix.lower()
    if ext in IMAGE_EXT:
        b64 = base64.b64encode(path.read_bytes()).decode()
        raw = _llm(IMAGE_PROMPT, images=[b64])
    elif ext in SOFTWARE_EXT:
        return "Software component (DerbyMagic pinewood-derby timing software).", "Pinewood Derby"
    else:
        text = extract(path)
        if len(text.strip()) < 40 and ext == ".pdf":
            # Scanned/image PDF: render pages and use vision.
            try:
                images = _pdf_images(path)
                raw = _llm(IMAGE_PROMPT, images=images) if images else _llm(TEXT_PROMPT + text)
            except Exception as exc:
                return f"{path.stem.replace('-', ' ')} (no extractable text: {exc}).", ""
        elif not text.strip():
            images = _docx_images(path) if ext == ".docx" else []
            if images:
                raw = _llm(IMAGE_PROMPT, images=images)
            else:
                return f"{path.stem.replace('-', ' ').strip().capitalize()}.", ""
        else:
            raw = _llm(TEXT_PROMPT + text[:6000])
    summary, tag = parse_response(raw)
    return (summary or path.stem.replace("-", " ")), tag


def main():
    limit = 25
    force = "--force" in sys.argv
    redo_empty = "--redo-empty" in sys.argv
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])

    meta = {}
    if META.exists():
        try:
            meta = json.loads(META.read_text(encoding="utf-8"))
        except ValueError:
            meta = {}

    import os
    todo = []
    for root, _dirs, fns in os.walk(LIB):
        for fn in sorted(fns):
            if fn in SKIP or fn.startswith("."):
                continue
            f = Path(root) / fn
            key = str(f.relative_to(LIB))
            entry = meta.get(key, {})
            bad = ("no extractable text" in entry.get("description", "")
                   or "could not read" in entry.get("description", ""))
            if entry.get("summary_v") == 2 and not force and not (redo_empty and bad):
                continue
            todo.append((key, f))

    print(f"{len(todo)} file(s) to summarize; processing {min(limit, len(todo))}")
    done = 0
    for key, f in todo[:limit]:
        t = time.time()
        try:
            summary, tag = summarize_file(f)
        except Exception as exc:
            summary, tag = f"{f.stem.replace('-', ' ')} (summary failed: {exc})", ""
        old = meta.get(key, {})
        meta[key] = {
            "tag": tag or old.get("tag", ""),
            "description": summary,
            "date": old.get("date", ""),
            "summary_v": 2,
        }
        done += 1
        print(f"  [{done}] {key}  ({time.time() - t:.0f}s)\n      {summary[:120]}  | TAG: {tag}")
        META.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print(f"done {done}; remaining {len(todo) - done}")


if __name__ == "__main__":
    main()
