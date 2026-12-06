"""Self-checks: all pass on healthy code, and each one catches the fault it exists for."""
import pytest

import selfcheck
from selfcheck import CHECKS, run_selfchecks
from world import load_world


@pytest.fixture
def w():
    return load_world(mode="mock")   # fresh each test: some tests break it on purpose


def _run(w, name_part):
    r = run_selfchecks(w, [c for c in CHECKS if name_part in c.name])
    assert len(r.results) == 1, name_part
    return r.results[0]


def test_all_pass_on_healthy_code(w):
    r = run_selfchecks(w)
    assert len(r.results) >= 12 and not r.failures, [(x.name, x.detail) for x in r.failures]
    assert not r.sending_blocked


def test_catches_guardrail_that_lets_everything_through(w, monkeypatch):
    import draft.pipeline as pl
    from draft.guardrail import GuardrailResult
    monkeypatch.setattr(pl, "recheck_edited", lambda *a, **k: (GuardrailResult(passed=True, failures=[]), False))
    x = _run(w, "Guardrail")
    assert not x.passed and "PASSED the guardrail check" in x.detail and x.severity == "critical"


def test_catches_redaction_that_scans_nothing(w, monkeypatch):
    import draft.redact as rd
    monkeypatch.setattr(rd, "assert_clean", lambda p, idents=frozenset(): p.model_dump_json())
    x = _run(w, "payloads")
    assert not x.passed and "email address" in x.detail


def test_catches_egress_that_does_not_fail_closed(w, monkeypatch):
    import draft.egress as eg
    monkeypatch.setattr(eg, "live_calls_allowed", lambda cfg: (True, "oops"))
    x = _run(w, "fail closed")
    assert not x.passed and "mock mode would allow" in x.detail


def test_catches_gated_account_marked_ready(w):
    cid = next(c for c, d in w.dossiers.items() if d.call_account)
    w.drafts[cid].status = "ready_to_send"
    x = _run(w, "Approval gates")
    assert not x.passed and cid in x.detail and "call account" in x.detail


def test_catches_offer_below_list(w):
    cid = next(iter(w.assessments))
    w.assessments[cid].offer.unit_price = 1.0          # bypasses the Offer validator on purpose
    x = _run(w, "Prices")
    assert not x.passed and cid in x.detail


def test_catches_wrong_overdue_threshold(w, monkeypatch):
    import dossier.finance as fin
    real = fin.invoice_states
    monkeypatch.setattr(fin, "invoice_states", lambda inv, pay, t, od: real(inv, pay, t, od - 1))
    x = _run(w, "Overdue")
    assert not x.passed and "was marked overdue" in x.detail


def test_catches_stale_top50_flag(w):
    cid = next(c for c, d in w.dossiers.items() if not d.is_top_n)
    w.dossiers[cid].is_top_n = True
    x = _run(w, "Top-50")
    assert not x.passed and cid in x.detail


def test_catches_anyone_releasing_a_discount(w, monkeypatch):
    import review_store
    monkeypatch.setattr(review_store, "DISCOUNT_APPROVERS", ("Self-check (AM)",))
    x = _run(w, "release a discount")
    assert not x.passed and "someone other than Maya or Daniel" in x.detail


def test_a_crash_is_a_failure_with_location(w):
    def boom(w):
        raise KeyError("current_arr")
    r = run_selfchecks(w, [selfcheck.Check("boom", "critical", "x", "y", "z", boom)])
    x = r.results[0]
    assert not x.passed and "KeyError" in x.detail and "test_selfcheck.py" in x.detail and r.sending_blocked


def test_warning_does_not_block_sending(w):
    r = run_selfchecks(w, [selfcheck.Check("w", "warning", "x", "y", "z",
                                           lambda w: selfcheck.expect(False, "bad"))])
    assert r.failures and not r.sending_blocked


def test_store_refuses_to_send_when_blocked(w, tmp_path):
    from review_store import GateError, ReviewStore
    s = ReviewStore(w.as_of, tmp_path / "s.json")
    s.send_blocked = "a critical self-check failed (test)"
    with pytest.raises(GateError, match="switched off"):
        s.approve(w, "C1002", "Maria Yardley")
    assert not s.outbox


def test_catches_mock_mode_calling_the_model(w, monkeypatch):
    import draft.llm as llm
    def leaky(payload, slots, kind, cfg, idents, client=None):
        client.messages.create()            # a bug: mock mode uses the client
        return {}, "mock"
    monkeypatch.setattr(llm, "generate", leaky)
    x = _run(w, "mock outbox")
    assert not x.passed and "touched the model client" in x.detail
