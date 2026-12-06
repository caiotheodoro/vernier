"""The wave-20 decision-date correction is derived from commit provenance, not transcription."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import decision_date_provenance as provenance  # noqa: E402

PYTHON = sys.executable


def test_the_committed_correction_artifact_is_current() -> None:
    assert provenance.check_artifact(_REPO) == []


def test_the_two_verifier_named_dates_are_corrected_against_worker_and_merge_evidence() -> None:
    artifact = json.loads((_REPO / provenance.ARTIFACT).read_text(encoding="utf-8"))
    rows = {row["entry"]: row for row in artifact["corrections"]}
    assert set(rows) == {"D272", "D278"}
    assert rows["D272"]["incorrect_heading_date"] == "2026-12-08"
    assert rows["D278"]["incorrect_heading_date"] == "2026-12-07"
    for row in rows.values():
        assert row["corrected_heading_date"] == "2026-12-06"
        assert row["evidence_utc_date"] == "2026-12-06"
        assert row["worker_head_committed_at"].startswith("2026-12-06T")
        assert row["merge_committed_at"].startswith("2026-12-06T")


def test_the_pre_correction_input_is_the_exact_wave20_head() -> None:
    artifact = json.loads((_REPO / provenance.ARTIFACT).read_text(encoding="utf-8"))
    assert artifact["pre_correction_head"] == "8104946be5b91b0400ca157ff956a7d3e8ae935b"
    assert len(artifact["pre_correction_decisions_sha256"]) == 64


def test_shape_mutations_are_refused() -> None:
    artifact = provenance.artifact_object(_REPO)
    no_op = copy.deepcopy(artifact)
    no_op["corrections"][0]["corrected_heading_date"] = no_op["corrections"][0]["incorrect_heading_date"]
    assert provenance.artifact_problems(no_op)
    wrong_day = copy.deepcopy(artifact)
    wrong_day["corrections"][0]["corrected_heading_date"] = "2026-12-07"
    assert provenance.artifact_problems(wrong_day)
    missing = copy.deepcopy(artifact)
    del missing["corrections"][1]["worker_head"]
    assert provenance.artifact_problems(missing)


def test_the_cli_check_and_self_test_pass() -> None:
    for action in ("--check-artifact", "--self-test"):
        result = subprocess.run(
            [PYTHON, str(_REPO / "scripts" / "decision_date_provenance.py"), action],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
