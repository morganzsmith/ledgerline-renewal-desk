We are getting the Renewal Desk ready to **hand in as a public link**. The judges, or an AI agent with no connection
to me, will open it from Streamlit Community Cloud with no setup. They need the full tool working. They will also
read the public GitHub repo. CLAUDE.md is still the binding spec. Nothing here may weaken a non-negotiable.
Work through the steps in order, commit after each, and stop at each ⏸.

## 0. Close the open audit blocker first
AUDIT.md lists **Blocker 1 (B5): discount wording in AM edits** as still open. Fix it so that any AM edit implying
a discount goes to Maya or Daniel instead of sending. That includes a percentage off, a dollar amount off, a price
below list, "waive", "reduced rate", "complimentary month", "match their price", "special pricing", "lower rate" and
similar. Add tests for each phrasing, and for real sentences that must still pass (e.g. "no change to your price"
if it's allowed; check the rule). Update AUDIT.md's "Fixed since this audit" section. Run the full test suite.
⏸ Show me the phrasings covered and the test count.

## 1. Make it safe for many visitors at once
On a hosted app, every visitor shares one process and one disk. Today the review store writes to `out/`, so one
judge's approvals would show up for the next judge.
- When `LEDGERLINE_HOSTED=1` is set (env var or `st.secrets`), give **each browser session its own state folder**
  (e.g. a temp dir keyed by a random session ID kept in `st.session_state`). Two visitors must never see each
  other's approvals, outbox or handoff. Keep today's behaviour when running locally.
- Add a **"Reset my demo"** button (sidebar) that clears this session's state.
- Force **mock mode** when hosted, whatever config says. There's no API key on the server, and nothing leaves it.
- Make sure nothing writes into the repo folder when hosted, apart from the per-session temp dirs.
- Test: two simulated sessions approve different accounts and neither sees the other's state.

## 2. Let a stranger get in with zero help
- When hosted, the sign-in page shows a clear **Demo accounts** panel: the six fictional accounts, their roles, the
  shared demo password, and a **one-click "Sign in as …"** button for each. The password form stays too. Keep the
  "never enter a real password" warning.
- Add a short **"Start here"** box on the first page after sign-in: what the tool is (two sentences) and a 6-step
  guided path (the README demo walkthrough, with real customer IDs: C1002, C1030, C1469, C1096, the "10% off"
  test, the finance handoff, Metrics, Settings). Allow it to be collapsed.
- Sign in as each of the six accounts and confirm every page renders with no exception (AppTest).
⏸ Show me the sign-in page and the Start-here box (describe them, or save screenshots if you can).

## 3. Make it readable by AI agents too
Streamlit pages are drawn by JavaScript, so an AI that fetches the URL sees an almost empty page. Give it
something it can read:
- Add `python cli.py snapshot`, which writes `docs/SNAPSHOT.md` from the real data on the default as-of date:
  - the queue summary (counts by next action), the top 10 renewals with flags and reasons
  - the full dossier, rules output and email or brief for C1002, C1030, C1469 and C1096
  - a blocked draft with its reason, and the "10% off" edit sent to Maya/Daniel
  - an example finance handoff row
  - the backtest summary
  - the self-check results
  Commit the output. Add a test that fails if the committed snapshot drifts from the code.
- At the top of the README, add a **"Live demo"** line with a `LIVE_URL` placeholder, plus a **"For AI reviewers"**
  section: the app needs a browser that runs JavaScript; without one, read `docs/SNAPSHOT.md`, `DESCRIPTION.md`,
  `SETUP.md`, `COMPLIANCE.md`, `AUDIT.md`; or clone and run (13 s with uv), or run `python cli.py …` for text output.
- Add a link to `docs/SNAPSHOT.md` in the app's sidebar ("Text version of this demo").

## 4. Deploy configuration for Streamlit Community Cloud
- Entry point `app.py`, mock by default. Streamlit Cloud passes no CLI args, so make sure `--mock` isn't needed.
- Make sure `requirements.txt` installs cleanly on Linux with Python 3.12 (Community Cloud). Pin anything that
  could break. Note in the README that Python 3.12 must be chosen under Advanced settings when deploying.
- Add `.streamlit/secrets.toml` to `.gitignore`. Document that the only secret needed is `LEDGERLINE_HOSTED = "1"`
  (or set it as an env var).
- Add **`.github/workflows/keep-alive.yml`**: every 6 hours (plus manual trigger), use Playwright to open
  `LIVE_URL` (from a repo variable `LIVE_URL`). If the "app is asleep / get this app back up" button appears, click
  it, then wait until the sign-in page renders. Fail the run if it doesn't, so a dead link shows up.
- Test the boot path the way the host runs it: fresh clone, `pip install -r requirements.txt`,
  `LEDGERLINE_HOSTED=1 streamlit run app.py` with no arguments. Confirm it serves the sign-in page and the full
  demo works.

## 5. Public-repo hygiene
- Search the whole repo and git history for anything that shouldn't be public: real names or emails of mine,
  local paths like `/Users/...`, API keys, `.env`. Report findings. **Don't rewrite history without asking me.**
- Refresh `working/transcripts/`: copy **every** Claude Code session file for this project from
  `~/.claude/projects/<this project>/` (build, audit, and this one at the end). Redact my email and local
  username the same way as before. Add `working/README.md` listing each file and what that session did.
- Remove from the repo root the prompt files that aren't hand-in material, or move them to `working/prompts/`
  (KICKOFF_PROMPT.md, LEARNING_PROMPT.md, AUDIT_PROMPT.md, this file). They're part of the working record.
- Make sure every doc link in README resolves.
⏸ Report the hygiene findings and wait.

## 6. Final check
Run the full suite, `python cli.py selfcheck`, and a fresh-clone hosted boot. Update LOG.md with what changed
and why. Give me:
1. the exact steps to create the public GitHub repo and push,
2. the exact Streamlit Community Cloud deploy settings (repo, branch, main file, Python version, secrets),
3. what to put in the `LIVE_URL` repo variable for the keep-alive.
Then stop.
