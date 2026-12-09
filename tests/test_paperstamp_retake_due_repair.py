"""Focused controls for the wave-28 paper-stamp close-order blocker evidence."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import paperstamp_retake_due_repair as lane  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def committed() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((ROOT / lane.JSON_PATH).read_text()))


def test_committed_blocker_evidence_is_byte_current() -> None:
    assert lane.check(ROOT) == 0


def test_stamp_is_due_for_the_exact_machine_reason() -> None:
    report = committed()
    assert report["evaluated_commit"] == lane.INTEGRATION_HEAD
    assert report["paper_stamp"] == {
        "committed_stamp": "1ac36646919d",
        "content_commit_stamp": "54411056f3d9",
        "retake_due": True,
        "path": "paper/generated/provenance.tex",
    }


def test_close_order_places_stamp_after_privacy_absence() -> None:
    order = committed()["close_order"]
    assert order["paper_stamp_phase"] == "paper-stamp"
    assert order["paper_stamp_position"] == 20
    assert order["paper_stamp_command"] == "make paper-tables"
    assert order["immediately_previous_phase"] == "privacy-absence"
    assert order["immediately_previous_position"] == 19
    assert order["privacy_absence_position"] == 19
    assert order["paper_stamp_retakes"] == ["paper-stamp"]
    assert order["full_order_before_paper_stamp"][-1] == "privacy-absence"
    assert order["later_order_after_paper_stamp"][:2] == ["push-2", "ci-record-close"]


def test_execution_is_refused_for_named_upstream_blockers() -> None:
    report = committed()
    execution = report["execution"]
    assert execution["paper_tables_executed_by_this_lane"] is False
    assert execution["paper_stamp_committed_by_this_lane"] is False
    assert execution["execution_allowed_at_evaluated_content"] is False
    rows = {row["record"]: row for row in report["upstream_blockers"]}
    assert rows["post-delete-rehearsal"]["close_order_position"] == 5
    assert rows["post-delete-rehearsal"]["problems"] == [
        "`make validate` was not part of the run",
        "removal rehearsal: it appended D331, and the next free entry in docs/DECISIONS.md is now D339; run `make waiver-followup-rehearse`",
    ]
    assert rows["runbook-rehearsal"]["problems"] == ["the removal edit changed since it was rehearsed"]
    assert rows["held-run-history-rehearsal"]["close_order_position"] == 8
    assert rows["privacy-absence"]["close_order_position"] == 19
    assert report["exact_blocker"] == execution["reason"]


def test_heldrun_input_drift_is_machine_checkable() -> None:
    held = committed()["heldrun_in_history_rehearsal"]
    assert held["stored_at_commit"] == "76ac636114729d8af8a4faea2d2e32245ade1a8b"
    assert held["stored_inputs_sha256"] != held["evaluated_inputs_sha256"]
    assert held["stale_at_evaluated_content"] is True
    assert held["program_drift"] == {
        "changed": ["scripts/check_ci_observations.py", "scripts/dinov2_observations.py", "scripts/evidence_archive.py"],
        "added": [],
        "removed": [],
    }
    assert held["report_file_drift"] == {"changed": [], "added": [], "removed": []}
    assert held["decision_in_stored_rehearsal"] == "NOT DECIDED"


def test_hosted_run_inputs_are_missing_without_network_harvest() -> None:
    report = committed()
    hosted = report["hosted_run_inputs"]
    assert hosted["branch"] == "hillclimb/w27-integrated-vernier"
    assert hosted["branch_named_in_run_record"] is False
    assert hosted["runs_listed_for_branch"] == 0
    assert hosted["run_ids_listed_for_branch"] == []
    assert hosted["red_ledger_rows_for_branch"] == 0
    assert hosted["red_ledger_run_ids_for_branch"] == []
    assert hosted["ledger_settlement_input_present"] is False
    assert hosted["network_observation_taken_by_this_lane"] is False
    rows = {row["record"]: row for row in report["upstream_blockers"]}
    assert rows["ci-run-record"]["close_order_position"] == 14
    assert rows["ci-red-ledger"]["close_order_position"] == 15
    assert "does not name `hillclimb/w27-integrated-vernier`" in rows["ci-run-record"]["problems"][0]
    assert "harvests no hosted run" in rows["ci-red-ledger"]["problems"][0]


def test_privacy_absence_input_is_absent_not_rewritten() -> None:
    absence = committed()["privacy_absence"]
    assert absence["schema"] == "vernier.privacy-absence/2"
    assert absence["record_commit"] == "0c8ebaa4592d803f34da69ad78b3081a6fae3b17"
    assert absence["record_commit_is_evaluated_commit"] is False
    assert absence["record_commit_is_ancestor_of_evaluated_commit"] is True
    assert absence["commits_between_record_and_evaluated_commit"] == 464
    assert absence["present_at_evaluated_content"] is False
    assert "fresh privacy-absence record" in absence["lawful_input_for_paper_stamp"]


def test_no_owner_publication_or_close_state_was_taken() -> None:
    report = committed()
    assert {"owner", "waiver", "held-run", "publication", "deposit", "tag", "pull-request", "arXiv", "close"} <= set(
        report["not_decided_by_this_lane"]
    )
    assert "No docs/DECISIONS.md entry is added" in report["decision_entry_policy"]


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
