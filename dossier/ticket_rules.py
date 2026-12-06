"""Local, rule-based reading of ticket text. Ticket text never leaves this machine.

Built by reading all 185 'Billing' tickets (Phase 1, see LOG.md). Many Billing tickets are
customers asking how to bill *their own clients* (VAT, voids, credit notes), which is not a
dispute with Ledgerline. So a dispute needs disagreement with a charge made TO THEM.
"""
from __future__ import annotations

import re

# Disagreement with an amount, seats, plan or charge billed to the customer.
DISPUTE_PATTERNS: dict[str, str] = {
    "double_charge": r"double[- ]charg|duplicate charge|charged twice|billed (us )?twice|being billed twice|refund the duplicate|refund request, duplicate",
    "chargeback": r"chargeback|disputing charges with my bank",
    "refuse_to_pay": r"(won'?t|will not|wont) (be )?pay|won'?t pay an invoice",
    "should_not_be_charged": r"should not be (there|on|charged)|shouldn'?t be (there|on|charged)|still being charged|here it is again on inv",
    "waiver_not_honoured": r"(was|were|be) (meant to be |supposed to be )?waived|waived in writing|fee would be waived",
    "promised_price_missing": r"discount (was )?(missing|not applied)|wasn'?t applied to|don'?t think it was applied|no sign of it on inv|offered us \d+% off",
    "wrong_seat_count": r"charged for \d+ users|billed .{0,30}\d+ seats against|being billed twice|charged for an extra seat|charged for seats for users",
    "wrong_amount_to_us": r"doesn'?t match our plan price|(renewed|charged) at (a )?(much )?higher|\d+% more without warning|what accounts for the extra|more than (we )?expected|nickel-and-dim",
    "plan_billing_wrong": r"(full|12-month) .{0,30}renewal after|billed annual renewal after|is for the full month at|we downgraded .{0,40}(invoice|charge)|downgraded .{0,30}where'?s my credit",
    "refund_demand": r"please refund|refund the (partial|unused)|credited please|credit the difference|i'?d like it credited|duplicate refund was approved but",
    "renewal_price_objection": r"renewal quote prices|legacy pricing|prorated seat charge uses the current list price",
    "unexpected_extra_charge": r"partial charge looks closer|came to more than|already paid for this month|two charges, one monthly and one annual|confirmed the cancell",
}
# Phrases that cancel a hit: they're about the customer's clients, or explicitly not a dispute.
DISPUTE_EXCLUDE = (r"not disputing it|we were refunded|refunds? for the double charges"
                   r"|\bclients?'?s? (was|were|paid|disputed|says|accidentally|asked|wants|been|being)"
                   r"|refunding a client|our client|affected clients")

# Open-escalation triggers (SLA policy: legal action, regulator, chargeback, cancellation go to
# the Head of Support) plus explicit 'escalat'. Priority 'urgent' also counts. Only while open.
ESCALATION_PATTERNS: dict[str, str] = {
    "legal": r"legal action|letter before action|solicitor|lawyer|litigation|court",
    "regulator": r"regulator|consumer affairs|ombudsman|data protection authority",
    "chargeback": r"chargeback",
    "cancellation": r"cancel (the|our) account|terminat|notice of termination|do not renew|not to continue|moving off|winding down|signed with another vendor|close our account",
    "escalation_word": r"escalat",
}

UNNAMED_COMPETITOR = r"signed with another vendor|switching to another|moving to another (tool|vendor|provider)|signed with a competitor"


def _hits(text: str, patterns: dict[str, str]) -> list[str]:
    return [name for name, pat in patterns.items() if re.search(pat, text, re.IGNORECASE)]


def dispute_reasons(subject: str, body: str) -> list[str]:
    text = f"{subject or ''}\n{body or ''}"
    hits = _hits(text, DISPUTE_PATTERNS)
    if hits and re.search(DISPUTE_EXCLUDE, text, re.IGNORECASE) and not set(hits) & {"chargeback", "refuse_to_pay"}:
        return []
    return hits


def escalation_reasons(subject: str, body: str, priority: str) -> list[str]:
    hits = _hits(f"{subject or ''}\n{body or ''}", ESCALATION_PATTERNS)
    if str(priority).lower() == "urgent":
        hits.append("priority_urgent")
    return hits


def competitor_mentions(text: str, competitors: list[str]) -> list[str]:
    found = [c for c in competitors if re.search(rf"\b{re.escape(c)}\b", text or "", re.IGNORECASE)]
    if not found and re.search(UNNAMED_COMPETITOR, text or "", re.IGNORECASE):
        found.append("unnamed competitor")
    return found


def is_dispute_scope(category) -> bool:
    """Billing (any case) plus uncategorised tickets: decision logged after Phase 0."""
    return not isinstance(category, str) or category.strip().lower() == "billing"
