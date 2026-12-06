"""Guardrail check: blocks discount language, wrong prices, wrong dates and invented numbers."""
import pytest

from draft.guardrail import check_final, check_model_text, run_guardrail
from draft.pipeline import compose, draft_email, recheck_edited
from draft.redact import known_identifiers
from rules import assess_all
from templates import load_templates


@pytest.fixture(scope="module")
def world(live, dr, cfg):
    A = {a.customer_id: a for a in assess_all(list(live.values()), cfg)}
    idents = known_identifiers(dr)
    names = set(dr.customers.name)
    drafts = {c: draft_email(live[c], A[c], dr.contacts, cfg, idents, names) for c in live}
    return A, idents, names, drafts


def _clean(world, cid="C1002"):
    A, idents, names, drafts = world
    d = drafts[cid]
    assert d.guardrail.passed, d.guardrail.failures
    return d


def _facts(live, world, cfg, cid="C1002"):
    from draft.fill import build_facts
    A, _, _, drafts = world
    return build_facts(live[cid], A[cid], drafts[cid].to, cfg)


def test_every_mock_draft_passes(world):
    _, _, _, drafts = world
    for d in drafts.values():
        if d.status != "no_email":
            assert d.guardrail.passed, (d.customer_id, d.guardrail.failures)


@pytest.mark.parametrize("injected", [
    "As a thank you, we can offer a 10% discount.",
    "We can do 15% off if you sign this week.",
    "We'd be happy to give you a reduced price for the first quarter.",
    "We can waive the platform fee this year.",
    "We'll add two free months.",
    "We can lock in your price on a multi-year deal.",
    "We could offer you a special rate.",
])
def test_blocks_discount_language(live, world, cfg, injected):
    d = _clean(world)
    fails = check_final(d.subject, d.body.replace("Thanks,", injected + "\n\nThanks,"), _facts(live, world, cfg))
    assert any("discount language" in f for f in fails), fails


def test_blocks_wrong_price_and_price_below_list(live, world, cfg):
    d = _clean(world)  # Growth at $68
    body = d.body.replace("$68 per seat", "$60 per seat")
    fails = check_final(d.subject, body, _facts(live, world, cfg))
    assert any("below Growth list" in f for f in fails)
    assert any("'$60'" in f for f in fails)


def test_blocks_wrong_total(live, world, cfg):
    d = _clean(world)
    fails = check_final(d.subject, d.body.replace("$15,504", "$15,054"), _facts(live, world, cfg))
    assert fails == ["number or date not in the offer: '$15,054'"]


def test_blocks_wrong_date(live, world, cfg):
    d = _clean(world)
    fails = check_final(d.subject, d.body.replace("January 9, 2027", "January 19, 2027"), _facts(live, world, cfg))
    assert any("January 19, 2027" in f for f in fails)
    fails = check_final(d.subject, d.body + "\nSee you on 2027-01-09.", _facts(live, world, cfg))
    assert any("2027-01-09" in f for f in fails)


def test_blocks_wrong_seat_count_even_if_digits_overlap(live, world, cfg):
    d = _clean(world)  # 19 seats
    fails = check_final(d.subject, d.body.replace("Seats: 19", "Seats: 9"), _facts(live, world, cfg))
    assert any("'9'" in f for f in fails)


def test_blocks_unfilled_placeholder_and_other_customer(live, world, cfg, dr):
    d = _clean(world)
    f = _facts(live, world, cfg)
    assert any("unfilled" in x for x in check_final(d.subject, d.body + "{{discount_code}}", f))
    other = dr.customers[dr.customers.customer_id != "C1002"].name.iloc[0]
    assert any("another customer" in x for x in check_final(d.subject, d.body + other, f, {other}))


def test_blocks_collections_threats(live, world, cfg):
    d = _clean(world)
    fails = check_final(d.subject, d.body + "\nUnpaid accounts may be suspended.", _facts(live, world, cfg))
    assert any("collections threat" in f for f in fails)


def test_model_text_may_not_contain_numbers_or_bad_placeholders():
    slots = ["opening", "value_note", "closing"]
    ok = {"opening": "Hi {{first_name}}.", "value_note": "Happy to help {{company}}.", "closing": "Reply any time."}
    assert check_model_text(ok, slots) == []
    assert check_model_text({**ok, "value_note": "You use 23 of your seats."}, slots)
    assert check_model_text({**ok, "value_note": "Your total is {{annual_total}}."}, slots)  # template-only
    assert check_model_text({**ok, "closing": "Book at https://cal.example/x"}, slots)
    assert check_model_text({"opening": "Hi"}, slots)  # missing slots


def test_model_invented_number_blocks_whole_draft(live, world, cfg):
    """If the model slips a number into its prose, the draft is blocked even if the number is 'right'."""
    A, idents, names, drafts = world
    d = drafts["C1002"]
    parts = {**d.model_parts, "value_note": "With all 19 seats in use, you're set."}
    facts = _facts(live, world, cfg)
    subject, body = compose("standard", parts, facts)
    g = run_guardrail(parts, load_templates()["standard"]["ai_slots"], subject, body, facts)
    assert not g.passed and any("contains a number" in f for f in g.failures)


def test_blocked_draft_goes_to_review(live, world, cfg, dr):
    """A model that returns discount wording: the pipeline blocks and lists the reason."""
    A, idents, names, _ = world

    class Fake:
        class beta:
            class messages:
                @staticmethod
                def create(**kw):
                    import json
                    from types import SimpleNamespace as NS
                    text = json.dumps({"opening": "Hi {{first_name}}.",
                                       "value_note": "We can give {{company}} a loyalty discount this year.",
                                       "closing": "Reply any time."})
                    return NS(stop_reason="end_turn", content=[NS(type="text", text=text)])

    live_cfg = {**cfg, "ai": {**cfg["ai"], "mode": "live", "data_source": "data_room_fictional"}}
    e = draft_email(live["C1002"], A["C1002"], dr.contacts, live_cfg, idents, names, client=Fake())
    assert e.status == "blocked" and e.model_source.startswith("live:")
    assert any("discount language" in r for r in e.review_reasons)


def test_edit_with_discount_routes_to_maya_or_daniel(live, world, cfg):
    A, _, names, drafts = world
    d = drafts["C1002"]
    g, discount = recheck_edited(d, live["C1002"], A["C1002"], cfg, d.subject,
                                 d.body + "\nWe've applied a 5% discount.", names)
    assert not g.passed and discount
    g2, discount2 = recheck_edited(d, live["C1002"], A["C1002"], cfg, d.subject, d.body, names)
    assert g2.passed and not discount2


def test_recipients(world, dr):
    _, _, _, drafts = world
    gone = set(dr.contacts[dr.contacts.status != "active"].email)
    for d in drafts.values():
        if d.to:
            assert d.to.email not in gone
            if d.variant == "call_invitation":
                roles = set(dr.contacts[(dr.contacts.customer_id == d.customer_id)
                                        & (dr.contacts.status == "active")].role)
                if "Executive sponsor" in roles:
                    assert d.to.role == "Executive sponsor"


def test_hold_and_finance_first_get_no_email(world):
    A, _, _, drafts = world
    for c, d in drafts.items():
        if A[c].next_action.value in ("hold", "finance_first"):
            assert d.status == "no_email" and not d.body


def test_ready_to_send_only_when_no_person_needed(world):
    A, _, _, drafts = world
    for c, d in drafts.items():
        if d.status == "ready_to_send":
            assert A[c].next_action.value == "send" and not d.review_reasons


def test_email_payloads_carry_no_identifiers(world, live, idents=None):
    A, idents, _, drafts = world
    for c, d in drafts.items():
        if d.payload_json:
            p = d.payload_json
            assert live[c].name not in p and c not in p and (not d.to or d.to.email not in p)
            assert "@" not in p


def test_payload_placeholders_match_what_guardrail_allows():
    from draft.guardrail import MODEL_PLACEHOLDERS
    from draft.redact import PLACEHOLDERS
    assert {p.strip("{}") for p in PLACEHOLDERS} == MODEL_PLACEHOLDERS


def test_price_uplift_drafts_on_historical_renewals(dr, cfg):
    """No live account is on a 2024 price, so exercise the uplift template on 2024-11-01."""
    from dossier import build_dossiers
    ds = build_dossiers("2024-11-01", dr, cfg)
    A = {a.customer_id: a for a in assess_all(ds, cfg)}
    idents, names = known_identifiers(dr), set(dr.customers.name)
    up = [d for d in ds if A[d.customer_id].email_variant == "price_uplift"]
    assert up
    for d in up:
        e = draft_email(d, A[d.customer_id], dr.contacts, cfg, idents, names)
        assert e.guardrail.passed, e.guardrail.failures
        assert f"${A[d.customer_id].offer.unit_price:g} per seat per month, up from ${d.price.effective_per_seat:g}" in e.body


def test_call_brief_has_every_section_and_books_nothing(live, cfg, dr):
    from draft.pipeline import draft_brief, needs_brief
    from draft.redact import known_identifiers
    from rules import assess
    idents = known_identifiers(dr)
    briefs = [(c, draft_brief(d, assess(d, cfg), cfg, idents).markdown())
              for c, d in live.items() if needs_brief(assess(d, cfg))]
    assert len(briefs) >= 30
    for cid, md in briefs:
        low = md.lower()
        for section in ("summary", "risk drivers", "proposed offer", "objections", "questions", "what not to offer"):
            assert section in low, (cid, section)
        assert "maya lindqvist" in low and "daniel banerjee" in low, cid
        assert "book the call by hand" in low, cid
        assert "http" not in low and "calendar link" not in low, cid
