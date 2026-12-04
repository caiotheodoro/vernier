"""Slim-release hygiene: what is tracked, and what is staged for release, is small, textual,
and free of the media and credential files `.gitignore` is supposed to keep out.

`.gitignore` only stops `git add` from picking a file up by accident; `git add -f`, a rule
reordered so a later negation wins (it has happened here: see the `responses.jsonl` comment in
`.gitignore`), or an exporter that starts copying frames all get past it. `docs/ETHICS.md`
promises that no image leaves except the Space's thumbnail atlas, and
`scripts/export_hf_dataset.py` promises "No image bytes, ever". Those are checked here by
content (magic bytes and embedded base64), not by file extension.
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent

MAX_TRACKED_BYTES = 1 << 20  # 1 MiB
# Tracked files allowed past the cap: each backs a claim and is named in `.gitignore` with the
# decision that tracked it (D062, D069, D072, D127).
LARGE_ALLOWED: tuple[str, ...] = (
    "data/dinov2_features_frozen.json",
    "data/membership/*.json",
    "data/rung1_stored_labels.json",
    "data/h2_design_effect.S10k-*.responses.jsonl",
    # D221: the decision log is append-only text and no entry may be edited or removed, so it cannot be
    # brought back under the cap. Named here, by its one path, when the fourteenth integration's entries
    # took it past the cap. The content checks below (file type, embedded image data) still read it.
    "docs/DECISIONS.md",
)

# Name patterns that must never be tracked or staged for release, with the exceptions that are.
FORBIDDEN_NAMES: tuple[str, ...] = (
    ".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*", "*.kdbx",
    "*.parquet", "*.mp4", "*.mov", "*.avi", "*.mkv",
    "*.png", "*.jpg", "*.jpeg", "*.gif", "*.bmp", "*.tif", "*.tiff", "*.webp",
    "*.pdf", "*.zip", "*.tar", "*.gz", "*.tgz", "*.7z",
    "*.pt", "*.pth", "*.ckpt", "*.safetensors", "*.onnx", "*.pkl", "*.pickle", "*.npy", "*.npz", "*.joblib",
    "*.sqlite", "*.db", "*.ipynb",
)
ALLOWED_PATHS: tuple[str, ...] = (
    ".env.example",
    "data/rung1_probe.joblib",  # D064: the fitted rung-1 probe is the artifact
    "space/public/atlas/*.webp",  # D073: the 24-frame thumbnail atlas
    # the same two, where the exporters and the Space build copy them
    "space/dist/atlas/*.webp",
    "hf/model/*.joblib",
    # and where `make hf-package` copies those two again, byte for byte (D124)
    "hf/package/model/*.joblib",
    "hf/package/space/atlas/*.webp",
)

# Trees built on this machine and published from it. Untracked, so scanned from disk if present.
RELEASE_DIRS: tuple[str, ...] = ("hf", "space/dist")

_MAGIC: tuple[tuple[bytes, int, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", 0, "PNG image"),
    (b"\xff\xd8\xff", 0, "JPEG image"),
    (b"GIF8", 0, "GIF image"),
    (b"WEBP", 8, "WebP image"),
    (b"ftyp", 4, "MP4/MOV video"),
    (b"PAR1", 0, "Parquet file"),
)
# An image inlined into JSON or HTML: a data URL with a payload, or the base64 opening of a
# JPEG/PNG/WebP followed by more base64. The payload is required so that code which *builds*
# a data URL (`src/vernier/judges/qwen3vl.py`) is not mistaken for a file that carries one.
_EMBEDDED = re.compile(
    rb"(?:data:image/[a-z0-9.+-]+;base64,|(?<![A-Za-z0-9+/])(?:/9j/4AAQ|iVBORw0KGgo|UklGR))[A-Za-z0-9+/]{64,}"
)


def _matches(path: str, globs: tuple[str, ...]) -> bool:
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(path, g) or ("/" not in g and fnmatch.fnmatchcase(name, g)) for g in globs)


def _git_z(root: Path, *args: str) -> list[str]:
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return [p for p in proc.stdout.split("\0") if p]


def sniff(data: bytes) -> str | None:
    for magic, offset, label in _MAGIC:
        if data[offset : offset + len(magic)] == magic:
            return label
    return None


def check_file(root: Path, rel: str, *, size_cap: bool) -> list[str]:
    path = root / rel
    findings = []
    allowed = _matches(rel, ALLOWED_PATHS)
    if path.is_symlink():
        return [f"{rel}: symlink (a release copy may follow it out of the tree)"]
    if _matches(rel.lower(), FORBIDDEN_NAMES) and not allowed:
        findings.append(f"{rel}: forbidden file type")
    size = path.stat().st_size
    if size_cap and size > MAX_TRACKED_BYTES and not _matches(rel, LARGE_ALLOWED):
        findings.append(f"{rel}: {size} bytes exceeds the {MAX_TRACKED_BYTES}-byte cap and is not in LARGE_ALLOWED")
    data = path.read_bytes()
    kind = sniff(data)
    if kind and not allowed:
        findings.append(f"{rel}: content is a {kind}, whatever its name says")
    if kind is None and b"\0" not in data[:8192]:
        if _EMBEDDED.search(data):
            findings.append(f"{rel}: embeds base64 image data")
    return findings


def check_tracked(root: Path) -> tuple[list[str], int, int]:
    findings: list[str] = []
    for rel in _git_z(root, "ls-files", "-z", "-i", "-c", "--exclude-standard"):
        findings.append(f"{rel}: tracked although .gitignore ignores it")
    tracked = [p for p in _git_z(root, "ls-files", "-z") if (root / p).exists() or (root / p).is_symlink()]
    total = 0
    for rel in tracked:
        findings.extend(check_file(root, rel, size_cap=True))
        if not (root / rel).is_symlink():
            total += (root / rel).stat().st_size
    return findings, len(tracked), total


def check_release_dirs(root: Path) -> tuple[list[str], list[str]]:
    findings: list[str] = []
    present = []
    for rel in RELEASE_DIRS:
        base = root / rel
        if not base.is_dir():
            continue
        present.append(rel)
        for path in sorted(p for p in base.rglob("*") if p.is_file() or p.is_symlink()):
            findings.extend(check_file(root, path.relative_to(root).as_posix(), size_cap=False))
    return findings, present


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        findings, n_tracked, total = check_tracked(root)
        staged, present = check_release_dirs(root)
    except RuntimeError as exc:
        print(f"release-hygiene: REFUSING, could not run: {exc}", file=sys.stderr)
        return 2
    findings.extend(staged)
    print(f"release-hygiene: {n_tracked} tracked files, {total} bytes; release trees present: {present or 'none'}.")
    if findings:
        for finding in findings:
            print(f"release-hygiene: {finding}", file=sys.stderr)
        print(f"release-hygiene: REFUSING, {len(findings)} finding(s).", file=sys.stderr)
        return 1
    print("release-hygiene: nothing oversized, ignored-but-tracked, credential-named or image-bearing.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
