"""Live model path, tested with a fake client (no key, no network)."""
import json
from types import SimpleNamespace as NS

import pytest

from draft.egress import EgressBlocked, prepare_exact_numbers_experiment
from draft.llm import ModelError, SYSTEM_PROMPT, _call_live, generate
from draft.redact import known_identifiers, redact


class FakeClient:
    def __init__(self, reply=None, stop="end_turn"):
        self.calls = []
        outer = self

        class _M:
            @staticmethod
            def create(**kw):
                outer.calls.append(kw)
                return NS(stop_reason=stop, content=[NS(type="text", text=json.dumps(reply or {}))])
        self.beta = NS(messages=_M)
        self.messages = _M


@pytest.fixture
def live_cfg(cfg):
    return {**cfg, "ai": {**cfg["ai"], "mode": "live", "data_source": "data_room_fictional"}}


def test_live_request_shape(live, dr, live_cfg):
    reply = {"opening": "Hi.", "value_note": "Glad to help.", "closing": "Reply any time."}
    fc = FakeClient(reply)
    parts, src = generate(redact(live["C1002"], "standard"), list(reply), "email", live_cfg,
                          known_identifiers(dr), client=fc)
    assert parts == reply and src == "live:claude-opus-5-5"
    kw = fc.calls[0]
    assert kw["model"] == "claude-opus-5-5" and kw["system"] == SYSTEM_PROMPT
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["output_config"]["format"]["schema"]["additionalProperties"] is False
    sent = kw["messages"][0]["content"]
    assert live["C1002"].name not in sent and "C1002" not in sent and "@" not in sent


def test_refusal_and_cutoff_raise(live_cfg):
    with pytest.raises(ModelError):
        _call_live("{}", ["opening"], "email", live_cfg, FakeClient({}, stop="refusal"))
    with pytest.raises(ModelError):
        _call_live("{}", ["opening"], "email", live_cfg, FakeClient({}, stop="max_tokens"))


def test_real_records_blocked_even_in_live_mode(live, dr, cfg):
    real = {**cfg, "ai": {**cfg["ai"], "mode": "live", "data_source": "real_customer_records"}}
    with pytest.raises(EgressBlocked):
        generate(redact(live["C1002"], "standard"), ["opening"], "email", real, known_identifiers(dr),
                 client=FakeClient())


def test_system_prompt_has_no_customer_data(dr):
    for n in list(dr.customers.name) + list(dr.customers.account_manager.unique()):
        assert n not in SYSTEM_PROMPT


def test_exact_number_experiment_is_fictional_only(cfg, live_cfg):
    with pytest.raises(EgressBlocked):
        prepare_exact_numbers_experiment({"seats": 19}, cfg)          # mock
    real = {**live_cfg, "ai": {**live_cfg["ai"], "data_source": "real_customer_records",
                                "legal_approval_reference": "X"}}
    with pytest.raises(EgressBlocked):
        prepare_exact_numbers_experiment({"seats": 19}, real)         # real records, even approved
    with pytest.raises(EgressBlocked):
        prepare_exact_numbers_experiment({"note": "C1002"}, live_cfg)  # identifier
    assert prepare_exact_numbers_experiment({"seats": 19}, live_cfg) == '{"seats": 19}'
