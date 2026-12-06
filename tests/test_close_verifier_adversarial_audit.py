"""The generated adversarial audit of the wave-16 close evidence.

The packet is procedural evidence, not a close. These tests hold the committed input to the
verifier run/head pairs it pins, hold the generated JSON/Markdown byte for byte, and attack the
small detectors in scratch data so a green row cannot be claimed merely because the renderer was
run. They do not rerun the heavy rehearsals or the mutation fuzz.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import boundary_adoption_package as adoption_package  # noqa: E402
import boundary_survivor_prototypes as proto  # noqa: E402
import close_verifier_adversarial_audit as audit  # noqa: E402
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
    assert report["schema"] == "vernier.close-verifier-adversarial-audit/2"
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


def _copy_boundary_surface_inputs(root: Path) -> dict[str, Any]:
    """A scratch tree with every input the audit's boundary surface reads, byte for byte."""
    inputs = (
        audit.FUZZ,
        audit.FUZZ_BASELINE,
        audit.FUZZ_RULES_1_22,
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
        "docs/DECISIONS.md",
    )
    for rel in inputs:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((_REPO / rel).read_bytes())
    loaded: dict[str, Any] = json.loads((_REPO / adoption_package.REPORT_JSON).read_text())
    return loaded


def test_d246_provenance_difference_is_disclosed_not_a_verbatim_retake_failure(tmp_path: Path) -> None:
    _copy_boundary_surface_inputs(tmp_path)
    boundary = audit.boundary_surfaces(tmp_path)
    provenance = boundary["adoption_provenance"]
    assert provenance["relation"] == "differs"
    assert provenance["current_differs_from_immutable_history"] is True
    assert provenance["historical_decision_entry"]["matches_pinned_immutable_bytes"] is True
    assert provenance["provenance_json_is_current"] is True
    assert provenance["provenance_markdown_is_current"] is True
    assert boundary["retake_incomplete"] is False


def test_rewritten_immutable_history_is_refused_even_when_provenance_is_fresh(tmp_path: Path) -> None:
    report = _copy_boundary_surface_inputs(tmp_path)
    decisions = tmp_path / "docs" / "DECISIONS.md"
    historical = adoption_package.figures_in_entry(adoption_package.adoption_decision_entry(tmp_path))
    current = adoption_package.decision_figures(report)
    rewritten = decisions.read_text().replace(historical, current, 1)
    assert rewritten != decisions.read_text()
    decisions.write_text(rewritten)
    for rel, text in adoption_package.provenance_texts(tmp_path, report).items():
        (tmp_path / rel).write_text(text)

    boundary = audit.boundary_surfaces(tmp_path)
    provenance = boundary["adoption_provenance"]
    assert provenance["relation"] == "matches"
    assert provenance["current_differs_from_immutable_history"] is False
    assert provenance["provenance_json_is_current"] is True
    assert provenance["provenance_markdown_is_current"] is True
    assert provenance["historical_decision_entry"]["matches_pinned_immutable_bytes"] is False
    assert provenance["historical_decision_entry"]["figures_match_pinned_immutable_bytes"] is False
    assert boundary["retake_incomplete"] is True


def test_current_provenance_must_be_fresh_and_its_inputs_must_match(tmp_path: Path) -> None:
    _copy_boundary_surface_inputs(tmp_path)
    (tmp_path / adoption_package.PROVENANCE_JSON).write_text("{}")
    boundary = audit.boundary_surfaces(tmp_path)
    provenance = boundary["adoption_provenance"]
    assert provenance["provenance_json_is_current"] is False
    assert provenance["provenance_markdown_is_current"] is True
    assert boundary["retake_incomplete"] is True

    _copy_boundary_surface_inputs(tmp_path)
    gate = tmp_path / adoption_package.GATE
    gate.write_text(gate.read_text() + "\n")
    adoption_report = json.loads((tmp_path / adoption_package.REPORT_JSON).read_text())
    for rel, text in adoption_package.provenance_texts(tmp_path, adoption_report).items():
        (tmp_path / rel).write_text(text)
    boundary = audit.boundary_surfaces(tmp_path)
    provenance = boundary["adoption_provenance"]
    assert provenance["provenance_json_is_current"] is True
    assert provenance["input_digests_all_match"] is False
    assert provenance["input_digests_differing"] == ["gate"]
    assert boundary["retake_incomplete"] is True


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
    expected = bool(cascade["close_chain_records_whose_files_the_dossier_reads"] and not cascade["represented_as_a_close_chain_record"])
    assert cascade["cascade_gap"] is expected
    assert cascade["dossier_outputs"] == sorted([dossier.RECORD, dossier.RENDERED])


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
