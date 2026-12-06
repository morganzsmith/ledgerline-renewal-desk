"""Command line: `python cli.py queue [--as-of DATE]` or `python cli.py dossier C1234`."""
from __future__ import annotations

import argparse
import json

from dossier import build_dossiers, renewal_queue
from rules import assess
from ingest import load_data_room
from settings import load_config


def flags(d) -> str:
    f = []
    if d.is_enterprise: f.append("ENT")
    if d.is_top_n: f.append(f"TOP{d.arr_rank}")
    if d.is_growth_over_threshold: f.append("G25+")
    if d.overdue: f.append("OVERDUE")
    if d.unmatched_payments: f.append("UNMATCHED")
    if d.dispute: f.append("DISPUTE")
    if d.escalation: f.append("ESCALATION")
    if d.price.uplift_due: f.append("UPLIFT")
    if d.price.price_table == "custom": f.append("CUSTOM")
    return " ".join(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["queue", "dossier"])
    ap.add_argument("customer_id", nargs="?")
    ap.add_argument("--as-of")
    a = ap.parse_args()
    cfg = load_config()
    ds = build_dossiers(a.as_of or cfg["default_as_of"], load_data_room(cfg["data_room_path"]), cfg)
    if a.cmd == "queue":
        for am, items in renewal_queue(ds).items():
            print(f"\n## {am} ({len(items)})")
            for d in items:
                a = assess(d, cfg)
                print(f"  {d.renewal_date} {d.customer_id} {d.plan:<10} {d.seats:>3} seats "
                      f"${d.arr:>9,.0f}  risk {a.risk_score:>3}  {a.next_action.value:<13} {flags(d)}")
    else:
        d = next(x for x in ds if x.customer_id == a.customer_id)
        a = assess(d, cfg)
        print(json.dumps({"dossier": d.model_dump(mode="json"),
                          "assessment": a.model_dump(mode="json")}, indent=2))


if __name__ == "__main__":
    main()
