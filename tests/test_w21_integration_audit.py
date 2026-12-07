"""The generated hostile audit of the wave-21 integration verifier.

The packet is procedural evidence, not a close. These tests pin the authoritative input, hold
the generated JSON/Markdown byte for byte, and attack the input/control surface so a green row
cannot be typed into existence. They run no rehearsal, hosted observation or broad validation.
"""

from __future__ import annotations

import copy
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
    assert rejection["rejected_head_is_ancestor"] is False
    assert rejection["rejected_lane_file_count"] == 27
    assert rejection["rejected_lane_commit_count"] == 2
    assert rejection["contains_completed_close_execution_evidence"] is False
    assert rejection["local_object_database_probe_used"] is False
    assert rejection["rejected_head_ancestry_recomputed_in_this_clone"] is False
    assert rejection["evidence_input"] == audit.REJECTED_EVIDENCE
    assert rejection["rejection_supported"] is True

    mirror = report["mirror_and_object_provenance_debt"]
    assert mirror["mirror_debt_transparently_carried"] is True
    assert mirror["mirror_synchronized_by_this_audit"] is False
    assert report["frozen_inputs"]["frozen_inputs_unchanged"] is True


def test_checkpoint_rejection_is_identical_in_object_present_and_object_absent_clones(monkeypatch: pytest.MonkeyPatch) -> None:
    """Wave-22 verifier B2: incidental object-database contents cannot move the byte-pinned audit."""
    found = audit.load_input(_REPO)
    original_ok = audit._git_ok
    original_git = audit._git

    def force_object_presence(present: bool) -> None:
        def fake_ok(root: Path, *args: str) -> bool:
            if args[:2] == ("cat-file", "-e") and audit.REJECTED_HEAD in args[2]:
                return present
            return original_ok(root, *args)

        def fake_git(root: Path, *args: str) -> str:
            if args and args[0] == "diff" and audit.REJECTED_HEAD in args:
                return "simulated/object-dependent-path\n"
            return original_git(root, *args)

        monkeypatch.setattr(audit, "_git_ok", fake_ok)
        monkeypatch.setattr(audit, "_git", fake_git)

    force_object_presence(True)
    object_present = audit.checkpoint_rejection(_REPO, found)
    force_object_presence(False)
    object_absent = audit.checkpoint_rejection(_REPO, found)
    assert object_present == object_absent
    assert object_present["local_object_database_probe_used"] is False
    assert "object_present_in_this_clone" not in object_present


def test_the_rejected_checkpoint_evidence_is_the_declared_provenance_input() -> None:
    found = audit.load_input(_REPO)
    evidence = audit.rejected_checkpoint_evidence(_REPO, found)
    lane = evidence["rejected_checkpoint"]
    assert evidence["schema"] == audit.REJECTED_EVIDENCE_SCHEMA
    assert lane["head"] == audit.REJECTED_HEAD
    assert lane["is_ancestor_of_integration_head"] is False
    assert lane["file_count"] == len(lane["files"]) == 27
    assert lane["commit_count_after_base"] == len(lane["commits"]) == 2
    assert lane["contains_completed_close_execution_evidence"] is False
    assert not any(path.startswith("docs/observations/waiver-rehearsal/w21-second") for path in lane["files"])


def test_rejected_checkpoint_evidence_attacks_are_detected(monkeypatch: pytest.MonkeyPatch) -> None:
    found = audit.load_input(_REPO)
    original_load = audit._load_json
    original = audit.rejected_checkpoint_evidence(_REPO, found)
    attacks: tuple[Callable[[dict[str, Any]], None], ...] = (
        lambda evidence: evidence.__setitem__("schema", "other"),
        lambda evidence: evidence["rejected_checkpoint"].__setitem__("is_ancestor_of_integration_head", True),
        lambda evidence: evidence["rejected_checkpoint"].__setitem__("file_count", 1),
        lambda evidence: evidence["rejected_checkpoint"].__setitem__("contains_completed_close_execution_evidence", True),
        lambda evidence: evidence["rejected_checkpoint"]["files"].append("docs/observations/waiver-rehearsal/w21-second-interrupted-run.json"),
    )
    for attack in attacks:
        mutant = copy.deepcopy(original)
        attack(mutant)

        def fake_load(root: Path, rel: str, mutant: dict[str, Any] = mutant) -> dict[str, Any]:
            if rel == audit.REJECTED_EVIDENCE:
                return mutant
            return original_load(root, rel)

        monkeypatch.setattr(audit, "_load_json", fake_load)
        with pytest.raises(audit.AuditError, match=audit.REJECTED_EVIDENCE):
            audit.rejected_checkpoint_evidence(_REPO, found)


def test_the_input_pin_attacks_are_detected() -> None:
    original = audit.load_input(_REPO)
    attacks: tuple[Callable[[dict[str, Any]], None], ...] = (
        lambda found: found.__setitem__("verdict", "ready"),
        lambda found: found["hosted_runs"][0].__setitem__("conclusion", "success"),
        lambda found: found["hosted_runs"][0].__setitem__("head", "0" * 40),
        lambda found: found["hosted_runs"][1]["summary"].__setitem__("errors", 0),
        lambda found: found.__setitem__("accepted_checkpoint_count", 8),
        lambda found: found["fixture_diagnosis_in_verifier"].__setitem__("missing_entry_point", "scripts/other.py"),
    )
    for attack in attacks:
        found = json.loads(json.dumps(original))
        attack(found)
        assert audit.input_problems(found), attack


def test_open_items_keep_the_unfinished_close_and_report_correction_visible(report: dict[str, Any]) -> None:
    assert "B1:exact-wave21-head-hosted-red-cannot-be-made-green-retroactively" in report["open_items"]
    assert "B3:full-post-delete-rehearsal-after-fixture-repair-not-yet-completed" in report["open_items"]
    assert "R1:outside-integration-report-failure-taxonomy-and-first-run-attribution-correction-owed" in report["open_items"]
    assert "N2:shared-bare-mirror-intentionally-incomplete" in report["open_items"]
    assert "B2:fixture-dependency-contract-incomplete" not in report["open_items"]
    assert "B3:second-wave21-rehearsal-interruption-not-harvested" not in report["open_items"]
