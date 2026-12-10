"""Wave-26 affected-surface pinning: recovered composition without invented invocation.

The historical 574-item batch was not pinned before it was run. These tests hold the narrower
honest repair: the exact file composition recovered by the wave-26 independent verifier is
machine-pinned as post-hoc provenance, its red observation remains red, and the surviving residue
invocation is preserved without being promoted into a pre-execution pin.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import focused_pytest_command_manifest as manifest  # noqa: E402

PYTHON = sys.executable
W26_ID = "w26-integration-affected-surface-recovered"


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    return manifest.build(_REPO)


def _batch(record: dict[str, Any], batch_id: str) -> dict[str, Any]:
    return next(row for row in record["batches"] if row["id"] == batch_id)


def test_the_schema3_input_pins_the_wave26_source_and_invocation_boundary() -> None:
    found = manifest.load_input(_REPO)
    assert manifest.input_problems(found) == []
    assert found["schema"] == "vernier.focused-pytest-command-batches-input/3"
    assert found["source_documents"]["w26-independent-verifier"]["sha256"] == manifest.W26_VERIFIER_SHA256
    assert found["source_documents"]["w26-independent-verifier"]["bytes"] == manifest.W26_VERIFIER_BYTES
    assert any(
        row.get("source") == "wave-26 integration final affected-surface run"
        and "not committed or pinned before execution" in row.get("reason", "")
        and "volatile process-display residue" in row.get("reason", "")
        for row in found["historical_invocation_boundaries"]
    )


def test_the_wave26_recovered_composition_is_exact_red_posthoc_provenance_without_preexecution_overclaim(record: dict[str, Any]) -> None:
    batch = _batch(record, W26_ID)
    paths = [row["path"] for row in batch["test_files"]]
    assert len(paths) == 24
    assert len(set(paths)) == 24
    assert paths[:15] == [
        "tests/test_ci_observations.py",
        "tests/test_close_automation.py",
        "tests/test_close_chain.py",
        "tests/test_close_integration_checklist.py",
        "tests/test_close_verifier_adversarial_audit.py",
        "tests/test_dinov2_spread_rootcause.py",
        "tests/test_focused_pytest_command_manifest.py",
        "tests/test_heavyweight_environment_contract.py",
        "tests/test_history_waiver_followup.py",
        "tests/test_replay_scope_provenance.py",
        "tests/test_runbook_closeorder_conditional.py",
        "tests/test_snapshot_claims.py",
        "tests/test_w23_verifier_integration_audit.py",
        "tests/test_w25_verifier_integration_audit.py",
        "tests/test_wave25run_48050750295_harvest.py",
    ]
    assert paths[15:] == [
        "tests/test_dinov2_tolerances.py",
        "tests/test_dinov2_owner_decision.py",
        "tests/test_owner_decision_dossier.py",
        "tests/test_owner_publication_cascade.py",
        "tests/test_ci_held_owner_packet.py",
        "tests/test_export_space_data.py",
        "tests/test_postdelete_execution_readiness.py",
        "tests/test_heldrun_rehearsal_execution_readiness.py",
        "tests/test_w24_verifier_integration_audit.py",
    ]
    result = batch["result_observation"]
    assert result["status"] == "failed"
    assert result["head_sha"] == "408fc4f6f8317791549c630a36b35492d2ce1251"
    assert (result["passed"], result["failed"], result["collected"]) == (551, 23, 574)
    assert result["failure_positions"] == [195, 196, 253, 254, 266, 330, 331, 334, 338, 339, 340, 439, 460, 468, 470, 472, 474, 475, 476, 477, 479, 569, 570]
    assert result["passed_equals_static_test_function_count"] is False
    assert "collected-item count" in result["pytest_item_count_boundary"]
    assert "not presented as the original integrator invocation" in result["command_provenance"]
    assert "not a pre-execution pin" in result["command_provenance"]
    pinning = batch["execution_pinning"]
    assert pinning == next(row for row in manifest.load_input(_REPO)["batches"] if row["id"] == batch["id"])["execution_pinning"]
    assert pinning["mode"] == "post-hoc-composition-recovery"
    assert pinning["pinned_before_execution"] is False
    assert "volatile machine-local process residue" in pinning["provenance"]
    composition = batch["recovered_composition"]
    assert composition["sha256"] == manifest.W26_COMPOSITION_SHA256
    assert composition["bytes"] == manifest.W26_COMPOSITION_BYTES
    assert "post-hoc verifier copy" in composition["boundary"].lower()
    residue = batch["observed_invocation_residue"]
    assert residue["residue_line_sha256"] == manifest.W26_INVOCATION_RESIDUE_LINE_SHA256
    assert residue["source_line"] == 21
    assert residue["pytest_invocation"].startswith("python3 -m pytest -q -p no:cacheprovider $(cat /tmp/changedtests) tests/test_dinov2_tolerances.py")
    assert residue["pytest_invocation"].endswith("tests/test_w24_verifier_integration_audit.py")
    assert "not a pre-execution pin" in residue["boundary"]
    assert residue["extracted_bash_command"].startswith("cd /home/ubuntu/repos/w26-shared-work/vernier-integrator")
    assert batch["command"]["argv"][:4] == ["python3.11", "-m", "pytest", "-q"]
    assert batch["command"]["argv"][4:] == paths
    assert batch["static_test_function_count"] == 437
    assert batch["result_head_file_bytes"]["head_sha"] == result["head_sha"]
    assert batch["result_head_file_bytes"]["all_current_files_equal_result_head"] is False
    assert [row["path"] for row in batch["test_files"] if row["current_bytes_equal_result_head"] is False] == [
        "tests/test_focused_pytest_command_manifest.py",
        "tests/test_history_waiver_followup.py",
        "tests/test_runbook_closeorder_conditional.py",
        "tests/test_snapshot_claims.py",
        "tests/test_w23_verifier_integration_audit.py",
        "tests/test_w25_verifier_integration_audit.py",
        "tests/test_owner_decision_dossier.py",
        "tests/test_owner_publication_cascade.py",
        "tests/test_ci_held_owner_packet.py",
        "tests/test_w24_verifier_integration_audit.py",
    ]


def test_schema3_requires_explicit_execution_pinning_provenance_for_nonlegacy_batches() -> None:
    original = manifest.load_input(_REPO)
    w26_index = next(i for i, row in enumerate(original["batches"]) if row["id"] == W26_ID)

    attacks: tuple[Callable[[dict[str, Any]], None], ...] = (
        lambda found: found["batches"][w26_index].pop("execution_pinning"),
        lambda found: found["batches"][w26_index]["execution_pinning"].__setitem__("mode", "pre-execution-pin"),
        lambda found: found["batches"][w26_index]["execution_pinning"].__setitem__("pinned_before_execution", True),
        lambda found: found["batches"][w26_index]["execution_pinning"].__setitem__("residue_source", "a report"),
        lambda found: found["batches"][w26_index]["execution_pinning"].__setitem__("provenance", "post hoc"),
        lambda found: found["batches"][w26_index]["result_observation"].__setitem__("failure_positions", [1]),
        lambda found: found["batches"][w26_index]["result_observation"].__setitem__("collected", 575),
        lambda found: found["batches"][w26_index]["result_observation"].pop("head_sha"),
        lambda found: found["batches"][w26_index]["observed_invocation_residue"].__setitem__("residue_line", "invented"),
        lambda found: found["batches"][w26_index]["observed_invocation_residue"].__setitem__("pytest_invocation", "python3 -m pytest -q"),
        lambda found: found["batches"][w26_index].pop("observed_invocation_residue"),
        lambda found: found["batches"][w26_index]["test_files"].pop(),
        lambda found: found["batches"][w26_index]["recovered_composition"].__setitem__("sha256", "0" * 64),
        lambda found: found["batches"][w26_index].pop("recovered_composition"),
        lambda found: found["source_documents"]["w26-independent-verifier"].__setitem__("sha256", "0" * 64),
        lambda found: found["historical_invocation_boundaries"].pop(),
    )
    for attack in attacks:
        found = copy.deepcopy(original)
        attack(found)
        assert manifest.input_problems(found), attack


def test_a_preexecution_pin_schema_row_is_positive_shape_control() -> None:
    found = copy.deepcopy(manifest.load_input(_REPO))
    row = copy.deepcopy(found["batches"][1])
    row.update(
        {
            "id": "w27-example-preexecution-pin",
            "execution_pinning": {
                "mode": "pre-execution-pin",
                "pinned_before_execution": True,
                "pin_commit": None,
                "provenance": "The command row is committed with result_observation null before execution; after that commit exists, its hash and the later result are written back as evidence about that pinned selection.",
            },
            "result_observation": None,
        }
    )
    found["batches"].append(row)
    assert manifest.input_problems(found) == []
    assert manifest.preexecution_pin_problems(_REPO, row) == []
    posthoc = copy.deepcopy(row)
    posthoc["execution_pinning"] = {
        "mode": "post-hoc-composition-recovery",
        "pinned_before_execution": False,
        "provenance": "Recovered after the fact; not a pre-execution pin, but not the reserved wave-26 historical exception.",
        "residue_source": "volatile residue",
    }
    found2 = copy.deepcopy(manifest.load_input(_REPO))
    found2["batches"].append(posthoc)
    assert any("future batches require a pre-execution pin" in problem for problem in manifest.input_problems(found2))
    result_bearing = copy.deepcopy(row)
    result_bearing["result_observation"] = {"status": "passed", "passed": 1, "failed": 0, "source": "w25-lane-control", "head_sha": "0" * 40}
    found3 = copy.deepcopy(manifest.load_input(_REPO))
    found3["batches"].append(result_bearing)
    assert any("result-bearing pre-execution pin lacks" in problem for problem in manifest.input_problems(found3))


def test_legacy_forward_rows_cannot_be_reused_to_evade_preexecution_pinning() -> None:
    found = copy.deepcopy(manifest.load_input(_REPO))
    row = next(item for item in found["batches"] if item["id"] == "w25-integration-composed-410-forward")
    row["result_observation"] = {"status": "passed", "passed": 410, "failed": 0, "source": "w25-integration-report"}
    assert any("create a new pre-execution-pinned batch id" in problem for problem in manifest.input_problems(found))


def test_preexecution_pin_claims_are_checked_against_git_objects(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "lane@example.invalid"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "lane"], cwd=tmp_path, check=True)
    input_path = tmp_path / manifest.INPUT
    input_path.parent.mkdir(parents=True)
    row: dict[str, Any] = {
        "id": "w27-example-preexecution-pin",
        "interpreter": "python3.11",
        "pytest_args": ["-q"],
        "test_files": ["tests/test_example.py"],
        "execution_pinning": {"mode": "pre-execution-pin", "pinned_before_execution": True, "pin_commit": "0" * 40},
        "result_observation": None,
    }
    input_path.write_text(json.dumps({"batches": [row]}), encoding="utf-8")
    subprocess.run(["git", "add", manifest.INPUT], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "pin"], cwd=tmp_path, check=True)
    pin = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tmp_path, text=True).strip()
    row["execution_pinning"]["pin_commit"] = pin
    result_row = copy.deepcopy(row)
    result_row["result_observation"] = {"status": "passed", "passed": 1, "failed": 0, "source": "x"}
    assert manifest.preexecution_pin_problems(tmp_path, result_row) == []

    changed = copy.deepcopy(result_row)
    changed["test_files"] = ["tests/test_other.py"]
    assert any("selection differs" in problem for problem in manifest.preexecution_pin_problems(tmp_path, changed))
    missing = copy.deepcopy(result_row)
    missing["execution_pinning"]["pin_commit"] = "0" * 40
    assert any("not a commit object" in problem for problem in manifest.preexecution_pin_problems(tmp_path, missing))

    input_path.write_text(json.dumps({"batches": [result_row]}), encoding="utf-8")
    subprocess.run(["git", "add", manifest.INPUT], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "result already present"], cwd=tmp_path, check=True)
    second = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tmp_path, text=True).strip()
    late = copy.deepcopy(result_row)
    late["execution_pinning"]["pin_commit"] = second
    assert any("already carried a result" in problem for problem in manifest.preexecution_pin_problems(tmp_path, late))


def test_the_committed_manifest_and_cli_carry_the_recovered_batch(record: dict[str, Any]) -> None:
    assert (_REPO / manifest.OUT_JSON).read_text(encoding="utf-8") == manifest.render_json(record)
    text = (_REPO / manifest.OUT_MD).read_text(encoding="utf-8")
    batch = _batch(record, W26_ID)
    assert batch["command"]["shell"] in text
    assert "Execution pinning: mode `post-hoc-composition-recovery`" in text
    assert "red execution evidence, not validation-green evidence" in text
    assert "wave-26 integration final affected-surface run" in text
    assert "Result-head byte provenance" in text
    assert "Recovered composition: newline-joined file list sha256" in text
    assert "Observed invocation residue" in text
    assert "$(cat /tmp/changedtests)" in text
    assert "all current files equal those bytes: `false`" in text
    assert "Future result-bearing batches" in text
    assert "legacy forward rows cannot acquire results" in text
    result = subprocess.run(
        [PYTHON, str(_REPO / "scripts" / "focused_pytest_command_manifest.py"), "--root", str(_REPO), "--print-command", W26_ID],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert result.stdout == batch["command"]["shell"] + "\n"
