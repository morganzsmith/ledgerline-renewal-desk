"""Rules: never below list, gates route to a person, thresholds come from config."""
import copy

import pytest

from dossier import build_dossiers
from rules import Action, assess, assess_all
from rules.model import Offer


@pytest.fixture(scope="module")
def live_a(live, cfg):
    return {a.customer_id: a for a in assess_all(list(live.values()), cfg)}


@pytest.fixture(scope="module")
def hist_a(dr, cfg):
    ds = build_dossiers("2024-11-01", dr, cfg) + build_dossiers("2025-10-01", dr, cfg)
    return ds, assess_all(ds, cfg)


def test_offer_type_refuses_price_below_list():
    with pytest.raises(ValueError, match="below list"):
        Offer(plan="Growth", seats=10, unit_price=60, platform_fee=0, arr=7200, list_price=68,
              price_change="none", effective_date="2027-01-01")


def test_offer_type_refuses_inconsistent_arr():
    with pytest.raises(ValueError, match="ARR"):
        Offer(plan="Growth", seats=10, unit_price=68, platform_fee=0, arr=8000, list_price=68,
              price_change="none", effective_date="2027-01-01")


def test_no_offer_below_list_live_or_historical(live_a, hist_a, cfg):
    for a in list(live_a.values()) + hist_a[1]:
        lp = cfg["pricing"]["list_2025"][a.offer.plan]
        assert a.offer.unit_price >= lp
        if a.offer.seat_option:
            assert a.offer.seat_option.seats >= cfg["pricing"]["min_seats"][a.offer.plan] or \
                a.offer.seat_option.direction == "add"


def test_2024_price_moves_to_list(hist_a, cfg):
    ds, aa = hist_a
    up = [(d, a) for d, a in zip(ds, aa) if d.price.uplift_due]
    assert up
    for d, a in up:
        assert a.offer.unit_price == cfg["pricing"]["list_2025"][d.plan]
        assert a.offer.price_change == "uplift_to_2025_list"
        assert any(h.code == "uplift_to_2025_list" for h in a.hits)
        assert a.email_variant in ("price_uplift", "call_invitation", "none")


def test_gates_route_to_a_person(live, live_a):
    for cid, a in live_a.items():
        d = live[cid]
        if d.call_account:
            assert a.next_action in (Action.hold, Action.finance_first, Action.call_review)
            assert any(r.startswith("Call account") for r in a.review_reasons)
        open_dispute = any(t.open_at_as_of for t in d.dispute_tickets)
        disputed_overdue = d.overdue and all(i.disputed_in_ticket for i in d.overdue_invoices)
        if d.escalation or open_dispute or disputed_overdue:
            assert a.next_action == Action.hold and a.email_variant == "none"
        elif d.overdue:
            assert a.next_action == Action.finance_first and a.email_variant == "none"
        elif d.dispute:  # solved recently: a person looks, with a warning
            assert a.next_action in (Action.review, Action.call_review)
            assert "Recent billing dispute (solved)" in a.review_reasons
        if a.review_reasons:
            assert a.next_action != Action.send
        if a.next_action == Action.send:
            assert not a.review_reasons and not d.call_account


def test_every_hit_has_a_one_line_reason(live_a):
    for a in live_a.values():
        assert a.action_reason
        for h in a.hits:
            assert h.reason and "\n" not in h.reason


def test_risk_score_bounds_and_drivers(live_a):
    for a in live_a.values():
        assert 0 <= a.risk_score <= 100
        assert a.risk_score == min(100, sum(h.points for h in a.drivers))


def test_thresholds_come_from_config(live, cfg):
    d = live["C1084"]  # Growth, 33 seats -> call account at threshold 25
    assert assess(d, cfg).next_action == Action.call_review
    d2 = d.model_copy(update={"is_growth_over_threshold": False, "call_account": False, "call_reasons": []})
    assert assess(d2, cfg).next_action != Action.call_review or any(
        h.code == "price_rise_and_unhappy" for h in assess(d2, cfg).hits)
    c2 = copy.deepcopy(cfg)
    c2["rules"]["seat_use_low"] = 0.0     # nobody is "low"...
    c2["rules"]["seat_use_very_low"] = 0.0
    c2["rules"]["seat_use_high"] = 0.0    # ...and everyone is "high" -> add-seat option
    a = assess(live["C1463"], c2)
    assert a.offer.seat_option and a.offer.seat_option.direction == "add"


def test_right_size_is_am_only_never_in_offer(live_a, cfg):
    assert cfg["rules"]["right_size_in_email"] is False
    rs = [a for a in live_a.values() if a.right_size_option]
    assert rs
    for a in live_a.values():
        assert a.offer.seat_option is None or a.offer.seat_option.direction == "add"
        assert "Right-size offer lowers ARR" not in a.review_reasons
        if a.right_size_option:
            assert a.right_size_option.direction == "reduce" and a.email_variant != "seat_change"


def test_known_accounts(live_a):
    assert live_a["C1030"].next_action == Action.hold          # overdue invoice INV-25718 is the disputed one
    assert any(h.code == "overdue_invoice_disputed" for h in live_a["C1030"].hits)
    assert live_a["C1096"].next_action == Action.call_review   # solved dispute no longer holds a top-3 account
    assert "Recent billing dispute (solved)" in live_a["C1096"].review_reasons
    assert live_a["C1203"].next_action == Action.hold          # open escalation (letter before action)
    assert live_a["C1188"].next_action != Action.finance_first # paid-but-unmatched is not overdue
    assert any(h.code == "paid_but_unmatched" for h in live_a["C1188"].hits)
    assert live_a["C1469"].next_action == Action.finance_first # one invoice still overdue
    assert live_a["C1314"].next_action == Action.call_review   # top-1 Enterprise


def test_finance_is_warned_about_recent_dispute(live_a):
    a = live_a["C1426"]  # overdue invoice not the disputed one; solved dispute in August
    assert a.next_action == Action.finance_first
    assert any("billing dispute" in n for n in a.finance_notes)
