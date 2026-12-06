"""Guardrail check. Any failure blocks the draft and sends it to the review queue.

Two layers:
1. On the model's own text (before fill-in): no digits, $, % or dates at all, and no numbers,
   money words or months written as words; in emails, no talk of price, cost, free periods,
   credits or quotes; no plan but the account's own; only allowed {{placeholders}}; no URLs or
   emails. Since the model never sees numbers, any number it writes is invented.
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
# Model text: numbers in words are still numbers (CLAUDE.md rule 6). Found in the audit: "twenty of your
# team", "sixty-eight dollars", "the ninth of February" passed the digit-only check and reached one-click
# emails. "one", "first" and "second" are too common in plain English to ban alone; "one" is caught
# before a unit ("one month", "one more seat").
_NUM_WORDS = (r"two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|"
              r"sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
              r"hundred|thousand|million|billion|dozen|third|fourth|fifth|sixth|seventh|eighth|ninth|"
              r"tenth|eleventh|twelfth|thirteenth|fourteenth|fifteenth|sixteenth|seventeenth|eighteenth|"
              r"nineteenth|twentieth|thirtieth")
_UNITS = (r"months?|years?|weeks?|days?|seats?|users?|licen[cs]es?|invoices?|dollars?|cents?|percent|"
          r"quarters?|logins?")
MODEL_NUMBER_PATTERNS = {
    "number word": rf"\b({_NUM_WORDS})(-\w+)?\b",
    "'one' + unit": rf"\b(one|single)\s+(\w+\s+)?({_UNITS})\b",
    "money or percent word": r"\b(dollars?|cents?|percent|per\s*cent|usd|eur|euros?|gbp|bucks)\b",
    "half or multiple": r"\b(half|halve|double|triple|twice)\b",
}
# Month names are dates. Case-sensitive; "May" only where it reads as a month ("in May"), not "you may".
_MONTHS_NOT_MAY = "January|February|March|April|June|July|August|September|October|November|December"
MODEL_DATE_PATTERN = rf"\b({_MONTHS_NOT_MAY})\b|\b(in|by|on|of|until|before|after|from|since|early|late|mid)\s+May\b"
# Email prose may not talk about money at all: the template carries every term. Stricter than
# DISCOUNT_PATTERNS on purpose ("the first month is free" passed those in the audit).
MODEL_MONEY_TALK = {
    "free": r"\bfree\b(?!\s+to\b)|\bon us\b|\bno (extra )?charge\b|\bat no (extra )?cost\b|\bcomplimentary\b",
    "price talk": r"\b(price[sd]?|pricing|costs?|cheap(er|est)?|quot(e|es|ed)|refunds?|rebates?|credits?|"
                  r"discount\w*|savings?|bargain|deal)\b",
    "keep terms": r"\b(keep|hold|lock|freeze|same)\b.{0,25}\b(rate|terms|pricing|price)\b",
    "match": r"\bmatch\w*\b.{0,30}\b(competitor|quote|offer|price|rate|deal)",
    "cover the difference": r"\bcover\w*\b.{0,15}\bdifference\b",
}
PLANS = ("Core", "Growth", "Enterprise")

THREAT_PATTERNS = {  # collections policy: no threats without VP Finance sign-off
    "suspension": r"\bsuspen(d|ded|ding|ds|sion)\b",
    "legal_action": r"\blegal action\b|\bcollections agency\b|\bsolicitor\b",
}


class GuardrailResult(BaseModel):
    passed: bool
    failures: list[str] = Field(default_factory=list)


def _scan(text: str, patterns: dict[str, str]) -> list[str]:
    return [name for name, pat in patterns.items() if re.search(pat, text, re.IGNORECASE)]


def _other_plans(text: str, plan: str | None) -> list[str]:
    """Plan names other than the account's own (case-sensitive: 'Growth', not 'growth')."""
    return [p for p in PLANS if p != plan and re.search(rf"\b{p}\b", text)] if plan else []


def check_model_text(parts: dict[str, str], allowed_slots: Iterable[str], kind: str = "email",
                     plan: str | None = None) -> list[str]:
    """kind='email': customer-facing prose, so no money talk either. kind='brief': internal call prep,
    may discuss price objections, but still no numbers or dates in any form."""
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
        for name, pat in MODEL_NUMBER_PATTERNS.items():
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                fails.append(f"slot '{slot}' contains a {name} ('{m.group(0)}'): model must not write numbers")
        m = re.search(MODEL_DATE_PATTERN, text)
        if m:
            fails.append(f"slot '{slot}' contains a date word ('{m.group(0)}'): model must not write dates")
        if kind == "email":
            for name, pat in MODEL_MONEY_TALK.items():
                m = re.search(pat, text, re.IGNORECASE)
                if m:
                    fails.append(f"slot '{slot}' talks about money ({name}: '{m.group(0)}'): "
                                 "the template carries every term")
        for other in _other_plans(text, plan):
            fails.append(f"slot '{slot}' names the {other} plan; the account is on {plan}")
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
    # The plan named anywhere must be the offer's plan (audit: "Plan: Core" on a Growth renewal passed).
    for other in _other_plans(text.replace(facts.company, ""), facts.plan):
        fails.append(f"names the {other} plan; the offer is {facts.plan}")
    return fails


def run_guardrail(parts: dict[str, str], allowed_slots, subject: str, body: str, facts: Facts,
                  other_names: Iterable[str] = ()) -> GuardrailResult:
    fails = (check_model_text(parts, allowed_slots, kind="email", plan=facts.plan)
             + check_final(subject, body, facts, other_names))
    return GuardrailResult(passed=not fails, failures=fails)
