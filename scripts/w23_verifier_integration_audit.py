"""Hostile audit of the wave-23 integration and its independent verifier.

The wave-23 verifier report is authoritative, but authority is not a blank cheque. This
packet pins that report as an input, recomputes what can be recomputed from committed bytes
and git objects, and separates three things the integration discussion easily blurred:

- exact-head hosted redness and the order in which red evidence may be recorded;
- procedural debt that is genuinely disclosed from control pins that were simply stale;
- environmental/provenance debt from facts the repository tree can settle.

    python3 scripts/w23_verifier_integration_audit.py --write   # rewrite the packet
    python3 scripts/w23_verifier_integration_audit.py --check   # committed packet is current

This is procedural audit evidence only. It does not rerun hosted validation, observe or
archive the wave-23 validation-log artifact, ledger a red run, retake a rehearsal, complete
the boundary adoption package, decide an owner question, publish anything or close a wave.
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

import check_registered_boundaries as boundary_gate  # noqa: E402
import focused_pytest_command_manifest as focused_manifest  # noqa: E402
import held_run_report_wording as held_wording  # noqa: E402
import mirror_ref_repair as mirror_repair  # noqa: E402

INPUT = "docs/observations/w23-verifier-integration-audit/w23-verifier-input.json"
OUT_JSON = "docs/observations/w23-verifier-integration-audit/audit.json"
OUT_MD = "docs/observations/w23-verifier-integration-audit/audit.md"
SCHEMA = "vernier.w23-verifier-integration-audit/1"
INPUT_SCHEMA = "vernier.w23-verifier-integration-audit-input/1"
EXPECTED_SOURCE_SHA256 = "a5a78bf21bb99793de740f7a859a8967e682a25bd5fe6543f604c450a780a901"
EXPECTED_SOURCE_BYTES = 27731
AUDITED_HEAD = "3c3e7ecb1538a81f4af8ff9ec9973c3f8dfd3312"
BASE = "186e405d145f3f3b142ad2335094414f607b0d23"
WAVE20_BASE = "8104946be5b91b0400ca157ff956a7d3e8ae935b"
W23_RUN = 47786159957
EXPECTED_CONTROL_IDS = {"C1", "C2", "C3", "C4"}
EXPECTED_BLOCKING = {"B1", "B2", "B3"}
EXPECTED_NONBLOCKING = {"N1", "N2", "N3", "N4", "N5"}
HELD_PIN = '"retain": (0, 4), "release": (1, 4), "withdraw": (0, 4)'
HELD_RETAIN_REFUSAL_PIN = 'assert wording.refusals(rehearsal)["retain"] == []'
HOSTED_LOG_COUNT = 42
HOSTED_LOG_COUNT_PIN = f"len(held) == len(expected_heads) == {HOSTED_LOG_COUNT}"
SURVIVORSHIP_PIN = "preserved wave-19, first wave-21, wave-22 and wave-23 records"
MIRROR_REPAIR_RECEIPT = "docs/observations/clone-mirror-hygiene/w25-wave23-wave24-exact-ref-repair.json"
INTEGRATED_REFS = (
    "refs/heads/hillclimb/w23-integrated-vernier",
    "refs/heads/hillclimb/w24-integrated-vernier",
)
EXPECTED_ACCEPTED_HEADS = (
    "6170f2b9f29d7e19f82ca99edd5d247a27e6d1ca",
    "8cb62d87fc9817b18724e0bd6ea89ee9bdefb270",
    "d2b571a977c618af11b9e9e5059ab8ca8d43c30d",
    "5a6a3bac2eb25d81fa5baa7d7547742500e83404",
    "ca2e142e3423b569358756fd2560a8e634983247",
    "1cf032ce0e45eeeef090ad95c33ec4057a0aade2",
    "c65775ed9007957fce0154ad7df3165b0fa48c9d",
    "8c259d816db05a2eb76e26dcc6f5d7688cf98569",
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
    """Why a purported verifier input is not the pinned wave-23 input this audit reads."""
    problems: list[str] = []
    source = found.get("source") or {}
    if source.get("sha256") != EXPECTED_SOURCE_SHA256:
        problems.append("source.sha256 is not the pinned verifier report digest")
    if source.get("bytes") != EXPECTED_SOURCE_BYTES:
        problems.append("source.bytes is not the pinned verifier report byte count")
    if found.get("audited_integration_head") != AUDITED_HEAD:
        problems.append("audited integration head is not 3c3e7ec's full hash")
    if found.get("base_commit") != BASE or found.get("wave20_base_commit") != WAVE20_BASE:
        problems.append("base commits are not the wave-22 integration and wave-20 bases")
    if found.get("verdict") != "needs-fix":
        problems.append("verdict is not needs-fix")
    if found.get("range_facts") != {"commits": 24, "merge_commits": 8, "files_changed": 86, "insertions": 7670, "deletions": 446}:
        problems.append("range facts are not the verifier's 24/8/86/7670/446 accounting")

    run = found.get("hosted_run") or {}
    summary = run.get("validate_summary") or {}
    if run.get("id") != W23_RUN or run.get("head") != AUDITED_HEAD:
        problems.append("hosted run is not 47786159957 at the audited exact head")
    if run.get("status") != "completed" or run.get("conclusion") != "failure":
        problems.append("hosted run is not carried as completed failure")
    if run.get("jobs") != {"history": "success", "space": "failure", "validate": "failure"}:
        problems.append("hosted job classification is not history success, space failure, validate failure")
    if summary != {"failed": 31, "passed": 4048, "skipped": 9, "seconds": 1868.0}:
        problems.append("validate summary is not 31 failed, 4048 passed, 9 skipped in 1868.0 seconds")

    groups = found.get("validate_failure_groups") or []
    if sum(int(group.get("count") or 0) for group in groups) != 31:
        problems.append("failure-group counts do not sum to 31")
    for group in groups:
        by_file = group.get("counts_by_file") or {}
        if sum(int(v) for v in by_file.values()) != int(group.get("count") or -1):
            problems.append(f"failure group {group.get('group')!r} does not equal its file counts")
        if set(by_file) != set(group.get("test_files") or []):
            problems.append(f"failure group {group.get('group')!r} file list and counts disagree")

    if {row.get("id") for row in found.get("blocking_findings") or []} != EXPECTED_BLOCKING:
        problems.append("blocking findings are not B1, B2 and B3")
    if {row.get("id") for row in found.get("nonblocking_findings") or []} != EXPECTED_NONBLOCKING:
        problems.append("nonblocking findings are not N1 through N5")
    if {row.get("id") for row in found.get("control_pin_findings") or []} != EXPECTED_CONTROL_IDS:
        problems.append("control-pin findings are not C1 through C4")
    lanes = found.get("accepted_lane_heads") or []
    if len(lanes) != 8 or any(not re.fullmatch(r"[0-9a-f]{40}", str(row.get("head"))) for row in lanes):
        problems.append("accepted lane pins are not eight full commit hashes")
    elif tuple(str(row.get("head")) for row in lanes) != EXPECTED_ACCEPTED_HEADS:
        problems.append("accepted lane pins are not the verifier's eight named worker heads in order")
    close = found.get("close_order_facts") or {}
    if close.get("next_required_phase") != "post-delete-rehearsal" or close.get("canonical_rehearsal_appended") != "D262":
        problems.append("close-order facts do not name post-delete rehearsal and D262")
    if close.get("next_free_decision_at_audited_head") != "D311":
        problems.append("the next free decision at the audited head is not D311")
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


def close_and_red_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    ci_runs = _load_json(root, "docs/CI-RUNS.json")
    red = _load_json(root, "docs/CI-RED-HISTORY.json")
    manifest = _load_json(root, "docs/archive/MANIFEST.json")
    entries = [e for e in manifest.get("objects") or [] if e.get("kind") == "hosted-validation-log-artifact"]
    archived_runs = {int((e.get("run") or {}).get("id") or 0) for e in entries}
    close_text = (root / "docs/CLOSE-CHAIN.md").read_text()
    positions = _close_order_positions(close_text)
    order_ok = positions.get("post-delete-rehearsal", 99) < positions.get("ci-runs-record", 99) < positions.get("ci-red-ledger", 99)

    decisions_text = _git_show(root, AUDITED_HEAD, "docs/DECISIONS.md").decode()
    decision_numbers = [int(number) for number in re.findall(r"^## D(\d+) —", decisions_text, flags=re.MULTILINE)]
    followup = _load_json_bytes(_git_show(root, AUDITED_HEAD, "docs/HISTORY-WAIVER-FOLLOWUP.json"), "docs/HISTORY-WAIVER-FOLLOWUP.json")
    appended: list[str] = []
    for step in followup.get("removal_rehearsal", {}).get("steps") or []:
        if step.get("step") == "docs/DECISIONS.md":
            appended = list((step.get("observed") or {}).get("appended") or [])
    max_decision = max(decision_numbers)
    next_free = f"D{max_decision + 1}"
    input_close = found["close_order_facts"]
    in_run_record = _mentions_run(ci_runs, W23_RUN)
    in_red_ledger = _mentions_run(red, W23_RUN)
    in_archive = W23_RUN in archived_runs
    owed = not (in_run_record and in_red_ledger and in_archive)
    if owed:
        ordering = "the wave-23 run's absence is owed red evidence, but not yet a ledger-order violation: ci-runs-record and ci-red-ledger are downstream of the incomplete post-delete rehearsal; ledgering it now would skip the encoded order"
    else:
        ordering = "the wave-23 run is now archived, recorded and ledgered as red evidence; that evidence accounting does not retake the incomplete post-delete rehearsal, make hosted validation green, or advance close execution"
    return {
        "run_id": W23_RUN,
        "input_completed_failure": found["hosted_run"]["status"] == "completed" and found["hosted_run"]["conclusion"] == "failure",
        "in_ci_runs": in_run_record,
        "in_red_ledger": in_red_ledger,
        "hosted_validation_log_in_evidence_archive": in_archive,
        "red_evidence_owed_when_record_phase_is_reached": owed,
        "close_order_positions": {key: positions.get(key) for key in ("post-delete-rehearsal", "ci-runs-record", "ci-red-ledger", "privacy-absence")},
        "close_order_positions_have_record_before_ledger": order_ok,
        "canonical_rehearsal_appended_at_audited_head": appended,
        "max_decision_at_audited_head": max_decision,
        "next_free_decision_at_audited_head": next_free,
        "canonical_rehearsal_is_not_of_audited_content": appended == [input_close["canonical_rehearsal_appended"]] and next_free == input_close["next_free_decision_at_audited_head"],
        "ordering_reading": ordering,
    }


def integration_range_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    count = int(_git_text(root, "rev-list", "--count", f"{BASE}..{AUDITED_HEAD}").strip())
    merges = int(_git_text(root, "rev-list", "--merges", "--count", f"{BASE}..{AUDITED_HEAD}").strip())
    rows = []
    for lane in found["accepted_lane_heads"]:
        done = _git(root, "merge-base", "--is-ancestor", lane["head"], AUDITED_HEAD)
        rows.append({**lane, "ancestor_of_audited_head": done.returncode == 0})
    decisions = _git_show(root, AUDITED_HEAD, "docs/DECISIONS.md").decode()
    reconciliation_terms = (
        "explicit reconciliation rather than by a redundant merge commit",
        "clone-provenance hardening",
        "rather than silently choosing one branch by accident",
    )
    return {
        "commit_count": count,
        "merge_commit_count": merges,
        "matches_input_range_facts": count == found["range_facts"]["commits"] and merges == found["range_facts"]["merge_commits"],
        "accepted_lanes": rows,
        "all_eight_accepted_heads_are_ancestors": all(row["ancestor_of_audited_head"] for row in rows),
        "reconciled_nonancestor_lane": found["reconciled_nonancestor_lane"]["branch"],
        "manual_reconciliation_disclosed_in_d310": all(term in decisions for term in reconciliation_terms),
        "what": "the first eight lane heads are checked as git ancestry; the ninth is checked as a disclosure/reconciliation surface because object absence in one clone is not evidence",
    }


def space_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    stats_hash = _sha256(_git_show(root, AUDITED_HEAD, "space/public/data/stats.json"))
    plan = _load_json_bytes(_git_show(root, AUDITED_HEAD, "docs/HF-PUBLISH-PLAN.json"), "docs/HF-PUBLISH-PLAN.json")
    planned = plan["targets"]["space"]["staged"]["data/stats.json"]["sha256"]
    checker = (root / "scripts/check_space_build.py").read_text()
    space_input = found["hosted_run"]["space_failure"]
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
        "classification": "publish-plan byte-pin drift after the Space build, not evidence of a TypeScript compile failure; the runner/plan toolchain difference is reported but is not the byte comparison",
    }


def validate_failure_surface(found: dict[str, Any], close_red: dict[str, Any]) -> dict[str, Any]:
    groups = found["validate_failure_groups"]
    committed = close_red["hosted_validation_log_in_evidence_archive"]
    classification = (
        "the hosted validate job is red exact-head evidence; its served artifact is now archived, so the verifier's detailed grouping is checkable against committed evidence bytes"
        if committed else
        "the hosted validate job is red exact-head evidence; until its served artifact is lawfully archived the verifier's detailed grouping is authoritative input, not independently reproducible repository bytes"
    )
    return {
        "summary": found["hosted_run"]["validate_summary"],
        "failure_group_count_sum": sum(group["count"] for group in groups),
        "failure_file_count_sum": sum(sum(group["counts_by_file"].values()) for group in groups),
        "groups": groups,
        "hosted_validation_log_committed": committed,
        "detailed_taxonomy_reproducible_from_committed_bytes": committed,
        "classification": classification,
    }


def _boundary_state(close_audit: dict[str, Any], w20_audit: dict[str, Any]) -> dict[str, Any]:
    registered = close_audit["registered_boundary"]
    provenance = registered["adoption_figures"]["provenance"]
    w20_boundary = w20_audit["registered_boundary_generated_provenance"]
    differing = sorted(key for key, relation in provenance["input_digest_relations"].items() if relation != "matches")
    return {
        "retake_incomplete": registered["retake_incomplete"],
        "input_digests_all_match": provenance["input_digests_all_match"],
        "input_digests_differing": differing,
        "baseline_same_corpus_in_order": registered["baseline_comparison"]["same_corpus_in_order"],
        "rules_1_22_same_corpus_in_order": registered["rules_1_22_comparison"]["same_corpus_in_order"],
        "close_audit_open_items": close_audit["open_items"],
        "w20_stale_gate_digest_artifacts": w20_boundary["artifacts_with_stale_gate_digest"],
    }


def boundary_surface(root: Path) -> dict[str, Any]:
    close_rel = "docs/observations/close-verifier-adversarial-audit/audit.json"
    w20_rel = "docs/observations/w20-integration-audit/audit.json"
    audited = _boundary_state(
        _load_json_bytes(_git_show(root, AUDITED_HEAD, close_rel), close_rel),
        _load_json_bytes(_git_show(root, AUDITED_HEAD, w20_rel), w20_rel),
    )
    current = _boundary_state(_load_json(root, close_rel), _load_json(root, w20_rel))
    if current["retake_incomplete"]:
        classification = "the registered-boundary adoption package retake remains incomplete procedural debt in the current tree"
    else:
        classification = "the audited wave-23 head's boundary retake was incomplete; the current integration tree carries the completed procedural retake, without making hosted validation green or close execution ready"
    return {
        **current,
        "at_audited_head": audited,
        "classification": classification,
    }


def negative_rehearsal_surface(root: Path) -> dict[str, Any]:
    rel22 = "docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.json"
    rel23 = "docs/observations/waiver-rehearsal/postdelete-failed-172c7976e291-20261207T080746Z.json"
    rows = []
    for wave, rel in (("wave-22", rel22), ("wave-23-retake", rel23)):
        record = _load_json_bytes(_git_show(root, AUDITED_HEAD, rel), rel)["removal_rehearsal"]
        failed_steps = [step["step"] for step in record["steps"] if not step["ok"]]
        validate = record["steps"][-1].get("observed") or {}
        rows.append({
            "wave": wave,
            "path": rel,
            "head_commit": record["head_commit"],
            "validate_ran": record["validate_ran"],
            "all_ok": record["all_ok"],
            "failed_steps": failed_steps,
            "failed_before_validate": [step for step in failed_steps if not step.startswith("make -k validate")],
            "pytest_summary": validate.get("pytest"),
            "targets_failed": validate.get("targets_failed"),
            "test_files_failed": validate.get("test_files_failed"),
            "reading": "completed negative rehearsal" if record["validate_ran"] and not record["all_ok"] else "not the completed-negative shape",
        })
    heavy = _load_json_bytes(_git_show(root, AUDITED_HEAD, "docs/HEAVYWEIGHT-ENVIRONMENT-CONTRACT.json"), "docs/HEAVYWEIGHT-ENVIRONMENT-CONTRACT.json")
    return {
        "records": rows,
        "wave22_environment_contract_decides": heavy["decides"],
        "wave22_prevalidation_failure_kinds": [row["kind"] for row in heavy["wave22_negative_rehearsal"]["prevalidation_failures"]],
        "environment_provisioning_is_not_success_evidence": "never validation evidence" in heavy["decides"] or "does not" in heavy["decides"],
        "classification": "both records are completed negative evidence; the wave-22 torch/typecheck rows are provisioning defects, while independent content/procedural failures and the wave-23 validation failures are not excused",
    }


def _names_run(test_source: str, run: int) -> bool:
    """The test names the run as a string key, in either quoting the formatter left it in."""
    return f'"{run}"' in test_source or f"'{run}'" in test_source


def control_pin_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    validation_test = (root / "tests/test_validation_log_hosted_artifact.py").read_text()
    registered_test = (root / "tests/test_registered_boundaries.py").read_text()
    held_test = (root / "tests/test_held_run_report_wording.py").read_text()
    negative_test = (root / "tests/test_postdelete_negative_evidence.py").read_text()

    manifest = _load_json(root, "docs/archive/MANIFEST.json")
    hosted_entries = [e for e in manifest.get("objects") or [] if e.get("kind") == "hosted-validation-log-artifact"]
    hosted_runs = {int((e.get("run") or {}).get("id") or 0) for e in hosted_entries}
    rehearsal = held_wording.load_rehearsal(root)
    counts = held_wording.refusal_counts(rehearsal)
    refusals = held_wording.refusals(rehearsal)
    zero_states = held_wording.zero_exit_states(rehearsal)
    waiver_rule = _load_json(root, "docs/WAIVER-RULE-DECISION.json")
    survivorship = waiver_rule["summary"]["survivorship"]

    states: dict[str, dict[str, Any]] = {
        "C1": {
            "archive_has_wave22_run": 47742503708 in hosted_runs,
            "archive_has_wave23_run": 47786159957 in hosted_runs,
            "archive_has_wave24_preledger_run": 48016553768 in hosted_runs,
            "archive_has_wave25_final_run": 48050750295 in hosted_runs,
            "archive_hosted_log_count": len(hosted_entries),
            "test_names_wave22_run": _names_run(validation_test, 47742503708),
            "test_names_wave23_run": _names_run(validation_test, 47786159957),
            "test_names_wave24_preledger_run": _names_run(validation_test, 48016553768),
            "test_names_wave25_final_run": _names_run(validation_test, 48050750295),
            "test_holds_the_archive_count": HOSTED_LOG_COUNT_PIN in validation_test,
            "corrected": {47742503708, 47786159957, 48016553768, 48050750295} <= hosted_runs
            and len(hosted_entries) == HOSTED_LOG_COUNT
            and all(_names_run(validation_test, run) for run in (47742503708, 47786159957, 48016553768, 48050750295))
            and HOSTED_LOG_COUNT_PIN in validation_test,
        },
        "C2": {
            "gate_admits_heavyweight_key": "heavyweight" in boundary_gate.DATED_BOOLEANS["docs/HEAVYWEIGHT-ENVIRONMENT-CONTRACT.json"],
            "test_admission_names_d304": '"heavyweight": "D304"' in registered_test,
            "corrected": "heavyweight" in boundary_gate.DATED_BOOLEANS["docs/HEAVYWEIGHT-ENVIRONMENT-CONTRACT.json"] and '"heavyweight": "D304"' in registered_test,
        },
        "C3": {
            "artifact_counts": {name: list(counts[name]) for name in sorted(counts)},
            "artifact_refusals": refusals,
            "retain_not_closed_zero_exit_count": len(zero_states["retain"]),
            "test_pin_updated": HELD_PIN in held_test and HELD_RETAIN_REFUSAL_PIN in held_test,
            "corrected": counts == {"retain": (0, 4), "release": (1, 4), "withdraw": (0, 4)} and refusals["retain"] == [] and len(zero_states["retain"]) == 3 and HELD_PIN in held_test and HELD_RETAIN_REFUSAL_PIN in held_test,
        },
        "C4": {
            "generated_survivorship_names_all_four_records": SURVIVORSHIP_PIN in survivorship,
            "test_pin_updated": SURVIVORSHIP_PIN in negative_test,
            "corrected": SURVIVORSHIP_PIN in survivorship and SURVIVORSHIP_PIN in negative_test,
        },
    }
    rows = []
    for finding in found["control_pin_findings"]:
        state = states[finding["id"]]
        rows.append({**finding, "baseline_status_at_audited_head": "open", "current_state": state, "current_status": "corrected-in-this-lane" if state["corrected"] else "open"})
    return {
        "rows": rows,
        "all_four_mechanical_pins_corrected": all(row["current_status"] == "corrected-in-this-lane" for row in rows),
        "what": "these rows compare the verifier's baseline findings with the current lane tree; correction of a stale pin is not close progress and does not make hosted validation green",
    }


def focused_pytest_manifest_surface(root: Path) -> dict[str, Any]:
    """Whether N1 is repaired forward without inventing the missing historical selections."""
    problems = focused_manifest.check(root)
    record: dict[str, Any] = {}
    if not problems:
        record = focused_manifest.build(root)
    batches = {row["id"]: row for row in record.get("batches", [])}
    wave24 = batches.get("w24-independent-verifier-repair-boundary", {})
    expected_files = [
        "tests/test_w23_verifier_integration_audit.py",
        "tests/test_validation_log_hosted_artifact.py",
        "tests/test_postdelete_negative_evidence.py",
        "tests/test_held_run_report_wording.py",
        "tests/test_boundary_adoption_package.py",
    ]
    command = wave24.get("command") or {}
    result = wave24.get("result_observation") or {}
    lane_batches = [row for row in record.get("batches", []) if str(row.get("id")).startswith("w25-")]
    original_lane_batches = [row for row in lane_batches if not str(row.get("id")).endswith("-forward")]
    forward_batches = [row for row in lane_batches if str(row.get("id")).endswith("-forward")]
    historical = record.get("unreconstructed_historical_claims") or []
    exact_wave24_command = command.get("argv") == ["python3.11", "-m", "pytest", "-q", *expected_files]
    historical_visible = sorted(row.get("claimed_passed") for row in historical) == [157, 298, 410] and all("exact test selection" in str(row.get("reason")) for row in historical)
    original_lane_batches_valid = len(original_lane_batches) == 4 and all(len(row.get("test_files") or []) == 1 and row.get("result_observation") is None for row in original_lane_batches)
    forward_batches_valid = len(forward_batches) == 2 and all(row.get("result_observation") is None for row in forward_batches)
    current = (
        not problems
        and exact_wave24_command
        and wave24.get("static_test_function_count") == 66
        and result.get("passed") == 66
        and result.get("passed_equals_static_test_function_count") is True
        and len(lane_batches) == 6
        and original_lane_batches_valid
        and forward_batches_valid
        and historical_visible
    )
    return {
        "generator_present": (root / "scripts/focused_pytest_command_manifest.py").is_file(),
        "input_present": (root / focused_manifest.INPUT).is_file(),
        "manifest_json_present": (root / focused_manifest.OUT_JSON).is_file(),
        "manifest_md_present": (root / focused_manifest.OUT_MD).is_file(),
        "check_problems": problems,
        "batch_ids": sorted(batches),
        "wave24_exact_command_is_executable_reconstruction": exact_wave24_command,
        "wave24_static_test_function_count": wave24.get("static_test_function_count"),
        "wave24_recorded_pass_count": result.get("passed"),
        "wave24_command_not_literal_verifier_shell_claim": "not a claim about the verifier's literal shell line" in str(result.get("command_provenance")),
        "lane_batches_are_single_file_commands_without_result_claims": len(lane_batches) == 4 and all(len(row.get("test_files") or []) == 1 and row.get("result_observation") is None for row in lane_batches),
        "original_w25_lane_batches_are_single_file_commands_without_result_claims": original_lane_batches_valid,
        "w25_forward_batches_are_executable_commands_without_result_claims": forward_batches_valid,
        "unreconstructed_historical_totals": sorted(row.get("claimed_passed") for row in historical),
        "unreconstructed_historical_totals_visible": historical_visible,
        "machine_generated_executable_manifests_current": current,
        "classification": (
            "N1 is repaired forward by generated executable command manifests; the 157/298/410-passed historical integration-report totals remain explicitly non-executable because their exact selections were never recorded"
            if current else
            "focused pytest command manifests are absent, stale or still permit an unexecutable historical claim to be silently reused"
        ),
    }


def mirror_and_fixedpoint_surface(root: Path) -> dict[str, Any]:
    script = (root / "scripts/w21_integration_audit.py").read_text()
    tests = (root / "tests/test_w21_integration_audit.py").read_text()
    clone_script = (root / "scripts/clone_mirror_provenance.py").read_text()
    clone_tests = (root / "tests/test_clone_mirror_provenance.py").read_text()
    repair_script_path = root / "scripts/mirror_ref_repair.py"
    repair_tests_path = root / "tests/test_mirror_ref_repair.py"
    repair_script = repair_script_path.read_text() if repair_script_path.exists() else ""
    repair_tests = repair_tests_path.read_text() if repair_tests_path.exists() else ""
    receipt_path = root / MIRROR_REPAIR_RECEIPT
    receipt: dict[str, Any] = {}
    receipt_problems = ["receipt missing"]
    if receipt_path.exists():
        receipt = _load_json(root, MIRROR_REPAIR_RECEIPT)
        receipt_problems = mirror_repair.receipt_problems(receipt)
    rows = receipt.get("refs") or {}
    expected_heads = {
        "refs/heads/hillclimb/w23-integrated-vernier": AUDITED_HEAD,
        "refs/heads/hillclimb/w24-integrated-vernier": "e4e4588b8c37f099ebd2997a7b29e67968bc5acc",
    }
    exact_rows_present = set(rows) == set(expected_heads)
    before_missing = exact_rows_present and all(rows[ref]["before"]["state"] == "missing_in_mirror" for ref in expected_heads)
    after_same_exact = exact_rows_present and all(
        rows[ref]["after"]["state"] == "same"
        and rows[ref]["after"]["mirror"] == expected_heads[ref]
        and rows[ref]["after"]["remote"] == expected_heads[ref]
        for ref in expected_heads
    )
    receipt_valid = (
        receipt_path.exists()
        and not receipt_problems
        and receipt.get("execute") is True
        and receipt.get("after_all_same") is True
        and before_missing
        and after_same_exact
        and all(rows[ref]["outcome"] in {"repaired_exact_ref", "already_same"} for ref in expected_heads)
        and (receipt.get("fetch") or {}).get("returncode") == 0
    )
    strict_self_contained_control = "--require-self-contained" in clone_script and "shared_object_alternates_refused" in clone_script and "shared_object_alternates_refused" in clone_tests
    malformed_alternates_control = "object_alternate_not_directory" in clone_script and "object_alternate_duplicate" in clone_script and "object_alternate_not_directory" in clone_tests and "object_alternate_duplicate" in clone_tests
    exact_repair_control = (
        "force_flag_used" in repair_script
        and "--no-tags" in repair_script
        and "cmd = [\"git\", \"--git-dir\", str(mirror), \"fetch\", \"--no-tags\", remote_url, *refspecs]" in repair_script
        and "refspecs = [f\"{ref}:{ref}\" for ref in planned]" in repair_script
        and "test_divergent_existing_mirror_ref_is_not_overwritten" in repair_tests
        and "test_remote_missing_ref_is_refused_and_not_invented" in repair_tests
    )
    controls_hardened = strict_self_contained_control and malformed_alternates_control and exact_repair_control
    return {
        "w21_audit_uses_pinned_derivation": "pinned_object_present_derivation" in script,
        "object_present_absent_regression_present": "object-present" in tests and "object-absent" in tests and "present_row == absent_row" in tests,
        "clone_incidental_object_presence_outside_fixed_point": "rejected_head_object_present_in_this_clone" in tests,
        "mirror_hygiene_debt_solved_by_tree": False,
        "repair_receipt_path": MIRROR_REPAIR_RECEIPT,
        "repair_receipt_present": receipt_path.exists(),
        "repair_receipt_problems": receipt_problems,
        "wave23_wave24_refs_missing_in_mirror_before_repair": before_missing,
        "wave23_wave24_refs_same_after_repair": after_same_exact,
        "repair_receipt_valid_nonforce_exact_ref_evidence": receipt_valid,
        "strict_self_contained_alternates_control_present": strict_self_contained_control,
        "malformed_or_duplicate_alternates_are_errors": malformed_alternates_control,
        "exact_ref_repair_control_present": exact_repair_control,
        "mirror_alternates_controls_hardened": controls_hardened,
        "classification": (
            "the tree still cannot prove a mutable mirror's future state, but the exact wave-23/wave-24 mirror debt is repaired in a committed non-force receipt and the alternates/provenance controls now refuse malformed, duplicated or falsely self-contained clone evidence; shared objects remain a boundary, not scientific success evidence"
            if receipt_valid and controls_hardened else
            "the wave-21 audit fixed point no longer depends on incidental clone objects, but mirror/alternates synchronization remains environmental provenance debt and is not repaired by this packet"
        ),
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
    close_red = close_and_red_surface(root, found)
    boundary = boundary_surface(root)
    controls = control_pin_surface(root, found)
    focused_commands = focused_pytest_manifest_surface(root)
    mirror_surface = mirror_and_fixedpoint_surface(root)
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/w23_verifier_integration_audit.py --write",
        "decides": "nothing. This is procedural audit evidence; it decides no owner, waiver, held-run, publication or close question",
        "input": {
            "path": INPUT,
            "sha256": _sha256((root / INPUT).read_bytes()),
            "source_sha256": found["source"]["sha256"],
            "verdict": found["verdict"],
            "audited_integration_head": found["audited_integration_head"],
            "base_commit": found["base_commit"],
        },
        "integration_range": integration_range_surface(root, found),
        "hosted_validate_failure": validate_failure_surface(found, close_red),
        "space_job_classification": space_surface(root, found),
        "close_order_and_red_ledger": close_red,
        "boundary_adoption_completeness": boundary,
        "negative_rehearsal_interpretation": negative_rehearsal_surface(root),
        "control_pin_reconciliation": controls,
        "accepted_and_reconciled_lanes": integration_range_surface(root, found),
        "focused_pytest_command_manifests": focused_commands,
        "mirror_and_object_provenance": mirror_surface,
        "frozen_inputs": frozen_surface(root),
    }
    open_items = [
        "B1:exact-wave23-head-hosted-validation-red-cannot-be-made-green-retroactively",
        "B2:close-order-execution-still-stopped-before-post-delete-rehearsal",
    ]
    if close_red["red_evidence_owed_when_record_phase_is_reached"]:
        open_items.append("B2:wave23-red-run-not-yet-observed-recorded-archived-and-ledgered-in-the-lawful-phase")
    if boundary["retake_incomplete"]:
        open_items.append("B3:registered-boundary-adoption-retake-incomplete")
    open_items.extend([
        "W24-O1:space-publish-plan-byte-pin-drift-not-repaired-in-this-lane",
        "W24-O2:removal-runbook-stale-snapshot-and-held-run-packet-validation-debt-remains",
    ])
    if not focused_commands["machine_generated_executable_manifests_current"]:
        open_items.append("N1:focused-pytest-command-manifest-absent")
    if not (mirror_surface["repair_receipt_valid_nonforce_exact_ref_evidence"] and mirror_surface["mirror_alternates_controls_hardened"]):
        open_items.append("N2:mirror-alternates-hygiene-remains-environmental-debt")
    open_items.extend([
        "N3:offline-reproduction-removes-no-heavyweight-scope-limit",
        "N4:evidence-preserving-whitespace-noise-remains-scoped-not-cleaned",
        "N5:positive-static-fixed-points-are-not-validation-green-evidence",
    ])
    if not close_red["hosted_validation_log_in_evidence_archive"]:
        open_items.append("V1:wave23-validation-log-artifact-not-yet-committed-so-detailed-31-failure-taxonomy-is-input-backed-not-tree-backed")
    if not controls["all_four_mechanical_pins_corrected"]:
        open_items.append("B3:mechanical-control-pin-inconsistencies-remain")
    record["open_items"] = open_items
    record["verifier_omissions_or_limits"] = found["verifier_omissions_or_limits"]
    record["smallest_corrections_implemented_in_this_lane"] = {
        "control_pins": [row["id"] for row in controls["rows"] if row["current_status"] == "corrected-in-this-lane"],
        "not_attempted": [
            "registered-boundary adoption package retake",
            "post-delete or runbook rehearsal",
            "network snapshot or publish-plan retake",
            "wave-23 hosted artifact observation or red-ledger mutation",
        ],
    }
    record["positive_evidence_boundaries"] = {
        "first_eight_accepted_lane_heads_are_ancestors": record["accepted_and_reconciled_lanes"]["all_eight_accepted_heads_are_ancestors"],
        "frozen_inputs_unchanged_in_integration_range": record["frozen_inputs"]["frozen_inputs_unchanged_in_integration_range"],
        "w21_clone_provenance_fixedpoint_hardened": record["mirror_and_object_provenance"]["w21_audit_uses_pinned_derivation"],
        "focused_pytest_command_manifests_current": focused_commands["machine_generated_executable_manifests_current"],
        "wave23_wave24_exact_mirror_refs_repaired_in_receipt": mirror_surface["repair_receipt_valid_nonforce_exact_ref_evidence"],
        "environmental_receipts_are_not_validation_or_future_mirror_proofs": True,
        "these_are_not_hosted_validation_green": True,
    }
    return record


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def _yesno(value: bool) -> str:
    return "yes" if value else "no"


def _since_note(row: dict[str, Any]) -> str:
    """What the tree holds now where a later retake or accretion moved past the verifier's wave-23 wording."""
    state = row["current_state"]
    if row["id"] == "C1":
        return f" The archive has since grown by accretion: the pin followed is {state['archive_hosted_log_count']} hosted validation-log artifacts."
    if row["id"] == "C3":
        counts = ", ".join(f"`{name}` {refused} of {total}" for name, (refused, total) in sorted(state["artifact_counts"].items()))
        return f" The rehearsal has since been retaken: the pin followed is the committed artifact's {counts}, with {state['retain_not_closed_zero_exit_count']} NOT CLOSED / NOT DECIDED zero exits under `retain`."
    return ""


def render_md(record: dict[str, Any]) -> str:
    hosted = record["hosted_validate_failure"]
    space = record["space_job_classification"]
    close = record["close_order_and_red_ledger"]
    boundary = record["boundary_adoption_completeness"]
    negative = record["negative_rehearsal_interpretation"]
    controls = record["control_pin_reconciliation"]
    lanes = record["accepted_and_reconciled_lanes"]
    focused = record["focused_pytest_command_manifests"]
    mirror = record["mirror_and_object_provenance"]
    lines = [
        "# Wave-23 integration/verifier hostile audit",
        "",
        "Generated by `python3 scripts/w23_verifier_integration_audit.py --write`; do not edit. This packet is procedural audit evidence only: it decides no owner question, closes no wave, and is not validation-green evidence.",
        "",
        "## Verdict surface",
        "",
        f"The pinned verifier input is `{record['input']['path']}` (input sha256 `{record['input']['sha256']}`), verdict `{record['input']['verdict']}`, auditing integration head `{record['input']['audited_integration_head']}` against base `{record['input']['base_commit']}`.",
        "",
        "## Hostile findings",
        "",
        f"- Hosted validate: {hosted['summary']['failed']} failed, {hosted['summary']['passed']} passed, {hosted['summary']['skipped']} skipped in the pinned input. Detailed taxonomy reproducible from committed bytes: {_yesno(hosted['detailed_taxonomy_reproducible_from_committed_bytes'])}. {hosted['classification']}",
        f"- Space job: `{space['failing_step']}`; built stats hash equals audited committed stats: {_yesno(space['built_hash_matches_audited_committed_stats'])}; stats differ from the publish plan: {_yesno(space['stats_differs_from_publish_plan'])}. {space['classification']}",
        f"- Red-ledger order: wave-23 run in run record: {_yesno(close['in_ci_runs'])}; in red ledger: {_yesno(close['in_red_ledger'])}; validation artifact archived: {_yesno(close['hosted_validation_log_in_evidence_archive'])}. {close['ordering_reading']}",
        f"- Boundary adoption: retake incomplete: {_yesno(boundary['retake_incomplete'])}; all input digests match: {_yesno(boundary['input_digests_all_match'])}; stale adoption artifact(s): {', '.join(f'`{x}`' for x in boundary['w20_stale_gate_digest_artifacts'])}.",
        f"- Negative rehearsals: " + "; ".join(f"{row['wave']} is `{row['reading']}` with failed steps {row['failed_steps']}" for row in negative["records"]) + ". Provisioning classification never becomes success evidence.",
        f"- Accepted/reconciled lanes: first eight accepted heads all ancestors: {_yesno(lanes['all_eight_accepted_heads_are_ancestors'])}; manual ninth-lane reconciliation disclosed: {_yesno(lanes['manual_reconciliation_disclosed_in_d310'])}.",
        f"- Focused command manifests: machine-generated executable manifests current: {_yesno(focused['machine_generated_executable_manifests_current'])}; unreconstructable historical totals still visible: {_yesno(focused['unreconstructed_historical_totals_visible'])}. {focused['classification']}",
        f"- Mirror/alternates hygiene: exact wave-23/wave-24 ref repair receipt valid: {_yesno(mirror['repair_receipt_valid_nonforce_exact_ref_evidence'])}; hardened controls present: {_yesno(mirror['mirror_alternates_controls_hardened'])}. {mirror['classification']}",
        "",
        "## Mechanical control pins",
        "",
    ]
    for row in controls["rows"]:
        lines.append(f"- `{row['id']}` {row['title']}: `{row['current_status']}`. Correction: {row['semantic_correction']}.{_since_note(row)}")
    lines += [
        "",
        "## Open items",
        "",
    ]
    lines.extend(f"- `{item}`" for item in record["open_items"])
    lines += [
        "",
        "## Verifier omissions or limits at the pinned input time",
        "",
        "These bullets are historical properties of the pinned verifier/input evidence. Later repair-forward controls do not rewrite them; in particular, the absence of exact historical command selections cannot be retroactively cured, and mutable mirror state still cannot be proved by tree bytes alone.",
        "",
    ]
    lines.extend(f"- {item}" for item in record["verifier_omissions_or_limits"])
    lines += [
        "",
        "## Boundaries",
        "",
        "No frozen scientific input is edited by this audit. The first-eight ancestry check, frozen-diff control and fixed-point provenance checks are positive procedural evidence only; they are not hosted validation, a rehearsal, a snapshot retake, a red-ledger mutation or close progress. Static byte consistency is not substantive green validation.",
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
        print(f"w23-verifier-integration-audit: wrote {OUT_JSON} and {OUT_MD}")
        return 0
    problems = check(root)
    for problem in problems:
        print(f"w23-verifier-integration-audit: {problem}")
    if not problems:
        print("w23-verifier-integration-audit: current")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
