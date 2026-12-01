"""Emit a provenance record for a validation run: which commit, which interpreter, which locked
dependencies, and the SHA-256 of every artifact a claim rests on.

CI uploads this beside its logs, so a green run names exactly what was green. It carries no
timestamp and no host name: two runs of the same commit on the same interpreter write the same
bytes, which is what makes the record comparable across runs. Nothing here is typed in; every
field is read from git, the interpreter, or the file it describes.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent

# Tracked paths whose bytes back a published figure, a frozen input, or the resolved environment.
ARTIFACT_PREFIXES: tuple[str, ...] = (
    "MEASUREMENT_CARD.json", "data/", "paper/generated/", "space/public/data/", "space/public/atlas/",
    "docs/FROZEN.sha256", "docs/PRE-REGISTRATION.md", "docs/RUBRIC.md", "docs/PREREG-V2.md",
    "constraints.txt", "pyproject.toml", "space/package-lock.json", ".github/workflows/",
)
# Distributions whose version can move a committed number (D102 F4 for the interpreter itself).
# torch, transformers and pillow produce the DINOv2 features behind the two slow generators.
_DISTRIBUTIONS = ("numpy", "scipy", "scikit-learn", "pydantic", "joblib", "pyarrow", "torch", "transformers", "pillow")


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True)
    return proc.stdout.rstrip("\n")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def build(root: Path) -> dict[str, Any]:
    tracked = [p for p in _git(root, "ls-files", "-z").split("\0") if p]
    artifacts = {
        p: _sha256(root / p)
        for p in sorted(tracked)
        if p.startswith(ARTIFACT_PREFIXES) and (root / p).is_file()
    }
    return {
        "schema": "vernier.ci_provenance/1",
        "git": {
            "commit": _git(root, "rev-parse", "HEAD"),
            "tree": _git(root, "rev-parse", "HEAD^{tree}"),
            "shallow": _git(root, "rev-parse", "--is-shallow-repository") == "true",
            # Tracked files modified or untracked-and-unignored files present at emission time.
            "dirty_paths": sorted(line[3:] for line in _git(root, "status", "--porcelain").splitlines()),
        },
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "machine": platform.machine(),
            "system": platform.system(),
        },
        "distributions": {name: _version(name) for name in _DISTRIBUTIONS},
        "artifacts": artifacts,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--out", type=Path, help="write here instead of stdout")
    parser.add_argument("--require-clean", action="store_true", help="fail if the tree differs from HEAD")
    args = parser.parse_args(argv)
    record = build(args.root.resolve())
    text = json.dumps(record, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
        print(f"ci-provenance: {len(record['artifacts'])} artifacts at {record['git']['commit'][:12]} -> {args.out}")
    else:
        sys.stdout.write(text)
    if args.require_clean and record["git"]["dirty_paths"]:
        print(f"ci-provenance: REFUSING, tree differs from HEAD: {record['git']['dirty_paths']}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
