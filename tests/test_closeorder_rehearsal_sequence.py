"""Controls for the close-order rehearsal sequence plan and its preflight. Runs no rehearsal."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any, cast

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import close_chain as cc  # noqa: E402
import closeorder_rehearsal_precondition_cascade as cascade  # noqa: E402
import closeorder_rehearsal_sequence as lane  # noqa: E402
import heldrun_rehearsal_execution_readiness as held_readiness  # noqa: E402
import waiver_rehearsal_chain as waiver_chain  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HEAD40 = "0" * 40
NO_DRIFT = {"stale": False, "programs": {"changed": [], "added": [], "removed": []}, "report_files": {"changed": [], "added": [], "removed": []}, "report_fingerprint_recorded": True}


def facts(**changes: Any) -> dict[str, Any]:
    """A checkout on which every record stands and a green exact-head log was supplied."""
    base: dict[str, Any] = {
        "head": HEAD40,
        "log_blockers": [],
        "dirty": [],
        "python": "3.11",
        "retake_order": {"order": [], "blocked": False, "why": "nothing is stale"},
        "close_chain_violations": [],
        "chain_problems": {},
        "post_delete_problems": [],
        "runbook_problems": [],
        "waiver_package_problems": [],
        "postdelete_package": {"verdict": "GO", "checks": []},
        "held_package_problems": [],
        "held_preflight_findings": [],
        "held_preflight_notes": [],
        "held_drift": copy.deepcopy(NO_DRIFT),
        "held_packet_findings": [],
        "held_fingerprinted_reports_that_are_waiver_artifacts": [],
        "cascade_packet_current": True,
    }
    base.update(changes)
    return base


def by_key(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row["key"]: row for row in result["steps"]}


def failing(row: dict[str, Any]) -> set[str]:
    return {control["id"] for control in row["controls"] if not control["holds"]}


MISSING_LOG = [{"id": "exact-head-validation-evidence-missing", "detail": "no canonical validation log was supplied"}]
STALE_HELD = {**NO_DRIFT, "stale": True}


def test_committed_plan_is_current_and_the_order_models_agree() -> None:
    assert lane.check(ROOT) == []
    committed = cast(dict[str, Any], json.loads((ROOT / lane.JSON_PATH).read_text()))
    assert committed["model_agreement"]["problems"] == []
    assert committed["execution"] == {"rehearsals_executed": [], "validation_executed": False, "network_used": False, "tracked_files_written_by_preflight": []}
    assert {"owner", "waiver", "held-run", "publication", "tag", "arXiv", "close"} <= set(committed["not_decided"])


def test_sequence_is_the_order_the_owning_programs_encode() -> None:
    rows = lane.steps()
    keys = [row["key"] for row in rows]
    assert keys == [
        lane.ADMISSION, lane.PREREQUISITES, lane.POST_DELETE, lane.RUNBOOK, lane.WAIVER_PACKAGE, lane.HELD, lane.FOLLOWERS, lane.FINAL_VALIDATION,
    ]  # fmt: skip
    step = {row["key"]: row for row in rows}
    assert [row["key"] for row in rows if row["kind"] == "rehearsal"] == list(lane.REHEARSALS)
    assert step[lane.POST_DELETE]["command"] == waiver_chain.BY_KEY[lane.POST_DELETE].command == "make waiver-followup-rehearse"
    assert step[lane.RUNBOOK]["command"] == waiver_chain.BY_KEY[lane.RUNBOOK].command == "make waiver-runbook-rehearse"
    assert step[lane.HELD]["command"] == held_readiness.HEAVY_COMMAND
    assert step[lane.POST_DELETE]["validation_bearing"] is True
    # Every dependency the close chain and the waiver chain name is carried, not retyped.
    for key in (lane.POST_DELETE, lane.RUNBOOK, lane.WAIVER_PACKAGE, lane.HELD):
        phase = next(phase for phase in cc.ORDER if phase.key == key)
        assert step[key]["close_chain_requires"] == list(phase.requires)
    assert step[lane.RUNBOOK]["waiver_chain_after"] == list(waiver_chain.BY_KEY[lane.RUNBOOK].after)
    assert step[lane.HELD]["depends_on"] == [lane.POST_DELETE, lane.RUNBOOK, lane.WAIVER_PACKAGE]
    assert step[lane.HELD]["two_commit_procedure"] == held_readiness.path_contract()
    assert step[lane.HELD]["commit_paths_exactly"] == list(held_readiness.RETAKE_PATHS)
    assert step[lane.POST_DELETE]["commit_paths_exactly"] == list(cc.FOLLOWUP)
    assert step[lane.RUNBOOK]["commit_paths_exactly"] == list(cc.OWNER)
    assert step[lane.WAIVER_PACKAGE]["commit_paths_exactly"] == list(cc.WAIVER_OWNER_PACKAGE)
    assert set(step[lane.PREREQUISITES]["records"]) == {"space-stats", "removal-patch", "cleanup-evidence", "followup-clone", "followup-github"}


def test_held_run_dependencies_separate_bytes_from_order() -> None:
    held = lane.held_dependencies()
    assert held["fingerprinted_programs_that_are_waiver_artifacts"] == []
    assert held["order_dependencies"] == [lane.POST_DELETE, lane.RUNBOOK, lane.WAIVER_PACKAGE]
    assert held["out_of_order_rule"]["label"] == lane.OUT_OF_ORDER_LABEL
    assert "does not complete" in held["out_of_order_rule"]["consequence"]


def test_model_problems_catch_a_reordered_or_weakened_sequence() -> None:
    rows = lane.steps()
    assert lane.model_problems(rows) == []
    position = {row["key"]: index for index, row in enumerate(rows)}

    swapped = copy.deepcopy(rows)
    a, b = position[lane.POST_DELETE], position[lane.RUNBOOK]
    swapped[a], swapped[b] = swapped[b], swapped[a]
    assert any("does not come before it" in problem for problem in lane.model_problems(swapped))

    jumped = copy.deepcopy(rows)
    jumped[position[lane.HELD]]["depends_on"] = []
    problems = lane.model_problems(jumped)
    assert any("close chain requires" in problem and lane.HELD in problem for problem in problems)
    assert any("upstream preconditions" in problem for problem in problems)

    uncontrolled = copy.deepcopy(rows)
    uncontrolled[position[lane.RUNBOOK]]["preflight_controls"].remove(lane.C_UPSTREAM)
    assert any("without the upstream-order control" in problem for problem in lane.model_problems(uncontrolled))

    no_final = copy.deepcopy(rows)[:-1]
    assert any("fresh exact-head validation" in problem for problem in lane.model_problems(no_final))

    result = lane.evaluate_preflight(facts(), jumped)
    assert result["verdict"] == lane.NO_GO
    assert lane.preflight_exit(result, None) == 2


def test_nothing_owed_only_when_every_record_stands_and_the_log_is_green() -> None:
    result = lane.evaluate_preflight(facts())
    assert result["nothing_owed"] is True
    assert result["next_step"] is None
    assert {row["state"] for row in result["steps"]} == {"complete"}
    assert lane.preflight_exit(result, None) == 0


def test_post_delete_is_no_go_without_a_green_exact_head_log() -> None:
    owed = ["`make validate` was not part of the run"]
    result = lane.evaluate_preflight(facts(post_delete_problems=owed, log_blockers=MISSING_LOG))
    assert result["next_step"] == lane.POST_DELETE
    assert result["verdict"] == lane.NO_GO
    assert result["blocking_controls"] == [lane.C_LOG]
    assert lane.preflight_exit(result, None) == 1
    for blockers in (
        cascade.validation_log_blockers("not a validation log\n", current_head=HEAD40),
        [{"id": "exact-head-validation-red", "detail": "the validation command exited 2"}],
        [{"id": "validation-not-exact-head", "detail": "the log's head is not the commit being admitted"}],
    ):
        assert blockers
        refused = lane.evaluate_preflight(facts(post_delete_problems=owed, log_blockers=blockers))
        assert refused["verdict"] == lane.NO_GO
    admitted = lane.evaluate_preflight(facts(post_delete_problems=owed))
    assert admitted["next_step"] == lane.POST_DELETE
    assert admitted["verdict"] == lane.GO
    assert lane.preflight_exit(admitted, lane.POST_DELETE) == 0
    assert lane.preflight_exit(admitted, lane.RUNBOOK) == 1


@pytest.mark.parametrize(
    ("change", "control"),
    [
        ({"dirty": [" M Makefile"]}, lane.C_CLEAN),
        ({"python": "3.12"}, lane.C_PYTHON),
        ({"retake_order": {"order": [], "blocked": True, "why": "each needs the other"}}, lane.C_ORDER),
        ({"close_chain_violations": ["a phase precedes a record it requires"]}, lane.C_ORDER),
        ({"postdelete_package": {"verdict": "NO-GO", "checks": [{"check": "free disk", "answer": "FAILS", "detail": "x"}]}}, lane.C_POSTDELETE_PACKAGE),
        ({"chain_problems": {"removal-patch": ["the patch is of other bytes"]}}, lane.C_UPSTREAM),
    ],
)
def test_each_post_delete_control_refuses_alone(change: dict[str, Any], control: str) -> None:
    result = lane.evaluate_preflight(facts(post_delete_problems=["stale"], **change))
    row = by_key(result)[lane.POST_DELETE]
    assert control in failing(row)
    assert row["start"] == lane.NO_GO


def test_a_prerequisite_that_could_not_be_asked_is_not_current() -> None:
    reason = f"{waiver_chain.CANNOT_ASK}: the probe did not start in this interpreter"
    result = lane.evaluate_preflight(facts(chain_problems={"space-stats": [reason]}, post_delete_problems=["stale"]))
    assert result["next_step"] == lane.PREREQUISITES
    assert set(result["blocking_controls"]) == {lane.C_ASKABLE, lane.C_PREREQ}
    assert result["verdict"] == lane.NO_GO
    # A stale record outside the prerequisites (a downstream snapshot) does not block a rehearsal.
    downstream = lane.evaluate_preflight(facts(chain_problems={"paper-stamp": ["due"]}))
    assert downstream["nothing_owed"] is True


def test_later_records_are_provisional_while_post_delete_is_owed() -> None:
    result = lane.evaluate_preflight(facts(post_delete_problems=["`make validate` was not part of the run"]))
    rows = by_key(result)
    assert rows[lane.RUNBOOK]["state"] == "provisional"
    assert rows[lane.WAIVER_PACKAGE]["state"] == "provisional"
    assert rows[lane.RUNBOOK]["record_stands"] is True
    assert failing(rows[lane.RUNBOOK]) == {lane.C_UPSTREAM}
    assert rows[lane.FINAL_VALIDATION]["state"] == "provisional"


def test_held_run_retake_cannot_jump_the_waiver_steps() -> None:
    result = lane.evaluate_preflight(
        facts(
            post_delete_problems=["`make validate` was not part of the run"],
            held_drift=STALE_HELD,
            held_preflight_findings=["upstream close-order precondition `post-delete-rehearsal` does not stand"],
        )
    )
    held = by_key(result)[lane.HELD]
    assert held["state"] == "owed"
    assert held["start"] == lane.NO_GO
    assert {lane.C_UPSTREAM, lane.C_HELD_PREFLIGHT} <= failing(held)
    assert held["a_retake_now_would_be"] == lane.OUT_OF_ORDER_LABEL
    assert lane.preflight_exit(result, lane.HELD) == 1
    # A packet made fresh out of order reads current but does not complete the step.
    fresh_out_of_order = lane.evaluate_preflight(facts(post_delete_problems=["`make validate` was not part of the run"]))
    jumped = by_key(fresh_out_of_order)[lane.HELD]
    assert jumped["state"] == "provisional"
    assert jumped["a_retake_now_would_be"] == lane.OUT_OF_ORDER_LABEL


def test_held_run_is_go_only_in_order_with_its_own_preflight() -> None:
    in_order = lane.evaluate_preflight(facts(held_drift=STALE_HELD, log_blockers=MISSING_LOG))
    assert in_order["next_step"] == lane.HELD
    assert in_order["verdict"] == lane.GO
    assert "a_retake_now_would_be" not in by_key(in_order)[lane.HELD]
    refused = lane.evaluate_preflight(facts(held_drift=STALE_HELD, held_preflight_findings=["no run is held"]))
    assert refused["verdict"] == lane.NO_GO
    assert refused["blocking_controls"] == [lane.C_HELD_PREFLIGHT]
    stale_package = lane.evaluate_preflight(facts(held_drift=STALE_HELD, held_package_problems=["the package is stale"]))
    assert stale_package["blocking_controls"] == [lane.C_HELD_PACKAGE]


def test_the_sequence_ends_in_followers_and_a_fresh_log_of_the_last_head() -> None:
    followers = lane.evaluate_preflight(facts(cascade_packet_current=False))
    assert followers["next_step"] == lane.FOLLOWERS
    assert followers["verdict"] == lane.GO
    # The admission log is of an earlier head: after the rehearsal commits it no longer answers.
    stale_log = [{"id": "validation-not-exact-head", "detail": "the log's head is not the commit being admitted"}]
    final = lane.evaluate_preflight(facts(log_blockers=stale_log))
    assert final["next_step"] == lane.FINAL_VALIDATION
    assert final["verdict"] == lane.NO_GO
    assert final["blocking_controls"] == [lane.C_LOG_FINAL]
    assert final["nothing_owed"] is False


def test_preflight_names_but_never_runs_the_heavyweight_commands() -> None:
    result = lane.evaluate_preflight(facts())
    assert result["commands_this_preflight_does_not_run"] == ["make waiver-followup-rehearse", "make waiver-runbook-rehearse", held_readiness.HEAVY_COMMAND, "make validate"]
    source = (ROOT / "scripts/closeorder_rehearsal_sequence.py").read_text()
    for forbidden in ("rehearse_in_history(", "rehearse_runbook(", "rehearse_removal", "subprocess.run([\"make\"", "os.system"):
        assert forbidden not in source
    assert source.count("subprocess.run(") == 1  # the one `git` helper


def test_live_preflight_without_a_log_refuses_on_this_checkout() -> None:
    result = lane.evaluate_preflight(lane.live_facts(ROOT, None))
    assert result["model_problems"] == []
    assert result["verdict"] == lane.NO_GO or result["nothing_owed"] is False
    assert by_key(result)[lane.ADMISSION]["start"] == lane.NO_GO
    assert by_key(result)[lane.HELD]["fingerprinted_reports_that_are_waiver_artifacts"] == []
    assert result["not_decided"] == list(lane.NOT_DECIDED)
