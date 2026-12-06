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

## 2026-12-06 — Phase 1: ingest + dossier

**Built:** `ingest/` (one adapter per source, each checks the columns it relies on), `dossier/finance.py` (invoice state as of any date + local payment matcher), `dossier/pricing.py`, `dossier/ticket_rules.py`, `dossier/build.py` (`build_dossiers(as_of)`, `renewal_queue`), `cli.py`. 31 tests.

**Point-in-time design.** For as_of before the 2026-10-31 snapshot, customers.csv is a *future* snapshot, so plan, seats, ARR, renewal date and top-50 rank come from the contract term in force at as_of, and active/churned from signup and churn dates. For the live date, everything comes from customers.csv as the spec says, cross-checked against contracts (no mismatches). Payments count as matched only once `applied_date <= as_of`; before that, the same local matcher runs on them as on today's 7 unmatched receipts. Tickets are open at as_of if `resolved_at` is blank or later than as_of.

**What we got wrong, and changed:**
- Phase 0 note said ranks 50 and 51 tie. Wrong: the tie is at ranks 49–50, both inside the top 50. Corrected in data_map.
- First run of the payment matcher crashed on an empty payment frame (pandas 3 `Series.map` with an empty mapper casts to float). Replaced the maps with dict lookups.
- **Dispute rules, first pass:** 37 hits on 421 Billing+uncategorised tickets, after reading all 185 Billing tickets by hand. False positives: customers whose *own clients* were double-charged (T880189, T880267, T880541). Misses: renewal/legacy-price objections (T880455, T880156), unexpected extra charges (T880713, T880373). Added `renewal_price_objection` and `unexpected_extra_charge` and a client-context exclusion. Second pass: 44 hits, no false positives in a full read of the hit list. Known miss: T880432 (cancelled module still charged, wording "clients weren't" trips the exclusion). Precision has been eyeballed only, not measured against a labelled set.
- Rule list (local regex, `dossier/ticket_rules.py`): double_charge, chargeback, refuse_to_pay, should_not_be_charged, waiver_not_honoured, promised_price_missing, wrong_seat_count, wrong_amount_to_us, plan_billing_wrong, refund_demand, renewal_price_objection, unexpected_extra_charge. Escalation: legal, regulator, chargeback, cancellation, the word "escalat", and priority urgent. Escalations count only while the ticket is open.
- A dispute counts if the ticket is still open at as_of or was created in the last 90 days (`dispute_lookback_days`).

**Surprises on real records:**
- `invoices.paid_date` = finance's *applied* date (100% equal), not when the customer paid. Cash application lags receipt by up to 23 days. Late-payment outcomes in the backtest must use `payments.received_date`, or finance's lag gets counted as the customer paying late.
- The Enterprise $12,000 platform fee is on every 2024-priced Enterprise contract too. CLAUDE.md's pricing table shows it only in the 2025 column. The code takes the fee off for both years; otherwise every 2024 Enterprise contract would look like a custom price.
- C1030 Mercer & Banerjee: the overdue invoice INV-25718 is the very invoice their dispute ticket T880648 complains about ("cancelled the time tracking module… here it is again on INV-25718"). Added `disputed_in_ticket` on invoice lines (invoice IDs read from ticket text locally). Collections policy says not to chase a disputed invoice.
- C1426: a dispute ticket says "renewed at 35% more… filed a complaint with state consumer affairs", but contracts show a flat renewal at $68. Either the complaint refers to something outside contracts, or the record is wrong. Flagged for a person; the tool doesn't try to reconcile it.
- Live queue on 2026-10-31: 98 renewals, 33 call accounts, 7 overdue (8 before payment matching), 2 paid-but-unmatched, 6 disputes, 1 open escalation, 0 uplifts, 3 accounts below plan minimum seats.

## 2026-12-06 — Compliance pass before Phase 2 (the Legal ambiguity)

**The ambiguity:** CLAUDE.md rule 5 (no AI vendor approved for real records), `docs/sla_policy.md` (ticket content needs a Legal-approved DPA before it goes to a new vendor), and the open question of whether an existing cloud agreement covers a model. `vendor_bills.csv` shows AWS and Google Workspace but no AI vendor, so a direct Anthropic API is a new vendor.

**What we changed, while no model code exists yet, so later phases build on it:**
- `config.yaml` `ai:` block, **fail closed**: `mode: mock` by default. Live calls are allowed only for `data_source: data_room_fictional`, or for real records with a `legal_approval_reference` set (null by default).
- `draft/egress.py`: the single gate in front of the model.
- `draft/redact.py`: allowlist payload (`extra="forbid"`). **Design change:** the payload carries no customer numbers or dates at all, only bands and placeholders. Code fills real values in locally. Rule 6 asks only that the model not *decide* numbers; not *seeing* them is also data minimisation, and it makes the Phase 3 guardrail simpler (every number in a draft must come from fill-in).
- `assert_clean`: scans every payload for identifier shapes (emails, C/INV/PAY/T/OPP/P IDs, `$`, numbers, ISO dates) and for every name, website, email and requester in the data room.
- A test forbids network imports (anthropic, requests, httpx, boto3, …) in any module except `draft/llm.py`.
- 12 new tests (43 total). DATA_FLOW.md drafted, with the open questions for Legal.

**Things to watch:**
- Dropped industry, country and headcount from the payload. They would make prose more specific, but together they help re-identify an account. Revisit only if Legal approves.
- Noted in DATA_FLOW.md: this build used an AI coding assistant on the fictional data room, and it read ticket text and names. That's acceptable for invented data, but the same workflow must not be run on real exports.

## 2026-12-06 — Phase 2: rules + offer

**Built:** `rules/engine.py` has 18 rules, each returning one `RuleHit` with a one-line reason and optionally risk points, a demanded action and a review reason. `rules/model.py` holds `Offer`, `Assessment` and `Action`. All thresholds and weights are in `config.yaml` → `rules:`. 9 new tests (52 total).
- **Next action:** the most restrictive wins: hold > finance_first > call_review > review > send. Every review reason is kept, not just the winning one.
- **No discount, by construction:** offer unit price = max(current effective price, 2025 list). The `Offer` type also refuses a price below list, or an ARR that isn't seats × price × 12 + fee. Tested on the live queue and on historical runs (2024-11-01, 2025-10-01), where 2024-priced accounts move up to list.
- **Risk score:** points per driver, capped at 100. Bands: low < 25 ≤ medium < 50 ≤ high. The weights are judgement, not fitted; Phase 5 backtests them.

**Result on 2026-10-31 (98 renewals):** send 36, call_review 30, review 20, hold 7, finance_first 5. Risk: low 62, medium 25, high 11. No medium- or high-risk account lands in "send".

**Things that look wrong or need a decision:**
- **The right-size rule is aggressive.** 37 of 98 accounts have seat use under 60% and get a right-size option. That's $259,584 ARR (12.5% of the window's $2.08M) if every one accepted. 18 accounts are in review *only* because of it, which eats into hours saved. Renewal loss reasons back the rule up: "Low adoption" is the top reason for lost renewals (49 of 112). Raised with the project lead.
- **All 6 "disputes" in today's window are solved tickets** from the last 90 days. None is open. "Dispute → hold" then holds C1096 (top-3 account) over a solved refund request for a mistaken upgrade. Raised with the project lead.
- **C1185 Oakfield Creative** (Growth, 13 seats, 2 active users): right-size can only go down to the Growth minimum of 12 seats, which saves the customer almost nothing. The rule never goes below plan minimum; whether to suggest a move to Core is a person's call. The tool doesn't propose plan changes.

### Decisions after Phase 2 review (agreed with the project lead)
- **Right-size goes to the AM only.** It is never in the customer email (`rules.right_size_in_email: false`). The email renews at current seats; the template already says seat changes can be made before the deadline. The right-size number sits on `Assessment.right_size_option` for the dossier and call brief. Low seat use still adds risk points. Effect: 18 accounts go from review to send.
- **Open dispute → hold; dispute solved in the last 90 days → review** (or call_review), with "Recent billing dispute (solved)" as the reason. C1096 (top-3) is now call_review rather than held.
- **Knock-on found while implementing:** with solved disputes no longer holding, C1030's overdue invoice would have gone to finance_first, but INV-25718 is the disputed invoice, and collections policy says not to chase it. New rule `overdue_invoice_disputed`: if every overdue invoice is named in a dispute ticket → hold, AM first. And if an account goes to finance_first and has a recent dispute (C1426), the finance note now warns finance to tell the AM first.
- **New distribution (98):** send 54, call_review 33, finance_first 6, review 3, hold 2. 54 tests.

## 2026-12-06 — Phase 3: templates, drafting, guardrail check, call briefs

**Built:**
- `templates/renewal.md`: four variants, standard / price_uplift / seat_change (add seats) / call_invitation. The 2024 "price change" email and the calendar link are gone. Every sentence carrying a number is in the template; the model fills only `{{ai:...}}` prose slots.
- `draft/fill.py`: local fill-in and recipient choice. A call invitation goes to the executive sponsor; other emails go to the billing/admin contact. Contacts who left are skipped.
- `draft/guardrail.py`: the guardrail check.
- `draft/llm.py`: system prompt, mock prose, live call.
- `draft/pipeline.py`: the email pipeline and the call-prep brief.
- `experiments/compare_exact_numbers.py`.
- `cli.py draft|brief`.
- 29 new tests (83 total).

**Live model call** (per the Claude API skill): `claude-opus-5-5`, effort low, structured output (JSON schema with exactly the slots), server-side fallback `"default"`. Refusal and cut-off replies raise and fall back to template prose, recorded as the source. The original config said `claude-sonnet-5-5`, which was my choice, not the user's. Changed to the documented default.

**Result in mock mode, 2026-10-31:** 98 accounts → 54 ready_to_send, 36 needs_review, 8 no_email (hold/finance_first). 0 blocked. 38 call briefs, all passing.

**What we got wrong, and changed:**
- **Payload and guardrail disagreed.** The payload advertised `{{seats}}`, `{{annual_total}}` and other placeholders to the model, but the guardrail allows the model only five name/date placeholders. A live model following the payload would have been blocked every time. The payload now lists only the five, and a test keeps the two in sync. Mock mode hid this, because the canned text never used number placeholders.
- **The number check first worked by scrubbing allowed values out of the text.** That could let a wrong number through when it contained an allowed one (seat count 8 hiding inside "$48"). Replaced with whole-token comparison; a test changes "Seats: 19" to "Seats: 9" and must be caught.
- **A test caught the threat pattern** matching "suspend" but not "suspended". Fixed.
- **Mock wording:** "close to full" on an account at 9/9 seats, now "at or near your seat limit". The promoter opening thanked customers for "the kind feedback", which refers to their survey answer and breaks our own system prompt. Rewritten.

**Not done / limits:**
- **No credentials on this machine** (no ANTHROPIC_API_KEY, no `ant` CLI). The live path is tested only with a fake client. **The placeholders-vs-exact-numbers comparison has not been run.** The script is ready: `ant auth login` (or set ANTHROPIC_API_KEY), then `LEDGERLINE_AI_MODE=live .venv/bin/python experiments/compare_exact_numbers.py`.
- **The price_uplift template is never used on today's queue** (no 2024-priced accounts). It is tested on the 2024-11-01 historical run, where every uplift draft passes the guardrail.
- **Discount wording is caught by a regex list.** A model could phrase a concession in a way the list doesn't cover ("we'll take care of the difference"). The number check is the stronger backstop: any changed price or total is blocked whatever the wording.

### Decision: placeholders-vs-exact-numbers comparison not run (agreed with the project lead)
- **Not run.** It isn't a deliverable, and no credentials exist on this machine. Placeholders-only stays the design: Legal blocks exact numbers on real records anyway, and the guardrail is simpler with placeholders.
- **Script ready** (`experiments/compare_exact_numbers.py`, fictional data only).
- **A bigger open gap: the live model path has never made a real API call** (fake client only). If credentials appear, first run a 2-call live check, which confirms the SDK accepts the server-side fallback and structured-output settings. Run the comparison after that, time permitting. Live mode now reads `ANTHROPIC_API_KEY` from `.env` (gitignored).

## 2026-12-06 — Phase 4: Streamlit app

**Built:**
- `app.py`: Queue, Account, Review, Outbox, Finance handoff, Metrics (placeholder), Settings.
- `world.py`: UI-free loader. Mock mode drafts every account up front. Live mode drafts only when an account is opened, so loading the queue never fires 98 model calls.
- `review_store.py`: approval gates, enforced outside the UI, plus decisions, mock outbox and agreed terms in `out/` JSON.
- `handoff/`: CSV + markdown change sheet.
- `README.md`: first version, with a demo path.
- 19 new tests (102 total), including Streamlit AppTest renders of every page and a click-through: approve → customer agreed → change sheet.

**Gates in review_store.py:**
- every send needs a named reviewer and gets a timestamp;
- hold and finance_first accounts have no email to send, only "mark handled" with a note;
- a draft that fails the guardrail check can't be sent;
- an edit re-runs the guardrail check;
- if the only failures are discount wording or below-list prices a person added, the draft goes to "discount_pending", and only Maya Lindqvist or Daniel Banerjee can approve it;
- terms can be marked agreed only after the email was approved and sent.

**Decisions made while building, for the project lead to check:**
- **Agreed terms are recorded by hand.** The tool can't see customer replies, so the AM clicks "Customer agreed" on the Outbox page. Only agreed terms reach the change sheet.
- **A discount approved by Maya or Daniel still goes on the change sheet at list terms, with a FLAG.** The tool won't compute discounted Stripe terms (rule 4), so finance must confirm the price with the approver.
- **Reviewer identity is a sidebar picker** (the 4 AMs, Daniel, Maya). There's no login: anyone can pick any name. That's fine for a demo, not for real use.

**Surprises:**
- `AppTest.from_file` resolves paths against the test file, not the working directory.
- The first fresh-env install took 1 s only because uv's cache was warm. A cold `pip install` hasn't been timed, so the "under 5 minutes" README claim is still unverified on a clean machine.
- First render of the app: 1.5 s (98 dossiers + 98 mock drafts).

## 2026-12-06 — Phase 5: backtest and metrics

**Built:**
- `backtest/`: replays `build_dossiers` + rules as of 90 days before every renewal from 2023-01 to 2026-10 (1,361 renewals, 831 dates, 42 s). `build_dossiers` gained a `customer_ids` filter so each date builds only the accounts it needs; ARR rank is still computed over everyone.
- `backtest/report.py`: summary tables, AUC and hours-saved estimate.
- `cli.py backtest`.
- Metrics page.
- 7 new tests (109 total).

**Outcome definitions:**
- **Churn:** no next term and churn_date = term end + 1. All 1,361 renewals are explained: no unexplained gaps.
- **Seat cut:** the next term has fewer seats.
- **Late payment:** an invoice issued in the first 90 days of the new term was received more than 7 days after its due date, is still unpaid more than 7 days past due, or was written off. Uses `payments.received_date`, not `invoices.paid_date`, because that is finance's posting date (up to 23 days later). A test pins this.
- **Dispute:** the same local ticket rules, within -30/+60 days of the renewal.
- **Clean:** renewed, not late, no dispute.
- 29 renewals are too recent to know the outcome and are left out of the rates.

**No look-ahead:** `test_no_future_data_leaks` rebuilds dossiers on a copy of the data room cut off at the as-of date, for 3 dates. Rows after the date are dropped, and later resolutions, payments, applications and closes are blanked. Scores, actions, offers and rule hits match exactly. The test first crashed: the ticket-coverage flag called `.min().normalize()` on an empty table. Fixed. It was a crash, not a leak.

**Results (honest version):**
- **Baseline: 62% of renewals closed clean.** 2023 64%, 2024 62%, 2025 62%, 2026 59%. **Late payment, at 30%, is the main reason**, ahead of churn (8%) and seat cuts (6%).
- **The risk score is weak overall.** AUC 0.52 for any bad outcome, which is close to a coin flip. For late payment it's 0.47: *no* predictive value, slightly inverted. Bands do separate churn: high 41%, medium 21%, low 6%.
- **The score works when it has data.** Churn AUC by year: 0.54 in 2023, 0.50 in 2024, 0.68 in 2025, **0.89 in 2026**. Before 2025 there is no usage, NPS or ticket data, so the score runs on contract signals only. Reading: the usage/NPS rules are useful; the history just can't show it before 2025.
- **Signals that matter:**
  - very_low_seat_use: 82% bad, 63% churn or cut;
  - usage_falling: 63% bad;
  - nps_falling: 61%;
  - price_rise_and_unhappy: 58%;
  - nps_detractor: 55%.
- **Signals that don't:**
  - nps_passive and low_seat_use (60-90%) are no worse than baseline.
  - last_renewal_seat_cut is *better* than baseline (35% bad).
  - written_off_12m 39%: barely different.
- **Not in the rules, and the strongest by far: paid late in the 12 months before as-of** (point-in-time: received_date <= as_of). 81% bad vs 19%. 71% go on to pay late vs 3-6%, stable in every year (66-75%). It flags 38% of renewals.
- **Disputes are unmeasurable.** Only 43 renewals have ticket history around the date (Jul-Oct 2026), with 6 disputes. The backtest says nothing about whether the dispute rules work.
- **The uplift rule matches history exactly.** 367 renewals in 2025 were on 2024 prices ($283,572 ARR uplift). All 336 that renewed moved to the 2025 list price. No renewal in 2023-24 was "due" (2025 prices weren't in effect yet).

**Hours saved (ESTIMATE, assumptions in config.yaml):**
- Today: 12 h/week over 35 renewals/month = 89 min/renewal.
- Assumed minutes with the tool: send 5, review 20, call_review 45, finance_first 15, hold 40. Weighted by today's queue mix, that's 20 min/renewal: **about 9.3 h/week saved**.
- Sensitivity: if every with-tool figure is 1.5× higher, 7.9 h; 2× higher, 6.5 h. **The 8-hour target holds only if the minute assumptions are no more than about 1.4× too low.** These minutes need timing with real AMs.

**Not done, needs a decision:**
- Adding "paid late in the last 12 months" as a rule. It would very likely fix the late-payment blind spot. But it's tuned on the same history it would be judged on, and the share routed away from "send" would grow, which cuts hours saved. Raised with the project lead rather than added silently.

### Added rule: late_payment_history (agreed with the project lead)
- **The rule:** `late_payments_last_12m` on the dossier counts invoices due in the 12 months before as-of that were received more than 7 days late, or are still unpaid more than 7 days past due. It's point-in-time, by received date. Rule `late_payment_history` adds risk points plus a finance note ("confirm the billing contact and payment method before the renewal invoice goes out"). It **does not change the next action** (tested), so one-click sends and the hours estimate are unchanged. Today's queue: 39 of 98 flagged; action mix identical (send 54).
- **Points chosen on 2023-24 renewals only.** Train AUC for any bad outcome: 0 pts 0.505, 5 0.759, 10 0.773, 15 0.787, **20 0.788**, 25+ 0.789 (plateau). Picked 20. The held-out 2025-26 AUC keeps rising with more points (25 → 0.766, 40 → 0.791), but we didn't select on it.
- **Full re-run:**
  - Any bad outcome: AUC **0.52 → 0.76**. Held-out 2025 0.76, 2026 0.75.
  - Late payment: 0.47 → **0.78**.
  - Cost: churn ranking got worse in 2026 (0.89 → 0.83), because late-payers now crowd the high band. Churn overall 0.61 → 0.60.
  - High band: 76 renewals, 71% bad (26% churn, 41% late). Low band: 66% clean.
- **The new rule duplicates part of overdue_invoice.** An invoice overdue at as-of also counts as late history. Accepted: both fire, overdue still drives finance_first.
- **The Metrics page's "where the rules do badly" box was hard-coded** with the old numbers. It's now generated from the backtest (`weak_spots`). Still weak: seat cuts (AUC 0.52), churn before 2025, disputes unmeasurable. Rules no better than average: nps_passive, low_seat_use, written_off_12m, last_renewal_seat_cut.

## 2026-12-06 — Phase 6: hand-in

- **Docs:**
  - `COMPLIANCE.md`: every non-negotiable with the file:line where it's enforced and the test that holds it. A script checked that every cited test exists.
  - `DESCRIPTION.md`: one page.
  - `README.md`: verified facts, known limits.
- **What the compliance pass found:**
  - **No test covered the call-prep brief.** Added `test_call_brief_has_every_section_and_books_nothing`: every brief in today's queue (38) has all six sections, names Maya and Daniel, says to book by hand, and has no link. 112 tests total.
  - **One citation pointed to the wrong test file** (the real-records block lives in `test_llm.py`). Fixed.
  - **The README demo was out of date** after the late-payment rule: C1030's risk is 100, not 90. C1469's name was also wrong ("Kingsway Engineering Group"). Fixed.
- **Install timing verified:** a cold `pip install --no-cache-dir -r requirements.txt` into a fresh Python 3.11 venv took 17 s. The README's under-5-minutes claim now rests on a real timing.
- **Transcripts** copied to `working/transcripts/`. The session transcript contains the project lead's own account email (Claude Code session context). It isn't committed until they decide (see the hand-in message).

### Things that remain open
1. **The live API path has never run.** A 2-call smoke test needs credentials.
2. **The hours-saved estimate rests on assumed minutes.** It needs AM timings.
3. **Dispute rules are unmeasured** (4 months of ticket history). Precision was checked by eye on 44 hits, with one known miss (T880432).
4. **There's no login on the reviewer picker.**
5. **Legal's open questions** (DATA_FLOW.md §5): Bedrock under the AWS agreement, a DPA, retention, server-side fallback.
- **Transcript committed with the project lead's account email replaced by `[user email]`** (their decision), including one partial match inside a grep command. Otherwise verbatim; every line is still valid JSON. The copy runs up to the commit and doesn't include the final messages of the session.

## 2026-12-06 — Demo sign-in screen (requested by the project lead)
- **The screen:** the app now opens on a sign-in page. Accounts: the four AMs, Daniel Banerjee and Maya Lindqvist, taken from `data_room/people/employees.csv` (test: names, IDs, current employees). Addresses are `first.last@ledgerline.example`, which can never be a real mailbox. Shared demo password `renewals-demo`, documented in the README.
- **Storage:** salted PBKDF2-SHA256 hashes (`auth_users.yaml`). A test checks there's no plaintext. An unknown email and a wrong password get the same message and the same hashing work. Five failures lock the form for 30 s.
- **Identity:** the sign-in replaces the "You are" picker. The reviewer name on every approval is the signed-in user, and only a signed-in approver (Maya, Daniel) sees "Approve discount & send". The store still checks the name too.
- **A test caught a bug:** the fifth wrong password showed "don't match" instead of the lockout message (it appeared only on the next load). Fixed.
- **Limit (stated on screen and in the docs):** this is a demo, not SSO. The accounts and password are published, so it protects nothing. It only shows how identity flows into approvals.
- 12 new tests (124 total).

## 2026-12-06 — Separate "Renewal queue" and "Ready to send" pages (requested by the project lead)
- **Renewal queue:** the table only (filter by AM and action, sort by risk). No send buttons.
- **Ready to send:** only emails with no person-needed flag, oldest renewal first. Defaults to the signed-in AM's own accounts. One-click approve, plus a "Done" list of what was sent, by whom and when.
- 2 new tests (126 total): no send buttons on the queue, and the ready page defaults to the signed-in AM.

**Correction to the Phase 6 entry above.** It said the README demo's stale facts were fixed (C1030 "risk 100", C1469's full name). **They weren't.** The scripted replacement searched for `**C1030 …**`, but the bold in the README starts at `**Account → …`, so nothing matched. The script didn't check, and neither did I. Fixed now and verified by grep. I also checked every other scripted doc/code edit from this session: all the others applied.

## 2026-12-06 — Search and filters on both queue pages (requested by the project lead)
- **Renewal queue:**
  - **Search:** every word must match the customer, ID, AM, plan, action or flags. Case and punctuation are ignored. It runs locally.
  - **Filters:** AM, next action, plan, risk band, "has any of these flags", renews within N days, hide decided.
  - **New columns:** risk band, days to renewal, flags (Enterprise, Top 50, Growth 25+, Dispute, Escalation, Overdue, Paid but unmatched, Late payer (12m), 2024 price → uplift, Custom price, Low seat use, Usage falling, Competitor mention, Data issue).
  - **Footer:** a count and ARR of what's shown.
- **Ready to send:**
  - **Search:** customer, ID, AM, subject, recipient name and email.
  - **Filters:** AM (defaults to the signed-in AM), plan, email type, renews within N days.
  - **Sort:** renewal date, ARR or name.
- `queue_filters.py` holds the logic, UI-free. 6 new tests (132 total).
- **Bug found while writing them:** the app tests read and could write the **real demo state** in `out/`. A test expected 54 waiting emails and saw 53, because C1002 had been approved in the running demo at 12:52. A session-wide fixture now points every test at a temp folder. The demo state file was checked unchanged before and after the run.
- **Small one:** `df.flags` is a built-in pandas attribute (DataFrame.flags), so the "flags" column must be read as `df["flags"]`.

## 2026-12-06 — Sort by risk on Ready to send (requested by the project lead)
- **New sort option** "Risk (high first)", with ties broken by renewal date. Each email's heading now shows its risk score and band. Expanding it lists the risk drivers, labelled "none needs a person", because these accounts passed every review gate.
- **Why it matters:** ready-to-send accounts can still carry risk points (late payer, falling usage, detractor NPS) that don't trigger review. Sorting by risk lets an AM read those emails first.
- 1 new test (133 total).

## 2026-12-06 — Sort control on the Review page (requested by the project lead)
- **The page already listed accounts highest-risk first, but the order was fixed.** It now has a sort control: Risk (high first, the default), Risk (low first), Renewal date, ARR, Customer A–Z. Ties break by renewal date or risk.
- **Discount approvals stay pinned on top** whatever the sort, because they block a send and only Maya or Daniel can clear them. Before, each new one was inserted at position 0, so several would have listed in reverse order. Now they keep the chosen sort among themselves.
- 1 new test (134 total). It uses a risk-0 account with a pending discount, so "stays on top under Risk (high first)" is really checked.

## 2026-12-06 — Ongoing self-checks (requested by the project lead)
- **`selfcheck.py`: 12 checks**, each on a real function. They use the live data or a planted fault ("canary"):
  - data loads;
  - the top-50 set equals a fresh sort by ARR, and the dossiers agree;
  - 7 days past due → not overdue, 8 → overdue, paid and applied → paid;
  - the Enterprise fee is taken off, 2024 prices are flagged for uplift, and no offer is below list;
  - no gated account is ready to send;
  - the guardrail passes a clean real draft and blocks planted discount wording, a wrong price and a wrong date;
  - every model payload is clean and a planted email is caught;
  - egress fails closed;
  - an AM-added discount waits, and a non-approver can't release it (temporary store, never the real state file);
  - offer ARR adds up;
  - no mail, Stripe or HubSpot client is loaded, and mock drafting never touches the model client (tripwire client);
  - every rule hit has a one-line reason.
  - Under 0.1 s in total.
- **When they run:** on app load, then every 5 min while the app is in use (`config.yaml` `selfcheck.interval_minutes`), and on demand on the Self-checks page and with `python cli.py selfcheck` (exit 1 on failure).
- **On failure:** a red error at the top of every page lists each failed check with expected vs got, what it affects and what to do. The sidebar turns red.
- **Decision made beyond the request:** a failed **critical** check switches sending off. The send buttons are disabled, and `ReviewStore.send_blocked` refuses at the store level too. It seemed wrong to keep one-click sending while, say, the discount check is broken. **Warning**-level failures (change-sheet arithmetic, rule reasons) show the error but don't block.
- **Tests:** 15 new (149 total). For each critical check, a test breaks the function it protects and confirms the check catches it.
- **Dead end:** the first "mock outbox" check asserted the `anthropic` package wasn't loaded in mock mode. That failed in the test session, where the live-path tests load it legitimately, and could do the same in a long-running app. "Loaded" isn't "called". Replaced with a behavioural check: generate a mock draft with a client that raises on any use.
- **Cost:** the test suite now takes about 38 s (was 19 s). The self-check tests each build a fresh world, because they break it on purpose.

## 2026-12-06 — As-of box moved into each page's filter area (requested by the project lead)
- **Where it is now:** the sidebar date box is gone. Every data page (Renewal queue, Ready to send, Account, Review, Outbox, Finance handoff, Metrics, Self-checks) has an "As of" box in its filter row. Settings has none.
- **Design choice:** it's **one shared date**, kept in session state (`as_of_value`). Every page's data, the review state file and the self-checks depend on it. Separate dates per page would let, for example, the Review page approve a different day's queue than the one shown on Renewal queue. Changing it on any page changes it everywhere, and visiting a page without the box (Settings) doesn't reset it.
- **Gotcha:** Streamlit drops a widget's state on runs where it isn't drawn. So the shared value lives in a separate session key, and each page's box writes to it through `on_change`.
- 1 new test (150 total): the box is on each data page and not in the sidebar, a change follows to the other pages, and it survives a visit to Settings.

## 2026-12-06 — Development auto sign-in (requested by the project lead)
- **The project lead doesn't want to sign in while iterating,** until they do a full demo. `LEDGERLINE_AUTO_SIGN_IN=<work email>` signs that account in without a password. It's an environment variable, not config, so the committed default still opens on the sign-in page. An unknown email is ignored. The sidebar says "Signed in automatically". **Sign out** really signs out for the rest of the session, so the sign-in and approver switch can still be shown.
- The running demo server is started with `maria.yardley@ledgerline.example`.
- 1 new test (151 total). COMPLIANCE.md notes the variable must never be set on a shared deployment.

## 2026-12-06 — Page navigation is a segmented control (requested by the project lead)
- **The change:** the sidebar "Page" radio buttons are now a segmented control (`required=True`, full sidebar width). The page radios in the app tests became `segmented_control(key="page")`.
- **Edge case found by the test:** Streamlit's test harness can force the control to empty, and the app then rendered a blank page. A browser click can't do that with `required=True`, but the app now falls back to the last page shown instead of a blank one.
- **Left as radio buttons:** the "Sort by" choices on Ready to send and Review, which are on-page options rather than navigation.
- 1 new test (152 total).

## 2026-12-06 — Page navigation as one grouped column (requested by the project lead)
- **The change:** the segmented control wrapped into a block in the narrow sidebar. Sidebar CSS now stacks its buttons in one connected column, with the top and bottom corners rounded and the selected page highlighted. It's still the same `segmented_control` widget, so state and tests are unchanged.
- **Dead end:** the first CSS targeted `button[data-testid^="stBaseButton-segmented_control"]`, guessed from the JS bundle, and did nothing. In Streamlit 1.68 the buttons carry `data-variant="segmented_control"` instead. Found by reading the live DOM through headless Chrome's DevTools protocol.
- **Verified in a real browser:** a headless Chrome screenshot of a second app instance shows the column, and a scripted click on "Review" opened the Review page with its button selected. The AppTest suite can't see CSS.
- **Fragility:** the CSS depends on Streamlit's internal markup (`stButtonGroup`, `data-variant`). A Streamlit upgrade could revert it to the wrapped layout. Navigation would still work, only the look changes.

## 2026-12-06 — Self-checks merged into Settings (requested by the project lead)
- **The change:** the separate Self-checks page is gone. Settings now has two sections: **Self-checks** (results table, Run self-checks now, as-of box) first, then **Thresholds (from config.yaml)**.
- **Why self-checks come first:** they're what a person needs to act on. The red error banner now says "See Settings → Self-checks".
- **The as-of box moved with them:** Settings now has one, since the self-checks run for that date.
- The navigation has 8 pages. Tests updated (still 152).

## 2026-12-06 — Simulation of fictional live renewals (requested by the project lead)
- **Why:** the project lead asked what proves the tool improves the clean-renewal rate. Nothing can yet: the tool has never handled a live renewal. A simulation can show what the tool would do **under stated assumptions**, and what effect it would need. It can't show that it does.
- **What `backtest/simulate.py` does:**
  - **Fictional renewals:** each simulated year has 420 renewals (35/month), each with a SIM- ID and a future date. Each copies the profile of a real 2025-26 renewal: risk band, flags and next action as the rules saw them 90 days before. No names or IDs are copied (tested).
  - **Without the tool:** the outcome is drawn from historical rates for that profile. Churn by risk band; late payment by (late payer, overdue now).
  - **With the tool:** the same draw (common random numbers), and each bad outcome is prevented with an **assumed** probability (`config.yaml` `simulation.effects`): late payer → finance note 20%, overdue → finance first 30%, call account → call before email 15%.
  - 2,000 simulated years.
- **Result with those assumptions:** clean share 62.1% → 67.9%, **+5.8 points** (90% of simulated years +4.0 to +7.9). By action alone: finance note +5.2, finance first +0.3, call +0.3. With every effect at 0 it adds exactly 0 (a built-in check, tested). About a 10% effect gives +3 points, and about 17% gives +5.
- **Bug caught by the calibration check:** without the tool, the first version simulated 64.4% clean against 61.1% in history. The late-payment rate was measured over all renewals, including churners who can't pay late, and then applied only to renewers, which undercounted late payment. It's now measured among renewers only: 62.1% vs 61.1%. The remaining 1 point comes from drawing churn and late payment independently.
- **Limits, shown on the page:**
  - The assumed effects decide the answer, and nothing in the data room can confirm them.
  - Disputes are left out: there's no ticket history before Jul 2026 to model them.
  - Harm the tool could do isn't modelled.
  - The finance-note effect dominates because late payers are 38% of renewals and 75% of them pay late again. It's also the effect we know least about.
- **On the Metrics page:** sliders for the three effects, the result with a range, each action's contribution, a sensitivity table and one fictional year. It's labelled "A simulation, not evidence", as a warning rather than a red error so it isn't mistaken for a self-check failure. CLI: `python cli.py simulate` (writes `out/simulated_renewals.csv`).
- 9 new tests (161 total). The suite now takes about 87 s, because the simulation tests rebuild the backtest instead of reading `out/`.

## 2026-12-06 — Professional look for the demo
- **Theme:** `.streamlit/config.toml` sets a light business theme (navy primary colour) and hides Streamlit's Deploy button and developer menu (`toolbarMode = "viewer"`).
- **Layout:**
  - Each page has a title and a one-line description.
  - The Renewal queue has a row of key figures: renewals, ARR up for renewal, ready to send, need a person, high risk.
  - Filters sit in a bordered panel.
  - Metrics show as bordered tiles, with no arrows on informational deltas ("12 days" isn't a rise).
- **Tables:**
  - Readable column names, dates as "Nov 12, 2026", ARR in whole dollars, and risk as a bar.
  - The Account dossier is a two-column Signal/Value table instead of raw Python lists.
  - Settings show pricing, thresholds, risk points and AI settings as tables instead of JSON.
- **Sidebar:** a Ledgerline brand mark and a signed-in user card.
- **Buttons:** Approve & send is primary, with an icon.
- **Checked in a browser:** headless-Chrome screenshots of every page, with no exceptions. The first pass found cut-off key figures ("$2,077,…"), arrows on informational deltas, cents on ARR, a clipped dossier table and NPS shown as "7.0". All fixed and re-checked.
- **Correction:** COMPLIANCE.md cited `app.py:350` for the Growth threshold on Settings. That line had drifted earlier to the Account page. It now points to the threshold tile again.

## 2026-12-06 — Hand-in checks: fresh clone, one-page description, consistency
- **Empty Metrics page on a fresh clone (fixed).** `out/` was gitignored, so a judge cloning the repo saw no backtest and no simulation until they clicked Run and waited about 45 s. The backtest results (`out/backtest.csv`, `out/backtest_report.md`) are now committed; demo state stays ignored. A new test re-runs the backtest and fails if the committed file no longer matches the code. Regenerating it today gave an identical file.
- **README install steps failed on a fresh machine (fixed).** Tested from a fresh clone with an empty download cache:
  - `python3.11 -m venv` fails on a Mac without Python 3.11 under that name (this machine has only the system 3.9).
  - The `uv venv` alternative creates an environment with **no pip**, so the next line, `pip install`, failed.
  - I had claimed "under 5 minutes" without ever running the steps as written.
  - The README now gives two routes, both re-tested from fresh clones: **13 s with uv** and **21 s with pip**, from clone to app serving. The full suite passes in the fresh clone (162 tests).
- **requirements.txt minimums were too low.** They allowed Streamlit 1.35, but the app uses much newer features (segmented control, `delta_arrow`). Minimums are now the tested versions (Streamlit 1.68, pandas 3, anthropic 2); numpy is added because the simulation imports it.
- **DESCRIPTION.md cut from 894 to 626 words** to fit one page. Same sections and figures.
- **Consistency pass.** Every headline figure was recomputed from the code (98 renewals, 54 one-click, 62% clean of 1,332, AUC 0.76, $283,572 uplift ARR, 9.3 h, +5.8 points, 12/12 self-checks, 162 tests) and matched against README, DESCRIPTION, COMPLIANCE and DATA_FLOW. Every README demo claim (C1002, C1030, C1469, C1096) was re-checked. Found and fixed:
  - COMPLIANCE.md said 161 tests.
  - Two discount-gate references pointed at the wrong lines (`review_store.py:106` → `:128`, `:135` → `:142`).
  - The read-only row didn't list the simulation's file write (`cli.py:60`).
  - All 35 cited tests exist.

## 2026-12-06 — Fixes after the audit: model numbers in words, reply-by dates, first-run prompt
- **Model prose could carry numbers in words (AUDIT Blocker 2).** The digit-only check let "twenty of
  your team", "sixty-eight dollars a seat", "the ninth of February" and "the first month is free" reach
  one-click emails in live mode. `check_model_text` now also rejects:
  - number words, ordinals, half/double/twice, and "one" before a unit ("one month");
  - money words and month names ("May" only when it reads as a month: "in May", not "you may");
  - in emails, any money talk: price, cost, free, credit, quote, "same rate", "match", "cover the difference";
  - a plan name other than the account's.
  Person edits get the plan check too ("Plan: Core" on a Growth renewal passed before). Call-prep briefs
  get the number and date checks but may talk about price, since objections often do.
  - **Tested for false alarms first:** all 16 distinct mock email passages pass. The mock briefs
    failed (341 texts): their timing phrase was "in one to two months". It now reads "next month" or
    "in a couple of months". Five plain sentences are tested to still pass.
  - **The system prompt now says the same,** so the live model is told what the check enforces.
  - **Limit:** it's still a word list. A determined rewording could get past it, and the person
    approving is the last line.
- **"Reply by today" (AUDIT Major 3).** For renewals under 30 days away, the reply-by date was clamped
  to the send day: 14 one-click emails said "let me know by October 31, 2026". Code now picks the
  sentence. It gives a reply-by date only if it's at least `drafting.min_notice_days` (7) ahead,
  otherwise "reply before your renewal on <date>". An invoice date already passed reads "shortly".
  Tested on three as-of dates.
- **First-run prompt (AUDIT Major 7).** `streamlit run` stopped at Streamlit's "Email:" prompt on a
  machine that had never run it. `.streamlit/config.toml` now sets `server.headless = true`. Checked
  in a copy of the repo with an empty home folder and no keyboard input: it served at once with no prompt.
  The README says to open http://localhost:8501, adds the uv install line, and explains the
  Python 3.9 pip error.
- **Tests:** 162 → 185, all passing.

## 2026-12-06 — Discount wording in AM edits goes to Maya or Daniel (AUDIT Blocker 1)
- **The problem.** An AM's edit went to Maya or Daniel only when it matched the general discount word list.
  "We'll add one month free", "keep you on your current pricing", "match whatever Clio quoted", "cover
  the difference", "half price" and "the extra seats are on us" could all be sent with no approval.
- **The fix.** Each sentence the AM added or changed (compared with the draft) is checked against a
  broader list:
  - percentage or amount off, in digits or words ("ten percent", "200 dollars");
  - a lower, reduced or below-list price; special, loyalty, legacy or "best" pricing;
  - free months, seats or "for free"; "on us"; half price;
  - waive, write off, credit, refund or rebate;
  - matching or beating a quote, covering the difference, meeting halfway;
  - a price lock, or skipping or delaying the increase.
  Any hit sends the edit to Maya or Daniel.
- **"Your price stays the same"** is allowed when the price really isn't changing. It goes to Maya or
  Daniel when the account is moving up to the 2025 list, or when it promises today's price beyond
  this renewal ("for another year", "going forward").
- **Only the added sentences are scanned,** so the template's own words ("the same $68 per seat") never
  trigger it. A test approves every unedited draft to prove it.
- **False alarms found and fixed while testing:** "free" alone flagged "free training session" and
  "I'm free on Tuesday", so now it counts only next to something we charge for. "knock 200 dollars
  off" was missed because the amount pattern only knew "$200". Both are fixed.
- **Limit:** still a word list. A determined rewording could get past it, so it backs up the person
  approving rather than replacing them.
- **Tests:** 185 → 224, all passing. Self-checks: 12/12.

## 2026-12-06 — Hosted mode: one demo, many visitors (SHIP step 1)
- **Why.** On Streamlit Community Cloud every visitor shares one process and one disk. The review store
  wrote to `out/`, so one judge's approvals would have appeared for the next.
- **What changed** (when `LEDGERLINE_HOSTED=1`, set by env var or secrets; `hosting.py`):
  - **Per-session folder.** Each browser session gets a private folder under the system temp
    directory (random 128-bit name, mode 700). The review store uses it; locally nothing changes.
  - **Reset my demo** in the sidebar clears this session's approvals, outbox and handoff.
  - **Cleanup.** Folders older than 24 hours are removed when a new session starts.
  - **Mock is forced** whatever `config.yaml` says, and Settings shows "mock (forced: hosted demo)".
  - **No writes into the repo folder.** The backtest re-run is turned off (it writes `out/` and takes
    45 s of a shared CPU), and bytecode isn't written.
- **Tests** (`tests/test_hosting.py`):
  - Two simulated visitors approve and agree different accounts. Neither sees the other's outbox,
    queue or finance sheet.
  - Reset clears only its own session.
  - Mock is forced even when config says live.
  - A full hosted session changes no file in the repo.
  Also checked by hand: a real server started with `LEDGERLINE_HOSTED=1` and no arguments served
  with no errors, and created no files in the repo folder.
- **A mistake in my own test, caught by the suite.** To fake a "live" config, my first version changed
  the dict that `settings.load_config()` returns. That dict is cached and shared, so "live" leaked
  into three later tests. `config.yaml` was never touched. The test now changes a copy.
- **Trade-off:** reloading the page starts a new session, so a visitor's approvals don't survive a
  refresh. That's acceptable for a demo, and the sidebar says so.
- **Tests:** 224 → 231, all passing. Self-checks: 12/12.

## 2026-12-06 — A stranger can get in with zero help (SHIP step 2)
- **Hosted sign-in page.** The page now shows a **Demo accounts** panel:
  - the six fictional accounts, each with role, work email and whether they can release a discount;
  - the shared password, and a **Sign in as …** button for each account.
  The buttons go through the real password check with the demo password (`auth.DEMO_PASSWORD`),
  not a bypass, so a broken hash shows up as a failed sign-in. The password form and the "never
  enter a real password" warning stay. Locally the page is unchanged.
- **Start here.** A collapsible box on the first page after sign-in. It gives two sentences on what
  the tool is, then the six-step tour:
  1. the queue;
  2. C1002;
  3. C1030 and C1469;
  4. C1096 with the "10% off" test;
  5. the outbox and finance handoff;
  6. Metrics and Settings.
  A test checks that every customer ID and name it quotes matches today's data, so the tour can't
  drift out of step with the data.
- **Seen in a real browser** (hidden Chrome against a hosted server), which caught two problems the
  app tests can't see:
  - two buttons both said "Sign in as Nadia"; they now say "Nadia S." and "Nadia U.";
  - the panel's top border hid under Streamlit's top bar.
  Screenshots: `docs/screenshots/`.
- **Tests:** each of the six accounts signs in with one click, and all eight pages render with no
  exception; the password form still works when hosted; the panel shows only when hosted. 231 → 240,
  all passing. Self-checks: 12/12.

## 2026-12-06 — Bug: `python cli.py dossier` crashed for most accounts
- **Found while building the text snapshot.** `price_rise` and `seat_cut` are set after the dossier
  is built, so Pydantic never checks their type. They kept pandas' numpy booleans, and converting
  to JSON failed for 86 of the 98 renewals in today's queue. `python cli.py dossier C1030`, a
  command listed in the README, crashed with `PydanticSerializationError`.
- **Missed until now** because the app never turns a dossier into JSON, and no test ran that CLI
  command.
- **Fix:** cast both flags to plain `bool` (`dossier/build.py`). Values are unchanged, and the committed
  backtest still matches the code.
- **New tests** (`tests/test_serialise.py`): every dossier and assessment converts to JSON on three
  dates, and the CLI command runs.

## 2026-12-06 — Readable by AI agents too (SHIP step 3)
- **Why.** A Streamlit page is drawn by JavaScript. An agent fetching the public link gets an almost
  empty page.
- **`python cli.py snapshot`** writes `docs/SNAPSHOT.md` (`snapshot.py`) from the real data room on the
  default as-of date, in mock mode, using the same code the app runs. It contains:
  - the queue: counts by next action, and the top 10 by risk with flags and reasons;
  - C1002, C1030, C1469 and C1096 in full: dossier, rules output, email or call-prep brief, and the
    exact model payload;
  - a draft the guardrail blocks: a stand-in model writes "twenty" and "on us", with no network;
  - the "10% off" edit held for Maya or Daniel; Maria is refused when she tries to release it;
  - a finance handoff row, the backtest summary with where the rules do badly, and the self-checks.
- **It can't drift.** It has no timestamps, temp paths or random values; the payload token is shown
  as a labelled placeholder. A test rebuilds it and fails if the committed copy differs.
- **Served by the app.** Static serving is on, and a copy at `static/SNAPSHOT.txt` is served as
  `text/plain` at `<app URL>/app/static/SNAPSHOT.txt`. The sidebar's "Text version of this demo"
  button links there. Checked in a real browser: the link resolves to that path and returns
  `text/plain`.
  - **Dead end:** serving it as `.md` gave `application/octet-stream`, which a browser downloads and
    a fetch tool may treat as binary.
- **README:** a "Live demo" line with a `LIVE_URL` placeholder, and a "For AI reviewers" section.
- **Bug found on the way** (logged above): `python cli.py dossier` crashed for 86 of 98 accounts.
- **Tests:** 240 → 247 (snapshot drift and determinism, served copy identical, the JSON dump, the CLI
  command). All passing. Self-checks: 12/12.

## 2026-12-06 — Deploy setup for Streamlit Community Cloud (SHIP step 4)
- **Exact pins.** `requirements.in` holds the top-level versions the tests ran on. `requirements.txt`
  is generated from it with exact pins for all 54 packages, for macOS and Linux.
  - Every pin that applies on macOS matches the tested `.venv`. The three that differ apply only on
    Windows (`colorama`), browser Python (`httpx2-jsfetch`) or non-Mac systems (`watchdog`, which
    Streamlit uses on Linux).
  - **Linux check without Docker:** resolving for Linux x86-64 on Python 3.12, pre-built packages
    only, gives the same set.
  - **Dead end in my check:** my first comparison dropped every line mentioning `emscripten`,
    including two packages pinned for all platforms *except* it, and reported a false difference.
- **Secrets:** `.streamlit/secrets.toml` is gitignored. The only secret needed is
  `LEDGERLINE_HOSTED = "1"`. No `--mock` argument is needed: config is mock by default, and hosted
  mode forces it.
- **Keep-alive** (`.github/workflows/keep-alive.yml` and `.github/scripts/keep_alive.py`): every
  6 hours, and on demand, Playwright opens `LIVE_URL`, clicks "Yes, get this app back up!" if the app
  is asleep, and waits up to 5 minutes for the sign-in page with the Demo accounts panel. On failure
  it exits 1 and uploads a screenshot. It also fails if the panel is missing, which means
  `LEDGERLINE_HOSTED` isn't set. Tested locally with the installed Chrome:
  - awake: OK;
  - a stand-in sleep page with the same button text: clicks, then OK;
  - app without hosted mode: fails with the explanation;
  - dead URL: clean failure, no traceback;
  - no `LIVE_URL`: clean failure.

  **Bug caught:** the first version passed the non-hosted app, because "Demo accounts" also appears
  in the local warning text. It now matches the panel's heading.

  **Not tested:** Streamlit Cloud's real sleep page. The first live run is the test.
- **Boot path, the way the host runs it.** I made a fresh clone, then:
  - created a Python 3.12 environment with pip;
  - ran `pip install -r requirements.txt` with no cache (16 s, `pip check` clean);
  - started `LEDGERLINE_HOSTED=1 streamlit run app.py` with no arguments, an empty home folder and no
    keyboard input. It served after 2 s, with no prompt.

  A real-browser tour then passed 15/15: one-click sign-in, Start here, approve, outbox, customer
  agreed, finance sheet, the review why-box, every page with no exception, Metrics with the re-run
  turned off, 12/12 self-checks, and the text-version link. The session's own state file on the
  server held exactly that approval and agreement. The full suite on Python 3.12 in the clone: 247
  passed. Nothing was written into the clone.
  - **My tour script was wrong twice:** it matched buttons by exact text, but icons add text; and it
    clicked a button inside a collapsed section, which a real user opens first. The app was fine.

## 2026-12-06 — Public-repo clean-up (SHIP step 5)
- **Searched all 130 tracked files and all 41 commits** for the user's email, local username, local paths,
  API keys, `.env` and secrets files. Findings:
  - **No email address** in any file, in any version.
  - **No API key** anywhere. The only `sk-ant` strings are `sk-ant-admin`, a 12-character
    documentation prefix, and a search command quoted in `AUDIT.md`.
  - **No `.env` or `secrets.toml`** has ever been committed.
  - **The local username and scratch paths** were only in the previously committed transcript, which
    redacted the email but not the username. They are still in that older version in git history.
  - **Commit metadata:** all 41 commits carry the user's git identity (name and a gmail address) as
    author and committer. History was not rewritten; that's the user's decision.
- **Transcript refreshed.** There's one session file for the whole project, plus one stored tool output.
  Copied with the email (12 times, plus 48 for its username part) → `[user email]` and the local
  username (7,332 times, mostly in paths) → `[user]`. All 6,806 lines are still valid JSON, and none of
  those values remain.
- **Prompts moved to `working/prompts/`**: KICKOFF, LEARNING, AUDIT and SHIP. `working/README.md` lists
  each file and what it was used for. `LEARNING_PROMPT.md` was never carried out (no learning loop was
  built). It had been committed by accident with unrelated work (`3a05a3f`).
- **README links:** every relative link and named file is in git except `SETUP.md`, which is linked
  but not committed. Also expected: `.streamlit/secrets.toml` (gitignored on purpose) and the
  `LIVE_URL` placeholder.

### Decisions after the clean-up report (agreed with the project lead)
1. **Commit identity:** the history is left as it is. All 41 earlier commits show the lead's name and
   gmail address. To keep the address private on future commits, the lead can use GitHub's private
   "noreply" email (GitHub → Settings → Emails).
2. **Older transcript in history:** left as it is, with no history rewrite. The version committed earlier
   contains the local username inside file paths, and nothing else private. The current copy is clean.
3. **Real name in the transcript:** replaced with `[user name]` (4 places). The final re-copy will
   replace it too.
4. **The lead's files:** `SETUP.md`, `DESCRIPTION.md` and `DEMO_SCRIPT.md` committed as written. One fix:
   "Sign in as Maria Yardley" is now "Sign in as Maria", the button's real label. Every customer ID
   they quote exists in today's queue. `DESCRIPTION.md` is now 733 words; the audit's one-page
   target was about 600.
5. **Publishing the fictional data room:** confirmed by the lead as fine to publish. It goes into the
   public repo in full.

## 2026-12-06 — Final check before hand-in (SHIP step 6)
- **What changed while shipping, and why** (steps 0–5):
  - **Both audit blockers closed.**
    - The model may no longer write numbers, amounts or dates in words, or talk about money in an email.
    - Any AM edit that implies a discount goes to Maya or Daniel.
    - Reply-by dates never fall on the send day, and the first-run prompt is gone.
  - **Hosted mode** (`LEDGERLINE_HOSTED=1`), because a public link is one process for every visitor:
    - each browser session keeps its own approvals;
    - "Reset my demo";
    - mock mode forced;
    - nothing written into the repo folder.
  - **Zero-help entry:** the sign-in page lists the demo accounts with one-click buttons, and the first
    page opens with a Start-here tour using real customer IDs.
  - **For AI agents, which see an empty page without JavaScript:** `docs/SNAPSHOT.md`. It's built by
    `cli.py snapshot` from the same code, checked against drift by a test, and served as text at
    `/app/static/SNAPSHOT.txt`.
  - **Community Cloud setup:**
    - exact pins, checked for Linux / Python 3.12;
    - gitignored secrets;
    - a keep-alive workflow that also catches a missing `LEDGERLINE_HOSTED`.
  - **Public-repo clean-up:**
    - prompts moved to `working/prompts/`;
    - transcript redacted (email, username, name);
    - the lead's files committed.
  - **Bug found on the way:** `cli.py dossier` crashed for 86 of 98 accounts (numpy booleans).
- **Final checks on commit `ba9d679`:**
  - full suite 247 passed; `cli.py selfcheck` 12/12, exit code 0.
  - **Fresh clone, the way Community Cloud runs it:**
    - Python 3.12 with pip;
    - `pip install -r requirements.txt` with no cache in 17 s;
    - `LEDGERLINE_HOSTED=1 streamlit run app.py` with no arguments, an empty home folder and no keyboard
      input: serving after 2 s, with no prompt or error;
    - `/app/static/SNAPSHOT.txt` served as `text/plain`.
  - **Real-browser tour in that clone, 15/15:** sign-in panel, one-click sign-in, Start here, approve,
    mock outbox, customer agreed, finance sheet, review why-box, every page with no exception, Metrics
    with the re-run turned off, 12/12 self-checks, and the text-version link.
    - The session's server-side state held exactly that approval and agreement.
    - The keep-alive script passed against it.
    - Nothing was written into the clone.
- **Not verified here:**
  - Streamlit Cloud itself: the build and its real sleep page.
  - The live model path: still never called with a real API key.
  - The first deploy and the first keep-alive run are the real tests.

### Mistake in the transcript redaction (found during the final copy)
- **What went wrong:** my own redaction and search commands wrote the user's email username and real
  name in two halves (for example `"a" + "b"` in code), to avoid typing them out. The whole-value
  replacement didn't catch the halves, so the committed transcript copies from `594ba68` to `be385bd`
  let anyone reading them put the email username and name back together.
- **Caught by:** the final copy's check reported 12 leftovers. Those were only the email domain, but
  reading their context showed the split values.
- **Fix:** the redaction now also replaces each half and the first name on its own. Neither appears
  anywhere else in the transcript or the data room, so nothing legitimate changes. The current copy
  has none left.
- **History cleaned (approved by the lead).** The six local commits holding the old copies were
  rewritten before any push, with the transcript redacted in each. Their IDs changed:
  `594ba68`→`7dc58b6`, `fea63af`→`b3265ea`, `827dbb4`→`e79434a`, `ba9d679`→`4b0116f`,
  `acdc272`→`5dfea89`, `be385bd`→`3b75996`, `0418a89`→`fe488e5`.
  - **Checked:** messages, authors and dates are unchanged; only the transcript differs in each commit;
    the latest files are byte-for-byte identical.
  - **Removed:** the old commits, the undo log and the temporary backup. No object left in the repo
    contains the email halves or the name.
  - **Left as agreed:** the 27 earlier commits still hold an older copy with the local username inside
    file paths.
  - Commit IDs quoted earlier in this log for those commits refer to the pre-rewrite IDs above.
