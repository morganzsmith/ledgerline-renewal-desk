import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(scope="session")
def cfg():
    from settings import load_config
    return load_config()


@pytest.fixture(scope="session")
def dr(cfg):
    from ingest import load_data_room
    return load_data_room(cfg["data_room_path"])


@pytest.fixture(scope="session")
def live(dr, cfg):
    from dossier import build_dossiers
    return {d.customer_id: d for d in build_dossiers(cfg["default_as_of"], dr, cfg)}


@pytest.fixture(scope="session", autouse=True)
def isolated_review_state(tmp_path_factory):
    """No test may read or write the real demo state in out/: point the review store at a temp folder."""
    import os
    old = os.environ.get("LEDGERLINE_STATE_DIR")
    os.environ["LEDGERLINE_STATE_DIR"] = str(tmp_path_factory.mktemp("review_state"))
    yield
    if old is None:
        os.environ.pop("LEDGERLINE_STATE_DIR", None)
    else:
        os.environ["LEDGERLINE_STATE_DIR"] = old
