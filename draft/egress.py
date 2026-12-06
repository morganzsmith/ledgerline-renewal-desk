"""The single gate in front of any AI model call. Fails closed.

Live calls are refused unless config says ai.mode == "live" AND either the data is the
fictional Scaleworks data room, or Legal has recorded an approval reference for real records.
Every payload must pass `assert_clean` here, whoever calls it.
"""
from __future__ import annotations

from draft.redact import RedactedPayload, assert_clean


class EgressBlocked(RuntimeError):
    pass


def live_calls_allowed(cfg: dict) -> tuple[bool, str]:
    ai = cfg.get("ai", {})
    if ai.get("mode") != "live":
        return False, "ai.mode is not 'live' (mock mode: nothing leaves the machine)"
    if ai.get("data_source") == "data_room_fictional":
        return True, "fictional data room: build and test only"
    if ai.get("data_source") == "real_customer_records" and ai.get("legal_approval_reference"):
        return True, f"Legal approval {ai['legal_approval_reference']}"
    return False, ("real customer records and no Legal approval reference: Legal has not approved "
                   "any AI vendor (CLAUDE.md rule 5)")


def prepare_outbound(payload: RedactedPayload, cfg: dict, known_identifiers: set[str]) -> str:
    """Return the exact JSON that will be sent, or raise EgressBlocked."""
    ok, why = live_calls_allowed(cfg)
    if not ok:
        raise EgressBlocked(why)
    return assert_clean(payload, known_identifiers)
