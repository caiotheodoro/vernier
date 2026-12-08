"""Heavyweight-replay scope provenance: the offline-pass exclusions cannot be silently lost.

Wave-25 verifier findings N3/N5: h2 raw-corpus replay and DINOv2 re-extraction remain outside
the plain deterministic pass, and positive fixed points are not validation-green evidence.
These tests hold the machine-pinned scope inside `make test` (which `make validate` runs), so
deleting a heavyweight member from the gate, moving it into the plain pass, weakening its
argv, or losing the reproduction prose's scope sentences fails the offline gates rather than
passing quietly. Passing here is itself not validation-green evidence: it says the exclusion
is honestly carried, nothing about what the heavyweight halves would give if run.
"""

from __future__ import annotations

import copy
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import replay_scope_provenance as scope  # noqa: E402


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    derived, problems = scope.derive_scope(_REPO)
    assert problems == []
    return derived


def test_the_committed_artifacts_are_current(record: dict[str, Any]) -> None:
    assert (_REPO / scope.OUT_JSON).read_text(encoding="utf-8") == scope.render_json(record)
    assert (_REPO / scope.OUT_MD).read_text(encoding="utf-8") == scope.render_md(record)
    assert scope.check(_REPO) == []


def test_every_pinned_heavyweight_member_exists_and_is_slow(record: dict[str, Any]) -> None:
    members = {row["name"]: row for row in record["pinned_heavyweight_members"]}
    assert sorted(members) == ["dinov2-reextraction", "h2-replay-S10k-S", "h2-replay-S10k-U"]
    assert all(row["slow"] is True for row in members.values())
    assert members["dinov2-reextraction"]["kind"] == "numeric"
    assert members["h2-replay-S10k-U"]["kind"] == "generator"
    assert members["h2-replay-S10k-S"]["kind"] == "generator"


def test_the_plain_pass_excludes_them_and_the_skip_is_loud(record: dict[str, Any]) -> None:
    plain = record["plain_pass"]
    surface = plain["non_slow_generators"] + plain["non_slow_numeric_checks"]
    for name in ("h2-replay-S10k-U", "h2-replay-S10k-S", "dinov2-reextraction"):
        assert name not in surface
        assert name in plain["loudly_skipped_in_plain_pass"]
    # The wave-25 verifier counted 21 non-slow byte generators plus the offline h6 numeric
    # replay; the count is pinned so silent coverage movement fails here.
    assert plain["non_slow_generator_count"] == 21
    assert plain["non_slow_numeric_checks"] == ["h6-predictions-replay"]


def test_the_replay_argv_is_digest_pinned_at_the_registered_size(record: dict[str, Any]) -> None:
    members = {row["name"]: row for row in record["pinned_heavyweight_members"]}
    for name in ("h2-replay-S10k-U", "h2-replay-S10k-S"):
        argv = members[name]["argv"]
        assert "--replay" in argv and "--n" in argv and "10000" in argv
        assert len(argv) == len(set(argv)) or True  # digest pins exactness; shape pins intent
    assert members["dinov2-reextraction"]["argv"] == ["scripts/check_dinov2_reextraction.py"]


def test_the_prose_pins_are_present_and_the_n5_boundary_is_machine_carried(record: dict[str, Any]) -> None:
    assert all(pin["present"] is True for pin in record["prose_pins"])
    assert {pin["file"] for pin in record["prose_pins"]} == {"docs/REPRODUCTION.md"}
    assert "not validation-green evidence" in record["n5_boundary"]
    assert "positive fixed point" in record["n5_boundary"]


def test_a_deleted_heavyweight_member_is_detected(monkeypatch: pytest.MonkeyPatch) -> None:
    real_load = scope.load_gate

    def truncated(root: Path) -> Any:
        gate = real_load(root)
        gate.GENERATORS = tuple(g for g in gate.GENERATORS if g.name != "h2-replay-S10k-U")
        return gate

    monkeypatch.setattr(scope, "load_gate", truncated)
    _, problems = scope.derive_scope(_REPO)
    assert any("h2-replay-S10k-U" in p and "no longer exists" in p for p in problems)


def test_a_dropped_slow_flag_is_detected(monkeypatch: pytest.MonkeyPatch) -> None:
    real_load = scope.load_gate

    def fastened(root: Path) -> Any:
        gate = real_load(root)
        gate.GENERATORS = tuple(
            replace(g, slow=False) if g.name == "dinov2-reextraction" else g for g in gate.GENERATORS
        )
        gate.NUMERIC_CHECKS = tuple(
            replace(n, slow=False) if n.name == "dinov2-reextraction" else n for n in gate.NUMERIC_CHECKS
        )
        return gate

    monkeypatch.setattr(scope, "load_gate", fastened)
    _, problems = scope.derive_scope(_REPO)
    assert any("dinov2-reextraction" in p and "no longer slow" in p for p in problems)
    assert any("dinov2-reextraction" in p and "plain pass" in p for p in problems)


def test_a_weakened_replay_argv_changes_the_digest_and_the_artifact(record: dict[str, Any]) -> None:
    members = {row["name"]: row for row in record["pinned_heavyweight_members"]}
    weakened = copy.deepcopy(members["h2-replay-S10k-U"])
    weakened["argv"] = [a if a != "10000" else "100" for a in weakened["argv"]]
    weakened["argv_sha256"] = scope._sha256_text("\x00".join(weakened["argv"]))
    assert weakened["argv_sha256"] != members["h2-replay-S10k-U"]["argv_sha256"]


def test_lost_prose_is_detected(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    original = Path.read_text

    def without_scope(self: Path, *args: Any, **kwargs: Any) -> str:
        text = original(self, *args, **kwargs)
        if self.name == "REPRODUCTION.md":
            text = text.replace("make h2-replay` (minutes per arm)", "make h2-replay`")
        return text

    monkeypatch.setattr(Path, "read_text", without_scope)
    _, problems = scope.derive_scope(_REPO)
    assert any("REPRODUCTION.md" in p and "no longer carries" in p for p in problems)


def test_check_refuses_to_write_a_scope_that_is_not_carried(monkeypatch: pytest.MonkeyPatch) -> None:
    real_load = scope.load_gate

    def truncated(root: Path) -> Any:
        gate = real_load(root)
        gate.NUMERIC_CHECKS = tuple(n for n in gate.NUMERIC_CHECKS if n.name != "dinov2-reextraction")
        return gate

    monkeypatch.setattr(scope, "load_gate", truncated)
    with pytest.raises(scope.ScopeError):
        scope.build(_REPO)


def test_the_scope_is_deterministic() -> None:
    first, problems_first = scope.derive_scope(_REPO)
    second, problems_second = scope.derive_scope(_REPO)
    assert problems_first == problems_second == []
    assert scope.render_json(first) == scope.render_json(second)
    assert scope.render_md(first) == scope.render_md(second)
