"""Machine-generated focused pytest command manifests are exact and non-inventing.

Wave-24 verifier N1 is repaired forward by pinning executable commands in generated
artifacts. The historical 157/298-passed integration-report totals remain visible as
non-executable claims because their selections were never recorded; these tests refuse to
invent them.
"""

from __future__ import annotations

import copy
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import focused_pytest_command_manifest as manifest  # noqa: E402

PYTHON = sys.executable


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    return manifest.build(_REPO)


def _batch(record: dict[str, Any], batch_id: str) -> dict[str, Any]:
    return next(row for row in record["batches"] if row["id"] == batch_id)


def test_the_input_is_the_pinned_shape() -> None:
    found = manifest.load_input(_REPO)
    assert manifest.input_problems(found) == []
    assert found["source_documents"]["w24-independent-verifier"]["sha256"] == manifest.W24_VERIFIER_SHA256
    assert sorted(row["claimed_passed"] for row in found["unreconstructed_historical_claims"]) == [157, 298, 410]


def test_the_committed_manifest_is_current_and_says_what_it_is_not(record: dict[str, Any]) -> None:
    assert (_REPO / manifest.OUT_JSON).read_text(encoding="utf-8") == manifest.render_json(record)
    assert (_REPO / manifest.OUT_MD).read_text(encoding="utf-8") == manifest.render_md(record)
    assert record["decides"].startswith("nothing")
    assert "not validation-green evidence" in record["decides"]
    assert "never itself test-success evidence" in record["interpreter_contract"]


def test_the_wave24_verifier_batch_command_is_executable_and_exact(record: dict[str, Any]) -> None:
    batch = _batch(record, "w24-independent-verifier-repair-boundary")
    assert batch["command"]["argv"] == [
        "python3.11",
        "-m",
        "pytest",
        "-q",
        "tests/test_w23_verifier_integration_audit.py",
        "tests/test_validation_log_hosted_artifact.py",
        "tests/test_postdelete_negative_evidence.py",
        "tests/test_held_run_report_wording.py",
        "tests/test_boundary_adoption_package.py",
    ]
    assert batch["command"]["shell"].startswith("python3.11 -m pytest -q tests/test_w23_verifier_integration_audit.py")
    assert batch["static_test_function_count"] == 66
    assert batch["result_observation"]["passed"] == 66
    assert batch["result_observation"]["passed_equals_static_test_function_count"] is True
    assert "not a claim about the verifier's literal shell line" in batch["result_observation"]["command_provenance"]


def test_lane_batches_are_focused_commands_without_result_claims(record: dict[str, Any]) -> None:
    lane_batches = [row for row in record["batches"] if row["id"].startswith("w25-")]
    assert len(lane_batches) == 6
    single_file = [row for row in lane_batches if len(row["test_files"]) == 1]
    forward = [row for row in lane_batches if row["id"].endswith("-forward")]
    assert len(single_file) == 4
    assert len(forward) == 2
    assert all(row["test_files"][0]["path"].startswith("tests/test_") for row in lane_batches)
    assert all(row["result_observation"] is None for row in lane_batches)
    assert all("python3.11" == row["command"]["argv"][0] for row in lane_batches)


def test_wave25_forward_reconstruction_commands_are_explicitly_non_historical(record: dict[str, Any]) -> None:
    verifier = _batch(record, "w25-verifier-changed-test-surface-forward")
    composed = _batch(record, "w25-integration-composed-410-forward")
    assert len(verifier["test_files"]) == 17
    assert len(composed["test_files"]) == 18
    assert "tests/test_export_space_data.py" in {row["path"] for row in composed["test_files"]}
    assert {row["path"] for row in verifier["test_files"]} < {row["path"] for row in composed["test_files"]}
    for batch in (verifier, composed):
        assert batch["result_observation"] is None
        assert "not the historical" in batch["selection_provenance"]
        assert "no historical" in batch["selection_provenance"]
        assert "377" not in batch["command"]["shell"]
        assert "410" not in batch["command"]["shell"]


def test_wave26_exact_red_batch_is_machine_pinned_without_greenwashing(record: dict[str, Any]) -> None:
    batch = _batch(record, "w26-integration-affected-surface-recovered")
    assert len(batch["test_files"]) == 24
    assert batch["test_files"][0]["path"] == "tests/test_ci_observations.py"
    assert batch["test_files"][-1]["path"] == "tests/test_w24_verifier_integration_audit.py"
    result = batch["result_observation"]
    assert result["status"] == "failed"
    assert result["collected"] == 574
    assert result["passed"] == 551
    assert result["failed"] == 23
    assert result["passed"] + result["failed"] == result["collected"]
    assert "not presented as the original integrator invocation" in result["command_provenance"]
    assert "not a pre-execution pin" in result["command_provenance"]
    assert result["head_sha"] == "408fc4f6f8317791549c630a36b35492d2ce1251"
    assert batch["execution_pinning"]["mode"] == "post-hoc-composition-recovery"
    assert batch["execution_pinning"]["pinned_before_execution"] is False
    assert any(row["current_bytes_equal_result_head"] is False for row in batch["test_files"])
    assert batch["command"]["argv"][:3] == ["python3.11", "-m", "pytest"]
    assert "tests/test_ci_observations.py" in batch["command"]["shell"]
    assert "tests/test_w24_verifier_integration_audit.py" in batch["command"]["shell"]
    text = manifest.render_md(record)
    assert "Recorded observation: 551 passed, 23 failed" in text
    assert "not validation-green evidence" in text


def test_the_historical_unreconstructable_totals_are_visible_not_repaired_by_invention(record: dict[str, Any]) -> None:
    rows = record["unreconstructed_historical_claims"]
    assert sorted(row["claimed_passed"] for row in rows) == [157, 298, 410]
    assert all("exact test selection" in row["reason"] for row in rows)
    assert all((row.get("result_observation") or {}).get("passed") not in {157, 298, 410} for row in record["batches"])
    assert all("157" not in row["id"] and "298" not in row["id"] for row in record["batches"])
    assert "w25-integration-composed-410-forward" in {row["id"] for row in record["batches"]}
    markdown = manifest.render_md(record)
    assert "not executable here" in markdown
    assert "invent evidence" in markdown


def test_input_attacks_are_detected() -> None:
    original = manifest.load_input(_REPO)
    attacks: tuple[Callable[[dict[str, Any]], None], ...] = (
        lambda found: found.__setitem__("schema", "wrong"),
        lambda found: found["source_documents"]["w24-independent-verifier"].__setitem__("sha256", "0" * 64),
        lambda found: found["source_documents"]["w24-independent-verifier"].__setitem__("bytes", 1),
        lambda found: found["batches"].pop(),
        lambda found: found["batches"][0].__setitem__("interpreter", "python3"),
        lambda found: found["batches"][0]["test_files"].append("tests/test_w23_verifier_integration_audit.py"),
        lambda found: found["batches"][0].__setitem__("evidence_source", "not-a-source"),
        lambda found: found["batches"][0]["result_observation"].__setitem__("passed", 0),
        lambda found: found["batches"][0]["result_observation"].__setitem__("failed", 1),
        lambda found: found["batches"][-1].__setitem__("selection_provenance", "canonical reconstruction"),
        lambda found: found["batches"][-1]["test_files"].reverse(),
        lambda found: found["batches"][-1]["result_observation"].__setitem__("failed", 0),
        lambda found: found["batches"][-1]["result_observation"].__setitem__("collected", 573),
        lambda found: found["batches"][-1]["execution_pinning"].__setitem__("pinned_before_execution", True),
        lambda found: found["unreconstructed_historical_claims"][0].__setitem__("claimed_passed", 156),
        lambda found: found["unreconstructed_historical_claims"][0].__setitem__("reason", "missing"),
    )
    for attack in attacks:
        found = copy.deepcopy(original)
        attack(found)
        assert manifest.input_problems(found), attack


def test_missing_named_test_files_refuse_generation(tmp_path: Path) -> None:
    found = manifest.load_input(_REPO)
    assert manifest._valid_test_file("tests/test_example.py")
    assert not manifest._valid_test_file("tests/not_a_test.py")
    assert not manifest._valid_test_file("../test_example.py")
    empty = tmp_path / "tests"
    empty.mkdir()
    assert found["batches"]
    try:
        manifest._file_rows(tmp_path, ["tests/test_absent.py"])
    except manifest.ManifestError as exc:
        assert "does not exist" in str(exc)
    else:
        raise AssertionError("absent test file was not refused")


def test_the_cli_prints_exactly_the_canonical_command(record: dict[str, Any]) -> None:
    result = subprocess.run(
        [PYTHON, str(_REPO / "scripts" / "focused_pytest_command_manifest.py"), "--root", str(_REPO), "--print-command", "w24-independent-verifier-repair-boundary"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    expected = _batch(record, "w24-independent-verifier-repair-boundary")["command"]["shell"]
    assert result.stdout == expected + "\n"


def test_rendered_markdown_contains_copyable_commands_and_boundaries(record: dict[str, Any]) -> None:
    text = manifest.render_md(record)
    for batch in record["batches"]:
        assert batch["command"]["shell"] in text
    assert "not broad validation" in text
    assert "Provisioning that environment is necessary" in text
    assert "never itself evidence that tests passed" in text
