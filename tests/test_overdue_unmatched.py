"""Overdue vs paid-but-unmatched, and the 7-day threshold."""
import pandas as pd

from dossier.finance import invoice_number_in_memo, invoice_states, names_match

AS_OF = pd.Timestamp("2026-10-31")


def _inv(rows):
    df = pd.DataFrame(rows, columns=["invoice_id", "customer_id", "customer_name", "due_date",
                                     "amount", "status", "paid_date"])
    df["issue_date"] = pd.to_datetime(df.due_date) - pd.Timedelta(days=30)
    df["due_date"] = pd.to_datetime(df.due_date)
    df["paid_date"] = pd.to_datetime(df.paid_date)
    return df


def _pay(rows):
    df = pd.DataFrame(rows, columns=["payment_id", "received_date", "amount", "payer_name", "memo",
                                     "applied_date", "invoice_id"])
    df["received_date"] = pd.to_datetime(df.received_date)
    df["applied_date"] = pd.to_datetime(df.applied_date)
    return df


def _states(inv, pay):
    s, _ = invoice_states(inv, pay, AS_OF, overdue_days=7)
    return s.set_index("invoice_id")


def test_seven_day_threshold_is_strictly_more_than_seven():
    inv = _inv([
        ("INV-1", "C1", "Acme Ltd", "2026-10-24", 100, "overdue", None),  # 7 days: not overdue
        ("INV-2", "C1", "Acme Ltd", "2026-10-23", 100, "overdue", None),  # 8 days: overdue
        ("INV-3", "C1", "Acme Ltd", "2026-11-10", 100, "open", None),     # not yet due
    ])
    s = _states(inv, _pay([]))
    assert s.loc["INV-1", "days_past_due"] == 7 and not s.loc["INV-1", "overdue"]
    assert s.loc["INV-2", "days_past_due"] == 8 and s.loc["INV-2", "overdue"]
    assert not s.loc["INV-3", "overdue"]


def test_ledger_status_label_is_ignored():
    # Ledger says 'overdue' but it's 3 days past due -> not overdue by our rule.
    s = _states(_inv([("INV-1", "C1", "Acme", "2026-10-28", 100, "overdue", None)]), _pay([]))
    assert not s.loc["INV-1", "overdue"]


def test_paid_and_applied_is_paid():
    inv = _inv([("INV-1", "C1", "Acme", "2026-09-01", 100, "paid", "2026-09-05")])
    pay = _pay([("P1", "2026-09-03", 100, "ACME", "x", "2026-09-05", "INV-1")])
    assert _states(inv, pay).loc["INV-1", "state"] == "paid"


def test_unmatched_payment_with_memo_is_not_overdue():
    inv = _inv([("INV-25845", "C1", "Castellano, Crane & Co", "2026-10-11", 3672, "overdue", None)])
    pay = _pay([("P1", "2026-10-30", 3672, "Castellano, Crane & Co", "INV-25845", None, None)])
    s = _states(inv, pay)
    assert s.loc["INV-25845", "state"] == "paid_unmatched"
    assert not s.loc["INV-25845", "overdue"]
    assert s.loc["INV-25845", "match_how"] == "memo"


def test_unmatched_payment_by_name_and_amount_handles_uppercase_truncated_payer():
    inv = _inv([("INV-9", "C1", "Brandt & Lowell CPAs", "2026-10-03", 6324, "overdue", None),
                ("INV-8", "C2", "Castell Engineering", "2026-09-22", 6324, "overdue", None)])
    pay = _pay([("P1", "2026-10-19", 6324, "BRANDT & LOWELL CPAS", "Ledgerline subscription", None, None)])
    s = _states(inv, pay)
    assert s.loc["INV-9", "state"] == "paid_unmatched"
    assert s.loc["INV-8", "state"] == "unpaid" and s.loc["INV-8", "overdue"]  # other customer, same amount


def test_ambiguous_payment_claims_oldest_and_leaves_other_overdue():
    inv = _inv([("INV-OLD", "C1", "Kingsway Engineering Group", "2026-07-12", 5100, "overdue", None),
                ("INV-NEW", "C1", "Kingsway Engineering Group", "2026-10-12", 5100, "overdue", None)])
    pay = _pay([("P1", "2026-10-29", 5100, "Kingsway Engineering Group", None, None, None)])
    s = _states(inv, pay)
    assert s.loc["INV-OLD", "state"] == "paid_unmatched"
    assert s.loc["INV-OLD", "match_alternatives"] == ["INV-NEW"]
    assert s.loc["INV-NEW", "overdue"]


def test_payment_applied_after_as_of_is_treated_as_unmatched_not_paid():
    """No peeking: finance applied it on Nov 3, so on Oct 31 it's only 'received, unmatched'."""
    inv = _inv([("INV-1", "C1", "Acme", "2026-10-01", 100, "paid", "2026-11-03")])
    pay = _pay([("P1", "2026-10-29", 100, "ACME", "Invoice 1", "2026-11-03", "INV-1")])
    assert _states(inv, pay).loc["INV-1", "state"] == "paid_unmatched"


def test_payment_received_after_as_of_is_invisible():
    inv = _inv([("INV-1", "C1", "Acme", "2026-10-01", 100, "paid", "2026-11-05")])
    pay = _pay([("P1", "2026-11-04", 100, "ACME", "INV-1", "2026-11-05", "INV-1")])
    s = _states(inv, pay)
    assert s.loc["INV-1", "state"] == "unpaid" and s.loc["INV-1", "overdue"]


def test_written_off_is_not_paid_and_not_overdue():
    inv = _inv([("INV-1", "C1", "Acme", "2026-03-01", 100, "written_off", "2026-08-01")])
    s = _states(inv, _pay([]))
    assert s.loc["INV-1", "state"] == "written_off" and not s.loc["INV-1", "overdue"]


def test_helpers():
    assert invoice_number_in_memo("inv25867 Yardley") == "INV-25867"
    assert invoice_number_in_memo("Invoice 25937") == "INV-25937"
    assert invoice_number_in_memo("Jessop payment") is None
    assert names_match("WESTBROOK CONSULTING", "Westbrook Consulting Group")
    assert not names_match("WESTBROOK CONSULTING", "Westbrook Engineering")


def test_real_data_unmatched_accounts(live):
    # Castellano: memo carries the invoice number -> unmatched, not overdue.
    c = live["C1188"]
    assert not c.overdue and [u.invoice_id for u in c.unmatched_payments] == ["INV-25845"]
    # Kingsway: one $5,100 receipt, two $5,100 invoices -> one unmatched, one still overdue.
    k = live["C1469"]
    assert k.overdue and [i.invoice_id for i in k.overdue_invoices] == ["INV-25852"]
    assert [u.invoice_id for u in k.unmatched_payments] == ["INV-25469"]
