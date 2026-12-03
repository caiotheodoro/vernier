"""D196: what the owner needs beside the publish plan. The dry runs count the connections they
attempt, a snapshot holds the Hub's bytes as the plan saw them, a rollback is the plan's commits
inverted and refuses to restore a retracted figure, and nothing but the two owner commands can
reach a write to the Hub."""

from __future__ import annotations

import copy
import hashlib
import json
import random
import re
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import hf_operator  # noqa: E402
import hf_publish  # noqa: E402
import no_network  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent
_RUNBOOK = _REPO / "docs" / "HF-PUBLISH-RUNBOOK.md"
_OBSERVATIONS = _REPO / "docs" / "observations" / "hf-rollback"

_ECE = json.dumps({"calibration": {"manipulation": {"ece": 0.5}}}).encode()
_NO_ECE = json.dumps({"calibration": {"manipulation": {"status": "retracted_logprob_overwrite", "n": 0}}}).encode()

# The Hub before a publish, and what is staged, per repository: path -> bytes.
_BEFORE: dict[str, dict[str, bytes]] = {
    "dataset": {"README.md": b"old card", "data/rows.jsonl": b"{}\n", "results/gone.json": b"1", ".gitattributes": b"lfs"},
    "model": {"README.md": b"model card", "probe.bin": b"\x00\x01", ".gitattributes": b"lfs"},
    "space": {"index.html": b"<old>", "data/stats.json": _ECE, "assets/old.js": b"old()", ".gitattributes": b"lfs"},
}
_STAGED: dict[str, dict[str, bytes]] = {
    "dataset": {"README.md": b"new card", "data/rows.jsonl": b"{}\n", "results/new.json": b"2"},
    "model": {"README.md": b"model card", "probe.bin": b"\x00\x01"},
    "space": {"index.html": b"<new>", "data/stats.json": _NO_ECE, "assets/new.js": b"new()"},
}
_LFS = {("model", "probe.bin")}
_REVISION = {"dataset": "d" * 40, "model": "e" * 40, "space": "f" * 40}


def _listed(name: str, path: str, data: bytes) -> dict[str, Any]:
    """A file as the Hub's listing gives it: LFS files by SHA-256, the rest by git blob id."""
    lfs = (name, path) in _LFS
    return {
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest() if lfs else None,
        "git_oid": None if lfs else hf_publish.git_blob_oid(data),
    }


def _write(root: Path, files: dict[str, bytes]) -> hf_publish.Tree:
    for path, data in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(data)
    return hf_publish._walk(root) if files else {}


def _world(tmp_path: Path) -> tuple[dict[str, Any], dict[str, hf_publish.Tree]]:
    """A plan and its staged trees, built with the publish script's own functions."""
    trees = {name: _write(tmp_path / "staged" / name, files) for name, files in _STAGED.items()}
    targets: dict[str, Any] = {}
    for target in hf_publish.TARGETS:
        hub = {p: _listed(target.name, p, d) for p, d in sorted(_BEFORE[target.name].items())}
        staged = hf_publish.manifest(trees[target.name])
        targets[target.name] = {
            "repo_id": target.repo_id, "repo_type": target.repo_type, "url": f"https://hub.invalid/{target.name}",
            "hub_revision": _REVISION[target.name], "hub_last_modified": "t", "actions": hf_publish.diff(staged, hub),
            "staged": staged, "hub": hub, "check_errors": [],
        }  # fmt: skip
    targets["space"]["hub_stats"] = {"http_status": 200, "card_digest": "sha256:1", "serves_manipulation_ece": True, "manipulation_ece": 0.5}
    targets["dataset"] |= {"hub_viewer": {"http_status": 503}, "staged_configs": {}}
    plan: dict[str, Any] = {
        "schema": 2, "observed_at": "2000-01-01T00:00:00Z", "built_from_commit": "a" * 40,
        "tracked_files_differ_from_commit": False, "uploaded": False, "credential_present": False,
        "repo_card_digest": "sha256:0", "stale_figure_errors": [], "targets": targets,
        "space_build": {"node": "v0", "npm": "0", "package_lock_sha256": "0" * 64},
    }  # fmt: skip
    plan["commits"] = hf_publish.commit_requests(plan)
    plan["package_digest"] = hf_publish.package_digest(plan)
    return plan, trees


class _FakeHub:
    """Three repositories that serve files by revision and apply commits, like the Hub's API
    as the two scripts use it. A commit whose parent is not the head is refused."""

    def __init__(self, fail_on: str | None = None) -> None:
        self.files = copy.deepcopy(_BEFORE)
        self.head = dict(_REVISION)
        self.history = {name: {self.head[name]: dict(self.files[name])} for name in self.files}
        self.commits: list[dict[str, Any]] = []
        self.gets: list[str] = []
        self.fail_on = fail_on

    def listing(self, name: str) -> dict[str, dict[str, Any]]:
        return {p: _listed(name, p, d) for p, d in sorted(self.files[name].items())}

    def observe_remote(self, target: hf_publish.Target) -> dict[str, Any]:
        self.gets.append(f"observe {target.name}")
        return {"url": f"https://hub.invalid/{target.name}", "revision": self.head[target.name], "last_modified": "t", "files": self.listing(target.name)}

    def get_bytes(self, url: str, timeout: float = 120.0) -> tuple[int, bytes]:
        self.gets.append(url)
        name, _, rest = url.removeprefix("https://hub.invalid/").partition("/resolve/")
        revision, _, path = rest.partition("/")
        data = self.history[name].get(revision, {}).get(path)
        return (200, data) if data is not None else (404, b"")

    def get_json(self, url: str, timeout: float = 60.0) -> tuple[int, Any]:
        self.gets.append(url)
        return 404, None  # no commit listing: the history probe records the status and goes on

    def create_commit(self, **kwargs: Any) -> None:
        name = kwargs["repo_type"]
        if name == self.fail_on or kwargs["parent_commit"] != self.head[name]:
            raise RuntimeError(f"412: {name} refused")
        for op in kwargs["operations"]:
            if hasattr(op, "path_or_fileobj"):
                self.files[name][op.path_in_repo] = Path(op.path_or_fileobj).read_bytes()
            else:
                del self.files[name][op.path_in_repo]
        self.head[name] = hashlib.sha1(repr(sorted(self.files[name].items())).encode(), usedforsecurity=False).hexdigest()
        self.history[name][self.head[name]] = dict(self.files[name])
        self.commits.append(kwargs)


def _snapshot(monkeypatch: pytest.MonkeyPatch, hub: _FakeHub, plan: dict[str, Any], out: Path) -> dict[str, Any]:
    monkeypatch.setattr(hf_operator, "_get_bytes", hub.get_bytes)
    monkeypatch.setattr(hf_publish, "_get_json", hub.get_json)
    monkeypatch.setattr(hf_publish, "_credential", lambda: None)
    record, errors = hf_operator.take_snapshot(plan, out)
    assert errors == []
    return record


def _without_kept(files: dict[str, bytes]) -> dict[str, bytes]:
    return {p: d for p, d in files.items() if p not in hf_publish.KEPT_REMOTE}


# --- no connection inside a dry run ----------------------------------------------------------


def test_inside_the_guard_every_connection_is_refused_and_counted_and_afterwards_none_is() -> None:
    before = (socket.getaddrinfo, socket.create_connection, socket.socket.connect, socket.socket.connect_ex)
    with no_network.refused() as attempts:
        with pytest.raises(urllib.error.URLError):
            urllib.request.urlopen("https://huggingface.co/api/models/x", timeout=2)
        with pytest.raises(no_network.NetworkRefused):
            socket.socket().connect(("127.0.0.1", 9))
        with pytest.raises(no_network.NetworkRefused):
            socket.getaddrinfo("huggingface.co", 443)
        try:
            import httpx
        except ImportError:
            expected = 3
        else:  # the transport under huggingface_hub
            with pytest.raises(httpx.TransportError):
                httpx.get("https://huggingface.co/api/models/x", timeout=2)
            expected = 4
        assert attempts.count == expected
    assert attempts.seen[0] == "socket.create_connection ('huggingface.co', 443)"
    assert before == (socket.getaddrinfo, socket.create_connection, socket.socket.connect, socket.socket.connect_ex)


def test_the_upload_dry_runs_request_count_is_measured(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def reaches_out(package: Path, work: Path) -> tuple[dict[str, Any], list[str]]:
        try:
            urllib.request.urlopen("https://huggingface.co/api/models/x", timeout=2)
        except urllib.error.URLError:
            pass  # a library that swallows the failure is still counted
        return {"schema": 1, "package": str(package), "requests_made": 0, "commits": []}, []

    monkeypatch.setattr(hf_publish, "_dry_run_upload", reaches_out)
    record, errors = hf_publish.dry_run_upload(tmp_path, tmp_path)
    assert record["requests_made"] == 1
    assert errors == ["the dry run reached for the network: socket.create_connection ('huggingface.co', 443)"]


# --- the snapshot ----------------------------------------------------------------------------


def test_a_snapshot_holds_the_hubs_files_as_the_plan_listed_them(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    plan, _ = _world(tmp_path)
    hub, out = _FakeHub(), tmp_path / "rollback"
    record = _snapshot(monkeypatch, hub, plan, out)
    for name, files in _BEFORE.items():
        assert {p: f.read_bytes() for p, f in hf_operator.snapshot_trees(out)[name].items()} == files
        assert record["targets"][name]["revision"] == _REVISION[name]
    assert record["targets"]["space"]["carries_manipulation_ece"] is True
    assert record["targets"]["model"]["carries_manipulation_ece"] is None
    assert record["credential_present"] is False and hub.commits == []
    assert hf_operator.snapshot_errors(out) == [] and hf_operator.snapshot_plan_errors(out, plan) == []
    # every file was asked for at the revision the plan observed, and nothing was written to the Hub
    assert all(f"/resolve/{_REVISION[u.split('/')[3]]}/" in u for u in hub.gets if "/resolve/" in u)


def test_a_file_the_hub_no_longer_serves_as_listed_is_not_kept(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    plan, _ = _world(tmp_path)
    hub, out = _FakeHub(), tmp_path / "rollback"
    hub.history["space"][_REVISION["space"]]["index.html"] = b"<other>"
    del hub.history["dataset"][_REVISION["dataset"]]["README.md"]
    monkeypatch.setattr(hf_operator, "_get_bytes", hub.get_bytes)
    monkeypatch.setattr(hf_publish, "_get_json", hub.get_json)
    _, errors = hf_operator.take_snapshot(plan, out)
    assert errors == [
        "dataset README.md: HTTP 404 at revision dddddddddddd",
        "space index.html: the bytes served are not the file the plan's listing names",
    ]
    assert not (out / "space" / "index.html").exists()
    assert hf_operator.snapshot_errors(out)[0].startswith("snapshot: taken with errors: dataset README.md")
    assert hf_operator.main(["--verify-snapshot", str(out)]) == 1


def test_a_snapshot_that_was_touched_or_is_of_another_revision_does_not_verify(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    plan, _ = _world(tmp_path)
    out = tmp_path / "rollback"
    _snapshot(monkeypatch, _FakeHub(), plan, out)
    (out / "notes.txt").write_text("x")
    (out / "space" / "index.html").write_bytes(b"<edited>")
    (out / "dataset" / "extra.json").write_text("{}")
    (out / "model" / "probe.bin").unlink()
    assert hf_operator.snapshot_errors(out) == [
        "snapshot: `notes.txt` is in the directory and the record does not account for it",
        "snapshot: dataset/extra.json is in the directory and not in the record",
        "snapshot: model/probe.bin is in the record and not in the directory",
        "snapshot: space/index.html does not have the bytes the record names",
    ]
    moved = copy.deepcopy(plan)
    moved["targets"]["space"]["hub_revision"] = "9" * 40
    del moved["targets"]["dataset"]["hub"]["results/gone.json"]
    assert hf_operator.snapshot_plan_errors(out, moved) == [
        "snapshot: dataset does not hold exactly the files the plan lists for the Hub",
        "snapshot: space is of revision ffffffffffff; the plan observed 999999999999",
    ]
    assert hf_operator.snapshot_errors(tmp_path / "absent")[0].endswith("(take one with `make hf-rollback-snapshot`)")


# --- the rollback, dry -----------------------------------------------------------------------


@pytest.mark.parametrize("library", ["huggingface_hub", "absent"])
def test_a_dry_rollback_is_the_plans_commits_inverted_and_asks_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, library: str
) -> None:
    plan, _ = _world(tmp_path)
    out = tmp_path / "rollback"
    _snapshot(monkeypatch, _FakeHub(), plan, out)
    if library == "absent":
        monkeypatch.setitem(sys.modules, "huggingface_hub", None)
    else:
        pytest.importorskip("huggingface_hub")
    monkeypatch.setattr(hf_operator, "_get_bytes", lambda *a, **k: pytest.fail("a dry rollback fetched a file"))
    monkeypatch.setattr(hf_publish, "_get_json", lambda *a, **k: pytest.fail("a dry rollback asked the Hub"))
    record, errors = hf_operator.dry_run_rollback(out, plan)
    assert errors == [] and record["requests_made"] == 0
    assert record["operations_from"].startswith("huggingface_hub " if library == "huggingface_hub" else "scripts/hf_publish.py")
    assert record["targets_committed"] == [c["target"] for c in plan["commits"]] == ["dataset", "space"]
    assert record["snapshot_record_sha256"] == hf_operator.sha256_file(out / hf_operator.RECORD)
    for commit in record["commits"]:
        actions = plan["targets"][commit["repo_type"]]["actions"]
        written = {op["path"]: (op["size"], op["sha256"]) for op in commit["operations"] if op["op"] == "add"}
        deleted = sorted(op["path"] for op in commit["operations"] if op["op"] == "delete")
        before = _BEFORE[commit["repo_type"]]
        assert written == {p: (len(before[p]), hashlib.sha256(before[p]).hexdigest()) for p in actions["update"] + actions["delete"]}
        assert deleted == sorted(actions["add"])
        assert commit["parent_commit"] is None  # the commit a publish would create does not exist yet
        assert ".gitattributes" not in written and ".gitattributes" not in deleted
    assert record["would_restore_retracted_figure"] == [
        "rollback: restores space data/stats.json, which carries the manipulation ECE D097 retracted"
        " (pass --restore-retracted-figure to do it anyway)"
    ]


def test_a_dry_rollback_refuses_a_snapshot_that_is_not_the_plans(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    plan, _ = _world(tmp_path)
    out = tmp_path / "rollback"
    _snapshot(monkeypatch, _FakeHub(), plan, out)
    moved = copy.deepcopy(plan)
    moved["targets"]["dataset"]["hub_revision"] = "9" * 40
    record, errors = hf_operator.dry_run_rollback(out, moved)
    assert record["commits"] == [] and errors == ["snapshot: dataset is of revision dddddddddddd; the plan observed 999999999999"]
    (out / "space" / "index.html").write_bytes(b"<edited>")
    record, errors = hf_operator.dry_run_rollback(out, plan)
    assert record["commits"] == [] and errors == ["snapshot: space/index.html does not have the bytes the record names"]
    report = tmp_path / "reports" / "dry.json"
    monkeypatch.setattr(hf_publish, "PLAN_PATH", tmp_path / "plan.json")
    hf_publish.PLAN_PATH.write_text(hf_publish.plan_text(plan))
    assert hf_operator.main(["--dry-run-rollback", str(out), "--report", str(report)]) == 1
    assert json.loads(report.read_text())["errors"] == errors


# --- a publish and its rollback, against a Hub that applies commits ---------------------------


def test_a_publish_then_a_rollback_leaves_the_hub_as_the_snapshot_found_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    plan, trees = _world(tmp_path)
    hub, out = _FakeHub(), tmp_path / "rollback"
    _snapshot(monkeypatch, hub, plan, out)
    digest = hf_operator.sha256_file(out / hf_operator.RECORD)
    monkeypatch.setattr(hf_publish, "observe_remote", hub.observe_remote)

    assert hf_publish.upload(plan, trees, hub, hf_publish._PlainOperations) == ["dataset", "space"]
    for name in _STAGED:
        assert _without_kept(hub.files[name]) == _STAGED[name]
    published = dict(hub.head)

    # the wrong record, then the retracted figure: each refused before any commit
    sent = len(hub.commits)
    report, errors = hf_operator.rollback(out, "0" * 64, ["dataset", "model", "space"], False, hub, hf_publish._PlainOperations)
    assert errors == ["snapshot: HF-ROLLBACK-SNAPSHOT.json is not the record whose SHA-256 was given"]
    report, errors = hf_operator.rollback(out, digest, ["dataset", "model", "space"], False, hub, hf_publish._PlainOperations)
    assert len(errors) == 1 and "restores space data/stats.json" in errors[0]
    assert report["rolled_back"] == [] and len(hub.commits) == sent

    # one repository alone, which restores no retracted figure
    report, errors = hf_operator.rollback(out, digest, ["dataset"], False, hub, hf_publish._PlainOperations)
    assert errors == [] and report == {"snapshot": str(out), "rolled_back": ["dataset"], "left_to_change": {}}
    assert hub.files["dataset"] == _BEFORE["dataset"] and _without_kept(hub.files["space"]) == _STAGED["space"]
    assert hub.commits[-1]["parent_commit"] == published["dataset"]  # the revision observed, not the snapshot's

    # the rest, said in so many words
    report, errors = hf_operator.rollback(out, digest, ["dataset", "model", "space"], True, hub, hf_publish._PlainOperations)
    assert errors == [] and report["rolled_back"] == ["space"] and report["left_to_change"] == {}
    assert hub.files == _BEFORE
    # a rollback is a further commit: what was published is still served at the revision that held it
    assert _without_kept(hub.history["space"][published["space"]]) == _STAGED["space"]
    # and with the Hub back at the snapshot there is nothing more to send
    report, errors = hf_operator.rollback(out, digest, ["dataset", "model", "space"], True, hub, hf_publish._PlainOperations)
    assert errors == [] and report["rolled_back"] == []


def test_a_publish_refused_at_the_second_repository_leaves_the_first_published(tmp_path: Path) -> None:
    """The commits are not one transaction: the runbook says so, and says what to do next."""
    plan, trees = _world(tmp_path)
    hub = _FakeHub(fail_on="space")
    with pytest.raises(RuntimeError, match="412: space refused"):
        hf_publish.upload(plan, trees, hub, hf_publish._PlainOperations)
    assert _without_kept(hub.files["dataset"]) == _STAGED["dataset"] and hub.files["space"] == _BEFORE["space"]
    # what a retaken plan would then list: the Space alone
    left = {name: hf_publish.diff(plan["targets"][name]["staged"], hub.listing(name)) for name in _STAGED}
    assert [name for name, a in left.items() if a["add"] or a["update"] or a["delete"]] == ["space"]


def test_a_publish_whose_parent_moved_sends_nothing_to_that_repository(tmp_path: Path) -> None:
    plan, trees = _world(tmp_path)
    hub = _FakeHub()
    hub.head["dataset"] = "1" * 40  # someone committed after the plan observed the Hub
    with pytest.raises(RuntimeError, match="412: dataset refused"):
        hf_publish.upload(plan, trees, hub, hf_publish._PlainOperations)
    assert hub.commits == [] and hub.files == _BEFORE


def test_the_rollback_command_stops_before_reading_anything_without_a_token_or_the_records_digest(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HUGGING_FACE_HUB_TOKEN", raising=False)
    monkeypatch.setattr(hf_operator, "rollback", lambda *a, **k: pytest.fail("a rollback ran"))
    monkeypatch.setattr(hf_publish, "observe_remote", lambda t: pytest.fail("the Hub was asked"))
    assert hf_operator.main(["--rollback", str(tmp_path)]) == 2
    assert "needs HF_TOKEN; nothing was read or uploaded" in capsys.readouterr().err
    monkeypatch.setenv("HF_TOKEN", "not-a-credential")
    assert hf_operator.main(["--rollback", str(tmp_path)]) == 2
    assert "needs --expect-record-sha256; nothing was read or uploaded" in capsys.readouterr().err


# --- the sheet and the preflight -------------------------------------------------------------


def test_the_sheet_is_a_function_of_the_plan_and_says_what_becomes_public(tmp_path: Path) -> None:
    plan, _ = _world(tmp_path)
    text = hf_operator.sheet(plan)

    def shuffled(value: Any, rng: random.Random) -> Any:
        if isinstance(value, dict):
            keys = list(value)
            rng.shuffle(keys)
            return {key: shuffled(value[key], rng) for key in keys}
        return [shuffled(v, rng) for v in value] if isinstance(value, list) else value

    assert hf_operator.sheet(shuffled(plan, random.Random(3))) == text
    assert plan["package_digest"] in text
    for commit in plan["commits"]:
        assert f"parent `{commit['parent_commit']}`" in text
    seen = hf_operator.visibility(plan)
    assert [f["path"] for f in seen["dataset"]["published_for_the_first_time"]] == ["results/new.json"]
    assert [f["path"] for f in seen["dataset"]["removed_from_the_head"]] == ["results/gone.json"]
    assert seen["space"]["replaced_on_the_head"][1]["stays_readable_at"] == f"https://hub.invalid/space/resolve/{'f' * 40}/index.html"
    assert seen["model"]["changes"] is False and "### model: `caiotheodoro/vernier-rung1-probe`\n\nNothing changes; no commit is sent." in text
    assert f"<https://hub.invalid/space/resolve/{'f' * 40}/data/stats.json>" in text
    assert "`--restore-retracted-figure`" in text and "It applies to the Space here" in text
    # the only lines that carry a credential are the upload and the rollback
    assert [line.strip().split(" ", 1)[1][:41] for line in text.splitlines() if "HF_TOKEN=" in line] == [
        "make hf-publish-package",
        "python3 scripts/hf_operator.py --rollback",
    ]


def test_the_sheet_of_the_committed_plan_names_its_digest_and_every_file_it_adds() -> None:
    plan = json.loads(hf_publish.PLAN_PATH.read_text())
    text = hf_operator.sheet(plan)
    assert f"the package digest it prints must be `{plan['package_digest']}`" in text
    for entry in plan["targets"].values():
        assert f"`{entry['hub_revision']}`" in text
        for path in entry["actions"]["add"] + entry["actions"]["update"] + entry["actions"]["delete"]:
            assert f"`{path}`" in text


def test_the_preflight_names_each_link_and_is_ready_only_when_all_hold(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    plan, trees = _world(tmp_path)
    monkeypatch.setattr(hf_publish, "PLAN_PATH", tmp_path / "plan.json")
    monkeypatch.setattr(hf_operator, "CONTINUITY_PATH", tmp_path / "continuity.json")
    monkeypatch.setattr(hf_operator, "DRY_RUN_REPORTS", tmp_path / "none")
    monkeypatch.setattr(hf_publish, "check", lambda: [])
    for name in ("check_dataset", "check_model", "check_space"):
        monkeypatch.setattr(hf_publish, name, lambda tree, root=None: [])
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HUGGING_FACE_HUB_TOKEN", raising=False)
    hf_publish.PLAN_PATH.write_text(hf_publish.plan_text(plan))
    hf_operator.CONTINUITY_PATH.write_text(json.dumps({"through": {"package_digest": plan["package_digest"], "built_from_commit": "a" * 40}}))
    package, snapshot = tmp_path / "package", tmp_path / "rollback"

    def standing() -> tuple[str, list[str]]:
        with no_network.refused() as attempts:
            result = hf_operator.preflight(package, snapshot)
        assert attempts.count == 0 and result["hub_observed"] is False
        return result["standing"], result["failing"]

    assert standing() == ("NOT READY", ["package", "snapshot"])
    hf_publish.write_package(plan, trees, package)
    _snapshot(monkeypatch, _FakeHub(), plan, snapshot)
    assert standing() == ("READY FOR THE OWNER", [])
    assert hf_operator.main(["--preflight", "--package", str(package), "--snapshot-dir", str(snapshot)]) == 0

    (package / "space" / "index.html").write_bytes(b"<edited>")
    assert standing() == ("NOT READY", ["package"])
    hf_publish.write_package(plan, trees, package)
    (snapshot / "space" / "index.html").write_bytes(b"<edited>")
    assert standing() == ("NOT READY", ["snapshot"])
    (snapshot / "space" / "index.html").write_bytes(_BEFORE["space"]["index.html"])
    hf_operator.CONTINUITY_PATH.write_text(json.dumps({"through": {"package_digest": "sha256:0", "built_from_commit": "b" * 40}}))
    assert standing() == ("NOT READY", ["continuity"])
    monkeypatch.setattr(hf_publish, "check", lambda: ["the plan no longer describes the tree"])
    assert standing() == ("NOT READY", ["plan.tree", "continuity"])
    assert hf_operator.main(["--preflight", "--package", str(package), "--snapshot-dir", str(snapshot)]) == 2
    uploaded = {**plan, "uploaded": True}
    hf_publish.PLAN_PATH.write_text(hf_publish.plan_text(uploaded))
    assert "plan.flags" in standing()[1]


# --- the committed observations --------------------------------------------------------------


def test_the_committed_snapshot_record_and_rollback_dry_run_are_whole_and_sent_nothing() -> None:
    """Dated observations, like D145's: each names the plan it was taken on and is not held to a later one."""
    snapshots = sorted(_OBSERVATIONS.glob("snapshot-*.json"))
    dry_runs = sorted(_OBSERVATIONS.glob("rollback-dry-run-*.json"))
    assert snapshots and dry_runs
    digests = set()
    for path in snapshots:
        record = json.loads(path.read_text())
        digests.add(hashlib.sha256(path.read_bytes()).hexdigest())
        assert record["errors"] == [] and record["credential_present"] is False
        assert path.name == f"snapshot-{record['plan_built_from_commit'][:12]}.json"
        for entry in record["targets"].values():
            assert entry["bytes"] == sum(f["size"] for f in entry["files"].values())
            read = entry["history"]["earlier_revision_file_read"]
            assert entry["history"]["earlier_revision"] != entry["revision"]
            assert read["http_status"] == 200 and read["is_the_file_listed"] is True
    for path in dry_runs:
        report = json.loads(path.read_text())
        assert report["errors"] == [] and report["requests_made"] == 0 and report["credential_present"] is False
        assert report["snapshot_record_sha256"] in digests
        assert all(commit["parent_commit"] is None for commit in report["commits"])
        assert "/home/" not in path.read_text()


# --- the runbook, and what can reach a write --------------------------------------------------


def _make_targets() -> set[str]:
    return set(re.findall(r"^([a-z0-9][a-z0-9-]*):", (_REPO / "Makefile").read_text(), re.MULTILINE))


def test_the_runbook_names_only_commands_that_exist_and_carries_no_value_of_a_plan() -> None:
    text = _RUNBOOK.read_text()
    named = set(re.findall(r"\bmake ([a-z][a-z0-9-]+)", text))
    assert named and named <= _make_targets()
    flags = set(re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]+)", text))
    known = (_REPO / "scripts" / "hf_operator.py").read_text() + (_REPO / "scripts" / "hf_publish.py").read_text()
    assert flags and all(f'"{flag}"' in known or f"{flag}`" in known or f'= "{flag}"' in known for flag in flags)
    assert not re.search(r"\b[0-9a-f]{12,}\b", text) and not re.search(r"\d{4}-\d{2}-\d{2}", text)
    # every step of the sheet's procedure is in the runbook
    for command in ("hf-ready", "hf-rollback-snapshot", "hf-rollback-dry-run", "hf-operator-preflight", "hf-operator-sheet", "hf-publish-package"):
        assert f"make {command}" in text


def test_no_make_target_but_the_two_owner_ones_reaches_an_upload_and_none_reaches_a_rollback() -> None:
    makefile = (_REPO / "Makefile").read_text()
    recipes = {m.group(1): m.group(2) for m in re.finditer(r"^([a-z0-9][a-z0-9-]*):[^\n]*\n((?:\t[^\n]*\n)*)", makefile, re.MULTILINE)}
    uploading = sorted(name for name, recipe in recipes.items() if re.search(r"--upload\b", recipe))
    assert uploading == ["hf-publish", "hf-publish-package"]
    assert not any(re.search(r"hf_operator\.py[^\n]*--rollback\b", recipe) for recipe in recipes.values())
    # nothing depends on them, `validate` included
    for name in uploading:
        assert not re.search(rf"^[a-z0-9-]+:[^#\n]*(?<![\w-]){name}(?![\w-])", makefile, re.MULTILINE)
        assert not any(re.search(rf"\$\(MAKE\)[^\n]*(?<![\w-]){name}(?![\w-])", recipe) for recipe in recipes.values())
    for name in ("hf-operator-sheet", "hf-operator-preflight", "hf-rollback-snapshot", "hf-rollback-verify", "hf-rollback-dry-run"):
        recipe = subprocess.run(["make", "-n", name], cwd=_REPO, capture_output=True, text=True, check=True).stdout
        assert "hf_operator.py" in recipe and "--upload" not in recipe and "HF_TOKEN" not in recipe


def test_ci_holds_no_hub_credential_and_runs_no_upload() -> None:
    workflows = sorted((_REPO / ".github" / "workflows").glob("*.y*ml"))
    assert workflows
    for path in workflows:
        text = path.read_text()
        for needle in ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "--upload", "hf_operator.py", "make hf-publish"):
            assert needle not in text, f"{path.name}: {needle}"


_HUB_WRITES = (
    "create_commit", "upload_file", "upload_folder", "upload_large_folder", "delete_file", "delete_folder",
    "delete_repo", "create_repo", "move_repo", "update_repo_settings", "update_repo_visibility", "super_squash_history",
    "create_branch", "delete_branch", "create_tag", "delete_tag", "push_to_hub",
)  # fmt: skip


def test_only_the_publish_and_the_rollback_can_write_to_the_hub() -> None:
    """Every call of a Hub method that writes, anywhere a program of this repository lives."""
    calls: dict[str, set[str]] = {}
    pattern = re.compile(r"\.(" + "|".join(_HUB_WRITES) + r")\(")
    tracked = subprocess.run(["git", "ls-files", "scripts", "src", "cloud", "space/src"], cwd=_REPO, capture_output=True, text=True, check=True).stdout.split()
    for name in tracked:
        if name.endswith((".py", ".sh", ".ts", ".tsx")) and (_REPO / name).is_file():
            for found in pattern.findall((_REPO / name).read_text(errors="replace")):
                calls.setdefault(name, set()).add(found)
    assert calls == {"scripts/hf_publish.py": {"create_commit"}, "scripts/hf_operator.py": {"create_commit"}}
    # and each builds its client in one place, after the credential was found present
    for name, guard in (("scripts/hf_publish.py", "if args.upload and token is None:"), ("scripts/hf_operator.py", "if token is None:")):
        source = (_REPO / name).read_text()
        assert source.count("HfApi(token=token)") == 1 and source.index(guard) < source.index("HfApi(token=token)")
