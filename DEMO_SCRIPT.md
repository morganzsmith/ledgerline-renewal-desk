# Demo video script: Ledgerline Renewal Desk (target 8 minutes, hard limit 10)

**Setup before recording:** hosted app open and awake, signed out, demo reset. A second tab with the GitHub repo
(LOG.md, AUDIT.md, COMPLIANCE.md). Screen at 100% zoom, notifications off. Record screen + voice (QuickTime:
File → New Screen Recording, or Loom). Talk at a calm pace. The **[brackets]** are what to show; the rest is what to say.

---

### 0:00–0:45 · The problem and why I chose it
**[Title: app sign-in page]**
"Ledgerline wants to grow without adding people. I picked **CS-2, renewal preparation**. Account managers spend
about 12 hours a week on it, across 30 to 40 renewals a month. For each one they check usage, tickets and unpaid
invoices across HubSpot, Zendesk and the admin panel, then decide the offer and write the email.
I picked it because it protects the $8.5 million that's already there. At 6% growth, keeping customers matters more
than almost anything. Maya's target was to take about **8 of those 12 hours** off the work, while holding or
improving the share of renewals that close without a dispute or a late payment."

### 0:45–1:30 · What Maya told me shaped the design
**[Slide or README section: the constraints]**
"Before building, I asked Maya questions, and her answers became the rules of the tool:
no engineering until Q2, so it only reads exports. It never writes to Stripe or HubSpot. Finance gets a handoff.
A person reads every email to a **top-50 account**. The tool **never offers a discount**; only Maya or Daniel can.
And Legal hasn't cleared any AI vendor for customer data, so the AI only ever sees **redacted categories**, never
names, ticket text or invoices.
That led to one principle: **code decides every number, AI writes the words, a person approves anything risky.**"

### 1:30–2:30 · The queue
**[Click "Sign in as Maria". Renewal queue]**
"I'm signed in as Maria, an account manager. On the data room's 'today' there are **98 renewals** due in the next
90 days. Each one already has a dossier: seat use, tickets, disputes, overdue invoices, NPS, last renewal, and
price against the 2025 list. It's sorted by risk. Every row says the next action and **why** a person is needed."
**[Search `nadia dispute`]** "Search and filters work across all of it."
"Of the 98, **54 are one-click sends**. The other 44 need a person, and the tool says why."

### 2:30–3:15 · One-click send
**[Ready to send → C1002 Quill + Ingram Architects]**
"Here's a clean Core renewal. The email moves them to the 2025 price. Every figure comes from code, and the guardrail check has
already confirmed each number matches. Maria reads it and clicks **Approve & send**. Ten seconds instead of twenty minutes."

### 3:15–4:15 · Where judgment is needed
**[Account → C1030 Mercer & Banerjee]**
"This one scores risk 100, and the tool says **hold**. Their overdue invoice is the same one they disputed in a support
ticket, so it says *don't chase*. Their price rose last time and NPS fell from 9 to 7. No email is drafted.
That's a conversation, not a template."
**[Account → C1469 Kingsway Engineering]**
"Here, a $5,100 payment arrived but was never matched. A person checking by hand would call that overdue. The tool
shows it as **paid but unmatched**, which Maya specifically asked for, and flags the invoice that really is overdue."

### 4:15–5:30 · Review gate, call prep, and the discount test
**[Review → C1096 Duarte Strategy]**
"Enterprise, rank 3, so it's a call plus review. The **call-prep brief** gives Maria the risk drivers, the offer,
likely objections, and what *not* to offer. The tool books nothing. Booking stays with the AE calendars, as Renata requires."
**[Edit the body, add "10% off", submit]**
"Now I try to slip in a 10% discount. It doesn't send. It goes to **Maya or Daniel**."
**[Sign out → Sign in as Daniel → Approve discount & send]**
"As Daniel, I can release it, and his name is recorded on the approval."

### 5:30–6:00 · Finance handoff
**[Outbox → Customer agreed → Finance handoff → download CSV]**
"When the customer agrees, finance gets a change sheet: plan, seats, unit price, platform fee, effective date, who
approved. Finance applies it in Stripe. No retyping from emails."

### 6:00–7:00 · Does it work? Honest numbers
**[Metrics]**
"I backtested the rules on **1,332 renewals since 2023**, using only the data available 90 days before each one.
Baseline: **62% closed clean**, and late payment is the big problem, not churn.
My first rules were barely better than a coin flip. One rule, *paid late in the last 12 months*, lifted
accuracy (AUC) from **0.52 to 0.76**, and it held up on 2025–26 data it hadn't seen. Seat-cut prediction is still weak, and I say so.
Hours saved is about **9.3 a week**, but that's an estimate from assumed minutes, not a measurement. The first
thing I'd do is time real AMs."
**[Settings → self-checks 12/12]**
"The tool also tests itself every five minutes with planted faults. If a critical check fails, sending switches off."

### 7:00–8:00 · How I worked, and what's next
**[GitHub repo: LOG.md, AUDIT.md]**
"I built it with Claude Code in phases, stopping to review after each one. The log has the dead ends, like the
first risk score that didn't work. Then I ran an **independent audit** in a fresh session. It found two blockers,
both ways a discount could slip through, and I fixed them before handing in.
What stays with people, and why: big accounts, unhappy customers, money owed and discounts. Those are where a wrong call costs a customer.
With more time: Legal sign-off and the live model, read-only APIs instead of exports, SSO, and tracking the
clean-close share monthly against that 62%. That's the only real proof it works.
Thanks for watching."

---
**Timing tips:** If you're running long, cut the search demo (2:15) and C1469 (3:45–4:15). Don't cut the discount test or
the honest numbers.
**Check before recording:** confirm each figure (98 / 54 / 44 / 62% / 0.52→0.76 / 9.3 h / 12 of 12) against the
live app, because the blocker fix may have changed counts.
