"""Hostile audit of the wave-26 integration and its independent verifier.

The wave-26 verifier report is authoritative, but authority is not a blank cheque. This
packet pins that report and the integration report as byte-preserved inputs, recomputes what
committed bytes and git objects can recompute, and keeps classifications separate that are easy
to blur:

- a real 23-failed/551-passed affected-surface reproduction from validation-green evidence;
- a pass of deterministic/typecheck/Space fixed points from broad validation;
- byte-preserved evidence whitespace from source hygiene;
- a composability rejection from falsification of the rejected lane;
- close-order dependency correctness from close execution readiness; and
- archive/red-ledger/snapshot debt from concealed or repaired state.

    python3 scripts/w26_verifier_integration_audit.py --write   # rewrite the packet
    python3 scripts/w26_verifier_integration_audit.py --check   # committed packet is current

This is procedural audit evidence only. It runs no hosted validation, network observation,
archive-wave accretion, rehearsal, mutation fuzz, multi-clone reproduction, heavyweight model
job, typecheck, Space build or broad validation; it decides no owner, waiver, held-run,
publication or close question.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import close_chain  # noqa: E402
import focused_pytest_command_manifest as focused_manifest  # noqa: E402

INPUT = "docs/observations/w26-verifier-integration-audit/w26-verifier-input.json"
OVERLAP = "docs/observations/w26-verifier-integration-audit/rejected-lane-overlap.json"
LOG_MANIFEST = "docs/observations/w26-verifier-integration-audit/verifier-log-accretion.json"
LOG_DIR = "docs/observations/w26-verifier-integration-audit/verifier-logs"
REPORT_DIR = "docs/observations/w26-verifier-integration-audit/reports"
OUT_JSON = "docs/observations/w26-verifier-integration-audit/audit.json"
OUT_MD = "docs/observations/w26-verifier-integration-audit/audit.md"
SCHEMA = "vernier.w26-verifier-integration-audit/1"
INPUT_SCHEMA = "vernier.w26-verifier-integration-audit-input/1"
OVERLAP_SCHEMA = "vernier.w26-rejected-lane-overlap-observation/1"
LOG_SCHEMA = "vernier.w26-verifier-log-accretion/1"
EXPECTED_SOURCE_SHA256 = "0b837773674660d1bf1c59769201b6ed1dc12caeb7cdd99d41f6d418513321a8"
EXPECTED_SOURCE_BYTES = 25679
EXPECTED_INTEGRATION_REPORT_SHA256 = "b4ee25c2cf53a550910413f2baa17a0c9e97b33e792e6e0728360b998d2fb7d1"
EXPECTED_INTEGRATION_REPORT_BYTES = 13408
AUDITED_HEAD = "408fc4f6f8317791549c630a36b35492d2ce1251"
BASE = "b4f11d827b61c192adc3b5fddb030d969a6268ed"
EXPECTED_BLOCKING = {"B1", "B2"}
EXPECTED_NONBLOCKING = {"N1", "N2", "N3", "N4", "N5"}
EXPECTED_OMISSIONS = {"W26-V1", "W26-V2", "W26-V3", "W26-V4", "W26-V5", "W26-V6", "W26-V7"}
EXPECTED_ACCEPTED_HEADS = (
    "1052f509313fe4e14f4aeac50f3c15b59c1485ef",
    "7af26efdd7df623784acd81a8bc327419d075f63",
    "8a8f94a297a810669396ea7ded08f1ecc73ae32a",
    "6198a698c2f0e1710d16d5d53d1b4c3a9b76533b",
    "cde411463520dd45a8439a7206fab8fe32dbaff2",
    "2cc48ae3f09a1edb0a7fbc780c70f58a50d5b765",
    "8d83b1a27176bb9580aaf055db27b4680d68ed7c",
    "5735a4084372486d70ed7bdc1edd1de237f91bec",
    "62089724f7cd818f20bd65795ce06086c9477ea6",
)
REJECTED_HEAD = "efe43fe4304685f6fad659795772cae80b18ca44"
EXACT_TEST_FILES = (
    "tests/test_ci_observations.py",
    "tests/test_close_automation.py",
    "tests/test_close_chain.py",
    "tests/test_close_integration_checklist.py",
    "tests/test_close_verifier_adversarial_audit.py",
    "tests/test_dinov2_spread_rootcause.py",
    "tests/test_focused_pytest_command_manifest.py",
    "tests/test_heavyweight_environment_contract.py",
    "tests/test_history_waiver_followup.py",
    "tests/test_replay_scope_provenance.py",
    "tests/test_runbook_closeorder_conditional.py",
    "tests/test_snapshot_claims.py",
    "tests/test_w23_verifier_integration_audit.py",
    "tests/test_w25_verifier_integration_audit.py",
    "tests/test_wave25run_48050750295_harvest.py",
    "tests/test_dinov2_tolerances.py",
    "tests/test_dinov2_owner_decision.py",
    "tests/test_owner_decision_dossier.py",
    "tests/test_owner_publication_cascade.py",
    "tests/test_ci_held_owner_packet.py",
    "tests/test_export_space_data.py",
    "tests/test_postdelete_execution_readiness.py",
    "tests/test_heldrun_rehearsal_execution_readiness.py",
    "tests/test_w24_verifier_integration_audit.py",
)
EXTRA_NINE = EXACT_TEST_FILES[15:]
EXPECTED_FAILURE_POSITIONS = [195, 196, 253, 254, 266, 330, 331, 334, 338, 339, 340, 439, 460, 468, 470, 472, 474, 475, 476, 477, 479, 569, 570]
REJECTED_PINNED_OVERLAP = [
    "tests/test_close_automation.py",
    "tests/test_close_chain.py",
    "tests/test_close_integration_checklist.py",
    "tests/test_close_verifier_adversarial_audit.py",
    "tests/test_focused_pytest_command_manifest.py",
    "tests/test_runbook_closeorder_conditional.py",
    "tests/test_w23_verifier_integration_audit.py",
]
DIFFCHECK_EVIDENCE_COUNTS = {
    "docs/archive/objects/f55996ecc7e8036055f71304f480430935f0e49dc9db658666284f1d89b5cfff.md": 6,
    "docs/observations/w25-verifier-integration-audit/verifier-logs/deterministic.log": 1,
    "docs/observations/w25-verifier-integration-audit/verifier-logs/deterministic2.log": 1,
    "docs/observations/waiver-rehearsal/postdelete-failed-b4f11d827b61-20261208T144302Z.validate.log": 28,
}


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
    """Why a purported input is not the pinned wave-26 verifier/integration input."""
    problems: list[str] = []
    source = found.get("source") or {}
    if source.get("sha256") != EXPECTED_SOURCE_SHA256:
        problems.append("source.sha256 is not the pinned wave-26 verifier report digest")
    if source.get("bytes") != EXPECTED_SOURCE_BYTES:
        problems.append("source.bytes is not the pinned wave-26 verifier report byte count")
    integration = found.get("integration_report") or {}
    if integration.get("sha256") != EXPECTED_INTEGRATION_REPORT_SHA256:
        problems.append("integration_report.sha256 is not the pinned integration report digest")
    if integration.get("bytes") != EXPECTED_INTEGRATION_REPORT_BYTES:
        problems.append("integration_report.bytes is not the pinned integration report byte count")
    if found.get("audited_integration_head") != AUDITED_HEAD:
        problems.append("audited integration head is not 408fc4f's full hash")
    if found.get("base_commit") != BASE:
        problems.append("base commit is not the wave-25 integrated head")
    if found.get("verdict") != "needs-fix":
        problems.append("verdict is not needs-fix")
    if found.get("range_facts") != {"commits": 30, "merge_commits": 9, "files_changed": 121, "insertions": 11641, "deletions": 420}:
        problems.append("range facts are not the verifier's 30/9/121/11641/420 accounting")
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
    if len(rejected) != 1 or rejected[0].get("head") != REJECTED_HEAD or rejected[0].get("shared_files_reported") != 7:
        problems.append("the rejected lane pin is not the verifier's one named worker head with seven shared files")

    close = found.get("close_order_facts") or {}
    if close.get("next_required_phase") != "post-delete-rehearsal":
        problems.append("close-order facts do not name post-delete rehearsal next")
    if close.get("evidence_archive_open_wave") != 25 or close.get("archive_waves_behind_integration") != 2:
        problems.append("archive debt is not wave 25 open / two waves behind")
    if close.get("strict_red_unobserved_tail_commits") != 29:
        problems.append("strict red-ledger debt is not 29 unobserved tail commits")
    if close.get("snapshot_state") != "stale":
        problems.append("snapshot debt is not stale")

    checks = found.get("independent_checks") or {}
    deterministic = checks.get("deterministic") or {}
    if deterministic.get("result") != "passed_at_final_head" or deterministic.get("generators") != 21 or deterministic.get("numeric_checks") != 1:
        problems.append("the deterministic result is not 21 generators plus one numeric check passed")
    if deterministic.get("excluded_not_run") != ["h2-replay-S10k-U", "h2-replay-S10k-S", "dinov2-reextraction"]:
        problems.append("offline exclusions are not the two h2 replays and DINOv2 re-extraction")
    typecheck = checks.get("typecheck") or {}
    if typecheck.get("result") != "passed_at_final_head" or typecheck.get("source_files") != 411:
        problems.append("strict typecheck is not 411 source files passed at the final head")
    focused = checks.get("exact_focused_pytest") or {}
    if (focused.get("files"), focused.get("collected"), focused.get("passed"), focused.get("failed")) != (24, 574, 551, 23):
        problems.append("the exact focused result is not 24 files / 574 collected / 551 passed / 23 failed")
    if focused.get("failure_positions") != EXPECTED_FAILURE_POSITIONS:
        problems.append("the exact focused failure positions are not the verifier's positions")
    if focused.get("composition_machine_pinned_in_integration_report") is not False:
        problems.append("the integration report is not pinned as lacking the exact composition")
    space = checks.get("space_build") or {}
    if space.get("result") != "passed_at_final_head" or space.get("planned_files") != 9:
        problems.append("the Space check is not nine planned files passed at the final head")
    if space.get("vulnerabilities") != {"total": 4, "high": 3, "critical": 1}:
        problems.append("the npm vulnerability boundary is not 4 total / 3 high / 1 critical")
    diffcheck = checks.get("diffcheck") or {}
    if diffcheck.get("integration_report_claimed_passed") is not True or diffcheck.get("actual_exit_code") != 2 or diffcheck.get("trailing_whitespace_findings") != 36:
        problems.append("the diff-check boundary is not a false pass claim against exit 2 with 36 findings")
    if diffcheck.get("finding_counts_by_file") != DIFFCHECK_EVIDENCE_COUNTS:
        problems.append("the diff-check finding distribution is not the byte-preserved evidence distribution")
    if {row.get("id") for row in found.get("verifier_omissions_or_limits") or []} != EXPECTED_OMISSIONS:
        problems.append("verifier omissions/limits are not W26-V1 through W26-V7")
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
        "changed_test_files_match_exact_batch_prefix": tuple(changed_tests) == EXACT_TEST_FILES[:15],
        "scientific_surface_files_changed": sorted(
            path for path in names if path.startswith(("src/", "data/", "results/", "eval/", "paper/")) or path == "README.md"
        ),
        "classification": "accepted-lane ancestry and the range are independently recomputed; rejected-object presence or absence in this clone is never treated as evidence",
    }


def report_preservation_surface(root: Path) -> dict[str, Any]:
    rows = []
    for name, expected_sha, expected_bytes in (
        ("vernier-verifier.md", EXPECTED_SOURCE_SHA256, EXPECTED_SOURCE_BYTES),
        ("vernier-integration.md", EXPECTED_INTEGRATION_REPORT_SHA256, EXPECTED_INTEGRATION_REPORT_BYTES),
    ):
        path = root / REPORT_DIR / name
        data = path.read_bytes() if path.is_file() else b""
        rows.append({
            "file": f"{REPORT_DIR}/{name}",
            "present": path.is_file(),
            "bytes": len(data),
            "sha256": _sha256(data) if data else None,
            "byte_exact": bool(data) and len(data) == expected_bytes and _sha256(data) == expected_sha,
            "trailing_whitespace_lines": sum(1 for line in data.splitlines() if line.endswith((b" ", b"\t"))),
        })
    integration_text = (root / REPORT_DIR / "vernier-integration.md").read_text(encoding="utf-8")
    verifier_text = (root / REPORT_DIR / "vernier-verifier.md").read_text(encoding="utf-8")
    archive_integration = root / "docs/archive/objects" / f"{EXPECTED_INTEGRATION_REPORT_SHA256}.md"
    archive_verifier = root / "docs/archive/objects" / f"{EXPECTED_SOURCE_SHA256}.md"
    return {
        "files": rows,
        "all_files_present_byte_exact": all(row["byte_exact"] for row in rows),
        "integration_false_diffcheck_sentence_present": "`git diff --check b4f11d8..HEAD` passed." in integration_text,
        "integration_sound_integration_phrase_present": re.search(r"sound\s+integration", integration_text) is not None,
        "verifier_diffcheck_false_finding_present": "**`git diff --check` claim is false.**" in verifier_text,
        "verifier_needs_fix_verdict_present": "**Verdict: `needs-fix`, not rejection.**" in verifier_text,
        "canonical_archive_objects_present": {"integration": archive_integration.is_file(), "verifier": archive_verifier.is_file()},
        "classification": "the two outside reports are preserved byte-for-byte as noncanonical lane evidence; preserving the false sentence is not endorsing it. Canonical archive objects may also exist because the separate wave-27 archive-completion lane filed them as record completeness; these lane copies are still not what closed the archive",
    }


def verifier_log_accretion_surface(root: Path) -> dict[str, Any]:
    manifest = _load_json(root, LOG_MANIFEST)
    rows = manifest.get("files") or []
    checked: list[dict[str, Any]] = []
    for row in rows:
        rel = str(row.get("file"))
        path = root / LOG_DIR / rel
        data = path.read_bytes() if path.is_file() else b""
        trailing = sum(1 for line in data.splitlines() if line.endswith((b" ", b"\t")))
        checked.append({
            "file": rel,
            "present": path.is_file(),
            "bytes": len(data) if data else row.get("bytes"),
            "sha256": _sha256(data) if data else None,
            "trailing_whitespace_lines": trailing,
            "matches_manifest": bool(data) and len(data) == row.get("bytes") and _sha256(data) == row.get("sha256") and trailing == row.get("trailing_whitespace_lines"),
        })
    names = {row["file"] for row in checked}
    return {
        "schema_correct": manifest.get("schema") == LOG_SCHEMA,
        "source_directory": manifest.get("source_directory"),
        "file_count": len(checked),
        "total_bytes": sum(int(row.get("bytes") or 0) for row in checked),
        "trailing_whitespace_lines": sum(int(row["trailing_whitespace_lines"]) for row in checked),
        "all_files_present_byte_exact": bool(checked) and all(row["matches_manifest"] for row in checked),
        "has_exact_focused_tests_and_log": {"exact-focused-tests.txt", "focused-pytest-exact.log"} <= names,
        "has_positive_boundary_logs": {"check-deterministic.log", "typecheck.log", "space-build-fresh.log"} <= names,
        "has_debt_logs": {"fixedpoints.log", "snapshot-freshness.log", "hf-plan-drift.log"} <= names,
        "canonical_evidence_archive_closure": False,
        "classification": "the volatile verifier residue is preserved byte-for-byte as noncanonical lane evidence; its trailing whitespace is evidence and is deliberately not cleaned, and this is not archive closure and not validation-green evidence",
    }


def _progress_positions(text: str) -> tuple[int, list[int]]:
    positions: list[int] = []
    count = 0
    progress = text.split("=================================== FAILURES ===================================", 1)[0]
    for line in progress.splitlines():
        if not line or line[0] not in ".F":
            continue
        prefix = []
        for char in line:
            if char not in ".F":
                break
            prefix.append(char)
        for char in prefix:
            count += 1
            if char == "F":
                positions.append(count)
    return count, positions


def focused_pytest_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    exact_path = root / LOG_DIR / "exact-focused-tests.txt"
    exact_files = tuple(line for line in exact_path.read_text(encoding="utf-8").splitlines() if line)
    log_text = (root / LOG_DIR / "focused-pytest-exact.log").read_text(encoding="utf-8")
    summary = re.search(r"(?m)^(\d+) failed, (\d+) passed in ([0-9.]+)s", log_text)
    collected, positions = _progress_positions(log_text)
    nodeids = re.findall(r"(?m)^FAILED (\S+)", log_text)
    by_file = Counter(nodeid.split("::", 1)[0] for nodeid in nodeids)
    expected = found["independent_checks"]["exact_focused_pytest"]
    changed_tests = sorted(
        line for line in _git_text(root, "diff", "--name-only", BASE, AUDITED_HEAD, "--", "tests/test_*.py").splitlines() if line
    )
    return {
        "exact_file_count": len(exact_files),
        "exact_files_match_pinned_composition": exact_files == EXACT_TEST_FILES,
        "first_fifteen_match_integration_changed_test_surface": exact_files[:15] == tuple(changed_tests),
        "extra_nine_match_verifier_report_order": exact_files[15:] == EXTRA_NINE,
        "collected_from_progress_stream": collected,
        "failure_positions_from_progress_stream": positions,
        "failure_positions_match_verifier": positions == expected["failure_positions"],
        "failed_nodeid_count": len(nodeids),
        "failure_distribution_by_file": dict(sorted(by_file.items())),
        "summary": {"failed": int(summary.group(1)), "passed": int(summary.group(2)), "seconds": float(summary.group(3))} if summary else None,
        "summary_matches_verifier": bool(summary and int(summary.group(1)) == 23 and int(summary.group(2)) == 551 and float(summary.group(3)) == 207.98),
        "integration_report_seconds_were_a_separate_run": found["integration_report_claims"]["focused_pytest"],
        "batch_was_rerun_by_this_audit": False,
        "classification": "the exact 24-file composition and red result are now branch-carried evidence; the independently reproduced 23/551 failure positions match, but this remains red affected-surface evidence and is not validation-green evidence",
    }


def diffcheck_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    done = _git(root, "diff", "--check", f"{BASE}..{AUDITED_HEAD}")
    text = done.stdout + done.stderr
    finding_lines = [line for line in text.splitlines() if line.endswith(" trailing whitespace.") or ": trailing whitespace." in line]
    counts: Counter[str] = Counter()
    for line in finding_lines:
        path = line.split(":", 1)[0]
        counts[path] += 1
    distribution = dict(sorted(counts.items()))
    evidence_only = all(path.startswith(("docs/archive/objects/", "docs/observations/")) for path in distribution)
    integration_text = (root / REPORT_DIR / "vernier-integration.md").read_text(encoding="utf-8")
    expected = found["independent_checks"]["diffcheck"]
    return {
        "exit_code": done.returncode,
        "trailing_whitespace_findings": len(finding_lines),
        "finding_counts_by_file": distribution,
        "matches_verifier_distribution": distribution == expected["finding_counts_by_file"] and len(finding_lines) == 36 and done.returncode == 2,
        "all_findings_in_byte_preserved_evidence": evidence_only,
        "source_or_test_findings": sorted(path for path in distribution if not path.startswith(("docs/archive/objects/", "docs/observations/"))),
        "integration_report_false_sentence_present": found["integration_report_claims"]["diff_check_passed_sentence"] in integration_text,
        "evidence_bytes_cleaned": False,
        "corrected_successor_wording": "git diff --check exits 2 with 36 trailing-whitespace findings in byte-preserved evidence; it did not pass",
        "classification": "the integration report sentence is false in letter, while the substantive whitespace is intentional evidence preservation; the correction is precise classification, never rewriting evidence bytes",
    }


def positive_boundaries_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    typecheck = (root / LOG_DIR / "typecheck.log").read_text(encoding="utf-8")
    deterministic = (root / LOG_DIR / "check-deterministic.log").read_text(encoding="utf-8")
    space = (root / LOG_DIR / "space-build-fresh.log").read_text(encoding="utf-8")
    mypy = re.search(r"Success: no issues found in (\d+) source files", typecheck)
    generators = re.search(r"deterministic-artifacts: (\d+) generator\(s\) reproduce the committed bytes; (\d+) numeric check\(s\) agree", deterministic)
    space_files = re.search(r"space-build: (\d+) file\(s\), each the bytes the plan names", space)
    vulnerabilities = re.search(r"(\d+) vulnerabilities \((\d+) high, (\d+) critical\)", space)
    exclusions = "not run: ['h2-replay-S10k-U', 'h2-replay-S10k-S', 'dinov2-reextraction']" in deterministic
    return {
        "typecheck": {
            "success_line_present": mypy is not None,
            "source_files": int(mypy.group(1)) if mypy else None,
            "python_31118": '"python": "3.11.18"' in typecheck,
            "reused_sibling_environment_visible": "/home/ubuntu/repos/w26-shared-work/vernier-HEAVY_ALLOWED-postdelete-environment-torch-rehearsal/.venv/bin/python3" in typecheck,
            "matches_input": bool(mypy and int(mypy.group(1)) == found["independent_checks"]["typecheck"]["source_files"]),
        },
        "deterministic": {
            "generators": int(generators.group(1)) if generators else None,
            "numeric_checks": int(generators.group(2)) if generators else None,
            "exclusions_present": exclusions,
            "h6_bit_identical_lines": len(re.findall(r"bit-identical, max abs confidence diff 0\.000e\+00", deterministic)),
            "matches_input": bool(generators and int(generators.group(1)) == 21 and int(generators.group(2)) == 1 and exclusions),
        },
        "space": {
            "planned_files": int(space_files.group(1)) if space_files else None,
            "fresh_npm_ci_visible": "fresh npm ci retry after disk space recovered" in space,
            "vulnerabilities": {"total": int(vulnerabilities.group(1)), "high": int(vulnerabilities.group(2)), "critical": int(vulnerabilities.group(3))} if vulnerabilities else None,
            "hf_publish_check_ok": "hf-publish check: ok" in space,
            "matches_input": bool(space_files and vulnerabilities and int(space_files.group(1)) == 9),
        },
        "positive_checks_rerun_by_this_audit": False,
        "classification": "these are real positive fixed-point/environment/build facts at the audited head, with the dependency-audit noise visible; they are not hosted validation-green evidence, a full test-suite pass, supply-chain cleanliness, or close readiness",
    }


def rejection_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    overlap = _load_json(root, OVERLAP)
    decisions = (root / "docs/DECISIONS.md").read_text(encoding="utf-8")
    match = re.search(r"(?ms)^## D329\b.*?^## D330\b", decisions)
    entry = match.group(0) if match else decisions[decisions.find("## D329"):]
    pinned_rows = ((overlap.get("pinned_batch") or {}).get("test_files")) or []
    overlap_files = sorted(str(row.get("path")) for row in pinned_rows if row.get("changed_in_integrated_range") is True)
    disclosure_phrases = (
        "representation/composability rejection",
        "not a claim that the rejected lane's observations were false",
        "not a weakening of the historical-provenance boundary",
    )
    return {
        "overlap_observation_schema_correct": overlap.get("schema") == OVERLAP_SCHEMA,
        "overlap_observation_heads_correct": (overlap.get("rejected_lane") or {}).get("head") == REJECTED_HEAD and overlap.get("audited_integration_head") == AUDITED_HEAD,
        "pinned_test_file_count": (overlap.get("pinned_batch") or {}).get("pinned_test_file_count"),
        "overlap_count": overlap.get("pinned_overlap_count"),
        "overlap_files": overlap.get("pinned_test_files_changed_in_integrated_range"),
        "overlap_files_match_verifier_seven": overlap.get("pinned_test_files_changed_in_integrated_range") == REJECTED_PINNED_OVERLAP and overlap_files == REJECTED_PINNED_OVERLAP,
        "overlap_files_are_in_integration_changed_tests": set(overlap.get("pinned_test_files_changed_in_integrated_range") or []) <= set(EXACT_TEST_FILES[:15]),
        "result_was_red_proof_or_green_proof": "neither: the rejected lane's standalone 377-passed observation is not carried as current integrated-head evidence",
        "d329_disclosure_phrases_present": all(phrase in entry for phrase in disclosure_phrases),
        "rejection_is_not_observation_falsification": "not a claim that the rejected lane's observations were false" in entry,
        "classification": "the rejection is adequately bounded as a composability/representation choice: exactly seven files in the rejected lane's pinned seventeen-file batch changed in the integrated surface; this neither falsifies nor adopts the rejected lane",
    }


def close_order_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    positions = {phase.key: index for index, phase in enumerate(close_chain.ORDER, 1)}
    close_audit = _load_json(root, "docs/observations/close-verifier-adversarial-audit/audit.json")
    postdelete = _load_json(root, "docs/POSTDELETE-EXECUTION-READINESS.json")
    heldreadiness = _load_json(root, "docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.json")
    fixedpoints = (root / LOG_DIR / "fixedpoints.log").read_text(encoding="utf-8")
    snapshot = (root / LOG_DIR / "snapshot-freshness.log").read_text(encoding="utf-8")
    return {
        "positions": {key: positions.get(key) for key in ("post-delete-rehearsal", "runbook-rehearsal", "waiver-owner-package", "held-run-history-rehearsal", "close-verifier-adversarial-audit", "owner-decision-dossier", "ci-runs-record", "ci-red-ledger")},
        "pure_order_violations": close_chain.violations(close_chain.ORDER),
        "push_gate_table_errors": close_chain.push_gate_table_errors(),
        "close_audit_open_items": close_audit.get("open_items"),
        "close_audit_has_b2_and_b3": close_audit.get("open_items") == ["B2:held-run-history-rehearsal-stale", "B3:registered-boundary-retake-incomplete"],
        "close_audit_b2_still_open": "B2:held-run-history-rehearsal-stale" in (close_audit.get("open_items") or []),
        "close_audit_b3_repaired_since_verifier_horizon": "B3:registered-boundary-retake-incomplete" not in (close_audit.get("open_items") or []),
        "input_next_required_phase": found["close_order_facts"]["next_required_phase"],
        "postdelete_no_execution_boundary_present": any("does not execute the heavyweight rehearsals itself" in str(row) for row in postdelete.get("non_claims") or []),
        "heldrun_no_retake_claim_boundary_present": any("not evidence that the rehearsal has been retaken" in str(row) for row in heldreadiness.get("non_claims") or []),
        "archive_refusal_reproduced_in_verifier_log": "wave 25 is not closed in docs/archive/" in fixedpoints and "REFUSING, 1 finding(s)" in fixedpoints,
        "held_packet_two_refusals_reproduced_in_verifier_log": "ci-held-owner-packet: REFUSING, 2 finding(s)." in fixedpoints,
        "strict_red_twenty_nine_tail_reproduced_in_verifier_log": "29 commit(s) after the observation's commit" in fixedpoints,
        "snapshot_stale_reproduced_in_verifier_log": "snapshot freshness: STALE" in snapshot,
        "publish_plan_current_but_four_commits_old_in_verifier_log": "HEAD is 4 commit(s) past it" in snapshot,
        "rehearsal_snapshot_or_ledger_retake_by_this_audit": False,
        "classification": "the pure close order remains dependency-correct, but execution is stopped at the audited head: archive closure, held-run rehearsal, red-ledger horizon, availability snapshot and registered-boundary retake debt are historical verifier facts reproduced in the preserved logs. Wave-27 lanes repair some of that debt forward; current open items are derived separately and no repair is read as close execution",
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
    return {
        "paths_checked": paths,
        "includes_prereg_v2_sha256": "docs/PREREG-V2.md.sha256" in paths,
        "changed_between_base_and_audited_head": changed,
        "frozen_inputs_unchanged_in_integration_range": changed == [],
        "what": "negative git controls over named frozen surfaces, not a rerun of make check-frozen",
    }


def command_manifest_correction_surface(root: Path) -> dict[str, Any]:
    record = focused_manifest.build(root)
    batch: dict[str, Any] = next((row for row in record.get("batches") or [] if row.get("id") == "w26-integration-affected-surface-recovered"), {})
    result = batch.get("result_observation") or {}
    rows = batch.get("test_files") or []
    files = tuple(str(row.get("path")) for row in rows)
    changed_since_result_head = sorted(
        str(row.get("path")) for row in rows if row.get("current_bytes_equal_result_head") is False
    )
    pinning = batch.get("execution_pinning") or {}
    provenance = str(result.get("command_provenance") or "")
    red_failure = result.get("status") == "failed" and result.get("failed") == 23 and result.get("passed") == 551
    return {
        "batch_present": bool(batch),
        "batch_id": batch.get("id"),
        "schema": record.get("schema"),
        "file_count": len(files),
        "files_match_exact_composition": files == tuple(EXACT_TEST_FILES),
        "command_uses_python311_pytest": (batch.get("command") or {}).get("argv", [])[:3] == ["python3.11", "-m", "pytest"],
        "result_status": result.get("status"),
        "result_totals": {"collected": result.get("collected"), "passed": result.get("passed"), "failed": result.get("failed")},
        "red_result_is_not_validation_green_evidence": bool(red_failure and "not presented as the original integrator invocation" in provenance),
        "audited_head_boundary_present": bool(
            result.get("head_sha") == AUDITED_HEAD
            and pinning.get("mode") == "post-hoc-composition-recovery"
            and pinning.get("pinned_before_execution") is False
            and changed_since_result_head
        ),
        "execution_pinning_mode": pinning.get("mode"),
        "pinned_before_execution": pinning.get("pinned_before_execution"),
        "files_changed_since_result_head": changed_since_result_head,
        "per_file_result_head_provenance_present": bool(rows) and all("current_bytes_equal_result_head" in row for row in rows),
        "committed_manifest_is_current": focused_manifest.check(root) == [],
        "classification": "the exact composition is executable and the red observation is honestly attributed to the audited head; the schema-3 manifest carries per-file byte provenance, the post-hoc recovery boundary is explicit, and the red result is not validation-green evidence",
    }


def verifier_omissions_surface(found: dict[str, Any], logs: dict[str, Any], focused: dict[str, Any], diffcheck: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for row in found["verifier_omissions_or_limits"]:
        item = dict(row)
        if row["id"] == "W26-V1":
            item["current_correction"] = "reports, exact file list and verifier logs are byte-preserved with digests as noncanonical lane evidence"
            item["corrected_or_bounded"] = bool(logs["all_files_present_byte_exact"] and focused["exact_files_match_pinned_composition"])
        elif row["id"] == "W26-V5":
            item["current_correction"] = "this audit states the diff-check failure precisely and preserves the evidence whitespace rather than cleaning it"
            item["corrected_or_bounded"] = bool(diffcheck["matches_verifier_distribution"] and not diffcheck["evidence_bytes_cleaned"])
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
    logs = verifier_log_accretion_surface(root)
    focused = focused_pytest_surface(root, found)
    diffcheck = diffcheck_surface(root, found)
    frozen = frozen_surface(root)
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/w26_verifier_integration_audit.py --write",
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
        "report_preservation": report_preservation_surface(root),
        "integration_range": integration_range_surface(root, found),
        "conflicting_lane_rejection": rejection_surface(root, found),
        "focused_pytest_reproduction": focused,
        "command_manifest_correction": command_manifest_correction_surface(root),
        "diffcheck_correction": diffcheck,
        "positive_evidence_fixedpoint_boundaries": positive_boundaries_surface(root, found),
        "close_order_dependency_and_structural_debt": close_order_surface(root, found),
        "verifier_log_accretion": logs,
        "frozen_inputs": frozen,
    }
    record["open_items"] = [
        "B1:no-green-exact-head-validation-exists-and-the-exact-affected-surface-suite-is-red",
        "B2:close-execution-remains-stopped-before-post-delete-rehearsal-with-archive-rehearsal-ledger-and-snapshot-debt",
        "N1:the-integration-report-diff-check-pass-sentence-remains-false-in-the-preserved-report-though-successor-wording-is-corrected",
        "N2:the-wave26-574-test-composition-is-now-machine-pinned-forward-but-the-original-integration-report-omission-remains-history",
        "N3:npm-dependency-audit-noise-remains-visible-and-is-not-clean-supply-chain-evidence",
        "N4:local-mirror-hygiene-remains-environmental-debt-not-branch-evidence",
        "N5:full-broad-validation-remains-intentionally-unrun-at-the-audited-head",
        "W26-A1:wave26-reports-and-verifier-logs-are-noncanonically-preserved-here-while-canonical-archive-closure-is-separate-record-completeness",
        "W26-A2:strict-typecheck-positive-proof-is-environmentally-bound-to-a-reused-provisioned-python311-environment",
        "W26-A3:positive-static-fixed-points-are-not-validation-green-evidence",
    ]
    record["verifier_omissions_or_limits"] = verifier_omissions_surface(found, logs, focused, diffcheck)
    record["smallest_corrections_implemented_in_this_lane"] = {
        "implemented": [
            "preserved the wave-26 integration and verifier reports byte-for-byte as noncanonical lane evidence",
            "preserved the volatile /tmp/w26-verifier-checks residue byte-for-byte with a digest manifest, including exact test composition, red pytest output, positive-boundary logs and debt logs",
            "added the exact 24-file wave-26 affected-surface pytest command to the focused-command manifest with its honest 551-passed/23-failed observation rather than only a prose total",
            "machine-classified the git diff --check failure as 36 findings in byte-preserved evidence and corrected the false pass claim without cleaning evidence bytes",
            "committed exact rejected-lane overlap provenance showing seven pinned test files changed in the integrated surface, after fetching the public rejected head read-only",
        ],
        "not_attempted": [
            "hosted validation, hosted-run/network status observation or archive-wave closure",
            "CI run-record or red-ledger mutation",
            "post-delete, runbook, held-run or multi-clone rehearsal",
            "full strict typecheck, make validate, mutation fuzz, torch/model work, npm build or broad validation",
            "merging or revalidating the rejected lane",
            "editing the outside integration or verifier reports, whose false or imprecise sentences remain immutable history",
        ],
    }
    record["positive_evidence_boundaries"] = {
        "all_nine_accepted_lane_heads_are_ancestors": record["integration_range"]["all_nine_accepted_heads_are_ancestors"],
        "frozen_inputs_unchanged_in_integration_range": frozen["frozen_inputs_unchanged_in_integration_range"],
        "deterministic_typecheck_and_space_positive_fixedpoints_reproduced_by_verifier": True,
        "exact_focused_batch_is_red_not_green": True,
        "these_are_not_hosted_validation_green": True,
    }
    return record


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def _yesno(value: bool) -> str:
    return "yes" if value else "no"


def render_md(record: dict[str, Any]) -> str:
    rng = record["integration_range"]
    rejection = record["conflicting_lane_rejection"]
    focused = record["focused_pytest_reproduction"]
    command_correction = record["command_manifest_correction"]
    diffcheck = record["diffcheck_correction"]
    positive = record["positive_evidence_fixedpoint_boundaries"]
    close = record["close_order_dependency_and_structural_debt"]
    logs = record["verifier_log_accretion"]
    reports = record["report_preservation"]
    lines = [
        "# Wave-26 integration/verifier hostile audit",
        "",
        "Generated by `python3 scripts/w26_verifier_integration_audit.py --write`; do not edit. This packet decides no owner question, closes no wave and is not validation-green evidence.",
        "",
        "## Integration range and lane accounting",
        "",
        f"The audited range recomputes as {rng['commit_count']} commits, {rng['merge_commit_count']} merges, {rng['files_changed']} files, {rng['insertions']} insertions and {rng['deletions']} deletions. All nine accepted exact worker heads are ancestors: **{_yesno(rng['all_nine_accepted_heads_are_ancestors'])}**. The fifteen-file changed-test prefix of the exact batch is independently derived from the diff: **{_yesno(rng['changed_test_files_match_exact_batch_prefix'])}**. Scientific-surface files changed in the integration range: **{len(rng['scientific_surface_files_changed'])}**.",
        "",
        "## Exact red affected-surface reproduction",
        "",
        f"The exact composition has {focused['exact_file_count']} files and matches the pinned list: **{_yesno(focused['exact_files_match_pinned_composition'])}**. The verifier log's progress stream gives {focused['collected_from_progress_stream']} collected tests, {len(focused['failure_positions_from_progress_stream'])} failures at the verifier's exact positions: **{_yesno(focused['failure_positions_match_verifier'])}**, and summary {focused['summary']['failed']} failed / {focused['summary']['passed']} passed. This is strong red reproduction evidence, not a green validation result.",
        "",
        "Failure distribution by file:",
        "",
    ]
    lines.extend(f"- `{path}`: {count}" for path, count in focused["failure_distribution_by_file"].items())
    lines += [
        "",
        "## Focused-command manifest correction",
        "",
        f"The machine-generated manifest carries the wave-26 batch with {command_correction['file_count']} files matching the exact composition: **{_yesno(command_correction['files_match_exact_composition'])}**. It uses a Python 3.11 pytest command: **{_yesno(command_correction['command_uses_python311_pytest'])}**; is current: **{_yesno(command_correction['committed_manifest_is_current'])}**; carries red rather than green evidence: **{_yesno(command_correction['red_result_is_not_validation_green_evidence'])}**; and carries the audited-head byte-provenance boundary: **{_yesno(command_correction['audited_head_boundary_present'])}**.",
        "",
        "## Diff-check correction and evidence whitespace",
        "",
        f"`git diff --check` on the audited range exits {diffcheck['exit_code']} with {diffcheck['trailing_whitespace_findings']} trailing-whitespace findings. Every finding is in byte-preserved evidence under `docs/archive/objects/` or `docs/observations/`: **{_yesno(diffcheck['all_findings_in_byte_preserved_evidence'])}**. The integration report's contrary pass sentence is present in the preserved report: **{_yesno(diffcheck['integration_report_false_sentence_present'])}**. The correction is precise wording and classification; evidence bytes were not cleaned.",
        "",
        "## Accepted/rejected lane composition",
        "",
        f"The committed overlap observation pins {rejection['pinned_test_file_count']} test files in the rejected lane's batch; exactly {rejection['overlap_count']} of them changed in the integrated surface, matching the verifier's seven-file account: **{_yesno(rejection['overlap_files_match_verifier_seven'])}**. D329 carries the rejection as a composability/representation choice rather than observation falsification: **{_yesno(rejection['d329_disclosure_phrases_present'])}**.",
        "",
        "## Positive fixed-point boundaries",
        "",
        positive["classification"],
        "",
        f"Typecheck 411 files: **{_yesno(positive['typecheck']['matches_input'])}**; deterministic 21 generators plus one numeric check with heavyweight exclusions visible: **{_yesno(positive['deterministic']['matches_input'])}**; Space nine planned files with npm audit noise visible: **{_yesno(positive['space']['matches_input'])}**.",
        "",
        "## Close-order and structural debt",
        "",
        close["classification"] + f" The pure close-order model has {len(close['pure_order_violations'])} violations and {len(close['push_gate_table_errors'])} push-table errors; close audit open items are `{', '.join(close['close_audit_open_items'])}`. No rehearsal, snapshot or ledger retake is executed here.",
        "",
        "## Evidence preservation",
        "",
        f"The two outside reports are present byte-for-byte: **{_yesno(reports['all_files_present_byte_exact'])}**. The lane preserves {logs['file_count']} verifier-residue files byte-for-byte ({logs['total_bytes']} bytes), all digest-current: **{_yesno(logs['all_files_present_byte_exact'])}**. These copies are noncanonical provenance accretion, not evidence-archive closure and not validation evidence.",
        "",
        "## Open items",
        "",
    ]
    lines.extend(f"- `{item}`" for item in record["open_items"])
    lines += [
        "",
        "## Boundary",
        "",
        "Static byte consistency, exact ancestry, red-ledger accounting, positive offline fixed points and generated audit consistency are procedural evidence only. They are not substantive green validation, rehearsals, owner decisions, publication readiness or close completion. Negative results, red test evidence, environmental non-evidence and dependency-audit noise remain visible rather than repaired into positive claims.",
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
            print(f"w26-verifier-integration-audit: REFUSING: {exc}", file=sys.stderr)
            return 1
        print(f"w26-verifier-integration-audit: wrote {OUT_JSON} and {OUT_MD}")
        return 0
    problems = check(root)
    for problem in problems:
        print(f"w26-verifier-integration-audit: {problem}")
    if not problems:
        print("w26-verifier-integration-audit: current")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
