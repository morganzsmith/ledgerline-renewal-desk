"""Search and filter helpers for the Renewal queue and Ready to send pages (UI-free, tested)."""
from __future__ import annotations

import re

FLAG_ORDER = ["Enterprise", "Top 50", "Growth 25+", "Dispute", "Escalation", "Overdue", "Paid but unmatched",
              "Late payer (12m)", "2024 price → uplift", "Custom price", "Low seat use", "Usage falling",
              "Competitor mention", "Data issue"]


def account_flags(d, a, cfg: dict) -> list[str]:
    """Plain-language flags for one renewal. Order follows FLAG_ORDER."""
    hit = {h.code for h in a.hits}
    f = {
        "Enterprise": d.is_enterprise,
        "Top 50": d.is_top_n,
        "Growth 25+": d.is_growth_over_threshold,
        "Dispute": bool(d.dispute),
        "Escalation": bool(d.escalation),
        "Overdue": bool(d.overdue_invoices),
        "Paid but unmatched": bool(d.unmatched_payments),
        "Late payer (12m)": d.late_payments_last_12m > 0,
        "2024 price → uplift": d.price.uplift_due,
        "Custom price": d.price.price_table == "custom",
        "Low seat use": bool(hit & {"low_seat_use", "very_low_seat_use"}),
        "Usage falling": "usage_falling" in hit,
        "Competitor mention": bool(d.competitor_mentions),
        "Data issue": bool(d.data_issues),
    }
    out = [k for k in FLAG_ORDER if f[k]]
    if "Top 50" in out:
        out[out.index("Top 50")] = f"Top {cfg['top_n_by_arr']}"
    return out


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9@.]+", " ", str(s).lower()).strip()


def matches(query: str, *fields) -> bool:
    """Every word of the query must appear in at least one field (case- and punctuation-insensitive).
    Empty query matches everything. Runs locally: nothing is sent anywhere."""
    words = _norm(query).split()
    if not words:
        return True
    hay = " ".join(_norm(f) for f in fields if f is not None)
    return all(w in hay for w in words)


def any_flag(flags: list[str], wanted: list[str]) -> bool:
    """No flag filter selected = keep everything; otherwise keep rows with ANY of the selected flags."""
    if not wanted:
        return True
    norm = {x.split(" ")[0] if x.startswith("Top ") else x for x in flags}
    return any((w.split(" ")[0] if w.startswith("Top ") else w) in norm for w in wanted)
