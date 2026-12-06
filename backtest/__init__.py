"""Backtest: run the rules as of 90 days before each historical renewal and compare with what happened.

Outcomes (from data dated AFTER the as-of date, never used as inputs):
- churn:          the customer did not renew (churn_date = term end + 1; no next term)
- seat_cut:       the next term has fewer seats
- late_payment:   an invoice issued in the first N days of the new term was paid (bank/Stripe received
                  date) more than 7 days after its due date, is still unpaid more than 7 days past due at
                  the data snapshot, or was written off. Uses payments.received_date, NOT invoices.paid_date
                  (finance's application date, up to 23 days later).
- dispute:        a billing-dispute ticket (same local rules) created within the dispute window around the
                  renewal. Only observable where ticket history covers the whole window (Jul-Oct 2026).
- clean:          renewed, no late payment, and no dispute where observable (Maya's success measure).
- bad:            churn OR seat cut OR late payment OR dispute.
"""
from __future__ import annotations

import pandas as pd

from dossier import build_dossiers
from dossier.ticket_rules import dispute_reasons, is_dispute_scope
from rules import assess


def historical_renewals(dr, cfg) -> pd.DataFrame:
    b = cfg["backtest"]
    co = dr.contracts.sort_values(["customer_id", "term_start"]).copy()
    co["renewal_date"] = co.term_end + pd.Timedelta(days=1)
    nxt = co.groupby("customer_id").shift(-1)
    co["next_seats"], co["next_start"], co["next_price"] = nxt.seats, nxt.term_start, nxt.price_per_seat_per_month
    r = co[(co.renewal_date >= b["start"]) & (co.renewal_date <= b["end"])].copy()
    churn = dr.customers.set_index("customer_id").churn_date
    r["churn"] = r.next_start.isna() & (r.customer_id.map(churn) == r.renewal_date)
    r["no_next_term_unexplained"] = r.next_start.isna() & ~r.churn
    r["seat_cut"] = r.next_seats.notna() & (r.next_seats < r.seats)
    return r[["customer_id", "renewal_date", "plan", "seats", "arr", "price_per_seat_per_month", "churn",
              "seat_cut", "next_seats", "next_price", "no_next_term_unexplained"]]


def _late_payment(dr, cfg, cid, renewal: pd.Timestamp, snapshot: pd.Timestamp):
    """Returns (late: bool|None, observable: bool)."""
    win = cfg["backtest"]["late_payment_window_days"]
    od = cfg["overdue_days"]
    inv = dr.invoices[(dr.invoices.customer_id == cid) & (dr.invoices.issue_date >= renewal)
                      & (dr.invoices.issue_date < renewal + pd.Timedelta(days=win))]
    if inv.empty:
        return None, False
    pay = dr.payments.set_index("invoice_id").received_date
    late, observable = False, True
    for i in inv.itertuples():
        if i.status == "written_off":
            late = True
            continue
        rec = pay.get(i.invoice_id)
        if rec is not None and pd.notna(rec):
            late |= (rec - i.due_date).days > od
        elif (snapshot - i.due_date).days > od:
            late = True          # still unpaid well past due
        else:
            observable = False   # not yet due + 7 at snapshot: can't tell
    return late, observable


def _dispute(dr, cid, renewal, cfg):
    lo, hi = cfg["backtest"]["dispute_window"]
    start, end = renewal + pd.Timedelta(days=lo), renewal + pd.Timedelta(days=hi)
    t0, t1 = dr.tickets.created_at.min().normalize(), dr.tickets.created_at.max().normalize()
    if start < t0 or end > t1:
        return None, False
    t = dr.tickets[(dr.tickets.customer_id == cid) & (dr.tickets.created_at >= start)
                   & (dr.tickets.created_at <= end + pd.Timedelta(days=1))]
    hit = any(is_dispute_scope(x.category) and dispute_reasons(x.subject, x.body) for x in t.itertuples())
    return hit, True


def run_backtest(dr, cfg, progress=None) -> pd.DataFrame:
    r = historical_renewals(dr, cfg)
    snapshot = pd.Timestamp(cfg["data_snapshot_date"])
    days = cfg["renewal_window_days"]
    rows = []
    groups = list(r.groupby("renewal_date"))
    for k, (rd, grp) in enumerate(groups):
        as_of = rd - pd.Timedelta(days=days)
        ds = {d.customer_id: d for d in build_dossiers(as_of, dr, cfg, customer_ids=set(grp.customer_id))}
        for x in grp.itertuples():
            d = ds.get(x.customer_id)
            if d is None:
                continue  # not active/visible at as-of (e.g. signed after as-of)
            a = assess(d, cfg)
            late, late_obs = _late_payment(dr, cfg, x.customer_id, rd, snapshot) if not x.churn else (None, False)
            disp, disp_obs = _dispute(dr, x.customer_id, rd, cfg)
            row = {
                "customer_id": x.customer_id, "renewal_date": rd.date(), "as_of": as_of.date(),
                "year": rd.year, "plan": d.plan, "seats": d.seats, "arr": d.arr,
                "risk_score": a.risk_score, "risk_band": a.risk_band, "next_action": a.next_action.value,
                "price_table": d.price.price_table, "uplift_due": d.price.uplift_due,
                "uplift_arr_delta": (a.offer.arr - d.arr) if d.price.uplift_due else 0.0,
                "next_price": x.next_price,
                "has_usage": d.usage.months_available >= 4, "has_nps": d.nps_latest is not None,
                "has_tickets": bool(d.data_coverage.get("tickets")),
                "churn": bool(x.churn), "seat_cut": bool(x.seat_cut),
                "late_payment": late, "late_observable": late_obs,
                "dispute": disp, "dispute_observable": disp_obs,
                "unexplained_no_next_term": bool(x.no_next_term_unexplained),
            }
            for h in a.hits:
                row[f"sig_{h.code}"] = True
            # Candidate signal NOT in the rules: paid late in the 12 months before as-of.
            row["cand_paid_late_last_12m"] = _paid_late_before(dr, cfg, x.customer_id, as_of)
            rows.append(row)
        if progress:
            progress((k + 1) / len(groups))
    df = pd.DataFrame(rows)
    sig_cols = [c for c in df.columns if c.startswith("sig_")]
    df[sig_cols] = df[sig_cols].fillna(False).astype(bool)
    df["late_bad"] = df.late_payment.fillna(False).astype(bool)
    df["dispute_bad"] = df.dispute.fillna(False).astype(bool)
    df["bad"] = df.churn | df.seat_cut | df.late_bad | df.dispute_bad
    df["clean"] = ~df.churn & ~df.late_bad & ~df.dispute_bad
    df["outcome_complete"] = df.churn | df.late_observable
    return df


def _paid_late_before(dr, cfg, cid, as_of: pd.Timestamp) -> bool:
    """Point-in-time: only payments received on or before as-of, invoices due in the prior 12 months."""
    inv = dr.invoices[(dr.invoices.customer_id == cid) & (dr.invoices.due_date <= as_of)
                      & (dr.invoices.due_date > as_of - pd.Timedelta(days=365))]
    if inv.empty:
        return False
    pay = dr.payments[dr.payments.received_date <= as_of].set_index("invoice_id").received_date
    od = cfg["overdue_days"]
    for i in inv.itertuples():
        rec = pay.get(i.invoice_id)
        if rec is not None and pd.notna(rec):
            if (rec - i.due_date).days > od:
                return True
        elif (as_of - i.due_date).days > od:
            return True
    return False


from backtest.report import hours_saved, summarise  # noqa: E402,F401
