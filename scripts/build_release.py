"""Build the public release bundles and their checksum index, deterministically, without
uploading anything.

    python3 scripts/build_release.py                 # writes release/dist/ (gitignored)
    python3 scripts/build_release.py --verify DIR    # re-hash a built release against its index
    python3 scripts/build_release.py --check-frozen  # frozen inputs still equal the committed lock

Three bundles, each a `.tar.gz` whose bytes depend only on the commit it was built from:

    source      every git-tracked file            -> a GitHub release asset
    hf-dataset  scripts/export_hf_dataset.py      -> the Hugging Face dataset repository
    hf-model    scripts/export_hf_model.py        -> the Hugging Face model repository

Next to them: `RELEASE_INDEX.json` (every bundle, every file in it, sizes and SHA-256s, the
commit, the frozen-input digests) and `SHA256SUMS` (`sha256sum -c` format, over the bundles
and the index). Each bundle also carries its own `MANIFEST.sha256` at its root, so an extracted
copy can be checked without the index.

What makes it deterministic: files are read in sorted path order; every tar member has the
commit's timestamp, uid/gid 0, no user or group name, and mode 0644 or 0755; the gzip header
carries no name and no timestamp. Nothing in the index is a wall-clock time or a machine path.
The uncompressed tar stream is the canonical object (`tar_sha256`): the gzip bytes also depend
on the zlib build, so `sha256` can differ between machines whose zlib differs while
`tar_sha256` cannot.

What it refuses to build: a tree whose tracked files differ from HEAD (unless `--allow-dirty`,
which is recorded in the index and in every bundle name), any path under `docs/private/`
(`AGENTS.md` rule 5), image or video bytes in a Hugging Face bundle (`docs/ETHICS.md` section
4), a file that looks like it holds a credential, and a frozen input that no longer equals
`release/FROZEN-INPUTS.sha256`.

This script has no network code. Uploading is a separate, manual step: `docs/RELEASE.md`.
"""

from __future__ import annotations

import argparse
import fnmatch
import gzip
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent

INDEX_SCHEMA = "vernier-release-index/1"
INDEX_NAME = "RELEASE_INDEX.json"
SUMS_NAME = "SHA256SUMS"
MANIFEST_NAME = "MANIFEST.sha256"
FROZEN_LOCK = "release/FROZEN-INPUTS.sha256"

# Inputs that were fixed before a result was seen (AGENTS.md rule 1) or that the results were
# measured against. A changed or missing file fails the build; a *new* file matching a pattern
# does not, until it is added to the lock.
FROZEN_PATTERNS = (
    "docs/PRE-REGISTRATION.md",
    "docs/RUBRIC.md",
    "docs/PREREG-V2.md",
    "data/membership/G200-*.json",
    "data/labels/caio/primary.json",
    "data/labels/caio/retest.json",
    "docs/upstream/P0*.txt",
)

_HF_TARGETS = {
    "source": "github-release-asset",
    "hf-dataset": "huggingface-dataset-repo",
    "hf-model": "huggingface-model-repo",
}

_MEDIA_SUFFIXES = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".mp4", ".mov", ".avi", ".parquet"}
)

# Shapes of real credentials. Deliberately narrow: a release that cannot be built because a
# hash happens to contain "sk" would be bypassed, and a bypassed gate protects nothing.
_SECRET_PATTERNS = (
    re.compile(rb"hf_[A-Za-z0-9]{30,}"),
    re.compile(rb"gh[pousr]_[A-Za-z0-9]{36,}"),
    re.compile(rb"github_pat_[A-Za-z0-9_]{40,}"),
    re.compile(rb"sk-(?:ant-|proj-)?[A-Za-z0-9_-]{40,}"),
    re.compile(rb"AKIA[0-9A-Z]{16}"),
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
)


class ReleaseError(RuntimeError):
    """The release cannot be built or does not verify. The message says which file and why."""


@dataclass(frozen=True)
class Member:
    path: str  # posix, relative to the bundle root
    data: bytes
    executable: bool = False

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git_blob_sha1(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def tracked_members(repo: Path, *, allow_dirty: bool = False) -> tuple[list[Member], bool]:
    """Every git-tracked file, read from the working tree and proved equal to HEAD: the index
    must equal HEAD, and each file's bytes must hash to the blob the index names. Returns the
    members and whether the tree was dirty (only ever True under `allow_dirty`)."""
    dirty = False
    if subprocess.run(["git", "-C", str(repo), "diff", "--cached", "--quiet", "HEAD"]).returncode:
        if not allow_dirty:
            raise ReleaseError("staged changes differ from HEAD; commit them or --allow-dirty")
        dirty = True
    members: list[Member] = []
    for entry in _git(repo, "ls-files", "-s", "-z").split("\0"):
        if not entry:
            continue
        meta, path = entry.split("\t", 1)
        mode, blob, _stage = meta.split(" ")
        if mode not in {"100644", "100755"}:
            raise ReleaseError(f"{path}: mode {mode} (symlink or submodule) is not releasable")
        file = repo / path
        if not file.is_file():
            if not allow_dirty:
                raise ReleaseError(f"{path}: tracked but missing from the working tree")
            dirty = True
            continue
        data = file.read_bytes()
        if _git_blob_sha1(data) != blob:
            if not allow_dirty:
                raise ReleaseError(f"{path}: working tree differs from HEAD; commit or stash it")
            dirty = True
        members.append(Member(path, data, executable=mode == "100755"))
    return sorted(members, key=lambda m: m.path), dirty


def dir_members(root: Path) -> list[Member]:
    return sorted(
        (
            Member(p.relative_to(root).as_posix(), p.read_bytes())
            for p in root.rglob("*")
            if p.is_file()
        ),
        key=lambda m: m.path,
    )


def check_public(members: list[Member], *, bundle: str, forbid_media: bool) -> None:
    """The gates a bundle must pass before it is written."""
    for m in members:
        if m.path.startswith("docs/private/") or "/docs/private/" in m.path:
            raise ReleaseError(f"{bundle}: {m.path} is private (AGENTS.md rule 5)")
        name = m.path.rsplit("/", 1)[-1]
        if name == ".env" or name.startswith(".env.") and name != ".env.example":
            raise ReleaseError(f"{bundle}: {m.path} is an environment file")
        if forbid_media and Path(m.path).suffix.lower() in _MEDIA_SUFFIXES:
            raise ReleaseError(f"{bundle}: {m.path} is media (docs/ETHICS.md section 4)")
        for pattern in _SECRET_PATTERNS:
            if pattern.search(m.data):
                raise ReleaseError(f"{bundle}: {m.path} matches a credential pattern")


def manifest_text(members: list[Member]) -> str:
    return "".join(f"{m.sha256}  {m.path}\n" for m in members)


def tar_bytes(members: list[Member], *, prefix: str, mtime: int) -> bytes:
    """An uncompressed tar stream that depends only on the members, the prefix and `mtime`."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for m in members:
            info = tarfile.TarInfo(f"{prefix}/{m.path}")
            info.size = len(m.data)
            info.mtime = mtime
            info.mode = 0o755 if m.executable else 0o644
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            tar.addfile(info, io.BytesIO(m.data))
    return buf.getvalue()


def gzip_bytes(data: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, compresslevel=9, mtime=0) as gz:
        gz.write(data)
    return buf.getvalue()


def frozen_digests(repo: Path) -> dict[str, str]:
    tracked = [p for p in _git(repo, "ls-files", "-z").split("\0") if p]
    paths = sorted(p for p in tracked if any(fnmatch.fnmatchcase(p, g) for g in FROZEN_PATTERNS))
    return {p: _sha256((repo / p).read_bytes()) for p in paths}


def read_lock(text: str) -> dict[str, str]:
    lock: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        digest, path = line.split("  ", 1)
        lock[path] = digest
    return lock


def check_frozen(repo: Path) -> dict[str, str]:
    """Every file in the committed lock still exists with the locked digest, and every frozen
    pattern still matches at least one locked file. Returns the lock."""
    lock_file = repo / FROZEN_LOCK
    if not lock_file.is_file():
        raise ReleaseError(f"{FROZEN_LOCK} is missing")
    lock = read_lock(lock_file.read_text())
    for pattern in FROZEN_PATTERNS:
        if not any(fnmatch.fnmatchcase(p, pattern) for p in lock):
            raise ReleaseError(f"{FROZEN_LOCK}: no entry for frozen pattern {pattern}")
    for path, digest in sorted(lock.items()):
        file = repo / path
        if not file.is_file():
            raise ReleaseError(f"frozen input {path} is missing")
        if _sha256(file.read_bytes()) != digest:
            raise ReleaseError(
                f"frozen input {path} no longer equals {FROZEN_LOCK}; a frozen file is never "
                "edited (AGENTS.md rule 1)"
            )
    return lock


def write_frozen_lock(repo: Path) -> tuple[int, int]:
    """Add newly matching frozen files to the lock. Refuses if a locked file changed or is
    gone, so the lock cannot bless an edit. Returns (files locked, files newly added)."""
    lock = repo / FROZEN_LOCK
    old = read_lock(lock.read_text()) if lock.is_file() else {}
    new = frozen_digests(repo)
    changed = sorted(p for p in old if new.get(p) != old[p])
    if changed:
        raise ReleaseError(f"refusing to re-lock changed or removed frozen inputs: {changed}")
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("".join(f"{d}  {p}\n" for p, d in sorted(new.items())))
    return len(new), len(new) - len(old)


def _version(repo: Path) -> str:
    return str(tomllib.loads((repo / "pyproject.toml").read_text())["project"]["version"])


def _export_hf(repo: Path, staging: Path) -> dict[str, list[Member]]:
    """Run the two committed exporters into `staging`. They read the working tree, which
    `tracked_members` has already proved equal to HEAD."""
    sys.path.insert(0, str(repo / "scripts"))
    import export_hf_dataset
    import export_hf_model

    export_hf_dataset.export(staging / "hf-dataset")
    export_hf_model.export(staging / "hf-model")
    return {
        "hf-dataset": dir_members(staging / "hf-dataset"),
        "hf-model": dir_members(staging / "hf-model"),
    }


def build(
    repo: Path, out: Path, *, allow_dirty: bool = False, include_hf: bool = True
) -> dict[str, Any]:
    """Build every bundle into `out` (emptied first) and return the index written there."""
    frozen = check_frozen(repo)
    source, dirty = tracked_members(repo, allow_dirty=allow_dirty)
    commit = _git(repo, "rev-parse", "HEAD").strip()
    mtime = int(_git(repo, "show", "-s", "--format=%ct", "HEAD").strip())
    version = _version(repo)
    tag = f"{version}-{commit[:12]}" + ("-dirty" if dirty else "")

    bundles: dict[str, list[Member]] = {"source": source}
    if include_hf:
        with tempfile.TemporaryDirectory() as tmp:
            bundles.update(_export_hf(repo, Path(tmp)))

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    artifacts: list[dict[str, Any]] = []
    sums: list[tuple[str, str]] = []
    for name, members in bundles.items():
        check_public(members, bundle=name, forbid_media=name != "source")
        if any(m.path == MANIFEST_NAME for m in members):
            raise ReleaseError(f"{name}: already contains a {MANIFEST_NAME}")
        manifest = Member(MANIFEST_NAME, manifest_text(members).encode())
        prefix = f"vernier-{name}-{tag}"
        tar = tar_bytes(sorted([*members, manifest], key=lambda m: m.path), prefix=prefix, mtime=mtime)
        gz = gzip_bytes(tar)
        filename = f"{prefix}.tar.gz"
        (out / filename).write_bytes(gz)
        sums.append((_sha256(gz), filename))
        artifacts.append(
            {
                "name": name,
                "filename": filename,
                "target": _HF_TARGETS[name],
                "bytes": len(gz),
                "sha256": _sha256(gz),
                "tar_bytes": len(tar),
                "tar_sha256": _sha256(tar),
                "root": prefix,
                "manifest": MANIFEST_NAME,
                "manifest_sha256": manifest.sha256,
                "n_files": len(members),
                "files": [
                    {"path": m.path, "bytes": len(m.data), "sha256": m.sha256}
                    | ({"executable": True} if m.executable else {})
                    for m in members
                ],
            }
        )

    index: dict[str, Any] = {
        "schema": INDEX_SCHEMA,
        "project": "vernier",
        "version": version,
        "license": "Apache-2.0",
        "source_commit": commit,
        "source_commit_time": mtime,
        "dirty": dirty,
        "uploaded": False,
        "frozen_inputs": {
            "lock": FROZEN_LOCK,
            "lock_sha256": _sha256((repo / FROZEN_LOCK).read_bytes()),
            "files": [{"path": p, "sha256": d} for p, d in sorted(frozen.items())],
        },
        "artifacts": artifacts,
    }
    index_bytes = (json.dumps(index, indent=2, sort_keys=True) + "\n").encode()
    (out / INDEX_NAME).write_bytes(index_bytes)
    sums.append((_sha256(index_bytes), INDEX_NAME))
    (out / SUMS_NAME).write_text("".join(f"{d}  {n}\n" for d, n in sorted(sums, key=lambda s: s[1])))
    return index


def verify(out: Path) -> dict[str, Any]:
    """Re-hash a built release: SHA256SUMS against the files, the index against each bundle,
    each bundle's members against the index and against its own MANIFEST.sha256. Needs no git
    and no repository -- only the release directory."""
    index_file = out / INDEX_NAME
    if not index_file.is_file():
        raise ReleaseError(f"{out}: no {INDEX_NAME}")
    index: dict[str, Any] = json.loads(index_file.read_text())
    if index.get("schema") != INDEX_SCHEMA:
        raise ReleaseError(f"{INDEX_NAME}: schema {index.get('schema')!r}, expected {INDEX_SCHEMA}")

    sums = read_lock((out / SUMS_NAME).read_text())
    expected_names = {INDEX_NAME, *(a["filename"] for a in index["artifacts"])}
    if set(sums) != expected_names:
        raise ReleaseError(f"{SUMS_NAME} lists {sorted(sums)}, the index implies {sorted(expected_names)}")
    for name, digest in sums.items():
        if _sha256((out / name).read_bytes()) != digest:
            raise ReleaseError(f"{name}: does not match {SUMS_NAME}")

    for art in index["artifacts"]:
        gz = (out / art["filename"]).read_bytes()
        if _sha256(gz) != art["sha256"] or len(gz) != art["bytes"]:
            raise ReleaseError(f"{art['filename']}: does not match the index")
        tar = gzip.decompress(gz)
        if _sha256(tar) != art["tar_sha256"]:
            raise ReleaseError(f"{art['filename']}: tar stream does not match the index")
        found: dict[str, bytes] = {}
        with tarfile.open(fileobj=io.BytesIO(tar), mode="r:") as archive:
            for info in archive:
                handle = archive.extractfile(info)
                if not info.isfile() or handle is None:
                    raise ReleaseError(f"{art['filename']}: {info.name} is not a regular file")
                root, _, rel = info.name.partition("/")
                if root != art["root"] or not rel or ".." in rel.split("/"):
                    raise ReleaseError(f"{art['filename']}: {info.name} is outside {art['root']}/")
                found[rel] = handle.read()
        manifest = found.pop(MANIFEST_NAME, None)
        if manifest is None or _sha256(manifest) != art["manifest_sha256"]:
            raise ReleaseError(f"{art['filename']}: {MANIFEST_NAME} missing or altered")
        listed = {f["path"]: f for f in art["files"]}
        if set(found) != set(listed) or len(listed) != art["n_files"]:
            raise ReleaseError(f"{art['filename']}: member list differs from the index")
        in_manifest = read_lock(manifest.decode())
        for path, data in found.items():
            digest = _sha256(data)
            if digest != listed[path]["sha256"] or len(data) != listed[path]["bytes"]:
                raise ReleaseError(f"{art['filename']}: {path} does not match the index")
            if in_manifest.get(path) != digest:
                raise ReleaseError(f"{art['filename']}: {path} does not match {MANIFEST_NAME}")
    return index


def _summary(index: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_commit": index["source_commit"],
        "dirty": index["dirty"],
        "uploaded": index["uploaded"],
        "artifacts": [
            {k: a[k] for k in ("filename", "bytes", "sha256", "tar_sha256", "n_files")}
            for a in index["artifacts"]
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=_REPO_ROOT / "release" / "dist")
    parser.add_argument("--allow-dirty", action="store_true", help="build from an uncommitted tree; recorded in the index and the bundle names")
    parser.add_argument("--no-hf", action="store_true", help="source bundle only (no exporter dependencies needed)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", type=Path, metavar="DIR", help="verify a built release directory and exit")
    mode.add_argument("--check-frozen", action="store_true", help=f"check frozen inputs against {FROZEN_LOCK} and exit")
    mode.add_argument("--write-frozen-lock", action="store_true", help=f"(re)write {FROZEN_LOCK}; only when a NEW frozen file is added, never to bless an edit")
    args = parser.parse_args(argv)
    try:
        if args.verify is not None:
            print(json.dumps({"verified": True} | _summary(verify(args.verify)), indent=2))
        elif args.check_frozen:
            print(f"frozen inputs: {len(check_frozen(_REPO_ROOT))} files equal {FROZEN_LOCK}")
        elif args.write_frozen_lock:
            n_files, n_new = write_frozen_lock(_REPO_ROOT)
            print(f"wrote {FROZEN_LOCK}: {n_files} files ({n_new} new)")
        else:
            index = build(_REPO_ROOT, args.out, allow_dirty=args.allow_dirty, include_hf=not args.no_hf)
            verify(args.out)
            print(json.dumps({"out": str(args.out)} | _summary(index), indent=2))
    except ReleaseError as exc:
        print(f"release: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
