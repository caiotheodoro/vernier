"""The generated hostile audit of the wave-26 integration and verifier.

The packet is procedural evidence, not close progress. These tests pin the authoritative input,
hold the generated JSON/Markdown byte for byte, and attack the input surface so a green row cannot
be typed into existence. They run no rehearsal, hosted observation, network snapshot, typecheck,
Space build or broad validation.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any, Callable

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import w26_verifier_integration_audit as audit  # noqa: E402


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    return audit.build(_REPO)


def test_the_committed_verifier_input_is_the_one_this_audit_expects() -> None:
    found = audit.load_input(_REPO)
    assert audit.input_problems(found) == []
    assert found["verdict"] == "needs-fix"
    assert found["audited_integration_head"] == "408fc4f6f8317791549c630a36b35492d2ce1251"
    assert len(found["accepted_lane_heads"]) == 9
    assert len(found["rejected_lane_heads"]) == 1
    assert {row["id"] for row in found["blocking_findings"]} == {"B1", "B2"}
    assert {row["id"] for row in found["nonblocking_findings"]} == {"N1", "N2", "N3", "N4", "N5"}
    assert {row["id"] for row in found["verifier_omissions_or_limits"]} == {"W26-V1", "W26-V2", "W26-V3", "W26-V4", "W26-V5", "W26-V6", "W26-V7"}


def test_the_committed_packet_is_current_and_says_what_it_is_not(report: dict[str, Any]) -> None:
    assert (_REPO / audit.OUT_JSON).read_text() == audit.render_json(report)
    assert (_REPO / audit.OUT_MD).read_text() == audit.render_md(report)
    page = (_REPO / audit.OUT_MD).read_text()
    assert "decides no owner question, closes no wave" in page
    assert "not validation-green evidence" in page
    assert "Negative results, red test evidence" in page


def test_range_lane_and_frozen_surfaces_are_derived(report: dict[str, Any]) -> None:
    lanes = report["integration_range"]
    assert lanes["commit_count"] == 30
    assert lanes["merge_commit_count"] == 9
    assert lanes["files_changed"] == 121
    assert lanes["insertions"] == 11641
    assert lanes["deletions"] == 420
    assert lanes["matches_input_range_facts"] is True
    assert lanes["all_nine_accepted_heads_are_ancestors"] is True
    assert len(lanes["accepted_lanes"]) == 9
    assert lanes["changed_test_files_match_exact_batch_prefix"] is True
    assert len(lanes["changed_test_files"]) == 15
    assert lanes["scientific_surface_files_changed"] == []

    frozen = report["frozen_inputs"]
    assert frozen["changed_between_base_and_audited_head"] == []
    assert frozen["frozen_inputs_unchanged_in_integration_range"] is True
    assert frozen["includes_prereg_v2_sha256"] is True


def test_reports_and_verifier_residue_are_byte_exact_noncanonical_evidence(report: dict[str, Any]) -> None:
    reports = report["report_preservation"]
    assert reports["all_files_present_byte_exact"] is True
    assert reports["integration_false_diffcheck_sentence_present"] is True
    assert reports["integration_sound_integration_phrase_present"] is True
    assert reports["verifier_diffcheck_false_finding_present"] is True
    assert reports["canonical_archive_objects_present"] == {"integration": True, "verifier": True}
    assert sum(row["trailing_whitespace_lines"] for row in reports["files"]) == 4

    logs = report["verifier_log_accretion"]
    assert logs["schema_correct"] is True
    assert logs["file_count"] == 25
    assert logs["total_bytes"] == 124765
    assert logs["trailing_whitespace_lines"] == 99
    assert logs["all_files_present_byte_exact"] is True
    assert logs["has_exact_focused_tests_and_log"] is True
    assert logs["has_positive_boundary_logs"] is True
    assert logs["has_debt_logs"] is True
    assert logs["canonical_evidence_archive_closure"] is False
    assert "not validation-green evidence" in logs["classification"]


def test_exact_red_pytest_reproduction_is_pinned_without_becoming_green(report: dict[str, Any]) -> None:
    focused = report["focused_pytest_reproduction"]
    assert focused["exact_file_count"] == 24
    assert focused["exact_files_match_pinned_composition"] is True
    assert focused["first_fifteen_match_integration_changed_test_surface"] is True
    assert focused["extra_nine_match_verifier_report_order"] is True
    assert focused["collected_from_progress_stream"] == 574
    assert focused["failure_positions_from_progress_stream"] == audit.EXPECTED_FAILURE_POSITIONS
    assert focused["failure_positions_match_verifier"] is True
    assert focused["failed_nodeid_count"] == 23
    assert focused["summary"] == {"failed": 23, "passed": 551, "seconds": 207.98}
    assert focused["summary_matches_verifier"] is True

    correction = report["command_manifest_correction"]
    assert correction["file_count"] == 24
    assert correction["files_match_exact_composition"] is True
    assert correction["command_uses_python311_pytest"] is True
    assert correction["red_result_is_not_validation_green_evidence"] is True
    assert correction["audited_head_boundary_present"] is True
    assert correction["committed_manifest_is_current"] is True

    assert focused["failure_distribution_by_file"] == {
        "tests/test_ci_held_owner_packet.py": 10,
        "tests/test_close_verifier_adversarial_audit.py": 2,
        "tests/test_history_waiver_followup.py": 3,
        "tests/test_w23_verifier_integration_audit.py": 3,
        "tests/test_w24_verifier_integration_audit.py": 2,
        "tests/test_w25_verifier_integration_audit.py": 3,
    }
    assert focused["batch_was_rerun_by_this_audit"] is False
    assert "not validation-green evidence" in focused["classification"]


def test_diffcheck_false_sentence_is_corrected_without_cleaning_evidence(report: dict[str, Any]) -> None:
    diffcheck = report["diffcheck_correction"]
    assert diffcheck["exit_code"] == 2
    assert diffcheck["trailing_whitespace_findings"] == 36
    assert diffcheck["finding_counts_by_file"] == audit.DIFFCHECK_EVIDENCE_COUNTS
    assert diffcheck["matches_verifier_distribution"] is True
    assert diffcheck["all_findings_in_byte_preserved_evidence"] is True
    assert diffcheck["source_or_test_findings"] == []
    assert diffcheck["integration_report_false_sentence_present"] is True
    assert diffcheck["evidence_bytes_cleaned"] is False
    assert "did not pass" in diffcheck["corrected_successor_wording"]
    assert "never rewriting evidence bytes" in diffcheck["classification"]


def test_positive_boundaries_are_real_but_not_validation_green(report: dict[str, Any]) -> None:
    positive = report["positive_evidence_fixedpoint_boundaries"]
    assert positive["typecheck"]["matches_input"] is True
    assert positive["typecheck"]["source_files"] == 411
    assert positive["typecheck"]["reused_sibling_environment_visible"] is True
    assert positive["deterministic"]["matches_input"] is True
    assert positive["deterministic"]["generators"] == 21
    assert positive["deterministic"]["numeric_checks"] == 1
    assert positive["deterministic"]["exclusions_present"] is True
    assert positive["space"]["matches_input"] is True
    assert positive["space"]["planned_files"] == 9
    assert positive["space"]["vulnerabilities"] == {"total": 4, "high": 3, "critical": 1}
    assert positive["positive_checks_rerun_by_this_audit"] is False
    assert "not hosted validation-green evidence" in positive["classification"]


def test_close_order_and_structural_debt_are_dependency_bounded(report: dict[str, Any]) -> None:
    close = report["close_order_dependency_and_structural_debt"]
    assert close["positions"]["post-delete-rehearsal"] == 5
    assert close["positions"]["held-run-history-rehearsal"] == 8
    assert close["positions"]["ci-red-ledger"] == 15
    assert close["pure_order_violations"] == []
    assert close["push_gate_table_errors"] == []
    assert close["close_audit_has_b2_and_b3"] is False
    assert close["close_audit_b2_still_open"] is False
    assert close["close_audit_b3_repaired_since_verifier_horizon"] is True
    assert close["archive_refusal_reproduced_in_verifier_log"] is True
    assert close["held_packet_two_refusals_reproduced_in_verifier_log"] is True
    assert close["strict_red_twenty_nine_tail_reproduced_in_verifier_log"] is True
    assert close["snapshot_stale_reproduced_in_verifier_log"] is True
    assert close["publish_plan_current_but_four_commits_old_in_verifier_log"] is True
    assert close["rehearsal_snapshot_or_ledger_retake_by_this_audit"] is False


def test_rejected_lane_overlap_supports_composability_without_falsification(report: dict[str, Any]) -> None:
    rejection = report["conflicting_lane_rejection"]
    assert rejection["overlap_observation_schema_correct"] is True
    assert rejection["overlap_observation_heads_correct"] is True
    assert rejection["pinned_test_file_count"] == 17
    assert rejection["overlap_count"] == 7
    assert rejection["overlap_files_match_verifier_seven"] is True
    assert rejection["overlap_files_are_in_integration_changed_tests"] is True
    assert rejection["d329_disclosure_phrases_present"] is True
    assert rejection["rejection_is_not_observation_falsification"] is True
    assert "neither falsifies nor adopts" in rejection["classification"]


def test_the_input_pin_attacks_are_detected() -> None:
    original = audit.load_input(_REPO)
    attacks: tuple[Callable[[dict[str, Any]], None], ...] = (
        lambda found: found.__setitem__("verdict", "ready"),
        lambda found: found["source"].__setitem__("sha256", "0" * 64),
        lambda found: found["integration_report"].__setitem__("sha256", "0" * 64),
        lambda found: found.__setitem__("audited_integration_head", "0" * 40),
        lambda found: found["range_facts"].__setitem__("commits", 29),
        lambda found: found["accepted_lane_heads"][0].__setitem__("head", "0" * 40),
        lambda found: found["rejected_lane_heads"].pop(),
        lambda found: found["close_order_facts"].__setitem__("strict_red_unobserved_tail_commits", 28),
        lambda found: found["independent_checks"]["deterministic"]["excluded_not_run"].pop(),
        lambda found: found["independent_checks"]["typecheck"].__setitem__("source_files", 410),
        lambda found: found["independent_checks"]["exact_focused_pytest"].__setitem__("failed", 0),
        lambda found: found["independent_checks"]["exact_focused_pytest"]["failure_positions"].pop(),
        lambda found: found["independent_checks"]["space_build"]["vulnerabilities"].__setitem__("critical", 0),
        lambda found: found["independent_checks"]["diffcheck"].__setitem__("actual_exit_code", 0),
        lambda found: found["verifier_omissions_or_limits"].pop(),
    )
    for attack in attacks:
        found = copy.deepcopy(original)
        attack(found)
        assert audit.input_problems(found), attack


def test_open_items_and_corrections_keep_negative_results_visible(report: dict[str, Any]) -> None:
    open_items = report["open_items"]
    assert "B1:no-green-exact-head-validation-exists-and-the-exact-affected-surface-suite-is-red" in open_items
    assert "B2:close-execution-remains-stopped-before-post-delete-rehearsal-with-archive-rehearsal-ledger-and-snapshot-debt" in open_items
    assert "N1:the-integration-report-diff-check-pass-sentence-remains-false-in-the-preserved-report-though-successor-wording-is-corrected" in open_items
    assert "N3:npm-dependency-audit-noise-remains-visible-and-is-not-clean-supply-chain-evidence" in open_items
    assert "N5:full-broad-validation-remains-intentionally-unrun-at-the-audited-head" in open_items
    assert "W26-A3:positive-static-fixed-points-are-not-validation-green-evidence" in open_items

    corrections = report["smallest_corrections_implemented_in_this_lane"]
    assert any("exact 24-file" in row for row in corrections["implemented"])
    assert any("without cleaning evidence bytes" in row for row in corrections["implemented"])
    assert "hosted validation, hosted-run/network status observation or archive-wave closure" in corrections["not_attempted"]
    assert "editing the outside integration or verifier reports, whose false or imprecise sentences remain immutable history" in corrections["not_attempted"]
    assert report["positive_evidence_boundaries"]["exact_focused_batch_is_red_not_green"] is True
    assert report["positive_evidence_boundaries"]["these_are_not_hosted_validation_green"] is True
