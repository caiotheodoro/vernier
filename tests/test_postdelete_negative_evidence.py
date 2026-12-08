"""The completed wave-19 and first wave-21 post-delete negative records are preserved, classified and not greenwashed."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import history_waiver_followup as hwf  # noqa: E402
import postdelete_negative_evidence as pne  # noqa: E402
import waiver_owner_decision_package as wodp  # noqa: E402
import waiver_rule_decision as wrd  # noqa: E402


@pytest.fixture(scope="module")
def artifact() -> dict[str, Any]:
    return pne.build(_REPO)


def test_the_committed_analysis_is_current() -> None:
    assert pne.check(_REPO) == []


def test_the_harvested_record_is_exactly_the_negative_completed_record(artifact: dict[str, Any]) -> None:
    harvested = json.loads((_REPO / pne.RECORD_JSON).read_text())
    rehearsal = harvested["removal_rehearsal"]
    assert rehearsal["validate_ran"] is True
    assert rehearsal["all_ok"] is False
    assert artifact["negative_record"]["head_commit"] == rehearsal["head_commit"] == "9ab0a654f9ec62493af2a41f70f9ff9ef8c6ccf0"
    assert artifact["negative_record"]["wrapper_says_does_not_hold"] is True
    assert "DOES NOT HOLD" in (_REPO / pne.WRAPPER_LOG).read_text()
    assert [s["step"] for s in rehearsal["steps"] if not s["ok"]] == [hwf.VALIDATE_STEP]


def test_the_mechanics_are_separated_from_the_validation_failure(artifact: dict[str, Any]) -> None:
    mechanics = artifact["mechanics"]
    assert mechanics["all_steps_before_validate_ok"] is True
    assert mechanics["steps_before_validate"] == mechanics["steps_before_validate_ok"] == 14
    assert mechanics["failed_steps"] == [hwf.VALIDATE_STEP]
    assert artifact["validation_shape"]["tracked_files_written"] == []


def test_expected_snapshot_casualties_are_not_mixed_up_with_composition_failures(artifact: dict[str, Any]) -> None:
    shape = artifact["validation_shape"]
    assert shape["missing_expected_targets"] == []
    assert shape["missing_expected_test_files"] == []
    assert shape["unexpected_targets"] == ["typecheck"]
    assert shape["unexpected_test_files"] == [
        "tests/test_ci_held_owner_packet.py",
        "tests/test_integration_report_wording.py",
        "tests/test_postdelete_execution_readiness.py",
        "tests/test_validation_log_hosted_artifact.py",
        "tests/test_w17_red_run_ledgering_rehearsal.py",
    ]
    assert set(shape["test_files_expected_by_the_record"]) == {
        "tests/test_check_release_metadata.py",
        "tests/test_hf_publish.py",
        "tests/test_snapshot_freshness.py",
    }
    conditional = artifact["validation_shape"]["conditional_hf_dry_run"]
    assert conditional["failed_before_removal"] is False
    assert conditional["failed_after_removal"] is False
    assert "passed both sides" in conditional["reading"]


def test_every_observed_target_and_file_has_a_truthful_classification(artifact: dict[str, Any]) -> None:
    shape = artifact["validation_shape"]
    rows = artifact["failure_classification"]
    assert [r["item"] for r in rows] == [*shape["targets_failed"], *shape["test_files_failed"]]
    assert all(r["classification"] != "not classified by this artifact" for r in rows)
    by_item = {r["item"]: r for r in rows}
    for expected in shape["test_files_expected_by_the_record"]:
        assert by_item[expected]["classification"] == "expected post-delete snapshot casualty"
    assert by_item["typecheck"]["wave19_integrated_head"] == "still open"
    assert by_item["tests/test_w17_red_run_ledgering_rehearsal.py"]["wave19_integrated_head"] == "still open"
    assert by_item["tests/test_postdelete_execution_readiness.py"]["wave19_integrated_head"] == "still open"
    assert by_item["tests/test_ci_held_owner_packet.py"]["wave19_integrated_head"] == "still open"
    assert by_item["tests/test_integration_report_wording.py"]["wave19_integrated_head"].startswith("superseded before")
    assert by_item["tests/test_validation_log_hosted_artifact.py"]["wave19_integrated_head"].startswith("superseded before")


def test_the_absent_validation_log_is_a_visible_limitation_not_hidden(artifact: dict[str, Any]) -> None:
    paths = {e["path"] for e in artifact["evidence_files"]}
    assert all("postdelete-validate.log" not in path for path in paths)
    validate_hash = artifact["validation_shape"]["validate_log_sha256_in_record"]
    assert validate_hash not in {e["sha256"] for e in artifact["evidence_files"]}
    assert any("detailed validation log bytes were not harvested" in limit for limit in artifact["limits"])
    assert any("cannot independently rule out ERROR lines" in limit for limit in artifact["limits"])


def test_the_record_is_not_read_as_a_final_head_verdict_or_a_close(artifact: dict[str, Any]) -> None:
    scope = artifact["negative_record"]["scope"]
    assert "not a measurement of that final head" in scope
    assert artifact["negative_record"]["head_commit"] != pne.WAVE19_INTEGRATED_HEAD
    assert "does not retake the rehearsal" in artifact["decides"]
    rendered = (_REPO / pne.OUT_MD).read_text()
    assert "negative result" in rendered and "DOES NOT HOLD" in rendered
    assert "claim that the final wave-19 head was rehearsed" in rendered


def test_the_make_targets_are_discoverable_but_do_not_run_a_rehearsal() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "postdelete-negative-evidence:" in makefile
    assert "check-postdelete-negative-evidence:" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate: "))
    assert "postdelete-negative-evidence" not in validate
    block = makefile.split("postdelete-negative-evidence:", 1)[1].split("# Every record a waiver change", 1)[0]
    assert "rehearse-removal" not in block and "make -k validate" not in block


def test_the_evidence_files_are_byte_identical_to_the_harvested_sources_recorded_in_the_analysis(artifact: dict[str, Any]) -> None:
    for evidence in artifact["evidence_files"]:
        data = (_REPO / evidence["path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == evidence["sha256"]
        assert len(data) == evidence["bytes"]


def test_the_wave21_record_is_exactly_the_completed_negative_intermediate_rehearsal(artifact: dict[str, Any]) -> None:
    w21 = artifact["wave21_negative"]
    harvested = json.loads((_REPO / pne.W21_RECORD_JSON).read_text())
    rehearsal = harvested["removal_rehearsal"]
    assert rehearsal["validate_ran"] is True
    assert rehearsal["all_ok"] is False
    assert w21["negative_record"]["head_commit"] == rehearsal["head_commit"] == "6469fa7840d6bdb78c087f94a07c99e7e6a60634"
    assert w21["negative_record"]["head_commit"] != pne.WAVE21_INTEGRATED_HEAD
    assert w21["negative_record"]["completion"] == "completed negative rehearsal"
    assert "not a measurement of that final head" in w21["negative_record"]["scope"]
    assert [s["step"] for s in rehearsal["steps"] if not s["ok"]] == [hwf.VALIDATE_STEP]
    assert {e["path"] for e in w21["evidence_files"]} == {str(pne.W21_RECORD_JSON), str(pne.W21_RECORD_MD)}


def test_the_wave21_composition_failure_is_classified_without_becoming_a_final_head_verdict(artifact: dict[str, Any]) -> None:
    w21 = artifact["wave21_negative"]
    shape = w21["validation_shape"]
    assert shape["unexpected_targets"] == []
    assert shape["unexpected_test_files"] == [
        "tests/test_close_verifier_adversarial_audit.py",
        "tests/test_heldrun_rehearsal_execution_readiness.py",
        "tests/test_owner_publication_cascade.py",
        "tests/test_validation_log_hosted_artifact.py",
        "tests/test_w20_integration_audit.py",
    ]
    assert shape["tracked_files_written"] == ["docs/POSTDELETE-EXECUTION-READINESS.json"]
    rows = {row["item"]: row for row in w21["failure_classification"]}
    assert all(row["classification"] != "not classified by this artifact" for row in rows.values())
    for expected in shape["test_files_expected_by_the_record"]:
        assert rows[expected]["classification"] == "expected post-delete snapshot casualty"
    for unexpected in shape["unexpected_test_files"]:
        assert rows[unexpected]["classification"].startswith("unexpected")
        assert rows[unexpected]["wave21_integrated_head"].startswith("superseded before the final wave-21 head")
    assert any("outer wrapper output was not harvested" in limit for limit in w21["limits"])


def test_completed_negative_evidence_is_distinct_from_the_pending_retake_and_interruption_evidence(artifact: dict[str, Any]) -> None:
    boundary = artifact["retake_boundary"]
    assert [row["wave"] for row in artifact["completed_negative_records"]] == ["wave-19", "wave-21-first-rehearsal"]
    assert "neither preserved negative record is that retake" in boundary["pending_retake_reading"]
    assert "never substituted" in boundary["negative_not_pending"]
    assert "neither positive nor negative completion evidence" in boundary["interruption_distinction"]
    assert "never reserves or denotes an entry on the integration line" in boundary["scratch_entry_distinction"]
    assert artifact["wave21_negative"]["negative_record"]["scratch_decision_entries"] == ["D292"]
    rendered = (_REPO / pne.OUT_MD).read_text()
    assert "Pending-retake boundary" in rendered
    assert "interrupted attempt" in rendered and "completed negative evidence" in rendered
    assert artifact["decides"].startswith("nothing")


def test_the_negative_run_is_visible_in_the_owner_rule_package() -> None:
    record = json.loads((_REPO / wodp.RECORD).read_text())
    row = next(r for r in record["runs"] if r["id"] == "not-held-run-9ab0a65")
    assert row["source"] == wodp.W19_FAILED
    assert row["said_then"] == "does not hold"
    assert row["baseline"]["source"] == "carried by the run's own baseline step"
    assert row["readings"] == {"d149-equality": "does not hold", "d211-conditional-baseline": "does not hold"}
    assert row["the_two_rules"] == "agree"
    assert "typecheck" in row["not_named_and_failed"]
    assert record["implementation_check"]["the wave-19 integration's completed not-held run"]["rule_problems_before_the_removal"] == []


def test_the_negative_run_is_visible_in_the_older_rule_comparison_without_changing_its_negative_result() -> None:
    record = json.loads((_REPO / wrd.RECORD).read_text())
    row = next(r for r in record["runs"] if r["id"] == "not-held-run-9ab0a65")
    assert row["source"] == wrd.W19_NEGATIVE
    assert row["said_then"] == "does not hold"
    assert row["equality"]["reading"] == "does not hold"
    assert row["floor-and-counterfactual"]["reading"] == "does not hold"
    assert row["the_two_rules"] == "agree"
    assert wrd.W19_NEGATIVE in {e["path"] for e in record["evidence_files"]}
    w21 = next(r for r in record["runs"] if r["id"] == "not-held-run-6469fa7")
    assert w21["source"] == wrd.W21_NEGATIVE
    assert w21["said_then"] == "does not hold"
    assert w21["equality"]["reading"] == "does not hold"
    assert w21["floor-and-counterfactual"]["reading"] == "does not hold"
    assert w21["the_two_rules"] == "agree"
    assert wrd.W21_NEGATIVE in {e["path"] for e in record["evidence_files"]}
    survivorship = record["summary"]["survivorship"]
    assert "preserved wave-19, first wave-21, wave-22 and wave-23 records" in survivorship
    assert wrd.W22_NEGATIVE in survivorship and wrd.W23_NEGATIVE in survivorship
    assert "these four wave-19/wave-21/wave-22/wave-23 records are read here as observations" in survivorship
    assert "The first two are classified in docs/POSTDELETE-NEGATIVE-EVIDENCE.md" in survivorship
    assert "the wave-22 and wave-23 retakes' detailed validation logs are preserved beside their records" in survivorship
    assert "deciding nothing" in survivorship
    assert record["summary"]["full_runs_that_hold_under_floor_and_counterfactual"] == 0
