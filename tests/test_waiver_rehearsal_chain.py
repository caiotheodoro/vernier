"""The order the waiver's records are retaken in, and a run that can be resumed (`docs/DECISIONS.md` D168).

The order and the stops are tested on a scratch repository with a detector and a runner that
are functions of this file: no rehearsal is run here. Two tests read the checkout.
"""

from __future__ import annotations

import itertools
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import history_waiver_cleanup as hwc  # noqa: E402
import history_waiver_followup as hwf  # noqa: E402
import history_waiver_owner as hwo  # noqa: E402
import owner_decision_dossier as odd  # noqa: E402
import secret_scan  # noqa: E402
import waiver_rehearsal_chain as chain  # noqa: E402

POST, RUN = chain.POST_DELETE, chain.RUNBOOK


# --- the table ----------------------------------------------------------------------------------


def test_every_step_comes_after_the_steps_it_names_and_runs_a_real_target_on_tracked_files() -> None:
    keys = [s.key for s in chain.STEPS]
    assert len(set(keys)) == len(keys)
    rules = hwf.make_rules((_REPO / "Makefile").read_text())
    tracked = set(subprocess.run(["git", "ls-files"], cwd=_REPO, capture_output=True, text=True, check=True).stdout.split())
    for n, step in enumerate(chain.STEPS):
        assert all(dep in keys[:n] for dep in step.after), step.key
        if step.command.startswith("make "):
            assert step.command.split()[1] in rules, step.command
        else:
            assert (_REPO / step.command.split()[1]).exists(), step.command
        # The removal deletes its own patch: on the tree it leaves, that one file is rightly gone.
        gone = {str(hwc.PATCH_PATH)} if not secret_scan.HISTORY_WAIVERS else set()
        assert step.writes and set(step.writes) - gone <= tracked, step.key
    assert all(gate in rules.get("validate", set()) for gate in chain.CHEAP_GATES)
    assert all(key in keys and need in keys for key, need in chain.NEEDS_USABLE.items())
    assert all((_REPO / t).exists() for t in chain.NARROW_TESTS)


def test_the_two_rehearsals_are_slow_and_no_step_runs_validate_or_pushes() -> None:
    assert [s.key for s in chain.STEPS if s.slow] == [POST, RUN]
    assert all(s.clean for s in chain.STEPS if s.slow)
    source = (_REPO / "scripts" / "waiver_rehearsal_chain.py").read_text()
    code = source.split('"""', 2)[2]
    assert '"push"' not in code and "git push" not in code and '"validate"' not in code and "make validate" not in code.replace("`make validate`", "")


# --- the order ----------------------------------------------------------------------------------


def _problems(*stale: str) -> dict[str, list[str]]:
    return {s.key: (["stale"] if s.key in stale else []) for s in chain.STEPS}


def test_nothing_stale_is_no_order_and_an_appended_entry_is_the_post_delete_rehearsal_then_what_hangs_on_it() -> None:
    assert chain.order(_problems()) == {"stale": [], "order": [], "blocked": {}, "recheck": []}
    found = chain.order(_problems("space-stats", POST))
    assert found["order"] == ["space-stats", POST] and not found["blocked"]
    assert found["recheck"] == [RUN, "owner-decision-dossier", "hf-plan", "availability", "hf-plan-continuity", "paper-stamp"]


def test_the_post_delete_rehearsal_goes_first_and_an_unusable_runbook_record_leaves_no_order() -> None:
    assert chain.order(_problems(POST, RUN))["order"] == [POST, RUN]
    assert chain.order(_problems(RUN), {RUN})["order"] == [RUN]
    found = chain.order(_problems("removal-patch", "followup-clone", POST, RUN, "paper-stamp"), {RUN})
    assert found["order"] == ["removal-patch", "followup-clone", "paper-stamp"]
    assert list(found["blocked"]) == [POST, RUN]
    assert "Go back to a commit" in found["blocked"][POST] and POST in found["blocked"][RUN]


def test_the_order_of_the_two_rehearsals_is_the_one_the_owner_script_gives_in_every_state() -> None:
    states: tuple[list[str], ...] = ([], ["the removal edit changed since it was rehearsed"], ["not recorded"], ["step 'x' was not as expected"])
    names = {hwo.POST_DELETE: POST, hwo.RUNBOOK: RUN}
    for post, runbook in itertools.product(states[:2], states):
        theirs = hwo.retake_order(list(post), list(runbook))
        unusable = {RUN} if runbook and runbook[0].startswith(("not recorded", "step '")) else set()
        mine = chain.order({POST: list(post), RUN: list(runbook)}, unusable)
        assert mine["order"] == [names[c] for c in theirs["order"]], (post, runbook)
        assert bool(mine["blocked"]) == theirs["blocked"], (post, runbook)


def test_a_check_that_could_not_start_is_not_a_stale_record_and_blocks_what_comes_after_it() -> None:
    crashed = subprocess.CompletedProcess([], 1, "", "Traceback (most recent call last):\n  File x\nModuleNotFoundError: No module named 'yaml'\n")
    reason = chain._reason(crashed, "`python3 scripts/hf_publish.py --check`")
    assert reason.startswith(chain.CANNOT_ASK) and "yaml" in reason and "make setup" in reason
    refused = subprocess.CompletedProcess([], 1, "", "hf-publish: the plan is not of this tree\n")
    assert chain._reason(refused, "`x`") == "`x` exits 1: hf-publish: the plan is not of this tree"
    problems = _problems("space-stats", "paper-stamp")
    problems["hf-plan"] = [reason]
    found = chain.order(problems)
    assert found["order"] == ["space-stats", "paper-stamp"]
    assert found["blocked"] == {"hf-plan": reason}
    problems["availability"] = ["stale"]
    assert list(chain.order(problems)["blocked"]) == ["hf-plan", "availability", "paper-stamp"]


def test_a_step_is_never_ordered_before_a_stale_step_it_comes_after() -> None:
    keys = [s.key for s in chain.STEPS]
    for size in range(len(keys) + 1):
        for stale in itertools.combinations(keys, size):
            found = chain.order(_problems(*stale))
            assert found["order"] == [k for k in keys if k in stale]
            assert not set(found["recheck"]) & set(stale)


# --- the run, on a scratch repository -----------------------------------------------------------


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout


class World:
    """A scratch repository, a detector that reads which keys are stale from a set, and a runner
    that retakes a step by writing its files and removing its key."""

    def __init__(self, root: Path, stale: set[str]) -> None:
        self.root, self.stale = root, stale
        self.ran: list[str] = []
        self.said: list[str] = []
        self.unusable: set[str] = set()
        self.failing_gates: set[str] = set()
        self.interrupt_at: str | None = None
        self.stray: str | None = None
        self.sticky: set[str] = set()
        self.probed = 0
        _git(root, "init", "-q", "-b", "main")
        _git(root, "config", "user.email", "t@example.invalid")
        _git(root, "config", "user.name", "t")
        for step in chain.STEPS:
            for rel in step.writes:
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text("0\n")
        (root / ".gitignore").write_text(".tmp/\n")
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", "start")
        _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")

    def detector(self, root: Path, *, deep: bool = False) -> tuple[dict[str, list[str]], set[str]]:
        return {s.key: (["stale"] if s.key in self.stale else []) for s in chain.STEPS}, set(self.unusable)

    def runner(self, root: Path, command: str, log: Path) -> int:
        log.write_text(command + "\n")
        if command.startswith("make check-"):
            return 1 if command.split()[1] in self.failing_gates else 0
        if command == chain.NARROW_COMMAND:
            self.probed += 1
            return 1 if "narrow" in self.failing_gates else 0
        step = next(s for s in chain.STEPS if s.command == command)
        self.ran.append(step.key)
        if step.key == self.interrupt_at:
            raise KeyboardInterrupt
        for rel in step.writes:
            (root / rel).write_text((root / rel).read_text() + step.key + "\n")
        if self.stray:
            (root / self.stray).write_text("changed\n")
        if step.key not in self.sticky:
            self.stale.discard(step.key)
        return 0

    def run(self, **flags: Any) -> int:
        return chain.run(self.root, runner=self.runner, detector=self.detector, say=self.said.append, **flags)


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path, {"space-stats", POST, "paper-stamp"})


def test_a_run_stops_before_a_slow_step_it_was_not_told_to_start_and_says_how_to_go_on(world: World) -> None:
    assert world.run(commit=True) == 3
    assert world.ran == ["space-stats"]
    assert "--slow" in world.said[-1] and "make waiver-followup-rehearse" in world.said[-1]
    assert _git(world.root, "show", "--name-only", "--format=", "HEAD").split() == [chain.STATS]
    assert world.run(commit=True, slow=True) == 0
    assert world.ran == ["space-stats", POST, "paper-stamp"]
    assert _git(world.root, "status", "--porcelain").strip() == ""
    assert [line.split(":")[0] for line in _git(world.root, "log", "--format=%s", "-3").splitlines()] == ["paper-stamp", POST, "space-stats"]


def test_without_commit_a_run_stops_at_the_first_step_that_reads_head_and_names_the_files(world: World) -> None:
    assert world.run(slow=True) == 3
    assert world.ran == ["space-stats"]
    assert chain.STATS in world.said[-1] and "Commit them" in world.said[-1]


def test_an_interrupted_run_is_resumed_by_running_it_again_and_no_finished_step_runs_twice(world: World) -> None:
    world.interrupt_at = POST
    with pytest.raises(KeyboardInterrupt):
        world.run(commit=True, slow=True)
    events = chain.journal_read(world.root)
    assert [e["step"] for e in events] == ["space-stats", POST] and events[-1]["exit"] is None
    world.interrupt_at = None
    # The process that was interrupted is gone: the journal's pid is this test's, so say so.
    events[-1]["pid"] = 2**22 + 1
    chain.journal_write(world.root, events)
    assert world.run(commit=True, slow=True) == 0
    assert world.ran == ["space-stats", POST, POST, "paper-stamp"]
    assert any("was interrupted" in s for s in world.said)
    assert chain.journal_read(world.root)[1]["exit"] == "interrupted"


def test_a_step_that_is_still_running_is_not_started_a_second_time(world: World) -> None:
    chain.journal_write(world.root, [{"step": POST, "command": "make waiver-followup-rehearse", "head": "x", "started_at": "t", "pid": os.getpid(), "log": "l", "exit": None}])
    assert world.run(commit=True, slow=True) == 4
    assert world.ran == [] and "still running" in world.said[-1]
    assert chain.still_running([{"pid": 1, "exit": 0}]) is None
    assert chain.still_running([{"pid": 1, "exit": None}], alive=lambda pid: False) is None


def test_a_slow_step_is_not_started_while_a_cheap_gate_fails(world: World) -> None:
    world.failing_gates = {"check-paper-rc-status"}
    assert world.run(commit=True, slow=True) == 1
    assert world.ran == ["space-stats"] and "make check-paper-rc-status" in world.said[-1]


def test_the_long_rehearsal_is_not_started_while_the_narrow_probe_fails_and_the_probe_runs_before_it_alone(world: World) -> None:
    world.failing_gates = {"narrow"}
    assert world.run(commit=True, slow=True) == 1
    assert world.ran == ["space-stats"] and world.probed == 1 and chain.NARROW_COMMAND in world.said[-1]
    world.failing_gates = set()
    world.stale.add(RUN)
    assert world.run(commit=True, slow=True) == 0
    assert world.ran == ["space-stats", POST, RUN, "paper-stamp"] and world.probed == 2


def test_a_step_that_writes_a_file_it_does_not_declare_stops_the_run_uncommitted(world: World) -> None:
    (world.root / "other.txt").write_text("0\n")
    _git(world.root, "add", "other.txt")
    _git(world.root, "commit", "-q", "-m", "other")
    world.stray = "other.txt"
    before = _git(world.root, "rev-parse", "HEAD")
    assert world.run(commit=True) == 1
    assert "other.txt" in world.said[-1] and _git(world.root, "rev-parse", "HEAD") == before


def test_a_step_that_exits_zero_and_leaves_its_record_stale_is_not_run_in_a_loop(world: World) -> None:
    world.sticky = {"space-stats"}
    assert world.run(commit=True) == 1
    assert world.ran == ["space-stats"] and "still not of this checkout" in world.said[-1]


def test_a_network_step_needs_the_flag_and_a_head_some_remote_ref_holds(tmp_path: Path) -> None:
    world = World(tmp_path, {"followup-github"})
    assert world.run() == 3 and "--network" in world.said[-1]
    (tmp_path / "x").write_text("x\n")
    _git(tmp_path, "add", "x")
    _git(tmp_path, "commit", "-q", "-m", "unpushed")
    assert world.run(network=True) == 3 and "Push" in world.said[-1] and world.ran == []
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert world.run(network=True, commit=True) == 0 and world.ran == ["followup-github"]


def test_the_two_snapshots_are_taken_on_one_pushed_head_and_committed_together(tmp_path: Path) -> None:
    """A commit of the plan between the two probes would leave HEAD on no remote, and the push
    that cures it is one more head with a red hosted run (`scripts/close_chain.py`)."""
    world = World(tmp_path, {"hf-plan", "availability"})
    start = _git(tmp_path, "rev-parse", "HEAD").strip()
    assert world.run(network=True, commit=True) == 0
    assert world.ran == ["hf-plan", "availability"]
    assert any("left uncommitted" in line and "committed together" in line for line in world.said)
    assert _git(tmp_path, "rev-parse", "HEAD~1").strip() == start, "one commit, not two"
    assert sorted(_git(tmp_path, "show", "--name-only", "--format=", "HEAD").split()) == sorted(chain.SNAPSHOT_FILES)
    assert _git(tmp_path, "status", "--porcelain").strip() == ""


def test_the_plan_is_committed_alone_when_the_availability_snapshot_is_current_and_other_dirt_still_stops_it(tmp_path: Path) -> None:
    world = World(tmp_path, {"hf-plan"})
    assert world.run(network=True, commit=True) == 0 and world.ran == ["hf-plan"]
    assert sorted(_git(tmp_path, "show", "--name-only", "--format=", "HEAD").split()) == sorted(chain.BY_KEY["hf-plan"].writes)
    # The exemption is the pair's own files and no other: any other uncommitted file stops the step.
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    world.stale |= {"availability"}
    (tmp_path / chain.STATS).write_text("edited\n")
    assert world.run(network=True) == 3 and chain.STATS in world.said[-1] and world.ran == ["hf-plan"]
    # And it is the pair's alone: the plan's uncommitted files are dirt to every other step.
    _git(tmp_path, "checkout", "-q", "--", chain.STATS)
    world.stale = {"hf-plan-continuity"}
    (tmp_path / chain.SNAPSHOT_FILES[0]).write_text("edited\n")
    assert world.run() == 3 and "Commit them" in world.said[-1] and world.ran == ["hf-plan"]


def test_a_circle_with_no_way_in_exits_two_after_running_what_can_be_run(tmp_path: Path) -> None:
    world = World(tmp_path, {"space-stats", POST, RUN})
    world.unusable = {RUN}
    assert world.run(commit=True, slow=True) == 2
    assert world.ran == ["space-stats"] and any("BLOCKED" in s for s in world.said)


def test_only_runs_one_step_and_says_what_is_left(world: World) -> None:
    assert world.run(commit=True, only="paper-stamp") == 3
    assert world.ran == ["paper-stamp"] and "space-stats" in world.said[-1]


# --- the checkout -------------------------------------------------------------------------------


def test_the_committed_records_have_an_order_or_need_none() -> None:
    problems, unusable = chain.detect(_REPO)
    found = chain.order(problems, unusable)
    assert not found["blocked"], found["blocked"]
    assert set(problems) == {s.key for s in chain.STEPS}
    # The two rehearsal lines are the owner script's own, not a second rule.
    assert problems[POST] == hwo.post_delete_rehearsal_problems(_REPO)
    assert problems[RUN] == hwo.runbook_rehearsal_problems(_REPO)
    assert json.loads(json.dumps(found)) == found
