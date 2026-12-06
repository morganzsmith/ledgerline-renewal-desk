"""Effective per-seat price (platform fee off for Enterprise) and 2024-price detection."""
from datetime import date

import pytest

from dossier.pricing import check_price, effective_per_seat


@pytest.fixture
def pricing(cfg):
    return cfg["pricing"]


def test_enterprise_platform_fee_taken_off(pricing):
    # 43 seats x $88 x 12 + $12,000 = $57,408 (C1445 in the data room)
    assert effective_per_seat("Enterprise", 57408, 43, pricing) == 88.0
    # Without taking the fee off it would look like ~$111/seat: a false "custom" flag.
    assert check_price("Enterprise", 57408, 43, date(2027, 6, 14), pricing).price_table == "2025"


def test_core_growth_no_fee(pricing):
    assert effective_per_seat("Core", 16 * 47 * 12, 16, pricing) == 47.0
    assert effective_per_seat("Growth", 37 * 68 * 12, 37, pricing) == 68.0


def test_2024_price_detected_and_uplift_due_after_2025(pricing):
    c = check_price("Growth", 27 * 65 * 12, 27, date(2025, 1, 7), pricing)
    assert c.price_table == "2024" and c.uplift_due and c.list_2025 == 68
    e = check_price("Enterprise", 30 * 85 * 12 + 12000, 30, date(2025, 3, 1), pricing)
    assert e.price_table == "2024" and e.uplift_due


def test_2024_price_renewing_before_2025_is_not_uplift(pricing):
    c = check_price("Core", 10 * 45 * 12, 10, date(2024, 12, 31), pricing)
    assert c.price_table == "2024" and not c.uplift_due


def test_custom_price_flagged(pricing):
    c = check_price("Growth", 20 * 60 * 12, 20, date(2026, 12, 1), pricing)
    assert c.price_table == "custom" and not c.uplift_due


def test_below_min_seats(pricing):
    assert check_price("Core", 6 * 47 * 12, 6, date(2026, 12, 1), pricing).below_min_seats


def test_config_prices_match_pricing_doc(cfg):
    """config.yaml must agree with docs/pricing_and_packaging.md, the source of truth."""
    import re
    from pathlib import Path
    doc = (Path(cfg["data_room_path"]) / "docs/pricing_and_packaging.md").read_text()
    for plan in ("Core", "Growth", "Enterprise"):
        row = re.search(rf"\| {plan} \| \$(\d+) \| \$(\d+) \|", doc)
        assert row, plan
        assert int(row.group(1)) == cfg["pricing"]["list_2025"][plan]
        assert int(row.group(2)) == cfg["pricing"]["list_2024"][plan]
    assert "$12,000" in doc and cfg["pricing"]["platform_fee"]["Enterprise"] == 12000


def test_historical_uplift_detected_on_real_data(dr, cfg):
    from dossier import build_dossiers
    ds = build_dossiers("2024-11-01", dr, cfg)
    up = [d for d in ds if d.price.uplift_due]
    assert up and all(d.renewal_date >= date(2025, 1, 1) and d.price.price_table == "2024" for d in up)
    assert not [d for d in ds if d.price.uplift_due and d.renewal_date < date(2025, 1, 1)]


def test_live_queue_has_no_2024_or_custom_prices(live):
    """Data finding (LOG.md): every active account is already on 2025 list."""
    assert {d.price.price_table for d in live.values()} == {"2025"}
