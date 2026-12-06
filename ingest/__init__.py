"""One read-only adapter per data-room source.

Each adapter checks the columns it relies on against the real export (inspected in
Phase 0, see notes/data_map.md) and fails loudly if they change. Nothing here writes
anywhere. Later the CSV adapters can be swapped for read-only HubSpot/Zendesk/Stripe
clients that return the same frames.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd


class SchemaError(RuntimeError):
    pass


def _read(root: Path, rel: str, required: list[str], dates: list[str] = ()) -> pd.DataFrame:
    df = pd.read_csv(root / rel, dtype={"customer_id": "string"})
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise SchemaError(f"{rel}: missing columns {missing}; found {list(df.columns)}")
    for c in dates:
        df[c] = pd.to_datetime(df[c], errors="coerce")
    return df


def load_customers(root: Path) -> pd.DataFrame:
    return _read(root, "customers/customers.csv",
                 ["customer_id", "name", "plan", "status", "signup_date", "churn_date",
                  "billing_frequency", "payment_method", "current_seats", "current_arr",
                  "renewal_date", "account_manager"],
                 ["signup_date", "churn_date", "renewal_date"])


def load_contracts(root: Path) -> pd.DataFrame:
    return _read(root, "customers/contracts.csv",
                 ["customer_id", "term_start", "term_end", "plan", "seats",
                  "price_per_seat_per_month", "platform_fee", "arr", "change_type", "prior_arr"],
                 ["term_start", "term_end"])


def load_contacts(root: Path) -> pd.DataFrame:
    """Names and emails. Used ONLY for local fill-in after the model returns. Never sent."""
    return _read(root, "customers/contacts.csv",
                 ["contact_id", "customer_id", "first_name", "last_name", "email", "role", "status"])


def load_usage(root: Path) -> pd.DataFrame:
    df = _read(root, "product/usage_monthly.csv",
               ["month", "customer_id", "seats_licensed", "active_users", "logins"])
    # A month's data is only known once the month has ended.
    df["month_end"] = pd.to_datetime(df["month"] + "-01") + pd.offsets.MonthEnd(0)
    return df


def load_tickets(root: Path) -> pd.DataFrame:
    return _read(root, "support/tickets.csv",
                 ["ticket_id", "created_at", "customer_id", "subject", "body", "category",
                  "priority", "status", "resolved_at"],
                 ["created_at", "resolved_at"])


def load_invoices(root: Path) -> pd.DataFrame:
    return _read(root, "finance/invoices.csv",
                 ["invoice_id", "customer_id", "customer_name", "type", "issue_date", "due_date",
                  "amount", "status", "paid_date"],
                 ["issue_date", "due_date", "paid_date"])


def load_payments(root: Path) -> pd.DataFrame:
    return _read(root, "finance/payments.csv",
                 ["payment_id", "received_date", "amount", "method", "payer_name", "memo",
                  "applied_date", "invoice_id"],
                 ["received_date", "applied_date"])


def load_opportunities(root: Path) -> pd.DataFrame:
    return _read(root, "sales/opportunities.csv",
                 ["opportunity_id", "type", "customer_id", "owner", "created_date", "stage",
                  "close_date", "expected_close_date", "amount_arr", "prior_arr", "plan", "competitor"],
                 ["created_date", "close_date", "expected_close_date"])


def load_nps(root: Path) -> pd.DataFrame:
    return _read(root, "support/nps_responses.csv",
                 ["response_id", "survey", "responded_on", "customer_id", "score"],
                 ["responded_on"])


def load_reviews(root: Path) -> pd.DataFrame:
    """Anonymous: no customer_id or company name, so reviews cannot be joined to an account.
    Loaded for the market-level competitor view only."""
    return _read(root, "marketing/reviews.csv",
                 ["review_id", "posted_on", "product", "rating", "title", "text"], ["posted_on"])


@dataclass
class DataRoom:
    customers: pd.DataFrame
    contracts: pd.DataFrame
    contacts: pd.DataFrame
    usage: pd.DataFrame
    tickets: pd.DataFrame
    invoices: pd.DataFrame
    payments: pd.DataFrame
    opportunities: pd.DataFrame
    nps: pd.DataFrame
    reviews: pd.DataFrame


def load_data_room(path: str | Path) -> DataRoom:
    root = Path(path)
    return DataRoom(
        customers=load_customers(root), contracts=load_contracts(root),
        contacts=load_contacts(root), usage=load_usage(root), tickets=load_tickets(root),
        invoices=load_invoices(root), payments=load_payments(root),
        opportunities=load_opportunities(root), nps=load_nps(root), reviews=load_reviews(root),
    )
