# Working record

How the Renewal Desk was built: the prompts given to Claude Code, and the full session transcript. This is
the working log the challenge asks for. `LOG.md` (repo root) is the readable summary of the same work.

## Transcripts (`transcripts/`)

The whole project ran as **one Claude Code session**, so there is one session file. It is copied from
`~/.claude/projects/<this project>/` with three kinds of private value replaced, and nothing else changed:
the user's email address → `[user email]`, the local username (mostly inside file paths) → `[user]`, and the user's real name → `[user name]`. Parts of these values are replaced too, so a value written in two halves (as some redaction commands in the session did) can't be put back together.
Every line is still valid JSON.

| File | What it is |
|---|---|
| `transcripts/f56768b8-03a1-4e43-b305-7e772561162b.jsonl` | The session, in order: <br>**Build:** phases 0–6 of `KICKOFF_PROMPT.md` (data map, ingest and dossiers, rules, templates/drafting/guardrail, Streamlit app, backtest and metrics, hand-in docs). <br>**UI work:** sign-in, separate pages, search and filters, risk sorting, self-checks, segmented navigation, the simulation, the professional restyle. <br>**Audit:** the independent pre-hand-in review in `AUDIT_PROMPT.md`, written to `AUDIT.md`, and the fixes that followed. <br>**Shipping:** `SHIP_PROMPT.md` steps 0–5 (the last audit blocker, hosted mode, the zero-help sign-in, the text snapshot, the Community Cloud setup, this clean-up). |
| `transcripts/f56768b8-…/tool-results/bcc8r4g8b.txt` | One long tool output that the session stored separately and refers to by name. |

The session was still running when it was copied, so the last exchanges are missing; it is re-copied (and
redacted the same way) as the final hand-in step.

## Prompts (`prompts/`)

| File | Used? |
|---|---|
| `prompts/KICKOFF_PROMPT.md` | Yes: the build brief (phases 0–6), alongside `CLAUDE.md`, the binding spec. |
| `prompts/AUDIT_PROMPT.md` | Yes: the independent audit. Result in `AUDIT.md`. |
| `prompts/SHIP_PROMPT.md` | Yes: getting ready to hand in as a public link. |
| `prompts/LEARNING_PROMPT.md` | **Not carried out.** It asks for a learning loop; none was built (`AUDIT.md`, check B12: not applicable). It was committed by accident with unrelated work (commit `3a05a3f`) and is kept here as part of the record. |
