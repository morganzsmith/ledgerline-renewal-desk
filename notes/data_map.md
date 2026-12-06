# Data map — Phase 0

Profiled with pandas on the data room as shipped. Scripts are throwaway; numbers below are from running them.
**Data as-of date is 2026-10-31** (`data_room/README.md`: "Treat that as today"), not the wall-clock date.

## Files CLAUDE.md uses

| File | Rows | Columns (exact) | Dates | Notes |
|---|---|---|---|---|
| `customers/customers.csv` | 508 (396 active, 112 churned) | customer_id, name, website, industry, country, employees, plan, status, signup_date, churn_date, churn_reason, billing_frequency, payment_method, current_seats, current_arr, renewal_date, account_manager, acquisition_channel, accounting_integration | signup 2019-01-01..2026-10-27; renewal 2026-11-03..2027-10-27 | Churned rows have current_arr = 0 and no renewal_date. 4 AMs: Upton, Sinclair, Drummond (130 each), Yardley (118). |
| `customers/contracts.csv` | 1,757 | customer_id, term_start, term_end, plan, seats, price_per_seat_per_month, platform_fee, arr, change_type, prior_arr | 2022-01-03..2027-10-26 | change_type ∈ {renewal, expansion, contraction, new, "in force at 1 Jan 2023"}. One row per annual term, terms contiguous (next start = prior end + 1 day, 1,249/1,249). |
| `customers/contacts.csv` | 967 | contact_id, customer_id, first_name, last_name, email, role, status | — | role ∈ {Billing contact, Account admin, Account admin and billing, Executive sponsor}. **52 contacts are "left the firm; still on invoice emails".** |
| `product/usage_monthly.csv` | 6,955 | month, customer_id, seats_licensed, active_users, logins, invoices_sent, payments_collected_usd, uses_retainers, uses_milestones, uses_client_portal, accounting_integration | 2025-05..2026-10 | 18 months only. seats_licensed = current_seats for all 396 at 2026-10. active_users never > seats. Utilisation median 69%, min 11%. |
| `support/tickets.csv` | 1,041 | ticket_id, created_at, customer_id, customer_name, requester_name, requester_email, channel, subject, body, category, priority, assignee, first_response_at, status, resolved_at, csat_rating | 2026-07-01..2026-10-31 | **4 months only.** category ∈ {How-to 324, Billing 185, Bug 164, Account change 132, *blank 236*}. Capital "Billing", not "billing". status ∈ {solved 970, pending 59, open 12}. **No escalation field.** |
| `finance/invoices.csv` | 6,062 | invoice_id, customer_id, customer_name, type, issue_date, due_date, service_period_months, amount, currency, status, paid_date, payment_method | issue 2022-01-03..2026-10-28 | status ∈ {paid 5,801, written_off 144, open 63, overdue 38, payment_failed 16}. All USD. `written_off` rows carry a paid_date (= write-off date, not a payment). |
| `finance/payments.csv` | 5,808 | payment_id, received_date, amount, method, payer_name, memo, applied_date, invoice_id | 2022-01-12..2026-10-31 | **7 unmatched** (invoice_id blank). No partial or split payments. payer_name often differs from customer name (416: upper-case, truncated). |
| `finance/ar_aging.csv` | 117 | invoice_id, customer_id, customer_name, plan, issue_date, due_date, amount, days_past_due, bucket, status | 2026-06..2026-11 | Exactly the 117 unpaid invoices. days_past_due floored at 0. Cross-check only; we compute from invoices + payments. |
| `sales/opportunities.csv` | 2,176 | opportunity_id, type, account_name, customer_id, industry, employees, source_channel, owner, created_date, stage, close_date, expected_close_date, amount_arr, prior_arr, plan, loss_reason, competitor | 2022-10..2026-10 | 98 open renewals (stage "Renewal: not started" / "Renewal: terms sent"), all with customer_id, amount_arr = prior_arr (no uplift entered). `competitor` filled on 118 rows. |
| `support/nps_responses.csv` | 820 | response_id, survey, responded_on, customer_id, respondent_email, score | surveys 2025-03..2026-09 (quarterly) | 254 customers have >1 response → trend possible. |
| `marketing/reviews.csv` | 48 | review_id, posted_on, product, rating, title, text, reviewer_role, firm_size | 2026-01..2026-10 | **Anonymous: no customer_id, no company name.** 18 are Ledgerline reviews. |

Docs read: `pricing_and_packaging.md`, `templates/renewal.md`, `processes.md` (CS-2), `process_maps.md`, `collections_policy.md`, `sla_policy.md`, `org_chart.md`.

## Proposed joins

```
customers.customer_id ─┬─ contracts.customer_id        (1:N terms; latest term = current contract)
                       ├─ usage_monthly.customer_id     (1:N months)
                       ├─ tickets.customer_id           (1:N)
                       ├─ invoices.customer_id          (1:N) ── invoice_id ── payments.invoice_id (1:0..1)
                       ├─ nps_responses.customer_id     (1:N)
                       ├─ opportunities.customer_id     (1:N; type="Renewal"; 531 new-business rows have no customer_id)
                       └─ contacts.customer_id          (1:N; used ONLY locally for fill-in, never sent to model)
unmatched payments (invoice_id blank) → candidate invoice by local rules (see below) → "paid but unmatched"
reviews.csv → no key. Cannot join to an account.
```

Integrity: no orphan customer_ids anywhere; no duplicate IDs; every matched payment's invoice exists and its amount equals the invoice amount exactly.

## Checks that came back clean (better than CLAUDE.md expected)

- **customers.renewal_date = latest contract term_end + 1 day for all 396 active.** Zero mismatches. Plan, seats and ARR in customers.csv also equal the latest contract for every active account. I'll still log mismatches at run time.
- **Every contract ARR = seats × price × 12 + platform_fee.** No custom prices: every term is exactly on the 2024 or 2025 list (Core 45/47, Growth 65/68, Enterprise 85/88 + $12,000). Enterprise always has the fee; no other plan does.
- 2025 prices took effect exactly as the doc says: no term starting on or after 2025-01-01 is on a 2024 price.

## Data-quality problems

1. **Unmatched payments sit against "overdue" invoices.** All 7 unmatched receipts (Oct 17–31) correspond to unpaid invoices:
   | payment | payer | amount | memo | likely invoice |
   |---|---|---|---|---|
   | PAY-65750 | Jessop & Orwell Agency | 62,688 | "Jessop payment" | INV-25784 (C1273, Enterprise, top-50) — overdue |
   | PAY-65766 | BRANDT & LOWELL CPAS | 6,324 | "Ledgerline subscription" | INV-25806 (C1126). Same amount also on INV-25764 (Castell Engineering) |
   | PAY-65796 | ACHEBE + PEMBERTON ARCHITECTS | 8,000 | — | INV-25951, implementation, not yet due |
   | PAY-65805 | Kingsway Engineering Group | 5,100 | — | **ambiguous:** INV-25469 *and* INV-25852 (both C1469, both overdue) |
   | PAY-65806 | Castellano, Crane & Co | 3,672 | "INV-25845" | INV-25845 (C1188) |
   | PAY-65807 | Studio Zeller | 987 | "Invoice 25937" | INV-25937, not yet due |
   | PAY-65808 | YARDLEY & DUARTE ADVISORY | 564 | "inv25867 Yardley" | INV-25867; same amount on INV-26000 (same customer) |

   **C1469 Kingsway and C1188 Castellano are in today's renewal window.** Without matching they'd be flagged overdue.
   Proposed local matcher: (a) invoice number in memo (`INV-25845`, `Invoice 25937`, `inv25867`) → strong; else (b) normalised payer name ≈ customer name AND amount equal AND invoice unpaid → candidate. One candidate → "paid but unmatched". Several → still "paid but unmatched" for the customer, listing all candidates for finance. The invoice is never treated as overdue in either case. This never changes the ledger; it only feeds the flag.
2. **Ledger status ≠ the 7-day rule.** 4 invoices have status `overdue` but are ≤ 7 days past due at 2026-10-31. We compute days past due ourselves from due_date and ignore the status label. 50 unpaid invoices are > 7 days past due before matching. 8 renewal-window accounts have one.
3. **`written_off` invoices have a paid_date.** It's the write-off date (card invoices auto-written off at ~150 days), not a payment. They count as "late payment" in the backtest and are never counted as paid.
4. **Historical late payment is common.** 1,384 of 5,801 paid invoices (24%) were paid more than 7 days after due date. This will drag the "closed clean" baseline down.
5. **236 tickets (23%) have no category.** Some are plainly billing ("Reduce seats to 1…", disputes about charges). Keyword hits for dispute language: 50 in Billing, 23 uncategorised, 20 in other categories.
6. **Contacts that left:** 52 contacts are "left the firm; still on invoice emails". The local fill-in must skip them when picking the addressee.
7. **Seats below plan minimum:** 7 active accounts are below the minimum seat count in the price list (Core 8, Growth 12, Enterprise 20). I'll flag them; I won't auto-raise them.
8. ~~Top-50 tie at the cutoff~~ **Corrected in Phase 1:** C1111 and C1282 share 43,680 at ranks **49–50**. Rank 51 is 42,624, so there's no tie across the cutoff today. The tie rule (ties included) is kept and tested on synthetic data.
9. payer_name ≠ customer name on 416 matched payments (upper-case, suffix dropped: "WESTBROOK CONSULTING" vs "Westbrook Consulting Group"). The matcher has to normalise.

## Where the real data contradicts CLAUDE.md

| CLAUDE.md says | Data says | Impact |
|---|---|---|
| "An account still on a 2024 price at renewal moves up"; "Flag when price matches neither table" | **0 active accounts are on a 2024 price, 0 on a custom price.** Every active account's current term started ≥ 2025-11-03 at 2025 list. | Uplift and custom-price rules will never fire on the live queue. They are still worth building (tested, and visible in the backtest: 2025 renewals were all uplifts). The uplift *template* won't be used today. |
| `change_type` = price rise / seat cut / plan change | Values are renewal / expansion / contraction / new / "in force at 1 Jan 2023". **Plan changes never occur** in contracts. | Derive `price_rise` (price per seat went up vs prior term), `seat_cut` (seats down), `plan_change` (plan differs) from consecutive terms. Keep the raw label too. |
| "Count tickets in category `billing`" | Category is `Billing`; 23% of tickets are uncategorised | Case-insensitive match. Question below on uncategorised tickets. |
| "plus any open escalation" | **No escalation field exists.** One solved ticket has "ESCALATION:" in the subject. SLA policy: tickets mentioning legal action, a regulator, a chargeback or cancellation go to the Head of Support. | Need a definition (question below). |
| "competitor mentions in `marketing/reviews.csv`" per account | Reviews are anonymous (no customer, no company). | Can't attach to an account. Question below. |
| Backtest "2023–2025 renewals… against churn, seat cut, late payment, dispute" | Tickets exist only for Jul–Oct 2026, NPS from Mar 2025, usage from May 2025. | For 2023–24 renewals, only contract, invoice/payment and opportunity signals exist as-of. **Dispute outcomes can't be measured before Jul 2026.** Question below. |
| Enterprise ≈ 57 | 57 active Enterprise ✓ (61 incl. churned) | Filter to status = active. |
| Top-50 overlaps Enterprise | Top-50 = 48 Enterprise + 2 Growth (C1081, C1254: 54 seats each). 9 Enterprise are not top-50. | Two flags, as specified. |
| Volume 30–40 renewals/month | 25–42/month over the next 12 ✓. 98 in the 90-day window from 2026-10-31. | — |

## Renewal window at 2026-10-31

98 accounts (Growth 61, Core 24, Enterprise 13). By AM: Drummond 28, Upton 26, Sinclair 23, Yardley 21.
Call accounts: 13 Enterprise, 11 top-50 (overlapping), 20 Growth ≥ 25 seats. 8 have an invoice > 7 days past due (before payment matching). 11 open or pending tickets.
Every one of the 98 has an open renewal opportunity (1:1).
