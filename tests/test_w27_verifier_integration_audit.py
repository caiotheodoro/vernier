"""The generated hostile audit of the wave-27 integration and verifier.

The packet is procedural evidence, not close progress. These tests pin the authoritative
reports, hold the generated JSON/Markdown byte for byte, and keep the red validation,
close-order, archive, whitespace, supply-chain and heavyweight-evidence boundaries distinct.
They run no rehearsal, hosted observation, network snapshot, typecheck, Space build or broad
validation.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import w27_verifier_integration_audit as audit  # noqa: E402


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    return audit.build(_REPO)


def test_the_committed_reports_are_the_pinned_wave27_inputs(report: dict[str, Any]) -> None:
    reports = report["report_preservation"]
    assert reports["verifier_digest_matches"] is True
    assert reports["integration_digest_matches"] is True
    assert reports["verifier_needs_fix_present"] is True
    assert reports["integration_needs_fix_present"] is True
    # Wave 28 archived both reports (red-ledger lane); the audit reads the tree, so the pin follows it.
    assert reports["canonical_archive_objects_present"] == {"verifier": True, "integration": True}
    assert all(row["trailing_whitespace_lines"] == 0 for row in reports["files"])


def test_the_committed_packet_is_current_and_says_what_it_is_not(report: dict[str, Any]) -> None:
    assert (_REPO / audit.OUT_JSON).read_text() == audit.render_json(report)
    assert (_REPO / audit.OUT_MD).read_text() == audit.render_md(report)
    page = (_REPO / audit.OUT_MD).read_text()
    assert "decides no owner question, closes no wave" in page
    assert "not validation-green evidence" in page
    assert "Nothing here makes a red run green" in page


def test_range_ancestry_frozen_and_scientific_surfaces_are_derived(report: dict[str, Any]) -> None:
    surface = report["integration_range"]
    assert surface["commit_count"] == 45
    assert surface["merge_commit_count"] == 10
    assert surface["files_changed"] == 121
    assert surface["insertions"] == 13981
    assert surface["deletions"] == 5889
    assert surface["matches_verifier_accounting"] is True
    assert surface["base_is_ancestor"] is True
    assert surface["all_ten_accepted_heads_are_ancestors"] is True

    frozen = report["frozen_surface"]
    assert frozen["net_diff_files"] == []
    assert frozen["commits_touching_paths"] == []
    assert frozen["no_commit_in_range_touches_frozen_paths"] is True
    assert frozen["scientific_surface_files_changed"] == []


def test_the_focused_red_reproduction_matches_the_eleven_reported_failures(report: dict[str, Any]) -> None:
    red = report["focused_red_reproduction"]
    assert red["failed_nodeid_count"] == 11
    assert red["failure_distribution_by_file"] == audit.EXPECTED_FAILURES
    assert red["distribution_matches_verifier"] is True
    assert red["summary"]["failed"] == 11
    assert red["summary"]["passed"] == 85
    assert red["full_suite_rerun_by_this_audit"] is False
    assert "never validation-green evidence" in red["classification"]


def test_close_ledger_archive_and_paper_stamp_debt_stays_debt(report: dict[str, Any]) -> None:
    close = report["close_and_archive_debt"]
    assert close["waiver_order_exit_is_refusal_by_design"] is True
    assert close["waiver_order_evidence_is_pre_d339_audited_content"] is True
    assert close["postdelete_then_runbook_order_present"] is True
    assert close["held_run_rehearsal_is_also_stale_in_focused_tests"] is True
    assert close["strict_red_history_refuses"] is True
    # The six red runs were observed, ledgered and archived in wave 28: discharged debt, still red runs.
    assert close["all_six_absent"] is False
    assert not any(close["six_reported_red_runs_absent_from_committed_run_record_and_ledger"].values())
    assert set(close["six_reported_red_runs_absent_from_committed_run_record_and_ledger"]) == set(audit.RED_RUNS)
    assert close["hosted_run_existence_or_conclusion_refetched_by_this_audit"] is False
    assert close["archive_check_passed_as_internal_consistency"] is True
    assert close["archive_check_wave26_closed_line_present"] is True
    assert close["archive_check_mentions_wave27"] is False
    assert close["wave27_reports_archived"] == {"verifier": True, "integration": True}
    assert close["paper_stamp_retake_due"] is True


def test_diffcheck_correction_distinguishes_evidence_from_generated_markdown(report: dict[str, Any]) -> None:
    diff = report["diffcheck_correction"]
    assert diff["exit_code"] == 2
    assert diff["trailing_whitespace_findings"] == 153
    assert diff["byte_preserved_evidence_findings"] == 150
    assert diff["generated_markdown_findings"] == 3
    assert diff["generated_file_is_current_rendering"] is True
    assert diff["unexpected_source_or_test_files"] == []
    assert diff["finding_counts_by_file"]["docs/WAIVER-OWNER-D149-D211.md"] == 3
    assert "neither class is cleaned" in diff["corrected_successor_wording"]
    assert "no blanket diff-check pass" in diff["classification"]


def test_the_archive_predates_pin_is_fixed_to_the_integrated_state(report: dict[str, Any]) -> None:
    pin = report["pin_correction"]
    assert pin["integrated_handoff_warns"] is True
    assert pin["fixed_integrated_pin_present"] is True
    assert pin["agreement_only_form_absent"] is True
    assert pin["decision_entry_added_by_this_lane"] is True
    assert "original wave-27 omission remains disclosed procedural history" in pin["classification"]


def test_supply_chain_unrun_evidence_machine_paths_and_verifier_omissions_are_bounded(report: dict[str, Any]) -> None:
    supply = report["supply_chain_and_unrun_boundaries"]
    assert supply["npm_vulnerabilities_reported_by_verifier"] == {"total": 4, "high": 3, "critical": 1}
    assert supply["npm_audit_in_validate_target"] is False
    assert supply["npm_ci_rerun_by_this_audit"] is False
    assert supply["heavyweight_evidence_rerun_by_this_audit"] is False
    assert set(supply["slow_or_heavy_not_run"]) == {"SLOW_deterministic_half", "h2_replays", "dinov2_reextraction", "mutation_suites", "multi_clone_reproduction"}

    omissions = report["verifier_omissions"]
    assert omissions["all_present_in_authoritative_report"] is True
    assert [row["id"] for row in omissions["rows"]] == ["W27-V1", "W27-V2", "W27-V3", "W27-V4", "W27-V5", "W27-V6"]
    assert "does not invent the missing evidence" in omissions["classification"]

    lane_debt = report["lane_snapshot_debt"]
    assert lane_debt["release_metadata_refuses_after_stats_retake"] is True
    assert lane_debt["hf_publish_refuses_after_stats_retake"] is True
    assert lane_debt["drift_names_stats_decision_and_test_leaves"] is True
    assert lane_debt["build_inputs_unchanged_since_plan"] is True
    assert lane_debt["focused_snapshot_plan_test_summary"] == {"failed": 4, "passed": 81, "skipped": 1}
    assert lane_debt["snapshot_or_plan_retake_by_this_lane"] is False
    assert "not validation evidence" in lane_debt["classification"]

    evidence = report["evidence_files"]
    assert evidence["all_present"] is True
    assert evidence["total_trailing_whitespace_lines"] == 11
    assert "not cleaned" in evidence["classification"]
