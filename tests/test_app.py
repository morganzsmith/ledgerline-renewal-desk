"""Every page renders without errors in mock mode (Streamlit AppTest, no browser)."""
import pytest
from streamlit.testing.v1 import AppTest

PAGES = ["Renewal queue", "Ready to send", "Account", "Review", "Outbox", "Finance handoff", "Metrics", "Settings"]


DEMO_PW = "renewals-demo"


def signed_in(email="maria.yardley@ledgerline.example", pw=DEMO_PW):
    a = AppTest.from_file("../app.py", default_timeout=120)
    a.run()
    a.text_input[0].input(email)
    a.text_input[1].input(pw)
    a.button[0].click().run()
    return a


@pytest.fixture(scope="module")
def at():
    return signed_in()


def test_sign_in_required_before_any_data():
    a = AppTest.from_file("../app.py", default_timeout=120)
    a.run()
    assert not a.exception
    assert not a.sidebar.segmented_control, "pages must not render before sign-in"
    assert not a.dataframe
    assert any("Demo sign-in" in w.value for w in a.warning)


def test_wrong_password_rejected():
    a = signed_in(pw="wrong")
    assert any("don't match" in e.value for e in a.error)
    assert not a.sidebar.segmented_control


def test_unknown_email_gets_same_message():
    a = signed_in(email="someone@ledgerline.example")
    assert any("don't match" in e.value for e in a.error)


def test_lockout_after_five_failures():
    a = signed_in(pw="wrong")
    for _ in range(4):
        a.text_input[1].input("wrong")
        a.button[0].click().run()
    assert any("Too many failed attempts" in e.value for e in a.error)


def test_sign_in_shows_name_and_sign_out_works(at):
    assert any("Maria Yardley" in m.value for m in at.sidebar.markdown)
    b = signed_in()
    [x for x in b.sidebar.button if x.label == "Sign out"][0].click().run()
    assert not b.sidebar.segmented_control


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(at, page):
    at.sidebar.segmented_control(key="page").set_value(page).run()
    assert not at.exception, at.exception


def test_review_page_shows_why_for_every_item(at):
    at.sidebar.segmented_control(key="page").set_value("Review").run()
    titles = [e.label for e in at.expander]
    assert titles, "review queue is empty"
    # Every review item carries a 'Why a person is needed' box or a no-email explanation.
    warnings = [w.value for w in at.warning]
    assert sum("Why a person is needed" in w for w in warnings) >= len(titles) - 0


def test_click_through_approve_agree_handoff(tmp_path, monkeypatch):
    monkeypatch.setenv("LEDGERLINE_STATE_DIR", str(tmp_path))
    a = signed_in()
    a.sidebar.segmented_control(key="page").set_value("Ready to send").run()
    approve = [b for b in a.button if b.label == "Approve & send"]
    assert approve, "no ready-to-send items"
    approve[0].click().run()
    assert not a.exception
    a.sidebar.segmented_control(key="page").set_value("Outbox").run()
    agree = [b for b in a.button if b.label == "Customer agreed: renewal terms"]
    assert len(agree) == 1
    agree[0].click().run()
    assert any("Terms agreed" in s.value for s in a.success)
    a.sidebar.segmented_control(key="page").set_value("Finance handoff").run()
    assert not a.exception
    df = a.dataframe[0].value
    assert len(df) == 1 and df.iloc[0].email_approved_by == "Maria Yardley"
    assert list(tmp_path.glob("review_state_*.json"))


def test_only_signed_in_approver_sees_discount_release(tmp_path, monkeypatch):
    from review_store import ReviewStore
    from world import load_world
    monkeypatch.setenv("LEDGERLINE_STATE_DIR", str(tmp_path))
    w = load_world(mode="mock")
    st_ = ReviewStore(w.as_of)
    st_.approve(w, "C1096", "Maria Yardley",
                body=w.draft("C1096").body.replace("Thanks,", "We can do 10% off this year.\n\nThanks,"))
    for email, can in [("maria.yardley@ledgerline.example", False), ("daniel.banerjee@ledgerline.example", True)]:
        a = signed_in(email)
        a.sidebar.segmented_control(key="page").set_value("Review").run()
        assert not a.exception
        has = any(b.label == "Approve discount & send" for b in a.button)
        assert has == can, email


def test_queue_page_has_no_send_buttons_and_ready_page_defaults_to_my_accounts(at):
    at.sidebar.segmented_control(key="page").set_value("Renewal queue").run()
    assert not any(b.label == "Approve & send" for b in at.button)
    assert len(at.dataframe[0].value) == 98
    at.sidebar.segmented_control(key="page").set_value("Ready to send").run()
    assert at.multiselect[0].value == ["Maria Yardley"]
    labels = [e.label for e in at.expander]
    assert labels and all("Maria Yardley" in x for x in labels)


def _queue_rows(a):
    return a.dataframe[0].value


def test_queue_search_and_filters(at):
    at.sidebar.segmented_control(key="page").set_value("Renewal queue").run()
    at.text_input(key="q_queue").input("duarte").run()
    rows = _queue_rows(at)
    assert list(rows.id) == ["C1096"]
    at.text_input(key="q_queue").input("").run()
    at.multiselect(key="f_act").set_value(["Hold"]).run()
    assert set(_queue_rows(at).id) == {"C1030", "C1203"}
    at.multiselect(key="f_act").set_value([]).run()
    at.multiselect(key="f_flags").set_value(["Dispute"]).run()
    rows = _queue_rows(at)
    assert len(rows) and rows["flags"].str.contains("Dispute").all()
    at.multiselect(key="f_flags").set_value([]).run()
    at.multiselect(key="f_plan").set_value(["Enterprise"]).run()
    at.slider(key="f_days").set_value(30).run()
    rows = _queue_rows(at)
    assert (rows.plan == "Enterprise").all() and (rows.days <= 30).all()
    at.multiselect(key="f_plan").set_value([]).run()
    at.slider(key="f_days").set_value(90).run()
    assert len(_queue_rows(at)) == 98
    assert not at.exception


def test_ready_search_filters_and_sort():
    a = signed_in()
    a.sidebar.segmented_control(key="page").set_value("Ready to send").run()
    a.multiselect(key="r_am").set_value([]).run()           # all AMs
    all_labels = [e.label for e in a.expander]
    assert len(all_labels) == 54
    a.text_input(key="q_ready").input("quill").run()
    assert [e.label for e in a.expander] and all("Quill" in x for x in [e.label for e in a.expander])
    a.text_input(key="q_ready").input("anders.wexler").run()   # recipient email
    assert any("C1002" in e.label for e in a.expander)
    a.text_input(key="q_ready").input("").run()
    a.multiselect(key="r_plan").set_value(["Core"]).run()
    assert all(", " in e.label and "· Core," in e.label for e in a.expander)
    a.multiselect(key="r_plan").set_value([]).run()
    a.radio(key="r_sort").set_value("ARR (high first)").run()
    assert not a.exception


def test_ready_sort_by_risk():
    import re
    a = signed_in()
    a.sidebar.segmented_control(key="page").set_value("Ready to send").run()
    a.multiselect(key="r_am").set_value([]).run()
    a.radio(key="r_sort").set_value("Risk (high first)").run()
    assert not a.exception
    risks = [int(re.search(r"· risk (\d+) \(", e.label).group(1)) for e in a.expander]
    assert len(risks) == 54 and risks == sorted(risks, reverse=True) and risks[0] > risks[-1]


def _review_items(a):
    import re
    out = []
    for e in a.expander:
        m = re.search(r"^\[(.+?)\] (C\d+) .* · risk (\d+) · renews (\S+)", e.label)
        if m:
            out.append((m.group(1), m.group(2), int(m.group(3)), m.group(4)))
    return out


def test_review_sort_by_risk_both_ways_and_discount_pinned(tmp_path, monkeypatch):
    from review_store import ReviewStore
    from world import load_world
    monkeypatch.setenv("LEDGERLINE_STATE_DIR", str(tmp_path))
    w = load_world(mode="mock")
    ReviewStore(w.as_of).approve(w, "C1037", "Maria Yardley",          # a low-risk account
                                 body=w.draft("C1037").body.replace("Thanks,", "We can do 10% off.\n\nThanks,"))
    a = signed_in()
    a.sidebar.segmented_control(key="page").set_value("Review").run()
    items = _review_items(a)                                            # default: risk high first
    assert items[0][0] == "DISCOUNT APPROVAL" and items[0][1] == "C1037"
    risks = [r for t, _, r, _ in items[1:]]
    assert len(risks) > 30 and risks == sorted(risks, reverse=True)
    a.radio(key="rv_sort").set_value("Risk (low first)").run()
    items = _review_items(a)
    assert items[0][1] == "C1037"
    risks = [r for t, _, r, _ in items[1:]]
    assert risks == sorted(risks)
    a.radio(key="rv_sort").set_value("Renewal date").run()
    dates = [d for *_, d in _review_items(a)[1:]]
    assert dates == sorted(dates) and not a.exception


def test_self_check_failure_shows_error_everywhere_and_switches_sending_off(monkeypatch):
    import streamlit as st

    import selfcheck
    bad = selfcheck.Check("Canary check", "critical", "protects x", "Every email", "Fix it",
                          lambda w: selfcheck.expect(False, "expected A, got B"))
    monkeypatch.setattr(selfcheck, "CHECKS", selfcheck.CHECKS + [bad])
    st.cache_resource.clear()
    try:
        a = signed_in()
        for page in ("Renewal queue", "Ready to send", "Settings"):
            a.sidebar.segmented_control(key="page").set_value(page).run()
            assert not a.exception
            err = " ".join(e.value for e in a.error)
            assert "Self-check failed" in err and "Canary check" in err and "expected A, got B" in err
            assert "Sending is switched off" in err
        a.sidebar.segmented_control(key="page").set_value("Ready to send").run()
        a.multiselect(key="r_am").set_value([]).run()
        sends = [b for b in a.button if b.label == "Approve & send"]
        assert sends and all(b.disabled for b in sends)
    finally:
        monkeypatch.undo()
        st.cache_resource.clear()


def test_healthy_app_shows_self_checks_passed():
    import streamlit as st
    st.cache_resource.clear()
    a = signed_in()
    assert not a.error
    assert any("self-checks passed" in s.value for s in a.sidebar.success)
    a.sidebar.segmented_control(key="page").set_value("Settings").run()
    assert a.header[0].value == "Settings" and [h.value for h in a.subheader][:2] == ["Self-checks", "Thresholds (from config.yaml)"]
    assert len(a.dataframe[0].value) >= 12 and not a.exception


def test_as_of_box_is_on_each_data_page_not_the_sidebar_and_is_shared():
    from datetime import date
    a = signed_in()
    assert not a.sidebar.date_input
    for page in ("Renewal queue", "Ready to send", "Account", "Review", "Outbox", "Finance handoff",
                 "Metrics", "Settings"):
        a.sidebar.segmented_control(key="page").set_value(page).run()
        assert a.date_input(key="as_of").value == date(2026, 10, 31), page
    # change it on one page: every page follows
    a.sidebar.segmented_control(key="page").set_value("Renewal queue").run()
    a.date_input(key="as_of").set_value(date(2025, 6, 1)).run()
    assert not a.exception
    assert a.header[0].value == "Renewal queue"
    assert any("as of 2025-06-01" in m.value for m in a.markdown)
    n = len(a.dataframe[0].value)
    assert n and n != 98
    for page in ("Ready to send", "Review", "Account"):
        a.sidebar.segmented_control(key="page").set_value(page).run()
        assert a.date_input(key="as_of").value == date(2025, 6, 1), page
        assert not a.exception
    a.sidebar.segmented_control(key="page").set_value("Outbox").run()            # moving through pages...
    a.sidebar.segmented_control(key="page").set_value("Renewal queue").run()     # ...doesn't reset the date
    assert a.date_input(key="as_of").value == date(2025, 6, 1)
    assert len(a.dataframe[0].value) == n


def test_auto_sign_in_only_when_set_and_sign_out_still_works(monkeypatch):
    monkeypatch.delenv("LEDGERLINE_AUTO_SIGN_IN", raising=False)
    a = AppTest.from_file("../app.py", default_timeout=120)
    a.run()
    assert not a.sidebar.segmented_control                                       # default: sign-in page
    monkeypatch.setenv("LEDGERLINE_AUTO_SIGN_IN", "nobody@ledgerline.example")
    a = AppTest.from_file("../app.py", default_timeout=120)
    a.run()
    assert not a.sidebar.segmented_control                                       # unknown email: ignored
    monkeypatch.setenv("LEDGERLINE_AUTO_SIGN_IN", "maria.yardley@ledgerline.example")
    a = AppTest.from_file("../app.py", default_timeout=120)
    a.run()
    assert not a.exception and a.sidebar.segmented_control
    side = " ".join(m.value for m in a.sidebar.markdown) + " ".join(c.value for c in a.sidebar.caption)
    assert "Maria Yardley" in side and "Signed in automatically" in side
    [b for b in a.sidebar.button if b.label == "Sign out"][0].click().run()
    assert not a.sidebar.segmented_control                                       # sign out really signs out
    a.text_input[0].input("daniel.banerjee@ledgerline.example")
    a.text_input[1].input(DEMO_PW)
    a.button[0].click().run()
    assert any("Daniel Banerjee" in m.value for m in a.sidebar.markdown)


def test_page_nav_is_a_segmented_control_that_cannot_be_emptied(at):
    nav = at.sidebar.segmented_control(key="page")
    assert nav.options == ["Renewal queue", "Ready to send", "Account", "Review", "Outbox", "Finance handoff",
                           "Metrics", "Settings"]
    assert not at.sidebar.radio
    nav.set_value("Review").run()
    at.sidebar.segmented_control(key="page").set_value(None).run()   # forced empty: stay on the last page
    assert not at.exception and at.header[0].value == "Review queue"


def test_metrics_shows_simulation_labelled_not_evidence(tmp_path):
    import shutil
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    if not (root / "out" / "backtest.csv").exists():
        pytest.skip("no backtest.csv (run `python cli.py backtest`)")
    a = signed_in()
    a.sidebar.segmented_control(key="page").set_value("Metrics").run()
    assert not a.exception
    assert any("A simulation, not evidence" in w.value for w in a.warning)
    assert not any("Self-check failed" in e.value for e in a.error)
    labels = [m.label for m in a.metric]
    assert "Clean with tool (simulated)" in labels and "Change" in labels
    for k in ("late_finance_note", "late_finance_first", "churn_call_before_email"):
        a.slider(key=f"sim_{k}").set_value(0.0)
    a.run()
    change = next(m for m in a.metric if m.label == "Change").value
    assert change == "+0.0 points"
