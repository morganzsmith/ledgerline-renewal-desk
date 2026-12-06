# AUDIT: Ledgerline Renewal Desk (independent pre-hand-in review)

Audited commit `fd2197d` on 2026-12-06. Method: fresh clone, README followed word for word, every check run.
No code or `data_room/` file was changed during the audit. Every break attempt used a temporary copy of the data
room in the scratchpad, or an in-memory config. The audit scripts live in the session scratchpad, and the key
commands and their output are quoted below.

## Fixed since this audit (2026-12-06)
- **Blocker 2 (B10)** is fixed. The model's text may no longer contain numbers, amounts or dates written as words; money talk in emails ("free", "price", "credit", "quote", "same rate"); or another plan's name. The plan check also covers person edits. All 5 audit sentences, plus 8 more, are now blocked end to end in live mode (`tests/test_guardrail.py`).
- **Major 3** is fixed. When the reply-by date would fall less than 7 days after the email is written, it says "reply before your renewal on …" instead, and an invoice date already passed reads "shortly" (`draft/fill.py`, `_timing_sentences`).
- **Major 7** is fixed. The app runs headless, so there's no first-run email prompt. The README gives the uv install line and explains the Python 3.9 error.
- **Blocker 1 (B5)** is fixed. Every sentence a person adds or changes is checked against a broader list of discount hints (`draft/guardrail.py:131`, `edit_discount_hits`), and any hit sends the edit to Maya or Daniel. The list covers:
  - percentage or amount off, a lower or below-list price;
  - special, loyalty or legacy pricing;
  - free months or seats, "on us", half price;
  - waive, credit, refund or rebate;
  - matching or beating a quote, covering the difference;
  - a price lock, or skipping the increase;
  - keeping the old price when it rises, or promising today's price beyond this renewal.

  All 6 audit phrasings and 21 more are routed to Maya or Daniel. Seven ordinary sentences still pass, including "no change to your price" when the price really isn't changing, "free training session" and "I'm free on Tuesday". Unedited drafts are never flagged.
- **Still open:** the other items below. Neither blocker remains.

Line references below are to the audited commit `fd2197d`.

## 1. Verdict

**Ready once blockers are fixed.**
- **The core job works.** Queue → dossier → draft/brief → review → handoff runs end to end on the real data room. It's accurate (90/90 dossier fields checked by hand) and fast (a full run takes about 1 s).
- **The demo works** step by step.
- **Two blockers.** Both are gaps in the guardrail check that let a discount, or a number the code didn't decide, reach a customer email without Maya or Daniel. Fixing both is about 2–3 hours with tests.

## 2. Scorecard

### A. Hand-in criteria

| # | Result | Evidence |
|---|---|---|
| A1 Clean clone runs fast | **PARTIAL** | Fresh `git clone`, empty download cache, no `.env`, no API key. README route 1 (uv) word for word: install **11 s**. App serving 1 s after start; sign-in page renders with no exception (AppTest, first render 11 s including first-time imports). Full suite in the clone: **162 passed in 89 s**. Problems: (1) **`streamlit run app.py` stops at an interactive "Email:" prompt** on any machine that has never run Streamlit; a judge must press Enter, and the README doesn't say so. Under a non-interactive shell the process exits at the prompt. (2) Route 2 with macOS's default `python3` (3.9.6) fails with pip's `No matching distribution found for pandas<4,>=3.0`; the README warns 3.9 is too old, but the error is cryptic. (3) Route 1 needs `uv` installed; the README links to it but has no install line. |
| A2 Uses Ledgerline's data | **PASS** | `config.yaml:2` `data_room_path: data_room`. All 9 sources load with full row counts equal to the raw CSVs (customers 508, contracts 1,757, usage 6,955, tickets 1,041, invoices 6,062, payments 5,808, opportunities 2,176, NPS 820, reviews 48). No sample or fake data in `ingest/`, `dossier/`, `rules/` or `draft/`. |
| A3 A tool, not a description | **PASS** | Driven through the real app (Streamlit AppTest, temporary review store): queue (98 rows) → C1030 dossier with why-box → one-click approve C1002 → review-approve C1096 → AM adds "10% off" to C1185, which is held (`discount_pending`, not in outbox, no release button for Maria) → Daniel signs in, sees and uses **Approve discount & send** → outbox has 3 → "Customer agreed" → finance sheet has 3 rows + CSV/markdown downloads. No exceptions. |
| A4 DESCRIPTION.md one page, 4 parts | **PASS** (minor) | `wc -w` = **626** (target ~600). All four parts present: process (§1), what the tool does (§2), AI vs person **with why** (§3, table + 3 reasons), with more time (§6). |
| A5 Working log complete | **PARTIAL** | LOG.md: 3 "dead end" entries, 20+ surprise/bug/correction entries. Git: 31 commits, each subject and body says why. **`working/transcripts/` is stale:** the committed copy is 5.2 MB from 12:47; the live session file is 17.1 MB. The email is still redacted (0 matches). |
| A6 Scope: one thing working well | **PASS** (note) | Every visible feature works (A3, A7). Half-built or unproven items visible in the UI: the **live AI mode** (shown in the sidebar and Settings; never called the real API) and the **simulation** (clearly labelled "a simulation, not evidence"). The demo sign-in is labelled demo-only. Suggest: keep the simulation in a collapsed expander, and move the live-mode settings to "with more time" wording. |
| A7 Demo-ready | **PASS** | Script in §5, every step run in the real app via AppTest: sign-in by form, tiles (98 / $2,077,536 / 54 / 44 / 23), search `nadia dispute` → C1030, C1096, C1321, C1086, C1087, C1002 approve, C1030 hold, C1469 finance-first, C1096 "10% off" → held → sign out → Daniel releases → outbox → agreed → finance sheet (C1002, C1096) + 2 downloads → Metrics → Settings 12/12. All 8 steps ran in 3 s with no exception. README demo step 5 has a wording conflict (see Minor). |

### B. Maya's constraints

| # | Result | Where enforced · test · break attempt |
|---|---|---|
| B1 Read-only, books nothing | **PASS** | No HTTP library, no POST/PUT/PATCH/DELETE, no Stripe/HubSpot/Zendesk/calendar code in any of the 48 tracked `.py` files (grep, `git ls-files`). Only outbound path: `draft/llm.py:92-105` (the model; blocked in mock). File writes are all local: `review_store.py:76`, `backtest/report.py:144-145`, `cli.py:60`, `experiments/compare_exact_numbers.py:67`. Tests: `test_redaction.py::test_only_one_module_may_touch_the_network`, `test_review_store.py::test_one_click_approve_sends_to_mock_outbox`, `test_guardrail.py::test_call_brief_has_every_section_and_books_nothing`. |
| B2 No product changes | **PASS** | Only reads CSV exports (`ingest/__init__.py:21`); `git status data_room` is clean after every run. No test (none possible beyond B1's). |
| B3 Top-50 ranked each run | **PASS** | `dossier/build.py:65` (`rank_top_n`) over `customers.csv current_arr`. Break: in a temp copy, raised C1440 (rank 51) to $10M → rank 1, in top 50; cut C1314 to $1,000 → rank 396, out; the renewing C1314 lost its top-50 reason and kept "Enterprise plan". No hard-coded customer IDs in rule or ranking code. Tests: `test_ranking.py::test_ranking_changes_when_arr_changes`, `::test_live_ranking_uses_customers_csv_and_is_not_hard_coded`. |
| B4 Person approves the gated cases | **PASS** | Scanned 22 month-end as-of dates (2025-01 → 2026-10) with full mock drafting. Account-dates per condition: top-50 non-Enterprise 3, Enterprise non-top-50 35, Growth ≥ 25 481, dispute 15, open escalation 6, overdue > 7 days 131. **0 reached ready-to-send.** Fixtures for conditions that don't occur alone in the data: top-50 only (`top_n=400`, threshold off) → C1002 `call_review`; threshold 20 → C1002 (19 seats) `send`, threshold 19 → `call_review` (config-driven); custom price (C1002 ARR set to $15,000 = $65.79/seat in a temp copy) → `review`, "Custom price", draft `needs_review`. Enterprise and top-50 flagged separately in all 266 Enterprise ∩ top-50 dossiers. Guardrail failure and discount: see B5/B10. Tests: `test_rules.py::test_gates_route_to_a_person`, `test_guardrail.py::test_ready_to_send_only_when_no_person_needed`, `test_ranking.py::test_enterprise_and_top50_flagged_separately`, `::test_growth_threshold_from_config`. |
| B5 No discount; AM discount → Maya/Daniel | **FAIL → Blocker** | `draft/guardrail.py:25` (`DISCOUNT_PATTERNS`), `draft/pipeline.py:91` (`recheck_edited`), `review_store.py:128` (`discount_pending`), `:142` (only approvers). Held, as required: "10% off", "15 percent off", "discount", "reduced rate", "waive", "complimentary", "$60 per seat", and the real $68 edited to $60. Blocked: "$500 credit" and a lower annual total. **Passes, could be sent with no approval:** "We'll add one month free.", "We'll keep you on your current pricing for another year.", "We'll match whatever Clio quoted you.", "We'll cover the difference for the first year.", "Your first quarter is half price.", "The extra seats are on us." (6 of 16 attempts on C1185). The tool itself never proposes a discount: every offer is ≥ list (B6). |
| B6 Prices and uplift | **PASS** (one Minor) | `config.yaml:17-22` matches `docs/pricing_and_packaging.md:7-9` (Core 47/45, Growth 68/65, Enterprise 88/85 + $12,000; minimum seats 8/12/20). Test: `test_pricing.py::test_config_prices_match_pricing_doc`. 2,347 offers over 25 month-end dates: **0 below the 2025 list**, 0 Enterprise offers without the fee. All 1,101 account-dates on 2024 prices renewing on/after 2025-01-01 offered the 2025 list. Today's queue: 98 on 2025 prices. **Minor:** renewals *before* 2025-01-01 are also offered the 2025 price (`rules/engine.py:226-228`); history shows those stayed at 2024 prices (84/84 in Q4 2024). This affects only as-of dates before 2025. |
| B7 Overdue vs unmatched | **PASS** | `dossier/finance.py:136` (`days_past_due > 7` and unpaid after matching). Checked by hand against the raw CSVs: **C1030 INV-25718** (due 2026-09-11, $3,876, no payment) → overdue 50 days ✔. **C1316 INV-25858** (due 2026-10-13, $9,600, no payment) → overdue 18 days ✔. **C1469:** PAY-65805 ($5,100, received 2026-10-29, no memo, not applied, payer "Kingsway Engineering Group") matched to **INV-25469** → shown "paid but unmatched", not overdue ✔; the other $5,100 invoice **INV-25852** (19 days) → overdue ✔. Tests: `test_overdue_unmatched.py::test_seven_day_threshold_is_strictly_more_than_seven` and 10 others. **Minor:** the match is ambiguous (two equal invoices); the dossier keeps INV-25852 as an alternative, but the finance note and the Account page don't show it. |
| B8 Dispute detected locally | **PARTIAL** | Rules in `dossier/ticket_rules.py:12`, local regex; ticket text never sent (B9). Hand-labelled sample: see §4. Precision 100% (2/2), recall **67%** (2/3) on 10 random billing tickets. Both misses found (T880966, T880726) are proration/plan-change charges the customer calls wrong. T880966's account C1464 is in today's queue but already `call_review` for other reasons, so no unreviewed email today; its why-box doesn't mention the dispute. |
| B9 Only redacted data reaches the model | **PASS** | Ran the full pipeline in **live mode** with a capturing stand-in client (no network) for 3 as-of dates (2026-10-31, 2026-08-31, 2025-06-30). **422 request bodies** (1.19 M chars) logged. Searched for 508 customer names, 508 websites, 862 contact full names, 967 contact emails, 1,643 ticket requesters, 121 ticket subjects (≥ 15 chars), 993 ticket-body openings, 52 employee names: **0 matches**. Patterns for invoice, ticket, customer, payment and opportunity IDs, $ amounts and emails: **0**. Dates: 1 (`2026-07-01`, in the `betas` API feature name of all 422 requests, never in the payload). Fields sent = exactly DATA_FLOW.md §2's list (`billing_frequency, nps, nps_trend, placeholders, plan, price_change, renewal_timing, risk_drivers, seat_change, seat_utilisation, template_variant, token, usage_trend`), all categorical. Tests: `test_redaction.py` (12 tests). |
| B10 Code decides every number | **FAIL → Blocker** | `draft/guardrail.py:52` (`check_model_text`), `:86` (`check_final`). AM-edit injections on C1002, all **blocked**: price $70, seats 20, renewal date, ARR $15,600, deadline date, date in subject. **Not blocked:** "Plan: Core" on a Growth renewal; "Seats: twenty". **Model prose, live mode, full pipeline (stand-in client):** "…with **twenty** of your team on board", "Your price stays at **sixty-eight dollars** a seat", "We'll renew you on the **ninth of February**", "the **first month is free**" all ended **`ready_to_send`**, one-click with no person. ("ten percent off" and "match any competitor's quote" were blocked.) Mock mode, the shipped default, uses fixed prose and isn't exposed. |
| B11 No 2024 price-increase wording | **PASS** | `templates/renewal.md` has no 2024-increase text (lines 4-5 only record its removal). 316 generated drafts across 4 dates: 0 contain "continued investment", "We are writing to inform you" or "adjustment reflects". "2024"/"$65" appear only in price-uplift emails stating "up from $65", which is correct. No dedicated test. |
| B12 Learning loop | **N/A** | Not built: no learning, promotion or retraining code (grep: only "payment candidate", "promotional price", "NPS promoter"). Rules change only by a person editing `config.yaml`. |

### C. Does it do the job well?

| # | Result | Evidence |
|---|---|---|
| C1 Queue correct | **PASS** | By hand: active customers with `renewal_date` in (2026-10-31, 2027-01-29] = **98**, the same IDs as the app. By AM: Drummond 28/28, Yardley 21/21, Sinclair 23/23, Upton 26/26. All 396 active customers: `renewal_date` = latest contract `term_end` + 1 day, **0 mismatches**. Dossiers with a data issue: 3 (C1319, C1326, C1376 below the Core minimum seats). |
| C2 Dossiers accurate | **PASS** | 5 accounts (seed 2026): C1035 (Enterprise), C1316 (Enterprise, flagged: overdue INV-25858), C1368, C1369, C1425. 18 fields each, recomputed independently from the raw CSVs, using calendar months for trends: **90/90 match**. |
| C3 Rules make sense | **PARTIAL** | 10 accounts judged (§4). Agree with 9 (C1322, C1377, C1324, C1370, C1419, C1181, C1180, C1316, C1203). **Disagree: C1040**, one-click send at risk 65 (high) with a write-off in the last 12 months, 3 late payments, falling usage. Queue-wide: 6 one-click sends are high-risk, 7 have a write-off in the last 12 months, and **14 of 54 go to accounts whose HubSpot renewal is already at "terms sent"** (the tool ignores the opportunity stage), so the email may repeat what the AM already sent. |
| C4 Drafts usable | **PARTIAL** | Read 5 mock drafts (C1002 standard, C1322 standard, C1037 seat change, C1096 call invitation, C1310 2024-11 price uplift). Correct figures, 2025 prices, no discount, 142–170 words, signatures match the AM in **90/90**. **Problem:** for renewals under 30 days away, the change deadline and invoice date are clamped to the send day (`draft/fill.py:76-77`): "let me know by October 31, 2026" in **15 drafts, 14 of them one-click** (e.g. C1182). Tone: the "such a good partner" opener goes to 2 dispute/detractor accounts (C1087, C1096), both in review. No API key, so **0 live drafts read**. |
| C5 Call briefs useful | **PASS** | C1096 brief: facts summary, 6 risk drivers with reasons, offer, AM-only right-size option (29 seats), 4 objections, 5 questions, explicit "what not to offer" naming Maya and Daniel, finance note, "books nothing". 38 briefs today. Nit: one mock objection ("drifted back to spreadsheets") asserts something the data doesn't show. |
| C6 Finance handoff complete | **PARTIAL** | Sheet has customer ID, plan, seats, unit price, platform fee, effective date, billing frequency, invoice lines (Enterprise fee on its own line; quarterly split into 4 invoices), current vs new, who approved and agreed, with timestamps. Gaps: no Stripe subscription ID (none exists in the data room); **a discount approved by Maya/Daniel reaches finance at list price with only a flag**, so finance must ask for the agreed price. |
| C7 Backtest honest | **PASS** | No future data: `tests/test_backtest.py::test_no_future_data_leaks` rebuilds dossiers from a copy truncated at as-of (tickets, invoices, payments, opps, NPS, usage, contracts, reviews) and requires identical scores, actions, offers and hits at 3 dates. Re-run: the committed `out/backtest.csv` equals a fresh run (`test_simulate.py::test_committed_backtest_results_match_the_code`, passed in the fresh clone). Numbers match DESCRIPTION.md: clean **61.7% of 1,332**, late 29.8%, churn 8.4%, AUC 0.761 (held-out 2025–26: **0.751**, n = 660), uplift $283,572. Where the rules do badly: seat cuts AUC **0.517**; churn 0.477 (2023) and 0.501 (2024); late-payment AUC falls from 0.864 (2023) to 0.685 (2026); disputes not measurable (43 observable renewals). Known exception: names and AMs come from today's customer list. |
| C8 Hours-saved holds up | **PASS** (caveat) | Assumptions in `config.yaml` `hours_saved` (minutes per action). Recomputed from today's queue: 44/98 (**45%**) need a person → **9.3 h/week**. Sensitivity: minutes ×1.2 → 8.7, ×1.4 → 8.2, ×1.5 → 7.9. By backtest year: 2023 9.6, 2024 9.4, 2025 9.3, **2026 8.6** (send share 45%, vs 55% today). If the C3 concerns move 22 one-click sends to review: 8.8 h. The 8-hour target holds unless the minutes are about 1.45× too low. |
| C9 Edge cases | **PARTIAL** | Temp-copy fixtures on C1002. OK: two usage months missing, no usage at all, no tickets/NPS/invoices, churned account (dropped, correct), duplicate contract row. **Crash, whole app down:** zero seats (`ValueError: seats must be positive`), blank seats (`cannot convert float NaN to integer`), duplicate customer row (`InvalidIndexError`). **Silently dropped from the queue, no message:** renewing customer with no contract term (`dossier/build.py:153-155`), renewal date already passed (`dossier/build.py:76`). **Wrong value:** with Jul–Aug usage missing, "3-month" change is computed against May (0.0), because offsets count rows not months (`dossier/build.py:85-88`). No usage at all → still one-click, no flag. Self-checks stay 12/12 at as-of dates where the canary account C1002 isn't renewing. |
| C10 Speed | **PASS** | Full run (98 dossiers, rules, 90 drafts, 38 briefs) **1.0 s**; self-checks 0.1 s; cold first load 1.3 s; pages 0.04–0.44 s (Metrics slowest); backtest 43 s, only on Re-run. |

### D. Code quality

| Check | Result | Evidence |
|---|---|---|
| pytest | **PASS** | 162 passed (fresh clone, 89 s). Constraints with **no** test: number words or month names in model prose; the 6 discount phrasings above; absence of the 2024 wording in drafts; bad-row crashes and silent drops; dispute precision/recall on labelled data. |
| No secrets | **PASS** | `.env` ignored (`.gitignore:2`); no secret-like file tracked. `git log -p --all \| grep -ci sk-ant` = 7, **all inside the committed transcript**: my own key-search commands and documentation text ("sk-ant-admin…"), no key value. 0 API-key assignments in history. |
| Thresholds in config | **PASS** | Numeric literals in `rules/engine.py` are only the 100 score cap and list-price lookups; thresholds, points, pricing, windows, AI and hours assumptions are in `config.yaml`. Test: `test_rules.py::test_thresholds_come_from_config`. |
| Clear error messages | **PARTIAL** | Missing column → clear `SchemaError` naming the file and columns (`ingest/__init__.py:21-24`). Missing file → raw `FileNotFoundError` traceback. Bad rows → raw tracebacks (C9). |
| requirements pinned, complete | **PARTIAL** | Complete: a fresh install runs the app and all 162 tests. **Not pinned:** version ranges (`streamlit>=1.68,<2`, …), no lock file. |

## 3. Fix list

### Blocker
1. **AM-added discounts that avoid the keyword list are sent without Maya/Daniel** (B5).
   - **Where:** `draft/guardrail.py:25` (`DISCOUNT_PATTERNS`), used by `draft/pipeline.py:91`.
   - **Fix:**
     - Add patterns for free months/periods ("month free", "free month", "on us", "no charge", "at no cost"), "half price", "keep/hold/lock … current/old pricing", "match … quote/price", "cover the difference", "credit", "rebate", "refund".
     - Better: route **any** AM edit that adds a sentence with price or commercial words (`price|pricing|cost|charge|fee|free|quote|credit|cheaper|month(s)? free`) to Maya/Daniel.
     - Add a test with all 16 phrasings above.
   - **Estimate:** 1–1.5 h.
2. **Model prose can carry numbers and a free month into a one-click email in live mode** (B10, B5).
   - **Where:** `draft/guardrail.py:52` (`check_model_text`).
   - **Fix:**
     - Reject number words (zero–hundred, thousand, dozen, half, twice, ordinals) and month names in model slots.
     - Run the discount patterns (after fix 1) on model text.
     - Add tests for each sentence quoted in B10.
     - Also check the plan name in the body against the offer.
   - **Estimate:** 1 h.

### Major
3. **Deadline and invoice dates set to the send day for renewals under 30 days away** (14 one-click emails).
   - **Where:** `draft/fill.py:76-77`.
   - **Fix:** a late-renewal sentence variant ("let me know before <renewal date>"), and route renewals under N days to review.
   - **Estimate:** 45 min.
4. **One-click emails to accounts where the AM has already sent terms**, and to high-risk or write-off accounts (14 + 10).
   - **Where:** `rules/engine.py` (no rule reads `renewal_opportunity_stage`, `risk_band`, `written_off_12m` for the action).
   - **Fix:** "terms sent" → review ("AM already sent terms"); high band or a write-off in the last 12 months → review. Hours fall to about 8.8 h (C8).
   - **Estimate:** 30 min plus re-run of the backtest and docs.
5. **The dispute detector misses proration and plan-change complaints** (recall ~67–71%).
   - **Where:** `dossier/ticket_rules.py:12`.
   - **Fix:** add patterns (prorat… + complaint words, "one-sided", "we're out $", "charged twice/for removed users"), and label 50–100 billing tickets to measure.
   - **Estimate:** 1 h for patterns, 2 h to label.
6. **One bad row crashes the whole app**, and two kinds of renewal vanish silently (C9).
   - **Where:** `ingest/__init__.py` (no row validation), `dossier/build.py:153-155`, `:76`.
   - **Fix:** validate seats > 0, non-blank and unique customer IDs at ingest, and skip the bad rows. Show skipped, no-contract and past-due-renewal accounts in a "data issues" list on the Renewal queue page.
   - **Estimate:** 1–1.5 h.
7. **The first run stops at Streamlit's email prompt**, and route 2 fails cryptically on Python 3.9 (A1).
   - **Where:** README "Run it".
   - **Fix:** say "If Streamlit asks for an email, press Enter", or add `--server.headless true` to the command and print the URL. Add an "install uv: `curl -LsSf https://astral.sh/uv/install.sh | sh`" line, and say the 3.9 error means "use route 1".
   - **Estimate:** 10 min.

### Minor
8. **Offers for renewals before 2025-01-01 use the 2025 price** (historical as-of only).
   - **Where:** `rules/engine.py:226-228`.
   - **Fix:** pick the list by renewal date, and extend `test_2024_price_renewing_before_2025_is_not_uplift` to the offer.
   - **Estimate:** 15 min.
9. **The usage trend counts rows, not months.**
   - **Where:** `dossier/build.py:85-88`.
   - **Fix:** look up `month − k` and return None if it's missing.
   - **Estimate:** 20 min.
10. **Discount-approved renewals reach finance at list price.**
    - **Where:** `handoff/__init__.py:34`.
    - **Fix:** have Maya/Daniel enter the approved unit price when releasing, and carry it as a separate "approved exception price" column (the tool still never proposes one).
    - **Estimate:** 45 min.
11. **The ambiguous payment match doesn't show its alternative.**
    - **Where:** `rules/engine.py:212`, Account page.
    - **Fix:** append "could also be INV-…".
    - **Estimate:** 10 min.
12. **No usage data → one-click with no flag.**
    - **Fix:** add a `no_usage_data` flag and send to review.
    - **Estimate:** 15 min.
13. **Missing data file → traceback.**
    - **Where:** `ingest/__init__.py:21`.
    - **Fix:** catch `FileNotFoundError` and say which file and where.
    - **Estimate:** 10 min.
14. **requirements not pinned.**
    - **Fix:** exact pins from the tested versions (Streamlit 1.68.0, pandas 3.1.2, numpy 2.4.6, pydantic 2.14.4, anthropic 2.17.0, …).
    - **Estimate:** 10 min.
15. **README demo step 5 says to approve C1096 *and then* edit it.**
    - **Fix:** demo the discount on the edit before approving, or on another account (C1185).
    - **Estimate:** 5 min.
16. **Tone:**
    - The "such a good partner" opener on dispute/detractor accounts.
    - A mock objection that asserts facts.
    - **Estimate:** 15 min.
17. **Hours estimate uses today's 55% one-click share.**
    - **Fix:** in DESCRIPTION/Metrics, quote the 8.6–9.6 h range by year.
    - **Estimate:** 10 min.
18. **DESCRIPTION.md is 626 words** (target ~600).
    - **Estimate:** 10 min.
19. **Re-copy and redact the transcript** as the last step (A5).
    - **Estimate:** 5 min.

## 4. Accuracy numbers

**Dossier fields (C2): 90/90 correct (100%)** on 5 accounts × 18 fields:
- plan, seats, ARR, renewal date, AM;
- usage month, licensed/active seats, active-user change 3m/6m, logins 3m;
- open tickets, unpaid > 7 days;
- NPS latest/previous, change type, prior ARR, open renewal opp, effective price.

**Dispute flag (B8)**, hand-labelled. Billing tickets: 185; flagged by the tool: 37.

| Sample | TP | FP | FN | Borderline | Precision | Recall |
|---|---|---|---|---|---|---|
| 10 random billing tickets (seed 2026) | 2 (T880582 late fee withheld, T881024 annual after moving to monthly) | 0 | 1 (T880966 "removals not prorated… one-sided") | 1 (T880791 charge/credit don't cancel; not flagged) | **100%** | **67%** (50% counting the borderline) |
| +10 random *unflagged* billing tickets | — | — | 1 (T880726 "up then down a plan… we're out about $90") | 0 | — | miss rate among unflagged ≈ 10% |

**Estimated overall recall ≈ 70%:** 37 flagged vs about 15 missed among 148 unflagged. This rests on very few labels, so treat it as indicative only.

**Share needing a person (C8):** 44/98 = **45%** today. By backtest year it's 34–55%.

**Hours saved, recomputed:**

| Scenario | h/week |
|---|---|
| Today's queue | **9.3** |
| By year (2023–2026) | 9.6 / 9.4 / 9.3 / 8.6 |
| Minutes ×1.5 | 7.9 |
| After fix 4 | 8.8 |

## 5. Demo script (about 8 minutes, verified step by step)

Start: `.venv/bin/streamlit run app.py -- --mock`, open http://localhost:8501. Delete `out/review_state_2026-10-31.json` first, so the demo starts clean.

1. **Sign in** (0:30). `maria.yardley@ledgerline.example` / `renewals-demo`. *Point:* every approval carries a named person; the sidebar shows 12/12 self-checks.
2. **Renewal queue** (1:00). Tiles: 98 renewals, $2,077,536 ARR, 54 ready to send, 44 need a person, 23 high risk. Search `nadia dispute` → C1030, C1096, C1321, C1086, C1087. *Point:* one screen replaces pulling four systems; ranked by risk.
3. **Ready to send → C1002 Quill + Ingram Architects** (1:00). Open the email: Growth, 19 seats, $68, $15,504, dates from code. **Approve & send.** *Point:* the 55% with no flag take one click. That's where the hours come from.
4. **Account → C1030 Mercer & Banerjee LLP** (1:00). Risk 100, **Hold**: overdue INV-25718 is the invoice disputed in ticket T880648, so do not chase; NPS 9 → 7 after a price rise. No email. *Point:* the tool connects billing and support and holds what a template would make worse.
5. **Account → C1469 Kingsway Engineering Group** (0:45). PAY-65805 ($5,100, no memo) shown as *paid but unmatched* against INV-25469; INV-25852 really overdue → **Finance first**. *Point:* unmatched cash is not chased as overdue.
6. **Review → C1096 Duarte Strategy** (1:30). Enterprise, ARR rank 3: the why-box lists *recent billing dispute* and *call account*. Open the **Call prep brief** (objections, questions, what not to offer). Add "We can offer 10% off." to the body → **Approve & send**: held for Maya or Daniel. **Sign out**, sign in as `daniel.banerjee@ledgerline.example`, and **Approve discount & send** appears. *Point:* rule 4 enforced in the workflow.
7. **Outbox → Customer agreed**, then **Finance handoff** (0:45). Rows for C1002 and C1096; download CSV and markdown. *Point:* read-only, so finance applies it in Stripe by hand.
8. **Metrics** (1:00). 9.3 h/week (estimate; change the minutes to show the sensitivity); backtest baseline 62% clean, AUC 0.76; the simulation clearly labelled not evidence. *Point:* both of Maya's measures, honestly framed.
9. **Settings** (0:30). 12 self-checks, Growth call threshold 25 (a working rule, in config). *Point:* every threshold is visible and changeable.

Don't, until fixed: type "first month free" in a review edit (Blocker 1), or show a draft for a renewal under 30 days away (Major 3, e.g. C1182).

## 6. Honest limitations to say out loud (and in DESCRIPTION.md)

- **Fictional data.** All records are invented for the challenge. Nothing has run on real customer data, and Legal hasn't approved any AI vendor for it.
- **The live model has never been called.** Every result here is mock mode or a stand-in client. Live drafts are unread.
- **Hours saved is an estimate** from assumed minutes per renewal (`config.yaml`). It falls below 8 h if those minutes are ~1.45× too low, and is 8.6 h on 2026's mix.
- **The clean-rate improvement is simulated, not shown.** It depends entirely on assumed effect sizes. Only a live rollout tracked against the 62% baseline can show it.
- **Dispute detection is local keyword rules.** Measured on about 20 hand-read tickets: precision high, recall roughly 70%. Ticket history covers only four months, so disputes can't be backtested.
- **The guardrail is a pattern list.** It catches changed numbers well, but implied discounts and number words need the Blocker fixes. Even then, a determined rewording could slip through, so the person approving is the last line.
- **The backtest uses today's names and AMs** for past renewals, and it can't see what AMs actually did, so it measures detection, not prevention.
- **Seat cuts are poorly predicted** (AUC 0.52), as is churn before 2025, when there was no usage data.
- **The demo sign-in protects nothing.** The accounts and password are published, so real use needs SSO.
