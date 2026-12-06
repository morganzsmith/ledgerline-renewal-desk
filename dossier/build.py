"""build_dossiers(as_of): one Dossier per account renewing within the window after `as_of`.

Point-in-time: nothing here reads data dated after `as_of`. For `as_of` on or after the data
snapshot date, account state (plan, seats, ARR, renewal date, top-N rank) comes from
customers.csv, as CLAUDE.md requires, and is checked against contracts.csv. For earlier dates,
customers.csv is a future snapshot, so state comes from the contract term in force at `as_of`.
The account manager always comes from customers.csv (no history of reassignments exists).
"""
from __future__ import annotations

import re
from datetime import date

import pandas as pd

from dossier.finance import invoice_states, late_payments_last_12m
from dossier.model import (ContractHistory, Dossier, InvoiceLine, TicketHit, UsageSignals)
from dossier.pricing import check_price
from dossier.ticket_rules import (competitor_mentions, dispute_reasons, escalation_reasons,
                                  is_dispute_scope)
from ingest import DataRoom
from settings import load_config


def _ts(d) -> pd.Timestamp:
    return pd.Timestamp(d).normalize()


def account_state(dr: DataRoom, as_of, cfg: dict) -> pd.DataFrame:
    """Active accounts at `as_of` with plan, seats, arr, price, renewal_date, account_manager."""
    as_of = _ts(as_of)
    snapshot = _ts(cfg["data_snapshot_date"])
    co = dr.contracts
    in_force = co[(co.term_start <= as_of) & (co.term_end >= as_of)]
    in_force = in_force.sort_values("term_start").groupby("customer_id").tail(1)
    cu = dr.customers.set_index("customer_id")

    if as_of >= snapshot:
        active = cu[cu.status == "active"]
        st = pd.DataFrame({
            "customer_id": active.index, "plan": active.plan.values,
            "seats": active.current_seats.values, "arr": active.current_arr.values.astype(float),
            "renewal_date": active.renewal_date.values, "source": "customers.csv",
        })
    else:
        alive = cu[(cu.signup_date <= as_of) & (cu.churn_date.isna() | (cu.churn_date > as_of))]
        f = in_force[in_force.customer_id.isin(alive.index)]
        st = pd.DataFrame({
            "customer_id": f.customer_id.values, "plan": f.plan.values, "seats": f.seats.values,
            "arr": f.arr.values.astype(float),
            "renewal_date": (f.term_end + pd.Timedelta(days=1)).values, "source": "contracts.csv",
        })
    st = st.merge(in_force[["customer_id", "term_start", "term_end", "price_per_seat_per_month",
                            "platform_fee", "arr", "plan", "seats", "change_type", "prior_arr"]]
                  .rename(columns={"arr": "contract_arr", "plan": "contract_plan",
                                   "seats": "contract_seats"}),
                  on="customer_id", how="left")
    st["account_manager"] = st.customer_id.map(cu.account_manager)
    st["name"] = st.customer_id.map(cu.name)
    st["billing_frequency"] = st.customer_id.map(cu.billing_frequency)
    st["payment_method"] = st.customer_id.map(cu.payment_method)
    return st


def rank_top_n(state: pd.DataFrame, n: int) -> pd.DataFrame:
    """Rank by ARR, descending. Ties at the cutoff are all included (so the group can exceed n)."""
    s = state.copy()
    s["arr_rank"] = s.arr.rank(method="min", ascending=False).astype(int)
    s["is_top_n"] = s.arr_rank <= n
    return s


def renewal_window(state: pd.DataFrame, as_of, days: int) -> pd.DataFrame:
    as_of = _ts(as_of)
    rd = pd.to_datetime(state.renewal_date)
    return state[(rd > as_of) & (rd <= as_of + pd.Timedelta(days=days))]


def _usage(dr: DataRoom, cid: str, as_of: pd.Timestamp) -> UsageSignals:
    u = dr.usage[(dr.usage.customer_id == cid) & (dr.usage.month_end <= as_of)].sort_values("month")
    if u.empty:
        return UsageSignals(months_available=0)
    last = u.iloc[-1]

    def chg(col, k):
        if len(u) <= k:
            return None
        prev = u.iloc[-1 - k][col]
        return None if prev == 0 else round((last[col] - prev) / prev, 3)

    return UsageSignals(
        months_available=len(u), latest_month=last.month,
        seats_licensed=int(last.seats_licensed), active_users=int(last.active_users),
        seat_utilisation=round(last.active_users / last.seats_licensed, 3) if last.seats_licensed else None,
        active_users_change_3m=chg("active_users", 3), active_users_change_6m=chg("active_users", 6),
        logins_change_3m=chg("logins", 3), logins_change_6m=chg("logins", 6),
    )


def _contract_history(dr: DataRoom, cid: str, row) -> ContractHistory:
    terms = dr.contracts[dr.contracts.customer_id == cid].sort_values("term_start")
    cur = terms[terms.term_start == row.term_start]
    prev = terms[terms.term_end < row.term_start].tail(1)
    h = ContractHistory(term_start=row.term_start.date(), term_end=row.term_end.date(),
                        change_type_raw=str(row.change_type),
                        prior_arr=None if pd.isna(row.prior_arr) else float(row.prior_arr))
    if len(prev) and len(cur):
        p, c = prev.iloc[0], cur.iloc[0]
        h.prior_seats = int(p.seats)
        h.prior_price_per_seat = float(p.price_per_seat_per_month)
        # bool(): pandas comparisons give numpy bools, which break JSON output (cli.py dossier crashed)
        h.price_rise = bool(c.price_per_seat_per_month > p.price_per_seat_per_month)
        h.seat_cut = bool(c.seats < p.seats)
        h.plan_change = c.plan != p.plan
        h.seats_change = int(c.seats - p.seats)
    return h


def _nps(dr: DataRoom, cid: str, as_of: pd.Timestamp):
    n = dr.nps[(dr.nps.customer_id == cid) & (dr.nps.responded_on <= as_of)]
    if n.empty:
        return None, None, None, None
    by = n.groupby("survey").score.mean().sort_index()
    latest = round(float(by.iloc[-1]), 1)
    prev = round(float(by.iloc[-2]), 1) if len(by) > 1 else None
    return latest, by.index[-1], prev, (None if prev is None else round(latest - prev, 1))


def build_dossiers(as_of, dr: DataRoom, cfg: dict | None = None,
                   customer_ids: set[str] | None = None) -> list[Dossier]:
    cfg = cfg or load_config()
    as_of = _ts(as_of)
    as_of_eod = as_of + pd.Timedelta(hours=23, minutes=59, seconds=59)  # tickets have times

    state = rank_top_n(account_state(dr, as_of, cfg), cfg["top_n_by_arr"])
    window = renewal_window(state, as_of, cfg["renewal_window_days"])
    if customer_ids is not None:  # backtest: only the accounts it needs (rank is still over everyone)
        window = window[window.customer_id.isin(customer_ids)]

    inv, _ = invoice_states(dr.invoices, dr.payments, as_of, cfg["overdue_days"])
    tk = dr.tickets[dr.tickets.created_at <= as_of_eod]
    tk = tk.assign(open_at=tk.resolved_at.isna() | (tk.resolved_at > as_of_eod))
    opps = dr.opportunities
    open_renewals = opps[(opps.type == "Renewal") & (opps.created_date <= as_of)
                         & (opps.close_date.isna() | (opps.close_date > as_of))]
    live = as_of >= _ts(cfg["data_snapshot_date"])
    thr = cfg["growth_call_seat_threshold"]
    lookback = pd.Timedelta(days=cfg["dispute_lookback_days"])

    out: list[Dossier] = []
    for r in window.itertuples():
        cid = r.customer_id
        issues: list[str] = []
        if pd.isna(r.term_start):
            issues.append("no contract term in force at as-of; skipped")
            continue
        renewal = pd.Timestamp(r.renewal_date)
        expected = r.term_end + pd.Timedelta(days=1)
        if renewal != expected:
            issues.append(f"renewal_date {renewal.date()} != contract term_end+1 {expected.date()}")
        if r.source == "customers.csv":
            if r.plan != r.contract_plan:
                issues.append(f"plan {r.plan} != contract plan {r.contract_plan}")
            if int(r.seats) != int(r.contract_seats):
                issues.append(f"seats {r.seats} != contract seats {r.contract_seats}")
            if float(r.arr) != float(r.contract_arr):
                issues.append(f"current_arr {r.arr} != contract arr {r.contract_arr}")

        is_ent = r.plan == "Enterprise"
        is_growth_big = r.plan == "Growth" and int(r.seats) >= thr
        call_reasons = []
        if is_ent:
            call_reasons.append("Enterprise plan")
        if r.is_top_n:
            call_reasons.append(f"Top {cfg['top_n_by_arr']} by ARR (rank {r.arr_rank})")
        if is_growth_big:
            call_reasons.append(f"Growth with {int(r.seats)} seats (>= {thr})")

        price = check_price(r.plan, float(r.arr), int(r.seats), renewal.date(), cfg["pricing"])
        if price.price_table == "custom":
            issues.append(f"effective price ${price.effective_per_seat}/seat fits neither price table")
        if price.below_min_seats:
            issues.append(f"{int(r.seats)} seats is below the {r.plan} minimum of "
                          f"{cfg['pricing']['min_seats'][r.plan]}")

        # Tickets
        t = tk[tk.customer_id == cid]
        open_t = t[t.open_at]
        disputes, escalations, comps = [], [], []
        for x in t.itertuples():
            if is_dispute_scope(x.category):
                rs = dispute_reasons(x.subject, x.body)
                if rs and (x.open_at or x.created_at >= as_of - lookback):
                    disputes.append(TicketHit(ticket_id=x.ticket_id, created=x.created_at.date(),
                                              open_at_as_of=bool(x.open_at), reasons=rs,
                                              invoices_named=sorted(set(re.findall(r"INV-\d+", f"{x.subject} {x.body}")))))
            if x.open_at:
                es = escalation_reasons(x.subject, x.body, x.priority)
                if es:
                    escalations.append(TicketHit(ticket_id=x.ticket_id, created=x.created_at.date(),
                                                 open_at_as_of=True, reasons=es))
            comps += competitor_mentions(f"{x.subject}\n{x.body}", cfg["competitors"])

        # Finance
        ci = inv[inv.customer_id == cid]
        od = ci[ci.overdue]
        um = ci[ci.state == "paid_unmatched"]

        disputed = {i: t.ticket_id for t in disputes for i in t.invoices_named}

        def lines(df):
            return [InvoiceLine(disputed_in_ticket=disputed.get(i.invoice_id), invoice_id=i.invoice_id, amount=float(i.amount),
                                due_date=i.due_date.date(), days_past_due=int(i.days_past_due),
                                state=i.state, payment_id=i.matched_payment_id,
                                match_how=i.match_how, match_alternatives=list(i.match_alternatives))
                    for i in df.itertuples()]
        wo = ci[(ci.state == "written_off") & (ci.paid_date > as_of - pd.Timedelta(days=365))]

        # Opportunities and competitors
        o = open_renewals[open_renewals.customer_id == cid].sort_values("created_date")
        comp_opps = opps[(opps.customer_id == cid) & opps.competitor.notna() & (opps.created_date <= as_of)]
        comps += list(comp_opps.competitor)

        nps_latest, nps_survey, nps_prev, nps_chg = _nps(dr, cid, as_of)

        out.append(Dossier(
            as_of=as_of.date(), customer_id=cid, name=r.name, account_manager=r.account_manager,
            plan=r.plan, seats=int(r.seats), arr=float(r.arr),
            price_per_seat=float(r.price_per_seat_per_month), platform_fee=float(r.platform_fee),
            billing_frequency=r.billing_frequency, payment_method=r.payment_method,
            renewal_date=renewal.date(), days_to_renewal=int((renewal - as_of).days),
            arr_rank=int(r.arr_rank), is_top_n=bool(r.is_top_n), is_enterprise=is_ent,
            is_growth_over_threshold=is_growth_big, call_account=bool(call_reasons),
            call_reasons=call_reasons,
            usage=_usage(dr, cid, as_of), contract=_contract_history(dr, cid, r), price=price,
            open_tickets=len(open_t),
            open_tickets_by_priority={k: int(v) for k, v in open_t.priority.value_counts().items()},
            oldest_open_ticket_days=(int((as_of - open_t.created_at.min().normalize()).days)
                                     if len(open_t) else None),
            dispute=bool(disputes), dispute_tickets=disputes,
            escalation=bool(escalations), escalation_tickets=escalations,
            overdue=bool(len(od)), overdue_invoices=lines(od), overdue_amount=float(od.amount.sum()),
            unmatched_payments=lines(um), written_off_last_12m=float(wo.amount.sum()),
            late_payments_last_12m=late_payments_last_12m(
                dr.invoices[dr.invoices.customer_id == cid], dr.payments, as_of, cfg["overdue_days"]),
            nps_latest=nps_latest, nps_latest_survey=nps_survey, nps_previous=nps_prev, nps_change=nps_chg,
            renewal_opportunity_id=o.opportunity_id.iloc[-1] if len(o) else None,
            renewal_opportunity_stage=(o.stage.iloc[-1] if live else "unknown (historical)") if len(o) else None,
            competitor_mentions=sorted(set(comps)),
            data_coverage={
                "tickets": not dr.tickets[dr.tickets.created_at < as_of + pd.Timedelta(days=1)].empty,
                "usage": not dr.usage[dr.usage.month_end <= as_of].empty,
                "nps": not dr.nps[dr.nps.responded_on <= as_of].empty,
            },
            data_issues=issues,
        ))
    return out


def renewal_queue(dossiers: list[Dossier]) -> dict[str, list[Dossier]]:
    """Group by account manager, soonest renewal first."""
    q: dict[str, list[Dossier]] = {}
    for d in sorted(dossiers, key=lambda d: (d.account_manager, d.renewal_date)):
        q.setdefault(d.account_manager, []).append(d)
    return q
