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
    assert not a.sidebar.radio, "pages must not render before sign-in"
    assert not a.dataframe
    assert any("Demo sign-in" in w.value for w in a.warning)


def test_wrong_password_rejected():
    a = signed_in(pw="wrong")
    assert any("don't match" in e.value for e in a.error)
    assert not a.sidebar.radio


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
    assert not b.sidebar.radio


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(at, page):
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, at.exception


def test_review_page_shows_why_for_every_item(at):
    at.sidebar.radio[0].set_value("Review").run()
    titles = [e.label for e in at.expander]
    assert titles, "review queue is empty"
    # Every review item carries a 'Why a person is needed' box or a no-email explanation.
    warnings = [w.value for w in at.warning]
    assert sum("Why a person is needed" in w for w in warnings) >= len(titles) - 0


def test_click_through_approve_agree_handoff(tmp_path, monkeypatch):
    monkeypatch.setenv("LEDGERLINE_STATE_DIR", str(tmp_path))
    a = signed_in()
    a.sidebar.radio[0].set_value("Ready to send").run()
    approve = [b for b in a.button if b.label == "Approve & send"]
    assert approve, "no ready-to-send items"
    approve[0].click().run()
    assert not a.exception
    a.sidebar.radio[0].set_value("Outbox").run()
    agree = [b for b in a.button if b.label == "Customer agreed: renewal terms"]
    assert len(agree) == 1
    agree[0].click().run()
    assert any("Terms agreed" in s.value for s in a.success)
    a.sidebar.radio[0].set_value("Finance handoff").run()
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
        a.sidebar.radio[0].set_value("Review").run()
        assert not a.exception
        has = any(b.label == "Approve discount & send" for b in a.button)
        assert has == can, email


def test_queue_page_has_no_send_buttons_and_ready_page_defaults_to_my_accounts(at):
    at.sidebar.radio[0].set_value("Renewal queue").run()
    assert not any(b.label == "Approve & send" for b in at.button)
    assert len(at.dataframe[0].value) == 98
    at.sidebar.radio[0].set_value("Ready to send").run()
    assert at.multiselect[0].value == ["Maria Yardley"]
    labels = [e.label for e in at.expander]
    assert labels and all("Maria Yardley" in x for x in labels)
