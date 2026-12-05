"""The closed-head settlement rehearsal (`scripts/close_head_settlement_rehearsal.py`).

The rehearsal itself builds scratch repositories and runs the production close logic against
scripted in-memory GitHub answers. These tests hold the invariant it exists to demonstrate;
they do not pin the scratch commit hashes, which are git's business.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "scripts"))

import ci_record_close as crc  # noqa: E402
import close_head_settlement_rehearsal as rehearsal  # noqa: E402


def _hostile_ambient_git_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Make every ambient identity source wrong; the rehearsal must not inherit any of them."""
    home = tmp_path / "ambient-home"
    home.mkdir()
    (home / ".gitconfig").write_text("[user]\n\tname = ambient-global\n\temail = ambient@example.invalid\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("EMAIL", "ambient@example.invalid")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "ambient-author")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "ambient-author@example.invalid")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "ambient-committer")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "ambient-committer@example.invalid")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "user.name")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "ambient-injected")


def test_two_closed_heads_are_settled_by_descendant_exact_commit_reads_and_the_newest_stays_owed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _hostile_ambient_git_environment(monkeypatch, tmp_path)
    found = rehearsal.rehearse()
    first = found["first_owed_then_settled"]
    second = found["second_owed_then_settled"]
    newest = found["still_owed_by_construction"]
    assert len(first) == len(second) == len(newest) == 12
    assert len({first, second, newest}) == 3
    assert found["exact_commit_calls"] == [(first,), (second,)]
    assert found["settled_states"][first] == ["success"]
    assert found["settled_states"][second] == ["failure"]
    assert found["settled_states"][newest] == []
    assert found["commit_identity"] == f"{rehearsal.IDENTITY} / {rehearsal.IDENTITY}"


def test_the_controlled_git_environment_drops_ambient_git_inputs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("GIT_DIR", "ambient-git-dir")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "user.name")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "ambient-injected")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "ambient-author")
    monkeypatch.setenv("EMAIL", "ambient@example.invalid")
    controlled = crc.controlled_git_environment(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
            "HOME": str(tmp_path / "clean-home"),
        }
    )
    assert controlled["GIT_CONFIG_GLOBAL"] == os.devnull
    assert controlled["GIT_CONFIG_SYSTEM"] == os.devnull
    assert controlled["HOME"] == str(tmp_path / "clean-home")
    assert "EMAIL" not in controlled
    assert not any(key.startswith("GIT_") and key not in {"GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"} for key in controlled)


def test_the_production_close_inside_the_rehearsal_needs_no_ambient_git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    """The hosted failure shape: no user config and no author/committer variables. Before the
    rehearsal passed its controlled environment into the close, this control failed exactly as
    GitHub's clean runner did."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    for key in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
        monkeypatch.delenv(key, raising=False)
    found = rehearsal.rehearse()
    assert len(found["still_owed_by_construction"]) == 12


def test_the_rehearsal_is_wired_but_not_a_prerequisite_of_validate() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    assert "\nclose-head-settlement-rehearsal:" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "close-head-settlement-rehearsal" not in validate
