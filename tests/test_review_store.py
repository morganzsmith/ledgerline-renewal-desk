"""Review gates, mock outbox and the finance change sheet."""
import pytest

from handoff import change_sheet, change_sheet_markdown
from review_store import GateError, ReviewStore
from world import load_world


@pytest.fixture(scope="module")
def w():
    return load_world(mode="mock")


@pytest.fixture
def store(tmp_path, w):
    return ReviewStore(w.as_of, tmp_path / "state.json")


def test_world_loads_mock_without_key(w):
    assert w.mode == "mock" and len(w.dossiers) == 98 and len(w.drafts) == 98


def test_approve_needs_named_reviewer(w, store):
    with pytest.raises(GateError):
        store.approve(w, "C1002", "  ")


def test_one_click_approve_sends_to_mock_outbox(w, store):
    d = store.approve(w, "C1002", "Maria Yardley")
    assert d.status == "approved_sent" and d.at and store.outbox[-1]["mock"] is True
    assert store.outbox[-1]["to"] == w.draft("C1002").to.email


def test_hold_and_finance_first_cannot_send(w, store):
    for cid in ("C1030", "C1469"):
        with pytest.raises(GateError, match="no email"):
            store.approve(w, cid, "Nadia Upton")
    assert store.mark_handled("C1469", "Nadia Sinclair", "Finance contacted").status == "handled"


def test_edit_reruns_guardrail_wrong_number_blocked(w, store):
    draft = w.draft("C1002")
    with pytest.raises(GateError, match="guardrail"):
        store.approve(w, "C1002", "Maria Yardley", body=draft.body.replace("Seats: 19", "Seats: 20"))


def test_clean_edit_is_allowed(w, store):
    draft = w.draft("C1002")
    d = store.approve(w, "C1002", "Maria Yardley", body=draft.body.replace("Hi Anders,", "Hello Anders,"))
    assert d.status == "approved_sent" and d.edited


def test_discount_added_by_person_goes_to_maya_or_daniel(w, store):
    draft = w.draft("C1002")
    body = draft.body.replace("Thanks,", "As a thank you we'll take 10% off this year.\n\nThanks,")
    d = store.approve(w, "C1002", "Maria Yardley", body=body)
    assert d.status == "discount_pending" and not store.outbox
    with pytest.raises(GateError, match="Maya Lindqvist or Daniel Banerjee"):
        store.approve_discount(w, "C1002", "Maria Yardley")
    d2 = store.approve_discount(w, "C1002", "Daniel Banerjee")
    assert d2.status == "discount_approved_sent" and store.outbox[-1]["approved_by"] == "Daniel Banerjee"


def test_call_account_draft_needs_review_not_one_click(w):
    for cid in ("C1314", "C1096"):
        assert w.draft(cid).status == "needs_review"


def test_agreed_terms_only_after_send_and_change_sheet(w, store):
    with pytest.raises(GateError):
        store.mark_agreed(w, "C1002", "Maria Yardley")
    store.approve(w, "C1002", "Maria Yardley")
    store.mark_agreed(w, "C1002", "Maria Yardley")
    seat_cid = next(c for c, a in w.assessments.items() if a.offer.seat_option and w.draft(c).status == "ready_to_send")
    store.approve(w, seat_cid, "Nadia Upton")
    store.mark_agreed(w, seat_cid, "Nadia Upton", option="seat_option")
    df = change_sheet(w, store.agreements)
    assert len(df) == 2
    r = df.set_index("customer_id").loc["C1002"]
    assert r.stripe_seats == 19 and r.stripe_unit_price == 68 and r.new_arr == 15504
    assert r.email_approved_by == "Maria Yardley" and r.terms_agreed_at
    s = df.set_index("customer_id").loc[seat_cid]
    assert s.seat_change > 0 and s.new_arr == w.assessments[seat_cid].offer.seat_option.arr
    md = change_sheet_markdown(df, w.as_of)
    assert "does not write to Stripe" in md and "C1002" in md


def test_state_persists(w, tmp_path):
    p = tmp_path / "s.json"
    s1 = ReviewStore(w.as_of, p)
    s1.approve(w, "C1002", "Maria Yardley")
    s2 = ReviewStore(w.as_of, p)
    assert s2.decisions["C1002"].status == "approved_sent" and len(s2.outbox) == 1
