"""`scripts/hf_plan_continuity.py` (D190): what changed from one committed publish plan to the
next, read from git objects, and what a retake would find changed now.

The scratch repositories below hold plans written for the test. The last tests read the
committed record and hold it to this repository's own history.
"""

from __future__ import annotations

import ast
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import hf_plan_continuity as hpc  # noqa: E402

_BUNDLE = "assets/index-AAAA.js"


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _commit(root: Path, message: str) -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD")


def _stats(n: int) -> str:
    return json.dumps({"repo": {"n_decisions": n, "n_tests": 10}, "generated_from": {"card_digest": "x"}})


def _take_plan(root: Path, bundle: bytes = b"bundle-1", **overrides: Any) -> str:
    """Write a plan of the tree as committed at HEAD, the way a retake does, and commit it."""
    head = _git(root, "rev-parse", "HEAD")
    space = {
        "README.md": _sha((root / "space/README.md").read_bytes()),
        "data/stats.json": _sha((root / hpc.STATS).read_bytes()),
        "index.html": _sha(b"<html>" + bundle),
        _BUNDLE: _sha(bundle),
    }
    space.update(overrides.pop("space", {}))
    plan = {
        "schema": 2,
        "built_from_commit": head,
        "observed_at": "2026-01-01T00:00:00Z",
        "package_digest": "sha256:" + _sha(json.dumps(space, sort_keys=True).encode()),
        "space_build": {"node": "v1", "npm": "1"},
        "uploaded": False,
        "credential_present": False,
        "tracked_files_differ_from_commit": False,
        "targets": {
            "dataset": {"hub_revision": "d" * 40, "staged": {"README.md": {"sha256": "1" * 64}}},
            "model": {"hub_revision": "e" * 40, "staged": {"README.md": {"sha256": "2" * 64}}},
            "space": {"hub_revision": "f" * 40, "staged": {p: {"sha256": d} for p, d in space.items() if d is not None}},
        },
    } | overrides
    _write(root, hpc.PLAN, json.dumps(plan))
    return _commit(root, "plan")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@example.invalid")
    _git(root, "config", "user.name", "t")
    _write(root, "space/README.md", "---\nsdk: static\n---\n")
    _write(root, hpc.STATS, _stats(1))
    _write(root, "space/src/App.tsx", "one")
    _write(root, hpc.DECISIONS, "# Decisions\n\n## D001 — first\n")
    _commit(root, "tree")
    _take_plan(root)
    return root


def _write_record(root: Path) -> dict[str, Any]:
    record = hpc.build_record(root)
    _write(root, hpc.RECORD, hpc.record_text(record))
    _write(root, hpc.RENDERED, hpc.render(record))
    return record


# --- the comparison -----------------------------------------------------------------------------


def test_a_difference_is_by_content_and_both_ways() -> None:
    found = hpc.staged_difference({"a": "1", "b": "2", "gone": "3"}, {"a": "1", "b": "9", "new": "4"})
    assert found == {
        "changed": [{"path": "b", "old_sha256": "2", "new_sha256": "9"}],
        "added": [{"path": "new", "new_sha256": "4"}],
        "removed": [{"path": "gone", "old_sha256": "3"}],
        "unchanged": 1,
    }


def test_leaves_that_moved_are_named_with_both_values_and_a_missing_side_is_not_a_guess() -> None:
    old = json.dumps({"repo": {"n": 1, "same": 2}, "list": [1, 2]}).encode()
    new = json.dumps({"repo": {"n": 3, "same": 2}, "list": [1], "added": None}).encode()
    assert hpc.leaf_changes(old, new) == [
        {"leaf": "added", "old": None, "new": None},
        {"leaf": "list[1]", "old": 2, "new": None},
        {"leaf": "repo.n", "old": 1, "new": 3},
    ]
    assert hpc.leaf_changes(None, new) is None and hpc.leaf_changes(old, b"not json") is None


def test_a_tracked_file_that_moved_is_explained_by_the_blob_at_each_plans_commit(repo: Path) -> None:
    _write(repo, hpc.STATS, _stats(2))
    _commit(repo, "entry")
    to = _take_plan(repo)
    record = hpc.build_record(repo)
    assert len(record["revisions"]) == 2 and record["through"]["plan_commit"] == to
    (step,) = record["transitions"]
    assert [i["path"] for i in step["targets"]["space"]["changed"]] == ["data/stats.json"]
    assert step["targets"]["space"]["unchanged"] == 3
    (entry,) = step["space"]["differences"]
    assert entry["kind"] == "tracked" and entry["source"] == hpc.STATS and hpc.difference_explained(entry, [])
    assert entry["old_sha256"] == entry["old_source_sha256"] == _sha(_stats(1).encode())
    assert entry["new_sha256"] == entry["new_source_sha256"] == _sha(_stats(2).encode())
    assert entry["leaves_changed"] == [{"leaf": "repo.n_decisions", "old": 1, "new": 2}]
    assert step["space"]["build_inputs_changed"] == [] and step["space"]["unexplained"] == []
    assert record["unexplained_space_differences"] == []
    assert "`repo.n_decisions` 1 → 2" in hpc.render(record)


def test_a_bundle_that_moved_with_no_build_input_is_unexplained_and_with_one_is_explained(repo: Path) -> None:
    _write(repo, "docs/note.md", "not a build input")
    _commit(repo, "elsewhere")
    first = _take_plan(repo, bundle=b"bundle-2")
    _write(repo, "space/src/App.tsx", "two")
    _commit(repo, "source")
    _take_plan(repo, bundle=b"bundle-3")
    record = hpc.build_record(repo)
    unexplained, explained = record["transitions"]
    assert unexplained["space"]["build_inputs_changed"] == []
    assert unexplained["space"]["unexplained"] == [_BUNDLE, "index.html"]
    assert all(e["kind"] == "built" and "source" not in e for e in unexplained["space"]["differences"])
    assert explained["space"]["build_inputs_changed"] == ["space/src/App.tsx"] and explained["space"]["unexplained"] == []
    assert record["unexplained_space_differences"] == [{"to_plan_commit": first, "paths": [_BUNDLE, "index.html"]}]
    assert "NO build input differs" not in hpc.render(record)  # the page details the last retake only
    assert f"| `{_BUNDLE}`, `index.html` |" in hpc.render(record)  # and lists the earlier one in its table


def test_a_plan_whose_digest_of_a_tracked_file_is_not_its_commits_is_unexplained(repo: Path) -> None:
    _write(repo, hpc.STATS, _stats(2))
    _commit(repo, "entry")
    _take_plan(repo, space={"data/stats.json": "0" * 64})
    (step,) = hpc.build_record(repo)["transitions"]
    (entry,) = step["space"]["differences"]
    assert entry["new_sha256"] == "0" * 64 != entry["new_source_sha256"] and not hpc.difference_explained(entry, ["space/src/App.tsx"])
    assert step["space"]["unexplained"] == ["data/stats.json"]
    # A digest carried forward unchanged while the file moved is caught on the newer side too.
    _write(repo, "space/README.md", "---\nsdk: static\n---\nmore\n")
    _commit(repo, "card")
    stale = _sha(b"---\nsdk: static\n---\n")
    _take_plan(repo, space={"README.md": stale, "data/stats.json": "0" * 64})
    last = hpc.build_record(repo)["transitions"][-1]
    assert last["space"]["unchanged_tracked_paths_not_the_blob_at_the_new_commit"] == ["README.md", "data/stats.json"]


def test_only_the_first_parent_history_is_read_and_the_record_does_not_move_with_head(repo: Path) -> None:
    record = hpc.build_record(repo)
    _write(repo, "docs/note.md", "a commit that does not touch the plan")
    _commit(repo, "later")
    assert hpc.build_record(repo) == record
    assert hpc.build_record(repo, record["through"]["plan_commit"]) == record


# --- dry run ------------------------------------------------------------------------------------


def test_the_record_says_plan_by_plan_that_nothing_was_uploaded_and_names_a_plan_that_says_otherwise(repo: Path) -> None:
    record = hpc.build_record(repo)
    assert record["dry_run"] == {
        "plans_read": 1,
        "plans_recording_an_upload": [],
        "plans_taken_with_a_credential": [],
        "plans_taken_from_a_tree_with_uncommitted_changes": [],
        "hub_revisions_observed": {"dataset": ["d" * 40], "model": ["e" * 40], "space": ["f" * 40]},
    }
    assert "Plans that record an upload: 0 of 1." in hpc.render(record)
    _write(repo, "docs/note.md", "x")
    _commit(repo, "x")
    sent = _take_plan(repo, uploaded=True, credential_present=True)
    _write(repo, "docs/note.md", "y")
    _commit(repo, "y")
    _take_plan(repo, uploaded=None)  # a plan that does not say is not counted as a dry run
    dry = hpc.build_record(repo)["dry_run"]
    assert dry["plans_recording_an_upload"][0] == sent and len(dry["plans_recording_an_upload"]) == 2
    assert dry["plans_taken_with_a_credential"] == [sent] and dry["plans_taken_from_a_tree_with_uncommitted_changes"] == []
    _write_record(repo)
    _commit(repo, "record")
    errors, notes = hpc.check_errors(repo)
    assert errors == [] and any("records an upload" in note for note in notes)


def test_the_script_asks_the_network_nothing_and_reads_no_credential() -> None:
    source = (_REPO / "scripts" / "hf_plan_continuity.py").read_text()
    tree = ast.parse(source)
    imported = {
        (node.module or "").split(".")[0] if isinstance(node, ast.ImportFrom) else alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    }
    assert imported - {"snapshot_freshness"} <= sys.stdlib_module_names
    assert not imported & {"urllib", "http", "socket", "ssl", "requests", "huggingface_hub", "hf_publish", "os"}
    code = source.split('"""', 2)[2]
    for word in ("HF_TOKEN", "HUGGING_FACE", ".environ", "getenv", "https://", "http://", "--upload", '"push"', '"fetch"', '"commit"'):
        assert word not in code, word
    # Every git subcommand it runs reads; none writes a ref, an object or the index.
    called = {
        node.args[0].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {"run", "text"}
        and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
    }  # fmt: skip
    assert called == {"rev-parse", "cat-file", "show", "log", "diff", "merge-base", "rev-list"}


def test_the_targets_are_real_and_validate_does_not_wait_on_a_record_a_retake_leaves_behind() -> None:
    makefile = (_REPO / "Makefile").read_text()
    for target in ("hf-plan-continuity:", "check-hf-plan-continuity:", "hf-plan-drift:"):
        assert f"\n{target}" in makefile, target
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "hf-plan-continuity" not in validate and "hf-plan-drift" not in validate
    for upload in ("hf-publish:", "hf-publish-package:"):
        line = next(line for line in makefile.splitlines() if line.startswith(upload))
        assert "UPLOADS (needs HF_TOKEN" in line, upload
    for target in ("hf-plan-continuity:", "check-hf-plan-continuity:", "hf-plan-drift:"):
        line = next(line for line in makefile.splitlines() if line.startswith(target))
        assert "Offline" in line and "UPLOADS" not in line, target


# --- builds held to a plan ----------------------------------------------------------------------


def _report(root: Path, record: dict[str, Any], index: int, files: dict[str, str], identical: bool = True) -> None:
    rev = record["revisions"][index]
    body = {
        "identical": identical,
        "errors": [] if identical else ["space `index.html`: differs"],
        "node": "v1",
        "npm": "1",
        "observed_at": "2026-01-02T00:00:00Z",
        "plan_built_from_commit": rev["built_from_commit"],
        "plan_package_digest": rev["package_digest"],
        "files": {p: {"built_sha256": d, "plan_sha256": d} for p, d in files.items()},
    }
    _write(root, f"{hpc.OBSERVATIONS}/space-build-{rev['built_from_commit'][:12]}.json", json.dumps(body))


def test_two_builds_each_held_to_its_plan_are_compared_and_must_differ_where_the_plans_do(repo: Path) -> None:
    _write(repo, hpc.STATS, _stats(2))
    _commit(repo, "entry")
    _take_plan(repo)
    record = hpc.build_record(repo)
    assert record["rebuilt_pairs"] == [] and "None: no two consecutive plans" in hpc.render(record)
    old = {p: e["sha256"] for p, e in json.loads(_git(repo, "show", f"{record['revisions'][0]['plan_commit']}:{hpc.PLAN}"))["targets"]["space"]["staged"].items()}
    new = {p: e["sha256"] for p, e in json.loads((repo / hpc.PLAN).read_text())["targets"]["space"]["staged"].items()}
    _report(repo, record, 0, old)
    _report(repo, record, 1, new)
    record = hpc.build_record(repo)
    (pair,) = record["rebuilt_pairs"]
    assert pair["paths_with_other_bytes"] == ["data/stats.json"] and len(pair["paths_with_the_same_bytes"]) == 3
    assert pair["paths_the_plans_differ_in"] == ["data/stats.json"] and hpc.pair_agrees(pair)
    # Observations are listed by report file name, so by the commit each was built from.
    assert sorted(o["plan_commit"] for o in record["build_observations"]) == sorted(r["plan_commit"] for r in record["revisions"])
    # A build that differs in a path the plans do not is refused by the check.
    _report(repo, record, 1, new | {"index.html": "9" * 64})
    assert not hpc.pair_agrees(hpc.build_record(repo)["rebuilt_pairs"][0])
    _write_record(repo)
    _commit(repo, "record")
    errors, _ = hpc.check_errors(repo)
    assert any("differ in other paths than the two plans do" in e for e in errors)


def test_a_report_of_no_covered_plan_or_of_a_build_that_differed_is_refused(repo: Path) -> None:
    record = hpc.build_record(repo)
    _report(repo, record, 0, {"index.html": "1" * 64}, identical=False)
    _write(repo, f"{hpc.OBSERVATIONS}/space-build-stray.json", json.dumps({"identical": True, "plan_package_digest": "sha256:none", "files": {}}))
    _write_record(repo)
    _commit(repo, "record")
    errors, _ = hpc.check_errors(repo)
    assert sum("not a build identical to a plan this record covers" in e for e in errors) == 2


# --- the check ----------------------------------------------------------------------------------


def test_the_check_passes_on_what_the_script_wrote_and_refuses_an_edit_of_either_file(repo: Path) -> None:
    assert hpc.check_errors(repo)[0] == [f"{hpc.RECORD} or {hpc.RENDERED} is missing: run `make hf-plan-continuity`"]
    record = _write_record(repo)
    _commit(repo, "record")
    assert hpc.check_errors(repo) == ([], []) and hpc.fresh_errors(repo) == []
    _write(repo, hpc.RENDERED, hpc.render(record).replace("0 of 1", "0 of 2"))
    assert hpc.check_errors(repo)[0] == [f"{hpc.RENDERED} is not the rendering of {hpc.RECORD}"]
    edited = json.loads(json.dumps(record))
    edited["dry_run"]["plans_read"] += 1
    _write(repo, hpc.RECORD, hpc.record_text(edited))
    _write(repo, hpc.RENDERED, hpc.render(edited))
    (error,) = hpc.check_errors(repo)[0]
    assert "is not what the history through" in error


def test_a_later_plan_passes_the_check_and_fails_the_fresh_one_until_the_record_is_retaken(repo: Path) -> None:
    _write_record(repo)
    _commit(repo, "record")
    _write(repo, hpc.STATS, _stats(2))
    _commit(repo, "entry")
    later = _take_plan(repo)
    assert hpc.check_errors(repo) == ([], [])
    assert hpc.fresh_errors(repo) == [f"{hpc.RECORD} does not cover the plan committed in `{later[:12]}`"]
    # The exit codes, from a copy of the script in the scratch repository.
    copied = repo / "scripts"
    copied.mkdir()
    for name in ("hf_plan_continuity.py", "snapshot_freshness.py"):
        (copied / name).write_text((_REPO / "scripts" / name).read_text())
    run = [sys.executable, "scripts/hf_plan_continuity.py"]
    assert subprocess.run([*run, "--check"], cwd=repo, capture_output=True, check=False).returncode == 0
    fresh = subprocess.run([*run, "--check", "--fresh"], cwd=repo, capture_output=True, text=True, check=False)
    assert fresh.returncode == 2 and "does not cover" in fresh.stderr and "BEHIND" in fresh.stdout
    assert subprocess.run(run, cwd=repo, capture_output=True, check=False).returncode == 0
    assert subprocess.run([*run, "--check", "--fresh"], cwd=repo, capture_output=True, check=False).returncode == 0


def test_an_uncommitted_retake_is_not_called_covered(repo: Path) -> None:
    _write_record(repo)
    _commit(repo, "record")
    plan = json.loads((repo / hpc.PLAN).read_text())
    plan["package_digest"] = "sha256:" + "5" * 64
    _write(repo, hpc.PLAN, json.dumps(plan))
    (error,) = hpc.fresh_errors(repo)
    assert "an uncommitted retake" in error


def test_without_a_git_history_the_check_says_it_did_not_regenerate(repo: Path, tmp_path: Path) -> None:
    record = _write_record(repo)
    bare = tmp_path / "copy"
    _write(bare, hpc.RECORD, hpc.record_text(record))
    _write(bare, hpc.RENDERED, hpc.render(record))
    errors, notes = hpc.check_errors(bare)
    assert errors == [] and len(notes) == 1 and notes[0].startswith("not regenerated")
    assert hpc.fresh_errors(bare) == ["cannot say whether the record reaches the current plan: no usable git history here"]


# --- drift --------------------------------------------------------------------------------------


def test_drift_is_empty_on_the_plans_tree_and_names_each_thing_a_retake_would_change(repo: Path) -> None:
    quiet = hpc.drift(repo)
    assert quiet["a_retake_would_change_the_space"] is False and quiet["commits_past_the_plan"] == 1
    assert quiet["tracked_space_files_changed"] == [] and quiet["build_inputs_changed"] == [] and quiet["stats_pending"] == []
    assert hpc.drift_lines(quiet)[-1].startswith("nothing tracked moved the Space")

    _write(repo, hpc.DECISIONS, "# Decisions\n\n## D001 — first\n\n## D002 — second\n")
    pending = hpc.drift(repo)
    assert pending["a_retake_would_change_the_space"] is True and pending["tracked_space_files_changed"] == []
    assert pending["stats_pending"] == [f"{hpc.STATS} counts 1 decision entries and {hpc.DECISIONS} has 2: `make space-stats` would rewrite it"]

    _write(repo, hpc.STATS, _stats(2))
    _write(repo, "space/src/App.tsx", "two")
    _write(repo, "space/public/data/new.json", "{}")
    moved = hpc.drift(repo)
    (item,) = moved["tracked_space_files_changed"]
    assert item["path"] == "data/stats.json" and item["leaves_changed"] == [{"leaf": "repo.n_decisions", "old": 1, "new": 2}]
    assert moved["stats_pending"] == [] and moved["build_inputs_changed"] == ["space/src/App.tsx"]
    assert moved["space_public_files_the_plan_does_not_name"] == ["data/new.json"]
    text = "\n".join(hpc.drift_lines(moved))
    assert "`repo.n_decisions` 1 → 2" in text and "the bundle and index.html may" in text and "until then `make validate` refuses" in text
    assert _git(repo, "status", "--porcelain", "--", hpc.RECORD, hpc.RENDERED) == ""  # it wrote nothing


# --- the committed record -----------------------------------------------------------------------


def _booleans(value: Any) -> int:
    if isinstance(value, dict):
        return sum(_booleans(v) for v in value.values())
    if isinstance(value, list):
        return sum(_booleans(v) for v in value)
    return int(isinstance(value, bool))


def test_the_record_carries_no_boolean_so_the_registered_boundary_gate_admits_none_for_it(repo: Path) -> None:
    """Rule 19 admits a boolean in a record under docs/ only by a per-record list in the gate.
    This record states digests, paths and commits; what follows from them is derived."""
    assert _booleans(hpc.build_record(repo)) == 0 and _booleans(_committed()) == 0
    sys.path.insert(0, str(_REPO / "scripts"))
    import check_registered_boundaries as gate

    assert hpc.RECORD not in gate.DATED_BOOLEANS


def _committed() -> dict[str, Any]:
    record: dict[str, Any] = json.loads((_REPO / hpc.RECORD).read_text())
    return record


def test_the_committed_record_is_what_this_history_gives() -> None:
    errors, notes = hpc.check_errors(_REPO)
    assert errors == []
    if notes and notes[0].startswith("not regenerated"):
        pytest.skip(notes[0])


def test_the_committed_record_holds_no_upload_and_no_unexplained_difference_in_its_last_retake() -> None:
    record = _committed()
    dry = record["dry_run"]
    assert dry["plans_read"] == len(record["revisions"]) > 1
    assert dry["plans_recording_an_upload"] == [] and dry["plans_taken_with_a_credential"] == []
    assert all(o["errors"] == [] and o["paths_not_the_plans_bytes"] == [] for o in record["build_observations"])
    assert record["transitions"][-1]["space"]["unexplained"] == []
    assert [t["to_plan_commit"] for t in record["transitions"]] == [r["plan_commit"] for r in record["revisions"][1:]]


def test_the_retake_the_tenth_integration_left_uncompared_differs_in_the_space_statistics_alone() -> None:
    """Verifier N8 of wave 10: the old and new plans' Space digests, compared. The pair is named
    by commit, so a later retake of the record does not move what this asks."""
    record = _committed()
    (step,) = [t for t in record["transitions"] if t["to_plan_commit"].startswith("724dab0db410")]
    assert step["from_plan_commit"].startswith("92414c3e5389")
    space = step["targets"]["space"]
    assert [i["path"] for i in space["changed"]] == ["data/stats.json"] and space["added"] == [] and space["removed"] == []
    (entry,) = step["space"]["differences"]
    assert entry["old_sha256"] == entry["old_source_sha256"] != entry["new_sha256"] == entry["new_source_sha256"]
    assert {c["leaf"] for c in entry["leaves_changed"]} == {"repo.n_decisions", "repo.n_tests"}
    assert step["space"]["build_inputs_changed"] == [] and step["space"]["unexplained"] == []
    (pair,) = [p for p in record["rebuilt_pairs"] if p["to_plan_commit"] == step["to_plan_commit"]]
    assert pair["paths_with_other_bytes"] == pair["paths_the_plans_differ_in"] == ["data/stats.json"]
    for name in (pair["old_report"], pair["new_report"]):
        report = json.loads((_REPO / name).read_text())
        assert report["identical"] is True and report["errors"] == []
        assert all(e["built_sha256"] == e["plan_sha256"] for e in report["files"].values())
