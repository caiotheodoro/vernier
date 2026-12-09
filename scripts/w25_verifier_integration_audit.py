"""Hostile audit of the wave-25 integration and its independent verifier.

The wave-25 verifier report is authoritative, but authority is not a blank cheque. This
packet pins that report and the integration report as inputs, recomputes what committed bytes
and git objects can recompute, and keeps classifications separate that are easy to blur:

- byte-complete wave-24 evidence accretion from validation-green evidence;
- a later strict red-ledger observation from the older dated CI-runs record;
- close-order readiness/procedure evidence from rehearsal execution;
- rejection of a conflicting lane representation from rejection of its observations;
- executable forward command reconstructions from evidence about historical invocations;
- environmental absence of typecheck evidence from type cleanliness; and
- offline fixed points from substantive validation.

    python3 scripts/w25_verifier_integration_audit.py --write   # rewrite the packet
    python3 scripts/w25_verifier_integration_audit.py --check   # committed packet is current

This is procedural audit evidence only. It runs no hosted validation, network observation,
archive-wave accretion, rehearsal, mutation fuzz, multi-clone reproduction, heavyweight model
job, typecheck or broad validation; it decides no owner, waiver, held-run, publication or close
question.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_deterministic_artifacts as deterministic  # noqa: E402
import close_chain  # noqa: E402
import evidence_archive  # noqa: E402
import focused_pytest_command_manifest as focused_manifest  # noqa: E402

INPUT = "docs/observations/w25-verifier-integration-audit/w25-verifier-input.json"
OVERLAP = "docs/observations/w25-verifier-integration-audit/rejected-lane-overlap.json"
LOG_MANIFEST = "docs/observations/w25-verifier-integration-audit/verifier-log-accretion.json"
LOG_DIR = "docs/observations/w25-verifier-integration-audit/verifier-logs"
OUT_JSON = "docs/observations/w25-verifier-integration-audit/audit.json"
OUT_MD = "docs/observations/w25-verifier-integration-audit/audit.md"
SCHEMA = "vernier.w25-verifier-integration-audit/1"
INPUT_SCHEMA = "vernier.w25-verifier-integration-audit-input/1"
OVERLAP_SCHEMA = "vernier.w25-rejected-lane-overlap-observation/1"
LOG_SCHEMA = "vernier.w25-verifier-log-accretion/1"
EXPECTED_SOURCE_SHA256 = "01d057edefdfe2d92dd39539ea9378a88ad85e0552e322b991a3919beb6e6c71"
EXPECTED_SOURCE_BYTES = 21351
EXPECTED_INTEGRATION_REPORT_SHA256 = "f55996ecc7e8036055f71304f480430935f0e49dc9db658666284f1d89b5cfff"
EXPECTED_INTEGRATION_REPORT_BYTES = 16310
AUDITED_HEAD = "b4f11d827b61c192adc3b5fddb030d969a6268ed"
BASE = "e4e4588b8c37f099ebd2997a7b29e67968bc5acc"
CONTENT_HEAD = "5bb533a1e6c07fd7989c8138c5f49911b746cf02"
EXPECTED_BLOCKING = {"B1", "B2"}
EXPECTED_NONBLOCKING = {"N1", "N2", "N3", "N4", "N5"}
EXPECTED_ACCEPTED_HEADS = (
    "7906d4cf7afa4b841c2326dcf03462b9e67e65c9",
    "39bcbc5bd2dd98da1b6a827f9ec09a29ffcff86d",
    "20ec376972bcc84fa7bdb5a83a9f1ff847f21e88",
    "6c674290a6cb04ef2e648abfc667c1bb8544b875",
    "92fecd7e9fa0bb78ec2ff220124dabfe87054e49",
    "e3e5208ea2fe79ae72e479df11ffa128ced922a7",
    "e237ba03060509d9f0d541050f1ea085d8db3d63",
    "334afba861576c075c28f6a1382c86b7d77a2257",
    "a6cf8803c6a9da504cdd21dfd5940e441fe3202e",
)
REJECTED_HEAD = "0dffb94f62c63ab809cf1daab8844ccc7126145c"
PRELEDGER_ARTIFACT = "f3ee70ce0c1d49cbae8e1fc2e10fee825e408fcc7a3170765e68d4268bfb2436"
FINAL_ARTIFACT_OUTCOME = "docs/observations/finalrun-48022881658-completion-ledger/validation-artifact-outcome.json"
W24_AUDIT = "docs/observations/w24-verifier-integration-audit/audit.json"
CHANGED_TEST_FILES = (
    "tests/test_clone_mirror_provenance.py",
    "tests/test_close_automation.py",
    "tests/test_close_chain.py",
    "tests/test_close_integration_checklist.py",
    "tests/test_close_restart.py",
    "tests/test_close_verifier_adversarial_audit.py",
    "tests/test_evidence_archive.py",
    "tests/test_evidence_archive_completeness.py",
    "tests/test_finalrun_48022881658_completion_ledger.py",
    "tests/test_focused_pytest_command_manifest.py",
    "tests/test_heldrun_rehearsal_execution_readiness.py",
    "tests/test_mirror_ref_repair.py",
    "tests/test_postdelete_execution_readiness.py",
    "tests/test_runbook_closeorder_conditional.py",
    "tests/test_validation_log_hosted_artifact.py",
    "tests/test_w23_verifier_integration_audit.py",
    "tests/test_w24_verifier_integration_audit.py",
)
FORWARD_BATCH_IDS = {"w25-verifier-changed-test-surface-forward", "w25-integration-composed-410-forward"}


class AuditError(RuntimeError):
    """The pinned input or a required committed artifact is absent or malformed."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_json(root: Path, rel: str) -> dict[str, Any]:
    path = root / rel
    if not path.is_file():
        raise AuditError(f"{rel} is missing")
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuditError(f"{rel} is not readable JSON: {exc}") from exc
    if not isinstance(loaded, dict):
        raise AuditError(f"{rel} is not a JSON object")
    return loaded


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)


def _git_text(root: Path, *args: str) -> str:
    done = _git(root, *args)
    if done.returncode != 0:
        raise AuditError(f"git {' '.join(args)} failed: {(done.stderr or done.stdout).strip()}")
    return done.stdout


def load_input(root: Path) -> dict[str, Any]:
    found = _load_json(root, INPUT)
    if found.get("schema") != INPUT_SCHEMA:
        raise AuditError(f"{INPUT}: schema is not {INPUT_SCHEMA}")
    return found


def input_problems(found: dict[str, Any]) -> list[str]:
    """Why a purported input is not the pinned wave-25 verifier/integration input."""
    problems: list[str] = []
    source = found.get("source") or {}
    if source.get("sha256") != EXPECTED_SOURCE_SHA256:
        problems.append("source.sha256 is not the pinned wave-25 verifier report digest")
    if source.get("bytes") != EXPECTED_SOURCE_BYTES:
        problems.append("source.bytes is not the pinned wave-25 verifier report byte count")
    integration = found.get("integration_report") or {}
    if integration.get("sha256") != EXPECTED_INTEGRATION_REPORT_SHA256:
        problems.append("integration_report.sha256 is not the pinned integration report digest")
    if integration.get("bytes") != EXPECTED_INTEGRATION_REPORT_BYTES:
        problems.append("integration_report.bytes is not the pinned integration report byte count")
    if found.get("audited_integration_head") != AUDITED_HEAD:
        problems.append("audited integration head is not b4f11d8's full hash")
    if found.get("base_commit") != BASE:
        problems.append("base commit is not the wave-24 integrated head")
    if found.get("verdict") != "needs-fix":
        problems.append("verdict is not needs-fix")
    if found.get("range_facts") != {"commits": 33, "merge_commits": 8, "files_changed": 95, "insertions": 12345, "deletions": 365}:
        problems.append("range facts are not the verifier's 33/8/95/12345/365 accounting")
    if {row.get("id") for row in found.get("blocking_findings") or []} != EXPECTED_BLOCKING:
        problems.append("blocking findings are not B1 and B2")
    if {row.get("id") for row in found.get("nonblocking_findings") or []} != EXPECTED_NONBLOCKING:
        problems.append("nonblocking findings are not N1 through N5")
    lanes = found.get("accepted_lane_heads") or []
    if len(lanes) != 9 or any(not re.fullmatch(r"[0-9a-f]{40}", str(row.get("head"))) for row in lanes):
        problems.append("accepted lane pins are not nine full commit hashes")
    elif tuple(str(row.get("head")) for row in lanes) != EXPECTED_ACCEPTED_HEADS:
        problems.append("accepted lane pins are not the verifier's nine named worker heads in report order")
    rejected = found.get("rejected_lane_heads") or []
    if len(rejected) != 1 or rejected[0].get("head") != REJECTED_HEAD:
        problems.append("the rejected lane pin is not the verifier's one named worker head")

    close = found.get("close_order_facts") or {}
    if close.get("next_required_phase") != "post-delete-rehearsal":
        problems.append("close-order facts do not name post-delete rehearsal next")
    if close.get("close_audit_open_item") != "B2:held-run-history-rehearsal-stale":
        problems.append("the close audit open item is not the held-run rehearsal staleness item")
    if close.get("close_chain") != {"phases": 25, "records": 17, "refused_orders": 27}:
        problems.append("close-chain facts are not 25 phases, 17 records and 27 refused orders")

    checks = found.get("independent_checks") or {}
    deterministic_input = checks.get("deterministic") or {}
    if deterministic_input.get("result") != "passed_at_final_head" or deterministic_input.get("generators") != 21:
        problems.append("the verifier's final-head deterministic result is not 21 generators passed")
    if deterministic_input.get("excluded_not_run") != ["h2-replay-S10k-U", "h2-replay-S10k-S", "dinov2-reextraction"]:
        problems.append("offline exclusions are not the two h2 replays and DINOv2 re-extraction")
    changed = checks.get("changed_test_surface") or {}
    if changed != {"files": 17, "passed": 377, "failed": 0, "seconds": 84.49}:
        problems.append("the verifier changed-test-surface result is not 17 files, 377 passed, zero failed in 84.49 seconds")
    red = checks.get("strict_red_ledger") or {}
    if (red.get("runs_read"), red.get("runs_on_history"), red.get("red_runs_kept"), red.get("unobserved_tail_commits")) != (436, 396, 331, 1):
        problems.append("strict red-ledger facts are not 436/396/331 with one unobserved tail commit")
    if checks.get("full_typecheck") != "environmentally unverified in both directions":
        problems.append("full typecheck is not carried as environmentally unverified in both directions")

    claims = found.get("integration_report_claims") or {}
    composed = claims.get("focused_composed_pytest") or {}
    if composed.get("passed") != 410 or composed.get("exact_selection_or_argv_recorded") is not False:
        problems.append("the 410-passed claim is not pinned as lacking exact selection/argv")
    scoped = claims.get("scoped_mypy_changed_control_surface") or {}
    if scoped.get("passed") is not True or scoped.get("exact_file_selection_recorded") is not False:
        problems.append("the integration scoped-mypy claim is not pinned as passing without an exact file selection")
    env = claims.get("full_typecheck_environmental_failure") or {}
    if env.get("missing_distributions") != ["aiohttp", "modal", "torch"] or env.get("exact_command_output_or_environment_manifest_recorded") is not False:
        problems.append("the environmental typecheck boundary is not pinned exactly")

    runs = found.get("wave25_worker_runs") or []
    if len(runs) != 10 or len({int(row.get("run_id") or 0) for row in runs}) != 10:
        problems.append("wave-25 worker run pins are not ten distinct rows")
    for row in runs:
        if row.get("conclusion") == "success":
            problems.append("a wave-25 worker run is typed green in the input")
        jobs = row.get("jobs") or {}
        if set(jobs) != {"history", "space", "validate"}:
            problems.append(f"run {row.get('run_id')} does not pin history/space/validate job outcomes")
    shape = found.get("rejection_shape") or {}
    if len(shape.get("verifier_reported_shared_files") or []) != 5:
        problems.append("the rejection shape does not pin the verifier's five shared close-order files")
    omissions = {row.get("id") for row in found.get("verifier_omissions_or_limits") or []}
    if omissions != {"W25-V1", "W25-V2", "W25-V3", "W25-V4", "W25-V5", "W25-V6"}:
        problems.append("verifier omissions/limits are not W25-V1 through W25-V6")
    return sorted(set(problems))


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
    lanes = []
    for lane in found["accepted_lane_heads"]:
        done = _git(root, "merge-base", "--is-ancestor", lane["head"], AUDITED_HEAD)
        lanes.append({**lane, "ancestor_of_audited_head": done.returncode == 0})
    changed_tests = sorted(
        line for line in _git_text(root, "diff", "--name-only", BASE, AUDITED_HEAD, "--", "tests/test_*.py").splitlines() if line
    )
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
        }
        == found["range_facts"],
        "accepted_lanes": lanes,
        "all_nine_accepted_heads_are_ancestors": all(row["ancestor_of_audited_head"] for row in lanes),
        "changed_test_files": changed_tests,
        "changed_test_files_match_verifier_surface_basis": tuple(changed_tests) == CHANGED_TEST_FILES,
        "rejected_head_nonancestry": "verifier-reported and integration-disclosed, but rejected-object absence in an integrated clone is not evidence and is not laundered into proof here",
        "rejected_object_dependence_avoided": True,
    }


def _red_rows(ledger: dict[str, Any]) -> dict[int, dict[str, Any]]:
    rows: dict[int, dict[str, Any]] = {}
    for row in ledger.get("red_runs") or []:
        try:
            rows[int(row["run_id"])] = row
        except (KeyError, TypeError, ValueError):
            continue
    return rows


def _job_map(row: dict[str, Any]) -> dict[str, str | None]:
    return {str(job.get("name")): job.get("conclusion") for job in row.get("jobs") or []}


def hosted_red_posture(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    ledger = _load_json(root, "docs/CI-RED-HISTORY.json")
    ci_runs = _load_json(root, "docs/CI-RUNS.json")
    red_rows = _red_rows(ledger)
    rows = []
    for expected in found["wave25_worker_runs"]:
        run_id = int(expected["run_id"])
        row = red_rows.get(run_id)
        jobs = _job_map(row or {})
        rows.append(
            {
                "run_id": run_id,
                "branch": expected["branch"],
                "head": expected["head"],
                "in_red_ledger": row is not None,
                "ledger_conclusion": (row or {}).get("conclusion"),
                "ledger_head": (row or {}).get("head_sha"),
                "job_conclusions": jobs,
                "faithfully_carried_red": bool(
                    row
                    and row.get("branch") == expected["branch"]
                    and row.get("head_sha") == expected["head"]
                    and row.get("conclusion") == expected["conclusion"]
                    and row.get("conclusion") != "success"
                    and jobs == expected["jobs"]
                ),
            }
        )
    latest = (ledger.get("observations") or [{}])[-1]
    remote_rows = []
    for head in ((ci_runs.get("remote_heads") or {}).get("heads") or []):
        for run in head.get("runs_for_head") or []:
            if run.get("id") in {int(row["run_id"]) for row in found["wave25_worker_runs"]}:
                remote_rows.append(
                    {
                        "run_id": run.get("id"),
                        "branch": head.get("branch"),
                        "status": run.get("status"),
                        "conclusion": run.get("conclusion"),
                    }
                )
    superseded = []
    completion_rows = []
    by_id = {int(row["run_id"]): row for row in rows}
    for row in remote_rows:
        ledger_row = by_id.get(int(row["run_id"]))
        if ledger_row and (row.get("status") != "completed" or row.get("conclusion") != ledger_row["ledger_conclusion"]):
            superseded.append({**row, "later_red_ledger_conclusion": ledger_row["ledger_conclusion"]})
        if ledger_row:
            completion_rows.append(
                {
                    **row,
                    "ledger_conclusion": ledger_row["ledger_conclusion"],
                    "completed_consistent_with_ledger": bool(
                        row.get("status") == "completed" and row.get("conclusion") == ledger_row["ledger_conclusion"]
                    ),
                }
            )
    absent_from_dated = sorted(int(row["run_id"]) for row in rows if int(row["run_id"]) not in {int(r["run_id"]) for r in remote_rows})
    if superseded:
        skew_note = "two in-progress rows in the older dated CI-runs record are horizon skew superseded by that ledger, not contradictory current status and not close-order run-record completion"
    else:
        skew_note = (
            "the in-progress horizon skew the verifier saw in the older dated CI-runs record has since been resolved by accretion: the record now carries the worker runs as completed with the same failure/cancelled conclusions as the strict ledger, which is evidence accretion rather than horizon skew, not contradictory current status and not close-order run-record completion"
        )
    observations = ledger.get("observations") or []
    horizon = next(
        (
            row
            for row in observations
            if row.get("observed_at") == "2026-12-08T11:25:04Z" and row.get("taken_at_commit") == CONTENT_HEAD
        ),
        None,
    )
    horizon_index = observations.index(horizon) if horizon in observations else -1
    post_horizon = observations[horizon_index + 1 :] if horizon_index >= 0 else []
    post_horizon_added = sorted({int(run) for row in post_horizon for run in (row.get("red_runs_added") or [])})
    post_horizon_conclusions = {run: (red_rows.get(run) or {}).get("conclusion") for run in post_horizon_added}
    horizon_preserved = bool(
        horizon
        and (horizon.get("listing") or {}).get("runs_read") == 436
        and horizon.get("runs_on_this_history") == 396
        and horizon.get("unfinished") == []
    )
    horizon_advanced = bool(post_horizon)
    additions_all_red = bool(post_horizon_added) and all(
        conclusion in {"failure", "cancelled", "timed_out", "action_required", "startup_failure"}
        for conclusion in post_horizon_conclusions.values()
    )
    if horizon_advanced:
        horizon_note = (
            "; the strict-ledger horizon has since lawfully advanced by red-only accretion (runs "
            + ", ".join(str(run) for run in post_horizon_added)
            + " added with non-green conclusions), which is further red evidence preserved rather than a contradiction of the verifier horizon"
        )
    else:
        horizon_note = "; the verifier-horizon observation is still the latest strict-ledger observation"
    return {
        "runs": rows,
        "all_ten_worker_runs_in_red_ledger": all(row["in_red_ledger"] for row in rows),
        "all_ten_worker_runs_faithfully_red": all(row["faithfully_carried_red"] for row in rows),
        "any_worker_run_green": any(row["ledger_conclusion"] == "success" for row in rows),
        "latest_observation": {
            "observed_at": latest.get("observed_at"),
            "taken_at_commit": latest.get("taken_at_commit"),
            "runs_read": ((latest.get("listing") or {}).get("runs_read")),
            "runs_on_this_history": latest.get("runs_on_this_history"),
            "red_runs_added": latest.get("red_runs_added"),
            "unfinished": latest.get("unfinished"),
        },
        "matches_verifier_strict_red_facts": horizon_preserved,
        "verifier_horizon_observation_preserved_in_ledger": horizon_preserved,
        "strict_red_horizon_advanced_since_verifier": horizon_advanced,
        "post_horizon_added_run_ids": post_horizon_added,
        "post_horizon_additions_all_red": additions_all_red if post_horizon_added else True,
        "ci_runs_record_observed_at": ci_runs.get("observed_at"),
        "dated_ci_record_rows_superseded_by_later_red_ledger": sorted(superseded, key=lambda row: int(row["run_id"])),
        "dated_ci_record_wave25_completion_rows": sorted(completion_rows, key=lambda row: int(row["run_id"])),
        "dated_ci_record_wave25_rows_present": len(completion_rows),
        "dated_ci_record_wave25_rows_completed_consistent_with_ledger": bool(completion_rows) and all(
            row["completed_consistent_with_ledger"] for row in completion_rows
        ),
        "wave25_worker_runs_absent_from_dated_record": absent_from_dated,
        "integrated_final_head_run_present_in_ledger": any(row.get("head_sha") == AUDITED_HEAD for row in red_rows.values()),
        "classification": "all ten named wave-25 worker validations are red or cancelled in the later strict ledger, so none is hosted-green evidence; "
        + skew_note
        + horizon_note,
    }


def evidence_accretion_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    artifact_path = root / "docs/archive/objects" / f"{PRELEDGER_ARTIFACT}.zip"
    artifact_bytes = artifact_path.read_bytes() if artifact_path.is_file() else b""
    outcome = _load_json(root, FINAL_ARTIFACT_OUTCOME)
    w24_audit = _load_json(root, W24_AUDIT)
    manifest = evidence_archive.load_manifest(root)
    citation_rows = evidence_archive.citation_coverage(root, manifest, 24)
    neither = [row for row in citation_rows if row.get("state") == "neither"]
    scratch = [row for row in citation_rows if row.get("cited_as")]
    verifier_object = root / "docs/archive/objects" / f"{found['source']['sha256']}.md"
    integration_object = root / "docs/archive/objects" / f"{found['integration_report']['sha256']}.md"
    wave25_citations = evidence_archive.citation_coverage(root, manifest, 25)
    wave25_neither = [row for row in wave25_citations if row.get("state") == "neither"]
    complete = bool(
        artifact_path.is_file()
        and _sha256(artifact_bytes) == PRELEDGER_ARTIFACT
        and outcome.get("outcome") == "refused-rule15"
        and w24_audit.get("wave24_red_evidence_accretion", {}).get("complete_under_archive_rules") is True
        and not neither
    )
    wave25_reports_archived = integration_object.is_file() and verifier_object.is_file()
    wave25_posture = (
        "wave-25 canonical report accretion is present as record completeness, not validation"
        if wave25_reports_archived
        else "wave-25 report/log accretion is future close debt rather than a wave-25 integration defect"
    )
    return {
        "preledger_artifact_object_present": artifact_path.is_file(),
        "preledger_artifact_digest_equals_filename": bool(artifact_bytes) and _sha256(artifact_bytes) == PRELEDGER_ARTIFACT,
        "final_run_artifact_outcome": outcome.get("outcome"),
        "final_run_noncanonical_log_not_archived": outcome.get("archive_object") is None,
        "w24_machine_audit_complete_under_archive_rules": w24_audit.get("wave24_red_evidence_accretion", {}).get("complete_under_archive_rules"),
        "wave24_citation_rows": len(scratch),
        "wave24_citations_neither_held_nor_declared_not_held": len(neither),
        "wave24_validate_log_artifact_backings": len((scratch[0].get("artifact_objects") if scratch else []) or []),
        "wave25_integration_report_archived": integration_object.is_file(),
        "wave25_verifier_report_archived": verifier_object.is_file(),
        "wave25_report_objects_accreted_since_audit": integration_object.is_file() and verifier_object.is_file(),
        "wave25_report_object_digests_equal_filenames": bool(
            integration_object.is_file()
            and verifier_object.is_file()
            and _sha256(integration_object.read_bytes()) == found["integration_report"]["sha256"]
            and _sha256(verifier_object.read_bytes()) == found["source"]["sha256"]
        ),
        "wave25_validate_log_citations_neither_held_nor_declared_not_held": len(wave25_neither),
        "wave25_canonical_archive_closure_still_open": bool(wave25_neither),
        "wave25_report_accretion_due_now": not (integration_object.is_file() and verifier_object.is_file()),
        "complete_enough_for_wave24_accounting": complete,
        "classification": "wave-24 accretion is sufficient under the archive's rules because the served pre-ledger zip is byte-exact, the final noncanonical log is refused rather than laundered, and wave-24 citations resolve; it remains internal evidence accounting, not green validation"
        + (
            "; the wave-25 integration and verifier report objects have since been accreted into the archive byte-for-byte, while canonical wave-25 closure stays open because validate-log citations are neither held nor declared not held — record completeness, not validation; remaining close debt, not a wave-25 integration defect"
            if integration_object.is_file() and verifier_object.is_file()
            else "; wave-25 report/log accretion is future close debt rather than a wave-25 integration defect"
        ),
    }


def close_order_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    positions = {phase.key: index for index, phase in enumerate(close_chain.ORDER, 1)}
    held = next((phase for phase in close_chain.ORDER if phase.key == "held-run-history-rehearsal"), None)
    postdelete = _load_json(root, "docs/POSTDELETE-EXECUTION-READINESS.json")
    heldreadiness = _load_json(root, "docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.json")
    close_audit = _load_json(root, "docs/observations/close-verifier-adversarial-audit/audit.json")
    pure_violations = close_chain.violations(close_chain.ORDER)
    push_errors = close_chain.push_gate_table_errors()
    upstream = tuple(str(key) for key in (held.requires if held else ()))
    upstream_positions = {key: positions.get(key) for key in upstream}
    horizon_item = str(found["close_order_facts"]["close_audit_open_item"])
    open_now = list(close_audit.get("open_items") or [])
    accreted_items = [item for item in open_now if item != horizon_item]
    horizon_item_still_open = horizon_item in open_now
    if horizon_item_still_open and accreted_items:
        accretion_note = (
            "; the close audit now also carries "
            + ", ".join(accreted_items)
            + " in addition to the verifier-horizon item — debt visibility accreted since the horizon, not a contradiction of the verifier's close facts and not rehearsal execution"
        )
    elif horizon_item_still_open:
        accretion_note = "; the close audit's open items are unchanged since the verifier horizon"
    elif open_now:
        accretion_note = (
            "; the verifier-horizon item is no longer open, while the close audit now carries "
            + ", ".join(open_now)
            + " — later close-debt movement, not a contradiction of the verifier's historical close facts and not rehearsal execution by this audit"
        )
    else:
        accretion_note = "; the verifier-horizon item is no longer open and the close audit currently carries no open items — later repair progress, not a contradiction of the verifier's historical close facts and not rehearsal execution by this audit"
    return {
        "positions": {key: positions.get(key) for key in ("post-delete-rehearsal", "runbook-rehearsal", "waiver-owner-package", "held-run-history-rehearsal", "close-verifier-adversarial-audit", "owner-decision-dossier", "ci-runs-record", "ci-red-ledger")},
        "pure_order_violations": pure_violations,
        "push_gate_table_errors": push_errors,
        "held_run_requires": list(upstream),
        "held_run_after_every_declared_upstream": bool(held and all((positions.get(key) or 99) < positions["held-run-history-rehearsal"] for key in upstream)),
        "held_run_before_pre_push_audit": positions.get("held-run-history-rehearsal", 99) < positions.get("close-verifier-adversarial-audit", 0),
        "owner_dossier_retaken_with_rehearsal": bool(held and "owner-decision-dossier" in held.retakes),
        "owner_dossier_also_has_post_snapshot_phase": positions.get("owner-decision-dossier") == 13,
        "close_audit_open_items": close_audit.get("open_items"),
        "close_audit_open_item_at_verifier_horizon": horizon_item,
        "close_audit_horizon_item_still_open": horizon_item_still_open,
        "close_audit_items_accreted_since_horizon": accreted_items,
        "input_next_required_phase": found["close_order_facts"]["next_required_phase"],
        "postdelete_no_execution_boundary_present": any("does not execute the heavyweight rehearsals itself" in str(row) for row in postdelete.get("non_claims") or []),
        "heldrun_no_retake_claim_boundary_present": any("not evidence that the rehearsal has been retaken" in str(row) for row in heldreadiness.get("non_claims") or []),
        "rehearsal_executed_by_this_audit": False,
        "matches_verifier_close_facts": not pure_violations and not push_errors,
        "classification": "the accepted order is dependency-correct as a pure model: the held-run retake is after all three upstream waiver/owner records and before the audit that reads it, while the owner dossier is deliberately rebound once with the rehearsal and again after dated snapshots; this procedural evidence does not execute the stale rehearsal or advance close execution"
        + accretion_note,
    }


def rejection_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    overlap = _load_json(root, OVERLAP)
    decisions = (root / "docs/DECISIONS.md").read_text(encoding="utf-8")
    entry_start = decisions.find("## D323")
    entry = decisions[entry_start:] if entry_start >= 0 else ""
    reported = set(found["rejection_shape"]["verifier_reported_shared_files"])
    overlap_files = set(overlap.get("overlap_files") or [])
    integration_changed = set(_git_text(root, "diff", "--name-only", BASE, AUDITED_HEAD).splitlines())
    disclosure_phrases = (
        "conflicting duplicate implementation",
        "representation/ordering choice",
        "not a claim that its observations are false",
        "remains available in git history",
    )
    return {
        "overlap_observation_schema_correct": overlap.get("schema") == OVERLAP_SCHEMA,
        "overlap_observation_heads_correct": (overlap.get("rejected_lane") or {}).get("head") == REJECTED_HEAD
        and (overlap.get("accepted_lane") or {}).get("head") == "e237ba03060509d9f0d541050f1ea085d8db3d63",
        "overlap_count": overlap.get("overlap_count"),
        "overlap_files": sorted(overlap_files),
        "verifier_reported_shared_files_are_in_observed_overlap": reported <= overlap_files,
        "all_reported_shared_files_changed_in_integration_range": reported <= integration_changed,
        "accepted_and_rejected_keys_differ": overlap.get("same_logical_slot_evidence", {}).get("accepted_phase_key") != overlap.get("same_logical_slot_evidence", {}).get("rejected_phase_key"),
        "both_insert_in_same_slot_recorded": overlap.get("same_logical_slot_evidence", {}).get("both_insert_between") == "waiver-owner-package and close-verifier-adversarial-audit",
        "d323_disclosure_phrases_present": all(phrase in entry for phrase in disclosure_phrases),
        "rejection_is_not_observation_falsification": "not a claim that its observations are false" in entry,
        "rejected_object_fixedpoint_dependence": "none: the overlap file is a committed lane observation; absence of the rejected object in a later integrated clone is never treated as proof",
        "classification": "the rejection is adequately evidenced as a conflicting representation of one logical close-order slot: both exact worker diffs touched the verifier-named files and inserted incompatible keys in the same position; rejection remains an ordering choice and says nothing false about the rejected lane's observations",
    }


def verifier_log_accretion_surface(root: Path) -> dict[str, Any]:
    manifest = _load_json(root, LOG_MANIFEST)
    rows = manifest.get("files") or manifest.get("logs") or []
    checked: list[dict[str, Any]] = []
    for row in rows:
        rel = str(row.get("file"))
        path = root / LOG_DIR / rel
        data = path.read_bytes() if path.is_file() else b""
        checked.append(
            {
                "file": rel,
                "present": path.is_file(),
                "bytes": len(data) if data else row.get("bytes"),
                "sha256": _sha256(data) if data else None,
                "trailing_whitespace_lines": sum(1 for line in data.splitlines() if line.endswith((b" ", b"\t"))),
                "matches_manifest": bool(data) and len(data) == row.get("bytes") and _sha256(data) == row.get("sha256"),
            }
        )
    names = {row["file"] for row in checked}
    return {
        "schema_correct": manifest.get("schema") == LOG_SCHEMA,
        "source_directory": manifest.get("source_directory"),
        "file_count": len(checked),
        "total_bytes": sum(int(row.get("bytes") or 0) for row in checked),
        "all_files_present_byte_exact": bool(checked) and all(row["matches_manifest"] for row in checked),
        "byte_exact_trailing_whitespace_lines": sum(int(row["trailing_whitespace_lines"]) for row in checked),
        "has_composed_pytest_log": "composed-pytest.log" in names,
        "has_environment_noise_and_passing_deterministic_logs": {"deterministic.log", "deterministic2.log"} <= names,
        "canonical_evidence_archive_closure": False,
        "classification": "the volatile verifier check logs are now preserved byte-for-byte as lane evidence, including the 377-passed log and both deterministic logs; this is noncanonical accretion for audit provenance; its exact trailing whitespace is preserved rather than cleaned, and it is not evidence-archive closure of wave 25 and not validation-green evidence",
    }


def command_manifest_surface(root: Path) -> dict[str, Any]:
    record = focused_manifest.build(root)
    batches = {str(row["id"]): row for row in record.get("batches") or []}
    forward = {key: batches.get(key) for key in sorted(FORWARD_BATCH_IDS)}
    file_sets = {key: sorted(str(item["path"]) for item in (row or {}).get("test_files") or []) for key, row in forward.items()}
    unreconstructed = sorted(int(row["claimed_passed"]) for row in record.get("unreconstructed_historical_claims") or [])
    return {
        "manifest_schema": record.get("schema"),
        "required_forward_batches_present": all(row is not None for row in forward.values()),
        "verifier_surface_file_count": len(file_sets.get("w25-verifier-changed-test-surface-forward", [])),
        "composed_forward_file_count": len(file_sets.get("w25-integration-composed-410-forward", [])),
        "verifier_surface_files_match_changed_test_files": tuple(file_sets.get("w25-verifier-changed-test-surface-forward", [])) == CHANGED_TEST_FILES,
        "composed_forward_is_changed_surface_plus_export": file_sets.get("w25-integration-composed-410-forward") == sorted([*CHANGED_TEST_FILES, "tests/test_export_space_data.py"]),
        "forward_batches_carry_no_historical_result": all((row or {}).get("result_observation") is None for row in forward.values()),
        "forward_batches_refuse_historical_overclaim": all("not the historical" in str((row or {}).get("selection_provenance")) for row in forward.values()),
        "unreconstructed_historical_totals": unreconstructed,
        "410_remains_unreconstructed_historical_claim": 410 in unreconstructed,
        "classification": "N1 is corrected only as far as honesty permits: exact forward executable surfaces are pinned, while the historical 410/377 invocations remain unreconstructed rather than being invented after the fact.",
    }


def environment_typecheck_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
    makefile = (root / "Makefile").read_text(encoding="utf-8")
    scoped_files = list((found.get("independent_checks") or {}).get("scoped_mypy_files") or [])
    claims = found["integration_report_claims"]
    return {
        "mypy_strict_declared": bool(re.search(r"(?ms)^\[tool\.mypy\].*?^strict = true$", pyproject)),
        "make_typecheck_covers_src_tests_scripts_cloud": "python3 -m mypy src/vernier tests scripts cloud" in makefile,
        "verifier_scoped_files": scoped_files,
        "verifier_scoped_files_exist": all((root / rel).is_file() for rel in scoped_files),
        "verifier_full_typecheck_boundary": found["independent_checks"]["full_typecheck"],
        "integration_full_typecheck_missing_distributions": claims["full_typecheck_environmental_failure"]["missing_distributions"],
        "integration_typecheck_output_or_environment_manifest_pinned": claims["full_typecheck_environmental_failure"]["exact_command_output_or_environment_manifest_recorded"],
        "integration_scoped_mypy_file_selection_pinned": claims["scoped_mypy_changed_control_surface"]["exact_file_selection_recorded"],
        "repository_wide_typecheck_rerun_by_this_audit": False,
        "classification": "Full strict typecheck remains non-evidence in both directions; the integration's environmental explanation and scoped pass are plausible but its exact output/environment and scoped file selection are not machine-pinned, while the verifier's narrower four-file scope is explicit and is not broad type cleanliness",
    }


def offline_scope_surface(found: dict[str, Any]) -> dict[str, Any]:
    non_slow_generators = [generator.name for generator in deterministic.GENERATORS if not generator.slow]
    slow_generators = [generator.name for generator in deterministic.GENERATORS if generator.slow]
    non_slow_numeric = [check.name for check in deterministic.NUMERIC_CHECKS if not check.slow]
    slow_numeric = [check.name for check in deterministic.NUMERIC_CHECKS if check.slow]
    excluded = slow_generators + slow_numeric
    verifier = found["independent_checks"]["deterministic"]
    return {
        "non_slow_generator_count": len(non_slow_generators),
        "matches_verifier_generator_count": len(non_slow_generators) == verifier["generators"],
        "offline_numeric_checks": non_slow_numeric,
        "slow_or_network_checks_not_in_plain_gate": excluded,
        "matches_verifier_exclusions": excluded == verifier["excluded_not_run"],
        "final_head_pass_is_verifier_reported_not_rerun_here": verifier["result"] == "passed_at_final_head",
        "classification": "The deterministic pass is strong byte-provenance evidence over 21 non-slow generators plus the offline h6 replay, but it does not run either h2 raw-corpus replay or DINOv2 re-extraction; no fixed point may be cited as validation-green evidence",
    }


def frozen_surface(root: Path) -> dict[str, Any]:
    paths = [
        "docs/PRE-REGISTRATION.md",
        "docs/PREREG-V2.md",
        "docs/PREREG-V2.md.sha256",
        "docs/RUBRIC.md",
        "docs/FROZEN.sha256",
        "data/membership",
        "data/labels",
        "release/FROZEN-INPUTS.sha256",
    ]
    diff = _git_text(root, "diff", "--name-only", BASE, AUDITED_HEAD, "--", *paths)
    changed = [line for line in diff.splitlines() if line]
    whitespace = _git(root, "diff", "--check", BASE, AUDITED_HEAD)
    return {
        "paths_checked": paths,
        "includes_prereg_v2_sha256_verifier_omitted_from_enumeration": "docs/PREREG-V2.md.sha256" in paths,
        "changed_between_base_and_audited_head": changed,
        "frozen_inputs_unchanged_in_integration_range": changed == [],
        "diff_check_clean": whitespace.returncode == 0 and not whitespace.stdout,
        "what": "negative git controls over named frozen surfaces and whitespace, not a rerun of make check-frozen",
    }


def verifier_omissions_surface(found: dict[str, Any], commands: dict[str, Any], logs: dict[str, Any], frozen: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for row in found["verifier_omissions_or_limits"]:
        item = dict(row)
        if row["id"] == "W25-V1":
            item["current_correction"] = "forward commands pinned; historical invocation remains unreconstructed"
            item["corrected_or_bounded"] = bool(commands["required_forward_batches_present"] and commands["410_remains_unreconstructed_historical_claim"])
        elif row["id"] == "W25-V5":
            item["current_correction"] = "this audit's frozen diff explicitly includes docs/PREREG-V2.md.sha256"
            item["corrected_or_bounded"] = bool(frozen["includes_prereg_v2_sha256_verifier_omitted_from_enumeration"] and frozen["frozen_inputs_unchanged_in_integration_range"])
        elif row["id"] == "W25-V6":
            item["current_correction"] = "volatile verifier logs copied byte-for-byte noncanonically with digests"
            item["corrected_or_bounded"] = bool(logs["all_files_present_byte_exact"])
        else:
            item["current_correction"] = "disclosed boundary carried; no evidence invented"
            item["corrected_or_bounded"] = True
        rows.append(item)
    return rows


def build(root: Path) -> dict[str, Any]:
    found = load_input(root)
    problems = input_problems(found)
    if problems:
        raise AuditError("; ".join(problems))
    red = hosted_red_posture(root, found)
    commands = command_manifest_surface(root)
    logs = verifier_log_accretion_surface(root)
    frozen = frozen_surface(root)
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/w25_verifier_integration_audit.py --write",
        "decides": "nothing. This is procedural audit evidence; it decides no owner, waiver, held-run, publication or close question",
        "input": {
            "path": INPUT,
            "sha256": _sha256((root / INPUT).read_bytes()),
            "source_sha256": found["source"]["sha256"],
            "integration_report_sha256": found["integration_report"]["sha256"],
            "verdict": found["verdict"],
            "audited_integration_head": found["audited_integration_head"],
            "base_commit": found["base_commit"],
        },
        "integration_range": integration_range_surface(root, found),
        "hosted_red_validation_posture": red,
        "wave24_evidence_accretion_sufficiency": evidence_accretion_surface(root, found),
        "close_order_dependency_correctness": close_order_surface(root, found),
        "conflicting_lane_rejection": rejection_surface(root, found),
        "verifier_log_accretion": logs,
        "command_manifest_completeness": commands,
        "environment_typecheck_boundary": environment_typecheck_surface(root, found),
        "offline_fixedpoint_scope": offline_scope_surface(found),
        "frozen_inputs": frozen,
    }
    open_items = [
        "B1:no-green-exact-head-validation-exists-or-can-exist-for-the-integrated-lineage",
        "B2:close-execution-remains-stopped-before-post-delete-rehearsal-with-rehearsal-snapshot-debt",
        "W25-A1:wave24-archive-completeness-is-internal-evidence-accounting-not-validation-green",
        (
            "W25-A2:older-ci-runs-in-progress-rows-are-horizon-skew-not-current-green-or-close-record-completion"
            if record["hosted_red_validation_posture"]["dated_ci_record_rows_superseded_by_later_red_ledger"]
            else "W25-A2:dated-ci-runs-rows-are-now-completion-consistent-with-the-red-ledger-which-is-still-not-close-order-run-record-completion"
        ),
        "W25-A3:wave25-report-and-run-evidence-are-not-yet-canonically-archive-closed",
        "N1:wave25-410-and-verifier-377-historical-invocations-remain-unreconstructed-though-forward-commands-are-pinned",
        "N2:full-strict-typecheck-remains-environmentally-unverified-in-both-directions",
        "W25-A4:integration-scoped-mypy-file-selection-and-environmental-output-are-not-machine-pinned",
        "N3:offline-reproduction-excludes-h2-and-dinov2-heavyweight-scope",
        "N5:positive-static-fixed-points-are-not-validation-green-evidence",
    ]
    if not record["wave24_evidence_accretion_sufficiency"]["complete_enough_for_wave24_accounting"]:
        open_items.insert(2, "W25-B3-REGRESSION:wave24-red-evidence-accretion-no-longer-complete-under-archive-rules")
    if not record["hosted_red_validation_posture"]["all_ten_worker_runs_faithfully_red"]:
        open_items.insert(2, "W25-R1:wave25-worker-red-runs-not-faithfully-ledgered")
    record["open_items"] = open_items
    record["verifier_omissions_or_limits"] = verifier_omissions_surface(found, commands, logs, frozen)
    record["smallest_corrections_implemented_in_this_lane"] = {
        "implemented": [
            "preserved the verifier's volatile /tmp check logs byte-for-byte with a digest manifest as noncanonical lane evidence",
            "added explicit forward executable commands for the wave-25 changed-test surface and the minimum composed 410-consistent surface without attaching historical pass claims",
            "kept the 410-passed integration total with the older 157/298 totals as an unreconstructed historical claim instead of inventing its selection",
            "accorded the conflicting-lane rejection a committed exact-overlap provenance observation rather than relying on clone-local object absence",
            "included docs/PREREG-V2.md.sha256 in this audit's frozen negative-diff control",
        ],
        "not_attempted": [
            "hosted validation, network observation or archive-wave closure",
            "CI run-record or red-ledger mutation",
            "post-delete, runbook, held-run or multi-clone rehearsal",
            "full strict typecheck, make validate, mutation fuzz, torch/model work or broad validation",
            "merging or revalidating the rejected lane",
            "treating forward pytest commands as proof of the historical 410/377 invocations",
        ],
    }
    record["positive_evidence_boundaries"] = {
        "all_nine_accepted_lane_heads_are_ancestors": record["integration_range"]["all_nine_accepted_heads_are_ancestors"],
        "wave24_accretion_complete_under_archive_rules": record["wave24_evidence_accretion_sufficiency"]["complete_enough_for_wave24_accounting"],
        "all_ten_wave25_worker_runs_red_or_cancelled": record["hosted_red_validation_posture"]["all_ten_worker_runs_faithfully_red"],
        "frozen_inputs_unchanged_in_integration_range": frozen["frozen_inputs_unchanged_in_integration_range"],
        "these_are_not_hosted_validation_green": True,
    }
    return record


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def _yesno(value: bool) -> str:
    return "yes" if value else "no"


def render_md(record: dict[str, Any]) -> str:
    rng = record["integration_range"]
    red = record["hosted_red_validation_posture"]
    accretion = record["wave24_evidence_accretion_sufficiency"]
    close = record["close_order_dependency_correctness"]
    rejection = record["conflicting_lane_rejection"]
    logs = record["verifier_log_accretion"]
    commands = record["command_manifest_completeness"]
    environment = record["environment_typecheck_boundary"]
    offline = record["offline_fixedpoint_scope"]
    wave25_archive_line = (
        "Wave-25 canonical report accretion is present as record completeness, not validation"
        if accretion["wave25_integration_report_archived"] and accretion["wave25_verifier_report_archived"]
        else "Wave-25 canonical archive closure remains future debt"
    )
    lines = [
        "# Wave-25 integration/verifier hostile audit",
        "",
        "Generated by `python3 scripts/w25_verifier_integration_audit.py --write`; do not edit. This packet decides no owner question, closes no wave and is not validation-green evidence.",
        "",
        "## Integration range and lane accounting",
        "",
        f"The audited range recomputes as {rng['commit_count']} commits, {rng['merge_commit_count']} merges, {rng['files_changed']} files, {rng['insertions']} insertions and {rng['deletions']} deletions. All nine accepted exact worker heads are ancestors: **{_yesno(rng['all_nine_accepted_heads_are_ancestors'])}**. The seventeen-file changed-test surface is independently derived from the diff: **{_yesno(rng['changed_test_files_match_verifier_surface_basis'])}**. Rejected-object absence in an integrated clone is not evidence and is not used as proof.",
        "",
        "## Red hosted validation posture",
        "",
        f"All ten named wave-25 worker runs are faithfully carried in the red ledger as failure/cancelled rows: **{_yesno(red['all_ten_worker_runs_faithfully_red'])}**; none is green. The verifier-horizon strict-ledger observation is still preserved in the append-only ledger: **{_yesno(red['verifier_horizon_observation_preserved_in_ledger'])}**. The horizon has since advanced by red-only accretion: **{_yesno(red['strict_red_horizon_advanced_since_verifier'] and red['post_horizon_additions_all_red'])}** (added runs: {', '.join(str(run) for run in red['post_horizon_added_run_ids']) or 'none'}).",
        "",
    ]
    superseded = red["dated_ci_record_rows_superseded_by_later_red_ledger"]
    if superseded:
        lines.append("The older dated CI-runs record still has point-in-time rows superseded by the later red ledger; this is horizon skew, not a current contradiction or close-order completion:")
        lines.extend(f"- run `{row['run_id']}` on `{row['branch']}`: dated record `{row['status']}`, later ledger `{row['later_red_ledger_conclusion']}`" for row in superseded)
    else:
        lines.append(
            f"No in-progress wave-25 worker rows remain in the dated CI-runs record for the named runs: the horizon skew the verifier saw is resolved by accretion, with {red['dated_ci_record_wave25_rows_present']} dated rows now completed consistently with the ledger **{_yesno(red['dated_ci_record_wave25_rows_completed_consistent_with_ledger'])}** (absent from the dated record: {', '.join(str(run) for run in red['wave25_worker_runs_absent_from_dated_record']) or 'none'})."
        )
    lines += [
        "",
        "## Evidence accretion sufficiency",
        "",
        f"The wave-24 pre-ledger artifact is byte-identical to its content-addressed name: **{_yesno(accretion['preledger_artifact_digest_equals_filename'])}**. The final run's noncanonical log remains outside the archive under `{accretion['final_run_artifact_outcome']}`. Wave-24 citations neither held nor declared absent: **{accretion['wave24_citations_neither_held_nor_declared_not_held']}**. This is sufficient internal evidence accounting, never green validation. Wave-25 report objects are now accreted byte-for-byte: integration report archived **{_yesno(accretion['wave25_integration_report_archived'])}**, verifier report archived **{_yesno(accretion['wave25_verifier_report_archived'])}**, digests equal their content-addressed filenames **{_yesno(accretion['wave25_report_object_digests_equal_filenames'])}**; canonical wave-25 closure remains open close debt because **{accretion['wave25_validate_log_citations_neither_held_nor_declared_not_held']}** validate-log citations are neither held nor declared not held.",
        "",
        "## Close-order dependency correctness",
        "",
        f"The pure close-order model has {len(close['pure_order_violations'])} violations and {len(close['push_gate_table_errors'])} push-table errors. The held-run rehearsal is after every declared upstream record **{_yesno(close['held_run_after_every_declared_upstream'])}** and before the pre-push audit **{_yesno(close['held_run_before_pre_push_audit'])}**. The owner dossier is rebound with the rehearsal and again after snapshots; no rehearsal is executed or claimed by this audit. The verifier-horizon close-audit item `{close['close_audit_open_item_at_verifier_horizon']}` {'remains open' if close['close_audit_horizon_item_still_open'] else 'is no longer open'}; items accreted since the horizon: {', '.join(close['close_audit_items_accreted_since_horizon']) or 'none'}.",
        "",
        "## Conflicting lane rejection",
        "",
        f"The committed exact-overlap observation records {rejection['overlap_count']} files touched by both the accepted and rejected lane. The verifier's five named shared files are inside that overlap: **{_yesno(rejection['verifier_reported_shared_files_are_in_observed_overlap'])}**. The two implementations use different keys in the same slot: **{_yesno(rejection['accepted_and_rejected_keys_differ'] and rejection['both_insert_in_same_slot_recorded'])}**. D323 discloses the rejection as a representation/ordering choice, not observation falsification: **{_yesno(rejection['d323_disclosure_phrases_present'])}**.",
        "",
        "## Command-manifest completeness",
        "",
        commands["classification"] + f" The forward verifier-surface command has {commands['verifier_surface_file_count']} files; the forward composed-surface command has {commands['composed_forward_file_count']} files; neither attaches a historical result. Unreconstructed historical totals now visible: {', '.join(str(row) for row in commands['unreconstructed_historical_totals'])}.",
        "",
        "## Environment, typecheck and offline fixed points",
        "",
        environment["classification"],
        "",
        offline["classification"],
        "",
        "## Verifier-log accretion",
        "",
        f"The lane preserves {logs['file_count']} verifier check logs byte-for-byte ({logs['total_bytes']} bytes), all digest-current: **{_yesno(logs['all_files_present_byte_exact'])}**. This is noncanonical provenance accretion, not evidence-archive closure and not validation evidence.",
        "",
        "## Open items",
        "",
    ]
    lines.extend(f"- `{item}`" for item in record["open_items"])
    lines += [
        "",
        "## Boundary",
        "",
        "Static byte consistency, exact ancestry, red-ledger accounting and generated fixed points are procedural evidence only. They are not substantive green validation, rehearsals, owner decisions, publication readiness or close completion. Negative results and environmental non-evidence remain visible rather than repaired into positive claims.",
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
        path.write_text(text, encoding="utf-8")


def check(root: Path) -> list[str]:
    try:
        record = build(root)
    except AuditError as exc:
        return [str(exc)]
    problems: list[str] = []
    for rel, text in ((OUT_JSON, render_json(record)), (OUT_MD, render_md(record))):
        path = root / rel
        if not path.exists():
            problems.append(f"{rel} is missing")
        elif path.read_text(encoding="utf-8") != text:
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
        try:
            write(root)
        except AuditError as exc:
            print(f"w25-verifier-integration-audit: REFUSING: {exc}", file=sys.stderr)
            return 1
        print(f"w25-verifier-integration-audit: wrote {OUT_JSON} and {OUT_MD}")
        return 0
    problems = check(root)
    for problem in problems:
        print(f"w25-verifier-integration-audit: {problem}")
    if not problems:
        print("w25-verifier-integration-audit: current")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
