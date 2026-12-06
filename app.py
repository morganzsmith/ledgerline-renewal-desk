"""Ledgerline Renewal Desk: Streamlit app.

    streamlit run app.py              # mode from config.yaml (mock by default)
    streamlit run app.py -- --mock    # force mock: no API key, nothing leaves the machine
    streamlit run app.py -- --live    # live model calls (fictional data room only, see DATA_FLOW.md)

Hosted (Streamlit Community Cloud): set LEDGERLINE_HOSTED=1 (env var or secrets). Each browser session then
gets its own state folder, mock mode is forced, and nothing is written into the repo folder (hosting.py).
"""
from __future__ import annotations

import os
import sys
import time
from datetime import date

if os.environ.get("LEDGERLINE_HOSTED", "").strip().lower() in {"1", "true", "yes", "on"}:
    sys.dont_write_bytecode = True   # hosted: no __pycache__ written into the repo folder

import pandas as pd
import streamlit as st

from auth import DEMO_PASSWORD, Throttle, authenticate, demo_accounts, demo_user
from selfcheck import run_selfchecks
from queue_filters import FLAG_ORDER, account_flags, any_flag, matches
from draft.egress import live_calls_allowed
from hosting import is_hosted, reset_session, session_dir
from handoff import change_sheet, change_sheet_markdown
from review_store import DISCOUNT_APPROVERS, GateError, ReviewStore
from settings import load_config
from world import load_world

st.set_page_config(page_title="Ledgerline Renewal Desk", page_icon=":material/autorenew:", layout="wide")
st.markdown("""<style>
.block-container { padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1500px; }
h1, h2, h3 { letter-spacing: -0.01em; }
h2 { font-weight: 650; }
[data-testid="stMetric"] { background: #FFFFFF; border: 1px solid #E3E8EF; border-radius: 10px;
    padding: 12px 16px; box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04); }
[data-testid="stMetricValue"] { font-size: 1.7rem; }
[data-testid="stMetricValue"] > div { overflow: visible; text-overflow: clip; }
[data-testid="stMetricLabel"] p { font-size: 0.8rem; color: #5B6575; text-transform: uppercase;
    letter-spacing: 0.04em; }
[data-testid="stExpander"] details { border-radius: 10px; }
.ll-brand { font-weight: 700; font-size: 1.15rem; color: #1F4E8C; letter-spacing: -0.01em; }
.ll-brand small { display: block; font-weight: 500; font-size: 0.78rem; color: #5B6575;
    letter-spacing: 0.06em; text-transform: uppercase; }
.ll-user { background: #FFFFFF; border: 1px solid #E3E8EF; border-radius: 10px; padding: 10px 12px;
    margin: 6px 0 4px 0; font-size: 0.9rem; line-height: 1.35; }
.ll-user span { color: #5B6575; font-size: 0.82rem; }
.ll-sub { color: #5B6575; margin-top: -0.6rem; margin-bottom: 1rem; }
</style>""", unsafe_allow_html=True)

CFG = load_config()
try:
    _SECRETS = dict(st.secrets)
except Exception:   # no secrets file (local runs)
    _SECRETS = {}
HOSTED = is_hosted(_SECRETS)
if HOSTED:
    sys.dont_write_bytecode = True
# Hosted: always mock. There's no API key on the server and nothing may leave it, whatever config.yaml says.
MODE = ("mock" if HOSTED or "--mock" in sys.argv else "live" if "--live" in sys.argv else CFG["ai"]["mode"])
ACTION_LABEL = {"send": "Ready to send", "review": "Review", "call_review": "Call + review",
                "finance_first": "Finance first", "hold": "Hold"}


@st.cache_resource(show_spinner="Building dossiers and drafts...")
def get_world(as_of: str, mode: str):
    return load_world(as_of, mode)


# ------------------------------------------------------------------ sign-in (demo)
def _signed_in(user):
    st.session_state["user"] = user
    st.session_state.pop("signed_out", None)
    st.rerun()


def demo_accounts_panel():
    """Hosted demo: the six fictional accounts, the shared password and a one-click sign-in for each."""
    accounts = demo_accounts()
    firsts = [a["name"].split()[0] for a in accounts]
    st.write("")   # clear Streamlit's top bar so the box's top border shows
    with st.container(border=True):
        st.subheader("Demo accounts")
        st.markdown(f"All six are fictional Ledgerline employees from the data room. They share the demo "
                    f"password **`{DEMO_PASSWORD}`**. Or just click one:")
        for i, acc in enumerate(accounts):
            first, *rest = acc["name"].split()
            # Two Nadias: add the surname initial where first names clash.
            label = first if firsts.count(first) == 1 else f"{first} {rest[-1][0]}."
            c1, c2 = st.columns([3, 2], vertical_alignment="center")
            c1.markdown(f"**{acc['name']}**, {acc['title']}"
                        + (" · *can release a discount*" if acc["can_release_discount"] else "")
                        + f"  \n`{acc['email']}`")
            if c2.button(f"Sign in as {label}", key=f"demo_signin_{i}", width="stretch",
                         type="primary" if i == 0 else "secondary"):
                user = authenticate(acc["email"], DEMO_PASSWORD)   # the real check, not a bypass
                if user:
                    _signed_in(user)
                st.error("That demo account couldn't sign in. Check auth_users.yaml.")
        st.caption("Start with an account manager (Maria). Sign in as Daniel or Maya to release a discount.")


def sign_in_page():
    if HOSTED:
        _, left, right, _ = st.columns([0.2, 1, 1.15, 0.2], gap="large")
        with right:
            demo_accounts_panel()
    else:
        _, left, _ = st.columns([1, 1.2, 1])
    with left:
        st.title("Ledgerline Renewal Desk")
        st.caption("Renewal preparation for Ledgerline's account managers. Sign in with your Ledgerline work "
                   "account.")
        st.warning("**Demo sign-in.** The accounts are fictional Ledgerline employees from the data room. "
                   "Never enter a real password here. "
                   + ("The demo accounts are listed alongside." if HOSTED else "Demo accounts are listed in the README."))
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
                _signed_in(user)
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
st.sidebar.markdown('<div class="ll-brand">Ledgerline<small>Renewal Desk</small></div>', unsafe_allow_html=True)
st.sidebar.markdown(f'<div class="ll-user">Signed in as <b>{USER.name}</b><br><span>{USER.title}</span></div>',
                    unsafe_allow_html=True)
if st.session_state.get("auto_signed_in"):
    st.sidebar.caption("Signed in automatically (LEDGERLINE_AUTO_SIGN_IN). Unset it for the full demo.")
if HOSTED:
    st.sidebar.caption("**Hosted demo.** Your approvals, outbox and finance handoff are private to this browser "
                       "session and aren't shared with other visitors. Reloading the page starts afresh.")
    if st.sidebar.button("Reset my demo", icon=":material/restart_alt:",
                         help="Clear this session's approvals, outbox and finance handoff."):
        reset_session(st.session_state)
        st.session_state["demo_reset"] = True
        st.rerun()
    if st.session_state.pop("demo_reset", False):
        st.sidebar.success("Demo reset: no approvals, empty outbox.")
if st.sidebar.button("Sign out", icon=":material/logout:"):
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
# Text version of the demo for readers without JavaScript (docs/SNAPSHOT.md, served as plain text).
st.sidebar.link_button("Text version of this demo", "app/static/SNAPSHOT.txt", icon=":material/description:",
                       help="The same demo as plain text: queue, four accounts in full, a blocked draft, the "
                            "discount gate, a finance row, the backtest and the self-checks. Built by "
                            "`python cli.py snapshot` from the same code.")
ok, why = live_calls_allowed({**CFG, "ai": {**CFG["ai"], "mode": MODE}})
st.sidebar.caption(f"**AI:** {MODE} mode. {'Live calls allowed: ' + why if ok else why}  \n"
                   "**Read-only:** nothing is written to Stripe or HubSpot, no calls are booked, and sending "
                   "goes to a mock outbox.")

W = get_world(as_of.isoformat(), MODE)
# Hosted: each browser session keeps its own review state; locally it's out/ (or LEDGERLINE_STATE_DIR).
S = ReviewStore(W.as_of, session_dir(st.session_state) / f"review_state_{W.as_of}.json" if HOSTED else None)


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


def page_header(title: str, subtitle: str = ""):
    st.header(title)
    if subtitle:
        st.markdown(f'<div class="ll-sub">{subtitle}</div>', unsafe_allow_html=True)


def money0(x) -> str:
    return f"${x:,.0f}"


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


QUEUE_COLUMNS = {
    "renews": st.column_config.DateColumn("Renews", format="MMM D, YYYY"),
    "id": st.column_config.TextColumn("ID", width="small"),
    "customer": st.column_config.TextColumn("Customer", width="medium"),
    "AM": st.column_config.TextColumn("Account manager"),
    "plan": st.column_config.TextColumn("Plan", width="small"),
    "seats": st.column_config.NumberColumn("Seats", width="small"),
    "ARR": st.column_config.NumberColumn("ARR", format="$%,.0f"),
    "risk": st.column_config.ProgressColumn("Risk", min_value=0, max_value=100, format="%d", width="small"),
    "band": st.column_config.TextColumn("Band", width="small"),
    "action": st.column_config.TextColumn("Next action"),
    "days": st.column_config.NumberColumn("Days left", width="small"),
    "flags": st.column_config.TextColumn("Flags", width="large"),
    "draft": st.column_config.TextColumn("Draft"),
    "why a person": st.column_config.TextColumn("Why a person is needed", width="large"),
    "decision": st.column_config.TextColumn("Decision"),
}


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
                f"history: {sm['calibration_hist']:.1%}", delta_color="off", delta_arrow="off")
    m[1].metric("Clean with tool (simulated)", f"{sm['with_tool']:.1%}")
    m[2].metric("Change", f"{sm['diff_points']:+.1f} points",
                f"90% of simulated years: {sm['diff_p05']:+.1f} to {sm['diff_p95']:+.1f}", delta_color="off", delta_arrow="off")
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


START_HERE_STEPS = [
    ("Renewal queue", "Every renewal due in the next 90 days, highest risk first, with the next action and "
                      "why a person is needed. Try searching `nadia dispute`."),
    ("Ready to send → C1002 Quill + Ingram Architects", "A clean Growth renewal. Read the email (every number "
                      "comes from code, not the AI) and click **Approve & send**."),
    ("Account → C1030 Mercer & Banerjee LLP, then C1469 Kingsway Engineering Group", "C1030 is on **hold**: "
                      "its overdue invoice is the one the customer disputed, so the tool says don't chase it. "
                      "C1469 is **finance first**: a payment arrived but was never matched, so it's shown as "
                      "*paid but unmatched*, not overdue."),
    ("Review → C1096 Duarte Strategy", "Enterprise, ranked 3rd by ARR. See why a person is needed and open the "
                      "**call prep brief**. Add \"We can offer 10% off.\" to the email and approve: it waits for "
                      "Maya or Daniel instead of sending. Sign out and sign in as Daniel to release it."),
    ("Outbox → Customer agreed, then Finance handoff", "Download the change sheet finance applies in Stripe by "
                      "hand. The tool never writes to Stripe or HubSpot."),
    ("Metrics and Settings", "The hours-saved estimate and the backtest of clean renewals (both labelled as "
                      "what they are), the self-checks, and every threshold."),
]


def start_here():
    with st.expander("**Start here**: what this is, and a 6-step tour", expanded=True, icon=":material/flag:"):
        st.markdown("**Renewal Desk** prepares Ledgerline's renewals for account managers: for each renewal due "
                    "in the next 90 days it builds a dossier, applies transparent rules, and drafts the email or a "
                    "call-prep brief. Anything risky, large or unusual goes to a person; the tool never offers a "
                    "discount, books a call or writes to Stripe or HubSpot.")
        st.markdown("\n".join(f"{i}. **{t}.** {d}" for i, (t, d) in enumerate(START_HERE_STEPS, 1)))
        st.caption("Pages are in the sidebar. All data is the fictional Ledgerline data room, as of "
                   f"{CFG['default_as_of']}; the AI runs in mock mode."
                   + (" Your approvals are private to this browser session; **Reset my demo** clears them."
                      if HOSTED else "") + " Collapse this box with its header.")


# ------------------------------------------------------------------ pages
if page == "Renewal queue":
    df = queue_frame()
    page_header("Renewal queue", f"{len(W.dossiers)} renewals due in the next {CFG['renewal_window_days']} days, "
                                 f"as of {W.as_of}")
    start_here()
    k = st.columns(5)
    k[0].metric("Renewals", len(df))
    k[1].metric("ARR up for renewal", money0(df.ARR.sum()))
    k[2].metric("Ready to send", int((df.action == "Ready to send").sum()))
    k[3].metric("Need a person", int((df.action != "Ready to send").sum()))
    k[4].metric("High risk", int((df.band == "high").sum()))
    panel = st.container(border=True)
    flag_names = [f"Top {CFG['top_n_by_arr']}" if f == "Top 50" else f for f in FLAG_ORDER]
    q = panel.text_input("Search", placeholder="Customer name, ID, account manager or flag (e.g. 'duarte', "
                         "'C1030', 'nadia dispute')", key="q_queue", icon=":material/search:")
    c1, c2, c3, c4 = panel.columns(4)
    ams = c1.multiselect("Account manager", sorted(df.AM.unique()), placeholder="All", key="f_am")
    acts = c2.multiselect("Next action", list(ACTION_LABEL.values()), placeholder="All", key="f_act")
    plans = c3.multiselect("Plan", ["Core", "Growth", "Enterprise"], placeholder="All", key="f_plan")
    bands = c4.multiselect("Risk band", ["high", "medium", "low"], placeholder="All", key="f_band")
    c5, c6, c7, c8 = panel.columns([2, 1, 1, 1])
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
    st.dataframe(view, hide_index=True, width="stretch", height=520, column_config=QUEUE_COLUMNS)
    counts = view.action.value_counts()
    st.caption(" · ".join(f"{k}: {counts.get(k, 0)}" for k in ACTION_LABEL.values())
               + ". Emails that need no person are on the **Ready to send** page; the rest are on **Review**.")

elif page == "Ready to send":
    all_ready = [c for c in W.dossiers if W.drafts.get(c) and W.drafts[c].status == "ready_to_send"]
    waiting = [c for c in all_ready if c not in S.decisions]
    page_header("Ready to send", f"{len(waiting)} emails waiting. None needs a person: no call account, "
                                 "dispute, escalation, overdue invoice or custom price, and each passed the "
                                 "guardrail check. Read, then approve with one click (mock outbox).")
    panel = st.container(border=True)
    ams = sorted({W.dossiers[c].account_manager for c in all_ready})
    mine = [USER.name] if USER.name in ams else []
    VARIANT_LABEL = {"standard": "Standard renewal", "price_uplift": "2025 price uplift",
                     "seat_change": "Seat change", "call_invitation": "Call invitation"}
    q = panel.text_input("Search", placeholder="Customer, ID, recipient name or email, or subject",
                         key="q_ready", icon=":material/search:")
    c1, c2, c3, c4, c5 = panel.columns([2, 1, 1, 1, 1])
    as_of_box(c5)
    pick = c1.multiselect("Account manager", ams, default=mine, placeholder="All", key="r_am")
    plans = c2.multiselect("Plan", ["Core", "Growth", "Enterprise"], placeholder="All", key="r_plan")
    kinds = c3.multiselect("Email type", list(VARIANT_LABEL.values()), placeholder="All", key="r_kind")
    max_days = c4.slider("Renews within (days)", 0, CFG["renewal_window_days"], CFG["renewal_window_days"],
                         key="r_days")
    sort = panel.radio("Sort by", ["Renewal date", "Risk (high first)", "ARR (high first)", "Customer A–Z"],
                       horizontal=True, key="r_sort")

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
        if col2.button("Approve & send", key=f"q_{cid}", disabled=SEND_OFF, type="primary",
                       icon=":material/send:", width="stretch"):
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
    page_header(d.name, f"{cid} · {d.plan} · account manager {d.account_manager} · renews {d.renewal_date}")
    why_box(cid)
    m = st.columns([1, 0.8, 1.2, 1.4, 1, 0.9])
    m[0].metric("Plan", d.plan)
    m[1].metric("Seats", d.seats)
    m[2].metric("ARR", money0(d.arr))
    m[3].metric("Renews", d.renewal_date.strftime("%b %-d, %Y"), f"{d.days_to_renewal} days", delta_color="off", delta_arrow="off")
    m[4].metric("Risk", a.risk_score, a.risk_band, delta_color="off", delta_arrow="off")
    m[5].metric("ARR rank", d.arr_rank)

    left, right = st.columns(2)
    with left:
        st.subheader("Rules that fired")
        st.dataframe(pd.DataFrame([{"Rule": h.code, "Points": h.points, "Reason": h.reason} for h in a.hits]),
                     hide_index=True, width="stretch", height=35 * (len(a.hits) + 1) + 3,
                     column_config={"Reason": st.column_config.TextColumn(width="large")})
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
        yn = lambda x: "Yes" if x else "No"  # noqa: E731
        facts = [
            ("Seat use", f"{u.active_users} of {u.seats_licensed} seats active ({(u.seat_utilisation or 0):.0%})"),
            ("Active users, 3 / 6 months", f"{pc(u.active_users_change_3m)} / {pc(u.active_users_change_6m)}"),
            ("Logins, 3 / 6 months", f"{pc(u.logins_change_3m)} / {pc(u.logins_change_6m)}"),
            ("NPS", "none" if d.nps_latest is None else f"{d.nps_latest:.0f} ({d.nps_latest_survey})"
                    + ("" if d.nps_previous is None else f", previously {d.nps_previous:.0f}")),
            ("Last renewal", f"{d.contract.change_type_raw or 'n/a'}; prior ARR "
                             + (money0(d.contract.prior_arr) if d.contract.prior_arr else "n/a")
                             + f"; price rise {yn(d.contract.price_rise)}; seat cut {yn(d.contract.seat_cut)}"),
            ("Open tickets", f"{d.open_tickets}"
                             + (" (" + ", ".join(f"{k} {v}" for k, v in d.open_tickets_by_priority.items()) + ")"
                                if d.open_tickets_by_priority else "")),
            ("Billing dispute", yn(d.dispute)),
            ("Open escalation", yn(d.escalation)),
            ("Overdue invoices", "; ".join(f"{i.invoice_id} {money0(i.amount)}, {i.days_past_due} days"
                                           for i in d.overdue_invoices) or "None"),
            ("Paid but unmatched", "; ".join(f"{i.invoice_id} via {i.payment_id}" for i in d.unmatched_payments)
                                   or "None"),
            ("Late payments, last 12 months", str(d.late_payments_last_12m)),
            ("Renewal opportunity", f"{d.renewal_opportunity_id} ({d.renewal_opportunity_stage})"
                                    if d.renewal_opportunity_id else "None"),
            ("Competitor mentions", ", ".join(d.competitor_mentions) or "None"),
        ]
        st.dataframe(pd.DataFrame(facts, columns=["Signal", "Value"]), hide_index=True, width="stretch",
                     height=35 * (len(facts) + 1) + 3,
                     column_config={"Signal": st.column_config.TextColumn(width="medium"),
                                    "Value": st.column_config.TextColumn(width="large")})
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
    page_header("Review queue", "Accounts that need a person before anything is sent: call accounts, disputes, "
                                "escalations, overdue invoices, custom prices, failed guardrail checks and "
                                "discounts awaiting Maya or Daniel.")
    panel = st.container(border=True)
    c1, c2 = panel.columns([4, 1])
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
    c1, c2 = st.columns([4, 1])
    with c1:
        page_header("Mock outbox", "Nothing here was sent anywhere. When the customer replies to accept, record "
                                   "it here; agreed terms go to the finance change sheet.")
    as_of_box(c2)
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
    c1, c2 = st.columns([4, 1])
    with c1:
        page_header("Finance change sheet", "Agreed terms for finance to apply by hand in Stripe. The tool never "
                                            "writes to Stripe or HubSpot.")
    as_of_box(c2)
    df = change_sheet(W, S.agreements)
    st.dataframe(df, hide_index=True, width="stretch")
    c1, c2 = st.columns(2)
    c1.download_button("Download CSV", df.to_csv(index=False), f"change_sheet_{W.as_of}.csv", "text/csv",
                       icon=":material/download:", width="stretch")
    c2.download_button("Download markdown", change_sheet_markdown(df, W.as_of), f"change_sheet_{W.as_of}.md",
                       icon=":material/description:", width="stretch")
    st.subheader("Finance actions in the renewal window")
    rows = [{"id": c, "customer": W.dossiers[c].name, "AM": W.dossiers[c].account_manager, "note": n}
            for c, a in W.assessments.items() for n in a.finance_notes]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

elif page == "Metrics":
    import copy

    from backtest import run_backtest
    from backtest.report import hours_saved, summarise, weak_spots, write_outputs
    from settings import ROOT

    c1, c2 = st.columns([4, 1])
    with c1:
        page_header("Metrics", "Maya's two success measures: hours saved for account managers, and the share of "
                               "renewals that close clean.")
    as_of_box(c2)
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
                delta_color="off", delta_arrow="off")
    m[1].metric("With the tool (est.)", f"{h['hours_per_week_with_tool']} h/week",
                f"{h['minutes_per_renewal_with_tool']:.0f} min/renewal", delta_color="off", delta_arrow="off")
    m[2].metric("Saved (est.)", f"{h['hours_saved_per_week']} h/week", "target: 8", delta_color="off", delta_arrow="off")
    m[3].metric("Ready to send", f"{mix.get('send', 0)}/{sum(mix.values())}")
    st.caption(f"Today = {CFG['hours_saved']['team_hours_per_week_today']} h/week over "
               f"{CFG['hours_saved']['renewals_per_month']} renewals/month (docs/processes.md). The with-tool figure "
               f"weights the minutes by this queue's next-action mix: "
               + ", ".join(f"{ACTION_LABEL[k]} {v:.0%}" for k, v in h["mix"].items()))

    st.subheader("Backtest: rules as of 90 days before each renewal, 2023 to Oct 2026")
    bt_path = ROOT / "out" / "backtest.csv"
    if HOSTED:
        st.caption("Re-running the backtest is turned off on the hosted demo (it writes into the app folder and "
                   "takes about 45 s). The results shown are committed with the code, and a test fails if they drift. "
                   "Run `python cli.py backtest` locally to rebuild them.")
    elif st.button("Run backtest (about 45 s)" if not bt_path.exists() else "Re-run backtest"):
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
                    f"{s['outcome_complete']} renewals", delta_color="off", delta_arrow="off")
        m[1].metric("Late payment", f"{s['outcome_shares']['late_bad']:.0%}")
        m[2].metric("Churn", f"{s['outcome_shares']['churn']:.0%}")
        m[3].metric("Uplift ARR caught", f"${s['uplift']['arr']:,.0f}", f"{s['uplift']['renewals']} renewals",
                    delta_color="off", delta_arrow="off")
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
    page_header("Settings", "Self-checks and every threshold the rules use. Thresholds are changed in config.yaml.")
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
    st.dataframe(pd.DataFrame([{"": "✅" if r.passed else "❌", "Check": r.name, "Severity": r.severity,
                                "Result": r.detail, "Protects": r.what, "Affects": r.affects, "ms": r.ms}
                               for r in SC.results]), hide_index=True, width="stretch",
                 height=35 * (len(SC.results) + 1) + 3,
                 column_config={"Result": st.column_config.TextColumn(width="large")})
    st.caption("Also from the command line: `python cli.py selfcheck` (exit code 1 on any failure).")

    st.subheader("Thresholds (from config.yaml)")
    st.metric("Growth call threshold (seats)", CFG["growth_call_seat_threshold"], width="content")
    st.caption("A working rule, not written policy. Growth accounts at or above this seat count get a call "
               "and a person's approval. Change it in config.yaml.")
    general = [("Renewal window", f"{CFG['renewal_window_days']} days"),
               ("Overdue means unpaid more than", f"{CFG['overdue_days']} days past due"),
               ("Top accounts by ARR (person approves)", f"top {CFG['top_n_by_arr']}"),
               ("Dispute look-back", f"{CFG['dispute_lookback_days']} days"),
               ("Default as-of date", str(CFG["default_as_of"]))]
    st.dataframe(pd.DataFrame(general, columns=["Setting", "Value"]), hide_index=True, width="stretch")
    st.subheader("Pricing")
    pr = CFG["pricing"]
    st.dataframe(pd.DataFrame([{"Plan": p, "2024 list ($/seat/mo)": pr["list_2024"][p],
                                "2025 list ($/seat/mo)": pr["list_2025"][p],
                                "Platform fee ($/yr)": pr["platform_fee"].get(p, 0),
                                "Minimum seats": pr["min_seats"][p]} for p in ("Core", "Growth", "Enterprise")]),
                 hide_index=True, width="stretch")
    st.subheader("Rules")
    rules = {k: v for k, v in CFG["rules"].items() if k != "points"}
    c1, c2 = st.columns(2)
    c1.caption("Thresholds")
    c1.dataframe(pd.DataFrame(list(rules.items()), columns=["Threshold", "Value"]), hide_index=True,
                 width="stretch")
    c2.caption("Risk points per signal")
    c2.dataframe(pd.DataFrame(list(CFG["rules"]["points"].items()), columns=["Signal", "Points"]),
                 hide_index=True, width="stretch")
    st.subheader("AI")
    ai = [("Mode this session", MODE + (" (forced: hosted demo)" if HOSTED else "")),
          ("Hosted demo", "yes: per-session state, mock forced" if HOSTED else "no"),
          ("Configured mode", CFG["ai"]["mode"]),
          ("Data source", CFG["ai"]["data_source"]),
          ("Legal approval reference", CFG["ai"].get("legal_approval_reference") or "none (real records blocked)"),
          ("Provider", CFG["ai"]["provider"]), ("Model", CFG["model"]["name"]),
          ("Server-side fallback", str(CFG["model"].get("server_side_fallback")))]
    st.dataframe(pd.DataFrame(ai, columns=["Setting", "Value"]), hide_index=True, width="stretch")
