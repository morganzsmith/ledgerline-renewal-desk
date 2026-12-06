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
