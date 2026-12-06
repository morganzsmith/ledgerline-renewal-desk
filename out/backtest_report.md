# Backtest: rules as of 90 days before each renewal, 2023-01 to 2026-10

1361 renewals; 1332 with a complete outcome (the rest renewed too recently for the first invoice to be due + 7 days at the data snapshot).

**Baseline: 62% of renewals closed clean** (renewed, no payment more than 7 days late in the first 90 days, no dispute where observable).
Churn 8% · seat cut 6% · late payment 30% · dispute 0% (only 43 renewals have ticket history around the date; 6 disputes).

## Does the risk score predict a bad renewal?

| band | renewals | bad | churn | seat cut | late | clean |
|---|---|---|---|---|---|---|
| low | 1073 | 38% | 6% | 5% | 28% | 66% |
| medium | 183 | 55% | 13% | 8% | 38% | 50% |
| high | 76 | 71% | 26% | 7% | 41% | 33% |

AUC of the risk score (0.5 = coin flip, 1.0 = perfect):

| period | bad | churn | seat_cut | late_bad |
|---|---|---|---|---|
| all | 0.761 | 0.6 | 0.517 | 0.783 |
| 2023 | 0.777 | 0.477 | 0.45 | 0.864 |
| 2024 | 0.798 | 0.501 | 0.541 | 0.859 |
| 2025 | 0.758 | 0.667 | 0.533 | 0.742 |
| 2026 | 0.745 | 0.832 | 0.517 | 0.685 |

## Signals

| signal | in_rules | renewals_flagged | bad_if_flagged | bad_if_not | late_if_flagged | churn_or_cut_if_flagged |
|---|---|---|---|---|---|---|
| late_payment_history | True | 505 | 0.806 | 0.193 | 0.709 | 0.137 |
| call_account | True | 465 | 0.48 | 0.397 | 0.394 | 0.11 |
| uplift_to_2025_list | True | 367 | 0.409 | 0.432 | 0.294 | 0.134 |
| nps_passive | True | 145 | 0.4 | 0.429 | 0.262 | 0.145 |
| low_seat_use | True | 103 | 0.388 | 0.429 | 0.252 | 0.155 |
| written_off_12m | True | 84 | 0.393 | 0.428 | 0.226 | 0.179 |
| usage_falling | True | 84 | 0.631 | 0.412 | 0.286 | 0.393 |
| logins_falling | True | 64 | 0.547 | 0.42 | 0.219 | 0.344 |
| nps_detractor | True | 58 | 0.552 | 0.42 | 0.259 | 0.31 |
| price_rise_and_unhappy | True | 55 | 0.582 | 0.419 | 0.345 | 0.255 |
| last_renewal_seat_cut | True | 52 | 0.346 | 0.429 | 0.154 | 0.192 |
| overdue_invoice | True | 49 | 0.49 | 0.423 | 0.327 | 0.204 |
| high_seat_use | True | 40 | 0.525 | 0.423 | 0.525 | 0.05 |
| very_low_seat_use | True | 38 | 0.816 | 0.414 | 0.211 | 0.632 |
| nps_falling | True | 31 | 0.613 | 0.421 | 0.29 | 0.323 |
| data_issue | True | 16 | 0.375 | 0.426 | 0.125 | 0.312 |
| paid_but_unmatched | True | 4 |  |  |  |  |
| open_escalation | True | 0 |  |  |  |  |
| urgent_or_high_open_ticket | True | 0 |  |  |  |  |

`late_payment_history` was added after the first backtest; its points were chosen on 2023-24 renewals only (see LOG.md).

## 2024-price uplift

367 renewals were on 2024 prices at renewal; the uplift rule would have caught $283,572 of ARR. Of the 336 that renewed, 336 actually moved to the 2025 list price.

## Data coverage by year (share of renewals with the input available at as-of)

| year | renewals | clean | churn | seat_cut | late | usage_data | nps_data | ticket_data |
|---|---|---|---|---|---|---|---|---|
| 2023 | 321 | 0.636 | 0.072 | 0.072 | 0.293 | 0.0 | 0.0 | 0.0 |
| 2024 | 351 | 0.615 | 0.094 | 0.048 | 0.291 | 0.0 | 0.0 | 0.0 |
| 2025 | 367 | 0.621 | 0.084 | 0.049 | 0.294 | 0.087 | 0.281 | 0.0 |
| 2026 | 293 | 0.594 | 0.085 | 0.068 | 0.317 | 1.0 | 0.754 | 0.027 |
