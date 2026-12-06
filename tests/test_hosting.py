"""Hosted mode (LEDGERLINE_HOSTED=1): visitors never see each other's state, mock is forced, and nothing is
written into the repo folder."""
import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from hosting import is_hosted, reset_session, session_dir

ROOT = Path(__file__).resolve().parents[1]
MARIA = "maria.yardley@ledgerline.example"


def _signed_in(email=MARIA):
    a = AppTest.from_file("../app.py", default_timeout=120)
    a.run()
    a.text_input[0].input(email)
    a.text_input[1].input("renewals-demo")
    a.button[0].click().run()
    assert not a.exception
    return a


def _go(a, page):
    a.sidebar.segmented_control(key="page").set_value(page).run()
    assert not a.exception
    return a


def _store(a):
    from review_store import ReviewStore
    d = Path(a.session_state["ledgerline_session_dir"])
    assert d.is_dir() and ROOT not in d.parents     # a private folder outside the repo
    return ReviewStore("2026-10-31", d / "review_state_2026-10-31.json")


def _outbox_customers(a):
    _go(a, "Outbox")
    return {m["customer_id"] for m in _store(a).outbox}


def _agree(a, cid):
    _go(a, "Outbox")
    [x for x in a.button if x.label == "Customer agreed: renewal terms"][0].click().run()
    assert not a.exception and cid in _store(a).agreements


def _approve_buttons(a):
    _go(a, "Ready to send")
    return [b for b in a.button if b.label == "Approve & send"]


@pytest.fixture
def hosted(monkeypatch):
    monkeypatch.setenv("LEDGERLINE_HOSTED", "1")


# ---- unit ----

def test_is_hosted_from_env_or_secrets(monkeypatch):
    monkeypatch.delenv("LEDGERLINE_HOSTED", raising=False)
    assert not is_hosted() and not is_hosted({})
    assert is_hosted({"LEDGERLINE_HOSTED": "1"}) and is_hosted({"LEDGERLINE_HOSTED": "true"})
    assert not is_hosted({"LEDGERLINE_HOSTED": "0"})
    monkeypatch.setenv("LEDGERLINE_HOSTED", "1")
    assert is_hosted()


def test_each_session_gets_its_own_folder_and_reset_empties_it(tmp_path):
    a, b = {}, {}
    da, db = session_dir(a, tmp_path), session_dir(b, tmp_path)
    assert da != db and da.is_dir() and db.is_dir()
    assert session_dir(a, tmp_path) == da                 # stable across reruns of the same session
    (da / "review_state_x.json").write_text("{}")
    new = reset_session(a, tmp_path)
    assert new != da and not da.exists() and not list(new.iterdir())
    assert db.is_dir()                                     # the other session is untouched


# ---- two visitors in the real app ----

def test_two_visitors_never_see_each_others_approvals(hosted):
    a, b = _signed_in(), _signed_in()
    first = _approve_buttons(a)
    assert len(first) >= 2
    first[0].click().run()
    assert not a.exception
    got_a = _outbox_customers(a)
    assert len(got_a) == 1

    # B sees nothing of A's approval: same number waiting, empty outbox.
    assert len(_approve_buttons(b)) == len(first)
    assert _outbox_customers(b) == set()

    # B approves a different account; each outbox holds only its own.
    _approve_buttons(b)[1].click().run()
    got_b = _outbox_customers(b)
    assert len(got_b) == 1 and got_b != got_a
    assert _outbox_customers(a) == got_a

    # Finance handoff stays separate too.
    for app, mine in [(a, got_a), (b, got_b)]:
        _agree(app, next(iter(mine)))
        _go(app, "Finance handoff")
        assert set(app.dataframe[0].value.customer_id) == mine


def test_reset_my_demo_clears_only_this_session(hosted):
    a, b = _signed_in(), _signed_in()
    _approve_buttons(a)[0].click().run()
    _approve_buttons(b)[0].click().run()
    [x for x in a.sidebar.button if x.label == "Reset my demo"][0].click().run()
    assert not a.exception
    assert _outbox_customers(a) == set()
    assert len(_outbox_customers(b)) == 1


def test_reset_button_only_when_hosted(monkeypatch):
    monkeypatch.delenv("LEDGERLINE_HOSTED", raising=False)
    assert not any(x.label == "Reset my demo" for x in _signed_in().sidebar.button)


def test_hosted_forces_mock_even_if_config_says_live(hosted, monkeypatch):
    import settings
    real = settings.load_config

    def live_cfg(*a, **k):
        import copy
        c = copy.deepcopy(real(*a, **k))     # load_config may share one dict: never change it in place
        c["ai"] = {**c["ai"], "mode": "live"}
        return c

    monkeypatch.setattr(settings, "load_config", live_cfg)
    a = _go(_signed_in(), "Settings")
    assert any("**AI:** mock mode" in c.value for c in a.sidebar.caption)
    shown = {r.Setting: r.Value for df in a.dataframe for r in df.value.itertuples() if "Setting" in df.value}
    assert shown["Mode this session"].startswith("mock (forced")
    assert shown["Configured mode"] == "live"


def _repo_files():
    skip = {".git", ".venv", "__pycache__", ".pytest_cache", "working"}
    out = {}
    for p in ROOT.rglob("*"):
        if p.is_file() and not (skip & set(p.relative_to(ROOT).parts)):
            st = p.stat()
            out[str(p.relative_to(ROOT))] = (st.st_size, st.st_mtime_ns)
    return out


def test_hosted_session_writes_nothing_into_the_repo(hosted, monkeypatch):
    # Hosted ignores LEDGERLINE_STATE_DIR (conftest points it at a temp dir); make sure it would be noticed.
    monkeypatch.delenv("LEDGERLINE_STATE_DIR", raising=False)
    before = _repo_files()
    a = _signed_in()
    _approve_buttons(a)[0].click().run()
    _agree(a, next(iter(_outbox_customers(a))))
    for page in ["Finance handoff", "Metrics", "Settings", "Review"]:
        _go(a, page)
    assert not any(b.label in ("Re-run backtest", "Run backtest (about 45 s)") for b in a.button)
    [x for x in a.sidebar.button if x.label == "Reset my demo"][0].click().run()
    after = _repo_files()
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    assert not changed, changed
