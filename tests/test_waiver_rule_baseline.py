"""D211: the post-delete rehearsal's rule for which test files may fail, as a function of a baseline.

Every observation here is synthetic or is read from a file under docs/observations/. No test
runs a rehearsal, and none makes the committed record current: that takes the long run.
"""

from __future__ import annotations

import copy
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import history_waiver_cleanup as hwc  # noqa: E402
import history_waiver_followup as hwf  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent
_RUNS = _REPO / "docs" / "observations" / "waiver-rehearsal"
_GATES = sorted((*hwf.SNAPSHOT_GATES, "test"))
_REQUIRED = list(hwf.REQUIRED_SNAPSHOT_TESTS)
_FOURTH = list(hwf.CONDITIONAL_SNAPSHOT_TESTS)


def test_the_names_are_d149s_four_split_into_three_required_and_one_conditional() -> None:
    assert sorted((*hwf.REQUIRED_SNAPSHOT_TESTS, *hwf.CONDITIONAL_SNAPSHOT_TESTS)) == sorted(hwf.SNAPSHOT_TESTS)
    assert _FOURTH == ["tests/test_hf_dry_run.py"] and len(_REQUIRED) == 3
    assert all((_REPO / t).is_file() for t in hwf.SNAPSHOT_TESTS)
    assert not hasattr(hwf, "validate_verdict")  # the unmerged rule's name; this is not that rule


def test_the_expected_files_follow_the_baseline_and_nothing_is_expected_without_one() -> None:
    assert hwf.expected_test_files([]) == sorted(_REQUIRED)
    assert hwf.expected_test_files(_FOURTH) == sorted(hwf.SNAPSHOT_TESTS)  # D149's four, when the fourth already fails
    assert hwf.expected_test_files(None) is None
    assert hwf.expected_test_files(["tests/test_other.py"]) is None  # the baseline asks the conditional files only
    assert hwf.expected_test_files([_REQUIRED[0]]) is None


@pytest.mark.parametrize(
    ("what", "targets", "files", "written", "baseline", "holds"),
    [
        ("the wave left the plan's derived half alone: three fail", _GATES, _REQUIRED, [], [], True),
        ("the wave moved the derived half before the rehearsal: four fail, as in every record D149 was written for", _GATES, [*_REQUIRED, *_FOURTH], [], _FOURTH, True),
        ("the fourth fails only after the removal: the removal reached the derived half, or something else did", _GATES, [*_REQUIRED, *_FOURTH], [], [], False),
        ("the fourth failed before and passes after: a gate that stopped looking", _GATES, _REQUIRED, [], _FOURTH, False),
        ("a required file passes", _GATES, _REQUIRED[1:], [], [], False),
        ("a fifth file fails", _GATES, [*_REQUIRED, "tests/test_ci_runs_status.py"], [], [], False),
        ("a gate that is not a snapshot gate fails", [*_GATES, "typecheck"], _REQUIRED, [], [], False),
        ("a snapshot gate passes", _GATES[1:], _REQUIRED, [], [], False),
        ("a tracked file is written", _GATES, _REQUIRED, ["docs/HANDOFF.md"], [], False),
        ("no baseline was observed", _GATES, _REQUIRED, [], None, False),
        ("no baseline was observed and four fail: D149's list alone no longer decides", _GATES, [*_REQUIRED, *_FOURTH], [], None, False),
    ],
)
def test_the_rule_on_synthetic_observations(what: str, targets: list[str], files: list[str], written: list[str], baseline: list[str] | None, holds: bool) -> None:
    assert hwf.removal_leaves_only_the_snapshots(targets, files, written, baseline) is holds, what


@pytest.mark.parametrize(
    ("observed", "reads_as"),
    [
        ({"exit": 0, "pytest": ["23 passed, 1 skipped"], "test_files_failed": [], "changed": []}, []),
        ({"exit": 1, "pytest": ["1 failed, 22 passed"], "test_files_failed": _FOURTH, "changed": []}, _FOURTH),
        ({"exit": 2, "pytest": [], "test_files_failed": [], "changed": []}, None),  # interrupted, or a collection error
        ({"exit": 0, "pytest": [], "test_files_failed": [], "changed": []}, None),  # no summary line: not seen to end
        ({"exit": 1, "pytest": ["1 failed"], "test_files_failed": [], "changed": []}, None),  # failed, and no file named
        ({"exit": 0, "pytest": ["1 passed"], "test_files_failed": _FOURTH, "changed": []}, None),  # passed, and a file named
        ({"exit": 0, "pytest": ["1 passed"], "test_files_failed": [], "changed": ["?? stray"]}, None),  # the run wrote into the clone
        (None, None),
    ],
)
def test_a_baseline_is_read_only_from_a_run_that_ended_as_a_pytest_run_ends(observed: Any, reads_as: list[str] | None) -> None:
    assert hwf.baseline_failed_of(observed) == reads_as


def _record(baseline: list[str], files: list[str], ok: bool) -> dict[str, Any]:
    return {
        "validate_ran": True,
        "steps": [
            {"step": hwf.BASELINE_STEP, "ok": True, "observed": {"exit": 1 if baseline else 0, "pytest": ["x"], "test_files_failed": baseline, "changed": []}},
            {
                "step": hwf.VALIDATE_STEP, "ok": ok,
                "observed": {"targets_failed": _GATES, "test_files_failed": files, "also_changed": [], "baseline_test_files_failed": baseline, "expected_test_files": hwf.expected_test_files(baseline)},
            },
        ],
    }  # fmt: skip


def test_the_check_reads_a_record_again_by_the_rule_and_not_by_its_own_answer() -> None:
    assert hwf.rule_problems(_record([], _REQUIRED, True)) == []
    assert hwf.rule_problems(_record(_FOURTH, [*_REQUIRED, *_FOURTH], True)) == []
    assert hwf.rule_problems(_record([], _REQUIRED[1:], False)) == []  # a run that did not hold and says so: the step's own flag refuses it
    (said,) = hwf.rule_problems(_record([], [*_REQUIRED, *_FOURTH], True))  # an answer edited to "held"
    assert "says does not hold" in said
    (said,) = hwf.rule_problems(_record([], _REQUIRED, False))
    assert "says holds" in said
    moved = _record([], _REQUIRED, True)
    moved["steps"][1]["observed"]["expected_test_files"] = sorted(hwf.SNAPSHOT_TESTS)
    assert any("not the ones D211 gives" in p for p in hwf.rule_problems(moved))
    edited = _record([], _REQUIRED, True)  # a baseline step whose run did not end: nothing is expected, so nothing holds
    edited["steps"][0]["observed"]["exit"] = 2
    assert hwf.rule_problems(edited)
    without = copy.deepcopy(_record([], _REQUIRED, True))
    del without["steps"][0]
    (said,) = hwf.rule_problems(without)
    assert "D149's typed list" in said and "waiver-followup-rehearse" in said
    assert hwf.rule_problems({"validate_ran": False, "steps": []}) == []
    assert hwf.rule_problems({"validate_ran": True, "steps": []})


def test_the_thirteenth_integrations_two_full_runs_are_on_file_and_neither_is_a_record_of_this_rule() -> None:
    """The runs D211 rests on. Both were decided by D149's list and did not hold; both are kept
    as they were written. What the rule would say of them depends on a baseline neither observed."""
    first, second = (json.loads((_RUNS / name).read_text())["removal_rehearsal"] for name in ("w13-integration-run-1-34be031.json", "w13-integration-run-2-8169b5e.json"))
    for run in (first, second):
        assert run["validate_ran"] and not run["all_ok"]
        assert [s["step"] for s in run["steps"] if not s["ok"]] == [hwf.VALIDATE_STEP]  # the removal itself did what it says
        assert any("D149's typed list" in p for p in hwf.rule_problems(run))
    seen = second["steps"][-1]["observed"]
    assert sorted(seen["targets_failed"]) == _GATES and seen["test_files_failed"] == sorted(_REQUIRED) and not seen["also_changed"]
    assert hwf.removal_leaves_only_the_snapshots(seen["targets_failed"], seen["test_files_failed"], seen["also_changed"], []) is True
    assert hwf.removal_leaves_only_the_snapshots(seen["targets_failed"], seen["test_files_failed"], seen["also_changed"], _FOURTH) is False
    seen = first["steps"][-1]["observed"]  # a gate and a file of the commit's own: refused under every baseline
    for baseline in ([], _FOURTH):
        assert hwf.removal_leaves_only_the_snapshots(seen["targets_failed"], seen["test_files_failed"], seen["also_changed"], baseline) is False


def test_the_committed_record_is_refused_until_a_full_rehearsal_under_this_rule_replaces_it() -> None:
    """Not a claim that the record is current. While it is the record D149's list decided, the
    offline check names it; once a record of this rule is committed, the rule must agree with it."""
    rehearsal = hwf.load(_REPO)["removal_rehearsal"]
    problems = hwf.rule_problems(rehearsal)
    if any(s["step"] == hwf.BASELINE_STEP for s in rehearsal["steps"]):
        assert problems == []
    else:
        assert len(problems) == 1 and "D149's typed list" in problems[0]


def test_a_narrowed_probe_is_never_the_record(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    probe = {**_record([], _REQUIRED, True), "validate_ran": False, "validate_narrowed_to": {"targets": list(hwf.SNAPSHOT_GATES), "test_files": list(hwf.SNAPSHOT_TESTS)}}
    probe |= {"observed_at": "x", "head_commit": "0" * 40, "worktree_clean": True, "python": "3", "generated_by": "t", "scratch_remote_refs": 1, "refs_deleted_on_the_scratch_remote": [], "all_ok": True, "removal_inputs_sha256": "0" * 64}
    for s in probe["steps"]:
        s.setdefault("expect", "e")
    for path in (hwc.SCAN_PATH, hwc.PRIVACY_DOC, hwc.HANDOFF_DOC, hwc.DECISIONS_DOC):  # what the check reads of a checkout
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_REPO / path, tmp_path / path)
    hwf.write(tmp_path, {"schema": 1, "clone": None, "github": None, "removal_rehearsal": probe})
    assert hwf.check(tmp_path) == 1
    assert "narrowed probe, not a rehearsal" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        hwf.main(["--root", str(tmp_path), "rehearse-removal", "--narrow"])  # needs a path


def test_the_one_narrowed_probe_on_file_is_a_probe_and_reads_as_the_rule_reads_it() -> None:
    """D211's only real observation under its rule: two gates and four files, not `make validate`.
    It is held to what it is. It makes no record current and the head it was taken on is red."""
    probe = json.loads((_RUNS / "w14-narrowed-probe-25ca148.json").read_text())
    assert probe["validate_narrowed_to"] == {"targets": list(hwf.SNAPSHOT_GATES), "test_files": list(hwf.SNAPSHOT_TESTS)}
    assert probe["validate_ran"] is False and probe["validate_requested"] is False and probe["worktree_clean"]
    by_name = {s["step"]: s for s in probe["steps"]}
    assert hwf.VALIDATE_STEP not in by_name  # no full run is in it
    baseline = hwf.baseline_failed_of(by_name[hwf.BASELINE_STEP]["observed"])
    seen = by_name[hwf.NARROWED_STEP]["observed"]
    assert seen["baseline_test_files_failed"] == baseline and seen["expected_test_files"] == hwf.expected_test_files(baseline)
    assert hwf.removal_leaves_only_the_snapshots(seen["targets_failed"], seen["test_files_failed"], seen["also_changed"], baseline) is by_name[hwf.NARROWED_STEP]["ok"]
    assert probe["all_ok"] == all(s["ok"] for s in probe["steps"])
    assert probe != hwf.load(_REPO)["removal_rehearsal"]  # and it is not the record



def test_after_the_removal_a_record_with_no_baseline_is_not_asked_for_again_and_a_wrong_answer_still_is() -> None:
    """D222. The tree the rehearsal validates has an empty waiver table and holds the record the
    rehearsal started from. Before the removal nothing is dropped."""
    old = json.loads((_RUNS / "w12-committed-record-6124d48.json").read_text())
    old = old.get("removal_rehearsal", old)
    assert hwf.rule_problems(old) == [hwf.NO_BASELINE_PROBLEM]
    assert hwf.rule_problems_in_checkout(old, removal_made=False) == [hwf.NO_BASELINE_PROBLEM]
    assert hwf.rule_problems_in_checkout(old, removal_made=True) == []
    edited = _record([], [*_REQUIRED, *_FOURTH], True)  # an answer edited to "held"
    for made in (False, True):
        (said,) = hwf.rule_problems_in_checkout(edited, removal_made=made)
        assert "says does not hold" in said
    assert hwf.rule_problems_in_checkout({"validate_ran": True, "steps": []}, removal_made=True)  # no validate step at all


def test_the_fourteenth_integrations_first_full_run_is_on_file_and_did_not_hold_for_the_record_it_started_from() -> None:
    """The first full run under D211's rule, at 94ca359, kept as written. It observed a baseline,
    the removal did what it says, and one file beyond the three failed after it: this record's
    own test, on the record D149's list decided. The rule reads the run as the run reads itself."""
    run = json.loads((_RUNS / "w14-integration-run-1-94ca359.json").read_text())["removal_rehearsal"]
    assert run["head_commit"].startswith("94ca359") and run["validate_ran"] and not run["all_ok"]
    assert [s["step"] for s in run["steps"] if not s["ok"]] == [hwf.VALIDATE_STEP]
    assert hwf.baseline_failed_of({s["step"]: s for s in run["steps"]}[hwf.BASELINE_STEP]["observed"]) == []
    seen = run["steps"][-1]["observed"]
    assert sorted(seen["targets_failed"]) == _GATES and not seen["also_changed"]
    assert seen["test_files_failed"] == sorted([*_REQUIRED, "tests/test_history_waiver_followup.py"])
    assert seen["expected_test_files"] == sorted(_REQUIRED)
    assert hwf.rule_problems(run) == []  # recorded as not held, and the rule says so too
