"""`scripts/snapshot_freshness.py` (D118): a dated snapshot must still describe the tree that
cites it. Each case builds a scratch root, breaks one thing, and says the gate fails for that
reason and passes without it. No network anywhere; git runs only inside scratch repositories.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import check_availability  # noqa: E402
import hf_publish  # noqa: E402
import snapshot_freshness as sf  # noqa: E402


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git(root: Path, *args: str) -> str:
    env = {
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "PATH": "/usr/bin:/bin:/usr/local/bin",
    }  # fmt: skip
    return subprocess.run(["git", *args], cwd=root, env=env, capture_output=True, text=True, check=True).stdout.strip()


def _commit(root: Path, message: str) -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--no-gpg-sign", "-m", message)
    return _git(root, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A scratch repository with a tagged paper, one hashed data file, a card and a Space."""
    _git(tmp_path, "init", "-q", "-b", "main")
    for rel, text in {
        "MEASUREMENT_CARD.json": json.dumps({"content_digest": "sha256:aaa"}),
        "data/result.json": "{}\n",
        "paper/vernier.tex": "v1\n",
        "CITATION.cff": 'version: "paper-v9.9"\n',
        "space/README.md": "card\n",
        "space/public/data/stats.json": "{}\n",
    }.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    _commit(tmp_path, "tagged")
    return tmp_path


def _availability(root: Path, commit: str, tag_commit: str) -> dict[str, Any]:
    def entry(rel: str) -> dict[str, Any]:
        return {"repo_path": rel, "repo_sha256": _sha((root / rel).read_bytes())}

    return {
        "compared_against_commit": commit,
        "observed_at": "2031-01-02T03:04:05Z",
        "release": {"citation_version": "paper-v9.9", "version_tag_commit": tag_commit},
        "checkout": {
            "paper_files_changed_since_version_tag": sf._changed_since(root, tag_commit, "paper"),
            "metadata_files_changed_since_version_tag": sf._changed_since(root, tag_commit, "CITATION.cff", ".zenodo.json"),
        },
        "hub": {
            "repo_card_digest": json.loads((root / "MEASUREMENT_CARD.json").read_text())["content_digest"],
            "dataset": {"files": {"results/result.json": entry("data/result.json")}},
            "model": {"http_status": 404},
            "space": {"files": {"data/stats.json": entry("space/public/data/stats.json")}},
        },
    }


def _plan(root: Path, commit: str) -> dict[str, Any]:
    def staged(*rels: tuple[str, str]) -> dict[str, Any]:
        return {hub: {"sha256": _sha((root / rel).read_bytes())} for hub, rel in rels}

    return {
        "built_from_commit": commit,
        "observed_at": "2031-01-02T03:04:06Z",
        "tracked_files_differ_from_commit": False,
        "repo_card_digest": json.loads((root / "MEASUREMENT_CARD.json").read_text())["content_digest"],
        "targets": {
            "dataset": {"staged": staged(("results/result.json", "data/result.json"))},
            "model": {"staged": {}},
            "space": {
                "staged": {
                    **staged(("README.md", "space/README.md"), ("data/stats.json", "space/public/data/stats.json")),
                    "assets/index-abc.js": {"sha256": "0" * 64},  # a build output: no tracked source, not held
                }
            },
        },
    }


def _restage(root: Path) -> dict[str, dict[str, str]]:
    return {"dataset": {"results/result.json": _sha((root / "data/result.json").read_bytes())}, "model": {}}


# --- the committed snapshots ---------------------------------------------------------------


def test_the_committed_snapshots_describe_this_tree() -> None:
    assert sf.availability_errors() == []
    assert sf.prose_errors() == []
    assert sf.plan_errors() == []


def test_the_committed_plan_staged_the_dataset_and_model_this_tree_stages(tmp_path: Path) -> None:
    trees = {"dataset": hf_publish.stage_dataset(tmp_path / "ds"), "model": hf_publish.stage_model(tmp_path / "m")}
    staged = {n: {p: e["sha256"] for p, e in hf_publish.manifest(t).items()} for n, t in trees.items()}
    assert sf.plan_errors(_ROOT, None, staged) == []
    assert hf_publish.check() == []


def test_every_file_the_availability_probe_hashes_is_in_the_snapshot() -> None:
    """A copy added to the probe and not yet observed would otherwise escape the comparison."""
    snapshot = json.loads((_ROOT / sf.AVAILABILITY).read_text())
    for repo, copies in (
        ("dataset", check_availability._DATASET_COPIES),
        ("model", check_availability._MODEL_COPIES),
        ("space", check_availability._SPACE_COPIES),
    ):
        recorded = {h: e["repo_path"] for h, e in snapshot["hub"][repo]["files"].items()}
        assert recorded == copies


# --- availability --------------------------------------------------------------------------


def test_a_snapshot_one_commit_behind_passes(repo: Path) -> None:
    tag = _git(repo, "rev-parse", "HEAD")
    snapshot = _availability(repo, tag, tag)
    (repo / "docs").mkdir()
    (repo / "docs/AVAILABILITY.json").write_text(json.dumps(snapshot))
    _commit(repo, "record the snapshot")
    assert sf.availability_errors(repo, snapshot) == []
    assert sf.commits_behind(repo, tag) == 1


@pytest.mark.parametrize("rel", ["data/result.json", "space/public/data/stats.json"])
def test_a_hashed_file_changed_after_the_snapshot_fails(repo: Path, rel: str) -> None:
    tag = _git(repo, "rev-parse", "HEAD")
    snapshot = _availability(repo, tag, tag)
    (repo / rel).write_text('{"regenerated": true}\n')
    errors = sf.availability_errors(repo, snapshot)
    assert len(errors) == 1 and rel in errors[0] and "make availability" in errors[0]


def test_a_changed_card_digest_fails(repo: Path) -> None:
    tag = _git(repo, "rev-parse", "HEAD")
    snapshot = _availability(repo, tag, tag)
    (repo / "MEASUREMENT_CARD.json").write_text(json.dumps({"content_digest": "sha256:bbb"}))
    assert any("measurement card" in e for e in sf.availability_errors(repo, snapshot))


def test_a_snapshot_taken_on_a_branch_head_does_not_descend_from_fails(repo: Path) -> None:
    """A snapshot from a side branch that was never merged says nothing about this branch."""
    tag = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "-b", "side")
    (repo / "note.txt").write_text("side\n")
    side = _commit(repo, "side work")
    snapshot = _availability(repo, side, tag)
    _git(repo, "checkout", "-q", "main")
    errors = sf.availability_errors(repo, snapshot)
    assert any("HEAD does not descend from" in e for e in errors)


def test_a_snapshot_from_a_merged_branch_fails_when_the_merge_changed_what_it_hashed(repo: Path) -> None:
    """The D117 case: the commit is an ancestor, and the merged tree regenerated a hashed file."""
    tag = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "-b", "side")
    (repo / "note.txt").write_text("side\n")
    side = _commit(repo, "side work")
    snapshot = _availability(repo, side, tag)
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", "--no-gpg-sign", "-m", "merge side", "side")
    assert sf.availability_errors(repo, snapshot) == []  # merged unchanged: still describes the tree
    (repo / "space/public/data/stats.json").write_text('{"n_decisions": 2}\n')
    (repo / "paper/generated.tex").write_text("new table\n")
    _commit(repo, "regenerate on the merged tree")
    errors = sf.availability_errors(repo, snapshot)
    assert any("space/public/data/stats.json" in e for e in errors)
    assert any("paper/generated.tex" in e and "list is now different" in e for e in errors)


def test_a_commit_missing_from_a_full_history_fails_and_a_scratch_copy_is_not_asked(repo: Path, tmp_path: Path) -> None:
    tag = _git(repo, "rev-parse", "HEAD")
    snapshot = _availability(repo, "f" * 40, tag)
    assert any("not in this history" in e for e in sf.availability_errors(repo, snapshot))
    plain = tmp_path / "plain"
    for rel in ("MEASUREMENT_CARD.json", "data/result.json", "space/public/data/stats.json"):
        (plain / rel).parent.mkdir(parents=True, exist_ok=True)
        (plain / rel).write_bytes((repo / rel).read_bytes())
    assert sf.availability_errors(plain, snapshot) == []


# --- publish plan --------------------------------------------------------------------------


def test_a_plan_whose_staged_files_are_unchanged_passes(repo: Path) -> None:
    plan = _plan(repo, _git(repo, "rev-parse", "HEAD"))
    assert sf.plan_errors(repo, plan, _restage(repo)) == []


def test_a_staged_dataset_file_changed_after_the_plan_fails(repo: Path) -> None:
    plan = _plan(repo, _git(repo, "rev-parse", "HEAD"))
    (repo / "data/result.json").write_text('{"x": 1}\n')
    errors = sf.plan_errors(repo, plan, _restage(repo))
    assert len(errors) == 1 and "results/result.json" in errors[0] and "make hf-plan" in errors[0]


def test_a_file_staged_now_and_absent_from_the_plan_fails(repo: Path) -> None:
    plan = _plan(repo, _git(repo, "rev-parse", "HEAD"))
    staged = _restage(repo)
    staged["dataset"]["results/new.json"] = "1" * 64
    assert any("results/new.json" in e and "was not staged then" in e for e in sf.plan_errors(repo, plan, staged))
    assert any("no longer staged" in e for e in sf.plan_errors(repo, plan, {"dataset": {}, "model": {}}))


@pytest.mark.parametrize("rel", ["space/README.md", "space/public/data/stats.json"])
def test_a_tracked_space_file_changed_after_the_plan_fails(repo: Path, rel: str) -> None:
    plan = _plan(repo, _git(repo, "rev-parse", "HEAD"))
    (repo / rel).write_text("changed\n")
    errors = sf.plan_errors(repo, plan, _restage(repo))
    assert len(errors) == 1 and rel in errors[0]


def test_a_plan_built_from_uncommitted_changes_fails(repo: Path) -> None:
    plan = _plan(repo, _git(repo, "rev-parse", "HEAD"))
    plan["tracked_files_differ_from_commit"] = True
    assert any("uncommitted changes" in e for e in sf.plan_errors(repo, plan, _restage(repo)))


def test_a_plan_from_an_unmerged_commit_fails(repo: Path) -> None:
    _git(repo, "checkout", "-q", "-b", "side")
    (repo / "note.txt").write_text("side\n")
    plan = _plan(repo, _commit(repo, "side work"))
    _git(repo, "checkout", "-q", "main")
    assert any("HEAD does not descend from" in e for e in sf.plan_errors(repo, plan, _restage(repo)))


# --- prose ---------------------------------------------------------------------------------


def _prose_root(tmp_path: Path, **docs: str) -> Path:
    (tmp_path / "docs").mkdir(exist_ok=True)
    (tmp_path / sf.AVAILABILITY).write_text(
        json.dumps({"observed_at": "2031-01-02T03:04:05Z", "compared_against_commit": "abcdef0123456789"})
    )
    (tmp_path / sf.PLAN).write_text(json.dumps({"observed_at": "2031-01-02T03:04:06Z", "built_from_commit": "1234567890abcdef"}))
    for name, text in docs.items():
        (tmp_path / {"readme": "README.md", "handoff": "docs/HANDOFF.md"}[name]).write_text(text)
    return tmp_path


@pytest.mark.parametrize(
    "sentence",
    ["This checkout is 37 commits ahead of the tag.", "The branch is ahead of `main` by 49 commits.", "It is 1 commit\nbehind."],
)
def test_a_typed_commit_count_fails(tmp_path: Path, sentence: str) -> None:
    errors = sf.prose_errors(_prose_root(tmp_path, readme=sentence + "\n"))
    assert len(errors) == 1 and "commit count" in errors[0]


def test_citing_the_snapshot_without_copying_it_passes(tmp_path: Path) -> None:
    text = "`docs/AVAILABILITY.md` has the dated commit count and file list.\n\nUnrelated: built 2026-11-30T00:00:00Z at `deadbeef`.\n"
    assert sf.prose_errors(_prose_root(tmp_path, readme=text)) == []


def test_the_snapshots_own_values_may_be_written_beside_its_name(tmp_path: Path) -> None:
    text = "`docs/AVAILABILITY.md`, observed 2031-01-02T03:04:05Z at `abcdef012345`.\n"
    assert sf.prose_errors(_prose_root(tmp_path, readme=text)) == []


@pytest.mark.parametrize(
    "text",
    [
        "`docs/AVAILABILITY.md` (observed 2030-12-31T00:00:00Z) says nothing is deposited.\n",
        "`docs/HF-PUBLISH-PLAN.md` was built from `0cfb9b8ed715`.\n",
        "`docs/HF-PUBLISH-PLAN.md`, observed 2031-01-02T03:04:05Z.\n",  # the other snapshot's time
    ],
)
def test_a_copied_value_the_named_snapshot_does_not_hold_fails(tmp_path: Path, text: str) -> None:
    errors = sf.prose_errors(_prose_root(tmp_path, readme=text))
    assert len(errors) == 1 and "does not hold" in errors[0]


def test_handoff_is_held_only_above_its_first_dated_section(tmp_path: Path) -> None:
    current = "# Handoff\n\nThe branch is 3 commits ahead of the tag.\n"
    history = "# Handoff\n\nSee `docs/AVAILABILITY.md`.\n\n## Earlier session\n\nThen it was 3 commits ahead of the tag.\n"
    assert len(sf.prose_errors(_prose_root(tmp_path, handoff=current))) == 1
    assert sf.prose_errors(_prose_root(tmp_path, handoff=history)) == []


# --- the probe refuses a tree no commit holds ----------------------------------------------


def test_the_availability_probe_refuses_uncommitted_changes(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(check_availability, "_ROOT", repo)
    monkeypatch.setattr(check_availability, "probe", lambda: pytest.fail("probed a tree with uncommitted changes"))
    (repo / "data/result.json").write_text('{"edited": true}\n')
    assert check_availability.main([]) == 2
    assert "data/result.json" in capsys.readouterr().err


def test_the_probes_own_output_files_are_not_uncommitted_changes(repo: Path) -> None:
    """`make hf-plan` then `make availability` is the release order; neither may block the other."""
    (repo / "docs").mkdir()
    for rel in sf.SNAPSHOT_FILES:
        (repo / rel).write_text("first\n")
    _commit(repo, "snapshots")
    for rel in sf.SNAPSHOT_FILES:
        (repo / rel).write_text("rewritten by a probe\n")
    assert sf.uncommitted_changes(repo) == []
    (repo / "space/README.md").write_text("edited\n")
    assert sf.uncommitted_changes(repo) == ["space/README.md"]
