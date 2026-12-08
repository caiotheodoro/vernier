"""The committed CI reports are held to the run record, to their commits and to the tolerances.

`scripts/check_ci_observations.py`, `docs/DECISIONS.md` D131 and D141. Each test builds the smallest
repository that has the property and shows the gate naming it; the last ones run the gate on
this repository.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import check_ci_observations as cio  # noqa: E402

_RUN = "77"
_SOURCE = "FEATURE_ABS_TOL = {feature}\nPROBA_ABS_TOL = {proba}\nREPLAY_ABS_TOL = 1e-9\n"


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    }
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=env).stdout


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value))


def _block(diff: float, changed: int = 0) -> dict[str, Any]:
    return {"n": 3, "n_class_changed": changed, "max_abs_confidence_diff": diff}


def _build(
    root: Path,
    *,
    feature_tol: str = "5e-4",
    proba_tol: str = "2e-4",
    feature_diff: float = 5e-5,
    fresh_diff: float = 2e-5,
    replay_diff: float = 3e-15,
) -> str:
    """A repository with one artifact, one validated commit, and that run's three reports."""
    _git(root, "init", "-q", "-b", "main")
    _write(root / "data" / "artifact.json", '{"x": 1}\n')
    _write(root / cio.TOLERANCE_SOURCE, _SOURCE.format(feature=feature_tol, proba=proba_tol))
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "validated")
    commit = _git(root, "rev-parse", "HEAD").strip()
    env = {"github_run_id": _RUN, "github_sha": commit, "cpu": {"model_name": "cpu-a"}}
    directory = root / cio.RUNS_DIR / _RUN
    _write(directory / cio.PROVENANCE, {
        "git": {"commit": commit},
        "artifacts": {"data/artifact.json": hashlib.sha256(b'{"x": 1}\n').hexdigest()},
    })
    _write(directory / cio.REEXTRACTION, {
        "environment": env,
        "features": {"max_abs_diff": feature_diff},
        "predictions_from_frozen_features": {"gold": _block(replay_diff)},
        "predictions_from_fresh_features": {"gold": _block(fresh_diff)},
    })
    _write(directory / cio.REPLAY, {"environment": env, "predictions_from_frozen_features": {"gold": _block(replay_diff)}})
    _write(root / cio.SNAPSHOT, {"branches": {"main": {"runs": [{"id": int(_RUN), "head_sha": commit, "conclusion": "success"}]}}})
    return commit


def _findings(root: Path) -> list[str]:
    return cio.check(root)[0]


def test_a_consistent_record_passes_and_says_what_it_measured(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _build(tmp_path)
    assert cio.main(["--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "recorded conclusion success; runner CPU cpu-a; artifact digests 1 of 1 match" in out
    assert (
        "FEATURE_ABS_TOL = 0.0005; largest committed measurement 5.000e-05 "
        "(1 value(s), largest in docs/observations/ci-runs/77/dinov2-reextraction.json); ratio 10, held to 5-10x"
    ) in out


def test_a_report_of_a_run_github_was_not_seen_to_have_is_refused(tmp_path: Path) -> None:
    _build(tmp_path)
    _write(tmp_path / cio.SNAPSHOT, {"branches": {}})
    assert any("not in docs/CI-RUNS.json" in f for f in _findings(tmp_path))
    (tmp_path / cio.SNAPSHOT).unlink()
    assert any("not in docs/CI-RUNS.json" in f for f in _findings(tmp_path))


def test_a_run_recorded_only_as_the_run_of_a_branch_head_counts(tmp_path: Path) -> None:
    commit = _build(tmp_path)
    _write(tmp_path / cio.SNAPSHOT, {"branches": {}, "remote_heads": {"heads": [
        {"branch": "main", "head_sha": commit, "runs_for_head": [{"id": int(_RUN), "conclusion": "success"}]}]}})
    assert _findings(tmp_path) == []


def test_reports_filed_under_another_commit_than_the_run_s_are_refused(tmp_path: Path) -> None:
    commit = _build(tmp_path)
    _write(tmp_path / cio.SNAPSHOT, {"branches": {"main": {"runs": [{"id": int(_RUN), "head_sha": "0" * 40, "conclusion": "success"}]}}})
    assert any(f"its provenance record names {commit[:12]}" in f for f in _findings(tmp_path))


def test_a_report_copied_from_another_run_is_refused(tmp_path: Path) -> None:
    _build(tmp_path)
    path = tmp_path / cio.RUNS_DIR / _RUN / cio.REPLAY
    report = json.loads(path.read_text())
    report["environment"]["github_run_id"] = "78"
    _write(path, report)
    assert any(f"{cio.REPLAY} names run 78" in f for f in _findings(tmp_path))


def test_a_digest_that_is_not_the_commit_s_is_refused(tmp_path: Path) -> None:
    _build(tmp_path)
    path = tmp_path / cio.RUNS_DIR / _RUN / cio.PROVENANCE
    record = json.loads(path.read_text())
    record["artifacts"]["data/artifact.json"] = "0" * 64
    record["artifacts"]["data/never-committed.json"] = "0" * 64
    _write(path, record)
    findings = _findings(tmp_path)
    assert any("data/artifact.json at" in f and "does not have the digest the run recorded" in f for f in findings)
    assert any("data/never-committed.json is in the provenance record and not in commit" in f for f in findings)


def test_the_digests_are_the_commit_s_not_the_work_tree_s(tmp_path: Path) -> None:
    _build(tmp_path)
    _write(tmp_path / "data" / "artifact.json", '{"x": 2}\n')
    _git(tmp_path, "commit", "-q", "-am", "the artifact moved on after the run")
    assert _findings(tmp_path) == []


def test_a_commit_missing_from_a_full_clone_is_refused(tmp_path: Path) -> None:
    _build(tmp_path)
    path = tmp_path / cio.RUNS_DIR / _RUN / cio.PROVENANCE
    record = json.loads(path.read_text())
    record["git"]["commit"] = "1" * 40
    _write(path, record)
    assert any("is not in this clone, though the clone has full history" in f for f in _findings(tmp_path))


def test_without_git_history_the_digest_check_is_reported_as_not_run(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    _build(source)
    exported = tmp_path / "exported"
    subprocess.run(["cp", "-r", str(source), str(exported)], check=True)
    subprocess.run(["rm", "-rf", str(exported / ".git")], check=True)
    findings, notes = cio.check(exported)
    assert findings == []
    assert any("artifact digests NOT checked against their commits" in n for n in notes)
    assert any("artifact digests not checked" in n for n in notes)


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        # Loosened with no measurement behind it.
        ({"feature_tol": "1e-3"}, ("FEATURE_ABS_TOL = 0.001 is 20.00x the largest committed measurement 5.000e-05", "over 10x")),
        ({"proba_tol": "1e-3"}, ("PROBA_ABS_TOL = 0.001 is 50.00x the largest committed measurement 2.000e-05", "over 10x")),
        # A measurement that has come too near the tolerance.
        ({"feature_diff": 4e-4}, ("FEATURE_ABS_TOL = 0.0005 is 1.25x the largest committed measurement 4.000e-04", "under 5x")),
        ({"fresh_diff": 1.5e-4}, ("PROBA_ABS_TOL = 0.0002 is 1.33x the largest committed measurement 1.500e-04", "under 5x")),
        # Between two and five times: D131's gate alone let these through, D130's test did not (D141).
        ({"feature_diff": 1.5e-4}, ("FEATURE_ABS_TOL = 0.0005 is 3.33x", "under 5x")),
        ({"fresh_diff": 5e-5}, ("PROBA_ABS_TOL = 0.0002 is 4.00x", "under 5x")),
        # D129's reopening condition, at D130's four orders; the second passed the gate's two.
        ({"replay_diff": 2e-11}, ("within 0.0001 of REPLAY_ABS_TOL = 1e-09: D129 is to be reopened, not the bound raised",)),
        ({"replay_diff": 5e-13}, ("within 0.0001 of REPLAY_ABS_TOL = 1e-09: D129 is to be reopened, not the bound raised",)),
    ],
)
def test_a_tolerance_the_measurements_do_not_support_is_named(tmp_path: Path, kwargs: dict[str, Any], expected: tuple[str, ...]) -> None:
    _build(tmp_path, **kwargs)
    findings = _findings(tmp_path)
    assert any(all(part in f for part in expected) for f in findings), findings


def test_the_gate_and_the_test_apply_one_rule() -> None:
    """D141: the factors and the observation list exist once, in dinov2_observations.py."""
    import dinov2_observations as obs

    assert (cio.HEADROOM_MIN, cio.HEADROOM_MAX) == (obs.HEADROOM_MIN, obs.HEADROOM_MAX)
    assert cio.tolerances is obs.tolerances
    gate_source = (_REPO / "scripts" / "check_ci_observations.py").read_text()
    test_source = (_REPO / "tests" / "test_dinov2_tolerances.py").read_text()
    for source in (gate_source, test_source):
        assert not re.search(r"^\w*HEADROOM\w* *= *[\d.]", source, flags=re.MULTILINE)


def test_an_observation_outside_a_run_directory_counts_too(tmp_path: Path) -> None:
    """The experiment and the freezing machine's report were read by the test only; the gate reads them now."""
    _build(tmp_path)
    _write(tmp_path / cio.DRIFT_DIR / "kernel-experiment.json", {
        "frames_extracted_per_condition": "the first 8 of the 303 frozen frame ids in sorted order",
        "conditions": {"lowered": {
            "fresh_extraction": {"max_abs_feature_diff": 2e-4, "max_abs_confidence_diff": 1e-6},
            "replay_on_frozen_features": {"max_abs_confidence_diff": 0.0},
        }},
    })
    findings = _findings(tmp_path)
    assert any("FEATURE_ABS_TOL = 0.0005 is 2.50x" in f and "kernel-experiment.json#lowered" in f for f in findings), findings


def test_the_same_report_committed_twice_is_refused(tmp_path: Path) -> None:
    _build(tmp_path)
    source = tmp_path / cio.RUNS_DIR / _RUN / cio.REPLAY
    _write(tmp_path / cio.DRIFT_DIR / f"ci-run-{_RUN}-replay.json", source.read_text())
    findings = _findings(tmp_path)
    assert any("are the same bytes" in f for f in findings), findings
    assert any(f"ci-run-{_RUN}-replay.json is a run's uploaded report" in f for f in findings), findings


def test_two_empty_captures_are_not_a_duplicated_observation(tmp_path: Path) -> None:
    """D324: zero-byte files carry no bytes to duplicate. Two unrelated empty captures pass;
    an empty file beside a non-empty one is no collision either; content duplicates still refuse."""
    _build(tmp_path)
    observations = tmp_path / "docs" / "observations"
    (observations / "waiver-rehearsal").mkdir(parents=True)
    (observations / "waiver-rehearsal" / "a.out").write_bytes(b"")
    (observations / "waiver-rehearsal" / "b.out").write_bytes(b"")
    assert not any("are the same bytes" in f for f in _findings(tmp_path)), _findings(tmp_path)
    source = tmp_path / cio.RUNS_DIR / _RUN / cio.REPLAY
    _write(tmp_path / cio.DRIFT_DIR / "copy.json", source.read_text())
    assert any("are the same bytes" in f for f in _findings(tmp_path))


def test_a_kept_drift_report_counts_as_a_confidence_measurement(tmp_path: Path) -> None:
    _build(tmp_path)
    _write(tmp_path / cio.DRIFT_DIR / "ci-run-5-drift.json", {"files": {"data/p.json": {"size": {"largest_float_difference": 1.5e-4}}}})
    assert any("PROBA_ABS_TOL = 0.0002 is 1.33x" in f for f in _findings(tmp_path))


def test_a_changed_class_in_any_report_is_refused(tmp_path: Path) -> None:
    _build(tmp_path)
    path = tmp_path / cio.RUNS_DIR / _RUN / cio.REEXTRACTION
    report = json.loads(path.read_text())
    report["predictions_from_fresh_features"]["gold"]["n_class_changed"] = 1
    _write(path, report)
    assert any("1 predicted class(es) changed in gold" in f for f in _findings(tmp_path))


def test_no_committed_run_and_a_stray_file_are_refused(tmp_path: Path) -> None:
    _build(tmp_path)
    _write(tmp_path / cio.RUNS_DIR / _RUN / "notes.txt", "typed by hand")
    assert any("unexpected file(s) notes.txt" in f for f in _findings(tmp_path))
    subprocess.run(["rm", "-rf", str(tmp_path / cio.RUNS_DIR)], check=True)
    assert any("holds no run" in f for f in _findings(tmp_path))


def test_a_tolerance_that_is_no_longer_a_literal_fails_closed(tmp_path: Path) -> None:
    _build(tmp_path)
    _write(tmp_path / cio.TOLERANCE_SOURCE, "PROBA_ABS_TOL = 2e-4\nREPLAY_ABS_TOL = 1e-9\n")
    with pytest.raises(ValueError, match="FEATURE_ABS_TOL"):
        cio.check(tmp_path)


# --- held reports (D164) -------------------------------------------------------------------------

_HELD_RUN = "78"


def _hold(
    root: Path,
    commit: str,
    *,
    feature_diff: float = 5e-6,
    fresh_diff: float = 1.5e-5,
    changed: int = 0,
    listed: bool = True,
    record: bool = True,
) -> Path:
    """A second run's reports, of another CPU, filed under the held directory with their record."""
    import dinov2_observations as obs

    env = {"github_run_id": _HELD_RUN, "github_sha": commit, "cpu": {"model_name": "cpu-b"}}
    directory = root / cio.HELD_DIR / _HELD_RUN
    _write(directory / cio.PROVENANCE, {
        "run": _HELD_RUN,
        "git": {"commit": commit},
        "artifacts": {"data/artifact.json": hashlib.sha256(b'{"x": 1}\n').hexdigest()},
    })
    _write(directory / cio.REEXTRACTION, {
        "environment": env,
        "features": {"max_abs_diff": feature_diff},
        "predictions_from_frozen_features": {"gold": _block(3e-15)},
        "predictions_from_fresh_features": {"gold": _block(fresh_diff, changed)},
    })
    if listed:
        snapshot = json.loads((root / cio.SNAPSHOT).read_text())
        snapshot["branches"]["main"]["runs"].append({"id": int(_HELD_RUN), "head_sha": commit, "conclusion": "success"})
        _write(root / cio.SNAPSHOT, snapshot)
    if record:
        _write(root / cio.HELD_DIR / cio.HELD_RECORD, obs.render_held_record(obs.held_record(root)))
    return directory


def test_a_report_the_rule_refuses_can_be_held_and_the_gate_says_it_is(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Ten times nearer the frozen features than the admitted machine: the rule asks to be reopened."""
    commit = _build(tmp_path)
    _hold(tmp_path, commit)
    findings, notes = cio.check(tmp_path)
    assert findings == []
    assert any(n.startswith(f"HELD run {_HELD_RUN} on {commit[:12]}") and "artifact digests 1 of 1 match" in n for n in notes)
    (held,) = [n for n in notes if n.startswith("HELD, not admitted")]
    assert "the 2 machines on file differ from each other by 10.00x" in held and held.endswith("to be reopened in a dated entry")
    # The rule's own lines describe the admitted reports only: the held one moved nothing it reads.
    assert any("fewer than two machines on file show a difference of this kind" in n for n in notes)
    assert cio.main(["--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert f"NOT CLOSED: the reports of run(s) {_HELD_RUN} are held" in out


def test_the_rule_as_it_stands_refuses_everything_committed_while_a_report_is_held(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    commit = _build(tmp_path)
    _hold(tmp_path, commit)
    findings, notes = cio.check(tmp_path, admit_held=True)
    (finding,) = findings
    assert "FEATURE_ABS_TOL: the 2 machines on file differ from each other by 10.00x" in finding
    assert any("2 machines on file differ by 10x" in n for n in notes)
    assert cio.main(["--root", str(tmp_path), "--admit-held"]) == 1
    assert "REFUSING, 1 finding(s)" in capsys.readouterr().err


def test_a_report_the_rule_does_not_refuse_may_not_be_held(tmp_path: Path) -> None:
    """The held directory is for the reopening finding only; anything else is filed where the rule reads it."""
    commit = _build(tmp_path)
    _hold(tmp_path, commit, feature_diff=4e-5)
    findings = _findings(tmp_path)
    assert any(f"the rule does not refuse the reports under {cio.HELD_DIR}/ ({_HELD_RUN})" in f for f in findings), findings


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        # A larger difference than any admitted: holding it does not shelter the constant.
        ({"feature_diff": 4e-4}, "with the held reports counted: FEATURE_ABS_TOL = 0.0005 is 1.25x the largest committed measurement 4.000e-04"),
        ({"fresh_diff": 1.5e-4}, "with the held reports counted: PROBA_ABS_TOL = 0.0002 is 1.33x the largest committed measurement 1.500e-04"),
        # Rules 1 and 2 and the class comparison apply to a held run as to any other.
        ({"changed": 2}, f"run {_HELD_RUN}: dinov2-reextraction.json shows 2 predicted class(es) changed in gold"),
        ({"listed": False}, f"run {_HELD_RUN}: not in docs/CI-RUNS.json"),
        ({"record": False}, "held.json is missing"),
    ],
)
def test_holding_a_report_exempts_it_from_nothing_else(tmp_path: Path, kwargs: dict[str, Any], expected: str) -> None:
    commit = _build(tmp_path)
    _hold(tmp_path, commit, **kwargs)
    findings = _findings(tmp_path)
    assert any(expected in f for f in findings), findings


def test_a_held_digest_that_is_not_the_commit_s_is_refused(tmp_path: Path) -> None:
    commit = _build(tmp_path)
    directory = _hold(tmp_path, commit)
    provenance = json.loads((directory / cio.PROVENANCE).read_text())
    provenance["artifacts"]["data/artifact.json"] = "0" * 64
    _write(directory / cio.PROVENANCE, provenance)
    findings = _findings(tmp_path)
    assert any(f"run {_HELD_RUN}: data/artifact.json at {commit[:12]} does not have the digest the run recorded" in f for f in findings)
    # ... and the record, which carries each held file's digest, is stale with it.
    assert any("held.json is not what the committed reports and the rule give now" in f for f in findings)


def test_the_held_record_is_regenerated_not_typed(tmp_path: Path) -> None:
    import dinov2_observations as obs

    commit = _build(tmp_path)
    _hold(tmp_path, commit)
    path = tmp_path / cio.HELD_DIR / cio.HELD_RECORD
    record = json.loads(path.read_text())
    assert record["with_held_admitted"]["kinds"]["feature"]["machine_spread"] == {"factor": pytest.approx(10.0), "machines": 2}
    assert record["admitted_only"]["findings"] == [] and len(record["with_held_admitted"]["findings"]) == 1
    # Without the held run the rule is satisfied; without the admitted one the held run's
    # smaller difference is all there is, and the constants are looser than it supports.
    assert record["leave_one_run_out"][_HELD_RUN] == {"filed_under": cio.HELD_DIR, "rule_refuses": False, "findings": []}
    assert record["leave_one_run_out"][_RUN]["rule_refuses"] is True
    assert any("over 10x" in f for f in record["leave_one_run_out"][_RUN]["findings"])
    record["with_held_admitted"]["findings"] = []
    path.write_text(obs.render_held_record(record))
    assert any("held.json is not what the committed reports and the rule give now" in f for f in _findings(tmp_path))
    assert cio.main(["--root", str(tmp_path), "--write-held-record"]) == 0
    assert _findings(tmp_path) == []


def test_the_held_directory_holds_run_directories_and_the_record_only(tmp_path: Path) -> None:
    commit = _build(tmp_path)
    _hold(tmp_path, commit)
    _write(tmp_path / cio.HELD_DIR / "why.txt", "typed by hand")
    _write(tmp_path / cio.HELD_DIR / _HELD_RUN / "notes.txt", "typed by hand")
    findings = _findings(tmp_path)
    assert any(f"{cio.HELD_DIR}/ holds why.txt" in f for f in findings), findings
    assert any(f"run {_HELD_RUN}: unexpected file(s) notes.txt" in f for f in findings), findings


def test_a_run_is_admitted_or_held_not_both_and_a_record_needs_a_held_run(tmp_path: Path) -> None:
    commit = _build(tmp_path)
    directory = _hold(tmp_path, commit)
    subprocess.run(["cp", "-r", str(directory), str(tmp_path / cio.RUNS_DIR / _HELD_RUN)], check=True)
    findings = _findings(tmp_path)
    assert any(f"run(s) {_HELD_RUN} are filed under both" in f for f in findings), findings
    assert any("are the same bytes" in f for f in findings), findings
    subprocess.run(["rm", "-rf", str(tmp_path / cio.RUNS_DIR / _HELD_RUN), str(directory)], check=True)
    assert any("held.json records held reports and none is committed" in f for f in _findings(tmp_path))
    assert cio.main(["--root", str(tmp_path), "--write-held-record"]) == 1


def test_the_rule_does_not_read_the_held_directory(tmp_path: Path) -> None:
    """D164 changed no function the rule is made of: what `collect` reads is what it read."""
    import dinov2_observations as obs

    commit = _build(tmp_path)
    before = obs.collect(tmp_path)
    _hold(tmp_path, commit)
    assert obs.collect(tmp_path) == before
    assert all(not p.relative_to(tmp_path).as_posix().startswith(cio.HELD_DIR + "/") for p in obs.observation_files(tmp_path))
    assert [o.source for o in obs.collect_held(tmp_path)] == [
        f"{cio.HELD_DIR}/{_HELD_RUN}/dinov2-reextraction.json",
        f"{cio.HELD_DIR}/{_HELD_RUN}/dinov2-reextraction.json#gold",
        f"{cio.HELD_DIR}/{_HELD_RUN}/dinov2-reextraction.json#gold",
    ]


# --- this repository ------------------------------------------------------------------------------


def test_this_repository_s_committed_reports_pass() -> None:
    findings, _ = cio.check(_REPO)
    assert findings == []


def test_the_gate_reads_the_tolerances_the_reextraction_check_uses() -> None:
    import check_dinov2_reextraction as rex

    assert cio.tolerances(_REPO) == {
        "FEATURE_ABS_TOL": rex.FEATURE_ABS_TOL,
        "PROBA_ABS_TOL": rex.PROBA_ABS_TOL,
        "REPLAY_ABS_TOL": rex.REPLAY_ABS_TOL,
    }


def test_the_committed_reports_are_the_bytes_the_runs_uploaded_for_a_passing_run() -> None:
    """A run recorded as `success` whose re-extraction report does not say `pass` is not that run's."""
    runs = cio.observed_runs(json.loads((_REPO / cio.SNAPSHOT).read_text()))
    directories = sorted(p for base in (cio.RUNS_DIR, cio.HELD_DIR) for p in (_REPO / base).iterdir() if p.is_dir())
    assert len(directories) > 1
    for directory in directories:
        report = json.loads((directory / cio.REEXTRACTION).read_text())
        if runs[directory.name]["conclusion"] == "success":
            assert report["verdict"] == "pass" and report["failures"] == []


def test_makefile_wires_the_gate_into_validate() -> None:
    makefile = (_REPO / "Makefile").read_text()
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert " check-ci-observations" in validate
    assert "\tpython3 scripts/check_ci_observations.py\n" in makefile
    # D164: the form that reads the held reports too is a target of its own, and not a gate of
    # validate, which it would turn red for as long as a run is held.
    assert "check-ci-observations-admit-held:" in makefile
    assert "\tpython3 scripts/check_ci_observations.py --admit-held\n" in makefile
    assert "admit-held" not in validate


# --- job-log excerpts (D153) ---------------------------------------------------------------

_LOG_LINES = b"2000-01-01T00:00:00.0000000Z gate: REFUSING\n2000-01-01T00:00:01.0000000Z make: *** Error 1\n"


def _excerpt(root: Path, commit: str, *, run: str = _RUN, data: bytes = _LOG_LINES) -> Path:
    directory = root / cio.LOGS_DIR / run
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "validate-step.log").write_bytes(data)
    _write(directory / cio.EXCERPT_RECORD, {
        "run_id": int(run), "job": "validate", "head_sha": commit,
        "excerpt": {"file": "validate-step.log", "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()},
    })
    return directory


def test_an_excerpt_of_a_recorded_run_passes_and_is_named(tmp_path: Path) -> None:
    commit = _build(tmp_path)
    _excerpt(tmp_path, commit)
    findings, notes = cio.check(tmp_path)
    assert findings == []
    assert any(f"log excerpt of run {_RUN}, job validate" in n and "2 line(s)" in n for n in notes)


def test_an_excerpt_of_a_run_the_record_does_not_list_is_refused(tmp_path: Path) -> None:
    commit = _build(tmp_path)
    _excerpt(tmp_path, commit, run="78")
    assert any(f"run 78 is not in {cio.SNAPSHOT}" in f for f in _findings(tmp_path))


def test_an_excerpt_filed_for_another_commit_than_the_run_s_is_refused(tmp_path: Path) -> None:
    _build(tmp_path)
    _excerpt(tmp_path, "0" * 40)
    assert any("names 000000000000" in f for f in _findings(tmp_path))


def test_an_edited_excerpt_is_refused(tmp_path: Path) -> None:
    commit = _build(tmp_path)
    directory = _excerpt(tmp_path, commit)
    (directory / "validate-step.log").write_bytes(_LOG_LINES.replace(b"REFUSING", b"passing"))
    assert any("is not the bytes its excerpt.json records" in f for f in _findings(tmp_path))


def test_an_excerpt_with_no_record_a_wrong_run_or_a_stray_file_is_refused(tmp_path: Path) -> None:
    commit = _build(tmp_path)
    directory = _excerpt(tmp_path, commit)
    (directory / "notes.txt").write_text("typed by hand\n")
    assert any("holds notes.txt, which its excerpt.json does not name" in f for f in _findings(tmp_path))
    (directory / "notes.txt").unlink()
    record = json.loads((directory / cio.EXCERPT_RECORD).read_text())
    _write(directory / cio.EXCERPT_RECORD, {**record, "run_id": 78})
    assert any("names run 78, not the run it is filed under" in f for f in _findings(tmp_path))
    (directory / cio.EXCERPT_RECORD).unlink()
    assert any(f"has no {cio.EXCERPT_RECORD}" in f for f in _findings(tmp_path))


def test_this_repository_s_excerpt_holds_the_lines_d150_quotes() -> None:
    """D150 typed the gate's figures from a log; the lines are now a file (D153)."""
    directory = _REPO / cio.LOGS_DIR / "46609274616"
    text = (directory / "validate-check-deterministic.log").read_text()
    assert "data/ppi_coverage_surface_posthoc.json: of 14729 values on both sides, 14 float(s) differ (largest difference 2.600e-01)" in text
    assert "0 non-float value(s) differ, 0 path(s) are on one side only" in text
    assert text.count(": regenerates byte for byte") == 18
    assert "REFUSING, 1 of 19 generator(s) drifted and 0 of 1 numeric check(s) disagreed" in text
    record = json.loads((directory / cio.EXCERPT_RECORD).read_text())
    runs = cio.observed_runs(json.loads((_REPO / cio.SNAPSHOT).read_text()))
    assert runs[str(record["run_id"])] == {"head_sha": record["head_sha"], "conclusion": "failure"}
