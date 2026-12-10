"""The generated-artifact cascade of the history-waiver removal.

The removal is not only the three-file patch. Its post-delete observation changes
`docs/HISTORY-WAIVER-CLEANUP.{json,md}`, and artifacts that hash or quote that evidence are no
longer what their generators write. This module is the small explicit model of that cascade:

    python3 scripts/post_delete_cascade.py plan     # the dependency order and why
    python3 scripts/post_delete_cascade.py --check  # every cascaded artifact is current
    python3 scripts/post_delete_cascade.py --write  # retake them in dependency order

It deletes no branch and changes no waiver rule. The cascade starts with the post-delete
execution-readiness package, whose dependency-closed pin table includes the scan and cleanup
machinery the removal edits, and the owner-decision dossier, which byte-hashes the cleanup
report. The completed c544 rehearsal showed that those two rows were necessary but not
sufficient: the D347 owner packet, the wave-27 diff-check artifact, the post-delete validation
log precondition packet and the close-order precondition cascade also byte-read state the
removal moves, and each went stale inside the post-removal validation. They are declared here
rather than rediscovered as validation failures. The model is deliberately separate from the
close chain: this is the local repair needed for the tree the removal leaves to be internally
consistent; the close chain decides when the same artifacts are retaken across pushes.

The cascade's output shape is not "every declared path must be dirty". Every declared artifact
is regenerated and checked; a regenerated file whose semantic rendering does not move is
byte-identical evidence and correctly stays out of the moved-file list. Requiring it to be
dirty mistakes regeneration for byte change, while ignoring the list entirely would miss the
opposite defect. `post_removal_file_shape` therefore holds the status and the before/after
hashes to each other in both directions.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import owner_decision_dossier as odd  # noqa: E402
import postdelete_readiness_inputs as readiness_inputs  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class CascadedArtifact:
    key: str
    files: tuple[str, ...]
    generator: str
    checker: str
    direct_inputs: tuple[str, ...]
    why: str


POSTDELETE_READINESS = CascadedArtifact(
    "postdelete-execution-readiness",
    (str(readiness_inputs.JSON_PATH), str(readiness_inputs.MD_PATH)),
    "python3 scripts/postdelete_execution_readiness.py --write",
    "python3 scripts/postdelete_execution_readiness.py --check",
    (
        "Makefile",
        "docs/HISTORY-WAIVER-FOLLOWUP.json",
        "docs/HISTORY-WAIVER-OWNER-CHECK.json",
        "scripts/postdelete_execution_readiness.py",
        "scripts/postdelete_readiness_inputs.py",
        "scripts/post_delete_cascade.py",
        "scripts/secret_scan.py",
    ),
    "the readiness package byte-pins the transitive waiver-removal script closure, including the scan table the removal empties",
)

OWNER_DOSSIER = CascadedArtifact(
    "owner-decision-dossier",
    (odd.RECORD, odd.RENDERED),
    "python3 scripts/owner_decision_dossier.py --write",
    "python3 scripts/owner_decision_dossier.py --check",
    (*odd.EVIDENCE_PATHS, odd.PRIVACY_ABSENCE, "docs/observations/hf-rollback/*.json", "scripts/owner_decision_dossier.py"),
    "the dossier hashes the cleanup report and quotes the waiver-deletion state the post-delete observation changes",
)

D347_PACKET = CascadedArtifact(
    "d347-secret-allowlist-owner-packet",
    ("docs/observations/d347-secret-allowlist-owner-packet/packet.json", "docs/observations/d347-secret-allowlist-owner-packet/packet.md"),
    "python3 scripts/d347_allowlist_owner_packet.py --write",
    "python3 scripts/d347_allowlist_owner_packet.py --check",
    (
        "scripts/secret_scan.py",
        "scripts/d347_allowlist_owner_packet.py",
        "scripts/privacy_comparison_path.py",
        "scripts/pre-commit",
        "tests/test_w20_integration_audit.py",
        "docs/DECISIONS.md",
        "docs/observations/w20-integration-audit/audit.json",
        "docs/archive/MANIFEST.json",
        "docs/archive/objects/2db1be1e8116149afab182f95854b2f27f13776ea4434adc05455d9bce639953.zip",
    ),
    "the packet records the number of history-waiver entries beside the work-tree allowlist evidence; emptying HISTORY_WAIVERS moves it",
)

WAVE27_DIFFCHECK = CascadedArtifact(
    "wave27-diffcheck-artifact",
    ("docs/observations/integration-report-wording/wave27-diffcheck.json", "docs/observations/integration-report-wording/wave27-diffcheck.md"),
    "python3 scripts/integration_report_wording.py --write-wave27-diff-check-artifact",
    "python3 scripts/integration_report_wording.py --check-wave27-diff-check-artifact",
    (
        "scripts/integration_report_wording.py",
        "docs/observations/waiver-rehearsal",
        "docs/observations/integration-report-wording",
    ),
    "the artifact independently classifies the current bytes of evidence and generator-rendered files; the removal cascade can move those bytes",
)

POSTDELETE_VALIDATION_LOG = CascadedArtifact(
    "postdelete-validation-log-precondition",
    ("docs/observations/postdelete-validation-log-precondition/packet.json", "docs/observations/postdelete-validation-log-precondition/packet.md"),
    "python3 scripts/postdelete_validation_log_precondition.py --write",
    "python3 scripts/postdelete_validation_log_precondition.py --check",
    (
        "docs/HISTORY-WAIVER-FOLLOWUP.json",
        "docs/observations/waiver-rehearsal",
        "scripts/postdelete_validation_log_precondition.py",
    ),
    "the packet byte-pins the committed rehearsal record whose post-delete observation the removal rewrites",
)

CLOSEORDER_PRECONDITIONS = CascadedArtifact(
    "closeorder-precondition-cascade",
    ("docs/observations/closeorder-precondition-cascade/precondition-cascade.json", "docs/observations/closeorder-precondition-cascade/precondition-cascade.md"),
    "python3 scripts/closeorder_rehearsal_precondition_cascade.py --write",
    "python3 scripts/closeorder_rehearsal_precondition_cascade.py --check",
    (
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
        "docs/observations/w27-verifier-integration-audit/reports/vernier-verifier.md",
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
        "docs/observations/held-run-owner-packet/history-rehearsal.json",
    ),
    "the packet evaluates the waiver followup record, post-delete readiness and decision-log state the removal changes",
)

ARTIFACTS: tuple[CascadedArtifact, ...] = (
    POSTDELETE_READINESS,
    OWNER_DOSSIER,
    D347_PACKET,
    WAVE27_DIFFCHECK,
    POSTDELETE_VALIDATION_LOG,
    CLOSEORDER_PRECONDITIONS,
)
WRITES = tuple(path for artifact in ARTIFACTS for path in artifact.files)


def output_hashes(root: Path) -> dict[str, str | None]:
    """The bytes of every declared cascade output, with `None` for an absent output."""
    return {rel: _sha256(root / rel) for rel in WRITES}


def post_removal_file_shape(
    changed: Iterable[str],
    removal_files: Iterable[str],
    before_outputs: dict[str, str | None],
    after_outputs: dict[str, str | None],
) -> dict[str, Any]:
    """Separate the removal edit, moved cascade outputs and byte-identical cascade outputs.

    `git status` is the wrong ontology for the cascade by itself: regeneration is required to
    leave every declared output current, not to make every output differ. A renderer whose
    semantic inputs did not move can be regenerated byte-identically, and then correctly does
    not appear as a moved file. The strong shape is therefore exact in both directions: every
    removal-edit file must move, no unrelated file may move, and a declared cascade output is
    in the status exactly when its before/after bytes differ. The output hashes are carried in
    the result so byte identity is evidence rather than an inference from silence.
    """
    changed_list = sorted(set(changed))
    changed_set = set(changed_list)
    removal_list = sorted(set(removal_files))
    removal_set = set(removal_list)
    declared = list(WRITES)
    missing_removal = [rel for rel in removal_list if rel not in changed_set]
    unrelated = [rel for rel in changed_list if rel not in removal_set and rel not in set(declared)]
    cascade_moved = [rel for rel in declared if before_outputs.get(rel) != after_outputs.get(rel)]
    cascade_byte_identical = [
        rel
        for rel in declared
        if before_outputs.get(rel) is not None and before_outputs.get(rel) == after_outputs.get(rel)
    ]
    cascade_missing = [rel for rel in declared if after_outputs.get(rel) is None]
    moved_not_in_status = [rel for rel in cascade_moved if rel not in changed_set]
    unmoved_in_status = [rel for rel in declared if rel in changed_set and rel not in cascade_moved]
    cascade_ok = not cascade_missing and not moved_not_in_status and not unmoved_in_status
    return {
        "ok": not missing_removal and not unrelated and cascade_ok,
        "missing_removal_files": missing_removal,
        "unrelated_changed_files": unrelated,
        "cascade_declared": declared,
        "cascade_moved": cascade_moved,
        "cascade_byte_identical": cascade_byte_identical,
        "cascade_missing_outputs": cascade_missing,
        "cascade_moved_not_in_status": moved_not_in_status,
        "cascade_unmoved_in_status": unmoved_in_status,
        "cascade_before_sha256": {rel: before_outputs.get(rel) for rel in declared},
        "cascade_after_sha256": {rel: after_outputs.get(rel) for rel in declared},
        "cascade_ok": cascade_ok,
    }


def plan() -> dict[str, Any]:
    """Pure data: the cascade order, inputs and outputs. No file is read but the specifications."""
    return {
        "artifacts": [
            {
                "key": artifact.key,
                "files": list(artifact.files),
                "generator": artifact.generator,
                "checker": artifact.checker,
                "direct_inputs": list(artifact.direct_inputs),
                "why": artifact.why,
            }
            for artifact in ARTIFACTS
        ],
        "rule": "retake in this order after the removal observation is written and before validating the tree the removal leaves",
        "output_shape_rule": "every declared output is regenerated and checked current; a regenerated output whose bytes do not differ is byte-identical evidence, not a missing moved file, while a byte-moved output absent from the moved-file list is a shape failure",
        "not_a_rule_change": "the D211 reading of the post-removal validation failures is unchanged",
    }


def _sha256(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _declared_command(root: Path, command: str) -> list[str]:
    """Run an artifact's documented script command with this interpreter in the tree under repair."""
    parts = shlex.split(command)
    if len(parts) < 2 or parts[0] != "python3" or not parts[1].startswith("scripts/"):
        raise ValueError(f"cascade command is not a repository script invocation: {command}")
    return [sys.executable, str(root / parts[1]), *parts[2:]]


def _run_declared_command(root: Path, command: str) -> subprocess.CompletedProcess[str]:
    run = subprocess.run(
        _declared_command(root, command),
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if run.stdout:
        print(run.stdout, end="")
    return run


def _write_in_fresh_process(root: Path, artifact: CascadedArtifact) -> None:
    """Regenerate a mutable-module-dependent artifact in a fresh interpreter.

    `history_waiver_cleanup.py apply-removal` edits `scripts/secret_scan.py` in the same Python
    process that calls this cascade. An in-process writer would still see the pre-removal
    `HISTORY_WAIVERS` table through `sys.modules`; the subprocess starts after the edit and is
    the only truthful interpretation of the tree the removal leaves.
    """
    run = _run_declared_command(root, artifact.generator)
    if run.returncode != 0:
        detail = (run.stderr or run.stdout).strip()[-500:]
        raise RuntimeError(f"fresh generator exited {run.returncode}: {detail}")


def _check_in_fresh_process(root: Path, artifact: CascadedArtifact) -> list[str]:
    run = subprocess.run(
        _declared_command(root, artifact.checker),
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if run.returncode == 0:
        return []
    lines = [line for line in (run.stderr + "\n" + run.stdout).splitlines() if line.strip()]
    return lines[-20:] or [f"fresh checker exited {run.returncode} without output"]


def _check_artifact(root: Path, key: str) -> list[str]:
    """One artifact's own checker; do not restate its byte comparison here."""
    if key == POSTDELETE_READINESS.key:
        import postdelete_execution_readiness as readiness  # noqa: PLC0415

        return readiness.check(root)
    if key == OWNER_DOSSIER.key:
        return odd.check(root)
    if key in {D347_PACKET.key, WAVE27_DIFFCHECK.key, POSTDELETE_VALIDATION_LOG.key, CLOSEORDER_PRECONDITIONS.key}:
        artifact = next(item for item in ARTIFACTS if item.key == key)
        return _check_in_fresh_process(root, artifact)
    return [f"no check implementation for cascade artifact `{key}`"]


def retake(root: Path) -> dict[str, Any]:
    """Regenerate every cascaded artifact and check what was written.

    A byte-identical output is a successful fixed-point write when the artifact's own checker
    passes, not a missing retake. Each row therefore reports moved and byte-identical files
    separately, and a successful writer is still held to its own post-write check.
    """
    rows = []
    ok = True
    for artifact in ARTIFACTS:
        before = {rel: _sha256(root / rel) for rel in artifact.files}
        error = ""
        try:
            if artifact.key == POSTDELETE_READINESS.key:
                # Imported lazily: the readiness generator reads this cascade model, so a
                # top-level import would make the two modules circular.
                import postdelete_execution_readiness as readiness  # noqa: PLC0415

                readiness.write_fixed_point(root)
            elif artifact.key == OWNER_DOSSIER.key:
                odd.write(root)
            elif artifact.key in {D347_PACKET.key, WAVE27_DIFFCHECK.key, POSTDELETE_VALIDATION_LOG.key, CLOSEORDER_PRECONDITIONS.key}:
                _write_in_fresh_process(root, artifact)
            else:  # pragma: no cover - this keeps a bad future row loud
                raise RuntimeError(f"no retake implementation for cascade artifact `{artifact.key}`")
        except Exception as exc:  # the retake reports every artifact's failure rather than dying on the first
            error = f"{type(exc).__name__}: {exc}"
        after = {rel: _sha256(root / rel) for rel in artifact.files}
        changed = [rel for rel in artifact.files if before.get(rel) != after.get(rel)]
        byte_identical = [rel for rel in artifact.files if before.get(rel) is not None and before.get(rel) == after.get(rel)]
        missing = [rel for rel in artifact.files if after.get(rel) is None]
        remaining = [] if error else _check_artifact(root, artifact.key)
        row_ok = not error and not missing and not remaining
        ok = ok and row_ok
        rows.append(
            {
                "key": artifact.key,
                "changed": changed,
                "byte_identical": byte_identical,
                "missing": missing,
                "error": error,
                "check_after_write": remaining,
                "ok": row_ok,
            }
        )
    return {"ok": ok, "artifacts": rows}


def check(root: Path) -> list[str]:
    """Ask each artifact's own checker; do not restate its byte comparison here."""
    problems = []
    for artifact in ARTIFACTS:
        problems.extend(_check_artifact(root, artifact.key))
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("plan", nargs="?", default=None, help=argparse.SUPPRESS)
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    args, extra = parser.parse_known_args(argv)
    root = args.root.resolve()
    if extra or args.plan not in (None, "plan"):
        parser.error("usage: post_delete_cascade.py plan|--write|--check")
    if args.plan == "plan":
        print(json.dumps(plan(), indent=1, sort_keys=True))
        return 0
    if args.write:
        result = retake(root)
        moved = [f"{row['key']}:{','.join(row['changed']) or 'byte-identical'}" for row in result["artifacts"]]
        print(f"post-delete-cascade: {'retook' if result['ok'] else 'FAILED'} ({'; '.join(moved)})")
        for row in result["artifacts"]:
            for problem in row.get("check_after_write", []):
                print(f"post-delete-cascade: {row['key']}: {problem}", file=sys.stderr)
        return 0 if result["ok"] else 1
    problems = check(root)
    for problem in problems:
        print(f"post-delete-cascade: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("post-delete-cascade: every cascaded artifact is current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
