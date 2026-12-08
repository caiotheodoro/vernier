"""Hostile audit of the wave-24 integration and its independent verifier.

The wave-24 verifier report is authoritative, but authority is not a blank cheque. This
packet pins that report as an input, recomputes what can be recomputed from committed bytes
and git objects, and keeps five classifications separate that are easy to blur:

- red hosted evidence from any possible green exact-head validation;
- a Space publish-plan byte-pin drift from a TypeScript/build failure;
- an internally consistent evidence archive from complete wave-24 evidence accretion;
- integration-time red-evidence accounting from completion of close-order phases; and
- a completed procedural boundary retake from scientific or close readiness.

    python3 scripts/w24_verifier_integration_audit.py --write   # rewrite the packet
    python3 scripts/w24_verifier_integration_audit.py --check   # committed packet is current

This is procedural audit evidence only. It does not rerun hosted validation, observe or
archive a wave-24 artifact, ledger a red run, retake a rehearsal, decide an owner question,
publish anything or close a wave.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_deterministic_artifacts as deterministic  # noqa: E402
import compact_json  # noqa: E402
import focused_pytest_command_manifest as focused_manifest  # noqa: E402

INPUT = "docs/observations/w24-verifier-integration-audit/w24-verifier-input.json"
OUT_JSON = "docs/observations/w24-verifier-integration-audit/audit.json"
OUT_MD = "docs/observations/w24-verifier-integration-audit/audit.md"
SCHEMA = "vernier.w24-verifier-integration-audit/1"
INPUT_SCHEMA = "vernier.w24-verifier-integration-audit-input/1"
EXPECTED_SOURCE_SHA256 = "f76c3f85bcaf88a2e8447dd3b86e506b0fa911e5e9f04429c3fb37a08e2a79d6"
EXPECTED_SOURCE_BYTES = 25552
EXPECTED_INTEGRATION_REPORT_SHA256 = "c8b6ddeb765a2c2bed043870f18054dd343dde70c9eefbe31d9e1c34d26c9efd"
EXPECTED_INTEGRATION_REPORT_BYTES = 20006
AUDITED_HEAD = "e4e4588b8c37f099ebd2997a7b29e67968bc5acc"
BASE = "3c3e7ecb1538a81f4af8ff9ec9973c3f8dfd3312"
WAVE20_BASE = "8104946be5b91b0400ca157ff956a7d3e8ae935b"
PRELEDGER_RUN = 48016553768
FINAL_RUN = 48022881658
PRELEDGER_HEAD = "ea24883a2c5fe17b4dea75d368e1c04d4a1830b3"
FINAL_ARTIFACT_OUTCOME = "docs/observations/finalrun-48022881658-completion-ledger/validation-artifact-outcome.json"
EXPECTED_BLOCKING = {"B1", "B2", "B3"}
EXPECTED_NONBLOCKING = {"N1", "N2", "N3", "N4", "N5"}
EXPECTED_ACCEPTED_HEADS = (
    "75390920f216ac822690d7f4a9a3133166616bf1",
    "8125d58ebb869bb35af5230a350b518f95529a67",
    "274c1de5424bdf209168c3d712ba61f039836384",
    "a24787f460af0340ce3971d81b88b389fb43c195",
    "1c0bcc8430ca5cc874e62eb260955eb6a4c95491",
    "34f034c4f329aa912fcf20057046cda048fb6b44",
    "add3d51128ef73c78b2ccc921837ebf45b2d3217",
    "ad60a7672fb06db74c27c0c7ea6c02fa6c32a94b",
)
EXPECTED_REJECTED_HEADS = (
    "283aca131e5b0f15dfd01d939de76e4cdb4e7dd3",
    "3488200532c19464e22a365defb7c198c6b9d693",
)
EXPECTED_FAILURE_COUNTS = {
    "tests/test_ci_held_owner_packet.py": 8,
    "tests/test_history_waiver_followup.py": 3,
    "tests/test_history_waiver_owner.py": 2,
    "tests/test_snapshot_freshness.py": 2,
    "tests/test_check_release_metadata.py": 1,
    "tests/test_hf_publish.py": 1,
    "tests/test_heldrun_rehearsal_execution_readiness.py": 1,
}
VERIFIER_FOCUSED_COMMAND = (
    "python -m pytest -q "
    "tests/test_w23_verifier_integration_audit.py "
    "tests/test_validation_log_hosted_artifact.py "
    "tests/test_postdelete_negative_evidence.py "
    "tests/test_held_run_report_wording.py "
    "tests/test_boundary_adoption_package.py"
)


class AuditError(RuntimeError):
    """The pinned input or a required committed artifact is absent or malformed."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_json_bytes(data: bytes, rel: str) -> dict[str, Any]:
    loaded = json.loads(data.decode())
    if not isinstance(loaded, dict):
        raise AuditError(f"{rel} is not a JSON object")
    return loaded


def _load_json(root: Path, rel: str) -> dict[str, Any]:
    path = root / rel
    if not path.is_file():
        raise AuditError(f"{rel} is missing")
    return _load_json_bytes(path.read_bytes(), rel)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)


def _git_text(root: Path, *args: str) -> str:
    done = _git(root, *args)
    if done.returncode != 0:
        raise AuditError(f"git {' '.join(args)} failed: {(done.stderr or done.stdout).strip()}")
    return done.stdout


def _git_show(root: Path, commit: str, rel: str) -> bytes:
    done = subprocess.run(["git", "show", f"{commit}:{rel}"], cwd=root, capture_output=True, check=False)
    if done.returncode != 0:
        raise AuditError(f"{rel} is not readable at {commit}: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def load_input(root: Path) -> dict[str, Any]:
    found = _load_json(root, INPUT)
    if found.get("schema") != INPUT_SCHEMA:
        raise AuditError(f"{INPUT}: schema is not {INPUT_SCHEMA}")
    return found


def input_problems(found: dict[str, Any]) -> list[str]:
    """Why a purported verifier input is not the pinned wave-24 input this audit reads."""
    problems: list[str] = []
    source = found.get("source") or {}
    if source.get("sha256") != EXPECTED_SOURCE_SHA256:
        problems.append("source.sha256 is not the pinned verifier report digest")
    if source.get("bytes") != EXPECTED_SOURCE_BYTES:
        problems.append("source.bytes is not the pinned verifier report byte count")
    integration_report = found.get("integration_report") or {}
    if integration_report.get("sha256") != EXPECTED_INTEGRATION_REPORT_SHA256:
        problems.append("integration_report.sha256 is not the pinned integration report digest")
    if integration_report.get("bytes") != EXPECTED_INTEGRATION_REPORT_BYTES:
        problems.append("integration_report.bytes is not the pinned integration report byte count")
    if found.get("audited_integration_head") != AUDITED_HEAD:
        problems.append("audited integration head is not e4e4588's full hash")
    if found.get("base_commit") != BASE or found.get("wave20_base_commit") != WAVE20_BASE:
        problems.append("base commits are not the wave-23 integration and wave-20 bases")
    if found.get("verdict") != "needs-fix":
        problems.append("verdict is not needs-fix")
    if found.get("range_facts") != {"commits": 25, "merge_commits": 7, "files_changed": 50, "insertions": 12235, "deletions": 5648}:
        problems.append("range facts are not the verifier's 25/7/50/12235/5648 accounting")

    pre = found.get("preledger_hosted_run") or {}
    summary = pre.get("validate_summary") or {}
    if pre.get("id") != PRELEDGER_RUN or pre.get("head") != PRELEDGER_HEAD:
        problems.append("pre-ledger hosted run is not 48016553768 at ea24883's full hash")
    if pre.get("status") != "completed" or pre.get("conclusion") != "failure":
        problems.append("pre-ledger hosted run is not carried as completed failure")
    if pre.get("jobs") != {"history": "success", "space": "failure", "validate": "failure"}:
        problems.append("pre-ledger jobs are not history success, space failure, validate failure")
    if summary != {"failed": 18, "passed": 4075, "skipped": 9, "seconds": 1806.39}:
        problems.append("pre-ledger validate summary is not 18 failed, 4075 passed, 9 skipped in 1806.39 seconds")
    artifact = pre.get("artifact") or {}
    if artifact.get("digest_sha256") != "f3ee70ce0c1d49cbae8e1fc2e10fee825e408fcc7a3170765e68d4268bfb2436":
        problems.append("pre-ledger artifact digest is not the verifier's served zip digest")
    if artifact.get("validate_log_sha256") != "9d430977c7f2c119aed5134045c645dfcdedae3c9d960981882aecd1ee4d5c94":
        problems.append("pre-ledger inner validate.log digest is not the verifier's")
    if artifact.get("committed_in_evidence_archive_when_verified") is not False:
        problems.append("pre-ledger artifact archival-at-verification is not false")

    counts = found.get("validate_failure_counts_by_file") or {}
    if counts != EXPECTED_FAILURE_COUNTS:
        problems.append("the 18-failure file taxonomy is not the verifier's")
    elif sum(int(value) for value in counts.values()) != 18:
        problems.append("failure counts do not sum to 18")

    final = found.get("final_head_run") or {}
    if final.get("id") != FINAL_RUN or final.get("head") != AUDITED_HEAD:
        problems.append("final-head run is not 48022881658 at the audited exact head")
    if final.get("status") != "in_progress":
        problems.append("final-head run is not pinned at the verifier horizon as in progress")
    if final.get("jobs") != {"history": "success", "space": "failure", "validate": "in_progress"}:
        problems.append("final-head job horizon is not history success, space failure, validate in progress")
    if final.get("space_failure_same_byte_pin_and_environment_mismatch") is not True:
        problems.append("final-head Space failure is not pinned as the same drift")
    if final.get("in_run_record_when_verified") is not False or final.get("in_red_ledger_when_verified") is not False:
        problems.append("final-head run record/ledger absence at the horizon is not pinned")

    if {row.get("id") for row in found.get("blocking_findings") or []} != EXPECTED_BLOCKING:
        problems.append("blocking findings are not B1, B2 and B3")
    if {row.get("id") for row in found.get("nonblocking_findings") or []} != EXPECTED_NONBLOCKING:
        problems.append("nonblocking findings are not N1 through N5")
    lanes = found.get("accepted_lane_heads") or []
    if len(lanes) != 8 or any(not re.fullmatch(r"[0-9a-f]{40}", str(row.get("head"))) for row in lanes):
        problems.append("accepted lane pins are not eight full commit hashes")
    elif tuple(str(row.get("head")) for row in lanes) != EXPECTED_ACCEPTED_HEADS:
        problems.append("accepted lane pins are not the verifier's eight named worker heads in order")
    rejected = found.get("rejected_lane_heads") or []
    if tuple(str(row.get("head")) for row in rejected) != EXPECTED_REJECTED_HEADS:
        problems.append("rejected lane pins are not the verifier's two named worker heads in order")

    close = found.get("close_order_facts") or {}
    if close.get("next_required_phase") != "post-delete-rehearsal":
        problems.append("close-order facts do not name post-delete rehearsal next")
    if close.get("close_audit_open_item") != "B2:held-run-history-rehearsal-stale":
        problems.append("the close audit's one open item is not the held-run rehearsal staleness item")
    if close.get("evidence_archive_check_passed_when_verified") is not True:
        problems.append("the verifier's scoped evidence-archive pass is not pinned")
    boundary = found.get("boundary_retake_facts") or {}
    for key in ("input_digests_all_match", "baseline_same_corpus_in_order", "rules_1_22_same_corpus_in_order", "smaller_reason_inversion_lossless", "procedural_only"):
        if boundary.get(key) is not True:
            problems.append(f"boundary fact {key} is not pinned true")
    if boundary.get("retake_incomplete") is not False:
        problems.append("boundary retake_incomplete is not pinned false")
    offline = found.get("offline_scope_facts") or {}
    if offline.get("excluded_not_run") != ["h2-replay-S10k-U", "h2-replay-S10k-S", "dinov2-reextraction"]:
        problems.append("offline exclusions are not the two h2 replays and DINOv2 re-extraction")
    if offline.get("literal_check_reproduction_wrapper_not_independently_rerun") is not True:
        problems.append("the literal check-reproduction wrapper limit is not pinned")
    return problems


def _dicts(node: Any) -> Any:
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _dicts(value)
    elif isinstance(node, list):
        for value in node:
            yield from _dicts(value)


def _mentions_run(payload: dict[str, Any], run_id: int) -> bool:
    return any(row.get("id") == run_id or row.get("run_id") == run_id for row in _dicts(payload))


def _close_order_positions(text: str) -> dict[str, int]:
    positions: dict[str, int] = {}
    for line in text.splitlines():
        match = re.match(r"\|\s*(\d+)\s*\|\s*`([^`]+)`\s*\|", line)
        if match:
            positions[match.group(2)] = int(match.group(1))
    return positions


def integration_range_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    count = int(_git_text(root, "rev-list", "--count", f"{BASE}..{AUDITED_HEAD}").strip())
    merges = int(_git_text(root, "rev-list", "--merges", "--count", f"{BASE}..{AUDITED_HEAD}").strip())
    names = [line for line in _git_text(root, "diff", "--name-only", BASE, AUDITED_HEAD).splitlines() if line]
    insertions = 0
    deletions = 0
    for line in _git_text(root, "diff", "--numstat", BASE, AUDITED_HEAD).splitlines():
        left, right, _path = line.split("\t", 2)
        if left != "-":
            insertions += int(left)
        if right != "-":
            deletions += int(right)
    rows = []
    for lane in found["accepted_lane_heads"]:
        done = _git(root, "merge-base", "--is-ancestor", lane["head"], AUDITED_HEAD)
        rows.append({**lane, "ancestor_of_audited_head": done.returncode == 0})
    return {
        "commit_count": count,
        "merge_commit_count": merges,
        "files_changed": len(names),
        "insertions": insertions,
        "deletions": deletions,
        "matches_input_range_facts": {
            "commits": count,
            "merge_commits": merges,
            "files_changed": len(names),
            "insertions": insertions,
            "deletions": deletions,
        } == found["range_facts"],
        "accepted_lanes": rows,
        "all_eight_accepted_heads_are_ancestors": all(row["ancestor_of_audited_head"] for row in rows),
        "rejected_head_nonancestry": "verifier-reported and integration-disclosed, but not treated as tree-independent here: an alternates-free clone of the integrated head need not contain the rejected objects, and object absence itself is not evidence",
        "rejected_object_dependence_avoided": True,
    }


def red_evidence_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    ci_runs = _load_json(root, "docs/CI-RUNS.json")
    red = _load_json(root, "docs/CI-RED-HISTORY.json")
    manifest = _load_json(root, "docs/archive/MANIFEST.json")
    entries = [e for e in manifest.get("objects") or [] if e.get("kind") == "hosted-validation-log-artifact"]
    artifact_by_digest = {str(e.get("sha256")): e for e in entries}
    artifact_by_run = {int((e.get("run") or {}).get("id") or 0): e for e in entries}
    pre_digest = found["preledger_hosted_run"]["artifact"]["digest_sha256"]
    preledger_artifact_present = pre_digest in artifact_by_digest and (root / "docs/archive/objects" / f"{pre_digest}.zip").is_file()
    final_in_ci_runs = _mentions_run(ci_runs, FINAL_RUN)
    final_in_red_ledger = _mentions_run(red, FINAL_RUN)
    outcome_path = root / FINAL_ARTIFACT_OUTCOME
    final_outcome: dict[str, Any] = json.loads(outcome_path.read_text()) if outcome_path.is_file() else {}
    final_rule15_refusal_recorded = (
        final_outcome.get("outcome") == "refused-rule15"
        and int((final_outcome.get("run") or {}).get("id") or 0) == FINAL_RUN
        and final_outcome.get("archive_object") is None
        and "not acceptable canonical validation-log evidence" in str(final_outcome.get("negative_evidence_meaning"))
    )
    complete_under_archive_rules = (
        preledger_artifact_present
        and final_in_ci_runs
        and final_in_red_ledger
        and final_rule15_refusal_recorded
    )
    classification = (
        "wave-24 red-evidence accretion is complete under the archive's rules: the pre-ledger artifact is archived byte-for-byte, the final run is recorded and ledgered as failure, and the final served log's rule-15 refusal is recorded without archiving noncanonical bytes; this is evidence accounting only, not green validation"
        if complete_under_archive_rules
        else "the completed pre-ledger run is red hosted validation evidence and is already red-ledgered, but neither its served artifact nor the final-head run's evidence is fully accreted; the final run was still unfinished at the verifier horizon and must not be silently dropped once finished"
    )
    return {
        "preledger_run_id": PRELEDGER_RUN,
        "final_run_id": FINAL_RUN,
        "preledger_in_ci_runs": _mentions_run(ci_runs, PRELEDGER_RUN),
        "preledger_in_red_ledger": _mentions_run(red, PRELEDGER_RUN),
        "preledger_artifact_in_manifest_by_run": PRELEDGER_RUN in artifact_by_run,
        "preledger_artifact_in_manifest_by_digest": pre_digest in artifact_by_digest,
        "preledger_artifact_object_bytes_present": (root / "docs/archive/objects" / f"{pre_digest}.zip").is_file(),
        "final_in_ci_runs": final_in_ci_runs,
        "final_in_red_ledger": final_in_red_ledger,
        "final_artifact_in_manifest_by_run": FINAL_RUN in artifact_by_run,
        "final_artifact_rule15_refusal_recorded": final_rule15_refusal_recorded,
        "complete_under_archive_rules": complete_under_archive_rules,
        "classification": classification,
    }


def hosted_validate_surface(found: dict[str, Any], red_evidence: dict[str, Any]) -> dict[str, Any]:
    counts = found["validate_failure_counts_by_file"]
    return {
        "summary": found["preledger_hosted_run"]["validate_summary"],
        "failure_count_sum": sum(int(value) for value in counts.values()),
        "counts_by_file": counts,
        "artifact_digest": found["preledger_hosted_run"]["artifact"]["digest_sha256"],
        "artifact_archived": red_evidence["preledger_artifact_in_manifest_by_digest"] and red_evidence["preledger_artifact_object_bytes_present"],
        "detailed_taxonomy_reproducible_from_committed_bytes": red_evidence["preledger_artifact_in_manifest_by_digest"] and red_evidence["preledger_artifact_object_bytes_present"],
        "classification": (
            "the only completed wave-24 integration validation in the pinned input is red exact-head evidence; its artifact is now archived byte-for-byte, so the detailed 18-failure taxonomy is reproducible from committed bytes without making the run less red"
            if red_evidence["preledger_artifact_in_manifest_by_digest"] and red_evidence["preledger_artifact_object_bytes_present"]
            else "the only completed wave-24 integration validation in the pinned input is red exact-head evidence; until its artifact is archived the detailed 18-failure taxonomy is verifier-backed input rather than independently reproducible repository bytes"
        ),
    }


def final_head_surface(found: dict[str, Any]) -> dict[str, Any]:
    final = found["final_head_run"]
    cannot_green = final["jobs"].get("space") == "failure"
    return {
        **final,
        "space_job_completed_failure_at_horizon": final["jobs"].get("space") == "failure",
        "cannot_become_green_exact_head_validation": cannot_green,
        "classification": "even though validate was still in progress at the verifier horizon, the completed failed Space job already makes a green all-job validation outcome impossible for the exact final head in that run",
    }


def space_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    stats_hash = _sha256(_git_show(root, AUDITED_HEAD, "space/public/data/stats.json"))
    plan = _load_json_bytes(_git_show(root, AUDITED_HEAD, "docs/HF-PUBLISH-PLAN.json"), "docs/HF-PUBLISH-PLAN.json")
    planned = plan["targets"]["space"]["staged"]["data/stats.json"]["sha256"]
    checker = (root / "scripts/check_space_build.py").read_text()
    space_input = found["preledger_hosted_run"]["space_failure"]
    return {
        "audited_head_stats_sha256": stats_hash,
        "verifier_observed_built_stats_sha256": space_input["built_stats_sha256"],
        "built_hash_matches_audited_committed_stats": stats_hash == space_input["built_stats_sha256"],
        "audited_head_plan_stats_sha256": planned,
        "plan_hash_matches_input": planned == space_input["plan_stats_sha256"],
        "stats_differs_from_publish_plan": stats_hash != planned,
        "runner_toolchain_differs_from_plan": (space_input["runner_node"], space_input["runner_npm"]) != (space_input["plan_node"], space_input["plan_npm"]),
        "toolchain_is_reported_not_compared": "reported and not compared" in checker,
        "failing_step": space_input["failing_step"],
        "classification": "publish-plan byte-pin drift after the Space build, not evidence of a TypeScript compile failure; the runner/plan toolchain difference is real environmental drift but is reported rather than used as the byte comparison",
    }


def close_order_surface(root: Path, found: dict[str, Any], red_evidence: dict[str, Any]) -> dict[str, Any]:
    close_text = (root / "docs/CLOSE-CHAIN.md").read_text()
    positions = _close_order_positions(close_text)
    close_audit = _load_json(root, "docs/observations/close-verifier-adversarial-audit/audit.json")
    order_ok = positions.get("post-delete-rehearsal", 99) < positions.get("ci-runs-record", 99) < positions.get("ci-red-ledger", 99)
    accretion_before_phase = red_evidence["preledger_in_red_ledger"] or red_evidence["final_in_red_ledger"]
    return {
        "close_order_positions": {key: positions.get(key) for key in ("post-delete-rehearsal", "ci-runs-record", "ci-red-ledger", "privacy-absence")},
        "close_order_positions_have_rehearsal_before_record_before_ledger": order_ok,
        "close_audit_open_items": close_audit["open_items"],
        "input_next_required_phase": found["close_order_facts"]["next_required_phase"],
        "wave24_red_rows_present_before_close_reaches_record_or_ledger_phase": accretion_before_phase,
        "integration_time_red_accounting_is_close_phase_completion": False,
        "classification": "the tree deliberately carries integration-time red-evidence accounting while close execution remains upstream at post-delete rehearsal; those rows are evidence accretion only, not completion of the later ci-runs-record or ci-red-ledger close phases, and treating them as phase completion would invert the close-order semantics",
    }


def evidence_archive_surface(root: Path, found: dict[str, Any], red_evidence: dict[str, Any]) -> dict[str, Any]:
    handoff = (root / "docs/HANDOFF.md").read_text()
    archive_predates = "**The archive predates an integration:**" in handoff
    archive_posture = (
        "the committed handoff openly says the archive predates this integration, so the pass must not be read as evidence completeness for the merged tree"
        if archive_predates
        else "the handoff carries no archive-predates warning because the archive record reaches this integration; that is record completeness only and must not be read as evidence completeness or green validation"
    )
    verifier_digest = found["source"]["sha256"]
    integration_digest = found["integration_report"]["sha256"]
    return {
        **red_evidence,
        "wave24_verifier_report_object_bytes_present": (root / "docs/archive/objects" / f"{verifier_digest}.md").is_file(),
        "wave24_integration_report_object_bytes_present": (root / "docs/archive/objects" / f"{integration_digest}.md").is_file(),
        "handoff_archive_predates_integration_visible": archive_predates,
        "archive_check_passed_in_verifier_input": found["close_order_facts"]["evidence_archive_check_passed_when_verified"],
        "classification": (
            f"wave-24 evidence accretion is complete under the archive's rules, but the archive gate remains internal-consistency evidence rather than green validation; {archive_posture}"
            if red_evidence.get("complete_under_archive_rules")
            else f"the archive gate can pass as an internal-consistency and scoped-closure check while wave-24 accretion is incomplete; the wave-24 reports, pre-ledger artifact and final-run evidence are not all archived, and {archive_posture}"
        ),
    }


def boundary_surface(root: Path) -> dict[str, Any]:
    close_audit = _load_json(root, "docs/observations/close-verifier-adversarial-audit/audit.json")
    registered = close_audit["registered_boundary"]
    baseline = compact_json.load_with_standing(root / "docs/REGISTERED-BOUNDARY-FUZZ-BASELINE.json")
    rules = compact_json.load_with_standing(root / "docs/REGISTERED-BOUNDARY-FUZZ-RULES-1-22.json")
    baseline_ids = [str(row["id"]) for row in baseline.get("mutants") or []]
    rules_ids = [str(row["id"]) for row in rules.get("mutants") or []]
    baseline_standing = baseline.get("standing_findings") or []
    rules_standing = rules.get("standing_findings") or []
    retake_incomplete = bool(registered["retake_incomplete"])
    input_digests_all_match = bool(registered["adoption_figures"]["provenance"]["input_digests_all_match"])
    classification = (
        "the downstream retake is sufficient as procedural consistency evidence: inputs match, comparisons use the same corpus in order, and the smaller inversion decodes losslessly; it is not new scientific evidence, a rehearsal, validation-green evidence or close readiness"
        if not retake_incomplete and input_digests_all_match
        else "the downstream retake remains incomplete or input-stale procedural debt, so it is not sufficient even as procedural consistency evidence; the visible comparisons are not new scientific evidence, a rehearsal, validation-green evidence or close readiness"
    )
    return {
        "retake_incomplete": registered["retake_incomplete"],
        "input_digests_all_match": registered["adoption_figures"]["provenance"]["input_digests_all_match"],
        "baseline_same_corpus_in_order": registered["baseline_comparison"]["same_corpus_in_order"],
        "rules_1_22_same_corpus_in_order": registered["rules_1_22_comparison"]["same_corpus_in_order"],
        "close_audit_open_items": close_audit["open_items"],
        "baseline_mutant_rows": len(baseline_ids),
        "rules_mutant_rows": len(rules_ids),
        "same_mutant_id_sequence_after_lossless_decode": baseline_ids == rules_ids,
        "standing_findings_decode_to_sorted_unique_rows": baseline_standing == sorted(set(baseline_standing)) and rules_standing == sorted(set(rules_standing)),
        "classification": classification,
    }


def readiness_package_surface(root: Path) -> dict[str, Any]:
    """Whether the two readiness packages still pin this tree's Makefile authority input.

    This is not the packages' own dependency-closed check and runs no rehearsal. It is a small
    hostile guard against this audit lane adding Makefile wiring while leaving the close-order
    procedure artifacts pinned to the pre-lane Makefile bytes.
    """
    makefile_sha = _sha256((root / "Makefile").read_bytes())
    rows = []
    for name, rel, required_nonclaim in (
        (
            "postdelete",
            "docs/POSTDELETE-EXECUTION-READINESS.json",
            "this package does not execute the heavyweight rehearsals itself",
        ),
        (
            "held-run",
            "docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.json",
            "this package is not evidence that the rehearsal has been retaken on this tree",
        ),
    ):
        payload = _load_json(root, rel)
        authority = {str(row.get("path")): str(row.get("sha256")) for row in payload.get("authority_inputs") or []}
        rows.append({
            "name": name,
            "path": rel,
            "makefile_authority_pin_matches_current": authority.get("Makefile") == makefile_sha,
            "not_a_rehearsal_or_retake_claim_present": any(required_nonclaim in str(item) for item in payload.get("non_claims") or []),
        })
    return {
        "rows": rows,
        "all_makefile_authority_pins_current": all(row["makefile_authority_pin_matches_current"] for row in rows),
        "all_non_execution_boundaries_present": all(row["not_a_rehearsal_or_retake_claim_present"] for row in rows),
        "classification": "the readiness packages are current dependency-closed procedure evidence only; their retake after the Makefile wiring changed is not a post-delete or held-run rehearsal and does not advance close execution",
    }


def postdelete_rejection_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    decisions = _git_show(root, AUDITED_HEAD, "docs/DECISIONS.md").decode()
    heavy_phrases = (
        "no committed success/failure outcome",
        "wrapper exit file and validation log are absent",
        "interrupted process is therefore non-evidence",
    )
    baseline_phrases = (
        "conflicting duplicate implementation",
        "choosing both lossless representations",
    )
    rows = []
    for row in found["rejected_lane_heads"]:
        if row["head"].startswith("3488200"):
            rows.append({**row, "integration_disclosure_phrases_present": all(phrase in decisions for phrase in heavy_phrases), "evidence_class": "interrupted non-evidence, not a failed or passed rehearsal"})
        else:
            rows.append({**row, "integration_disclosure_phrases_present": all(phrase in decisions for phrase in baseline_phrases), "evidence_class": "conflicting duplicate representation, not concealed scientific evidence"})
    return {
        "rows": rows,
        "postdelete_rejection_classification_tree_disclosed": all(row["integration_disclosure_phrases_present"] for row in rows),
        "independent_rejected_object_audit_required_for_fixed_point": False,
        "classification": "the postdelete rejection is a non-evidence classification, not a negative rehearsal result: no completed outcome, wrapper exit or validation log is being reinterpreted; because rejected objects need not exist in an integrated clone, this audit pins the verifier/input and disclosure instead of laundering object absence into proof",
    }


def offline_scope_surface(found: dict[str, Any]) -> dict[str, Any]:
    non_slow_generators = [generator.name for generator in deterministic.GENERATORS if not generator.slow]
    slow_generators = [generator.name for generator in deterministic.GENERATORS if generator.slow]
    non_slow_numeric = [check.name for check in deterministic.NUMERIC_CHECKS if not check.slow]
    slow_numeric = [check.name for check in deterministic.NUMERIC_CHECKS if check.slow]
    excluded = slow_generators + slow_numeric
    return {
        "non_slow_generator_names": non_slow_generators,
        "non_slow_generator_count": len(non_slow_generators),
        "matches_verifier_generator_count": len(non_slow_generators) == found["offline_scope_facts"]["deterministic_generators_passed"],
        "offline_numeric_checks": non_slow_numeric,
        "slow_or_network_checks_not_in_plain_gate": excluded,
        "matches_verifier_exclusions": excluded == found["offline_scope_facts"]["excluded_not_run"],
        "classification": "the plain deterministic pass is strong offline evidence over 21 byte generators plus the h6 numeric replay, but it does not run either h2 raw-corpus replay or DINOv2 re-extraction; no offline pass may be quoted as covering those slow scientific halves",
    }


def mirror_and_object_provenance_surface(root: Path) -> dict[str, Any]:
    script = (root / "scripts/w21_integration_audit.py").read_text()
    tests = (root / "tests/test_w21_integration_audit.py").read_text()
    return {
        "w21_audit_uses_pinned_derivation": "pinned_object_present_derivation" in script,
        "object_present_absent_regression_present": "object-present" in tests and "object-absent" in tests and "present_row == absent_row" in tests,
        "this_audit_rejected_object_dependence_avoided": True,
        "mirror_hygiene_debt_solved_by_tree": False,
        "classification": "the verifier's mirror/alternates finding is environmental provenance debt: fixed-point hardening can stop incidental clone objects from being laundered into evidence, but no committed tree can prove the sibling mirror or alternates file is synchronized",
    }


def frozen_surface(root: Path) -> dict[str, Any]:
    paths = [
        "docs/PRE-REGISTRATION.md",
        "docs/PREREG-V2.md",
        "docs/PREREG-V2.md.sha256",
        "docs/RUBRIC.md",
        "data/membership",
        "data/labels",
        "release/FROZEN-INPUTS.sha256",
    ]
    diff = _git_text(root, "diff", "--name-only", WAVE20_BASE, AUDITED_HEAD, "--", *paths)
    changed = [line for line in diff.splitlines() if line]
    return {
        "paths_checked": paths,
        "changed_between_wave20_base_and_audited_head": changed,
        "frozen_inputs_unchanged_in_integration_range": changed == [],
        "what": "a negative git-diff control over the named frozen surfaces, not a rerun of make check-frozen",
    }


def build(root: Path) -> dict[str, Any]:
    found = load_input(root)
    problems = input_problems(found)
    if problems:
        raise AuditError("; ".join(problems))
    red = red_evidence_surface(root, found)
    boundary = boundary_surface(root)
    offline = offline_scope_surface(found)
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/w24_verifier_integration_audit.py --write",
        "decides": "nothing. This is procedural audit evidence; it decides no owner, waiver, held-run, publication or close question",
        "input": {
            "path": INPUT,
            "sha256": _sha256((root / INPUT).read_bytes()),
            "source_sha256": found["source"]["sha256"],
            "verdict": found["verdict"],
            "audited_integration_head": found["audited_integration_head"],
            "base_commit": found["base_commit"],
            "verified_at_utc": found["verified_at_utc"],
        },
        "integration_range": integration_range_surface(root, found),
        "hosted_validate_failure": hosted_validate_surface(found, red),
        "final_head_validation_impossibility": final_head_surface(found),
        "space_job_classification": space_surface(root, found),
        "wave24_red_evidence_accretion": evidence_archive_surface(root, found, red),
        "close_order_semantics": close_order_surface(root, found, red),
        "boundary_adoption_sufficiency": boundary,
        "postdelete_rejection_non_evidence": postdelete_rejection_surface(root, found),
        "readiness_package_currency": readiness_package_surface(root),
        "offline_gate_scope": offline,
        "mirror_and_object_provenance": mirror_and_object_provenance_surface(root),
        "frozen_inputs": frozen_surface(root),
    }
    open_items = [
        "B1:no-green-exact-head-validation-exists-and-final-head-run-cannot-be-green",
        "B2:close-order-execution-still-stopped-before-post-delete-rehearsal",
        "W24-A1:archive-pass-is-internal-consistency-not-wave24-evidence-completeness",
        "W24-A2:integration-time-red-rows-are-not-close-record-or-ledger-phase-completion",
        "N2:mirror-alternates-hygiene-remains-environmental-debt",
        "N3:offline-reproduction-excludes-h2-and-dinov2-heavyweight-scope",
        "N4:evidence-preserving-whitespace-noise-remains-scoped-not-cleaned",
        "N5:positive-static-fixed-points-are-not-validation-green-evidence",
    ]
    if not record["wave24_red_evidence_accretion"]["complete_under_archive_rules"]:
        open_items.insert(2, "B3:wave24-red-evidence-accretion-incomplete")
    if focused_manifest.check(root):
        open_items.append("N1:integration-report-focused-pytest-command-manifests-absent")
    if not record["hosted_validate_failure"]["artifact_archived"]:
        open_items.append("W24-A3:preledger-validation-log-artifact-not-yet-committed-so-18-failure-taxonomy-is-input-backed-not-tree-backed")
    if not (record["wave24_red_evidence_accretion"]["wave24_verifier_report_object_bytes_present"] and record["wave24_red_evidence_accretion"]["wave24_integration_report_object_bytes_present"]):
        open_items.append("W24-A4:wave24-integration-and-verifier-reports-not-yet-archived")
    record["open_items"] = open_items
    record["verifier_omissions_or_limits"] = found["verifier_omissions_or_limits"]
    record["smallest_corrections_implemented_in_this_lane"] = {
        "implemented": [
            "machine-pinned an exact command for the verifier's five-file 66-test batch surface; this is a reproducible manifest, not proof of the verifier's literal invocation",
            "machine-separated integration-time red-evidence accretion from close-order phase completion",
            "machine-separated archive internal consistency from wave-24 evidence completeness",
            "machine-derived the plain deterministic gate's slow/network exclusions rather than quoting it as full scientific reproduction",
            "retook the two execution-readiness packages after Makefile wiring moved their authority pin, explicitly without running either rehearsal",
        ],
        "exact_command_for_verifier_focused_file_surface": VERIFIER_FOCUSED_COMMAND,
        "command_manifest_is_literal_verifier_invocation": False,
        "command_manifest_executed_in_this_lane": False,
        "not_attempted": [
            "wave-24 hosted artifact observation or evidence-archive mutation",
            "CI run-record or red-ledger mutation",
            "post-delete, runbook or held-run rehearsal",
            "network snapshot, publish-plan retake or Space build",
            "broad validation, mutation fuzz, multi-clone reproduction or heavyweight torch work",
            "the integration report's still-unmanifested 157-passed and 298-passed batch totals",
        ],
    }
    record["positive_evidence_boundaries"] = {
        "all_eight_accepted_lane_heads_are_ancestors": record["integration_range"]["all_eight_accepted_heads_are_ancestors"],
        "frozen_inputs_unchanged_in_integration_range": record["frozen_inputs"]["frozen_inputs_unchanged_in_integration_range"],
        "boundary_retake_procedurally_complete": not boundary["retake_incomplete"] and boundary["input_digests_all_match"],
        "object_presence_not_laundered_into_rejected_lane_proof": record["mirror_and_object_provenance"]["this_audit_rejected_object_dependence_avoided"],
        "these_are_not_hosted_validation_green": True,
    }
    return record


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def _yesno(value: bool) -> str:
    return "yes" if value else "no"


def render_md(record: dict[str, Any]) -> str:
    hosted = record["hosted_validate_failure"]
    final = record["final_head_validation_impossibility"]
    space = record["space_job_classification"]
    accretion = record["wave24_red_evidence_accretion"]
    close = record["close_order_semantics"]
    boundary = record["boundary_adoption_sufficiency"]
    postdelete = record["postdelete_rejection_non_evidence"]
    readiness = record["readiness_package_currency"]
    offline = record["offline_gate_scope"]
    mirror = record["mirror_and_object_provenance"]
    lanes = record["integration_range"]
    lines = [
        "# Wave-24 integration/verifier hostile audit",
        "",
        "Generated by `python3 scripts/w24_verifier_integration_audit.py --write`; do not edit. This packet is procedural audit evidence only: it decides no owner question, closes no wave, and is not validation-green evidence.",
        "",
        "## Verdict surface",
        "",
        f"The pinned verifier input is `{record['input']['path']}` (input sha256 `{record['input']['sha256']}`), verdict `{record['input']['verdict']}`, auditing integration head `{record['input']['audited_integration_head']}` against base `{record['input']['base_commit']}` at horizon `{record['input']['verified_at_utc']}`.",
        "",
        "## Hostile findings",
        "",
        f"- Hosted validate: {hosted['summary']['failed']} failed, {hosted['summary']['passed']} passed, {hosted['summary']['skipped']} skipped in the pinned completed pre-ledger run. Detailed taxonomy reproducible from committed bytes: {_yesno(hosted['detailed_taxonomy_reproducible_from_committed_bytes'])}. {hosted['classification']}",
        f"- Final head: run `{final['id']}` was `{final['status']}` at the horizon, but its Space job was already failure; cannot become green exact-head validation: {_yesno(final['cannot_become_green_exact_head_validation'])}.",
        f"- Space job: `{space['failing_step']}`; built stats hash equals audited committed stats: {_yesno(space['built_hash_matches_audited_committed_stats'])}; stats differ from the publish plan: {_yesno(space['stats_differs_from_publish_plan'])}. {space['classification']}",
        f"- Evidence accretion: pre-ledger run in red ledger: {_yesno(accretion['preledger_in_red_ledger'])}; in run record: {_yesno(accretion['preledger_in_ci_runs'])}; artifact archived by digest: {_yesno(accretion['preledger_artifact_in_manifest_by_digest'])}. {accretion['classification']}",
        f"- Close order: rehearsal/record/ledger positions are {close['close_order_positions']['post-delete-rehearsal']}/{close['close_order_positions']['ci-runs-record']}/{close['close_order_positions']['ci-red-ledger']}. {close['classification']}",
        f"- Boundary adoption: retake incomplete: {_yesno(boundary['retake_incomplete'])}; input digests all match: {_yesno(boundary['input_digests_all_match'])}; same mutant sequence after lossless decode: {_yesno(boundary['same_mutant_id_sequence_after_lossless_decode'])}. {boundary['classification']}",
        f"- Rejected postdelete branch: {postdelete['classification']}",
        f"- Readiness packages: Makefile authority pins current: {_yesno(readiness['all_makefile_authority_pins_current'])}; non-execution boundaries present: {_yesno(readiness['all_non_execution_boundaries_present'])}. {readiness['classification']}",
        f"- Offline gate: {offline['non_slow_generator_count']} non-slow generators; excluded slow/network checks: {', '.join(f'`{x}`' for x in offline['slow_or_network_checks_not_in_plain_gate'])}. {offline['classification']}",
        f"- Accepted lanes: all eight accepted heads are ancestors: {_yesno(lanes['all_eight_accepted_heads_are_ancestors'])}; range facts match the pinned input: {_yesno(lanes['matches_input_range_facts'])}. Rejected-head nonancestry is verifier/input-backed, not laundered through incidental object absence.",
        f"- Mirror/object provenance: w21 pinned derivation present: {_yesno(mirror['w21_audit_uses_pinned_derivation'])}; object-present/absent regression present: {_yesno(mirror['object_present_absent_regression_present'])}; mirror debt solved by this tree: {_yesno(mirror['mirror_hygiene_debt_solved_by_tree'])}. {mirror['classification']}",
        "",
        "## Open items",
        "",
    ]
    lines.extend(f"- `{item}`" for item in record["open_items"])
    lines += [
        "",
        "## Smallest corrections implemented here",
        "",
    ]
    lines.extend(f"- {item}" for item in record["smallest_corrections_implemented_in_this_lane"]["implemented"])
    lines += [
        "",
        f"An exact reproducible command for the verifier's five-file focused batch surface is pinned as `{VERIFIER_FOCUSED_COMMAND}`. It is not represented as the verifier's literal invocation and was not rerun in this lane. This does not retroactively supply the integration report's missing manifests for its 157-passed or 298-passed claims.",
        "",
        "## Verifier omissions or limits",
        "",
    ]
    lines.extend(f"- {item}" for item in record["verifier_omissions_or_limits"])
    lines += [
        "",
        "## Boundaries",
        "",
        "No frozen scientific input is edited by this audit. Positive ancestry, frozen-diff, procedural-boundary and deterministic-scope checks are not hosted validation, rehearsals, snapshot retakes, red-ledger mutations or close progress. Static byte consistency is not substantive green validation.",
        "",
    ]
    return "\n".join(lines)


def write(root: Path) -> None:
    first = build(root)
    second = build(root)
    if render_json(first) != render_json(second) or render_md(first) != render_md(second):
        raise AuditError("two consecutive audit builds differ; not a fixed point")
    for rel, text in ((OUT_JSON, render_json(first)), (OUT_MD, render_md(first))):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def check(root: Path) -> list[str]:
    try:
        record = build(root)
    except AuditError as exc:
        return [str(exc)]
    problems = []
    for rel, text in ((OUT_JSON, render_json(record)), (OUT_MD, render_md(record))):
        if not (root / rel).exists():
            problems.append(f"{rel} is missing")
        elif (root / rel).read_text() != text:
            problems.append(f"{rel} is not what the generator writes")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write:
        write(root)
        print(f"w24-verifier-integration-audit: wrote {OUT_JSON} and {OUT_MD}")
        return 0
    problems = check(root)
    for problem in problems:
        print(f"w24-verifier-integration-audit: {problem}")
    if not problems:
        print("w24-verifier-integration-audit: current")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
