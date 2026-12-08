"""The generated adversarial audit of the wave-16 close evidence.

The packet is procedural evidence, not a close. These tests hold the committed input to the
verifier run/head pairs it pins, hold the generated JSON/Markdown byte for byte, and attack the
small detectors in scratch data so a green row cannot be claimed merely because the renderer was
run. They do not rerun the heavy rehearsals or the mutation fuzz.
"""

from __future__ import annotations

import json
import shutil
import sys

import pytest
from pathlib import Path
from typing import Any, Callable

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import boundary_adoption_package as adoption_package  # noqa: E402
import boundary_survivor_prototypes as proto  # noqa: E402
import close_chain as cc  # noqa: E402
import close_verifier_adversarial_audit as audit  # noqa: E402
import close_verifier_audit_inputs as audit_inputs  # noqa: E402
import ci_held_owner_packet as held_packet  # noqa: E402
import fuzz_registered_boundaries as fuzz  # noqa: E402
import owner_decision_dossier as dossier  # noqa: E402


def test_the_committed_verifier_input_is_the_one_this_audit_expects() -> None:
    found = audit.load_input(_REPO)
    assert audit.input_problems(found) == []
    assert found["verdict"] == "needs-fix"
    assert {int(run["id"]) for run in found["hosted_runs"]} == set(audit.EXPECTED_RUNS)
    assert all(run["conclusion"] == "failure" for run in found["hosted_runs"])


def test_the_committed_packet_is_current_and_says_what_it_is_not() -> None:
    assert audit.check(_REPO) == []
    report = audit.build(_REPO)
    assert json.loads((_REPO / audit.OUT_JSON).read_text()) == json.loads(audit.render_json(report))
    assert (_REPO / audit.OUT_MD).read_text() == audit.render_md(report)
    assert report["decisions"] == {
        "owner_questions_decided": "none",
        "close_closed_by_this_audit": "no",
        "scientific_verdicts_moved": "none",
    }
    page = (_REPO / audit.OUT_MD).read_text()
    assert "decides no owner question, closes no wave" in page
    assert "not re-run repository-wide here" in page


def test_the_close_chain_models_the_audit_as_a_dependency_complete_fixed_point_record() -> None:
    """B2 of the wave-18 verifier: the ledger may not move without an owned audit retake."""
    record = cc.BY_RECORD["close-verifier-adversarial-audit"]
    assert record.files == audit_inputs.OUTPUTS == (audit.OUT_JSON, audit.OUT_MD)
    assert record.reads == audit_inputs.READS
    assert audit_inputs.dependency_surface_problems(record.reads, record.files) == []
    assert not set(record.files) & set(record.reads)
    assert record.gate == "make check-close-verifier-adversarial-audit"

    keys = [phase.key for phase in cc.ORDER]
    early = keys.index("close-verifier-adversarial-audit")
    after_ledger = keys.index("close-verifier-adversarial-audit-after-ledger")
    assert early < keys.index("push-1")
    assert keys.index("ci-red-ledger") < after_ledger < keys.index("close-runs-settled") < keys.index("privacy-absence")
    first = next(phase for phase in cc.ORDER if phase.key == "close-verifier-adversarial-audit")
    second = next(phase for phase in cc.ORDER if phase.key == "close-verifier-adversarial-audit-after-ledger")
    assert first.retakes == second.retakes == (record.key,)
    assert first.writes == second.writes == record.files
    assert second.requires == ("ci-red-ledger",)
    assert record.key in cc.PRE_PUSH_VALIDATE_HELD and record.key in cc.VALIDATE_HELD


def test_the_audit_dependency_cascade_is_ledger_aware_but_the_close_writes_do_not_circle() -> None:
    record = cc.BY_RECORD["close-verifier-adversarial-audit"]
    assert cc.hits(record, cc.RUN_RECORD[0])
    assert cc.hits(record, cc.LEDGER[0])
    assert cc.hits(record, cc.HANDOFF)
    # The close's own retake is a green-gated projection of the same record, and the status
    # block is a rendering of it. Tolerating those narrow writes is what makes the fixed point
    # non-circular; an ordinary edit of either file still cascades through the audit.
    assert not cc.hits(record, cc.RUN_RECORD_AT_CLOSE[0])
    assert not cc.hits(record, cc.HANDOFF_BLOCK)

    run_record = cc.impact([cc.RUN_RECORD[0]])
    assert run_record["redo"].index("ci-red-ledger") < run_record["redo"].index("close-verifier-adversarial-audit-after-ledger")
    assert run_record["redo"].index("close-verifier-adversarial-audit-after-ledger") < run_record["redo"].index("privacy-absence")
    ledger = cc.impact([cc.LEDGER[0]])
    assert "close-verifier-adversarial-audit" in ledger["stale_directly"]
    assert "close-verifier-adversarial-audit-after-ledger" in ledger["redo"]


def test_the_tolerated_close_writes_are_semantic_projections_not_hidden_bytes(tmp_path: Path) -> None:
    """The non-circular tolerance is justified by the audit's projection, not by ignoring files."""
    red = {"red_evidence_owed": True}
    begin = "**The record predates an integration:**\n"
    first = begin + "**That branch is not a chain of green commits:** 2 of the 4 runs did not conclude `success`.\n"
    second = begin + "**That branch is not a chain of green commits:** 2 of the 5 runs did not conclude `success`.\n"
    (tmp_path / audit.HANDOFF).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / audit.HANDOFF).write_text(first)
    before = audit.handoff_honesty(tmp_path, red)
    (tmp_path / audit.HANDOFF).write_text(second)
    after = audit.handoff_honesty(tmp_path, red)
    assert before == after
    (tmp_path / audit.HANDOFF).write_text(second.replace("**The record predates an integration:**\n", ""))
    assert audit.handoff_honesty(tmp_path, red) != before

    found = audit.load_input(_REPO)
    run = found["hosted_runs"][0]
    run_id = int(run["id"])
    snapshot = {
        "branches": {
            "hillclimb/w16-integrated-vernier": {
                "runs": [
                    {"id": run_id, "status": "completed", "conclusion": "failure", "head_sha": run["head"]},
                    {"id": run_id + 1, "status": "completed", "conclusion": "success", "head_sha": "f" * 40},
                ],
            },
        },
    }
    ledger = {"red_runs": [{"run_id": run_id, "conclusion": "failure", "head_sha": run["head"]}]}
    _write_json(tmp_path, audit.CI_RUNS, snapshot)
    _write_json(tmp_path, audit.CI_RED, ledger)
    rows = audit.red_run_evidence(tmp_path, {"hosted_runs": [run]})["runs"]
    assert len(rows) == 1 and rows[0]["run_id"] == run_id


def test_the_dependency_surface_control_fires_on_each_representative_mutation() -> None:
    assert audit_inputs.dependency_surface_problems() == []
    for removed in audit_inputs.REQUIRED:
        mutated = tuple(path for path in audit_inputs.READS if path != removed)
        problems = audit_inputs.dependency_surface_problems(mutated)
        assert problems and removed in problems[0], removed
    self_referential = audit_inputs.dependency_surface_problems((*audit_inputs.READS, audit_inputs.OUT_JSON))
    assert any("output(s) are also inputs" in problem for problem in self_referential)


def test_the_fixed_point_writer_refuses_an_oscillating_regeneration(tmp_path: Path) -> None:
    calls = 0

    def oscillate(root: Path) -> None:
        nonlocal calls
        calls += 1
        marker = str(calls % 2)
        (root / audit.OUT_JSON).parent.mkdir(parents=True, exist_ok=True)
        (root / audit.OUT_JSON).write_text(marker)
        (root / audit.OUT_MD).write_text(marker)

    with pytest.raises(audit.AuditError, match="not a byte fixed point"):
        audit.write_fixed_point(tmp_path, oscillate)
    assert calls == 2


def test_open_items_follow_the_tree_evidence_whichever_way_the_repairs_go() -> None:
    report = audit.build(_REPO)
    expected = set()
    if report["close_status"]["red_run_evidence"]["red_evidence_owed"]:
        expected.add("B1:red-run-evidence-not-carried")
    held = report["held_run_owner_packet"]
    if held["rehearsal_present"] and not held["fresh"]:
        expected.add("B2:held-run-history-rehearsal-stale")
    if report["registered_boundary"]["retake_incomplete"]:
        expected.add("B3:registered-boundary-retake-incomplete")
    if report["owner_decision_dossier_cascade"]["cascade_gap"]:
        expected.add("B4-cascade:owner-dossier-outside-close-chain")
    assert set(report["open_items"]) == expected
    allowed = {
        "B1:red-run-evidence-not-carried",
        "B2:held-run-history-rehearsal-stale",
        "B3:registered-boundary-retake-incomplete",
        "B4-cascade:owner-dossier-outside-close-chain",
    }
    assert set(report["open_items"]) <= allowed


def test_the_heldrun_row_diagnoses_exact_drift_and_its_encoded_execution_scope() -> None:
    """The audit exposes the packet's live drift comparison without pinning the transient stale state into the retake path."""
    held = audit.build(_REPO)["held_run_owner_packet"]
    live = held_packet.rehearsal_input_drift(_REPO)
    summary = held["exact_input_drift_summary"]
    assert held["input_drift"] == live
    assert summary["changed_program_inputs"] == live["programs"]["changed"]
    assert summary["added_program_inputs"] == live["programs"]["added"]
    assert summary["removed_program_inputs"] == live["programs"]["removed"]
    assert summary["changed_report_inputs"] == live["report_files"]["changed"]
    assert summary["added_report_inputs"] == live["report_files"]["added"]
    assert summary["removed_report_inputs"] == live["report_files"]["removed"]
    assert held["input_drift"]["report_fingerprint_recorded"] is True
    scope = held["execution_scope"]
    assert scope["close_chain_phase_encoded"] is True
    assert scope["upstream_rehearsal_preconditions"] == ["post-delete-rehearsal", "runbook-rehearsal", "waiver-owner-package"]
    assert scope["after_every_upstream_precondition"] is True
    assert scope["before_the_audit_that_reads_it"] is True
    assert scope["heavy_rehearsal_rerun_by_this_audit"] == "no"
    assert ("B2:held-run-history-rehearsal-stale" in audit.build(_REPO)["open_items"]) == (held["rehearsal_present"] and not held["fresh"])


def test_the_boundary_row_uses_d246_provenance_not_verbatim_history() -> None:
    """The D205 entry is immutable history; a disclosed `differs` relation is not a retake failure."""
    boundary = audit.boundary_surfaces(_REPO)
    provenance = boundary["adoption_figures"]["provenance"]
    assert "generated_sentence_is_in_decision_entry" not in boundary["adoption_figures"]
    assert provenance["relation"] == "differs"
    assert provenance["mutant_count_delta"] != 0
    assert provenance["current"] is True
    assert provenance["input_digests_all_match"] is True
    assert provenance["error"] is None
    assert boundary["retake_incomplete"] is False


def _copy_boundary_tree(root: Path) -> None:
    inputs = (
        audit.FUZZ,
        audit.FUZZ_BASELINE,
        audit.FUZZ_RULES_1_22,
        audit.DECISIONS,
        adoption_package.SELF,
        adoption_package.GATE,
        "scripts/fuzz_registered_boundaries.py",
        fuzz.REPORT_JSON,
        proto.SELF,
        proto.REPORT_JSON,
        adoption_package.ATTACKS,
        adoption_package.REPORT_JSON,
        adoption_package.REPORT_MD,
        adoption_package.PROVENANCE_JSON,
        adoption_package.PROVENANCE_MD,
    )
    for rel in sorted(set(inputs)):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_REPO / rel, root / rel)


def test_the_boundary_provenance_control_fires_on_staleness_and_input_drift(tmp_path: Path) -> None:
    """Scratch attacks: copying the current tree is green, while staleness or input drift is not."""
    _copy_boundary_tree(tmp_path)
    copied = audit.boundary_surfaces(tmp_path)
    assert copied["adoption_figures"]["provenance"]["current"] is True
    assert copied["retake_incomplete"] is False

    provenance_path = tmp_path / adoption_package.PROVENANCE_JSON
    original = provenance_path.read_bytes()
    provenance_path.write_bytes(original + b"\n")
    stale = audit.boundary_surfaces(tmp_path)
    assert stale["adoption_figures"]["provenance"]["json_current"] is False
    assert stale["adoption_figures"]["provenance"]["current"] is False
    assert stale["retake_incomplete"] is True

    provenance_path.write_bytes(original)
    gate_path = tmp_path / adoption_package.GATE
    gate_path.write_text(gate_path.read_text() + "\n")
    drifted = audit.boundary_surfaces(tmp_path)
    provenance = drifted["adoption_figures"]["provenance"]
    assert provenance["input_digest_relations"]["gate"] == "differs"
    assert provenance["input_digests_all_match"] is False
    assert drifted["retake_incomplete"] is True
    assert provenance["relation"] == "differs", "input drift is the failure; the disclosed wording difference is not hidden"


def test_a_missing_boundary_provenance_file_is_incomplete_not_a_match(tmp_path: Path) -> None:
    _copy_boundary_tree(tmp_path)
    (tmp_path / adoption_package.PROVENANCE_MD).unlink()
    found = audit.boundary_surfaces(tmp_path)
    provenance = found["adoption_figures"]["provenance"]
    assert provenance["markdown_present"] is False
    assert provenance["markdown_current"] is False
    assert provenance["current"] is False
    assert found["retake_incomplete"] is True


def _write_json(root: Path, rel: str, payload: dict[str, Any]) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))


def test_red_run_evidence_requires_both_the_run_record_and_the_red_ledger(tmp_path: Path) -> None:
    found = audit.load_input(_REPO)
    first = found["hosted_runs"][0]
    run_id = int(first["id"])
    snapshot = {
        "branches": {
            "hillclimb/w16-integrated-vernier": {
                "runs": [{"id": run_id, "status": "completed", "conclusion": "failure", "head_sha": first["head"]}],
            },
        },
    }
    ledger = {"red_runs": [{"run_id": run_id, "conclusion": "failure", "head_sha": first["head"]}]}
    _write_json(tmp_path, audit.CI_RUNS, snapshot)
    _write_json(tmp_path, audit.CI_RED, ledger)
    rows = audit.red_run_evidence(tmp_path, {"hosted_runs": [first]})["runs"]
    assert rows[0]["faithfully_carried"] is True
    assert audit.red_run_evidence(tmp_path, {"hosted_runs": [first]})["red_evidence_owed"] is False

    _write_json(tmp_path, audit.CI_RED, {"red_runs": []})
    rows = audit.red_run_evidence(tmp_path, {"hosted_runs": [first]})["runs"]
    assert rows[0]["in_run_record"] is True and rows[0]["in_red_ledger"] is False
    assert rows[0]["faithfully_carried"] is False

    snapshot["branches"]["hillclimb/w16-integrated-vernier"]["runs"][0]["conclusion"] = "success"
    _write_json(tmp_path, audit.CI_RUNS, snapshot)
    _write_json(tmp_path, audit.CI_RED, ledger)
    rows = audit.red_run_evidence(tmp_path, {"hosted_runs": [first]})["runs"]
    assert rows[0]["faithfully_carried"] is False

    snapshot["branches"]["hillclimb/w16-integrated-vernier"]["runs"][0]["conclusion"] = "failure"
    snapshot["branches"]["hillclimb/w16-integrated-vernier"]["runs"][0]["head_sha"] = "0" * 40
    _write_json(tmp_path, audit.CI_RUNS, snapshot)
    rows = audit.red_run_evidence(tmp_path, {"hosted_runs": [first]})["runs"]
    assert rows[0]["faithfully_carried"] is False


def test_a_remote_head_row_uses_the_heads_commit_when_the_run_row_omits_it(tmp_path: Path) -> None:
    """`observe_heads` stores the commit beside the head, not inside each compact run row."""
    found = audit.load_input(_REPO)
    rescue = next(run for run in found["hosted_runs"] if int(run["id"]) == 47559219413)
    run_id = int(rescue["id"])
    snapshot = {
        "remote_heads": {
            "heads": [
                {
                    "branch": "hillclimb/w15/vernier-integration-local-rescue",
                    "head_sha": rescue["head"],
                    "runs_for_head": [{"id": run_id, "status": "completed", "conclusion": "failure", "head_branch": "hillclimb/w15/vernier-integration-local-rescue"}],
                }
            ]
        }
    }
    ledger = {"red_runs": [{"run_id": run_id, "conclusion": "failure", "head_sha": rescue["head"]}]}
    _write_json(tmp_path, audit.CI_RUNS, snapshot)
    _write_json(tmp_path, audit.CI_RED, ledger)
    rows = audit.red_run_evidence(tmp_path, {"hosted_runs": [rescue]})["runs"]
    assert rows[0]["in_run_record"] is True
    assert rows[0]["faithfully_carried"] is True


def test_the_handoff_overclaim_control_fires_in_scratch(tmp_path: Path) -> None:
    red = {"red_evidence_owed": True}
    (tmp_path / audit.HANDOFF).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / audit.HANDOFF).write_text(
        "**The record predates an integration:**\n**The archive predates an integration:**\n"
    )
    honest = audit.handoff_honesty(tmp_path, red)
    assert honest["close_overclaim_found"] is False
    assert honest["ci_runs_predates_integration_is_visible"] is True
    # Missing staleness wording is posture, not an overclaim by itself: the close's transient
    # states may legitimately rewrite those generated blocks before the ledger is complete.
    (tmp_path / audit.HANDOFF).write_text("**The record predates an integration:**\n")
    assert audit.handoff_honesty(tmp_path, red)["close_overclaim_found"] is False
    (tmp_path / audit.HANDOFF).write_text("The wave-16 close is complete.\n")
    assert audit.handoff_honesty(tmp_path, red)["close_overclaim_found"] is True
    assert audit.handoff_honesty(tmp_path, {"red_evidence_owed": False})["close_overclaim_found"] is False


def test_the_input_pin_attacks_are_detected() -> None:
    original = audit.load_input(_REPO)
    attacks: tuple[Callable[[dict[str, Any]], None], ...] = (
        lambda found: found.__setitem__("verdict", "ready"),
        lambda found: found["hosted_runs"][0].__setitem__("conclusion", "success"),
        lambda found: found["hosted_runs"][0].__setitem__("head", "0" * 40),
        lambda found: found["focused_failure_groups"].__setitem__("held_run_owner_packet_tests", 0),
        lambda found: found["independent_checks"]["typecheck"].__setitem__("result", "not checked"),
    )
    for attack in attacks:
        found = json.loads(json.dumps(original))
        attack(found)
        assert audit.input_problems(found), attack


def test_the_dossier_cascade_row_is_derived_not_asserted() -> None:
    cascade = audit.build(_REPO)["owner_decision_dossier_cascade"]
    expected = bool(
        not cascade["represented_as_a_close_chain_record"]
        or cascade["input_records_missing_from_the_final_dossier_dependency_closure"]
        or cascade["phases_after_the_final_dossier_that_rewrite_its_inputs"]
    )
    assert cascade["cascade_gap"] is expected
    assert cascade["dossier_outputs"] == sorted([dossier.RECORD, dossier.RENDERED])
    assert cascade["phases_that_write_the_dossier"] == ["held-run-history-rehearsal", "owner-decision-dossier"]
    assert cascade["final_dossier_phase"] == "owner-decision-dossier"
    assert cascade["input_rewrites_between_the_first_and_final_dossier_writes"] == ["snapshots", "hf-plan-continuity"]
    assert cascade["phases_after_the_final_dossier_that_rewrite_its_inputs"] == []
    dependencies = set(cascade["close_chain_records_whose_files_the_dossier_reads"])
    assert set(cascade["input_records_in_the_final_dossier_dependency_closure"]) == dependencies
    assert cascade["input_records_missing_from_the_final_dossier_dependency_closure"] == []


def test_the_packet_cannot_join_the_registered_boundary_surface_by_accident() -> None:
    for rel in (audit.INPUT, audit.OUT_JSON, audit.OUT_MD):
        assert rel.startswith("docs/observations/close-verifier-adversarial-audit/")
        assert "/" in rel[len("docs/"):]
    assert not audit.OUT_JSON.startswith("docs/CLOSE")


def test_the_makefile_targets_are_wired_and_validate_is_not_redefined_here() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "\nclose-verifier-adversarial-audit:" in makefile
    assert "\ncheck-close-verifier-adversarial-audit:" in makefile
    assert "python3 scripts/close_verifier_adversarial_audit.py --check" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "close-verifier-adversarial-audit" not in validate
