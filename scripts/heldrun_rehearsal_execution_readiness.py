"""Execution-readiness package for retaking the held-run packet's in-history rehearsal.

    python3 scripts/heldrun_rehearsal_execution_readiness.py --write
    python3 scripts/heldrun_rehearsal_execution_readiness.py --check
    python3 scripts/heldrun_rehearsal_execution_readiness.py --preflight

The package is the exact two-commit procedure for the one heavyweight retake:
`python3 scripts/ci_held_owner_packet.py --rehearse-in-history`. It does not run that command.
The procedure is two commits because the rehearsal is self-referential: a stale committed
rehearsal makes the packet gate refuse inside every scratch clone, while an absent rehearsal is
only a note. The first commit therefore stages a clean input by removing the stale rehearsal and
regenerating only the packet and its rendering; the second reruns the rehearsal in clones of that clean commit,
restores the freshly measured record, and regenerates the dossier that byte-pins it. Neither commit chooses `retain`, `release` or
`withdraw`; the held-run owner decision remains NOT DECIDED.

`--preflight` is cheap and local. It reports the live fingerprint drift but stores none of it in
this package, intentionally: the package must not become false merely because the retake it
describes succeeded. `--verify-bootstrap-stage` and `--verify-retake-stage` inspect only staged
git paths and are the exactness controls used between the operator commands and their commits.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_ci_observations as ci_gate  # noqa: E402
import ci_held_owner_packet as packet  # noqa: E402
import close_chain as cc  # noqa: E402
import dinov2_observations as obs  # noqa: E402
import history_waiver_owner as waiver_rehearsals  # noqa: E402
import owner_decision_dossier as dossier  # noqa: E402
import waiver_owner_decision_package as waiver_package  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
JSON_PATH = Path("docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.json")
MD_PATH = Path("docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.md")
SCHEMA = "vernier.heldrun-rehearsal-execution-readiness/1"
GENERATED_BY = "python3 scripts/heldrun_rehearsal_execution_readiness.py --write"
CHECKED_BY = "python3 scripts/heldrun_rehearsal_execution_readiness.py --check"
HEAVY_COMMAND = "python3 scripts/ci_held_owner_packet.py --rehearse-in-history"

HELD_REHEARSAL = packet.REHEARSAL
HELD_PACKET = packet.RECORD
HELD_PACKET_MD = packet.RENDERING
DOSSIER_JSON = dossier.RECORD
DOSSIER_MD = dossier.RENDERED
BOOTSTRAP_PATHS = (HELD_REHEARSAL, HELD_PACKET, HELD_PACKET_MD)
RETAKE_PATHS = (HELD_REHEARSAL, HELD_PACKET, HELD_PACKET_MD, DOSSIER_JSON, DOSSIER_MD)

AUTHORITY_INPUTS = (
    "Makefile",
    "scripts/heldrun_rehearsal_execution_readiness.py",
    "scripts/ci_held_owner_packet.py",
    "scripts/owner_decision_dossier.py",
    "scripts/history_waiver_owner.py",
    "scripts/waiver_owner_decision_package.py",
    "scripts/close_chain.py",
    *packet.REHEARSAL_INPUT_FILES,
)

BOOTSTRAP_MESSAGE = "held-run rehearsal: stage a clean retake input"
RETAKE_MESSAGE = "held-run rehearsal: retake the in-history dispositions"

SETUP_COMMANDS = [
    'test "$(git rev-parse --is-inside-work-tree)" = true',
    'ROOT="$(git rev-parse --show-toplevel)"',
    'cd "$ROOT"',
    'START_HEAD12="$(git rev-parse --short=12 HEAD)"',
    'SESSION="$(date -u +%Y%m%dT%H%M%SZ)"',
    'LOGDIR="$ROOT/.git/heldrun-rehearsal-retake/$START_HEAD12-$SESSION"',
    'mkdir -p "$LOGDIR/gates" "$LOGDIR/pre-retake/held-run-owner-packet"',
    'printf \'head=%s\\nstarted_utc=%s\\n\' "$(git rev-parse HEAD)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$LOGDIR/execution-context.txt"',
    'git status --porcelain > "$LOGDIR/status-before.txt"',
    'test ! -s "$LOGDIR/status-before.txt"',
    'python3 -c \'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 11) else "python3 is not Python 3.11")\'',
    'set -o pipefail',
    'exec 8>"$LOGDIR/heldrun-rehearsal.lock"',
    'flock -n 8',
    'python3 scripts/heldrun_rehearsal_execution_readiness.py --preflight 2>&1 | tee "$LOGDIR/preflight.log"',
    'cp docs/observations/held-run-owner-packet/packet.json docs/observations/held-run-owner-packet/history-rehearsal.json docs/observations/held-run-owner-packet/artifact-receipt.json "$LOGDIR/pre-retake/held-run-owner-packet/"',
    'cp docs/CI-HELD-RUN-OWNER-PACKET.md docs/OWNER-DECISION-DOSSIER.json docs/OWNER-DECISION-DOSSIER.md "$LOGDIR/pre-retake/"',
]

BOOTSTRAP_COMMANDS = [
    'git rm -q docs/observations/held-run-owner-packet/history-rehearsal.json',
    'python3 scripts/ci_held_owner_packet.py --write > "$LOGDIR/gates/bootstrap-packet-write.log" 2>&1',
    'python3 scripts/ci_held_owner_packet.py --check > "$LOGDIR/gates/bootstrap-packet-check.log" 2>&1',
    'git add docs/observations/held-run-owner-packet/packet.json docs/CI-HELD-RUN-OWNER-PACKET.md',
    'python3 scripts/heldrun_rehearsal_execution_readiness.py --verify-bootstrap-stage 2>&1 | tee "$LOGDIR/bootstrap-stage-verify.log"',
    'git diff --cached --check',
    'git commit -m "held-run rehearsal: stage a clean retake input" > "$LOGDIR/bootstrap-commit.log" 2>&1',
    'BOOTSTRAP_HEAD="$(git rev-parse HEAD)"',
    'printf \'bootstrap_head=%s\\n\' "$BOOTSTRAP_HEAD" >> "$LOGDIR/execution-context.txt"',
]

REHEARSAL_COMMANDS = [
    'python3 scripts/ci_held_owner_packet.py --rehearse-in-history > "$LOGDIR/rehearsal.log" 2>&1',
    'rc=$?',
    'printf \'rehearsal_exit=%s\\n\' "$rc" | tee "$LOGDIR/rehearsal.exit"',
    'cat "$LOGDIR/rehearsal.log"',
]

SUCCESS_COMMANDS = [
    'test "$rc" -eq 0',
    'python3 scripts/ci_held_owner_packet.py --write > "$LOGDIR/gates/retake-packet-write.log" 2>&1',
    'python3 scripts/owner_decision_dossier.py --write > "$LOGDIR/gates/retake-dossier-write.log" 2>&1',
    'python3 scripts/ci_held_owner_packet.py --check > "$LOGDIR/gates/retake-packet-check.log" 2>&1',
    'python3 scripts/owner_decision_dossier.py --check > "$LOGDIR/gates/retake-dossier-check.log" 2>&1',
    'python3 scripts/evidence_archive.py --check > "$LOGDIR/gates/evidence-archive-check.log" 2>&1',
    'python3 -m pytest -q -p no:cacheprovider tests/test_ci_held_owner_packet.py::test_the_committed_packet_is_what_the_script_computes_and_the_evidence_is_whole tests/test_ci_held_owner_packet.py::test_the_stored_rehearsal_is_of_the_bytes_here_and_decides_nothing tests/test_ci_held_owner_packet.py::test_the_rehearsed_paths_are_git_s_and_agree_with_the_copies_without_history tests/test_ci_held_owner_packet.py::test_the_rehearsal_shows_the_stale_packet_and_the_completed_post_decision_state tests/test_ci_held_owner_packet.py::test_a_rehearsal_of_other_bytes_a_decided_one_and_a_stray_file_are_refused tests/test_ci_held_owner_packet.py::test_packet_retake_hash_consequences_and_rollback_are_explicit > "$LOGDIR/gates/focused-packet-tests.log" 2>&1',
    'git add docs/observations/held-run-owner-packet/history-rehearsal.json docs/observations/held-run-owner-packet/packet.json docs/CI-HELD-RUN-OWNER-PACKET.md docs/OWNER-DECISION-DOSSIER.json docs/OWNER-DECISION-DOSSIER.md',
    'python3 scripts/heldrun_rehearsal_execution_readiness.py --verify-retake-stage 2>&1 | tee "$LOGDIR/retake-stage-verify.log"',
    'git diff --cached --check',
    'git commit -m "held-run rehearsal: retake the in-history dispositions" > "$LOGDIR/retake-commit.log" 2>&1',
    'printf \'retake_head=%s\\n\' "$(git rev-parse HEAD)" >> "$LOGDIR/execution-context.txt"',
]

FAILURE_COMMANDS = [
    'test -n "${BOOTSTRAP_HEAD:-}"',
    'printf \'failure_or_interruption_exit=%s\\n\' "${rc:-missing}" >> "$LOGDIR/execution-context.txt"',
    'test ! -e docs/observations/held-run-owner-packet/history-rehearsal.json || cp docs/observations/held-run-owner-packet/history-rehearsal.json "$LOGDIR/failed-history-rehearsal.json"',
    'git diff -- docs/observations/held-run-owner-packet docs/CI-HELD-RUN-OWNER-PACKET.md docs/OWNER-DECISION-DOSSIER.json docs/OWNER-DECISION-DOSSIER.md > "$LOGDIR/failure-uncommitted.diff"',
    'git restore --source=HEAD -- docs/observations/held-run-owner-packet/packet.json docs/CI-HELD-RUN-OWNER-PACKET.md docs/OWNER-DECISION-DOSSIER.json docs/OWNER-DECISION-DOSSIER.md',
    'rm -f docs/observations/held-run-owner-packet/history-rehearsal.json',
    'printf \'aborting after the bootstrap commit requires a forward revert of that commit; never reset or rewrite it\\n\' | tee "$LOGDIR/failure-rollback.txt"',
]

POST_SUCCESS_COMMANDS = [
    'python3 scripts/ci_held_owner_packet.py --check > "$LOGDIR/gates/postcommit-packet-check.log" 2>&1',
    'python3 scripts/owner_decision_dossier.py --check > "$LOGDIR/gates/postcommit-dossier-check.log" 2>&1',
    'python3 scripts/heldrun_rehearsal_execution_readiness.py --preflight 2>&1 | tee "$LOGDIR/postcommit-preflight.log"',
    'python3 scripts/close_chain.py status > "$LOGDIR/close-chain-status-after.log" 2>&1 || true',
    'cat "$LOGDIR/close-chain-status-after.log"',
]

REFUSAL_CONTROLS = [
    "refuse to start while any tracked file is dirty: the rehearsal clones the commit, not the worktree",
    "refuse to start without git history, without a held run, without a v3 rehearsal marked NOT DECIDED, or after any owner disposition is written",
    "refuse to start when python3 is not Python 3.11, because the committed gates are developed and checked under that version",
    "refuse concurrent execution with a shell flock under .git; never run two multi-clone rehearsals together",
    "refuse to start until the post-delete rehearsal, runbook rehearsal and waiver owner package all stand in the encoded close-chain order; this retake must not jump the upstream rehearsal queue even though it does not read those waiver artifacts byte for byte",
    "do not execute the heavy command from --write, --check or --preflight",
    "never use the network, never fetch the artifact again and never edit the receipt during the retake",
    "do not regenerate the owner dossier in the bootstrap commit: it byte-pins the rehearsal file that commit deliberately removes; its stale intermediate state is explicit and is repaired in the retake commit",
    "never edit a frozen input, label, membership manifest, registered record or scientific result artifact to make a gate pass",
    "never treat the release disposition's remaining CI-observations refusal as a defect of the rehearsal: it is the D141 owner-entry consequence the packet exists to show",
]

ROLLBACK_CONTROLS = [
    "the bootstrap commit is a real commit once made; the failure branch first requires BOOTSTRAP_HEAD so it cannot be misapplied before that commit, and if the rehearsal cannot be completed the commit is left or reversed with a new revert commit, never reset or rewrite it",
    "a nonzero rehearsal exit is evidence: preserve the log and any partial rehearsal JSON under the .git log directory before restoring uncommitted generated files",
    "git restore is limited to uncommitted generated packet and dossier files in the failure branch; no pushed or archived evidence is rewritten",
    "a successful retake is reversed only by new commits restoring the prior rehearsal, packet, rendering and dossier bytes together",
]

NON_CLAIMS = [
    "this package is not evidence that the rehearsal has been retaken on this tree",
    "the bootstrap commit is input scaffolding, not a valid final evidence state: it must be followed by the measured retake or reversed forward",
    "the focused pytest command is a freshness check for the packet only, not broad validation and not a claim that the independent archive-citation defect is repaired",
    "a fresh rehearsal does not decide the held run, choose a disposition, reopen D141, close the integration or make any hosted red run green",
    "the artifact receipt is unchanged by design; byte provenance already observed from GitHub is not re-observed by an offline rehearsal",
]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(root: Path, rel: str) -> str:
    return sha256_bytes((root / rel).read_bytes())


def _dump(value: Any) -> str:
    return json.dumps(value, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text()) if path.is_file() else {}


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)


def close_order_position(root: Path) -> dict[str, Any]:
    keys = [phase.key for phase in cc.ORDER]
    positions = {key: index for index, key in enumerate(keys, 1)}
    retake_key = "held-run-history-rehearsal"
    audit_key = "close-verifier-adversarial-audit"
    dossier_key = "owner-decision-dossier"
    phase = next((phase for phase in cc.ORDER if phase.key == retake_key), None)
    requires = list(phase.requires) if phase is not None else []
    retake_position = positions.get(retake_key)
    upstream_positions = {key: positions.get(key) for key in requires}
    return {
        "existing_phase_for_this_retake": "yes" if phase is not None else "no",
        "integration_safe_insertion": (
            "already encoded as close-chain phase `held-run-history-rehearsal`: after `waiver-owner-package` and immediately before `close-verifier-adversarial-audit`"
            if phase is not None
            else "immediately before close-verifier-adversarial-audit, after final content"
        ),
        "upstream_rehearsal_preconditions": requires,
        "upstream_precondition_positions": upstream_positions,
        "after_every_upstream_precondition": (
            "yes" if phase is not None and retake_position is not None and all(positions.get(key, len(keys) + 1) < retake_position for key in requires) else "no"
        ),
        "before_the_audit_that_reads_it": "yes" if retake_position is not None and retake_position < int(positions.get(audit_key, 0)) else "no",
        "held_run_history_rehearsal_position": retake_position,
        "why": (
            "the pre-push adversarial audit reads the rehearsal freshness, and the owner dossier byte-pins the rehearsal, packet and rendering; "
            "the measured retake has no byte dependency on the waiver artifacts, but close execution is deliberately sequenced after the upstream post-delete and runbook rehearsals and the waiver owner package rather than allowing a second heavyweight path to jump the encoded order"
        ),
        "close_verifier_adversarial_audit_position": positions.get(audit_key),
        "owner_decision_dossier_position": positions.get(dossier_key),
        "order_keys": keys,
    }


def path_contract() -> dict[str, Any]:
    return {
        "files_written_by_the_bootstrap_commit": list(BOOTSTRAP_PATHS),
        "files_written_by_the_retake_commit": list(RETAKE_PATHS),
        "artifact_receipt": {"path": packet.RECEIPT, "role": "copied into the durable log before starting; never rewritten by the offline retake"},
        "bootstrap_stage_exactly": {"D": [HELD_REHEARSAL], "M": [HELD_PACKET, HELD_PACKET_MD]},
        "retake_stage_exactly": {"A": [HELD_REHEARSAL], "M": [HELD_PACKET, HELD_PACKET_MD, DOSSIER_JSON, DOSSIER_MD]},
        "bootstrap_commit_message": BOOTSTRAP_MESSAGE,
        "retake_commit_message": RETAKE_MESSAGE,
    }


def record(root: Path) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "generated_by": GENERATED_BY,
        "purpose": (
            "an integration-safe, offline execution package for retaking the held-run owner packet's in-history rehearsal after a fingerprinted "
            "gate/tolerance program changes; it builds the exact two-commit path and runs no heavyweight command itself"
        ),
        "authority_inputs": [{"path": rel, "sha256": _sha256_file(root, rel)} for rel in dict.fromkeys(AUTHORITY_INPUTS)],
        "fingerprint_contract": {
            "input_files": list(packet.REHEARSAL_INPUT_FILES),
            "live_drift_is_printed_by": "python3 scripts/heldrun_rehearsal_execution_readiness.py --preflight",
            "live_drift_is_not_stored": "a successful retake must not make this package false; staleness is live state, not part of the procedure's bytes",
            "retake_trigger": "ci_held_owner_packet.rehearsal_input_drift names any added, removed or changed program or report input",
        },
        "close_order_position": close_order_position(root),
        "two_commit_reason": (
            "a stale committed rehearsal is a finding inside every clone the rehearsal would measure, while an absent rehearsal is only a note; "
            "the bootstrap commit removes the stale record and regenerates only the packet and its rendering so the clones measure a clean input commit; the dossier cannot be regenerated there because it byte-pins the absent rehearsal, and the four rehearsed gates do not include it. The retake commit restores the freshly measured record and then regenerates the dossier"
        ),
        "path_contract": path_contract(),
        "execution_commands": {
            "setup_lock_logs_and_preflight": SETUP_COMMANDS,
            "bootstrap_commit_clean_input": BOOTSTRAP_COMMANDS,
            "the_one_in_history_rehearsal": REHEARSAL_COMMANDS,
            "success_branch_regenerate_check_stage_commit": SUCCESS_COMMANDS,
            "failure_or_interruption_branch": FAILURE_COMMANDS,
            "post_success_readonly_checks": POST_SUCCESS_COMMANDS,
        },
        "refusal_controls": REFUSAL_CONTROLS,
        "rollback_controls": ROLLBACK_CONTROLS,
        "non_claims": NON_CLAIMS,
        "decision": {"status": packet.NOT_DECIDED, "written_here": "none", "owner_decision_remains": "the repository owner's dated entry"},
    }


def _bullet(lines: list[str], items: list[str]) -> None:
    lines.extend(f"- {item}" for item in items)
    lines.append("")


def render_md(value: dict[str, Any]) -> str:
    lines = [
        "# Held-run in-history rehearsal: execution-readiness package",
        "",
        f"Generated by `{GENERATED_BY}` from `{JSON_PATH.as_posix()}`; do not edit. `{CHECKED_BY}` compares both files byte for byte.",
        "",
        f"**{packet.NOT_DECIDED}.** This package decides no owner question and chooses none of `retain`, `release` or `withdraw`. It does not run the heavyweight rehearsal.",
        "",
        "## Why two commits are required",
        "",
        value["two_commit_reason"] + ".",
        "",
        "The first commit is only a clean input commit. The second is the measured retake. Neither rewrites history; a mistaken step is reversed forward.",
        "",
        "## Close-order position",
        "",
        f"Existing close-order phase for this retake: **{value['close_order_position']['existing_phase_for_this_retake']}**. Integration-safe insertion: **{value['close_order_position']['integration_safe_insertion']}**.",
        "",
        "Upstream rehearsal preconditions in the encoded order: " + ", ".join(f"`{key}`" for key in value["close_order_position"]["upstream_rehearsal_preconditions"]) + ".",
        "",
        value["close_order_position"]["why"] + ".",
        "",
        "## Exact path contract",
        "",
        "| commit | exact staged evidence paths |",
        "|---|---|",
    ]
    for name in ("bootstrap", "retake"):
        contract = value["path_contract"][f"{name}_stage_exactly"]
        rendered: list[str] = []
        for status in sorted(contract):
            rendered.extend(f"`{status} {path}`" for path in contract[status])
        lines.append(f"| {name} | " + "<br>".join(rendered) + " |")
    lines += [
        "",
        f"`{packet.RECEIPT}` is copied into the durable execution log before the retake and is not rewritten. No other tracked path belongs in either evidence commit.",
        "",
        "## Execution commands",
        "",
        "These blocks are written for bash in the integration checkout. The variables `LOGDIR`, `rc` and `BOOTSTRAP_HEAD` are part of the command contract. There is deliberately no timeout around the rehearsal.",
        "",
    ]
    for name, commands in value["execution_commands"].items():
        lines += [f"### `{name}`", "", "```bash", *commands, "```", ""]
    lines += ["## Refusal controls", ""]
    _bullet(lines, value["refusal_controls"])
    lines += ["## Failure and rollback controls", ""]
    _bullet(lines, value["rollback_controls"])
    lines += ["## What this package does not claim", ""]
    _bullet(lines, value["non_claims"])
    lines += [
        "## Authority inputs",
        "",
        "The procedure pins these files byte for byte. A change in one regenerates this package rather than being hidden:",
        "",
        "| path | SHA-256 |",
        "|---|---|",
        *[f"| `{row['path']}` | `{row['sha256']}` |" for row in value["authority_inputs"]],
        "",
    ]
    return "\n".join(lines)


def render_json(value: dict[str, Any]) -> str:
    return _dump(value)


def _status_map(root: Path) -> dict[str, str]:
    done = _git(root, "diff", "--cached", "--name-status")
    if done.returncode != 0:
        raise SystemExit(f"heldrun-rehearsal-readiness: git diff --cached failed: {done.stderr.strip()}")
    out: dict[str, str] = {}
    for line in done.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        status, path = parts[0], parts[-1]
        out[path] = status[:1]
    return out


def verify_stage(root: Path, *, kind: str) -> list[str]:
    expected = path_contract()[f"{kind}_stage_exactly"]
    wanted: dict[str, str] = {}
    for status, paths in expected.items():
        for path in paths:
            wanted[path] = status
    got = _status_map(root)
    findings = []
    for path, status in sorted(wanted.items()):
        if got.get(path) != status:
            findings.append(f"staged path {path} has status {got.get(path, 'absent')}, expected {status}")
    extra = sorted(set(got) - set(wanted))
    if extra:
        findings.append("staged path(s) outside the exact evidence contract: " + ", ".join(extra))
    return findings


def upstream_rehearsal_precondition_problems(root: Path) -> dict[str, list[str]]:
    """Why the upstream close-order records do not stand, by their own checks.

    These are deliberately the upstream records' own lightweight freshness questions, not a rerun
    of either rehearsal and not the whole close-chain status probe. The held-run retake remains
    refused until all three stand because the close order now sequences it after them.
    """
    return {
        "post-delete-rehearsal": waiver_rehearsals.post_delete_rehearsal_problems(root),
        "runbook-rehearsal": waiver_rehearsals.runbook_rehearsal_problems(root),
        "waiver-owner-package": waiver_package.check(root),
    }


def preflight(root: Path) -> tuple[list[str], list[str]]:
    findings: list[str] = []
    notes: list[str] = []
    upstream = upstream_rehearsal_precondition_problems(root)
    for key in ("post-delete-rehearsal", "runbook-rehearsal", "waiver-owner-package"):
        problems = upstream[key]
        if problems:
            findings.append(
                f"upstream close-order precondition `{key}` does not stand ({problems[0]}); retake the upstream rehearsal/package chain before this one"
            )
        else:
            notes.append(f"upstream close-order precondition `{key}` stands")
    why_not_history = ci_gate.history_available(root)
    if why_not_history:
        findings.append(f"cannot rehearse here: {why_not_history}")
    dirty = _git(root, "status", "--porcelain").stdout.splitlines() if why_not_history is None else []
    if dirty:
        findings.append(f"{len(dirty)} tracked or untracked path(s) differ from HEAD; the rehearsal clones the commit, so commit or put them aside first")
    held = obs.held_runs(root)
    if not held:
        findings.append(f"no run is held under {obs.HELD_DIR}/; there is no disposition rehearsal to retake")
    stored = _load_json(root / packet.REHEARSAL)
    if not stored:
        findings.append(f"{packet.REHEARSAL} is absent; this package starts from the current stale committed rehearsal, not from an already-bootstrapped tree")
    else:
        if stored.get("schema") != packet.REHEARSAL_SCHEMA:
            findings.append(f"{packet.REHEARSAL} has schema {stored.get('schema')}, not {packet.REHEARSAL_SCHEMA}")
        if stored.get("decision") != packet.NOT_DECIDED:
            findings.append(f"{packet.REHEARSAL} carries decision {stored.get('decision')}; a decided rehearsal is forged or already decided and must not be retaken by this package")
        if stored.get("held_runs") != held:
            findings.append(f"{packet.REHEARSAL} is of held run(s) {stored.get('held_runs')}, not {held}")
    drift = packet.rehearsal_input_drift(root)
    for label, group in (("program", drift["programs"]), ("report", drift["report_files"])):
        for kind in ("changed", "added", "removed"):
            if group[kind]:
                notes.append(f"{kind} {label} input(s): " + ", ".join(group[kind]))
    if drift["stale"]:
        notes.append(f"the committed rehearsal is stale by its own input fingerprints; retake is needed with `{HEAVY_COMMAND}` after the bootstrap commit")
    else:
        notes.append("the committed rehearsal input fingerprints are current; no retake is needed for input drift")
    notes.append(f"decision state: {packet.NOT_DECIDED}; this preflight chooses no disposition")
    return findings, notes


def check(root: Path) -> list[str]:
    value = record(root)
    findings = []
    if not (root / JSON_PATH).is_file():
        findings.append(f"{JSON_PATH.as_posix()} is missing: write it with `{GENERATED_BY}`")
    elif (root / JSON_PATH).read_text() != render_json(value):
        findings.append(f"{JSON_PATH.as_posix()} is not what the committed procedure inputs give now: regenerate it with `{GENERATED_BY}`")
    if not (root / MD_PATH).is_file():
        findings.append(f"{MD_PATH.as_posix()} is missing: write it with `{GENERATED_BY}`")
    elif (root / MD_PATH).read_text() != render_md(value):
        findings.append(f"{MD_PATH.as_posix()} is not what the committed procedure inputs give now: regenerate it with `{GENERATED_BY}`")
    if HEAVY_COMMAND not in REHEARSAL_COMMANDS[0]:
        findings.append("the package no longer names the one rehearsal command exactly")
    return findings


def _print_findings(findings: list[str]) -> None:
    for finding in findings:
        print(f"heldrun-rehearsal-readiness: {finding}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    group.add_argument("--preflight", action="store_true")
    group.add_argument("--verify-bootstrap-stage", action="store_true")
    group.add_argument("--verify-retake-stage", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()

    if args.write:
        value = record(root)
        (root / JSON_PATH).write_text(render_json(value))
        (root / MD_PATH).write_text(render_md(value))
        print(f"heldrun-rehearsal-readiness: wrote {JSON_PATH.as_posix()} and {MD_PATH.as_posix()}; no rehearsal run")
        return 0
    if args.check:
        findings = check(root)
        _print_findings(findings)
        if findings:
            print(f"heldrun-rehearsal-readiness: REFUSING, {len(findings)} finding(s).", file=sys.stderr)
            return 1
        print("heldrun-rehearsal-readiness: package current; no rehearsal run")
        return 0
    if args.preflight:
        findings, notes = preflight(root)
        for note in notes:
            print(f"heldrun-rehearsal-readiness: {note}")
        _print_findings(findings)
        if findings:
            print(f"heldrun-rehearsal-readiness: NO-GO, {len(findings)} finding(s).", file=sys.stderr)
            return 1
        print("heldrun-rehearsal-readiness: GO for the exact two-commit procedure; no rehearsal run and no disposition chosen")
        return 0
    kind = "bootstrap" if args.verify_bootstrap_stage else "retake"
    findings = verify_stage(root, kind=kind)
    _print_findings(findings)
    if findings:
        print(f"heldrun-rehearsal-readiness: {kind} stage REFUSED, {len(findings)} finding(s).", file=sys.stderr)
        return 1
    print(f"heldrun-rehearsal-readiness: {kind} stage is exactly the evidence path contract")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
