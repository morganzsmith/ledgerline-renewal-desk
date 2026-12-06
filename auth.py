"""Demo sign-in for the Renewal Desk. FICTIONAL accounts only.

Who can sign in is listed in `auth_users.yaml`: six Ledgerline employees from
data_room/people/employees.csv (the four account managers, the Head of CS and the COO).
Passwords are stored only as salted PBKDF2-SHA256 hashes. The shared demo password is in the README.

This is a stand-in for single sign-on, not a security boundary: it makes the reviewer's name on every
approval come from a sign-in instead of a pick list. Real use needs the company's SSO.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time
from dataclasses import dataclass
from functools import lru_cache

import yaml

from settings import ROOT

ITERATIONS = 200_000
MAX_FAILURES = 5
LOCKOUT_SECONDS = 30
# The shared demo password (published in the README and, on the hosted demo, on the sign-in page). The
# accounts are fictional; this exists so a stranger can get in. It is checked against the stored hashes like
# any other password, so the one-click buttons go through the real sign-in path.
DEMO_PASSWORD = "renewals-demo"


@dataclass(frozen=True)
class User:
    email: str
    name: str
    title: str
    employee_id: str
    role: str            # "am" | "approver"

    @property
    def can_approve_discounts(self) -> bool:
        return self.role == "approver"


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters, salt, digest = stored.split("$")
    except ValueError:
        return False
    if algo != "pbkdf2_sha256":
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iters))
    return hmac.compare_digest(dk.hex(), digest)


@lru_cache
def _load(path: str) -> dict:
    with open(path) as f:
        return yaml.safe_load(f)["users"]


def users(path: str | None = None) -> dict[str, dict]:
    return _load(path or str(ROOT / "auth_users.yaml"))


def demo_accounts(path: str | None = None) -> list[dict]:
    """The active demo accounts, for the hosted sign-in panel: email, name, title, can_release_discount."""
    return [{"email": e, "name": u["name"], "title": u["title"], "can_release_discount": u["role"] == "approver"}
            for e, u in users(path).items() if u.get("active", True)]


def demo_user(email: str | None, path: str | None = None) -> User | None:
    """For development only: the account named by LEDGERLINE_AUTO_SIGN_IN, without a password.
    Off unless that environment variable is set; an unknown or inactive email is ignored."""
    email = (email or "").strip().lower()
    u = users(path).get(email) if email else None
    if not u or not u.get("active", True):
        return None
    return User(email=email, name=u["name"], title=u["title"], employee_id=u["employee_id"], role=u["role"])


def authenticate(email: str, password: str, path: str | None = None) -> User | None:
    """Same work and same answer for an unknown email and a wrong password."""
    email = (email or "").strip().lower()
    u = users(path).get(email)
    stored = u["password_hash"] if u else hash_password("x", b"\0" * 16)  # constant work for unknown users
    ok = verify_password(password or "", stored)
    if not (u and ok and u.get("active", True)):
        return None
    return User(email=email, name=u["name"], title=u["title"], employee_id=u["employee_id"], role=u["role"])


class Throttle:
    """Per-session lockout after repeated failures (kept in Streamlit session state)."""

    def __init__(self, state: dict):
        self.s = state
        self.s.setdefault("auth_failures", 0)
        self.s.setdefault("auth_locked_until", 0.0)

    def locked_for(self) -> int:
        return max(0, int(self.s["auth_locked_until"] - time.time()))

    def fail(self):
        self.s["auth_failures"] += 1
        if self.s["auth_failures"] >= MAX_FAILURES:
            self.s["auth_locked_until"] = time.time() + LOCKOUT_SECONDS
            self.s["auth_failures"] = 0

    def success(self):
        self.s["auth_failures"] = 0
        self.s["auth_locked_until"] = 0.0
