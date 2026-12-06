"""The ONLY shape of data that may be sent to an AI model.

Allowlist, not blocklist: `RedactedPayload` forbids extra fields, and every field is either an
enum/band or a fixed placeholder name. It deliberately carries:
  - no customer name, contact name, email, AM name, website, industry, country or headcount
  - no customer_id, invoice, payment, ticket or opportunity identifiers (a random per-call token instead)
  - no ticket text, subjects or quotes
  - no customer-specific numbers (seats, prices, ARR, dates). The model writes {{placeholders}};
    code fills the real values in locally after the model returns (CLAUDE.md rules 5 and 6).
"""
from __future__ import annotations

import json
import re
import secrets
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict

from dossier.model import Dossier


class Band(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"
    unknown = "unknown"


class Trend(str, Enum):
    falling = "falling"
    flat = "flat"
    rising = "rising"
    unknown = "unknown"


# Placeholders the model may use. Each is filled in locally from the dossier/offer.
PLACEHOLDERS = [
    "{{first_name}}", "{{company}}", "{{account_manager}}", "{{renewal_date}}", "{{plan}}",
    "{{seats}}", "{{new_seats}}", "{{unit_price}}", "{{platform_fee}}", "{{annual_total}}",
    "{{active_users}}", "{{change_deadline}}",
]


class RedactedPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    token: str                                    # random per call; mapping stays local
    template_variant: Literal["standard", "price_uplift", "seat_change", "call_invitation", "call_brief"]
    plan: Literal["Core", "Growth", "Enterprise"]
    billing_frequency: Literal["annual", "quarterly", "monthly"]
    renewal_timing: Literal["under_30_days", "30_to_60_days", "60_to_90_days"]
    seat_utilisation: Band
    usage_trend: Trend
    nps: Literal["promoter", "passive", "detractor", "none"]
    nps_trend: Trend
    price_change: Literal["none", "uplift_to_2025_list"]
    seat_change: Literal["none", "add", "reduce"]
    risk_drivers: list[str] = []                  # fixed rule codes from rules/ (Phase 2), never free text
    placeholders: list[str] = PLACEHOLDERS


def _band_util(u: float | None) -> Band:
    if u is None:
        return Band.unknown
    return Band.low if u < 0.6 else Band.high if u > 0.9 else Band.medium


def _trend(x: float | None, tol: float = 0.1) -> Trend:
    if x is None:
        return Trend.unknown
    return Trend.falling if x < -tol else Trend.rising if x > tol else Trend.flat


def _nps(score: float | None) -> str:
    if score is None:
        return "none"
    return "promoter" if score >= 9 else "passive" if score >= 7 else "detractor"


def redact(d: Dossier, template_variant: str, seat_change: str = "none",
           risk_drivers: list[str] | None = None) -> RedactedPayload:
    t = d.days_to_renewal
    return RedactedPayload(
        token=secrets.token_hex(4),
        template_variant=template_variant,
        plan=d.plan,
        billing_frequency=d.billing_frequency,
        renewal_timing="under_30_days" if t < 30 else "30_to_60_days" if t < 60 else "60_to_90_days",
        seat_utilisation=_band_util(d.usage.seat_utilisation),
        usage_trend=_trend(d.usage.active_users_change_3m),
        nps=_nps(d.nps_latest),
        nps_trend=_trend(d.nps_change, tol=0.5),
        price_change="uplift_to_2025_list" if d.price.uplift_due else "none",
        seat_change=seat_change,
        risk_drivers=list(risk_drivers or []),
    )


# Last line of defence: scan the serialised payload for anything shaped like an identifier.
_FORBIDDEN_SHAPES = {
    "email": r"[\w.+-]+@[\w-]+\.[\w.]+",
    "customer_id": r"\bC\d{4}\b",
    "invoice_id": r"\bINV-?\d+",
    "payment_id": r"\bPAY-\d+",
    "ticket_id": r"\bT\d{6}\b",
    "opportunity_id": r"\bOPP-\d+",
    "contact_id": r"\bP\d{4}\b",
    "money_or_number": r"\$|\b\d{2,}\b",   # no customer numbers at all: placeholders only
    "date": r"\b\d{4}-\d{2}-\d{2}\b",
}


class RedactionError(RuntimeError):
    pass


def assert_clean(payload: RedactedPayload, known_identifiers: set[str] = frozenset()) -> str:
    """Serialise and verify. Returns the JSON that may be sent. Raises if anything leaks."""
    if not isinstance(payload, RedactedPayload):
        raise RedactionError("only RedactedPayload may be sent to the model")
    text = json.dumps(payload.model_dump(mode="json"), sort_keys=True)
    scan = text.replace(payload.token, "")
    for name, pat in _FORBIDDEN_SHAPES.items():
        if re.search(pat, scan):
            raise RedactionError(f"payload contains a {name}")
    low = scan.lower()
    for ident in known_identifiers:
        if ident and len(ident) > 3 and ident.lower() in low:
            raise RedactionError("payload contains a known customer identifier")
    return text


def known_identifiers(dr) -> set[str]:
    """Every name/email/website in the data room that must never reach the model."""
    ids: set[str] = set()
    cu, ct = dr.customers, dr.contacts
    ids |= set(cu.name.dropna()) | set(cu.get("website", []).dropna()) | set(cu.account_manager.dropna())
    ids |= set(ct.email.dropna()) | set((ct.first_name + " " + ct.last_name).dropna())
    ids |= set(ct.last_name.dropna())
    ids |= set(dr.tickets.requester_name.dropna()) | set(dr.tickets.requester_email.dropna())
    return ids
