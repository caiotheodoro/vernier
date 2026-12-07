"""The generated hostile audit of the wave-21 integration verifier.

The packet is procedural evidence, not a close. These tests pin the authoritative input, hold
the generated JSON/Markdown byte for byte, and attack the input/control surface so a green row
cannot be typed into existence. They run no rehearsal, hosted observation or broad validation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import ci_red_history as red_history  # noqa: E402
import close_chain as cc  # noqa: E402
import snapshot_claims  # noqa: E402
import w21_integration_audit as audit  # noqa: E402
import waiver_owner_decision_package as wodp  # noqa: E402


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    return audit.build(_REPO)


def test_the_committed_verifier_input_is_the_one_this_audit_expects() -> None:
    found = audit.load_input(_REPO)
    assert audit.input_problems(found) == []
    assert found["verdict"] == "needs-fix"
    assert {int(row["id"]) for row in found["hosted_runs"]} == set(audit.EXPECTED_RUNS)
    assert all(row["conclusion"] == "failure" for row in found["hosted_runs"])
    assert found["hosted_runs"][1]["summary"] == {"failed": 12, "passed": 3983, "skipped": 9, "errors": 6}
    assert {row["id"] for row in found["blocking_findings"]} == {"B1", "B2", "B3"}


def test_the_committed_packet_is_current_and_says_what_it_is_not(report: dict[str, Any]) -> None:
    assert (_REPO / audit.OUT_JSON).read_text() == audit.render_json(report)
    assert (_REPO / audit.OUT_MD).read_text() == audit.render_md(report)
    page = (_REPO / audit.OUT_MD).read_text()
    assert "decides no owner question, closes no wave" in page
    assert "not validation-green evidence" in page
    assert "Static byte consistency is not substantive green validation" in page


def test_the_fixture_diagnosis_is_widened_to_the_whole_declared_contract(report: dict[str, Any]) -> None:
    fixture = report["fixture_defect_diagnosis"]
    assert fixture["verifier_named_missing_entry_point"] == "scripts/waiver_rule_decision.py"
    assert fixture["entrypoint_is_declared"] is True
    assert "docs/observations/waiver-rehearsal/d178-full-run.json" in fixture["contract_surface_the_entrypoint_only_diagnosis_omitted"]
    assert "docs/observations/waiver-rehearsal/w20-interrupted-run.json" in fixture["contract_surface_the_entrypoint_only_diagnosis_omitted"]
    assert all("w21-" not in path for path in fixture["contract_surface_the_entrypoint_only_diagnosis_omitted"])
    assert fixture["surface_added_by_this_interruption_repair"]
    assert fixture["test_helper_uses_declared_script_entrypoints"] is True
    assert fixture["test_helper_uses_declared_non_script_inputs"] is True
    assert fixture["fixture_correction_present"] is True
    assert "B2:fixture-dependency-contract-incomplete" not in report["open_items"]


def test_interruption_and_negative_evidence_have_distinct_machine_semantics(report: dict[str, Any]) -> None:
    interruption = report["interrupted_rehearsal_handling"]
    assert interruption["classification"] == "interrupted_before_completion"
    assert interruption["reading"]["positive_completion"] is False
    assert interruption["reading"]["negative_completion"] is False
    assert interruption["interruption_harvested"] is True

    negative = report["wave21_negative_evidence_composition"]
    assert tuple(wodp.EVIDENCE) == cc.WAIVER_OWNER_EVIDENCE
    assert negative["json_in_owner_package"] is True
    assert negative["json_in_close_chain"] is True
    assert audit.W21_NEGATIVE_MD in snapshot_claims.NOT_HELD
    assert negative["composed"] is True
    assert "N1:wave21-negative-evidence-not-composed" not in report["open_items"]


def test_red_static_close_checkpoint_mirror_and_frozen_surfaces_are_derived(report: dict[str, Any]) -> None:
    red = report["red_ledger_semantics"]
    assert {row["run_id"] for row in red["runs"]} == set(audit.EXPECTED_RUNS)
    assert all(row["in_run_record"] and row["in_red_ledger"] and row["in_evidence_archive"] for row in red["runs"])
    assert red["red_evidence_owed"] is False
    assert "B3:wave21-red-runs-not-faithfully-carried" not in report["open_items"]

    close = report["close_order_feasibility"]
    assert close["pure_order_violations"] == []
    assert close["order_model_feasible"] is True
    assert close["ledger_dependent_audit_outputs_record_only_admitted"] is True
    assert audit.OUT_JSON in red_history.CLOSE_ARTIFACT_OUTPUTS
    assert "docs/observations/w20-integration-audit/audit.json" in red_history.CLOSE_ARTIFACT_OUTPUTS
    assert close["execution_complete"] is False

    static = report["static_fixedpoint_vs_substantive_green"]
    assert static["static_fixed_point_current"] is True
    assert static["exact_integration_head_hosted_validate"] == "failure"
    assert static["substantive_green"] is False

    rejection = report["checkpoint_rejection"]
    assert rejection["integration_head_is_ancestor_of_this_audit_branch"] is True
    assert rejection["rejected_head_object_evidence"] == "pinned-input"
    assert rejection["rejected_head_ancestry_recomputed"] is False
    assert rejection["rejected_head_is_ancestor"] is False
    assert rejection["rejected_lane_file_count"] == 27
    assert rejection["contains_completed_close_execution_evidence"] is False
    assert rejection["rejection_supported"] is True

    mirror = report["mirror_and_object_provenance_debt"]
    assert mirror["mirror_debt_transparently_carried"] is True
    assert mirror["mirror_synchronized_by_this_audit"] is False
    assert report["frozen_inputs"]["frozen_inputs_unchanged"] is True


def test_the_input_pin_attacks_are_detected() -> None:
    original = audit.load_input(_REPO)
    attacks: tuple[Callable[[dict[str, Any]], None], ...] = (
        lambda found: found.__setitem__("verdict", "ready"),
        lambda found: found["hosted_runs"][0].__setitem__("conclusion", "success"),
        lambda found: found["hosted_runs"][0].__setitem__("head", "0" * 40),
        lambda found: found["hosted_runs"][1]["summary"].__setitem__("errors", 0),
        lambda found: found.__setitem__("accepted_checkpoint_count", 8),
        lambda found: found["fixture_diagnosis_in_verifier"].__setitem__("missing_entry_point", "scripts/other.py"),
        lambda found: found["rejected_checkpoint"]["object_evidence"].__setitem__("is_ancestor_of_integration_head", True),
        lambda found: found["rejected_checkpoint"]["object_evidence"].__setitem__("diff_file_count_from_base", 0),
        lambda found: found["rejected_checkpoint"]["object_evidence"].__setitem__("contains_completed_close_execution_evidence", True),
    )
    for attack in attacks:
        found = json.loads(json.dumps(original))
        attack(found)
        assert audit.input_problems(found), attack


def test_checkpoint_rejection_never_asks_whether_the_rejected_object_is_in_this_clone(report: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression for the fresh-clone defect: object-database provenance cannot change the bytes."""
    original = audit._git_ok

    def no_object_database_probe(root: Path, *args: str) -> bool:
        if args[:1] == ("cat-file",):
            raise AssertionError("the rejected lane object is pinned input, not clone-local state")
        return original(root, *args)

    monkeypatch.setattr(audit, "_git_ok", no_object_database_probe)
    rebuilt = audit.build(_REPO)
    assert rebuilt["checkpoint_rejection"] == report["checkpoint_rejection"]


def test_open_items_keep_the_unfinished_close_and_report_correction_visible(report: dict[str, Any]) -> None:
    assert "B1:exact-wave21-head-hosted-red-cannot-be-made-green-retroactively" in report["open_items"]
    assert "B3:full-post-delete-rehearsal-after-fixture-repair-not-yet-completed" in report["open_items"]
    assert "R1:outside-integration-report-failure-taxonomy-and-first-run-attribution-correction-owed" in report["open_items"]
    assert "N2:shared-bare-mirror-intentionally-incomplete" in report["open_items"]
    assert "B2:fixture-dependency-contract-incomplete" not in report["open_items"]
    assert "B3:second-wave21-rehearsal-interruption-not-harvested" not in report["open_items"]
