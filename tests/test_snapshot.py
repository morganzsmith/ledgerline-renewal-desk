"""docs/SNAPSHOT.md (the text version of the demo for readers without JavaScript) matches the code."""
from snapshot import PATH, STATIC_PATH, STATIC_URL, build


def test_committed_snapshot_matches_the_code():
    fresh = build()
    assert PATH.exists(), "run `python cli.py snapshot` and commit docs/SNAPSHOT.md"
    assert PATH.read_text() == fresh, "docs/SNAPSHOT.md is stale: run `python cli.py snapshot` and commit it"


def test_snapshot_is_deterministic_and_covers_the_demo():
    a, b = build(), build()
    assert a == b
    for must in ["## 1. The renewal queue", "### Top 10 by risk", "C1002 Quill + Ingram Architects",
                 "C1030 Mercer & Banerjee LLP", "C1469 Kingsway Engineering Group", "C1096 Duarte Strategy",
                 "status **`blocked`**", "`discount_pending`", "## 5. Finance handoff", "Baseline:",
                 "12/12 self-checks passed", "Call-prep brief"]:
        assert must in a, must
    assert "/Users/" not in a and "/tmp" not in a and "@ledgerline.example" not in a


def test_served_copy_is_identical_and_linked_from_the_app():
    from pathlib import Path
    assert STATIC_PATH.read_text() == PATH.read_text(), "run `python cli.py snapshot`"
    assert STATIC_PATH.suffix == ".txt"          # .md is served as a binary download
    root = Path(__file__).resolve().parents[1]
    assert "enableStaticServing = true" in (root / ".streamlit" / "config.toml").read_text()
    assert f'"{STATIC_URL}"' in (root / "app.py").read_text()
