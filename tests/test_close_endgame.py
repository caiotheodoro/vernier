"""The safe endgame contract after red pushed heads (`scripts/close_endgame.py`).

These tests are offline. The end-to-end rehearsal uses scratch git repositories and synthetic
hosted-run answers only; it is evidence about control flow, never about a real validation run.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "scripts"))

import close_automation as ca  # noqa: E402
import close_chain as cc  # noqa: E402
import close_endgame as ce  # noqa: E402
import close_runs as cr  # noqa: E402


def test_the_narrow_tail_is_the_exact_record_ledger_privacy_stamp_push_order() -> None:
    assert ce.narrow_tail() == (
        "ci-runs-record",
        "ci-red-ledger",
<<<<<<< HEAD
        "close-integration-checklist",
        "close-verifier-adversarial-audit-after-ledger",
||||||| aabe389
=======
        ce.PROCEDURAL_ARTIFACTS,
>>>>>>> origin/hillclimb/w19/vernier-owner-dossier-availability-order-repair
        "close-runs-settled",
        "close-integration-checklist",
        "privacy-absence",
        "paper-stamp",
        ce.PUSH2_FRESHNESS_GATE,
        "push-2",
        ce.CANDIDATE_GREEN_GATE,
        "ci-record-close",
        "ci-record-close-stamp",
        ce.PUSH3_FRESHNESS_GATE,
        "push-3",
        "closed",
    )
    tail = ce.narrow_tail()
<<<<<<< HEAD
    assert tail.index("ci-runs-record") < tail.index("ci-red-ledger") < tail.index("close-integration-checklist") < tail.index("privacy-absence") < tail.index("paper-stamp") < tail.index("push-2")
    assert tail.index(ce.CANDIDATE_GREEN_GATE) < tail.index("ci-record-close") < tail.index("ci-record-close-stamp") < tail.index("push-3")
||||||| aabe389
    assert tail.index("ci-runs-record") < tail.index("ci-red-ledger") < tail.index("privacy-absence") < tail.index("paper-stamp") < tail.index("push-2")
    assert tail.index(ce.CANDIDATE_GREEN_GATE) < tail.index("ci-record-close") < tail.index("ci-record-close-stamp") < tail.index("push-3")
=======
    assert tail.index("ci-runs-record") < tail.index("ci-red-ledger") < tail.index(ce.PROCEDURAL_ARTIFACTS) < tail.index("privacy-absence") < tail.index("paper-stamp") < tail.index(ce.PUSH2_FRESHNESS_GATE) < tail.index("push-2")
    assert tail.index(ce.CANDIDATE_GREEN_GATE) < tail.index("ci-record-close") < tail.index("ci-record-close-stamp") < tail.index(ce.PUSH3_FRESHNESS_GATE) < tail.index("push-3")
>>>>>>> origin/hillclimb/w19/vernier-owner-dossier-availability-order-repair


def test_the_wide_endgame_is_the_whole_close_order_with_explicit_run_gates() -> None:
    wide = ce.endgame_order(wide_fix=True)
    close_keys = [phase.key for phase in cc.ORDER]
    assert [key for key in wide if key not in {ce.FIRST_PUSH_GATE, ce.CANDIDATE_GREEN_GATE, ce.PROCEDURAL_ARTIFACTS, ce.PUSH2_FRESHNESS_GATE, ce.PUSH3_FRESHNESS_GATE}] == close_keys
    assert wide.index("push-1") < wide.index(ce.FIRST_PUSH_GATE) < wide.index("ci-runs-record")
    assert wide.index("owner-decision-dossier") < wide.index("ci-runs-record") < wide.index("privacy-absence")
    assert wide.index(ce.CANDIDATE_GREEN_GATE) < wide.index("ci-record-close")


def test_green_is_exactly_completed_success_and_everything_else_is_a_refusal_reason() -> None:
    assert ce.green_gate_reason("completed", "success") is None
    for status, conclusion in (
        ("completed", "failure"),
        ("completed", "cancelled"),
        ("completed", "timed_out"),
        ("completed", None),
        ("in_progress", "success"),
        ("queued", None),
    ):
        reason = ce.green_gate_reason(status, conclusion)
        assert reason is not None and "success" in reason
    assert ca.classify_run(ca.HostedRun(1, "completed", "failure")) == ca.RED


def test_the_retired_w15_poller_is_refused_and_the_safe_controller_is_not() -> None:
    reason = ce.legacy_restart_reason(f"sh {ce.LEGACY_POLLER}")
    assert reason is not None and "completed" in reason and "success" in reason
    assert ce.legacy_restart_reason("python3 scripts/close_automation.py close-candidate --branch x") is None


def test_the_endgame_order_does_not_invent_a_parallel_red_candidate_recovery() -> None:
    model = tuple(
        event.key.split("/", 1)[0]
        for event in cr.executed(1)
        if not isinstance(event, cr.RunEnds)
    )
    mine = tuple(key for key in ce.endgame_order() if key not in {ce.CANDIDATE_GREEN_GATE, ce.PROCEDURAL_ARTIFACTS, ce.PUSH2_FRESHNESS_GATE, ce.PUSH3_FRESHNESS_GATE})
    assert mine == model[model.index("fix") :]
    assert ce.order_control_failures() == []


def test_the_scratch_end_to_end_rehearsal_walks_the_contract_and_every_control_holds() -> None:
    found = ce.rehearse_red_candidate_endgame()
    assert tuple(found["recovery_tail_after_repair"]) == ce.narrow_tail()
    for key, value in found.items():
        if key.endswith("_refused_before_any_move") or key.endswith("_before_repair") or key.startswith(("record_before", "ledger_before", "privacy_absence_before", "stamp_before", "green_gate_before", "second_stamp_before", "synthetic_closed_checks", "ended_clean", "scratch_repository", "repair_was")):
            assert value is True or value == "yes", (key, value)
    assert found["first_candidate_cycle"][:4] == ["ci-runs-record", "ci-red-ledger", "close-integration-checklist", "close-verifier-adversarial-audit"]
    assert found["legacy_restart_refused_before_any_move"] == "yes"
    assert found["red_candidate_close_refused_before_repair"] == "yes"


def test_the_page_is_the_rendering_and_names_the_required_controls() -> None:
    page = (_ROOT / ce.DOC).read_text()
    assert page == ce.render()
    for text in (
        ce.LEGACY_POLLER,
        "completed` plus conclusion `success",
        "owner-decision dossier",
        "ci-runs-record",
        "ci-red-ledger",
        "privacy-absence",
        "paper-stamp",
        "push-2",
        "ci-record-close-stamp",
        "No frozen input",
    ):
        assert text in page
    assert ce.main(["check"]) == 0


@pytest.mark.parametrize("key", ["ci-runs-record", "ci-red-ledger", "close-integration-checklist", "close-verifier-adversarial-audit-after-ledger", "privacy-absence", "paper-stamp", "push-2", "ci-record-close", "ci-record-close-stamp", "push-3"])
def test_every_tail_key_is_a_real_close_phase(key: str) -> None:
    assert key in {phase.key for phase in cc.ORDER}
