"""Load the rewritten renewal templates from templates/renewal.md."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).with_name("renewal.md")
VARIANTS = ("standard", "price_uplift", "seat_change", "call_invitation")


@lru_cache(maxsize=1)
def load_templates() -> dict[str, dict]:
    text = PATH.read_text()
    parts = re.split(r"<!-- variant: (\w+) -->\n", text)
    out = {}
    for name, body in zip(parts[1::2], parts[2::2]):
        subject, _, rest = body.strip().partition("\n\n")
        out[name] = {"subject": subject.removeprefix("Subject: ").strip(), "body": rest.strip() + "\n",
                     "ai_slots": re.findall(r"\{\{ai:(\w+)\}\}", rest)}
    assert set(out) == set(VARIANTS), out.keys()
    return out
