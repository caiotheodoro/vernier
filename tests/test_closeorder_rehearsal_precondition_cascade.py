"""Focused controls for the wave-28 close-order rehearsal precondition cascade."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import closeorder_rehearsal_precondition_cascade as lane  # noqa: E402
import waiver_rehearsal_chain as waiver_chain  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HEAD40 = "0" * 40


def committed() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((ROOT / lane.JSON_PATH).read_text()))


def canonical_log(*, rc: str = "0", head: str = HEAD40, worktree: str = "clean", command: str = "make validate", python: str = "Python 3.11.18") -> str:
    return (
        f"validation-log-v2 start=2026-12-09T00:00:00Z head={head} python={python} "
        f"python_executable=/opt/python cwd=/tmp/example worktree={worktree} command={command}\n"
        "validation output\n"
        f"validation-log-v2 rc={rc} end=2026-12-09T00:10:00Z\n"
    )


def test_committed_precondition_packet_is_byte_current() -> None:
    assert lane.check(ROOT) == 0


def test_verifier_evidence_is_mechanically_extracted_and_not_greenwashed() -> None:
    report = committed()
    evidence = report["validation_evidence"]
    assert evidence["source_sha256"] == lane.sha256_text((ROOT / lane.VERIFIER_REPORT).read_text())
    assert evidence["verified_commit"] == "54411056f3d97a80a4700c48d12c40d547fd1dc1"
    assert evidence["validation_classification"].startswith("completed red")
    assert evidence["says_no_green_exact_head_validation_exists"] is True
    assert evidence["says_next_lawful_steps_are_the_rehearsals"] is True
    assert {row["id"] for row in evidence["blocking_findings"]} == {"B1", "B2"}
    assert "No green exact-head validation exists" in report["blocker_specificity"]["b1_exact_validation"]["text"]
    assert "make waiver-followup-rehearse" in report["blocker_specificity"]["b2_close_stopped"]["text"]
    assert report["blocker_specificity"]["validation_red_test_files"] == [
        "tests/test_ci_held_owner_packet.py",
        "tests/test_history_waiver_followup.py",
        "tests/test_history_waiver_owner.py",
    ]
    assert report["blocker_specificity"]["validation_red_files_are_exactly_rehearsal_gates"] is True
    assert report["blocker_specificity"]["strict_rule_deadlock_at_the_verified_baseline"] is True


def test_machine_order_places_the_three_rehearsals_and_owner_package_lawfully() -> None:
    report = committed()
    ordering = report["machine_readable_ordering"]
    # After the mechanics-only followup retake at integrated content the runbook record is of this
    # checkout; the validation-bearing post-delete rehearsal is still the first owed step.
    assert ordering["owner_retake_order"]["order"] == [lane.POSTDELETE_COMMAND]
    assert ordering["owner_retake_order"]["blocked"] is False
    assert ordering["close_chain_positions"] == {
        "post-delete-rehearsal": 5,
        "runbook-rehearsal": 6,
        "waiver-owner-package": 7,
        "held-run-history-rehearsal": 8,
    }
    steps = [row["step"] for row in ordering["lawful_cascade_after_green_validation"]]
    assert steps == ["admission", "pre-rehearsal-input-freshness", "post-delete-rehearsal", "runbook-rehearsal", "waiver-owner-package", "held-run-history-rehearsal"]
    commands = [row["command"] for row in ordering["lawful_cascade_after_green_validation"]]
    assert lane.POSTDELETE_COMMAND in commands
    assert lane.RUNBOOK_COMMAND in commands
    assert lane.HELDRUN_COMMAND in commands
    assert commands.index(lane.POSTDELETE_COMMAND) < commands.index(lane.RUNBOOK_COMMAND) < commands.index(lane.HELDRUN_COMMAND)


def test_input_freshness_names_exact_stale_inputs_and_readiness_packages_are_current() -> None:
    report = committed()
    rehearsals = {row["key"]: row for row in report["input_freshness"]["rehearsals"]}
    post = rehearsals["post-delete-rehearsal"]["input_freshness"]
    runbook = rehearsals["runbook-rehearsal"]["input_freshness"]
    held = rehearsals["held-run-history-rehearsal"]["input_freshness"]
    assert post["current"] is False
    assert "step 'make -k validate on the committed tree the removal leaves' was not as expected" in post["problems"]
    assert post["problems"] == [
        "step 'make -k validate on the committed tree the removal leaves' was not as expected",
        "removal rehearsal: it appended D352, and the next free entry in docs/DECISIONS.md is now D354; run `make waiver-followup-rehearse`",
    ]
    assert runbook["problems"] == []
    assert held["current"] is True
    # The wave-29 held-run bootstrap retook the rehearsal lawfully; the integrated cascade now
    # observes no fingerprinted input drift. A future stale input must fail this pin again.
    assert held["drift"]["programs"]["changed"] == []
    assert held["drift"]["report_files"] == {"changed": [], "added": [], "removed": []}
    procedure = rehearsals["held-run-history-rehearsal"]["two_commit_procedure"]
    assert procedure["bootstrap_stage_exactly"] == {
        "D": ["docs/observations/held-run-owner-packet/history-rehearsal.json"],
        "M": ["docs/observations/held-run-owner-packet/packet.json", "docs/CI-HELD-RUN-OWNER-PACKET.md"],
    }
    assert procedure["retake_stage_exactly"]["A"] == ["docs/observations/held-run-owner-packet/history-rehearsal.json"]
    assert "docs/OWNER-DECISION-DOSSIER.json" in procedure["retake_stage_exactly"]["M"]
    prerequisites = {row["key"]: row for row in report["blocker_specificity"]["direct_prerequisite_freshness"]}
    assert set(prerequisites) == {"space-stats", "removal-patch", "cleanup-evidence", "followup-clone", "followup-github"}
    assert all(row["current"] is True and row["problems"] == [] for row in prerequisites.values())
    downstream = {row["id"] for row in report["blocker_specificity"]["downstream_retakes_not_rehearsal_blockers"]}
    # The publish plan and availability snapshot were retaken at integration; whatever is still
    # owed downstream is of these kinds only, and none of it blocks a rehearsal.
    assert downstream <= {"hf-plan", "availability", "paper-stamp"}
    assert report["input_freshness"]["waiver_chain"]["order"]["blocked"] == {}
    packages = report["input_freshness"]["readiness_packages"]
    assert packages["postdelete"]["check_problems"] == []
    assert packages["heldrun"]["check_problems"] == []


def test_validation_log_admission_accepts_only_green_exact_clean_head_evidence() -> None:
    assert lane.validation_log_blockers(canonical_log(), current_head=HEAD40) == []
    red_ids = {row["id"] for row in lane.validation_log_blockers(canonical_log(rc="2"), current_head=HEAD40)}
    assert red_ids == {"exact-head-validation-red"}
    wrong = canonical_log(head="1" * 40, worktree="dirty", command="make test", python="Python 3.13.0")
    wrong_ids = {row["id"] for row in lane.validation_log_blockers(wrong, current_head=HEAD40)}
    assert wrong_ids == {"validation-not-exact-head", "validation-worktree-dirty", "validation-command-not-exact", "validation-python-not-3-11"}
    malformed = lane.validation_log_blockers("not a validation log\n", current_head=HEAD40)
    assert malformed and all(row["id"] == "validation-log-malformed" for row in malformed)


def test_live_admission_without_validation_evidence_refuses_and_runs_nothing() -> None:
    result = lane.live_admission(ROOT, None)
    assert result["admit"] is False
    assert "exact-head-validation-evidence-missing" in {row["id"] for row in result["blockers"]}
    assert result["commands_this_admission_does_not_run"] == list(lane.REHEARSAL_COMMANDS)


def test_execution_and_frozen_input_boundaries_are_explicit() -> None:
    report = committed()
    execution = report["execution"]
    assert execution["postdelete_rehearsal_executed_by_this_lane"] is False
    assert execution["runbook_rehearsal_executed_by_this_lane"] is False
    assert execution["heldrun_in_history_rehearsal_executed_by_this_lane"] is False
    assert execution["validation_executed_by_this_lane"] is False
    assert execution["network_used_by_this_lane"] is False
    assert {"owner", "waiver", "held-run", "publication", "tag", "arXiv", "close"} <= set(report["not_decided_by_this_lane"])
    assert "No docs/DECISIONS.md entry is added" in report["decision_entry_policy"]
    frozen = set(report["frozen_inputs"]["protected_and_not_read"])
    assert {"docs/PRE-REGISTRATION.md", "docs/PREREG-V2.md", "docs/RUBRIC.md"} <= frozen
    assert report["frozen_inputs"]["written_or_edited"] == []
    paths = {row["path"] for row in report["evaluated_input_digests"]}
    assert {
        "docs/DECISIONS.md",
        "docs/HISTORY-WAIVER-CLEANUP.md",
        "docs/HISTORY-WAIVER-FOLLOWUP.json",
        "docs/HISTORY-WAIVER-OWNER-CHECK.json",
        "scripts/secret_scan.py",
    } <= paths
    assert paths.isdisjoint(frozen)
    assert not any(path.startswith(("data/membership/", "data/labels/")) for path in paths)


STAMP_DUE = ["`make check-paper-stamp` exits 1: Run `make paper-tables` on a clean tree"]


def _live_chain(**stale: list[str]) -> dict[str, Any]:
    problems: dict[str, list[str]] = {step.key: [] for step in waiver_chain.STEPS}
    problems.update({key.replace("_", "-"): value for key, value in stale.items()})
    return lane.chain_block(problems, set())


def test_committed_projection_is_invariant_under_the_paper_stamp_answer_and_under_nothing_else() -> None:
    """The fixed point: a stamp-only commit cannot move the committed packet, and a packet commit
    that makes the stamp due again cannot either. Every other record's answer still moves it."""
    due, current = _live_chain(paper_stamp=STAMP_DUE), _live_chain()
    assert due != current, "the live block carries the stamp answer"
    assert lane.canonical(lane.committed_chain_block(due)) == lane.canonical(lane.committed_chain_block(current))
    for step in waiver_chain.STEPS:
        if step.key in lane.HEAD_POSITIONAL_RECORDS:
            continue
        moved = lane.committed_chain_block(_live_chain(**{step.key: ["stale"], "paper-stamp": STAMP_DUE}))
        assert moved != lane.committed_chain_block(due), step.key
        assert moved["problems"][step.key] == ["stale"]
        assert next(row for row in moved["step_contracts"] if row["key"] == step.key)["current"] is False


def test_paper_stamp_is_declared_positional_not_reported_current() -> None:
    assert set(lane.HEAD_POSITIONAL_RECORDS) == {"paper-stamp"}
    block = lane.committed_chain_block(_live_chain(paper_stamp=STAMP_DUE))
    row = next(row for row in block["step_contracts"] if row["key"] == "paper-stamp")
    assert row["current"] is None and row["head_positional"] is True and row["problems"] == []
    assert "paper-stamp" not in block["problems"]
    assert block["head_positional_records"] == [{"key": "paper-stamp", **lane.HEAD_POSITIONAL_RECORDS["paper-stamp"]}]
    chain = committed()["input_freshness"]["waiver_chain"]
    assert chain["head_positional_records"] == block["head_positional_records"]
    assert next(row for row in chain["step_contracts"] if row["key"] == "paper-stamp")["current"] is None
    assert "`paper-stamp` (`make check-paper-stamp`)" in (ROOT / lane.MD_PATH).read_text()


def test_live_admission_still_asks_the_paper_stamp() -> None:
    """The projection is of the committed packet only: the live gate keeps the stamp's answer."""
    live = _live_chain(paper_stamp=STAMP_DUE)
    assert live["problems"]["paper-stamp"] == STAMP_DUE
    assert "paper-stamp" in live["order"]["stale"]
    result = lane.live_admission(ROOT, None)
    stamp_due = lane.cached_chain_detect(ROOT)[0]["paper-stamp"]
    assert ("paper-stamp" in result["waiver_chain_order"]["stale"]) is bool(stamp_due)
