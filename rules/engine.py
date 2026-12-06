"""Transparent renewal rules. Each rule returns at most one RuleHit with a one-line reason.

Order of next actions, most restrictive first (the most restrictive one wins; every reason is kept):
    hold  >  finance_first  >  call_review  >  review  >  send
No rule can lower a price: the offer always uses max(current per-seat price, 2025 list), and the
Offer type itself refuses a unit price below list.
"""
from __future__ import annotations

import math
from typing import Callable, Optional

from dossier.model import Dossier
from dossier.pricing import list_arr
from rules.model import Action, Assessment, Offer, RuleHit, SeatOption
from settings import load_config

Rule = Callable[[Dossier, dict], Optional[RuleHit]]


def _pct(x: float) -> str:
    return f"{x:+.0%}"


# ---------------------------------------------------------------- hard gates (who must look)

def r_escalation(d, c):
    if d.escalation:
        why = ", ".join(sorted({r for t in d.escalation_tickets for r in t.reasons}))
        return RuleHit(code="open_escalation", points=c["points"]["escalation"], action=Action.hold,
                       reason=f"Open escalation ({why}): hold the renewal, AM handles it",
                       review_reason="Open escalation")


def r_dispute(d, c):
    """Open dispute -> hold. Dispute solved within the lookback -> a person reviews, with a warning.
    (Decided after Phase 2: all 6 disputes in the live window were already solved.)"""
    if not d.dispute:
        return None
    open_t = [t for t in d.dispute_tickets if t.open_at_as_of]
    kinds = ", ".join(sorted({r for t in d.dispute_tickets for r in t.reasons}))
    if open_t:
        return RuleHit(code="billing_dispute_open", points=c["points"]["dispute"], action=Action.hold,
                       reason=f"{len(open_t)} open billing dispute ticket(s) ({kinds}): hold, AM handles it",
                       review_reason="Open billing dispute")
    last = max(t.created for t in d.dispute_tickets)
    return RuleHit(code="billing_dispute_recent", points=c["points"]["dispute"], action=Action.review,
                   reason=f"Billing dispute solved recently (latest raised {last}; {kinds}): "
                          f"AM should know before reaching out",
                   review_reason="Recent billing dispute (solved)")


def r_disputed_overdue(d, c):
    """Collections policy: do not chase an invoice the customer has disputed. If every overdue
    invoice is named in a dispute ticket, the AM handles it, not finance."""
    od = d.overdue_invoices
    if od and all(i.disputed_in_ticket for i in od):
        ids = ", ".join(f"{i.invoice_id} (ticket {i.disputed_in_ticket})" for i in od)
        return RuleHit(code="overdue_invoice_disputed", action=Action.hold,
                       reason=f"Overdue invoice is disputed: {ids}. Do not chase; AM resolves the dispute first",
                       review_reason="Overdue invoice is disputed")


def r_overdue(d, c):
    if d.overdue:
        if all(i.disputed_in_ticket for i in d.overdue_invoices):
            return RuleHit(code="overdue_invoice", points=c["points"]["overdue"],
                           reason=f"{len(d.overdue_invoices)} invoice(s) overdue, ${d.overdue_amount:,.0f} "
                                  f"(disputed: see hold)")
        oldest = max(i.days_past_due for i in d.overdue_invoices)
        return RuleHit(code="overdue_invoice", points=c["points"]["overdue"], action=Action.finance_first,
                       reason=f"{len(d.overdue_invoices)} invoice(s) overdue, ${d.overdue_amount:,.0f}, "
                              f"oldest {oldest} days past due: finance contacts first, hold the offer",
                       review_reason=f"Invoice more than {c['overdue_days']} days overdue")


def r_call_account(d, c):
    if d.call_account:
        return RuleHit(code="call_account", action=Action.call_review,
                       reason="Call account: " + "; ".join(d.call_reasons) + ". Prepare a call brief; AM books the call",
                       review_reason="Call account (" + "; ".join(d.call_reasons) + ")")


def r_custom_price(d, c):
    if d.price.price_table == "custom":
        return RuleHit(code="custom_price", action=Action.review,
                       reason=f"Effective price ${d.price.effective_per_seat}/seat fits neither price table (custom deal)",
                       review_reason="Custom price")


def r_data_issue(d, c):
    if d.data_issues:
        return RuleHit(code="data_issue", action=Action.review,
                       reason="Data needs a person: " + "; ".join(d.data_issues),
                       review_reason="Data issue: " + "; ".join(d.data_issues))


# ---------------------------------------------------------------- risk signals

def r_seat_use(d, c):
    u = d.usage.seat_utilisation
    if u is None:
        return None
    if u < c["seat_use_very_low"]:
        return RuleHit(code="very_low_seat_use", points=c["points"]["seat_use_low"] + c["points"]["seat_use_very_low"],
                       reason=f"Seat use {u:.0%} ({d.usage.active_users}/{d.usage.seats_licensed}): high seat-cut risk; offer to right-size")
    if u < c["seat_use_low"]:
        return RuleHit(code="low_seat_use", points=c["points"]["seat_use_low"],
                       reason=f"Seat use {u:.0%} ({d.usage.active_users}/{d.usage.seats_licensed}): seat-cut risk; offer to right-size")
    if u > c["seat_use_high"]:
        return RuleHit(code="high_seat_use",
                       reason=f"Seat use {u:.0%} ({d.usage.active_users}/{d.usage.seats_licensed}): propose adding seats")


def r_usage_falling(d, c):
    x = d.usage.active_users_change_3m
    if x is not None and x <= c["usage_falling"]:
        return RuleHit(code="usage_falling", points=c["points"]["usage_falling"],
                       reason=f"Active users {_pct(x)} over 3 months")


def r_logins_falling(d, c):
    x = d.usage.logins_change_3m
    if x is not None and x <= c["logins_falling"]:
        return RuleHit(code="logins_falling", points=c["points"]["logins_falling"],
                       reason=f"Logins {_pct(x)} over 3 months")


def _unhappy(d, c) -> Optional[str]:
    if d.nps_latest is not None and d.nps_latest <= c["nps_detractor_max"]:
        return f"NPS {d.nps_latest:g} (detractor)"
    if d.nps_change is not None and d.nps_change <= c["nps_drop"]:
        return f"NPS fell {d.nps_previous:g} to {d.nps_latest:g}"
    return None


def r_nps(d, c):
    if d.nps_latest is None:
        return None
    if d.nps_latest <= c["nps_detractor_max"]:
        return RuleHit(code="nps_detractor", points=c["points"]["nps_detractor"],
                       reason=f"Latest NPS {d.nps_latest:g} ({d.nps_latest_survey}): detractor")
    if d.nps_latest <= c["nps_passive_max"]:
        return RuleHit(code="nps_passive", points=c["points"]["nps_passive"],
                       reason=f"Latest NPS {d.nps_latest:g} ({d.nps_latest_survey}): passive")


def r_nps_falling(d, c):
    if d.nps_change is not None and d.nps_change <= c["nps_drop"]:
        return RuleHit(code="nps_falling", points=c["points"]["nps_falling"],
                       reason=f"NPS fell from {d.nps_previous:g} to {d.nps_latest:g}")


def r_price_rise_unhappy(d, c):
    """CLAUDE.md: price rise last time + falling/low NPS -> high risk; call before email."""
    why = _unhappy(d, c)
    if d.contract.price_rise and why:
        return RuleHit(code="price_rise_and_unhappy", points=c["points"]["price_rise_and_unhappy"],
                       action=Action.call_review,
                       reason=f"Price rose at last renewal (${d.contract.prior_price_per_seat:g} to "
                              f"${d.price_per_seat:g}) and {why}: call before email",
                       review_reason="Price rise last time and unhappy (call before email)")


def r_last_seat_cut(d, c):
    if d.contract.seat_cut:
        return RuleHit(code="last_renewal_seat_cut", points=c["points"]["last_renewal_seat_cut"],
                       reason=f"Cut {-d.contract.seats_change} seats at last renewal")


def r_competitor(d, c):
    if d.competitor_mentions:
        return RuleHit(code="competitor_mention", points=c["points"]["competitor_mention"],
                       reason="Competitor mentioned: " + ", ".join(d.competitor_mentions))


def r_written_off(d, c):
    if d.written_off_last_12m > 0:
        return RuleHit(code="written_off_12m", points=c["points"]["written_off_12m"],
                       reason=f"${d.written_off_last_12m:,.0f} written off in the last 12 months")


def r_late_payment_history(d, c):
    """Backtest (Phase 5): the strongest predictor of late payment after renewal. Adds risk and a finance
    note only; it does NOT change the next action, so the email can still go out on one click."""
    if d.late_payments_last_12m:
        return RuleHit(code="late_payment_history", points=c["points"]["late_payment_history"],
                       reason=f"{d.late_payments_last_12m} invoice(s) paid more than {c['overdue_days']} days "
                              f"late in the last 12 months")


def r_open_tickets(d, c):
    n = d.open_tickets_by_priority.get("urgent", 0) + d.open_tickets_by_priority.get("high", 0)
    if n:
        return RuleHit(code="urgent_or_high_open_ticket", points=c["points"]["urgent_or_high_open_ticket"],
                       reason=f"{n} urgent/high ticket(s) open, oldest {d.oldest_open_ticket_days} days")


# ---------------------------------------------------------------- informational

def r_uplift(d, c):
    if d.price.uplift_due:
        return RuleHit(code="uplift_to_2025_list",
                       reason=f"On 2024 price ${d.price.effective_per_seat:g}: moves to 2025 list "
                              f"${d.price.list_2025:g} at renewal (no discount to soften it)")


def r_unmatched(d, c):
    if d.unmatched_payments:
        ids = ", ".join(f"{u.invoice_id} via {u.payment_id}" for u in d.unmatched_payments)
        return RuleHit(code="paid_but_unmatched",
                       reason=f"Payment received but not applied ({ids}): not overdue; finance to match")


RULES: list[Rule] = [
    r_escalation, r_dispute, r_disputed_overdue, r_overdue, r_call_account, r_custom_price, r_data_issue,
    r_seat_use, r_usage_falling, r_logins_falling, r_nps, r_nps_falling, r_price_rise_unhappy,
    r_last_seat_cut, r_competitor, r_written_off, r_late_payment_history, r_open_tickets, r_uplift, r_unmatched,
]


# ---------------------------------------------------------------- offer

def build_offer(d: Dossier, cfg: dict, hits: list[RuleHit]) -> Offer:
    pricing, rc = cfg["pricing"], cfg["rules"]
    list_price = float(pricing["list_2025"][d.plan])
    # Never lower: keep a price above list, raise one below list to list.
    unit = max(float(d.price.effective_per_seat), list_price)
    fee = float(pricing["platform_fee"].get(d.plan, 0))
    codes = {h.code for h in hits}

    option = None
    if "high_seat_use" in codes:
        add = max(1, math.ceil(d.seats * rc["seat_add_headroom"]))
        option = SeatOption(direction="add", seats=d.seats + add,
                            arr=round((d.seats + add) * unit * 12 + fee, 2),
                            reason=f"Seat use above {rc['seat_use_high']:.0%}: add {add} seat(s) of headroom")
    elif codes & {"low_seat_use", "very_low_seat_use"} and d.usage.active_users is not None:
        target = max(math.ceil(d.usage.active_users / rc["right_size_target_use"]),
                     pricing["min_seats"][d.plan])
        if target < d.seats:
            option = SeatOption(direction="reduce", seats=target,
                                arr=round(target * unit * 12 + fee, 2),
                                reason=f"Right-size to {target} seats ({rc['right_size_target_use']:.0%} use "
                                       f"of {d.usage.active_users} active users, plan minimum "
                                       f"{pricing['min_seats'][d.plan]})")
    return Offer(
        plan=d.plan, seats=d.seats, unit_price=unit, platform_fee=fee,
        arr=round(d.seats * unit * 12 + fee, 2), list_price=list_price,
        price_change="uplift_to_2025_list" if unit > d.price.effective_per_seat else "none",
        seat_option=option, effective_date=d.renewal_date.isoformat(),
    )


# ---------------------------------------------------------------- assess

def assess(d: Dossier, cfg: dict | None = None) -> Assessment:
    cfg = cfg or load_config()
    rc = {**cfg["rules"], "overdue_days": cfg["overdue_days"]}
    hits = [h for rule in RULES if (h := rule(d, rc)) is not None]
    offer = build_offer(d, cfg, hits)

    review = [h.review_reason for h in hits if h.review_reason]
    right_size = None
    if offer.seat_option and offer.seat_option.direction == "reduce":
        right_size = offer.seat_option
        if not rc["right_size_in_email"]:
            offer = offer.model_copy(update={"seat_option": None})
        else:
            review.append("Right-size offer lowers ARR")

    gating = [h for h in hits if h.action is not None]
    if gating:
        top = min(gating, key=lambda h: h.action.rank)
        action, why = top.action, top.reason
    elif review:
        action, why = Action.review, review[0]
    else:
        action, why = Action.send, "No flags: ready to send (one-click approve)"
    if action == Action.send and review:  # belt and braces: any review reason means a person
        action = Action.review

    score = min(100, sum(h.points for h in hits))
    band = "high" if score >= rc["risk_band_high"] else "medium" if score >= rc["risk_band_medium"] else "low"

    if action in (Action.hold, Action.finance_first):
        variant = "none"                 # no customer email until a person clears it
    elif action == Action.call_review:
        variant = "call_invitation"
    elif offer.price_change != "none":
        variant = "price_uplift"
    elif offer.seat_option:
        variant = "seat_change"
    else:
        variant = "standard"

    notes = [h.reason for h in hits if h.code in ("paid_but_unmatched", "overdue_invoice")]
    if any(h.code == "late_payment_history" for h in hits):
        notes.append("History of late payment: confirm the billing contact and payment method before the "
                     "renewal invoice goes out")
    if action == Action.finance_first and d.dispute:  # finance must know before contacting them
        notes.append("Warning: customer raised a billing dispute recently. Tell the AM before contacting "
                     "(collections policy)")
    return Assessment(
        customer_id=d.customer_id, risk_score=score, risk_band=band,
        drivers=[h for h in hits if h.points], hits=hits, offer=offer,
        next_action=action, action_reason=why, review_reasons=review,
        email_variant=variant, finance_notes=notes, right_size_option=right_size,
    )


def assess_all(dossiers: list[Dossier], cfg: dict | None = None) -> list[Assessment]:
    cfg = cfg or load_config()
    return [assess(d, cfg) for d in dossiers]
