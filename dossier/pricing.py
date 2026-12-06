"""Price-table logic. Code decides every price; the model never does."""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class PriceCheck(BaseModel):
    plan: str
    seats: int
    arr: float
    platform_fee: float
    effective_per_seat: float      # (ARR - platform fee) / seats / 12
    price_table: str               # "2025" | "2024" | "custom"
    list_2025: float
    uplift_due: bool               # on 2024 price and renewing on/after the 2025 effective date
    below_min_seats: bool


def effective_per_seat(plan: str, arr: float, seats: int, pricing: dict) -> float:
    fee = pricing["platform_fee"].get(plan, 0)
    if seats <= 0:
        raise ValueError("seats must be positive")
    return round((arr - fee) / seats / 12, 2)


def check_price(plan: str, arr: float, seats: int, renewal_date: date, pricing: dict) -> PriceCheck:
    eff = effective_per_seat(plan, arr, seats, pricing)
    l24, l25 = float(pricing["list_2024"][plan]), float(pricing["list_2025"][plan])
    table = "2025" if eff == l25 else "2024" if eff == l24 else "custom"
    eff_from = date.fromisoformat(pricing["price_2025_effective"])
    return PriceCheck(
        plan=plan, seats=seats, arr=arr, platform_fee=pricing["platform_fee"].get(plan, 0),
        effective_per_seat=eff, price_table=table, list_2025=l25,
        uplift_due=(table == "2024" and renewal_date >= eff_from),
        below_min_seats=seats < pricing["min_seats"][plan],
    )


def list_arr(plan: str, seats: int, pricing: dict) -> float:
    """ARR at 2025 list for a plan and seat count, platform fee included."""
    return float(seats * pricing["list_2025"][plan] * 12 + pricing["platform_fee"].get(plan, 0))
