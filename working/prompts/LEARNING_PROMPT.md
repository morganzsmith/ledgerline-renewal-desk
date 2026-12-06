Add a **learning loop** to the Renewal Desk. The tool should get more useful each week, from what reviewers do and from how renewals actually turn out, **without becoming less reliable or less accurate**. CLAUDE.md is still the binding spec. Read it again first. Nothing in this phase may weaken a non-negotiable.

## Core principle: learn by proposal, never by self-modification
The live system never changes itself. Learning produces **candidate changes**. Each one has to pass an automatic
evaluation against the current version, and then a named person has to approve it. Only then is it promoted
to a new version, which can be rolled back. Live behaviour is always a known, versioned config that a person
has reviewed.

## Protected rules: learning can never change these
Put them in `safety/invariants.py`. Write tests proving the learning code cannot read or write them:
- People approve top-50, Enterprise, Growth >= threshold, dispute, escalation, overdue (>7 days), custom price,
  guardrail failure and any discount. Learning may **add** reasons for review. It may **never remove** one.
- No discounts offered by the tool. The model never chooses prices, seats, ARR or dates. Prices stay at 2025 list.
- Read-only toward Stripe and HubSpot. Calls are never booked.
- Only redacted fields go to the model (DATA_FLOW.md). Learning data sent to the model follows the same redaction.
  Reviewer edits are stored locally with customer details swapped for placeholders before any model use.
- The guardrail check always runs. Learning can make it stricter, never looser.

## What it learns (three loops, simplest first)

### 1. Draft style: learns from reviewer edits
- Log every review action to a local SQLite `feedback.db`: draft, final text, approve/edit/reject,
  a **reason code** (wrong tone, too long, wrong facts, missed context, other) and the reviewer.
- Keep a library of **approved emails converted back to templates** (customer details turned back into placeholders),
  tagged by scenario (standard, uplift, seat change, call invite).
- When drafting, pass the 2–3 most recent approved examples for that scenario to the model as style examples.
- Metric: **edit rate** (share of drafts edited before approval) and how much text changed.
  If drafting is improving, both fall.
- A drafting change (new prompt, example set) is promoted only if it scores at least as well as the current one
  on a fixed set of test dossiers: guardrail pass rate must stay at 100%, factual-mismatch rate must not go up,
  and a model-graded style score against approved examples is reported. If any of these gets worse, the change is blocked.

### 2. Rule thresholds: learns from renewal outcomes
- Record what actually happened at each renewal: closed clean / dispute / late payment >7 days / seat cut / churn.
  The historical data gives the outcomes for 2023 to now.
- Weekly job `learning/tune_rules.py`: search the thresholds in config (seat-use cutoffs, risk weights). Use a
  **time-based split** (train on older renewals, test on the most recent 6 months) so nothing peeks at the future.
- A candidate is promoted only if, on the held-out period, it:
  - catches at least as many of the renewals that went badly (**recall on bad outcomes must not drop**), and
  - improves precision or calibration, and
  - doesn't increase the account managers' workload by more than a configured limit.
- Output a plain-English **change proposal**: "Raise the low-seat-use cutoff from 60% to 65%: catches 4 more
  seat cuts, adds 2 false alarms." A person approves or rejects it on a **Learning** page.

### 3. Risk model: runs in shadow first
- Fit a simple, readable model (logistic regression) on dossier features → bad outcome.
  Show the coefficients in the UI.
- It runs in **shadow mode**: its score appears next to the rule score but drives nothing.
- After N weeks in shadow (configurable), the app reports whether it beat the rules on outcomes that actually
  happened. A person can then promote it to **add** accounts to review. It can never take accounts out of review.

## Local dispute detection: learns from misses
- When a reviewer marks a renewal as "dispute missed" or "false dispute", save the ticket ID and their correction locally.
- Suggest new keyword or pattern rules, with evidence from local tickets. These are shown to a person and only
  added when approved. Ticket text never goes to the model.

## Versioning, monitoring, rollback
- `config/versions/` holds every promoted config and prompt, with who approved it, when, its eval report and a diff.
- **Learning** page in Streamlit:
  - pending proposals (approve/reject with name and reason)
  - version history with one-click rollback
  - trend charts: edit rate, rejection rate by reason, guardrail block rate, recall/precision on outcomes,
    and the share of renewals closing clean (Maya's metric)
- **Drift alarm:** if, after a promotion, guardrail blocks, edit rate or missed-bad-outcome rate get worse past a
  configured limit, flag it and suggest a rollback. Do not roll back automatically. A person decides.

## Demo data (say so honestly)
There is no real reviewer feedback yet. Build `learning/simulate_feedback.py`, which creates **clearly labelled
synthetic** reviewer actions so the loop can be shown working. Keep synthetic data in its own table and flag it
in the UI. Rule tuning and the shadow model use the **real** historical outcomes from the data room.
Record in LOG.md what is real and what is simulated.

## Tests (must pass)
- Learning code cannot remove any reason for review, loosen the guardrail check, or change prices.
- A candidate that lowers recall on bad outcomes is rejected automatically.
- The time-based split never trains on renewals after the test cut-off date.
- Style examples sent to the model contain no names, emails or ticket text.
- Rollback restores the previous config exactly.

## Docs
- Add a "How it learns, and why it stays safe" section to DESCRIPTION.md (keep it to one page overall).
- Update DATA_FLOW.md with what learning sends to the model (style examples only, redacted).
- LOG.md: what you tried, what didn't work.

## Scope for today
Build in this order, and stop at each ⏸ so I can review:
1. Feedback logging + edit-rate metric + style examples (loop 1). ⏸
2. Protected rules + their tests. ⏸
3. Rule-threshold tuning with time-split evaluation and the proposal/approval page (loop 2). ⏸
4. Shadow model + versioning, rollback, drift alarm, only if time allows. Otherwise describe them in
   DESCRIPTION.md under "with more time".

Don't start until the main app (Phases 0–5) works end to end. If it doesn't yet, tell me what's left and stop.
