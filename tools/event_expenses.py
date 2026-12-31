#!/usr/bin/env python3
"""Render the leader-only Event Expenses page.

Reads  data/event-expenses/expenses.csv (+ events.json for order/playbook links)
Writes content/leader/event-expenses.md (raw HTML page; build.py turns it into
site/leader/event-expenses.html, served at /pack123/event-expenses.html behind
the leader login). build.py calls render() on every build; you can also run
    python3 tools/event_expenses.py
Stdlib only."""
import csv, html, json, sys
from collections import defaultdict, OrderedDict
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "event-expenses"
OUT = ROOT / "content" / "leader" / "event-expenses.md"
E = lambda s: html.escape(str(s or ""), quote=True)
BILL = "popcorn bill payment"   # category prefix = payment toward a bill, not spending


def money(d):
    return f"-${abs(d):,.2f}" if d < 0 else f"${d:,.2f}"


def load():
    rows = []
    with open(DATA / "expenses.csv", newline="", encoding="utf-8") as f:
        for i, r in enumerate(csv.DictReader(f), start=2):
            try:
                r = {k: (v or "").strip() for k, v in r.items() if k}
                r["amt"] = Decimal(r["amount"].replace("$", "").replace(",", ""))
                r["year"] = r["year"] or r["date"][:4]
                r["event"] = r["event"] or "Unassigned"
                r["conf"] = (r.get("confidence") or "unknown").lower()
                rows.append(r)
            except Exception as e:  # keep the page building; report the bad row
                print(f"event_expenses: skipped row {i}: {e}", file=sys.stderr)
    meta = {}
    p = DATA / "events.json"
    if p.exists():
        for ev in json.loads(p.read_text(encoding="utf-8")).get("events", []):
            meta[ev["event"]] = ev
    return rows, meta


def is_bill(r):
    return r.get("funding", "").lower() == "bill-payment" or r.get("category", "").lower().startswith(BILL)


def dec(v):
    v = (v or "").replace("$", "").replace(",", "").strip()
    return Decimal(v) if v else Decimal(0)


def split(ev, year, rs, meta):
    """-> cost (spending), charged_back, pass_through portion, pack_funded, ev-level evidence."""
    spend = [r for r in rs if not is_bill(r)]
    cost = sum((r["amt"] for r in spend), Decimal(0))
    back = sum((dec(r.get("charged_back")) for r in spend), Decimal(0))
    evcb = (meta.get(ev, {}).get("charged_back") or {}).get(year)
    if evcb:
        back += dec(evcb.get("amount"))
    pt = min(cost, back)
    return cost, back, pt, cost - pt, evcb


def fbadge(r):
    f = (r.get("funding") or "pack").lower()
    c = r.get("pass_through_confidence") or ""
    if f == "pass-through":
        return f'<span class="ee-b ee-pt">Pass-through (charged to families)</span>{" " + badge(c) if c else ""}'
    if f == "partial":
        return f'<span class="ee-b ee-pt">Partly pass-through</span>{" " + badge(c) if c else ""}'
    return ""


def badge(c):
    c = c if c in ("confirmed", "likely") else "unknown"
    return f'<span class="ee-b ee-{c}">{E(c)}</span>'


def render():
    rows, meta = load()
    years = sorted({r["year"] for r in rows}, reverse=True)
    order = [e for e in meta if e != "Unassigned"]
    order += sorted({r["event"] for r in rows} - set(order) - {"Unassigned"})
    by = defaultdict(lambda: defaultdict(list))
    for r in rows:
        by[r["event"]][r["year"]].append(r)
    tot = lambda rs, bill=None: sum((r["amt"] for r in rs if bill is None or is_bill(r) == bill), Decimal(0))

    # side-by-side comparison
    head = "".join(f'<th class="num">{E(y)} pack-funded</th>' for y in years)
    comp = []
    for ev in order + ["Unassigned"]:
        if ev not in by:
            continue
        def cell(y):
            rs = by[ev].get(y)
            if not rs:
                return '<td class="num ee-dim">—</td>'
            cost, back, pt, pf, _ = split(ev, y, rs, meta)
            billt = tot([r for r in rs if is_bill(r)])
            sub = []
            if pt:
                sub.append(f"cost {money(cost)} · {money(pt)} pass-through")
            if cost == 0 and back:
                sub.append(f"{money(back)} recovered; cost not yet identified")
            if billt:
                sub.append(f"+ {money(billt)} popcorn bill payments")
            return f'<td class="num">{money(pf)}' + (f'<div class="ee-n">{"<br>".join(sub)}</div>' if sub else "") + '</td>'
        cells = "".join(cell(y) for y in years)
        comp.append(f'<tr><td><a href="#ev-{quote(ev)}">{E(ev)}</a></td>{cells}</tr>')
    yrows = lambda bill: "".join(f'<td class="num">{money(tot([r for r in rows if r["year"] == y], bill))}</td>' for y in years)
    def ysplit(y):
        c = p = Decimal(0)
        for ev in by:
            if by[ev].get(y):
                cost, back, pt, pf, _ = split(ev, y, by[ev][y], meta); c += cost; p += pt
        return c, p
    comp.append(f'<tr class="ee-sub"><td>All withdrawals</td>{yrows(None)}</tr>')
    comp.append(f'<tr class="ee-sub"><td>Less popcorn bill payments (Cash to Credit)</td>' + "".join(f'<td class="num">−{money(tot([r for r in rows if r["year"] == y], True))}</td>' for y in years) + '</tr>')
    comp.append(f'<tr class="ee-sub"><td>Less pass-through (charged back to families)</td>' + "".join(f'<td class="num">−{money(ysplit(y)[1])}</td>' for y in years) + '</tr>')
    comp.append(f'<tr class="ee-tot"><td>Pack-funded spending (use for budgeting)</td>' + "".join(f'<td class="num">{money(ysplit(y)[0] - ysplit(y)[1])}</td>' for y in years) + '</tr>')

    def card(ev):
        m = meta.get(ev, {})
        yrs = by[ev]
        pb = ""
        if m.get("playbook"):
            pb = f'<a class="ee-pb" href="/pack123/library/{E(quote(m["playbook"]))}">{E(m.get("playbook_label") or "Playbook")} →</a>'
        elif ev != "Unassigned":
            pb = '<span class="ee-pb ee-dim">No playbook</span>'
        chips = " ".join(f'<span class="ee-chip" data-y="{E(y)}">{E(y)}: {money(split(ev, y, yrs[y], meta)[3])} pack-funded</span>' for y in years if yrs.get(y))
        body = []
        for y in years:
            rs = yrs.get(y)
            if not rs:
                continue
            spend = [r for r in rs if not is_bill(r)]
            bill = [r for r in rs if is_bill(r)]
            lines = "".join(
                f'<tr><td>{E(r["date"])}</td><td>{E(r["payee"])} {fbadge(r)}<div class="ee-n">{E(r["category"])}{" · " + E(r["notes"]) if r.get("notes") else ""}</div>'
                + (f'<div class="ee-n ee-ptn">Charged back: {money(dec(r.get("charged_back")))} · {E(r.get("pass_through_evidence"))}</div>' if r.get("charged_back") else (f'<div class="ee-n ee-ptn">{E(r.get("pass_through_evidence"))}</div>' if r.get("pass_through_evidence") else ""))
                + f'</td><td class="num">{money(r["amt"])}</td><td>{badge(r["conf"])}</td></tr>' for r in sorted(spend, key=lambda r: r["date"]))
            tbl = (f'<table class="ee-t"><thead><tr><th>Date</th><th>Payee / what</th><th class="num">Amount</th><th>Confidence</th></tr></thead><tbody>{lines}</tbody></table>') if spend else ""
            billh = ""
            if bill:
                bl = "".join(f'<tr><td>{E(r["date"])}</td><td>{E(r["payee"])}<div class="ee-n">{E(r["notes"])}</div></td><td class="num">{money(r["amt"])}</td><td>{badge(r["conf"])}</td></tr>' for r in sorted(bill, key=lambda r: r["date"]))
                billh = (f'<details class="ee-bill"><summary>Popcorn bill payments (Cash to Credit): {len(bill)} charges · {money(tot(bill))} '
                         f'<small>payments toward the popcorn bill, not spending</small></summary>'
                         f'<table class="ee-t"><thead><tr><th>Date</th><th>Payee</th><th class="num">Amount</th><th>Confidence</th></tr></thead><tbody>{bl}</tbody></table></details>')
            cost, back, pt, pf, evcb = split(ev, y, rs, meta)
            sp = f'cost {money(cost)}' if spend else ""
            if pt:
                sp += f' · <em class="ee-ptc">{money(pt)} pass-through</em> · <b>{money(pf)} pack-funded</b>'
            if cost == 0 and back > 0:
                sp = f'cost not yet identified · <em class="ee-ptc">{money(back)} recovered from families</em>'
            if bill:
                sp += f'{" · " if sp else ""}{money(tot(bill))} popcorn bill payments'
            evn = ""
            if evcb:
                evn = (f'<p class="ee-note ee-ptn"><span class="ee-b ee-pt">Pass-through (charged to families)</span> {badge((evcb.get("confidence") or "unknown").lower())} '
                       f'Families paid {money(dec(evcb.get("amount")))} for this event: {E(evcb.get("evidence"))}</p>')
            if back > cost and cost:
                evn += f'<p class="ee-note">Family payments recorded ({money(back)}) exceed the cost by {money(back - cost)}; not reconciled.</p>'
            body.append(f'<div class="ee-year" data-y="{E(y)}"><h3>{E(y)} <span>{sp}</span></h3>{evn}{tbl}{billh}</div>')
        note = f'<p class="ee-note">{E(m["note"])}</p>' if m.get("note") else ""
        return (f'<section class="ee-card{" ee-unassigned" if ev == "Unassigned" else ""}" id="ev-{E(quote(ev))}">'
                f'<div class="ee-h"><h2>{E(ev)}</h2>{pb}</div><div class="ee-chips">{chips}</div>{note}{"".join(body)}</section>')

    cards = "".join(card(ev) for ev in order if ev in by)
    un = card("Unassigned") if "Unassigned" in by else '<p class="ee-dim">Nothing unassigned.</p>'
    ybtn = '<button class="on" data-y="all">All years</button>' + "".join(f'<button data-y="{E(y)}">{E(y)}</button>' for y in years)
    n = len(rows)
    page = f'''<!--raw-->
<h1>Event Expenses</h1>
<style>
.ee-lead{{color:var(--muted,#a9bccf);margin:0 0 1rem}}
.ee-tools{{display:flex;flex-wrap:wrap;gap:.5rem;margin:1rem 0}}
.ee-tools button{{background:rgba(255,255,255,.08);color:#e8eef5;border:1px solid rgba(255,255,255,.16);border-radius:999px;padding:.45rem .9rem;font:inherit;cursor:pointer}}
.ee-tools button.on{{background:var(--gold,#f2a900);color:#06142a;font-weight:700;border-color:var(--gold,#f2a900)}}
.ee-wrap{{overflow-x:auto}}
table.ee-t,table.ee-c{{width:100%;border-collapse:collapse;font-size:.9rem;margin:.4rem 0}}
.ee-t th,.ee-t td,.ee-c th,.ee-c td{{padding:.45rem .55rem;border-bottom:1px solid rgba(255,255,255,.1);text-align:left;vertical-align:top}}
.ee-t th,.ee-c th{{color:var(--gold-l,#ffd76b);font-size:.78rem;text-transform:uppercase;letter-spacing:.04em}}
.num{{text-align:right!important;white-space:nowrap}}
.ee-t td:first-child{{white-space:nowrap}}
.ee-c a{{color:#fff}}
.ee-c tr.ee-sub td{{color:var(--muted,#a9bccf)}}
.ee-c tr.ee-tot td{{font-weight:800;border-top:2px solid var(--gold,#f2a900)}}
.ee-card{{background:rgba(6,20,42,.45);border:1px solid rgba(255,255,255,.1);border-left:4px solid var(--gold,#f2a900);border-radius:12px;padding:.9rem 1rem;margin:1rem 0}}
.ee-unassigned{{border-left-color:#ef4444}}
.ee-h{{display:flex;justify-content:space-between;align-items:baseline;gap:.75rem;flex-wrap:wrap}}
.ee-h h2{{margin:0;font-size:1.2rem}}
.ee-pb{{font-size:.88rem;color:var(--gold-l,#ffd76b);font-weight:700}}
.ee-chips{{margin:.35rem 0;display:flex;gap:.4rem;flex-wrap:wrap}}
.ee-chip{{background:rgba(242,169,0,.15);border:1px solid rgba(242,169,0,.4);border-radius:999px;padding:.15rem .6rem;font-size:.82rem;font-weight:700}}
.ee-note{{color:var(--muted,#a9bccf);font-size:.88rem;margin:.3rem 0}}
.ee-year h3{{font-size:1rem;margin:.8rem 0 .2rem}}
.ee-year h3 span{{color:var(--gold-l,#ffd76b);font-weight:700;margin-left:.4rem}}
.ee-n{{color:var(--muted,#a9bccf);font-size:.8rem;margin-top:.15rem}}
.ee-b{{display:inline-block;border-radius:999px;padding:.1rem .55rem;font-size:.75rem;font-weight:700;text-transform:capitalize}}
.ee-confirmed{{background:rgba(34,197,94,.2);color:#9af0b8;border:1px solid rgba(34,197,94,.5)}}
.ee-likely{{background:rgba(242,169,0,.18);color:#ffd76b;border:1px solid rgba(242,169,0,.5)}}
.ee-pt{{background:rgba(96,165,250,.18);color:#bfdbfe;border:1px solid rgba(96,165,250,.5);text-transform:none}}
.ee-ptn{{color:#bfdbfe}}
.ee-ptc{{color:#bfdbfe;font-style:normal}}
.ee-unknown{{background:rgba(239,68,68,.15);color:#ffc0c0;border:1px solid rgba(239,68,68,.45)}}
.ee-bill{{margin:.5rem 0;background:rgba(255,255,255,.04);border-radius:10px;padding:.4rem .7rem}}
.ee-bill summary{{cursor:pointer;font-weight:700}}
.ee-bill summary small{{display:block;font-weight:400;color:var(--muted,#a9bccf)}}
.ee-dim{{color:var(--muted,#a9bccf)}}
.ee-src{{color:var(--muted,#a9bccf);font-size:.82rem;margin-top:1.5rem}}
</style>
<div class="ee-page">
<p class="ee-lead">Pack spending by recurring event, from bank statements. One card per event, with line items and how sure we are of each assignment. <span class="ee-b ee-confirmed">confirmed</span> a receipt or document ties the charge to the event · <span class="ee-b ee-likely">likely</span> a concrete clue (date, vendor, treasurer's label), no receipt · <span class="ee-b ee-unknown">unknown</span> no evidence yet. <span class="ee-b ee-pt">Pass-through (charged to families)</span> the Pack fronted the cost and families paid it back (Scoutbook charge or separate payment); it is not a Pack budget item. Budget from <b>Pack-funded</b> amounts only.</p>
<div class="ee-tools" role="group" aria-label="Year">{ybtn}</div>
<h2>Year by year</h2>
<div class="ee-wrap"><table class="ee-c"><thead><tr><th>Event</th>{head}</tr></thead><tbody>{"".join(comp)}</tbody></table></div>
{cards}
<h2>Unassigned</h2>
<p class="ee-note">Charges with no receipt or clue yet. When you learn what one was for, change its <code>event</code> in the data file.</p>
{un}
<p class="ee-src">Source: <code>data/event-expenses/expenses.csv</code> ({n} rows). Seeded from the Treasurer's Report on Scout Accounts (Nov 16, 2026), Aug–Oct 2026 Wells Fargo statements. Rows are added by editing the CSV and rebuilding; see the README next to it. Leaders only.</p>
</div>
<script>
(function(){{var bs=document.querySelectorAll('.ee-tools button');
bs.forEach(function(b){{b.addEventListener('click',function(){{var y=b.getAttribute('data-y');
bs.forEach(function(x){{x.classList.toggle('on',x===b);}});
document.querySelectorAll('.ee-year,.ee-chip').forEach(function(el){{el.style.display=(y==='all'||el.getAttribute('data-y')===y)?'':'none';}});
document.querySelectorAll('.ee-card').forEach(function(c){{var any=y==='all'||c.querySelector('.ee-year[data-y="'+y+'"]');c.style.display=any?'':'none';}});
}});}});}})();
</script>
'''
    OUT.write_text(page, encoding="utf-8")
    return n


if __name__ == "__main__":
    print(f"event_expenses: rendered {render()} rows -> {OUT}")
