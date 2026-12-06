"""Command line: `python cli.py queue [--as-of DATE]`, `dossier C1234`, `draft C1234`, `brief C1234`, `backtest`."""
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
    ap.add_argument("cmd", choices=["queue", "dossier", "draft", "brief", "backtest", "selfcheck", "simulate", "snapshot"])
    ap.add_argument("customer_id", nargs="?")
    ap.add_argument("--as-of")
    a = ap.parse_args()
    cfg = load_config()
    if a.cmd == "snapshot":
        from snapshot import write
        print(f"wrote {write(a.as_of)}")
        return
    if a.cmd == "selfcheck":
        import sys
        from selfcheck import run_selfchecks
        from world import load_world
        r = run_selfchecks(load_world(a.as_of, "mock"))
        for x in r.results:
            print(f"{'PASS' if x.passed else 'FAIL'} [{x.severity}] {x.name}: {x.detail}")
            if not x.passed:
                print(f"     affects: {x.affects}\n     fix: {x.fix}")
        print(r.summary() + (" · SENDING WOULD BE SWITCHED OFF" if r.sending_blocked else ""))
        sys.exit(1 if r.failures else 0)
    if a.cmd == "simulate":
        import pandas as pd
        from backtest.simulate import EFFECT_LABELS, simulate
        from settings import ROOT
        bt_path = ROOT / "out" / "backtest.csv"
        if not bt_path.exists():
            raise SystemExit("run `python cli.py backtest` first")
        r = simulate(pd.read_csv(bt_path), cfg)
        sm = r.summary()
        print("SIMULATION OF FICTIONAL RENEWALS: NOT EVIDENCE. The result follows from the assumed effects.")
        print(f"Calibration: simulated clean without tool {sm['calibration_sim']:.1%} vs historical {sm['calibration_hist']:.1%}")
        print(f"Clean share without tool {sm['no_tool']:.1%} -> with tool {sm['with_tool']:.1%}: "
              f"{sm['diff_points']:+.1f} points (90% of simulated years {sm['diff_p05']:+.1f} to {sm['diff_p95']:+.1f})")
        for k, v in r.effects.items():
            print(f"  assumed {EFFECT_LABELS[k]}: prevents {v:.0%} -> alone adds {r.contribution[k]:+.2f} points")
        r.cohort.to_csv(ROOT / "out" / "simulated_renewals.csv", index=False)
        print(f"one fictional year written to {ROOT / 'out' / 'simulated_renewals.csv'}")
        return
    if a.cmd == "backtest":
        from backtest import run_backtest
        from backtest.report import write_outputs
        df = run_backtest(load_data_room(cfg["data_room_path"]), cfg)
        print(write_outputs(df, cfg))
        return
    ds = build_dossiers(a.as_of or cfg["default_as_of"], load_data_room(cfg["data_room_path"]), cfg)
    if a.cmd == "queue":
        for am, items in renewal_queue(ds).items():
            print(f"\n## {am} ({len(items)})")
            for d in items:
                a = assess(d, cfg)
                print(f"  {d.renewal_date} {d.customer_id} {d.plan:<10} {d.seats:>3} seats "
                      f"${d.arr:>9,.0f}  risk {a.risk_score:>3}  {a.next_action.value:<13} {flags(d)}")
    elif a.cmd in ("draft", "brief"):
        from draft.pipeline import draft_brief, draft_email
        from draft.redact import known_identifiers
        dr = load_data_room(cfg["data_room_path"])
        d = next(x for x in ds if x.customer_id == a.customer_id)
        asmt, idents = assess(d, cfg), known_identifiers(dr)
        if a.cmd == "brief":
            print(draft_brief(d, asmt, cfg, idents).markdown())
        else:
            e = draft_email(d, asmt, dr.contacts, cfg, idents, set(dr.customers.name))
            print(f"STATUS: {e.status}  variant: {e.variant}  source: {e.model_source}")
            print("Why a person:", e.review_reasons or "-", "| note:", e.note or "-")
            if e.body:
                print(f"To: {e.to.first_name} {e.to.last_name} <{e.to.email}> ({e.to.role})")
                print(f"Subject: {e.subject}\n\n{e.body}")
                print("Guardrail:", "passed" if e.guardrail.passed else e.guardrail.failures)
                print("\nPayload sent to model:", e.payload_json)
    else:
        d = next(x for x in ds if x.customer_id == a.customer_id)
        a = assess(d, cfg)
        print(json.dumps({"dossier": d.model_dump(mode="json"),
                          "assessment": a.model_dump(mode="json")}, indent=2))


if __name__ == "__main__":
    main()
