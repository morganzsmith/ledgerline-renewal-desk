"""Drafting flow: redact -> model (mock or live) -> fill in locally -> guardrail check.

Status of an email draft:
- no_email      hold / finance_first: nothing goes to the customer until a person clears it
- blocked       guardrail failed: goes to the review queue with the failure reasons
- needs_review  a person approves (call account, dispute, data issue, ...)
- ready_to_send no flags and the guardrail passed: one-click approve
"""
from __future__ import annotations

import re
from typing import Literal, Optional

from pydantic import BaseModel, Field

from dossier.model import Dossier
from draft.fill import Facts, Recipient, build_facts, fill, money, pick_recipient
from draft.guardrail import DISCOUNT_PATTERNS, GuardrailResult, check_model_text, run_guardrail
from draft.llm import ModelError, generate, mock_brief, mock_email
from draft.redact import assert_clean, redact
from rules.model import Action, Assessment
from templates import load_templates

APPROVERS_FOR_DISCOUNT = "Maya Lindqvist (COO) or Daniel Banerjee (Head of Customer Success)"


class EmailDraft(BaseModel):
    customer_id: str
    variant: str
    status: Literal["no_email", "blocked", "needs_review", "ready_to_send"]
    to: Optional[Recipient] = None
    subject: str = ""
    body: str = ""
    model_parts: dict[str, str] = Field(default_factory=dict)
    model_source: str = ""
    payload_json: str = ""            # exactly what was (live) or would be (mock) sent to the model
    guardrail: Optional[GuardrailResult] = None
    review_reasons: list[str] = Field(default_factory=list)
    note: str = ""


def _email_risk_codes(a: Assessment) -> list[str]:
    # Data minimisation: only call invitations need any risk context, and only as fixed codes.
    return [h.code for h in a.hits] if a.email_variant == "call_invitation" else []


def compose(variant: str, parts: dict[str, str], facts: Facts) -> tuple[str, str]:
    t = load_templates()[variant]
    body = t["body"]
    for slot, text in parts.items():
        body = body.replace("{{ai:" + slot + "}}", text)
    return fill(t["subject"], facts), fill(body, facts)


def draft_email(d: Dossier, a: Assessment, contacts, cfg: dict, idents: set[str],
                other_names: set[str] = frozenset(), client=None) -> EmailDraft:
    if a.email_variant == "none":
        return EmailDraft(customer_id=d.customer_id, variant="none", status="no_email",
                          review_reasons=a.review_reasons, note=a.action_reason)
    variant = a.email_variant
    to = pick_recipient(contacts, d.customer_id, "call" if variant == "call_invitation" else "email")
    payload = redact(d, variant, seat_change="add" if a.offer.seat_option else "none",
                     risk_drivers=_email_risk_codes(a))
    payload_json = assert_clean(payload, idents)
    slots = load_templates()[variant]["ai_slots"]
    try:
        parts, source = generate(payload, slots, "email", cfg, idents, client=client)
    except ModelError as e:
        parts, source = mock_email(payload, slots), f"template text (model failed: {e})"

    facts = build_facts(d, a, to, cfg)
    subject, body = compose(variant, parts, facts)
    g = run_guardrail(parts, slots, subject, body, facts, other_names)

    reasons = list(a.review_reasons)
    if to.first_name is None:
        reasons.append("No active contact to address")
    if not g.passed:
        reasons.append("Guardrail failure: " + "; ".join(g.failures))
        status = "blocked"
    elif a.next_action != Action.send or reasons:
        status = "needs_review"
    else:
        status = "ready_to_send"
    return EmailDraft(customer_id=d.customer_id, variant=variant, status=status, to=to,
                      subject=subject, body=body, model_parts=parts, model_source=source,
                      payload_json=payload_json, guardrail=g, review_reasons=reasons,
                      note=to.note or "")


def recheck_edited(draft: EmailDraft, d: Dossier, a: Assessment, cfg: dict, subject: str, body: str,
                   other_names: set[str] = frozenset()) -> tuple[GuardrailResult, bool]:
    """A person edited the draft: run the final-draft checks again (Phase 4 review page).
    Returns (result, discount_added). Discount wording added by a person goes to Maya/Daniel."""
    from draft.guardrail import check_final, edit_discount_hits
    facts = build_facts(d, a, draft.to or Recipient(), cfg)
    fails = check_final(subject, body, facts, other_names)
    # Anything the person added that hints at special terms goes to Maya or Daniel (audit Blocker 1).
    for hit in edit_discount_hits(f"{draft.subject}\n{draft.body}", f"{subject}\n{body}", facts):
        fails.append(f"discount language added by a person ({hit})")
    discount = any(f.startswith("discount language") or "below" in f for f in fails)
    return GuardrailResult(passed=not fails, failures=fails), discount


# ------------------------------------------------------------------ call-prep brief

class CallBrief(BaseModel):
    customer_id: str
    title: str
    account_summary: list[str]          # code-built facts (local only)
    ai_summary: str
    risk_drivers: list[str]             # rule reasons (code)
    proposed_offer: list[str]           # code
    likely_objections: list[str]
    questions_to_ask: list[str]
    what_not_to_offer: list[str]        # fixed, code
    finance_notes: list[str] = Field(default_factory=list)
    model_source: str = ""
    payload_json: str = ""
    guardrail: Optional[GuardrailResult] = None

    def markdown(self) -> str:
        def bullets(xs):
            return "\n".join(f"- {x}" for x in xs) or "- none"
        g = self.guardrail
        check = "passed" if g and g.passed else "FAILED: " + "; ".join(g.failures if g else [])
        return (f"# Call prep brief: {self.title}\n\n"
                f"_The tool books nothing. Book the call by hand from your own calendar._\n\n"
                f"## Account summary\n{bullets(self.account_summary)}\n\n{self.ai_summary}\n\n"
                f"## Risk drivers\n{bullets(self.risk_drivers)}\n\n"
                f"## Proposed offer\n{bullets(self.proposed_offer)}\n\n"
                f"## Likely objections\n{bullets(self.likely_objections)}\n\n"
                f"## Questions to ask\n{bullets(self.questions_to_ask)}\n\n"
                f"## What not to offer\n{bullets(self.what_not_to_offer)}\n\n"
                + (f"## Finance notes\n{bullets(self.finance_notes)}\n\n" if self.finance_notes else "")
                + f"_Prose source: {self.model_source}. Guardrail check: {check}._\n")


def needs_brief(a: Assessment) -> bool:
    return a.next_action in (Action.call_review, Action.hold) or any(
        h.code == "call_account" for h in a.hits)


def _pct(x):
    return "n/a" if x is None else f"{x:+.0%}"


def draft_brief(d: Dossier, a: Assessment, cfg: dict, idents: set[str], client=None) -> CallBrief:
    o, u = a.offer, d.usage
    payload = redact(d, "call_brief", seat_change="add" if o.seat_option else "none",
                     risk_drivers=[h.code for h in a.hits])
    payload_json = assert_clean(payload, idents)
    try:
        parts, source = generate(payload, ["summary", "likely_objections", "questions_to_ask"], "brief",
                                 cfg, idents, client=client)
    except ModelError as e:
        parts, source = mock_brief(payload), f"template text (model failed: {e})"

    flat = {"summary": parts["summary"], "likely_objections": " ".join(parts["likely_objections"]),
            "questions_to_ask": " ".join(parts["questions_to_ask"])}
    fails = check_model_text(flat, flat.keys(), kind="brief", plan=d.plan)
    for k, v in flat.items():
        for name, pat in DISCOUNT_PATTERNS.items():
            if re.search(pat, v, re.IGNORECASE):
                fails.append(f"discount language ({name}) in model text '{k}'")

    fee = f" + {money(o.platform_fee)} platform fee" if o.platform_fee else ""
    summary = [
        f"{d.name} ({d.customer_id}), AM {d.account_manager}. Renews {d.renewal_date} "
        f"({d.days_to_renewal} days). Why a call: {', '.join(d.call_reasons) or a.action_reason}",
        f"{d.plan}, {d.seats} seats at {money(d.price.effective_per_seat)}/seat/month{fee} = "
        f"{money(d.arr)}/yr; ARR rank {d.arr_rank}; billed {d.billing_frequency} by {d.payment_method}",
        f"Seat use {u.active_users}/{u.seats_licensed} ({(u.seat_utilisation or 0):.0%}); active users "
        f"3m {_pct(u.active_users_change_3m)}, 6m {_pct(u.active_users_change_6m)}; logins 3m "
        f"{_pct(u.logins_change_3m)}" if u.months_available else "No usage data",
        f"NPS {d.nps_latest:g} ({d.nps_latest_survey}), previous {format(d.nps_previous, 'g') if d.nps_previous is not None else 'n/a'}"
        if d.nps_latest is not None else "No NPS response",
        f"Last renewal: {d.contract.change_type_raw}; prior ARR "
        f"{money(d.contract.prior_arr) if d.contract.prior_arr else 'n/a'}; price "
        f"{money(d.contract.prior_price_per_seat) if d.contract.prior_price_per_seat else 'n/a'} -> "
        f"{money(d.price_per_seat)}; seats change {d.contract.seats_change:+d}",
        f"Open tickets {d.open_tickets} {d.open_tickets_by_priority or ''}; risk score {a.risk_score} ({a.risk_band})",
        f"Renewal opportunity {d.renewal_opportunity_id or 'none'} ({d.renewal_opportunity_stage or 'n/a'})",
    ]
    offer = [f"Renew {o.plan}, {o.seats} seats at {money(o.unit_price)}/seat/month{fee}: "
             f"{money(o.arr)}/yr from {o.effective_date} (2025 list price"
             f"{', moving up from ' + money(d.price.effective_per_seat) if o.price_change != 'none' else ''})"]
    if o.seat_option:
        offer.append(f"Option: {o.seat_option.seats} seats = {money(o.seat_option.arr)}/yr ({o.seat_option.reason})")
    if a.right_size_option:
        rs = a.right_size_option
        offer.append(f"Right-size option, your call (not in any email): {rs.seats} seats = "
                     f"{money(rs.arr)}/yr, same per-seat price. {rs.reason}")
    not_offer = [
        f"No discount of any kind, and no price below the {o.plan} list price of "
        f"{money(o.list_price)}/seat/month. If the customer asks, don't promise anything: take it to "
        f"{APPROVERS_FOR_DISCOUNT}.",
        "No multi-year discount: none exist.",
        "No credits, waived fees, free months or price locks.",
        "No plan change priced off-list: quote list price for any plan.",
    ]
    if d.overdue or d.dispute:
        not_offer.append("Don't negotiate the overdue or disputed invoice on this call: finance and "
                         "the dispute owner handle it (collections policy).")
    return CallBrief(
        customer_id=d.customer_id, title=f"{d.name} ({d.plan}, renews {d.renewal_date})",
        account_summary=summary, ai_summary=parts["summary"],
        risk_drivers=[h.reason for h in a.hits if h.points or h.action] or ["No risk drivers fired"],
        proposed_offer=offer, likely_objections=parts["likely_objections"],
        questions_to_ask=parts["questions_to_ask"], what_not_to_offer=not_offer,
        finance_notes=a.finance_notes, model_source=source, payload_json=payload_json,
        guardrail=GuardrailResult(passed=not fails, failures=fails),
    )
