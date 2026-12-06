"""Local fill-in: real names and numbers go into the draft here, after the model returns.

Every value comes from the dossier and the offer (code), rendered with one formatter so the
guardrail check can recompute exactly what is allowed to appear.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Optional

import pandas as pd
from pydantic import BaseModel

from dossier.model import Dossier
from rules.model import Assessment


def money(x: float) -> str:
    return f"${x:,.0f}" if float(x).is_integer() else f"${x:,.2f}"


def long_date(d: date) -> str:
    return f"{d.strftime('%B')} {d.day}, {d.year}"


class Recipient(BaseModel):
    contact_id: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    role: Optional[str] = None
    note: Optional[str] = None


# Who an email goes to. The executive sponsor for a call; otherwise the billing/admin contact.
ROLE_ORDER = {
    "email": ["Account admin and billing", "Billing contact", "Account admin", "Executive sponsor"],
    "call": ["Executive sponsor", "Account admin and billing", "Account admin", "Billing contact"],
}


def pick_recipient(contacts: pd.DataFrame, customer_id: str, purpose: str) -> Recipient:
    c = contacts[contacts.customer_id == customer_id]
    gone = c[c.status != "active"]
    c = c[c.status == "active"]
    for role in ROLE_ORDER[purpose]:
        hit = c[c.role == role]
        if len(hit):
            r = hit.iloc[0]
            note = (f"Skipped {len(gone)} contact(s) who left the firm" if len(gone) else None)
            return Recipient(contact_id=r.contact_id, first_name=r.first_name, last_name=r.last_name,
                             email=r.email, role=r.role, note=note)
    return Recipient(note="No active contact on file: AM must choose a recipient")


class Facts(BaseModel):
    """Every value the draft may contain, keyed by placeholder."""
    values: dict[str, str]
    list_price: float
    plan: str
    company: str


def _timing_sentences(as_of: date, renewal: date, deadline: date, invoice: date, min_notice: int) -> dict:
    if deadline >= as_of + timedelta(days=min_notice):
        change = (f"If you'd like to change your seat count, let me know by {long_date(deadline)} so we can "
                  "update your renewal invoice.")
        confirm = f"Just reply to confirm by {long_date(deadline)}."
    else:
        change = (f"If you'd like to change your seat count, reply before your renewal on {long_date(renewal)} "
                  "and I'll update your renewal invoice.")
        confirm = f"Just reply to confirm before your renewal on {long_date(renewal)}."
    invoice_note = (f"we'll send the renewal invoice around {long_date(invoice)}" if invoice > as_of
                    else "we'll send the renewal invoice shortly")
    return {"change_request": change, "confirm_request": confirm, "invoice_note": invoice_note}


def build_facts(d: Dossier, a: Assessment, r: Recipient, cfg: dict) -> Facts:
    o = a.offer
    dr = cfg["drafting"]
    deadline = d.renewal_date - timedelta(days=dr["change_deadline_days"])
    invoice = d.renewal_date - timedelta(days=dr["invoice_lead_days"])
    fee = o.platform_fee
    v = {
        "first_name": r.first_name or "there",
        "company": d.name,
        "account_manager": d.account_manager,
        "renewal_date": long_date(d.renewal_date),
        # Code chooses the sentence: a reply-by date only when it leaves real notice; an invoice date
        # only when it is still ahead. Never a date on or before the day the email is written.
        **_timing_sentences(d.as_of, d.renewal_date, deadline, invoice, dr.get("min_notice_days", 7)),
        "plan": o.plan,
        "seats": str(o.seats),
        "unit_price": money(o.unit_price),
        "current_price": money(d.price.effective_per_seat),
        "platform_fee": money(fee),
        "annual_total": money(o.arr),
        "active_users": str(d.usage.active_users) if d.usage.active_users is not None else "",
        "fee_line": f"- Platform fee: {money(fee)} per year\n" if fee else "",
        "fee_phrase": f" plus the {money(fee)} annual platform fee" if fee else "",
    }
    if o.seat_option:
        v["new_seats"] = str(o.seat_option.seats)
        v["new_annual_total"] = money(o.seat_option.arr)
    return Facts(values=v, list_price=o.list_price, plan=o.plan, company=d.name)


_PH = re.compile(r"\{\{(\w+)\}\}")


def fill(text: str, facts: Facts) -> str:
    """Replace {{name}} with its value. Unknown placeholders are left in place so the
    guardrail check catches them."""
    return _PH.sub(lambda m: facts.values.get(m.group(1), m.group(0)), text)
