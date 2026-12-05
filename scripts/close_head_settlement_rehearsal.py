#!/usr/bin/env python3
"""Rehearse settling a closed head's owed hosted run in scratch git repositories.

    python3 scripts/close_head_settlement_rehearsal.py     # offline, writes nothing here

This is not a close and records nothing about the real repository. It builds a small repository
in a temporary directory, runs `scripts/ci_record_close.py`'s real close logic against scripted
in-memory answers standing in for GitHub, and checks the settlement invariant end to end:

- a close leaves its own pushed head `OWED` (no commit records its own run);
- the next close derives that exact commit from history and asks for it under `named_heads`;
- a missing answer and an unfinished answer are refusals that move neither HEAD nor any file;
- a finished answer, written only by a descendant commit, settles the older row;
- repeating the close moves the debt to the newest closed head instead of pretending it away.

Nothing here contacts the network. The scripted run ids are rehearsal labels, not evidence.

Git identity is part of the scratch fixture, never of the machine running the rehearsal:

- the scratch repository carries local `user.name` and `user.email` entries;
- the production close is called with a controlled git environment for its own writes: every
  ambient `GIT_*` variable and `EMAIL` is stripped, global and system git configuration are
  `/dev/null`, and `HOME`/`XDG_CONFIG_HOME` are empty scratch directories;
- the real close is unchanged. `ci_record_close.close` uses this environment only when its
  test-seam `git_env` argument is supplied; with its default, an operator's ordinary git
  identity and configuration still apply.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ci_record_close as crc  # noqa: E402
import ci_runs_status as crs  # noqa: E402
import close_runs  # noqa: E402
import export_paper_tables as ept  # noqa: E402
import observe_ci_runs as ocr  # noqa: E402

BRANCH = "rehearsal/integrated"
PREVIOUS = "rehearsal/previous"
NAME = "settlement-rehearsal"
EMAIL = "rehearsal@example.invalid"
IDENTITY = f"{NAME} <{EMAIL}>"
_GIT_CONFIG_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
}


def _git_overrides(home: Path, xdg_home: Path) -> dict[str, str]:
    """The controlled environment additions for rehearsal git commands.

    Identity is deliberately absent: it must come from the scratch repository's local config,
    so a global identity cannot silently satisfy the production close.
    """
    return {
        **_GIT_CONFIG_ENV,
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(xdg_home),
    }


class Scratch:
    def __init__(self, root: Path, home: Path, xdg_home: Path) -> None:
        self.root = root
        self.git_env = _git_overrides(home, xdg_home)
        self.clock = 1_800_000_000
        self.git("init", "-q", "-b", BRANCH)
        self.git("config", "user.name", NAME)
        self.git("config", "user.email", EMAIL)

    def git(self, *args: str) -> str:
        self.clock += 1
        env = crc.controlled_git_environment(
            {
                **self.git_env,
                "GIT_AUTHOR_DATE": f"{self.clock} +0000",
                "GIT_COMMITTER_DATE": f"{self.clock} +0000",
            }
        )
        return subprocess.run(
            ["git", "-C", str(self.root), *args], capture_output=True, text=True, check=True, env=env
        ).stdout.strip()

    def commit(self, files: dict[str, str], message: str) -> str:
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")


def _stamp_text(rev: str) -> str:
    return f"\\newcommand{{\\vernierGitRev}}{{{rev}}}\n"


def _stamper(root: Path) -> None:
    (root / crc.STAMP).write_text(_stamp_text(ept.content_revision(root)))


def _run(run_id: int, sha: str, *, status: str = "completed", conclusion: str | None = "success") -> dict[str, Any]:
    return {
        "id": run_id,
        "url": f"https://example.invalid/runs/{run_id}",
        "event": "push",
        "head_sha": sha,
        "head_branch": BRANCH,
        "status": status,
        "conclusion": conclusion,
        "attempt": 1,
        "created_at": "2026-01-01T00:00:00Z",
        "pull_requests": 0,
        "jobs": [
            {
                "name": "validate",
                "status": "completed",
                "conclusion": conclusion,
                "steps": [{"name": "gate", "conclusion": conclusion}],
            }
        ],
    }


def _head_row(run: dict[str, Any], branch: str) -> dict[str, Any]:
    return {
        "id": run["id"],
        "url": run["url"],
        "event": "push",
        "head_branch": branch,
        "status": run["status"],
        "conclusion": run["conclusion"],
        "created_at": run["created_at"],
    }


def _observation(
    sha: str,
    run_id: int,
    *,
    branch: str = BRANCH,
    named_runs: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    run = _run(run_id, sha)
    out: dict[str, Any] = {
        "schema": "vernier.ci_runs/1",
        "observed_at": "2026-01-01T00:10:00Z",
        "repository": "rehearsal/vernier",
        "workflow": ".github/workflows/ci.yml",
        "runs_per_branch": 10,
        "branches": {branch: {"http_status": 200, "total_runs": 1, "runs": [run]}},
        "remote_heads": {
            "http_status": 200,
            "push_filter": ["rehearsal/**"],
            "contained_in": {"branch": branch, "head_sha": sha},
            "heads": [
                {
                    "branch": branch,
                    "head_sha": sha,
                    "push_filter_matches": True,
                    "runs_http_status": 200,
                    "runs_for_head": [_head_row(run, branch)],
                    "ancestor_of_containing_head": True,
                }
            ],
        },
    }
    if named_runs is not None:
        out["named_heads"] = {
            "heads": [
                {
                    "head_sha": head_sha,
                    "runs_http_status": 200,
                    "runs_for_head": [_head_row(run, str(run.get("head_branch") or branch)) for run in runs],
                }
                for head_sha, runs in sorted(named_runs.items())
            ]
        }
    return out


def _probe(sha: str, run_id: int) -> Any:
    def probe(_branch: str) -> dict[str, Any]:
        return {
            "http_status": 200,
            "head_sha": sha,
            "runs": [{"id": run_id, "status": "completed", "conclusion": "success"}],
        }

    return probe


def _observer(scripted: dict[str, Any], calls: list[tuple[str, ...]]) -> Any:
    def observe(_branches: list[str], _contained_in: str, _runs: int, *, head_shas: list[str] | None = None) -> dict[str, Any]:
        calls.append(tuple(head_shas or ()))
        return scripted

    return observe


def _close(
    root: Path,
    sha: str,
    run_id: int,
    scripted: dict[str, Any],
    calls: list[tuple[str, ...]],
    git_env: dict[str, str],
) -> dict[str, Any]:
    return crc.close(
        root,
        prober=_probe(sha, run_id),
        observer=_observer(scripted, calls),
        stamper=_stamper,
        git_env=_GIT_ENV,
        sleep=lambda _seconds: None,
        say=lambda _line: None,
        git_env=git_env,
    )


def _initial_tree(scratch: Scratch) -> str:
    old = scratch.commit({"a": "a\n"}, "initial content")
    snapshot = _observation(old, 50, branch=PREVIOUS)
    handoff = f"# handoff\n\n{crs.STATUS_BEGIN}\nplaceholder\n{crs.STATUS_END}\n"
    scratch.commit(
        {
            crc.SNAPSHOT: json.dumps(snapshot, indent=2, sort_keys=True) + "\n",
            crc.RENDERED: ocr.render(snapshot),
            crc.HANDOFF: handoff,
        },
        "an old run record",
    )
    crs.write_status(scratch.root)
    scratch.commit({"integration": "first\n", crc.HANDOFF: (scratch.root / crc.HANDOFF).read_text()}, "first integration content")
    scratch.commit({crc.STAMP: _stamp_text(ept.content_revision(scratch.root))}, "first stamp")
    return scratch.git("rev-parse", "HEAD")


def _next_candidate(scratch: Scratch, name: str) -> str:
    scratch.commit({name: name + "\n"}, "next integration content")
    scratch.commit({crc.STAMP: _stamp_text(ept.content_revision(scratch.root))}, "next stamp")
    return scratch.git("rev-parse", "HEAD")


def _owed(scratch: Scratch) -> list[str]:
    return cast(list[str], close_runs.witness(scratch.root)["owed"])


def _expect_refusal(scratch: Scratch, sha: str, run_id: int, scripted: dict[str, Any], want: str) -> None:
    before = scratch.git("rev-parse", "HEAD")
    try:
        _close(scratch.root, sha, run_id, scripted, [], scratch.git_env)
    except crc.Refusal as exc:
        if not any(want in reason for reason in exc.reasons):
            raise AssertionError(f"refusal lacks {want!r}: {exc.reasons}") from exc
    else:
        raise AssertionError(f"the close did not refuse: {want}")
    if scratch.git("rev-parse", "HEAD") != before or scratch.git("status", "--porcelain", "--untracked-files=no"):
        raise AssertionError("a refused settlement moved HEAD or left tracked files dirty")


def rehearse() -> dict[str, Any]:
    """Run the two-close settlement cycle twice. Returns short SHAs and the exact-SHA calls made."""
    with tempfile.TemporaryDirectory(prefix="vernier-settlement-rehearsal-") as tmp:
        base = Path(tmp)
        home = base / "home"
        home.mkdir()
        xdg_home = base / "xdg-home"
        xdg_home.mkdir()
        root = base / "repo"
        root.mkdir()
        scratch = Scratch(root, home, xdg_home)
        first_candidate = _initial_tree(scratch)
        calls: list[tuple[str, ...]] = []
        _close(scratch.root, first_candidate, 100, _observation(first_candidate, 100), calls, scratch.git_env)
        first_left = scratch.git("rev-parse", "HEAD")
        if _owed(scratch) != [first_left]:
            raise AssertionError("the first close did not leave exactly its own closed head owed")

        second_candidate = _next_candidate(scratch, "second-integration")
        _expect_refusal(
            scratch,
            second_candidate,
            200,
            _observation(second_candidate, 200),
            "lists no run",
        )
        going = _run(201, first_left, status="in_progress", conclusion=None)
        _expect_refusal(
            scratch,
            second_candidate,
            200,
            _observation(second_candidate, 200, named_runs={first_left: [going]}),
            "has not finished",
        )
        settled_run = _run(201, first_left, conclusion="success")
        _close(
            scratch.root,
            second_candidate,
            200,
            _observation(second_candidate, 200, named_runs={first_left: [settled_run]}),
            calls,
            scratch.git_env,
        )
        second_left = scratch.git("rev-parse", "HEAD")
        seen = close_runs.witness(scratch.root)
        if seen["violations"] or _owed(scratch) != [second_left]:
            raise AssertionError(f"after the first settlement: violations={seen['violations']}, owed={_owed(scratch)}")

        third_candidate = _next_candidate(scratch, "third-integration")
        second_settled_run = _run(301, second_left, conclusion="failure")
        _close(
            scratch.root,
            third_candidate,
            300,
            _observation(third_candidate, 300, named_runs={second_left: [second_settled_run]}),
            calls,
            scratch.git_env,
        )
        third_left = scratch.git("rev-parse", "HEAD")
        seen = close_runs.witness(scratch.root)
        if seen["violations"] or _owed(scratch) != [third_left]:
            raise AssertionError(f"after the second settlement: violations={seen['violations']}, owed={_owed(scratch)}")
        exact_calls = [call for call in calls if call]
        if exact_calls != [(first_left,), (second_left,)]:
            raise AssertionError(f"the close did not derive the owed commits exactly: {calls}")
        states = {
            close["left_head"]: [run["state"] for run in close["left_head_runs"]]
            for close in seen["closes"]
        }
        if states.get(first_left) != ["success"] or states.get(second_left) != ["failure"]:
            raise AssertionError(f"settled states are not the observed states: {states}")
        for close in seen["closes"]:
            for run in close["left_head_runs"]:
                if run["held_by"] == close["left_head"]:
                    raise AssertionError("a closed head held its own run")
        identities = set(scratch.git("log", "--format=%an <%ae> / %cn <%ce>").splitlines())
        expected_identity = f"{IDENTITY} / {IDENTITY}"
        if identities != {expected_identity}:
            raise AssertionError(f"a scratch commit did not use the fixture identity: {sorted(identities)}")
        return {
            "first_owed_then_settled": first_left[:12],
            "second_owed_then_settled": second_left[:12],
            "still_owed_by_construction": third_left[:12],
            "exact_commit_calls": [tuple(sha[:12] for sha in call) for call in exact_calls],
            "settled_states": {key[:12]: value for key, value in states.items()},
            "commit_identity": expected_identity,
        }


def main() -> int:
    try:
        found = rehearse()
    except Exception as exc:
        print(f"close-head-settlement-rehearsal: REFUSING: {exc}", file=sys.stderr)
        return 1
    print("close-head-settlement-rehearsal: SYNTHETIC, offline; no network call and no record of this checkout written.")
    print(
        "close-head-settlement-rehearsal: "
        f"{found['first_owed_then_settled']} and {found['second_owed_then_settled']} were OWED after their own closes and SETTLED by descendant exact-commit reads; "
        f"{found['still_owed_by_construction']} is the newest closed head and remains OWED by construction."
    )
    print(
        "close-head-settlement-rehearsal: missing and unfinished exact-commit answers were refused with nothing written; "
        f"observed states were not rewritten ({found['settled_states']}); exact-SHA calls: {found['exact_commit_calls']}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
