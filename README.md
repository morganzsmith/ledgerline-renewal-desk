# Ledgerline Renewal Desk

Renewal preparation (process CS-2) for Ledgerline's account managers. The tool sits beside the product
and reads only data-room exports. It builds a dossier for every renewal due in the next 90 days, applies
transparent rules, drafts the renewal email or a call-prep brief, checks every draft, and routes anything
that needs a person to a review queue. Agreed terms become a finance change sheet. It never writes to
Stripe or HubSpot, never books a call, and never offers a discount.

**Live demo:** LIVE_URL (no setup; click **Sign in as Maria** and follow **Start here**) ·
**Text version:** [`docs/SNAPSHOT.md`](docs/SNAPSHOT.md), also served by the app at `LIVE_URL/app/static/SNAPSHOT.txt`

## For AI reviewers

The app is a Streamlit page drawn by JavaScript. Fetched without a browser that runs JavaScript, the
live URL is an almost empty page. Instead, try one of these:
- **Read the text version.** [`docs/SNAPSHOT.md`](docs/SNAPSHOT.md) is the same demo as text, built by
  `python cli.py snapshot` from the same code. A test fails if it drifts. It has:
  - the queue, with counts by next action and the top 10 by risk;
  - four accounts in full (C1002, C1030, C1469, C1096): dossier, rules output, email or call-prep brief,
    and the exact payload the model was sent;
  - a draft the guardrail blocks, and the "10% off" edit going to Maya or Daniel;
  - a finance handoff row, the backtest and the self-checks.

  The running app serves the same file as plain text at `LIVE_URL/app/static/SNAPSHOT.txt`.
- **Read the docs:** [`DESCRIPTION.md`](DESCRIPTION.md) (one page), [`SETUP.md`](SETUP.md),
  [`COMPLIANCE.md`](COMPLIANCE.md) (every rule, where it's enforced, its test),
  [`AUDIT.md`](AUDIT.md) (independent audit and what has been fixed since) and
  [`DATA_FLOW.md`](DATA_FLOW.md) (what reaches the model).
- **Clone and run it.** That takes about 13 s with uv; see *Run it* below.
- **Use the command line** for text output: `python cli.py queue`, `python cli.py dossier C1030`,
  `python cli.py draft C1002`, `python cli.py brief C1096`, `python cli.py selfcheck`.

## Run it (under 5 minutes, no API key needed)

Two ways, both timed from a fresh clone with an empty download cache (2026-12-06): from clone to the
app serving took **13 s with uv** and **21 s with pip**. The first page then renders in about 2 s.

**With [uv](https://docs.astral.sh/uv/)** (recommended: it fetches Python 3.11 itself if you don't have it).
No uv yet? `curl -LsSf https://astral.sh/uv/install.sh | sh`, then open a new terminal.

```bash
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/streamlit run app.py -- --mock
```

**With Python 3.11+ already installed** (check with `python3 --version`). macOS's built-in 3.9 is too old:
if pip says `No matching distribution found for pandas`, that's why. Use the uv route instead.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py -- --mock
```

Then open **http://localhost:8501** in your browser: it shows the sign-in page (accounts below). The app
runs headless (`.streamlit/config.toml`), so it doesn't open a browser tab by itself and doesn't stop to
ask for an email address the first time Streamlit runs on a machine. The Metrics page loads
instantly: the backtest results are committed in `out/`, and a test fails if they drift from the code.

`--mock` uses canned prose for the model's parts, so nothing leaves the machine. Mock is also the default
in `config.yaml`. The "as of" date defaults to 2026-10-31, the data room's own "today". Each page has an **As of**
box in its filter area. It's one shared date: change it on any page (e.g. to 2025-06-01) and every page
shows that date's renewal queue, built only from data known on that day.

Tests: `pytest -q` (247 tests, about 110 s). Command line: `python cli.py queue`, `python cli.py dossier C1030`,
`python cli.py draft C1002`, `python cli.py brief C1096`, `python cli.py selfcheck`, `python cli.py snapshot`
(rewrites `docs/SNAPSHOT.md`), `python cli.py backtest`
(writes `out/backtest.csv` and `out/backtest_report.md`).

Live model calls (fictional data room only, see `DATA_FLOW.md`): run `ant auth login` or put
`ANTHROPIC_API_KEY=...` in `.env`, then `streamlit run app.py -- --live`. Real customer records stay
blocked until Legal records an approval in `config.yaml`.

## Deploy (Streamlit Community Cloud)

The app runs on Community Cloud as it is. No command-line arguments are needed: it's in mock mode by default.
1. **New app** → choose this repository, branch `main`, main file path **`app.py`**.
2. **Advanced settings → Python version: 3.12.** The pins in `requirements.txt` were resolved for Linux on
   Python 3.12, with every package available pre-built.
3. **Advanced settings → Secrets:** the only one needed is
   ```toml
   LEDGERLINE_HOSTED = "1"
   ```
   It turns on hosted mode: private state per visitor, the demo-accounts panel, mock forced. No API key is
   needed or used. (`LEDGERLINE_HOSTED=1` as an environment variable does the same elsewhere.)
   `.streamlit/secrets.toml` is gitignored.
4. **Keep it awake.** Free apps sleep after a period without visitors.
   `.github/workflows/keep-alive.yml` opens the app every 6 hours with Playwright, clicks *"Yes, get this
   app back up!"* if it's asleep, and fails if the sign-in page with the demo accounts doesn't appear
   (a dead link, or a missing `LEDGERLINE_HOSTED`). Set the repository variable `LIVE_URL` to the app's
   URL under Settings → Secrets and variables → Actions → Variables, then run it once from the Actions tab.

Dependencies: `requirements.in` lists the top-level versions. `requirements.txt` is generated from it with
exact pins for every package (`uv pip compile requirements.in --universal --python-version 3.11 -o requirements.txt`).

## Sign in (demo accounts)

The app opens on a sign-in page. The accounts are **fictional** Ledgerline employees from the data room;
`.example` addresses can never be real mailboxes. Every account uses the demo password **`renewals-demo`**
(stored only as salted hashes in `auth_users.yaml`). Never enter a real password.

| Work email | Who | Can release a discount |
|---|---|---|
| `maria.yardley@ledgerline.example` | Account Manager | no |
| `hannah.drummond@ledgerline.example` | Account Manager | no |
| `nadia.sinclair@ledgerline.example` | Account Manager | no |
| `nadia.upton@ledgerline.example` | Account Manager | no |
| `daniel.banerjee@ledgerline.example` | Head of Customer Success | yes |
| `maya.lindqvist@ledgerline.example` | COO | yes |

Five wrong attempts lock the form for 30 seconds.

For development only, `LEDGERLINE_AUTO_SIGN_IN=maria.yardley@ledgerline.example streamlit run app.py -- --mock`
skips the sign-in page (the sidebar says so). It's off unless the variable is set, and **Sign out** still
returns to the sign-in page. Leave it unset for the full demo.

## Demo walkthrough (about 5 minutes)

Sign in as **maria.yardley@ledgerline.example**.

1. **Renewal queue.** 98 renewals, sorted by risk. Each row shows the next action, the flags and why a
   person is needed. No sending happens here. **Search** by customer, ID, AM or flag (try `nadia dispute`),
   and filter by AM, next action, plan, risk band, flags (e.g. *Dispute*, *Overdue*, *Late payer*),
   days to renewal, or hide decided ones.
2. **Ready to send.** The emails that need no person, filtered to your own accounts by default. Search by
   customer, ID, recipient name or email, or subject; filter by AM, plan, email type and days to renewal;
   sort by renewal date, risk, ARR or name (each email shows its risk score and drivers). Open **C1002 Quill + Ingram Architects**, read the email, and
   **Approve & send** (one click).
3. **Account → C1030 Mercer & Banerjee LLP** (risk 100, Hold). The overdue invoice INV-25718 is the same
   invoice the customer disputed in a support ticket, so it says *do not chase*. The price rose last
   time and NPS fell from 9 to 7. No email is drafted.
4. **Account → C1469 Kingsway Engineering Group** (Finance first). One $5,100 payment (INV-25469) arrived
   but was never matched. The tool shows it as *paid but unmatched*, not overdue; a second invoice
   really is overdue.
5. **Review → C1096 Duarte Strategy** (Enterprise, rank 3, Call + review). The review queue sorts by risk
   (high or low first), renewal date, ARR or name; discount approvals stay on top. See why a person is needed,
   open the **Call prep brief** (risk drivers, offer, right-size option for the AM only, objections,
   what not to offer), then **Approve & send** the call invitation. Try editing the body to add
   "10% off": it goes to **Maya Lindqvist or Daniel Banerjee** instead of sending. **Sign out**, sign
   in as **daniel.banerjee@ledgerline.example**, and the Review page shows **Approve discount & send**.
6. **Outbox → Customer agreed**, then **Finance handoff**: download the CSV and markdown change sheet
   (Stripe plan, seats, unit price, platform fee, invoice lines, effective date, who approved and when).
7. **Metrics** shows the hours-saved estimate (change the minutes to see how it moves) and the backtest.
   The backtest results ship with the repo; **Re-run backtest** rebuilds them (about 45 s).
   Below it, **Simulation: fictional live renewals** runs 2,000 fictional years of renewals copied from
   2025–26 profiles, with and without the tool. Move the sliders (the *assumed* share of bad outcomes
   each action prevents) to see how the clean-renewal rate responds. It's labelled a simulation, not
   evidence. CLI: `python cli.py simulate`.
8. **Settings** shows the self-checks (12/12 passing, with a Run now button) and every threshold, including
   the Growth call threshold (25 seats, a working rule).

Review state is kept in `out/` (gitignored). Delete it to reset the demo.

**Hosted mode** (`LEDGERLINE_HOSTED=1`, as an environment variable or in Streamlit secrets), for a public demo:
- **Private state per visitor.** Each browser session keeps its approvals, outbox and finance handoff in
  its own temporary folder, so visitors never see each other's work. Reloading the page starts afresh.
- **Reset my demo** in the sidebar clears this session only.
- **Mock mode is forced,** whatever `config.yaml` says.
- **Nothing is written into the app folder.** The backtest re-run button is turned off, and the
  committed results are shown instead.
- **No help needed to get in.** The sign-in page lists the six demo accounts with the shared password
  and a **Sign in as …** button for each (`docs/screenshots/hosted-sign-in.png`). The password form and
  the "never enter a real password" warning stay.

The first page after sign-in, hosted or not, opens with a collapsible **Start here** box: what the tool
is, and the six-step tour below with real customer IDs (`docs/screenshots/start-here.png`).

## Self-checks

While it runs, the app tests its own important functions, on the live data and on planted faults: a
discount slipped into a real draft, a wrong price, a wrong date, an email address slipped into a model
payload, an invoice exactly 7 vs 8 days overdue, an AM trying to release a discount, and more (12 checks,
`selfcheck.py`). They run when the app loads and every 5 minutes while it's in use
(`config.yaml` `selfcheck.interval_minutes`), and on demand from **Settings → Self-checks** (Run self-checks now).

- **The sidebar shows the status** (e.g. "✓ 12/12 self-checks passed").
- **If a check fails,** a red error appears at the top of every page. It names the check, says what went
  wrong (expected vs got), what it affects and what to do.
- **If a critical check fails** (guardrail check, redaction, approval gates, prices, overdue logic,
  ranking, discount approvals, model egress, mock outbox), **sending is switched off**. The send buttons are
  disabled and the review store refuses to send until every critical check passes again.
- **From the command line:** `python cli.py selfcheck` (exit code 1 on any failure, for a scheduled job).

## Layout

`ingest/` adapters · `dossier/` point-in-time dossiers, payment matching, ticket rules · `rules/` risk,
offer, next action · `templates/renewal.md` · `draft/` redact, model client, fill-in, guardrail check,
briefs · `review_store.py` approval gates and mock outbox · `handoff/` finance change sheet ·
`backtest/` point-in-time backtest and hours-saved estimate · `app.py` · `config.yaml` (every threshold) · `tests/`.

Docs: `DESCRIPTION.md` (one page: process, what the tool does, AI vs person), `DATA_FLOW.md` (for Legal:
exactly what reaches the model), `COMPLIANCE.md` (every rule, where it's enforced, the test that holds it),
`LOG.md` (what we tried, what went wrong, what changed), `notes/data_map.md` (joins and data problems).

## Known limits

- **The live model path is untested against the real API.** No credentials were available, so it's tested
  with a fake client only. Mock mode, the default, is fully tested.
- **Demo sign-in, not SSO.** Accounts and the shared password are fictional and documented here, so the
  sign-in shows how identity flows into approvals but protects nothing. Real use needs the company's SSO.
- **Hours saved is an estimate** from assumed minutes per renewal (`config.yaml` `hours_saved`), not timings.
- **Dispute rules can't be backtested.** Ticket history covers only Jul–Oct 2026.
