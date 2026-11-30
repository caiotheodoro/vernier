"""`scripts/build_release.py` -- the release bundles are byte-deterministic, self-verifying,
tamper-evident, and refuse private, dirty or frozen-violating input (`docs/RELEASE.md`)."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import build_release as br  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent


def _git(repo: Path, *args: str) -> None:
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_AUTHOR_DATE": "2026-01-02T03:04:05Z",
        "GIT_COMMITTER_DATE": "2026-01-02T03:04:05Z",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "PATH": "/usr/bin:/bin:/usr/local/bin",
    }
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


def _fixture_repo(root: Path) -> Path:
    """A small git repository holding one file for every frozen pattern, plus an executable."""
    root.mkdir(parents=True)
    files = {
        "pyproject.toml": '[project]\nname = "x"\nversion = "1.2.3"\n',
        "README.md": "hello\n",
        "docs/PRE-REGISTRATION.md": "prereg\n",
        "docs/RUBRIC.md": "rubric\n",
        "docs/PREREG-V2.md": "prereg v2\n",
        "data/membership/G200-ego.json": "[]\n",
        "data/labels/caio/primary.json": "[]\n",
        "data/labels/caio/retest.json": "[]\n",
        "docs/upstream/P0a-hand_count.txt": "prompt\n",
        "scripts/run.sh": "#!/bin/sh\n",
    }
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    (root / "scripts/run.sh").chmod(0o755)
    lock = root / br.FROZEN_LOCK
    lock.parent.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    lock.write_text("".join(f"{d}  {p}\n" for p, d in br.frozen_digests(root).items()))
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "fixture")
    return root


def _dir_bytes(out: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(out.iterdir())}


@pytest.fixture()
def fx(tmp_path: Path) -> Path:
    return _fixture_repo(tmp_path / "a" / "repo")


def test_same_commit_builds_identical_bytes_from_two_checkout_locations(tmp_path: Path) -> None:
    one = _fixture_repo(tmp_path / "a" / "repo")
    two = _fixture_repo(tmp_path / "elsewhere" / "deeper" / "repo")
    br.build(one, tmp_path / "out1", include_hf=False)
    br.build(two, tmp_path / "out2", include_hf=False)
    assert _dir_bytes(tmp_path / "out1") == _dir_bytes(tmp_path / "out2")
    assert str(tmp_path) not in (tmp_path / "out1" / br.INDEX_NAME).read_text()


def test_tar_members_carry_no_machine_state(fx: Path, tmp_path: Path) -> None:
    index = br.build(fx, tmp_path / "out", include_hf=False)
    (art,) = index["artifacts"]
    gz = (tmp_path / "out" / art["filename"]).read_bytes()
    assert gz[4:8] == b"\0\0\0\0"  # gzip MTIME field
    assert not gz[3] & 0x08  # no FNAME
    with tarfile.open(fileobj=io.BytesIO(gzip.decompress(gz))) as tar:
        infos = tar.getmembers()
    assert [i.name for i in infos] == sorted(i.name for i in infos)
    assert {i.mtime for i in infos} == {index["source_commit_time"]}
    assert {(i.uid, i.gid, i.uname, i.gname) for i in infos} == {(0, 0, "", "")}
    modes = {i.name.split("/", 1)[1]: i.mode for i in infos}
    assert modes["scripts/run.sh"] == 0o755 and modes["README.md"] == 0o644


def test_index_sums_and_manifest_agree_with_the_bytes(fx: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    index = br.build(fx, out, include_hf=False)
    assert br.verify(out) == index
    assert index["uploaded"] is False and index["dirty"] is False and index["version"] == "1.2.3"
    (art,) = index["artifacts"]
    listed = {f["path"]: f["sha256"] for f in art["files"]}
    assert listed["README.md"] == hashlib.sha256(b"hello\n").hexdigest()
    sums = br.read_lock((out / br.SUMS_NAME).read_text())
    assert sums[art["filename"]] == hashlib.sha256((out / art["filename"]).read_bytes()).hexdigest()
    # the external tool agrees, not only this module
    subprocess.run(["sha256sum", "-c", br.SUMS_NAME], cwd=out, check=True, capture_output=True)
    subprocess.run(["tar", "xzf", art["filename"]], cwd=out, check=True)
    subprocess.run(
        ["sha256sum", "-c", "--quiet", br.MANIFEST_NAME], cwd=out / art["root"], check=True
    )


def test_verify_detects_a_flipped_byte_and_a_doctored_index(fx: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    index = br.build(fx, out, include_hf=False)
    bundle = out / index["artifacts"][0]["filename"]
    original = bundle.read_bytes()
    bundle.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    with pytest.raises(br.ReleaseError):
        br.verify(out)
    bundle.write_bytes(original)
    br.verify(out)

    doctored = json.loads((out / br.INDEX_NAME).read_text())
    doctored["artifacts"][0]["files"][0]["sha256"] = "0" * 64
    (out / br.INDEX_NAME).write_text(json.dumps(doctored))
    with pytest.raises(br.ReleaseError, match="SHA256SUMS"):
        br.verify(out)


def test_verify_detects_a_repacked_bundle_even_if_sums_are_rewritten(
    fx: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    index = br.build(fx, out, include_hf=False)
    art = index["artifacts"][0]
    members, _ = br.tracked_members(fx)
    evil = [br.Member(m.path, b"evil\n" if m.path == "README.md" else m.data) for m in members]
    evil.append(br.Member(br.MANIFEST_NAME, br.manifest_text(evil).encode()))
    evil.sort(key=lambda m: m.path)
    gz = br.gzip_bytes(br.tar_bytes(evil, prefix=art["root"], mtime=0))
    (out / art["filename"]).write_bytes(gz)
    sums = br.read_lock((out / br.SUMS_NAME).read_text())
    sums[art["filename"]] = hashlib.sha256(gz).hexdigest()
    (out / br.SUMS_NAME).write_text("".join(f"{d}  {n}\n" for n, d in sums.items()))
    with pytest.raises(br.ReleaseError, match="index"):
        br.verify(out)


def test_dirty_tree_is_refused_then_labelled(fx: Path, tmp_path: Path) -> None:
    (fx / "README.md").write_text("edited\n")
    with pytest.raises(br.ReleaseError, match="README.md"):
        br.build(fx, tmp_path / "out", include_hf=False)
    index = br.build(fx, tmp_path / "out", include_hf=False, allow_dirty=True)
    assert index["dirty"] is True
    assert all(a["filename"].endswith("-dirty.tar.gz") for a in index["artifacts"])


def test_staged_but_uncommitted_change_is_refused(fx: Path, tmp_path: Path) -> None:
    (fx / "new.txt").write_text("x\n")
    _git(fx, "add", "new.txt")
    with pytest.raises(br.ReleaseError, match="staged"):
        br.build(fx, tmp_path / "out", include_hf=False)


@pytest.mark.parametrize(
    "rel", ["docs/PRE-REGISTRATION.md", "docs/RUBRIC.md", "data/membership/G200-ego.json"]
)
def test_an_edited_frozen_input_fails_the_build_even_when_committed(
    fx: Path, tmp_path: Path, rel: str
) -> None:
    (fx / rel).write_text("softened after the result\n")
    _git(fx, "commit", "-qam", "edit a frozen file")
    with pytest.raises(br.ReleaseError, match="frozen input"):
        br.build(fx, tmp_path / "out", include_hf=False)
    # and the lock cannot be regenerated to bless it
    before = (fx / br.FROZEN_LOCK).read_bytes()
    with pytest.raises(br.ReleaseError, match="refusing to re-lock"):
        br.write_frozen_lock(fx)
    assert (fx / br.FROZEN_LOCK).read_bytes() == before


def test_relocking_adds_a_new_frozen_file_and_is_otherwise_a_no_op(fx: Path) -> None:
    before = (fx / br.FROZEN_LOCK).read_bytes()
    assert br.write_frozen_lock(fx)[1] == 0
    assert (fx / br.FROZEN_LOCK).read_bytes() == before
    (fx / "data/membership/G200-epic.json").write_text("[]\n")
    _git(fx, "add", "-A")
    assert br.write_frozen_lock(fx)[1] == 1
    assert "data/membership/G200-epic.json" in br.check_frozen(fx)


def test_a_deleted_frozen_input_and_a_gutted_lock_both_fail(fx: Path) -> None:
    lock = fx / br.FROZEN_LOCK
    kept = [ln for ln in lock.read_text().splitlines() if "RUBRIC" not in ln]
    lock.write_text("\n".join(kept) + "\n")
    with pytest.raises(br.ReleaseError, match="RUBRIC"):
        br.check_frozen(fx)
    _git(fx, "checkout", "--", br.FROZEN_LOCK)
    (fx / "docs/RUBRIC.md").unlink()
    with pytest.raises(br.ReleaseError, match="missing"):
        br.check_frozen(fx)


@pytest.mark.parametrize(
    ("member", "forbid_media"),
    [
        (br.Member("docs/private/brief.md", b"x"), False),
        (br.Member(".env", b"A=1"), False),
        (br.Member(".env.local", b"A=1"), False),
        (br.Member("notes.txt", b"token " + b"hf_" + b"a" * 34), False),
        (br.Member("id", b"-----BEGIN OPENSSH " + b"PRIVATE KEY-----"), False),
        (br.Member("data/frame.jpg", b"\xff\xd8"), True),
        (br.Member("data/x.parquet", b"PAR1"), True),
    ],
)
def test_private_secret_and_media_members_are_refused(member: br.Member, forbid_media: bool) -> None:
    with pytest.raises(br.ReleaseError):
        br.check_public([member], bundle="t", forbid_media=forbid_media)


def test_ordinary_members_pass_the_public_gate() -> None:
    ok = [br.Member(".env.example", b"QWEN3VL_BASE_URL=\n"), br.Member("a.png", b"\x89PNG")]
    br.check_public(ok, bundle="source", forbid_media=False)


# --- the real repository ---------------------------------------------------------------


def test_committed_lock_covers_every_frozen_pattern_and_matches_the_tree() -> None:
    lock = br.check_frozen(_REPO)
    assert lock == br.frozen_digests(_REPO)
    for required in (
        "docs/PRE-REGISTRATION.md",
        "docs/RUBRIC.md",
        "data/membership/G200-ego.json",
        "data/membership/G200-ego4d.json",
        "data/membership/G200-epic.json",
    ):
        assert required in lock
    # the lock agrees with the digest the second registration already publishes for itself
    published = (_REPO / "docs" / "PREREG-V2.md.sha256").read_text().split()[0]
    assert lock["docs/PREREG-V2.md"] == published


def test_real_repository_release_is_reproducible_and_verifies(tmp_path: Path) -> None:
    """Two full builds of this checkout, HF bundles included, are byte-identical. Built with
    allow_dirty so the test also runs mid-edit; the dirty flag is then part of both builds."""
    first = br.build(_REPO, tmp_path / "one", allow_dirty=True)
    br.build(_REPO, tmp_path / "two", allow_dirty=True)
    assert _dir_bytes(tmp_path / "one") == _dir_bytes(tmp_path / "two")
    assert br.verify(tmp_path / "one") == first

    by_name = {a["name"]: a for a in first["artifacts"]}
    assert set(by_name) == {"source", "hf-dataset", "hf-model"}
    tracked = subprocess.run(
        ["git", "-C", str(_REPO), "ls-files", "-z"], check=True, capture_output=True, text=True
    ).stdout.split("\0")
    on_disk = {p for p in tracked if p and (_REPO / p).is_file()}
    assert {f["path"] for f in by_name["source"]["files"]} == on_disk
    for art in first["artifacts"]:
        assert not any("private" in f["path"] for f in art["files"])
    # the model bundle ships the committed probe byte for byte, not a retrained one
    probe = hashlib.sha256((_REPO / "data" / "rung1_probe.joblib").read_bytes()).hexdigest()
    shipped = {f["path"]: f["sha256"] for f in by_name["hf-model"]["files"]}
    assert shipped["rung1_probe.joblib"] == probe
    # frozen inputs reach the release unchanged
    source = {f["path"]: f["sha256"] for f in by_name["source"]["files"]}
    for entry in first["frozen_inputs"]["files"]:
        assert source[entry["path"]] == entry["sha256"]
