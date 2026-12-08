"""The held-run rehearsal wording control refuses what the artifact contradicts and passes what it supports.

`scripts/held_run_report_wording.py` exists because the wave-17 integration report wrote that
all three dispositions reached "0 of 4 gate refusals after rewrites/completion" while the
committed rehearsal records `scripts/check_ci_observations.py` still exiting 1 after `release`
and completion (the wave-17 verifier's finding N1; `docs/DECISIONS.md` D252). These tests hold:

- the committed rehearsal is the v3 shape the control reads, and the control's reading of it is
  the openly pinned one -- a retaken rehearsal fails these pins until they are reset in the open;
- the wave-17 false sentence itself is refused, verbatim, as a labelled negative;
- the wording the control generates from the artifact passes its own lint;
- correct mixed wording passes and contradicted or selectively emphatic wording is refused;
- a zero exit under `retain` is surfaced as a NOT CLOSED / NOT DECIDED state, not a clean pass.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import ci_held_owner_packet as packet  # noqa: E402
import held_run_report_wording as wording  # noqa: E402

PYTHON = sys.executable


@pytest.fixture(scope="module")
def rehearsal() -> dict[str, Any]:
    return wording.load_rehearsal(_REPO)


def _synthetic(refusing: dict[str, list[str]]) -> dict[str, Any]:
    """A minimal v3 rehearsal: every gate exits zero except the ones named, per disposition."""
    gates = [command for command, *_rest in packet.REHEARSAL_GATES]
    dispositions: dict[str, Any] = {}
    for name in wording.DISPOSITIONS:
        phases: dict[str, Any] = {}
        for phase in wording.PHASES:
            phases[phase] = {
                command: {
                    "exit_code": 1 if command in refusing.get(name, []) and phase == "gates_after_completion" else 0,
                    "last_line": "some gate line",
                }
                for command in gates
            }
        dispositions[name] = phases
    return {"schema": packet.REHEARSAL_SCHEMA, "dispositions": dispositions}


def test_the_committed_rehearsal_is_the_shape_the_control_reads(rehearsal: dict[str, Any]) -> None:
    assert wording.rehearsal_problems(rehearsal) == []


def test_the_committed_truth_is_the_openly_pinned_one(rehearsal: dict[str, Any]) -> None:
    """A retaken rehearsal fails here until these pins are reset in the open with it."""
    assert wording.refusal_counts(rehearsal) == {"retain": (1, 4), "release": (1, 4), "withdraw": (0, 4)}
    assert wording.refusals(rehearsal)["release"] == ["scripts/check_ci_observations.py"]
    assert wording.refusals(rehearsal)["retain"] == ["scripts/ci_held_owner_packet.py --check"]
    assert wording.refusals(rehearsal)["withdraw"] == []


def test_zero_exits_under_retain_are_not_closed_states_not_passes(rehearsal: dict[str, Any]) -> None:
    states = wording.zero_exit_states(rehearsal)
    assert states["retain"] == ["scripts/check_ci_observations.py", "scripts/dinov2_owner_decision.py --check"]
    assert states["release"] == []
    assert states["withdraw"] == []


def test_the_wave17_false_sentence_is_refused_verbatim(rehearsal: dict[str, Any]) -> None:
    problems = wording.wording_problems(wording.WAVE17_FALSE_CLAIM, rehearsal)
    assert any("universal zero-refusal claim contradicted" in problem for problem in problems)
    assert any("selective emphasis" in problem for problem in problems)


def test_the_canonical_summary_passes_its_own_lint(rehearsal: dict[str, Any]) -> None:
    summary = wording.canonical_summary(rehearsal)
    assert any("1 of 4 gates refuse" in sentence and "release" in sentence for sentence in summary)
    assert wording.wording_problems("\n".join(summary), rehearsal) == []


def test_correct_mixed_wording_passes(rehearsal: dict[str, Any]) -> None:
    text = (
        "after `retain` the count is 1 of 4 gates refusing, `release` also reaches 1 of 4, and `withdraw` reaches 0 of 4; "
        "scripts/ci_held_owner_packet.py --check and scripts/check_ci_observations.py are the refusing gates.\n"
    )
    assert wording.wording_problems(text, rehearsal) == []


def test_a_contradicted_per_disposition_count_is_refused(rehearsal: dict[str, Any]) -> None:
    text = "`withdraw` reaches 1 of 4 gate refusals, scripts/check_ci_observations.py among them."
    assert any("no consistent reading" in problem for problem in wording.wording_problems(text, rehearsal))


def test_counts_quoted_without_naming_the_refusing_gates_are_refused(rehearsal: dict[str, Any]) -> None:
    text = "after `retain`, the rewrites and completion, 1 of 4 gates refuse, `release` also reaches 1 of 4, and `withdraw` reaches 0 of 4."
    problems = wording.wording_problems(text, rehearsal)
    assert any("selective emphasis" in problem for problem in problems)
    assert not any("no consistent reading" in problem for problem in problems)


def test_the_same_counts_pass_once_the_refusing_gates_are_named(rehearsal: dict[str, Any]) -> None:
    text = (
        "after `retain`, the rewrites and completion, 1 of 4 gates refuse, `release` also reaches 1 of 4, and `withdraw` reaches 0 of 4. "
        "Under `retain`, scripts/ci_held_owner_packet.py --check still refuses; under `release`, scripts/check_ci_observations.py still refuses."
    )
    assert wording.wording_problems(text, rehearsal) == []


def test_a_wrong_denominator_is_refused(rehearsal: dict[str, Any]) -> None:
    text = "after `release` and completion, 1 of 5 gates refuse, scripts/check_ci_observations.py among them."
    assert any("no consistent reading" in problem for problem in wording.wording_problems(text, rehearsal))


def test_universal_zero_claims_pass_when_nothing_refuses_anywhere() -> None:
    rehearsal = _synthetic({})
    text = "all three dispositions reach 0 of 4 gate refusals after rewrites/completion."
    assert wording.wording_problems(text, rehearsal) == []


def test_universal_zero_claims_are_refused_when_any_disposition_refuses() -> None:
    rehearsal = _synthetic({"withdraw": ["scripts/check_ci_observations.py"]})
    text = "every disposition reaches zero refusals; scripts/check_ci_observations.py was run."
    assert any("universal zero-refusal claim contradicted" in problem for problem in wording.wording_problems(text, rehearsal))


def test_the_self_test_passes_on_the_committed_artifact(rehearsal: dict[str, Any]) -> None:
    assert wording.self_test(rehearsal) == []


def test_a_shape_the_control_cannot_read_is_named() -> None:
    assert wording.rehearsal_problems({"schema": "other", "dispositions": {}}) != []


def test_the_cli_lint_exit_codes(tmp_path: Path) -> None:
    bad = tmp_path / "bad.md"
    bad.write_text(wording.WAVE17_FALSE_CLAIM, encoding="utf-8")
    result = subprocess.run([PYTHON, str(_REPO / "scripts" / "held_run_report_wording.py"), "--lint-report", str(bad)], capture_output=True, text=True)
    assert result.returncode == 1
    assert "REFUSING" in result.stdout
    good = tmp_path / "good.md"
    good.write_text("this report says nothing about the rehearsal at all.\n", encoding="utf-8")
    result = subprocess.run([PYTHON, str(_REPO / "scripts" / "held_run_report_wording.py"), "--lint-report", str(good)], capture_output=True, text=True)
    assert result.returncode == 0


def test_the_cli_refuses_a_rehearsal_shape_it_cannot_read(tmp_path: Path) -> None:
    root = tmp_path
    target = root / wording.REHEARSAL
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps({"schema": "other"}), encoding="utf-8")
    result = subprocess.run([PYTHON, str(_REPO / "scripts" / "held_run_report_wording.py"), "--root", str(root), "--summary"], capture_output=True, text=True)
    assert result.returncode == 2


def test_the_synthetic_fixture_is_not_mutated_by_the_control() -> None:
    rehearsal = _synthetic({"release": ["scripts/check_ci_observations.py"]})
    before = copy.deepcopy(rehearsal)
    wording.wording_problems("all three dispositions reach 0 of 4 gate refusals.", rehearsal)
    assert rehearsal == before
