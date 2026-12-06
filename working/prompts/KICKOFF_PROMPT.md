You are building **Ledgerline Renewal Desk**, a working tool for a one-day AI build challenge.
`CLAUDE.md` in this repo is the binding spec. It holds the COO's (Maya Lindqvist's) rules, pricing,
definitions and pipeline. Read it in full before doing anything. If anything below conflicts with it,
CLAUDE.md wins. If something is ambiguous, stop and ask me. Don't guess.

## What we're delivering (judges will check each item)
1. **A tool that runs on Ledgerline's data room**, getting going from the README in under 5 minutes.
   It must work with no API key (`--mock`).
2. **README.md** with setup and a short walkthrough for the demo.
3. **DESCRIPTION.md** (one page): which process (CS-2 renewal preparation), what the tool does,
   what is AI and what stays with a person and why, and what we would do with more time.
4. **DATA_FLOW.md** for Legal: exactly which fields go to the model, an example redacted payload,
   what never leaves, and the open questions.
5. **LOG.md** kept as we go: what we tried, what the tool got wrong on real records, what we changed.
   Include dead ends.
6. Commit at every checkpoint, with messages that explain *why*.

## Success criteria (from Maya)
- Remove about **8 of 12 hours/week** of account-manager renewal prep (30–40 renewals/month).
- Hold or improve the **share of renewals that close with no dispute and no late payment**.
- The app must show both: an hours-saved estimate and a backtest of that baseline share.

## Non-negotiables (restated from CLAUDE.md. Check every phase against these.)
- Read-only. Never write to Stripe, HubSpot or any vendor system. Finance gets a handoff file.
- The tool books no calls (HubSpot Meetings needs Renata's approval). It produces call-prep briefs.
- The tool never offers, writes or implies a discount. A discount added by an AM goes to Maya or Daniel.
- A person approves before any email goes to: a top-50 account (ranked from `customers.csv` `current_arr`
  each run), any Enterprise account, any Growth account with seats >= the threshold set in config (default 25),
  or any account with a dispute, open escalation, invoice more than 7 days overdue, custom price,
  or failed guardrail check.
- The model only gets redacted, structured fields. No names, emails, ticket text or invoice numbers.
  Dispute detection on ticket text runs locally, with rules.
- Code decides every number (price, seats, ARR, dates, risk). The model only writes prose.
- 2025 list prices: Core $47, Growth $68, Enterprise $88 per seat per month plus a $12k/yr platform fee.
  Accounts still on 2024 prices ($45/$65/$85) move up at renewal.
- Sending goes to a mock outbox only.

## Stack
Python 3.11+, pandas (or DuckDB), Pydantic, Streamlit, PyYAML, pytest, `anthropic` SDK
(key from `.env`, model name in `config.yaml`). Keep dependencies few. Same structure as CLAUDE.md:
`ingest/ dossier/ rules/ templates/ draft/ handoff/ backtest/ app.py config.yaml tests/`.

## Work in phases. Stop at each ⏸ and wait for me before going on.

**Phase 0: Explore the data (no app code yet).**
List every file in the data room. For each file CLAUDE.md uses, print the columns, row count, date range
and 3 sample rows. Also read `docs/pricing_and_packaging.md` and `docs/templates/renewal.md`.
Write `notes/data_map.md`: join keys between files, data-quality problems (missing IDs, renewal date
in `customers.csv` disagreeing with contract end date, unmatched payments, plans or prices that fit
neither price table), and anywhere the real data contradicts CLAUDE.md.
⏸ Show me the data map and the joins you propose.

**Phase 1: Ingest + dossier.**
One adapter per source. Pydantic `Dossier` model. Write `build_dossiers(as_of_date)` so the same code
can run "as of" any past date (the backtest needs this, so nothing should peek at future data).
Renewal queue = renewals due within 90 days of `as_of_date`, grouped by account manager.
Tests: overdue vs unmatched-payment logic, 7-day threshold, top-50 ranking, Enterprise/top-50 overlap
flagged separately, effective per-seat price (platform fee taken off for Enterprise), detection of
accounts still on 2024 prices.
⏸ Show me the queue for today and 3 example dossiers: one clean Core renewal, one Enterprise or top-50
account, one with an overdue invoice or dispute.

**Phase 2: Rules + offer.**
Transparent rules, each returning a one-line reason. They produce a risk score (0–100) with its drivers,
the offer (plan, seats, unit price, ARR) and the next action (send / review / call + review / finance first / hold).
No rule may ever lower a price below list. All thresholds live in `config.yaml`.
⏸ Show me the distribution of next actions across the queue and 5 accounts with their reasons.
I'll check whether they make sense.

**Phase 3: Templates, drafting, guardrail check.**
Rewrite the renewal templates. Remove the 2024 price-increase wording. Write variants for: standard,
price uplift to 2025 list, seat change, call invitation. Flow: redact → model call → fill in customer
details locally → guardrail check. The check blocks the draft if any number, price, seat count or date
doesn't match the offer, or if there is any discount language or a price below list.
Also write a call-prep brief generator for call accounts: summary, risk drivers, proposed offer, likely
objections, questions to ask, and what not to offer.
`--mock` returns realistic canned drafts. Write DATA_FLOW.md now, with a real example payload taken
from the redaction code.
Tests: the guardrail check catches an injected discount, a wrong price and a wrong date. The payload
contains no names or emails.
⏸ Show me one draft, one blocked draft with the reason, one call-prep brief, and the redacted payload.

**Phase 4: Streamlit app.**
Pages:
- **Queue:** filter by AM, sort by risk.
- **Account:** dossier, reasons, draft or brief.
- **Review:** approve, edit or reject, with the reviewer's name and a timestamp. An edit runs the
  guardrail check again. A discount sends it to Maya or Daniel.
- **Outbox:** mock.
- **Finance handoff:** download the CSV and markdown change sheet for approved terms.
- **Settings:** shows the thresholds from config.

Keep it plain and fast. Make the reason a person is needed obvious on every account in the review queue.
⏸ Tell me how to run it, and give me a demo path through 4–5 accounts.

**Phase 5: Backtest + metrics.**
Run `build_dossiers` and the rules as of 90 days before each historical renewal (2023 to now).
Compare with what actually happened: churn, seat cut, late payment over 7 days, dispute.
Report:
- the baseline share of renewals that closed clean
- how well the risk score predicts (how often high-risk renewals went badly vs low-risk ones)
- which signals mattered
- ARR on 2024 prices that the uplift rule would have caught

Hours-saved estimate: state the assumptions (minutes per renewal today vs with the tool, split by
next action) and keep them in config. Don't present estimates as measured facts.
⏸ Show me the results honestly, including where the rules performed badly.

**Phase 6: Hand-in polish.**
- README: run in under 5 minutes, works in mock mode.
- DESCRIPTION.md: one page.
- LOG.md complete.
- Final pass over the code against every non-negotiable above, reported as a checklist that cites
  where each rule is enforced.
- Copy this project's Claude Code session transcripts (`~/.claude/projects/<this-project>/*.jsonl`)
  into `working/transcripts/`.

## How to work
- Use only the data-room files as provided. Don't paste customer records into anything outside this project.
- Prefer simple and correct over clever. One thing working well beats five sketched.
- When the real data surprises you, write it in LOG.md and tell me. Don't quietly work around it.
- Never claim something works without running it. Run the tests at every checkpoint.

Start with Phase 0.
