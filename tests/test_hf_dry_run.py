"""D145: a plan's page and file do not depend on the order a run built it in, the half of a
plan that the checkout determines is held to the checkout, a package accounts for every file
in it, and the upload path can be run to its last step with no credential and no request."""

from __future__ import annotations

import copy
import json
import os
import random
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import hf_publish  # noqa: E402
import snapshot_freshness  # noqa: E402
from tests.test_hf_rebuild_package import _committed, _space_tree  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def dataset(tmp_path_factory: pytest.TempPathFactory) -> hf_publish.Tree:
    return hf_publish.stage_dataset(tmp_path_factory.mktemp("ds"))


@pytest.fixture(scope="module")
def model(tmp_path_factory: pytest.TempPathFactory) -> hf_publish.Tree:
    return hf_publish.stage_model(tmp_path_factory.mktemp("model"))


def _shuffled(value: Any, rng: random.Random) -> Any:
    """The same JSON value with every mapping's keys in another order. Lists keep theirs."""
    if isinstance(value, dict):
        keys = list(value)
        rng.shuffle(keys)
        return {key: _shuffled(value[key], rng) for key in keys}
    if isinstance(value, list):
        return [_shuffled(item, rng) for item in value]
    return value


# --- the page and the file are functions of the plan's content ------------------------------


@pytest.mark.parametrize("seed", range(5))
def test_the_page_and_the_file_do_not_depend_on_key_order(seed: int) -> None:
    committed = json.loads(hf_publish.PLAN_PATH.read_text())
    other = _shuffled(committed, random.Random(seed))
    assert list(other) != list(committed) or seed  # the shuffle did something on some seed
    assert other == committed
    assert hf_publish.render(other) == hf_publish.RENDERED_PATH.read_text()
    assert hf_publish.plan_text(other) == hf_publish.PLAN_PATH.read_text()


class _Hub:
    """Canned answers for every GET `build_plan` makes, each listing in a new order per call."""

    def __init__(self, files: dict[str, dict[str, list[dict[str, Any]]]]) -> None:
        self.files = files
        self.rng = random.Random(0)
        self.urls: list[str] = []

    def get(self, url: str, timeout: float = 60.0) -> tuple[int, Any]:
        self.urls.append(url)
        if "datasets-server" in url:
            configs = [{"config": name, "num_rows": 3} for name in ("results", "membership", "human_labels")]
            failed = [{"kind": "config-size", "config": c} for c in ("stored_labels", "gold_judged")]
            self.rng.shuffle(configs)
            self.rng.shuffle(failed)
            return 200, {"size": {"configs": configs}, "failed": failed, "partial": False}
        if url.endswith("/data/stats.json"):
            return 200, {"calibration": {"manipulation": {}}, "generated_from": {"card_digest": "sha256:1"}}
        kind = url.split("/api/")[1].split("/")[0]
        if "/tree/" in url:
            listing = list(self.files[kind]["listing"])
            self.rng.shuffle(listing)
            return 200, listing
        return 200, {"sha": "c" * 40, "lastModified": "2000-01-01T00:00:00.000Z"}


def _offline_run(monkeypatch: pytest.MonkeyPatch, hub: _Hub, clock: str) -> None:
    monkeypatch.setattr(hf_publish, "_get_json", hub.get)
    monkeypatch.setattr(hf_publish, "_now", lambda: clock)
    monkeypatch.setattr(hf_publish, "_git", lambda *args: "b" * 40)
    monkeypatch.setattr(hf_publish, "_credential", lambda: None)
    monkeypatch.setattr(snapshot_freshness, "uncommitted_changes", lambda root: [])


def test_two_runs_on_one_tree_and_one_hub_differ_only_in_the_date(
    monkeypatch: pytest.MonkeyPatch, dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path
) -> None:
    space = _space_tree(tmp_path / "dist")
    lfs = {"oid": "0" * 64}
    listing = {
        "datasets": {"listing": [
            {"type": "file", "path": "README.md", "size": 1, "oid": "1" * 40},
            {"type": "file", "path": "results/gone.json", "size": 2, "oid": "2" * 40},
            {"type": "file", "path": ".gitattributes", "size": 3, "oid": "3" * 40},
            {"type": "directory", "path": "results", "size": 0, "oid": "4" * 40},
        ]},
        "models": {"listing": [{"type": "file", "path": "probe.bin", "size": 4, "oid": "5" * 40, "lfs": lfs}]},
        "spaces": {"listing": [{"type": "file", "path": "assets/old.js", "size": 5, "oid": "6" * 40}]},
    }
    hub = _Hub(listing)
    _offline_run(monkeypatch, hub, "2000-01-01T00:00:00Z")
    first = hf_publish.build_plan({"dataset": dataset, "model": model, "space": space})
    _offline_run(monkeypatch, hub, "2000-01-02T00:00:00Z")
    # the trees handed over in another order, each tree's files in another order
    rng = random.Random(1)
    second = hf_publish.build_plan(
        {"space": _shuffled(space, rng), "model": _shuffled(model, rng), "dataset": _shuffled(dataset, rng)}
    )
    assert len(hub.urls) == 16  # per run: two per repository, the viewer, the Space's stats
    assert first["observed_at"] != second["observed_at"]
    assert hf_publish.observed_changes(first, second) == []
    same_date = {**second, "observed_at": first["observed_at"]}
    assert hf_publish.plan_text(same_date) == hf_publish.plan_text(first)
    assert hf_publish.render(same_date) == hf_publish.render(first)
    # in memory, as built, and read back from its file: one page
    assert hf_publish.render(first) == hf_publish.render(json.loads(hf_publish.plan_text(first)))
    assert first["targets"]["dataset"]["actions"]["delete"] == ["results/gone.json"]
    assert first["targets"]["dataset"]["actions"]["keep"] == [".gitattributes"]


def test_a_retake_says_what_moved_besides_the_date() -> None:
    plan = json.loads(hf_publish.PLAN_PATH.read_text())
    assert hf_publish.observed_changes(plan, {**plan, "observed_at": "later"}) == []
    moved = copy.deepcopy(plan)
    moved["credential_present"] = not plan["credential_present"]
    moved["targets"]["dataset"]["hub_revision"] = "0" * 40
    moved["targets"]["space"]["staged"]["index.html"]["size"] += 1
    assert hf_publish.observed_changes(plan, moved) == [
        "credential_present", "targets.dataset.hub_revision", "targets.space.staged"
    ]


# --- the derived half of the plan is held to the checkout -----------------------------------


def test_the_committed_plans_derived_half_is_what_this_checkout_derives(
    dataset: hf_publish.Tree, model: hf_publish.Tree
) -> None:
    plan = json.loads(hf_publish.PLAN_PATH.read_text())
    now = hf_publish.local_plan({"dataset": dataset, "model": model})
    assert now["package_digest"] is None  # no Space staged: the digest over all three is not claimed
    assert hf_publish.local_part_errors(plan, now) == []
    then = hf_publish.local_part(plan)
    for name in ("dataset", "model"):
        assert then["targets"][name] == now["targets"][name]
    # nothing observed is in the derived half
    text = json.dumps(then)
    for observed in ("observed_at", "hub_revision", "credential_present", "built_from_commit", '"node"'):
        assert observed not in text


@pytest.fixture(scope="module")
def committed_plan_errors() -> list[str]:
    """What the offline gate says of the committed plan, unedited: the baseline of the cases below."""
    return [e for e in hf_publish.check() if "HF-PUBLISH-PLAN" in e]


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (lambda p: p["targets"]["dataset"]["staged_configs"]["membership"].update(rows=1), "plan `targets.dataset.staged_configs` is not what this checkout derives"),
        (lambda p: p["targets"]["model"]["check_errors"].append("x"), "plan `targets.model.check_errors` is not what this checkout derives"),
        (lambda p: p.update(repo_card_digest="sha256:0"), "plan `repo_card_digest` is sha256:0; this checkout gives "),
        (lambda p: p["space_build"].update(package_lock_sha256="0"), "plan `package_lock_sha256` is 0; this checkout gives "),
    ],
)
def test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused(
    monkeypatch: pytest.MonkeyPatch, dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path,
    committed_plan_errors: list[str], edit: Any, message: str,
) -> None:  # fmt: skip
    plan = json.loads(hf_publish.PLAN_PATH.read_text())
    edit(plan)
    (error,) = hf_publish.local_part_errors(plan, hf_publish.local_plan({"dataset": dataset, "model": model}))
    assert error.startswith(message)
    # ...and the offline gate says so. The staged bytes are untouched, so D125's rules say what
    # they said of the committed plan, plus the card digest, which D125 holds in its own words.
    # The count is of what the edit added: the committed plan may be behind this tree (a retake
    # is due, and `test_the_committed_plans_derived_half_is_what_this_checkout_derives` and
    # tests/test_snapshot_freshness.py fail for it); whether this refusal fires does not depend
    # on that, and a stale plan must neither fail this test nor let it pass on an error that
    # was already there.
    before = committed_plan_errors
    assert f"docs/HF-PUBLISH-PLAN.json: {error}" not in before
    monkeypatch.setattr(hf_publish, "PLAN_PATH", tmp_path / "plan.json")
    monkeypatch.setattr(hf_publish, "RENDERED_PATH", tmp_path / "plan.md")
    hf_publish.write_plan(plan)
    found = [e for e in hf_publish.check() if "HF-PUBLISH-PLAN" in e]
    added = [e for e in found if e not in before]
    assert all(e in found for e in before)  # the edit silenced nothing
    assert f"docs/HF-PUBLISH-PLAN.json: {error}" in added
    assert len(added) == (2 if "repo_card_digest" in message else 1)
    if "repo_card_digest" in message:
        assert any("measurement card" in e and "digest has changed since" in e for e in added)


def test_a_plan_file_not_in_the_scripts_own_form_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    plan = json.loads(hf_publish.PLAN_PATH.read_text())
    monkeypatch.setattr(hf_publish, "PLAN_PATH", tmp_path / "plan.json")
    monkeypatch.setattr(hf_publish, "RENDERED_PATH", tmp_path / "plan.md")
    hf_publish.write_plan(plan)
    hf_publish.PLAN_PATH.write_text(json.dumps(plan, indent=2))
    assert "docs/HF-PUBLISH-PLAN.json is not written as this script writes a plan" in hf_publish.check()


def test_a_rebuild_refuses_a_plan_whose_derived_values_moved_though_the_bytes_agree(
    monkeypatch: pytest.MonkeyPatch, dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path
) -> None:
    plan, _ = _committed(monkeypatch, dataset, model, tmp_path)
    plan["repo_card_digest"] = "sha256:0"
    hf_publish.PLAN_PATH.write_text(hf_publish.plan_text(plan))
    out = tmp_path / "package"
    _, errors = hf_publish.rebuild_package(out, tmp_path / "work")
    assert len(errors) == 1 and errors[0].startswith("plan `repo_card_digest` is sha256:0")
    assert not out.exists()


# --- a package accounts for everything in its directory -------------------------------------


def test_a_package_with_a_stray_file_an_edited_page_or_a_reformatted_plan_does_not_verify(
    monkeypatch: pytest.MonkeyPatch, dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path
) -> None:
    plan, _ = _committed(monkeypatch, dataset, model, tmp_path)
    out = tmp_path / "package"
    assert hf_publish.main(["--rebuild-package", str(out)]) == 0
    assert (out / "HF-PUBLISH-PLAN.md").read_text() == hf_publish.render(plan)
    (out / "notes.txt").write_text("x")
    assert hf_publish.verify_package(out) == ["package: `notes.txt` is in the directory and the plan does not account for it"]
    (out / "notes.txt").unlink()
    page = (out / "HF-PUBLISH-PLAN.md").read_text()
    (out / "HF-PUBLISH-PLAN.md").write_text(page.replace("Uploaded by the run that wrote this file: no", "Uploaded by the run that wrote this file: yes"))
    assert hf_publish.verify_package(out) == ["package: HF-PUBLISH-PLAN.md is not the rendering of the plan beside it"]
    (out / "HF-PUBLISH-PLAN.md").write_text(page)
    (out / "HF-PUBLISH-PLAN.json").write_text(json.dumps(plan, indent=4, sort_keys=True))
    assert hf_publish.verify_package(out) == ["package: HF-PUBLISH-PLAN.json is not written as this script writes a plan"]
    (out / "HF-PUBLISH-PLAN.json").write_text(hf_publish.plan_text(plan))
    (out / "SHA256SUMS").unlink()
    assert hf_publish.verify_package(out) == ["package: SHA256SUMS is not the plan's staged files"]


# --- the upload path, dry -------------------------------------------------------------------


def _package(
    monkeypatch: pytest.MonkeyPatch, dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path
) -> tuple[dict[str, Any], dict[str, hf_publish.Tree], Path]:
    plan, trees = _committed(monkeypatch, dataset, model, tmp_path)
    monkeypatch.setattr(snapshot_freshness, "commit_errors", lambda *a: [])
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HUGGING_FACE_HUB_TOKEN", raising=False)
    out = tmp_path / "package"
    assert hf_publish.main(["--rebuild-package", str(out)]) == 0
    return plan, trees, out


@pytest.mark.parametrize("library", ["huggingface_hub", "absent"])
def test_a_dry_run_issues_the_plans_commits_with_no_credential_and_no_request(
    monkeypatch: pytest.MonkeyPatch, dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path, library: str
) -> None:
    plan, _, out = _package(monkeypatch, dataset, model, tmp_path)
    if library == "absent":
        monkeypatch.setitem(sys.modules, "huggingface_hub", None)  # import then raises ImportError
    else:
        pytest.importorskip("huggingface_hub")
    record, errors = hf_publish.dry_run_upload(out, tmp_path / "work")
    assert errors == []
    assert record["operations_from"].startswith("huggingface_hub " if library == "huggingface_hub" else "scripts/hf_publish.py")
    assert record["requests_made"] == 0 and record["package_digest"] == plan["package_digest"]
    assert record["targets_committed"] == [c["target"] for c in plan["commits"]] == ["dataset", "model", "space"]
    for commit, request in zip(record["commits"], plan["commits"], strict=True):
        staged = plan["targets"][request["target"]]["staged"]
        assert (commit["repo_id"], commit["parent_commit"], commit["commit_message"]) == (
            request["repo_id"], request["parent_commit"], request["commit_message"]
        )
        assert commit["files_written"] == len(staged) and commit["files_deleted"] == 0
        # every byte the library (or the stand-in) would send is a byte the plan names
        assert {op["path"]: (op["size"], op["sha256"]) for op in commit["operations"]} == {
            path: (meta["size"], meta["sha256"]) for path, meta in staged.items()
        }


def test_a_dry_run_refuses_what_an_upload_refuses_and_reports_it(
    monkeypatch: pytest.MonkeyPatch, dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path
) -> None:
    _, trees, out = _package(monkeypatch, dataset, model, tmp_path)
    report = tmp_path / "reports" / "dry.json"
    assert hf_publish.main(["--dry-run-upload", str(out), "--report", str(report)]) == 0
    written = json.loads(report.read_text())
    assert written["errors"] == [] and written["credential_present"] is False and len(written["commits"]) == 3
    # the checkout moves under the package
    trees["space"]["assets/app.js"].write_text("export { moved }")
    record, errors = hf_publish.dry_run_upload(out, tmp_path / "work")
    assert record["commits"] == [] and len(errors) == 1 and errors[0].startswith("package: space `assets/app.js`: sha256 ")
    trees["space"]["assets/app.js"].write_text("export {}")
    # the package is touched
    (out / "model" / "README.md").write_text("edited")
    record, errors = hf_publish.dry_run_upload(out, tmp_path / "work")
    assert record["commits"] == [] and errors == ["package: model/ does not hold exactly the bytes the plan staged"]
    assert hf_publish.main(["--dry-run-upload", str(out), "--report", str(report)]) == 1
    assert json.loads(report.read_text())["errors"] == errors


def test_a_dry_run_of_a_plan_built_on_a_dirty_tree_is_refused(
    monkeypatch: pytest.MonkeyPatch, dataset: hf_publish.Tree, model: hf_publish.Tree, tmp_path: Path
) -> None:
    plan, _, out = _package(monkeypatch, dataset, model, tmp_path)
    plan["tracked_files_differ_from_commit"] = True
    for path in (hf_publish.PLAN_PATH, out / "HF-PUBLISH-PLAN.json"):
        path.write_text(hf_publish.plan_text(plan))
    (out / "HF-PUBLISH-PLAN.md").write_text(hf_publish.render(plan))
    record, errors = hf_publish.dry_run_upload(out, tmp_path / "work")
    assert record["commits"] == []
    assert errors == ["refusing to upload: tracked files differ from the commit the plan names"]


def test_the_committed_dry_run_reports_are_whole_and_sent_nothing() -> None:
    """Dated observations (D145): each names the plan it ran on and is not held to a later one."""
    reports = sorted((_REPO / "docs" / "observations" / "hf-dry-run").glob("upload-*.json"))
    assert reports
    for path in reports:
        report = json.loads(path.read_text())
        assert report["errors"] == [] and report["requests_made"] == 0 and report["credential_present"] is False
        assert report["operations_from"].startswith("huggingface_hub ")
        assert all(len(op.get("sha256", "0" * 64)) == 64 for c in report["commits"] for op in c["operations"])
    for path in sorted((_REPO / "docs" / "observations" / "hf-dry-run").glob("load-*.json")):
        report = json.loads(path.read_text())
        assert report["same_as_committed_record"] is True and report["errors"] == []


# --- the load record, compared and not rewritten --------------------------------------------


def test_a_fresh_load_is_compared_with_the_record_apart_from_the_versions() -> None:
    record = json.loads(hf_publish.LOAD_PATH.read_text())
    elsewhere = {**copy.deepcopy(record), "datasets_version": "0", "pyarrow_version": "0", "python_version": "0"}
    assert hf_publish.load_record_differences(record, elsewhere) == []
    name = sorted(record["configs"])[0]
    elsewhere["configs"][name]["rows_loaded"] += 1
    elsewhere["configs"][name]["features"]["frame_id"] = "Value('large_string')"
    elsewhere["inputs"]["front_matter_sha256"] = "0"
    assert hf_publish.load_record_differences(record, elsewhere) == [
        "`inputs` differs from docs/HF-DATASET-LOAD.json",
        f"config `{name}`: `features` differs from docs/HF-DATASET-LOAD.json",
        f"config `{name}`: `rows_loaded` differs from docs/HF-DATASET-LOAD.json",
    ]


def test_the_packaged_dataset_loads_as_the_committed_record_says(dataset: hf_publish.Tree, tmp_path: Path) -> None:
    pytest.importorskip("datasets")
    package = tmp_path / "package"
    for hub_path, local in dataset.items():
        (package / "dataset" / hub_path).parent.mkdir(parents=True, exist_ok=True)
        (package / "dataset" / hub_path).write_bytes(local.read_bytes())
    fresh = hf_publish.load_check(tmp_path / "work", package)
    assert fresh["all_loaded"]
    assert hf_publish.load_record_differences(json.loads(hf_publish.LOAD_PATH.read_text()), fresh) == []


# --- one command ----------------------------------------------------------------------------


def test_the_one_command_upload_stops_before_building_anything_without_a_token() -> None:
    env = {k: v for k, v in os.environ.items() if k not in ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "MAKEFLAGS", "MAKELEVEL")}
    done = subprocess.run(["make", "hf-publish-package"], cwd=_REPO, env=env, capture_output=True, text=True)
    assert done.returncode == 2
    assert "hf-publish-package: needs HF_TOKEN; nothing was built or uploaded" in done.stderr
    assert "npm" not in done.stdout and "hf_publish.py" not in done.stdout


def test_the_one_command_check_runs_every_step_and_never_the_upload() -> None:
    recipe = subprocess.run(["make", "-n", "hf-ready"], cwd=_REPO, capture_output=True, text=True, check=True).stdout
    order = [
        "npm ci && npm run build",
        "scripts/check_space_build.py",
        "scripts/hf_publish.py --rebuild-package hf/package",
        "scripts/hf_publish.py --verify-package hf/package",
        "scripts/hf_publish.py --dry-run-upload hf/package",
    ]
    positions = [recipe.index(step) for step in order]
    assert positions == sorted(positions)
    assert "--upload" not in recipe
