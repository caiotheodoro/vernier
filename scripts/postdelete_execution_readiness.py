"""Execution-readiness package for the real post-delete validation rehearsal.

    python3 scripts/postdelete_execution_readiness.py --write      # dependency-closed fixed-point rewrite
    python3 scripts/postdelete_execution_readiness.py --check      # byte-for-byte and input-pin check
    python3 scripts/postdelete_execution_readiness.py --preflight  # cheap local readiness only

The package binds the close-order position, the exact operator commands, the cascades those
commands make stale, the failure branch, the log layout and the resource budget of the one
heavyweight step: `history_waiver_followup.py rehearse-removal --validate`. It does not run
that step. The write side pins the transitive sibling-import dependency closure of its script
entry points, refuses a dependency mutation during regeneration, and admits only two consecutive
byte-identical writes. `--preflight` is deliberately limited to local facts and never invokes a
test suite, a rehearsal, a network read or `make validate`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import close_chain as cc  # noqa: E402
import history_waiver_followup as hwf  # noqa: E402
import post_delete_cascade as pdc  # noqa: E402
import postdelete_readiness_inputs  # noqa: E402

# Tests inspect the input module through this package. A plain assignment is an explicit
# export under strict mypy; `import ... as inputs` is only a private alias there.
inputs = postdelete_readiness_inputs
import secret_scan  # noqa: E402
import w21_interruption_evidence as w21ie  # noqa: E402
import waiver_interruption_evidence as wie  # noqa: E402
import waiver_second_interruption_evidence as wsie  # noqa: E402
import w24_postdelete_interruption_evidence as w24ie  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
JSON_PATH = inputs.JSON_PATH
MD_PATH = inputs.MD_PATH
SCHEMA = "vernier.postdelete_execution_readiness/1"
FULL_RUN = inputs.FULL_RUN

# Every command is written for bash in the integration checkout. Variables set in the first
# block are part of the command contract: later blocks use the same LOGDIR and do not rediscover it.
SETUP_COMMANDS = [
    'test "$(git rev-parse --is-inside-work-tree)" = true',
    'ROOT="$(git rev-parse --show-toplevel)"',
    'cd "$ROOT"',
    'START_HEAD12="$(git rev-parse --short=12 HEAD)"',
    'SESSION="$(date -u +%Y%m%dT%H%M%SZ)"',
    'LOGDIR="$ROOT/.git/postdelete-execution/$START_HEAD12-$SESSION"',
    'mkdir -p "$LOGDIR/gates"',
    'printf \'head=%s\\nstarted_utc=%s\\n\' "$(git rev-parse HEAD)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$LOGDIR/execution-context.txt"',
    'git status --porcelain > "$LOGDIR/status-before.txt"',
    'test ! -s "$LOGDIR/status-before.txt"',
    'python3 -c \'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 11) else "python3 is not Python 3.11")\'',
    'case ":${PYTHONPATH:-}:" in *:src:*) ;; *) export PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}" ;; esac',
    'GIT_BYTES="$(du -sB1 .git | cut -f1)"; OBJECT_BYTES="$GIT_BYTES"\nif test -f .git/objects/info/alternates; then\n  while IFS= read -r ALT; do\n    case "$ALT" in /*) ALTDIR="$ALT" ;; *) ALTDIR="$ROOT/.git/objects/$ALT" ;; esac\n    test ! -d "$ALTDIR" || OBJECT_BYTES=$((OBJECT_BYTES + $(du -sb "$ALTDIR" | cut -f1)))\n  done < .git/objects/info/alternates\nfi\nTREE_BYTES="$(git ls-files -z | xargs -0 du -cB1 -- 2>/dev/null | tail -n 1 | cut -f1)"; FREE_BYTES="$(df -B1 --output=avail . | tail -n 1 | tr -d \' \')"; MIN_BYTES=$((2 * OBJECT_BYTES + TREE_BYTES)); printf \'git_bytes=%s\\nobject_bytes_with_alternates=%s\\ntree_bytes=%s\\nfree_bytes=%s\\nscratch_copy_budget_bytes=%s\\n\' "$GIT_BYTES" "$OBJECT_BYTES" "$TREE_BYTES" "$FREE_BYTES" "$MIN_BYTES" > "$LOGDIR/resource-preflight.txt"; test "$FREE_BYTES" -ge "$MIN_BYTES"',
    'exec 9>"$LOGDIR/rehearsal.lock"',
    'flock -n 9',
    'python3 scripts/postdelete_execution_readiness.py --preflight',
    'python3 scripts/heavyweight_environment_contract.py --probe',
]

CHEAP_GATE_COMMANDS = [
    'make check-waiver-interruption-evidence > "$LOGDIR/gates/check-waiver-interruption-evidence.log" 2>&1',
    'make check-w21-waiver-interruption-evidence > "$LOGDIR/gates/check-w21-waiver-interruption-evidence.log" 2>&1',
    'make check-ci-runs-status > "$LOGDIR/gates/check-ci-runs-status.log" 2>&1',
    'make check-paper-rc-status > "$LOGDIR/gates/check-paper-rc-status.log" 2>&1',
    'make check-registered-boundaries > "$LOGDIR/gates/check-registered-boundaries.log" 2>&1',
    'make check-evidence-archive > "$LOGDIR/gates/check-evidence-archive.log" 2>&1',
    'make release-hygiene > "$LOGDIR/gates/release-hygiene.log" 2>&1',
    'make check-close-verifier-adversarial-audit > "$LOGDIR/gates/check-close-verifier-adversarial-audit.log" 2>&1',
    'make check-heavyweight-environment-contract > "$LOGDIR/gates/check-heavyweight-environment-contract.log" 2>&1',
    'python3 -m pytest -q -p no:cacheprovider tests/test_fuzz_registered_boundaries.py tests/test_close_verifier_adversarial_audit.py > "$LOGDIR/gates/w17-focused-tests.log" 2>&1',
]

PRE_REHEARSAL_RECORD_COMMANDS = [
    'make paper-read-accounts > "$LOGDIR/paper-read-accounts.log" 2>&1',
    'make space-stats > "$LOGDIR/space-stats.log" 2>&1',
    'python3 scripts/history_waiver_cleanup.py patch --write > "$LOGDIR/removal-patch.log" 2>&1',
]

PREFLIGHT_COMMANDS = [
    'make waiver-rehearsal-preflight RULE=equality-with-baseline LOG="$LOGDIR/postdelete-validate.log" > "$LOGDIR/preflight.log" 2>&1',
    'cat "$LOGDIR/preflight.log"',
    'make waiver-chain-narrow > "$LOGDIR/narrow-probe.log" 2>&1',
]

REHEARSAL_COMMANDS = [
    'python3 scripts/history_waiver_followup.py rehearse-removal --validate --keep-log "$LOGDIR/postdelete-validate.log" > "$LOGDIR/postdelete-wrapper.log" 2>&1',
    'rc=$?',
    'printf \'exit=%s\\n\' "$rc" | tee "$LOGDIR/postdelete-wrapper.exit"',
    'cat "$LOGDIR/postdelete-wrapper.log"',
]

SUCCESS_COMMANDS = [
    'test "$rc" -eq 0',
    'make waiver-followup-check > "$LOGDIR/post-rehearsal-check.log" 2>&1',
    'python3 scripts/waiver_rule_decision.py read-run docs/HISTORY-WAIVER-FOLLOWUP.json > "$LOGDIR/read-run.log" 2>&1',
    'git diff --check -- docs/HISTORY-WAIVER-FOLLOWUP.json docs/HISTORY-WAIVER-FOLLOWUP.md',
    'git add docs/HISTORY-WAIVER-FOLLOWUP.json docs/HISTORY-WAIVER-FOLLOWUP.md',
    'git commit -m "post-delete-rehearsal: retaken on final integration content" > "$LOGDIR/postdelete-commit.log" 2>&1',
]

FAILURE_COMMANDS = [
    'printf \'failure_or_interruption_exit=%s\\n\' "${rc:-missing}" >> "$LOGDIR/execution-context.txt"',
    'if git diff --quiet -- docs/HISTORY-WAIVER-FOLLOWUP.json docs/HISTORY-WAIVER-FOLLOWUP.md; then\n  printf \'no rewritten followup record to preserve\\n\' | tee "$LOGDIR/failure-preservation.txt"\nelse\n  FAILID="postdelete-failed-$(git rev-parse --short=12 HEAD)-$(date -u +%Y%m%dT%H%M%SZ)"\n  cp docs/HISTORY-WAIVER-FOLLOWUP.json "docs/observations/waiver-rehearsal/$FAILID.json"\n  printf \'%s\\n\' "docs/observations/waiver-rehearsal/$FAILID.json" | tee "$LOGDIR/failure-preservation.txt"\n  git diff -- docs/HISTORY-WAIVER-FOLLOWUP.json docs/HISTORY-WAIVER-FOLLOWUP.md > "$LOGDIR/failed-followup.diff"\n  git restore --source=HEAD -- docs/HISTORY-WAIVER-FOLLOWUP.json docs/HISTORY-WAIVER-FOLLOWUP.md\nfi',
    'git status --porcelain -- docs/HISTORY-WAIVER-FOLLOWUP.json docs/HISTORY-WAIVER-FOLLOWUP.md docs/observations/waiver-rehearsal | tee "$LOGDIR/failure-status.txt"',
]

CASCADE_COMMANDS = [
    'make waiver-runbook-rehearse > "$LOGDIR/runbook-rehearsal.log" 2>&1',
    'make waiver-owner-check > "$LOGDIR/runbook-check.log" 2>&1',
    'git diff --check -- docs/HISTORY-WAIVER-OWNER-CHECK.json docs/HISTORY-WAIVER-OWNER-CHECK.md',
    'git add docs/HISTORY-WAIVER-OWNER-CHECK.json docs/HISTORY-WAIVER-OWNER-CHECK.md',
    'git commit -m "runbook-rehearsal: retaken after post-delete rehearsal" > "$LOGDIR/runbook-commit.log" 2>&1',
    'make waiver-owner-d149-d211 > "$LOGDIR/waiver-owner-package.log" 2>&1',
    'make check-waiver-owner-d149-d211 > "$LOGDIR/waiver-owner-package-check.log" 2>&1',
    'git diff --check -- docs/WAIVER-OWNER-D149-D211.json docs/WAIVER-OWNER-D149-D211.md',
    'git add docs/WAIVER-OWNER-D149-D211.json docs/WAIVER-OWNER-D149-D211.md',
    'git commit -m "waiver-owner-package: retaken after post-delete rehearsal" > "$LOGDIR/waiver-owner-package-commit.log" 2>&1',
    'python3 scripts/postdelete_execution_readiness.py --check',
    'python3 scripts/close_chain.py status > "$LOGDIR/close-chain-status-after.log" 2>&1 || true',
    'cat "$LOGDIR/close-chain-status-after.log"',
]

REFUSAL_CONTROLS = [
    "refuse to start while any tracked file is dirty: the rehearsal tests HEAD as committed",
    "refuse to start when python3 is not Python 3.11 or PYTHONPATH does not contain src; the committed preflight asks the same two facts",
    "refuse to start when the heavyweight environment probe lacks a declared validation dependency; that is provisioning NO-GO evidence, never a scientific validation failure",
    "refuse to start when the shell flock is already held; never run two narrow probes, rehearsals or validations concurrently",
    "stop on preflight NO-GO; a GO without a baseline is a partial preflight and is not represented as a full-validation baseline",
    "stop on a nonzero narrowed probe; it is a probe, not evidence, and the full rehearsal is not started after it",
    "never wrap the full rehearsal in timeout and never stop it merely because it is silent or long; the committed run evidence warns that it shows little CPU while children work",
    "never delete, force-push, reset, rebase or rewrite the real remote branch; the only branch deletion in the rehearsal is inside its scratch remote",
    "never edit frozen inputs, labels, membership manifests, registered records or scientific result artifacts to make a gate pass",
    "do not require check-hf-publish or check-release-metadata to pass before the rehearsal: the D211 expectation is exactly that those snapshot gates fail on the scratch post-removal tree",
    "do not execute either heavyweight rehearsal in a worker-only lane merely because this package exists; the scope gate is the integration checkout at final integration content",
    "do not count the preserved wave-20 terminated make output as a rehearsal outcome: it is interruption evidence only and neither excuses nor negatively completes the retake",
    "do not count the preserved second wave-21 attempt as a rehearsal outcome: it is interruption evidence only and neither excuses nor negatively completes the retake",
    "do not count the preserved wave-24 worker attempt as a rehearsal outcome or current-content evidence: it is interruption evidence only at a wave-24 worker head and neither excuses nor negatively completes the retake",
]

ROLLBACK_CONTROLS = [
    "a zero wrapper exit plus a passing waiver-followup check is the only success branch; commit exactly the two followup files",
    "a nonzero wrapper exit is evidence, not a green result: preserve the rewritten JSON under docs/observations/waiver-rehearsal/ before restoring the two tracked followup files to HEAD",
    "an interruption before the record is rewritten has no record to preserve; keep the external logs, restore any partial tracked write, and return to content rather than guessing",
    "the committed wave-20 interruption bytes are the canonical example of that rule: they are preserved byte-for-byte and are never folded into the run ledger as a completed negative rehearsal",
    "the committed second wave-21 interruption bytes — the harvest and copies — are another canonical example of that rule: they are preserved byte-for-byte and are never folded into the run ledger as a completed negative rehearsal",
    "the committed wave-24 interruption bytes — the harvest and pre-heavy status copy — are a further canonical example: they are preserved byte-for-byte and are never folded into the run ledger as a completed negative rehearsal",
    "git restore is permitted only for the two uncommitted followup artifacts in the failure branch; never use reset, rebase or a pushed-history rewrite as rollback",
    "a failure observation committed under docs/observations/waiver-rehearsal/ is content and sends the close back to the content phase; it is never folded into the committed rehearsal record as a pass",
]

NON_CLAIMS = [
    "this package is not evidence that the wave-17 or wave-18 content has been rehearsed",
    "the narrowed probe is not a rehearsal and says nothing about gates or test files it did not run",
    "the resource figures are a scheduling budget derived from committed historical evidence, not a measurement of the future run",
    "a successful rehearsal does not close the integration, validate the pushed candidate, ledger red hosted runs, decide the waiver owner question or decide any scientific question",
    "this package does not execute the heavyweight rehearsals itself and does not convert the interrupted wave-20 attempt, the second wave-21 interrupted attempt or the wave-24 interrupted worker attempt into negative or positive completion evidence",
]


class ReadinessError(RuntimeError):
    """A regeneration control fired; the package it leaves is not admitted as current."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(root: Path, rel: Path) -> str:
    return sha256_bytes((root / rel).read_bytes())


def _shell_out(root: Path, *argv: str) -> tuple[int, str]:
    done = subprocess.run(list(argv), cwd=root, capture_output=True, text=True, check=False)
    return done.returncode, done.stdout.strip()


def _seconds_iso(start: str, end: str) -> int:
    first = datetime.fromisoformat(start.replace("Z", "+00:00"))
    second = datetime.fromisoformat(end.replace("Z", "+00:00"))
    return int((second - first).total_seconds())


def _commit_if_moved_command(paths: tuple[str, ...], message: str) -> str:
    # The close model uses `path#part` for a write narrower than a file. Git needs the file.
    paths = tuple(dict.fromkeys(path.split("#", 1)[0] for path in paths))
    joined = " ".join(paths)
    return f'if ! git diff --quiet -- {joined}; then git add {joined} && git commit -m "{message}"; fi'


def _pre_rehearsal_commit_command() -> str:
    return _commit_if_moved_command(tuple(cc.PAPER_ACCOUNTS_PHASE.writes) + tuple(cc.SPACE_STATS.writes) + tuple(cc.REMOVAL_PATCH.writes), "close: retake pre-rehearsal records")


def _phase_excerpt() -> list[dict[str, Any]]:
    wanted = ("content", "paper-read-accounts", "space-stats", "removal-patch", "post-delete-rehearsal", "runbook-rehearsal", "waiver-owner-package", "held-run-history-rehearsal", "close-verifier-adversarial-audit", "push-1")
    positions = {phase.key: index for index, phase in enumerate(cc.ORDER, 1)}
    return [
        {"position": positions[key], "phase": key, "command": next(p.command for p in cc.ORDER if p.key == key)}
        for key in wanted
    ]


def _interruption_evidence(root: Path) -> dict[str, Any]:
    """The preserved wave-20 terminated attempt, read through its own generated evidence object.

    Every truth value stays in the observation artifact under `docs/observations/`; this
    top-level readiness JSON carries the classification and rule as strings so the readiness
    package does not gain a new dated-snapshot boolean surface.
    """
    observed = json.loads((root / inputs.W20_INTERRUPTED_RUN).read_text())
    log_bytes = (root / inputs.W20_INTERRUPTED_LOG).read_bytes()
    return {
        "artifact": str(inputs.W20_INTERRUPTED_RUN),
        "artifact_sha256": _sha256_file(root, inputs.W20_INTERRUPTED_RUN),
        "log": str(inputs.W20_INTERRUPTED_LOG),
        "log_sha256": sha256_bytes(log_bytes),
        "log_bytes": len(log_bytes),
        "classification": observed["classification"],
        "evidence_kind": observed["reading"]["evidence_kind"],
        "completion_reading": "Neither a positive nor a negative completion; no completed record write is evidenced",
        "preservation_rule": observed["preservation_rule"],
        "retake_consequence": observed["retake_consequence"],
        "contrast": "The wave-19 record under docs/observations/waiver-rehearsal/w19-failed-HISTORY-WAIVER-FOLLOWUP.json is completed negative evidence; the wave-20 terminated make output is interruption evidence only",
    }


def _w21_interruption_evidence(root: Path) -> dict[str, Any]:
    """The adversarial lane's independently harvested classification of the same second wave-21 attempt."""
    observed = json.loads((root / inputs.W21_INTERRUPTED_RUN).read_text())
    harvest_bytes = (root / inputs.W21_INTERRUPTED_HARVEST).read_bytes()
    return {
        "artifact": str(inputs.W21_INTERRUPTED_RUN),
        "artifact_sha256": _sha256_file(root, inputs.W21_INTERRUPTED_RUN),
        "harvest": str(inputs.W21_INTERRUPTED_HARVEST),
        "harvest_sha256": sha256_bytes(harvest_bytes),
        "harvest_bytes": len(harvest_bytes),
        "classification": observed["classification"],
        "evidence_kind": observed["reading"]["evidence_kind"],
        "completion_reading": "Neither a positive nor a negative completion; no completed record write is evidenced",
        "preservation_rule": observed["preservation_rule"],
        "retake_consequence": observed["retake_consequence"],
        "contrast": "The first wave-21 post-delete rehearsal is completed negative evidence at an intermediate head; the second wave-21 attempt is interruption evidence only",
    }


def _second_interruption_evidence(root: Path) -> dict[str, Any]:
    """The preserved second wave-21 attempt, read through its own generated evidence object."""
    observed = json.loads((root / inputs.W21_SECOND_INTERRUPTED_RUN).read_text())
    harvest_bytes = (root / inputs.W21_SECOND_INTERRUPTED_HARVEST).read_bytes()
    stdout_bytes = (root / inputs.W21_SECOND_INTERRUPTED_STDOUT).read_bytes()
    preflight_bytes = (root / inputs.W21_SECOND_INTERRUPTED_PREFLIGHT).read_bytes()
    return {
        "artifact": str(inputs.W21_SECOND_INTERRUPTED_RUN),
        "artifact_sha256": _sha256_file(root, inputs.W21_SECOND_INTERRUPTED_RUN),
        "harvest": str(inputs.W21_SECOND_INTERRUPTED_HARVEST),
        "harvest_sha256": sha256_bytes(harvest_bytes),
        "harvest_bytes": len(harvest_bytes),
        "stdout": str(inputs.W21_SECOND_INTERRUPTED_STDOUT),
        "stdout_sha256": sha256_bytes(stdout_bytes),
        "stdout_bytes": len(stdout_bytes),
        "preflight": str(inputs.W21_SECOND_INTERRUPTED_PREFLIGHT),
        "preflight_sha256": sha256_bytes(preflight_bytes),
        "preflight_bytes": len(preflight_bytes),
        "harvested_at_utc": observed["harvested_at_utc"],
        "classification": observed["classification"],
        "evidence_kind": observed["reading"]["evidence_kind"],
        "completion_reading": "Neither a positive nor a negative completion; no completed record write is evidenced",
        "preservation_rule": observed["preservation_rule"],
        "retake_consequence": observed["retake_consequence"],
        "contrast": "The first wave-21 post-delete rehearsal is completed negative evidence at an intermediate head; the second wave-21 attempt at the final head is interruption evidence only",
    }


def _w24_interruption_evidence(root: Path) -> dict[str, Any]:
    """The preserved wave-24 worker attempt, read through its own generated evidence object."""
    observed = json.loads((root / inputs.W24_INTERRUPTED_RUN).read_text())
    harvest_bytes = (root / inputs.W24_INTERRUPTED_HARVEST).read_bytes()
    status_bytes = (root / inputs.W24_INTERRUPTED_STATUS).read_bytes()
    return {
        "artifact": str(inputs.W24_INTERRUPTED_RUN),
        "artifact_sha256": _sha256_file(root, inputs.W24_INTERRUPTED_RUN),
        "harvest": str(inputs.W24_INTERRUPTED_HARVEST),
        "harvest_sha256": sha256_bytes(harvest_bytes),
        "harvest_bytes": len(harvest_bytes),
        "status_before": str(inputs.W24_INTERRUPTED_STATUS),
        "status_before_sha256": sha256_bytes(status_bytes),
        "status_before_bytes": len(status_bytes),
        "harvested_at_utc": observed["harvested_at_utc"],
        "attempt_head": observed["parse"]["attempt_head"],
        "worker_branch": observed["parse"]["worker_branch"],
        "classification": observed["classification"],
        "interruption_stage": observed["interruption_stage"],
        "evidence_kind": observed["reading"]["evidence_kind"],
        "completion_reading": "Neither a positive nor a negative completion; no completed record write is evidenced",
        "preservation_rule": observed["preservation_rule"],
        "retake_consequence": observed["retake_consequence"],
        "contrast": "The wave-24 attempt is interruption evidence at worker-branch content only; it is not a rehearsal of the current integration content and not a completed negative result",
    }


def _retake_contract() -> dict[str, Any]:
    """The commit-boundary order this package exists to make executable.

    The order is the one encoded in `close_chain.ORDER` and explained by
    `history_waiver_owner.retake_order`: the post-delete rehearsal may run while the runbook
    record is merely stale, but the runbook rehearsal's pasted preflight cannot be current
    until the post-delete record has been retaken and committed.
    """
    positions = {row["phase"]: row["position"] for row in _phase_excerpt()}
    return {
        "scope_gate": "Execute the heavyweight units only in the integration checkout after the final integration content and pre-rehearsal records are committed; preparing or regenerating this package is not execution",
        "lawful_order_proof": "The runbook rehearsal's step 1 is the preflight and needs the post-delete record of the current removal edit; the post-delete rehearsal's scratch validation needs only an existing runbook record with no failed step, so post-delete lawfully precedes runbook when both are stale",
        "ordered_units": [
            {
                "unit": "pre-rehearsal records",
                "command_block": "pre_rehearsal_record_retakes",
                "commit_boundary": "commit exactly the declared paper-account, Space-statistics and removal-patch files if they moved, before any heavyweight rehearsal",
                "close_phases": ["paper-read-accounts", "space-stats", "removal-patch"],
            },
            {
                "unit": "post-delete rehearsal",
                "command_block": "the_one_full_rehearsal",
                "close_phase_position": positions["post-delete-rehearsal"],
                "commit_boundary": "on success, commit exactly docs/HISTORY-WAIVER-FOLLOWUP.json and docs/HISTORY-WAIVER-FOLLOWUP.md before starting the runbook rehearsal; on failure or interruption follow the preservation branch and stop",
            },
            {
                "unit": "runbook rehearsal",
                "command_block": "ordered_cascade_after_success",
                "close_phase_position": positions["runbook-rehearsal"],
                "commit_boundary": "commit exactly docs/HISTORY-WAIVER-OWNER-CHECK.json and docs/HISTORY-WAIVER-OWNER-CHECK.md before regenerating the waiver owner package",
            },
            {
                "unit": "waiver owner package",
                "command_block": "ordered_cascade_after_success",
                "close_phase_position": positions["waiver-owner-package"],
                "commit_boundary": "commit exactly docs/WAIVER-OWNER-D149-D211.json and docs/WAIVER-OWNER-D149-D211.md, then hand control back to close_chain.py status",
            },
        ],
        "owner_dossier_boundary": "The owner-decision dossier is deliberately outside the pre-push heavyweight retake: it hash-pins snapshot evidence retaken later, and the close order retakes it after those snapshots rather than hiding its interim staleness",
        "stop_condition": "After the waiver owner package commit, stop and ask close_chain.py status; this package does not push, retake snapshots, ledger hosted runs or close the integration",
    }


def _cascades() -> dict[str, Any]:
    return {
        "final_content_entry": {
            "paths_changed": ["docs/DECISIONS.md"],
            **cc.impact(["docs/DECISIONS.md"]),
            "meaning": "a final integration entry makes the Space statistics, paper accounts and the post-delete rehearsal stale before the rehearsal starts; retake exactly the pre-rehearsal records first",
        },
        "postdelete_record_written": {
            "paths_changed": list(cc.FOLLOWUP),
            **cc.impact(list(cc.FOLLOWUP)),
            "meaning": "the rehearsal output directly invalidates the runbook rehearsal, waiver owner package and owner dossier; the close order retakes the first two, then the held-run phase restores the packet/dossier byte bindings before push-1 and the dossier is retaken again in its post-snapshot phase",
        },
        "runbook_record_written": {
            "paths_changed": list(cc.OWNER),
            **cc.impact(list(cc.OWNER)),
            "meaning": "the runbook retake invalidates the owner dossier and the broad close tail; it does not require another post-delete rehearsal, but the held-run phase still restores the packet/dossier byte bindings before the pre-push audit",
        },
        "waiver_owner_package_written": {
            "paths_changed": list(cc.WAIVER_OWNER_PACKAGE),
            **cc.impact(list(cc.WAIVER_OWNER_PACKAGE)),
            "meaning": "the owner package is an input to the owner dossier; the held-run phase restores its packet byte bindings before push-1, and the final dossier remains to be retaken after the publish-plan, availability and continuity records",
        },
        "inside_the_scratch_removal": {
            "cascade_model": pdc.plan(),
            "meaning": "apply-removal itself retakes the generated cascade on the tree the removal leaves; this is inside the rehearsal and is not the same as the integration checkout's later owner-dossier phase",
        },
    }


def _resource_budget(root: Path) -> dict[str, Any]:
    full = json.loads((root / FULL_RUN).read_text())
    elapsed = _seconds_iso(full["started_utc"], full["ended_utc"])
    return {
        "historical_evidence": {
            "file": str(FULL_RUN),
            "sha256": _sha256_file(root, FULL_RUN),
            "head_commit": full["head_commit"],
            "python": full["python"],
            "started_utc": full["started_utc"],
            "ended_utc": full["ended_utc"],
            "elapsed_seconds": elapsed,
            "wrapper_exit": full["wrapper_exit"],
        },
        "wall_clock": {
            "scheduling_reservation_seconds": elapsed * 2,
            "basis": "twice the measured start-to-end seconds of the committed completed full-run evidence file; a reservation for shared-machine contention and added content, not a timeout and never a kill signal",
            "applies_to": "the full rehearsal step only; the cheap gates, preflight, narrowed probe and cascade retakes are additional time for which no committed measurement is invented",
            "hard_timeout": "none: do not stop the rehearsal from outside merely because this budget is exhausted; inspect the preserved logs and process state first",
        },
        "processes": {
            "operator_shells": 1,
            "concurrent_rehearsals_or_validations": 0,
            "control": "the shell flock in the setup block; the package adds no parallelism of its own and does not constrain child processes beyond the repository's own commands",
        },
        "disk": {
            "preflight_formula": "free_bytes >= 2 * bytes(.git plus object alternates) + bytes(tracked checkout files)",
            "why": "the rehearsal builds one bare scratch copy of the refs and one non-local scratch clone with a checkout; object alternates are counted because a shared clone hides them outside .git. This is a conservative scratch-copy bound, not a promise that validation needs no more",
        },
        "memory": "no committed memory measurement exists; none is invented here",
        "not_included": "an optional complete baseline validation of the pre-removal commit would be a second full validation and is outside this package's minimum execution path",
    }


def authority_input_paths(root: Path) -> tuple[Path, ...]:
    """The current dependency-closed input surface under `root`."""
    return inputs.authority_input_paths(root)


def _authority_rows(root: Path) -> list[dict[str, str]]:
    return [{"path": str(path), "sha256": _sha256_file(root, path)} for path in authority_input_paths(root)]


def _authority_fingerprint(root: Path) -> str:
    return json.dumps(_authority_rows(root), sort_keys=True)


def authority_pin_drift(root: Path) -> list[str]:
    """Exactly which authority-input pins of the committed JSON are not of this tree.

    This diagnostic reads the committed artifact as evidence and compares its pin table with
    the dependency closure computed now. It is deliberately more specific than the byte check:
    a merge that moves `Makefile`, `close_chain.py`, or a transitive history script is named by
    path rather than hidden inside one whole-file JSON diff.
    """
    path = root / JSON_PATH
    if not path.exists():
        return [f"{JSON_PATH} is missing"]
    try:
        committed = json.loads(path.read_text())
        rows = committed["authority_inputs"]
        old = {str(row["path"]): str(row["sha256"]) for row in rows}
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return [f"{JSON_PATH} has no readable authority-input pin table: {exc}"]
    new = {row["path"]: row["sha256"] for row in _authority_rows(root)}
    problems: list[str] = []
    for rel in sorted(set(old) & set(new)):
        if old[rel] != new[rel]:
            problems.append(f"authority input pin is stale: {rel} (committed {old[rel]}, current {new[rel]})")
    for rel in sorted(set(new) - set(old)):
        problems.append(f"authority input is missing from the committed pin table: {rel}")
    for rel in sorted(set(old) - set(new)):
        problems.append(f"committed pin table names a path outside the current dependency surface: {rel}")
    return problems


def _dependency_contract(root: Path) -> dict[str, Any]:
    paths = authority_input_paths(root)
    return {
        "script_entrypoints": [str(path) for path in inputs.SCRIPT_ENTRYPOINTS],
        "non_script_inputs": [str(path) for path in inputs.NON_SCRIPT_INPUTS],
        "outputs": [str(path) for path in inputs.OUTPUTS],
        "input_count": len(paths),
        "discovery": "the script inputs are the transitive closure of repository sibling imports reachable from the entry points; Makefile and the committed full-run evidence are explicit non-script inputs",
        "fixed_point": "`--write` regenerates twice, refuses if an authority input moves during either write, and admits the package only when the second write moves no output byte and the check is clean",
    }


def _expectations() -> dict[str, Any]:
    return {
        "validate_targets_failed_exactly": [*hwf.SNAPSHOT_GATES, "test"],
        "required_test_files_failed": list(hwf.REQUIRED_SNAPSHOT_TESTS),
        "conditional_test_files": list(hwf.CONDITIONAL_SNAPSHOT_TESTS),
        "conditional_rule": hwf.RULE,
        "tracked_files_written_by_validate": [],
        "snapshot_stale_file_named_exactly": [hwf.SPACE_STATS],
        "wrapper_exit_meaning": {
            "0": "every rehearsal step, including the expected post-removal validation shape, was as expected; continue on the success branch",
            "1": "the run reached its end and wrote a record that does not hold; preserve it as failed evidence",
            "2": "the harness could not run or hit an internal refusal; preserve logs, inspect before any rerun",
        },
        "validate_exit_is_not_the_verdict": "make -k validate is expected to exit nonzero inside the scratch tree because the two snapshot gates fail; the rehearsal verdict is the step-by-step record, not that exit code alone",
    }


def record(root: Path) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/postdelete_execution_readiness.py --write",
        "purpose": "exact integration close-order retake package for the real full post-delete validation rehearsal and the runbook rehearsal that lawfully follows it; the worker that wrote it did not run either rehearsal",
        "authority_inputs": _authority_rows(root),
        "dependency_contract": _dependency_contract(root),
        "prior_interrupted_attempt": _interruption_evidence(root),
        "wave21_interrupted_attempt": _w21_interruption_evidence(root),
        "second_prior_interrupted_attempt": _second_interruption_evidence(root),
        "wave24_interrupted_attempt": _w24_interruption_evidence(root),
        "close_order_retake_contract": _retake_contract(),
        "close_order_excerpt": _phase_excerpt(),
        "execution_commands": {
            "setup_lock_logs_and_resources": SETUP_COMMANDS,
            "pre_rehearsal_record_retakes": [*PRE_REHEARSAL_RECORD_COMMANDS, _pre_rehearsal_commit_command(), 'git status --porcelain > "$LOGDIR/status-after-prerecords.txt"', 'test ! -s "$LOGDIR/status-after-prerecords.txt"'],
            "cheap_gates_before_the_long_run": CHEAP_GATE_COMMANDS,
            "preflight_and_narrowed_probe": PREFLIGHT_COMMANDS,
            "the_one_full_rehearsal": REHEARSAL_COMMANDS,
            "success_branch": SUCCESS_COMMANDS,
            "failure_or_interruption_branch": FAILURE_COMMANDS,
            "ordered_cascade_after_success": CASCADE_COMMANDS,
        },
        "expected_stale_cascades": _cascades(),
        "expected_rehearsal_observation": _expectations(),
        "resource_budget": _resource_budget(root),
        "durable_log_layout": {
            "root": ".git/postdelete-execution/$START_HEAD12-$SESSION/ (both shell variables are set by the setup block; .git is intentionally outside the work tree for the preflight's keep-log rule)",
            "files": [
                "execution-context.txt", "status-before.txt", "resource-preflight.txt", "rehearsal.lock", "gates/*.log",
                "paper-read-accounts.log", "space-stats.log", "removal-patch.log", "preflight.log", "narrow-probe.log",
                "postdelete-validate.log", "postdelete-wrapper.log", "postdelete-wrapper.exit", "post-rehearsal-check.log", "read-run.log",
                "failure-preservation.txt", "failed-followup.diff", "failure-status.txt", "runbook-rehearsal.log", "runbook-check.log",
                "waiver-owner-package.log", "waiver-owner-package-check.log", "close-chain-status-after.log",
            ],
            "retention": "do not delete before the integration close is finished; failure evidence that must be cited is copied into docs/observations/waiver-rehearsal/ by the failure branch rather than left only under .git",
        },
        "refusal_controls": REFUSAL_CONTROLS,
        "rollback_controls": ROLLBACK_CONTROLS,
        "non_claims": NON_CLAIMS,
    }


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def _commands(lines: list[str], commands: list[str]) -> None:
    lines.append("```bash")
    lines.extend(commands)
    lines.append("```")
    lines.append("")


def render_md(record: dict[str, Any]) -> str:
    lines = [
        "# Post-delete validation rehearsal: integration execution readiness",
        "",
        f"Generated by `python3 scripts/postdelete_execution_readiness.py --write` from `{JSON_PATH}`'s inputs; do not edit. `tests/test_postdelete_execution_readiness.py` holds this file and the JSON byte for byte.",
        "",
        "**This is an execution package, not evidence of execution.** No real post-delete validation rehearsal was run to produce it. It exists because the wave-17 verifier's B4 evidence was intentionally absent; the wave-20 verifier's B4 then found the same operational chain stale after the removal edit and the prior in-process rehearsal terminated rather than completed.",
        "",
        "## Dependency-closed regeneration",
        "",
    ]
    dep = record["dependency_contract"]
    lines += [
        f"- script entry points: {', '.join(f'`{x}`' for x in dep['script_entrypoints'])}",
        f"- explicit non-script inputs: {', '.join(f'`{x}`' for x in dep['non_script_inputs'])}",
        f"- dependency surface: {dep['input_count']} files. {dep['discovery']}.",
        f"- fixed point: {dep['fixed_point']}.",
        "",
        "The JSON's `authority_inputs` table is the byte-pin table produced by that dependency closure. A composition that edits any one of those files — including a transitive sibling import added after this package was first written — makes the committed package stale; regeneration is the fixed-point write above, never a hand edit of the hash table.",
        "",
        "## Prior interrupted attempt, preserved as interruption",
        "",
    ]
    interrupted = record["prior_interrupted_attempt"]
    lines += [
        f"The wave-20 wrapper bytes are committed at `{interrupted['log']}` ({interrupted['log_bytes']} bytes, sha256 `{interrupted['log_sha256']}`) and classified by `{interrupted['artifact']}` as `{interrupted['classification']}` / `{interrupted['evidence_kind']}`. {interrupted['completion_reading']}.",
        "",
        interrupted["preservation_rule"] + ".",
        "",
        interrupted["contrast"] + ".",
        "",
        interrupted["retake_consequence"] + ".",
        "",
    ]
    w21 = record["wave21_interrupted_attempt"]
    lines += [
        "## Independent wave-21 interruption classification, preserved as interruption",
        "",
        f"The adversarial lane's harvest is committed at `{w21['harvest']}` ({w21['harvest_bytes']} bytes, sha256 `{w21['harvest_sha256']}`). `{w21['artifact']}` independently classifies the same attempt as `{w21['classification']}` / `{w21['evidence_kind']}`. {w21['completion_reading']}.",
        "",
        w21["contrast"] + ".",
        "",
    ]
    second = record["second_prior_interrupted_attempt"]
    lines += [
        "## Second wave-21 interrupted attempt, preserved as interruption",
        "",
        f"The second wave-21 harvest is committed at `{second['harvest']}` ({second['harvest_bytes']} bytes, sha256 `{second['harvest_sha256']}`), with the empty stdout copy at `{second['stdout']}` ({second['stdout_bytes']} bytes, sha256 `{second['stdout_sha256']}`). `{second['artifact']}` classifies the attempt as `{second['classification']}` / `{second['evidence_kind']}`. {second['completion_reading']}.",
        "",
        second["preservation_rule"] + ".",
        "",
        second["contrast"] + ".",
        "",
        second["retake_consequence"] + ".",
        "",
    ]
    w24 = record["wave24_interrupted_attempt"]
    lines += [
        "## Wave-24 interrupted worker attempt, preserved as interruption",
        "",
        f"The wave-24 harvest is committed at `{w24['harvest']}` ({w24['harvest_bytes']} bytes, sha256 `{w24['harvest_sha256']}`), with the empty pre-heavy status copy at `{w24['status_before']}` ({w24['status_before_bytes']} bytes, sha256 `{w24['status_before_sha256']}`). `{w24['artifact']}` classifies the attempt as `{w24['classification']}` / `{w24['evidence_kind']}`. {w24['completion_reading']}.",
        "",
        f"The preserved stage is: {w24['interruption_stage']}. The attempt head `{w24['attempt_head']}` is worker-branch content, not the current integration content.",
        "",
        w24["preservation_rule"] + ".",
        "",
        w24["contrast"] + ".",
        "",
        w24["retake_consequence"] + ".",
        "",
        "## Close-order retake contract",
        "",
        record["close_order_retake_contract"]["scope_gate"] + ".",
        "",
        record["close_order_retake_contract"]["lawful_order_proof"] + ".",
        "",
        "| unit | command block | commit boundary |",
        "|---|---|---|",
    ]
    for unit in record["close_order_retake_contract"]["ordered_units"]:
        lines.append(f"| `{unit['unit']}` | `{unit['command_block']}` | {unit['commit_boundary']} |")
    lines += [
        "",
        record["close_order_retake_contract"]["owner_dossier_boundary"] + ".",
        "",
        record["close_order_retake_contract"]["stop_condition"] + ".",
        "",
        "## Close-order position",
        "",
        "| position | phase | command |",
        "|---:|---|---|",
    ]
    for row in record["close_order_excerpt"]:
        command = row["command"] if "`" in row["command"] else f"`{row['command']}`"
        lines.append(f"| {row['position']} | `{row['phase']}` | {command} |")
    lines += [
        "",
        "The package covers the final-content preludes, the full post-delete rehearsal and the two upstream cascade retakes. It then hands control back to `close_chain.py status` before the encoded held-run rehearsal and pre-push audit; it does not execute that rehearsal, pushes, snapshots, owner decisions, privacy/stamp close phases or hosted-run waiting.",
        "",
        "## Exact commands",
        "",
        "Run in bash from the integration checkout root. The first block sets shell variables used by later blocks. Every redirection path is literal once those variables are set.",
        "",
        "### 1. Setup, lock, durable logs and resource preflight",
    ]
    _commands(lines, record["execution_commands"]["setup_lock_logs_and_resources"])
    lines += [
        "The disk comparison is a lower bound for the scratch bare repository plus one non-local scratch clone and checkout. It is not a promise about every temporary artifact validation may write.",
        "",
        "### 2. Close-order records that must precede the rehearsal",
    ]
    _commands(lines, record["execution_commands"]["pre_rehearsal_record_retakes"])
    lines += [
        "The conditional commit is limited to the declared generated files of `paper-read-accounts`, `space-stats` and `removal-patch`. If any other tracked file is dirty, the clean-tree test refuses the rehearsal.",
        "",
        "### 3. Cheap gates before spending the long run",
    ]
    _commands(lines, record["execution_commands"]["cheap_gates_before_the_long_run"])
    lines += [
        "Stop at the first nonzero gate. These gates are not a substitute for `make validate`; they are the known cheap ways to avoid spending the full rehearsal on a tree already red for reasons unrelated to deletion.",
        "",
        "### 4. Preflight and narrowed probe",
    ]
    _commands(lines, record["execution_commands"]["preflight_and_narrowed_probe"])
    lines += [
        "The preflight must print GO. Its log path is under `.git`, which the preflight treats as outside the work tree. The narrowed probe is mandatory as a cheap control but is never evidence of the full validation shape.",
        "",
        "### 5. The one full post-delete validation rehearsal",
    ]
    _commands(lines, record["execution_commands"]["the_one_full_rehearsal"])
    lines += [
        "Do not wrap this in `timeout`. Do not stop it merely because it is silent. `postdelete-validate.log` is the validation-log-v2 evidence written inside the scratch rehearsal; `postdelete-wrapper.log` is the outer harness output. The command is the `make waiver-followup-rehearse` recipe spelled out with its `--keep-log` argument so the validation log is durable; it is not a different rehearsal.",
        "",
        "### 6. Success branch only",
    ]
    _commands(lines, record["execution_commands"]["success_branch"])
    lines += [
        "### 7. Failure or interruption branch",
    ]
    _commands(lines, record["execution_commands"]["failure_or_interruption_branch"])
    lines += [
        "After this branch, stop the close and return to the content phase. The copied observation is failed evidence; it is not a passed rehearsal record.",
        "",
        "### 8. Ordered cascade after a successful rehearsal",
    ]
    _commands(lines, record["execution_commands"]["ordered_cascade_after_success"])
    lines += [
        "The owner-decision dossier is deliberately **not** retaken here. It hash-pins snapshot evidence that is retaken only after `push-1`; retaking it now would create work that the close order immediately invalidates. Its staleness is expected and is carried by the cascade table below.",
        "",
        "## Expected validation shape inside the scratch post-delete tree",
        "",
    ]
    exp = record["expected_rehearsal_observation"]
    lines += [
        f"- failing make targets, exactly: {', '.join(f'`{x}`' for x in exp['validate_targets_failed_exactly'])}",
        f"- required failing test files: {', '.join(f'`{x}`' for x in exp['required_test_files_failed'])}",
        f"- conditional files: {', '.join(f'`{x}`' for x in exp['conditional_test_files'])}; rule: {exp['conditional_rule']}",
        "- tracked files written by validation: none",
        f"- the snapshot freshness probe names exactly `{hwf.SPACE_STATS}`",
        f"- wrapper exits: `{json.dumps(exp['wrapper_exit_meaning'], sort_keys=True)}`",
        "",
        exp["validate_exit_is_not_the_verdict"] + ".",
        "",
        "## Expected stale cascades",
        "",
        "| trigger | directly stale | ordered retakes the model prints | meaning |",
        "|---|---|---|---|",
    ]
    for key, row in record["expected_stale_cascades"].items():
        if key == "inside_the_scratch_removal":
            continue
        direct = ", ".join(f"`{x}`" for x in row["stale_directly"]) or "none"
        redo = ", ".join(f"`{x}`" for x in row["redo"]) or "none"
        lines.append(f"| `{key}` | {direct} | {redo} | {row['meaning']} |")
    lines += [
        "",
        "Inside the scratch removal itself, the post-delete cascade model declares:",
        "",
        "```json",
        json.dumps(record["expected_stale_cascades"]["inside_the_scratch_removal"]["cascade_model"], indent=2, sort_keys=True),
        "```",
        "",
        "## Resource budget",
        "",
    ]
    res = record["resource_budget"]
    hist = res["historical_evidence"]
    lines += [
        f"- committed full-run evidence: `{res['historical_evidence']['file']}` (`{hist['started_utc']}` to `{hist['ended_utc']}`, {hist['elapsed_seconds']} seconds, wrapper exit {hist['wrapper_exit']}).",
        f"- scheduling reservation: {res['wall_clock']['scheduling_reservation_seconds']} seconds. {res['wall_clock']['basis']}.",
        f"- process budget: {res['processes']['operator_shells']} operator shell; {res['processes']['concurrent_rehearsals_or_validations']} concurrent rehearsals or validations.",
        f"- disk preflight: `{res['disk']['preflight_formula']}`. {res['disk']['why']}.",
        f"- memory: {res['memory']}.",
        f"- not included: {res['not_included']}.",
        "",
        "## Durable logs",
        "",
        f"Root: `{record['durable_log_layout']['root']}`.",
        "",
    ]
    lines.extend(f"- `{name}`" for name in record["durable_log_layout"]["files"])
    lines += ["", record["durable_log_layout"]["retention"], "", "## Refusal controls", ""]
    lines.extend(f"- {item}" for item in record["refusal_controls"])
    lines += ["", "## Rollback controls", ""]
    lines.extend(f"- {item}" for item in record["rollback_controls"])
    lines += ["", "## What this package does not claim", ""]
    lines.extend(f"- {item}" for item in record["non_claims"])
    lines.append("")
    return "\n".join(lines)


def write(root: Path) -> None:
    """One deterministic rewrite. `write_fixed_point` is the admission path."""
    rec = record(root)
    for path, text in ((JSON_PATH, render_json(rec)), (MD_PATH, render_md(rec))):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)


def _output_bytes(root: Path) -> tuple[bytes, bytes]:
    return ((root / JSON_PATH).read_bytes(), (root / MD_PATH).read_bytes())


def _write_once_with_still_inputs(root: Path, writer: Callable[[Path], None]) -> None:
    """Run one writer while proving its dependency surface did not move underneath it."""
    before = _authority_fingerprint(root)
    writer(root)
    after = _authority_fingerprint(root)
    if before != after:
        raise ReadinessError("an authority input moved while the package was regenerating; discard this write and retry from still inputs")


def write_fixed_point(root: Path, write_once: Callable[[Path], None] | None = None) -> None:
    """Regenerate twice against a still dependency surface and admit only a byte fixed point.

    The first write is what makes a stale package current. The second is evidence rather than
    ceremony: if a future edit lets the package read one of its own outputs, or a dependency
    closure oscillates, the two writes can differ. A mutation of any authority input during a
    write is refused because the output would not be a rendering of one still input state. The
    injectable writer exists so mutation tests can attack both controls without touching the
    repository.
    """
    writer = write if write_once is None else write_once
    _write_once_with_still_inputs(root, writer)
    first = _output_bytes(root)
    _write_once_with_still_inputs(root, writer)
    second = _output_bytes(root)
    if first != second:
        raise ReadinessError("two consecutive regenerations differ; the readiness package is not a byte fixed point")
    problems = check(root)
    if problems:
        raise ReadinessError("the fixed-point write did not leave a current package: " + "; ".join(problems))


def check(root: Path) -> list[str]:
    rec = record(root)
    surface = inputs.dependency_surface_problems(authority_input_paths(root))
    problems = ["dependency surface: " + problem for problem in surface]
    problems.extend("wave-20 interruption evidence: " + problem for problem in wie.check(root))
    problems.extend("wave-21 interruption evidence: " + problem for problem in w21ie.check(root))
    problems.extend("second wave-21 interruption evidence: " + problem for problem in wsie.check(root))
    problems.extend(authority_pin_drift(root))
    for path, expected in ((JSON_PATH, render_json(rec)), (MD_PATH, render_md(rec))):
        if not (root / path).exists():
            problems.append(f"{path} is missing")
        elif (root / path).read_text() != expected:
            problems.append(f"{path} is not what the generator writes")
    return problems


def _du_bytes(root: Path, *args: str) -> int | None:
    done = subprocess.run(["du", "-sB1", *args], cwd=root, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        return None
    try:
        return int(done.stdout.split()[0])
    except (IndexError, ValueError):
        return None


def _tracked_tree_bytes(root: Path) -> int | None:
    try:
        done = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (FileNotFoundError, OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    total = 0
    for rel in done.stdout.split("\0"):
        if not rel:
            continue
        try:
            info = (root / rel).stat()
            total += info.st_blocks * 512
        except OSError:
            return None
    return total


def _object_bytes_with_alternates(root: Path) -> int | None:
    total = _du_bytes(root, ".git")
    if total is None:
        return None
    alternates = root / ".git/objects/info/alternates"
    if alternates.is_file():
        for line in alternates.read_text().splitlines():
            if not line.strip():
                continue
            candidate = Path(line.strip())
            path = candidate if candidate.is_absolute() else root / ".git/objects" / candidate
            if path.is_dir():
                size = _du_bytes(root, str(path))
                if size is None:
                    return None
                total += size
    return total


def preflight(root: Path) -> dict[str, Any]:
    """Cheap local readiness facts only. No gate, test, rehearsal or network command is run."""
    checks: list[dict[str, str]] = []

    def ask(name: str, ok: bool, detail: str) -> None:
        checks.append({"check": name, "answer": "ok" if ok else "FAILS", "detail": detail})

    rc, top = _shell_out(root, "git", "rev-parse", "--show-toplevel")
    ask("run from the repository checkout", rc == 0 and Path(top).resolve() == root.resolve(), top or f"git exited {rc}")
    rc, dirty = _shell_out(root, "git", "status", "--porcelain", "--untracked-files=no")
    ask("no tracked file is dirty", rc == 0 and not dirty, dirty or "clean")
    rc, untracked = _shell_out(root, "git", "status", "--porcelain")
    ask("no untracked nonignored file is present", rc == 0 and not untracked, untracked or "clean")
    ask("python3 is Python 3.11", sys.version_info[:2] == (3, 11), ".".join(str(x) for x in sys.version_info[:3]))
    ask("PYTHONPATH names src", "src" in os.environ.get("PYTHONPATH", "").split(os.pathsep), os.environ.get("PYTHONPATH", "") or "unset")
    ask("the history waiver still exists to rehearse against", bool(secret_scan.HISTORY_WAIVERS), f"{len(secret_scan.HISTORY_WAIVERS)} waived blob(s)")
    problems = check(root)
    ask("the execution package is current", not problems, "; ".join(problems) or "current")
    git_bytes = _du_bytes(root, ".git")
    object_bytes = _object_bytes_with_alternates(root)
    tree_bytes = _tracked_tree_bytes(root)
    df = subprocess.run(["df", "-B1", "--output=avail", "."], cwd=root, capture_output=True, text=True, check=False)
    free = None
    if df.returncode == 0:
        try:
            free = int(df.stdout.splitlines()[-1].strip())
        except (IndexError, ValueError):
            free = None
    minimum = None if object_bytes is None or tree_bytes is None else 2 * object_bytes + tree_bytes
    ask(
        "free disk meets the scratch-copy budget",
        free is not None and minimum is not None and free >= minimum,
        f"free={free} scratch_copy_budget={minimum} git={git_bytes} object_with_alternates={object_bytes} tree={tree_bytes}",
    )
    return {"verdict": "GO" if all(row["answer"] == "ok" for row in checks) else "NO-GO", "checks": checks, "runs_no_heavy_command": True}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    group.add_argument("--preflight", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write:
        try:
            write_fixed_point(root)
        except ReadinessError as exc:
            print(f"postdelete-execution-readiness: REFUSING, {exc}", file=sys.stderr)
            return 2
        count = len(authority_input_paths(root))
        print(f"postdelete-execution-readiness: wrote {JSON_PATH} and {MD_PATH}; {count} dependency-closed inputs; the second rewrite moved no byte; no rehearsal run")
        return 0
    if args.preflight:
        found = preflight(root)
        print(json.dumps(found, indent=2, sort_keys=True))
        return 0 if found["verdict"] == "GO" else 1
    problems = check(root)
    for problem in problems:
        print(f"postdelete-execution-readiness: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("postdelete-execution-readiness: package current; no rehearsal run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
