"""The integration-report precision control refuses false confidence and passes exact wording.

Wave-18 verifier N1 was narrower than wave-17's numeric held-run error: the report was mostly
careful, but positive words such as "sound integration" and "already red in effect" carried
more certainty than an unfinished hosted run could bear. These tests hold the control to that
semantic boundary. They do not gate or rewrite any outside report.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import integration_report_wording as wording  # noqa: E402

PYTHON = sys.executable


@pytest.fixture(scope="module")
def ledger() -> dict[str, Any]:
    return wording.load_red_ledger(_REPO)


def _ledger(red_rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema": "vernier.ci_red_history.v1",
        "observations": [
            {
                "observed_at": "2026-01-01T00:00:00Z",
                "taken_at_commit": "a" * 40,
                "listing": {"runs_read": 1},
                "runs_on_this_history": 1,
                "unfinished": [],
                "red_runs_added": [row["run_id"] for row in red_rows],
                "red_runs_already_held": 0,
            }
        ],
        "red_runs": red_rows,
    }


def _red_row(run_id: int = 12345678, attempt: int = 1, conclusion: str = "failure") -> dict[str, Any]:
    return {
        "run_id": run_id,
        "attempt": attempt,
        "conclusion": conclusion,
        "branch": "lane",
        "head_sha": "b" * 40,
        "created_at": "2026-01-01T00:00:00Z",
        "event": "push",
        "jobs": [],
        "recorded_from_observation_of": "2026-01-01T00:00:00Z",
        "url": "https://example.invalid/run",
    }


def test_the_committed_red_ledger_is_the_shape_the_control_reads(ledger: dict[str, Any]) -> None:
    assert wording.red_ledger_problems(ledger) == []
    assert wording.red_attempts(ledger)


def test_the_canonical_summary_is_generated_and_passes(ledger: dict[str, Any]) -> None:
    observation = wording.latest_observation(ledger)
    summary = wording.canonical_summary(ledger)
    assert str(observation["listing"]["runs_read"]) in summary[0]
    assert str(len(observation["red_runs_added"])) in summary[0]
    assert observation["observed_at"] in summary[0]
    assert wording.wording_problems("\n".join(summary), ledger) == []


def test_the_wave18_soundness_title_is_refused(ledger: dict[str, Any]) -> None:
    problems = wording.wording_problems(wording.WAVE18_SOUNDNESS_CLAIM, ledger)
    assert any("vague positive branch characterization" in problem for problem in problems)


def test_the_wave18_red_in_effect_sentence_is_refused(ledger: dict[str, Any]) -> None:
    problems = wording.wording_problems(wording.WAVE18_RED_IN_EFFECT_CLAIM, ledger)
    assert any("red/green in effect" in problem for problem in problems)


def test_precise_time_bound_job_and_run_wording_passes(ledger: dict[str, Any]) -> None:
    # The run this example named while it was still in progress has since finished red and been
    # ledgered, so the same sentence is now a ledger contradiction the control must refuse (pinned
    # as a negative below). The positive example uses a run the ledger does not name.
    text = (
        "At the final API check before this report was written, hosted run 99999999999 on head "
        "`aabe389e4964d91ab38764eb3cf306085f792b4f` was status `in_progress`; the `space` job had failed "
        "in the stale-snapshot step and the `validate` job was still running. No run conclusion, red-ledger "
        "entry, hosted green conclusion, soundness claim, or close readiness is inferred from those job states."
    )
    assert wording.wording_problems(text, ledger) == []
    if any(str(row.get("run_id")) == "47645210443" for row in ledger.get("red_runs") or []):
        contradicting = text.replace("99999999999", "47645210443")
        assert wording.wording_problems(contradicting, ledger) != [], "the ledgered finished run contradicts the unfinished wording"


def test_an_unfinished_status_needs_a_time_or_event(ledger: dict[str, Any]) -> None:
    assert any("no observation time" in p for p in wording.wording_problems("Hosted run 12345678 is in_progress.", ledger))
    assert wording.wording_problems("As of the final API check, hosted run 12345678 was in_progress.", ledger) == []


def test_completed_alone_is_not_green(ledger: dict[str, Any]) -> None:
    text = "Hosted run 12345678 completed, therefore the candidate is green and can be closed."
    assert any("`completed` alone is not green" in p for p in wording.wording_problems(text, ledger))
    exact = "At the close observation, hosted run 12345678 was status `completed` with conclusion `success`."
    assert wording.wording_problems(exact, ledger) == []


def test_positive_vague_branch_verdicts_are_refused(ledger: dict[str, Any]) -> None:
    examples = [
        "The branch is soundly preserved.",
        "This is a validation-green head.",
        "The integration is close-ready.",
        "The integration had clean validation.",
    ]
    for text in examples:
        assert any("vague positive branch characterization" in p for p in wording.wording_problems(text, ledger)), text


def test_negated_vague_terms_in_disclaimers_are_not_assertions(ledger: dict[str, Any]) -> None:
    text = "No hosted green conclusion is claimed. The rehearsal is not a validation-green claim."
    assert wording.wording_problems(text, ledger) == []


def test_metalinguistic_criticism_is_not_a_positive_assertion(ledger: dict[str, Any]) -> None:
    text = (
        "The integration report calls the branch “soundly preserved” and says push-1 was “already red in effect”; "
        "that wording is too strong. “Sound integration” should not be read as validation-green or close-ready."
    )
    assert wording.wording_problems(text, ledger) == []


def test_a_ledgered_red_attempt_cannot_be_called_successful() -> None:
    ledger = _ledger([_red_row(12345678, 1, "failure")])
    text = "Hosted run 12345678 attempt 1 succeeded."
    assert any("committed red ledger records" in p for p in wording.wording_problems(text, ledger))


def test_a_later_attempt_is_not_a_contradiction_of_the_red_first_attempt() -> None:
    ledger = _ledger([_red_row(12345678, 1, "failure")])
    text = "Hosted run 12345678 attempt 2 was status `completed` with conclusion `success`."
    assert wording.wording_problems(text, ledger) == []


def test_a_job_success_beside_a_run_failure_is_not_a_run_success_claim() -> None:
    ledger = _ledger([_red_row(12345678, 1, "failure")])
    text = "Hosted run 12345678 attempt 1 was completed/failure: validate failed, space failed, and history succeeded."
    assert wording.wording_problems(text, ledger) == []


def test_a_ledgered_red_attempt_cannot_be_called_unfinished() -> None:
    ledger = _ledger([_red_row(12345678, 1, "failure")])
    text = "As of the final API check, hosted run 12345678 attempt 1 was in_progress."
    assert any("contradicts it" in p for p in wording.wording_problems(text, ledger))


def test_job_evidence_cannot_be_promoted_to_a_run_outcome(ledger: dict[str, Any]) -> None:
    text = "The space job failed in the snapshot step, so the run is already red."
    assert any("promoted to a run outcome" in p for p in wording.wording_problems(text, ledger))


def test_the_self_test_passes_on_the_committed_artifact(ledger: dict[str, Any]) -> None:
    assert wording.self_test(ledger) == []


def test_a_shape_the_control_cannot_read_is_named() -> None:
    assert wording.red_ledger_problems({"schema": "other", "observations": [], "red_runs": []}) != []
    incomplete_observation = _ledger([_red_row()])
    incomplete_observation["observations"][-1].pop("red_runs_added")
    assert any("red_runs_added" in problem for problem in wording.red_ledger_problems(incomplete_observation))
    success_row = _ledger([_red_row(conclusion="success")])
    assert any("non-success conclusion" in problem for problem in wording.red_ledger_problems(success_row))


def test_the_control_does_not_mutate_the_ledger() -> None:
    ledger = _ledger([_red_row()])
    before = copy.deepcopy(ledger)
    wording.wording_problems("Hosted run 12345678 attempt 1 succeeded.", ledger)
    assert ledger == before


def test_the_cli_lint_exit_codes(tmp_path: Path) -> None:
    bad = tmp_path / "bad.md"
    bad.write_text(wording.WAVE18_RED_IN_EFFECT_CLAIM, encoding="utf-8")
    result = subprocess.run([PYTHON, str(_REPO / "scripts" / "integration_report_wording.py"), "--lint-report", str(bad)], capture_output=True, text=True)
    assert result.returncode == 1
    assert "REFUSING" in result.stdout
    good = tmp_path / "good.md"
    good.write_text("This report makes no hosted-run claim.\n", encoding="utf-8")
    result = subprocess.run([PYTHON, str(_REPO / "scripts" / "integration_report_wording.py"), "--lint-report", str(good)], capture_output=True, text=True)
    assert result.returncode == 0


def test_the_make_target_is_discoverable_but_not_part_of_validate() -> None:
    makefile = (_REPO / "Makefile").read_text(encoding="utf-8")
    assert "integration-report-wording:" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate: "))
    assert "integration-report-wording" not in validate


def test_the_cli_refuses_a_ledger_shape_it_cannot_read(tmp_path: Path) -> None:
    root = tmp_path
    target = root / wording.CI_RED
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps({"schema": "other"}), encoding="utf-8")
    result = subprocess.run([PYTHON, str(_REPO / "scripts" / "integration_report_wording.py"), "--root", str(root), "--summary"], capture_output=True, text=True)
    assert result.returncode == 2
