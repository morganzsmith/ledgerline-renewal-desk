# LOG

Running log of what we tried, what the tool got wrong on real records, and what changed.

## 2026-12-06 — Phase 0: data exploration

- System Python is 3.9 with no pandas. Created `.venv` with uv (Python 3.11.18, pandas 3.1.2).
- The data room says its "today" is **2026-10-31**, and the wall clock says 2026-12-06. Default `as_of` will be 2026-10-31 unless told otherwise.
- Surprise: contracts are perfectly clean. customers.csv renewal_date = term_end + 1 for all 396 active accounts, every ARR fits list price, no custom deals, and **no active account is on a 2024 price**. The uplift and custom-price rules will fire 0 times on the live queue.
- Surprise: all 7 unmatched payments line up with unpaid invoices, and 2 of them belong to accounts in the renewal window (C1469, C1188). The ledger status alone would wrongly mark them overdue. One (Kingsway, $5,100) could match two invoices.
- Surprise: ledger status `overdue` disagrees with the 7-day rule on 4 invoices. We'll compute days past due from due_date ourselves.
- Dead end: competitor mentions from `reviews.csv` per account. Reviews are anonymous, so there's no join.
- Gap: no escalation field in tickets. Tickets cover only Jul–Oct 2026, so a dispute signal can't be backtested before then.
- Full detail: `notes/data_map.md`.
