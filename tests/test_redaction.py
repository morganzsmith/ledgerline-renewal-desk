"""Legal compliance: what may leave the machine, and when (CLAUDE.md rule 5, sla_policy.md)."""
import ast
import json
from pathlib import Path

import pytest

from draft.egress import EgressBlocked, live_calls_allowed, prepare_outbound
from draft.redact import (RedactedPayload, RedactionError, assert_clean, known_identifiers,
                          redact)

ROOT = Path(__file__).resolve().parents[1]
VARIANTS = ["standard", "price_uplift", "seat_change", "call_invitation", "call_brief"]


@pytest.fixture(scope="module")
def idents(dr):
    return known_identifiers(dr)


def test_every_live_payload_is_clean(live, idents):
    for d in live.values():
        for v in VARIANTS:
            text = assert_clean(redact(d, v), idents)
            assert d.name not in text and d.customer_id not in text
            assert d.account_manager not in text


def test_historical_payloads_are_clean(dr, cfg, idents):
    from dossier import build_dossiers
    for d in build_dossiers("2025-06-01", dr, cfg):
        assert_clean(redact(d, "standard"), idents)


def test_payload_fields_are_exactly_the_allowlist():
    assert set(RedactedPayload.model_fields) == {
        "token", "template_variant", "plan", "billing_frequency", "renewal_timing",
        "seat_utilisation", "usage_trend", "nps", "nps_trend", "price_change", "seat_change",
        "risk_drivers", "placeholders"}


def test_extra_fields_rejected(live):
    d = next(iter(live.values()))
    with pytest.raises(Exception):
        RedactedPayload(**redact(d, "standard").model_dump(), company=d.name)


def test_no_ticket_text_or_ids_even_for_dispute_accounts(live, dr, idents):
    for d in live.values():
        if not (d.dispute or d.escalation or d.overdue):
            continue
        text = assert_clean(redact(d, "call_brief"), idents)
        for t in d.dispute_tickets + d.escalation_tickets:
            assert t.ticket_id not in text
            body = dr.tickets.set_index("ticket_id").loc[t.ticket_id, "body"]
            assert body[:40] not in text
        for i in d.overdue_invoices + d.unmatched_payments:
            assert i.invoice_id not in text


def test_scanner_catches_injected_identifiers(live, idents):
    d = live["C1030"]
    p = redact(d, "standard")
    for bad in [d.name, "anna.lee@x.example", "C1030", "INV-25718", "T880648", "$15,504", "2026-11-12"]:
        poisoned = p.model_copy(update={"risk_drivers": [bad]})
        with pytest.raises(RedactionError):
            assert_clean(poisoned, idents)


def test_only_redacted_payload_type_can_be_sent(cfg):
    with pytest.raises(RedactionError):
        assert_clean({"plan": "Core"}, set())


def test_egress_fails_closed():
    base = {"ai": {"mode": "mock", "data_source": "data_room_fictional"}}
    assert not live_calls_allowed(base)[0]
    real = {"ai": {"mode": "live", "data_source": "real_customer_records", "legal_approval_reference": None}}
    ok, why = live_calls_allowed(real)
    assert not ok and "Legal" in why
    assert live_calls_allowed({"ai": {"mode": "live", "data_source": "real_customer_records",
                                      "legal_approval_reference": "LEGAL-1"}})[0]
    assert live_calls_allowed({"ai": {"mode": "live", "data_source": "data_room_fictional"}})[0]
    assert not live_calls_allowed({})[0]


def test_shipped_config_is_mock_and_unapproved(cfg):
    assert cfg["ai"]["mode"] == "mock"
    assert cfg["ai"]["legal_approval_reference"] is None


def test_prepare_outbound_blocks_in_mock(live, cfg, idents):
    with pytest.raises(EgressBlocked):
        prepare_outbound(redact(live["C1030"], "standard"), cfg, idents)


NETWORK_MODULES = {"anthropic", "requests", "httpx", "urllib", "urllib3", "http", "socket",
                   "aiohttp", "boto3", "botocore", "openai"}
ALLOWED_NETWORK_FILE = "draft/llm.py"


def test_only_one_module_may_touch_the_network():
    offenders = []
    for py in ROOT.rglob("*.py"):
        rel = py.relative_to(ROOT).as_posix()
        if rel.startswith((".venv/", "tests/")) or rel == ALLOWED_NETWORK_FILE:
            continue
        for node in ast.walk(ast.parse(py.read_text())):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            if any(n.split(".")[0] in NETWORK_MODULES for n in names):
                offenders.append(rel)
    assert not offenders, f"network imports outside {ALLOWED_NETWORK_FILE}: {offenders}"


def test_example_payload_shape(live, idents):
    text = assert_clean(redact(live["C1096"], "call_brief", risk_drivers=["low_seat_use"]), idents)
    data = json.loads(text)
    assert data["plan"] == "Enterprise" and data["seat_utilisation"] == "low"
