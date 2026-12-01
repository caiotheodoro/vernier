"""`scripts/reconcile_worker_branch.py`: commits a worker pushed after its merge (D152).

The rules are exercised on scratch repositories built here, so they run in any checkout. The
committed record is held to its page and to its own invariants offline, and recomputed from
the three commits when this clone has them.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("reconcile_worker_branch", _ROOT / "scripts" / "reconcile_worker_branch.py")
assert _SPEC is not None and _SPEC.loader is not None
rwb = importlib.util.module_from_spec(_SPEC)
sys.modules["reconcile_worker_branch"] = rwb
_SPEC.loader.exec_module(rwb)

SNAP = "docs/AVAILABILITY.json"
PAGE = "docs/AVAILABILITY.md"
STAMP = "paper/generated/provenance.tex"


def _git(repo: Path, *args: str) -> str:
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
        "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "PATH": "/usr/bin:/bin:/usr/local/bin",
        "HOME": str(repo),
    }
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True, env=env).stdout.strip()


def _commit(repo: Path, message: str, files: dict[str, str]) -> str:
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _snap(observed: str, compared: str, n_branches: int, main: str = "aaaa") -> str:
    return json.dumps({"observed_at": observed, "compared_against_commit": compared, "github": {"main": main, "n_branches": n_branches}})


def _stamp(rev: str, claims: int = 18) -> str:
    return f"\\newcommand{{\\vernierGitRev}}{{{rev}}}\n\\newcommand{{\\vernierNClaims}}{{{claims}}}\n"


class Scenario:
    """base -> merged; worker goes on from merged; the integrated line merges `merged` and goes on."""

    def __init__(self, tmp_path: Path) -> None:
        self.repo = tmp_path / "repo"
        self.repo.mkdir()
        _git(self.repo, "init", "-q", "-b", "main")
        _commit(self.repo, "base", {SNAP: _snap("2026-01-01T00:00:00Z", "0" * 40, 1), PAGE: "page 0\n", STAMP: _stamp("0000000"), "src/a.py": "A = 1\n"})
        _git(self.repo, "checkout", "-q", "-b", "worker")
        self.merged = _commit(self.repo, "worker: the work that gets merged", {"src/a.py": "A = 2\n"})

    def worker_commits(self, *steps: tuple[str, dict[str, str]]) -> str:
        _git(self.repo, "checkout", "-q", "worker")
        head = self.merged
        for message, files in steps:
            head = _commit(self.repo, message, files)
        return head

    def integrate(self, *steps: tuple[str, dict[str, str]]) -> str:
        _git(self.repo, "checkout", "-q", "main")
        _git(self.repo, "merge", "-q", "--no-ff", "-m", "merge worker", self.merged)
        head = _git(self.repo, "rev-parse", "HEAD")
        for message, files in steps:
            head = _commit(self.repo, message, files)
        return head

    def observe(self, worker: str, integrated: str) -> dict[str, Any]:
        record: dict[str, Any] = rwb.observe(self.repo, "worker", self.merged, worker, integrated)
        assert rwb.record_invariants(record) == []
        assert json.loads(rwb.dumps(record)) == record
        return record


def _worker_snapshot_and_stamp(s: Scenario) -> tuple[str, str]:
    """The shape found on the fifth-wave branch: a snapshot retake, then a stamp of that commit."""
    snap_commit = s.worker_commits(("snapshots", {SNAP: _snap("2026-01-02T00:00:00Z", s.merged, 2), PAGE: "page worker\n"}))
    head = s.worker_commits(("stamp", {STAMP: _stamp(snap_commit[:12])}))
    return snap_commit, head


def _integrated_retake(s: Scenario, observed: str = "2026-01-03T00:00:00Z", n_branches: int = 3) -> str:
    _git(s.repo, "checkout", "-q", "main")
    _git(s.repo, "merge", "-q", "--no-ff", "-m", "merge worker", s.merged)
    content = _commit(s.repo, "integration content", {"docs/NOTE.md": "note\n"})
    _commit(s.repo, "snapshots retaken", {SNAP: _snap(observed, content, n_branches), PAGE: "page integrated\n"})
    return _commit(s.repo, "stamp", {STAMP: _stamp(content[:12])})


def test_snapshot_and_stamp_regenerated_by_the_integration_are_rejected(tmp_path: Path) -> None:
    s = Scenario(tmp_path)
    snap_commit, worker = _worker_snapshot_and_stamp(s)
    record = s.observe(worker, _integrated_retake(s))
    assert record["verdict"] == rwb.REJECT
    assert record["files_not_superseded"] == []
    assert [c["commit"] for c in record["worker_commits_after_merge"]] == [snap_commit, worker]
    assert not any(c["same_patch_on_integrated_line"] for c in record["worker_commits_after_merge"])
    snap = record["files"][SNAP]
    assert snap["leaves_worker_changed"] == ["/compared_against_commit", "/github/n_branches", "/observed_at"]
    assert snap["leaves_integrated_retook"] == snap["leaves_worker_changed"]
    assert record["files"][STAMP]["worker_stamped"][0]["ancestor_of_integrated"] is False
    assert record["ancestry"]["worker_head_is_ancestor_of_integrated"] is False


def test_a_file_without_a_rule_is_never_rejected(tmp_path: Path) -> None:
    s = Scenario(tmp_path)
    s.worker_commits(("snapshots", {SNAP: _snap("2026-01-02T00:00:00Z", s.merged, 2), PAGE: "page worker\n"}))
    worker = s.worker_commits(("a real change", {"src/a.py": "A = 3\n"}))
    record = s.observe(worker, _integrated_retake(s))
    assert record["verdict"] == rwb.UNRECONCILED
    assert record["files_not_superseded"] == ["src/a.py"]
    assert record["files"]["src/a.py"]["rule"] == "none"


def test_a_snapshot_the_integration_never_retook_is_not_superseded(tmp_path: Path) -> None:
    s = Scenario(tmp_path)
    worker = s.worker_commits(("snapshots", {SNAP: _snap("2026-01-02T00:00:00Z", s.merged, 2), PAGE: "page worker\n"}))
    integrated = s.integrate(("content only", {"docs/NOTE.md": "note\n"}))
    record = s.observe(worker, integrated)
    assert record["verdict"] == rwb.UNRECONCILED
    assert record["files_not_superseded"] == [SNAP, PAGE]
    assert record["files"][SNAP]["leaves_missing_from_integrated"] == record["files"][SNAP]["leaves_worker_changed"]


def test_a_leaf_only_the_worker_observed_is_not_superseded(tmp_path: Path) -> None:
    """The integration retook the snapshot, but a value the worker saw change is back at the old one."""
    s = Scenario(tmp_path)
    worker = s.worker_commits(("snapshots", {SNAP: _snap("2026-01-02T00:00:00Z", s.merged, 2, main="bbbb"), PAGE: "page worker\n"}))
    record = s.observe(worker, _integrated_retake(s))
    assert record["verdict"] == rwb.UNRECONCILED
    assert record["files"][SNAP]["leaves_missing_from_integrated"] == ["/github/main"]
    assert PAGE in record["files_not_superseded"]


def test_an_integrated_snapshot_older_than_the_workers_is_not_superseded(tmp_path: Path) -> None:
    s = Scenario(tmp_path)
    worker = s.worker_commits(("snapshots", {SNAP: _snap("2026-01-05T00:00:00Z", s.merged, 2), PAGE: "page worker\n"}))
    record = s.observe(worker, _integrated_retake(s, observed="2026-01-03T00:00:00Z"))
    assert record["verdict"] == rwb.UNRECONCILED
    assert any("not later" in r for r in record["files"][SNAP]["reasons"])


def test_an_integrated_snapshot_of_another_tree_is_not_superseded(tmp_path: Path) -> None:
    s = Scenario(tmp_path)
    worker = s.worker_commits(("snapshots", {SNAP: _snap("2026-01-02T00:00:00Z", s.merged, 2), PAGE: "page worker\n"}))
    integrated = s.integrate(("snapshot copied from elsewhere", {SNAP: _snap("2026-01-03T00:00:00Z", "f" * 40, 3), PAGE: "page x\n"}))
    record = s.observe(worker, integrated)
    assert record["verdict"] == rwb.UNRECONCILED
    assert any("not a commit of the integrated line" in r for r in record["files"][SNAP]["reasons"])


def test_a_stamp_commit_that_changes_another_line_is_not_superseded(tmp_path: Path) -> None:
    s = Scenario(tmp_path)
    worker = s.worker_commits(("stamp and a count", {STAMP: _stamp(s.merged[:12], claims=19)}))
    record = s.observe(worker, _integrated_retake(s))
    assert record["verdict"] == rwb.UNRECONCILED
    assert record["files"][STAMP]["non_stamp_lines_worker_changed"] == 2


def test_a_stamp_the_integration_did_not_redo_is_not_superseded(tmp_path: Path) -> None:
    s = Scenario(tmp_path)
    snap_commit = s.worker_commits(("empty", {}))
    worker = s.worker_commits(("stamp", {STAMP: _stamp(snap_commit[:12])}))
    integrated = s.integrate(("content only", {"docs/NOTE.md": "note\n"}))
    record = s.observe(worker, integrated)
    assert record["verdict"] == rwb.UNRECONCILED
    assert record["files_not_superseded"] == [STAMP]


def test_a_worker_head_already_integrated_is_a_problem_not_a_rejection(tmp_path: Path) -> None:
    s = Scenario(tmp_path)
    _, worker = _worker_snapshot_and_stamp(s)
    _git(s.repo, "checkout", "-q", "main")
    _git(s.repo, "merge", "-q", "--no-ff", "-m", "merge all of worker", worker)
    record = s.observe(worker, _git(s.repo, "rev-parse", "HEAD"))
    assert record["verdict"] == rwb.UNRECONCILED
    assert record["problems"]


def test_check_recomputes_and_refuses_an_edited_record(tmp_path: Path) -> None:
    s = Scenario(tmp_path)
    _, worker = _worker_snapshot_and_stamp(s)
    integrated = _integrated_retake(s)
    out = s.repo / rwb.RECORDS_DIR / "worker.json"
    assert rwb.main(["observe", "--root", str(s.repo), "--branch", "worker", "--merged", s.merged, "--worker", worker, "--integrated", integrated, "--out", str(out)]) == 0
    assert rwb.main(["check", "--root", str(s.repo), "--require-commits"]) == 0
    record = json.loads(out.read_text(encoding="utf-8"))
    record["files"][SNAP]["leaves_worker_changed"].append("/invented")
    out.write_text(rwb.dumps(record), encoding="utf-8")
    out.with_suffix(".md").write_text(rwb.render(record), encoding="utf-8")
    assert rwb.main(["check", "--root", str(s.repo), "--require-commits"]) == 1


def test_check_says_when_a_clone_lacks_the_commits(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    s = Scenario(tmp_path)
    _, worker = _worker_snapshot_and_stamp(s)
    integrated = _integrated_retake(s)
    record = s.observe(worker, integrated)
    other = tmp_path / "other"
    (other / rwb.RECORDS_DIR).mkdir(parents=True)
    _git(other, "init", "-q", "-b", "main")
    (other / rwb.RECORDS_DIR / "worker.json").write_text(rwb.dumps(record), encoding="utf-8")
    (other / rwb.RECORDS_DIR / "worker.md").write_text(rwb.render(record), encoding="utf-8")
    assert rwb.main(["check", "--root", str(other)]) == 0
    assert "NOT recomputed" in capsys.readouterr().out
    assert rwb.main(["check", "--root", str(other), "--require-commits"]) == 1


def test_invariants_refuse_a_verdict_the_record_does_not_support(tmp_path: Path) -> None:
    s = Scenario(tmp_path)
    worker = s.worker_commits(("a real change", {"src/a.py": "A = 3\n"}))
    record = s.observe(worker, _integrated_retake(s))
    record["verdict"] = rwb.REJECT
    assert any("verdict" in e for e in rwb.record_invariants(record))
    record["files_not_superseded"] = []
    record["files"]["src/a.py"]["superseded"] = True
    record["files"]["src/a.py"]["reasons"] = []
    record["files"]["src/a.py"]["rule"] = "stamp"
    assert any("not this script's rule" in e for e in rwb.record_invariants(record))


# --- the committed records -------------------------------------------------------------------

_RECORDS = rwb.record_paths(_ROOT)


def test_a_record_is_committed() -> None:
    assert _RECORDS, f"no record under {rwb.RECORDS_DIR}/"


@pytest.mark.parametrize("path", _RECORDS, ids=lambda p: p.name)
def test_committed_record_holds_offline(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    record = json.loads(text)
    assert rwb.dumps(record) == text
    assert rwb.record_invariants(record) == []
    assert path.with_suffix(".md").read_text(encoding="utf-8") == rwb.render(record)


@pytest.mark.parametrize("path", _RECORDS, ids=lambda p: p.name)
def test_committed_record_is_what_the_commits_give(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    record = json.loads(text)
    try:
        fresh = rwb.observe(_ROOT, record["branch"], record["merged_commit"], record["worker_head"], record["integrated_commit"])
    except rwb.MissingCommit as exc:
        pytest.skip(f"commit {exc} is not in this clone; fetch {record['branch']} to recompute")
    assert rwb.dumps(fresh) == text


def test_the_fifth_wave_coverage_caveat_branch_is_rejected_on_what_the_verifier_named() -> None:
    record = json.loads((_ROOT / rwb.RECORDS_DIR / "w5-vernier-coverage-caveat-surfaces.json").read_text(encoding="utf-8"))
    assert record["verdict"] == rwb.REJECT
    assert sorted(record["files"]) == [SNAP, PAGE, STAMP]
    assert len(record["worker_commits_after_merge"]) == 2
    # The integrated commit of the record is on this line of history, where the clone can tell.
    probe = subprocess.run(["git", "-C", str(_ROOT), "merge-base", "--is-ancestor", record["integrated_commit"], "HEAD"], capture_output=True)
    if probe.returncode not in (0, 1):
        pytest.skip("no history to compare against")
    assert probe.returncode == 0
