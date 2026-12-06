"""Simulate fictional live renewals to test the clean-renewal rate with and without the tool.

A SIMULATION, NOT EVIDENCE. Read this before quoting any number from it.

1. Fictional renewals. Each simulated year has renewals_per_month x months renewals (35 x 12 = 420).
   Each is a fictional ID (SIM-...) with a fictional future renewal date, and a profile copied from a
   real 2025-26 renewal in the backtest: what the rules saw 90 days before (risk band, flags, next action).
   No names or customer details are copied.
2. Outcome without the tool. Drawn from the historical rate for renewals with the same profile:
   - churn by risk band;
   - late payment by (paid late in the last 12 months, overdue now).
   This is "current practice": history already includes whatever AMs did without the tool.
3. Outcome with the tool. The SAME draw (common random numbers), then each bad outcome is prevented
   with the ASSUMED probability for the tool action that applies (config.yaml simulation.effects):
   - a late payer gets a finance note;
   - an overdue account gets finance first;
   - a call account gets a call before any email.
   If every effect is 0, the two arms are identical: that is a built-in check.
4. Clean = renewed AND not paid more than 7 days late. Disputes are left out: the data room has
   no ticket history before Jul 2026, so no historical renewal carries a dispute flag to model. The
   historical 62% baseline in effect uses the same definition.
5. Not modelled: any harm from the tool (e.g. an AM's call making things worse), and effects outside
   these three actions. The result is only as good as the assumed effects.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

EFFECT_LABELS = {
    "late_finance_note": "Late payer → finance note before invoice",
    "late_finance_first": "Overdue now → finance contacts first",
    "churn_call_before_email": "Call account → call before email",
}


def _profile(bt: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    p = bt[bt.year.isin(cfg["simulation"]["profile_years"]) & bt.outcome_complete].copy()
    p["late_hist"] = p.sig_late_payment_history.astype(bool)
    p["overdue"] = p.sig_overdue_invoice.astype(bool)
    p["call"] = p.next_action.isin(["call_review", "hold"])
    return p.reset_index(drop=True)


def outcome_rates(p: pd.DataFrame, min_cell: int) -> tuple[dict, dict, float, float]:
    """Historical rates per profile cell (cells smaller than min_cell use the overall rate)."""
    # Late payment is only possible for a renewal that renewed, so its rate is measured among renewals
    # that did NOT churn (measuring it over all renewals, then applying it to non-churners, undercounts it).
    r = p[~p.churn]
    churn_all, late_all = p.churn.mean(), r.late_bad.mean()
    churn = {b: (g.churn.mean() if len(g) >= min_cell else churn_all) for b, g in p.groupby("risk_band")}
    late = {k: (g.late_bad.mean() if len(g) >= min_cell else late_all)
            for k, g in r.groupby(["late_hist", "overdue"])}
    return churn, late, churn_all, late_all


@dataclass
class SimResult:
    no_tool: np.ndarray           # clean share per simulated year
    with_tool: np.ndarray
    contribution: dict            # effect name -> mean points added by that action alone
    calibration_hist: float       # historical clean share of the profile
    calibration_sim: float        # simulated no-tool clean share (should match)
    cohort: pd.DataFrame          # one fictional year, for inspection
    effects: dict

    @property
    def diff(self) -> np.ndarray:
        return self.with_tool - self.no_tool

    def summary(self) -> dict:
        d = self.diff
        return {"no_tool": round(float(self.no_tool.mean()), 4), "with_tool": round(float(self.with_tool.mean()), 4),
                "diff_points": round(float(d.mean()) * 100, 2),
                "diff_p05": round(float(np.percentile(d, 5)) * 100, 2),
                "diff_p95": round(float(np.percentile(d, 95)) * 100, 2),
                "calibration_hist": round(self.calibration_hist, 4),
                "calibration_sim": round(self.calibration_sim, 4)}


def simulate(bt: pd.DataFrame, cfg: dict, effects: dict | None = None, runs: int | None = None,
             seed: int | None = None) -> SimResult:
    s = cfg["simulation"]
    effects = {**s["effects"], **(effects or {})}
    runs = runs or s["runs"]
    rng = np.random.default_rng(s["seed"] if seed is None else seed)
    p = _profile(bt, cfg)
    churn_r, late_r, *_ = outcome_rates(p, s["min_cell"])
    n = s["renewals_per_month"] * s["months"]

    idx = rng.integers(0, len(p), size=(runs, n))                    # which real profile each fictional renewal copies
    band = p.risk_band.to_numpy()[idx]
    late_hist, overdue, call = (p[c].to_numpy()[idx] for c in ("late_hist", "overdue", "call"))
    p_churn = np.vectorize(churn_r.get)(band)
    p_late = np.vectorize(lambda a, b: late_r.get((a, b), np.nan))(late_hist, overdue)
    p_late = np.where(np.isnan(p_late), p[~p.churn].late_bad.mean(), p_late)

    u_churn, u_late = rng.random((runs, n)), rng.random((runs, n))   # common random numbers for both arms
    u_save_churn, u_save_note, u_save_ff = (rng.random((runs, n)) for _ in range(3))
    churn0 = u_churn < p_churn
    late0 = ~churn0 & (u_late < p_late)

    def with_tool(e):
        saved_churn = churn0 & call & (u_save_churn < e["churn_call_before_email"])
        churn1 = churn0 & ~saved_churn
        # a saved churner renews; it pays late at its profile's late rate (same draw)
        late_base = np.where(saved_churn, u_late < p_late, late0)
        saved_late = late_base & ((late_hist & (u_save_note < e["late_finance_note"]))
                                  | (overdue & (u_save_ff < e["late_finance_first"])))
        late1 = late_base & ~saved_late
        return ~churn1 & ~late1

    clean0 = ~churn0 & ~late0
    clean1 = with_tool(effects)
    contrib = {}
    for k in effects:
        only = {x: (effects[x] if x == k else 0.0) for x in effects}
        contrib[k] = round(float((with_tool(only).mean(axis=1) - clean0.mean(axis=1)).mean()) * 100, 2)

    first = pd.DataFrame({
        "renewal_id": [f"SIM-{i + 1:04d}" for i in range(n)],
        "renewal_date": pd.date_range("2026-11-01", periods=n, freq=f"{max(1, 365 // n)}D").date[:n],
        "copied_profile_of_year": p.year.to_numpy()[idx[0]], "plan": p.plan.to_numpy()[idx[0]],
        "risk_band": band[0], "next_action": p.next_action.to_numpy()[idx[0]],
        "late_payer": late_hist[0], "overdue": overdue[0],
        "p_churn": p_churn[0].round(3), "p_late": p_late[0].round(3),
        "churn_no_tool": churn0[0], "late_no_tool": late0[0], "clean_no_tool": clean0[0], "clean_with_tool": clean1[0],
    })
    return SimResult(no_tool=clean0.mean(axis=1), with_tool=clean1.mean(axis=1), contribution=contrib,
                     calibration_hist=float((~p.churn & ~p.late_bad).mean()),
                     calibration_sim=float(clean0.mean()), cohort=first, effects=effects)


def sensitivity(bt: pd.DataFrame, cfg: dict, scales=(0, 0.5, 1, 1.5, 2), runs: int = 500) -> pd.DataFrame:
    """Same simulation with every assumed effect scaled (0 = the tool's actions do nothing)."""
    rows = []
    for k in scales:
        e = {x: min(1.0, v * k) for x, v in cfg["simulation"]["effects"].items()}
        r = simulate(bt, cfg, effects=e, runs=runs).summary()
        rows.append({"effects ×": k, **{EFFECT_LABELS[x]: round(v, 2) for x, v in e.items()},
                     "clean without tool": r["no_tool"], "clean with tool": r["with_tool"],
                     "change (points)": r["diff_points"]})
    return pd.DataFrame(rows)


def effect_needed(bt: pd.DataFrame, cfg: dict, target_points: float, runs: int = 300) -> float | None:
    """Smallest uniform effect (same for all three actions) that lifts the clean share by target_points."""
    lo, hi = 0.0, 1.0
    full = simulate(bt, cfg, effects={k: 1.0 for k in cfg["simulation"]["effects"]}, runs=runs).summary()
    if full["diff_points"] < target_points:
        return None
    for _ in range(14):
        mid = (lo + hi) / 2
        d = simulate(bt, cfg, effects={k: mid for k in cfg["simulation"]["effects"]}, runs=runs).summary()
        lo, hi = (mid, hi) if d["diff_points"] < target_points else (lo, mid)
    return round(hi, 3)
