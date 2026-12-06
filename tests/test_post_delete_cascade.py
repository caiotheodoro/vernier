"""The explicit cascade of the history-waiver removal (`scripts/post_delete_cascade.py`)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import owner_decision_dossier as odd  # noqa: E402
import post_delete_cascade as pdc  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent


def test_the_model_names_the_owner_dossier_and_its_real_dependency() -> None:
    assert [a.key for a in pdc.ARTIFACTS] == ["owner-decision-dossier"]
    artifact = pdc.ARTIFACTS[0]
    assert artifact.files == (odd.RECORD, odd.RENDERED) == pdc.WRITES
    assert "docs/HISTORY-WAIVER-CLEANUP.json" in artifact.direct_inputs
    assert "docs/HISTORY-WAIVER-FOLLOWUP.json" in artifact.direct_inputs
    assert odd.PRIVACY_ABSENCE in artifact.direct_inputs
    assert odd.PRIVACY_ABSENCE not in odd.EVIDENCE_PATHS


def test_the_plan_makes_the_rule_and_the_non_rule_change_explicit() -> None:
    plan = pdc.plan()
    assert plan["rule"].startswith("retake in this order")
    assert "D211" in plan["not_a_rule_change"]
    assert [row["key"] for row in plan["artifacts"]] == ["owner-decision-dossier"]


def test_the_cascaded_artifact_is_current_here() -> None:
    assert pdc.check(_REPO) == []


def test_retake_reports_byte_identical_files_without_inventing_a_change() -> None:
    result = pdc.retake(_REPO)
    assert result["ok"]
    assert result["artifacts"][0]["changed"] == []
    assert result["artifacts"][0]["missing"] == []
