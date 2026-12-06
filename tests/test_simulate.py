"""Simulation of fictional live renewals: built-in checks hold."""
import pandas as pd
import pytest

from backtest import run_backtest
from backtest.simulate import effect_needed, outcome_rates, simulate, _profile


@pytest.fixture(scope="module")
def bt(dr, cfg):
    return run_backtest(dr, cfg)


ZERO = {"late_finance_note": 0.0, "late_finance_first": 0.0, "churn_call_before_email": 0.0}


def test_zero_effect_means_no_change(bt, cfg):
    r = simulate(bt, cfg, effects=ZERO, runs=200)
    assert (r.diff == 0).all()


def test_calibrated_to_history_within_two_points(bt, cfg):
    sm = simulate(bt, cfg, effects=ZERO, runs=500).summary()
    assert abs(sm["calibration_sim"] - sm["calibration_hist"]) < 0.02, sm


def test_late_rate_is_measured_among_renewed_customers(bt, cfg):
    p = _profile(bt, cfg)
    _, late, _, _ = outcome_rates(p, cfg["simulation"]["min_cell"])
    r = p[~p.churn & p.late_hist & ~p.overdue]
    assert late[(True, False)] == pytest.approx(r.late_bad.mean())


def test_more_effect_never_less_clean(bt, cfg):
    diffs = [simulate(bt, cfg, effects={k: x for k in ZERO}, runs=200).summary()["diff_points"]
             for x in (0, 0.1, 0.3, 0.6, 1.0)]
    assert diffs == sorted(diffs) and diffs[0] == 0 and diffs[-1] > 0


def test_one_action_only_affects_its_outcome(bt, cfg):
    r = simulate(bt, cfg, effects={**ZERO, "late_finance_note": 1.0}, runs=200)
    c = r.cohort
    changed = c[c.clean_no_tool != c.clean_with_tool]
    assert changed.late_payer.all() and changed.late_no_tool.all()    # only late payers who were late


def test_repeatable_with_seed(bt, cfg):
    a, b = simulate(bt, cfg, runs=100, seed=3).summary(), simulate(bt, cfg, runs=100, seed=3).summary()
    assert a == b


def test_fictional_renewals_carry_no_real_ids_or_names(bt, cfg, dr):
    c = simulate(bt, cfg, runs=50).cohort
    assert c.renewal_id.str.match(r"^SIM-\d{4}$").all()
    assert not set(c.columns) & {"customer_id", "name", "customer", "account_manager", "email"}
    text = c.to_csv()
    assert not any(n in text for n in dr.customers.name)
    assert not any(cid in text for cid in dr.customers.customer_id)
    assert (pd.to_datetime(c.renewal_date) > pd.Timestamp(cfg["data_snapshot_date"])).all()


def test_effect_needed_is_consistent(bt, cfg):
    need = effect_needed(bt, cfg, 3.0, runs=200)
    assert need is not None and 0 < need < 1
    got = simulate(bt, cfg, effects={k: need for k in ZERO}, runs=400).summary()["diff_points"]
    assert got == pytest.approx(3.0, abs=0.6)


def test_committed_backtest_results_match_the_code(bt):
    """out/backtest.csv is committed so Metrics works on a fresh clone. It must be what the code produces."""
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "out" / "backtest.csv"
    assert path.exists(), "out/backtest.csv missing: run `python cli.py backtest` and commit it"
    committed = pd.read_csv(path)
    fresh = pd.read_csv(__import__("io").StringIO(bt.to_csv(index=False)))
    assert committed.shape == fresh.shape, "stale out/backtest.csv: run `python cli.py backtest` and commit it"
    pd.testing.assert_frame_equal(committed, fresh, check_dtype=False, obj="out/backtest.csv vs fresh run")
