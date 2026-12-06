"""Slim-release hygiene: what is tracked, and what is staged for release, is small, textual,
and free of the media and credential files `.gitignore` is supposed to keep out.

`.gitignore` only stops `git add` from picking a file up by accident; `git add -f`, a rule
reordered so a later negation wins (it has happened here: see the `responses.jsonl` comment in
`.gitignore`), or an exporter that starts copying frames all get past it. `docs/ETHICS.md`
promises that no image leaves except the Space's thumbnail atlas, and
`scripts/export_hf_dataset.py` promises "No image bytes, ever". Those are checked here by
content (magic bytes and embedded base64), not by file extension.

The one archive-container exception is not textual on the outside: a rule-15 hosted
validation-log artifact zip whose evidence payload is exactly one text `validate.log` (D252).
That exception is scoped by content address, manifest kind, evidence semantics and container
shape below; it is not a general permission to track zips.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import evidence_archive
import validation_log_zip as vzip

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

# D252: one evidence-archive shape is exempt from the archive-extension rule. This is not a
# general zip allowlist: the path must be the content-addressed object name of exactly one
# manifest entry of kind `hosted-validation-log-artifact`, the entry and bytes must pass rule
# 15 as `check-evidence-archive` defines it, and the container must be the simple one-member
# shape whose text payload the privacy and secret scans also read. A zip failing any of that
# remains forbidden even under docs/archive/objects/.
_ARCHIVE_ZIP_OBJECT = re.compile(r"^docs/archive/objects/([0-9a-f]{64})\.zip$")


def _hosted_validation_log_entries(root: Path) -> dict[str, list[dict[str, Any]]]:
    """Manifest entries for hosted validation-log artifacts, indexed by object path.

    A missing or malformed manifest simply means no exemptions; `check-evidence-archive` owns
    the finding about the manifest itself.
    """
    try:
        manifest = json.loads((root / evidence_archive.MANIFEST).read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(manifest, dict):
        return {}
    objects = manifest.get("objects")
    if not isinstance(objects, list):
        return {}
    entries: dict[str, list[dict[str, Any]]] = {}
    for entry in objects:
        if not isinstance(entry, dict) or entry.get("kind") != evidence_archive.HOSTED_VALIDATION_LOG:
            continue
        rel = entry.get("object")
        if isinstance(rel, str):
            entries.setdefault(rel, []).append(entry)
    return entries


def _is_exempted_validation_log_zip(rel: str, data: bytes, entries: dict[str, list[dict[str, Any]]]) -> bool:
    """Whether `rel` is the narrow rule-15 evidence shape D252 exempts from `*.zip`."""
    match = _ARCHIVE_ZIP_OBJECT.fullmatch(rel)
    digest = hashlib.sha256(data).hexdigest()
    if match is None or match.group(1) != digest:
        return False
    matching = entries.get(rel, [])
    if len(matching) != 1:
        return False
    entry = matching[0]
    if entry.get("sha256") != digest or entry.get("bytes") != len(data):
        return False
    # Rule 15 is the evidence semantics: exact served bytes, exactly one validate.log,
    # canonical v2 provenance, API/run/artifact self-consistency and step/exit agreement.
    # Passing it here does not replace `make check-evidence-archive`; it prevents this gate
    # from admitting a zip merely because it sits under the archive directory.
    if evidence_archive.hosted_validation_log_fields_errors(entry, data, {}):
        return False
    payload, container_error = vzip.single_member_payload(data)
    if container_error is not None or payload is None:
        return False
    if vzip.simple_container_findings(data):
        return False
    # The payload is the text the privacy and secret scans read nested inside the zip. A NUL
    # or inlined image makes the member non-textual for this gate even if a validator would
    # tolerate those bytes in command output.
    if b"\0" in payload[:8192] or _EMBEDDED.search(payload):
        return False
    return True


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


def check_file(
    root: Path,
    rel: str,
    *,
    size_cap: bool,
    validation_log_entries: dict[str, list[dict[str, Any]]] | None = None,
) -> list[str]:
    path = root / rel
    findings = []
    allowed = _matches(rel, ALLOWED_PATHS)
    if path.is_symlink():
        return [f"{rel}: symlink (a release copy may follow it out of the tree)"]
    data = path.read_bytes()
    entries = validation_log_entries if validation_log_entries is not None else _hosted_validation_log_entries(root)
    exempted_validation_log = _is_exempted_validation_log_zip(rel, data, entries)
    if _matches(rel.lower(), FORBIDDEN_NAMES) and not (allowed or exempted_validation_log):
        findings.append(f"{rel}: forbidden file type")
    size = path.stat().st_size
    if size_cap and size > MAX_TRACKED_BYTES and not _matches(rel, LARGE_ALLOWED):
        findings.append(f"{rel}: {size} bytes exceeds the {MAX_TRACKED_BYTES}-byte cap and is not in LARGE_ALLOWED")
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
    validation_log_entries = _hosted_validation_log_entries(root)
    total = 0
    for rel in tracked:
        findings.extend(check_file(root, rel, size_cap=True, validation_log_entries=validation_log_entries))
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
