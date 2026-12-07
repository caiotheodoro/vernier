"""The wave-21 report finalizes only from exact completed-run and verifier evidence."""

from __future__ import annotations

import copy
import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import integration_report_wording as wording  # noqa: E402
import w21_integration_report_finalization as finalization  # noqa: E402

PYTHON = sys.executable


def test_the_committed_machine_final_report_is_current() -> None:
    assert finalization.check_final(_REPO) == []


def test_exact_completed_run_evidence_is_present_for_both_preservation_heads() -> None:
    records = finalization.load_observations(_REPO)
    assert finalization.observation_problems(records) == []
    final = records["final_preservation_head"]
    first = records["first_preservation_head"]
    assert (final["run_id"], final["head_sha"], final["status"], final["conclusion"]) == (
        47716097675,
        "57f460fb3a802855eb807810be62fdbbe6125ee1",
        "completed",
        "failure",
    )
    assert (first["run_id"], first["head_sha"], first["status"], first["conclusion"]) == (
        47710021766,
        "6469fa7840d6bdb78c087f94a07c99e7e6a60634",
        "completed",
        "failure",
    )


def test_the_final_report_corrects_the_failure_taxonomy_without_close_or_green_claims() -> None:
    rendered = finalization.render_final_report(_REPO)
    assert "machine-final evidence report" in rendered
    assert "still-unrehearsed waiver/snapshot currency classes" in rendered
    assert "deterministic dependency-contract/fixture composition defect" in rendered
    assert "scripts/waiver_rule_decision.py" in rendered
    assert "not merely rehearsal currency" in rendered
    assert "interruption evidence only, neither positive nor negative completion" in rendered
    assert "At final report write time it is still running" not in rendered
    assert "No red run is greenwashed" in rendered
    assert "not a validation-success verdict" in rendered


def test_the_generated_report_passes_the_wording_control() -> None:
    rendered = finalization.render_final_report(_REPO)
    assert wording.wording_problems(rendered, wording.load_red_ledger(_REPO)) == []


def test_finalization_is_refused_when_exact_run_evidence_is_not_exact() -> None:
    records = finalization.load_observations(_REPO)
    unfinished = copy.deepcopy(records)
    unfinished["final_preservation_head"]["status"] = "in_progress"
    unfinished["final_preservation_head"]["conclusion"] = None
    assert finalization.observation_problems(unfinished)
    wrong_head = copy.deepcopy(records)
    wrong_head["final_preservation_head"]["head_sha"] = "0" * 40
    assert finalization.observation_problems(wrong_head)
    early = copy.deepcopy(records)
    early["final_preservation_head"]["observed_at"] = "2026-12-06T20:00:00Z"
    assert finalization.observation_problems(early)
    success = copy.deepcopy(records)
    success["final_preservation_head"]["conclusion"] = "success"
    assert finalization.observation_problems(success)


def test_the_pinned_inputs_keep_the_transitional_draft_and_verifier_taxonomy_evidence() -> None:
    draft = (_REPO / finalization.DRAFT_SOURCE).read_text(encoding="utf-8")
    verifier = (_REPO / finalization.VERIFIER_INPUT).read_text(encoding="utf-8")
    assert "close-order validation is still in progress" in draft
    assert "still-unrehearsed waiver/snapshot currency classes" in draft
    assert "At final report write time it is still running" in draft
    assert "substantive cascade/fixture composition defect" in verifier
    assert finalization.input_problems(draft, verifier) == []
    assert finalization.input_problems(draft, verifier.replace("substantive cascade/fixture composition defect", "currency defect"))


def test_the_cli_check_and_self_test_pass() -> None:
    for action in ("--check-final", "--self-test"):
        result = subprocess.run(
            [PYTHON, str(_REPO / "scripts" / "w21_integration_report_finalization.py"), action],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
