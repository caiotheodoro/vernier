"""Recount strict-red commit ranges at explicit exact heads.

A strict-red report count is meaningful only for the exact head the report describes. This
small control resolves two explicit commit hashes, requires the horizon to be an ancestor of
the head, enumerates `git rev-list` for the range, and derives the count as the length of that
enumeration. It writes nothing unless a caller writes its printed JSON. The control is
procedural git evidence only: it is not validation-green evidence, ledger completion, or a
close claim.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA = "vernier.strict_red_range_count.v1"
_HASH = re.compile(r"[0-9a-f]{40}")


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def compute_range_count(root: Path, horizon_commit: str, final_head: str, *, meaning: str) -> dict[str, Any]:
    """Enumerate and count `horizon_commit..final_head` at caller-supplied exact commits."""
    if not _HASH.fullmatch(horizon_commit):
        raise ValueError(f"horizon {horizon_commit!r} is not a full lowercase commit hash")
    if not _HASH.fullmatch(final_head):
        raise ValueError(f"final head {final_head!r} is not a full lowercase commit hash")
    horizon = _git(root, "rev-parse", horizon_commit).strip()
    head = _git(root, "rev-parse", final_head).strip()
    if horizon != horizon_commit:
        raise RuntimeError(f"{horizon_commit} resolves to {horizon}")
    if head != final_head:
        raise RuntimeError(f"{final_head} resolves to {head}")
    ancestry = subprocess.run(
        ["git", "-C", str(root), "merge-base", "--is-ancestor", horizon_commit, final_head],
        capture_output=True,
        text=True,
        check=False,
    )
    if ancestry.returncode != 0:
        raise RuntimeError(f"{horizon_commit} is not an ancestor of {final_head}: {ancestry.stderr.strip()}")
    revision_range = f"{horizon_commit}..{final_head}"
    commits = tuple(_git(root, "rev-list", "--reverse", revision_range).splitlines())
    merge_count_text = _git(root, "rev-list", "--count", "--merges", revision_range).strip()
    evidence: dict[str, Any] = {
        "schema": SCHEMA,
        "strict_ledger_horizon_commit": horizon_commit,
        "final_head": final_head,
        "revision_range": revision_range,
        "commit_count": len(commits),
        "merge_commit_count": int(merge_count_text),
        "commits_after_horizon": list(commits),
        "count_method": f"len(commits_after_horizon), where commits_after_horizon is git rev-list --reverse {revision_range}; merge count uses --merges on the same range",
        "meaning": meaning,
    }
    problems = range_count_problems(evidence, horizon_commit, final_head)
    if problems:
        raise RuntimeError("internally inconsistent strict-red range count: " + "; ".join(problems))
    return evidence


def range_count_problems(evidence: dict[str, Any], horizon_commit: str, final_head: str) -> list[str]:
    """Internal consistency requirements for a range-count artifact."""
    problems: list[str] = []
    commits = evidence.get("commits_after_horizon")
    if evidence.get("schema") != SCHEMA:
        problems.append(f"schema is {evidence.get('schema')!r}, not {SCHEMA!r}")
    if evidence.get("strict_ledger_horizon_commit") != horizon_commit:
        problems.append("the horizon is not the requested exact commit")
    if evidence.get("final_head") != final_head:
        problems.append("the recounted head is not the requested exact final head")
    if not isinstance(commits, list) or not all(isinstance(commit, str) and _HASH.fullmatch(commit) for commit in commits):
        problems.append("commits_after_horizon is not a list of full commit hashes")
        commits = []
    if isinstance(commits, list):
        if len(set(commits)) != len(commits):
            problems.append("the recount range contains duplicate commit hashes")
        if commits:
            if commits[-1] != final_head:
                problems.append("the recount range does not end at the requested exact final head")
        elif horizon_commit != final_head:
            problems.append("the recount range is empty even though the horizon and final head differ")
        if horizon_commit in commits:
            problems.append("the horizon commit is incorrectly inside the after-horizon range")
        if evidence.get("commit_count") != len(commits):
            problems.append(f"commit_count is {evidence.get('commit_count')!r}, not len(commits)={len(commits)}")
    if not isinstance(evidence.get("merge_commit_count"), int) or int(evidence.get("merge_commit_count", -1)) < 0:
        problems.append("merge_commit_count is not a non-negative integer")
    return sorted(set(problems))


def render_range_count(evidence: dict[str, Any]) -> str:
    return json.dumps(evidence, indent=2, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--horizon", required=True, help="full strict-ledger horizon commit hash")
    parser.add_argument("--head", required=True, help="full exact report head commit hash")
    parser.add_argument(
        "--meaning",
        default="procedural strict-red recount at the explicit report head; not validation green, ledger completion, or a close claim",
        help="one-sentence meaning stored in the emitted JSON",
    )
    args = parser.parse_args(argv)
    try:
        print(render_range_count(compute_range_count(args.root, args.horizon, args.head, meaning=args.meaning)), end="")
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"strict-red-recount: REFUSING: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
