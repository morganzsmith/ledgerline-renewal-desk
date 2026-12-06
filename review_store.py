"""Review decisions, mock outbox and agreed terms, kept in a local JSON file (out/).

The gates are enforced here, not in the UI, so they can't be skipped by a different screen:
- every send needs a named reviewer and a timestamp;
- a draft that fails the guardrail check can't be sent, unless the only failures are discount
  wording or a below-list price that a person added AND Maya Lindqvist or Daniel Banerjee approved it;
- hold / finance_first accounts have no email to send;
- nothing is sent anywhere but the mock outbox.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from draft.guardrail import GuardrailResult
from draft.pipeline import recheck_edited
from settings import ROOT
from world import World

DISCOUNT_APPROVERS = ("Maya Lindqvist", "Daniel Banerjee")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Decision(BaseModel):
    customer_id: str
    status: Literal["approved_sent", "rejected", "edited_pending", "discount_pending",
                    "discount_approved_sent", "handled"]
    reviewer: str
    at: str
    subject: str = ""
    body: str = ""
    edited: bool = False
    guardrail: Optional[GuardrailResult] = None
    note: str = ""
    history: list[dict] = Field(default_factory=list)


class Agreement(BaseModel):
    customer_id: str
    option: Literal["base", "seat_option"]
    agreed_by: str
    agreed_at: str
    approved_by: str          # who approved the email that carried the terms
    approved_at: str
    discount_flag: str = ""   # set when Maya/Daniel approved discount wording


class GateError(RuntimeError):
    pass


class ReviewStore:
    def __init__(self, as_of: str, path: Path | None = None):
        state_dir = Path(os.environ.get("LEDGERLINE_STATE_DIR", ROOT / "out"))
        self.path = path or state_dir / f"review_state_{as_of}.json"
        self.decisions: dict[str, Decision] = {}
        self.outbox: list[dict] = []
        self.agreements: dict[str, Agreement] = {}
        self.send_blocked: str | None = None   # set when a critical self-check fails: nothing may be sent
        if self.path.exists():
            raw = json.loads(self.path.read_text())
            self.decisions = {k: Decision(**v) for k, v in raw.get("decisions", {}).items()}
            self.outbox = raw.get("outbox", [])
            self.agreements = {k: Agreement(**v) for k, v in raw.get("agreements", {}).items()}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({
            "decisions": {k: v.model_dump(mode="json") for k, v in self.decisions.items()},
            "outbox": self.outbox,
            "agreements": {k: v.model_dump(mode="json") for k, v in self.agreements.items()},
        }, indent=2))

    # ------------------------------------------------------------ actions
    def _need_reviewer(self, reviewer: str):
        if not reviewer or not reviewer.strip():
            raise GateError("a reviewer name is required")

    def _send(self, w: World, cid: str, subject: str, body: str, reviewer: str, status: str,
              g: GuardrailResult, edited: bool, note: str = "") -> Decision:
        if self.send_blocked:
            raise GateError(f"sending is switched off: {self.send_blocked}")
        draft = w.draft(cid)
        d = Decision(customer_id=cid, status=status, reviewer=reviewer, at=now(), subject=subject,
                     body=body, edited=edited, guardrail=g, note=note,
                     history=self._history(cid, status, reviewer))
        self.decisions[cid] = d
        self.outbox.append({"customer_id": cid, "to": draft.to.email if draft.to else None,
                            "to_name": f"{draft.to.first_name} {draft.to.last_name}" if draft.to else None,
                            "subject": subject, "body": body, "approved_by": reviewer, "sent_at": d.at,
                            "variant": draft.variant, "mock": True})
        self.save()
        return d

    def _history(self, cid, status, reviewer):
        prev = self.decisions.get(cid)
        h = list(prev.history) if prev else []
        h.append({"status": status, "by": reviewer, "at": now()})
        return h

    def approve(self, w: World, cid: str, reviewer: str, subject: str | None = None,
                body: str | None = None) -> Decision:
        """Approve and mock-send. If subject/body differ from the draft, the guardrail check runs
        again on the edited text."""
        self._need_reviewer(reviewer)
        draft = w.draft(cid)
        if draft.status == "no_email":
            raise GateError(f"no email for this account: {draft.note}")
        subject = draft.subject if subject is None else subject
        body = draft.body if body is None else body
        edited = (subject, body) != (draft.subject, draft.body)
        if edited:
            g, discount = recheck_edited(draft, w.dossiers[cid], w.assessments[cid], w.cfg, subject, body, w.names)
        else:
            g, discount = draft.guardrail, False
        if not g.passed:
            only_discount = all(f.startswith("discount language") or "below" in f
                                or "number or date not in the offer" in f for f in g.failures)
            if edited and discount and only_discount:
                d = Decision(customer_id=cid, status="discount_pending", reviewer=reviewer, at=now(),
                             subject=subject, body=body, edited=True, guardrail=g,
                             note="Discount added by a person: needs Maya Lindqvist or Daniel Banerjee",
                             history=self._history(cid, "discount_pending", reviewer))
                self.decisions[cid] = d
                self.save()
                return d
            raise GateError("guardrail check failed: " + "; ".join(g.failures))
        return self._send(w, cid, subject, body, reviewer, "approved_sent", g, edited)

    def approve_discount(self, w: World, cid: str, approver: str) -> Decision:
        d = self.decisions.get(cid)
        if not d or d.status != "discount_pending":
            raise GateError("no discount waiting for approval on this account")
        if approver not in DISCOUNT_APPROVERS:
            raise GateError(f"only {' or '.join(DISCOUNT_APPROVERS)} can approve a discount")
        return self._send(w, cid, d.subject, d.body, approver, "discount_approved_sent", d.guardrail,
                          True, note=f"Discount approved by {approver}; edited by {d.reviewer}")

    def reject(self, cid: str, reviewer: str, reason: str) -> Decision:
        self._need_reviewer(reviewer)
        d = Decision(customer_id=cid, status="rejected", reviewer=reviewer, at=now(), note=reason,
                     history=self._history(cid, "rejected", reviewer))
        self.decisions[cid] = d
        self.save()
        return d

    def mark_handled(self, cid: str, reviewer: str, note: str) -> Decision:
        """For hold / finance_first accounts: a person records what they did."""
        self._need_reviewer(reviewer)
        d = Decision(customer_id=cid, status="handled", reviewer=reviewer, at=now(), note=note,
                     history=self._history(cid, "handled", reviewer))
        self.decisions[cid] = d
        self.save()
        return d

    def mark_agreed(self, w: World, cid: str, who: str, option: str = "base") -> Agreement:
        self._need_reviewer(who)
        d = self.decisions.get(cid)
        if not d or d.status not in ("approved_sent", "discount_approved_sent"):
            raise GateError("terms can be marked agreed only after the renewal email was approved and sent")
        if option == "seat_option" and not w.assessments[cid].offer.seat_option:
            raise GateError("this offer has no seat option")
        a = Agreement(customer_id=cid, option=option, agreed_by=who, agreed_at=now(), approved_by=d.reviewer,
                      approved_at=d.at,
                      discount_flag=d.note if d.status == "discount_approved_sent" else "")
        self.agreements[cid] = a
        self.save()
        return a
