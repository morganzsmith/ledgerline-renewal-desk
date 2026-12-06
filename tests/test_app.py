"""Every page renders without errors in mock mode (Streamlit AppTest, no browser)."""
import pytest
from streamlit.testing.v1 import AppTest

PAGES = ["Queue", "Account", "Review", "Outbox", "Finance handoff", "Metrics", "Settings"]


@pytest.fixture(scope="module")
def at():
    a = AppTest.from_file("../app.py", default_timeout=120)
    a.run()
    return a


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
    a = AppTest.from_file("../app.py", default_timeout=120)
    a.run()
    a.sidebar.selectbox[0].set_value("Maria Yardley").run()
    a.sidebar.radio[0].set_value("Queue").run()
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
