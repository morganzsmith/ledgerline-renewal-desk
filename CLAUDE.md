# Ledgerline Renewal Desk — build spec (CS-2: renewal preparation)

> Data room lives in `data_room/`. All file paths below are relative to it (e.g. `data_room/customers/customers.csv`). Treat it as read-only.

## Goal
Take ~8 of the 12 hours/week account managers spend on renewal prep (30–40 renewals/month),
while holding or improving the share of renewals that close with no dispute and no late payment.

## Hard rules (from Maya Lindqvist, COO — do not relax)
1. **Read-only.** Read data-room CSV exports (and, later, HubSpot/Zendesk/Stripe APIs read-only).
   NEVER write to Stripe or HubSpot. Output a finance handoff (change sheet) instead.
2. **No product changes.** Engineering has no capacity until Q2 2027. The tool sits beside the product.
3. **Top-50 gate.** Each run, rank customers by `customers/customers.csv` `current_arr`, then take the
   top 50. Never hard-code the list. Any email to a top-50 account must be approved by a person.
4. **No discounts from the tool.** The tool never proposes, writes or implies a renewal discount.
   If an AM adds one, the account goes to Maya or Daniel for approval. No multi-year discounts exist.
5. **AI sees only redacted data.** Legal has not approved any AI vendor for real customer records.
   Only the fields listed in `DATA_FLOW.md` may go to the model: no names, emails, ticket text or
   invoice numbers. Customer details are filled into the draft locally, after the AI returns it.
   Build and test on data-room files only.
6. **The AI never decides numbers.** Prices, seats, ARR, dates and risk come from code.
   The AI only writes prose and summaries.

## Pricing (docs/pricing_and_packaging.md — check it against this)
| Plan | 2024 price | 2025 price (from 2025-01-01) |
|---|---|---|
| Core | $45/seat/mo | $47/seat/mo |
| Growth | $65/seat/mo | $68/seat/mo |
| Enterprise | $85/seat/mo | $88/seat/mo + $12,000/yr platform fee |
- An account still on a 2024 price at renewal moves up to the 2025 price.
- Work out the effective per-seat price from contract ARR and seats (for Enterprise, take the
  platform fee off first). Flag the account when the price matches neither table (custom deal).

## Definitions
- **Renewal window:** renewal date within the next 90 days (`customers.csv` renewal date; check against
  `contracts.csv` term end and log any mismatch).
- **Overdue:** any invoice more than **7 days** past due that is still unpaid after matching against
  `finance/payments.csv`. Show "late" and "paid but unmatched" separately. Unmatched is not overdue,
  but finance should look at it.
- **Dispute:** an invoice or ticket where the customer disagrees with the amount, seats, plan or charge.
  Count `support/tickets.csv` tickets in category `billing` that show that intent, plus **any open
  escalation**. Intent detection must run **locally** (rules or keywords, recorded in LOG.md). Ticket text
  never goes to the model.
- **Call account:** an account gets a renewal call **and** a person's approval if ANY of these is true:
  - `plan == "Enterprise"` in `customers.csv` (~57 accounts)
  - in the top 50 by `current_arr` (overlaps with Enterprise but is not the same group; check both, flag each separately)
  - Growth with seats >= `GROWTH_CALL_SEAT_THRESHOLD` (default **25**). This is a working rule, not
    written policy, so keep it in `config.yaml` and show it in the UI.
  Other Growth and Core renewals run on the rules unless a flag is raised (dispute, overdue, escalation, etc.).
- **The tool books nothing.** HubSpot Meetings runs through the AE calendars, and any change to what
  books onto them needs Renata's approval. The tool produces a **call prep brief** instead: account
  summary, risk drivers, proposed offer, likely objections, questions to ask, and what not to offer
  (no discount without Maya/Daniel). The AM books the call by hand.

## Pipeline
1. `ingest/` — one adapter per source (contracts, customers, usage_monthly, tickets, invoices, payments,
   opportunities, nps_responses, reviews). Before writing joins, inspect the real columns and print them.
   Don't guess column names.
2. `dossier/` — per renewing account (typed with Pydantic):
   - seats licensed vs active; 3- and 6-month login and seat trend
   - open tickets by severity and age; dispute flag and reason; open escalation
   - overdue invoices (more than 7 days) vs unmatched payments
   - latest NPS, and how it has moved
   - last renewal from contract history: `prior_arr`, `change_type` (price rise / seat cut / plan change)
   - open renewal opportunity in `sales/opportunities.csv`
   - competitor mentions in `marketing/reviews.csv`
   - current price vs 2025 list price, and whether a price uplift is due
3. `rules/` — transparent, each with a one-line reason. Examples:
   - seat use > 90% → propose adding seats
   - seat use < 60% → seat-cut risk; offer to right-size
   - overdue → finance contact first; hold the offer
   - dispute or escalation → hold, AM handles it
   - price rise last time + falling/low NPS → high risk; call before email
   - on 2024 price → uplift to 2025 list price (no discount to soften it)
   - Produce: risk score (0–100) and its drivers, offer (plan, seats, price, ARR), recommended action.
4. `templates/` — rewrite `docs/templates/renewal.md`: remove the 2024 price-increase wording. Variants:
   standard renewal, renewal with price uplift, renewal with seat change, renewal with call booking.
5. `draft/` — redact → AI call → fill in customer details locally → **guardrail check**:
   every number, price and date in the draft must match the dossier/offer; block any discount
   language (`discount`, `% off`, a price below list, `reduced`, etc.). Any failure blocks the draft.
   `--mock` mode returns canned drafts so the app runs without an API key.
6. **Human review gate.** These go to the review queue: call accounts (Enterprise, top-50, Growth >= threshold), dispute, escalation, overdue,
   guardrail failure, custom price, any discount the AM added (→ Maya/Daniel). Everything else is
   "ready to send", one-click approve. Sending goes to a mock outbox only.
7. `handoff/` — agreed terms → finance change sheet (CSV + markdown): customer ID, Stripe subscription
   change (plan, seats, unit price, platform fee), invoice lines, effective date, who approved and when.
8. `backtest/` — run the rules on 2023–2025 renewals as of 90 days before each one. Check them against
   what actually happened (churn, seat cut, late payment, dispute). Report how well each signal
   predicts and the baseline share of renewals that closed clean.
9. `app.py` — Streamlit: Queue (by AM) · Account dossier · Review queue · Finance handoff · Metrics
   (hours-saved estimate, backtest).

## Docs to produce
- `README.md` — run in < 5 minutes: `pip install -r requirements.txt && streamlit run app.py` (`--mock` works with no key).
- `DATA_FLOW.md` — for Legal: exactly which fields leave the building, an example payload, what never leaves,
  where the model runs, and the open question of whether an existing cloud agreement covers it.
- `LOG.md` — running log: what was tried, what the tool got wrong on real records, what changed.
- `DESCRIPTION.md` — one page: process, what the tool does, AI vs person and why, more time.

## Working style
- Commit often, with messages that explain why.
- Tests for the guardrail check, overdue/unmatched logic, top-50 ranking and price-uplift detection.
