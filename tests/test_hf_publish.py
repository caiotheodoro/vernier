"""`scripts/hf_publish.py` (D108): the staged Hugging Face trees carry the D097 retraction, the
comparison with the Hub is by content, the plan's rendering is generated, and an upload issues
exactly the plan's operations or refuses."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import hf_publish  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def dataset(tmp_path_factory: pytest.TempPathFactory) -> hf_publish.Tree:
    return hf_publish.stage_dataset(tmp_path_factory.mktemp("ds"))


@pytest.fixture(scope="module")
def model(tmp_path_factory: pytest.TempPathFactory) -> hf_publish.Tree:
    return hf_publish.stage_model(tmp_path_factory.mktemp("model"))


def test_staged_dataset_and_model_pass_the_correction_checks(
    dataset: hf_publish.Tree, model: hf_publish.Tree
) -> None:
    assert hf_publish.check_dataset(dataset) == []
    assert hf_publish.check_model(model) == []
    assert hf_publish.check_space_data() == []


def test_staged_dataset_ships_every_result_file_the_availability_probe_compares(
    dataset: hf_publish.Tree,
) -> None:
    import check_availability

    for hub_path in check_availability._DATASET_COPIES:
        assert hub_path in dataset


def test_a_manipulation_ece_in_the_staged_results_is_refused(dataset: hf_publish.Tree, tmp_path: Path) -> None:
    wave4 = json.loads(dataset["results/wave4_analysis.json"].read_text())
    wave4["H7_calibration"]["manipulation"] = {"ece": 0.5, "n": 153, "confidence_kind": "logprob", "bins": []}
    forged = tmp_path / "wave4_analysis.json"
    forged.write_text(json.dumps(wave4))
    errors = hf_publish.check_dataset({**dataset, "results/wave4_analysis.json": forged})
    assert any("carries a manipulation ECE" in e for e in errors)
    assert any("differs from data/wave4_analysis.json" in e for e in errors)


def test_a_dataset_card_stating_a_manipulation_ece_is_refused(dataset: hf_publish.Tree, tmp_path: Path) -> None:
    readme = dataset["README.md"].read_text()
    forged = tmp_path / "README.md"
    forged.write_text(readme + "\n- Calibration (H7): hand_count ECE 0.500; manipulation ECE 0.500.\n")
    errors = hf_publish.check_dataset({**dataset, "README.md": forged})
    assert "dataset README.md: states a manipulation ECE as a number" in errors


def test_a_stale_space_build_is_refused(tmp_path: Path) -> None:
    public = _REPO / "space" / "public" / "data"
    stale = tmp_path / "stats.json"
    stale.write_text(public.joinpath("stats.json").read_text() + " ")
    index = tmp_path / "index.html"
    index.write_text('<script type="module" src="./assets/index-abc.js"></script>')
    tree = {"data/stats.json": stale, "data/frames.json": public / "frames.json", "index.html": index}
    errors = hf_publish.check_space(tree)
    assert any("data/stats.json: space/dist is stale" in e for e in errors)
    assert any("references ./assets/index-abc.js" in e for e in errors)
    assert not any("frames.json" in e for e in errors)


def test_git_blob_oid_is_what_git_computes(tmp_path: Path) -> None:
    path = _REPO / "MEASUREMENT_CARD.json"
    expected = subprocess.run(
        ["git", "hash-object", str(path)], capture_output=True, text=True, check=True
    ).stdout.strip()
    assert hf_publish.git_blob_oid(path.read_bytes()) == expected


def _entry(data: bytes) -> dict[str, Any]:
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "git_oid": hf_publish.git_blob_oid(data)}


def test_diff_classifies_by_content_and_never_deletes_gitattributes() -> None:
    local = {"same.json": _entry(b"a"), "lfs.jsonl": _entry(b"b"), "changed.md": _entry(b"c"), "new.json": _entry(b"d")}
    remote: dict[str, dict[str, Any]] = {
        "same.json": {"size": 1, "git_oid": hf_publish.git_blob_oid(b"a"), "sha256": None},
        # an LFS file: the listing's oid is the pointer's, so only the SHA-256 identifies it
        "lfs.jsonl": {"size": 1, "git_oid": None, "sha256": hashlib.sha256(b"b").hexdigest()},
        "changed.md": {"size": 1, "git_oid": hf_publish.git_blob_oid(b"x"), "sha256": None},
        "assets/old.js": {"size": 1, "git_oid": hf_publish.git_blob_oid(b"y"), "sha256": None},
        ".gitattributes": {"size": 1, "git_oid": hf_publish.git_blob_oid(b"z"), "sha256": None},
    }
    assert hf_publish.diff(local, remote) == {
        "add": ["new.json"],
        "update": ["changed.md"],
        "unchanged": ["lfs.jsonl", "same.json"],
        "delete": ["assets/old.js"],
        "keep": [".gitattributes"],
    }


def test_a_served_stale_figure_is_found_in_a_staged_card(tmp_path: Path) -> None:
    card = tmp_path / "README.md"
    card.write_text("hand_count ECE 0.104; other 0.4321.")
    clean = tmp_path / "stats.json"
    clean.write_text('{"x": 10.43219}')
    trees = {"dataset": {"README.md": card, "stats.json": clean}}
    assert hf_publish.stale_figure_errors(None, trees) == []
    assert hf_publish.stale_figure_errors(0.9, trees) == []
    assert hf_publish.stale_figure_errors(0.43214, trees) == [
        "dataset README.md: carries 0.4321, the manipulation ECE the Hub serves"
    ]


def _plan(actions: dict[str, list[str]], **over: Any) -> dict[str, Any]:
    empty: dict[str, list[str]] = {"add": [], "update": [], "unchanged": [], "delete": [], "keep": []}
    def target(name: str, a: dict[str, list[str]]) -> dict[str, Any]:
        staged = {p: _entry(p.encode()) for p in a["add"] + a["update"] + a["unchanged"]}
        return {
            "repo_id": f"x/{name}", "repo_type": name, "url": f"https://example.invalid/{name}",
            "hub_revision": "f" * 40, "hub_last_modified": "t", "actions": a, "staged": staged,
            "hub": {}, "check_errors": [],
        }
    plan: dict[str, Any] = {
        "schema": 1, "observed_at": "2000-01-01T00:00:00Z", "built_from_commit": "a" * 40,
        "tracked_files_differ_from_commit": False, "uploaded": False, "credential_present": False,
        "repo_card_digest": "sha256:0", "stale_figure_errors": [],
        "targets": {"dataset": target("dataset", actions), "model": target("model", empty), "space": target("space", empty)},
    }
    plan.update(over)
    return plan


class _Ops:
    @staticmethod
    def CommitOperationAdd(path_in_repo: str, path_or_fileobj: str) -> tuple[str, str, str]:  # noqa: N802
        return ("add", path_in_repo, path_or_fileobj)

    @staticmethod
    def CommitOperationDelete(path_in_repo: str) -> tuple[str, str]:  # noqa: N802
        return ("delete", path_in_repo)


class _FakeApi:
    def __init__(self) -> None:
        self.commits: list[dict[str, Any]] = []

    def create_commit(self, **kwargs: Any) -> None:
        self.commits.append(kwargs)


def test_upload_issues_exactly_the_plan_and_pins_the_observed_revision(tmp_path: Path) -> None:
    actions = {"add": ["new.json"], "update": ["README.md"], "unchanged": ["same.json"], "delete": ["old.js"], "keep": [".gitattributes"]}
    trees = {"dataset": {p: tmp_path / p for p in ("new.json", "README.md", "same.json")}, "model": {}, "space": {}}
    api = _FakeApi()
    assert hf_publish.upload(_plan(actions), trees, api, _Ops) == ["dataset"]
    (commit,) = api.commits  # the two repositories with nothing to change get no commit
    assert commit["repo_id"] == "caiotheodoro/vernier" and commit["repo_type"] == "dataset"
    assert commit["parent_commit"] == "f" * 40 and commit["revision"] == "main"
    assert commit["operations"] == [
        ("add", "new.json", str(tmp_path / "new.json")),
        ("add", "README.md", str(tmp_path / "README.md")),
        ("delete", "old.js"),
    ]


@pytest.mark.parametrize(
    "over",
    [{"stale_figure_errors": ["x"]}, {"tracked_files_differ_from_commit": True}],
)
def test_upload_refuses_a_failing_or_dirty_plan(over: dict[str, Any]) -> None:
    api = _FakeApi()
    with pytest.raises(RuntimeError, match="refusing to upload"):
        hf_publish.upload(_plan({"add": ["a"], "update": [], "unchanged": [], "delete": [], "keep": []}, **over), {}, api, _Ops)
    assert api.commits == []


def test_upload_without_a_credential_uploads_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HUGGING_FACE_HUB_TOKEN", raising=False)
    monkeypatch.setattr(hf_publish, "stage_all", lambda work: {})
    monkeypatch.setattr(hf_publish, "build_plan", lambda trees: _plan({"add": [], "update": [], "unchanged": [], "delete": [], "keep": []}))
    monkeypatch.setattr(hf_publish, "write_plan", lambda plan: pytest.fail("no plan is written on a refused upload"))
    assert hf_publish.main(["--upload"]) == 2


def test_committed_plan_is_rendered_and_claims_no_upload() -> None:
    plan = json.loads(hf_publish.PLAN_PATH.read_text())
    assert hf_publish.RENDERED_PATH.read_text() == hf_publish.render(plan)
    assert plan["uploaded"] is False
    assert hf_publish.plan_errors(plan) == []
    for entry in plan["targets"].values():
        actions = entry["actions"]
        assert sorted(actions["add"] + actions["update"] + actions["unchanged"]) == sorted(entry["staged"])
        assert not set(actions["delete"]) & set(hf_publish.KEPT_REMOTE)


def test_offline_gate_passes_on_the_committed_tree() -> None:
    assert hf_publish.check() == []
