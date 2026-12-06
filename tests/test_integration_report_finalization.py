"""The wave-20 report finalizes only from exact completed-run evidence."""

from __future__ import annotations

import copy
import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import integration_report_finalization as finalization  # noqa: E402
import integration_report_wording as wording  # noqa: E402

PYTHON = sys.executable


def test_the_committed_machine_final_report_is_current() -> None:
    assert finalization.check_final(_REPO) == []


def test_exact_completed_run_evidence_is_present_and_final_head_is_explicit() -> None:
    records = finalization.load_observations(_REPO)
    assert finalization.observation_problems(records) == []
    final = records["final_head"]
    assert final["run_id"] == 47685294283
    assert final["head_sha"] == "8104946be5b91b0400ca157ff956a7d3e8ae935b"
    assert final["status"] == "completed"
    assert final["conclusion"] == "failure"


def test_the_final_report_replaces_the_transitional_in_progress_claim() -> None:
    rendered = finalization.render_final_report(_REPO)
    assert "machine-final evidence report" in rendered
    assert "was still `in_progress` when this report was written" not in rendered
    assert "run 47685294283 attempt 1 on head `8104946be5b91b0400ca157ff956a7d3e8ae935b` was status `completed` with conclusion `failure`" in rendered
    assert "It is not a validation success verdict, a close report" in rendered
    assert "## Accepted checkpoints (machine-generated merge order)" in rendered
    assert "`D272`: the pre-correction heading date was `2026-12-08`" in rendered
    assert "`D278`: the pre-correction heading date was `2026-12-07`" in rendered


def test_the_generated_report_passes_the_wording_control() -> None:
    rendered = finalization.render_final_report(_REPO)
    ledger = wording.load_red_ledger(_REPO)
    assert wording.wording_problems(rendered, ledger) == []


def test_finalization_is_refused_when_the_exact_evidence_is_not_exact() -> None:
    records = finalization.load_observations(_REPO)
    unfinished = copy.deepcopy(records)
    unfinished["final_head"]["status"] = "in_progress"
    unfinished["final_head"]["conclusion"] = None
    assert finalization.observation_problems(unfinished)

    wrong_head = copy.deepcopy(records)
    wrong_head["final_head"]["head_sha"] = "0" * 40
    assert finalization.observation_problems(wrong_head)

    early_observation = copy.deepcopy(records)
    early_observation["final_head"]["observed_at"] = "2026-12-06T18:00:00Z"
    assert finalization.observation_problems(early_observation)

    wrong_conclusion = copy.deepcopy(records)
    wrong_conclusion["final_head"]["conclusion"] = "success"
    assert finalization.observation_problems(wrong_conclusion)


def test_the_draft_source_is_preserved_as_a_draft() -> None:
    source = (_REPO / finalization.DRAFT_SOURCE).read_text(encoding="utf-8")
    assert "draft in progress" in source
    assert "was still `in_progress` when this report was written" in source


def test_the_make_target_is_discoverable_but_not_part_of_validate() -> None:
    makefile = (_REPO / "Makefile").read_text(encoding="utf-8")
    assert "integration-report-finalization:" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate: "))
    assert "integration-report-finalization" not in validate


def test_the_cli_check_and_self_test_pass() -> None:
    for action in ("--check-final", "--self-test"):
        result = subprocess.run(
            [PYTHON, str(_REPO / "scripts" / "integration_report_finalization.py"), action],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
