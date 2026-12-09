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


def test_an_initial_state_superseded_in_the_same_sentence_is_exact_historical_evidence(ledger: dict[str, Any]) -> None:
    """Wave-20 verifier N3: the report's parenthetical is history, not a stale current status."""
    exact = (
        "All ten worker-head runs are now known completed/failure (the one initially in progress, "
        "47678871858, completed failure at 2026-12-06T18:07:26Z); these are ledgering evidence, not integration success evidence."
    )
    assert wording.wording_problems(exact, ledger) == []
    still_unbound = "The run initially in progress, 47678871858, matters here."
    assert any("no observation time" in problem for problem in wording.wording_problems(still_unbound, ledger))


def test_completed_alone_is_not_green(ledger: dict[str, Any]) -> None:
    text = "Hosted run 12345678 completed, therefore the candidate is green and can be closed."
    assert any("`completed` alone is not green" in p for p in wording.wording_problems(text, ledger))
    exact = "At the close observation, hosted run 12345678 was status `completed` with conclusion `success`."
    assert wording.wording_problems(exact, ledger) == []


def test_positive_vague_branch_verdicts_are_refused(ledger: dict[str, Any]) -> None:
    examples = [
        "The branch is soundly preserved.",
        wording.WAVE22_SOUND_PROCEDURAL_CLAIM,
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


def test_the_wave22_strict_tail_count_is_recomputed_at_the_reports_own_head() -> None:
    head = "186e405d145f3f3b142ad2335094414f607b0d23"
    template = (
        f"- Final integration head: `{head}`\n\n"
        "- `python3 scripts/ci_red_history.py --check --strict` exits 1. The strict ledger horizon is still "
        "the wave-21 observation at `451b270679a9`; {count} commits after it are more than run-record changes.\n"
    )
    wrong = template.format(count=20)
    problems = wording.strict_tail_count_problems(wrong, _REPO)
    assert any("21 commit(s)" in problem and "not 20" in problem for problem in problems)
    assert wording.strict_tail_count_problems(template.format(count=21), _REPO) == []
    unpinned = wrong.replace(f"- Final integration head: `{head}`\n\n", "")
    assert wording.strict_tail_count_problems(unpinned, _REPO) == []


def test_the_wave26_diffcheck_observation_is_recomputed_and_grouped() -> None:
    observation = wording.diff_check_observation(_REPO, wording.WAVE26_BASE, wording.WAVE26_HEAD)
    assert observation["exit_code"] == 2
    assert observation["finding_count"] == 36
    assert observation["parse_complete"] is True
    assert observation["message_counts"] == {"trailing whitespace": 36}
    by_file = {row["path"]: row["finding_count"] for row in observation["files"]}
    assert by_file == {
        "docs/archive/objects/f55996ecc7e8036055f71304f480430935f0e49dc9db658666284f1d89b5cfff.md": 6,
        "docs/observations/w25-verifier-integration-audit/verifier-logs/deterministic.log": 1,
        "docs/observations/w25-verifier-integration-audit/verifier-logs/deterministic2.log": 1,
        "docs/observations/waiver-rehearsal/postdelete-failed-b4f11d827b61-20261208T144302Z.validate.log": 28,
    }


def test_every_wave26_diffcheck_file_is_independently_byte_pinned() -> None:
    artifact = wording.build_wave26_diffcheck_artifact(_REPO)
    assert artifact["all_files_with_findings_byte_pinned_evidence"] is True
    assert artifact["verifier_input"]["sha256"] == wording.WAVE26_VERIFIER_SHA256
    assert artifact["verifier_input"]["integration_report_sha256"] == wording.WAVE26_INTEGRATION_REPORT_SHA256
    mechanisms = {row["byte_pin"]["pinning_mechanism"] for row in artifact["file_evidence"]}
    assert mechanisms == {
        "content-addressed archive object filename",
        "wave-25 verifier-log accretion manifest",
        "post-delete rehearsal record log_sha256",
    }
    assert all(row["byte_pin"]["checks"] for row in artifact["file_evidence"])


def test_the_wave26_false_blanket_diffcheck_claim_is_recomputed_and_refused(ledger: dict[str, Any]) -> None:
    report = (
        f"Base: `{wording.WAVE26_BASE}`\n"
        f"Final integration head: `{wording.WAVE26_HEAD}`\n\n"
        f"{wording.WAVE26_DIFF_CHECK_FALSE_CLAIM}\n"
    )
    problems = wording.wording_problems(report, ledger, _REPO)
    assert any("blanket positive `git diff --check` claim is false" in problem for problem in problems)


def test_generated_exact_diffcheck_wording_passes_at_the_pinned_range(ledger: dict[str, Any]) -> None:
    artifact = wording.build_wave26_diffcheck_artifact(_REPO)
    report = (
        f"Base: `{wording.WAVE26_BASE}`\n"
        f"Final integration head: `{wording.WAVE26_HEAD}`\n\n"
        f"{artifact['generated_wording']}\n"
    )
    assert wording.wording_problems(report, ledger, _REPO) == []


def test_a_wrong_diffcheck_exit_or_count_is_refused(ledger: dict[str, Any]) -> None:
    artifact = wording.build_wave26_diffcheck_artifact(_REPO)
    wrong_count = str(artifact["generated_wording"]).replace("36 whitespace findings", "35 whitespace findings", 1)
    report = f"Base: `{wording.WAVE26_BASE}`\nFinal integration head: `{wording.WAVE26_HEAD}`\n\n{wrong_count}\n"
    problems = wording.wording_problems(report, ledger, _REPO)
    assert any("finding count is 36" in problem and "not 35" in problem for problem in problems)
    wrong_exit = str(artifact["generated_wording"]).replace("exits 2", "exits 1", 1)
    report = f"Base: `{wording.WAVE26_BASE}`\nFinal integration head: `{wording.WAVE26_HEAD}`\n\n{wrong_exit}\n"
    problems = wording.wording_problems(report, ledger, _REPO)
    assert any("exit code is 2" in problem and "not 1" in problem for problem in problems)


def test_an_unscoped_positive_diffcheck_claim_is_refused_even_before_recomputation(ledger: dict[str, Any]) -> None:
    problems = wording.wording_problems(wording.WAVE26_DIFF_CHECK_FALSE_CLAIM, ledger, _REPO)
    assert any("not machine-scoped" in problem for problem in problems)


def test_metalinguistic_criticism_of_the_false_diffcheck_claim_is_not_a_fresh_claim(ledger: dict[str, Any]) -> None:
    text = "The verifier identified `git diff --check b4f11d8..HEAD` passed as a false claim that successor reports must correct."
    assert wording.diff_check_problems(text, _REPO) == []
    assert wording.wording_problems(text, ledger, _REPO) == []


def test_the_wave26_diffcheck_artifact_is_current() -> None:
    assert wording.diffcheck_artifact_problems(_REPO) == []


def test_the_wave27_diffcheck_observation_is_recomputed_and_grouped() -> None:
    observation = wording.diff_check_observation(_REPO, wording.WAVE27_BASE, wording.WAVE27_HEAD)
    assert observation["exit_code"] == 2
    assert observation["finding_count"] == 153
    assert observation["parse_complete"] is True
    assert observation["message_counts"] == {"trailing whitespace": 153}
    by_file = {row["path"]: row["finding_count"] for row in observation["files"]}
    assert by_file == {
        "docs/WAIVER-OWNER-D149-D211.md": 3,
        "docs/archive/objects/4fdc0b9af1a8f03009fcbaa3143d28a61f99ec01ae7e46e87e80b095263e6a0b.log": 12,
        "docs/archive/objects/b4ee25c2cf53a550910413f2baa17a0c9e97b33e792e6e0728360b998d2fb7d1.md": 4,
        "docs/observations/w26-verifier-integration-audit/reports/vernier-integration.md": 4,
        "docs/observations/w26-verifier-integration-audit/verifier-logs/check-deterministic.log": 1,
        "docs/observations/w26-verifier-integration-audit/verifier-logs/diffcheck-full.txt": 36,
        "docs/observations/w26-verifier-integration-audit/verifier-logs/fixedpoints.log": 1,
        "docs/observations/w26-verifier-integration-audit/verifier-logs/focused-pytest-exact.log": 12,
        "docs/observations/w26-verifier-integration-audit/verifier-logs/focused-pytest.log": 13,
        "docs/observations/w26-verifier-integration-audit/verifier-logs/static-accounting.log": 36,
        "docs/observations/waiver-rehearsal/postdelete-failed-408fc4f6f831-20261208T201923Z.validate.log": 31,
    }
    waiver_lines = [row["line"] for row in observation["findings"] if row["path"] == wording.WAIVER_OWNER_RENDERING]
    assert waiver_lines == [90, 92, 94]


def test_the_wave27_diffcheck_files_are_classified_without_collapsing_generated_markdown_into_evidence() -> None:
    artifact = wording.build_wave27_diffcheck_artifact(_REPO)
    assert artifact["schema"] == wording.DIFFCHECK_SCHEMA_V2
    assert artifact["verifier_input"]["sha256"] == wording.WAVE27_VERIFIER_SHA256
    assert artifact["verifier_input"]["bytes"] == wording.WAVE27_VERIFIER_BYTES
    assert artifact["verifier_input"]["integration_report_sha256"] == wording.WAVE27_INTEGRATION_REPORT_SHA256
    assert artifact["verifier_input"]["integration_report_bytes"] == wording.WAVE27_INTEGRATION_REPORT_BYTES
    assert artifact["all_files_with_findings_byte_pinned_evidence"] is False
    assert artifact["classification_summary"]["byte_pinned_evidence"]["file_count"] == 10
    assert artifact["classification_summary"]["byte_pinned_evidence"]["finding_count"] == 150
    assert artifact["classification_summary"]["generator_rendered_markdown"] == {
        "file_count": 1,
        "finding_count": 3,
        "paths": [wording.WAIVER_OWNER_RENDERING],
    }
    assert artifact["classification_summary"]["unclassified"] == {"file_count": 0, "finding_count": 0, "paths": []}
    mechanisms = {row["byte_pin"]["pinning_mechanism"] for row in artifact["file_evidence"] if row["byte_pin"]["byte_pinned_evidence"]}
    assert mechanisms == {
        "content-addressed archive object filename",
        "wave-26 verifier report-preservation digest",
        "wave-26 verifier-log accretion manifest",
        "post-delete rehearsal record log_sha256",
    }
    waiver = next(row for row in artifact["file_evidence"] if row["path"] == wording.WAIVER_OWNER_RENDERING)
    assert waiver["classification"] == "generator-rendered markdown whitespace"
    assert waiver["generated_rendering"]["matches_generator_rendering"] is True
    assert waiver["generated_rendering"]["generator"] == wording.WAIVER_OWNER_GENERATOR


def test_the_wave27_imprecise_byte_preserved_evidence_log_claim_is_refused(ledger: dict[str, Any]) -> None:
    report = (
        f"Base: `{wording.WAVE27_BASE}`\n"
        f"Final pushed head: `{wording.WAVE27_HEAD}`\n\n"
        "- **N1 (false `git diff --check` claim)** — I make no blanket clean claim.\n"
        f"{wording.WAVE27_DIFF_CHECK_IMPRECISE_CLAIM}\n"
    )
    problems = wording.wording_problems(report, ledger, _REPO)
    assert any("byte-preserved/pinned-evidence scope claim is false" in problem for problem in problems)
    assert any("150 of 153 findings in 10 of 11 files" in problem for problem in problems)
    assert any("byte-preserved/pinned-evidence-log scope claim is imprecise" in problem for problem in problems)
    assert any("vernier-integration.md" in problem for problem in problems)


def test_generated_exact_wave27_diffcheck_wording_passes_at_the_pinned_range(ledger: dict[str, Any]) -> None:
    artifact = wording.build_wave27_diffcheck_artifact(_REPO)
    assert "150 findings in 10 files are independently byte-pinned evidence" in artifact["generated_wording"]
    assert "3 findings in 1 file are generator-rendered Markdown whitespace" in artifact["generated_wording"]
    assert "rather than byte-preserved evidence logs" in artifact["generated_wording"]
    report = (
        f"Base: `{wording.WAVE27_BASE}`\n"
        f"Final pushed head: `{wording.WAVE27_HEAD}`\n\n"
        f"{artifact['generated_wording']}\n"
    )
    assert wording.wording_problems(report, ledger, _REPO) == []


def test_a_collective_byte_pinned_claim_passes_only_when_recomposition_supports_it(ledger: dict[str, Any]) -> None:
    wave26_exact = (
        f"Base: `{wording.WAVE26_BASE}`\n"
        f"Final integration head: `{wording.WAVE26_HEAD}`\n\n"
        "`git diff --check` is nonzero. Every finding is in byte-pinned evidence.\n"
    )
    assert wording.wording_problems(wave26_exact, ledger, _REPO) == []
    wave27_same_shape = (
        f"Base: `{wording.WAVE27_BASE}`\n"
        f"Final integration head: `{wording.WAVE27_HEAD}`\n\n"
        "`git diff --check` is nonzero. Every finding is in byte-pinned evidence.\n"
    )
    problems = wording.wording_problems(wave27_same_shape, ledger, _REPO)
    assert any("byte-preserved/pinned-evidence scope claim is false" in problem for problem in problems)


def test_metalinguistic_criticism_of_the_wave27_imprecise_scope_is_not_a_fresh_claim(ledger: dict[str, Any]) -> None:
    text = (
        "The verifier says the integration report's byte-preserved evidence logs wording was wrong "
        "and must be corrected as a false claim about `git diff --check`."
    )
    assert wording.diff_check_problems(text, _REPO) == []
    assert wording.wording_problems(text, ledger, _REPO) == []


def test_metalinguistic_scope_criticism_and_a_following_assertion_are_kept_distinct(ledger: dict[str, Any]) -> None:
    criticism = (
        f"Base: `{wording.WAVE27_BASE}`\nFinal pushed head: `{wording.WAVE27_HEAD}`\n\n"
        "**`git diff --check` scope wording.** The report says whole-range findings are \"only in byte-preserved evidence logs\".\n"
    )
    assert wording.wording_problems(criticism, ledger, _REPO) == []
    fresh_assertion = (
        f"Base: `{wording.WAVE27_BASE}`\nFinal pushed head: `{wording.WAVE27_HEAD}`\n\n"
        "The verifier criticizes `git diff --check` wording as a false claim. "
        "Over the whole integration range, findings are \"only in byte-preserved evidence logs\".\n"
    )
    problems = wording.wording_problems(fresh_assertion, ledger, _REPO)
    assert any("byte-preserved/pinned-evidence scope claim is false" in problem for problem in problems)


def test_the_wave27_diffcheck_artifact_is_current() -> None:
    assert wording.wave27_diffcheck_artifact_problems(_REPO) == []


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
    false_diff = tmp_path / "false-diff.md"
    false_diff.write_text(
        f"Base: `{wording.WAVE26_BASE}`\nFinal integration head: `{wording.WAVE26_HEAD}`\n\n{wording.WAVE26_DIFF_CHECK_FALSE_CLAIM}\n",
        encoding="utf-8",
    )
    result = subprocess.run([PYTHON, str(_REPO / "scripts" / "integration_report_wording.py"), "--lint-report", str(false_diff)], capture_output=True, text=True)
    assert result.returncode == 1
    assert "blanket positive `git diff --check` claim is false" in result.stdout


def _pinned_red_batch_sentence(totals: str = "23 failed, 551 passed") -> str:
    return (
        "The final affected-surface pytest batch is pinned in "
        "docs/observations/focused-pytest-commands/manifest.json as "
        f"`w26-integration-affected-surface-recovered`; it ended {totals}, so the focused result is red evidence. "
        "No validation success or close readiness is inferred."
    )


def test_a_focused_batch_result_without_a_manifest_batch_id_is_refused() -> None:
    text = "The final affected-surface pytest batch ended 23 failed, 551 passed."
    problems = wording.focused_batch_report_problems(text, _REPO)
    assert any("without citing a committed manifest batch id" in problem for problem in problems)


def test_a_focused_batch_result_exactly_citing_the_recovered_w26_manifest_passes() -> None:
    assert wording.focused_batch_report_problems(_pinned_red_batch_sentence(), _REPO) == []


def test_a_focused_batch_result_must_match_the_cited_manifest_observation() -> None:
    problems = wording.focused_batch_report_problems(_pinned_red_batch_sentence("22 failed, 552 passed"), _REPO)
    assert any("does not match the recorded observation" in problem for problem in problems)
    incomplete_green_sounding = _pinned_red_batch_sentence("551 passed")
    assert any("does not match the recorded observation" in problem for problem in wording.focused_batch_report_problems(incomplete_green_sounding, _REPO))


def test_a_forward_command_without_an_execution_result_cannot_bear_a_reported_total() -> None:
    text = (
        "The focused pytest batch `w25-integration-composed-410-forward` in "
        "docs/observations/focused-pytest-commands/manifest.json ended 410 passed."
    )
    problems = wording.focused_batch_report_problems(text, _REPO)
    assert any("carries no recorded execution result" in problem for problem in problems)


def test_a_surface_label_on_one_line_and_counts_on_the_next_is_still_a_batch_claim() -> None:
    text = "Focused affected-surface pytest completed after the preservation push:\n\n23 failed, 551 passed in 263.11s\n"
    problems = wording.focused_batch_report_problems(text, _REPO)
    assert any("without citing a committed manifest batch id" in problem for problem in problems)


def test_criticism_of_historically_unpinned_focused_totals_is_not_a_fresh_unpinned_claim() -> None:
    text = (
        "The wave-26 report's focused pytest batch was reproducible but not machine-pinned: "
        "23 failed, 551 passed had no exact file list in the report itself."
    )
    assert wording.focused_batch_report_problems(text, _REPO) == []


def test_the_cli_lint_includes_the_focused_batch_manifest_control(tmp_path: Path) -> None:
    bad = tmp_path / "unpinned.md"
    bad.write_text("The final affected-surface pytest batch ended 23 failed, 551 passed.\n", encoding="utf-8")
    result = subprocess.run([PYTHON, str(_REPO / "scripts" / "integration_report_wording.py"), "--lint-report", str(bad)], capture_output=True, text=True)
    assert result.returncode == 1
    assert "without citing a committed manifest batch id" in result.stdout
    good = tmp_path / "pinned.md"
    good.write_text(_pinned_red_batch_sentence() + "\n", encoding="utf-8")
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


def _run_observation(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "schema": wording.RUN_OBSERVATION_SCHEMA,
        "run_id": 99999999999,
        "attempt": 1,
        "head_sha": "a" * 40,
        "status": "in_progress",
        "conclusion": None,
        "created_at": "2026-01-01T00:00:00Z",
        "observed_at": "2026-01-01T00:05:00Z",
        "source": "read-only GitHub API GET",
    }
    record.update(overrides)
    return record


def test_the_wave19_creation_timestamp_sentence_is_refused_as_a_missing_observation(ledger: dict[str, Any]) -> None:
    problems = wording.wording_problems(wording.WAVE19_CREATION_TIME_CLAIM, ledger)
    assert any("creation time is not the observation time" in problem for problem in problems)


def test_a_generated_unfinished_run_block_is_precise_and_passes() -> None:
    ledger = _ledger([])
    record = _run_observation()
    assert wording.hosted_run_record_problems(record) == []
    block = "\n".join(wording.hosted_run_block(record))
    assert "observation recorded at 2026-01-01T00:05:00Z" in block
    assert "creation time was 2026-01-01T00:00:00Z" in block
    assert "neither red nor green" in block
    assert wording.wording_problems(block, ledger) == []


def test_a_creation_time_copied_into_observed_at_is_refused_before_rendering() -> None:
    record = _run_observation(observed_at="2026-01-01T00:00:00Z")
    assert any("identical to created_at" in problem for problem in wording.hosted_run_record_problems(record))
    try:
        wording.hosted_run_block(record)
    except ValueError as exc:
        assert "identical to created_at" in str(exc)
    else:
        raise AssertionError("a creation timestamp copied into observed_at rendered a block")


def test_a_completed_failure_run_block_is_exact_and_not_green() -> None:
    record = _run_observation(status="completed", conclusion="failure", observed_at="2026-01-01T00:06:00Z")
    block = "\n".join(wording.hosted_run_block(record))
    assert "status `completed` with conclusion `failure`" in block
    assert "any other conclusion is not green" in block
    assert wording.wording_problems(block, _ledger([])) == []


def test_the_run_record_shape_is_strict() -> None:
    assert wording.hosted_run_record_problems(_run_observation(run_id="99999999999")) != []
    assert wording.hosted_run_record_problems(_run_observation(attempt=0)) != []
    assert wording.hosted_run_record_problems(_run_observation(head_sha="a" * 7)) != []
    assert wording.hosted_run_record_problems(_run_observation(status="completed")) != []
    assert wording.hosted_run_record_problems(_run_observation(conclusion="failure")) != []
    assert wording.hosted_run_record_problems(_run_observation(observed_at="yesterday")) != []
    without_created = _run_observation()
    without_created.pop("created_at")
    assert wording.hosted_run_record_problems(without_created) != []


def test_neither_red_nor_green_is_a_disclaimer_not_a_job_to_run_promotion() -> None:
    text = "An unfinished run is neither red nor green, and no job or step state is promoted to a run conclusion."
    assert wording.wording_problems(text, _ledger([])) == []


def test_the_cli_renders_a_run_block_and_refuses_a_bad_record(tmp_path: Path) -> None:
    good = tmp_path / "run.json"
    good.write_text(json.dumps(_run_observation()), encoding="utf-8")
    result = subprocess.run(
        [PYTHON, str(_REPO / "scripts" / "integration_report_wording.py"), "--run-block", str(good)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "observation recorded at" in result.stdout
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(_run_observation(observed_at="2026-01-01T00:00:00Z")), encoding="utf-8")
    result = subprocess.run(
        [PYTHON, str(_REPO / "scripts" / "integration_report_wording.py"), "--run-block", str(bad)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert "REFUSING" in result.stderr
    not_object = tmp_path / "list.json"
    not_object.write_text("[]", encoding="utf-8")
    result = subprocess.run(
        [PYTHON, str(_REPO / "scripts" / "integration_report_wording.py"), "--run-block", str(not_object)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert "not an object" in result.stderr


def test_soft_wrapping_cannot_hide_a_creation_time_status_claim() -> None:
    text = (
        "Push of head `7f300c3` triggered hosted run **47658619664** (created 2026-12-06T14:04:06Z), status\n"
        "`in_progress` at report time.\n"
    )
    problems = wording.wording_problems(text, _ledger([]))
    assert any("creation time is not the observation time" in problem for problem in problems)


def test_a_completed_transition_from_an_initial_unfinished_reading_is_precise_history() -> None:
    # This is the wave-20 report construction the verifier N3 named: the parenthetical is
    # historical because the same sentence gives the exact completed failure and timestamp.
    text = (
        "All ten worker-head runs are now known completed/failure (the one initially in progress, "
        "47678871858, completed failure at 2026-12-06T18:07:26Z); these are ledgering evidence, "
        "not integration success evidence."
    )
    assert wording.wording_problems(text, _ledger([])) == []


def test_an_initial_unfinished_reading_without_the_completion_half_is_still_refused() -> None:
    text = "The worker run initially in progress was 47678871858."
    assert any("no observation time" in problem for problem in wording.wording_problems(text, _ledger([])))


def test_metalinguistic_discussion_of_a_ledgered_unfinished_example_is_not_a_fresh_status_claim() -> None:
    text = (
        "The self-test's old positive example named run 47645210443 as `in_progress`, which became a ledger "
        "contradiction when the run was ledgered as finished failure; the example was replaced."
    )
    ledger = _ledger([_red_row(47645210443, 1, "failure")])
    assert wording.wording_problems(text, ledger) == []
    direct = "Hosted run 47645210443 was `in_progress` at the final check."
    assert any("contradicts it" in problem for problem in wording.wording_problems(direct, ledger))
