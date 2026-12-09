"""Hostile audit of the wave-27 integration and its independent verifier.

The wave-27 verifier report is authoritative, but authority is not a blank cheque.  This
packet pins byte-preserved copies of both outside reports, recomputes what committed bytes
and git objects can recompute, and keeps separate facts separate: the independently
reproduced focused red test evidence, the unrun close-order rehearsals, unledgered hosted
red runs, archive and paper-stamp debt, deliberate evidence whitespace, generated Markdown
line-break whitespace, the npm-audit boundary, and heavyweight evidence nobody ran.

    python3 scripts/w27_verifier_integration_audit.py --write   # rewrite the packet
    python3 scripts/w27_verifier_integration_audit.py --check   # committed packet is current

This is procedural audit evidence only.  It runs no rehearsal, hosted observation, network
snapshot retake, archive-wave accretion, red-ledger mutation, mutation fuzz, multi-clone
reproduction, heavyweight model job, typecheck, Space build or broad validation; it decides
no owner, waiver, held-run, publication or close question.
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

import waiver_owner_decision_package as waiver_owner  # noqa: E402

REPORT_DIR = "docs/observations/w27-verifier-integration-audit/reports"
EVIDENCE_DIR = "docs/observations/w27-verifier-integration-audit/evidence"
OUT_JSON = "docs/observations/w27-verifier-integration-audit/audit.json"
OUT_MD = "docs/observations/w27-verifier-integration-audit/audit.md"
SCHEMA = "vernier.w27-verifier-integration-audit/1"

BASE = "408fc4f6f8317791549c630a36b35492d2ce1251"
AUDITED_HEAD = "54411056f3d97a80a4700c48d12c40d547fd1dc1"
VERIFIER_SHA256 = "ac005b5a236b79f006f61f80d6bfeb5ded3ced05856655d9a29c381ae76137e8"
VERIFIER_BYTES = 13505
INTEGRATION_SHA256 = "cd75e31289a642d236e14f8669eb08827ac69e1dc09a718c1a52cf672226310a"
INTEGRATION_BYTES = 10793

EXPECTED_RANGE = {"commits": 45, "merge_commits": 10, "files_changed": 121, "insertions": 13981, "deletions": 5889}
EXPECTED_FAILURES = {
    "tests/test_ci_held_owner_packet.py": 7,
    "tests/test_history_waiver_followup.py": 2,
    "tests/test_history_waiver_owner.py": 2,
}
LANE_HEADS = (
    "c156d376225e68dffea05de58dcd5ac31050421f",
    "5f60e072ae73503bb80de749ad256e0141d581d8",
    "6c978fbd5a84bf1cb66d9c9ec920b12a7f6d85b8",
    "d0d004ce0d9385ce50c4ebd13b9bdf1641f14e2c",
    "e0ba697b55727c562cb9a7714595027e338f7ec6",
    "d2b1ddf6171a761fc09ad6e24116b2a1fd94f647",
    "97d8c383903c38e3b43175321c236583350d35b7",
    "b544e0f942d8de70afa9755acf4c9f67190e9573",
    "22f4fe9712cef95c478aad6f988c1d755bac9bf0",
    "e9ec9ea61316d44142f58cce50e351a7c3ec1bba",
)
RED_RUNS = {
    "48166029270": "3dbcba380d114e1abd463970c05f122b9a7001e3",
    "48188522675": "60caae8",
    "48188625459": "aec8ca3",
    "48188663523": "10ed6f4",
    "48188719762": "c955a9b",
    "48188975746": AUDITED_HEAD,
}
FROZEN_PATHS = (
    "docs/PRE-REGISTRATION.md",
    "docs/PREREG-V2.md",
    "docs/PREREG-V2.md.sha256",
    "docs/RUBRIC.md",
    "docs/FROZEN.sha256",
    "release/FROZEN-INPUTS.sha256",
    "data/membership",
    "data/labels",
)
SCIENTIFIC_PATHS = ("src", "data", "results", "eval", "paper", "README.md")
EVIDENCE_FILES = (
    "focused-red-pytest.log",
    "waiver-rehearsal-order.log",
    "strict-red-history.log",
    "paper-stamp.log",
    "evidence-archive-check.log",
    "release-metadata-after-stats.log",
    "hf-publish-after-stats.log",
    "hf-plan-drift-after-stats.log",
    "snapshot-plan-red-pytest.log",
)


class AuditError(RuntimeError):
    """A pinned input or required committed artifact is absent or malformed."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)


def _git_text(root: Path, *args: str) -> str:
    done = _git(root, *args)
    if done.returncode != 0:
        raise AuditError(f"git {' '.join(args)} failed: {(done.stderr or done.stdout).strip()}")
    return done.stdout


def _bytes(root: Path, rel: str) -> bytes:
    path = root / rel
    if not path.is_file():
        raise AuditError(f"{rel} is missing")
    return path.read_bytes()


def _file_record(root: Path, rel: str) -> dict[str, Any]:
    data = _bytes(root, rel)
    return {
        "path": rel,
        "bytes": len(data),
        "sha256": _sha256(data),
        "trailing_whitespace_lines": sum(1 for line in data.splitlines() if line.endswith((b" ", b"\t"))),
    }


def _report_text(root: Path, name: str) -> str:
    return (root / REPORT_DIR / name).read_text(encoding="utf-8")


def report_preservation(root: Path) -> dict[str, Any]:
    records = [_file_record(root, f"{REPORT_DIR}/vernier-verifier.md"), _file_record(root, f"{REPORT_DIR}/vernier-integration.md")]
    verifier, integration = records
    return {
        "files": records,
        "verifier_digest_matches": verifier["sha256"] == VERIFIER_SHA256 and verifier["bytes"] == VERIFIER_BYTES,
        "integration_digest_matches": integration["sha256"] == INTEGRATION_SHA256 and integration["bytes"] == INTEGRATION_BYTES,
        "verifier_needs_fix_present": "**Verdict: `needs-fix`, not rejection.**" in _report_text(root, "vernier-verifier.md"),
        "integration_needs_fix_present": "**Status: needs-fix." in _report_text(root, "vernier-integration.md"),
        "canonical_archive_objects_present": {
            "verifier": (root / "docs/archive/objects" / f"{VERIFIER_SHA256}.md").is_file(),
            "integration": (root / "docs/archive/objects" / f"{INTEGRATION_SHA256}.md").is_file(),
        },
        "classification": "byte-preserved noncanonical copies of outside reports; preservation is not endorsement, archive closure or validation evidence",
    }


def integration_range(root: Path) -> dict[str, Any]:
    count = int(_git_text(root, "rev-list", "--count", f"{BASE}..{AUDITED_HEAD}").strip())
    merges = int(_git_text(root, "rev-list", "--merges", "--count", f"{BASE}..{AUDITED_HEAD}").strip())
    names = [line for line in _git_text(root, "diff", "--name-only", BASE, AUDITED_HEAD).splitlines() if line]
    insertions = deletions = 0
    for line in _git_text(root, "diff", "--numstat", BASE, AUDITED_HEAD).splitlines():
        left, right, _path = line.split("\t", 2)
        insertions += int(left)
        deletions += int(right)
    ancestry = []
    for head in LANE_HEADS:
        done = _git(root, "merge-base", "--is-ancestor", head, AUDITED_HEAD)
        ancestry.append({"head": head, "ancestor": done.returncode == 0})
    return {
        "commit_count": count,
        "merge_commit_count": merges,
        "files_changed": len(names),
        "insertions": insertions,
        "deletions": deletions,
        "matches_verifier_accounting": {
            "commits": count,
            "merge_commits": merges,
            "files_changed": len(names),
            "insertions": insertions,
            "deletions": deletions,
        }
        == EXPECTED_RANGE,
        "base_is_ancestor": _git(root, "merge-base", "--is-ancestor", BASE, AUDITED_HEAD).returncode == 0,
        "accepted_lane_ancestry": ancestry,
        "all_ten_accepted_heads_are_ancestors": all(row["ancestor"] for row in ancestry) and len(ancestry) == 10,
    }


def frozen_surface(root: Path) -> dict[str, Any]:
    diff = _git_text(root, "diff", "--name-only", BASE, AUDITED_HEAD, "--", *FROZEN_PATHS).splitlines()
    touching = _git_text(root, "log", "--format=%H", f"{BASE}..{AUDITED_HEAD}", "--", *FROZEN_PATHS).splitlines()
    scientific = _git_text(root, "diff", "--name-only", BASE, AUDITED_HEAD, "--", *SCIENTIFIC_PATHS).splitlines()
    return {
        "paths": list(FROZEN_PATHS),
        "net_diff_files": [line for line in diff if line],
        "commits_touching_paths": [line for line in touching if line],
        "no_commit_in_range_touches_frozen_paths": not [line for line in touching if line],
        "scientific_surface_files_changed": [line for line in scientific if line],
        "classification": "negative-diff evidence over the audited range only; not a freeze-gate rerun and not validation evidence",
    }


def evidence_files(root: Path) -> dict[str, Any]:
    records = [_file_record(root, f"{EVIDENCE_DIR}/{name}") for name in EVIDENCE_FILES]
    return {
        "files": records,
        "all_present": len(records) == len(EVIDENCE_FILES),
        "total_trailing_whitespace_lines": sum(row["trailing_whitespace_lines"] for row in records),
        "classification": "noncanonical lane evidence copied byte for byte; preserved whitespace is not cleaned",
    }


def focused_red_reproduction(root: Path) -> dict[str, Any]:
    rel = f"{EVIDENCE_DIR}/focused-red-pytest.log"
    text = (root / rel).read_text(encoding="utf-8")
    failed = [line[7:] for line in text.splitlines() if line.startswith("FAILED ")]
    distribution = Counter(line.split("::", 1)[0] for line in failed)
    summary = re.search(r"(\d+) failed, (\d+) passed in ([0-9.]+)s", text)
    return {
        "command": "python -m pytest -q -p no:cacheprovider tests/test_ci_held_owner_packet.py tests/test_history_waiver_followup.py tests/test_history_waiver_owner.py",
        "log": rel,
        "failed_nodeids": failed,
        "failed_nodeid_count": len(failed),
        "failure_distribution_by_file": dict(sorted(distribution.items())),
        "distribution_matches_verifier": dict(sorted(distribution.items())) == EXPECTED_FAILURES,
        "summary": {"failed": int(summary.group(1)), "passed": int(summary.group(2)), "seconds": float(summary.group(3))} if summary else None,
        "full_suite_rerun_by_this_audit": False,
        "classification": "independent focused reproduction of all eleven reported failing tests at the audited tree content; red evidence only, never validation-green evidence",
    }


def close_and_archive_debt(root: Path) -> dict[str, Any]:
    order = (root / f"{EVIDENCE_DIR}/waiver-rehearsal-order.log").read_text(encoding="utf-8")
    strict = (root / f"{EVIDENCE_DIR}/strict-red-history.log").read_text(encoding="utf-8")
    stamp = (root / f"{EVIDENCE_DIR}/paper-stamp.log").read_text(encoding="utf-8")
    archive = (root / f"{EVIDENCE_DIR}/evidence-archive-check.log").read_text(encoding="utf-8")
    focused = (root / f"{EVIDENCE_DIR}/focused-red-pytest.log").read_text(encoding="utf-8")
    ci_runs = (root / "docs/CI-RUNS.json").read_text(encoding="utf-8")
    red_ledger = (root / "docs/CI-RED-HISTORY.json").read_text(encoding="utf-8")
    absent = {run: (run not in ci_runs and run not in red_ledger) for run in RED_RUNS}
    return {
        "waiver_order_exit_is_refusal_by_design": "rerun, in this order" in order,
        "waiver_order_evidence_is_pre_d339_audited_content": "next free entry in docs/DECISIONS.md is now D339" in order,
        "postdelete_then_runbook_order_present": "`make waiver-followup-rehearse`, then `make waiver-runbook-rehearse`" in order,
        "held_run_rehearsal_is_also_stale_in_focused_tests": "retake it with `python3 scripts/ci_held_owner_packet.py --rehearse-in-history`" in focused,
        "strict_red_history_refuses": "REFUSING, 1 finding(s)" in strict and "74 commit(s) after the observation" in strict,
        "six_reported_red_runs_absent_from_committed_run_record_and_ledger": absent,
        "all_six_absent": all(absent.values()),
        "hosted_run_existence_or_conclusion_refetched_by_this_audit": False,
        "archive_check_passed_as_internal_consistency": "every object under docs/archive/objects/ is its digest" in archive,
        "archive_check_wave26_closed_line_present": "wave 26: record closed" in archive,
        "archive_check_mentions_wave27": "wave 27" in archive,
        "wave27_reports_archived": report_preservation(root)["canonical_archive_objects_present"],
        "paper_stamp_retake_due": "Run `make paper-tables`" in stamp and "content commit is 54411056f3d9" in stamp,
        "classification": "close-order, ledger, archive and stamp debt is carried as debt; the waiver-order log is pre-D339 evidence about the audited content, and none is rehearsed, ledgered, archived or stamped away by this audit",
    }


def diffcheck_correction(root: Path) -> dict[str, Any]:
    done = _git(root, "diff", "--check", BASE, AUDITED_HEAD)
    counts: Counter[str] = Counter()
    for line in done.stdout.splitlines():
        match = re.match(r"([^:]+):\d+: trailing whitespace\.$", line)
        if match:
            counts[match.group(1)] += 1
    generated_path = "docs/WAIVER-OWNER-D149-D211.md"
    evidence_counts = {path: count for path, count in sorted(counts.items()) if path != generated_path}
    unexpected = sorted(path for path in counts if not path.startswith(("docs/archive/objects/", "docs/observations/")) and path != generated_path)
    try:
        generated_current = (root / generated_path).read_text() == waiver_owner.render(waiver_owner.build(root))
    except Exception:
        generated_current = False
    return {
        "exit_code": done.returncode,
        "trailing_whitespace_findings": sum(counts.values()),
        "finding_counts_by_file": dict(sorted(counts.items())),
        "byte_preserved_evidence_findings": sum(evidence_counts.values()),
        "generated_markdown_findings": counts.get(generated_path, 0),
        "generated_file_is_current_rendering": generated_current,
        "unexpected_source_or_test_files": unexpected,
        "integration_report_sentence_is_false_in_letter": True,
        "corrected_successor_wording": (
            f"the audited whole-range diff-check exits {done.returncode}: {sum(evidence_counts.values())} findings are in byte-preserved evidence copies or archive objects, "
            f"and {counts.get(generated_path, 0)} are generated Markdown hard-line-break whitespace in the byte-current waiver owner page; "
            "neither class is cleaned by rewriting evidence or hand-editing generated output"
        ),
        "classification": "N1 corrected by precise classification; the whitespace is visible rather than hidden and no blanket diff-check pass is claimed",
    }


def pin_correction(root: Path) -> dict[str, Any]:
    test_rel = "tests/test_w24_verifier_integration_audit.py"
    text = (root / test_rel).read_text(encoding="utf-8")
    handoff_warns = "**The archive predates an integration:**" in (root / "docs/HANDOFF.md").read_text(encoding="utf-8")
    fixed_pin = "assert accretion[\"handoff_archive_predates_integration_visible\"] is True" in text
    agreement_only = "assert accretion[\"handoff_archive_predates_integration_visible\"] is handoff_warns" in text
    decisions = (root / "docs/DECISIONS.md").read_text(encoding="utf-8")
    decision_entry = "## D339 — Wave-27 verifier integration audit" in decisions and "the open decision record" in decisions
    return {
        "test_file": test_rel,
        "integrated_handoff_warns": handoff_warns,
        "fixed_integrated_pin_present": fixed_pin,
        "agreement_only_form_absent": not agreement_only,
        "decision_entry_added_by_this_lane": decision_entry,
        "classification": "N2's pin weakening is corrected in the test and openly recorded forward; the original wave-27 omission remains disclosed procedural history",
    }


def supply_chain_and_unrun_boundaries(root: Path) -> dict[str, Any]:
    makefile = (root / "Makefile").read_text(encoding="utf-8")
    validate_line = next((line for line in makefile.splitlines() if line.startswith("validate: ")), "")
    deterministic = (root / "scripts/check_deterministic_artifacts.py").read_text(encoding="utf-8")
    reports = _report_text(root, "vernier-verifier.md") + "\n" + _report_text(root, "vernier-integration.md")
    return {
        "npm_vulnerabilities_reported_by_verifier": {"total": 4, "high": 3, "critical": 1},
        "npm_audit_in_validate_target": "npm audit" in validate_line,
        "npm_ci_rerun_by_this_audit": False,
        "vulnerability_boundary_classification": "dependency-tree risk disclosed outside the validation gate; absence from validate is a boundary, not a clean supply-chain claim",
        "slow_or_heavy_not_run": {
            "SLOW_deterministic_half": "SLOW=1" in reports,
            "h2_replays": "h2-replay-S10k-U" in deterministic and "h2-replay-S10k-S" in deterministic,
            "dinov2_reextraction": "dinov2-reextraction" in deterministic,
            "mutation_suites": "mutation suites" in reports,
            "multi_clone_reproduction": "multi-clone reproduction" in reports,
        },
        "heavyweight_evidence_rerun_by_this_audit": False,
        "classification": "N4 and N5 remain honestly open boundaries; this audit neither hides nor claims to close them",
    }


def lane_snapshot_debt(root: Path) -> dict[str, Any]:
    release = (root / f"{EVIDENCE_DIR}/release-metadata-after-stats.log").read_text(encoding="utf-8")
    hf = (root / f"{EVIDENCE_DIR}/hf-publish-after-stats.log").read_text(encoding="utf-8")
    drift = (root / f"{EVIDENCE_DIR}/hf-plan-drift-after-stats.log").read_text(encoding="utf-8")
    focused = (root / f"{EVIDENCE_DIR}/snapshot-plan-red-pytest.log").read_text(encoding="utf-8")
    summary = re.search(r"(\d+) failed, (\d+) passed, (\d+) skipped in", focused)
    return {
        "release_metadata_refuses_after_stats_retake": "check-release-metadata: FAILING" in release,
        "hf_publish_refuses_after_stats_retake": "hf-publish check: FAIL" in hf,
        "drift_names_stats_decision_and_test_leaves": "`repo.n_decisions` 338 → 339, `repo.n_tests` 3119 → 3127" in drift,
        "build_inputs_unchanged_since_plan": "build inputs: unchanged since the plan's commit" in drift,
        "focused_snapshot_plan_test_summary": {"failed": int(summary.group(1)), "passed": int(summary.group(2)), "skipped": int(summary.group(3))} if summary else None,
        "snapshot_or_plan_retake_by_this_lane": False,
        "classification": "adding the audit's test file and decision entry lawfully retook space statistics; the resulting availability/publish-plan staleness is disclosed downstream integration debt, not concealed and not validation evidence",
    }


def machine_local_paths(root: Path) -> dict[str, Any]:
    rows = []
    for rel in (f"{REPORT_DIR}/vernier-verifier.md", f"{REPORT_DIR}/vernier-integration.md", f"{EVIDENCE_DIR}/focused-red-pytest.log"):
        text = (root / rel).read_text(encoding="utf-8")
        rows.append({"path": rel, "home_path_mentions": text.count("/home/ubuntu/"), "tmp_path_mentions": text.count("/tmp/")})
    return {
        "files": rows,
        "classification": "N3/N6 are bounded as machine-local citation residue: real paths are evidence provenance, not durable citations; no path is rewritten in byte-preserved evidence",
    }


def verifier_omissions(root: Path) -> dict[str, Any]:
    verifier = _report_text(root, "vernier-verifier.md")
    rows = [
        {"id": "W27-V1", "omission": "inherited-head validation, finisher log digests and preflight NO-GO not independently verified", "present": "Unverified by me: the `3dbcba3` validation" in verifier},
        {"id": "W27-V2", "omission": "waiver-rehearsal-preflight not checked", "present": "Not checked by me: `waiver-rehearsal-preflight`" in verifier},
        {"id": "W27-V3", "omission": "integration report lint result not checked because the report file was unavailable to the verifier", "present": "did not have the report as a file" in verifier},
        {"id": "W27-V4", "omission": "the three close-order rehearsals were not run", "present": "I did not run the rehearsals either" in verifier},
        {"id": "W27-V5", "omission": "slow deterministic half, h2 replays, DINOv2 re-extraction, mutation suites and multi-clone reproduction not run", "present": "not run by finisher or verifier" in verifier},
        {"id": "W27-V6", "omission": "finisher and verifier full validation logs remain machine-local", "present": "machine-local only" in verifier},
    ]
    return {
        "rows": rows,
        "all_present_in_authoritative_report": all(row["present"] for row in rows),
        "classification": "verifier omissions are explicit bounds on verification, not concealed contradictions; this audit does not invent the missing evidence",
    }


def build(root: Path) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "audited_head": AUDITED_HEAD,
        "base": BASE,
        "report_preservation": report_preservation(root),
        "integration_range": integration_range(root),
        "frozen_surface": frozen_surface(root),
        "evidence_files": evidence_files(root),
        "focused_red_reproduction": focused_red_reproduction(root),
        "close_and_archive_debt": close_and_archive_debt(root),
        "diffcheck_correction": diffcheck_correction(root),
        "pin_correction": pin_correction(root),
        "lane_snapshot_debt": lane_snapshot_debt(root),
        "supply_chain_and_unrun_boundaries": supply_chain_and_unrun_boundaries(root),
        "machine_local_paths": machine_local_paths(root),
        "verifier_omissions": verifier_omissions(root),
        "bottom_line": "wave 27 remains needs-fix: exact-head validation is red, close-order rehearsals are unrun, six hosted red runs are unledgered, wave-27 reports are not archive-closed, and the paper stamp is due; this packet corrects the diff-check classification and restores the integrated-tree pin without greenwashing any debt",
    }


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def render_md(record: dict[str, Any]) -> str:
    diff = record["diffcheck_correction"]
    close = record["close_and_archive_debt"]
    red = record["focused_red_reproduction"]
    npm = record["supply_chain_and_unrun_boundaries"]["npm_vulnerabilities_reported_by_verifier"]
    distribution = ", ".join(f"{path}: {count}" for path, count in red["failure_distribution_by_file"].items())
    archived = ", ".join(f"{name}: {str(value).lower()}" for name, value in close["wave27_reports_archived"].items())
    lines = [
        "# Wave-27 verifier/integration hostile audit",
        "",
        "Generated by `scripts/w27_verifier_integration_audit.py`. Procedural evidence only: it decides no owner question, closes no wave, ledgers no run, runs no rehearsal, and is not validation-green evidence.",
        "",
        "## Bottom line",
        "",
        record["bottom_line"] + ".",
        "",
        "## Independently recomputed boundaries",
        "",
        f"- Audited range `{record['base'][:12]}..{record['audited_head'][:12]}`: {record['integration_range']['commit_count']} commits, {record['integration_range']['merge_commit_count']} merges, {record['integration_range']['files_changed']} files, +{record['integration_range']['insertions']} / −{record['integration_range']['deletions']}; all ten accepted lane heads are ancestors: {str(record['integration_range']['all_ten_accepted_heads_are_ancestors']).lower()}.",
        f"- Frozen negative surface: {len(record['frozen_surface']['commits_touching_paths'])} commits touch the pinned frozen paths; scientific-surface net diff entries: {len(record['frozen_surface']['scientific_surface_files_changed'])}.",
        f"- Focused red reproduction: {red['failed_nodeid_count']} failed nodeids in the three named test files, distributed as {distribution}; the full suite was not rerun by this audit.",
        f"- Close debt: post-delete then runbook order present: {str(close['postdelete_then_runbook_order_present']).lower()}; strict red-history refusal present: {str(close['strict_red_history_refuses']).lower()}; all six reported hosted red runs absent from both committed ledgers: {str(close['all_six_absent']).lower()}.",
        f"- Archive/paper state: wave-27 report objects archived — {archived}; paper-stamp retake due: {str(close['paper_stamp_retake_due']).lower()}.",
        "",
        "## Corrections implemented",
        "",
        f"- N1 diff-check wording: the audited range exits {diff['exit_code']} with {diff['trailing_whitespace_findings']} findings — {diff['byte_preserved_evidence_findings']} in byte-preserved evidence/archive copies and {diff['generated_markdown_findings']} in the byte-current generated waiver-owner Markdown page. Evidence is not rewritten and generated output is not hand-edited.",
        "- N2 pin weakening: the wave-24 audit test again pins the integrated-tree archive-predates state instead of merely agreeing with either state.",
        "- N3 machine-local paths and N6 machine-local validation logs are classified as non-durable provenance residue, not erased or treated as portable citations.",
        f"- N4 remains bounded, not closed: the verifier reports {npm['total']} npm vulnerabilities ({npm['high']} high, {npm['critical']} critical), outside `make validate`; this audit does not rerun `npm ci` or claim supply-chain cleanliness.",
        "- N5 remains open: the slow deterministic half, h2 replays, DINOv2 re-extraction, mutation suites and multi-clone reproduction were not run.",
        "",
        "## Debt introduced by this correction lane",
        "",
        "The added focused audit tests and decision entry move the generated Space test and decision counts. The statistics file is retaken, and the preserved release-metadata/publish-plan checks now refuse until the normal read-only snapshot and Space-plan retakes happen on a committed tree; the focused three-file snapshot/plan test batch is preserved as red evidence. This lane does not run `make space`, does not hand-edit either generated snapshot, and does not represent that debt as close progress.",
        "",
        "## Verifier omissions kept visible",
        "",
    ]
    for row in record["verifier_omissions"]["rows"]:
        lines.append(f"- {row['id']}: {row['omission']}.")
    lines += [
        "",
        "Negative results, red test evidence, missing heavyweight evidence and verifier limits stay visible. Nothing here makes a red run green or excuses the three rehearsals.",
    ]
    return "\n".join(lines) + "\n"


def write(root: Path) -> None:
    record = build(root)
    (root / OUT_JSON).write_text(render_json(record), encoding="utf-8")
    (root / OUT_MD).write_text(render_md(record), encoding="utf-8")


def check(root: Path) -> list[str]:
    record = build(root)
    problems = []
    for rel, expected in ((OUT_JSON, render_json(record)), (OUT_MD, render_md(record))):
        path = root / rel
        if not path.is_file():
            problems.append(f"{rel} is missing")
        elif path.read_text(encoding="utf-8") != expected:
            problems.append(f"{rel} is not current; run `python3 scripts/w27_verifier_integration_audit.py --write`")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        if args.write:
            write(_ROOT)
            print(f"w27-verifier-integration-audit: wrote {OUT_JSON} and {OUT_MD}; NOT DECIDED")
            return 0
        problems = check(_ROOT)
    except AuditError as exc:
        print(f"w27-verifier-integration-audit: REFUSING: {exc}", file=sys.stderr)
        return 2
    for problem in problems:
        print(problem)
    if problems:
        return 1
    print("w27-verifier-integration-audit: current; NOT DECIDED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
