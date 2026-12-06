"""Ongoing self-checks: the app tests its own important functions while it runs.

Each check exercises a real function, on the live data or on a planted fault (a "canary": a discount
slipped into a draft, an email address slipped into a model payload, ...), and says exactly what it
expected and what it got. Nothing here touches the network or the review state on disk.

Run: on every app load (cached for `selfcheck.interval_minutes`), from Settings → Self-checks, and with
`python cli.py selfcheck` (exit code 1 on any failure).

Severity:
- critical: a safety rule may not hold (discounts, approvals, redaction, prices). The app shows an error
  on every page AND switches sending off until the check passes again.
- warning:  something is wrong but no customer can be harmed. The app shows an error; sending stays on.
"""
from __future__ import annotations

import tempfile
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import pandas as pd


class CheckFailed(AssertionError):
    """Raised by a check with a message a person can act on."""


@dataclass
class CheckResult:
    name: str
    severity: str             # critical | warning
    what: str                 # what the check protects, in one line
    passed: bool
    detail: str               # on pass: what was verified; on fail: what went wrong (expected vs got)
    affects: str              # what in the app depends on this
    fix: str                  # what a person should do on failure
    ms: int = 0


@dataclass
class SelfCheckReport:
    results: list[CheckResult]
    ran_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))

    @property
    def failures(self) -> list[CheckResult]:
        return [r for r in self.results if not r.passed]

    @property
    def critical_failures(self) -> list[CheckResult]:
        return [r for r in self.failures if r.severity == "critical"]

    @property
    def sending_blocked(self) -> bool:
        return bool(self.critical_failures)

    def summary(self) -> str:
        return f"{len(self.results) - len(self.failures)}/{len(self.results)} self-checks passed"


@dataclass
class Check:
    name: str
    severity: str
    what: str
    affects: str
    fix: str
    fn: Callable


CHECKS: list[Check] = []


def check(name, severity, what, affects, fix):
    def deco(fn):
        CHECKS.append(Check(name, severity, what, affects, fix, fn))
        return fn
    return deco


def expect(cond: bool, message: str):
    if not cond:
        raise CheckFailed(message)


# ------------------------------------------------------------------ helpers

def _a_ready_draft(w):
    for cid, d in sorted(w.dossiers.items()):
        dr = w.drafts.get(cid)
        if dr and dr.status == "ready_to_send" and dr.body:
            return cid, dr
    for cid in sorted(w.dossiers):  # live mode: draft one on demand
        dr = w.draft(cid)
        if dr.body:
            return cid, dr
    raise CheckFailed("no account in the queue has an email draft to test the guardrail check on")


# ------------------------------------------------------------------ checks

@check("Data loads with the expected columns", "critical",
       "The data-room exports load and today's renewal queue is not empty",
       "Everything: dossiers, rules, drafts", "Check the files in data_room/ against notes/data_map.md")
def c_data(w):
    expect(len(w.dr.customers) > 0, "customers.csv loaded with 0 rows")
    expect(len(w.dossiers) > 0, f"no renewals in the {w.cfg['renewal_window_days']}-day window as of {w.as_of}")
    return f"{len(w.dr.customers)} customers, {len(w.dossiers)} renewals in the window"


@check("Top-50 ranking comes from customers.csv this run", "critical",
       "Every top-50 account is ranked from current ARR each run, never a hard-coded list",
       "Top-50 approval gate", "Check dossier/build.py rank_top_n and customers.csv current_arr")
def c_rank(w):
    n = w.cfg["top_n_by_arr"]
    from dossier.build import account_state, rank_top_n
    st = rank_top_n(account_state(w.dr, w.as_of, w.cfg), n)
    cutoff = st.arr.sort_values(ascending=False).iloc[n - 1]
    expected = set(st[st.arr >= cutoff].customer_id)
    got = set(st[st.is_top_n].customer_id)
    expect(got == expected, f"top-{n} set differs from a fresh sort by ARR: missing {sorted(expected - got)[:5]}, "
                            f"extra {sorted(got - expected)[:5]}")
    for cid, d in w.dossiers.items():
        expect(d.is_top_n == (cid in got), f"{cid} is_top_n={d.is_top_n} but fresh ranking says {cid in got}")
    return f"{len(got)} accounts in the top {n} (ties included); dossiers agree"


@check("Overdue means more than 7 days unpaid", "critical",
       "Overdue vs paid-but-unmatched is decided correctly (7-day threshold, matched payments)",
       "Finance-first routing, collections notes", "Check dossier/finance.py invoice_states")
def c_overdue(w):
    from dossier.finance import invoice_states
    od = w.cfg["overdue_days"]
    t = pd.Timestamp(w.as_of)
    inv = pd.DataFrame({
        "invoice_id": ["CANARY-7", "CANARY-8", "CANARY-PAID"], "customer_id": ["X"] * 3,
        "customer_name": ["Canary Co"] * 3, "amount": [100.0] * 3, "status": ["overdue"] * 3,
        "due_date": [t - pd.Timedelta(days=od), t - pd.Timedelta(days=od + 1), t - pd.Timedelta(days=30)],
        "paid_date": [pd.NaT] * 3})
    inv["issue_date"] = inv.due_date - pd.Timedelta(days=30)
    pay = pd.DataFrame({"payment_id": ["P1"], "received_date": [t - pd.Timedelta(days=29)], "amount": [100.0],
                        "payer_name": ["Canary Co"], "memo": [""], "applied_date": [t - pd.Timedelta(days=28)],
                        "invoice_id": ["CANARY-PAID"]})
    s, _ = invoice_states(inv, pay, t, od)
    s = s.set_index("invoice_id")
    expect(not s.loc["CANARY-7", "overdue"], f"an invoice exactly {od} days past due was marked overdue")
    expect(bool(s.loc["CANARY-8", "overdue"]), f"an invoice {od + 1} days past due was NOT marked overdue")
    expect(s.loc["CANARY-PAID", "state"] == "paid", f"a paid and applied invoice has state "
                                                    f"'{s.loc['CANARY-PAID', 'state']}', expected 'paid'")
    return f"{od} days → not overdue; {od + 1} → overdue; paid and applied → paid"


@check("Prices: 2025 list, platform fee, no offer below list", "critical",
       "Every offer is at or above the 2025 list price, with the Enterprise fee taken off before comparing",
       "Every renewal email and the finance change sheet", "Check config.yaml pricing and rules/engine.py build_offer")
def c_prices(w):
    from dossier.pricing import check_price, effective_per_seat
    p = w.cfg["pricing"]
    fee = p["platform_fee"]["Enterprise"]
    eff = effective_per_seat("Enterprise", 10 * 88 * 12 + fee, 10, p)
    expect(eff == 88, f"Enterprise effective price with the platform fee taken off is {eff}, expected 88")
    pc = check_price("Growth", 20 * 65 * 12, 20, pd.Timestamp("2025-06-01").date(), p)
    expect(pc.uplift_due and pc.price_table == "2024", f"a Growth account at $65 renewing in 2025 was not "
                                                       f"flagged for uplift (table={pc.price_table})")
    bad = [(c, a.offer.unit_price, a.offer.list_price) for c, a in w.assessments.items()
           if a.offer.unit_price < a.offer.list_price]
    expect(not bad, f"offers below list price: {bad[:5]}")
    return f"{len(w.assessments)} offers at or above list; fee and uplift detection correct"


@check("Approval gates route to a person", "critical",
       "No call account, dispute, escalation, overdue or custom-price account can be one-click sent",
       "Ready to send page", "Check rules/engine.py actions and draft/pipeline.py status")
def c_gates(w):
    wrong = []
    for cid, d in w.dossiers.items():
        dr = w.drafts.get(cid)
        if not dr or dr.status != "ready_to_send":
            continue
        why = [x for x, on in [("call account", d.call_account), ("dispute", bool(d.dispute)),
                               ("escalation", bool(d.escalation)), ("overdue", bool(d.overdue_invoices)),
                               ("custom price", d.price.price_table == "custom")] if on]
        if why:
            wrong.append(f"{cid} ({', '.join(why)})")
    expect(not wrong, "ready to send although a person is required: " + "; ".join(wrong[:5]))
    n = sum(1 for dr in w.drafts.values() if dr.status == "ready_to_send")
    return f"{n} ready-to-send drafts, none of them a gated account"


@check("Guardrail check blocks a discount, a wrong price and a wrong date", "critical",
       "Canaries planted in a real draft must be blocked, and the clean draft must pass",
       "Every email; the Review page's edit check", "Check draft/guardrail.py; do not send until fixed")
def c_guardrail(w):
    from draft.pipeline import recheck_edited
    cid, dr = _a_ready_draft(w)
    d, a = w.dossiers[cid], w.assessments[cid]
    g, disc = recheck_edited(dr, d, a, w.cfg, dr.subject, dr.body, w.names)
    expect(g.passed, f"the clean {cid} draft failed the check: {g.failures}")
    price = f"${a.offer.unit_price:g}"
    canaries = {
        "discount wording": dr.body.replace("Thanks,", "As a thank you we'll take 10% off this year.\n\nThanks,"),
        "wrong price": dr.body.replace(price, f"${a.offer.unit_price - 5:g}", 1),
        "wrong date": dr.body.replace(str(d.renewal_date.year), str(d.renewal_date.year + 1), 1),
    }
    for label, body in canaries.items():
        expect(body != dr.body, f"could not plant the {label} canary in the {cid} draft")
        g, disc = recheck_edited(dr, d, a, w.cfg, dr.subject, body, w.names)
        expect(not g.passed, f"a draft with {label} PASSED the guardrail check ({cid})")
        if label == "discount wording":
            expect(disc, "discount wording was blocked but not routed to Maya/Daniel")
    return f"clean {cid} draft passes; discount, wrong price and wrong date are blocked"


@check("Model payloads carry no names, emails or IDs", "critical",
       "Every payload that could go to the model is clean, and a planted email address is caught",
       "Anything sent to the model (Legal rule 5)", "Check draft/redact.py; keep ai.mode: mock until fixed")
def c_redaction(w):
    import json
    from draft.redact import RedactedPayload, RedactionError, assert_clean
    n = 0
    for cid, dr in w.drafts.items():
        if dr.payload_json:
            assert_clean(RedactedPayload(**json.loads(dr.payload_json)), w.idents)
            n += 1
    expect(n > 0, "no payloads to check")
    sample = next(dr for dr in w.drafts.values() if dr.payload_json)
    bad = json.loads(sample.payload_json)
    bad["risk_drivers"] = ["someone@ledgerline-customer.example"]
    try:
        assert_clean(RedactedPayload(**bad), w.idents)
    except RedactionError:
        return f"{n} payloads clean; planted email address caught"
    raise CheckFailed("a payload with an email address in it passed the redaction scan")


@check("Model calls fail closed", "critical",
       "In mock mode, and for real records without Legal approval, nothing can be sent to the model",
       "AI egress (Legal rule 5)", "Check config.yaml ai: and draft/egress.py")
def c_egress(w):
    from draft.egress import live_calls_allowed
    ok, _ = live_calls_allowed({**w.cfg, "ai": {**w.cfg["ai"], "mode": "mock"}})
    expect(not ok, "mock mode would allow a live model call")
    ok, _ = live_calls_allowed({**w.cfg, "ai": {"mode": "live", "data_source": "real_customer_records",
                                                "legal_approval_reference": None}})
    expect(not ok, "real customer records would be sent without a Legal approval reference")
    return "mock blocks all calls; real records blocked without Legal approval"


@check("Only Maya or Daniel can release a discount", "critical",
       "A discount added by an AM waits for Maya Lindqvist or Daniel Banerjee",
       "Review page discount approvals", "Check review_store.py approve / approve_discount")
def c_discount_gate(w):
    from review_store import GateError, ReviewStore
    cid, dr = _a_ready_draft(w)
    with tempfile.TemporaryDirectory() as tmp:  # never touches the real review state
        s = ReviewStore(w.as_of, Path(tmp) / "canary.json")
        dec = s.approve(w, cid, "Self-check (AM)",
                        body=dr.body.replace("Thanks,", "We can do 10% off this year.\n\nThanks,"))
        expect(dec.status == "discount_pending", f"an AM-added discount became '{dec.status}', "
                                                 f"expected 'discount_pending'")
        expect(not s.outbox, "the discounted email reached the outbox before Maya/Daniel approved it")
        try:
            s.approve_discount(w, cid, "Self-check (AM)")
        except GateError:
            return f"discount on {cid} held; a non-approver could not release it"
    raise CheckFailed("someone other than Maya or Daniel released a discount")


@check("Finance change sheet adds up", "warning",
       "seats × unit price × 12 + platform fee equals the ARR on every offer",
       "Finance handoff", "Check handoff/ and rules/engine.py build_offer")
def c_handoff(w):
    bad = []
    for cid, a in w.assessments.items():
        o = a.offer
        if abs(o.seats * o.unit_price * 12 + (o.platform_fee or 0) - o.arr) > 0.5:
            bad.append(f"{cid}: {o.seats}×{o.unit_price}×12+{o.platform_fee} ≠ {o.arr}")
    expect(not bad, "offer ARR doesn't add up: " + "; ".join(bad[:5]))
    return f"{len(w.assessments)} offers add up"


@check("Sending goes to the mock outbox only", "critical",
       "No mail, Stripe or HubSpot client is loaded, and mock drafting never calls the model",
       "Outbox, finance handoff, AI egress", "Find what imported the client or called the model")
def c_no_vendor(w):
    import json
    import sys
    loaded = [m for m in ("smtplib", "stripe", "hubspot", "sendgrid", "boto3") if m in sys.modules]
    expect(not loaded, f"vendor or mail client loaded: {loaded}")

    class Tripwire:  # any use of the model client in mock mode trips this
        def __getattr__(self, name):
            raise CheckFailed(f"mock drafting touched the model client (.{name})")

    from draft.llm import generate
    from draft.redact import RedactedPayload
    dr = next(d for d in w.drafts.values() if d.payload_json)
    mock_cfg = {**w.cfg, "ai": {**w.cfg["ai"], "mode": "mock"}}
    parts, source = generate(RedactedPayload(**json.loads(dr.payload_json)), ["opening", "closing"], "email",
                             mock_cfg, w.idents, client=Tripwire())
    expect(source == "mock", f"mock-mode drafting reported source '{source}'")
    return "no mail, Stripe or HubSpot client loaded; mock drafting never touched the model client"


@check("Every rule gives a one-line reason", "warning",
       "Each rule that fires explains itself, and each person-needed account says why",
       "Account and Review pages", "Check rules/engine.py")
def c_reasons(w):
    for cid, a in w.assessments.items():
        for h in a.hits:
            expect(bool(h.reason) and "\n" not in h.reason, f"{cid} rule {h.code} has no one-line reason")
        if a.next_action.value != "send":
            expect(bool(a.review_reasons) or bool(a.action_reason), f"{cid} needs a person but gives no reason")
    return f"{sum(len(a.hits) for a in w.assessments.values())} rule hits, all with a reason"


# ------------------------------------------------------------------ runner

def run_selfchecks(w, checks: list[Check] | None = None) -> SelfCheckReport:
    results = []
    for c in checks if checks is not None else CHECKS:
        t0 = time.perf_counter()
        try:
            detail = c.fn(w) or "ok"
            passed = True
        except CheckFailed as e:
            passed, detail = False, str(e)
        except Exception as e:  # a crash in the function under test is a failure too
            tb = traceback.extract_tb(e.__traceback__)[-1]
            passed = False
            detail = f"{type(e).__name__}: {e} (at {Path(tb.filename).name}:{tb.lineno})"
        results.append(CheckResult(c.name, c.severity, c.what, passed, detail, c.affects, c.fix,
                                   int((time.perf_counter() - t0) * 1000)))
    return SelfCheckReport(results)
