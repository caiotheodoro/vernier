"""The heavyweight validation dependency contract separates provisioning defects from content failures."""

from __future__ import annotations

import importlib.metadata
import json
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import heavyweight_environment_contract as hec  # noqa: E402


@pytest.fixture(scope="module")
def artifact() -> dict[str, Any]:
    return hec.build(_REPO)


def test_the_committed_contract_and_classification_are_current() -> None:
    assert hec.check(_REPO) == []


def test_the_contract_is_tied_to_ci_pyproject_and_constraints(artifact: dict[str, Any]) -> None:
    contract = artifact["dependency_contract"]
    assert contract["ci_workflow_carries_install_command"] is True
    assert '.[dev,data,stats,probes,judges,cloud]' in contract["install_command"]
    rows = {row["name"]: row for row in contract["modules"]}
    assert rows["torch"]["heavyweight"] is True
    assert rows["transformers"]["heavyweight"] is True
    assert rows["torch"]["import_name"] == "torch"
    assert rows["transformers"]["import_name"] == "transformers"
    assert rows["aiohttp"]["contract_group"] == "strict-typecheck-cloud"
    assert rows["modal"]["contract_group"] == "strict-typecheck-cloud"
    assert rows["aiohttp"]["declaring_extra"] == "cloud"
    assert rows["modal"]["declaring_extra"] == "cloud"
    assert rows["aiohttp"]["heavyweight"] is False
    assert rows["modal"]["heavyweight"] is False
    for row in rows.values():
        assert row["declared_in_probes_extra"] is (row["declaring_extra"] == "probes")
        assert row["constraint_pin"] is not None


def test_the_wave22_torch_rows_are_environment_provisioning_not_scientific_results(artifact: dict[str, Any]) -> None:
    w22 = artifact["wave22_negative_rehearsal"]
    rows = {row["item"]: row for row in [*w22["target_rows"], *w22["test_file_rows"]]}
    assert rows["typecheck"]["kind"] == "environment provisioning defect"
    assert rows[hec.DINOV2_TEST]["kind"] == "environment provisioning defect"
    assert "before any feature, prediction or tolerance comparison ran" in rows[hec.DINOV2_TEST]["basis"]
    assert w22["dinov2_analysis"]["missing_modules_in_failure_block"] == ["torch"]
    assert "No DINOv2 feature/prediction agreement or disagreement" in w22["dinov2_analysis"]["scientific_reading"]
    typecheck = w22["typecheck_analysis"]
    assert typecheck["source_revision"] == w22["head_commit"]
    assert typecheck["classification"] == "environment provisioning defect"
    assert typecheck["content_errors"] == []
    assert {error["classification"] for error in typecheck["errors"]} == {
        "missing declared heavyweight module",
        "cascade of a missing declared heavyweight module",
    }


def test_environment_classification_does_not_excuse_independent_content_or_procedural_defects(artifact: dict[str, Any]) -> None:
    w22 = artifact["wave22_negative_rehearsal"]
    rows = {row["item"]: row for row in w22["test_file_rows"]}
    assert rows[hec.W20_AUDIT_TEST]["kind"] == "content/procedural defect independent of the Python environment"
    assert len(w22["prevalidation_failures"]) == 2
    assert all(row["kind"] == "content/procedural defect independent of the Python environment" for row in w22["prevalidation_failures"])
    assert artifact["wave22_negative_rehearsal"]["all_ok"] is False
    assert any("not by itself make the rehearsal hold" in boundary for boundary in artifact["boundary"])


def test_expected_snapshot_casualties_remain_a_separate_class(artifact: dict[str, Any]) -> None:
    rows = {row["item"]: row for row in artifact["wave22_negative_rehearsal"]["test_file_rows"]}
    for path in ("tests/test_check_release_metadata.py", "tests/test_hf_publish.py", "tests/test_snapshot_freshness.py"):
        assert rows[path]["kind"] == "expected post-delete snapshot casualty"


def test_the_preserved_log_is_the_bytes_the_negative_record_pins(artifact: dict[str, Any]) -> None:
    w22 = artifact["wave22_negative_rehearsal"]
    assert w22["validate_log_sha256_in_record"] == w22["validate_log_sha256_of_preserved_bytes"]
    evidence = {row["path"]: row for row in w22["evidence_files"]}
    assert evidence[str(hec.W22_VALIDATE_LOG)]["sha256"] == w22["validate_log_sha256_in_record"]
    assert len(evidence) == 3


def test_mypy_classification_leaves_real_type_errors_as_content_defects(tmp_path: Path) -> None:
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "example.py").write_text("x: int = 1\n")
    log = (
        "python3 -m mypy src/vernier tests scripts cloud\n"
        'scripts/example.py:1: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]\n'
    )
    analysis = hec.analyze_mypy(tmp_path, log)
    assert analysis["classification"] == "mixed environment/content failure"
    assert analysis["content_errors"] == ["scripts/example.py:1"]
    assert analysis["errors"][0]["classification"] == "content/type defect"


def test_cloud_missing_modules_are_environmental_not_type_evidence(tmp_path: Path) -> None:
    cloud = tmp_path / "cloud"
    cloud.mkdir()
    (cloud / "example.py").write_text("import modal\n")
    log = (
        "python3 -m mypy src/vernier tests scripts cloud\n"
        'cloud/example.py:1: error: Cannot find implementation or library stub for module named "modal"  [import-not-found]\n'
    )
    analysis = hec.analyze_mypy(tmp_path, log)
    assert analysis["classification"] == "environment provisioning defect"
    assert analysis["content_errors"] == []
    assert analysis["errors"][0]["classification"] == "missing declared strict-typecheck cloud module"


def test_the_strict_typecheck_boundary_refuses_cleanliness_and_regression_readings(artifact: dict[str, Any]) -> None:
    boundary = artifact["dependency_contract"]["strict_typecheck"]
    assert boundary["command"] == "python3 -m mypy src/vernier tests scripts cloud"
    assert boundary["command_surfaces"] == ["src/vernier", "tests", "scripts", "cloud"]
    assert boundary["cloud_modules"] == ["aiohttp", "modal"]
    assert "neither strict-type cleanliness nor a strict-type regression" in boundary["truthful_boundary"]
    assert any("evidence neither of type cleanliness nor of a type regression" in row for row in artifact["boundary"])


def test_missing_module_evidence_does_not_bleed_across_pytest_failure_blocks() -> None:
    log = """
=================================== FAILURES ===================================
____________________________ test_first ____________________________

tests/test_first.py:1: in test_first
    assert False
E   AssertionError
___ test_second ____________________________________________________

tests/test_second.py:1: in test_second
    import torch
E   ModuleNotFoundError: No module named 'torch'
=========================== short test summary info ============================
FAILED tests/test_first.py::test_first
FAILED tests/test_second.py::test_second
"""
    assert hec.missing_modules_by_test_file(log) == {"tests/test_first.py": [], "tests/test_second.py": ["torch"]}


def test_the_probe_reports_missing_modules_without_installing_or_becoming_validation_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hec, "module_available", lambda import_name: import_name != "torch")
    probe = hec.environment_probe(_REPO)
    assert probe["satisfies_contract"] is False
    assert probe["missing"] == ["torch"]
    assert "not validation evidence" in probe["reading"]
    row = next(row for row in probe["modules"] if row["name"] == "torch")
    assert row["present"] is False


def test_the_probe_holds_versions_to_the_constraints_pin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hec, "module_available", lambda import_name: True)

    def version(distribution: str) -> str:
        pin = hec._constraint_pin(_REPO, distribution)
        assert pin is not None
        return "0+not-the-pin" if distribution == "torch" else pin

    monkeypatch.setattr(importlib.metadata, "version", version)
    probe = hec.environment_probe(_REPO)
    assert probe["missing"] == []
    assert probe["version_mismatches"] == ["torch"]
    assert probe["satisfies_contract"] is False
    row = next(row for row in probe["modules"] if row["name"] == "torch")
    assert row["version_matches_constraint"] is False


def test_the_make_targets_are_discoverable_but_do_not_run_validation_or_install_torch() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "heavyweight-environment-contract:" in makefile
    assert "check-heavyweight-environment-contract:" in makefile
    assert "heavyweight-environment-preflight:" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate: "))
    assert "heavyweight-environment" not in validate
    for target in ("heavyweight-environment-contract:", "check-heavyweight-environment-contract:", "heavyweight-environment-preflight:"):
        block = makefile.split(target, 1)[1].split("\n\n", 1)[0]
        assert "pip install" not in block
        assert "rehearse-removal" not in block
        assert "make -k validate" not in block


def test_the_generated_artifact_is_environment_independent(artifact: dict[str, Any]) -> None:
    encoded = json.dumps(artifact)
    assert sys.executable not in encoded
    assert "distribution_version" not in encoded
    rendered = (_REPO / hec.OUT_MD).read_text()
    assert "environment provisioning defect" in rendered
    assert "content/procedural defect" in rendered
    assert "does not retake validation" in rendered
