"""Resolve the commit CI's freeze gate compares HEAD against, for every event that runs it.

`scripts/check_frozen.py --base REF` fails if a commit between REF and HEAD touched a frozen
path or removed a manifest line. Before D108 the workflow chose REF inline: the pull request's
base, else the previous head of the pushed branch, else nothing. "Nothing" was the first push
of a branch and every forced push, which is how an integration branch arrives; a rerun or a
manual run had no previous head either. Those runs checked the manifest only, so a branch that
edited a frozen file *and* its manifest line in the same push went green.

The rule here, in order:

1. pull request            -> `origin/<base branch>`. Not resolvable is an error, not a skip.
2. any other branch than
   the default one         -> `origin/<default branch>`. `check_frozen` diffs `base...HEAD`, so
                              this covers every commit the branch has that the default branch
                              does not, however it was pushed and whatever was cancelled.
3. the default branch      -> the previous head, if the event carries one that is an ancestor
                              of HEAD.
4. otherwise               -> no base. Printed as a warning; the manifest check still runs.

The base is printed on stdout (empty for rule 4) and the reason on stderr, so the workflow
can pass it to `check_frozen.py --base` and the log says which rule applied.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_ZERO = "0" * 40


class BaseError(RuntimeError):
    """A base the event names cannot be used. CI fails; it does not fall back."""


@dataclass(frozen=True)
class Resolution:
    base: str | None
    rule: str
    reason: str


def _git_ok(root: Path, *args: str) -> bool:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False).returncode == 0


def _is_commit(root: Path, ref: str) -> bool:
    return _git_ok(root, "cat-file", "-e", f"{ref}^{{commit}}")


def resolve(
    root: Path, *, event: str, base_ref: str, before: str, ref_name: str, default_branch: str
) -> Resolution:
    shallow = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--is-shallow-repository"], capture_output=True, text=True, check=False
    )
    if shallow.returncode != 0:
        raise BaseError(f"not a git repository: {shallow.stderr.strip()}")
    if shallow.stdout.strip() == "true":
        raise BaseError("the clone is shallow: a base cannot be compared without history (fetch-depth: 0)")
    if event.startswith("pull_request") or base_ref:
        if not base_ref:
            raise BaseError(f"event {event} carries no base branch")
        base = f"origin/{base_ref}"
        if not _is_commit(root, base):
            raise BaseError(f"the pull request's base {base} is not in this clone")
        return Resolution(base, "pull-request-base", f"pull request into {base_ref}")
    if not default_branch:
        raise BaseError("the default branch was not given")
    if ref_name != default_branch:
        base = f"origin/{default_branch}"
        if not _is_commit(root, base):
            raise BaseError(f"{base} is not in this clone, so {ref_name or 'this ref'} has nothing to be compared with")
        if not _git_ok(root, "merge-base", base, "HEAD"):
            raise BaseError(f"HEAD shares no history with {base}")
        return Resolution(base, "default-branch", f"{ref_name or 'this ref'} is not {default_branch}: every commit it adds is checked")
    if before and before != _ZERO and _is_commit(root, before) and _git_ok(root, "merge-base", "--is-ancestor", before, "HEAD"):
        return Resolution(before, "previous-head", f"push to {default_branch}")
    why = "no previous head in the event" if not before or before == _ZERO else f"previous head {before[:12]} is not an ancestor of HEAD"
    return Resolution(None, "manifest-only", f"{default_branch}, {why}")


def main(argv: list[str] | None = None) -> int:
    env = os.environ
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--event", default=env.get("GITHUB_EVENT_NAME", ""))
    parser.add_argument("--base-ref", default=env.get("GITHUB_BASE_REF", ""))
    parser.add_argument("--before", default=env.get("BEFORE_SHA", ""))
    parser.add_argument("--ref-name", default=env.get("GITHUB_REF_NAME", ""))
    parser.add_argument("--default-branch", default=env.get("DEFAULT_BRANCH", ""))
    args = parser.parse_args(argv)
    try:
        found = resolve(
            args.root.resolve(), event=args.event, base_ref=args.base_ref, before=args.before,
            ref_name=args.ref_name, default_branch=args.default_branch,
        )
    except BaseError as exc:
        print(f"ci-freeze-base: REFUSING: {exc}", file=sys.stderr)
        return 2
    if found.base is None:
        # `::warning::` is a GitHub annotation: the run's summary page shows it.
        print(f"::warning::freeze gate has no base commit ({found.reason}): manifest check only", file=sys.stderr)
    else:
        print(f"ci-freeze-base: {found.base} [{found.rule}] {found.reason}", file=sys.stderr)
    print(found.base or "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
