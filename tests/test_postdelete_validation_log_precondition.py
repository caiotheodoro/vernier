"""Focused controls for the validation-bearing post-delete rehearsal log precondition."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any, cast

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import closeorder_rehearsal_precondition_cascade as admission
import history_waiver_followup as hwf
import postdelete_validation_log_precondition as lane
import validation_log

ROOT = Path(__file__).resolve().parent.parent
REHEARSED = "1" * 40
SCRATCH = "2" * 40
D211_TARGETS = (*hwf.SNAPSHOT_GATES, "test")


def made_log(
    *,
    rc: str = "2",
    head: str = SCRATCH,
    worktree: str = "clean",
    command: str = "make -k validate",
    python: str = "Python 3.11.18",
    cwd: str = "/tmp/vernier-waiver-removal-abc123/work",
    start: str = "2026-12-09T00:05:00Z",
    targets: tuple[str, ...] = D211_TARGETS,
    tests: tuple[str, ...] = hwf.REQUIRED_SNAPSHOT_TESTS,
) -> str:
    body = "".join(f"FAILED {name}::test_made_up - AssertionError\n" for name in tests)
    body += "===== 3 failed, 10 passed in 1.00s =====\n" if tests else "===== 10 passed in 1.00s =====\n"
    body += "".join(f"make: *** [Makefile:1: {target}] Error 1\n" for target in targets)
    return (
        f"validation-log-v2 start={start} head={head} python={python} python_executable=/opt/venv/bin/python3 "
        f"cwd={cwd} worktree={worktree} command={command}\n{body}validation-log-v2 rc={rc} end=2026-12-09T01:00:00Z\n"
    )


def made_record(log: str, *, baseline_failed: tuple[str, ...] = ()) -> dict[str, Any]:
    """A made-up validation-bearing record whose validate step is what the rehearsal would write of `log`."""
    derived = lane.derived_from_log(log)
    baseline = sorted(baseline_failed)
    fields = validation_log.parse_provenance(log) or {}
    ok = hwf.removal_leaves_only_the_snapshots(derived["targets_failed"], derived["test_files_failed"], [], baseline)
    steps = [
        {
            "step": hwf.BASELINE_STEP,
            "expect": "",
            "observed": {"asked": list(hwf.CONDITIONAL_SNAPSHOT_TESTS), "exit": 1 if baseline else 0, "pytest": ["1 passed"], "test_files_failed": baseline, "changed": []},
            "ok": True,
        },
        {"step": hwf.COMMIT_STEP, "expect": "", "observed": {"exit": 0, "clean": True}, "ok": True},
        {
            "step": hwf.VALIDATE_STEP,
            "expect": "",
            "observed": {
                "exit": int(fields.get("rc", "2")),
                "pytest": derived["pytest"],
                "targets_failed": derived["targets_failed"],
                "test_files_failed": derived["test_files_failed"],
                "also_changed": [],
                "baseline_test_files_failed": baseline,
                "expected_test_files": hwf.expected_test_files(baseline),
                "rule": hwf.RULE,
                "log_sha256": lane.sha256_bytes(log.encode()),
            },
            "ok": ok,
        },
    ]
    return {
        "removal_rehearsal": {
            "generated_by": lane.REHEARSAL_GENERATED_BY,
            "observed_at": "2026-12-09T00:00:00Z",
            "head_commit": REHEARSED,
            "removal_inputs_sha256": "4" * 64,
            "worktree_clean": True,
            "python": "3.11.18",
            "validate_requested": True,
            "steps": steps,
            "all_ok": all(s["ok"] for s in steps),
            "validate_ran": True,
        }
    }


def ids(findings: list[dict[str, str]]) -> set[str]:
    return {row["id"] for row in findings}


def committed() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((ROOT / lane.JSON_PATH).read_text()))


def test_committed_packet_is_byte_current() -> None:
    assert lane.check_problems(ROOT) == []


def test_packet_gap_is_the_committed_records_own_and_claims_no_execution() -> None:
    report = committed()
    record = json.loads((ROOT / hwf.REPORT_JSON).read_text())["removal_rehearsal"]
    state = report["committed_record"]
    assert state["sha256"] == lane.sha256_bytes((ROOT / hwf.REPORT_JSON).read_bytes())
    assert state["validate_ran"] == record["validate_ran"]
    assert report["current_gap"]["validation_bearing_record_committed"] == (not state["gap"])
    if not record["validate_ran"]:
        assert "record-validation-bearing" in ids(report["current_gap"]["findings"])
    assert report["execution"] == {"rehearsal_executed": False, "validation_executed": False, "network_used": False, "tracked_files_written": [str(lane.JSON_PATH), str(lane.MD_PATH)]}
    assert "waiver" in report["not_decided"] and "close" in report["not_decided"]


def test_carried_validation_rows_are_never_a_validation_bearing_record() -> None:
    log = made_log()
    source = made_record(log)["removal_rehearsal"]
    retake = {**copy.deepcopy(source), "generated_by": "scripts/history_waiver_followup.py rehearse-removal", "validate_requested": False, "validate_ran": False, "head_commit": "3" * 40}
    retake["steps"] = [s for s in retake["steps"] if s["step"] not in hwf.CARRIED_VALIDATION_STEPS]
    composite = hwf.with_carried_validation(retake, source)
    assert hwf.CARRIED_VALIDATION in composite
    reading = lane.read_log(log, {"removal_rehearsal": composite})
    assert reading["classification"] == "refused"
    assert "record-validation-bearing" in ids(reading["record_findings"])


def test_every_kept_log_satisfies_the_properties_and_none_is_laundered() -> None:
    rows = lane.preserved_controls(ROOT)
    assert rows, "the kept logs are the real-bytes control of this lane"
    for row in rows:
        assert row["record_findings"] == [] and row["log_findings"] == [], row["log"]
        assert row["classification"] == "validation-bearing-does-not-hold", row["log"]
        assert row["record_all_ok"] is False and row["d211_holds"] is False
    assert committed()["preserved_log_controls"]["rows"] == rows


def test_one_changed_byte_of_a_kept_log_is_refused_by_digest() -> None:
    rel = lane.preserved_logs(ROOT)[0]
    record = json.loads((ROOT / rel.with_name(rel.name[: -len(lane.PRESERVED_LOG_SUFFIX)] + ".json")).read_text())
    text = (ROOT / rel).read_text()
    lines = text.splitlines(keepends=True)
    tampered = lines[0] + lines[1] + " \n" + "".join(lines[2:])
    reading = lane.read_log(tampered, record)
    assert reading["classification"] == "refused"
    assert ids(reading["log_findings"]) == {"digest-as-recorded"}


def test_a_made_log_with_exactly_d211s_failures_holds() -> None:
    log = made_log()
    reading = lane.read_log(log, made_record(log), integration_head=REHEARSED)
    assert reading["record_findings"] == [] and reading["log_findings"] == []
    assert reading["classification"] == "validation-bearing-and-holds"


def test_conditional_file_follows_the_baseline_in_both_directions() -> None:
    four = (*hwf.REQUIRED_SNAPSHOT_TESTS, *hwf.CONDITIONAL_SNAPSHOT_TESTS)
    log = made_log(tests=four)
    assert lane.read_log(log, made_record(log, baseline_failed=hwf.CONDITIONAL_SNAPSHOT_TESTS))["classification"] == "validation-bearing-and-holds"
    assert lane.read_log(log, made_record(log))["classification"] == "validation-bearing-does-not-hold"
    three = made_log()
    assert lane.read_log(three, made_record(three, baseline_failed=hwf.CONDITIONAL_SNAPSHOT_TESTS))["classification"] == "validation-bearing-does-not-hold"


def test_an_extra_failing_file_or_target_does_not_hold() -> None:
    for log in (made_log(tests=(*hwf.REQUIRED_SNAPSHOT_TESTS, "tests/test_other.py")), made_log(targets=(*D211_TARGETS, "typecheck"))):
        reading = lane.read_log(log, made_record(log))
        assert reading["log_findings"] == []
        assert reading["classification"] == "validation-bearing-does-not-hold"


def test_the_verdict_is_read_from_the_bytes_not_from_the_records_ok() -> None:
    log = made_log(tests=(*hwf.REQUIRED_SNAPSHOT_TESTS, "tests/test_other.py"))
    record = made_record(log)
    reh = record["removal_rehearsal"]
    reh["steps"][-1]["ok"] = True
    reh["all_ok"] = True
    reading = lane.read_log(log, record)
    assert reading["classification"] == "refused"
    assert "record-rule-consistent" in ids(reading["record_findings"])


@pytest.mark.parametrize(
    ("change", "finding"),
    [
        ({"command": "make validate"}, "command-exact"),
        ({"worktree": "dirty"}, "worktree-clean"),
        ({"python": "Python 3.12.1"}, "python-3-11-as-recorded"),
        ({"python": "Python 3.11.9"}, "python-3-11-as-recorded"),
        ({"head": REHEARSED}, "head-is-scratch-commit"),
        ({"cwd": "/home/operator/vernier"}, "cwd-is-scratch-clone"),
        ({"start": "2026-12-08T23:00:00Z"}, "started-after-rehearsal"),
    ],
)
def test_each_envelope_property_refuses_alone(change: dict[str, str], finding: str) -> None:
    good = made_log()
    bad = made_log(**change)  # type: ignore[arg-type]
    record = made_record(good)
    record["removal_rehearsal"]["steps"][-1]["observed"]["log_sha256"] = lane.sha256_bytes(bad.encode())
    reading = lane.read_log(bad, record)
    assert reading["classification"] == "refused"
    assert ids(reading["log_findings"]) == {finding}


def test_the_integration_head_is_never_the_rehearsal_logs_head() -> None:
    log = made_log()
    reading = lane.read_log(log, made_record(log), integration_head=SCRATCH)
    assert reading["classification"] == "refused"
    assert ids(reading["log_findings"]) == {"head-is-scratch-commit"}


def test_a_green_admission_log_is_refused_as_a_rehearsal_log_and_the_reverse() -> None:
    green = made_log(rc="0", head=REHEARSED, command="make validate", cwd="/home/operator/vernier", targets=(), tests=())
    assert admission.validation_log_blockers(green, current_head=REHEARSED) == []
    record = made_record(made_log())
    reading = lane.read_log(green, record, integration_head=REHEARSED)
    assert reading["classification"] == "refused"
    assert {"command-exact", "head-is-scratch-commit", "cwd-is-scratch-clone", "rc-as-recorded", "rc-nonzero", "digest-as-recorded"} <= ids(reading["log_findings"])
    rehearsal = made_log()
    assert {"exact-head-validation-red", "validation-not-exact-head"} <= {row["id"] for row in admission.validation_log_blockers(rehearsal, current_head=REHEARSED)}


def test_a_zero_exit_cannot_be_a_rehearsal_log_even_when_recorded() -> None:
    log = made_log(rc="0", targets=(), tests=())
    reading = lane.read_log(log, made_record(log))
    assert reading["classification"] == "refused"
    assert "rc-nonzero" in ids(reading["log_findings"])


def test_a_malformed_envelope_is_refused_before_anything_else() -> None:
    log = made_log()
    reading = lane.read_log(log.split("\n", 1)[1], made_record(log))
    assert reading["classification"] == "refused"
    assert ids(reading["log_findings"]) == {"envelope-canonical"}


def test_verify_log_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    holds = made_log()
    fails = made_log(targets=(*D211_TARGETS, "typecheck"))
    for name, log, record, expected in (("holds", holds, made_record(holds), 0), ("fails", fails, made_record(fails), 1), ("refused", holds, made_record(fails), 2)):
        (tmp_path / f"{name}.log").write_text(log)
        (tmp_path / f"{name}.json").write_text(json.dumps(record))
        assert lane.main(["--root", str(ROOT), "--verify-log", str(tmp_path / f"{name}.log"), "--record", str(tmp_path / f"{name}.json")]) == expected
        assert json.loads(capsys.readouterr().out)["classification"] in lane.CLASSIFICATIONS
    assert lane.main(["--root", str(ROOT), "--verify-log", str(tmp_path / "absent.log")]) == 2


def test_the_committed_record_cannot_be_read_with_a_kept_log_of_another_run() -> None:
    rel = lane.preserved_logs(ROOT)[0]
    reading = lane.read_log((ROOT / rel).read_text(), json.loads((ROOT / hwf.REPORT_JSON).read_text()))
    record = json.loads((ROOT / hwf.REPORT_JSON).read_text())["removal_rehearsal"]
    if not record["validate_ran"]:
        assert reading["classification"] == "refused"


def test_generated_page_names_no_snapshot_file_and_states_its_limits() -> None:
    page = (ROOT / lane.MD_PATH).read_text()
    assert "AVAILABILITY" not in page and "HF-PUBLISH-PLAN" not in page
    assert "This packet executes nothing." in page
    assert "not a rehearsal, not validation evidence and not an admission" in page
