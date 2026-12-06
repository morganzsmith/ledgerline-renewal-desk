"""Output of the rules: risk, offer, next action. All produced by code."""
from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator


class Action(str, Enum):
    hold = "hold"                    # dispute or escalation: AM handles it, no offer goes out
    finance_first = "finance_first"  # overdue: finance contacts first, the offer waits
    call_review = "call_review"      # call account or high risk: call prep brief + person approves
    review = "review"                # a person approves the email before it goes
    send = "send"                    # ready to send: one-click approve

    @property
    def rank(self) -> int:           # lower = more restrictive, wins
        return list(Action).index(self)


class RuleHit(BaseModel):
    code: str                        # fixed code; may be sent to the model as a risk driver
    reason: str                      # one line for a person (stays local: may contain numbers)
    points: int = 0                  # risk points
    action: Optional[Action] = None  # the action this rule demands, if any
    review_reason: Optional[str] = None  # why a person must look, if any


class SeatOption(BaseModel):
    direction: Literal["add", "reduce"]
    seats: int
    arr: float
    reason: str


class Offer(BaseModel):
    plan: str
    seats: int
    unit_price: float
    platform_fee: float
    arr: float
    list_price: float
    price_change: Literal["none", "uplift_to_2025_list"]
    seat_option: Optional[SeatOption] = None     # only "add" goes into an offer (see right_size_option)
    effective_date: str

    @model_validator(mode="after")
    def never_below_list(self):
        # CLAUDE.md rule 4: the tool never proposes a discount. Enforced on the type itself.
        if self.unit_price < self.list_price:
            raise ValueError(f"offer unit price {self.unit_price} is below list {self.list_price}")
        expected = round(self.seats * self.unit_price * 12 + self.platform_fee, 2)
        if round(self.arr, 2) != expected:
            raise ValueError(f"offer ARR {self.arr} != seats x price x 12 + fee ({expected})")
        if self.seat_option and self.seat_option.arr != round(
                self.seat_option.seats * self.unit_price * 12 + self.platform_fee, 2):
            raise ValueError("seat option ARR inconsistent with unit price")
        return self


class Assessment(BaseModel):
    customer_id: str
    risk_score: int
    risk_band: Literal["low", "medium", "high"]
    drivers: list[RuleHit] = Field(default_factory=list)     # rules that added risk
    hits: list[RuleHit] = Field(default_factory=list)        # every rule that fired
    offer: Offer
    next_action: Action
    action_reason: str
    review_reasons: list[str] = Field(default_factory=list)  # every reason a person is needed
    email_variant: Literal["standard", "price_uplift", "seat_change", "call_invitation", "none"]
    finance_notes: list[str] = Field(default_factory=list)
    right_size_option: Optional[SeatOption] = None  # AM-only: never in the customer email

    @property
    def needs_person(self) -> bool:
        return self.next_action != Action.send
