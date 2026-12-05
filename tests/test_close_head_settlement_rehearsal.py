"""The closed-head settlement rehearsal (`scripts/close_head_settlement_rehearsal.py`).

The rehearsal itself builds scratch repositories and runs the production close logic against
scripted in-memory GitHub answers. These tests hold the invariant it exists to demonstrate;
they do not pin the scratch commit hashes, which are git's business.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "scripts"))

import close_head_settlement_rehearsal as rehearsal  # noqa: E402


def test_two_closed_heads_are_settled_by_descendant_exact_commit_reads_and_the_newest_stays_owed() -> None:
    found = rehearsal.rehearse()
    first = found["first_owed_then_settled"]
    second = found["second_owed_then_settled"]
    newest = found["still_owed_by_construction"]
    assert len(first) == len(second) == len(newest) == 12
    assert len({first, second, newest}) == 3
    assert found["exact_commit_calls"] == [(first,), (second,)]
    assert found["settled_states"][first] == ["success"]
    assert found["settled_states"][second] == ["failure"]
    assert found["settled_states"][newest] == []


def test_the_rehearsal_is_wired_but_not_a_prerequisite_of_validate() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    assert "\nclose-head-settlement-rehearsal:" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "close-head-settlement-rehearsal" not in validate
