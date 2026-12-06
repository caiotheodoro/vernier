"""The two dated snapshots have an executable byte fixed point around their one commit."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_space_build  # noqa: E402
import snapshot_fixed_point as sfp  # noqa: E402
import snapshot_freshness as sf  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
    }
    return subprocess.run(["git", "-C", str(repo), *args], env=env, capture_output=True, text=True, check=True).stdout.strip()


def _write(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _commit_all(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _plan(repo: Path, head: str) -> dict[str, Any]:
    staged = {
        path: {"sha256": digest, "size": len((check_space_build.built_space(repo)[path]).read_bytes()), "git_oid": None}
        for path, digest in check_space_build.sha256s(check_space_build.built_space(repo)).items()
    }
    return {
        "built_from_commit": head,
        "tracked_files_differ_from_commit": False,
        "targets": {"space": {"staged": staged}},
    }


def _availability(head: str) -> dict[str, Any]:
    return {
        "compared_against_commit": head,
        "checkout": {},
        "hub": {
            "dataset": {"files": {}},
            "model": {"files": {}},
            "space": {"files": {}},
        },
        "release": {},
    }


def _write_snapshots(repo: Path, head: str) -> None:
    _write(repo, sf.PLAN, json.dumps(_plan(repo, head), indent=1, sort_keys=True) + "\n")
    _write(repo, "docs/HF-PUBLISH-PLAN.md", "synthetic plan rendering\n")
    _write(repo, sf.AVAILABILITY, json.dumps(_availability(head), indent=1, sort_keys=True) + "\n")
    _write(repo, "docs/AVAILABILITY.md", "synthetic availability rendering\n")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "integration/test")
    _git(root, "config", "user.name", "test")
    _git(root, "config", "user.email", "test@example.invalid")
    stats = '{"repo": {"n_decisions": 1, "n_tests": 1}}\n'
    _write(root, ".gitignore", "space/dist/\n")
    _write(root, "payload.txt", "payload that must not move\n")
    _write(root, "space/README.md", "---\nsdk: static\n---\n")
    _write(root, "space/public/data/stats.json", stats)
    _write(root, "space/dist/index.html", "<html>synthetic</html>\n")
    _write(root, "space/dist/data/stats.json", stats)
    _commit_all(root, "payload head")
    return root


def test_the_four_file_commit_crosses_the_fixed_point_without_moving_a_payload_byte(repo: Path) -> None:
    pushed = _git(repo, "rev-parse", "HEAD")
    _write_snapshots(repo, pushed)
    assert sfp.fixed_point_errors(repo, "precommit") == []
    before = {
        path: hashlib.sha256((repo / path).read_bytes()).hexdigest()
        for path in ("payload.txt", "space/README.md", "space/public/data/stats.json")
    }

    snapshot_commit = _commit_all(repo, "retake both snapshots")

    assert _git(repo, "rev-parse", "HEAD^") == pushed
    assert set(_git(repo, "diff", "--name-only", pushed, snapshot_commit, "--").splitlines()) == set(sfp.SNAPSHOT_FILES)
    assert sfp.fixed_point_errors(repo, "postcommit") == []
    after = {
        path: hashlib.sha256((repo / path).read_bytes()).hexdigest()
        for path in ("payload.txt", "space/README.md", "space/public/data/stats.json")
    }
    assert after == before


def test_precommit_refuses_snapshots_that_name_another_head(repo: Path) -> None:
    first = _git(repo, "rev-parse", "HEAD")
    _write_snapshots(repo, first)
    _write(repo, "payload.txt", "a content commit after the probes\n")
    _git(repo, "add", "payload.txt")
    _git(repo, "commit", "-q", "-m", "content after the probes")
    errors = sfp.fixed_point_errors(repo, "precommit")
    assert any("must name HEAD" in error for error in errors)


def test_a_file_outside_the_four_breaks_the_postcommit_fixed_point(repo: Path) -> None:
    pushed = _git(repo, "rev-parse", "HEAD")
    _write_snapshots(repo, pushed)
    _commit_all(repo, "retake both snapshots")
    _write(repo, "payload.txt", "moved after the snapshot commit\n")
    _commit_all(repo, "late payload edit")
    errors = sfp.fixed_point_errors(repo, "postcommit")
    assert any("outside the four snapshot files" in error and "payload.txt" in error for error in errors)


def test_an_untracked_nonignored_input_breaks_the_precommit_fixed_point(repo: Path) -> None:
    pushed = _git(repo, "rev-parse", "HEAD")
    _write_snapshots(repo, pushed)
    _write(repo, "notes.txt", "not part of either tree\n")
    errors = sfp.fixed_point_errors(repo, "precommit")
    assert any("outside the four snapshot files" in error and "notes.txt" in error for error in errors)


def test_the_built_space_still_has_to_be_the_plans_bytes(repo: Path) -> None:
    pushed = _git(repo, "rev-parse", "HEAD")
    _write_snapshots(repo, pushed)
    _write(repo, "space/dist/data/stats.json", '{"repo": {"n_decisions": 1, "n_tests": 2}}\n')
    errors = sfp.fixed_point_errors(repo, "precommit")
    assert any("space `data/stats.json`" in error for error in errors)


def test_the_two_snapshots_must_name_the_same_head(repo: Path) -> None:
    pushed = _git(repo, "rev-parse", "HEAD")
    _write_snapshots(repo, pushed)
    wrong = _availability("0" * 40)
    _write(repo, sf.AVAILABILITY, json.dumps(wrong, indent=1, sort_keys=True) + "\n")
    errors = sfp.fixed_point_errors(repo, "precommit")
    assert any("not taken on one head" in error for error in errors)


def test_status_reports_the_comparison_without_a_network_import(repo: Path) -> None:
    pushed = _git(repo, "rev-parse", "HEAD")
    _write_snapshots(repo, pushed)
    result = sfp.status(repo, "precommit")
    assert result["snapshot_head"] == pushed
    assert result["errors"] == []
    text = (_ROOT / "scripts" / "snapshot_fixed_point.py").read_text()
    assert "urllib" not in text and "huggingface" not in text and "requests" not in text


def test_a_push_racing_the_probes_or_their_commit_breaks_the_remote_fixed_point(repo: Path) -> None:
    bare = repo.parent / "race-remote.git"
    _git(repo.parent, "init", "-q", "--bare", str(bare))
    _git(repo, "remote", "add", "origin", str(bare))
    pushed = _git(repo, "rev-parse", "HEAD")
    _git(repo, "push", "-q", "origin", "integration/test")
    _write_snapshots(repo, pushed)
    assert sfp.fixed_point_errors(repo, "precommit", branch="integration/test") == []
    _commit_all(repo, "retake both snapshots")
    assert sfp.fixed_point_errors(repo, "postcommit", branch="integration/test") == []

    tree = _git(repo, "rev-parse", f"{pushed}^{{tree}}")
    racer = _git(repo, "commit-tree", tree, "-p", pushed, "-m", "a racing push")
    _git(repo, "push", "-q", "origin", f"{racer}:refs/heads/integration/test")
    errors = sfp.fixed_point_errors(repo, "postcommit", branch="integration/test")
    assert any("a push raced the snapshot phase" in error for error in errors)
