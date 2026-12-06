"""Typed dossier for one renewing account. Every number here is computed by code."""
from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, Field

from dossier.pricing import PriceCheck


class InvoiceLine(BaseModel):
    invoice_id: str           # internal: never sent to the model
    amount: float
    due_date: date
    days_past_due: int
    state: str                # unpaid | paid_unmatched
    payment_id: Optional[str] = None
    match_how: Optional[str] = None
    match_alternatives: list[str] = Field(default_factory=list)
    disputed_in_ticket: Optional[str] = None   # ticket that names this invoice with dispute intent


class TicketHit(BaseModel):
    ticket_id: str            # internal: never sent to the model
    created: date
    open_at_as_of: bool
    reasons: list[str]
    invoices_named: list[str] = Field(default_factory=list)


class UsageSignals(BaseModel):
    months_available: int
    latest_month: Optional[str] = None
    seats_licensed: Optional[int] = None
    active_users: Optional[int] = None
    seat_utilisation: Optional[float] = None       # active / licensed, 0..1
    active_users_change_3m: Optional[float] = None  # fractional change vs 3 months earlier
    active_users_change_6m: Optional[float] = None
    logins_change_3m: Optional[float] = None
    logins_change_6m: Optional[float] = None


class ContractHistory(BaseModel):
    term_start: date
    term_end: date
    change_type_raw: str
    prior_arr: Optional[float] = None
    prior_seats: Optional[int] = None
    prior_price_per_seat: Optional[float] = None
    price_rise: bool = False
    seat_cut: bool = False
    plan_change: bool = False
    seats_change: int = 0


class Dossier(BaseModel):
    as_of: date
    customer_id: str
    name: str                 # internal: never sent to the model
    account_manager: str
    plan: str
    seats: int
    arr: float
    price_per_seat: float
    platform_fee: float
    billing_frequency: str
    payment_method: str
    renewal_date: date
    days_to_renewal: int

    # Who needs a person
    arr_rank: int
    is_top_n: bool
    is_enterprise: bool
    is_growth_over_threshold: bool
    call_account: bool
    call_reasons: list[str] = Field(default_factory=list)

    usage: UsageSignals
    contract: ContractHistory
    price: PriceCheck

    # Support
    open_tickets: int = 0
    open_tickets_by_priority: dict[str, int] = Field(default_factory=dict)
    oldest_open_ticket_days: Optional[int] = None
    dispute: bool = False
    dispute_tickets: list[TicketHit] = Field(default_factory=list)
    escalation: bool = False
    escalation_tickets: list[TicketHit] = Field(default_factory=list)

    # Finance
    overdue: bool = False
    overdue_invoices: list[InvoiceLine] = Field(default_factory=list)
    overdue_amount: float = 0.0
    unmatched_payments: list[InvoiceLine] = Field(default_factory=list)
    written_off_last_12m: float = 0.0
    late_payments_last_12m: int = 0   # invoices paid > overdue_days late (by received date) in the last 12 months

    # Voice of customer
    nps_latest: Optional[float] = None
    nps_latest_survey: Optional[str] = None
    nps_previous: Optional[float] = None
    nps_change: Optional[float] = None

    # Sales
    renewal_opportunity_id: Optional[str] = None
    renewal_opportunity_stage: Optional[str] = None
    competitor_mentions: list[str] = Field(default_factory=list)

    data_coverage: dict[str, bool] = Field(default_factory=dict)
    data_issues: list[str] = Field(default_factory=list)
