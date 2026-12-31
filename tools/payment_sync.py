#!/usr/bin/env python3
"""Pack 123 Scoutbook Payment Log importer and leader-page generator.

Implements PAYMENT_SYNC_SPEC_v1.md (shared spec v1).
Pack 123 unit choices:
  * Headline balance (Format A) is Scoutbook Net Change from the latest row
    (max Log Date, then max Payment Log ID). Computed sum is still calculated
    and mismatches are flagged for the treasurer.
  * removed_in_export rows go on a treasurer review list (not auto-deleted)
    and are excluded from totals.
  * Each unit has its own store, pull, and alias table.

Running the same full export twice must produce no store or page changes.
Scoutbook is read-only; this script never writes back to Scoutbook.
"""
from __future__ import annotations

import argparse
import csv
import html
import io
import json
import re
import sys
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore


ET = ZoneInfo("America/New_York") if ZoneInfo else None
FOUR_DP = Decimal("0.0001")
TWO_DP = Decimal("0.01")
KNOWN_TYPES = {"Charge", "Payment", "Credit", "Debit", "Deposit", "Refund"}
TYPE_NORMALIZE = {"Deposit": "Payment", "Refund": "Credit"}
NEGATIVE_TYPES = {"Charge", "Debit"}
POSITIVE_TYPES = {"Payment", "Credit"}
KNOWN_CHARGE_KEYS = {
    "Dues",
    "Registration/Dues",
    "Recharter",
    "Campout",
    "Summer Camp",
    "Day Camp",
    "Pinewood Derby",
    "Mount Vernon",
    "Cuboree",
    "Uniform",
}
ACCOUNT_CREDIT_KEY = "Account Credit"

# Longer / more specific aliases first. Patterns run against normalized text.
PACK123_ALIAS_RULES = [
    ("Registration/Dues", re.compile(
        r"^(scout renewal|registration reimbursement|scout dues for 2026/2027|"
        r"scout registration)$"
    )),
    ("Recharter", re.compile(
        r"^(recharter|recharter fee \+ pack dues|recharter fee 2024 \+ pack dues|"
        r"recharter & dues 2024)$"
    )),
    ("Dues", re.compile(
        r"^(dues|quarterly dues|hardgood|hardgoods|pack dues|"
        r"pack dues 24/25|pack dues 2025-2026|pack dues 25/26|pack dues 2024)$"
    )),
    ("Summer Camp", re.compile(
        r"^(summer camp|summer camp deposit|camp example camp|example camp 2025|"
        r"example camp camp scout|example camp camp adult|example camp camp|example camp adult|"
        r"deposit for example camp|summer camp - example camp.*)$"
    )),
    ("Day Camp", re.compile(r"^(scout day camp|day camp 2026|2026 day camp)$")),
    ("Campout", re.compile(
        r"^(campout|camporee|campsgiving|wintoree|lake camp|westmoreland|"
        r"spring camp|spring campout|spring camp out|fall camp out|"
        r"fall campout 24|fall campout)$"
    )),
    ("Pinewood Derby", re.compile(r"^(pinewood derby|district pinewood derby)$")),
    ("Mount Vernon", re.compile(r"^(mount vernon|mount vernon trip)$")),
    ("Cuboree", re.compile(r"^cuboree$")),
    ("Uniform", re.compile(
        r"^(uniform item|class b shirts|class b order|class b shirt)$"
    )),
]

ACCOUNT_CREDIT_RE = re.compile(
    r"(\bpopcorn\b|previous starting balance|"
    r"\btransfer from\b|\bmove from\b|payment to scout account)",
    re.I,
)
TRAILING_TYPE_RE = re.compile(
    r"\s*-\s*(charge|payment|credit|debit)\s*$", re.I
)
TRAILING_AMOUNT_RE = re.compile(
    r"\s*\$\s*-?\d{1,3}(?:,\d{3})*(?:\.\d+)?\s*$|\s*\$\s*-?\d+(?:\.\d+)?\s*$"
)
AMOUNT_LIKE_RE = re.compile(
    r"^[+-]?\$?\d{1,3}(?:,\d{3})*(?:\.\d+)?$|^[+-]?\$?\d+(?:\.\d+)?$"
)
DATE_FORMATS = (
    "%m/%d/%Y %I:%M:%S %p",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y",
)

FORMAT_A_REQUIRED = {
    "Payment Log ID",
    "Payment Type",
    "BSA Member ID",
    "First Name",
    "Last Name",
    "Log Date",
    "Description",
    "Amount",
}
FORMAT_B_REQUIRED = {
    "Payment Log ID",
    "Payment Type",
    "Member ID",
    "First Name",
    "Last Name",
    "Date",
    "Description",
    "Amount",
}


class SyncFail(Exception):
    """Unrecoverable import failure; the existing store must be left untouched."""


def money4(value: Decimal) -> str:
    return str(value.quantize(FOUR_DP, rounding=ROUND_HALF_UP))


def money2(value: Decimal) -> str:
    return str(value.quantize(TWO_DP, rounding=ROUND_HALF_UP))


def parse_amount(raw: str):
    text = (raw or "").strip().replace(",", "").replace("$", "")
    text = text.replace("(", "-").replace(")", "")
    if text == "":
        return None
    try:
        return Decimal(text).quantize(FOUR_DP, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None


def is_amount_like(raw: str) -> bool:
    text = (raw or "").strip()
    if not text:
        return False
    if parse_amount(text) is None:
        return False
    return bool(AMOUNT_LIKE_RE.match(text.replace(" ", "")))


def parse_date(raw: str):
    text = (raw or "").strip()
    if not text:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def iso_date(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d")


def display_date(iso: str) -> str:
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%b %-d, %Y")
    except ValueError:
        return iso


def now_et() -> datetime:
    if ET is not None:
        return datetime.now(ET)
    return datetime.now()


def format_last_synced(iso_ts: str) -> str:
    """Render an ISO timestamp in America/New_York with an ET label."""
    if not iso_ts:
        return "unknown"
    text = iso_ts
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        if ET is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=ET)
            else:
                dt = dt.astimezone(ET)
        return dt.strftime("%b %-d, %Y, %-I:%M %p ET")
    except ValueError:
        return iso_ts


def normalize_header(name) -> str:
    return (name or "").strip()


def normalize_id(value) -> str:
    return (value or "").strip().strip('"').replace(" ", "").replace(",", "")


def normalize_name(value) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def normalize_description(value) -> str:
    text = re.sub(r"\s+", " ", (value or "").strip().lower())
    prev = None
    while prev != text:
        prev = text
        text = TRAILING_TYPE_RE.sub("", text).strip()
        text = TRAILING_AMOUNT_RE.sub("", text).strip()
    return text.strip(" -")


def apply_alias(normalized: str):
    if not normalized:
        return None
    for key, pattern in PACK123_ALIAS_RULES:
        if pattern.match(normalized):
            return key
    return None


def is_account_credit(payment_type: str, description: str, category: str) -> bool:
    if payment_type not in POSITIVE_TYPES:
        return False
    blob = " ".join([description or "", category or ""])
    return bool(ACCOUNT_CREDIT_RE.search(blob))


def mapping_key(row, payment_type):
    """Return (key, source, is_account_credit, needs_alias)."""
    apply_to_id = (row.get("Apply To Payment Log ID") or "").strip()
    apply_towards = (row.get("Apply Payment Towards") or "").strip()
    category = (row.get("Category") or "").strip()
    description = (row.get("Description") or "").strip()
    if is_account_credit(payment_type, description, category):
        return ACCOUNT_CREDIT_KEY, "account-credit-rule", True, False
    if apply_to_id:
        raw = "Payment Log ID " + apply_to_id
        alias = apply_alias(normalize_description(raw)) or raw
        return alias, "apply-to-id", False, alias not in KNOWN_CHARGE_KEYS and alias != ACCOUNT_CREDIT_KEY
    for raw, source in (
        (apply_towards, "apply-payment-towards"),
        (category, "category"),
        (description, "description"),
    ):
        if raw:
            normalized = normalize_description(raw)
            alias = apply_alias(normalized)
            if alias:
                return alias, source, False, False
            display = re.sub(r"\s+", " ", raw).strip()
            return display, source, False, True
    return "Unmapped", "none", False, True


def canonicalize_type(raw):
    typ = (raw or "").strip()
    if typ in TYPE_NORMALIZE:
        return TYPE_NORMALIZE[typ], typ
    if typ in KNOWN_TYPES:
        return typ, typ
    return None, typ


def _read_rows(path: Path):
    raw = path.read_text(encoding="utf-8-sig")
    lines = raw.splitlines()
    header_idx = None
    for i, line in enumerate(lines):
        if "Payment Log ID" in line and "Payment Type" in line:
            header_idx = i
            break
    if header_idx is None:
        raise SyncFail("Required headers missing: no Payment Log ID / Payment Type header row.")
    blob = "\n".join(lines[header_idx:]) + "\n"
    reader = csv.reader(io.StringIO(blob))
    rows = list(reader)
    if not rows:
        raise SyncFail("Required headers missing: empty CSV after preamble.")
    headers = [normalize_header(h) for h in rows[0]]
    if headers and headers[0] == "":
        headers[0] = "Member Type"
    if "SB User ID" not in headers:
        for i, h in enumerate(headers):
            if h.replace(" ", "") == "SBUserID" or h.endswith("SB User ID"):
                headers[i] = "SB User ID"
    if "Patrol" in headers and "Den" not in headers:
        headers[headers.index("Patrol")] = "Unit Group"
    if "Den" in headers:
        headers[headers.index("Den")] = "Unit Group"
    data = [r for r in rows[1:] if any((c or "").strip() for c in r)]
    return headers, data, detect_format(headers)


def detect_format(headers):
    names = set(headers)
    if "Transaction ID" in names or "Apply To Payment Log ID" in names:
        if "Net Change" not in names:
            return "B"
    if "Payment Log ID" in names and "Payment Type" in names:
        return "A"
    raise SyncFail("Could not detect Payment Log format from headers: " + ", ".join(headers))


def apply_column_guard(headers, data, fmt):
    """Return (headers, accepted_rows, quarantined, data_row_count)."""
    quarantined = []
    if fmt != "A":
        return headers, data, quarantined, len(data)

    headers = list(headers)
    if "Apply Payment Towards" not in headers and "Net Change" in headers and len(headers) == 17:
        idx = headers.index("Net Change")
        headers = headers[:idx] + ["Apply Payment Towards"] + headers[idx:]

    expected = len(headers)
    accepted = []
    for i, row in enumerate(data, start=1):
        fields = list(row)
        if len(fields) == expected and expected in (17, 18):
            accepted.append(fields)
            continue
        if expected == 18 and len(fields) == 18:
            accepted.append(fields)
            continue
        if len(fields) == 17 and expected >= 17:
            slot = headers.index("Apply Payment Towards") if "Apply Payment Towards" in headers else 15
            probe_idx = min(slot, len(fields) - 1)
            if is_amount_like(fields[probe_idx]):
                fields = fields[:slot] + [""] + fields[slot:]
                if len(fields) == expected or len(fields) == 18:
                    accepted.append(_resize(fields, expected))
                    continue
        quarantined.append({
            "reason": "column-count",
            "row_number": i,
            "field_count": len(row),
            "preview": [c[:80] for c in row[:8]],
        })
    return headers, accepted, quarantined, len(data)


def _resize(fields, expected):
    if len(fields) < expected:
        return fields + [""] * (expected - len(fields))
    return fields[:expected]


def row_to_dict(headers, fields):
    values = _resize(fields, len(headers))
    return {headers[i]: values[i] for i in range(len(headers))}


def remap_format_b(row):
    out = dict(row)
    if "Member ID" in out and not out.get("BSA Member ID"):
        out["BSA Member ID"] = out.get("Member ID") or ""
    if "Date" in out and not out.get("Log Date"):
        out["Log Date"] = out.get("Date") or ""
    if "Transaction ID" in out and not out.get("Check or Trxn ID"):
        out["Check or Trxn ID"] = out.get("Transaction ID") or ""
    if "NickName" in out and not out.get("Nick Name"):
        out["Nick Name"] = out.get("NickName") or ""
    return out


def is_full_export(path: Path, fmt: str, partial_flag: bool = False) -> bool:
    if partial_flag:
        return False
    name = path.name.lower().replace("-", "").replace("_", "")
    if fmt == "A" and "paymentlogreport" in name:
        return True
    if fmt == "A" and "paymentlogdetail" in name:
        return True
    return False


def parse_export(path: Path):
    headers, data, fmt = _read_rows(path)
    required = FORMAT_A_REQUIRED if fmt == "A" else FORMAT_B_REQUIRED
    missing = sorted(required - set(headers))
    if missing:
        raise SyncFail("Required headers missing: " + ", ".join(missing))

    headers, accepted, quarantined, raw_count = apply_column_guard(headers, data, fmt)
    parsed = []
    needs_alias = {}

    for i, fields in enumerate(accepted, start=1):
        row = row_to_dict(headers, fields)
        if fmt == "B":
            row = remap_format_b(row)
        reason = None
        typ, typ_raw = canonicalize_type(row.get("Payment Type") or "")
        if typ is None:
            reason = "unknown-payment-type"
        amount = parse_amount(row.get("Amount") or "")
        if reason is None and amount is None:
            reason = "bad-amount"
        dt = parse_date(row.get("Log Date") or "")
        if reason is None and dt is None:
            reason = "bad-date"
        pid = (row.get("Payment Log ID") or "").strip()
        if reason is None and not pid:
            reason = "missing-payment-log-id"
        if reason:
            quarantined.append({
                "reason": reason,
                "row_number": i,
                "payment_log_id": pid,
                "payment_type": typ_raw,
                "preview": {
                    "name": "{0} {1}".format(row.get("First Name") or "", row.get("Last Name") or "").strip(),
                    "date": row.get("Log Date") or "",
                    "amount": row.get("Amount") or "",
                    "description": (row.get("Description") or "")[:80],
                },
            })
            continue
        key, source, acct, alias_needed = mapping_key(row, typ)
        if alias_needed:
            needs_alias[key] = needs_alias.get(key, 0) + 1
        net_raw = (row.get("Net Change") or "").strip() if fmt == "A" else ""
        net = parse_amount(net_raw) if net_raw else None
        parsed.append({
            "payment_log_id": pid,
            "payment_type": typ,
            "payment_type_raw": typ_raw,
            "log_date": iso_date(dt),
            "log_date_raw": (row.get("Log Date") or "").strip(),
            "amount": money4(amount),
            "bsa_member_id": normalize_id(row.get("BSA Member ID")),
            "sb_user_id": normalize_id(row.get("SB User ID")),
            "first_name": (row.get("First Name") or "").strip(),
            "middle_name": (row.get("Middle Name") or "").strip(),
            "last_name": (row.get("Last Name") or "").strip(),
            "nick_name": (row.get("Nick Name") or "").strip(),
            "member_type": (row.get("Member Type") or "").strip(),
            "unit_group": (row.get("Unit Group") or "").strip(),
            "description": (row.get("Description") or "").strip(),
            "category": (row.get("Category") or "").strip(),
            "apply_payment_towards": (row.get("Apply Payment Towards") or "").strip(),
            "apply_to_payment_log_id": (row.get("Apply To Payment Log ID") or "").strip(),
            "check_or_trxn_id": (row.get("Check or Trxn ID") or "").strip(),
            "net_change": money4(net) if net is not None else None,
            "notes": (row.get("Notes") or "").strip(),
            "charge_key": key,
            "mapping_source": source,
            "account_credit": acct,
            "needs_alias": alias_needed,
            "format": fmt,
            "source_file": path.name,
            "removed_in_export": False,
            "manual": False,
        })

    threshold = min(0.02 * raw_count, 10) if raw_count else 0
    if raw_count and len(quarantined) >= threshold and threshold > 0:
        raise SyncFail(
            "Quarantine threshold exceeded: {0} of {1} rows quarantined "
            "(limit is min(2% of rows, 10) = {2:.2f}). Store not updated.".format(
                len(quarantined), raw_count, threshold
            )
        )
    return {
        "format": fmt,
        "headers": headers,
        "rows": parsed,
        "quarantine": quarantined,
        "needs_alias": needs_alias,
        "raw_count": raw_count,
        "accepted_count": len(parsed),
        "full_export": is_full_export(path, fmt),
    }


def _csv_get(row, *names):
    stripped = {normalize_header(k): (v or "") for k, v in row.items()}
    for name in names:
        if name in stripped:
            return stripped[name].strip().strip('"')
    return ""


def load_roster(paths):
    by_id = {}
    order = []
    for path in paths:
        if path is None or not Path(path).exists():
            continue
        path = Path(path)
        text = path.read_text(encoding="utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        kind = "adult" if "adult" in path.name.lower() else "scout"
        for raw in reader:
            mid = normalize_id(_csv_get(raw, "BSA Member ID", "Member ID"))
            first = _csv_get(raw, "First Name")
            last = _csv_get(raw, "Last Name")
            if not mid and not (first or last):
                continue
            nick = _csv_get(raw, "Nickname", "Nick Name", "NickName")
            den_type = _csv_get(raw, "Den Type")
            den_num = _csv_get(raw, "Den Number")
            den = " ".join(p for p in (den_type, den_num) if p).strip()
            position = _csv_get(raw, "Position")
            key = mid or "name:{0}|{1}".format(normalize_name(first), normalize_name(last))
            if key not in by_id:
                by_id[key] = {
                    "bsa_member_id": mid,
                    "first_name": first,
                    "last_name": last,
                    "nick_name": nick,
                    "kind": kind,
                    "den": den,
                    "positions": [position] if position else [],
                    "source_file": path.name,
                }
                order.append(key)
            else:
                person = by_id[key]
                if position and position not in person["positions"]:
                    person["positions"].append(position)
                if not person["den"] and den:
                    person["den"] = den
                if not person["nick_name"] and nick:
                    person["nick_name"] = nick
                if person["kind"] != kind and kind == "scout":
                    person["kind"] = "scout"
    return [by_id[k] for k in order]


def name_keys(person):
    first = normalize_name(person.get("first_name"))
    last = normalize_name(person.get("last_name"))
    nick = normalize_name(person.get("nick_name"))
    keys = []
    if first and last:
        keys.append(first + "|" + last)
    if nick and last and nick != first:
        keys.append(nick + "|" + last)
    return keys


def build_match_indexes(roster):
    by_id = {}
    by_name = {}
    for person in roster:
        mid = person.get("bsa_member_id") or ""
        if mid:
            by_id.setdefault(mid, []).append(person)
        for key in name_keys(person):
            by_name.setdefault(key, []).append(person)
    return by_id, by_name


def _unique_people(hits):
    unique = []
    seen = set()
    for p in hits:
        pid = p.get("bsa_member_id") or id(p)
        if pid not in seen:
            seen.add(pid)
            unique.append(p)
    return unique


def match_row(row, by_id, by_name):
    mid = row.get("bsa_member_id") or ""
    first = row.get("first_name") or ""
    last = row.get("last_name") or ""
    nick = row.get("nick_name") or ""
    name_try = []
    if normalize_name(first) and normalize_name(last):
        name_try.append(normalize_name(first) + "|" + normalize_name(last))
    if normalize_name(nick) and normalize_name(last):
        name_try.append(normalize_name(nick) + "|" + normalize_name(last))

    def name_match(required_id=None):
        for key in name_try:
            unique = _unique_people(by_name.get(key) or [])
            if len(unique) == 1:
                other = unique[0].get("bsa_member_id") or ""
                if required_id and other and other != required_id:
                    return {"match_status": "unmatched", "match_method": "id-conflict", "matched_bsa_id": required_id}
                return {
                    "match_status": "matched",
                    "match_method": "name",
                    "matched_bsa_id": unique[0].get("bsa_member_id") or (required_id or ""),
                    "roster_name": (unique[0]["first_name"] + " " + unique[0]["last_name"]).strip(),
                    "roster_kind": unique[0]["kind"],
                    "roster_den": unique[0].get("den") or "",
                }
            if len(unique) > 1:
                return {"match_status": "unmatched", "match_method": "name-ambiguous", "matched_bsa_id": required_id or ""}
        return None

    if mid:
        hits = by_id.get(mid) or []
        if len(hits) == 1:
            return {
                "match_status": "matched",
                "match_method": "bsa-member-id",
                "matched_bsa_id": hits[0]["bsa_member_id"],
                "roster_name": (hits[0]["first_name"] + " " + hits[0]["last_name"]).strip(),
                "roster_kind": hits[0]["kind"],
                "roster_den": hits[0].get("den") or "",
            }
        if len(hits) > 1:
            return {"match_status": "unmatched", "match_method": "id-conflict", "matched_bsa_id": mid}
        found = name_match(required_id=mid)
        if found:
            return found
        return {"match_status": "unmatched", "match_method": "no-roster-hit", "matched_bsa_id": mid}

    found = name_match()
    if found:
        return found
    return {"match_status": "unmatched", "match_method": "no-roster-hit", "matched_bsa_id": ""}


def load_store(path: Path):
    if not path.exists():
        return empty_store()
    return json.loads(path.read_text(encoding="utf-8"))


def empty_store():
    return {
        "version": 1,
        "unit": "P0123F",
        "last_synced_at": None,
        "last_export_file": None,
        "last_export_format": None,
        "last_good_row_count": 0,
        "last_export_full": False,
        "rows": {},
        "manual_rows": {},
        "quarantine": [],
        "needs_alias": [],
        "unmatched": [],
        "removed_review": [],
        "mismatches": [],
        "people": [],
        "roster": [],
        "sync_report": {},
    }


def _person_label(row):
    return "{0} {1}".format(row.get("first_name") or "", row.get("last_name") or "").strip()


def _removed_item(pid, row):
    return {
        "payment_log_id": pid,
        "bsa_member_id": row.get("bsa_member_id") or "",
        "name": _person_label(row),
        "log_date": row.get("log_date"),
        "payment_type": row.get("payment_type"),
        "amount": row.get("amount"),
        "description": row.get("description"),
        "reason": "missing-from-full-export",
    }


def upsert_store(store, parsed, roster, export_path, partial=False):
    by_id, by_name = build_match_indexes(roster)
    incoming = {r["payment_log_id"]: r for r in parsed["rows"]}
    manual_ids = set((store.get("manual_rows") or {}).keys())
    conflict_manual = sorted(set(incoming) & manual_ids)
    if conflict_manual:
        raise SyncFail(
            "Incoming Payment Log IDs collide with manual rows: "
            + ", ".join(conflict_manual[:8])
            + ". Manual rows must never reuse a Payment Log ID."
        )

    existing = dict(store.get("rows") or {})
    stats = {"inserted": 0, "updated": 0, "unchanged": 0, "removed": 0, "cleared_removed": 0}

    for pid, row in incoming.items():
        match = match_row(row, by_id, by_name)
        row = dict(row)
        row.update(match)
        prev = existing.get(pid)
        if prev is None:
            existing[pid] = row
            stats["inserted"] += 1
        else:
            def _core(d):
                return {k: v for k, v in d.items() if k != "removed_in_export"}
            if _core(prev) == _core(row) and not prev.get("removed_in_export"):
                stats["unchanged"] += 1
                existing[pid] = prev
            else:
                if prev.get("removed_in_export") and not row.get("removed_in_export"):
                    stats["cleared_removed"] += 1
                stats["updated"] += 1
                existing[pid] = row

    full = bool(parsed.get("full_export")) and not partial
    last_good = int(store.get("last_good_row_count") or 0)
    removals_applied = False
    removed_review = list(store.get("removed_review") or [])
    if full and (last_good == 0 or parsed["accepted_count"] >= 0.9 * last_good):
        removals_applied = True
        for pid, row in list(existing.items()):
            if pid in incoming or row.get("manual"):
                continue
            if not row.get("removed_in_export"):
                stats["removed"] += 1
            marked = dict(row)
            marked["removed_in_export"] = True
            existing[pid] = marked
        removed_review = []
        for pid, row in existing.items():
            if row.get("removed_in_export") and not row.get("manual"):
                removed_review.append(_removed_item(pid, row))
        removed_review.sort(key=lambda r: (r.get("name") or "", r.get("log_date") or "", r.get("payment_log_id") or ""))

    unmatched = []
    for pid, row in existing.items():
        if row.get("removed_in_export") or row.get("manual"):
            continue
        if row.get("match_status") == "unmatched":
            unmatched.append({
                "payment_log_id": pid,
                "bsa_member_id": row.get("bsa_member_id") or "",
                "name": _person_label(row),
                "log_date": row.get("log_date"),
                "payment_type": row.get("payment_type"),
                "amount": row.get("amount"),
                "description": row.get("description"),
                "match_method": row.get("match_method") or "no-roster-hit",
            })
    unmatched.sort(key=lambda r: (r.get("name") or "", r.get("log_date") or "", r.get("payment_log_id") or ""))

    needs_alias_counts = {}
    for row in existing.values():
        if row.get("removed_in_export") or row.get("manual"):
            continue
        if row.get("needs_alias"):
            key = row.get("charge_key") or "Unmapped"
            needs_alias_counts[key] = needs_alias_counts.get(key, 0) + 1
    needs_alias = [
        {"key": k, "rows": v}
        for k, v in sorted(needs_alias_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    people, mismatches = build_people(existing, roster, parsed["format"])

    new_store = {
        "version": 1,
        "unit": "P0123F",
        "last_synced_at": store.get("last_synced_at"),
        "last_export_file": export_path.name,
        "last_export_format": parsed["format"],
        "last_good_row_count": parsed["accepted_count"] if full else (store.get("last_good_row_count") or parsed["accepted_count"]),
        "last_export_full": full,
        "rows": existing,
        "manual_rows": store.get("manual_rows") or {},
        "quarantine": parsed["quarantine"],
        "needs_alias": needs_alias,
        "unmatched": unmatched,
        "removed_review": removed_review,
        "mismatches": mismatches,
        "people": people,
        "roster": roster,
        "sync_report": {
            "accepted_count": parsed["accepted_count"],
            "raw_count": parsed["raw_count"],
            "quarantine_count": len(parsed["quarantine"]),
            "unmatched_count": len(unmatched),
            "needs_alias_count": len(needs_alias),
            "mismatch_count": len(mismatches),
            "removed_review_count": len(removed_review),
            "people_with_history": sum(1 for p in people if p["has_history"]),
            "people_without_history": sum(1 for p in people if not p["has_history"]),
            "removals_applied": removals_applied,
            "full_export": full,
            "stats": stats,
        },
    }
    return new_store, stats


def _sort_key(row):
    try:
        pid = int(str(row.get("payment_log_id") or "0"))
    except ValueError:
        pid = 0
    return (row.get("log_date") or "", pid, str(row.get("payment_log_id") or ""))


def build_people(rows, roster, fmt):
    active = [r for r in rows.values() if not r.get("removed_in_export")]
    by_person = {}
    for row in active:
        if row.get("match_status") == "unmatched":
            continue
        key = row.get("matched_bsa_id") or row.get("bsa_member_id") or ""
        if not key:
            continue
        by_person.setdefault(key, []).append(row)

    people = []
    mismatches = []
    seen = set()

    def person_from_roster(person, entries):
        mid = person["bsa_member_id"]
        entries_sorted = sorted(entries, key=_sort_key)
        computed = sum((Decimal(e["amount"]) for e in entries_sorted), Decimal("0"))
        latest = entries_sorted[-1] if entries_sorted else None
        scoutbook_net = None
        if latest and latest.get("net_change") is not None:
            scoutbook_net = Decimal(latest["net_change"])
        if fmt == "A" and scoutbook_net is not None:
            headline = scoutbook_net
            headline_source = "scoutbook-net-change"
        else:
            headline = computed
            headline_source = "computed-sum"
        mismatch = None
        if fmt == "A" and entries_sorted and scoutbook_net is not None and computed != scoutbook_net:
            mismatch = {
                "bsa_member_id": mid,
                "name": (person["first_name"] + " " + person["last_name"]).strip(),
                "computed": money2(computed),
                "scoutbook": money2(scoutbook_net),
                "flag": "computed ${0} vs Scoutbook ${1}".format(money2(computed), money2(scoutbook_net)),
            }
        den = person.get("den") or (latest.get("unit_group") if latest else "") or ""
        return {
            "bsa_member_id": mid,
            "first_name": person.get("first_name") or (latest.get("first_name") if latest else ""),
            "last_name": person.get("last_name") or (latest.get("last_name") if latest else ""),
            "nick_name": person.get("nick_name") or "",
            "kind": person.get("kind") or "scout",
            "den": den,
            "positions": person.get("positions") or [],
            "has_history": bool(entries_sorted),
            "headline_balance": money2(headline) if entries_sorted else None,
            "headline_source": headline_source if entries_sorted else None,
            "computed_balance": money2(computed) if entries_sorted else None,
            "scoutbook_net_change": money2(scoutbook_net) if scoutbook_net is not None else None,
            "mismatch": mismatch,
            "entry_count": len(entries_sorted),
            "entries": [
                {
                    "payment_log_id": e["payment_log_id"],
                    "log_date": e["log_date"],
                    "payment_type": e["payment_type"],
                    "description": e["description"],
                    "amount": money2(Decimal(e["amount"])),
                    "charge_key": e.get("charge_key"),
                    "account_credit": bool(e.get("account_credit")),
                    "notes": e.get("notes") or "",
                }
                for e in reversed(entries_sorted)
            ],
        }

    for person in roster:
        mid = person.get("bsa_member_id") or ""
        if not mid:
            continue
        seen.add(mid)
        record = person_from_roster(person, by_person.get(mid, []))
        people.append(record)
        if record.get("mismatch"):
            mismatches.append(record["mismatch"])

    for mid, entries in by_person.items():
        if mid in seen:
            continue
        sample = sorted(entries, key=_sort_key)[-1]
        ghost = {
            "bsa_member_id": mid,
            "first_name": sample.get("first_name") or "",
            "last_name": sample.get("last_name") or "",
            "nick_name": sample.get("nick_name") or "",
            "kind": sample.get("roster_kind") or (sample.get("member_type") or "scout").lower(),
            "den": sample.get("roster_den") or sample.get("unit_group") or "",
            "positions": [],
        }
        record = person_from_roster(ghost, entries)
        people.append(record)
        if record.get("mismatch"):
            mismatches.append(record["mismatch"])

    def sort_person(p):
        hist = 0 if p["has_history"] else 1
        kind = 0 if (p.get("kind") or "scout") == "scout" else 1
        return (hist, kind, normalize_name(p.get("last_name")), normalize_name(p.get("first_name")))

    people.sort(key=sort_person)
    mismatches.sort(key=lambda m: m.get("name") or "")
    return people, mismatches


def snapshot_for_compare(store):
    """Durable payload used to detect a no-op resync.

    last_synced_at and per-run insert/update counters are excluded so running
    the same full export twice is a no-op.
    """
    payload = {k: v for k, v in store.items() if k not in {"last_synced_at"}}
    report = dict(payload.get("sync_report") or {})
    report.pop("stats", None)
    payload["sync_report"] = report
    return json.loads(json.dumps(payload, sort_keys=True))


def dump_store(store):
    return json.dumps(store, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def format_money_display(amount_str):
    if amount_str is None:
        return "\u2014"
    value = Decimal(amount_str)
    q = value.quantize(TWO_DP, rounding=ROUND_HALF_UP)
    if q < 0:
        return "\u2212$" + format(abs(q), ",.2f")
    if q > 0:
        return "$" + format(q, ",.2f")
    return "$0.00"


def balance_class(amount_str):
    if amount_str is None:
        return "pay-zero"
    value = Decimal(amount_str)
    if value < 0:
        return "pay-owe"
    if value > 0:
        return "pay-credit"
    return "pay-zero"


def balance_label(amount_str):
    if amount_str is None:
        return "No Scoutbook payment history"
    value = Decimal(amount_str)
    if value < 0:
        return "Owes " + format_money_display(amount_str)
    if value > 0:
        return "Credit " + format_money_display(amount_str)
    return "$0.00"


def den_badge_class(den):
    text = (den or "").lower()
    for key in ("lion", "tiger", "wolf", "bear", "webelos", "aol", "arrow of light"):
        if key in text:
            return "aol" if key in ("aol", "arrow of light") else key
    return ""


def _entry_row(e):
    return (
        "<tr>"
        "<td>{0}</td><td>{1}</td><td>{2}</td>"
        '<td class="amt {3}">{4}</td><td>{5}</td>'
        "</tr>".format(
            esc(display_date(e.get("log_date") or "")),
            esc(e.get("payment_type") or ""),
            esc(e.get("description") or ""),
            balance_class(e.get("amount")),
            esc(format_money_display(e.get("amount"))),
            esc(e.get("charge_key") or ""),
        )
    )


def review_table(headers, rows, empty):
    if not rows:
        return "<p class='pay-empty'>{0}</p>".format(esc(empty))
    th = "".join("<th>{0}</th>".format(esc(h)) for h in headers)
    trs = []
    for row in rows:
        trs.append("<tr>" + "".join("<td>{0}</td>".format(cell) for cell in row) + "</tr>")
    return (
        '<div class="table-wrap"><table><thead><tr>{0}</tr></thead>'
        "<tbody>{1}</tbody></table></div>".format(th, "".join(trs))
    )


def render_page(store):
    """Leader Payments page. Presentation only (simplified 2026-11-11): summary first,
    per-person detail behind a click. Balances are Scoutbook's Net Change (headline_balance);
    mismatches against the computed sum stay flagged."""
    last = format_last_synced(store.get("last_synced_at") or "")
    report = store.get("sync_report") or {}
    people = store.get("people") or []
    mismatches = store.get("mismatches") or []
    unmatched = store.get("unmatched") or []
    needs_alias = store.get("needs_alias") or []
    quarantine = store.get("quarantine") or []
    removed = store.get("removed_review") or []
    hist_people = [p for p in people if p.get("has_history")]
    none_people = [p for p in people if not p.get("has_history")]
    export_name = store.get("last_export_file") or "\u2014"
    row_count = report.get("accepted_count") or store.get("last_good_row_count") or 0

    def _bal(p):
        try:
            return Decimal(p.get("headline_balance")) if p.get("headline_balance") is not None else None
        except Exception:
            return None
    owing = [p for p in hist_people if _bal(p) is not None and _bal(p) < 0]
    credit = [p for p in hist_people if _bal(p) is not None and _bal(p) > 0]

    def _name(p):
        return "{0} {1}".format(p.get("first_name") or "", p.get("last_name") or "").strip()

    def _badge(p):
        den = p.get("den") or ""
        return '<span class="dbadge {0}">{1}</span>'.format(esc(den_badge_class(den)), esc(den)) if den else ""

    def _search(p):
        kind = "Youth" if (p.get("kind") or "scout") == "scout" else "Adult"
        return " ".join([_name(p), p.get("den") or "", kind, p.get("bsa_member_id") or ""]).lower()

    cards = []
    for p in hist_people:
        kind = "Youth" if (p.get("kind") or "scout") == "scout" else "Adult"
        mm = bool(p.get("mismatch"))
        flag_icon = '<span class="pay-mm-dot" title="Mismatch">!</span>' if mm else ""
        mismatch_flag = (
            '<div class="pay-flag">Mismatch: {0}</div>'.format(esc(p["mismatch"]["flag"])) if mm else ""
        )
        entries = p.get("entries") or []
        preview, more = entries[:8], entries[8:]
        more_html = ""
        if more:
            more_html = (
                "<details class='pay-more'><summary>Show all {0} entries</summary>"
                '<div class="table-wrap"><table><tbody>{1}</tbody></table></div></details>'
            ).format(len(entries), "".join(_entry_row(e) for e in more))
        cards.append(
            '<details class="pay-card" data-hist="yes" data-mm="{mm}" data-search="{search}">'
            '<summary class="pay-head"><span class="pay-who"><b>{name}</b>'
            '<span class="pay-sub">{kind} {badge}</span></span>{flag}'
            '<span class="pay-bal {bcls}">{blabel}</span></summary>'
            '<div class="pay-body">{mflag}'
            '<p class="pay-when">Synced from Scoutbook &middot; {last} &middot; {n} entr{ies}</p>'
            '<div class="table-wrap"><table><thead><tr>'
            "<th>Date</th><th>Type</th><th>Description</th><th>Amount</th><th>Category</th>"
            "</tr></thead><tbody>{rows}</tbody></table></div>{more}</div></details>".format(
                mm="yes" if mm else "no", search=esc(_search(p)), name=esc(_name(p)), kind=esc(kind),
                badge=_badge(p), flag=flag_icon, bcls=balance_class(p.get("headline_balance")),
                blabel=esc(balance_label(p.get("headline_balance"))), mflag=mismatch_flag, last=esc(last),
                n=len(entries), ies="y" if len(entries) == 1 else "ies",
                rows="".join(_entry_row(e) for e in preview), more=more_html,
            )
        )
    none_items = "".join(
        '<li class="pay-card pay-mini" data-hist="no" data-mm="no" data-search="{0}">{1} {2}</li>'.format(
            esc(_search(p)), esc(_name(p)), _badge(p))
        for p in none_people
    )

    mismatch_rows = [
        [esc(m["name"]), esc("$" + m["computed"]), esc("$" + m["scoutbook"]), esc(m["flag"])]
        for m in mismatches
    ]
    unmatched_rows = [
        [
            esc(u.get("name") or ""),
            esc(u.get("bsa_member_id") or ""),
            esc(u.get("log_date") or ""),
            esc(u.get("payment_type") or ""),
            esc(format_money_display(u.get("amount"))),
            esc(u.get("description") or ""),
            esc(u.get("match_method") or ""),
        ]
        for u in unmatched
    ]
    alias_rows = [[esc(a["key"]), esc(str(a["rows"]))] for a in needs_alias]
    quar_rows = []
    for q in quarantine:
        preview = q.get("preview") or {}
        if isinstance(preview, dict):
            preview_s = "{0} \u00b7 {1} \u00b7 {2} \u00b7 {3}".format(
                preview.get("name") or "",
                preview.get("date") or "",
                preview.get("amount") or "",
                preview.get("description") or "",
            )
        else:
            preview_s = ", ".join(str(x) for x in preview)
        quar_rows.append([
            esc(str(q.get("row_number") or "")),
            esc(q.get("reason") or ""),
            esc(q.get("payment_log_id") or ""),
            esc(preview_s),
        ])
    removed_rows = [
        [
            esc(r.get("name") or ""),
            esc(r.get("payment_log_id") or ""),
            esc(r.get("log_date") or ""),
            esc(r.get("payment_type") or ""),
            esc(format_money_display(r.get("amount"))),
            esc(r.get("description") or ""),
        ]
        for r in removed
    ]

    def sub(title, count, intro, table):
        return (
            '<details class="fold pay-rev"{op}><summary>{t} <small>{c}</small></summary>'
            '<div class="fold-body">{i}{tb}</div></details>'
        ).format(op=" open" if (count and title.startswith("Balance")) else "", t=title, c=count,
                 i=("<p>" + intro + "</p>") if intro else "", tb=table)

    review_total = len(mismatches) + len(unmatched) + len(needs_alias) + len(quarantine) + len(removed)
    alert = ""
    if mismatches:
        alert = (
            '<div class="pay-alert"><b>{n} balance{s} to check.</b> {names} &mdash; Scoutbook&rsquo;s Net Change '
            'differs from the sum of entries. The page shows Scoutbook&rsquo;s figure. '
            '<a href="#treasurer">Review</a></div>'
        ).format(n=len(mismatches), s="" if len(mismatches) == 1 else "s",
                 names=esc(", ".join(m["name"] for m in mismatches)))

    style = """
<style>
.pay-page{color:inherit}
.pay-lead{margin:0 0 1rem;color:var(--muted,#a9bccf)}
.pay-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:.75rem;margin:1rem 0}
.pay-kpi{background:rgba(6,20,42,.45);border:1px solid rgba(255,255,255,.1);border-top:3px solid var(--gold,#f2a900);border-radius:12px;padding:.8rem .95rem}
.pay-kpi b{display:block;font-size:1.6rem;color:#fff;line-height:1.1}
.pay-kpi span{display:block;font-size:.8rem;color:var(--gold-l,#ffd76b);margin-top:.2rem}
.pay-alert{margin:0 0 1rem;padding:.7rem .9rem;border-radius:10px;background:rgba(239,68,68,.15);border:1px solid rgba(239,68,68,.45);color:#ffd0d0}
.pay-alert a{color:#fff;font-weight:700}
.pay-tools{display:flex;flex-wrap:wrap;gap:.5rem;margin:1rem 0;align-items:center}
.pay-tools input[type=search]{flex:1 1 200px;min-width:0;background:#0a1a33;color:#f2f6fa;border:1px solid rgba(255,255,255,.32);border-radius:10px;padding:.65rem .8rem;font:inherit}
.pay-tools button{background:rgba(255,255,255,.08);color:#e8eef5;border:1px solid rgba(255,255,255,.16);border-radius:999px;padding:.45rem .9rem;font:inherit;cursor:pointer}
.pay-tools button.on{background:var(--gold,#f2a900);color:#06142a;font-weight:700;border-color:var(--gold,#f2a900)}
.pay-when{color:var(--muted,#a9bccf);font-size:.85rem;margin:.2rem 0 .5rem}
.pay-list{display:flex;flex-direction:column;gap:.5rem}
.pay-card{background:rgba(6,20,42,.45);border:1px solid rgba(255,255,255,.1);border-left:4px solid var(--gold,#f2a900);border-radius:12px}
.pay-card>summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:.75rem;padding:.75rem 1rem}
.pay-card>summary::-webkit-details-marker{display:none}
.pay-card>summary::after{content:"\\25BE";color:var(--gold,#f2a900);font-size:.9rem;flex:none}
.pay-card[open]>summary::after{content:"\\25B4"}
.pay-who{flex:1 1 auto;min-width:0}
.pay-who b{display:block;color:#fff;font-size:1.02rem}
.pay-sub{color:var(--muted,#a9bccf);font-size:.82rem;display:flex;gap:.4rem;flex-wrap:wrap;align-items:center}
.pay-bal{font-weight:800;font-size:1.08rem;white-space:nowrap}
.pay-owe{color:#ffb4b4}
.pay-credit{color:#ffd76b}
.pay-zero{color:#d5deea}
.pay-mm-dot{display:inline-grid;place-items:center;width:1.4rem;height:1.4rem;border-radius:50%;background:#ef4444;color:#fff;font-weight:900;font-size:.85rem;flex:none}
.pay-body{padding:0 1rem .8rem}
.pay-flag{margin:.2rem 0 .5rem;padding:.45rem .65rem;border-radius:8px;background:rgba(239,68,68,.15);border:1px solid rgba(239,68,68,.4);color:#ffd0d0;font-weight:700}
.pay-more{margin-top:.45rem}
.pay-more summary{cursor:pointer;font-weight:700;color:#9cc8f5}
.pay-card .table-wrap{margin:.4rem 0}
.pay-card table{min-width:0;width:100%;background:transparent;box-shadow:none}
.pay-card th,.pay-card td{padding:.35rem .45rem;font-size:.88rem;vertical-align:top;word-break:break-word}
.pay-card td.amt{white-space:nowrap;font-weight:700;text-align:right}
.pay-nohist{margin-top:1rem}
.pay-minis{list-style:none;padding:0;margin:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:.4rem}
.pay-mini{padding:.45rem .7rem;border-left-width:3px;font-size:.92rem;color:#e8eef5}
.pay-empty{color:var(--muted,#a9bccf)}
.pay-treasurer{margin-top:1.6rem}
.pay-treasurer h2{margin-bottom:.3rem}
.pay-src{margin-top:1.4rem;color:var(--muted,#a9bccf);font-size:.85rem}
@media(max-width:640px){
  .pay-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}
  .pay-tools input[type=search]{flex:1 1 100%}
  .pay-card thead{display:none}
  .pay-card tbody tr{display:block;padding:.45rem 0;border-bottom:1px solid rgba(255,255,255,.1)}
  .pay-card tbody td{display:block;padding:.1rem 0}
  .pay-card tbody td.amt{text-align:left}
}
</style>
"""
    script = """
<script>
(function(){
  var q=document.getElementById('pay-q');
  var page=document.querySelector('.pay-page');
  if(!page) return;
  var cards=[].slice.call(page.querySelectorAll('.pay-card'));
  var nohist=document.getElementById('pay-nohist');
  var mode='all';
  function apply(){
    var term=(q && q.value || '').toLowerCase().trim();
    var hitsNone=0;
    cards.forEach(function(c){
      var ok=true;
      if(mode==='hist' && c.getAttribute('data-hist')!=='yes') ok=false;
      if(mode==='none' && c.getAttribute('data-hist')!=='no') ok=false;
      if(mode==='mm' && c.getAttribute('data-mm')!=='yes') ok=false;
      if(mode==='owe' && !c.querySelector('.pay-owe')) ok=false;
      if(term && (c.getAttribute('data-search')||'').indexOf(term)===-1) ok=false;
      c.style.display=ok?'':'none';
      if(ok && c.getAttribute('data-hist')==='no') hitsNone++;
    });
    if(nohist){
      nohist.style.display=(mode==='hist'||mode==='mm'||mode==='owe'||(term&&!hitsNone))?'none':'';
      if(mode==='none'||(term&&hitsNone)) nohist.open=true;
    }
  }
  if(q) q.addEventListener('input', apply);
  [].forEach.call(document.querySelectorAll('[data-filter]'), function(btn){
    btn.addEventListener('click', function(){
      mode=btn.getAttribute('data-filter');
      [].forEach.call(document.querySelectorAll('[data-filter]'), function(b){b.classList.toggle('on', b===btn);});
      apply();
    });
  });
})();
</script>
"""
    body = """
<div class="pay-page">
<p class="pay-lead">Balances come straight from Scoutbook&rsquo;s Payment Log (Net Change). Last synced {last}.</p>
<div class="pay-kpis">
  <div class="pay-kpi"><b>{owing}</b><span>Owe money</span></div>
  <div class="pay-kpi"><b>{credit}</b><span>Have a credit</span></div>
  <div class="pay-kpi"><b>{with_hist}</b><span>With payment history</span></div>
  <div class="pay-kpi"><b>{mm}</b><span>Mismatches to check</span></div>
</div>
{alert}
<div class="pay-tools">
  <input id="pay-q" type="search" placeholder="Find a person or den" aria-label="Search people">
  <button type="button" class="on" data-filter="all">All</button>
  <button type="button" data-filter="owe">Owes</button>
  <button type="button" data-filter="mm">Mismatches</button>
  <button type="button" data-filter="hist">With history</button>
  <button type="button" data-filter="none">No history</button>
</div>
<p class="pay-when">Tap a name to see their Scoutbook entries.</p>
<div class="pay-list" id="pay-list">
{cards}
</div>
<details class="fold pay-nohist" id="pay-nohist"><summary>No Scoutbook payment history <small>{without} people</small></summary>
<div class="fold-body"><ul class="pay-minis">{none_items}</ul></div></details>
<section class="pay-treasurer" id="treasurer">
<h2>Treasurer review</h2>
<p class="pay-when">{review_total} item{rs} need a person to look at them. Removed rows are kept for review and left out of totals; they are not deleted automatically.</p>
{s_mm}{s_um}{s_na}{s_qq}{s_rr}
</section>
<p class="pay-src">Source: {export} &middot; {rows} payment log rows &middot; Last synced {last}. Synced rows cannot be edited here.</p>
</div>
""".format(
        last=esc(last),
        owing=len(owing), credit=len(credit),
        with_hist=esc(str(len(hist_people))),
        without=esc(str(len(none_people))),
        mm=esc(str(len(mismatches))),
        alert=alert,
        cards="\n".join(cards) if cards else "<p class='pay-empty'>No roster loaded.</p>",
        none_items=none_items,
        review_total=review_total, rs="" if review_total == 1 else "s",
        s_mm=sub("Balance mismatches", len(mismatches),
                 "Computed sum of signed amounts versus Scoutbook&rsquo;s latest Net Change. The portal still shows Scoutbook&rsquo;s figure as the headline balance.",
                 review_table(["Name", "Computed", "Scoutbook", "Flag"], mismatch_rows, "No mismatches.")),
        s_um=sub("Unmatched rows", len(unmatched), "",
                 review_table(["Name", "BSA Member ID", "Date", "Type", "Amount", "Description", "Reason"],
                              unmatched_rows, "No unmatched rows.")),
        s_na=sub("Needs alias", len(needs_alias),
                 "Descriptions or categories that are not yet in the Pack 123 alias table. They still import, under their own label.",
                 review_table(["Label", "Rows"], alias_rows, "No unmapped labels.")),
        s_qq=sub("Quarantined rows", len(quarantine), "",
                 review_table(["Row", "Reason", "Payment Log ID", "Preview"], quar_rows, "No quarantined rows.")),
        s_rr=sub("Removed in later export", len(removed),
                 "These Payment Log IDs were in a previous full sync and missing from the latest complete export (at least 90% as large as the last good sync). They are excluded from totals until you review them.",
                 review_table(["Name", "Payment Log ID", "Date", "Type", "Amount", "Description"],
                              removed_rows, "No removed rows to review.")),
        export=esc(export_name),
        rows=esc(str(row_count)),
    )
    return "<!--raw-->\n<h1>Payments</h1>\n" + style + body + script


def find_content_root(start=None) -> Path:
    here = (start or Path(__file__).resolve()).parent
    for candidate in (here, here.parent, here.parent.parent):
        if (candidate / "build.py").exists() and (candidate / "content" / "leader").is_dir():
            return candidate
    return here.parent


def run_sync(args):
    export_path = Path(args.export).expanduser().resolve()
    if not export_path.is_file():
        raise SyncFail("Export file not found: " + str(export_path))
    roster_paths = []
    if args.roster_scouts:
        roster_paths.append(Path(args.roster_scouts).expanduser().resolve())
    if args.roster_adults:
        roster_paths.append(Path(args.roster_adults).expanduser().resolve())
    for pth in roster_paths:
        if not pth.is_file():
            raise SyncFail("Roster file not found: " + str(pth))
    store_path = Path(args.store).expanduser().resolve()
    page_path = Path(args.page).expanduser().resolve() if args.page else None

    parsed = parse_export(export_path)
    if args.partial:
        parsed["full_export"] = False
    roster = load_roster(roster_paths)
    current = load_store(store_path)
    new_store, stats = upsert_store(current, parsed, roster, export_path, partial=args.partial)

    unchanged = snapshot_for_compare(current) == snapshot_for_compare(new_store) and store_path.exists()
    if unchanged:
        report = new_store["sync_report"]
        print("No changes. Idempotent resync of {0} ({1} rows, {2} people with history).".format(
            export_path.name, report.get("accepted_count"), report.get("people_with_history")
        ))
        _print_counts(new_store)
        return 0

    new_store["last_synced_at"] = now_et().isoformat(timespec="seconds")
    store_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = store_path.with_suffix(store_path.suffix + ".tmp")
    tmp.write_text(dump_store(new_store), encoding="utf-8")
    tmp.replace(store_path)

    if page_path is not None:
        page_path.parent.mkdir(parents=True, exist_ok=True)
        page_path.write_text(render_page(new_store), encoding="utf-8")

    print("Sync complete: {0}".format(export_path.name))
    print("  inserted={0} updated={1} unchanged_rows={2} removed_flagged={3}".format(
        stats["inserted"], stats["updated"], stats["unchanged"], stats["removed"]
    ))
    print("  store: {0}".format(store_path))
    if page_path is not None:
        print("  page:  {0}".format(page_path))
    _print_counts(new_store)
    return 0


def _print_counts(store):
    r = store.get("sync_report") or {}
    print("  people={0} (with history={1}, no history={2})".format(
        len(store.get("people") or []),
        r.get("people_with_history"),
        r.get("people_without_history"),
    ))
    print("  rows={0} quarantined={1} unmatched={2} needs-alias={3} mismatches={4} removed-review={5}".format(
        r.get("accepted_count"),
        r.get("quarantine_count"),
        r.get("unmatched_count"),
        r.get("needs_alias_count"),
        r.get("mismatch_count"),
        r.get("removed_review_count"),
    ))
    for m in store.get("mismatches") or []:
        print("  mismatch: {0} \u2014 {1}".format(m.get("name"), m.get("flag")))


def build_parser():
    root = find_content_root()
    p = argparse.ArgumentParser(description="Import a Scoutbook Payment Log export into the Pack 123 leader portal.")
    p.add_argument("--export", required=False, help="Path to Payment Log CSV (Format A or B).")
    p.add_argument("--roster-scouts", default=None, help="Scout roster CSV (BSA Member ID column).")
    p.add_argument("--roster-adults", default=None, help="Adult roster CSV.")
    p.add_argument("--store", default=str(root / "data" / "payments" / "store.json"))
    p.add_argument("--page", default=str(root / "content" / "leader" / "payments.md"))
    p.add_argument("--partial", action="store_true", help="Treat the file as a partial export; do not flag removals.")
    p.add_argument("--no-page", action="store_true", help="Update the store only; do not write payments.md.")
    p.add_argument("--render-only", action="store_true", help="Re-render payments.md from the current store; no import.")
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.render_only:
        store = load_store(Path(args.store).expanduser().resolve())
        Path(args.page).expanduser().resolve().write_text(render_page(store), encoding="utf-8")
        print("Rendered " + str(args.page))
        return 0
    if not args.export:
        parser.error("--export is required")
    if args.no_page:
        args.page = None
    try:
        return run_sync(args)
    except SyncFail as exc:
        print("ERROR: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
