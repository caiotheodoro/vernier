"""The generated hostile audit of the wave-21 integration verifier.

The packet is procedural evidence, not a close. These tests pin the authoritative input, hold
the generated JSON/Markdown byte for byte, and attack the input/control surface so a green row
cannot be typed into existence. They run no rehearsal, hosted observation or broad validation.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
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


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    assert done.returncode == 0, (args, done.stderr or done.stdout)
    return done.stdout.strip()


def _commit_file(root: Path, rel: str, text: str, message: str) -> str:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    _git(root, "add", rel)
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD")


def _seed_rejected_object_graph(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    seed = tmp_path / "seed"
    seed.mkdir()
    _git(seed, "init", "-q", "--initial-branch=main")
    _git(seed, "config", "user.name", "audit-test")
    _git(seed, "config", "user.email", "audit-test@example.invalid")
    base = _commit_file(seed, "base.txt", "base\n", "base")
    _git(seed, "checkout", "-q", "-b", "rejected")
    rejected = _commit_file(seed, "rejected.txt", "rejected\n", "rejected lane")
    _git(seed, "checkout", "-q", "main")
    integration = _commit_file(seed, "integration.txt", "integration\n", "integration")
    head = _commit_file(seed, "head.txt", "head\n", "audit branch")
    return seed, {"base": base, "rejected": rejected, "integration": integration, "head": head}


def _object_probe_clone(tmp_path: Path, name: str, seed: Path, include_rejected: bool) -> Path:
    root = tmp_path / name
    done = subprocess.run(
        ["git", "clone", "-q", "--no-checkout", "--single-branch", "--branch", "main", seed.as_uri(), str(root)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr or done.stdout
    if include_rejected:
        _git(root, "fetch", "-q", seed.as_uri(), "refs/heads/rejected:refs/remotes/origin/rejected")
    return root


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


def test_the_rejected_object_evidence_is_a_declared_structurally_valid_input() -> None:
    verifier_input = audit.load_input(_REPO)
    evidence = audit.load_rejected_evidence(_REPO)
    assert audit.rejected_evidence_problems(evidence, verifier_input) == []
    assert evidence["rejected_head"] == audit.REJECTED_HEAD
    assert evidence["rejected_head_is_ancestor_of_integration_head"] is False
    assert evidence["contains_completed_close_execution_evidence"] is False
    assert evidence["rejected_lane_file_count"] == len(evidence["rejected_lane_files"])
    assert "docs/observations/waiver-rehearsal/w21-second" not in "\n".join(evidence["rejected_lane_files"])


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
    assert rejection["rejected_head_is_ancestor_of_integration_head"] is False
    assert "rejected_head_is_ancestor" not in rejection
    assert rejection["rejected_head_ancestry_evidence"] == "pinned_object_present_derivation"
    assert rejection["rejected_evidence_input"] == audit.REJECTED_EVIDENCE
    assert rejection["rejected_evidence_sha256"] == hashlib.sha256((_REPO / audit.REJECTED_EVIDENCE).read_bytes()).hexdigest()
    assert rejection["rejected_lane_file_count"] == len(rejection["rejected_lane_files"])
    assert rejection["contains_completed_close_execution_evidence"] is False
    assert "rejected_head_object_present_in_this_clone" not in rejection
    assert rejection["rejection_supported"] is True

    mirror = report["mirror_and_object_provenance_debt"]
    assert mirror["mirror_debt_transparently_carried"] is True
    assert mirror["mirror_synchronized_by_this_audit"] is False
    assert report["frozen_inputs"]["frozen_inputs_unchanged"] is True


def test_checkpoint_rejection_is_identical_in_object_present_and_object_absent_clones(tmp_path: Path) -> None:
    seed, commits = _seed_rejected_object_graph(tmp_path)
    present = _object_probe_clone(tmp_path, "object-present", seed, include_rejected=True)
    absent = _object_probe_clone(tmp_path, "object-absent", seed, include_rejected=False)

    present_probe = subprocess.run(["git", "cat-file", "-e", f"{commits['rejected']}^{{commit}}"], cwd=present, capture_output=True)
    absent_probe = subprocess.run(["git", "cat-file", "-e", f"{commits['rejected']}^{{commit}}"], cwd=absent, capture_output=True)
    assert present_probe.returncode == 0
    assert absent_probe.returncode != 0

    found = {
        "base_commit": commits["base"],
        "integration_head": commits["integration"],
        "rejected_checkpoint": {"head": commits["rejected"]},
    }
    evidence = {
        "rejected_head_is_ancestor_of_integration_head": False,
        "rejected_lane_files": ["rejected.txt"],
        "contains_completed_close_execution_evidence": False,
    }
    present_row = audit.checkpoint_rejection(present, found, evidence, "0" * 64)
    absent_row = audit.checkpoint_rejection(absent, found, evidence, "0" * 64)
    assert absent_probe.returncode != present_probe.returncode
    assert present_row == absent_row
    assert present_row["rejection_supported"] is True
    assert "rejected_head_object_present_in_this_clone" not in present_row


def test_the_rejected_evidence_input_attacks_are_detected() -> None:
    verifier_input = audit.load_input(_REPO)
    original = audit.load_rejected_evidence(_REPO)
    attacks: tuple[Callable[[dict[str, Any]], None], ...] = (
        lambda found: found.__setitem__("rejected_head", "0" * 40),
        lambda found: found.__setitem__("lane", "other-lane"),
        lambda found: found.__setitem__("base_commit", "0" * 40),
        lambda found: found.__setitem__("integration_head", "0" * 40),
        lambda found: found.__setitem__("generated_by", "typed by hand"),
        lambda found: found.__setitem__("evidence_kind", "clone-local convenience"),
        lambda found: found.__setitem__("derivation_commands", []),
        lambda found: found.__setitem__("rejected_head_is_ancestor_of_integration_head", True),
        lambda found: found.__setitem__("rejected_lane_file_count", found["rejected_lane_file_count"] + 1),
        lambda found: found["rejected_lane_files"].append("docs/observations/waiver-rehearsal/w21-second-run.json"),
        lambda found: found["rejected_lane_files"].append(found["rejected_lane_files"][0]),
    )
    for attack in attacks:
        found = json.loads(json.dumps(original))
        attack(found)
        assert audit.rejected_evidence_problems(found, verifier_input), attack


def test_the_input_pin_attacks_are_detected() -> None:
    original = audit.load_input(_REPO)
    attacks: tuple[Callable[[dict[str, Any]], None], ...] = (
        lambda found: found.__setitem__("verdict", "ready"),
        lambda found: found["hosted_runs"][0].__setitem__("conclusion", "success"),
        lambda found: found["hosted_runs"][0].__setitem__("head", "0" * 40),
        lambda found: found["hosted_runs"][1]["summary"].__setitem__("errors", 0),
        lambda found: found.__setitem__("accepted_checkpoint_count", 8),
        lambda found: found["fixture_diagnosis_in_verifier"].__setitem__("missing_entry_point", "scripts/other.py"),
        lambda found: found["rejected_checkpoint"].__setitem__("head", "0" * 40),
        lambda found: found["rejected_checkpoint"].__setitem__("lane", "other-lane"),
        lambda found: found["rejected_checkpoint"].__setitem__("reason", "rejected without a recorded reason"),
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
