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


# ---- Audit Blocker 2: the model can't put numbers, dates or money talk into an email in any form ----

AUDIT_MODEL_SENTENCES = [  # each reached ready_to_send before the fix (AUDIT.md B10)
    "Thanks for a great year with twenty of your team on board.",
    "Your price stays at sixty-eight dollars a seat.",
    "We'll renew you on the ninth of February.",
    "Since you've been with us a while, the first month is free.",
    "Your price stays the same as last year.",
]


@pytest.mark.parametrize("text", AUDIT_MODEL_SENTENCES + [
    "Happy to add one more seat if it helps.",
    "We could keep you on the same rate.",
    "Thanks for staying with us since March.",
    "Thanks for a strong year; renewal comes up in May.",
    "We'll match any quote you've had.",
    "We can cover the difference.",
    "Your team has doubled its use, which is twice last year.",
    "Plenty of firms on Enterprise use scheduled reports.",   # account is on Growth (C1002)
])
def test_model_text_with_numbers_dates_money_or_other_plan_is_blocked_end_to_end(text, live, dr, cfg):
    """Full pipeline in live mode with a stand-in model that returns `text` in every slot."""
    import copy
    import json
    import types

    from rules import assess
    A = assess(live["C1002"], cfg)

    class _Msgs:
        def create(self, **kw):
            props = kw["output_config"]["format"]["schema"]["properties"]
            return types.SimpleNamespace(stop_reason="end_turn", content=[
                types.SimpleNamespace(type="text", text=json.dumps({k: text for k in props}))])

    client = types.SimpleNamespace(messages=_Msgs(), beta=types.SimpleNamespace(messages=_Msgs()))
    c = copy.deepcopy(cfg)
    c["ai"]["mode"] = "live"
    d = draft_email(live["C1002"], A, dr.contacts, c, known_identifiers(dr), set(dr.customers.name),
                    client=client)
    assert d.status == "blocked", (text, d.status)
    assert d.status != "ready_to_send"


@pytest.mark.parametrize("text", [
    "Thanks for working with us this year.",
    "Feel free to reply with any questions.",
    "You may want to bring in more of the team.",
    "It's great to see one of your partners using it every week.",
    "If you'd like a hand getting more from {{plan}}, I'm happy to help.",
])
def test_plain_model_prose_still_passes(text):
    assert check_model_text({"opening": text}, ["opening"], kind="email", plan="Growth") == []


def test_brief_may_discuss_price_objections_but_not_numbers():
    ok = {"likely_objections": "The price went up last time and they may push back on cost."}
    assert check_model_text(ok, ok.keys(), kind="brief", plan="Growth") == []
    assert check_model_text(ok, ok.keys(), kind="email", plan="Growth")          # not in an email
    bad = {"likely_objections": "They may ask about the twenty unused seats."}
    assert check_model_text(bad, bad.keys(), kind="brief", plan="Growth")


def test_every_mock_brief_passes_the_stricter_check(live, dr, cfg):
    from draft.pipeline import draft_brief
    from rules import assess
    idents = known_identifiers(dr)
    briefs = [draft_brief(d, assess(d, cfg), cfg, idents) for d in live.values() if d.call_account]
    assert briefs
    for b in briefs:
        assert b.guardrail is None or b.guardrail.passed, (b.customer_id, b.guardrail.failures)


def test_final_draft_naming_another_plan_is_blocked(live, world, cfg):
    d = _clean(world)
    facts = _facts(live, world, cfg)
    body = d.body.replace("- Plan: Growth", "- Plan: Core")
    assert any("Core plan" in f for f in check_final(d.subject, body, facts))
    assert check_final(d.subject, d.body, facts) == []


# ---- Audit Major 3: no "reply by" date on or near the day the email is written ----

def test_no_reply_by_date_without_real_notice(dr, cfg):
    import re
    from datetime import date, datetime, timedelta

    from world import load_world
    min_notice = cfg["drafting"]["min_notice_days"]
    for as_of in ("2026-10-31", "2026-06-30", "2025-03-31"):
        w = load_world(as_of, "mock", cfg)
        cut = date.fromisoformat(as_of) + timedelta(days=min_notice)
        for c, x in w.drafts.items():
            if x.status == "no_email":
                continue
            for m in re.findall(r"(?:let me know|confirm) by ([A-Z][a-z]+ \d{1,2}, \d{4})", x.body):
                assert datetime.strptime(m, "%B %d, %Y").date() >= cut, (as_of, c, m)
            for m in re.findall(r"invoice around ([A-Z][a-z]+ \d{1,2}, \d{4})", x.body):
                assert datetime.strptime(m, "%B %d, %Y").date() > date.fromisoformat(as_of), (as_of, c, m)


def test_close_renewal_asks_for_reply_before_the_renewal_date(live, world):
    _, _, _, drafts = world
    body = drafts["C1182"].body          # renews 2026-11-11, 11 days after as-of
    assert "reply before your renewal on November 11, 2026" in body
    assert "renewal invoice shortly" in body
    assert "October 31, 2026" not in body
    assert drafts["C1182"].status == "ready_to_send"


# ---- Audit Blocker 1: anything an AM adds that implies a discount goes to Maya or Daniel ----

AM_DISCOUNT_EDITS = [
    # SHIP_PROMPT list
    "We can offer 10% off this renewal.",
    "We can do ten percent off for you.",
    "We'll take $500 off your renewal.",
    "We'll knock 200 dollars off the invoice.",
    "We can waive the platform fee this year.",
    "We can offer you a reduced rate.",
    "There's a complimentary month for you.",
    "We'll match their price.",
    "We have special pricing for long-standing customers.",
    "We can do a lower rate this year.",
    # audit B5: these slipped through before the fix
    "We'll add one month free.",
    "We'll keep you on your current pricing for another year.",
    "We'll match whatever Clio quoted you.",
    "We'll cover the difference for the first year.",
    "Your first quarter is half price.",
    "The extra seats are on us.",
    # more of the same, in other words
    "Here's a $500 credit toward next year.",
    "We'll refund last month's invoice.",
    "Your first month is free.",
    "Two extra seats for free.",
    "We'll hold off on the increase until next year.",
    "We can lock your price for three years.",
    "You'll get our loyalty rate.",
    "We can beat any competitor's quote.",
    "We'll meet you halfway on the price.",
    "Let's call it 5 percent less than list.",
    "A 12.5% reduction applies.",
]

AM_EDITS_THAT_MUST_PASS = [
    "There's no change to your price this year.",   # true: C1185's price isn't changing
    "Your price stays the same.",
    "Feel free to reply with any questions.",
    "Happy to set up a free training session for your team.",
    "I'm free on Tuesday if a call helps.",
    "Let me know if you'd like to add seats before the renewal.",
    "Thanks again for a good year working together.",
]


def _edit(w, cid, sentence):
    from draft.pipeline import recheck_edited
    dr = w.drafts[cid]
    body = dr.body.replace("Thanks,", sentence + "\n\nThanks,")
    return recheck_edited(dr, w.dossiers[cid], w.assessments[cid], w.cfg, dr.subject, body, w.names)


@pytest.fixture(scope="module")
def today():
    from world import load_world
    return load_world("2026-10-31", "mock")


@pytest.mark.parametrize("sentence", AM_DISCOUNT_EDITS)
def test_am_edit_implying_a_discount_goes_to_maya_or_daniel(today, sentence):
    g, discount = _edit(today, "C1185", sentence)
    assert discount and not g.passed, (sentence, g.failures)


@pytest.mark.parametrize("sentence", AM_EDITS_THAT_MUST_PASS)
def test_ordinary_am_edits_still_pass(today, sentence):
    g, discount = _edit(today, "C1185", sentence)
    assert g.passed and not discount, (sentence, g.failures)


def test_keeping_the_old_price_goes_to_maya_when_the_price_rises():
    """On an account moving up to the 2025 list, 'your price stays the same' is a discount."""
    from world import load_world
    w = load_world("2024-11-30", "mock")
    up = [c for c, d in w.drafts.items() if d.variant == "price_uplift" and d.status != "no_email"]
    assert up
    for s in ["Your price stays the same.", "There's no change to your price this year.",
              "We'll keep you on your existing rate."]:
        g, discount = _edit(w, up[0], s)
        assert discount, (up[0], s, g.failures)


def test_template_wording_is_never_mistaken_for_an_am_discount(today):
    """Only added or changed sentences are scanned: approving any unedited draft is clean."""
    from draft.pipeline import recheck_edited
    for cid, dr in today.drafts.items():
        if dr.status == "no_email":
            continue
        g, discount = recheck_edited(dr, today.dossiers[cid], today.assessments[cid], today.cfg,
                                     dr.subject, dr.body, today.names)
        assert g.passed and not discount, (cid, g.failures)


@pytest.mark.parametrize("sentence", ["We'll add one month free.", "The extra seats are on us.",
                                      "Here's a $500 credit toward next year."])
def test_review_store_holds_these_for_maya_or_daniel(today, sentence, tmp_path):
    from review_store import GateError, ReviewStore
    store = ReviewStore(today.as_of, tmp_path / "state.json")
    dr = today.drafts["C1185"]
    d = store.approve(today, "C1185", "Maria Yardley", dr.subject,
                      dr.body.replace("Thanks,", sentence + "\n\nThanks,"))
    assert d.status == "discount_pending" and not store.outbox
    with pytest.raises(GateError):
        store.approve_discount(today, "C1185", "Maria Yardley")
