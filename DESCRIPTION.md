# Ledgerline Renewal Desk: one page

## The process: CS-2, renewal preparation
Ledgerline's account managers prepare 30–40 renewals a month and spend about 12 hours a week on it.
For each renewal they pull usage, tickets, invoices, NPS and contract history from four systems,
decide what to offer, write the email, and work out who needs a call. The COO's goal: take about 8 of
those 12 hours away, while holding or improving the share of renewals that close with no dispute and no
late payment.

## What the tool does
Every run, for every renewal due in the next 90 days (98 on the data room's "today", 2026-10-31):
1. **Dossier.** Seats licensed vs active, 3- and 6-month usage trend, open tickets, disputes and escalations
   (found by local rules on ticket text), invoices more than 7 days overdue kept apart from payments
   received but not matched, NPS and its trend, last renewal's change, open opportunity, competitor
   mentions, and the current price against the 2025 list price. Built "as of" any date, so the same code
   runs the backtest.
2. **Rules.** About 20 transparent rules, each with a one-line reason and its thresholds in `config.yaml`.
   They produce a risk score with its drivers, an offer (plan, seats, unit price, ARR, never below list),
   and a next action: send, review, call + review, finance first, or hold.
3. **Draft.** A renewal email from one of four rewritten templates (standard, 2025 price uplift, seat
   change, call invitation), or a call-prep brief for call accounts. The model writes only connecting
   prose; every number and date is filled in by code. A guardrail check blocks any draft with a number,
   price or date that doesn't match the offer, or any discount wording.
4. **Review.** 54 of today's 98 are ready to send with one click. The rest go to a review queue that says
   on every item *why* a person is needed. Edits re-run the guardrail check; a discount an AM adds goes to
   Maya or Daniel. Sending goes to a mock outbox.
5. **Handoff.** Agreed terms become a finance change sheet (CSV + markdown) for Stripe, applied by hand.
6. **Metrics.** An hours-saved estimate and a backtest over 1,361 renewals since 2023.

## AI or a person, and why

| The model does | Code does | A person does |
|---|---|---|
| Writes the friendly opening, the value paragraph and the closing line, and the brief's summary and talking points | Every number, price, date, seat count and risk score; dispute detection; which template; who gets the email; the guardrail check | Approves every email to a top-50, Enterprise or 25+ seat Growth account, and any with a dispute, escalation, overdue invoice, custom price or failed check; makes every call; approves any discount (Maya or Daniel only); handles holds |

**Why this split:**
- **Numbers are where a wrong word costs money or trust,** so a model never chooses them. That's COO rule 6.
- **The model only sees categories.** Legal hasn't approved an AI vendor for real customer data, so the model gets plan type and bands like "seat use low" and nothing else. It's also off by default: in mock mode nothing leaves the machine.
- **People keep the judgement calls:** big accounts, unhappy customers, money owed and discounts. Those are exactly the renewals where a template would do harm.

## What we found
- **Baseline:** 62% of renewals since 2023 closed clean. Late payment (30%) is the main reason, ahead of churn (8%).
- **The first rules were close to a coin flip** at predicting a bad renewal (AUC 0.52) and blind to late
  payment.
- **Adding one backtested rule** ("paid late in the last 12 months", which adds risk and a finance note but
  doesn't change the action) **raised that to 0.76**, and 0.75 on held-out 2025–26 renewals.
- **Still weak:** seat cuts (0.52), and churn before 2025, when there was no usage data. Disputes can't be
  measured, because ticket history covers only four months.
- **Clean renewals: simulated, not shown.** On fictional renewals copied from 2025–26 profiles, the tool
  lifts the clean share from 62% to 68% (+5.8 points) *if* its actions prevent 15–30% of the bad outcomes
  they target. With zero effect it adds nothing. It needs about a 10% effect to add 3 points. Nearly all
  of the gain comes from the finance note to late payers. Only a live rollout can show the real effect.
- **Hours saved: about 9.3 a week (estimate).** That rests on assumed minutes per renewal, not timings. It
  falls below the 8-hour target if those minutes are about 1.4× too low.

## With more time
1. **Time real AMs** on 20 renewals with and without the tool, to replace the hours-saved assumptions.
2. **Get Legal's answer** on Bedrock under the existing AWS agreement. Then run the live model on the
   fictional data and compare placeholder-only prose with exact numbers (the script is ready).
3. **Read-only APIs** (HubSpot, Zendesk, Stripe) instead of CSV exports, and the company's SSO in place
   of the demo sign-in.
4. **Label 200 tickets** to measure the dispute rules, which today are only checked by eye.
5. **Better seat-cut prediction.** Usage history is too short today; revisit when there's 2+ years of it.
6. **Track the clean-close share monthly** after launch, against the 62% baseline. That's the measure Maya cares about.
