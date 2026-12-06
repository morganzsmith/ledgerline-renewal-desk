"""Search and filter helpers."""
from queue_filters import account_flags, any_flag, matches
from rules import assess


def test_matches_every_word_any_field_case_and_punctuation_insensitive():
    assert matches("", "anything")
    assert matches("duarte", "C1096", "Duarte Strategy")
    assert matches("QUILL ingram", "Quill + Ingram Architects")
    assert matches("nadia c1030", "C1030", "Mercer", "Nadia Upton")
    assert not matches("nadia c1002", "C1030", "Mercer", "Nadia Upton")
    assert matches("anders.wexler@", "anders.wexler@quillingramarchitects.example")
    assert not matches("zzz", "C1096", None)


def test_any_flag():
    assert any_flag(["Dispute"], [])
    assert any_flag(["Enterprise", "Dispute"], ["Overdue", "Dispute"])
    assert not any_flag(["Enterprise"], ["Overdue"])
    assert any_flag(["Top 50"], ["Top 50"])


def test_flags_on_known_accounts(live, cfg):
    f = lambda c: account_flags(live[c], assess(live[c], cfg), cfg)  # noqa: E731
    assert {"Enterprise", f"Top {cfg['top_n_by_arr']}", "Dispute", "Low seat use"} <= set(f("C1096"))
    assert {"Dispute", "Overdue"} <= set(f("C1030"))
    assert {"Overdue", "Paid but unmatched"} <= set(f("C1469"))
    assert f("C1002") == [] or "Dispute" not in f("C1002")


def test_flag_counts_match_dossiers(live, cfg):
    n_ent = sum("Enterprise" in account_flags(d, assess(d, cfg), cfg) for d in live.values())
    assert n_ent == sum(d.is_enterprise for d in live.values())
