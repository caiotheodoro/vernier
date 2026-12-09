"""The explicit cascade of the history-waiver removal (`scripts/post_delete_cascade.py`)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import owner_decision_dossier as odd  # noqa: E402
import post_delete_cascade as pdc  # noqa: E402
import postdelete_readiness_inputs as readiness_inputs  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent


EXPECTED_KEYS = [
    "postdelete-execution-readiness",
    "owner-decision-dossier",
    "w20-integration-audit",
    "d347-allowlist-owner-packet",
    "closeorder-precondition-cascade",
]


def test_the_model_names_the_cascaded_artifacts_and_their_real_dependencies() -> None:
    assert [a.key for a in pdc.ARTIFACTS] == EXPECTED_KEYS
    readiness, dossier = pdc.POSTDELETE_READINESS, pdc.OWNER_DOSSIER
    assert readiness.files == (str(readiness_inputs.JSON_PATH), str(readiness_inputs.MD_PATH))
    assert "scripts/secret_scan.py" in readiness.direct_inputs
    assert "scripts/postdelete_execution_readiness.py" in readiness.direct_inputs
    assert dossier.files == (odd.RECORD, odd.RENDERED)
    assert tuple(path for artifact in pdc.ARTIFACTS for path in artifact.files) == pdc.WRITES
    assert "docs/HISTORY-WAIVER-CLEANUP.json" in dossier.direct_inputs
    assert "docs/HISTORY-WAIVER-FOLLOWUP.json" in dossier.direct_inputs
    assert odd.PRIVACY_ABSENCE in dossier.direct_inputs
    assert odd.PRIVACY_ABSENCE not in odd.EVIDENCE_PATHS
    assert "docs/OWNER-DECISION-DOSSIER.json" in pdc.W20_AUDIT.direct_inputs
    assert "docs/observations/w20-integration-audit/audit.json" in pdc.D347_PACKET.direct_inputs
    assert "docs/POSTDELETE-EXECUTION-READINESS.json" in pdc.CLOSEORDER_PRECONDITION.direct_inputs


def test_the_plan_makes_the_rule_and_the_non_rule_change_explicit() -> None:
    plan = pdc.plan()
    assert plan["rule"].startswith("retake in this order")
    assert "byte-identical evidence" in plan["output_shape_rule"]
    assert "D211" in plan["not_a_rule_change"]
    assert [row["key"] for row in plan["artifacts"]] == EXPECTED_KEYS


def test_the_cascaded_artifact_is_current_here() -> None:
    assert pdc.check(_REPO) == []


def test_retake_reports_byte_identical_files_without_inventing_a_change() -> None:
    result = pdc.retake(_REPO)
    assert result["ok"]
    for row in result["artifacts"]:
        artifact = next(item for item in pdc.ARTIFACTS if item.key == row["key"])
        assert row["changed"] == [], f"{row['key']} is not byte-identical on a current tree"
        assert row["byte_identical"] == list(artifact.files)
        assert row["missing"] == []
        assert row["check_after_write"] == []


def test_a_byte_identical_write_still_fails_when_the_artifacts_own_checker_rejects_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for rel in pdc.OWNER_DOSSIER.files:
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("already generated\n")
    calls: list[Path] = []

    def write_without_moving_bytes(root: Path) -> None:
        calls.append(root)

    monkeypatch.setattr(pdc, "ARTIFACTS", (pdc.OWNER_DOSSIER,))
    monkeypatch.setattr(odd, "write", write_without_moving_bytes)
    monkeypatch.setattr(odd, "check", lambda root: ["stale after write"])
    result = pdc.retake(tmp_path)
    assert calls == [tmp_path], "the declared artifact is regenerated even when its bytes do not move"
    row = result["artifacts"][0]
    assert not result["ok"] and not row["ok"]
    assert row["byte_identical"] == list(pdc.OWNER_DOSSIER.files)
    assert row["check_after_write"] == ["stale after write"]


def _output_hashes(json_hash: str = "j0", md_hash: str = "m0", dossier_json_hash: str = "d0", dossier_md_hash: str = "r0") -> dict[str, str | None]:
    found = {rel: f"unchanged-{index}" for index, rel in enumerate(pdc.WRITES)}
    found[pdc.POSTDELETE_READINESS.files[0]] = json_hash
    found[pdc.POSTDELETE_READINESS.files[1]] = md_hash
    found[pdc.OWNER_DOSSIER.files[0]] = dossier_json_hash
    found[pdc.OWNER_DOSSIER.files[1]] = dossier_md_hash
    return found


def _shape_inputs() -> tuple[list[str], list[str], dict[str, str | None], dict[str, str | None]]:
    removal = ["docs/DECISIONS.md", "docs/HISTORY-WAIVER-CLEANUP.json", "scripts/secret_scan.py"]
    before = _output_hashes()
    after = _output_hashes(json_hash="j1", dossier_json_hash="d1", dossier_md_hash="r1")
    moved_outputs = [pdc.WRITES[0], pdc.WRITES[2], pdc.WRITES[3]]
    return sorted([*removal, *moved_outputs]), removal, before, after


def test_post_removal_file_shape_accepts_a_byte_identical_declared_output() -> None:
    changed, removal, before, after = _shape_inputs()
    shape = pdc.post_removal_file_shape(changed, removal, before, after)
    assert shape["ok"] and shape["cascade_ok"]
    assert shape["cascade_moved"] == [pdc.WRITES[0], pdc.WRITES[2], pdc.WRITES[3]]
    assert shape["cascade_byte_identical"] == [rel for rel in pdc.WRITES if rel not in {pdc.WRITES[0], pdc.WRITES[2], pdc.WRITES[3]}]
    assert shape["cascade_after_sha256"][pdc.WRITES[1]] == before[pdc.WRITES[1]]


def test_post_removal_file_shape_accepts_every_declared_output_regenerated_byte_identically() -> None:
    """The verifier-named case: regeneration need not dirty even the readiness JSON."""
    _changed, removal, before, _after = _shape_inputs()
    shape = pdc.post_removal_file_shape(sorted(removal), removal, before, dict(before))
    assert shape["ok"] and shape["cascade_ok"]
    assert shape["cascade_moved"] == []
    assert shape["cascade_byte_identical"] == list(pdc.WRITES)


def test_post_removal_file_shape_still_rejects_missing_unrelated_mismatched_or_absent_files() -> None:
    changed, removal, before, after = _shape_inputs()

    missing_removal = [path for path in changed if path != removal[0]]
    shape = pdc.post_removal_file_shape(missing_removal, removal, before, after)
    assert not shape["ok"] and shape["missing_removal_files"] == [removal[0]]

    shape = pdc.post_removal_file_shape(sorted([*changed, "docs/UNRELATED.md"]), removal, before, after)
    assert not shape["ok"] and shape["unrelated_changed_files"] == ["docs/UNRELATED.md"]

    without_moved_output = [path for path in changed if path != pdc.WRITES[0]]
    shape = pdc.post_removal_file_shape(without_moved_output, removal, before, after)
    assert not shape["cascade_ok"] and shape["cascade_moved_not_in_status"] == [pdc.WRITES[0]]

    shape = pdc.post_removal_file_shape(sorted([*changed, pdc.WRITES[1]]), removal, before, after)
    assert not shape["cascade_ok"] and shape["cascade_unmoved_in_status"] == [pdc.WRITES[1]]

    incomplete_after = dict(after)
    incomplete_after[pdc.WRITES[1]] = None
    shape = pdc.post_removal_file_shape(changed, removal, before, incomplete_after)
    assert not shape["cascade_ok"] and shape["cascade_missing_outputs"] == [pdc.WRITES[1]]
