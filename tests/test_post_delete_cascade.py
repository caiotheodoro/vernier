"""The explicit cascade of the history-waiver removal (`scripts/post_delete_cascade.py`)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import owner_decision_dossier as odd  # noqa: E402
import post_delete_cascade as pdc  # noqa: E402
import postdelete_readiness_inputs as readiness_inputs  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent


def test_the_model_names_the_cascaded_artifacts_and_their_real_dependencies() -> None:
    assert [a.key for a in pdc.ARTIFACTS] == ["postdelete-execution-readiness", "owner-decision-dossier"]
    readiness, dossier = pdc.ARTIFACTS
    assert readiness.files == (str(readiness_inputs.JSON_PATH), str(readiness_inputs.MD_PATH))
    assert "scripts/secret_scan.py" in readiness.direct_inputs
    assert "scripts/postdelete_execution_readiness.py" in readiness.direct_inputs
    assert dossier.files == (odd.RECORD, odd.RENDERED)
    assert tuple(path for artifact in pdc.ARTIFACTS for path in artifact.files) == pdc.WRITES
    assert "docs/HISTORY-WAIVER-CLEANUP.json" in dossier.direct_inputs
    assert "docs/HISTORY-WAIVER-FOLLOWUP.json" in dossier.direct_inputs
    assert odd.PRIVACY_ABSENCE in dossier.direct_inputs
    assert odd.PRIVACY_ABSENCE not in odd.EVIDENCE_PATHS


def test_the_plan_makes_the_rule_and_the_non_rule_change_explicit() -> None:
    plan = pdc.plan()
    assert plan["rule"].startswith("retake in this order")
    assert "D211" in plan["not_a_rule_change"]
    assert [row["key"] for row in plan["artifacts"]] == ["postdelete-execution-readiness", "owner-decision-dossier"]


def test_the_cascaded_artifact_is_current_here() -> None:
    assert pdc.check(_REPO) == []


def test_retake_reports_byte_identical_files_without_inventing_a_change() -> None:
    result = pdc.retake(_REPO)
    assert result["ok"]
    for row in result["artifacts"]:
        assert row["changed"] == [], f"{row['key']} is not byte-identical on a current tree"
        assert row["missing"] == []
