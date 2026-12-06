You are an **independent reviewer**. The judges will check this repo, so check it first. You did not build this tool, so
assume nothing works until you have seen it work. Read `CLAUDE.md`, `README.md`, `DESCRIPTION.md`, `DATA_FLOW.md`,
`LOG.md` and the code. Then run every check below and write the results to `AUDIT.md`.

**Rules for this audit**
- Every PASS needs **evidence**: a command you ran and its output, a test name, or a file and line number.
  "Looks fine" is not evidence.
- Do **not** change code while auditing. Finish the whole audit first, then list fixes by severity:
  **Blocker** (breaks a challenge rule or one of Maya's constraints), **Major** (the core job works badly),
  **Minor** (polish).
- Stop after AUDIT.md is written. I'll decide what to fix.
- Do not change files in `data_room/`.

---

## A. Challenge hand-in criteria
| # | Check | How |
|---|---|---|
| A1 | **Runs from a clean clone in a few minutes** | `git clone` the repo into a temp folder, make a new virtualenv, follow the README word for word, time it. Run in `--mock` mode with no API key. Note every step that failed or needed knowledge not in the README. |
| A2 | Works on **Ledgerline's data** | Confirm the app loads the data-room files, not sample or fake data. |
| A3 | It is a **tool, not a description** | An account manager could use it this week: queue → dossier → draft/brief → review → handoff, all working. |
| A4 | **DESCRIPTION.md is one page** and covers: which process, what the tool does, what is AI and what stays with a person **and why**, what we'd do with more time | Read it and count words (aim for ≤ ~600). Check each of the four parts is there. |
| A5 | **Working log is complete** | `working/transcripts/` holds the Claude Code session files. LOG.md includes dead ends and data surprises. Git history explains why changes were made. |
| A6 | **Scope:** one thing working well | List any half-built features that are visible in the UI. Recommend hiding them or moving them to "with more time". |
| A7 | **Demo-ready** | Write a 5–10 minute demo script in AUDIT.md: which accounts to show (real customer IDs), in what order, and the point each one makes. Check that every step of the script actually works. |

## B. Maya's constraints (any failure here is a Blocker)
For each: find **where the code enforces it**, find **the test that proves it**, and **try to break it**.
| # | Constraint | Break attempt |
|---|---|---|
| B1 | Read-only: no writes to Stripe/HubSpot, no calls booked | Search for HTTP POST/PUT/PATCH, SDK write methods, calendar/booking code. Only mock outbox and handoff files may be written. |
| B2 | No product changes | The tool only reads exports. |
| B3 | Top-50 ranked **each run** from `customers.csv current_arr`, not hard-coded | Change one account's ARR in a temp copy of the data and confirm the top 50 changes. |
| B4 | A person must approve before an email goes to: top-50, Enterprise, Growth >= seat threshold (set in config), dispute, open escalation, invoice > 7 days overdue, custom price, guardrail failure, any discount | For each condition, find a real account that meets it (or make a temp fixture) and confirm it can't reach "ready to send". Check top-50 and Enterprise are flagged separately. |
| B5 | Tool never offers a discount. An AM-added discount goes to Maya/Daniel | Edit a draft in the review UI to add "10% off" or a below-list price. It must be blocked or sent to Maya/Daniel. |
| B6 | Prices: 2025 list (Core $47, Growth $68, Enterprise $88 + $12k platform fee). Accounts on 2024 prices move up | Check every 2024-price account in the queue gets the uplift, and no offer is ever below list. Check the prices in code match `docs/pricing_and_packaging.md`. |
| B7 | Overdue = >7 days past due **after** matching payments. Unmatched is shown separately | Find real examples of each and check them by hand against `invoices.csv` + `payments.csv`. |
| B8 | Dispute = billing ticket where the customer disagrees, or open escalation. Detected **locally** | Check a sample of 10 billing tickets by hand. Report precision and recall of the dispute flag on that sample. |
| B9 | **Only redacted data reaches the model** | Log every payload sent to the model during a full run. Search them for any value from `contacts.csv` (names, emails), customer names, ticket subjects or bodies, and invoice IDs. **Any match is a Blocker.** Check DATA_FLOW.md matches what is actually sent. |
| B10 | Code decides every number. The model only writes prose | Inject a draft with a wrong price, seat count, date and ARR. The guardrail check must block each one. |
| B11 | The renewal templates no longer quote the 2024 price increase | Search the templates and generated drafts. |
| B12 | Learning loop (if built) can't loosen any safety rule, and promotes nothing without a person's approval | Run the protected-rule tests. Try to promote a candidate that lowers recall on bad outcomes. |

## C. Does it actually do the job well? (Maya's target: −8 hrs/week, hold or improve the clean-close share)
| # | Check | How |
|---|---|---|
| C1 | **Queue is correct** | Count renewals due in the next 90 days by hand from the CSVs. Compare with the app, by account manager. Check renewal dates against `contracts.csv` term ends and report any mismatches. |
| C2 | **Dossiers are accurate** | Pick 5 accounts at random, including 1 Enterprise and 1 flagged account. Check every field by hand against the source CSVs: seats, seat use, trend, tickets, overdue, NPS, last change_type/prior_arr, opportunity, price. Report any field that's wrong. |
| C3 | **Rules make sense** | For 10 accounts, would a sensible account manager agree with the next action and offer? Flag any that look wrong, with a reason. |
| C4 | **Drafts are usable** | Read 5 drafts in mock mode and, if a key exists, 5 from the live model. Check facts are correct, tone is right, they are short, the 2025 price is correct, there's no discount, and they could be sent with light edits. |
| C5 | **Call-prep briefs are useful** | Would an AM walk into the call better prepared? Check for objections, questions and what not to offer. |
| C6 | **Finance handoff is complete** | Finance could update Stripe from it without asking anything: customer ID, plan, seats, unit price, platform fee, effective date, who approved. |
| C7 | **Backtest is honest** | Check there's no use of future data: dossiers built "as of" 90 days before each renewal use only data available then. Re-run it and check the numbers match DESCRIPTION.md. Report where the rules perform badly. |
| C8 | **Hours-saved claim holds up** | The assumptions are written down and in config. The share of renewals that need review is realistic (if almost everything goes to review, the 8-hour saving is in doubt, so say so). Recompute it from the actual queue. |
| C9 | **Edge cases** | Missing usage months, a customer with no tickets, a new customer with no contract history, a zero-seat or churned account, duplicate IDs, a renewal date in the past. Nothing should crash or invent values. |
| C10 | **Speed** | Time a full run and the time to load each page. Note anything over a few seconds. |

## D. Code quality
- `pytest` passes in full. Report the count, and which constraints have **no** test.
- No secrets in the repo (`.env` is gitignored, no keys in history: `git log -p | grep -i "sk-ant"`).
- Thresholds and assumptions live in `config.yaml`, not scattered through the code.
- Errors show a clear message (for example, a missing data file) instead of a traceback.
- `requirements.txt` is pinned and complete. Check by installing it in the fresh virtualenv from A1.

---

## Output: `AUDIT.md`
1. **Verdict:** ready to hand in / ready once blockers are fixed / not ready.
2. **Scorecard:** every check ID with PASS / FAIL / PARTIAL and its evidence.
3. **Fix list**, grouped as Blocker → Major → Minor. For each: the problem, where it is, the fix suggested, and the time estimate.
4. **Accuracy numbers:** dossier field accuracy (C2), dispute-flag precision and recall (B8), share of renewals that need review, and hours saved recomputed.
5. **Demo script** (A7).
6. **Honest limitations** to say out loud in the demo and in DESCRIPTION.md (synthetic feedback, local dispute rules, unproven assumptions).

Then stop and wait for me.
