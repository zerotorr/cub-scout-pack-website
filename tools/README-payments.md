# Pack 123 payment sync

Scoutbook Payment Logs are the source of record. This importer is read-only
with respect to Scoutbook: it copies an export into a local store and rebuilds
the leader Payments page.

```bash
cd /Users/<USER>/apps/pack123-content
python3 tools/payment_sync.py \
  --export data/payments/inbox/Pack0123PaymentLogReport_YYYYMMDD.csv \
  --roster-scouts data/payments/inbox/Pack_0123_scouts_20261108.csv \
  --roster-adults data/payments/inbox/Pack_0123_adults_20261023.csv
python3 build.py
```

Running the same full export twice is a no-op. Use `--partial` for a
date-range or incomplete file so existing rows are not marked removed.

Store: `data/payments/store.json` (not published).
Page source: `content/leader/payments.md` (built into the gated leader area).
Spec: `tools/PAYMENT_SYNC_SPEC_v1.md`.
