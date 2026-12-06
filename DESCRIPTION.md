# Ledgerline Renewal Desk: one page

**Live demo:** LIVE_URL · **Code:** REPO_URL · **Setup and run:** `SETUP.md`

## Which process, and why
**CS-2, renewal preparation.** Account managers spend about 12 hours a week on 30–40 renewals a month. For each one they
check usage, tickets and unpaid invoices across HubSpot, Zendesk and the admin panel, then decide the offer, write the
email and hand terms to finance. I chose it because at 6% growth, keeping the $8.5m already booked matters more than
almost anything, and most of the work is gathering data, not judgement. Maya's target: **take ~8 of the 12 hours off the
work, and hold or improve the share of renewals closing with no dispute and no late payment.**

## What the tool does and how to use it
Every renewal due in the next 90 days (98 today) gets a **dossier** built from the exports: seat use and trend, tickets,
disputes, overdue invoices (after matching payments), NPS, last renewal's change, and price against the 2025 list.
**~20 transparent rules** give a risk score, an offer that is never below list, and a next action:
*send · review · call + review · finance first · hold*. The tool drafts the **email** or a **call-prep brief**, and a
**guardrail check** blocks any wrong figure or discount wording. Agreed terms become a **finance change sheet** for Stripe.
**To use it:** sign in as an account manager → **Renewal queue** (sorted by risk, with the reason for each action) →
**Ready to send** (54 one-click emails) → **Review** (44 needing a person, each saying why) → **Finance handoff**.

## What is AI, what stays with a person, and why
| AI | Code | A person |
|---|---|---|
| Connecting prose in emails; the brief's summary and talking points | Every number, price, date, risk score; dispute detection; the guardrail check | Approves emails to top-50, Enterprise, 25+ seat Growth, and any with a dispute, escalation, overdue invoice, custom price or failed check. Makes every call. Approves discounts (Maya or Daniel only). Handles holds |

- **Numbers are where a wrong word costs money**, so AI never chooses them.
- **AI sees only redacted categories**, because Legal hasn't cleared a vendor for customer data (`DATA_FLOW.md`).
- **People keep the judgement:** large accounts, unhappy customers, money owed and discounts are where a wrong call loses a customer.
- **The tool never writes to Stripe or HubSpot and never books a call.**

## What it gets wrong
- **Seat cuts are hard to predict.** The risk score predicts bad renewals well (AUC 0.76, from 0.52 before one
  late-payment rule) but seat cuts barely better than chance (0.52).
- **Dispute detection misses about 30%** in a small hand-labelled sample, mostly proration and plan-change complaints.
  Only four months of ticket history exist, so it can't be backtested.
- **Hours saved (~9.3/week) is an estimate** from assumed minutes per renewal. It drops below 8 if those minutes are ~1.45× too low.
- **Some one-click sends deserve a look:** the audit found a few high-risk accounts, and some where the AM had already sent terms in HubSpot.
- **The live AI path has only been tested against a fake client.** The demo uses canned prose.
- **Bad source rows** (zero or blank seats) are fragile. See `AUDIT.md`.
- **The clean-close lift (62% → ~68%) is simulated**, from assumed effects, not observed.

## What I'd connect it to at Ledgerline
- **Read-only APIs:** HubSpot (owners, renewal opportunities and stage), Zendesk (tickets, escalations), Stripe (invoices,
  payments, subscriptions) and the admin panel's usage export. Each replaces one CSV adapter.
- **The AMs' email**, to create drafts in their mailbox.
- **Company SSO**, with Maya and Daniel as discount approvers.
- **A model through an approved route**, e.g. Bedrock under the existing AWS agreement, once Legal signs off.
- **A weekly schedule and Slack alerts**, for new holds and failed self-checks.

## With more time
1. **Time real AMs** on 20 renewals to replace the hours-saved assumptions.
2. **Label 200 billing tickets** to tune and measure the dispute rules.
3. **Read the HubSpot opportunity stage**, so the tool doesn't email accounts whose terms are already sent.
4. **Build the learning loop:** reviewer edits improve drafts, and outcomes tune thresholds by proposal, only after a person approves.
5. **Track the clean-close share monthly** against the 62% baseline. That's the only real proof it works.
