"""Focused controls for the wave-27 conditional close-order blocker evidence."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import runbook_closeorder_conditional as lane  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def committed() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((ROOT / lane.JSON_PATH).read_text()))


def test_committed_blocker_evidence_is_byte_current() -> None:
    assert lane.check(ROOT) == 0


def test_conditional_gate_is_false_for_the_exact_recorded_reasons() -> None:
    report = committed()
    post = report["postdelete_rehearsal"]
    assert report["evaluated_commit"] == lane.INTEGRATION_HEAD
    assert post["holds_at_correct_content"] is False
    assert post["removal_inputs_sha256"] != post["evaluated_removal_inputs_sha256"]
    assert post["appended_entries"] == ["D262"]
    assert post["evaluated_next_free_entry"] == "D330"
    assert post["problems"] == [
        "the removal edit changed since it was rehearsed",
        "removal rehearsal: it appended D262, and the next free entry in docs/DECISIONS.md is now D330; run `make waiver-followup-rehearse`",
    ]
    assert report["exact_blocker"] == "; ".join(post["problems"])


def test_execution_branch_and_decisions_were_not_taken() -> None:
    report = committed()
    execution = report["execution"]
    assert execution["postdelete_rehearsal_executed_by_this_lane"] is False
    assert execution["runbook_rehearsal_executed_by_this_lane"] is False
    assert execution["waiver_owner_package_executed_by_this_lane"] is False
    assert execution["owner_package_cascade_executed_by_this_lane"] is False
    assert execution["heldrun_in_history_rehearsal_executed_by_this_lane"] is False
    assert execution["heldrun_owner_packet_cascade_executed_by_this_lane"] is False
    assert {"owner", "waiver", "held-run", "publication", "tag", "arXiv", "close"} <= set(report["not_decided_by_this_lane"])
    assert "No docs/DECISIONS.md entry is added" in report["decision_entry_policy"]


def test_recovery_order_names_the_encoded_owner_package_cascade() -> None:
    report = committed()
    assert report["retake_order"]["order"] == ["make waiver-followup-rehearse", "make waiver-runbook-rehearse"]
    assert report["required_order_before_execution_can_be_reconsidered"] == [
        "make waiver-followup-rehearse",
        "commit exactly docs/HISTORY-WAIVER-FOLLOWUP.json and docs/HISTORY-WAIVER-FOLLOWUP.md",
        "make waiver-runbook-rehearse",
        "make waiver-owner-check",
        "commit exactly docs/HISTORY-WAIVER-OWNER-CHECK.json and docs/HISTORY-WAIVER-OWNER-CHECK.md",
        "make waiver-owner-d149-d211",
        "make check-waiver-owner-d149-d211",
        "commit exactly docs/WAIVER-OWNER-D149-D211.json and docs/WAIVER-OWNER-D149-D211.md",
        "python3 scripts/postdelete_execution_readiness.py --check",
        "python3 scripts/heldrun_rehearsal_execution_readiness.py --check",
        "execute the exact two-commit held-run in-history rehearsal procedure in docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.md",
        "python3 scripts/close_chain.py status",
    ]
    held = report["heldrun_in_history_rehearsal"]
    assert held["close_chain_phase"] == "held-run-history-rehearsal"
    assert held["close_chain_position"] == 8
    assert held["required_upstream_records"] == ["post-delete-rehearsal", "runbook-rehearsal", "waiver-owner-package"]
    assert held["execution_readiness_package"] == "docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.md"
    assert held["heavy_rehearsal_command_inside_that_procedure"] == "python3 scripts/ci_held_owner_packet.py --rehearse-in-history"
    assert held["executed_by_this_lane"] is False
    assert held["reason"] == report["execution"]["reason"]
    assert "docs/observations/held-run-owner-packet/packet.json" in held["retake_stage_paths"]
    assert "docs/OWNER-DECISION-DOSSIER.json" in held["retake_stage_paths"]


def test_evidence_inputs_are_not_frozen_scientific_inputs() -> None:
    report = committed()
    paths = {row["path"] for row in report["evaluated_input_digests"]}
    forbidden = {
        "docs/PRE-REGISTRATION.md",
        "docs/PREREG-V2.md",
        "docs/PREREG-V2.md.sha256",
        "docs/RUBRIC.md",
    }
    assert paths.isdisjoint(forbidden)
    assert not any(path.startswith(("data/membership/", "data/labels/")) for path in paths)
