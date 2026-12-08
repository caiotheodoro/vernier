"""Focused controls for the wave-25 final-head red-run harvest evidence."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import wave25run_48050750295_harvest as harvest  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def observation(*, status: str = "completed", conclusion: str | None = "failure", head: str = harvest.FINAL_HEAD) -> dict[str, object]:
    return {
        "schema": harvest.STATE_SCHEMA + ".observation",
        "observed_at": "2026-12-08T13:00:00Z",
        "run": {
            "id": harvest.RUN_ID,
            "head_branch": harvest.INTEGRATION_BRANCH,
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


def test_exact_run_head_and_branch_are_pinned() -> None:
    assert harvest.RUN_ID == 48050750295
    assert harvest.FINAL_HEAD == "b4f11d827b61c192adc3b5fddb030d969a6268ed"
    assert harvest.INTEGRATION_BRANCH == "hillclimb/w25-integrated-vernier"


@pytest.mark.parametrize("status", ["queued", "in_progress", "waiting", "pending"])
def test_unfinished_run_is_neither_red_nor_green(status: str) -> None:
    assert harvest.classify_observation(observation(status=status, conclusion=None)) == harvest.UNFINISHED


def test_completed_failure_is_terminal_red_not_green() -> None:
    assert harvest.classify_observation(observation(conclusion="failure")) == harvest.TERMINAL_RED


def test_completed_success_is_the_only_success_state() -> None:
    assert harvest.classify_observation(observation(conclusion="success")) == harvest.TERMINAL_SUCCESS
    assert harvest.classify_observation(observation(conclusion=None)) == harvest.INCONSISTENT


def test_wrong_head_is_refused() -> None:
    assert harvest.classify_observation(observation(head="0" * 40)) == harvest.WRONG_HEAD


def test_trimmed_observation_carries_no_log_or_person_content() -> None:
    obs = observation()
    text = json.dumps(obs)
    assert "steps" not in text
    assert "actor" not in text


def test_committed_outcome_is_terminal_red_evidence() -> None:
    path = ROOT / harvest.OUTCOME_JSON
    assert path.is_file(), "the harvest outcome is not committed"
    body = json.loads(path.read_text(encoding="utf-8"))
    assert body["schema"] == harvest.STATE_SCHEMA + ".validation-artifact-outcome"
    assert body["run"]["id"] == 48050750295
    assert body["run"]["head_sha"] == harvest.FINAL_HEAD
    assert body["run"]["status"] == "completed"
    assert body["run"]["conclusion"] == "failure"
    assert body["outcome"] in {"archived", "already-archived", "refused-rule15"}
    assert "not validation success" in body["negative_evidence_meaning"]


def test_archived_object_digest_matches_filename() -> None:
    body = json.loads((ROOT / harvest.OUTCOME_JSON).read_text(encoding="utf-8"))
    if body["outcome"] == "refused-rule15":
        pytest.skip("negative evidence: no object is archived")
    import hashlib

    obj = ROOT / str(body["archive_object"])
    assert obj.is_file()
    assert hashlib.sha256(obj.read_bytes()).hexdigest() == obj.name.removesuffix(".zip")


def test_check_fixed_point_passes_on_committed_evidence() -> None:
    assert harvest.check(ROOT) == []


def test_run_is_in_the_red_ledger() -> None:
    ledger = json.loads((ROOT / "docs/CI-RED-HISTORY.json").read_text(encoding="utf-8"))
    entries = [r for r in ledger["red_runs"] if str(r.get("id")) == str(harvest.RUN_ID) or str((r.get("run") or {}).get("id")) == str(harvest.RUN_ID)]
    assert entries, "run 48050750295 is not in the append-only red ledger"
    entry = entries[0]
    assert entry.get("conclusion") == "failure"
    assert entry.get("head_sha") == harvest.FINAL_HEAD
