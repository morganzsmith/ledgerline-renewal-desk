"""Model client: the ONLY module allowed to open a network connection (enforced by a test).

`generate()` returns prose for the template's {{ai:...}} slots.
- mock mode (default): canned, realistic prose chosen from the payload's bands. No network.
- live mode: passes the egress gate (draft/egress.py), which re-checks the payload, then calls
  Claude with structured output so the reply is JSON with exactly the slots asked for.
Nothing in this file sees a name, ID, number or ticket text: only `RedactedPayload`.
"""
from __future__ import annotations

import json
from typing import Literal

from draft.egress import prepare_outbound
from draft.redact import RedactedPayload

SYSTEM_PROMPT = """You write short passages for renewal emails and call-prep briefs at Ledgerline, \
a billing and invoicing product for professional-services firms. An account manager reviews or \
sends what you write.

You receive a JSON payload of categories about one customer account (plan, billing frequency, how \
close the renewal is, seat-use band, usage trend, NPS band, risk codes). You never see names, \
numbers or dates, and you must not write any: no digits, no currency, no percentages, no dates, \
and no numbers, amounts or months written as words either ("twenty", "ninth", "half", "March"). \
Where a passage needs the customer's first name, company, plan, renewal date or the account \
manager's name, write exactly one of these placeholders: {{first_name}} {{company}} {{plan}} \
{{renewal_date}} {{account_manager}}. Code fills them in later. Prices, seat counts and totals are \
written by the template, not by you.

Rules:
- Never offer, suggest or hint at a discount, reduced price, credit, waiver, free period, price \
lock, multi-year deal or special terms. Prices are fixed list prices. In email passages, don't \
mention money at all (price, cost, free, credit, quote): the template states every term.
- Name only the customer's own plan, and only through {{plan}}.
- Never threaten suspension, collections or legal action.
- Don't promise features, dates or outcomes. Don't mention the customer's support tickets, \
payments, invoices or survey answers unless the slot instructions ask for it.
- Plain, warm, specific to the categories given. No hype, no exclamation marks. British or \
American spelling both fine.
- Each email slot is one to three sentences. Return only the JSON asked for."""

EMAIL_SLOT_GUIDE = {
    "opening": "A one or two sentence greeting that fits the account (e.g. thanks for the year).",
    "value_note": "One to three sentences on getting value from the plan, suited to the seat-use band "
                  "and usage trend. If seat use is low, offer a short session to help more of the team "
                  "get set up; do not suggest cutting seats.",
    "closing": "One sentence inviting questions by reply.",
    "call_reason": "One or two sentences on what the call is for, suited to the risk codes, without "
                   "revealing internal risk scoring or naming specific problems.",
}
BRIEF_SLOT_GUIDE = {
    "summary": "Two or three sentences for the account manager summarising the account's situation "
               "from the categories and risk codes. Internal: may mention risk codes in plain words.",
    "likely_objections": "Up to four objections the customer may raise, each one sentence.",
    "questions_to_ask": "Up to five open questions the account manager could ask on the call.",
}


class ModelError(RuntimeError):
    pass


def _schema(slots: list[str], kind: Literal["email", "brief"]) -> dict:
    props = {}
    for s in slots:
        if kind == "brief" and s in ("likely_objections", "questions_to_ask"):
            props[s] = {"type": "array", "items": {"type": "string"}}
        else:
            props[s] = {"type": "string"}
    return {"type": "object", "properties": props, "required": list(slots), "additionalProperties": False}


def _user_message(payload_json: str, slots: list[str], kind: str) -> str:
    guide = EMAIL_SLOT_GUIDE if kind == "email" else BRIEF_SLOT_GUIDE
    lines = "\n".join(f"- {s}: {guide[s]}" for s in slots)
    return f"Account payload:\n{payload_json}\n\nWrite these {kind} slots:\n{lines}"


def generate(payload: RedactedPayload, slots: list[str], kind: Literal["email", "brief"], cfg: dict,
             known_identifiers: set[str], client=None) -> tuple[dict, str]:
    """Return (slot -> text, source) where source is 'mock' or 'live:<model>'."""
    if cfg.get("ai", {}).get("mode") != "live":
        return (mock_email(payload, slots) if kind == "email" else mock_brief(payload)), "mock"
    payload_json = prepare_outbound(payload, cfg, known_identifiers)  # raises EgressBlocked
    return _call_live(payload_json, slots, kind, cfg, client), f"live:{cfg['model']['name']}"


def _call_live(payload_json: str, slots: list[str], kind: str, cfg: dict, client=None) -> dict:
    import anthropic  # imported here so mock mode never needs the SDK or a key

    if client is None:
        from dotenv import load_dotenv  # key may live in .env (gitignored), per the spec
        from settings import ROOT
        load_dotenv(ROOT / ".env")
        client = anthropic.Anthropic()
    m = cfg["model"]
    kwargs = dict(
        model=m["name"], max_tokens=m["max_tokens"], system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": _user_message(payload_json, slots, kind)}],
        output_config={"effort": m.get("effort", "low"),
                       "format": {"type": "json_schema", "schema": _schema(slots, kind)}},
    )
    try:
        if m.get("server_side_fallback", True):
            resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"],
                                               fallbacks="default", **kwargs)
        else:
            resp = client.messages.create(**kwargs)
    except anthropic.APIStatusError as e:
        raise ModelError(f"API error {e.status_code}: request id {getattr(e, 'request_id', None)}") from e
    except anthropic.APIConnectionError as e:
        raise ModelError("could not reach the API") from e
    if resp.stop_reason == "refusal":
        raise ModelError("model declined the request")
    if resp.stop_reason == "max_tokens":
        raise ModelError("model reply was cut off")
    text = next((b.text for b in resp.content if b.type == "text"), None)
    if text is None:
        raise ModelError("model returned no text")
    return json.loads(text)


# ------------------------------------------------------------------ mock mode (no network)

def mock_email(p: RedactedPayload, slots: list[str]) -> dict:
    opening = {
        "under_30_days": "Hi again from the Ledgerline team. With your renewal coming up shortly, "
                         "here's a quick summary so there are no surprises.",
        "30_to_60_days": "I hope things are going well at {{company}}. Your renewal is coming up, so "
                         "I wanted to share the details in good time.",
        "60_to_90_days": "I hope the year has been a good one for {{company}}. Your renewal is a little "
                         "way off, but I like to share the details early so there's plenty of time to plan.",
    }[p.renewal_timing]
    if p.nps == "promoter":
        opening = ("Thank you for being such a good partner to work with this year. "
                   + opening.split(". ", 1)[-1])
    value = {
        "low": "If some of your team haven't fully got going on {{plan}} yet, I'd be happy to run a short "
               "setup session so more people get the benefit before renewal.",
        "medium": "If there's a part of {{plan}} you'd like to get more out of, such as scheduled reports "
                  "or approval rules, I'm happy to walk your team through it.",
        "high": "It's great to see your team using {{plan}} so actively.",
        "unknown": "If there's anything about {{plan}} you'd like a hand with, I'm happy to help.",
    }[p.seat_utilisation.value]
    if p.plan == "Core" and p.seat_utilisation.value == "medium":
        value = ("If there's a part of {{plan}} you'd like to get more out of, such as the client portal "
                 "or your accounting integration, I'm happy to walk your team through it.")
    if p.usage_trend.value == "falling" and p.seat_utilisation.value != "low":
        value += " I'm also glad to check in with anyone who hasn't logged in recently."
    out = {
        "opening": opening,
        "value_note": value,
        "closing": "Any questions at all, just reply to this email and I'll come back to you.",
        "call_reason": ("I'd like to hear how {{plan}} is working for your team, what's changed for you "
                        "this year, and make sure your renewal fits what you need next."
                        if not set(p.risk_drivers) & {"very_low_seat_use", "low_seat_use", "usage_falling"}
                        else "I'd like to understand how your team is using {{plan}} today and make sure "
                             "your setup and renewal fit the way you work now."),
    }
    return {s: out[s] for s in slots}


OBJECTIONS = {
    "price_rise_and_unhappy": "Our price went up last year and we're not sure we're getting more for it.",
    "very_low_seat_use": "We're paying for far more seats than people actually use.",
    "low_seat_use": "Not everyone we pay for is using it.",
    "usage_falling": "The team has drifted back to spreadsheets for some of the work.",
    "logins_falling": "People aren't logging in as often as they used to.",
    "nps_detractor": "Support and the product haven't met our expectations this year.",
    "nps_falling": "Things felt better a few months ago than they do now.",
    "billing_dispute_recent": "We had a billing problem recently and want to be sure it won't happen again.",
    "billing_dispute_open": "We still have an unresolved billing issue with you.",
    "overdue_invoice": "We have questions about an invoice before we pay it.",
    "competitor_mention": "We've been looking at other tools.",
    "last_renewal_seat_cut": "We cut seats last time and may need to again.",
    "uplift_to_2025_list": "Why is our per-seat price going up?",
    "open_escalation": "We have a serious open complaint that needs resolving first.",
}
QUESTIONS = {
    "late_payment_history": "Who should the renewal invoice go to, and is the payment method on file still right?",
    "very_low_seat_use": "Who on the team uses Ledgerline every week, and who hasn't started yet?",
    "low_seat_use": "Which parts of your billing still happen outside Ledgerline?",
    "usage_falling": "What has changed in how your team bills clients over the last few months?",
    "price_rise_and_unhappy": "What would make the renewal feel like good value to you?",
    "nps_detractor": "What is the one thing we could fix that would make the biggest difference?",
    "nps_falling": "What has changed for you since earlier in the year?",
    "billing_dispute_recent": "Is the billing issue you raised fully resolved from your side?",
    "competitor_mention": "What are you comparing us against, and what matters most in that choice?",
    "high_seat_use": "Are you expecting the team to grow this year?",
    "call_account": "Who else should be involved in the renewal decision?",
}


def mock_brief(p: RedactedPayload) -> dict:
    codes = p.risk_drivers
    worry = [c for c in codes if c in OBJECTIONS]
    # No numbers in words either (guardrail): the brief's facts table gives the exact date and days.
    when = {"under_30_days": "within the month", "30_to_60_days": "next month",
            "60_to_90_days": "in a couple of months"}[p.renewal_timing]
    nps = "not recorded" if p.nps == "none" else f"{p.nps} ({p.nps_trend.value})"
    summary = (f"{p.plan} account billed {p.billing_frequency}, renewing {when}. Seat use is "
               f"{p.seat_utilisation.value} and usage is {p.usage_trend.value}; NPS is {nps}.")
    if worry:
        summary += " Main risks: " + ", ".join(c.replace("_", " ") for c in worry[:3]) + "."
    else:
        summary += " No strong risk signals; use the call to confirm needs and growth plans."
    objections = [OBJECTIONS[c] for c in worry][:4] or ["We'd like to understand what changes at renewal."]
    questions = [QUESTIONS[c] for c in codes if c in QUESTIONS][:4]
    questions.append("What does a successful next year with Ledgerline look like for you?")
    return {"summary": summary, "likely_objections": objections, "questions_to_ask": questions[:5]}
