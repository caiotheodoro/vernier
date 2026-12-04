#!/usr/bin/env python3
"""What the post-delete rehearsal's last step would find *without* the removal.

`scripts/history_waiver_followup.py rehearse-removal --validate` applies the waiver's removal
in a scratch clone and expects `make -k validate` there to fail in the two snapshot gates and
in exactly the test files of `SNAPSHOT_TESTS` (D138, D149). Its record reads as a statement
about the removal. It is one only for the files that pass on the commit the rehearsal started
from: a file that already fails there fails after the removal whether or not the removal
touches it.

This script asks that of one commit and writes nothing tracked: it checks the commit out in a
scratch work tree under the system's temporary directory, runs the files of `SNAPSHOT_TESTS`
there with the interpreter it was started with, and prints which of them fail. Default commit:
the `head_commit` of the committed rehearsal record (docs/HISTORY-WAIVER-FOLLOWUP.json).

    python3 scripts/waiver_rehearsal_baseline.py            # the committed record's commit
    python3 scripts/waiver_rehearsal_baseline.py HEAD       # this checkout's commit

Exit 0 when the question was answered, whatever the answer; 2 when it could not be asked:
the commit is not in this clone, pytest did not run to a result, or a test stopped at an
import the interpreter does not have (use the environment `make setup` builds; an interpreter
without the project's dependencies fails these files on any commit, and that says nothing
about the commit). `--keep-log FILE` writes pytest's output outside the tree.
Offline; a few minutes of one core. It decides nothing about D149's rule, which is the owner's.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import history_waiver_followup as hwf  # noqa: E402

_FAILED = re.compile(r"^FAILED (tests/[\w.]+)::", re.M)
_NO_MODULE = re.compile(r"^E\s+(?:ModuleNotFoundError|ImportError): (.+)$", re.M)


def missing_imports(log: str) -> list[str]:
    """What the interpreter could not import, as pytest printed it. One line here means the
    failures are the interpreter's and not the commit's."""
    return sorted(set(_NO_MODULE.findall(log)))


def failing_files(log: str) -> list[str]:
    """The test files with a `FAILED` line in a pytest log, as the rehearsal reads them."""
    return sorted(set(_FAILED.findall(log)))


def baseline(root: Path, commit: str, keep_log: Path | None = None) -> dict[str, Any]:
    full = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", f"{commit}^{{commit}}"], capture_output=True, text=True, check=False)
    if full.returncode != 0:
        raise SystemExit(f"this clone does not hold the commit `{commit}`")
    sha = full.stdout.strip()
    with tempfile.TemporaryDirectory(prefix="waiver-baseline-") as name:
        work = Path(name) / "tree"
        subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "--detach", str(work), sha], check=True, capture_output=True)
        try:
            present = [t for t in hwf.SNAPSHOT_TESTS if (work / t).is_file()]
            run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *present], cwd=work, capture_output=True, text=True, check=False)
        finally:
            subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(work)], check=False, capture_output=True)
    log = run.stdout + run.stderr
    if keep_log is not None:
        keep_log.write_text(log)
    failed = failing_files(log)
    return {
        "commit": sha,
        "removal_applied": False,
        "files_asked": list(hwf.SNAPSHOT_TESTS),
        "files_absent_at_the_commit": sorted(set(hwf.SNAPSHOT_TESTS) - set(present)),
        "files_failing_before_the_removal": failed,
        "files_passing_before_the_removal": sorted(set(present) - set(failed)),
        "tests_failing_before_the_removal": sorted(set(re.findall(r"^FAILED (tests/\S+)", log, re.M))),
        "imports_the_interpreter_lacks": missing_imports(log),
        "pytest_exit": run.returncode,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("commit", nargs="?", help="default: the committed rehearsal record's head_commit")
    parser.add_argument("--keep-log", type=Path, help="write pytest's output to this file (outside the tree)")
    args = parser.parse_args(argv)
    commit = args.commit
    if commit is None:
        record = json.loads((_ROOT / hwf.REPORT_JSON).read_text()).get("removal_rehearsal") or {}
        commit = record.get("head_commit")
        if not commit:
            print("the committed record names no commit", file=sys.stderr)
            return 2
    found = baseline(_ROOT, commit, args.keep_log)
    print(json.dumps(found, indent=2))
    if found["imports_the_interpreter_lacks"]:
        print("a test stopped at an import this interpreter does not have: the question was not asked; use the environment `make setup` builds", file=sys.stderr)
        return 2
    if found["pytest_exit"] not in (0, 1):
        print("pytest did not run to a result", file=sys.stderr)
        return 2
    before = found["files_failing_before_the_removal"]
    print(
        f"at {found['commit'][:12]}, before any removal, {len(before)} of the {len(hwf.SNAPSHOT_TESTS)} files the rehearsal expects to fail already fail"
        + (": a failure of these after the removal is not evidence of what the removal does." if before else ": a failure after the removal is the removal's.")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
