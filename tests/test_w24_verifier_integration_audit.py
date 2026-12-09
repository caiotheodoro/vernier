"""The generated hostile audit of the wave-24 integration and verifier.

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

import w24_verifier_integration_audit as audit  # noqa: E402


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    return audit.build(_REPO)


def test_the_committed_verifier_input_is_the_one_this_audit_expects() -> None:
    found = audit.load_input(_REPO)
    assert audit.input_problems(found) == []
    assert found["verdict"] == "needs-fix"
    assert found["preledger_hosted_run"]["id"] == 48016553768
    assert found["preledger_hosted_run"]["validate_summary"]["failed"] == 18
    assert sum(found["validate_failure_counts_by_file"].values()) == 18
    assert found["final_head_run"]["id"] == 48022881658
    assert {row["id"] for row in found["blocking_findings"]} == {"B1", "B2", "B3"}
    assert {row["id"] for row in found["nonblocking_findings"]} == {"N1", "N2", "N3", "N4", "N5"}


def test_the_committed_packet_is_current_and_says_what_it_is_not(report: dict[str, Any]) -> None:
    assert (_REPO / audit.OUT_JSON).read_text() == audit.render_json(report)
    assert (_REPO / audit.OUT_MD).read_text() == audit.render_md(report)
    page = (_REPO / audit.OUT_MD).read_text()
    assert "decides no owner question, closes no wave" in page
    assert "not validation-green evidence" in page
    assert "Static byte consistency is not substantive green validation" in page


def test_red_validate_final_head_and_space_classifications_are_not_inverted(report: dict[str, Any]) -> None:
    hosted = report["hosted_validate_failure"]
    assert hosted["summary"] == {"failed": 18, "passed": 4075, "skipped": 9, "seconds": 1806.39}
    assert hosted["failure_count_sum"] == 18
    assert hosted["artifact_archived"] is True
    assert hosted["detailed_taxonomy_reproducible_from_committed_bytes"] is True
    assert "red exact-head evidence" in hosted["classification"]

    final = report["final_head_validation_impossibility"]
    assert final["status"] == "in_progress"
    assert final["jobs"]["space"] == "failure"
    assert final["cannot_become_green_exact_head_validation"] is True

    space = report["space_job_classification"]
    assert space["built_hash_matches_audited_committed_stats"] is True
    assert space["plan_hash_matches_input"] is True
    assert space["stats_differs_from_publish_plan"] is True
    assert space["runner_toolchain_differs_from_plan"] is True
    assert space["toolchain_is_reported_not_compared"] is True
    assert "not evidence of a TypeScript compile failure" in space["classification"]


def test_archive_completeness_and_close_order_semantics_remain_hostilely_separate(report: dict[str, Any]) -> None:
    accretion = report["wave24_red_evidence_accretion"]
    assert accretion["preledger_in_red_ledger"] is True
    assert accretion["preledger_in_ci_runs"] is True
    assert accretion["preledger_artifact_in_manifest_by_digest"] is True
    assert accretion["preledger_artifact_object_bytes_present"] is True
    assert accretion["final_in_ci_runs"] is True
    assert accretion["final_in_red_ledger"] is True
    assert accretion["final_artifact_in_manifest_by_run"] is False
    assert accretion["final_artifact_rule15_refusal_recorded"] is True
    assert accretion["complete_under_archive_rules"] is True
    assert accretion["archive_check_passed_in_verifier_input"] is True
    assert accretion["wave24_verifier_report_object_bytes_present"] is True
    assert accretion["wave24_integration_report_object_bytes_present"] is True
    # Integrated-tree pin: this tree contains integration merges past the newest archived
    # wave, so both the generated handoff and the audit must carry the archive-predates
    # warning. If a later archive closure lawfully changes that state, the pin moves only
    # with the generated handoff and an explicit decision entry.
    assert "**The archive predates an integration:**" in (_REPO / "docs/HANDOFF.md").read_text()
    assert accretion["handoff_archive_predates_integration_visible"] is True
    assert "archive predates this integration" in accretion["classification"]
    assert "not be read as evidence completeness" in accretion["classification"]
    assert "green validation" in accretion["classification"]

    close = report["close_order_semantics"]
    assert close["close_order_positions"]["post-delete-rehearsal"] == 5
    assert close["close_order_positions"]["ci-runs-record"] == 14
    assert close["close_order_positions"]["ci-red-ledger"] == 15
    assert close["close_order_positions_have_rehearsal_before_record_before_ledger"] is True
    assert close["close_audit_open_items"] == ["B2:held-run-history-rehearsal-stale"]
    assert close["wave24_red_rows_present_before_close_reaches_record_or_ledger_phase"] is True
    assert close["integration_time_red_accounting_is_close_phase_completion"] is False
    assert "would invert the close-order semantics" in close["classification"]


def test_boundary_retake_sufficiency_and_postdelete_non_evidence_are_bounded(report: dict[str, Any]) -> None:
    boundary = report["boundary_adoption_sufficiency"]
    assert boundary["retake_incomplete"] is False
    assert boundary["input_digests_all_match"] is True
    assert boundary["baseline_same_corpus_in_order"] is True
    assert boundary["rules_1_22_same_corpus_in_order"] is True
    assert boundary["baseline_mutant_rows"] == 1798
    assert boundary["rules_mutant_rows"] == 1798
    assert boundary["same_mutant_id_sequence_after_lossless_decode"] is True
    assert boundary["standing_findings_decode_to_sorted_unique_rows"] is True
    assert "not new scientific evidence" in boundary["classification"]

    rejected = report["postdelete_rejection_non_evidence"]
    assert rejected["postdelete_rejection_classification_tree_disclosed"] is True
    assert rejected["independent_rejected_object_audit_required_for_fixed_point"] is False
    rows = {row["head"]: row for row in rejected["rows"]}
    heavy = rows["3488200532c19464e22a365defb7c198c6b9d693"]
    assert heavy["evidence_class"] == "interrupted non-evidence, not a failed or passed rehearsal"
    assert "not a negative rehearsal result" in rejected["classification"]
    assert "object absence into proof" in rejected["classification"]

    readiness = report["readiness_package_currency"]
    assert readiness["all_makefile_authority_pins_current"] is True
    assert readiness["all_non_execution_boundaries_present"] is True
    assert {row["name"] for row in readiness["rows"]} == {"postdelete", "held-run"}
    assert "not a post-delete or held-run rehearsal" in readiness["classification"]


def test_offline_gate_scope_is_derived_not_overclaimed(report: dict[str, Any]) -> None:
    offline = report["offline_gate_scope"]
    assert offline["non_slow_generator_count"] == 21
    assert offline["matches_verifier_generator_count"] is True
    assert offline["offline_numeric_checks"] == ["h6-predictions-replay"]
    assert offline["slow_or_network_checks_not_in_plain_gate"] == [
        "h2-replay-S10k-U",
        "h2-replay-S10k-S",
        "dinov2-reextraction",
    ]
    assert offline["matches_verifier_exclusions"] is True
    assert "does not run either h2 raw-corpus replay or DINOv2 re-extraction" in offline["classification"]


def test_lane_accounting_and_frozen_surface_are_derived_without_rejected_object_laundering(report: dict[str, Any]) -> None:
    lanes = report["integration_range"]
    assert lanes["commit_count"] == 25
    assert lanes["merge_commit_count"] == 7
    assert lanes["files_changed"] == 50
    assert lanes["insertions"] == 12235
    assert lanes["deletions"] == 5648
    assert lanes["matches_input_range_facts"] is True
    assert lanes["all_eight_accepted_heads_are_ancestors"] is True
    assert len(lanes["accepted_lanes"]) == 8
    assert lanes["rejected_object_dependence_avoided"] is True
    assert "object absence itself is not evidence" in lanes["rejected_head_nonancestry"]

    mirror = report["mirror_and_object_provenance"]
    assert mirror["w21_audit_uses_pinned_derivation"] is True
    assert mirror["object_present_absent_regression_present"] is True
    assert mirror["this_audit_rejected_object_dependence_avoided"] is True
    assert mirror["mirror_hygiene_debt_solved_by_tree"] is False
    assert "environmental provenance debt" in mirror["classification"]
    assert report["positive_evidence_boundaries"]["object_presence_not_laundered_into_rejected_lane_proof"] is True

    frozen = report["frozen_inputs"]
    assert frozen["changed_between_wave20_base_and_audited_head"] == []
    assert frozen["frozen_inputs_unchanged_in_integration_range"] is True


def test_the_input_pin_attacks_are_detected() -> None:
    original = audit.load_input(_REPO)
    attacks: tuple[Callable[[dict[str, Any]], None], ...] = (
        lambda found: found.__setitem__("verdict", "ready"),
        lambda found: found["source"].__setitem__("sha256", "0" * 64),
        lambda found: found["integration_report"].__setitem__("sha256", "0" * 64),
        lambda found: found.__setitem__("audited_integration_head", "0" * 40),
        lambda found: found["preledger_hosted_run"].__setitem__("conclusion", "success"),
        lambda found: found["preledger_hosted_run"]["jobs"].__setitem__("space", "success"),
        lambda found: found["preledger_hosted_run"]["validate_summary"].__setitem__("failed", 17),
        lambda found: found["validate_failure_counts_by_file"].__setitem__("tests/test_ci_held_owner_packet.py", 7),
        lambda found: found["final_head_run"].__setitem__("status", "completed"),
        lambda found: found["final_head_run"]["jobs"].__setitem__("validate", "success"),
        lambda found: found["accepted_lane_heads"][0].__setitem__("head", "0" * 40),
        lambda found: found["rejected_lane_heads"].pop(),
        lambda found: found["close_order_facts"].__setitem__("next_required_phase", "privacy-absence"),
        lambda found: found["boundary_retake_facts"].__setitem__("retake_incomplete", True),
        lambda found: found["offline_scope_facts"]["excluded_not_run"].pop(),
    )
    for attack in attacks:
        found = json.loads(json.dumps(original))
        attack(found)
        assert audit.input_problems(found), attack


def test_open_items_and_corrections_keep_negative_results_visible(report: dict[str, Any]) -> None:
    open_items = report["open_items"]
    assert "B1:no-green-exact-head-validation-exists-and-final-head-run-cannot-be-green" in open_items
    assert "B2:close-order-execution-still-stopped-before-post-delete-rehearsal" in open_items
    assert "B3:wave24-red-evidence-accretion-incomplete" not in open_items
    assert "W24-A1:archive-pass-is-internal-consistency-not-wave24-evidence-completeness" in open_items
    assert "W24-A2:integration-time-red-rows-are-not-close-record-or-ledger-phase-completion" in open_items
    assert "W24-A3:preledger-validation-log-artifact-not-yet-committed-so-18-failure-taxonomy-is-input-backed-not-tree-backed" not in open_items
    assert "W24-A4:wave24-integration-and-verifier-reports-not-yet-archived" not in open_items
    assert "N1:integration-report-focused-pytest-command-manifests-absent" not in open_items
    assert "N2:mirror-alternates-hygiene-remains-environmental-debt" in open_items
    assert "N5:positive-static-fixed-points-are-not-validation-green-evidence" in open_items

    corrections = report["smallest_corrections_implemented_in_this_lane"]
    assert corrections["exact_command_for_verifier_focused_file_surface"] == audit.VERIFIER_FOCUSED_COMMAND
    assert "tests/test_boundary_adoption_package.py" in corrections["exact_command_for_verifier_focused_file_surface"]
    assert corrections["command_manifest_is_literal_verifier_invocation"] is False
    assert corrections["command_manifest_executed_in_this_lane"] is False
    assert "wave-24 hosted artifact observation or evidence-archive mutation" in corrections["not_attempted"]
    assert report["positive_evidence_boundaries"]["these_are_not_hosted_validation_green"] is True
