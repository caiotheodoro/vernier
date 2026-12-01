"""D137: the committed publish plan's bytes can be rebuilt and held with no network.

`scripts/check_space_build.py` compares a built Space with the plan's hashes, both ways, using
the standard library alone. `scripts/hf_publish.py --rebuild-package` writes the committed plan
and the bytes it names only where this checkout stages exactly those bytes, and
`--upload --from-package` accepts such a package on the same condition and no weaker one. The
upload path is also run with `huggingface_hub`'s own commit operations in place of a double:
what the library would hash and send is what the plan names."""

from __future__ import annotations

import ast
import json
import sys
import types
import urllib.request
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import check_space_build  # noqa: E402
import hf_publish  # noqa: E402
import snapshot_freshness  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent
_HEAD = "b" * 40


@pytest.fixture(scope="module")
def dataset(tmp_path_factory: pytest.TempPathFactory) -> hf_publish.Tree:
    return hf_publish.stage_dataset(tmp_path_factory.mktemp("ds"))


@pytest.fixture(scope="module")
def model(tmp_path_factory: pytest.TempPathFactory) -> hf_publish.Tree:
    return hf_publish.stage_model(tmp_path_factory.mktemp("model"))


# --- scripts/check_space_build.py -----------------------------------------------------------


def _built_root(tmp_path: Path) -> tuple[Path, dict[str, Any]]:
    """A scratch checkout with a built Space and a plan that names exactly its bytes."""
    root = tmp_path / "root"
    files = {
        "space/README.md": "---\nsdk: static\n---\n",
        "space/dist/index.html": '<script type="module" src="./assets/index-abc.js"></script>',
        "space/dist/assets/index-abc.js": "export {}",
        "space/dist/data/stats.json": "{}",
    }
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    staged = {path: {"sha256": digest} for path, digest in check_space_build.sha256s(check_space_build.built_space(root)).items()}
    plan = {"built_from_commit": "a" * 40, "targets": {"space": {"staged": staged}}}
    (root / "docs").mkdir()
    (root / check_space_build.PLAN).write_text(json.dumps(plan))
    return root, plan


def test_a_build_that_is_the_plans_bytes_passes(tmp_path: Path) -> None:
    root, plan = _built_root(tmp_path)
    assert sorted(plan["targets"]["space"]["staged"]) == ["README.md", "assets/index-abc.js", "data/stats.json", "index.html"]
    assert check_space_build.space_build_errors(root) == []


def test_a_build_that_differs_from_the_plan_is_refused_both_ways(tmp_path: Path) -> None:
    root, plan = _built_root(tmp_path)
    bundle = root / "space" / "dist" / "assets" / "index-abc.js"
    # the bundle's name is its content hash: a rebuilt bundle is one file gone and one new
    bundle.rename(bundle.with_name("index-xyz.js"))
    assert check_space_build.space_build_errors(root) == [
        "space `assets/index-abc.js`: the plan names it and it is not staged here",
        "space `assets/index-xyz.js`: staged here and not named by the plan",
    ]
    bundle.with_name("index-xyz.js").rename(bundle)
    (root / "space" / "dist" / "data" / "stats.json").write_text('{"n": 1}')
    (error,) = check_space_build.space_build_errors(root)
    assert error.startswith("space `data/stats.json`: sha256 ") and error.endswith(" in the plan")
    # the Space card is staged from space/README.md, not from dist/
    (root / "space" / "dist" / "data" / "stats.json").write_text("{}")
    (root / "space" / "README.md").write_text("---\nsdk: docker\n---\n")
    (error,) = check_space_build.space_build_errors(root)
    assert error.startswith("space `README.md`: sha256 ")


def test_an_unbuilt_space_or_a_missing_plan_is_an_error_not_a_pass(tmp_path: Path) -> None:
    root, _ = _built_root(tmp_path)
    (root / check_space_build.PLAN).unlink()
    assert check_space_build.space_build_errors(root) == ["docs/HF-PUBLISH-PLAN.json is missing: run `make hf-plan`"]
    root, plan = _built_root(tmp_path / "again")
    (root / "space" / "dist" / "index.html").unlink()
    assert check_space_build.space_build_errors(root, plan) == [
        "space/dist/index.html is missing: run `make space` first (needs node)"
    ]


def test_a_report_says_what_was_compared_and_whether_it_agreed(tmp_path: Path) -> None:
    root, plan = _built_root(tmp_path)
    record = check_space_build.report(root, plan, check_space_build.space_build_errors(root, plan))
    assert record["identical"] is True and record["errors"] == []
    assert record["plan_built_from_commit"] == "a" * 40
    assert all(entry["built_sha256"] == entry["plan_sha256"] for entry in record["files"].values())
    (root / "space" / "dist" / "assets" / "stray.js").write_text("x")
    errors = check_space_build.space_build_errors(root, plan)
    record = check_space_build.report(root, plan, errors)
    assert record["identical"] is False and record["errors"] == errors
    assert record["files"]["assets/stray.js"]["plan_sha256"] is None


def test_committed_space_build_reports_are_what_d130_says_they_are() -> None:
    """Dated observations, each of one build against the plan it names: every file identical,
    under more than one node major version. They are not held to the plan committed now; a
    retaken plan is checked against a build by CI's `space` job, not by an old report."""
    reports = sorted((_REPO / "docs" / "observations" / "space-build").glob("*.json"))
    assert reports, "D137 cites reports under docs/observations/space-build/"
    records = [json.loads(path.read_text()) for path in reports]
    for path, record in zip(reports, records, strict=True):
        assert record["identical"] is True and record["errors"] == [], path.name
        assert record["files"] and all(e["built_sha256"] == e["plan_sha256"] for e in record["files"].values()), path.name
        assert len(record["plan_built_from_commit"]) == 40 and record["plan_package_digest"].startswith("sha256:"), path.name
    assert len({record["node"].split(".")[0] for record in records}) > 1
    assert len({record["plan_package_digest"] for record in records}) == 1


def test_the_space_build_check_needs_nothing_installed() -> None:
    """CI's `space` job installs no Python package before it runs this script."""
    tree = ast.parse((_REPO / "scripts" / "check_space_build.py").read_text())
    imported = {
        (node.module or "").split(".")[0] if isinstance(node, ast.ImportFrom) else alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    }
    assert imported <= sys.stdlib_module_names, imported - sys.stdlib_module_names


def test_the_space_built_in_this_checkout_is_the_committed_plans() -> None:
    """Runs where `make space` has: the committed plan's Space hashes are of this build."""
    if not check_space_build.built_space(_REPO):
        pytest.skip("space/dist is not built here (`make space`, needs node); CI's `space` job runs the check")
    assert check_space_build.space_build_errors(_REPO) == []


# --- --rebuild-package ----------------------------------------------------------------------


def _space_tree(tmp_path: Path) -> hf_publish.Tree:
    public = _REPO / "space" / "public" / "data"
    tmp_path.mkdir(parents=True, exist_ok=True)
    index = tmp_path / "index.html"
    index.write_text('<script type="module" src="./assets/app.js"></script>')
    bundle = tmp_path / "app.js"
    bundle.write_text("export {}")
    return {
        "README.md": _REPO / "space" / "README.md",
        "index.html": index,
        "assets/app.js": bundle,
        "data/stats.json": public / "stats.json",
        "data/frames.json": public / "frames.json",
    }


def _committed(
    monkeypatch: pytest.MonkeyPatch, dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path
) -> tuple[dict[str, Any], dict[str, hf_publish.Tree]]:
    """Stand in a committed plan for these trees, a checkout that stages them, and no network."""
    trees = {"dataset": dataset, "model": model, "space": _space_tree(tmp_path / "dist")}
    targets = {}
    for target in hf_publish.TARGETS:
        staged = hf_publish.manifest(trees[target.name])
        targets[target.name] = {
            "repo_id": target.repo_id, "repo_type": target.repo_type, "url": target.web,
            "hub_revision": "f" * 40, "hub_last_modified": "t", "actions": hf_publish.diff(staged, {}),
            "staged": staged, "hub": {}, "check_errors": [],
        }
    # D145: a rebuild also holds what the plan derived from the bytes, so the stand-in carries
    # what this checkout derives for these trees.
    derived = hf_publish.local_plan(trees)
    for name, entry in derived["targets"].items():
        targets[name] |= {key: value for key, value in entry.items() if key != "staged"}
    plan: dict[str, Any] = {
        "schema": 2, "observed_at": "2000-01-01T00:00:00Z", "built_from_commit": "a" * 40,
        "tracked_files_differ_from_commit": False, "uploaded": False, "credential_present": False,
        "repo_card_digest": derived["repo_card_digest"], "stale_figure_errors": [], "targets": targets,
        "space_build": {"node": None, "npm": None, "package_lock_sha256": derived["package_lock_sha256"]},
    }
    plan["commits"] = hf_publish.commit_requests(plan)
    plan["package_digest"] = hf_publish.package_digest(plan)
    plan_path = tmp_path / "HF-PUBLISH-PLAN.json"
    plan_path.write_text(json.dumps(plan, indent=1, sort_keys=True) + "\n")
    monkeypatch.setattr(hf_publish, "PLAN_PATH", plan_path)
    monkeypatch.setattr(hf_publish, "stage_all", lambda work: trees)
    monkeypatch.setattr(hf_publish, "_git", lambda *args: _HEAD)

    def no_network(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("an offline mode opened a URL")

    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    return plan, trees


def test_rebuild_writes_the_committed_plan_and_its_bytes_without_the_network(
    monkeypatch: pytest.MonkeyPatch, dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path
) -> None:
    plan, trees = _committed(monkeypatch, dataset, model, tmp_path)
    out = tmp_path / "package"
    assert hf_publish.main(["--rebuild-package", str(out)]) == 0
    # the plan in the package is the committed file, byte for byte: nothing was re-observed
    assert (out / "HF-PUBLISH-PLAN.json").read_bytes() == hf_publish.PLAN_PATH.read_bytes()
    assert (out / "SHA256SUMS").read_text() == hf_publish.checksum_lines(plan)
    assert hf_publish.verify_package(out) == []
    for name, tree in trees.items():
        assert hf_publish.manifest(hf_publish.package_trees(out)[name]) == hf_publish.manifest(tree)


@pytest.mark.parametrize("change", ["changed", "missing", "extra"])
def test_rebuild_refuses_a_checkout_that_stages_other_bytes_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path, change: str
) -> None:
    _, trees = _committed(monkeypatch, dataset, model, tmp_path)
    if change == "changed":  # a rebuilt bundle whose bytes moved
        trees["space"]["assets/app.js"].write_text("export { moved }")
        expected = "space `assets/app.js`: sha256 "
    elif change == "missing":
        del trees["space"]["assets/app.js"]
        expected = "space `assets/app.js`: the plan names it and it is not staged here"
    else:
        stray = tmp_path / "stray.json"
        stray.write_text("{}")
        trees["dataset"] = {**trees["dataset"], "results/stray.json": stray}
        expected = "dataset `results/stray.json`: staged here and not named by the plan"
    out = tmp_path / "package"
    committed, errors = hf_publish.rebuild_package(out, tmp_path / "work")
    assert committed is not None and len(errors) == 1 and errors[0].startswith(expected)
    assert not out.exists()
    assert hf_publish.main(["--rebuild-package", str(out)]) == 1
    assert not out.exists()


def test_rebuild_without_a_built_space_says_so(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def unbuilt(work: Path) -> dict[str, hf_publish.Tree]:
        raise FileNotFoundError("space/dist/index.html is missing: run `make space` first (needs node)")

    monkeypatch.setattr(hf_publish, "stage_all", unbuilt)
    _, errors = hf_publish.rebuild_package(tmp_path / "package", tmp_path / "work")
    assert errors == ["space/dist/index.html is missing: run `make space` first (needs node)"]
    assert not (tmp_path / "package").exists()


# --- --upload --from-package, for a package that carries the committed plan ------------------


def test_a_package_is_this_checkouts_at_head_or_as_the_committed_plan_still_staged(
    monkeypatch: pytest.MonkeyPatch, dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path
) -> None:
    plan, trees = _committed(monkeypatch, dataset, model, tmp_path)
    work = tmp_path / "work"
    asked: list[str] = []

    def in_history(root: Path, what: str, commit: str, refresh: str) -> list[str]:
        asked.append(commit)
        return []

    monkeypatch.setattr(snapshot_freshness, "commit_errors", in_history)
    # built at HEAD: D124's rule, unchanged
    assert hf_publish.package_commit_errors({**plan, "built_from_commit": _HEAD}, work) == []
    assert asked == []
    # the committed plan, and the checkout stages its bytes
    assert hf_publish.package_commit_errors(json.loads(json.dumps(plan)), work) == []
    assert asked == ["a" * 40]
    # any other plan from another commit, however close to the committed one
    other = {**plan, "observed_at": "2000-01-02T00:00:00Z"}
    assert hf_publish.package_commit_errors(other, work) == [
        "package: built from another commit than this checkout's, and its plan is not the committed docs/HF-PUBLISH-PLAN.json"
    ]
    # the committed plan, but the checkout has moved under it
    trees["space"]["assets/app.js"].write_text("export { moved }")
    (error,) = hf_publish.package_commit_errors(json.loads(json.dumps(plan)), work)
    assert error.startswith("package: space `assets/app.js`: sha256 ")
    # ...or the commit it names is not one HEAD descends from
    trees["space"]["assets/app.js"].write_text("export {}")
    monkeypatch.setattr(snapshot_freshness, "commit_errors", lambda *a: ["plan was taken at a commit HEAD does not descend from"])
    assert hf_publish.package_commit_errors(json.loads(json.dumps(plan)), work) == [
        "package: plan was taken at a commit HEAD does not descend from"
    ]


class _FakeApi:
    commits: list[dict[str, Any]] = []

    def __init__(self, token: str | None = None) -> None:
        pass

    def create_commit(self, **kwargs: Any) -> None:
        type(self).commits.append(kwargs)


def _fake_hub(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    _FakeApi.commits = []
    fake = types.ModuleType("huggingface_hub")
    fake.HfApi = _FakeApi  # type: ignore[attr-defined]
    fake.CommitOperationAdd = lambda path_in_repo, path_or_fileobj: ("add", path_in_repo, path_or_fileobj)  # type: ignore[attr-defined]
    fake.CommitOperationDelete = lambda path_in_repo: ("delete", path_in_repo)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "huggingface_hub", fake)
    monkeypatch.setenv("HF_TOKEN", "not-a-token")
    return _FakeApi.commits


def test_an_upload_from_a_rebuilt_package_sends_the_packages_bytes_or_nothing(
    monkeypatch: pytest.MonkeyPatch, dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path
) -> None:
    plan, trees = _committed(monkeypatch, dataset, model, tmp_path)
    monkeypatch.setattr(snapshot_freshness, "commit_errors", lambda *a: [])
    out = tmp_path / "package"
    assert hf_publish.main(["--rebuild-package", str(out)]) == 0
    commits = _fake_hub(monkeypatch)
    written: list[dict[str, Any]] = []
    monkeypatch.setattr(hf_publish, "build_plan", lambda staged: json.loads(json.dumps(plan)))
    monkeypatch.setattr(hf_publish, "write_plan", written.append)
    monkeypatch.setattr(hf_publish, "_ROOT", tmp_path)  # main reports the plan's path relative to it
    # after the "upload" the stand-in plan still lists every file as new, which main reports
    assert hf_publish.main(["--upload", "--from-package", str(out)]) == 1
    sent = {(c["repo_type"], op[1]): op[2] for c in commits for op in c["operations"]}
    assert sent == {(t, p): str(out / t / p) for t in ("dataset", "model", "space") for p in plan["targets"][t]["staged"]}
    assert [c["parent_commit"] for c in commits] == ["f" * 40] * 3
    assert written and written[0]["uploaded"] is True

    # the checkout moves under the package: nothing is sent, not even to the first repository
    commits.clear()
    trees["space"]["assets/app.js"].write_text("export { moved }")
    monkeypatch.setattr(hf_publish, "build_plan", lambda staged: pytest.fail("no plan is built for a refused package"))
    assert hf_publish.main(["--upload", "--from-package", str(out)]) == 1
    assert commits == []


# --- the upload path with huggingface_hub's own operations ----------------------------------


def test_the_librarys_own_operations_hash_the_bytes_the_plan_names(
    monkeypatch: pytest.MonkeyPatch, dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path
) -> None:
    """No request is made: `create_commit` is the double. The operations are the library's, so
    the path, size and SHA-256 it would negotiate an upload with are the ones it computed."""
    huggingface_hub = pytest.importorskip("huggingface_hub")
    plan, trees = _committed(monkeypatch, dataset, model, tmp_path)
    plan["targets"]["space"]["actions"]["delete"] = ["assets/old.js"]
    plan["commits"] = hf_publish.commit_requests(plan)
    _FakeApi.commits = []
    assert hf_publish.upload(plan, trees, _FakeApi(), huggingface_hub) == ["dataset", "model", "space"]
    seen = 0
    for commit in _FakeApi.commits:
        staged = plan["targets"][commit["repo_type"]]["staged"]
        adds = [op for op in commit["operations"] if isinstance(op, huggingface_hub.CommitOperationAdd)]
        deletes = [op for op in commit["operations"] if isinstance(op, huggingface_hub.CommitOperationDelete)]
        assert len(adds) + len(deletes) == len(commit["operations"])
        assert sorted(op.path_in_repo for op in adds) == sorted(staged)
        for op in adds:
            assert op.upload_info.sha256.hex() == staged[op.path_in_repo]["sha256"]
            assert op.upload_info.size == staged[op.path_in_repo]["size"]
            seen += 1
        assert [op.path_in_repo for op in deletes] == (["assets/old.js"] if commit["repo_type"] == "space" else [])
        assert all(not op.is_folder for op in deletes)
    assert seen == sum(len(entry["staged"]) for entry in plan["targets"].values())
