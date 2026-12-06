# Ledgerline Renewal Desk

Renewal preparation (process CS-2) for Ledgerline's account managers. The tool sits beside the product
and reads only data-room exports. It builds a dossier for every renewal due in the next 90 days, applies
transparent rules, drafts the renewal email or a call-prep brief, checks every draft, and routes anything
that needs a person to a review queue. Agreed terms become a finance change sheet. It never writes to
Stripe or HubSpot, never books a call, and never offers a discount.

## Run it (under 5 minutes, no API key needed)

Python 3.11+.

```bash
python3.11 -m venv .venv && source .venv/bin/activate     # or: uv venv --python 3.11 .venv
pip install -r requirements.txt
streamlit run app.py -- --mock
```

`--mock` uses canned prose for the model's parts, so nothing leaves the machine. Mock is also the default
in `config.yaml`. The "as of" date defaults to 2026-10-31, the data room's own "today".

Tests: `pytest -q`. Command line: `python cli.py queue`, `python cli.py dossier C1030`,
`python cli.py draft C1002`, `python cli.py brief C1096`, `python cli.py backtest`
(writes `out/backtest.csv` and `out/backtest_report.md`).

Live model calls (fictional data room only, see `DATA_FLOW.md`): run `ant auth login` or put
`ANTHROPIC_API_KEY=...` in `.env`, then `streamlit run app.py -- --live`. Real customer records stay
blocked until Legal records an approval in `config.yaml`.

## Demo walkthrough (about 5 minutes)

Pick **You are → Maria Yardley** in the sidebar.

1. **Queue.** 98 renewals, sorted by risk, filterable by AM. Each row shows the next action and why a
   person is needed. Scroll down to "Ready to send": open **C1002 Quill + Ingram Architects** and
   **Approve & send** (one click).
2. **Account → C1030 Mercer & Banerjee LLP** (risk 90, Hold). The overdue invoice INV-25718 is the same
   invoice the customer disputed in a support ticket, so it says *do not chase*. The price rose last
   time and NPS fell from 9 to 7. No email is drafted.
3. **Account → C1469 Kingsway Engineering** (Finance first). One $5,100 payment arrived but was never
   matched. The tool shows it as *paid but unmatched*, not overdue; a second invoice really is overdue.
4. **Review → C1096 Duarte Strategy** (Enterprise, rank 3, Call + review). See why a person is needed,
   open the **Call prep brief** (risk drivers, offer, right-size option for the AM only, objections,
   what not to offer), then **Approve & send** the call invitation. Try editing the body to add
   "10% off": it goes to **Maya Lindqvist or Daniel Banerjee** instead of sending.
5. **Outbox → Customer agreed**, then **Finance handoff**: download the CSV and markdown change sheet
   (Stripe plan, seats, unit price, platform fee, invoice lines, effective date, who approved and when).
6. **Metrics** shows the hours-saved estimate (change the minutes to see how it moves) and the backtest.
   Click **Run backtest** once (about 45 s), or run `python cli.py backtest` beforehand.
7. **Settings** shows every threshold, including the Growth call threshold (25 seats, a working rule).

Review state is kept in `out/` (gitignored). Delete it to reset the demo.

## Layout

`ingest/` adapters · `dossier/` point-in-time dossiers, payment matching, ticket rules · `rules/` risk,
offer, next action · `templates/renewal.md` · `draft/` redact, model client, fill-in, guardrail check,
briefs · `review_store.py` approval gates and mock outbox · `handoff/` finance change sheet ·
`backtest/` point-in-time backtest and hours-saved estimate · `app.py` · `config.yaml` (every threshold) · `tests/`.

Docs: `DATA_FLOW.md` (for Legal), `LOG.md` (what we tried and what went wrong), `DESCRIPTION.md` (Phase 6).
