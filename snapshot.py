"""Text version of the demo, for readers who can't run JavaScript (AI agents fetching the public link).

`python cli.py snapshot` writes docs/SNAPSHOT.md from the real data room on the default as-of date, in mock
mode. Every figure comes from the same code the app runs. The output has no timestamps or temp paths, so a test
(tests/test_snapshot.py) can rebuild it and fail if the committed copy drifts from the code.
"""
from __future__ import annotations

import json
import tempfile
import types
from pathlib import Path

import pandas as pd

from settings import ROOT

PATH = ROOT / "docs" / "SNAPSHOT.md"
# A copy Streamlit serves as text/plain at <app URL>/app/static/SNAPSHOT.txt (server.enableStaticServing; a
# .md file would be served as a binary download), so an agent fetching the public link without JavaScript can
# still read the demo. Kept identical to docs/SNAPSHOT.md by a test.
STATIC_PATH = ROOT / "static" / "SNAPSHOT.txt"
STATIC_URL = "app/static/SNAPSHOT.txt"
SHOWCASE = [
    ("C1002", "A clean Growth renewal: one-click send."),
    ("C1030", "On hold: the overdue invoice is the one the customer disputed, so the tool says don't chase it."),
    ("C1469", "Finance first: a payment arrived but was never matched, so it's shown as paid but unmatched, not "
              "overdue; a second invoice really is overdue."),
    ("C1096", "Enterprise, top-3 by ARR: a call account with a call-prep brief, and a recent billing dispute."),
]
ACTION_LABEL = {"send": "Ready to send", "review": "Review", "call_review": "Call + review",
                "finance_first": "Finance first", "hold": "Hold"}
ACTION_ORDER = ["send", "call_review", "review", "finance_first", "hold"]


def _money(x) -> str:
    return "n/a" if x is None else f"${x:,.0f}" if float(x).is_integer() else f"${x:,.2f}"


def _pct(x) -> str:
    return "n/a" if x is None else f"{x:+.0%}"


def _cell(x) -> str:
    return str(x).replace("|", "\\|").replace("\n", " ")


def _table(rows: list[dict]) -> str:
    if not rows:
        return "_none_\n"
    cols = list(rows[0])
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(_cell(r[c]) for c in cols) + " |" for r in rows]
    return "\n".join(out) + "\n"


def _flags(w, cid) -> str:
    from queue_filters import account_flags
    return ", ".join(account_flags(w.dossiers[cid], w.assessments[cid], w.cfg)) or "none"


def _dossier(w, cid) -> str:
    d, a = w.dossiers[cid], w.assessments[cid]
    u, c, p = d.usage, d.contract, d.price
    facts = [
        ("Customer", f"{d.name} ({cid}), AM {d.account_manager}"),
        ("Plan and seats", f"{d.plan}, {d.seats} seats, billed {d.billing_frequency} by {d.payment_method}"),
        ("ARR and rank", f"{_money(d.arr)} (rank {d.arr_rank} by current_arr)"),
        ("Renewal", f"{d.renewal_date} ({d.days_to_renewal} days); term {c.term_start} to {c.term_end}"),
        ("Why a call", ", ".join(d.call_reasons) or "not a call account"),
        ("Price", f"{_money(p.effective_per_seat)}/seat/month effective ({p.price_table} table), 2025 list "
                  f"{_money(p.list_2025)}" + (f" + {_money(p.platform_fee)}/yr platform fee" if p.platform_fee else "")
                  + ("; **uplift to 2025 list due**" if p.uplift_due else "")),
        ("Seat use", f"{u.active_users}/{u.seats_licensed} active ({(u.seat_utilisation or 0):.0%}), month {u.latest_month}"
                     if u.months_available else "no usage data"),
        ("Usage trend", f"active users 3m {_pct(u.active_users_change_3m)}, 6m {_pct(u.active_users_change_6m)}; "
                        f"logins 3m {_pct(u.logins_change_3m)}" if u.months_available else "no usage data"),
        ("Last renewal", f"{c.change_type_raw}; prior ARR {_money(c.prior_arr)}; price rise: {'yes' if c.price_rise else 'no'}; "
                         f"seat cut: {'yes' if c.seat_cut else 'no'}"),
        ("Open tickets", f"{d.open_tickets}" + (f" ({d.open_tickets_by_priority})" if d.open_tickets else "")),
        ("Dispute", "yes: " + ", ".join(f"{t.ticket_id} ({t.created})" for t in d.dispute_tickets) if d.dispute else "no"),
        ("Escalation", "yes" if d.escalation else "no"),
        ("Overdue (> 7 days, after matching payments)",
         ", ".join(f"{i.invoice_id} {_money(i.amount)} due {i.due_date}" for i in d.overdue_invoices) or "none"),
        ("Paid but unmatched", "; ".join(
            f"{m.payment_id} {_money(m.amount)} matched to {m.invoice_id} ({m.match_how})"
            + (f"; could also be {', '.join(m.match_alternatives)}" if m.match_alternatives else "")
            for m in d.unmatched_payments) or "none"),
        ("Late payments, last 12 months", str(d.late_payments_last_12m)),
        ("NPS", f"{d.nps_latest:g} ({d.nps_latest_survey}), previous "
                f"{format(d.nps_previous, 'g') if d.nps_previous is not None else 'n/a'}" if d.nps_latest is not None
         else "no response"),
        ("Renewal opportunity", f"{d.renewal_opportunity_id}: {d.renewal_opportunity_stage}"
         if d.renewal_opportunity_id else "none open"),
        ("Competitor mentions", ", ".join(d.competitor_mentions) or "none"),
    ]
    o = a.offer
    rules = [
        ("Risk", f"{a.risk_score}/100 ({a.risk_band})"),
        ("Drivers", "; ".join(f"{h.reason}" for h in a.drivers) or "none"),
        ("Offer (code, never below list)", f"{o.plan}, {o.seats} seats at {_money(o.unit_price)}/seat/month"
                                           + (f" + {_money(o.platform_fee)} platform fee" if o.platform_fee else "")
                                           + f" = {_money(o.arr)}/yr, effective {o.effective_date}"),
        ("Next action", f"**{ACTION_LABEL[a.next_action.value]}**: {a.action_reason}"),
        ("Why a person is needed", "; ".join(a.review_reasons) or "no person needed"),
        ("Finance notes", "; ".join(a.finance_notes) or "none"),
    ]
    if a.right_size_option:
        rules.append(("Right-size option (AM only, never in the email)", a.right_size_option.reason))
    out = ["**Dossier** (code, from the data-room CSVs as of this date)\n",
           _table([{"Field": k, "Value": v} for k, v in facts]),
           "\n**Rules output** (code)\n", _table([{"Field": k, "Value": v} for k, v in rules])]
    dr = w.draft(cid)
    if dr.status == "no_email":
        out.append(f"\n**Email:** none drafted ({dr.note or a.action_reason}).\n")
    else:
        out.append(f"\n**Email** (status `{dr.status}`, template `{dr.variant}`; model prose from {dr.model_source}; "
                   f"guardrail {'passed' if dr.guardrail.passed else 'failed: ' + '; '.join(dr.guardrail.failures)})\n")
        out.append(f"\n```text\nTo: {dr.to.first_name} {dr.to.last_name} <{dr.to.email}> ({dr.to.role})\n"
                   f"Subject: {dr.subject}\n\n{dr.body.rstrip()}\n```\n")
        payload = json.loads(dr.payload_json)
        payload["token"] = "(random per request; the mapping back to the customer stays local)"
        out.append("\nWhat the model was sent for this email (the whole payload; categories only):\n\n"
                   f"```json\n{json.dumps(payload, indent=1, sort_keys=True)}\n```\n")
    b = w.brief(cid)
    if b:
        out.append("\n**Call-prep brief** (the tool books nothing; the AM books the call by hand)\n\n")
        out.append(b.markdown().replace("\n# ", "\n#### ").replace("\n## ", "\n#### ").lstrip("# ") + "\n")
    return "\n".join(out)


def _blocked_example(w) -> str:
    """A model reply that writes a free month and a number in words: the guardrail blocks it."""
    import copy

    from draft.pipeline import draft_email
    bad = "Thanks for a great year with twenty of your team on board; the first month is on us."

    class _Msgs:
        def create(self, **kw):
            props = kw["output_config"]["format"]["schema"]["properties"]
            return types.SimpleNamespace(stop_reason="end_turn", content=[
                types.SimpleNamespace(type="text", text=json.dumps({k: bad for k in props}))])

    client = types.SimpleNamespace(messages=_Msgs(), beta=types.SimpleNamespace(messages=_Msgs()))
    cfg = copy.deepcopy(w.cfg)
    cfg["ai"]["mode"] = "live"      # in-process stand-in client: no network, no API key
    e = draft_email(w.dossiers["C1002"], w.assessments["C1002"], w.dr.contacts, cfg, w.idents, w.names,
                    client=client)
    return ("To show the check working, C1002's email was drafted with a **stand-in model** (in-process, no API "
            "call) that returns this sentence in every slot:\n\n"
            f"> {bad}\n\n"
            f"Result: status **`{e.status}`**, so it goes to the review queue, never to one-click send. Reasons:\n\n"
            + "\n".join(f"- {f}" for f in e.guardrail.failures) + "\n")


def _discount_edit_example(w) -> str:
    from review_store import GateError, ReviewStore
    sentence = "We can offer 10% off."
    with tempfile.TemporaryDirectory() as tmp:
        s = ReviewStore(w.as_of, Path(tmp) / "state.json")
        dr = w.draft("C1096")
        d = s.approve(w, "C1096", "Maria Yardley", dr.subject, dr.body.replace("Thanks,", sentence + "\n\nThanks,"))
        try:
            s.approve_discount(w, "C1096", "Maria Yardley")
            maria = "released (this would be a bug)"
        except GateError as e:
            maria = f"refused: {e}"
        released = s.approve_discount(w, "C1096", "Daniel Banerjee")
        return (f"Maria Yardley (account manager) adds \"{sentence}\" to C1096's call invitation on the Review page and "
                "clicks Approve & send.\n\n"
                f"- Status: **`{d.status}`**, not sent (outbox empty until released). Note: {d.note}.\n"
                f"- Guardrail findings: " + "; ".join(d.guardrail.failures) + ".\n"
                f"- Maria tries to release it herself: {maria}.\n"
                f"- Daniel Banerjee releases it: status `{released.status}`, outbox holds {len(s.outbox)} email.\n\n"
                "The tool itself never proposes a discount: every offer is at or above list.\n")


def _handoff_example(w) -> str:
    from handoff import change_sheet
    from review_store import ReviewStore
    with tempfile.TemporaryDirectory() as tmp:
        s = ReviewStore(w.as_of, Path(tmp) / "state.json")
        s.approve(w, "C1002", "Maria Yardley")
        s.mark_agreed(w, "C1002", "Maria Yardley")
        row = change_sheet(w, s.agreements).iloc[0].to_dict()
    for k in ("email_approved_at", "terms_agreed_at"):
        row[k] = "(time of approval)"
    return ("After Maria approves C1002 and records that the customer agreed, finance gets this row (CSV and markdown "
            "downloads on the Finance handoff page). Finance applies it in Stripe by hand.\n\n"
            + _table([{"Column": k, "Value": v} for k, v in row.items()]))


def _backtest() -> str:
    from backtest.report import summarise, weak_spots
    bt_path = ROOT / "out" / "backtest.csv"
    if not bt_path.exists():
        return "_No backtest results: run `python cli.py backtest`._\n"
    s = summarise(pd.read_csv(bt_path))
    auc = s["auc"].set_index("period")
    yr = s["by_year"].reset_index()
    out = [f"Rules run as of 90 days before each of {s['renewals']:,} renewals (2023 to Oct 2026), using only data "
           f"known then, and compared with what happened. Outcome known for {s['outcome_complete']:,}.\n",
           f"- **Baseline: {s['clean_share']:.1%} closed clean** (no churn, seat cut, late payment over 7 days or "
           "dispute). This is the share the tool must hold or improve.",
           f"- **Risk score AUC {auc.loc['all', 'bad']:.3f}** for a bad outcome (0.5 = coin flip); by year "
           + ", ".join(f"{p} {auc.loc[p, 'bad']:.3f}" for p in auc.index if p != "all") + ".",
           f"- **Price uplift:** {s['uplift'].get('renewals', 0)} renewals on 2024 prices; "
           f"{_money(s['uplift'].get('arr', 0))} of ARR uplift the rule would have caught; "
           f"{s['uplift'].get('renewed_at_2025_list', 0)} of {s['uplift'].get('renewed', 0)} that renewed moved to the 2025 list.\n",
           "By year:\n",
           _table([{"Year": int(r.year), "Renewals": int(r.renewals), "Clean": f"{r.clean:.1%}",
                    "Churn": f"{r.churn:.1%}", "Seat cut": f"{r.seat_cut:.1%}", "Late > 7 d": f"{r.late:.1%}",
                    "Usage data": f"{r.usage_data:.0%}", "NPS data": f"{r.nps_data:.0%}",
                    "Ticket data": f"{r.ticket_data:.0%}"} for r in yr.itertuples()]),
           "\nBy risk band:\n",
           _table([{"Band": b, "Renewals": int(r.n), "Clean": f"{r.clean:.1%}", "Churn": f"{r.churn:.1%}",
                    "Late > 7 d": f"{r.late:.1%}"} for b, r in s["bands"].iterrows()]),
           "\n**Where the rules do badly** (computed, not hand-written):\n",
           "\n".join(f"- {x}" for x in weak_spots(s)) + "\n"]
    return "\n".join(out)


def _selfchecks(w) -> str:
    from selfcheck import run_selfchecks
    r = run_selfchecks(w)
    return (f"**{r.summary()}.** The app runs these on load, every few minutes, and from Settings; a critical "
            "failure switches sending off.\n\n"
            + _table([{"Check": x.name, "Severity": x.severity, "Result": "PASS" if x.passed else "FAIL",
                       "Detail": x.detail} for x in r.results]))


def build(as_of: str | None = None) -> str:
    from backtest.report import hours_saved
    from world import load_world
    w = load_world(as_of, "mock")
    A = w.assessments
    mix = pd.Series([a.next_action.value for a in A.values()]).value_counts().to_dict()
    h = hours_saved(mix, w.cfg)
    arr = sum(d.arr for d in w.dossiers.values())
    top = sorted(A, key=lambda c: (-A[c].risk_score, w.dossiers[c].renewal_date, c))[:10]
    parts = [
        "# Ledgerline Renewal Desk: text snapshot of the demo",
        "",
        "> **Generated by `python cli.py snapshot`** from the fictional Ledgerline data room, as of "
        f"**{w.as_of}**, AI in **mock** mode. It's the same code the app runs: a test rebuilds this file and fails "
        "if it differs. The app itself (Streamlit) needs a browser that runs JavaScript; this file is for "
        "readers that can't. See also `README.md`, `DESCRIPTION.md`, `COMPLIANCE.md`, `AUDIT.md`.",
        "",
        "## 1. The renewal queue",
        "",
        f"{len(w.dossiers)} renewals due in the {w.cfg['renewal_window_days']} days after {w.as_of}, "
        f"{_money(arr)} ARR. **{mix.get('send', 0)} are ready to send** (one click); "
        f"**{len(A) - mix.get('send', 0)} need a person.**",
        "",
        _table([{"Next action": ACTION_LABEL[k], "Renewals": mix.get(k, 0),
                 "What happens": {"send": "one-click approve, then mock outbox",
                                  "call_review": "call account: a person approves; call-prep brief, AM books the call",
                                  "review": "a person reviews the draft",
                                  "finance_first": "finance contacts the customer before any offer",
                                  "hold": "no email; the AM handles it"}[k]} for k in ACTION_ORDER]),
        f"\nHours saved: **about {h['hours_saved_per_week']} h/week, an estimate** from assumed minutes per renewal "
        "(`config.yaml` `hours_saved`), not a measurement.\n",
        "### Top 10 by risk",
        "",
        _table([{"ID": c, "Customer": w.dossiers[c].name, "AM": w.dossiers[c].account_manager,
                 "Plan": w.dossiers[c].plan, "ARR": _money(w.dossiers[c].arr), "Renews": str(w.dossiers[c].renewal_date),
                 "Risk": A[c].risk_score, "Next action": ACTION_LABEL[A[c].next_action.value],
                 "Flags": _flags(w, c), "Reason": A[c].action_reason} for c in top]),
        "## 2. Four accounts in full",
        "",
    ]
    for cid, why in SHOWCASE:
        parts += [f"### {cid} {w.dossiers[cid].name}", "", f"*{why}*", "", _dossier(w, cid), ""]
    parts += [
        "## 3. A draft the guardrail blocks", "", _blocked_example(w), "",
        "## 4. An AM adds \"10% off\": it goes to Maya or Daniel", "", _discount_edit_example(w), "",
        "## 5. Finance handoff (example row)", "", _handoff_example(w), "",
        "## 6. Backtest: the clean-renewal baseline", "", _backtest(), "",
        "## 7. Self-checks", "", _selfchecks(w), "",
    ]
    return "\n".join(parts).rstrip() + "\n"


def write(as_of: str | None = None) -> Path:
    text = build(as_of)
    for p in (PATH, STATIC_PATH):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return PATH
