"""A retake of the CI run record carries the previous record forward, or is refused (D223).

Writing `docs/CI-RUNS.json` replaces the committed record whole. The fourteenth integration's
first phase-10 retake passed two branches in `ALSO`, so the record named three branches and
dropped the rest — the held run 46605091535 among them, caught after the fact by
`scripts/ci_held_owner_packet.py --check` and not by the tool that wrote the record. What is
held here:

- every branch the committed record names is carried forward, whether or not it was asked
  for; `--drop-branch` removes one deliberately;
- the runs per branch never go below what the committed record had;
- a run committed evidence is filed under — a run held under `docs/observations/ci-runs-held/`
  among them — must still be listed, on the same commit, or the write is refused with nothing
  written;
- the close's own judgement of a retake counts the held directories among the evidence.

No test contacts the network: `observe` is replaced, or the API is stood in for per URL.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import ci_record_close as crc  # noqa: E402
import observe_ci_runs as ocr  # noqa: E402

SHA = "a" * 40


def _run(run_id: int, sha: str = SHA) -> dict[str, Any]:
    """A run in the shape the branch tables carry, enough for the rendering."""
    return {
        "id": run_id, "url": f"https://example.invalid/runs/{run_id}", "event": "push", "head_sha": sha,
        "status": "completed", "conclusion": "success", "attempt": 1, "pull_requests": 0,
        "created_at": f"2026-01-01T00:{run_id % 60:02d}:00Z", "jobs": [],
    }  # fmt: skip


def _record(branches: dict[str, list[dict[str, Any]]], runs_per_branch: int | None = None) -> dict[str, Any]:
    """A snapshot in the shape `observe` writes, without the network detail."""
    snapshot: dict[str, Any] = {
        "schema": "vernier.ci_runs/1",
        "observed_at": "2026-01-01T00:00:00Z",
        "repository": ocr.REPO,
        "workflow": f".github/workflows/{ocr.WORKFLOW_FILE}",
        "branches": {name: {"http_status": 200, "total_runs": len(runs), "runs": runs} for name, runs in sorted(branches.items())},
    }
    if runs_per_branch is not None:
        snapshot["runs_per_branch"] = runs_per_branch
    return snapshot


# --- the plan, pure ---------------------------------------------------------------------------


def test_every_branch_the_record_names_is_carried_forward() -> None:
    previous = _record({"hillclimb/a": [], "hillclimb/b": [], "main": []})
    branches, carried, _ = ocr.retake_plan(previous, ["hillclimb/c"], [], 5)
    assert branches == ["hillclimb/a", "hillclimb/b", "hillclimb/c", "main"]
    assert carried == ["hillclimb/a", "hillclimb/b", "main"]


def test_a_branch_asked_for_is_not_listed_as_carried() -> None:
    previous = _record({"hillclimb/a": [], "main": []})
    branches, carried, _ = ocr.retake_plan(previous, ["main"], [], 5)
    assert branches == ["hillclimb/a", "main"]
    assert carried == ["hillclimb/a"]


def test_drop_branch_removes_a_branch_deliberately() -> None:
    previous = _record({"hillclimb/a": [], "hillclimb/b": []})
    branches, carried, _ = ocr.retake_plan(previous, [], ["hillclimb/b"], 5)
    assert branches == ["hillclimb/a"]
    assert carried == ["hillclimb/a"]


def test_without_a_committed_record_nothing_is_carried() -> None:
    branches, carried, runs = ocr.retake_plan(None, ["hillclimb/a"], [], 5)
    assert (branches, carried, runs) == (["hillclimb/a"], [], 5)


def test_the_runs_per_branch_never_go_below_what_the_record_had() -> None:
    previous = _record({"hillclimb/a": []}, runs_per_branch=10)
    assert ocr.retake_plan(previous, [], [], 5)[2] == 10
    assert ocr.retake_plan(previous, [], [], 20)[2] == 20
    # A record without the key was taken with the default and does not ratchet.
    assert ocr.retake_plan(_record({"hillclimb/a": []}), [], [], 5)[2] == 5


# --- the evidence guard, pure -------------------------------------------------------------------


def _tree_with_evidence(tmp_path: Path, *runs: tuple[str, str]) -> Path:
    """A tree with evidence directories: (directory under docs/observations, run id)."""
    for rel, run_id in runs:
        (tmp_path / rel / run_id).mkdir(parents=True)
    return tmp_path


def test_a_dropped_run_with_committed_evidence_is_a_reason(tmp_path: Path) -> None:
    _tree_with_evidence(tmp_path, ("docs/observations/ci-runs", "100"))
    before = _record({"hillclimb/a": [_run(100)]})
    after = _record({"hillclimb/a": []})
    reasons = ocr.dropped_evidence_reasons(tmp_path, before, after)
    assert len(reasons) == 1 and "no longer lists run 100" in reasons[0] and "docs/observations/ci-runs/100" in reasons[0]


def _make_tmp() -> str:
    import tempfile

    return tempfile.mkdtemp()


def test_a_held_run_dropped_from_the_record_is_a_reason() -> None:
    """The fourteenth integration's phase-10 failure, as a control: the branch the held run
    46605091535 was for is not carried, and the write is refused for the held directory."""
    tmp = Path(_make_tmp())
    _tree_with_evidence(tmp, ("docs/observations/ci-runs-held", "46605091535"))
    before = _record({"hillclimb/held-branch": [_run(46605091535)], "main": [_run(1)]})
    after = _record({"main": [_run(1)]})
    reasons = ocr.dropped_evidence_reasons(tmp, before, after)
    assert any("no longer lists run 46605091535" in r and "ci-runs-held" in r for r in reasons)


def test_a_run_still_listed_on_the_same_commit_is_not_a_reason() -> None:
    tmp = Path(_make_tmp())
    _tree_with_evidence(tmp, ("docs/observations/ci-runs", "100"), ("docs/observations/ci-runs-held", "200"))
    before = _record({"hillclimb/a": [_run(100), _run(200)]})
    after = _record({"hillclimb/a": [_run(100), _run(200), _run(300)]})
    assert ocr.dropped_evidence_reasons(tmp, before, after) == []


def test_a_run_listed_on_another_commit_is_a_reason() -> None:
    tmp = Path(_make_tmp())
    _tree_with_evidence(tmp, ("docs/observations/ci-runs", "100"))
    before = _record({"hillclimb/a": [_run(100, SHA)]})
    after = _record({"hillclimb/a": [_run(100, "b" * 40)]})
    reasons = ocr.dropped_evidence_reasons(tmp, before, after)
    assert len(reasons) == 1 and "committed record had it on" in reasons[0] and "bbbbbbbbbbbb" in reasons[0]


def test_a_run_without_committed_evidence_drops_without_a_reason() -> None:
    tmp = Path(_make_tmp())
    before = _record({"hillclimb/a": [_run(100)]})
    after = _record({"hillclimb/a": []})
    assert ocr.dropped_evidence_reasons(tmp, before, after) == []


def test_a_run_listed_only_in_a_heads_table_still_counts() -> None:
    tmp = Path(_make_tmp())
    _tree_with_evidence(tmp, ("docs/observations/ci-logs", "100"))
    before = _record({"hillclimb/a": [_run(100)]})
    after = _record({"hillclimb/a": []})
    after["remote_heads"] = {"http_status": 200, "heads": [{"branch": "hillclimb/a", "head_sha": SHA, "runs_for_head": [_run(100)]}]}
    assert ocr.dropped_evidence_reasons(tmp, before, after) == []


# --- the close counts the held directories among the evidence (D223) ----------------------------


def test_the_close_counts_a_held_run_as_evidence(tmp_path: Path) -> None:
    _tree_with_evidence(tmp_path, ("docs/observations/ci-runs-held", "46605091535"))
    assert crc.runs_filed(tmp_path) == {"46605091535": "docs/observations/ci-runs-held/46605091535"}
    before = _record({"hillclimb/held-branch": [_run(46605091535)]})
    after = _record({"main": []})
    assert any("no longer lists run 46605091535" in r for r in crc.dropped_run_reasons(tmp_path, before, after))


# --- the write path, end to end with the network stood in for ------------------------------------


def _write_committed(tmp_path: Path, snapshot: dict[str, Any]) -> tuple[Path, Path]:
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    snap = docs / "CI-RUNS.json"
    snap.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n")
    return snap, docs / "CI-RUNS.md"


def _install(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, answers: dict[str, list[dict[str, Any]]]) -> tuple[Path, Path, list[list[str]]]:
    """Point the two output files at `tmp_path` and make `observe` answer `answers` per branch,
    recording the branches and the limit each call was made with."""
    snap, rendered = _write_committed(tmp_path, _record({"hillclimb/old": [_run(1)], "main": [_run(2)]}, runs_per_branch=7))
    calls: list[list[str]] = []

    def fake(branches: list[str], *, all_branches: bool = False, contained_in: Any = None, runs: int = 5) -> dict[str, Any]:
        calls.append([*branches, f"runs={runs}"])
        return _record({name: answers.get(name, []) for name in branches})

    monkeypatch.setattr(ocr, "SNAPSHOT_PATH", snap)
    monkeypatch.setattr(ocr, "RENDERED_PATH", rendered)
    monkeypatch.setattr(ocr, "observe", fake)
    return snap, rendered, calls


def test_a_write_carries_the_committed_records_branches(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    snap, _, calls = _install(monkeypatch, tmp_path, {"hillclimb/old": [_run(1)], "main": [_run(2)], "hillclimb/new": [_run(3)]})
    assert ocr.main(["--branch", "hillclimb/new"]) == 0
    assert calls == [["hillclimb/new", "hillclimb/old", "main", "runs=7"]]
    written = json.loads(snap.read_text())
    assert sorted(written["branches"]) == ["hillclimb/new", "hillclimb/old", "main"]
    # Ratcheted to 7 (`runs=7` in the call above): the committed record had 7, the default 5.
    assert written[ocr.CARRIED_KEY] == ["hillclimb/old", "main"]
    assert "Carried forward" in ocr.render(written)


def test_drop_branch_keeps_the_branch_out(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    snap, _, calls = _install(monkeypatch, tmp_path, {"main": [_run(2)]})
    assert ocr.main(["--branch", "main", "--drop-branch", "hillclimb/old"]) == 0
    assert calls == [["main", "runs=7"]]
    written = json.loads(snap.read_text())
    assert sorted(written["branches"]) == ["main"]
    assert ocr.CARRIED_KEY not in written


def test_a_write_that_drops_a_held_run_is_refused_with_nothing_written(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: Any) -> None:
    """The regression the lane is for: the retake names two branches, as the fourteenth
    integration's first phase-10 retake did, and the branch the held run was for is not among
    them. The carry-forward keeps it; removing it by force is refused by the evidence guard."""
    snap, rendered = _write_committed(
        tmp_path, _record({"hillclimb/held-branch": [_run(46605091535), _run(9)], "main": [_run(2)]}, runs_per_branch=10)
    )
    before = snap.read_text()
    _tree_with_evidence(tmp_path, ("docs/observations/ci-runs-held", "46605091535"))

    def fake(branches: list[str], *, all_branches: bool = False, contained_in: Any = None, runs: int = 5) -> dict[str, Any]:
        # The branch is carried forward, but the API shows only its newest run inside the limit:
        # the held run is beyond it, as a small RUNS would leave it.
        tables = {"hillclimb/held-branch": [_run(9)], "main": [_run(2)]}
        return _record({name: tables.get(name, []) for name in branches})

    monkeypatch.setattr(ocr, "SNAPSHOT_PATH", snap)
    monkeypatch.setattr(ocr, "RENDERED_PATH", rendered)
    monkeypatch.setattr(ocr, "observe", fake)
    assert ocr.main(["--branch", "main"]) == 1
    err = capsys.readouterr().err
    assert "no longer lists run 46605091535" in err and "nothing written" in err
    assert snap.read_text() == before
    assert not rendered.exists()


def test_a_write_that_keeps_the_held_run_is_written(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    snap, rendered = _write_committed(
        tmp_path, _record({"hillclimb/held-branch": [_run(46605091535)], "main": [_run(2)]}, runs_per_branch=10)
    )
    _tree_with_evidence(tmp_path, ("docs/observations/ci-runs-held", "46605091535"))

    def fake(branches: list[str], *, all_branches: bool = False, contained_in: Any = None, runs: int = 5) -> dict[str, Any]:
        tables = {"hillclimb/held-branch": [_run(46605091535), _run(9)], "main": [_run(2)]}
        return _record({name: tables.get(name, []) for name in branches})

    monkeypatch.setattr(ocr, "SNAPSHOT_PATH", snap)
    monkeypatch.setattr(ocr, "RENDERED_PATH", rendered)
    monkeypatch.setattr(ocr, "observe", fake)
    assert ocr.main(["--branch", "main"]) == 0
    written = json.loads(snap.read_text())
    assert 46605091535 in [r["id"] for r in written["branches"]["hillclimb/held-branch"]["runs"]]
    assert rendered.exists()


def test_a_retake_without_a_committed_record_carries_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir(parents=True)
    snap, rendered = docs / "CI-RUNS.json", docs / "CI-RUNS.md"
    calls: list[list[str]] = []

    def fake(branches: list[str], *, all_branches: bool = False, contained_in: Any = None, runs: int = 5) -> dict[str, Any]:
        calls.append([*branches, f"runs={runs}"])
        return _record({name: [] for name in branches})

    monkeypatch.setattr(ocr, "SNAPSHOT_PATH", snap)
    monkeypatch.setattr(ocr, "RENDERED_PATH", rendered)
    monkeypatch.setattr(ocr, "observe", fake)
    assert ocr.main(["--branch", "main"]) == 0
    assert calls == [["main", "runs=5"]]
    assert ocr.CARRIED_KEY not in json.loads(snap.read_text())
