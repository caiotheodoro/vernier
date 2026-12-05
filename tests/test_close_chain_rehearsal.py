"""D211: the scratch walk from the post-delete rehearsal through the close with synthetic records. Bookkeeping, not a close."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import close_chain  # noqa: E402
import close_chain_rehearsal as ccr  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent


def _status() -> str:
    return subprocess.run(["git", "status", "--porcelain"], cwd=_REPO, capture_output=True, text=True, check=True).stdout


def test_the_walk_that_holds_makes_the_orders_three_pushes_and_ends_on_the_remote() -> None:
    before = _status()
    found = ccr.walk(ccr.SCENARIOS["holds"])
    assert found["stopped"] is None and found["pushes"] == sum(1 for p in close_chain.ORDER if p.push) == 3
    assert [p["phase"] for p in found["phases"]] == [p.key for p in close_chain.ORDER[ccr.FIRST - 1 :]]
    assert found["phases"][-1]["head_is_on_the_remote"]
    assert _status() == before  # nothing in this checkout is written


def test_a_refusal_at_phase_4_or_at_the_close_leaves_no_commit_and_no_push() -> None:
    early = ccr.walk(ccr.SCENARIOS["post-delete refuses: the fourth file fails only after the removal"])
    assert early["stopped"] and "post-delete-rehearsal" in early["stopped"] and early["phases"] == [] and early["pushes"] == 0 and early["nothing_left_behind"]
    red = ccr.walk(ccr.SCENARIOS["close refuses: the candidate's hosted run is red"])
    assert red["stopped"] and "ci-record-close" in red["stopped"] and red["nothing_left_behind"]
    assert red["pushes"] == 2 and red["phases"][-1]["phase"] == "push-2"  # the candidate was pushed; the closed head never is


def test_the_script_says_it_is_synthetic_and_runs_no_command_of_the_order() -> None:
    text = (_REPO / "scripts" / "close_chain_rehearsal.py").read_text()
    assert "SYNTHETIC" in ccr.SYNTHETIC and "Nothing here is a close" in text
    assert '"make"' not in text and "phase.command" not in text
