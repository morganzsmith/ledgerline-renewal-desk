# Ledgerline Renewal Desk: how it works and how to set it up

**Live demo:** LIVE_URL · **Code:** REPO_URL · **Text version (for AI agents and no-JavaScript readers):** `docs/SNAPSHOT.md`

## Use it now (no setup)
1. Open the live demo. If Streamlit says the app is asleep, click **"Yes, get this app back up"** and wait about 30 seconds.
2. Click **Sign in as Maria** (Account Manager). All six accounts are fictional, and the shared demo password is `renewals-demo`.
3. Follow the **Start here** box. Your approvals stay private to your browser session, and **Reset my demo** starts over.

The demo runs in **mock mode**. Every number, rule, gate and check is real and runs on Ledgerline's data room.
Only the AI-written connecting sentences are canned, and no data leaves the server.

## How it works
For every renewal due in the next 90 days, the tool:
1. **Builds a dossier from the exports:** seat use and trend, open tickets, disputes, overdue invoices (after
   matching payments), NPS, last renewal's change, competitor mentions, and price against the 2025 list.
   It can be built "as of" any date.
2. **Applies about 20 transparent rules** (thresholds in `config.yaml`). They give a risk score, an offer that is
   never below list, and a next action: *send · review · call + review · finance first · hold*.
3. **Drafts the email or a call-prep brief.** AI writes only the connecting prose, from redacted categories.
   Code inserts every number and date. A **guardrail check** blocks any mismatched figure or discount wording.
4. **Routes to a person** when needed: top-50 by ARR, Enterprise, Growth with 25+ seats, dispute, escalation,
   invoice >7 days overdue, custom price or failed check. A discount added by an AM goes to Maya or Daniel.
5. **Hands agreed terms to finance** as a change sheet (CSV/markdown) for Stripe. The tool never writes to
   Stripe or HubSpot and never books a call.
6. **Checks itself** every 5 minutes on planted faults. If a critical check fails, sending switches off.

## Run it yourself (about 1 minute)
```bash
git clone REPO_URL && cd ledgerline-renewal-desk
uv venv --python 3.11 .venv && uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/streamlit run app.py          # then open http://localhost:8501
```
Python 3.11+ is required. Tests: `pytest -q`. Text output: `python cli.py queue | dossier C1030 | draft C1002 | selfcheck`.

## Full operation at Ledgerline: what you need to do

| # | Step | Owner | Where |
|---|---|---|---|
| 1 | **Legal approves the AI route.** Use `DATA_FLOW.md` (exactly which fields leave) and confirm whether the existing cloud agreement (e.g. AWS Bedrock) covers the model | Legal, Maya | `config.yaml` → record approval |
| 2 | **Turn on live drafting.** Add the model key to `.env` or host secrets, set `drafting.mode: live`, and smoke-test it on the fictional data first. The live path has only been tested with a fake client | Ops / IT | `.env`, `config.yaml` |
| 3 | **Replace CSV exports with read-only APIs** for HubSpot, Zendesk and Stripe (read scopes only). Each source is one adapter | Ops / IT | `ingest/` |
| 4 | **Swap demo sign-in for company SSO.** Map Maya and Daniel to the discount-approver role | IT | `auth.py` |
| 5 | **Connect the outbox** to the AMs' email (send-as-AM, or create drafts in their mailbox). Mock until then | IT, Daniel | `review_store.py` |
| 6 | **Durable review storage.** Swap local JSON for a small database so approvals survive restarts and are audit-ready | IT | `review_store.py` |
| 7 | **Schedule it.** A weekly queue refresh (Monday 7am) and `python cli.py selfcheck` as a monitored job | Ops | cron / scheduler |
| 8 | **Confirm the thresholds.** Seat-use cutoffs, the 25-seat Growth rule (a working rule) and the hours-saved minutes | Maya, Daniel | `config.yaml` |
| 9 | **Calibrate and measure.** Time AMs on 20 renewals, label 200 billing tickets to tune dispute rules, and track the clean-close share monthly against the **62%** baseline | Daniel, CS | Metrics page |

Steps 1–2 and 4–5 are needed before the tool touches real customers. Steps 3 and 6–9 make it run without anyone
having to look after it.
