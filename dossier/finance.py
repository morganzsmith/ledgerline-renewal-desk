"""Invoice state as of a date: paid, paid-but-unmatched, written off, or unpaid (and overdue?).

Point-in-time rules (nothing may peek past `as_of`):
- An invoice exists once issue_date <= as_of.
- A payment is known once received_date <= as_of.
- A payment counts as *matched* only once finance applied it (applied_date <= as_of). Before
  that, we pretend we don't know its invoice_id and run the same local matcher finance would
  need on today's 7 unmatched receipts.
- `written_off` invoices carry a paid_date that is really the write-off date. They are never
  "paid"; they're written off from that date.
- Overdue = unpaid and MORE than `overdue_days` past due. The ledger's own `status` label is
  ignored (4 invoices are labelled overdue while <= 7 days past due).
- "Paid but unmatched" is never overdue, but is reported separately for finance.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

_STOP = {"and", "the", "co", "ltd", "llc", "inc", "payment", "ledgerline", "subscription"}
_INV_RE = re.compile(r"(?:inv(?:oice)?[\s\-#]*)(\d{4,6})", re.IGNORECASE)


def _tokens(name: str) -> set[str]:
    s = str(name).lower().replace("&", " and ").replace("+", " and ")
    return {t for t in re.findall(r"[a-z0-9]+", s) if t not in _STOP}


def names_match(payer_name: str, customer_name: str) -> bool:
    """Payer names in the bank feed are often upper-cased or truncated
    ('WESTBROOK CONSULTING' for 'Westbrook Consulting Group'). Match when the payer's
    tokens are a subset of the customer's."""
    p, c = _tokens(payer_name), _tokens(customer_name)
    return bool(p) and p <= c


def invoice_number_in_memo(memo) -> str | None:
    if not isinstance(memo, str):
        return None
    m = _INV_RE.search(memo)
    return f"INV-{m.group(1)}" if m else None


@dataclass
class MatchResult:
    payment_id: str
    invoice_id: str | None          # the invoice we attribute it to (None = no candidate)
    how: str                        # "memo" | "name+amount" | "none"
    alternatives: list[str] = field(default_factory=list)  # other equally-good candidates

    @property
    def ambiguous(self) -> bool:
        return bool(self.alternatives)


def match_unapplied_payments(unapplied: pd.DataFrame, unpaid: pd.DataFrame) -> list[MatchResult]:
    """Local matcher for receipts finance hasn't applied yet.

    1. Invoice number in the memo (INV-25845, 'Invoice 25937', 'inv25867') and the amount agrees.
    2. Otherwise payer name ~ customer name AND exact amount. Several candidates: attribute to the
       oldest (first-in, first-out, as cash application usually does) and list the others so the
       remaining invoices stay visible as possibly overdue.
    Each invoice is claimed by at most one payment.
    """
    results: list[MatchResult] = []
    claimed: set[str] = set()
    pool = unpaid.sort_values("due_date")
    for p in unapplied.sort_values("received_date").itertuples():
        free = pool[~pool.invoice_id.isin(claimed)]
        memo_inv = invoice_number_in_memo(p.memo)
        if memo_inv is not None:
            hit = free[(free.invoice_id == memo_inv) & (free.amount.round(2) == round(p.amount, 2))]
            if len(hit):
                claimed.add(memo_inv)
                results.append(MatchResult(p.payment_id, memo_inv, "memo"))
                continue
        cands = free[(free.amount.round(2) == round(p.amount, 2))
                     & free.customer_name.map(lambda n: names_match(p.payer_name, n))]
        if len(cands):
            first = cands.iloc[0].invoice_id
            claimed.add(first)
            results.append(MatchResult(p.payment_id, first, "name+amount",
                                       list(cands.invoice_id.iloc[1:])))
        else:
            results.append(MatchResult(p.payment_id, None, "none"))
    return results


def invoice_states(invoices: pd.DataFrame, payments: pd.DataFrame, as_of: pd.Timestamp,
                   overdue_days: int) -> tuple[pd.DataFrame, list[MatchResult]]:
    """Return every invoice issued by `as_of` with columns:
    state (paid | paid_unmatched | written_off | unpaid), days_past_due, overdue,
    matched_payment_id, match_how, match_alternatives, received_date.
    Plus the match results for unapplied payments (for finance's view).
    """
    as_of = pd.Timestamp(as_of)
    inv = invoices[invoices.issue_date <= as_of].copy()
    pay = payments[payments.received_date <= as_of]

    applied = pay[pay.applied_date.notna() & (pay.applied_date <= as_of) & pay.invoice_id.notna()]
    unapplied = pay[~pay.payment_id.isin(applied.payment_id)]

    inv["state"] = "unpaid"
    inv["match_how"] = None
    inv["match_alternatives"] = [[] for _ in range(len(inv))]

    paid_map = applied.set_index("invoice_id")
    is_paid = inv.invoice_id.isin(paid_map.index)
    inv.loc[is_paid, "state"] = "paid"
    pid = paid_map.payment_id.to_dict()
    inv["matched_payment_id"] = pd.Series([pid.get(i) for i in inv.invoice_id], index=inv.index, dtype=object)
    rcv = paid_map.received_date.to_dict()
    inv["received_date"] = pd.to_datetime(pd.Series([rcv.get(i) for i in inv.invoice_id], index=inv.index))
    inv.loc[is_paid, "match_how"] = "ledger"

    wo = (inv.status == "written_off") & (inv.paid_date <= as_of) & ~is_paid
    inv.loc[wo, "state"] = "written_off"

    unpaid = inv[inv.state == "unpaid"]
    matches = match_unapplied_payments(unapplied, unpaid)
    recv = unapplied.set_index("payment_id").received_date
    idx = inv.set_index("invoice_id").index
    for m in matches:
        if m.invoice_id is None:
            continue
        i = idx.get_loc(m.invoice_id)
        inv.iat[i, inv.columns.get_loc("state")] = "paid_unmatched"
        inv.iat[i, inv.columns.get_loc("matched_payment_id")] = m.payment_id
        inv.iat[i, inv.columns.get_loc("match_how")] = m.how
        inv.iat[i, inv.columns.get_loc("match_alternatives")] = m.alternatives
        inv.iat[i, inv.columns.get_loc("received_date")] = recv[m.payment_id]

    inv["days_past_due"] = (as_of.normalize() - inv.due_date).dt.days
    inv["overdue"] = (inv.state == "unpaid") & (inv.days_past_due > overdue_days)
    return inv, matches


def late_payments_last_12m(invoices: pd.DataFrame, payments: pd.DataFrame, as_of, overdue_days: int,
                           lookback_days: int = 365) -> int:
    """Invoices (of ONE customer) due in the lookback window before as_of that were paid more than
    `overdue_days` late, by the date the money was RECEIVED (not finance's posting date), or that were
    still unpaid more than `overdue_days` past due at as_of. Point-in-time: only payments received by as_of."""
    as_of = pd.Timestamp(as_of)
    inv = invoices[(invoices.due_date <= as_of) & (invoices.due_date > as_of - pd.Timedelta(days=lookback_days))]
    if inv.empty:
        return 0
    rec = (payments[(payments.received_date <= as_of) & payments.invoice_id.notna()]
           .groupby("invoice_id").received_date.min())
    n = 0
    for i in inv.itertuples():
        r = rec.get(i.invoice_id)
        late = (r - i.due_date).days > overdue_days if r is not None and pd.notna(r) \
            else (as_of - i.due_date).days > overdue_days
        n += bool(late)
    return n
