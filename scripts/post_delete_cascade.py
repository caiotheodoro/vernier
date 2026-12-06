"""The generated-artifact cascade of the history-waiver removal.

The removal is not only the three-file patch. Its post-delete observation changes
`docs/HISTORY-WAIVER-CLEANUP.{json,md}`, and artifacts that hash or quote that evidence are no
longer what their generators write. This module is the small explicit model of that cascade:

    python3 scripts/post_delete_cascade.py plan     # the dependency order and why
    python3 scripts/post_delete_cascade.py --check  # every cascaded artifact is current
    python3 scripts/post_delete_cascade.py --write  # retake them in dependency order

It deletes no branch and changes no waiver rule. The cascade has two artifacts: the
post-delete execution-readiness package, whose dependency-closed pin table includes the scan
and cleanup machinery the removal edits, and the owner-decision dossier, which byte-hashes the
cleanup report. Keeping those dependencies implicit is what let the post-removal tree fail
its currency tests even though the removal itself had done exactly what it said. The model is
deliberately separate from the close chain: this is the local repair needed for the tree the
removal leaves to be internally consistent; the close chain decides when the same artifacts
are retaken across pushes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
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

ARTIFACTS: tuple[CascadedArtifact, ...] = (POSTDELETE_READINESS, OWNER_DOSSIER)
WRITES = tuple(path for artifact in ARTIFACTS for path in artifact.files)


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
        "not_a_rule_change": "the D211 reading of the post-removal validation failures is unchanged",
    }


def _sha256(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def retake(root: Path) -> dict[str, Any]:
    """Regenerate every cascaded artifact. Returns which files moved; raises no partial success."""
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
            else:  # pragma: no cover - this keeps a bad future row loud
                raise RuntimeError(f"no retake implementation for cascade artifact `{artifact.key}`")
        except (RuntimeError, ValueError, KeyError, TypeError, json.JSONDecodeError, odd.DossierError) as exc:
            error = str(exc)
        after = {rel: _sha256(root / rel) for rel in artifact.files}
        changed = [rel for rel in artifact.files if before.get(rel) != after.get(rel)]
        missing = [rel for rel in artifact.files if after.get(rel) is None]
        row_ok = not error and not missing
        ok = ok and row_ok
        rows.append({"key": artifact.key, "changed": changed, "missing": missing, "error": error, "ok": row_ok})
    return {"ok": ok, "artifacts": rows}


def check(root: Path) -> list[str]:
    """Ask each artifact's own checker; do not restate its byte comparison here."""
    problems = []
    for artifact in ARTIFACTS:
        if artifact.key == POSTDELETE_READINESS.key:
            import postdelete_execution_readiness as readiness  # noqa: PLC0415

            problems.extend(readiness.check(root))
        elif artifact.key == OWNER_DOSSIER.key:
            problems.extend(odd.check(root))
        else:  # pragma: no cover
            problems.append(f"no check implementation for cascade artifact `{artifact.key}`")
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
