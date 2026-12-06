"""Placeholders-only vs exact-numbers drafting, on the FICTIONAL data room only.

Needs live mode and credentials:  ant auth login  (or set ANTHROPIC_API_KEY), then
    LEDGERLINE_AI_MODE=live .venv/bin/python experiments/compare_exact_numbers.py [--limit N]
Writes experiments/out/compare_<date>.md with side-by-side drafts and counts:
blocked drafts, number mismatches, discount wording. Real customer records are refused by the gate.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dossier import build_dossiers  # noqa: E402
from draft.egress import prepare_exact_numbers_experiment  # noqa: E402
from draft.fill import build_facts  # noqa: E402
from draft.guardrail import check_final  # noqa: E402
from draft.llm import ModelError, _call_live  # noqa: E402
from draft.pipeline import compose, draft_email  # noqa: E402
from draft.redact import known_identifiers, redact  # noqa: E402
from ingest import load_data_room  # noqa: E402
from rules import assess_all  # noqa: E402
from settings import load_config  # noqa: E402
from templates import load_templates  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=98)
    args = ap.parse_args()
    cfg = dict(load_config())
    cfg["ai"] = {**cfg["ai"], "mode": os.environ.get("LEDGERLINE_AI_MODE", cfg["ai"]["mode"])}
    dr = load_data_room(cfg["data_room_path"])
    ds = build_dossiers(cfg["default_as_of"], dr, cfg)
    A = {a.customer_id: a for a in assess_all(ds, cfg)}
    idents, names = known_identifiers(dr), set(dr.customers.name)
    rows, stats = [], {"placeholders": [0, 0], "exact": [0, 0]}  # [blocked, total]
    for d in [x for x in ds if A[x.customer_id].email_variant != "none"][: args.limit]:
        a = A[d.customer_id]
        e1 = draft_email(d, a, dr.contacts, cfg, idents, names)
        stats["placeholders"][1] += 1
        stats["placeholders"][0] += e1.status == "blocked"
        # Exact-number arm: same payload plus the customer's real numbers; model may write them.
        p = redact(d, a.email_variant).model_dump(mode="json")
        p.update(seats=d.seats, active_users=d.usage.active_users, unit_price=a.offer.unit_price,
                 annual_total=a.offer.arr, renewal_date=d.renewal_date.isoformat())
        slots = load_templates()[a.email_variant]["ai_slots"]
        try:
            parts = _call_live(prepare_exact_numbers_experiment(p, cfg), slots, "email", cfg)
        except ModelError as ex:
            parts = {s: f"[model error: {ex}]" for s in slots}
        facts = build_facts(d, a, e1.to, cfg)
        subject, body = compose(a.email_variant, parts, facts)
        fails = check_final(subject, body, facts, names)
        stats["exact"][1] += 1
        stats["exact"][0] += bool(fails)
        rows.append(f"## {d.customer_id} ({a.email_variant})\n\n### Placeholders ({e1.status})\n\n{e1.body}\n"
                    f"\n### Exact numbers ({'blocked: ' + '; '.join(fails) if fails else 'passed'})\n\n{body}\n")
    out = Path(__file__).with_name("out")
    out.mkdir(exist_ok=True)
    f = out / f"compare_{date.today()}.md"
    f.write_text("# Placeholders vs exact numbers\n\n" + json.dumps(stats) + "\n\n" + "\n".join(rows))
    print(stats, "->", f)


if __name__ == "__main__":
    main()
