"""Freeze gate: files that are frozen stay byte-identical to `docs/FROZEN.sha256`.

`docs/PRE-REGISTRATION.md` and `docs/RUBRIC.md` were frozen by convention only: nothing failed
when one was edited. `docs/PREREG-V2.md` has had its own digest file since it was frozen; this
generalises that to every sealed input -- both registrations, the rubric, every drawn sample
under `data/membership/`, the human labels and the gold-set judge output.

The manifest is `sha256sum` format, so `sha256sum -c docs/FROZEN.sha256` verifies it with no
Python at all. `--write` only ever *adds* a missing path: it refuses to replace a digest that
is already recorded. Changing a frozen file is therefore two visible acts in one diff -- the
file and a hand-edited manifest line -- and `AGENTS.md` rule 1 requires a `docs/DECISIONS.md`
entry beside them.

`--base REF` additionally fails if any commit between REF and HEAD touched a frozen path or
removed a manifest line, which is what CI runs on a pull request.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST = "docs/FROZEN.sha256"

# Every tracked file matching one of these must have a manifest line.
FROZEN_GLOBS: tuple[str, ...] = (
    "docs/PRE-REGISTRATION.md",
    "docs/RUBRIC.md",
    "docs/PREREG-V2.md",
    "docs/PREREG-V2.md.sha256",
    "data/membership/*.json",
    "data/labels/*/*.json",
    "data/gold_judged/*.json",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_manifest(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for number, line in enumerate(path.read_text().splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        digest, sep, name = line.partition("  ")
        if not sep or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError(f"{path.name}:{number}: not a `<sha256>  <path>` line")
        if name in entries:
            raise ValueError(f"{path.name}:{number}: {name} is listed twice")
        entries[name] = digest
    return entries


def _git_lines(root: Path, *args: str) -> list[str]:
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return [line for line in proc.stdout.split("\0" if "-z" in args else "\n") if line]


def is_frozen(path: str) -> bool:
    # fnmatch's `*` crosses `/`; the globs are meant per path segment.
    return any(
        fnmatch.fnmatchcase(path, glob) and path.count("/") == glob.count("/") for glob in FROZEN_GLOBS
    )


def frozen_tracked(root: Path) -> list[str]:
    return sorted(p for p in _git_lines(root, "ls-files", "-z") if is_frozen(p))


def verify(root: Path) -> list[str]:
    manifest_path = root / MANIFEST
    if not manifest_path.is_file():
        return [f"{MANIFEST} is missing: nothing is frozen without it"]
    try:
        manifest = read_manifest(manifest_path)
    except ValueError as exc:
        return [str(exc)]
    findings = []
    for name, digest in sorted(manifest.items()):
        path = root / name
        if not path.is_file():
            findings.append(f"{name}: frozen, but the file is gone")
        elif (actual := sha256(path)) != digest:
            findings.append(f"{name}: frozen at {digest[:12]}, now {actual[:12]}")
    for name in frozen_tracked(root):
        if name not in manifest:
            findings.append(f"{name}: matches a frozen pattern but has no line in {MANIFEST}")
    return findings


def verify_against_base(root: Path, base: str) -> list[str]:
    """No commit in base..HEAD touched a frozen path that already existed at base."""
    findings = []
    at_base = set(_git_lines(root, "ls-tree", "-r", "-z", "--name-only", base))
    changed = _git_lines(root, "diff", "-z", "--name-only", "--no-renames", f"{base}...HEAD")
    for name in changed:
        if is_frozen(name) and name in at_base:
            findings.append(f"{name}: frozen, and changed between {base} and HEAD")
    if MANIFEST in at_base and MANIFEST in changed:
        proc = subprocess.run(
            ["git", "-C", str(root), "show", f"{base}:{MANIFEST}"], capture_output=True, text=True, check=True
        )
        before = {line for line in proc.stdout.splitlines() if line.strip() and not line.startswith("#")}
        now = {line for line in (root / MANIFEST).read_text().splitlines() if line.strip()}
        for line in sorted(before - now):
            findings.append(f"{MANIFEST}: line removed or rewritten since {base}: {line[:12]}…  {line[66:]}")
    return findings


def write(root: Path) -> int:
    manifest_path = root / MANIFEST
    manifest = read_manifest(manifest_path) if manifest_path.is_file() else {}
    added = 0
    for name in frozen_tracked(root):
        if name not in manifest:
            manifest[name] = sha256(root / name)
            added += 1
    header = (
        "# Frozen files and their SHA-256. Verify: `make check-frozen` or `sha256sum -c --quiet`\n"
        "# after stripping these comment lines. Written by scripts/check_frozen.py --write, which\n"
        "# only adds lines. Editing a line is a deviation: docs/DECISIONS.md, AGENTS.md rule 1.\n"
    )
    body = "".join(f"{digest}  {name}\n" for name, digest in sorted(manifest.items()))
    manifest_path.write_text(header + body)
    print(f"check-frozen: wrote {MANIFEST}: {len(manifest)} entries, {added} added, none replaced.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--write", action="store_true", help="add missing paths to the manifest; never replaces a digest")
    parser.add_argument("--base", help="also fail if base...HEAD touches a frozen path")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write:
        return write(root)
    try:
        findings = verify(root)
        if args.base:
            findings.extend(verify_against_base(root, args.base))
    except RuntimeError as exc:
        print(f"check-frozen: REFUSING, could not run: {exc}", file=sys.stderr)
        return 2
    if findings:
        for finding in findings:
            print(f"check-frozen: {finding}", file=sys.stderr)
        print(f"check-frozen: REFUSING, {len(findings)} finding(s).", file=sys.stderr)
        return 1
    n = len(read_manifest(root / MANIFEST))
    suffix = f", and none changed since {args.base}" if args.base else ""
    print(f"check-frozen: {n} frozen files match {MANIFEST}{suffix}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
