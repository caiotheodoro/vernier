"""Controls for the wave-29 circular validation/rehearsal breaker model.

Nothing here runs a rehearsal, `make validate` or a gate over the tree. The live tests assert
relations between committed facts and the plan, not the debt of one commit, so they do not
move when integration repairs a link.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import circular_validation_rehearsal_breaker as lane  # noqa: E402
import closeorder_rehearsal_precondition_cascade as cascade  # noqa: E402
import heldrun_rehearsal_execution_readiness as held_readiness  # noqa: E402
import history_waiver_followup as followup  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HEAD40 = "0" * 40
OWNER_INPUT = "owner-rules-on-d347"
DEVIATION = "held-run-worker-scope-freshness-retake"
OPEN: frozenset[str] = frozenset()
BOTH = frozenset({OWNER_INPUT, DEVIATION})


def committed() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((ROOT / lane.JSON_PATH).read_text()))


def canonical_log(*, rc: str = "0", head: str = HEAD40, worktree: str = "clean", command: str = "make -k validate", python: str = "Python 3.11.18") -> str:
    return (
        f"validation-log-v2 start=2026-12-09T00:00:00Z head={head} python={python} "
        f"python_executable=/opt/python cwd=/tmp/example worktree={worktree} command={command}\n"
        "validation output\n"
        f"validation-log-v2 rc={rc} end=2026-12-09T00:10:00Z\n"
    )


def test_committed_packet_is_the_generated_model() -> None:
    assert lane.check(ROOT) == 0
    report = committed()
    assert report["execution"] == {"rehearsal_run": False, "validation_run": False, "tests_run_by_the_generator": False, "network_used": False, "pins_records_or_allowlist_edited": False}
    assert set(report["not_decided_by_this_lane"]) >= {"owner", "waiver", "held-run", "close"}


def test_the_model_is_closed_over_its_own_keys() -> None:
    states = set(lane.STATE_KEYS)
    assert len(states) == len(lane.STATE_KEYS) and len(lane.BY_KEY) == len(lane.ACTIONS)
    assert not states & set(lane.BY_KEY)
    for action in lane.ACTIONS:
        assert set(action.needs) | set(action.gives) | set(action.voids) <= states, action.key
        assert action.authority in (lane.MACHINE, lane.DEVIATION, lane.METHODOLOGY, lane.OWNER)
    assert set(lane.RELAXABLE) == BOTH
    # The model's commands are the cascade's, not a second spelling of them.
    assert lane.BY_KEY["post-delete-rehearsal"].command == cascade.POSTDELETE_COMMAND
    assert lane.BY_KEY["runbook-rehearsal"].command == cascade.RUNBOOK_COMMAND
    assert lane.BY_KEY["held-run-rehearsal-in-close-order"].command == cascade.HELDRUN_COMMAND


def test_strict_rules_deadlock_and_the_cycle_is_found_by_search() -> None:
    strict = lane.plan(OPEN, OPEN)
    assert strict["reaches_goal"] is False
    assert "green-exact-head-log" not in strict["holds_at_stop"]
    found = lane.cycle(OPEN, OPEN)
    assert found == committed()["derived_from_the_open_state"]["strict_rule_set"]["cycle"]
    assert {link.split(" <- ")[1] for link in found} == {"post-delete-rehearsal", "close-order-admission", "exact-head-validation", "held-run-rehearsal-in-close-order"}
    # The committed cascade packet records the same deadlock; this model explains it.
    recorded = json.loads((ROOT / cascade.JSON_PATH).read_text())
    assert recorded["blocker_specificity"]["strict_rule_deadlock_at_the_verified_baseline"] is True


def test_the_smallest_break_is_one_deviation_and_one_owner_input_and_no_machine_path_exists() -> None:
    derived = lane.analysis(OPEN)
    assert [set(row["inputs"]) for row in derived["minimal_breaks"]] == [set(BOTH)]
    assert derived["irreducible_owner_inputs"] == [OWNER_INPUT]
    assert derived["machine_only_path_exists"] is False
    alone = derived["each_input_alone"]
    assert alone[OWNER_INPUT]["reaches_goal"] is False
    assert alone[DEVIATION]["reaches_goal"] is False
    # Without the owner the machine can retake and reset, and nothing after that is green.
    assert alone[DEVIATION]["order"] == [DEVIATION, "retain-pins-reset-in-the-open", "generated-followers-retaken"]
    assert {"action": "waiver-count-control-follows-the-ruling", "lacks": ["d347-ruled-by-the-owner"]} in alone[DEVIATION]["blocked_at_stop"]
    assert not any(key in alone[DEVIATION]["order"] for key in ("exact-head-validation", "close-order-admission", "post-delete-rehearsal"))


def test_the_derived_order_keeps_every_gate_in_front_of_what_it_gates() -> None:
    order = lane.plan(OPEN, BOTH)["order"]
    assert lane.replay(order, OPEN, BOTH) is not None
    at = {key: [i for i, step in enumerate(order) if step == key] for key in set(order)}
    assert order[-1] == "final-exact-head-validation"
    assert at[OWNER_INPUT][0] < at["waiver-count-control-follows-the-ruling"][0]
    assert at[DEVIATION][0] < at["retain-pins-reset-in-the-open"][0]
    # Admission directly follows the validation it reads: no commit may sit between them.
    assert at["close-order-admission"] == [at["exact-head-validation"][0] + 1]
    assert at["close-order-admission"][0] < at["post-delete-rehearsal"][0] < at["runbook-rehearsal"][0] < at["waiver-owner-package"][0] < at["held-run-rehearsal-in-close-order"][0]
    # The deviation is not the close-order phase: the in-order retake is still in the plan, and
    # its pins are asked again before the final validation.
    assert at["held-run-rehearsal-in-close-order"][0] < at["retain-pins-reset-in-the-open"][-1] < at["final-exact-head-validation"][0]
    # Minimal: no step can be dropped.
    for index in range(len(order)):
        after = lane.replay([*order[:index], *order[index + 1 :]], OPEN, BOTH)
        assert after is None or lane.GOAL not in after, order[index]


def test_a_commit_voids_the_green_log_and_orders_that_skip_a_gate_do_not_replay() -> None:
    for action in lane.ACTIONS:
        if action.commits:
            assert {"green-exact-head-log", "strict-admission"} <= set(action.voids), action.key
    order = lane.plan(OPEN, BOTH)["order"]
    admit = order.index("close-order-admission")
    # A follower commit slipped between validation and admission: the log no longer names HEAD.
    assert lane.replay([*order[:admit], "generated-followers-retaken", *order[admit:]], OPEN, BOTH) is None
    # No admission, no validation, no upstream records, no owner: each refused.
    assert lane.replay([step for step in order if step != "close-order-admission"], OPEN, BOTH) is None
    assert lane.replay([step for step in order if step != "exact-head-validation"], OPEN, BOTH) is None
    assert lane.replay(["held-run-rehearsal-in-close-order"], OPEN, BOTH) is None
    assert lane.replay(["waiver-count-control-follows-the-ruling"], OPEN, BOTH) is None
    assert lane.replay(order, OPEN, frozenset({DEVIATION})) is None
    assert lane.replay(order, OPEN, frozenset({OWNER_INPUT})) is None
    # The pins cannot be reset ahead of the retake they describe.
    assert lane.replay(["retain-pins-reset-in-the-open"], OPEN, BOTH) is None


def test_replanning_from_repaired_states_shrinks_the_break_and_never_grows_it() -> None:
    held_side = frozenset({"held-rehearsal-inputs-current", "retain-pins-equal-the-record"})
    owner_side = frozenset({"d347-ruled-by-the-owner", "waiver-count-control-equals-the-allowlist"})
    assert [row["inputs"] for row in lane.analysis(held_side)["minimal_breaks"]] == [[OWNER_INPUT]]
    after_ruling = lane.analysis(owner_side)
    assert [row["inputs"] for row in after_ruling["minimal_breaks"]] == [[DEVIATION]]
    assert after_ruling["machine_only_path_exists"] is True and after_ruling["irreducible_owner_inputs"] == []
    both = lane.analysis(held_side | owner_side)
    assert both["strict_rule_set"]["reaches_goal"] is True and both["strict_rule_set"]["cycle"] == []
    assert both["minimal_breaks"][0]["inputs"] == []
    assert lane.OWNER not in both["minimal_breaks"][0]["authorities_along_the_order"]
    assert lane.DEVIATION not in both["minimal_breaks"][0]["authorities_along_the_order"]


@pytest.mark.parametrize(
    ("kwargs", "blocker"),
    [
        ({"rc": "2"}, "exact-head-validation-red"),
        ({"head": "1" * 40}, "validation-not-exact-head"),
        ({"worktree": "dirty"}, "validation-worktree-dirty"),
        ({"command": "make test"}, "validation-command-not-exact"),
        ({"python": "Python 3.10.12"}, "validation-python-not-3-11"),
    ],
)
def test_the_admission_gate_still_refuses_every_log_shortcut(kwargs: dict[str, str], blocker: str) -> None:
    assert cascade.validation_log_blockers(canonical_log(), current_head=HEAD40) == []
    assert [row["id"] for row in cascade.validation_log_blockers(canonical_log(**kwargs), current_head=HEAD40)] == [blocker]


def test_d211_carries_each_failure_of_the_commit_itself_into_the_post_delete_rehearsal() -> None:
    """The link that closes the circle, asked of the rule's own code rather than assumed."""
    snapshots_only = [*followup.SNAPSHOT_GATES, "test"]
    assert followup.removal_leaves_only_the_snapshots(snapshots_only, list(followup.REQUIRED_SNAPSHOT_TESTS), [], [])
    for red_at_the_commit in (lane.HELD_FRESHNESS_TEST, *lane.HELD_PIN_TESTS, lane.WAIVER_COUNT_TEST):
        assert red_at_the_commit not in followup.SNAPSHOT_TESTS
        assert followup.expected_test_files([red_at_the_commit]) is None
        carried = sorted([*followup.REQUIRED_SNAPSHOT_TESTS, red_at_the_commit])
        assert not followup.removal_leaves_only_the_snapshots(snapshots_only, carried, [], [red_at_the_commit])
        assert not followup.removal_leaves_only_the_snapshots(snapshots_only, carried, [], [])
    assert set(lane.BY_KEY["post-delete-rehearsal"].needs) >= {"held-rehearsal-inputs-current", "retain-pins-equal-the-record", "waiver-count-control-equals-the-allowlist"}


def test_forbidden_breaks_name_refusing_code_that_exists_and_no_action_performs_one() -> None:
    ids = [row["id"] for row in lane.FORBIDDEN_BREAKS]
    assert len(ids) == len(set(ids))
    for row in lane.FORBIDDEN_BREAKS:
        path, _, symbol = row["refused_by"].partition(" ")
        assert (ROOT / path).is_file(), row["id"]
        for name in filter(None, (part.strip() for part in symbol.split("/"))):
            assert f"def {name}(" in (ROOT / path).read_text(), (row["id"], name)
    # Only the owner action gives the ruling; only the in-order retake gives the close-order phase.
    assert [a.key for a in lane.ACTIONS if "d347-ruled-by-the-owner" in a.gives] == [OWNER_INPUT]
    assert [a.key for a in lane.ACTIONS if "held-run-rehearsed-in-close-order" in a.gives] == ["held-run-rehearsal-in-close-order"]
    assert "held-run-rehearsed-in-close-order" not in lane.BY_KEY[DEVIATION].gives
    assert [a.key for a in lane.ACTIONS if "strict-admission" in a.gives] == ["close-order-admission"]
    assert lane.BY_KEY["close-order-admission"].needs == ("green-exact-head-log",)


def test_live_status_is_consistent_with_the_committed_facts_it_reads() -> None:
    report = lane.status(ROOT)
    facts = report["facts"]
    have = frozenset(key for key, row in facts.items() if row["holds"])
    assert report["derived"] == lane.analysis(have)
    upstream = held_readiness.upstream_rehearsal_precondition_problems(ROOT)
    assert facts["post-delete-record-validation-bearing"]["holds"] is (not upstream["post-delete-rehearsal"])
    if not facts["post-delete-record-validation-bearing"]["holds"]:
        assert facts["runbook-record-current"]["holds"] is False and facts["waiver-owner-package-current"]["holds"] is False
    # While the count control and the allowlist disagree, the owner input is in every break.
    if not facts["waiver-count-control-equals-the-allowlist"]["holds"]:
        assert report["derived"]["irreducible_owner_inputs"] == [OWNER_INPUT]
        assert report["derived"]["machine_only_path_exists"] is False
    pins = facts["retain-pins-equal-the-record"]["evidence"]
    assert set(pins["pins"]) == set(lane.HELD_PIN_TESTS) and all(pins["pins"].values()), "a pin moved out of the reader's sight"
    assert facts["waiver-count-control-equals-the-allowlist"]["evidence"]["pins"], "the count pin moved out of the reader's sight"
    assert lane.print_status(ROOT, as_json=True) == (0 if report["derived"]["strict_rule_set"]["reaches_goal"] else 1)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], check=True, capture_output=True)


def test_the_admission_log_cannot_be_tracked_or_dirty_the_tree(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / ".gitignore").write_text("scratch/\n")
    (repo / "tracked.log").write_text(canonical_log())
    _git(repo, "add", ".gitignore", "tracked.log")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "loose.log").write_text(canonical_log())
    (repo / "scratch").mkdir()
    (repo / "scratch/validate.log").write_text(canonical_log())
    outside = tmp_path / "outside.log"
    outside.write_text(canonical_log())
    assert "is tracked" in lane.log_placement_problems(repo, repo / "tracked.log")[0]
    assert "untracked and not ignored" in lane.log_placement_problems(repo, repo / "loose.log")[0]
    assert lane.log_placement_problems(repo, repo / "scratch/validate.log") == []
    assert lane.log_placement_problems(repo, outside) == []
    assert "is not a file" in lane.log_placement_problems(repo, tmp_path / "absent.log")[0]
    # `make validate-log` writes where the rule allows.
    assert "--output scratch/validate-" in (ROOT / "Makefile").read_text()
    assert subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", "scratch/validate-x.log"], check=False).returncode == 0
