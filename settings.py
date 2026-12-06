"""Load config.yaml once. Every threshold comes from here, never hard-coded."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def load_config(path: str | None = None) -> dict:
    p = Path(path) if path else ROOT / "config.yaml"
    with open(p) as f:
        cfg = yaml.safe_load(f)
    cfg["data_room_path"] = str((ROOT / cfg["data_room_path"]).resolve())
    return cfg
