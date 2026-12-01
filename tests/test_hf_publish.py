"""`scripts/hf_publish.py` (D115): the staged Hugging Face trees carry the D097 retraction, the
comparison with the Hub is by content, the plan's rendering is generated, and an upload issues
exactly the plan's operations or refuses. D124: every dataset config is loadable as declared,
the plan carries the commits it would create and one digest over its bytes, and a package of
those bytes verifies offline or says what is wrong with it."""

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
    for name, path in trees["dataset"].items():
        path.write_bytes(name.encode())  # `_plan` hashes each staged path's own name
    api = _FakeApi()
    plan = _plan(actions)
    assert hf_publish.upload(plan, trees, api, _Ops) == ["dataset"]
    (request,) = hf_publish.commit_requests(plan)  # the dry run names the same commit
    assert request["parent_commit"] == "f" * 40 and request["revision"] == "main"
    assert request["add"] == ["new.json", "README.md"] and request["delete"] == ["old.js"]
    assert request["commit_message"] == api.commits[0]["commit_message"]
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
    # the rendering does not depend on the order a run held the configs in (D130)
    shuffled = json.loads(hf_publish.PLAN_PATH.read_text())
    configs = shuffled["targets"]["dataset"]["staged_configs"]
    shuffled["targets"]["dataset"]["staged_configs"] = dict(reversed(list(configs.items())))
    assert hf_publish.render(shuffled) == hf_publish.render(plan)
    assert plan["uploaded"] is False
    assert hf_publish.plan_errors(plan) == []
    for entry in plan["targets"].values():
        actions = entry["actions"]
        assert sorted(actions["add"] + actions["update"] + actions["unchanged"]) == sorted(entry["staged"])
        assert not set(actions["delete"]) & set(hf_publish.KEPT_REMOTE)


def test_offline_gate_passes_on_the_committed_tree() -> None:
    assert hf_publish.check() == []


# --- D124 ----------------------------------------------------------------------------------


def test_upload_refuses_a_file_that_changed_after_the_plan_hashed_it(tmp_path: Path) -> None:
    actions = {"add": ["new.json"], "update": [], "unchanged": [], "delete": [], "keep": []}
    plan = _plan(actions)
    plan["targets"]["model"]["actions"] = {**actions, "add": ["weights.bin"]}
    plan["targets"]["model"]["staged"] = {"weights.bin": _entry(b"weights.bin")}
    trees = {"dataset": {"new.json": tmp_path / "new.json"}, "model": {"weights.bin": tmp_path / "weights.bin"}, "space": {}}
    (tmp_path / "new.json").write_bytes(b"new.json")
    (tmp_path / "weights.bin").write_bytes(b"something else")
    api = _FakeApi()
    with pytest.raises(RuntimeError, match="model weights.bin changed after the plan hashed it"):
        hf_publish.upload(plan, trees, api, _Ops)
    assert api.commits == []  # the dataset, which was intact, was not published alone
    (tmp_path / "weights.bin").unlink()
    with pytest.raises(RuntimeError, match="model weights.bin is not staged on disk"):
        hf_publish.upload(plan, trees, api, _Ops)
    assert api.commits == []


def test_left_to_change_counts_what_a_publish_would_still_do() -> None:
    actions = {"add": ["a"], "update": ["b"], "unchanged": ["c"], "delete": ["d"], "keep": [".gitattributes"]}
    assert hf_publish.left_to_change(_plan(actions)) == {"dataset": 3, "model": 0, "space": 0}


_ROWS_NULL_FIRST: list[dict[str, Any]] = [{"id": "a", "worker": None, "fps": None}, {"id": "b", "worker": "w1", "fps": 30.0}]


def test_a_column_null_first_and_filled_later_must_be_declared() -> None:
    errors = hf_publish.config_schema_errors("membership", _ROWS_NULL_FIRST, None)
    assert len(errors) == 2 and all("null in the first row and filled later" in e for e in errors)
    declared = [{"name": "id", "dtype": "string"}, {"name": "worker", "dtype": "string"}, {"name": "fps", "dtype": "float64"}]
    assert hf_publish.config_schema_errors("membership", _ROWS_NULL_FIRST, declared) == []
    # a column that is null in every row, or filled in the first, needs no declaration
    assert hf_publish.config_schema_errors("x", [{"a": None, "b": 1}, {"a": None, "b": None}], None) == []


@pytest.mark.parametrize(
    ("declared", "message"),
    [
        ([{"name": "id", "dtype": "string"}, {"name": "worker", "dtype": "string"}], "dataset_info declares"),
        (
            [{"name": "id", "dtype": "string"}, {"name": "worker", "dtype": "int64"}, {"name": "fps", "dtype": "float64"}],
            "worker is declared int64 and holds ['string']",
        ),
        (
            [{"name": "id", "dtype": "string"}, {"name": "worker", "dtype": "large_string"}, {"name": "fps", "dtype": "float64"}],
            "which this check cannot verify",
        ),
    ],
)
def test_a_declaration_that_does_not_match_the_rows_is_refused(declared: list[dict[str, str]], message: str) -> None:
    assert any(message in e for e in hf_publish.config_schema_errors("membership", _ROWS_NULL_FIRST, declared))


def test_mixed_types_ragged_rows_and_nested_nulls_are_refused() -> None:
    assert any("x mixes ['int', 'string']" in e for e in hf_publish.config_schema_errors("c", [{"x": 1}, {"x": "1"}], None))
    assert hf_publish.config_schema_errors("c", [{"x": 1}, {"x": 1.5}], None) == []  # int widens to float
    assert any("same columns" in e for e in hf_publish.config_schema_errors("c", [{"x": 1}, {"x": 1, "y": 2}], None))
    nested: list[dict[str, Any]] = [{"confidence": {"kind": "none", "value": None}}, {"confidence": {"kind": "logprob", "value": 0.5}}]
    assert any("confidence.value is null in the first row" in e for e in hf_publish.config_schema_errors("c", nested, None))
    assert hf_publish.config_schema_errors("c", [], None) == ["dataset config c: no rows"]


def test_the_staged_membership_config_loads_only_because_its_columns_are_declared(
    dataset: hf_publish.Tree, tmp_path: Path
) -> None:
    """The defect D124 found on the Hub: the provenance columns are null for the samples that
    come first and filled for the corpus draws, so an undeclared `membership` does not load."""
    meta = hf_publish.front_matter(dataset["README.md"].read_text())
    (info,) = meta["dataset_info"]
    assert info["config_name"] == "membership"
    rows = hf_publish.config_rows(dataset["data/membership.jsonl"])
    assert [f["name"] for f in info["features"]] == list(rows[0])
    undeclared = hf_publish.config_schema_errors("membership", rows, None)
    assert {e.split(": ")[1].split(" is null")[0] for e in undeclared} == {
        "factory_id", "worker_id", "clip_id", "timestamp_s", "fps", "codec",
    }
    forged = tmp_path / "README.md"
    forged.write_text(hf_publish.without_dataset_info(dataset["README.md"].read_text()))
    assert hf_publish.front_matter(forged.read_text()).get("dataset_info") is None
    errors = hf_publish.check_dataset({**dataset, "README.md": forged})
    assert sum("null in the first row and filled later" in e for e in errors) == 6


def test_size_categories_follow_the_row_counts(dataset: hf_publish.Tree, tmp_path: Path) -> None:
    import export_hf_dataset

    assert [export_hf_dataset.size_category(n) for n in (0, 999, 1_000, 99_999, 100_000)] == [
        "n<1K", "n<1K", "1K<n<10K", "10K<n<100K", "100K<n<1M",
    ]
    readme = dataset["README.md"].read_text()
    meta = hf_publish.front_matter(readme)
    configs = hf_publish.staged_configs(dataset, meta)
    total = sum(c["rows"] for c in configs.values())
    assert meta["size_categories"] == [export_hf_dataset.size_category(total)]
    assert [name for name, c in configs.items() if c["declares_features"]] == ["membership"]
    forged = tmp_path / "README.md"
    forged.write_text(readme.replace(f"  - {meta['size_categories'][0]}\n", "  - n<1K\n"))
    assert any("size_categories is ['n<1K']" in e for e in hf_publish.check_dataset({**dataset, "README.md": forged}))


def test_a_cited_result_file_the_release_omits_is_refused(dataset: hf_publish.Tree) -> None:
    assert hf_publish.cited_result_errors(dataset) == []
    # D124 found this one: the paper cites it (D113) and the release did not ship it.
    assert "results/ppi_coverage_posthoc.json" in dataset
    short = {k: v for k, v in dataset.items() if k != "results/ppi_coverage_posthoc.json"}
    (error,) = hf_publish.cited_result_errors(short)
    assert error.endswith("cites data/ppi_coverage_posthoc.json, which the release omits")
    # a cited file published as a config, not as a copy
    assert "results/rung1_stored_labels.json" not in dataset
    no_config = {k: v for k, v in dataset.items() if k != "data/stored_labels.jsonl"}
    assert any("data/rung1_stored_labels.json" in e for e in hf_publish.cited_result_errors(no_config))


def test_tex_escaped_citations_are_read(tmp_path: Path) -> None:
    (tmp_path / "paper").mkdir()
    (tmp_path / "data").mkdir()
    (tmp_path / "paper" / "vernier.tex").write_text(r"\texttt{data/some\_result.json} and data/not_here.json")
    (tmp_path / "data" / "some_result.json").write_text("{}")
    assert hf_publish.cited_result_errors({}, tmp_path) == [
        "dataset: paper/vernier.tex cites data/some_result.json, which the release omits"
    ]


def test_committed_plan_carries_its_dry_run() -> None:
    plan = json.loads(hf_publish.PLAN_PATH.read_text())
    assert plan["schema"] == 2
    assert plan["commits"] == hf_publish.commit_requests(plan)
    assert plan["package_digest"] == hf_publish.package_digest(plan)
    for commit in plan["commits"]:
        entry = plan["targets"][commit["target"]]
        assert commit["parent_commit"] == entry["hub_revision"]
        assert plan["built_from_commit"][:12] in commit["commit_message"]
        assert set(commit["add"]) <= set(entry["staged"])
        assert not set(commit["delete"]) & set(entry["staged"])
    assert {c["target"] for c in plan["commits"]} == {n for n, k in hf_publish.left_to_change(plan).items() if k}
    assert set(plan["targets"]["dataset"]["staged_configs"]) == {
        "human_labels", "gold_judged", "stored_labels", "membership", "results",
    }
    assert plan["space_build"]["package_lock_sha256"] == hashlib.sha256(
        (_REPO / "space" / "package-lock.json").read_bytes()
    ).hexdigest()


def test_viewer_observation_is_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    body = {
        "size": {"configs": [{"config": "results", "num_rows": 3}, {"config": "gold_judged", "num_rows": 7}]},
        "failed": [{"kind": "config-size", "dataset": "x", "config": "membership", "split": None}],
        "partial": False,
    }
    monkeypatch.setattr(hf_publish, "_get_json", lambda url: (200, body))
    assert hf_publish.observe_dataset_viewer(hf_publish.TARGETS[0]) == {
        "http_status": 200,
        "rows": {"gold_judged": 7, "results": 3},
        "failed": [{"kind": "config-size", "config": "membership"}],
        "partial": False,
    }
    monkeypatch.setattr(hf_publish, "_get_json", lambda url: (503, None))
    assert hf_publish.observe_dataset_viewer(hf_publish.TARGETS[0]) == {"http_status": 503}


def _space_tree(tmp_path: Path) -> hf_publish.Tree:
    public = _REPO / "space" / "public" / "data"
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


def _packaged(dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path) -> tuple[Path, dict[str, Any]]:
    """A package built without the network: every staged file is new to an empty Hub."""
    trees = {"dataset": dataset, "model": model, "space": _space_tree(tmp_path)}
    targets = {}
    for target in hf_publish.TARGETS:
        staged = hf_publish.manifest(trees[target.name])
        targets[target.name] = {
            "repo_id": target.repo_id, "repo_type": target.repo_type, "url": target.web,
            "hub_revision": "f" * 40, "hub_last_modified": "t", "actions": hf_publish.diff(staged, {}),
            "staged": staged, "hub": {}, "check_errors": [],
        }
    plan: dict[str, Any] = {
        "schema": 2, "observed_at": "2000-01-01T00:00:00Z", "built_from_commit": "a" * 40,
        "tracked_files_differ_from_commit": False, "uploaded": False, "credential_present": False,
        "repo_card_digest": "sha256:0", "stale_figure_errors": [], "targets": targets,
        "space_build": {"node": None, "npm": None, "package_lock_sha256": "0"},
    }
    plan["commits"] = hf_publish.commit_requests(plan)
    plan["package_digest"] = hf_publish.package_digest(plan)
    out = tmp_path / "package"
    hf_publish.write_package(plan, trees, out)
    return out, plan


def test_a_package_holds_the_plans_bytes_and_verifies_offline(
    dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path
) -> None:
    out, plan = _packaged(dataset, model, tmp_path)
    assert hf_publish.verify_package(out) == []
    assert json.loads((out / "HF-PUBLISH-PLAN.json").read_text()) == plan
    assert (out / "HF-PUBLISH-PLAN.md").read_text() == hf_publish.render(plan)
    # SHA256SUMS is what `sha256sum -c` reads, and covers every staged file and nothing else
    sums: dict[str, str] = {}
    for line in (out / "SHA256SUMS").read_text().splitlines():
        digest, rel = line.split("  ", 1)
        sums[rel] = digest
    on_disk = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    assert set(sums) == on_disk - {"HF-PUBLISH-PLAN.json", "HF-PUBLISH-PLAN.md", "SHA256SUMS"}
    for rel, digest in sums.items():
        assert hashlib.sha256((out / rel).read_bytes()).hexdigest() == digest
    # the upload path, fed from the package, issues one commit per repository with those bytes
    api = _FakeApi()
    assert hf_publish.upload(plan, hf_publish.package_trees(out), api, _Ops) == ["dataset", "model", "space"]
    sent = {(c["repo_type"], op[1]): op[2] for c in api.commits for op in c["operations"]}
    assert sent == {(t, p): str(out / t / p) for t in ("dataset", "model", "space") for p in plan["targets"][t]["staged"]}


def test_a_package_that_was_touched_does_not_verify(
    dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path
) -> None:
    out, plan = _packaged(dataset, model, tmp_path)
    card = out / "dataset" / "README.md"
    original = card.read_text()
    card.write_text(original + "\nmanipulation ECE 0.500\n")
    assert hf_publish.verify_package(out) == ["package: dataset/ does not hold exactly the bytes the plan staged"]
    card.write_text(original)
    (out / "space" / "assets" / "stray.js").write_text("x")
    assert hf_publish.verify_package(out) == ["package: space/ does not hold exactly the bytes the plan staged"]
    (out / "space" / "assets" / "stray.js").unlink()
    (out / "model" / "rung1_probe.joblib").unlink()
    assert hf_publish.verify_package(out) == ["package: model/ does not hold exactly the bytes the plan staged"]
    assert hf_publish.verify_package(tmp_path / "absent") == [f"{tmp_path / 'absent'}: no HF-PUBLISH-PLAN.json"]


def test_a_package_whose_plan_was_edited_does_not_verify(
    dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path
) -> None:
    out, plan = _packaged(dataset, model, tmp_path)
    edited = json.loads(json.dumps(plan))
    edited["commits"][0]["delete"] = ["data/human_labels.jsonl"]
    edited["package_digest"] = "sha256:0"
    (out / "HF-PUBLISH-PLAN.json").write_text(json.dumps(edited))
    errors = hf_publish.verify_package(out)
    assert "package: the plan's package_digest is not the digest of its staged files" in errors
    assert "package: the plan's commits are not the ones its actions imply" in errors


def test_upload_from_a_package_that_does_not_verify_uploads_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HF_TOKEN", "not-a-token")
    monkeypatch.setattr(hf_publish, "build_plan", lambda trees: pytest.fail("no plan is built from a bad package"))
    assert hf_publish.main(["--upload", "--from-package", str(tmp_path)]) == 1


def test_committed_load_record_is_about_the_staged_dataset(dataset: hf_publish.Tree, tmp_path: Path) -> None:
    record = json.loads(hf_publish.LOAD_PATH.read_text())
    assert record["all_loaded"] is True
    assert record["inputs"] == hf_publish.load_inputs(dataset)
    configs = hf_publish.staged_configs(dataset, hf_publish.front_matter(dataset["README.md"].read_text()))
    assert {n: c["rows_loaded"] for n, c in record["configs"].items()} == {n: c["rows"] for n, c in configs.items()}
    assert hf_publish.load_record_errors(dataset) == []
    # the control: without the declaration, the config that needs one did not load
    assert {n: c["loaded"] for n, c in record["control_without_declared_features"].items()} == {"membership": False}
    # the record goes stale when the card's front matter does, and not when its prose does
    prose = tmp_path / "README.md"
    prose.write_text(dataset["README.md"].read_text() + "\nA sentence.\n")
    assert hf_publish.load_record_errors({**dataset, "README.md": prose}) == []
    prose.write_text(hf_publish.without_dataset_info(dataset["README.md"].read_text()))
    assert any("another card front matter" in e for e in hf_publish.load_record_errors({**dataset, "README.md": prose}))


def test_every_staged_config_loads_with_datasets(tmp_path: Path) -> None:
    """The real loader, when it is installed (it is not one of this project's extras)."""
    pytest.importorskip("datasets")
    record = hf_publish.load_check(tmp_path)
    assert record["all_loaded"], record["configs"]
    assert record["control_without_declared_features"]["membership"]["loaded"] is False
