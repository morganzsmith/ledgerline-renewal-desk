"""Everything the app shows for one as-of date: dossiers, assessments, drafts, briefs.

UI-free so it can be tested. In mock mode every draft is built up front (fast, no network).
In live mode drafts are built only when an account is opened, so loading the queue never
fires 98 model calls.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from dossier import build_dossiers
from dossier.model import Dossier
from draft.pipeline import CallBrief, EmailDraft, draft_brief, draft_email, needs_brief
from draft.redact import known_identifiers
from ingest import DataRoom, load_data_room
from rules import assess
from rules.model import Assessment
from settings import load_config


@dataclass
class World:
    as_of: str
    cfg: dict
    dr: DataRoom
    dossiers: dict[str, Dossier]
    assessments: dict[str, Assessment]
    idents: set[str]
    names: set[str]
    drafts: dict[str, EmailDraft] = field(default_factory=dict)
    briefs: dict[str, CallBrief] = field(default_factory=dict)

    @property
    def mode(self) -> str:
        return self.cfg["ai"]["mode"]

    def draft(self, cid: str) -> EmailDraft:
        if cid not in self.drafts:
            self.drafts[cid] = draft_email(self.dossiers[cid], self.assessments[cid], self.dr.contacts,
                                           self.cfg, self.idents, self.names)
        return self.drafts[cid]

    def brief(self, cid: str) -> CallBrief | None:
        if not needs_brief(self.assessments[cid]):
            return None
        if cid not in self.briefs:
            self.briefs[cid] = draft_brief(self.dossiers[cid], self.assessments[cid], self.cfg, self.idents)
        return self.briefs[cid]


def load_world(as_of: str | None = None, mode: str | None = None, cfg: dict | None = None) -> World:
    cfg = dict(cfg or load_config())
    if mode:
        cfg["ai"] = {**cfg["ai"], "mode": mode}
    as_of = as_of or cfg["default_as_of"]
    dr = load_data_room(cfg["data_room_path"])
    ds = {d.customer_id: d for d in build_dossiers(as_of, dr, cfg)}
    w = World(as_of=str(as_of), cfg=cfg, dr=dr, dossiers=ds,
              assessments={c: assess(d, cfg) for c, d in ds.items()},
              idents=known_identifiers(dr), names=set(dr.customers.name))
    if w.mode == "mock":
        for c in ds:
            w.draft(c)
    return w
