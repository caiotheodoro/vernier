"""The wave-22 strict-red count finalizes only from exact run, verifier and git-range evidence."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import integration_report_wording as wording  # noqa: E402
import w22_integration_report_finalization as finalization  # noqa: E402

PYTHON = sys.executable


def test_the_committed_machine_final_report_and_count_artifact_are_current() -> None:
    assert finalization.check_final(_REPO) == []


def test_exact_completed_run_evidence_is_present_for_the_wave22_head() -> None:
    records = finalization.load_observations(_REPO)
    assert finalization.observation_problems(records) == []
    final = records["final_head"]
    assert (final["run_id"], final["head_sha"], final["status"], final["conclusion"]) == (
        47742503708,
        "186e405d145f3f3b142ad2335094414f607b0d23",
        "completed",
        "failure",
    )
    assert final["observed_at"] > final["updated_at"]


def test_the_strict_red_recount_is_machine_computed_at_the_final_head() -> None:
    evidence = finalization.compute_strict_red_count(_REPO)
    assert finalization.strict_count_problems(evidence) == []
    assert evidence["strict_ledger_horizon_commit"] == "451b270679a963d6c0100c4b0c9f553d322c51a0"
    assert evidence["wave22_final_head"] == "186e405d145f3f3b142ad2335094414f607b0d23"
    assert evidence["commit_count"] == 21
    assert evidence["commit_count"] == len(evidence["commits_after_horizon"])
    assert evidence["merge_commit_count"] == 7
    assert evidence["commits_after_horizon"][-1] == evidence["wave22_final_head"]
    committed = json.loads((_REPO / finalization.COUNT_ARTIFACT).read_text(encoding="utf-8"))
    assert committed == evidence


def test_the_final_report_corrects_20_to_21_without_close_or_green_claims() -> None:
    rendered, count_artifact = finalization.render_final_report(_REPO)
    assert "machine-final strict-red-count correction" in rendered
    assert "21 commits after it are more than run-record changes" in rendered
    assert "The number in this paragraph is rendered from that artifact computation, not transcribed." in rendered
    assert "pre-final-commit count not retaken after the reconciliation commit" in rendered
    assert "79 passed, 1 failed" in rendered
    assert "no machine-final endorsement of the draft's 80-test batch claim" in rendered
    assert "does not repair or hide the clone-object-dependent wave-21 audit artifact" in rendered
    assert "No red run is greenwashed" in rendered
    assert "not a validation-success verdict" in rendered
    assert json.loads(count_artifact)["commit_count"] == 21


def test_the_generated_report_passes_the_wording_control() -> None:
    rendered, _ = finalization.render_final_report(_REPO)
    assert wording.wording_problems(rendered, wording.load_red_ledger(_REPO)) == []


def test_finalization_is_refused_when_exact_run_evidence_is_not_exact() -> None:
    records = finalization.load_observations(_REPO)
    unfinished = copy.deepcopy(records)
    unfinished["final_head"]["status"] = "in_progress"
    unfinished["final_head"]["conclusion"] = None
    assert finalization.observation_problems(unfinished)
    wrong_head = copy.deepcopy(records)
    wrong_head["final_head"]["head_sha"] = "0" * 40
    assert finalization.observation_problems(wrong_head)
    early = copy.deepcopy(records)
    early["final_head"]["observed_at"] = "2026-12-07T03:00:00Z"
    assert finalization.observation_problems(early)
    success = copy.deepcopy(records)
    success["final_head"]["conclusion"] = "success"
    assert finalization.observation_problems(success)


def test_inconsistent_count_evidence_is_refused() -> None:
    evidence = finalization.compute_strict_red_count(_REPO)
    wrong_count = copy.deepcopy(evidence)
    wrong_count["commit_count"] = 20
    assert finalization.strict_count_problems(wrong_count)
    wrong_end = copy.deepcopy(evidence)
    wrong_end["commits_after_horizon"][-1] = "0" * 40
    assert finalization.strict_count_problems(wrong_end)
    wrong_horizon = copy.deepcopy(evidence)
    wrong_horizon["strict_ledger_horizon_commit"] = "0" * 40
    assert finalization.strict_count_problems(wrong_horizon)


def test_the_pinned_inputs_keep_the_pre_correction_count_and_verifier_evidence() -> None:
    draft = (_REPO / finalization.DRAFT_SOURCE).read_text(encoding="utf-8")
    verifier = (_REPO / finalization.VERIFIER_INPUT).read_text(encoding="utf-8")
    assert "20 commits after it are more than run-record changes" in draft
    assert "strict checker and `git rev-list` both count **21**" in verifier
    assert finalization.input_problems(draft, verifier) == []
    assert finalization.input_problems(draft.replace("20 commits after it", "21 commits after it"), verifier)
    assert finalization.input_problems(draft, verifier.replace("both count **21**", "both count **20**"))


def test_the_pinned_horizon_is_real_committed_ledger_evidence() -> None:
    assert finalization.strict_ledger_problems(_REPO) == []


def test_the_cli_check_and_self_test_pass() -> None:
    for action in ("--check-final", "--self-test"):
        result = subprocess.run(
            [PYTHON, str(_REPO / "scripts" / "w22_integration_report_finalization.py"), action],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
