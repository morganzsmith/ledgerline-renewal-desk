# Ledgerline Renewal Desk: one page

## The process: CS-2, renewal preparation
Account managers prepare 30–40 renewals a month, about 12 hours a week. For each one they pull usage,
tickets, invoices, NPS and contract history from four systems, decide the offer, write the email and
work out who needs a call. Maya's goal: take about 8 of those hours away, while holding or improving the
share of renewals that close with no dispute and no late payment.

## What the tool does
For every renewal due in the next 90 days (98 on the data room's "today", 2026-10-31):
1. **Dossier.**
   - Seat use and usage trend.
   - Open tickets, disputes and escalations, found by local rules on ticket text.
   - Overdue invoices, kept apart from payments received but not matched.
   - NPS trend, the last renewal's change, competitor mentions, and the price against the 2025 list.
   - Built "as of" any date, so the same code runs the backtest.
2. **Rules.** About 20 transparent rules, each with a one-line reason and its thresholds in `config.yaml`. They produce a risk score, an offer (never below list) and a next action: send, review, call + review, finance first, or hold.
3. **Draft.** An email from one of four templates, or a call-prep brief. The model writes only connecting prose; code fills in every number and date. A guardrail check blocks any mismatched figure or discount wording.
4. **Review.** 54 of the 98 are one-click sends. The rest go to a queue that says *why* a person is needed. A discount an AM adds goes to Maya or Daniel. Sending goes to a mock outbox.
5. **Handoff.** Agreed terms become a finance change sheet for Stripe, applied by hand.

## AI or a person, and why

| The model | Code | A person |
|---|---|---|
| Opening, value paragraph and closing; the brief's summary and talking points | Every number, price, date and risk score; dispute detection; template choice; the guardrail check | Approves emails to top-50, Enterprise and 25+ seat Growth accounts, and any with a dispute, escalation, overdue invoice, custom price or failed check; makes every call; approves discounts (Maya or Daniel); handles holds |

- **Numbers are where a wrong word costs money,** so the model never chooses them (COO rule 6).
- **The model sees only categories** like "seat use low", because Legal hasn't approved an AI vendor for real customer data. It's off by default.
- **People keep the judgement calls:** big accounts, unhappy customers, money owed and discounts.

## What we found
- **Baseline:** 62% of 1,332 renewals since 2023 closed clean. Late payment (30%) matters more than churn (8%).
- **Risk score:** the first rules barely beat a coin flip (AUC 0.52). One backtested rule, "paid late in the last 12 months", raised that to 0.76 (0.75 on held-out 2025–26). Seat cuts stay weak (0.52), and disputes can't be measured: only four months of ticket history.
- **Clean renewals, simulated:** 62% → 68% (+5.8 points), *if* the tool's actions prevent 15–30% of the bad outcomes they target. A 10% effect gives +3 points. This is an estimate from assumptions, not evidence.
- **Hours saved, estimated:** about 9.3 a week, from assumed minutes per renewal. It falls below 8 if those minutes are 1.4× too low.

## With more time
1. **Time real AMs** on 20 renewals, to replace the hours-saved assumptions.
2. **Get Legal's answer** on Bedrock under the existing AWS agreement, then test the live model.
3. **Read-only APIs** instead of CSV exports, and company SSO instead of the demo sign-in.
4. **Label 200 tickets** to measure the dispute rules.
5. **Track the clean-close share monthly** after launch against the 62% baseline. Only that can show the tool helps.
