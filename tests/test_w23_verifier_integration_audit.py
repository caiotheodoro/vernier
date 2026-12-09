"""The generated hostile audit of the wave-23 integration and verifier.

The packet is procedural evidence, not close progress. These tests pin the authoritative
input, hold the generated JSON/Markdown byte for byte, and attack the input surface so a
green row cannot be typed into existence. They run no rehearsal, hosted observation, network
snapshot or broad validation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import w23_verifier_integration_audit as audit  # noqa: E402


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    return audit.build(_REPO)


def test_the_committed_verifier_input_is_the_one_this_audit_expects() -> None:
    found = audit.load_input(_REPO)
    assert audit.input_problems(found) == []
    assert found["verdict"] == "needs-fix"
    assert found["hosted_run"]["id"] == 47786159957
    assert found["hosted_run"]["validate_summary"]["failed"] == 31
    assert sum(row["count"] for row in found["validate_failure_groups"]) == 31
    assert {row["id"] for row in found["blocking_findings"]} == {"B1", "B2", "B3"}
    assert {row["id"] for row in found["nonblocking_findings"]} == {"N1", "N2", "N3", "N4", "N5"}


def test_the_committed_packet_is_current_and_says_what_it_is_not(report: dict[str, Any]) -> None:
    assert (_REPO / audit.OUT_JSON).read_text() == audit.render_json(report)
    assert (_REPO / audit.OUT_MD).read_text() == audit.render_md(report)
    page = (_REPO / audit.OUT_MD).read_text()
    assert "decides no owner question, closes no wave" in page
    assert "not validation-green evidence" in page
    assert "Static byte consistency is not substantive green validation" in page


def test_hosted_validate_and_space_classifications_are_derived_not_inverted(report: dict[str, Any]) -> None:
    hosted = report["hosted_validate_failure"]
    assert hosted["summary"] == {"failed": 31, "passed": 4048, "skipped": 9, "seconds": 1868.0}
    assert hosted["failure_group_count_sum"] == 31
    assert hosted["failure_file_count_sum"] == 31
    assert hosted["hosted_validation_log_committed"] is True
    assert hosted["detailed_taxonomy_reproducible_from_committed_bytes"] is True

    space = report["space_job_classification"]
    assert space["failing_step"] == "check_space_build"
    assert space["built_hash_matches_audited_committed_stats"] is True
    assert space["plan_hash_matches_input"] is True
    assert space["stats_differs_from_publish_plan"] is True
    assert space["runner_toolchain_differs_from_plan"] is True
    assert space["toolchain_is_reported_not_compared"] is True
    assert "not evidence of a TypeScript compile failure" in space["classification"]


def test_red_ledger_ordering_is_challenged_without_becoming_a_licence_to_skip_order(report: dict[str, Any]) -> None:
    close = report["close_order_and_red_ledger"]
    assert close["input_completed_failure"] is True
    assert close["in_ci_runs"] is True
    assert close["in_red_ledger"] is True
    assert close["hosted_validation_log_in_evidence_archive"] is True
    assert close["red_evidence_owed_when_record_phase_is_reached"] is False
    assert close["close_order_positions"]["post-delete-rehearsal"] < close["close_order_positions"]["ci-runs-record"] < close["close_order_positions"]["ci-red-ledger"]
    assert close["close_order_positions_have_record_before_ledger"] is True
    assert close["canonical_rehearsal_appended_at_audited_head"] == ["D262"]
    assert close["next_free_decision_at_audited_head"] == "D311"
    assert close["canonical_rehearsal_is_not_of_audited_content"] is True
    assert "now archived, recorded and ledgered as red evidence" in close["ordering_reading"]
    assert "does not retake the incomplete post-delete rehearsal" in close["ordering_reading"]


def test_boundary_and_negative_rehearsal_interpretations_remain_negative(report: dict[str, Any]) -> None:
    boundary = report["boundary_adoption_completeness"]
    assert boundary["retake_incomplete"] is False
    assert boundary["input_digests_all_match"] is True
    assert boundary["baseline_same_corpus_in_order"] is True
    assert boundary["rules_1_22_same_corpus_in_order"] is True
    assert boundary["w20_stale_gate_digest_artifacts"] == []
    assert "B3:registered-boundary-retake-incomplete" not in boundary["close_audit_open_items"]
    baseline = boundary["at_audited_head"]
    assert baseline["retake_incomplete"] is True
    assert baseline["input_digests_all_match"] is False
    assert baseline["baseline_same_corpus_in_order"] is False
    assert baseline["rules_1_22_same_corpus_in_order"] is False
    assert baseline["w20_stale_gate_digest_artifacts"] == ["docs/boundary/BOUNDARY-ADOPTION-DECISION.json"]
    assert "B3:registered-boundary-retake-incomplete" in baseline["close_audit_open_items"]

    rows = {row["wave"]: row for row in report["negative_rehearsal_interpretation"]["records"]}
    assert rows["wave-22"]["reading"] == "completed negative rehearsal"
    assert rows["wave-22"]["failed_before_validate"] == ["apply-removal after the deletion", "post-delete cascade"]
    assert rows["wave-23-retake"]["reading"] == "completed negative rehearsal"
    assert rows["wave-23-retake"]["failed_before_validate"] == []
    assert rows["wave-23-retake"]["all_ok"] is False
    assert report["negative_rehearsal_interpretation"]["environment_provisioning_is_not_success_evidence"] is True


def test_the_four_mechanical_control_pin_corrections_are_visible(report: dict[str, Any]) -> None:
    controls = report["control_pin_reconciliation"]
    assert controls["all_four_mechanical_pins_corrected"] is True
    rows = {row["id"]: row for row in controls["rows"]}
    assert set(rows) == {"C1", "C2", "C3", "C4"}
    assert all(row["baseline_status_at_audited_head"] == "open" for row in rows.values())
    assert all(row["current_status"] == "corrected-in-this-lane" for row in rows.values())
    assert rows["C1"]["current_state"]["archive_hosted_log_count"] == 42
    assert rows["C1"]["current_state"]["archive_has_wave23_run"] is True
    assert rows["C1"]["current_state"]["archive_has_wave25_final_run"] is True
    assert rows["C1"]["current_state"]["test_names_wave25_final_run"] is True
    assert rows["C1"]["current_state"]["test_holds_the_archive_count"] is True
    assert rows["C1"]["current_state"]["archive_has_wave24_preledger_run"] is True
    assert rows["C1"]["current_state"]["test_names_wave24_preledger_run"] is True
    assert rows["C2"]["current_state"]["test_admission_names_d304"] is True
    assert rows["C3"]["current_state"]["artifact_counts"] == {"release": [1, 4], "retain": [0, 4], "withdraw": [0, 4]}
    assert rows["C3"]["current_state"]["retain_not_closed_zero_exit_count"] == 3
    assert rows["C4"]["current_state"]["generated_survivorship_names_all_four_records"] is True


def test_lane_accounting_fixed_point_mirror_and_frozen_surfaces_are_derived(report: dict[str, Any]) -> None:
    lanes = report["accepted_and_reconciled_lanes"]
    assert lanes["commit_count"] == 24
    assert lanes["merge_commit_count"] == 8
    assert lanes["matches_input_range_facts"] is True
    assert lanes["all_eight_accepted_heads_are_ancestors"] is True
    assert len(lanes["accepted_lanes"]) == 8
    assert lanes["manual_reconciliation_disclosed_in_d310"] is True

    mirror = report["mirror_and_object_provenance"]
    assert mirror["w21_audit_uses_pinned_derivation"] is True
    assert mirror["object_present_absent_regression_present"] is True
    assert mirror["mirror_hygiene_debt_solved_by_tree"] is False
    assert mirror["repair_receipt_valid_nonforce_exact_ref_evidence"] is True
    assert mirror["wave23_wave24_refs_missing_in_mirror_before_repair"] is True
    assert mirror["wave23_wave24_refs_same_after_repair"] is True
    assert mirror["strict_self_contained_alternates_control_present"] is True
    assert mirror["malformed_or_duplicate_alternates_are_errors"] is True
    assert mirror["exact_ref_repair_control_present"] is True
    assert mirror["mirror_alternates_controls_hardened"] is True
    assert "shared objects remain a boundary" in mirror["classification"]

    focused = report["focused_pytest_command_manifests"]
    assert focused["machine_generated_executable_manifests_current"] is True
    assert focused["wave24_exact_command_is_executable_reconstruction"] is True
    assert focused["wave24_static_test_function_count"] == 66
    assert focused["wave24_recorded_pass_count"] == 66
    assert focused["wave24_command_not_literal_verifier_shell_claim"] is True
    assert focused["lane_batches_are_single_file_commands_without_result_claims"] is False
    assert focused["original_w25_lane_batches_are_single_file_commands_without_result_claims"] is True
    assert focused["w25_forward_batches_are_executable_commands_without_result_claims"] is True
    assert focused["unreconstructed_historical_totals"] == [157, 298, 410]
    assert focused["unreconstructed_historical_totals_visible"] is True
    assert "repaired forward" in focused["classification"]

    frozen = report["frozen_inputs"]
    assert frozen["changed_between_wave20_base_and_audited_head"] == []
    assert frozen["frozen_inputs_unchanged_in_integration_range"] is True


def test_the_input_pin_attacks_are_detected() -> None:
    original = audit.load_input(_REPO)
    attacks: tuple[Callable[[dict[str, Any]], None], ...] = (
        lambda found: found.__setitem__("verdict", "ready"),
        lambda found: found["source"].__setitem__("sha256", "0" * 64),
        lambda found: found.__setitem__("audited_integration_head", "0" * 40),
        lambda found: found["hosted_run"].__setitem__("conclusion", "success"),
        lambda found: found["hosted_run"]["jobs"].__setitem__("space", "success"),
        lambda found: found["hosted_run"]["validate_summary"].__setitem__("failed", 30),
        lambda found: found["validate_failure_groups"][0].__setitem__("count", 14),
        lambda found: found["validate_failure_groups"][0]["counts_by_file"].__setitem__("tests/test_registered_boundaries.py", 2),
        lambda found: found["control_pin_findings"].pop(),
        lambda found: found["accepted_lane_heads"][0].__setitem__("head", "0" * 40),
        lambda found: found["close_order_facts"].__setitem__("next_free_decision_at_audited_head", "D310"),
    )
    for attack in attacks:
        found = json.loads(json.dumps(original))
        attack(found)
        assert audit.input_problems(found), attack


def test_open_items_keep_red_close_and_scope_debt_visible_without_reopened_n1_n2(report: dict[str, Any]) -> None:
    open_items = report["open_items"]
    assert "B1:exact-wave23-head-hosted-validation-red-cannot-be-made-green-retroactively" in open_items
    assert "B2:close-order-execution-still-stopped-before-post-delete-rehearsal" in open_items
    assert "B2:wave23-red-run-not-yet-observed-recorded-archived-and-ledgered-in-the-lawful-phase" not in open_items
    assert "B3:registered-boundary-adoption-retake-incomplete" not in open_items
    assert "N1:focused-pytest-command-manifest-absent" not in open_items
    assert "N2:mirror-alternates-hygiene-remains-environmental-debt" not in open_items
    assert "N3:offline-reproduction-removes-no-heavyweight-scope-limit" in open_items
    assert "N5:positive-static-fixed-points-are-not-validation-green-evidence" in open_items
    assert "V1:wave23-validation-log-artifact-not-yet-committed-so-detailed-31-failure-taxonomy-is-input-backed-not-tree-backed" not in open_items
    assert "B3:mechanical-control-pin-inconsistencies-remain" not in open_items
