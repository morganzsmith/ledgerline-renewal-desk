"""Demo sign-in: hashes only, constant answer for unknown users, roles, fictional addresses."""
import yaml

from auth import Throttle, authenticate, hash_password, users, verify_password
from settings import ROOT

PW = "renewals-demo"


def test_hash_roundtrip_and_salted():
    h1, h2 = hash_password("abc"), hash_password("abc")
    assert h1 != h2 and verify_password("abc", h1) and not verify_password("abd", h1)
    assert not verify_password("abc", "garbage")


def test_no_plaintext_passwords_in_user_file():
    raw = (ROOT / "auth_users.yaml").read_text()
    assert PW not in raw
    for u in yaml.safe_load(raw)["users"].values():
        assert u["password_hash"].startswith("pbkdf2_sha256$")


def test_accounts_are_fictional_and_match_data_room_employees(dr=None):
    import pandas as pd
    emp = pd.read_csv(ROOT / "data_room" / "people" / "employees.csv").set_index("employee_id")
    for email, u in users().items():
        assert email.endswith("@ledgerline.example")      # .example can never be a real mailbox
        assert emp.loc[u["employee_id"], "name"] == u["name"]
        assert pd.isna(emp.loc[u["employee_id"], "end_date"])  # current employees only


def test_authenticate_roles():
    m = authenticate("Maya.Lindqvist@ledgerline.example ", PW)
    assert m and m.name == "Maya Lindqvist" and m.can_approve_discounts
    a = authenticate("maria.yardley@ledgerline.example", PW)
    assert a and not a.can_approve_discounts
    assert authenticate("maria.yardley@ledgerline.example", "nope") is None
    assert authenticate("nobody@ledgerline.example", PW) is None
    assert authenticate("", "") is None


def test_only_maya_and_daniel_are_approvers():
    approvers = {u["name"] for u in users().values() if u["role"] == "approver"}
    assert approvers == {"Maya Lindqvist", "Daniel Banerjee"}


def test_throttle_locks_after_five():
    s = {}
    t = Throttle(s)
    for _ in range(4):
        t.fail()
    assert t.locked_for() == 0
    t.fail()
    assert t.locked_for() > 0
