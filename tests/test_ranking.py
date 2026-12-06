"""Top-N ranking from customers.csv current_arr, ties, and Enterprise/top-50 overlap."""
import pandas as pd

from dossier.build import account_state, rank_top_n


def test_ties_at_cutoff_are_included():
    s = pd.DataFrame({"customer_id": list("ABCD"), "arr": [100.0, 90.0, 80.0, 80.0]})
    r = rank_top_n(s, 3).set_index("customer_id")
    assert r.is_top_n.tolist() == [True, True, True, True]
    assert r.loc["D", "arr_rank"] == 3


def test_live_ranking_uses_customers_csv_and_is_not_hard_coded(dr, cfg):
    st = rank_top_n(account_state(dr, cfg["default_as_of"], cfg), cfg["top_n_by_arr"])
    assert (st.source == "customers.csv").all()
    active = dr.customers[dr.customers.status == "active"]
    cutoff = active.current_arr.nlargest(50).min()
    assert set(st[st.is_top_n].customer_id) == set(active[active.current_arr >= cutoff].customer_id)
    # C1111 and C1282 share 43,680 at ranks 49-50; rank 51 is 42,624, so no tie spills over.
    assert st.is_top_n.sum() == 50


def test_ranking_changes_when_arr_changes(dr, cfg):
    """Rank is computed each run: bump a small account's ARR and it enters the top 50."""
    import copy
    dr2 = copy.copy(dr)
    cu = dr.customers.copy()
    small = cu[(cu.status == "active") & (cu.plan == "Core")].iloc[0].customer_id
    cu.loc[cu.customer_id == small, "current_arr"] = 10_000_000
    dr2.customers = cu
    st = rank_top_n(account_state(dr2, cfg["default_as_of"], cfg), 50).set_index("customer_id")
    assert st.loc[small, "arr_rank"] == 1 and st.loc[small, "is_top_n"]


def test_enterprise_and_top50_flagged_separately(live):
    ds = list(live.values())
    ent_not_top = [d for d in ds if d.is_enterprise and not d.is_top_n]
    top_not_ent = [d for d in ds if d.is_top_n and not d.is_enterprise]
    both = [d for d in ds if d.is_top_n and d.is_enterprise]
    assert ent_not_top and both, "expected both kinds in today's window"
    for d in ent_not_top:
        assert "Enterprise plan" in d.call_reasons and not any("Top" in r for r in d.call_reasons)
    for d in both:
        assert "Enterprise plan" in d.call_reasons and any("Top" in r for r in d.call_reasons)
    for d in top_not_ent:
        assert any("Top" in r for r in d.call_reasons)


def test_growth_threshold_from_config(live, cfg):
    thr = cfg["growth_call_seat_threshold"]
    for d in live.values():
        assert d.is_growth_over_threshold == (d.plan == "Growth" and d.seats >= thr)
        assert d.call_account == (d.is_enterprise or d.is_top_n or d.is_growth_over_threshold)
