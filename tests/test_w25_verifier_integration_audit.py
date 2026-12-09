"""The generated hostile audit of the wave-25 integration and verifier.

The packet is procedural evidence, not close progress. These tests pin the authoritative input,
hold the generated JSON/Markdown byte for byte, and attack the input surface so a green row cannot
be typed into existence. They run no rehearsal, hosted observation, network snapshot or broad validation.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any, Callable

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import w25_verifier_integration_audit as audit  # noqa: E402


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    return audit.build(_REPO)


def test_the_committed_verifier_input_is_the_one_this_audit_expects() -> None:
    found = audit.load_input(_REPO)
    assert audit.input_problems(found) == []
    assert found["verdict"] == "needs-fix"
    assert found["audited_integration_head"] == "b4f11d827b61c192adc3b5fddb030d969a6268ed"
    assert len(found["accepted_lane_heads"]) == 9
    assert len(found["rejected_lane_heads"]) == 1
    assert {row["id"] for row in found["blocking_findings"]} == {"B1", "B2"}
    assert {row["id"] for row in found["nonblocking_findings"]} == {"N1", "N2", "N3", "N4", "N5"}
    assert len(found["wave25_worker_runs"]) == 10


def test_the_committed_packet_is_current_and_says_what_it_is_not(report: dict[str, Any]) -> None:
    assert (_REPO / audit.OUT_JSON).read_text() == audit.render_json(report)
    assert (_REPO / audit.OUT_MD).read_text() == audit.render_md(report)
    page = (_REPO / audit.OUT_MD).read_text()
    assert "decides no owner question, closes no wave" in page
    assert "not validation-green evidence" in page
    assert "Negative results and environmental non-evidence remain visible" in page


def test_range_lane_and_frozen_surfaces_are_derived(report: dict[str, Any]) -> None:
    lanes = report["integration_range"]
    assert lanes["commit_count"] == 33
    assert lanes["merge_commit_count"] == 8
    assert lanes["files_changed"] == 95
    assert lanes["insertions"] == 12345
    assert lanes["deletions"] == 365
    assert lanes["matches_input_range_facts"] is True
    assert lanes["all_nine_accepted_heads_are_ancestors"] is True
    assert len(lanes["accepted_lanes"]) == 9
    assert lanes["changed_test_files_match_verifier_surface_basis"] is True
    assert len(lanes["changed_test_files"]) == 17
    assert lanes["rejected_object_dependence_avoided"] is True

    frozen = report["frozen_inputs"]
    assert frozen["changed_between_base_and_audited_head"] == []
    assert frozen["frozen_inputs_unchanged_in_integration_range"] is True
    assert frozen["includes_prereg_v2_sha256_verifier_omitted_from_enumeration"] is True
    assert frozen["diff_check_clean"] is True


def test_red_hosted_posture_and_horizon_skew_are_not_inverted(report: dict[str, Any]) -> None:
    red = report["hosted_red_validation_posture"]
    assert red["all_ten_worker_runs_in_red_ledger"] is True
    assert red["all_ten_worker_runs_faithfully_red"] is True
    assert red["any_worker_run_green"] is False
    assert red["matches_verifier_strict_red_facts"] is True
    assert red["verifier_horizon_observation_preserved_in_ledger"] is True
    assert red["strict_red_horizon_advanced_since_verifier"] is True
    # The red ledger grew in wave 28 (six wave-27 runs and their siblings) and again in wave 29 (the
    # observation of 2026-12-09T11:40:53Z at eef0033492e3 added 23 red runs); every addition must be red.
    assert red["post_horizon_added_run_ids"][0] == 48050750295
    assert len(red["post_horizon_added_run_ids"]) == 53
    assert red["post_horizon_additions_all_red"] is True
    assert red["latest_observation"]["runs_read"] == 493
    assert red["latest_observation"]["runs_on_this_history"] == 449
    assert red["latest_observation"]["unfinished"] == []
    superseded = {row["run_id"]: row for row in red["dated_ci_record_rows_superseded_by_later_red_ledger"]}
    assert set(superseded) == set()
    assert red["dated_ci_record_wave25_rows_present"] == 9
    assert red["dated_ci_record_wave25_rows_completed_consistent_with_ledger"] is True
    assert red["wave25_worker_runs_absent_from_dated_record"] == [48033828604]
    completion = {row["run_id"]: row for row in red["dated_ci_record_wave25_completion_rows"]}
    assert completion[48029939878]["status"] == "completed"
    assert completion[48029939878]["conclusion"] == completion[48029939878]["ledger_conclusion"] == "failure"
    assert completion[48032109432]["conclusion"] == completion[48032109432]["ledger_conclusion"] == "failure"
    assert "horizon skew" in red["classification"]
    assert "not close-order run-record completion" in red["classification"]
    assert "resolved by accretion" in red["classification"]


def test_wave24_accretion_is_sufficient_but_never_green(report: dict[str, Any]) -> None:
    accretion = report["wave24_evidence_accretion_sufficiency"]
    assert accretion["preledger_artifact_object_present"] is True
    assert accretion["preledger_artifact_digest_equals_filename"] is True
    assert accretion["final_run_artifact_outcome"] == "refused-rule15"
    assert accretion["final_run_noncanonical_log_not_archived"] is True
    assert accretion["w24_machine_audit_complete_under_archive_rules"] is True
    assert accretion["wave24_citations_neither_held_nor_declared_not_held"] == 0
    assert accretion["wave24_validate_log_artifact_backings"] == 2
    assert accretion["complete_enough_for_wave24_accounting"] is True
    assert accretion["wave25_integration_report_archived"] is True
    assert accretion["wave25_verifier_report_archived"] is True
    assert accretion["wave25_report_objects_accreted_since_audit"] is True
    assert accretion["wave25_report_object_digests_equal_filenames"] is True
    assert accretion["wave25_report_accretion_due_now"] is False
    assert accretion["wave25_validate_log_citations_neither_held_nor_declared_not_held"] == 2
    assert accretion["wave25_canonical_archive_closure_still_open"] is True
    assert "record completeness, not validation" in accretion["classification"]
    assert "not green validation" in accretion["classification"]
    assert "remaining close debt" in accretion["classification"]


def test_close_order_and_rejection_evidence_are_dependency_bounded(report: dict[str, Any]) -> None:
    close = report["close_order_dependency_correctness"]
    assert close["positions"]["post-delete-rehearsal"] == 5
    assert close["positions"]["held-run-history-rehearsal"] == 8
    assert close["positions"]["close-verifier-adversarial-audit"] == 9
    assert close["positions"]["ci-runs-record"] == 14
    assert close["positions"]["ci-red-ledger"] == 15
    assert close["pure_order_violations"] == []
    assert close["push_gate_table_errors"] == []
    assert close["held_run_after_every_declared_upstream"] is True
    assert close["held_run_before_pre_push_audit"] is True
    assert close["owner_dossier_retaken_with_rehearsal"] is True
    assert close["owner_dossier_also_has_post_snapshot_phase"] is True
    assert close["close_audit_open_items"] == ["B2:held-run-history-rehearsal-stale"]
    assert close["close_audit_open_item_at_verifier_horizon"] == "B2:held-run-history-rehearsal-stale"
    assert close["close_audit_horizon_item_still_open"] is True
    assert close["close_audit_items_accreted_since_horizon"] == []
    assert close["matches_verifier_close_facts"] is True
    assert close["rehearsal_executed_by_this_audit"] is False

    rejection = report["conflicting_lane_rejection"]
    assert rejection["overlap_observation_schema_correct"] is True
    assert rejection["overlap_observation_heads_correct"] is True
    assert rejection["overlap_count"] == 13
    assert rejection["verifier_reported_shared_files_are_in_observed_overlap"] is True
    assert rejection["all_reported_shared_files_changed_in_integration_range"] is True
    assert rejection["accepted_and_rejected_keys_differ"] is True
    assert rejection["both_insert_in_same_slot_recorded"] is True
    assert rejection["d323_disclosure_phrases_present"] is True
    assert rejection["rejection_is_not_observation_falsification"] is True


def test_command_manifest_correction_is_forward_only_and_non_inventing(report: dict[str, Any]) -> None:
    commands = report["command_manifest_completeness"]
    assert commands["required_forward_batches_present"] is True
    assert commands["verifier_surface_file_count"] == 17
    assert commands["composed_forward_file_count"] == 18
    assert commands["verifier_surface_files_match_changed_test_files"] is True
    assert commands["composed_forward_is_changed_surface_plus_export"] is True
    assert commands["forward_batches_carry_no_historical_result"] is True
    assert commands["forward_batches_refuse_historical_overclaim"] is True
    assert commands["unreconstructed_historical_totals"] == [157, 298, 410]
    assert commands["410_remains_unreconstructed_historical_claim"] is True
    assert "rather than being invented" in commands["classification"]


def test_environment_typecheck_and_offline_scope_are_not_overclaimed(report: dict[str, Any]) -> None:
    environment = report["environment_typecheck_boundary"]
    assert environment["mypy_strict_declared"] is True
    assert environment["make_typecheck_covers_src_tests_scripts_cloud"] is True
    assert environment["verifier_scoped_files_exist"] is True
    assert environment["integration_typecheck_output_or_environment_manifest_pinned"] is False
    assert environment["integration_scoped_mypy_file_selection_pinned"] is False
    assert environment["repository_wide_typecheck_rerun_by_this_audit"] is False
    assert "non-evidence in both directions" in environment["classification"]

    offline = report["offline_fixedpoint_scope"]
    assert offline["non_slow_generator_count"] == 21
    assert offline["matches_verifier_generator_count"] is True
    assert offline["offline_numeric_checks"] == ["h6-predictions-replay"]
    assert offline["slow_or_network_checks_not_in_plain_gate"] == ["h2-replay-S10k-U", "h2-replay-S10k-S", "dinov2-reextraction"]
    assert offline["matches_verifier_exclusions"] is True
    assert "no fixed point may be cited as validation-green evidence" in offline["classification"]


def test_verifier_log_accretion_is_byte_exact_but_noncanonical(report: dict[str, Any]) -> None:
    logs = report["verifier_log_accretion"]
    assert logs["schema_correct"] is True
    assert logs["file_count"] == 23
    assert logs["total_bytes"] == 18609
    assert logs["all_files_present_byte_exact"] is True
    assert logs["byte_exact_trailing_whitespace_lines"] == 2
    assert logs["has_composed_pytest_log"] is True
    assert logs["has_environment_noise_and_passing_deterministic_logs"] is True
    assert logs["canonical_evidence_archive_closure"] is False
    assert "not validation-green evidence" in logs["classification"]


def test_the_input_pin_attacks_are_detected() -> None:
    original = audit.load_input(_REPO)
    attacks: tuple[Callable[[dict[str, Any]], None], ...] = (
        lambda found: found.__setitem__("verdict", "ready"),
        lambda found: found["source"].__setitem__("sha256", "0" * 64),
        lambda found: found["integration_report"].__setitem__("sha256", "0" * 64),
        lambda found: found.__setitem__("audited_integration_head", "0" * 40),
        lambda found: found["range_facts"].__setitem__("commits", 32),
        lambda found: found["accepted_lane_heads"][0].__setitem__("head", "0" * 40),
        lambda found: found["rejected_lane_heads"].pop(),
        lambda found: found["close_order_facts"].__setitem__("next_required_phase", "privacy-absence"),
        lambda found: found["independent_checks"]["deterministic"]["excluded_not_run"].pop(),
        lambda found: found["independent_checks"].__setitem__("full_typecheck", "passed"),
        lambda found: found["integration_report_claims"]["focused_composed_pytest"].__setitem__("exact_selection_or_argv_recorded", True),
        lambda found: found["integration_report_claims"]["scoped_mypy_changed_control_surface"].__setitem__("exact_file_selection_recorded", True),
        lambda found: found["wave25_worker_runs"][0].__setitem__("conclusion", "success"),
        lambda found: found["wave25_worker_runs"][0]["jobs"].pop("validate"),
        lambda found: found["verifier_omissions_or_limits"].pop(),
    )
    for attack in attacks:
        found = copy.deepcopy(original)
        attack(found)
        assert audit.input_problems(found), attack


def test_open_items_and_corrections_keep_negative_results_visible(report: dict[str, Any]) -> None:
    open_items = report["open_items"]
    assert "B1:no-green-exact-head-validation-exists-or-can-exist-for-the-integrated-lineage" in open_items
    assert "B2:close-execution-remains-stopped-before-post-delete-rehearsal-with-rehearsal-snapshot-debt" in open_items
    assert "W25-B3-REGRESSION:wave24-red-evidence-accretion-no-longer-complete-under-archive-rules" not in open_items
    assert "W25-R1:wave25-worker-red-runs-not-faithfully-ledgered" not in open_items
    assert "W25-A2:dated-ci-runs-rows-are-now-completion-consistent-with-the-red-ledger-which-is-still-not-close-order-run-record-completion" in open_items
    assert "N1:wave25-410-and-verifier-377-historical-invocations-remain-unreconstructed-though-forward-commands-are-pinned" in open_items
    assert "N2:full-strict-typecheck-remains-environmentally-unverified-in-both-directions" in open_items
    assert "W25-A4:integration-scoped-mypy-file-selection-and-environmental-output-are-not-machine-pinned" in open_items
    assert "N5:positive-static-fixed-points-are-not-validation-green-evidence" in open_items

    corrections = report["smallest_corrections_implemented_in_this_lane"]
    assert any("volatile /tmp check logs" in row for row in corrections["implemented"])
    assert any("forward executable commands" in row for row in corrections["implemented"])
    assert "hosted validation, network observation or archive-wave closure" in corrections["not_attempted"]
    assert "treating forward pytest commands as proof of the historical 410/377 invocations" in corrections["not_attempted"]
    assert report["positive_evidence_boundaries"]["these_are_not_hosted_validation_green"] is True
