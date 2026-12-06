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

### Decisions after Phase 0 review (agreed with the project lead)
- Default `as_of` = **2026-10-31** (the data room's "today"). Configurable.
- **Open escalation** = an open or pending ticket that mentions legal action, a regulator, a chargeback, cancellation or termination, or contains "escalat", or has priority `urgent`. Detected locally; follows the SLA policy's Head-of-Support rule.
- **Dispute detector** scans tickets in category `Billing` **and uncategorised tickets**. This deliberately goes beyond CLAUDE.md's "category billing", because 23% of tickets are untagged.
- **Backtest** covers all renewals from 2023 to Oct 2026. Each renewal is scored only on signals that existed 90 days before it, and coverage is reported by period. Disputes are measured only where ticket history exists (Jul 2026 on).
- Top-50 tie at the cutoff: tied accounts are included (so the group can be 51).
- Competitor mentions: from the `competitor` field on opportunities plus a local ticket keyword scan. Reviews can't be joined to accounts.
