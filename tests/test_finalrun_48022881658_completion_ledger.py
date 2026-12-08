"""Focused controls for the resumable final-head evidence-accretion machine."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import finalrun_48022881658_completion_ledger as fcl  # noqa: E402


def observation(*, status: str = "completed", conclusion: str | None = "failure", head: str = fcl.FINAL_HEAD) -> dict[str, object]:
    return {
        "schema": fcl.STATE_SCHEMA + ".observation",
        "observed_at": "2026-12-08T09:30:00Z",
        "run": {
            "id": fcl.RUN_ID,
            "head_branch": fcl.INTEGRATION_BRANCH,
            "head_sha": head,
            "status": status,
            "conclusion": conclusion,
            "run_attempt": 1,
        },
        "jobs": [
            {"id": 1, "name": "history", "status": "completed", "conclusion": "success"},
            {"id": 2, "name": "space", "status": "completed", "conclusion": "failure"},
            {"id": 3, "name": "validate", "status": "completed", "conclusion": conclusion},
        ],
    }


def test_order_control_passes() -> None:
    assert fcl.order_problems() == []


def test_executable_order_is_record_strict_ledger_archive_artifact_checks() -> None:
    assert [step.key for step in fcl.steps()] == [
        "run-record",
        "red-ledger",
        "wave24-archive",
        "validation-log-artifact",
        "offline-checks",
    ]
    ledger_commands = fcl.steps()[1].commands
    assert [command[1] for command in ledger_commands] == ["ci-red-history-observe", "ci-red-history", "check-ci-red-history"]
    assert ledger_commands[2][2:] == ("STRICT=1",)


def test_exact_run_head_and_branch_are_pinned() -> None:
    assert fcl.RUN_ID == 48022881658
    assert fcl.FINAL_HEAD == "e4e4588b8c37f099ebd2997a7b29e67968bc5acc"
    assert fcl.INTEGRATION_BRANCH == "hillclimb/w24-integrated-vernier"
    archive_command = fcl.steps()[2].commands[0]
    assert f"ABOUT_COMMIT={fcl.FINAL_HEAD}" in archive_command
    assert f"ABOUT_BRANCH={fcl.INTEGRATION_BRANCH}" in archive_command


@pytest.mark.parametrize("status", ["queued", "in_progress", "waiting", "pending"])
def test_unfinished_run_is_neither_red_nor_green(status: str) -> None:
    assert fcl.classify_observation(observation(status=status, conclusion=None)) == fcl.UNFINISHED
    refusal = fcl.terminal_refusal(observation(status=status, conclusion=None))
    assert refusal is not None
    assert "no record, ledger or archive mutation is lawful" in refusal


def test_completed_failure_is_terminal_red_not_green() -> None:
    assert fcl.classify_observation(observation(conclusion="failure")) == fcl.TERMINAL_RED
    assert fcl.terminal_refusal(observation(conclusion="failure")) is None


def test_completed_success_is_the_only_success_state() -> None:
    assert fcl.classify_observation(observation(conclusion="success")) == fcl.TERMINAL_SUCCESS
    assert fcl.classify_observation(observation(conclusion=None)) == fcl.INCONSISTENT


def test_wrong_head_is_refused_even_when_completed() -> None:
    assert fcl.classify_observation(observation(head="0" * 40)) == fcl.WRONG_HEAD
    refusal = fcl.terminal_refusal(observation(head="0" * 40))
    assert refusal is not None and fcl.FINAL_HEAD in refusal


def test_unfinished_job_makes_terminal_read_inconsistent() -> None:
    row = observation()
    row["jobs"][2]["status"] = "in_progress"  # type: ignore[index]
    assert fcl.classify_observation(row) == fcl.INCONSISTENT


def test_no_command_reruns_validation_or_publishes() -> None:
    rendered = "\n".join(" ".join(command) for step in fcl.steps() for command in step.commands)
    forbidden = ("make validate", "validate-log", "hf-publish", "git push", "gh workflow run", "gh run rerun")
    assert not any(word in rendered for word in forbidden)


def test_commit_boundaries_cover_exact_generated_surfaces() -> None:
    by_key = {step.key: step for step in fcl.steps()}
    assert by_key["run-record"].writes == ("docs/CI-RUNS.json", "docs/CI-RUNS.md", "docs/HANDOFF.md")
    assert by_key["red-ledger"].writes == ("docs/CI-RED-HISTORY.json", "docs/CI-RED-HISTORY.md")
    assert "docs/archive/" in by_key["wave24-archive"].writes
    assert by_key["offline-checks"].commit_message is None


def test_atomic_write_json_replaces_a_complete_object(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    fcl.atomic_write_json(path, {"a": 1})
    fcl.atomic_write_json(path, {"a": 2, "b": []})
    assert json.loads(path.read_text(encoding="utf-8")) == {"a": 2, "b": []}
    assert not list(tmp_path.glob("state.json.*"))


def test_trim_run_keeps_no_log_or_person_fields() -> None:
    run = {"id": fcl.RUN_ID, "head_sha": fcl.FINAL_HEAD, "head_branch": fcl.INTEGRATION_BRANCH, "actor": {"login": "somebody"}}
    jobs = [{"id": 9, "name": "validate", "status": "completed", "conclusion": "failure", "runner_name": "secret-shape"}]
    trimmed = fcl.trim_run(run, jobs, observed_at="2026-12-08T09:30:00Z")
    assert "actor" not in trimmed["run"]
    assert "runner_name" not in trimmed["jobs"][0]
