"""Privacy gate (`AGENTS.md` rule 5): `docs/private/` never leaves the machine.

The gate this replaces asked one question -- does `git add -A --dry-run` mention
`docs/private` -- which is silent in four cases that matter: the directory does not exist on
this machine (CI) while the ignore rule has been deleted; a private file is already tracked;
one was committed and later removed, so it is still in history; or its *text* was pasted into a
public document. Each is a separate check here, and each fails closed.

A finding never prints private content: a leaked line is reported as the public file and line
that carries it plus a 12-hex digest of the private line. A one-member hosted validation-log
zip is scanned through its in-memory `validate.log` member rather than as opaque outer bytes (D252).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

import validation_log_zip as vzip

_REPO_ROOT = Path(__file__).resolve().parent.parent

PRIVATE_DIR = "docs/private"
# Built or staged release trees that are published from this machine but are not tracked, so
# `git ls-files` cannot see them. Scanned when present.
RELEASE_DIRS = ("hf", "space/dist", "space/public", "paper/generated")
# Shorter lines are headings, list markers and boilerplate that a public file can share with a
# private one by coincidence.
MIN_LEAK_CHARS = 40
_WS = re.compile(r"\s+")


class GateError(Exception):
    """The gate could not run (not a git checkout, git missing). Never a pass."""


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, check=False
        )
    except FileNotFoundError as exc:
        raise GateError("git is not installed") from exc
    if check and proc.returncode != 0:
        raise GateError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc


def _normalise(line: str) -> str:
    return _WS.sub(" ", line).strip().lower()


def check_ignore_rule(root: Path) -> list[str]:
    """The rule must hold whether or not the directory exists on this machine."""
    findings = []
    for probe in (f"{PRIVATE_DIR}/probe.md", f"{PRIVATE_DIR}/nested/dir/probe.md"):
        proc = _git(root, "check-ignore", "-q", "--no-index", probe, check=False)
        if proc.returncode == 1:
            findings.append(f"ignore rule missing: {probe} is not ignored by .gitignore")
        elif proc.returncode != 0:
            raise GateError(f"git check-ignore failed: {proc.stderr.strip()}")
    return findings


def check_not_tracked(root: Path) -> list[str]:
    tracked = _git(root, "ls-files", "-z", "--", PRIVATE_DIR).stdout.split("\0")
    return [f"tracked or staged: {path}" for path in tracked if path]


def check_not_stageable(root: Path) -> list[str]:
    """The original gate, kept: nothing under docs/private/ would be added by `git add -A`."""
    out = _git(root, "add", "-A", "--dry-run").stdout
    return [f"stageable: {line}" for line in out.splitlines() if PRIVATE_DIR in line]


def is_shallow(root: Path) -> bool:
    return _git(root, "rev-parse", "--is-shallow-repository").stdout.strip() == "true"


def check_history(root: Path) -> list[str]:
    """No commit reachable from any ref ever carried a path under docs/private/."""
    out = _git(root, "log", "--all", "--format=%H", "--name-only", "--", PRIVATE_DIR).stdout
    commits = [line for line in out.splitlines() if re.fullmatch(r"[0-9a-f]{40}", line)]
    return [f"in history: commit {sha} touches {PRIVATE_DIR}/" for sha in commits]


def check_symlinks(root: Path) -> list[str]:
    """A tracked symlink into docs/private/ publishes its target on any copy that follows links."""
    findings = []
    private = (root / PRIVATE_DIR).resolve()
    for line in _git(root, "ls-files", "-s", "-z").stdout.split("\0"):
        if not line.startswith("120000"):
            continue
        path = line.split("\t", 1)[1]
        link = root / path
        if not link.is_symlink():
            continue
        target = (link.parent / os.readlink(link)).resolve()
        if target == private or private in target.parents:
            findings.append(f"symlink into {PRIVATE_DIR}/: {path}")
    return findings


def _private_lines(root: Path) -> dict[str, str]:
    """Normalised distinctive line -> digest, for every text file under docs/private/."""
    lines: dict[str, str] = {}
    private = root / PRIVATE_DIR
    if not private.is_dir():
        return lines
    for path in sorted(p for p in private.rglob("*") if p.is_file()):
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for raw in text.splitlines():
            norm = _normalise(raw)
            if len(norm) >= MIN_LEAK_CHARS:
                lines[norm] = hashlib.sha256(norm.encode()).hexdigest()[:12]
    return lines


def _public_files(root: Path) -> list[Path]:
    files = {root / p for p in _git(root, "ls-files", "-z").stdout.split("\0") if p}
    private = root / PRIVATE_DIR
    for rel in RELEASE_DIRS:
        base = root / rel
        if base.is_dir():
            files.update(
                p for p in base.rglob("*") if p.is_file() and "node_modules" not in p.parts
            )
    return sorted(p for p in files if p.is_file() and private not in p.parents)


def check_content_leak(root: Path) -> list[str]:
    """No distinctive line of a private file appears in a tracked file or a release tree.

    A line that a public file carried first and a private note quotes is reported too: the gate
    cannot tell the direction, and the fix (reword the private note) costs nothing.
    """
    private = _private_lines(root)
    if not private:
        return []
    findings = []
    for path in _public_files(root):
        try:
            data = path.read_bytes()
        except OSError:
            continue
        rel = path.relative_to(root).as_posix()
        payload, payload_error = vzip.single_member_payload(data)
        texts: list[tuple[str, str]] = []
        if payload_error is None and payload is not None:
            # A rule-15 artifact is a binary zip outside and one text validation log inside.
            # Scanning only the outer bytes would let a private line hide in the compressed log.
            texts.append((f"{rel}!{vzip.VALIDATION_LOG_MEMBER}", payload.decode("utf-8", errors="replace")))
        else:
            try:
                texts.append((rel, data.decode("utf-8")))
            except UnicodeDecodeError:
                continue
        for label, text in texts:
            for number, raw in enumerate(text.splitlines(), start=1):
                norm = _normalise(raw)
                if len(norm) < MIN_LEAK_CHARS:
                    continue
                digest = private.get(norm)
                if digest is None:
                    # A private line quoted inside a longer public line.
                    digest = next((d for line, d in private.items() if line in norm), None)
                if digest is not None:
                    findings.append(f"private text in public file: {label}:{number} (line digest {digest})")
    return findings


def check_release_trees(root: Path) -> list[str]:
    """No built release tree contains a path component named `private`."""
    findings = []
    for rel in RELEASE_DIRS:
        base = root / rel
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if "node_modules" in path.parts:
                continue
            if "private" in (part.lower() for part in path.relative_to(base).parts):
                findings.append(f"release tree carries a private path: {path.relative_to(root)}")
    return sorted(findings)


def run(root: Path, *, require_history: bool) -> tuple[list[str], list[str]]:
    """Return (findings, notes). Any finding fails the gate."""
    if _git(root, "rev-parse", "--is-inside-work-tree", check=False).stdout.strip() != "true":
        raise GateError(f"{root} is not a git work tree; the gate cannot vouch for it")
    findings = [
        *check_ignore_rule(root),
        *check_not_tracked(root),
        *check_not_stageable(root),
        *check_symlinks(root),
        *check_content_leak(root),
        *check_release_trees(root),
    ]
    notes = []
    if is_shallow(root):
        message = "shallow clone: history was not searched for docs/private/"
        if require_history:
            findings.append(f"{message} (--require-history)")
        else:
            notes.append(message)
    else:
        findings.extend(check_history(root))
    if not (root / PRIVATE_DIR).is_dir():
        notes.append(f"{PRIVATE_DIR}/ is absent here: the content-leak check had nothing to compare")
    return findings, notes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument(
        "--require-history",
        action="store_true",
        help="fail in a shallow clone, where history cannot be searched (CI sets this)",
    )
    args = parser.parse_args(argv)
    try:
        findings, notes = run(args.root.resolve(), require_history=args.require_history)
    except GateError as exc:
        print(f"privacy-gate: REFUSING, could not run: {exc}", file=sys.stderr)
        return 2
    for note in notes:
        print(f"privacy-gate: note: {note}")
    if findings:
        for finding in findings:
            print(f"privacy-gate: {finding}", file=sys.stderr)
        print(f"privacy-gate: REFUSING, {len(findings)} finding(s).", file=sys.stderr)
        return 1
    print(f"privacy-gate: {PRIVATE_DIR}/ is ignored, untracked and unstageable; see notes above for what was not checked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
