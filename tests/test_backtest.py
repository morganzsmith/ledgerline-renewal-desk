"""Backtest: no future data leaks into an as-of run; outcome definitions; hours-saved maths."""
import dataclasses

import pandas as pd
import pytest

from backtest import _late_payment, historical_renewals
from backtest.report import auc, hours_saved
from dossier import build_dossiers
from rules import assess


def truncate(dr, as_of):
    """A copy of the data room as it would have looked on as_of: later rows removed, later
    resolutions/payments/applications/closes blanked."""
    t = pd.Timestamp(as_of)
    eod = t + pd.Timedelta(days=1)
    tk = dr.tickets[dr.tickets.created_at < eod].copy()
    tk.loc[tk.resolved_at >= eod, "resolved_at"] = pd.NaT
    inv = dr.invoices[dr.invoices.issue_date <= t].copy()
    late = inv.paid_date > t
    inv.loc[late, "paid_date"] = pd.NaT
    inv.loc[late, "status"] = "open"
    pay = dr.payments[dr.payments.received_date <= t].copy()
    pay.loc[pay.applied_date > t, "applied_date"] = pd.NaT
    op = dr.opportunities[dr.opportunities.created_date <= t].copy()
    op.loc[op.close_date > t, "close_date"] = pd.NaT
    return dataclasses.replace(
        dr, contracts=dr.contracts[dr.contracts.term_start <= t], usage=dr.usage[dr.usage.month_end <= t],
        tickets=tk, invoices=inv, payments=pay, opportunities=op,
        nps=dr.nps[dr.nps.responded_on <= t], reviews=dr.reviews[dr.reviews.posted_on <= t])


@pytest.mark.parametrize("as_of", ["2023-10-02", "2025-03-15", "2026-06-01"])
def test_no_future_data_leaks(dr, cfg, as_of):
    full = {d.customer_id: d for d in build_dossiers(as_of, dr, cfg)}
    cut = {d.customer_id: d for d in build_dossiers(as_of, truncate(dr, as_of), cfg)}
    assert full and set(full) == set(cut)
    for cid in full:
        a, b = assess(full[cid], cfg), assess(cut[cid], cfg)
        assert (a.risk_score, a.next_action, a.offer.arr) == (b.risk_score, b.next_action, b.offer.arr), cid
        assert [h.code for h in a.hits] == [h.code for h in b.hits], cid


def test_churn_and_seat_cut_from_contract_history(dr, cfg):
    r = historical_renewals(dr, cfg)
    churned = r[r.churn]
    assert len(churned) and churned.next_seats.isna().all()
    cut = r[r.seat_cut]
    assert (cut.next_seats < cut.seats).all()
    assert not r.no_next_term_unexplained.any()


def test_late_payment_uses_received_date_not_paid_date(dr, cfg):
    """invoices.paid_date is finance's posting date (up to 23 days after the money arrived).
    Find an invoice paid on time by received_date but 'late' by paid_date: it must not count as late."""
    inv = dr.invoices.merge(dr.payments[["invoice_id", "received_date"]], on="invoice_id")
    od = cfg["overdue_days"]
    x = inv[((inv.received_date - inv.due_date).dt.days <= od) & ((inv.paid_date - inv.due_date).dt.days > od)
            & (inv.status == "paid")]
    assert len(x), "data room has no such invoice"
    hits = 0
    for i in x.itertuples():
        renewal = i.issue_date  # treat the invoice as the first of a new term
        other = dr.invoices[(dr.invoices.customer_id == i.customer_id) & (dr.invoices.issue_date >= renewal)
                            & (dr.invoices.issue_date < renewal + pd.Timedelta(days=cfg["backtest"]["late_payment_window_days"]))]
        if len(other) == 1:
            late, obs = _late_payment(dr, cfg, i.customer_id, renewal, pd.Timestamp(cfg["data_snapshot_date"]))
            assert obs and late is False, i.invoice_id
            hits += 1
    assert hits


def test_auc():
    assert auc([1, 2, 3, 4], [0, 0, 1, 1]) == 1.0
    assert auc([4, 3, 2, 1], [0, 0, 1, 1]) == 0.0
    assert auc([1, 1, 1, 1], [0, 1, 0, 1]) == 0.5


def test_hours_saved_maths(cfg):
    h = hours_saved({"send": 1}, cfg)
    per_month = cfg["hours_saved"]["renewals_per_month"]
    wk = cfg["hours_saved"]["weeks_per_month"]
    exp_tool = cfg["hours_saved"]["minutes_with_tool"]["send"] * per_month / 60 / wk
    assert h["hours_per_week_with_tool"] == round(exp_tool, 1)
    assert h["hours_saved_per_week"] == round(cfg["hours_saved"]["team_hours_per_week_today"] - exp_tool, 1)
    # all-hold queue saves less than all-send
    assert hours_saved({"hold": 1}, cfg)["hours_saved_per_week"] < h["hours_saved_per_week"]


def test_late_payment_history_is_point_in_time_and_uses_received_date(dr, cfg):
    from dossier.finance import late_payments_last_12m
    od = cfg["overdue_days"]
    inv = dr.invoices.merge(dr.payments[["invoice_id", "received_date"]], on="invoice_id")
    x = inv[(inv.received_date - inv.due_date).dt.days > od].iloc[0]
    cust = dr.invoices[dr.invoices.invoice_id == x.invoice_id]
    # the day after it fell 7+ days late: counts even though the money hadn't arrived yet
    day = x.due_date + pd.Timedelta(days=od + 1)
    assert late_payments_last_12m(cust, dr.payments, day, od) == 1
    # after the money arrived it still counts (paid late)
    assert late_payments_last_12m(cust, dr.payments, x.received_date + pd.Timedelta(days=1), od) == 1
    # before it was due: nothing
    assert late_payments_last_12m(cust, dr.payments, x.due_date - pd.Timedelta(days=1), od) == 0
    # more than 12 months later: out of the window
    assert late_payments_last_12m(cust, dr.payments, x.due_date + pd.Timedelta(days=400), od) == 0
    ok = inv[((inv.received_date - inv.due_date).dt.days <= od) & ((inv.paid_date - inv.due_date).dt.days > od)].iloc[0]
    one = dr.invoices[dr.invoices.invoice_id == ok.invoice_id]
    assert late_payments_last_12m(one, dr.payments, ok.paid_date + pd.Timedelta(days=1), od) == 0


def test_late_payment_history_adds_risk_and_note_but_never_changes_action(live, cfg):
    import copy
    c0 = copy.deepcopy(cfg)
    c0["rules"]["points"]["late_payment_history"] = 0
    flagged = [d for d in live.values() if d.late_payments_last_12m]
    assert flagged
    for d in flagged:
        a, b = assess(d, cfg), assess(d, c0)
        assert a.next_action == b.next_action
        assert any(h.code == "late_payment_history" for h in a.hits)
        assert any("History of late payment" in n for n in a.finance_notes)
        assert a.risk_score >= b.risk_score
