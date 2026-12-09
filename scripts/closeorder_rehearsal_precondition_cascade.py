"""Machine-readable admission preconditions for the three close-order rehearsals.

    python3 scripts/closeorder_rehearsal_precondition_cascade.py --write
    python3 scripts/closeorder_rehearsal_precondition_cascade.py --check
    python3 scripts/closeorder_rehearsal_precondition_cascade.py --admit [--validation-log FILE]

The wave-27 verifier found the close stopped because `make waiver-followup-rehearse`,
`make waiver-runbook-rehearse` and `python3 scripts/ci_held_owner_packet.py --rehearse-in-history`
had not been run, while exact-head validation was red. This module encodes the order and the
preconditions instead of improvising them. It never runs a rehearsal, never runs validation,
uses no network, writes no owner decision, and treats red or absent exact-head validation as a
stop condition in this worker lane.

`--admit` is the live, machine-readable gate an integration checkout can call after it has a
canonical `validation-log-v2` green exact-head log. `--write`/`--check` maintain the committed
baseline artifact; neither admits or starts execution.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ci_held_owner_packet as held_packet  # noqa: E402
import close_chain as cc  # noqa: E402
import heldrun_rehearsal_execution_readiness as held_readiness  # noqa: E402
import history_waiver_owner as owner  # noqa: E402
import postdelete_execution_readiness as postdelete_readiness  # noqa: E402
import validation_log  # noqa: E402
import waiver_rehearsal_chain as waiver_chain  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = Path("docs/observations/closeorder-precondition-cascade")
# One committed copy of the wave-27 verifier report (check-ci-observations: an observation is
# committed once): the hostile wave-27 audit files it; this packet reads the same bytes.
VERIFIER_REPORT = Path("docs/observations/w27-verifier-integration-audit/reports/vernier-verifier.md")
JSON_PATH = OUT_DIR / "precondition-cascade.json"
MD_PATH = OUT_DIR / "precondition-cascade.md"
SCHEMA = "vernier.closeorder-rehearsal-precondition-cascade/1"
GENERATED_BY = "python3 scripts/closeorder_rehearsal_precondition_cascade.py --write"
ACCEPTED_VALIDATION_COMMANDS = ("make validate", "make -k validate")

POSTDELETE_COMMAND = "make waiver-followup-rehearse"
RUNBOOK_COMMAND = "make waiver-runbook-rehearse"
HELDRUN_COMMAND = "python3 scripts/ci_held_owner_packet.py --rehearse-in-history"
REHEARSAL_COMMANDS = (POSTDELETE_COMMAND, RUNBOOK_COMMAND, HELDRUN_COMMAND)
REHEARSAL_VALIDATION_GATE_FILES = (
    "tests/test_ci_held_owner_packet.py",
    "tests/test_history_waiver_followup.py",
    "tests/test_history_waiver_owner.py",
)

POSTDELETE_COMMIT_PATHS = list(cc.FOLLOWUP)
RUNBOOK_COMMIT_PATHS = list(cc.OWNER)
WAIVER_PACKAGE_COMMIT_PATHS = list(cc.WAIVER_OWNER_PACKAGE)
HELDRUN_RETAKE_PATHS = list(held_readiness.RETAKE_PATHS)

GENERATOR_INPUTS = (
    "scripts/closeorder_rehearsal_precondition_cascade.py",
    "scripts/ci_held_owner_packet.py",
    "scripts/check_ci_observations.py",
    "scripts/close_chain.py",
    "scripts/dinov2_observations.py",
    "scripts/evidence_archive.py",
    "scripts/heldrun_rehearsal_execution_readiness.py",
    "scripts/history_waiver_cleanup.py",
    "scripts/history_waiver_followup.py",
    "scripts/history_waiver_owner.py",
    "scripts/owner_decision_dossier.py",
    "scripts/postdelete_execution_readiness.py",
    "scripts/snapshot_claims.py",
    "scripts/validation_log.py",
    "scripts/waiver_owner_decision_package.py",
    "scripts/waiver_rehearsal_chain.py",
)
EVALUATED_INPUTS = (
    str(VERIFIER_REPORT),
    "docs/DECISIONS.md",
    "docs/HANDOFF.md",
    "docs/HISTORY-WAIVER-CLEANUP.json",
    "docs/HISTORY-WAIVER-CLEANUP.md",
    "docs/HISTORY-WAIVER-FOLLOWUP.json",
    "docs/HISTORY-WAIVER-OWNER-CHECK.json",
    "docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.json",
    "docs/POSTDELETE-EXECUTION-READINESS.json",
    "docs/PRIVACY-CI.md",
    "scripts/secret_scan.py",
    held_packet.REHEARSAL,
)
# Records whose currency is a fact about the commit graph at HEAD and not about any tracked byte
# outside the record's own file. `make check-paper-stamp` asks whether provenance.tex names the
# newest commit that changed anything else (D111): every commit of this packet moves that answer
# and the stamp commit moves it back, so a committed packet that carried the live answer could
# never be byte-current on a stamped head. The committed packet therefore declares the record
# positional and does not carry its answer; `--admit` and the gate itself still ask it live.
HEAD_POSITIONAL_RECORDS: dict[str, dict[str, Any]] = {
    "paper-stamp": {
        "gate": "make check-paper-stamp",
        "why": (
            "the stamp names the newest commit that changed anything but paper/generated/provenance.tex (D111); "
            "committing this packet moves that commit and committing the stamp alone moves no byte this packet reads, "
            "so the answer is a property of the head, not of the packet's inputs"
        ),
        "asked_live_by": [
            "make check-paper-stamp",
            "python3 scripts/waiver_rehearsal_chain.py status --json",
            "python3 scripts/closeorder_rehearsal_precondition_cascade.py --admit",
        ],
        "recorded_here": False,
    },
}

FROZEN_INPUTS = (
    "docs/PRE-REGISTRATION.md",
    "docs/PREREG-V2.md",
    "docs/PREREG-V2.md.sha256",
    "docs/RUBRIC.md",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode())


def file_sha256(root: Path, rel: str) -> str:
    return sha256_bytes((root / rel).read_bytes())


def canonical(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip() or done.stdout.strip() or "git failed")
    return done.stdout.strip()


def parse_verifier_report(text: str) -> dict[str, Any]:
    """The machine-used facts of the committed wave-27 verifier report, extracted mechanically."""
    commit = re.search(r"^- Verified commit: `([0-9a-f]{40})`", text, re.M)
    classification = re.search(r"^\*\*Classification: (.+?)\*\*", text, re.M)
    blockers: list[dict[str, str]] = []
    in_blocking = False
    for line in text.splitlines():
        if line == "## 10. Blocking findings":
            in_blocking = True
            continue
        if in_blocking and line.startswith("## "):
            break
        match = re.match(r"^- \*\*(B\d+) — (.+?)\*\* (.+)$", line) if in_blocking else None
        if match:
            blockers.append({"id": match.group(1), "title": match.group(2), "text": match.group(3)})
    failing_validation_files: list[str] = []
    failure_marker = "The 11 failures:"
    if failure_marker in text:
        failure_section = text.split(failure_marker, 1)[1].split("## 6.", 1)[0]
        failing_validation_files = re.findall(r"^- `(tests/test_[^`]+)`", failure_section, re.M)
    bottom = ""
    marker = "## 13. Bottom line"
    if marker in text:
        bottom = text.split(marker, 1)[1].strip()
    missing = []
    if commit is None:
        missing.append("verified commit")
    if classification is None:
        missing.append("validation classification")
    if not blockers:
        missing.append("blocking findings")
    if not bottom:
        missing.append("bottom line")
    if not failing_validation_files:
        missing.append("failing validation test files")
    if missing:
        raise ValueError("the verifier report copy lacks " + ", ".join(missing))
    return {
        "verified_commit": commit.group(1) if commit else "",
        "validation_classification": classification.group(1) if classification else "",
        "blocking_findings": blockers,
        "failing_validation_files": failing_validation_files,
        "bottom_line": bottom,
        "says_no_green_exact_head_validation_exists": "No green exact-head validation exists" in text,
        "says_next_lawful_steps_are_the_rehearsals": "The next lawful steps are the three rehearsals" in bottom,
    }


def close_phase(key: str) -> Any:
    return next(phase for phase in cc.ORDER if phase.key == key)


def close_positions() -> dict[str, int]:
    return {phase.key: position for position, phase in enumerate(cc.ORDER, 1)}


def compact_drift(drift: dict[str, Any]) -> dict[str, Any]:
    return {
        "stale": drift["stale"],
        "programs": drift["programs"],
        "report_files": drift["report_files"],
        "report_fingerprint_recorded": drift["report_fingerprint_recorded"],
    }


@functools.lru_cache(maxsize=8)
def cached_chain_detect(root: Path) -> tuple[waiver_chain.Problems, set[str]]:
    """One process-local read of an offline status that cannot change while this command runs."""
    return waiver_chain.detect(root)


def chain_block(problems: waiver_chain.Problems, unusable: set[str]) -> dict[str, Any]:
    """The waiver chain's live answers, every step included."""
    return {
        "problems": problems,
        "unusable": sorted(unusable),
        "order": waiver_chain.order(problems, unusable),
        "step_contracts": [
            {
                "key": step.key,
                "command": step.command,
                "writes": list(step.writes),
                "after": list(step.after),
                "slow": step.slow,
                "network": step.network,
                "clean": step.clean,
                "current": not problems.get(step.key),
                "problems": problems.get(step.key, []),
            }
            for step in waiver_chain.STEPS
        ],
    }


def committed_chain_block(live: dict[str, Any]) -> dict[str, Any]:
    """The committed packet's projection of the live chain block: the same answers, except that a
    head-positional record's answer is declared not recorded instead of being carried. Pure, and
    by construction invariant under those records' live answers; nothing else is dropped."""
    problems = {key: list(value) for key, value in live["problems"].items() if key not in HEAD_POSITIONAL_RECORDS}
    contracts = []
    for row in live["step_contracts"]:
        if row["key"] in HEAD_POSITIONAL_RECORDS:
            row = {**row, "current": None, "problems": [], "head_positional": True}
        contracts.append(row)
    return {
        "problems": problems,
        "unusable": list(live["unusable"]),
        "order": waiver_chain.order(problems, set(live["unusable"])),
        "step_contracts": contracts,
        "head_positional_records": [{"key": key, **HEAD_POSITIONAL_RECORDS[key]} for key in sorted(HEAD_POSITIONAL_RECORDS)],
    }


def rehearsal_state(root: Path) -> dict[str, Any]:
    """Current input freshness and ordering facts, without executing any heavy step."""
    post_problems = owner.post_delete_rehearsal_problems(root)
    runbook_problems = owner.runbook_rehearsal_problems(root)
    retake_order = owner.retake_order(post_problems, runbook_problems)
    chain_problems, chain_unusable = cached_chain_detect(root)
    drift = held_packet.rehearsal_input_drift(root)
    held_findings, held_notes = held_packet.check(root)
    positions = close_positions()
    rows = []
    for key, command, problems, commit_paths in (
        ("post-delete-rehearsal", POSTDELETE_COMMAND, post_problems, POSTDELETE_COMMIT_PATHS),
        ("runbook-rehearsal", RUNBOOK_COMMAND, runbook_problems, RUNBOOK_COMMIT_PATHS),
    ):
        phase = close_phase(key)
        rows.append(
            {
                "key": key,
                "command": command,
                "close_chain_position": positions[key],
                "requires_records": list(phase.requires),
                "waiver_chain_after": list(waiver_chain.BY_KEY[key].after),
                "retakes_records": list(phase.retakes),
                "input_freshness": {
                    "current": not problems,
                    "problems": problems,
                    "meaning": "stale input is the retake trigger, not a reason to edit evidence in place",
                },
                "commit_paths_after_success": commit_paths,
                "executed_by_this_lane": False,
            }
        )
    held_key = "held-run-history-rehearsal"
    held_phase = close_phase(held_key)
    rows.append(
        {
            "key": held_key,
            "command": HELDRUN_COMMAND,
            "close_chain_position": positions[held_key],
            "requires_records": list(held_phase.requires),
            "retakes_records": list(held_phase.retakes),
            "input_freshness": {
                "current": not drift["stale"],
                "drift": compact_drift(drift),
                "packet_gate_findings": held_findings,
                "meaning": "stale fingerprinted input is the retake trigger; the readiness package's two-commit procedure is the only execution path",
            },
            "execution_readiness_package": str(held_readiness.MD_PATH),
            "two_commit_procedure": held_readiness.path_contract(),
            "bootstrap_commit_message": held_readiness.BOOTSTRAP_MESSAGE,
            "retake_commit_message": held_readiness.RETAKE_MESSAGE,
            "commit_paths_after_success": HELDRUN_RETAKE_PATHS,
            "executed_by_this_lane": False,
        }
    )
    return {
        "rehearsals": rows,
        "owner_retake_order": retake_order,
        "waiver_chain": chain_block(chain_problems, chain_unusable),
        "held_packet_notes": held_notes,
        "readiness_package_freshness": {
            "postdelete": {
                "path": str(postdelete_readiness.JSON_PATH),
                "check_problems": postdelete_readiness.check(root),
            },
            "heldrun": {
                "path": str(held_readiness.JSON_PATH),
                "check_problems": held_readiness.check(root),
            },
        },
        "close_chain_positions": {key: positions[key] for key in ("post-delete-rehearsal", "runbook-rehearsal", "waiver-owner-package", held_key)},
    }


def validation_log_blockers(text: str, *, current_head: str) -> list[dict[str, str]]:
    """Why a canonical validation log is not green exact-head evidence for `current_head`."""
    format_problems = validation_log.validate_text(text)
    if format_problems:
        return [{"id": "validation-log-malformed", "detail": problem} for problem in format_problems]
    provenance = validation_log.parse_provenance(text)
    if provenance is None:
        return [{"id": "validation-log-unparseable", "detail": "the envelope passed validation but did not parse"}]
    out: list[dict[str, str]] = []
    if provenance["rc"] != "0":
        out.append({"id": "exact-head-validation-red", "detail": f"the validation command exited {provenance['rc']}"})
    if provenance["head"] != current_head:
        out.append({"id": "validation-not-exact-head", "detail": "the log's head is not the commit being admitted"})
    if provenance["worktree"] != "clean":
        out.append({"id": "validation-worktree-dirty", "detail": "the log is evidence of a dirty worktree, not the clean commit"})
    if provenance["command"] not in ACCEPTED_VALIDATION_COMMANDS:
        out.append({"id": "validation-command-not-exact", "detail": "the command is not `make validate` or `make -k validate`"})
    if not provenance["python"].startswith("Python 3.11."):
        out.append({"id": "validation-python-not-3-11", "detail": f"the log used {provenance['python']}"})
    return out


def live_admission(root: Path, validation_path: Path | None) -> dict[str, Any]:
    """Live admission for integration. This function never executes the cascade it admits."""
    head = git(root, "rev-parse", "HEAD")
    blockers: list[dict[str, str]] = []
    if validation_path is None:
        blockers.append({"id": "exact-head-validation-evidence-missing", "detail": "no canonical validation log was supplied"})
    else:
        try:
            text = validation_path.read_text()
        except (OSError, UnicodeDecodeError) as exc:
            blockers.append({"id": "exact-head-validation-evidence-unreadable", "detail": str(exc)})
        else:
            blockers.extend(validation_log_blockers(text, current_head=head))
    dirty = [line for line in git(root, "status", "--porcelain").splitlines() if line]
    if dirty:
        blockers.append({"id": "worktree-dirty", "detail": f"{len(dirty)} tracked or untracked path(s) differ; the rehearsal clones the commit"})
    if not sys.version_info[:2] == (3, 11):
        blockers.append({"id": "admission-python-not-3-11", "detail": f"this admission ran under Python {sys.version_info.major}.{sys.version_info.minor}"})
    state = rehearsal_state(root)
    order = state["owner_retake_order"]
    if order["blocked"]:
        blockers.append({"id": "rehearsal-order-circular", "detail": order["why"]})
    chain_order = state["waiver_chain"]["order"]
    for key, detail in chain_order["blocked"].items():
        blockers.append({"id": "waiver-chain-step-blocked", "detail": f"{key}: {detail}"})
    for package, row in state["readiness_package_freshness"].items():
        for problem in row["check_problems"]:
            blockers.append({"id": f"{package}-readiness-package-stale", "detail": problem})
    order_violations = cc.violations(cc.ORDER)
    for problem in order_violations:
        blockers.append({"id": "close-order-model-violation", "detail": problem})
    return {
        "schema": "vernier.closeorder-rehearsal-admission/1",
        "head_commit": head,
        "admit": not blockers and bool(order["order"]),
        "nothing_owed": not blockers and not order["order"],
        "blockers": blockers,
        "retake_order": order,
        "waiver_chain_order": chain_order,
        "commands_this_admission_does_not_run": list(REHEARSAL_COMMANDS),
    }


def lawful_cascade() -> list[dict[str, Any]]:
    return [
        {
            "step": "admission",
            "command": "python3 scripts/closeorder_rehearsal_precondition_cascade.py --admit --validation-log <canonical-green-exact-head-validation.log>",
            "writes": [],
            "meaning": "the strict red-stop precondition of this lane, evaluated once before the cascade starts; a green log is admission evidence, not a rehearsal result, and the later rehearsal commits make a fresh final validation necessary rather than retroactively invalidating this admission",
        },
        {
            "step": "pre-rehearsal-input-freshness",
            "command": "python3 scripts/waiver_rehearsal_chain.py status --json",
            "writes": [],
            "meaning": "offline admission evidence that space-stats, removal-patch, cleanup-evidence, followup-clone and followup-github are current; if any is stale, retake exactly that prerequisite in waiver-chain order before the first rehearsal",
        },
        {
            "step": "post-delete-rehearsal",
            "command": POSTDELETE_COMMAND,
            "writes": POSTDELETE_COMMIT_PATHS,
            "commit_paths_exactly": POSTDELETE_COMMIT_PATHS,
        },
        {
            "step": "runbook-rehearsal",
            "command": RUNBOOK_COMMAND,
            "writes": RUNBOOK_COMMIT_PATHS,
            "commit_paths_exactly": RUNBOOK_COMMIT_PATHS,
        },
        {
            "step": "waiver-owner-package",
            "command": "make waiver-owner-d149-d211 && make check-waiver-owner-d149-d211",
            "writes": WAIVER_PACKAGE_COMMIT_PATHS,
            "commit_paths_exactly": WAIVER_PACKAGE_COMMIT_PATHS,
        },
        {
            "step": "held-run-history-rehearsal",
            "command": HELDRUN_COMMAND,
            "writes": HELDRUN_RETAKE_PATHS,
            "commit_paths_exactly": HELDRUN_RETAKE_PATHS,
            "meaning": "only inside the exact two-commit procedure of docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.md",
        },
    ]


def evaluate(root: Path) -> dict[str, Any]:
    report_text = (root / VERIFIER_REPORT).read_text()
    verifier = parse_verifier_report(report_text)
    state = rehearsal_state(root)
    state["waiver_chain"] = committed_chain_block(state["waiver_chain"])
    blockers = verifier["blocking_findings"]
    b1 = next((row for row in blockers if row["id"] == "B1"), None)
    b2 = next((row for row in blockers if row["id"] == "B2"), None)
    failing_files = verifier["failing_validation_files"]
    red_files_are_exactly_rehearsal_gates = bool(failing_files) and set(failing_files) == set(REHEARSAL_VALIDATION_GATE_FILES)
    strict_rule_deadlock = bool(red_files_are_exactly_rehearsal_gates and verifier["says_no_green_exact_head_validation_exists"])
    admission_blockers = []
    if b1 is not None:
        admission_blockers.append(
            {
                "id": "exact-head-validation-not-green",
                "evidence_id": "B1",
                "specific_blocker": b1["text"],
                "machine_rule": "admission needs a canonical validation-log-v2 with rc=0, worktree=clean, an accepted validate command, Python 3.11, and head equal to the integration checkout HEAD",
            }
        )
    retake_triggers = []
    for row in state["rehearsals"]:
        freshness = row["input_freshness"]
        if not freshness["current"]:
            if "problems" in freshness:
                detail = freshness["problems"]
            else:
                detail = freshness["packet_gate_findings"]
            retake_triggers.append({"id": row["key"], "command": row["command"], "specific_stale_inputs": detail})
    rehearsal_keys = {row["key"] for row in state["rehearsals"]}
    direct_prerequisite_keys = sorted(
        {key for row in state["rehearsals"] for key in (*row.get("waiver_chain_after", []), *row.get("requires_records", []))} - rehearsal_keys
    )
    chain_rows = state["waiver_chain"]["step_contracts"]
    prerequisite_freshness = [row for row in chain_rows if row["key"] in direct_prerequisite_keys]
    downstream_retakes = [
        {"id": row["key"], "command": row["command"], "specific_stale_inputs": row["problems"]}
        for row in chain_rows
        if row["problems"] and row["key"] not in rehearsal_keys and row["key"] not in direct_prerequisite_keys
    ]
    return {
        "schema": SCHEMA,
        "generated_by": GENERATED_BY,
        "purpose": (
            "encode the close-order rehearsal cascade, its strict validation precondition, input freshness and exact blockers; "
            "do not execute the rehearsals while exact validation is red or unproven"
        ),
        "validation_evidence": {
            "source": str(VERIFIER_REPORT),
            "source_sha256": sha256_text(report_text),
            "copy_provenance": {
                "authoritative_lane_input": "/home/ubuntu/repos/hillclimb-notes/w27-reports/vernier-verifier.md",
                "copied_byte_for_byte_before_generation": True,
                "note": "the machine-local input path is provenance, not a reproducibility requirement; the committed copy above is the byte-pinned artifact",
            },
            **verifier,
        },
        "strict_execution_policy": {
            "worker_lane_executes_rehearsals": False,
            "accepted_exact_head_green_evidence": {
                "format": validation_log.FORMAT,
                "rc": "0",
                "worktree": "clean",
                "commands": list(ACCEPTED_VALIDATION_COMMANDS),
                "python_prefix": "Python 3.11.",
                "head": "exactly the integration checkout HEAD at admission time",
            },
            "stop_rule": "red, malformed, dirty-worktree, wrong-head, wrong-command or absent validation evidence is a NO-GO for this lane",
            "ordering_tension": {
                "verifier_bottom_line_names_rehearsals_as_next": verifier["says_next_lawful_steps_are_the_rehearsals"],
                "worker_lane_forbids_execution_while_validation_is_red": True,
                "validation_red_test_files": failing_files,
                "validation_red_files_are_exactly_rehearsal_gates": red_files_are_exactly_rehearsal_gates,
                "strict_rule_deadlock_at_the_verified_baseline": strict_rule_deadlock,
                "resolution": "the artifact exposes the tension and decides neither side; integration/owner scope must reconcile it before execution",
            },
        },
        "machine_readable_ordering": {
            "owner_retake_order": state["owner_retake_order"],
            "close_chain_positions": state["close_chain_positions"],
            "lawful_cascade_after_green_validation": lawful_cascade(),
        },
        "input_freshness": {
            "rehearsals": state["rehearsals"],
            "waiver_chain": state["waiver_chain"],
            "readiness_packages": state["readiness_package_freshness"],
        },
        "blocker_specificity": {
            "b1_exact_validation": b1,
            "b2_close_stopped": b2,
            "validation_red_test_files": failing_files,
            "validation_red_files_are_exactly_rehearsal_gates": red_files_are_exactly_rehearsal_gates,
            "strict_rule_deadlock_at_the_verified_baseline": strict_rule_deadlock,
            "admission_blockers_at_the_verified_baseline": admission_blockers,
            "direct_prerequisite_freshness": prerequisite_freshness,
            "retake_triggers_not_execution_blockers": retake_triggers,
            "downstream_retakes_not_rehearsal_blockers": downstream_retakes,
        },
        "execution": {
            "postdelete_rehearsal_executed_by_this_lane": False,
            "runbook_rehearsal_executed_by_this_lane": False,
            "heldrun_in_history_rehearsal_executed_by_this_lane": False,
            "validation_executed_by_this_lane": False,
            "network_used_by_this_lane": False,
            "reason": "the lane supplies ordering, admission and freshness machinery only; the authoritative baseline validation evidence is red and no green exact-head canonical log exists here",
        },
        "not_decided_by_this_lane": ["owner", "waiver", "held-run", "publication", "deposit", "tag", "pull-request", "arXiv", "close"],
        "decision_entry_policy": "No docs/DECISIONS.md entry is added in this worker lane: appending one here would itself move the next-free-entry input freshness blocker of the post-delete rehearsal being described. Integration can record its ordinary content decision after the rehearsal-input problem has been repaired.",
        "frozen_inputs": {"protected_and_not_read": list(FROZEN_INPUTS), "written_or_edited": [], "membership_or_label_inputs_read": []},
        "negative_evidence_note": "the completed red validation remains red evidence; stale successful rehearsals remain evidence only of the commits they name; failed and interrupted rehearsals are not rewritten or laundered",
        "evaluated_input_digests": [{"path": rel, "sha256": file_sha256(root, rel)} for rel in EVALUATED_INPUTS],
        "generator_input_digests": [{"path": rel, "sha256": file_sha256(root, rel)} for rel in GENERATOR_INPUTS],
    }


def render(report: dict[str, Any]) -> str:
    lines = [
        "# Close-order rehearsal precondition cascade",
        "",
        "<!-- Rendered by scripts/closeorder_rehearsal_precondition_cascade.py from precondition-cascade.json. Do not edit. -->",
        "",
        "This packet is procedural admission machinery. It runs no validation and none of the three heavyweight rehearsals. It chooses no owner, waiver, held-run, publication, deposit, tag, pull-request, arXiv or close question.",
        "",
        "## Validation stop rule",
        "",
        f"The committed wave-27 verifier copy (`{report['validation_evidence']['source']}`, SHA-256 `{report['validation_evidence']['source_sha256']}`) is about `{report['validation_evidence']['verified_commit']}`. Its classification is **{report['validation_evidence']['validation_classification']}**",
        "",
    ]
    for row in report["validation_evidence"]["blocking_findings"]:
        lines.append(f"- **{row['id']} — {row['title']}** {row['text']}")
    lines.extend(
        [
            "",
            "Under this lane's strict rule, a rehearsal may be admitted only from a canonical `validation-log-v2` whose `rc` is zero, whose worktree was clean, whose command is `make validate` or `make -k validate`, whose Python is 3.11, and whose head is exactly the integration checkout HEAD at admission time. Red, absent or non-exact evidence is a NO-GO. The verifier's bottom line also names the rehearsals as the next lawful steps; that sequencing tension is exposed in the JSON and is not decided here.",
            "",
            f"The red validation files mechanically extracted from the report are {', '.join(f'`{path}`' for path in report['blocker_specificity']['validation_red_test_files'])}. Whether that set is exactly the rehearsal-freshness gates is `{str(report['blocker_specificity']['validation_red_files_are_exactly_rehearsal_gates']).lower()}`; whether the strict red-stop rule deadlocks at the verified baseline is `{str(report['blocker_specificity']['strict_rule_deadlock_at_the_verified_baseline']).lower()}`. This packet does not resolve that deadlock.",
            "",
            "## Encoded cascade after lawful admission",
            "",
        ]
    )
    for index, row in enumerate(report["machine_readable_ordering"]["lawful_cascade_after_green_validation"], 1):
        lines.append(f"{index}. **{row['step']}** — `{row['command']}`")
        if row.get("commit_paths_exactly"):
            lines.append(f"   - commit exactly: {', '.join(f'`{path}`' for path in row['commit_paths_exactly'])}")
        if row.get("meaning"):
            lines.append(f"   - {row['meaning']}")
        if row["step"] == "held-run-history-rehearsal":
            lines.append("   - the readiness package requires a bootstrap commit before this retake commit; the exact staged additions, modifications and deletion are in the JSON `two_commit_procedure` block")
    lines.extend(["", "## Input freshness and retake triggers", ""])
    for row in report["input_freshness"]["rehearsals"]:
        freshness = row["input_freshness"]
        lines.append(f"- `{row['command']}` at close-chain position {row['close_chain_position']}: input current: **{str(freshness['current']).lower()}**.")
        if "problems" in freshness:
            for problem in freshness["problems"]:
                lines.append(f"  - {problem}")
        else:
            drift = freshness["drift"]
            for kind in ("programs", "report_files"):
                for change_kind in ("changed", "added", "removed"):
                    for path in drift[kind][change_kind]:
                        lines.append(f"  - {kind[:-1]} {change_kind}: `{path}`")
            for finding in freshness["packet_gate_findings"]:
                lines.append(f"  - {finding}")
    lines.extend(["", "Direct pre-rehearsal inputs from the waiver chain:"])
    for row in report["blocker_specificity"]["direct_prerequisite_freshness"]:
        lines.append(f"- `{row['key']}` (`{row['command']}`): current **{str(row['current']).lower()}**" + (":" if row["problems"] else "."))
        for problem in row["problems"]:
            lines.append(f"  - {problem}")
    downstream = report["blocker_specificity"]["downstream_retakes_not_rehearsal_blockers"]
    if downstream:
        lines.extend(["", "Downstream close records already stale, but not blockers to starting the rehearsal cascade:"])
        for row in downstream:
            lines.append(f"- `{row['id']}` (`{row['command']}`)")
            for problem in row["specific_stale_inputs"]:
                lines.append(f"  - {problem}")
    positional = report["input_freshness"]["waiver_chain"]["head_positional_records"]
    if positional:
        lines.extend(["", "Head-positional close records, declared and not recorded here (asked live, never pinned by this packet):"])
        for row in positional:
            lines.append(f"- `{row['key']}` (`{row['gate']}`): {row['why']}.")
    lines.extend(
        [
            "",
            "These stale inputs are retake triggers, not permission to edit evidence in place. The readiness packages are byte-fixed-point inputs to execution; their live check problems are in the JSON.",
            "",
            "## Limits",
            "",
            "This artifact is not a rehearsal, validation evidence, a green claim or a close record. It does not convert failure or interruption evidence into success. Frozen pre-registration, rubric, membership and label inputs are neither read nor written by the lane logic. No decision entry is added here because that append would itself move the post-delete rehearsal's next-free-entry freshness blocker. The exact ordering tension between the worker lane's red-stop rule and the verifier's stated next steps remains visible for integration/owner resolution.",
            "",
        ]
    )
    return "\n".join(lines)


def write(root: Path) -> int:
    report = evaluate(root)
    (root / OUT_DIR).mkdir(parents=True, exist_ok=True)
    (root / JSON_PATH).write_text(canonical(report))
    (root / MD_PATH).write_text(render(report))
    print(f"closeorder-precondition-cascade: wrote {JSON_PATH} and {MD_PATH}; no rehearsal or validation executed.")
    return 0


def check(root: Path) -> int:
    report = evaluate(root)
    problems: list[str] = []
    if not (root / JSON_PATH).is_file() or (root / JSON_PATH).read_text() != canonical(report):
        problems.append(f"{JSON_PATH} is not the generated precondition cascade")
    if not (root / MD_PATH).is_file() or (root / MD_PATH).read_text() != render(report):
        problems.append(f"{MD_PATH} is not the rendering of {JSON_PATH}")
    for problem in problems:
        print(f"closeorder-precondition-cascade: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("closeorder-precondition-cascade: packet current; no rehearsal or validation executed.")
    return 0


def admit(root: Path, validation_path: Path | None) -> int:
    result = live_admission(root, validation_path)
    print(canonical(result), end="")
    return 0 if result["admit"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--admit", action="store_true")
    parser.add_argument("--validation-log", type=Path)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write:
        return write(root)
    if args.check:
        return check(root)
    return admit(root, args.validation_log)


if __name__ == "__main__":
    sys.exit(main())
