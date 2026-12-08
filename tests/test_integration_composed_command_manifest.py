"""Wave-25 N1 closure: integration-composed pytest commands and report provenance.

The wave-25 integration's bare 410-passed composed-batch claim is deliberately *not*
reconstructed: its exact selection was never recorded. The independently reported 377/377
changed-test-surface reconstruction is executable here because its composition criterion,
exact files and file bytes are mechanically pinned. These tests keep those two facts separate.
"""

from __future__ import annotations

import copy
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import focused_pytest_command_manifest as manifest  # noqa: E402
import integration_report_wording as wording  # noqa: E402

PYTHON = sys.executable
COMPOSED_ID = manifest.INTEGRATION_COMPOSED_RECONSTRUCTION_ID


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    return manifest.build(_REPO)


def _batch(record: dict[str, Any], batch_id: str = COMPOSED_ID) -> dict[str, Any]:
    return next(row for row in record["batches"] if row["id"] == batch_id)


def test_the_wave25_verifier_source_and_composed_input_are_pinned() -> None:
    found = manifest.load_input(_REPO)
    assert manifest.input_problems(found) == []
    source = found["source_documents"]["w25-independent-verifier"]
    assert source["sha256"] == manifest.W25_VERIFIER_SHA256
    assert source["bytes"] == manifest.W25_VERIFIER_BYTES
    row = next(item for item in found["batches"] if item["id"] == COMPOSED_ID)
    assert row["integration_composition"]["type"] == "changed-test-surface"
    assert row["integration_composition"]["base_commit"] == "e4e4588b8c37f099ebd2997a7b29e67968bc5acc"
    assert row["integration_composition"]["head_commit"] == "b4f11d827b61c192adc3b5fddb030d969a6268ed"
    assert "not the integration's unrecorded historical invocation" in row["integration_composition"]["provenance_boundary"]


def test_the_composed_batch_is_mechanically_verified_and_executable(record: dict[str, Any]) -> None:
    batch = _batch(record)
    composition = batch["integration_composition"]
    assert composition["selection_verified_against_git_diff"] is True
    assert composition["changed_test_file_count"] == 17
    assert composition["current_files_match_composed_head_bytes"] is True
    assert len(batch["test_files"]) == 17
    assert batch["command"]["argv"][:4] == ["python3.11", "-m", "pytest", "-q"]
    assert batch["command"]["argv"][4:] == [row["path"] for row in batch["test_files"]]
    assert batch["command"]["shell"].startswith("python3.11 -m pytest -q tests/test_clone_mirror_provenance.py")
    assert "tests/test_w24_verifier_integration_audit.py" in batch["command"]["shell"]


def test_the_377_observation_is_not_the_missing_410_invocation(record: dict[str, Any]) -> None:
    batch = _batch(record)
    result = batch["result_observation"]
    assert result["passed"] == 377
    assert result["failed"] == 0
    assert result["source"] == "w25-independent-verifier"
    assert result["passed_equals_static_test_function_count"] is False
    assert batch["static_test_function_count"] == 304
    assert "not the integration's unrecorded historical 410-test invocation" in result["command_provenance"]
    claims = record["unreconstructed_integration_composed_claims"]
    assert [row["claimed_passed"] for row in claims] == [410]
    assert "exact test selection" in claims[0]["reason"]
    assert "invent evidence" in claims[0]["reason"]
    assert all((row.get("result_observation") or {}).get("passed") != 410 for row in record["batches"])


def test_the_committed_manifest_renders_the_composed_command_and_negative_boundary(record: dict[str, Any]) -> None:
    assert manifest.check(_REPO) == []
    text = manifest.render_md(record)
    batch = _batch(record)
    assert batch["command"]["shell"] in text
    assert "Integration-composed selection" in text
    assert "does not make that historical total executable" in text
    assert "integration-composed claim of 410 passed is not executable here" in text
    assert "377 passed, 0 failed" in text


def test_composition_input_attacks_are_refused() -> None:
    original = manifest.load_input(_REPO)
    index = next(i for i, row in enumerate(original["batches"]) if row["id"] == COMPOSED_ID)

    def mutate_composition(key: str, value: Any) -> None:
        def attack(found: dict[str, Any]) -> None:
            found["batches"][index]["integration_composition"][key] = value
        attacks.append(attack)

    attacks: list[Any] = []
    mutate_composition("type", "handpicked-files")
    mutate_composition("base_commit", "0" * 39)
    mutate_composition("head_commit", "not-a-commit")
    mutate_composition("selection_rule", "the files I remember")
    mutate_composition("provenance_boundary", "the historical command")
    attacks.extend([
        lambda found: found["batches"][index].pop("integration_composition"),
        lambda found: found["source_documents"]["w25-independent-verifier"].__setitem__("sha256", "0" * 64),
        lambda found: found["source_documents"]["w25-independent-verifier"].__setitem__("bytes", 1),
        lambda found: found["unreconstructed_integration_composed_claims"][0].__setitem__("claimed_passed", 377),
        lambda found: found["unreconstructed_integration_composed_claims"][0].__setitem__("reason", "missing"),
    ])
    for attack in attacks:
        found = copy.deepcopy(original)
        attack(found)
        assert manifest.input_problems(found), attack


def test_composed_generation_refuses_a_git_selection_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    found = manifest.load_input(_REPO)
    row = next(item for item in found["batches"] if item["id"] == COMPOSED_ID)

    def fake_git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
        if args[0] == "merge-base":
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[0] == "diff":
            return subprocess.CompletedProcess(args, 0, "tests/test_only_one.py\n", "")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(manifest, "_git", fake_git)
    with pytest.raises(manifest.ManifestError, match="do not equal the pinned git changed-test surface"):
        manifest._composition_record(_REPO, COMPOSED_ID, row)


def test_composed_generation_refuses_file_byte_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    found = manifest.load_input(_REPO)
    row = next(item for item in found["batches"] if item["id"] == COMPOSED_ID)
    diff_output = "".join(f"{rel}\n" for rel in row["test_files"])

    def fake_git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
        if args[0] == "merge-base":
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[0] == "diff":
            return subprocess.CompletedProcess(args, 0, diff_output, "")
        if args[0] == "show":
            return subprocess.CompletedProcess(args, 0, "drifted test bytes\n", "")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(manifest, "_git", fake_git)
    with pytest.raises(manifest.ManifestError, match="file bytes drifted"):
        manifest._composition_record(_REPO, COMPOSED_ID, row)


def test_report_wording_refuses_bare_pytest_totals_but_accepts_manifest_pins(record: dict[str, Any]) -> None:
    bare = "Integration ran the focused composed pytest batch: 410 passed."
    assert wording.focused_pytest_reporting_problems(bare, record)
    slash_bare = "The independent pytest reconstruction passes 377/377."
    assert wording.focused_pytest_reporting_problems(slash_bare, record)
    pinned = f"Recorded observation for `{COMPOSED_ID}`: 377 passed, 0 failed, attributed to `w25-independent-verifier`."
    assert wording.focused_pytest_reporting_problems(pinned, record) == []
    wrong_total = f"Recorded observation for `{COMPOSED_ID}`: 410 passed, 0 failed."
    assert wording.focused_pytest_reporting_problems(wrong_total, record)
    bounded = "The historical composed pytest claim of 410 passed is not executable because no exact test selection was recorded; reconstructing it would invent evidence."
    assert wording.focused_pytest_reporting_problems(bounded, record) == []


def test_generated_test_batch_block_is_copyable_precise_and_self_linting(record: dict[str, Any]) -> None:
    lines = wording.focused_batch_block(record, COMPOSED_ID)
    text = "\n".join(lines)
    assert COMPOSED_ID in text
    assert "377 passed, 0 failed" in text
    assert "not the integration's unrecorded historical invocation" in text
    assert "not the full suite, hosted validation" in text
    assert "python3.11 -m pytest -q" in text
    assert wording.focused_pytest_reporting_problems(text, record) == []


def test_the_wording_cli_prints_the_composed_batch_block(record: dict[str, Any]) -> None:
    expected = "\n".join(wording.focused_batch_block(record, COMPOSED_ID)) + "\n"
    result = subprocess.run(
        [PYTHON, str(_REPO / "scripts" / "integration_report_wording.py"), "--root", str(_REPO), "--test-batch-block", COMPOSED_ID],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == expected


def test_the_wording_cli_lint_accepts_pinned_and_refuses_unpinned_pytest_claims(tmp_path: Path, record: dict[str, Any]) -> None:
    pinned = tmp_path / "pinned.md"
    pinned.write_text(f"Recorded observation for `{COMPOSED_ID}`: 377 passed, 0 failed.\n", encoding="utf-8")
    pinned_result = subprocess.run(
        [PYTHON, str(_REPO / "scripts" / "integration_report_wording.py"), "--root", str(_REPO), "--lint-report", str(pinned)],
        capture_output=True,
        text=True,
    )
    assert pinned_result.returncode == 0, pinned_result.stdout + pinned_result.stderr

    unpinned = tmp_path / "unpinned.md"
    unpinned.write_text("Integration ran the focused composed pytest batch: 410 passed.\n", encoding="utf-8")
    unpinned_result = subprocess.run(
        [PYTHON, str(_REPO / "scripts" / "integration_report_wording.py"), "--root", str(_REPO), "--lint-report", str(unpinned)],
        capture_output=True,
        text=True,
    )
    assert unpinned_result.returncode == 1
    assert "no same-sentence machine-manifest batch id" in unpinned_result.stdout
