"""Check the byte fixed point of the two dated snapshots; observe or upload nothing.

The close takes `docs/HF-PUBLISH-PLAN.{json,md}` and `docs/AVAILABILITY.{json,md}` on one
pushed head and commits the four files together. That ordering has a precise fixed-point
property:

- before the snapshot commit, both snapshots name `HEAD` itself, and the work tree differs
  from it only in those four files;
- after it, the snapshots name an ancestor, and every commit between that ancestor and
  `HEAD` together changes only those four files.

In both states the whole tree outside the snapshots' own files is byte for byte the tree the
probes hashed. The commit that records a snapshot therefore cannot move the Space statistics,
the measurement card, a dataset or model input, or a Space build input out from under the
plan. This script makes that property executable instead of leaving it as ordering prose:

    python3 scripts/snapshot_fixed_point.py --check-precommit   # after both probes, before the commit
    python3 scripts/snapshot_fixed_point.py --check-postcommit  # after the one snapshot commit
    python3 scripts/snapshot_fixed_point.py --status            # print the comparison as JSON

Without `--branch` the checks are offline. With it they add one read-only `git ls-remote`,
so a push racing the probes is an error rather than an invisible snapshot head. They do not
retake either probe, contact a publication host, or publish anything.
They also run the two local byte checks the fixed point is meant to preserve:
`snapshot_freshness` for the tracked files and `check_space_build` for the built Space.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_space_build  # noqa: E402
import snapshot_freshness as sf  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
Mode = Literal["precommit", "postcommit"]
SNAPSHOT_FILES = frozenset(sf.SNAPSHOT_FILES)


def _git(root: Path, *args: str) -> tuple[int, str]:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    return done.returncode, done.stdout.strip()


def _head(root: Path) -> str | None:
    code, out = _git(root, "rev-parse", "HEAD")
    return out if code == 0 else None


def _worktree_changes(root: Path) -> tuple[list[str], list[str]] | None:
    """(tracked files changed from HEAD, untracked non-ignored files), or None outside git."""
    code, tracked = _git(root, "diff", "--name-only", "HEAD", "--")
    if code != 0:
        return None
    code, untracked = _git(root, "ls-files", "--others", "--exclude-standard")
    if code != 0:
        return None
    def lines(text: str) -> list[str]:
        return sorted(line for line in text.splitlines() if line)

    return lines(tracked), lines(untracked)


def _committed_changes(root: Path, base: str) -> list[str] | None:
    """Files whose committed bytes differ between `base` and HEAD, or None where not comparable."""
    if _git(root, "cat-file", "-e", f"{base}^{{commit}}")[0] != 0:
        return None
    if _git(root, "merge-base", "--is-ancestor", base, "HEAD")[0] != 0:
        return None
    code, out = _git(root, "diff", "--name-only", base, "HEAD", "--")
    return sorted(line for line in out.splitlines() if line) if code == 0 else None


def remote_head_errors(root: Path, branch: str, remote: str, expected: str, *, expected_name: str = "snapshot head") -> list[str]:
    """Why `remote`'s head of `branch` is not exactly `expected`.

    This is a read-only `git ls-remote`. The snapshot phase asks it immediately before and
    after its local commit so a concurrent push cannot slip between the two network probes
    and leave them describing a head the branch no longer has.
    """
    ref = f"refs/heads/{branch}"
    done = subprocess.run(
        ["git", "-C", str(root), "ls-remote", "--heads", remote, ref],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        return [f"git ls-remote {remote} {ref} failed: {(done.stderr or done.stdout).strip()}"]
    rows = [line.split(None, 1) for line in done.stdout.splitlines() if line.strip()]
    if len(rows) != 1 or len(rows[0]) != 2 or rows[0][1] != ref:
        return [f"{remote} does not serve exactly one head for `{branch}`; the snapshot head cannot be fixed"]
    remote_head = rows[0][0]
    if remote_head != expected:
        return [
            f"{remote} serves {remote_head[:12]} for `{branch}`, not the {expected_name} {expected[:12]}; "
            "a push raced the snapshot phase or the wrong head was pushed"
        ]
    return []


def pushed_head_errors(root: Path, branch: str, remote: str) -> list[str]:
    """Why local HEAD is not exactly the branch head `remote` serves."""
    head = _head(root)
    if head is None:
        return ["not a git work tree at HEAD: the pushed head cannot be checked"]
    return remote_head_errors(root, branch, remote, head, expected_name="local HEAD")


def _load(root: Path) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    errors = []
    plan: dict[str, Any] = {}
    snapshot: dict[str, Any] = {}
    for rel, key in ((sf.PLAN, "plan"), (sf.AVAILABILITY, "availability")):
        path = root / rel
        if not path.is_file():
            errors.append(f"{rel} is missing")
            continue
        try:
            value = json.loads(path.read_text())
        except ValueError:
            errors.append(f"{rel} is not valid JSON")
            continue
        if not isinstance(value, dict):
            errors.append(f"{rel} is not a JSON object")
            continue
        if key == "plan":
            plan = value
        else:
            snapshot = value
    return plan, snapshot, errors


def fixed_point_errors(
    root: Path = _ROOT,
    mode: Mode = "postcommit",
    *,
    branch: str | None = None,
    remote: str = "origin",
) -> list[str]:
    """Why the snapshots and the tree are not at the byte fixed point of `mode`."""
    plan, availability, errors = _load(root)
    if errors:
        return errors
    head = _head(root)
    if head is None:
        return ["not a git work tree at HEAD: the snapshot fixed point cannot be checked"]
    plan_commit = str(plan.get("built_from_commit", ""))
    availability_commit = str(availability.get("compared_against_commit", ""))
    if not plan_commit:
        errors.append(f"{sf.PLAN} has no built_from_commit")
    if not availability_commit:
        errors.append(f"{sf.AVAILABILITY} has no compared_against_commit")
    if plan_commit and availability_commit and plan_commit != availability_commit:
        errors.append(
            "the snapshots were not taken on one head: "
            f"the publish plan names {plan_commit[:12]} and availability names {availability_commit[:12]}"
        )
    base = plan_commit or availability_commit
    if mode == "precommit":
        if base and base != head:
            errors.append(f"precommit the snapshots must name HEAD {head[:12]}; they name {base[:12]}")
        changes = _worktree_changes(root)
        if changes is None:
            errors.append("git could not list the work tree changes")
        else:
            tracked, untracked = changes
            outside = sorted((set(tracked) | set(untracked)) - SNAPSHOT_FILES)
            if outside:
                errors.append("the work tree differs from the snapshot head outside the four snapshot files: " + ", ".join(outside))
    else:
        if base == head:
            errors.append("the snapshots still name HEAD: the four-file snapshot commit has not been made")
        committed = _committed_changes(root, base) if base else None
        if committed is None:
            errors.append(f"HEAD does not descend in a comparable way from the snapshot head {base[:12]}")
        else:
            outside = sorted(set(committed) - SNAPSHOT_FILES)
            if outside:
                errors.append("commits after the snapshot head changed files outside the four snapshot files: " + ", ".join(outside))
    if branch and base:
        expected = head if mode == "precommit" else base
        errors += remote_head_errors(root, branch, remote, expected)
    if plan.get("tracked_files_differ_from_commit"):
        errors.append(f"{sf.PLAN} says tracked files differed from the commit it names")
    errors += sf.plan_errors(root, plan)
    errors += sf.availability_errors(root, availability)
    errors += check_space_build.space_build_errors(root, plan)
    return errors


def status(
    root: Path = _ROOT,
    mode: Mode = "postcommit",
    *,
    branch: str | None = None,
    remote: str = "origin",
) -> dict[str, Any]:
    """The fixed-point comparison as data, for an operator or a test."""
    plan, availability, load_errors = _load(root)
    head = _head(root)
    base = str(plan.get("built_from_commit") or availability.get("compared_against_commit") or "")
    changes = _worktree_changes(root)
    committed = _committed_changes(root, base) if base and head else None
    errors = load_errors or fixed_point_errors(root, mode, branch=branch, remote=remote)
    return {
        "schema": 1,
        "mode": mode,
        "head": head,
        "snapshot_head": base or None,
        "plan_built_from_commit": plan.get("built_from_commit"),
        "availability_compared_against_commit": availability.get("compared_against_commit"),
        "snapshot_files": sorted(SNAPSHOT_FILES),
        "worktree_tracked_changes": None if changes is None else changes[0],
        "worktree_untracked_changes": None if changes is None else changes[1],
        "committed_changes_since_snapshot_head": committed,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=_ROOT, help=argparse.SUPPRESS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-precommit", action="store_true", help="both probes are written, HEAD is their head, only their files differ")
    mode.add_argument("--check-postcommit", action="store_true", help="the snapshot commit is made and no payload file moved")
    mode.add_argument("--status", action="store_true", help="print the postcommit comparison as JSON")
    parser.add_argument("--branch", help="also require this branch's remote head to be the snapshot head (read-only ls-remote)")
    parser.add_argument("--remote", default="origin", help="remote used with --branch")
    args = parser.parse_args(argv)
    selected: Mode = "precommit" if args.check_precommit else "postcommit"
    result = status(args.root, selected, branch=args.branch, remote=args.remote)
    if args.status:
        print(json.dumps(result, indent=1, sort_keys=True))
    for error in result["errors"]:
        print(f"snapshot-fixed-point: {error}", file=sys.stderr)
    print(f"snapshot-fixed-point {selected}: {'FAIL' if result['errors'] else 'ok'}")
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
