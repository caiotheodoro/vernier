"""The handoff says which commit the CI run record was taken for, and whether an integration came after.

`scripts/ci_runs_status.py`, `docs/DECISIONS.md` D140. Each test builds the smallest repository
that has the property; the last ones run the gate on this repository, and on the state D134
was written in.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import ci_runs_status as crs  # noqa: E402


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    }  # fmt: skip
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=env).stdout.strip()


def _commit(root: Path, name: str) -> str:
    (root / name).write_text(name)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", name)
    return _git(root, "rev-parse", "HEAD")


def _snapshot(sha: str | None, *, conclusion: str | None = "success", branch: str = "integrated") -> dict[str, Any]:
    heads = [{"branch": branch, "head_sha": sha, "runs_for_head": [] if conclusion is None else [{"id": 7, "conclusion": conclusion, "status": "completed"}]}]
    record: dict[str, Any] = {"http_status": 200, "heads": heads}
    if sha is not None:
        record["contained_in"] = {"branch": branch, "head_sha": sha}
    return {"schema": "vernier.ci_runs/1", "branches": {}, "remote_heads": record}


def _record(root: Path, snapshot: dict[str, Any]) -> None:
    (root / "docs").mkdir(exist_ok=True)
    (root / crs.SNAPSHOT).write_text(json.dumps(snapshot))


def _repo(root: Path) -> str:
    """One commit on `main`, a record taken for it, and a handoff that says what is true of it."""
    _git(root, "init", "-q", "-b", "main")
    sha = _commit(root, "a")
    _record(root, _snapshot(sha))
    (root / crs.HANDOFF).write_text(f"before\n{crs.STATUS_BEGIN}\nplaceholder\n{crs.STATUS_END}\nafter\n")
    crs.write_status(root)
    _commit(root, "record")
    return sha


def _merge(root: Path, name: str) -> None:
    _git(root, "checkout", "-q", "-b", name)
    _commit(root, name)
    _git(root, "checkout", "-q", "main")
    _git(root, "merge", "-q", "--no-ff", "-m", f"merge {name}", name)


def test_a_record_with_no_merge_after_it_is_of_this_line(tmp_path: Path) -> None:
    sha = _repo(tmp_path)
    text, word = crs.status_block(tmp_path)
    assert word == crs.CURRENT and text is not None
    assert f"`{sha[:12]}`" in text and "`integrated`" in text and "`success`" in text and "run 7" in text
    assert crs.CURRENT in crs.check_status(tmp_path)


def test_the_block_is_unchanged_by_the_commits_that_follow_it(tmp_path: Path) -> None:
    """No commit count in it: writing it and committing it leaves it true."""
    _repo(tmp_path)
    before = crs.status_block(tmp_path)
    _commit(tmp_path, "b")
    _commit(tmp_path, "c")
    assert crs.status_block(tmp_path) == before
    assert crs.CURRENT in crs.check_status(tmp_path)


def test_a_merge_after_the_record_fails_until_the_handoff_says_so(tmp_path: Path) -> None:
    """The state D134 was written in: branches merged, the record still a branch's."""
    _repo(tmp_path)
    _merge(tmp_path, "worker")
    with pytest.raises(crs.StatusError, match="predates an integration"):
        crs.check_status(tmp_path)
    crs.write_status(tmp_path)
    assert "no run of the merged tree" in (tmp_path / crs.HANDOFF).read_text()
    assert crs.BEHIND in crs.check_status(tmp_path)


def test_retaking_the_record_on_the_merged_head_makes_it_current_again(tmp_path: Path) -> None:
    _repo(tmp_path)
    _merge(tmp_path, "worker")
    crs.write_status(tmp_path)
    merged = _commit(tmp_path, "handoff says behind")
    _record(tmp_path, _snapshot(merged))
    with pytest.raises(crs.StatusError, match="of this line of history"):
        crs.check_status(tmp_path)
    crs.write_status(tmp_path)
    assert crs.CURRENT in crs.check_status(tmp_path)


def test_a_record_of_a_commit_this_history_does_not_descend_from_is_named(tmp_path: Path) -> None:
    _repo(tmp_path)
    _git(tmp_path, "checkout", "-q", "-b", "elsewhere", "HEAD~1")
    other = _commit(tmp_path, "elsewhere")
    _git(tmp_path, "checkout", "-q", "main")
    _record(tmp_path, _snapshot(other))
    text, word = crs.status_block(tmp_path)
    assert word == crs.FOREIGN and text is not None and "not an ancestor" in text
    with pytest.raises(crs.StatusError):
        crs.check_status(tmp_path)


def test_a_record_taken_without_a_containing_branch_says_it_names_no_head(tmp_path: Path) -> None:
    _repo(tmp_path)
    _record(tmp_path, {"schema": "vernier.ci_runs/1", "branches": {}})
    text, word = crs.status_block(tmp_path)
    assert word == crs.UNNAMED and text is not None and "--contained-in" in text
    with pytest.raises(crs.StatusError):
        crs.check_status(tmp_path)


def test_a_red_or_absent_run_on_the_recorded_head_is_said_as_it_is(tmp_path: Path) -> None:
    sha = _repo(tmp_path)
    _record(tmp_path, _snapshot(sha, conclusion="failure"))
    text, _ = crs.status_block(tmp_path)
    assert text is not None and "`failure`" in text and "`success`" not in text
    _record(tmp_path, _snapshot(sha, conclusion=None))
    text, _ = crs.status_block(tmp_path)
    assert text is not None and "`no run`" in text and "(run" not in text


def test_committed_reports_of_the_recorded_run_are_named_only_when_present(tmp_path: Path) -> None:
    _repo(tmp_path)
    text, _ = crs.status_block(tmp_path)
    assert text is not None and crs.RUNS_DIR not in text
    reports = tmp_path / crs.RUNS_DIR / "7"
    reports.mkdir(parents=True)
    (reports / "provenance.json").write_text("{}")
    text, _ = crs.status_block(tmp_path)
    assert text is not None and f"`{crs.RUNS_DIR}/7/`" in text


def test_the_merge_commit_github_makes_for_a_pull_request_is_not_an_integration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _repo(tmp_path)
    _git(tmp_path, "checkout", "-q", "-b", "pr")
    _commit(tmp_path, "pr")
    _git(tmp_path, "checkout", "-q", "main")
    _commit(tmp_path, "base moved")
    _git(tmp_path, "merge", "-q", "--no-ff", "-m", "synthetic", "pr")
    monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)
    assert crs.status_block(tmp_path)[1] == crs.BEHIND
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    assert crs.evaluated_rev(tmp_path) == "HEAD^2"
    assert crs.status_block(tmp_path)[1] == crs.CURRENT
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    assert crs.evaluated_rev(tmp_path) == "HEAD"


def test_without_history_nothing_is_compared_and_the_gate_says_so(tmp_path: Path) -> None:
    sha = "0" * 40
    _record(tmp_path, _snapshot(sha))
    (tmp_path / crs.HANDOFF).write_text(f"{crs.STATUS_BEGIN}\nanything\n{crs.STATUS_END}\n")
    assert crs.status_block(tmp_path) == (None, "this checkout has no git history of its own")
    assert crs.check_status(tmp_path).startswith("NOT compared")
    with pytest.raises(crs.StatusError):
        crs.write_status(tmp_path)
    _git(tmp_path, "init", "-q", "-b", "main")
    _commit(tmp_path, "a")
    text, word = crs.status_block(tmp_path)
    assert text is None and "not in this clone" in word


def test_a_shallow_clone_is_not_compared(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    _repo(source)
    _commit(source, "later")
    clone = tmp_path / "clone"
    _git(tmp_path, "clone", "-q", "--depth", "1", f"file://{source}", str(clone))
    assert crs.status_block(clone) == (None, "this clone is shallow")


def test_a_missing_or_doubled_block_is_refused(tmp_path: Path) -> None:
    _repo(tmp_path)
    handoff = tmp_path / crs.HANDOFF
    text = handoff.read_text()
    handoff.write_text("no block here\n")
    with pytest.raises(crs.StatusError, match="exactly one"):
        crs.check_status(tmp_path)
    handoff.write_text(text + text)
    with pytest.raises(crs.StatusError, match="exactly one"):
        crs.check_status(tmp_path)


def test_an_edited_block_is_refused(tmp_path: Path) -> None:
    _repo(tmp_path)
    handoff = tmp_path / crs.HANDOFF
    handoff.write_text(handoff.read_text().replace("`success`", "`failure`"))
    assert crs.main(["--root", str(tmp_path), "--check"]) == 1
    assert crs.main(["--root", str(tmp_path), "--write"]) == 0
    assert crs.main(["--root", str(tmp_path), "--check"]) == 0


# ── this repository ─────────────────────────────────────────────────────────────────────────


def _history_here() -> bool:
    return crs.history_available(_REPO) is None


def test_this_repositorys_handoff_says_what_is_true_of_its_record() -> None:
    result = crs.check_status(_REPO)
    if not _history_here():
        assert result.startswith("NOT compared")
        return
    assert "the handoff says so" in result or result.startswith("NOT compared")


def test_the_record_d134_called_retaken_would_have_been_refused() -> None:
    """D134's tree: ten merges on top of the third integrated head, the record still that head's.

    The record's own text at that commit is read from history; the status is computed for that
    commit, not for HEAD. Skipped where the two commits are not in the clone.
    """
    d134_head = "a6693f4818f8cc3fb3ce149d5de0e0a0acc75aa8"
    if not _history_here():
        pytest.skip("no git history here")
    shown = subprocess.run(["git", "-C", str(_REPO), "show", f"{d134_head}:{crs.SNAPSHOT}"], capture_output=True, text=True, check=False)
    if shown.returncode != 0:
        pytest.skip("the fourth integrated head is not in this clone")
    recorded = crs.recorded_head(json.loads(shown.stdout))
    assert recorded is not None and recorded["branch"] == "hillclimb/w3-integrated-vernier"
    assert crs.standing(_REPO, recorded["head_sha"], d134_head) == crs.BEHIND


def test_makefile_wires_the_gate_into_validate() -> None:
    makefile = (_REPO / "Makefile").read_text()
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert " check-ci-runs-status" in validate
    assert "\tpython3 scripts/ci_runs_status.py --check\n" in makefile
    assert "\tpython3 scripts/ci_runs_status.py --write\n" in makefile
