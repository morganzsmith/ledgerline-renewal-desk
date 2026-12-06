"""Every dossier and assessment turns into plain JSON (the CLI, the snapshot and the review store need it)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from dossier import build_dossiers
from rules import assess

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("as_of", ["2026-10-31", "2025-06-30", "2024-03-31"])
def test_every_dossier_and_assessment_dumps_to_json(as_of, dr, cfg):
    ds = build_dossiers(as_of, dr, cfg)
    assert ds
    for d in ds:
        json.dumps(d.model_dump(mode="json"))
        json.dumps(assess(d, cfg).model_dump(mode="json"))


def test_cli_dossier_command_runs():
    """Was crashing on numpy bools for 86 of 98 accounts (found while building the snapshot)."""
    r = subprocess.run([sys.executable, "cli.py", "dossier", "C1030"], cwd=ROOT, capture_output=True, text=True,
                       timeout=120)
    assert r.returncode == 0, r.stderr[-800:]
    out = json.loads(r.stdout)
    assert out["dossier"]["customer_id"] == "C1030" and out["dossier"]["contract"]["price_rise"] is True
