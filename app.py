"""Ledgerline Renewal Desk: Streamlit app.

    streamlit run app.py              # mode from config.yaml (mock by default)
    streamlit run app.py -- --mock    # force mock: no API key, nothing leaves the machine
    streamlit run app.py -- --live    # live model calls (fictional data room only, see DATA_FLOW.md)
"""
from __future__ import annotations

import os
import sys
import time
from datetime import date

import pandas as pd
import streamlit as st

from auth import Throttle, authenticate, demo_user
from selfcheck import run_selfchecks
from queue_filters import FLAG_ORDER, account_flags, any_flag, matches
from draft.egress import live_calls_allowed
from handoff import change_sheet, change_sheet_markdown
from review_store import DISCOUNT_APPROVERS, GateError, ReviewStore
from settings import load_config
from world import load_world

st.set_page_config(page_title="Ledgerline Renewal Desk", layout="wide")

CFG = load_config()
MODE = "mock" if "--mock" in sys.argv else "live" if "--live" in sys.argv else CFG["ai"]["mode"]
ACTION_LABEL = {"send": "Ready to send", "review": "Review", "call_review": "Call + review",
                "finance_first": "Finance first", "hold": "Hold"}


@st.cache_resource(show_spinner="Building dossiers and drafts...")
def get_world(as_of: str, mode: str):
    return load_world(as_of, mode)


# ------------------------------------------------------------------ sign-in (demo)
def sign_in_page():
    _, mid, _ = st.columns([1, 1.2, 1])
    with mid:
        st.title("Ledgerline Renewal Desk")
        st.caption("Sign in with your Ledgerline work account.")
        st.warning("**Demo sign-in.** The accounts are fictional Ledgerline employees from the data room. "
                   "Never enter a real password here. Demo accounts are listed in the README.")
        th = Throttle(st.session_state)
        wait = th.locked_for()
        with st.form("sign_in"):
            email = st.text_input("Work email", placeholder="first.last@ledgerline.example")
            pw = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Sign in", type="primary", disabled=bool(wait))
        if wait:
            st.error(f"Too many failed attempts. Try again in {wait} s.")
        elif submitted:
            user = authenticate(email, pw)
            if user:
                th.success()
                st.session_state["user"] = user
                st.session_state.pop("signed_out", None)
                st.rerun()
            th.fail()
            if th.locked_for():
                st.error(f"Too many failed attempts. Try again in {th.locked_for()} s.")
            else:
                st.error("That email and password don't match a Renewal Desk account.")


# Development shortcut: LEDGERLINE_AUTO_SIGN_IN=<work email> skips the sign-in page. Off unless set; after
# "Sign out" the session shows the sign-in page as normal.
AUTO = demo_user(os.environ.get("LEDGERLINE_AUTO_SIGN_IN"))
if "user" not in st.session_state and AUTO and not st.session_state.get("signed_out"):
    st.session_state["user"] = AUTO
    st.session_state["auto_signed_in"] = True
if "user" not in st.session_state:
    sign_in_page()
    st.stop()
USER = st.session_state["user"]
reviewer = USER.name

# ------------------------------------------------------------------ sidebar
st.sidebar.title("Renewal Desk")
st.sidebar.write(f"Signed in as **{USER.name}**  \n{USER.title}")
if st.session_state.get("auto_signed_in"):
    st.sidebar.caption("Signed in automatically (LEDGERLINE_AUTO_SIGN_IN). Unset it for the full demo.")
if st.sidebar.button("Sign out"):
    del st.session_state["user"]
    st.session_state.pop("auto_signed_in", None)
    st.session_state["signed_out"] = True
    st.rerun()
# One as-of date for the whole app (every page's data depends on it). Each page shows the box in its own
# filter area; changing it on any page changes it everywhere.
st.session_state.setdefault("as_of_value", date.fromisoformat(CFG["default_as_of"]))
as_of = st.session_state["as_of_value"]


def _set_as_of():
    if st.session_state.get("as_of"):
        st.session_state["as_of_value"] = st.session_state["as_of"]


def as_of_box(where=st):
    where.date_input("As of", value=st.session_state["as_of_value"], key="as_of", on_change=_set_as_of,
                     help=f"Show renewals due in the {CFG['renewal_window_days']} days after this date, using only "
                          "data known on it. Applies to every page.")
PAGES = ["Renewal queue", "Ready to send", "Account", "Review", "Outbox", "Finance handoff", "Metrics", "Settings"]
# Lay the page segmented control out as one grouped column (Streamlit draws it as a wrapping row).
st.sidebar.markdown("""<style>
.st-key-page [data-testid="stButtonGroup"] div:has(> button[data-variant="segmented_control"]) {
    flex-direction: column !important; flex-wrap: nowrap !important; align-items: stretch !important;
    gap: 0 !important; width: 100% !important; }
.st-key-page button[data-variant="segmented_control"] {
    width: 100% !important; max-width: none !important; flex: 0 0 auto !important;
    justify-content: flex-start !important; text-align: left !important;
    margin: 0 0 -1px 0 !important; border-radius: 0 !important; }
.st-key-page button[data-variant="segmented_control"]:first-child {
    border-top-left-radius: 0.5rem !important; border-top-right-radius: 0.5rem !important; }
.st-key-page button[data-variant="segmented_control"]:last-child {
    border-bottom-left-radius: 0.5rem !important; border-bottom-right-radius: 0.5rem !important;
    margin-bottom: 0 !important; }
.st-key-page button[data-variant="segmented_control"][data-selected="true"] { position: relative; z-index: 1; }
</style>""", unsafe_allow_html=True)
page = st.sidebar.segmented_control("Page", PAGES, default="Renewal queue", required=True, key="page",
                                    width="stretch")
if page is None:  # required=True stops a click from emptying it; if it's ever empty, stay on the last page
    page = st.session_state.get("last_page", PAGES[0])
st.session_state["last_page"] = page
ok, why = live_calls_allowed({**CFG, "ai": {**CFG["ai"], "mode": MODE}})
st.sidebar.caption(f"AI mode: **{MODE}**. {'Live calls allowed: ' + why if ok else why}")
st.sidebar.caption("Read-only: nothing is written to Stripe or HubSpot, and the tool books no calls. "
                   "Sending goes to a mock outbox.")

W = get_world(as_of.isoformat(), MODE)
S = ReviewStore(W.as_of)


@st.cache_resource(show_spinner="Running self-checks...")
def get_selfcheck(as_of: str, mode: str, bucket: int):
    """Re-runs when the as-of date or mode changes, and once per interval (bucket) while in use."""
    return run_selfchecks(get_world(as_of, mode))


INTERVAL = CFG["selfcheck"]["interval_minutes"] * 60
SC = get_selfcheck(W.as_of, MODE, int(time.time() // INTERVAL))
if SC.sending_blocked:
    S.send_blocked = "a critical self-check failed (" + "; ".join(r.name for r in SC.critical_failures) + ")"
SEND_OFF = bool(S.send_blocked)
if SC.failures:
    st.sidebar.error(f"⚠ {SC.summary()}")
    st.error(
        f"**Self-check failed: {len(SC.failures)} of {len(SC.results)}.**"
        + (" **Sending is switched off** until every critical check passes." if SEND_OFF else "") + "\n\n"
        + "\n\n".join(f"**{r.name}** ({r.severity}): {r.detail}  \n*Affects:* {r.affects}. *What to do:* {r.fix}"
                      for r in SC.failures)
        + f"\n\nChecked at {SC.ran_at}. See Settings → Self-checks.")
else:
    st.sidebar.success(f"✓ {SC.summary()}")


def decision_label(cid: str) -> str:
    d = S.decisions.get(cid)
    return "" if not d else f"{d.status} ({d.reviewer})"


def queue_frame() -> pd.DataFrame:
    rows = []
    for cid, d in W.dossiers.items():
        a = W.assessments[cid]
        dr = W.drafts.get(cid)
        rows.append({
            "renews": d.renewal_date, "id": cid, "customer": d.name, "AM": d.account_manager,
            "plan": d.plan, "seats": d.seats, "ARR": d.arr, "risk": a.risk_score, "band": a.risk_band,
            "action": ACTION_LABEL[a.next_action.value], "days": d.days_to_renewal,
            "flags": ", ".join(account_flags(d, a, CFG)),
            "draft": dr.status if dr else "not drafted (live)",
            "why a person": "; ".join(a.review_reasons) or "-",
            "decision": decision_label(cid),
        })
    return pd.DataFrame(rows)


def why_box(cid: str):
    a = W.assessments[cid]
    dr = W.drafts.get(cid)
    reasons = list(dict.fromkeys(a.review_reasons + (dr.review_reasons if dr else [])))
    if reasons:
        st.warning("**Why a person is needed:**\n" + "\n".join(f"- {r}" for r in reasons))
    st.caption(f"Next action: **{ACTION_LABEL[a.next_action.value]}**. {a.action_reason}")


def need_reviewer() -> bool:
    if not reviewer:
        st.info("Sign in to approve, edit or reject.")
        return False
    return True


@st.cache_data(show_spinner="Simulating fictional renewals...")
def _simulate(effects: tuple, n_rows: int):
    from backtest.simulate import sensitivity, simulate
    from settings import ROOT
    bt = pd.read_csv(ROOT / "out" / "backtest.csv")
    r = simulate(bt, CFG, effects=dict(effects))
    return r.summary(), r.contribution, r.cohort, sensitivity(bt, CFG)


def simulation_section(bt):
    from backtest.simulate import EFFECT_LABELS
    st.subheader("Simulation: fictional live renewals")
    st.warning("**A simulation, not evidence.** Fictional renewals are copied from real 2025–26 renewal profiles, "
             "and their outcomes are drawn from historical rates. Whether the tool helps depends entirely on the "
             "*assumed* share of bad outcomes each action prevents, below. Nothing in the data room can confirm "
             "those numbers. Only a live rollout can.")
    cols = st.columns(len(CFG["simulation"]["effects"]))
    eff = {}
    for col, (k, v) in zip(cols, CFG["simulation"]["effects"].items()):
        eff[k] = col.slider(f"{EFFECT_LABELS[k]}: share prevented", 0.0, 1.0, float(v), 0.05, key=f"sim_{k}")
    sm, contrib, cohort, sens = _simulate(tuple(sorted(eff.items())), len(bt))
    m = st.columns(3)
    m[0].metric("Clean without tool (simulated)", f"{sm['no_tool']:.1%}",
                f"history: {sm['calibration_hist']:.1%}", delta_color="off")
    m[1].metric("Clean with tool (simulated)", f"{sm['with_tool']:.1%}")
    m[2].metric("Change", f"{sm['diff_points']:+.1f} points",
                f"90% of simulated years: {sm['diff_p05']:+.1f} to {sm['diff_p95']:+.1f}", delta_color="off")
    st.caption(f"{CFG['simulation']['runs']} simulated years of {CFG['simulation']['renewals_per_month']} renewals a "
               f"month. Each fictional renewal gets the same random draw with and without the tool, so the "
               f"difference is the tool's assumed effect alone. Contribution of each action alone: "
               + "; ".join(f"{EFFECT_LABELS[k]} {v:+.2f}" for k, v in contrib.items())
               + ". Clean = renewed and not paid late; disputes are left out (no ticket history before Jul 2026). "
               "Not modelled: any harm the tool could do.")
    with st.expander("If the actions work better or worse than assumed"):
        st.dataframe(sens, hide_index=True, width="stretch")
    with st.expander("One fictional year of renewals (SIM- IDs, no customer details)"):
        st.dataframe(cohort, hide_index=True, width="stretch")


# ------------------------------------------------------------------ pages
if page == "Renewal queue":
    st.header(f"Renewal queue: {len(W.dossiers)} renewals in the next {CFG['renewal_window_days']} days "
              f"(as of {W.as_of})")
    df = queue_frame()
    flag_names = [f"Top {CFG['top_n_by_arr']}" if f == "Top 50" else f for f in FLAG_ORDER]
    q = st.text_input("Search", placeholder="Customer name, ID, account manager or flag (e.g. 'duarte', "
                      "'C1030', 'nadia dispute')", key="q_queue")
    c1, c2, c3, c4 = st.columns(4)
    ams = c1.multiselect("Account manager", sorted(df.AM.unique()), placeholder="All", key="f_am")
    acts = c2.multiselect("Next action", list(ACTION_LABEL.values()), placeholder="All", key="f_act")
    plans = c3.multiselect("Plan", ["Core", "Growth", "Enterprise"], placeholder="All", key="f_plan")
    bands = c4.multiselect("Risk band", ["high", "medium", "low"], placeholder="All", key="f_band")
    c5, c6, c7, c8 = st.columns([2, 1, 1, 1])
    as_of_box(c8)
    flags_on = c5.multiselect("Has any of these flags", flag_names, placeholder="Any or none", key="f_flags")
    max_days = c6.slider("Renews within (days)", 0, CFG["renewal_window_days"], CFG["renewal_window_days"],
                         key="f_days")
    undecided = c7.toggle("Hide decided", key="f_undecided")
    keep = df.apply(lambda r: matches(q, r["id"], r["customer"], r["AM"], r["plan"], r["action"], r["flags"]),
                    axis=1)
    keep &= df.days <= max_days
    keep &= df["flags"].apply(lambda f: any_flag(f.split(", ") if f else [], flags_on))
    for col, sel in (("AM", ams), ("action", acts), ("plan", plans), ("band", bands)):
        if sel:
            keep &= df[col].isin(sel)
    if undecided:
        keep &= df.decision == ""
    view = df[keep].sort_values(["risk", "renews"], ascending=[False, True])
    st.caption(f"Showing **{len(view)}** of {len(df)} renewals · ARR ${view.ARR.sum():,.0f}")
    st.dataframe(view, hide_index=True, width="stretch",
                 column_config={"ARR": st.column_config.NumberColumn(format="$%d")})
    counts = view.action.value_counts()
    st.caption(" · ".join(f"{k}: {counts.get(k, 0)}" for k in ACTION_LABEL.values())
               + ". Emails that need no person are on the **Ready to send** page; the rest are on **Review**.")

elif page == "Ready to send":
    all_ready = [c for c in W.dossiers if W.drafts.get(c) and W.drafts[c].status == "ready_to_send"]
    waiting = [c for c in all_ready if c not in S.decisions]
    st.header(f"Ready to send: {len(waiting)} waiting")
    st.caption("No person-needed flag on these: not a call account, no dispute, escalation, overdue invoice or "
               "custom price, and the guardrail check passed. Read the email, then approve with one click. "
               "Sending goes to the mock outbox.")
    ams = sorted({W.dossiers[c].account_manager for c in all_ready})
    mine = [USER.name] if USER.name in ams else []
    VARIANT_LABEL = {"standard": "Standard renewal", "price_uplift": "2025 price uplift",
                     "seat_change": "Seat change", "call_invitation": "Call invitation"}
    q = st.text_input("Search", placeholder="Customer, ID, recipient name or email, or subject",
                      key="q_ready")
    c1, c2, c3, c4, c5 = st.columns([2, 1, 1, 1, 1])
    as_of_box(c5)
    pick = c1.multiselect("Account manager", ams, default=mine, placeholder="All", key="r_am")
    plans = c2.multiselect("Plan", ["Core", "Growth", "Enterprise"], placeholder="All", key="r_plan")
    kinds = c3.multiselect("Email type", list(VARIANT_LABEL.values()), placeholder="All", key="r_kind")
    max_days = c4.slider("Renews within (days)", 0, CFG["renewal_window_days"], CFG["renewal_window_days"],
                         key="r_days")
    sort = st.radio("Sort by", ["Renewal date", "Risk (high first)", "ARR (high first)", "Customer A–Z"],
                    horizontal=True,
                    key="r_sort")

    def keep(c):
        d, dr = W.dossiers[c], W.drafts[c]
        return ((not pick or d.account_manager in pick) and (not plans or d.plan in plans)
                and (not kinds or VARIANT_LABEL.get(dr.variant, dr.variant) in kinds)
                and d.days_to_renewal <= max_days
                and matches(q, c, d.name, d.account_manager, dr.subject,
                            f"{dr.to.first_name} {dr.to.last_name}", dr.to.email))
    sort_key = {"Renewal date": lambda c: W.dossiers[c].renewal_date,
                "ARR (high first)": lambda c: -W.dossiers[c].arr,
                "Risk (high first)": lambda c: (-W.assessments[c].risk_score, W.dossiers[c].renewal_date),
                "Customer A–Z": lambda c: W.dossiers[c].name.lower()}[sort]
    shown = sorted(filter(keep, waiting), key=sort_key)
    st.caption(f"Showing **{len(shown)}** of {len(waiting)} waiting · ARR "
               f"${sum(W.dossiers[c].arr for c in shown):,.0f}")
    if not shown:
        st.info("Nothing matches the search and filters.")
    for cid in shown:
        d, dr = W.dossiers[cid], W.drafts[cid]
        col1, col2 = st.columns([5, 1])
        a = W.assessments[cid]
        with col1.expander(f"{d.renewal_date} · {cid} {d.name} · {d.plan}, {d.seats} seats · {d.account_manager} "
                           f"· risk {a.risk_score} ({a.risk_band}) · {dr.subject}"):
            if a.drivers:
                st.caption("Risk drivers (none needs a person): " + "; ".join(h.reason for h in a.drivers))
            st.text(f"To: {dr.to.first_name} {dr.to.last_name} <{dr.to.email}> ({dr.to.role})\n\n{dr.body}")
        if col2.button("Approve & send", key=f"q_{cid}", disabled=SEND_OFF):
            S.approve(W, cid, reviewer)
            st.rerun()
    sent = [c for c in all_ready if c in S.decisions]
    if sent:
        st.subheader(f"Done: {len(sent)}")
        st.dataframe(pd.DataFrame([{"id": c, "customer": W.dossiers[c].name, "status": S.decisions[c].status,
                                    "by": S.decisions[c].reviewer, "at": S.decisions[c].at} for c in sent]),
                     hide_index=True, width="stretch")

elif page == "Account":
    ids = sorted(W.dossiers, key=lambda c: -W.assessments[c].risk_score)
    c1, c2 = st.columns([4, 1])
    as_of_box(c2)
    cid = c1.selectbox("Account", ids, format_func=lambda c: f"{c} {W.dossiers[c].name} "
                       f"(risk {W.assessments[c].risk_score}, {ACTION_LABEL[W.assessments[c].next_action.value]})")
    d, a = W.dossiers[cid], W.assessments[cid]
    st.header(f"{d.name} ({cid})")
    why_box(cid)
    m = st.columns(6)
    m[0].metric("Plan", d.plan)
    m[1].metric("Seats", d.seats)
    m[2].metric("ARR", f"${d.arr:,.0f}")
    m[3].metric("Renews", str(d.renewal_date), f"{d.days_to_renewal} days", delta_color="off")
    m[4].metric("Risk", a.risk_score, a.risk_band, delta_color="off")
    m[5].metric("ARR rank", d.arr_rank)

    left, right = st.columns(2)
    with left:
        st.subheader("Rules that fired")
        st.dataframe(pd.DataFrame([{"rule": h.code, "points": h.points, "reason": h.reason} for h in a.hits]),
                     hide_index=True, width="stretch")
        st.subheader("Offer (from code)")
        o = a.offer
        st.write(f"{o.plan}, {o.seats} seats at ${o.unit_price:g}/seat/month"
                 + (f" + ${o.platform_fee:,.0f} platform fee" if o.platform_fee else "")
                 + f" = **${o.arr:,.0f}/yr** from {o.effective_date}. Price change: {o.price_change}.")
        if o.seat_option:
            st.write(f"Seat option: {o.seat_option.seats} seats = ${o.seat_option.arr:,.0f}/yr ({o.seat_option.reason})")
        if a.right_size_option:
            st.info(f"Right-size (AM only, not in email): {a.right_size_option.seats} seats = "
                    f"${a.right_size_option.arr:,.0f}/yr. {a.right_size_option.reason}")
        for n in a.finance_notes:
            st.caption(f"Finance: {n}")
    with right:
        st.subheader("Dossier")
        u = d.usage
        pc = lambda x: "n/a" if x is None else f"{x:+.0%}"  # noqa: E731
        st.write(f"Seat use: {u.active_users}/{u.seats_licensed} "
                 f"({(u.seat_utilisation or 0):.0%}); active users 3m/6m: {pc(u.active_users_change_3m)}/"
                 f"{pc(u.active_users_change_6m)}; logins 3m/6m: {pc(u.logins_change_3m)}/{pc(u.logins_change_6m)}")
        st.write(f"NPS: {d.nps_latest} ({d.nps_latest_survey}), previous {d.nps_previous}")
        st.write(f"Last renewal: {d.contract.change_type_raw}, prior ARR {d.contract.prior_arr}, price rise "
                 f"{d.contract.price_rise}, seat cut {d.contract.seat_cut}")
        st.write(f"Open tickets: {d.open_tickets} {d.open_tickets_by_priority}; dispute: {d.dispute}; "
                 f"escalation: {d.escalation}")
        st.write(f"Overdue: {[(i.invoice_id, i.amount, i.days_past_due) for i in d.overdue_invoices]}; "
                 f"paid but unmatched: {[(i.invoice_id, i.payment_id) for i in d.unmatched_payments]}")
        st.write(f"Renewal opportunity: {d.renewal_opportunity_id} ({d.renewal_opportunity_stage}); "
                 f"competitors: {d.competitor_mentions or 'none'}")
        if d.data_issues:
            st.error("Data issues: " + "; ".join(d.data_issues))

    st.subheader("Email draft")
    dr = W.draft(cid)
    if dr.status == "no_email":
        st.write(f"No customer email: {dr.note}")
    else:
        st.caption(f"Status: **{dr.status}** · prose source: {dr.model_source} · guardrail: "
                   f"{'passed' if dr.guardrail.passed else 'FAILED'}")
        st.text(f"To: {dr.to.first_name} {dr.to.last_name} <{dr.to.email}> ({dr.to.role})\n"
                f"Subject: {dr.subject}\n\n{dr.body}")
        if not dr.guardrail.passed:
            st.error("\n".join(dr.guardrail.failures))
        with st.expander("What was sent to the model (redacted payload)"):
            st.code(dr.payload_json, language="json")
    b = W.brief(cid)
    if b:
        st.subheader("Call prep brief")
        st.markdown(b.markdown())

elif page == "Review":
    st.header("Review queue")
    c1, c2 = st.columns([4, 1])
    sort = c1.radio("Sort by", ["Risk (high first)", "Risk (low first)", "Renewal date", "ARR (high first)",
                                "Customer A–Z"], horizontal=True, key="rv_sort")
    as_of_box(c2)
    rv_key = {"Risk (high first)": lambda c: (-W.assessments[c].risk_score, W.dossiers[c].renewal_date),
              "Risk (low first)": lambda c: (W.assessments[c].risk_score, W.dossiers[c].renewal_date),
              "Renewal date": lambda c: (W.dossiers[c].renewal_date, -W.assessments[c].risk_score),
              "ARR (high first)": lambda c: -W.dossiers[c].arr,
              "Customer A–Z": lambda c: W.dossiers[c].name.lower()}[sort]
    pending, done = [], []
    for cid in sorted(W.dossiers, key=rv_key):
        a, dr, dec = W.assessments[cid], W.drafts.get(cid), S.decisions.get(cid)
        needs = a.next_action.value != "send" or (dr and dr.status in ("blocked", "needs_review"))
        if dec and dec.status == "discount_pending":
            pending.insert(sum(1 for p in pending if S.decisions.get(p) and
                               S.decisions[p].status == "discount_pending"), cid)  # pinned on top, in sort order
        elif needs and not dec:
            pending.append(cid)
        elif needs:
            done.append(cid)
    st.caption(f"{len(pending)} waiting · {len(done)} decided. Discount approvals stay on top whatever the "
               f"sort. Edits re-run the guardrail check; "
               f"discount wording added by a person goes to {' or '.join(DISCOUNT_APPROVERS)}.")
    for cid in pending:
        d, a = W.dossiers[cid], W.assessments[cid]
        dr, dec = W.draft(cid), S.decisions.get(cid)
        tag = "DISCOUNT APPROVAL" if dec and dec.status == "discount_pending" else ACTION_LABEL[a.next_action.value]
        with st.expander(f"[{tag}] {cid} {d.name} · {d.plan} · ${d.arr:,.0f} · risk {a.risk_score} · "
                         f"renews {d.renewal_date} · {d.account_manager}"):
            why_box(cid)
            if dec and dec.status == "discount_pending":
                st.error(f"{dec.note}. Edited by {dec.reviewer} at {dec.at}. Guardrail: "
                         + "; ".join(dec.guardrail.failures))
                st.text(dec.body)
                if USER.can_approve_discounts and reviewer in DISCOUNT_APPROVERS:
                    if st.button("Approve discount & send", key=f"disc_{cid}", disabled=SEND_OFF):
                        S.approve_discount(W, cid, reviewer)
                        st.rerun()
                else:
                    st.caption(f"Only {' or '.join(DISCOUNT_APPROVERS)} can approve this.")
                continue
            b = W.brief(cid)
            if b:
                with st.popover("Call prep brief"):
                    st.markdown(b.markdown())
            if dr.status == "no_email":
                st.write(f"No email goes out. {dr.note}")
                note = st.text_input("What did you do?", key=f"note_{cid}")
                if need_reviewer() and st.button("Mark handled", key=f"h_{cid}"):
                    S.mark_handled(cid, reviewer, note or "handled")
                    st.rerun()
                continue
            if not dr.guardrail.passed:
                st.error("Guardrail check failed:\n" + "\n".join(f"- {f}" for f in dr.guardrail.failures))
            st.caption(f"To: {dr.to.first_name} {dr.to.last_name} <{dr.to.email}> ({dr.to.role})")
            subj = st.text_input("Subject", dr.subject, key=f"s_{cid}")
            body = st.text_area("Body", dr.body, height=380, key=f"b_{cid}")
            c1, c2, c3 = st.columns([1, 1, 3])
            if need_reviewer():
                if c1.button("Approve & send", key=f"a_{cid}", type="primary", disabled=SEND_OFF):
                    try:
                        res = S.approve(W, cid, reviewer, subj, body)
                        if res.status == "discount_pending":
                            st.warning("Discount wording found: sent to Maya Lindqvist / Daniel Banerjee.")
                        st.rerun()
                    except GateError as e:
                        st.error(str(e))
                reason = c3.text_input("Reject reason", key=f"r_{cid}")
                if c2.button("Reject", key=f"x_{cid}"):
                    S.reject(cid, reviewer, reason or "rejected")
                    st.rerun()
    if done:
        st.subheader("Decided")
        st.dataframe(pd.DataFrame([{"id": c, "customer": W.dossiers[c].name, "status": S.decisions[c].status,
                                    "by": S.decisions[c].reviewer, "at": S.decisions[c].at,
                                    "note": S.decisions[c].note} for c in done]), hide_index=True, width="stretch")

elif page == "Outbox":
    st.header("Mock outbox")
    as_of_box(st.columns([4, 1])[1])
    st.caption("Nothing here was sent anywhere. When the customer replies to accept, record it; agreed terms "
               "go to the finance change sheet.")
    if not S.outbox:
        st.write("Empty. Approve drafts on the Queue or Review page.")
    for i, m in enumerate(reversed(S.outbox)):
        cid = m["customer_id"]
        with st.expander(f"{m['sent_at']} · {cid} · {m['subject']} · approved by {m['approved_by']}"):
            st.text(f"To: {m['to_name']} <{m['to']}>\n\n{m['body']}")
            if cid in S.agreements:
                ag = S.agreements[cid]
                st.success(f"Terms agreed ({ag.option}), recorded by {ag.agreed_by} at {ag.agreed_at}")
            elif need_reviewer():
                c1, c2 = st.columns(2)
                if c1.button("Customer agreed: renewal terms", key=f"ag_{i}"):
                    S.mark_agreed(W, cid, reviewer, "base")
                    st.rerun()
                if W.assessments[cid].offer.seat_option and c2.button("Customer agreed: extra seats", key=f"ags_{i}"):
                    S.mark_agreed(W, cid, reviewer, "seat_option")
                    st.rerun()

elif page == "Finance handoff":
    st.header("Finance change sheet")
    as_of_box(st.columns([4, 1])[1])
    st.caption("Agreed terms for finance to apply by hand in Stripe. The tool never writes to Stripe or HubSpot.")
    df = change_sheet(W, S.agreements)
    st.dataframe(df, hide_index=True, width="stretch")
    c1, c2 = st.columns(2)
    c1.download_button("Download CSV", df.to_csv(index=False), f"change_sheet_{W.as_of}.csv", "text/csv")
    c2.download_button("Download markdown", change_sheet_markdown(df, W.as_of), f"change_sheet_{W.as_of}.md")
    st.subheader("Finance actions in the renewal window")
    rows = [{"id": c, "customer": W.dossiers[c].name, "AM": W.dossiers[c].account_manager, "note": n}
            for c, a in W.assessments.items() for n in a.finance_notes]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

elif page == "Metrics":
    import copy

    from backtest import run_backtest
    from backtest.report import hours_saved, summarise, weak_spots, write_outputs
    from settings import ROOT

    st.header("Metrics")
    as_of_box(st.columns([4, 1])[1])
    st.subheader("Hours saved: an estimate, not a measurement")
    mix = pd.Series([a.next_action.value for a in W.assessments.values()]).value_counts().to_dict()
    hcfg = copy.deepcopy(CFG)
    st.caption("Every input below is an assumption from config.yaml `hours_saved`. Adjust the minutes to see "
               "how the estimate moves; nothing here has been timed with real AMs.")
    cols = st.columns(len(hcfg["hours_saved"]["minutes_with_tool"]))
    for col, (k, v) in zip(cols, hcfg["hours_saved"]["minutes_with_tool"].items()):
        hcfg["hours_saved"]["minutes_with_tool"][k] = col.number_input(
            f"min/renewal: {ACTION_LABEL[k]}", 0, 240, int(v), key=f"min_{k}")
    h = hours_saved(mix, hcfg)
    m = st.columns(4)
    m[0].metric("Prep today", f"{h['hours_per_week_today']} h/week", f"{h['minutes_per_renewal_today']:.0f} min/renewal",
                delta_color="off")
    m[1].metric("With the tool (est.)", f"{h['hours_per_week_with_tool']} h/week",
                f"{h['minutes_per_renewal_with_tool']:.0f} min/renewal", delta_color="off")
    m[2].metric("Saved (est.)", f"{h['hours_saved_per_week']} h/week", "target: 8", delta_color="off")
    m[3].metric("Ready to send", f"{mix.get('send', 0)}/{sum(mix.values())}")
    st.caption(f"Today = {CFG['hours_saved']['team_hours_per_week_today']} h/week over "
               f"{CFG['hours_saved']['renewals_per_month']} renewals/month (docs/processes.md). The with-tool figure "
               f"weights the minutes by this queue's next-action mix: "
               + ", ".join(f"{ACTION_LABEL[k]} {v:.0%}" for k, v in h["mix"].items()))

    st.subheader("Backtest: rules as of 90 days before each renewal, 2023 to Oct 2026")
    bt_path = ROOT / "out" / "backtest.csv"
    if st.button("Run backtest (about 45 s)" if not bt_path.exists() else "Re-run backtest"):
        bar = st.progress(0.0)
        write_outputs(run_backtest(W.dr, CFG, progress=bar.progress), CFG)
        st.rerun()
    if not bt_path.exists():
        st.info("No backtest yet. Click the button, or run `python cli.py backtest`.")
    else:
        bt = pd.read_csv(bt_path)
        s = summarise(bt)
        m = st.columns(4)
        m[0].metric("Closed clean (baseline)", f"{s['clean_share']:.0%}",
                    f"{s['outcome_complete']} renewals", delta_color="off")
        m[1].metric("Late payment", f"{s['outcome_shares']['late_bad']:.0%}")
        m[2].metric("Churn", f"{s['outcome_shares']['churn']:.0%}")
        m[3].metric("Uplift ARR caught", f"${s['uplift']['arr']:,.0f}", f"{s['uplift']['renewals']} renewals",
                    delta_color="off")
        st.warning("**Where the rules do badly.**\n" + "\n".join(f"- {x}" for x in weak_spots(s)))
        st.write("**By risk band**")
        st.dataframe(s["bands"], width="stretch")
        st.write("**AUC of the risk score by year** (0.5 = coin flip)")
        st.dataframe(s["auc"], hide_index=True, width="stretch")
        st.write("**Signals:** share of flagged renewals that went badly, vs not flagged")
        st.dataframe(s["signals"], hide_index=True, width="stretch")
        st.write("**Clean share and data coverage by year**")
        st.dataframe(s["by_year"], width="stretch")
        simulation_section(bt)
        st.caption(f"Uplift check: of the {s['uplift']['renewed']} 2024-priced renewals that renewed, "
                   f"{s['uplift']['renewed_at_2025_list']} actually moved to the 2025 list price. "
                   "Full report: out/backtest_report.md")

elif page == "Settings":
    st.header("Settings")
    st.subheader("Self-checks")
    c1, c2 = st.columns([4, 1])
    as_of_box(c2)
    c1.caption(f"The app tests its own important functions on the live data and on planted faults (a discount "
               f"slipped into a draft, an email address slipped into a model payload, ...). They run when the "
               f"app loads and again every {CFG['selfcheck']['interval_minutes']} minutes while it's in use, for "
               f"the as-of date shown. A failed **critical** check switches sending off. Last run: {SC.ran_at}.")
    if st.button("Run self-checks now"):
        get_selfcheck.clear()
        st.rerun()
    st.dataframe(pd.DataFrame([{"": "✅" if r.passed else "❌", "check": r.name, "severity": r.severity,
                                "result": r.detail, "protects": r.what, "affects": r.affects, "ms": r.ms}
                               for r in SC.results]), hide_index=True, width="stretch")
    st.caption("Also from the command line: `python cli.py selfcheck` (exit code 1 on any failure).")

    st.subheader("Thresholds (from config.yaml)")
    st.metric("Growth call threshold (seats)", CFG["growth_call_seat_threshold"])
    st.caption("A working rule, not written policy. Growth accounts at or above this seat count get a call "
               "and a person's approval. Change it in config.yaml.")
    st.write({k: CFG[k] for k in ("renewal_window_days", "overdue_days", "top_n_by_arr",
                                  "dispute_lookback_days", "default_as_of")})
    st.subheader("Rules")
    st.json(CFG["rules"], expanded=False)
    st.subheader("Pricing")
    st.json(CFG["pricing"], expanded=False)
    st.subheader("AI")
    st.json({**CFG["ai"], "mode_this_session": MODE, "model": CFG["model"]}, expanded=False)
