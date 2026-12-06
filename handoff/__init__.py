"""Finance change sheet from agreed terms. The tool never writes to Stripe: finance applies this by hand."""
from __future__ import annotations

import pandas as pd

from draft.fill import money

PERIODS = {"annual": 1, "quarterly": 4, "monthly": 12}


def change_sheet(world, agreements) -> pd.DataFrame:
    rows = []
    for cid, ag in sorted(agreements.items()):
        d, a = world.dossiers[cid], world.assessments[cid]
        o = a.offer
        seats = o.seat_option.seats if ag.option == "seat_option" else o.seats
        arr = o.seat_option.arr if ag.option == "seat_option" else o.arr
        sub = seats * o.unit_price * 12
        n = PERIODS[d.billing_frequency]
        lines = [f"Subscription: {o.plan}, {seats} seats x {money(o.unit_price)} x 12 months = {money(sub)}"]
        if o.platform_fee:
            lines.append(f"Platform fee (annual) = {money(o.platform_fee)}")
        lines.append(f"Billing: {d.billing_frequency}, {n} invoice(s) of {money(round(arr / n, 2))}")
        rows.append({
            "customer_id": cid, "customer": d.name, "effective_date": o.effective_date,
            "stripe_plan": o.plan, "stripe_seats": seats, "stripe_unit_price": o.unit_price,
            "stripe_platform_fee": o.platform_fee, "billing_frequency": d.billing_frequency,
            "new_arr": arr, "current_seats": d.seats, "current_unit_price": d.price.effective_per_seat,
            "current_arr": d.arr, "seat_change": seats - d.seats,
            "price_change": round(o.unit_price - d.price.effective_per_seat, 2), "arr_change": arr - d.arr,
            "invoice_lines": " | ".join(lines),
            "email_approved_by": ag.approved_by, "email_approved_at": ag.approved_at,
            "terms_agreed_by": ag.agreed_by, "terms_agreed_at": ag.agreed_at,
            "flags": ag.discount_flag or "",
        })
    cols = ["customer_id", "customer", "effective_date", "stripe_plan", "stripe_seats", "stripe_unit_price",
            "stripe_platform_fee", "billing_frequency", "new_arr", "current_seats", "current_unit_price",
            "current_arr", "seat_change", "price_change", "arr_change", "invoice_lines", "email_approved_by",
            "email_approved_at", "terms_agreed_by", "terms_agreed_at", "flags"]
    return pd.DataFrame(rows, columns=cols)


def change_sheet_markdown(df: pd.DataFrame, as_of: str) -> str:
    out = [f"# Finance change sheet: renewals agreed (as of {as_of})", "",
           "Apply by hand in Stripe. The Renewal Desk does not write to Stripe or HubSpot.", ""]
    if df.empty:
        return "\n".join(out + ["_No agreed terms yet._"])
    for r in df.itertuples():
        out += [f"## {r.customer} ({r.customer_id}): effective {r.effective_date}",
                f"- Stripe subscription: **{r.stripe_plan}, {r.stripe_seats} seats at {money(r.stripe_unit_price)}"
                f"/seat/month**" + (f" + {money(r.stripe_platform_fee)} platform fee" if r.stripe_platform_fee else ""),
                f"- Change: seats {r.current_seats} -> {r.stripe_seats} ({r.seat_change:+d}); price "
                f"{money(r.current_unit_price)} -> {money(r.stripe_unit_price)}; ARR {money(r.current_arr)} -> "
                f"{money(r.new_arr)} ({'+' if r.arr_change >= 0 else '-'}{money(abs(r.arr_change))})",
                *[f"- {x}" for x in r.invoice_lines.split(" | ")],
                f"- Email approved by {r.email_approved_by} at {r.email_approved_at}; terms agreed, recorded by "
                f"{r.terms_agreed_by} at {r.terms_agreed_at}"]
        if r.flags:
            out.append(f"- **FLAG:** {r.flags}. The sent email differs from list terms: confirm the price "
                       f"with the approver before changing Stripe.")
        out.append("")
    return "\n".join(out)
