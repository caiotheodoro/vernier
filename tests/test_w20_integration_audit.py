"""The generated hostile audit of the wave-20 integration verifier.

The packet is procedural evidence, not a close. These tests hold the pinned input to the
verifier's run/head pairs, hold the generated JSON/Markdown byte for byte, and attack the
detectors so a green-looking row cannot be produced merely by rendering the input. They do not
rerun hosted observation, mutation fuzz, adoption rehearsals, post-delete rehearsals or full
validation.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import close_chain as cc  # noqa: E402
import secret_scan  # noqa: E402
import snapshot_claims  # noqa: E402
import w20_integration_audit as audit  # noqa: E402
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
    assert found["failure_classification"]["substantive_or_generated_provenance"] == 14
    assert found["failure_classification"]["operational_cascade_or_currency"] == 11


def test_the_committed_packet_is_current_and_says_what_it_is_not(report: dict[str, Any]) -> None:
    # Use the module-scope build rather than a second expensive dependency walk; the Makefile's
    # `--check` target remains the independent byte comparison.
    assert (_REPO / audit.OUT_JSON).read_text() == audit.render_json(report)
    assert (_REPO / audit.OUT_MD).read_text() == audit.render_md(report)
    page = (_REPO / audit.OUT_MD).read_text()
    assert "decides no owner question, closes no wave" in page
    assert "not validation-green evidence" in page
    assert "originating worker lane observed or ledgered no hosted run" in page


def test_b3s_two_composition_omissions_are_repaired_in_the_tree(report: dict[str, Any]) -> None:
    composition = report["negative_evidence_composition"]
    assert tuple(wodp.EVIDENCE) == cc.WAIVER_OWNER_EVIDENCE
    assert composition["owner_package_and_close_chain_evidence_equal"] is True
    assert audit.NEGATIVE_EVIDENCE_MD in snapshot_claims.NOT_HELD
    assert composition["markdown_classified_in_snapshot_claims"] is True
    assert composition["snapshot_classification_errors"] == []
    assert composition["b3_composition_repaired"] is True
    assert "B3:negative-evidence-composition-incomplete" not in report["open_items"]


def test_the_boundary_digest_and_corpus_debt_is_derived_not_asserted(report: dict[str, Any]) -> None:
    boundary = report["registered_boundary_generated_provenance"]
    assert boundary["postdelete_boolean_admission_present_in_gate"] is True
    assert boundary["artifacts_with_stale_gate_digest"] == []
    assert boundary["test_sentinel"]["matches_current_gate"] is True
    assert boundary["test_sentinel"]["entry"] == "D283"
    assert boundary["postdelete_negative_evidence_mutant_rows_in_committed_fuzz_report"] > 0
    assert boundary["retake_incomplete"] is False
    assert "B2:registered-boundary-downstream-evidence-stale" not in report["open_items"]


def test_the_red_tail_is_carried_and_the_operational_cascade_is_not_greenwashed(report: dict[str, Any]) -> None:
    red = report["red_tail_evidence"]
    assert red["runs_not_faithfully_carried"] == []
    assert red["red_evidence_owed"] is False
    cascade = report["operational_cascade"]
    assert set(cascade["checks"]) == {
        "postdelete_rehearsal_currency",
        "runbook_rehearsal_currency",
        "owner_dossier_currency",
        "strict_red_ledger",
    }
    # The operational cascade is time-bound integration state, not a permanent truth: if any
    # currency check fails the audit must carry B4, and if all pass it must not.
    assert cascade["operational_cascade_still_open"] is any(not row["passes"] for row in cascade["checks"].values())
    assert ("B4:red-tail-and-operational-cascade-incomplete" in report["open_items"]) is cascade["operational_cascade_still_open"]


def test_archive_wave20_closure_is_distinct_from_existing_archive_correctness(report: dict[str, Any]) -> None:
    archive = report["evidence_archive"]
    assert archive["existing_archive_check_findings"] == []
    assert archive["wave20_object_count"] > 0
    assert archive["wave20_closure_state"] == "closed"
    assert archive["wave20_archive_closed"] is True
    assert archive["archive_correctness_supports_verifier"] is True


def test_the_secret_waiver_is_narrow_and_the_secret_shape_is_not_copied(report: dict[str, Any]) -> None:
    waiver = report["secret_waiver"]
    assert waiver["worktree_waiver_count"] == 1
    assert waiver["narrow"] is True
    row = waiver["waiver"]
    assert row["rule"] == "credential-assignment"
    assert row["path_is_its_own_content_digest"] is True
    assert row["matching_occurrences_inside_those_bytes"] == 6
    assert waiver["synthetic_positive_control_generator_present"] is True

    # The audit may carry a digest, never the credential-shaped string itself.
    text = (_REPO / row["path"]).read_text(errors="replace")
    pattern = secret_scan.RULES["credential-assignment"]
    secrets = []
    for line in text.splitlines():
        for match in pattern.finditer(line):
            value = match.group("quoted") or match.group("bare") or match.group(0)
            if secret_scan._digest(value) == row["match_digest"]:
                secrets.append(value)
    assert secrets
    rendered = (_REPO / audit.OUT_JSON).read_text() + (_REPO / audit.OUT_MD).read_text()
    assert all(secret not in rendered for secret in secrets)


def test_snapshot_mirror_owner_and_frozen_boundaries_are_machine_checked(report: dict[str, Any]) -> None:
    snapshot = report["snapshot_fixed_point"]
    assert snapshot["parent_matches_input"] is True
    assert snapshot["changed_exactly_the_four_snapshot_files"] is True
    assert snapshot["structural_fixed_point_supported"] is True
    mirror = report["mirror_and_decision_provenance"]
    assert mirror["mirror_debt_transparently_carried_in_decisions"] is True
    assert mirror["decision_date_defects_still_present"] == {
        "D272_header_2026_12_08": False,
        "D278_header_2026_12_07": False,
    }
    owners = report["owner_and_held_boundaries"]
    assert owners["owner_dossier_decided"] == "no"
    assert owners["held_packet_decision_status"] == "NOT DECIDED"
    assert owners["held_rehearsal_decision"] == "NOT DECIDED"
    assert owners["held_boundaries_intact"] is True
    assert report["frozen_inputs"]["frozen_inputs_unchanged"] is True


def test_the_audit_markdown_does_not_escape_the_snapshot_classification_gate() -> None:
    """Rule C scans tracked Markdown. This packet discusses semantics without the two exact names."""
    page = (_REPO / audit.OUT_MD).read_text()
    assert not re.search(r"AVAILABILITY|HF-PUBLISH-PLAN", page)
    assert audit.OUT_MD not in snapshot_claims.named_in(_REPO)


def test_the_input_pin_attacks_are_detected() -> None:
    original = audit.load_input(_REPO)
    attacks: tuple[Callable[[dict[str, Any]], None], ...] = (
        lambda found: found.__setitem__("verdict", "ready"),
        lambda found: found["hosted_runs"][0].__setitem__("conclusion", "success"),
        lambda found: found["hosted_runs"][0].__setitem__("head", "0" * 40),
        lambda found: found["failure_classification"].__setitem__("substantive_or_generated_provenance", 0),
        lambda found: found["integration_report"].__setitem__("draft", False),
    )
    for attack in attacks:
        found = json.loads(json.dumps(original))
        attack(found)
        assert audit.input_problems(found), attack


def test_open_items_are_exactly_the_machine_derived_residual_debt(report: dict[str, Any]) -> None:
    expected = []
    if report["registered_boundary_generated_provenance"]["retake_incomplete"]:
        expected.append("B2:registered-boundary-downstream-evidence-stale")
    if not report["negative_evidence_composition"]["b3_composition_repaired"]:
        expected.append("B3:negative-evidence-composition-incomplete")
    if report["red_tail_evidence"]["red_evidence_owed"] or report["operational_cascade"]["operational_cascade_still_open"]:
        expected.append("B4:red-tail-and-operational-cascade-incomplete")
    if any(report["mirror_and_decision_provenance"]["decision_date_defects_still_present"].values()):
        expected.append("N2:wave20-decision-date-defects-still-present")
    assert report["open_items"] == expected
    assert "B2:registered-boundary-downstream-evidence-stale" not in report["open_items"]
    assert "B3:negative-evidence-composition-incomplete" not in report["open_items"]
    assert "N2:wave20-decision-date-defects-still-present" not in report["open_items"]


def test_the_makefile_targets_are_wired_and_validate_is_not_redefined_here() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "\nw20-integration-audit:" in makefile
    assert "\ncheck-w20-integration-audit:" in makefile
    assert "python3 scripts/w20_integration_audit.py --check" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "w20-integration-audit" not in validate
