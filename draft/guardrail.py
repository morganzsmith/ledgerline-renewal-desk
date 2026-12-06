"""Guardrail check. Any failure blocks the draft and sends it to the review queue.

Two layers:
1. On the model's own text (before fill-in): no digits, $, % or dates at all; only allowed
   {{placeholders}}; no URLs or emails. Since the model never sees numbers, any number it writes
   is invented.
2. On the final filled draft: every number, price and date must be one the offer/dossier allows;
   no discount language; no price below list; no unfilled placeholders; no other customer's name;
   no collections threats.
"""
from __future__ import annotations

import re
from typing import Iterable

from pydantic import BaseModel, Field

from draft.fill import Facts

# Placeholders the model may use in each slot (subset of draft.redact.PLACEHOLDERS).
from draft.redact import PLACEHOLDERS  # noqa: E402

MODEL_PLACEHOLDERS = {p.strip("{}") for p in PLACEHOLDERS}

DISCOUNT_PATTERNS = {
    "discount": r"\bdiscount",
    "percent_off": r"\d+\s*%\s*off|percent off|% off",
    "reduced_price": r"\breduc(ed|tion|e)\b.{0,25}\b(price|rate|cost|fee|total|bill)",
    "lower_price": r"\b(lower|cheaper|better|special|preferential|introductory|promotional|loyalty)\s+(price|pricing|rate|deal|offer)",
    "promo": r"\bpromo(tion)?\b|\bcoupon\b|\bvoucher\b",
    "waive": r"\bwaiv(e|ed|er|ing)\b",
    "free_stuff": r"\bfree\s+(month|months|seat|seats|upgrade|period|trial)|\bcomplimentary\b|\bat no (extra )?cost\b",
    "credit": r"\bcredit(s|ed)?\b.{0,20}\b(toward|against|off|on your)",
    "price_lock": r"\bprice (freeze|lock|match|protection)\b|\block in\b.{0,20}\bprice|\bmulti-?year\b",
    "match_competitor": r"\bmatch\b.{0,30}\b(competitor|their price|other quote)",
}
THREAT_PATTERNS = {  # collections policy: no threats without VP Finance sign-off
    "suspension": r"\bsuspen(d|ded|ding|ds|sion)\b",
    "legal_action": r"\blegal action\b|\bcollections agency\b|\bsolicitor\b",
}


class GuardrailResult(BaseModel):
    passed: bool
    failures: list[str] = Field(default_factory=list)


def _scan(text: str, patterns: dict[str, str]) -> list[str]:
    return [name for name, pat in patterns.items() if re.search(pat, text, re.IGNORECASE)]


def check_model_text(parts: dict[str, str], allowed_slots: Iterable[str]) -> list[str]:
    fails = []
    allowed_slots = set(allowed_slots)
    if set(parts) != allowed_slots:
        fails.append(f"model returned slots {sorted(parts)}, expected {sorted(allowed_slots)}")
    for slot, text in parts.items():
        if not isinstance(text, str) or not text.strip():
            fails.append(f"slot '{slot}' is empty")
            continue
        if len(text) > 600:
            fails.append(f"slot '{slot}' is too long ({len(text)} chars)")
        if re.search(r"\d|\$|%", text):
            fails.append(f"slot '{slot}' contains a number, $ or %: model must use placeholders")
        for ph in re.findall(r"\{\{(\w+)\}\}", text):
            if ph not in MODEL_PLACEHOLDERS:
                fails.append(f"slot '{slot}' uses placeholder {{{{{ph}}}}}, not allowed there")
        if re.search(r"\{(?!\{)|(?<!\})\}", re.sub(r"\{\{\w+\}\}", "", text)):
            fails.append(f"slot '{slot}' has a malformed placeholder")
        if re.search(r"https?://|www\.|@", text):
            fails.append(f"slot '{slot}' contains a link or email")
    return fails


_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_NUM_TOKEN = re.compile(
    rf"(?:{_MONTHS})\s+\d{{1,2}}(?:,\s*\d{{4}})?"     # December 9, 2026
    r"|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b"  # 2026-12-09, 12/9/2026
    r"|\$?\d[\d,]*(?:\.\d+)?%?")                      # $15,504  19  10%


def _number_tokens(text: str) -> list[str]:
    return [m.group(0).rstrip(",.") for m in _NUM_TOKEN.finditer(text)]


def check_final(subject: str, body: str, facts: Facts, other_names: Iterable[str] = ()) -> list[str]:
    text = f"{subject}\n{body}"
    fails = []
    if re.search(r"\{\{\w*:?\w+\}\}", text):
        fails.append("unfilled placeholder: " + ", ".join(sorted(set(re.findall(r"\{\{[^}]+\}\}", text)))))
    for name in _scan(text, DISCOUNT_PATTERNS):
        fails.append(f"discount language ({name})")
    for name in _scan(text, THREAT_PATTERNS):
        fails.append(f"collections threat ({name}) needs VP Finance sign-off")

    # Explicit below-list check on any per-seat price.
    for m in re.finditer(r"\$([\d,]+(?:\.\d+)?)\s*(?:per seat|/seat|a seat)", text):
        p = float(m.group(1).replace(",", ""))
        if p < facts.list_price:
            fails.append(f"price ${p:g} per seat is below {facts.plan} list ${facts.list_price:g}")

    # Every number-like token must be one of the allowed rendered values.
    # Compared token by token, so a wrong '$48' can't hide behind an allowed '8'.
    allowed = {t for v in facts.values.values() if v for t in _number_tokens(v)}
    for t in _number_tokens(text):
        if t not in allowed:
            fails.append(f"number or date not in the offer: '{t}'")

    for n in other_names:
        if n and n != facts.company and len(n) > 4 and n in text:
            fails.append("mentions another customer's name")
            break
    return fails


def run_guardrail(parts: dict[str, str], allowed_slots, subject: str, body: str, facts: Facts,
                  other_names: Iterable[str] = ()) -> GuardrailResult:
    fails = check_model_text(parts, allowed_slots) + check_final(subject, body, facts, other_names)
    return GuardrailResult(passed=not fails, failures=fails)
