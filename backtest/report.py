"""Summaries of a backtest frame, plus the hours-saved estimate. Used by the app and `cli.py backtest`."""
from __future__ import annotations

import pandas as pd

OUTCOMES = ["churn", "seat_cut", "late_bad", "dispute_bad"]


def auc(score, y) -> float | None:
    """Probability a random bad renewal scores higher than a random good one (0.5 = coin flip)."""
    y = pd.Series(y).astype(bool).values
    n1, n0 = y.sum(), len(y) - y.sum()
    if not n1 or not n0:
        return None
    r = pd.Series(score).rank().values
    return round(float((r[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)), 3)


def summarise(df: pd.DataFrame) -> dict:
    c = df[df.outcome_complete]
    by_year = c.groupby("year").agg(renewals=("clean", "size"), clean=("clean", "mean"), churn=("churn", "mean"),
                                    seat_cut=("seat_cut", "mean"), late=("late_bad", "mean"),
                                    usage_data=("has_usage", "mean"), nps_data=("has_nps", "mean"),
                                    ticket_data=("has_tickets", "mean")).round(3)
    bands = (c.groupby("risk_band").agg(n=("bad", "size"), bad=("bad", "mean"), churn=("churn", "mean"),
                                        seat_cut=("seat_cut", "mean"), late=("late_bad", "mean"),
                                        clean=("clean", "mean"))
             .reindex(["low", "medium", "high"]).round(3))
    actions = c.groupby("next_action").agg(n=("bad", "size"), bad=("bad", "mean"), clean=("clean", "mean")).round(3)
    auc_rows = [{"period": "all", **{o: auc(c.risk_score, c[o]) for o in ["bad"] + OUTCOMES[:3]}}]
    for y, g in c.groupby("year"):
        auc_rows.append({"period": str(y), **{o: auc(g.risk_score, g[o]) for o in ["bad"] + OUTCOMES[:3]}})
    sigs = []
    for s in [x for x in c.columns if x.startswith("sig_")]:
        on, off = c[c[s] == True], c[c[s] != True]  # noqa: E712
        sigs.append({"signal": s.removeprefix("sig_"), "in_rules": s.startswith("sig_"), "renewals_flagged": len(on),
                     "bad_if_flagged": round(on.bad.mean(), 3) if len(on) >= 10 else None,
                     "bad_if_not": round(off.bad.mean(), 3) if len(on) >= 10 else None,
                     "late_if_flagged": round(on.late_bad.mean(), 3) if len(on) >= 10 else None,
                     "churn_or_cut_if_flagged": round((on.churn | on.seat_cut).mean(), 3) if len(on) >= 10 else None})
    up = df[df.uplift_due]
    moved = up[up.next_price.notna()]
    return {
        "renewals": len(df), "outcome_complete": len(c), "clean_share": round(c.clean.mean(), 3),
        "bad_share": round(c.bad.mean(), 3),
        "outcome_shares": {o: round(c[o].mean(), 3) for o in OUTCOMES},
        "dispute_observable": int(df.dispute_observable.sum()), "disputes": int(df.dispute_bad.sum()),
        "by_year": by_year, "bands": bands, "actions": actions, "auc": pd.DataFrame(auc_rows),
        "signals": pd.DataFrame(sigs).sort_values("renewals_flagged", ascending=False),
        "uplift": {"renewals": len(up), "arr": float(up.uplift_arr_delta.sum()),
                   "renewed": len(moved),
                   "renewed_at_2025_list": int(moved.next_price.isin([47, 68, 88]).sum())},
    }


def weak_spots(s: dict) -> list[str]:
    """Plain-language list of where the rules perform badly, computed from the summary (not hard-coded)."""
    out = []
    a = s["auc"].set_index("period")
    for o, label in [("seat_cut", "seat cuts"), ("churn", "churn"), ("late_bad", "late payment")]:
        v = a.loc["all", o]
        if v is not None and v < 0.65:
            out.append(f"The risk score barely predicts {label} (AUC {v}; 0.5 is a coin flip).")
    early = [y for y in a.index if y != "all" and a.loc[y, "churn"] is not None and a.loc[y, "churn"] < 0.6]
    if early:
        out.append(f"Churn prediction is near coin-flip in {', '.join(early)}: no usage or NPS data existed then.")
    sig = s["signals"]
    not_risk = {"uplift_to_2025_list", "data_issue", "paid_but_unmatched"}  # informational, not risk signals
    weak = sig[sig.in_rules & ~sig.signal.isin(not_risk) & sig.bad_if_flagged.notna()
               & (sig.bad_if_flagged <= sig.bad_if_not)]
    if len(weak):
        out.append("Rules that flag renewals no worse than average: " + ", ".join(weak.signal) + ".")
    out.append(f"Disputes can't be measured: only {s['dispute_observable']} renewals have ticket history around "
               f"the renewal date ({s['disputes']} disputes).")
    return out


def hours_saved(action_counts: dict[str, int], cfg: dict) -> dict:
    """Estimate, not measurement: every input is an assumption in config.yaml `hours_saved`."""
    h = cfg["hours_saved"]
    per_month = h["renewals_per_month"]
    minutes_today = h["team_hours_per_week_today"] * h["weeks_per_month"] * 60 / per_month
    total = sum(action_counts.values()) or 1
    mix = {k: v / total for k, v in action_counts.items()}
    minutes_tool = sum(mix.get(k, 0) * m for k, m in h["minutes_with_tool"].items())
    hours_tool_week = minutes_tool * per_month / 60 / h["weeks_per_month"]
    return {"minutes_per_renewal_today": round(minutes_today, 1),
            "minutes_per_renewal_with_tool": round(minutes_tool, 1),
            "hours_per_week_today": h["team_hours_per_week_today"],
            "hours_per_week_with_tool": round(hours_tool_week, 1),
            "hours_saved_per_week": round(h["team_hours_per_week_today"] - hours_tool_week, 1),
            "mix": {k: round(v, 3) for k, v in mix.items()}}


def md_table(df: pd.DataFrame, index: bool = False) -> str:
    """Markdown table without the tabulate dependency."""
    d = df.reset_index() if index else df
    fmt = lambda v: "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v)  # noqa: E731
    rows = ["| " + " | ".join(map(str, d.columns)) + " |", "|" + "---|" * len(d.columns)]
    rows += ["| " + " | ".join(fmt(v) for v in r) + " |" for r in d.itertuples(index=False)]
    return "\n".join(rows)


def _pct(x):
    return "n/a" if x is None or pd.isna(x) else f"{x:.0%}"


def report_markdown(df: pd.DataFrame, cfg: dict) -> str:
    s = summarise(df)
    b = s["bands"]
    lines = [
        "# Backtest: rules as of 90 days before each renewal, 2023-01 to 2026-10", "",
        f"{s['renewals']} renewals; {s['outcome_complete']} with a complete outcome (the rest renewed too recently "
        f"for the first invoice to be due + {cfg['overdue_days']} days at the data snapshot).", "",
        f"**Baseline: {_pct(s['clean_share'])} of renewals closed clean** (renewed, no payment more than "
        f"{cfg['overdue_days']} days late in the first {cfg['backtest']['late_payment_window_days']} days, "
        f"no dispute where observable).",
        f"Churn {_pct(s['outcome_shares']['churn'])} · seat cut {_pct(s['outcome_shares']['seat_cut'])} · "
        f"late payment {_pct(s['outcome_shares']['late_bad'])} · dispute {_pct(s['outcome_shares']['dispute_bad'])} "
        f"(only {s['dispute_observable']} renewals have ticket history around the date; {s['disputes']} disputes).", "",
        "## Does the risk score predict a bad renewal?", "",
        "| band | renewals | bad | churn | seat cut | late | clean |", "|---|---|---|---|---|---|---|",
        *[f"| {i} | {int(r.n)} | {_pct(r.bad)} | {_pct(r.churn)} | {_pct(r.seat_cut)} | {_pct(r.late)} | "
          f"{_pct(r.clean)} |" for i, r in b.iterrows() if pd.notna(r.n)], "",
        "AUC of the risk score (0.5 = coin flip, 1.0 = perfect):", "",
        md_table(s["auc"]), "",
        "## Signals", "", md_table(s["signals"]), "",
        "`late_payment_history` was added after the first backtest; its points were chosen on 2023-24 "
        "renewals only (see LOG.md).", "",
        "## 2024-price uplift", "",
        f"{s['uplift']['renewals']} renewals were on 2024 prices at renewal; the uplift rule would have caught "
        f"${s['uplift']['arr']:,.0f} of ARR. Of the {s['uplift']['renewed']} that renewed, "
        f"{s['uplift']['renewed_at_2025_list']} actually moved to the 2025 list price.", "",
        "## Data coverage by year (share of renewals with the input available at as-of)", "",
        md_table(s["by_year"], index=True), "",
    ]
    return "\n".join(lines)


def write_outputs(df: pd.DataFrame, cfg: dict) -> str:
    from settings import ROOT
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    df.to_csv(out / "backtest.csv", index=False)
    (out / "backtest_report.md").write_text(report_markdown(df, cfg))
    return f"wrote {out / 'backtest.csv'} and {out / 'backtest_report.md'}"
