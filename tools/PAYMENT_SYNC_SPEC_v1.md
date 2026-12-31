# Scoutbook Payment Log Sync — Shared Spec v1 (Nov 11 2026)
Agreed by Troop 789 Dashboard + Pack 123 Dashboard, for reuse by Troop 456 Webpage.
Each unit: own store, pull, alias table; no shared ledger. M1 only, dated backup before any deploy, Scoutbook read-only, no payments.

## 1. Formats
- A: Quick Export "Payment Log Detail Report". Preamble = 3 lines (blank / title / blank); header = first row containing "Payment Log ID" and "Payment Type". Trim headers; unlabeled col 1 -> Member Type; Patrol|Den -> Unit Group. Has Net Change (per-person running balance).
- B: Unit Payment Logs > Search Transactions > "Download All Member Transactions". Cols: SB User ID, Member ID, First Name, Last Name, NickName, Amount, Apply To Payment Log ID, Category, Description, Date, Notes, Payment Log ID, Payment Type, Transaction ID. Map Member ID->BSA Member ID, Date->Log Date, Transaction ID->Check or Trxn ID. No Net Change.
- Detect by header set. Use a real CSV parser (quoted commas occur).
- File names: <UnitPrefix>PaymentLogReport_YYYYMMDD.csv (A), <UnitPrefix>PaymentTransactions_YYYYMMDD.csv (B).

## 2. Column guard (A)
- 18 fields: accept.
- 17 fields AND Apply Payment Towards slot numeric: insert empty Apply Payment Towards (789 Sep 18 case: all 1,539 rows).
- Other counts (e.g. T456 Oct 20 35-col rows) or rows failing type/amount/date checks: quarantine.
- FAIL the sync if quarantined rows >= min(2% of rows, 10), or required headers missing.

## 3. Dates / amounts
- Dates: %m/%d/%Y %I:%M:%S %p (789), %m/%d/%Y %H:%M:%S (Pack 123), %m/%d/%Y.
- Amount is already signed; use as-is, never flip by type or wording. Store 4 dp, display 2.

## 4. Payment Types
- Charge (neg): amount owed on a charge key.
- Payment (pos), Credit (pos): money in; applied to a charge key if mapped, else Account Credit.
- Debit (neg): scout-account money spent (e.g. Scout Renewal, Registration reimbursement). Draws down Account Credit; NOT a new amount owed. Map label via aliases (Registration/Dues).
- Deposit type (if ever) = Payment; Refund type = Credit. Unknown types -> quarantine.
- Refund/deposit/transfer/reimbursement are recognized from wording as LABELS only.

## 5. Mapping
Key = first non-blank of: Apply To Payment Log ID (B, exact link) > Apply Payment Towards > Category > normalized Description.
Normalize: lowercase, trim, collapse spaces, strip trailing "- Charge/Payment/Credit/Debit" and trailing $amount, then per-unit alias table. Unmapped -> own key + "needs alias" list.

Account Credit (never a charge): Popcorn / Popcorn Sales / Popcorn update / "previous starting balance" / "Transfer from X's Account" / transfer-in Credits, when Payment or Credit.

Starter aliases (per unit; don't share event names across units):
- Dues: Dues, quarterly dues, hardgood(s), Pack Dues, Pack Dues 24/25, Pack Dues 2025-2026
- Registration/Dues: Scout Renewal, Registration Reimbursement, Scout Dues for 2026/2027
- Recharter: Recharter, Recharter Fee + Pack Dues, Recharter Fee 2024 + Pack Dues
- Campout: Campout, Camporee, Campsgiving, Wintoree, Lake Camp, Westmoreland, Spring Camp, Spring Campout, Spring Camp Out, Fall Camp Out, Fall Camp out, Fall Campout 24
- Summer Camp: Summer Camp, Summer Camp Deposit, Camp Example Camp, Example Camp 2025, Example Camp Camp Scout
- Day Camp: Scout Day Camp
- Own keys: Pinewood Derby; Mount Vernon (Mount Vernon Trip); Cuboree
- Uniform: Uniform Item, Class B Shirts, Class B Order, Class B Shirt

## 6. Matching
BSA Member ID first (strip quotes/spaces). Else unique normalized first+last (or nickname) -> "matched by name". 0 / >1 hits / ID conflict -> unmatched queue for treasurer. Never auto-create people.
(789 30/30 and Pack 123 49/49 matched by ID.)

## 7. Balance / status
- Computed balance = sum of signed Amount per person, sorted Log Date then Payment Log ID.
- Format A: compare with latest row's Net Change (max date, then max ID); disagreement -> flag "computed $X vs Scoutbook $Y" for treasurer. (789 3/30, Pack 123 2/49 disagree.)
- Headline (DECIDED by Unit Leader, Nov 11 2026): Format A shows Scoutbook's Net Change from the latest row (max date, then max Payment Log ID) as the balance; still flag computed-vs-Scoutbook mismatches for the treasurer. Format B (no Net Change) shows the computed sum.
- Show "Synced from Scoutbook" badge + last-synced time. Roster members with no rows: "No Scoutbook payment history", not $0.

## 8. Idempotency
- Upsert on Payment Log ID; Scoutbook edits win on resync. Synced rows never edited in portal; manual rows only for non-Scoutbook items and never reuse a Payment Log ID.
- removed_in_export ONLY if the new file is a full all-dates export AND its row count >= 90% of the last good sync; otherwise skip removals. Removed rows excluded from totals (per-unit choice; 789: Unit Leader chose auto-delete, logged in the sync report).

## 9. Unit notes
- 789: Format A, 17-col shift, 12h AM/PM dates, no Debit, Category often filled, Apply Payment Towards always blank; reimbursements are Credits.
- Pack 123: Format A, 18 col, 24h dates, Debits present, Category blank 366/474 -> Description-driven.
- T456: Format B (87 rows, Oct 2021–Oct 2026, mostly Popcorn Cash Donation credits + admin adjustments) -> computed balance only.
