"""`scripts/waiver_rehearsal_baseline.py`: which of the files the post-delete rehearsal expects to
fail already fail on a commit before any removal. The fourteenth wave's audit asked it of the
commit of the rehearsal record on file; the test asks it of a scratch repository."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import history_waiver_followup as hwf  # noqa: E402
import waiver_rehearsal_baseline as wrb  # noqa: E402


def _git(root: Path, *argv: str) -> str:
    return subprocess.run(["git", "-C", str(root), *argv], check=True, capture_output=True, text=True).stdout


def test_failed_lines_are_read_as_the_rehearsal_reads_them() -> None:
    log = "FAILED tests/test_b.py::test_one - AssertionError\nFAILED tests/test_a.py::test_two\nFAILED tests/test_b.py::test_three\n  FAILED tests/test_c.py::indented\n"
    assert wrb.failing_files(log) == ["tests/test_a.py", "tests/test_b.py"]
    assert wrb.failing_files("4 passed in 0.1s\n") == []


def test_a_file_that_fails_before_any_removal_is_named_and_the_others_are_not(tmp_path: Path) -> None:
    """A scratch repository whose commit holds three of the four files, one of them failing: the
    answer names the failing one, the passing two and the absent one, and leaves no work tree."""
    root = tmp_path / "repo"
    (root / "tests").mkdir(parents=True)
    failing, absent = hwf.SNAPSHOT_TESTS[1], hwf.SNAPSHOT_TESTS[3]
    for name in hwf.SNAPSHOT_TESTS:
        if name != absent:
            (root / name).write_text(f"def test_it() -> None:\n    assert {name != failing}\n")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "a commit to ask about")
    found = wrb.baseline(root, "HEAD")
    assert found["commit"] == _git(root, "rev-parse", "HEAD").strip()
    assert found["removal_applied"] is False
    assert found["files_failing_before_the_removal"] == [failing]
    assert found["files_absent_at_the_commit"] == [absent]
    assert found["files_passing_before_the_removal"] == sorted(set(hwf.SNAPSHOT_TESTS) - {failing, absent})
    assert _git(root, "worktree", "list").count("\n") == 1 and _git(root, "status", "--porcelain") == ""


def test_an_interpreter_without_a_dependency_is_not_an_answer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """The audit's own first run of HEAD was this: an interpreter without the project's
    dependencies fails the files on any commit. The script now ends 2 and says why."""
    root = tmp_path / "repo"
    (root / "tests").mkdir(parents=True)
    for name in hwf.SNAPSHOT_TESTS:
        (root / name).write_text("import a_module_no_interpreter_has_w14\n\n\ndef test_it() -> None:\n    assert a_module_no_interpreter_has_w14\n")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "a commit to ask about")
    log = tmp_path / "kept.log"
    found = wrb.baseline(root, "HEAD", log)
    assert found["imports_the_interpreter_lacks"] == ["No module named 'a_module_no_interpreter_has_w14'"]
    assert "a_module_no_interpreter_has_w14" in log.read_text()
    monkeypatch.setattr(wrb, "_ROOT", root)
    assert wrb.main(["HEAD"]) == 2
    assert "the question was not asked" in capsys.readouterr().err


def test_the_record_on_file_names_the_commit_the_default_asks_about() -> None:
    import json

    record = json.loads((_ROOT / hwf.REPORT_JSON).read_text())["removal_rehearsal"]
    assert len(record["head_commit"]) == 40
