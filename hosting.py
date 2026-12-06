"""Hosted mode (Streamlit Community Cloud): many visitors share one process and one disk.

Turned on by LEDGERLINE_HOSTED=1, as an environment variable or in Streamlit secrets. When on:
- each browser session gets its own state folder under the system temp directory, so one visitor's
  approvals, outbox and finance handoff are never seen by another;
- the AI runs in mock mode whatever config.yaml says (no API key on the server; nothing leaves it);
- nothing is written into the repo folder (the backtest re-run is turned off; bytecode isn't written).

Locally (variable unset) nothing changes: state lives in out/ (or LEDGERLINE_STATE_DIR).
Kept free of Streamlit imports so it can be tested directly; the app passes in its session state.
"""
from __future__ import annotations

import os
import secrets
import shutil
import tempfile
import time
from pathlib import Path
from typing import Mapping, MutableMapping

SESSIONS_ROOT = Path(tempfile.gettempdir()) / "ledgerline-sessions"
MAX_AGE_HOURS = 24          # session folders older than this are removed when a new session starts
_TRUE = {"1", "true", "yes", "on"}


def is_hosted(secrets_: Mapping | None = None) -> bool:
    if os.environ.get("LEDGERLINE_HOSTED", "").strip().lower() in _TRUE:
        return True
    try:
        return str((secrets_ or {}).get("LEDGERLINE_HOSTED", "")).strip().lower() in _TRUE
    except Exception:   # st.secrets raises when there's no secrets file
        return False


def _sweep_old(root: Path = SESSIONS_ROOT) -> None:
    cutoff = time.time() - MAX_AGE_HOURS * 3600
    for d in root.glob("s-*"):
        try:
            if d.is_dir() and d.stat().st_mtime < cutoff:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


def session_dir(state: MutableMapping, root: Path = SESSIONS_ROOT) -> Path:
    """This browser session's private state folder, created on first use and kept in session state."""
    p = state.get("ledgerline_session_dir")
    if p and Path(p).is_dir():
        return Path(p)
    root.mkdir(parents=True, exist_ok=True)
    if not p:
        _sweep_old(root)
    d = root / f"s-{secrets.token_hex(16)}"
    d.mkdir(mode=0o700)
    state["ledgerline_session_dir"] = str(d)
    return d


def reset_session(state: MutableMapping, root: Path = SESSIONS_ROOT) -> Path:
    """Delete this session's approvals, outbox and handoff, and start a fresh folder."""
    p = state.pop("ledgerline_session_dir", None)
    if p:
        shutil.rmtree(p, ignore_errors=True)
    return session_dir(state, root)
