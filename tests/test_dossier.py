"""Queue and point-in-time behaviour on the real data room."""
from datetime import date

from dossier import build_dossiers, renewal_queue
from dossier.ticket_rules import dispute_reasons, escalation_reasons


def test_live_window_is_90_days(live):
    assert len(live) == 98
    for d in live.values():
        assert 0 < d.days_to_renewal <= 90
        assert not d.data_issues or all("minimum" in i for i in d.data_issues)


def test_queue_grouped_by_am(live):
    q = renewal_queue(list(live.values()))
    assert set(q) == {"Hannah Drummond", "Nadia Upton", "Nadia Sinclair", "Maria Yardley"}
    assert sum(len(v) for v in q.values()) == 98


def test_historical_as_of_does_not_use_snapshot(dr, cfg):
    ds = build_dossiers("2024-06-01", dr, cfg)
    assert ds and all(d.as_of == date(2024, 6, 1) for d in ds)
    # No ticket/usage/NPS history existed then: signals must be empty, not borrowed from the future.
    for d in ds:
        assert not d.data_coverage["tickets"] and d.open_tickets == 0 and not d.dispute
        assert d.usage.months_available == 0 and d.nps_latest is None


def test_dispute_rules_target_charges_to_the_customer():
    assert dispute_reasons("", "You billed us twice for the annual plan. I've opened a chargeback")
    assert dispute_reasons("", "So we got charged for 14 users. We have 9.")
    assert dispute_reasons("", "Data migration fee on INV-25711 was waived in writing. Remove it")
    # Questions about invoicing their own clients are not disputes with Ledgerline.
    assert not dispute_reasons("", "Our client was charged twice for a milestone payment. Can Ledgerline")
    assert not dispute_reasons("", "Where do I put our VAT registration number?")
    assert not dispute_reasons("", "I'm not disputing it exactly, I just need to understand")


def test_escalation_rules():
    assert "legal" in escalation_reasons("Letter before action", "We write regarding losses", "normal")
    assert "priority_urgent" in escalation_reasons("pdfs blank", "help", "urgent")
    assert not escalation_reasons("How to", "how many admins can we have", "normal")


def test_overdue_invoice_named_in_dispute_ticket_is_linked(live):
    d = live["C1030"]
    assert d.overdue and d.dispute
    assert d.overdue_invoices[0].invoice_id == "INV-25718"
    assert d.overdue_invoices[0].disputed_in_ticket == "T880648"
