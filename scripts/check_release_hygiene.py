"""Slim-release hygiene: what is tracked, and what is staged for release, is small, textual,
and free of the media and credential files `.gitignore` is supposed to keep out.

`.gitignore` only stops `git add` from picking a file up by accident; `git add -f`, a rule
reordered so a later negation wins (it has happened here: see the `responses.jsonl` comment in
`.gitignore`), or an exporter that starts copying frames all get past it. `docs/ETHICS.md`
promises that no image leaves except the Space's thumbnail atlas, and
`scripts/export_hf_dataset.py` promises "No image bytes, ever". Those are checked here by
content (magic bytes and embedded base64), not by file extension.

The single binary shape understood here is the evidence archive's hosted validation-log zip.
It is not an extension allowlist: digest name, manifest classification, artifact digest/size,
single canonical UTF-8 log member, bounded decompression and embedded-image scanning are all
checked below, and every other zip remains forbidden.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

import evidence_archive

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
# Rule 15 of the evidence archive is the one binary exception this gate understands. The
# exception is evidentiary, not a general zip allowlist: the object name must be the digest of
# the served bytes, the manifest must file those bytes as a hosted validation-log artifact, the
# zip must hold exactly one canonical UTF-8 validate.log, and that log must not smuggle the
# image data this gate exists to keep out. `evidence_archive` reads the member too; the small
# independent read here is deliberate, because release hygiene runs in the pre-commit gate where
# the archive's richer provenance checks do not.
_ARCHIVE_VALIDATION_ZIP = re.compile(r"^docs/archive/objects/([0-9a-f]{64})\.zip$")
MAX_VALIDATION_LOG_MEMBER_BYTES = 16 << 20


def _archived_validation_log_findings(root: Path, rel: str, data: bytes) -> list[str] | None:
    """Findings for the narrow hosted-validation-log zip exception, or None when `rel` is not one."""
    match = _ARCHIVE_VALIDATION_ZIP.fullmatch(rel)
    if match is None:
        return None
    findings: list[str] = []
    digest = hashlib.sha256(data).hexdigest()
    if digest != match.group(1):
        findings.append(f"{rel}: archive object name is not the SHA-256 of the zip bytes")
    manifest_path = root / evidence_archive.MANIFEST
    entries: list[dict[str, Any]] = []
    if not manifest_path.is_file():
        findings.append(f"{rel}: {evidence_archive.MANIFEST} is absent, so nothing classifies the zip as validation evidence")
    else:
        try:
            manifest = json.loads(manifest_path.read_text())
        except json.JSONDecodeError as exc:
            findings.append(f"{rel}: {evidence_archive.MANIFEST} is not readable JSON: {exc}")
            manifest = {}
        objects = manifest.get("objects", []) if isinstance(manifest, dict) else []
        if not isinstance(manifest, dict) or not isinstance(objects, list):
            findings.append(f"{rel}: {evidence_archive.MANIFEST} does not hold an object list")
            objects = []
        entries = [
            entry for entry in objects
            if isinstance(entry, dict) and entry.get("object") == rel and entry.get("kind") == evidence_archive.HOSTED_VALIDATION_LOG
        ]
        if len(entries) != 1:
            findings.append(f"{rel}: the evidence manifest files it as a hosted validation-log artifact {len(entries)} time(s), not once")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zipped:
            infos = [info for info in zipped.infolist() if not info.is_dir()]
            if len(infos) == 1 and infos[0].file_size > MAX_VALIDATION_LOG_MEMBER_BYTES:
                findings.append(f"{rel}: validate.log decompresses to {infos[0].file_size} bytes, over the {MAX_VALIDATION_LOG_MEMBER_BYTES}-byte inspection cap")
                return findings
    except (OSError, RuntimeError, zipfile.BadZipFile):
        pass  # the archive inspector below reports the unreadable zip precisely
    facts, internal = evidence_archive.inspect_hosted_validation_log_zip(data)
    findings.extend(f"{rel}: {finding}" for finding in internal)
    if entries:
        if entries[0].get("sha256") != digest or entries[0].get("bytes") != len(data):
            findings.append(f"{rel}: the manifest object digest or byte count is not the zip bytes")
        artifact_value = entries[0].get("artifact")
        artifact: dict[str, Any] = artifact_value if isinstance(artifact_value, dict) else {}
        if artifact.get("digest") != f"sha256:{digest}" or artifact.get("size_in_bytes") != len(data):
            findings.append(f"{rel}: the manifest's artifact digest or byte count is not the zip bytes")
    if internal:
        return findings
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zipped:
            info = next(item for item in zipped.infolist() if not item.is_dir())
            if info.file_size > MAX_VALIDATION_LOG_MEMBER_BYTES:
                findings.append(f"{rel}: validate.log decompresses to {info.file_size} bytes, over the {MAX_VALIDATION_LOG_MEMBER_BYTES}-byte inspection cap")
            else:
                payload = zipped.read(info)
                if _EMBEDDED.search(payload):
                    findings.append(f"{rel}: validate.log embeds base64 image data")
    except (StopIteration, OSError, RuntimeError, zipfile.BadZipFile) as exc:
        findings.append(f"{rel}: could not inspect the archived validation log member: {exc}")
    if facts.get("zip_sha256") != digest:
        findings.append(f"{rel}: the archive inspector and release hygiene disagree on the zip digest")
    return findings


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
    archived_validation = _archived_validation_log_findings(root, rel, path.read_bytes()) if rel.startswith("docs/archive/objects/") else None
    if archived_validation is not None:
        findings.extend(archived_validation)
    elif _matches(rel.lower(), FORBIDDEN_NAMES) and not allowed:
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
