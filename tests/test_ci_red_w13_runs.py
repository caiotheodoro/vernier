"""The three failed runs of the thirteenth integrated branch are in the red-run ledger and stay red.

The wave-13 verifier's B2 and N3: runs 47194338177 (on `c57fc9c`), 47227292190 (`8169b5e`) and
47227615101 (`0cff556`) of `hillclimb/w13-integrated-vernier` all failed, the branch has no green
run, and none of the three was in a committed record. `make ci-red-history-observe` at `0cff556`
added them (`docs/DECISIONS.md` D214). The run numbers and commit prefixes typed here are the
verifier's and are identifiers; how each run ended, on which jobs and when is read from
`docs/CI-RED-HISTORY.json` and never typed, except that none of the three may read `success`.

Every other test is a negative control: one edit that would make a red run look green, or lose it,
or move it, and the gate that refuses the edit. Nothing here reads the network. The controls that
compare with committed versions of the ledger, and the chronology, need the history and skip
without it, as `scripts/ci_red_history.py --check` does.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import ci_red_history as red  # noqa: E402

BRANCH = "hillclimb/w13-integrated-vernier"
# run -> the prefix of the commit the verifier names for it, oldest first
RUNS = {47194338177: "c57fc9c", 47227292190: "8169b5e", 47227615101: "0cff556"}
NEWEST = 47227615101


def _ledger() -> dict[str, Any]:
    return red.load(_REPO)


def _run(ledger: dict[str, Any], run_id: int) -> dict[str, Any]:
    found: list[dict[str, Any]] = [r for r in ledger["red_runs"] if int(r["run_id"]) == run_id]
    assert len(found) == 1, f"run {run_id}: {len(found)} entries in {red.LEDGER}"
    return found[0]


def _observation(ledger: dict[str, Any]) -> dict[str, Any]:
    """The observation that added the three: one reading, taken at the branch's head."""
    found: list[dict[str, Any]] = [o for o in ledger[red.OBSERVATIONS] if set(RUNS) <= set(o.get("red_runs_added", []))]
    assert len(found) == 1, "the three runs were added by one observation, once"
    return found[0]


def _needs_history() -> None:
    why_not = red.history_available(_REPO)
    if why_not:
        pytest.skip(why_not)
    for run_id in RUNS:
        sha = _run(_ledger(), run_id)["head_sha"]
        if subprocess.run(["git", "-C", str(_REPO), "cat-file", "-e", f"{sha}^{{commit}}"], capture_output=True).returncode != 0:
            pytest.skip(f"this clone does not hold {sha[:12]}")


# --- what is recorded ------------------------------------------------------------------------


def test_the_three_runs_are_held_on_their_commits_and_none_reads_success() -> None:
    ledger = _ledger()
    for run_id, prefix in RUNS.items():
        run = _run(ledger, run_id)
        assert run["branch"] == BRANCH
        assert run["head_sha"].startswith(prefix)
        assert run["conclusion"] not in (None, "success")
        assert run["event"] == "push"
        # the jobs were read, and at least one did not succeed: a red run with every job green is not a reading
        assert run["jobs"], f"run {run_id}: jobs not read"
        assert any(job["conclusion"] != "success" for job in run["jobs"])


def test_each_is_entered_under_the_attempt_the_listing_showed_and_no_other_attempt_is_claimed() -> None:
    """Attempt semantics (D209): the observation asked for earlier attempts of every run it saw green
    on a later one and found none to ask about, so each of the three is its run's only attempt as far
    as that reading goes. A run run again afterwards is the next observation's to write beside it."""
    ledger = _ledger()
    seen = _observation(ledger)
    assert red.LATER_ATTEMPTS in seen, "the observation is of the form that asks how earlier attempts ended"
    asked = {int(a["run_id"]) for a in seen[red.LATER_ATTEMPTS]}
    assert not asked & set(RUNS)
    since = {int(r["run_id"]): r for r in seen["runs_since_previous_observation"]["runs"]}
    for run_id in RUNS:
        run = _run(ledger, run_id)
        assert run["attempt"] == since[run_id]["attempt"], "the entry's attempt is the one the listing showed"
        assert since[run_id]["state"] == run["conclusion"]
        assert since[run_id]["branch"] == BRANCH
        assert not [o for o in run.get("other_attempts", []) if o["attempt"] == run["attempt"]]


def test_the_observation_read_the_whole_listing_at_the_branch_head_with_nothing_unfinished() -> None:
    seen = _observation(_ledger())
    assert seen["taken_at_commit"].startswith(RUNS[NEWEST])
    assert seen["listing"]["state"] == red.COMPLETE
    assert seen["listing"]["runs_read"] == seen["listing"]["total_runs"]
    assert seen["unfinished"] == []
    assert seen["runs_of_the_commit_itself"] == [NEWEST]
    # no commit records its own run: the ledger that holds run NEWEST is in a later commit than the one it ran on
    assert seen["observed_at"] > max(_run(_ledger(), r)["created_at"] for r in RUNS)


def test_the_observation_lists_no_green_run_of_the_branch() -> None:
    seen = _observation(_ledger())
    of_branch = [r for r in seen["runs_since_previous_observation"]["runs"] if r["branch"] == BRANCH]
    assert sorted(int(r["run_id"]) for r in of_branch) == sorted(RUNS)
    assert not [r for r in of_branch if r["state"] == "success"]


def test_the_page_shows_each_run_with_its_conclusion() -> None:
    ledger = _ledger()
    page = (_REPO / red.PAGE).read_text()
    assert f"### `{BRANCH}`" in page
    for run_id in RUNS:
        run = _run(ledger, run_id)
        rows = [line for line in page.splitlines() if line.startswith(f"| [{run_id}](")]
        assert len(rows) == 1
        assert f"| `{run['head_sha'][:12]}` |" in rows[0] and f"| `{run['conclusion']}` |" in rows[0]
        assert "`success`" not in rows[0].split("|")[5]


# --- negative controls: an edit that hides, greens or moves a run is refused ------------------


def _greened(ledger: dict[str, Any], run_id: int) -> None:
    _run(ledger, run_id)["conclusion"] = "success"


def _dropped(ledger: dict[str, Any], run_id: int) -> None:
    ledger["red_runs"] = [r for r in ledger["red_runs"] if int(r["run_id"]) != run_id]


def _another_attempt(ledger: dict[str, Any], run_id: int) -> None:
    _run(ledger, run_id)["attempt"] += 1


def _another_commit(ledger: dict[str, Any], run_id: int) -> None:
    others = [r["head_sha"] for r in ledger["red_runs"] if int(r["run_id"]) not in RUNS]
    _run(ledger, run_id)["head_sha"] = others[0]


def _another_branch(ledger: dict[str, Any], run_id: int) -> None:
    _run(ledger, run_id)["branch"] = "hillclimb/w13/some-worker-branch"


EDITS: dict[str, Callable[[dict[str, Any], int], None]] = {
    "the conclusion rewritten to success": _greened,
    "the entry removed": _dropped,
    "the attempt renumbered": _another_attempt,
    "the commit replaced": _another_commit,
    "the run moved to another branch": _another_branch,
}


def test_the_committed_ledger_passes_the_append_only_rule() -> None:
    """The control for the controls: unedited, nothing is refused."""
    _needs_history()
    errors, versions = red.append_only_errors(_REPO, _ledger(), "HEAD")
    assert errors == []
    assert versions >= 2


@pytest.mark.parametrize("run_id", sorted(RUNS))
@pytest.mark.parametrize("edit", sorted(EDITS))
def test_an_edit_to_a_run_is_refused_by_the_append_only_rule(edit: str, run_id: int) -> None:
    _needs_history()
    ledger = copy.deepcopy(_ledger())
    EDITS[edit](ledger, run_id)
    errors, _ = red.append_only_errors(_REPO, ledger, "HEAD")
    assert any(error.startswith(f"run {run_id}:") for error in errors), f"{edit}: not refused"


@pytest.mark.parametrize("run_id", sorted(RUNS))
@pytest.mark.parametrize("edit", sorted(EDITS))
def test_an_edit_to_a_run_leaves_a_page_that_is_not_the_rendering(edit: str, run_id: int) -> None:
    """Without history the append-only rule is skipped; the page still gives the edit away."""
    ledger = copy.deepcopy(_ledger())
    EDITS[edit](ledger, run_id)
    assert red.render(ledger) != (_REPO / red.PAGE).read_text()


@pytest.mark.parametrize("run_id", sorted(RUNS))
def test_a_removed_run_contradicts_the_observation_that_added_it(run_id: int) -> None:
    """Offline and without history: the observation says it added the run."""
    ledger = copy.deepcopy(_ledger())
    assert red.observation_errors(ledger) == []
    _dropped(ledger, run_id)
    assert any(str(run_id) in error for error in red.observation_errors(ledger))


def test_the_observation_itself_cannot_be_removed_or_edited() -> None:
    _needs_history()
    key = f"observation of {_observation(_ledger())['observed_at']}"

    removed = copy.deepcopy(_ledger())
    removed[red.OBSERVATIONS].remove(_observation(removed))
    assert any(error.startswith(key) and "no longer in it" in error for error in red.append_only_errors(_REPO, removed, "HEAD")[0])

    # the reading rewritten to say a run of the branch was green, and to say it added one run fewer
    for rewrite in ("state", "added", "unfinished"):
        edited = copy.deepcopy(_ledger())
        seen = _observation(edited)
        if rewrite == "state":
            next(r for r in seen["runs_since_previous_observation"]["runs"] if int(r["run_id"]) == NEWEST)["state"] = "success"
        elif rewrite == "added":
            seen["red_runs_added"].remove(NEWEST)
        else:
            seen["unfinished"].append({"run_id": NEWEST, "head_sha": _run(edited, NEWEST)["head_sha"], "status": "in_progress"})
        errors, _ = red.append_only_errors(_REPO, edited, "HEAD")
        assert any(error.startswith(key) and "An entry is not changed" in error for error in errors), rewrite


def test_a_run_record_that_shows_one_of_them_green_under_the_same_attempt_is_a_contradiction() -> None:
    ledger = _ledger()
    run = _run(ledger, NEWEST)
    listed = {"id": NEWEST, "head_sha": run["head_sha"], "status": "completed", "conclusion": "success", "attempt": run["attempt"]}
    errors, missing = red.snapshot_errors(ledger, {"branches": {BRANCH: {"runs": [listed]}}})
    assert missing == []
    assert len(errors) == 1 and f"run {NEWEST}, attempt {run['attempt']}" in errors[0] and "`success`" in errors[0]
    # and one that shows it on another commit
    moved = {**listed, "conclusion": run["conclusion"], "head_sha": "0" * 40}
    errors, _ = red.snapshot_errors(ledger, {"branches": {BRANCH: {"runs": [moved]}}})
    assert len(errors) == 1 and "the ledger says commit" in errors[0]


def test_run_again_to_green_the_red_attempt_stays_and_the_green_one_is_written_beside_it() -> None:
    """What "Re-run all jobs" on the newest of the three would do to the ledger: nothing is added,
    the entry keeps its attempt and conclusion, the later attempt is beside it, and the page row
    still reads as it ended. The rerun is invented here; no run of the three was run again."""
    ledger = copy.deepcopy(_ledger())
    before = copy.deepcopy(_run(ledger, NEWEST))
    again = {
        "id": NEWEST, "head_sha": before["head_sha"], "status": "completed", "conclusion": "success", "attempt": before["attempt"] + 1,
        "event": "push", "created_at": before["created_at"], "url": before["url"], "jobs": None,
    }  # fmt: skip
    added = red.update(ledger, {"observed_at": "2099-01-01T00:00:00Z", "branches": {BRANCH: {"runs": [again]}}})
    after = _run(ledger, NEWEST)
    assert added == []
    assert (after["attempt"], after["conclusion"], after["head_sha"], after["jobs"]) == (before["attempt"], before["conclusion"], before["head_sha"], before["jobs"])
    assert after["other_attempts"] == [{"attempt": before["attempt"] + 1, "conclusion": "success", "recorded_from_observation_of": "2099-01-01T00:00:00Z"}]
    row = next(line for line in red.render(ledger).splitlines() if line.startswith(f"| [{NEWEST}]("))
    assert f"`{before['conclusion']}`" in row and f"attempt {before['attempt'] + 1}: `success`" in row
    assert len(ledger["red_runs"]) == len(_ledger()["red_runs"])
    if red.history_available(_REPO) is None:
        errors, _ = red.append_only_errors(_REPO, ledger, "HEAD")
        assert not [e for e in errors if e.startswith("run ")], "a later attempt written beside an entry is not a change to it"
        found = red.chronology(_REPO, ledger, BRANCH)
        assert found["green_on_another_attempt"] == [NEWEST]
        text = red.chronology_text(found)
        assert "GREEN ON ANOTHER ATTEMPT" in text and "NO GREEN RUN" not in text
        assert f"run {NEWEST}, attempt {before['attempt']} `{before['conclusion']}`; attempt {before['attempt'] + 1} `success`" in text


# --- the branch's heads in order --------------------------------------------------------------


def test_chronology_the_three_heads_are_one_line_of_pushes_oldest_first_and_no_green_run_is_listed() -> None:
    _needs_history()
    found = red.chronology(_REPO, _ledger(), BRANCH)
    assert [row["run_id"] for row in found["runs"]] == list(RUNS)
    assert [row["head_sha"][:7] for row in found["runs"]] == list(RUNS.values())
    assert found["runs"][0]["previous"] is None
    for earlier, row in zip(found["runs"], found["runs"][1:], strict=False):
        assert row["previous"]["run_id"] == earlier["run_id"]
        assert row["previous"]["is_ancestor"] is True and not row["previous"]["same_commit"]
        between = subprocess.run(
            ["git", "-C", str(_REPO), "rev-list", "--count", f"{earlier['head_sha']}..{row['head_sha']}"], capture_output=True, text=True, check=True
        ).stdout.strip()
        assert row["previous"]["commits_between"] == int(between) > 0
        # a commit is made before the run on it is created, and after the head before it was pushed
        assert row["committed_at"] < row["created_at"]
        assert row["previous"]["seconds_from_its_run_created_to_this_commit"] > 0
    assert all(row["in_the_history_of_the_commit_read"] for row in found["runs"])
    assert found["runs_whose_head_does_not_descend_from_the_head_before"] == []
    assert found["green_runs_listed"] == [] and found["green_on_another_attempt"] == []
    text = red.chronology_text(found)
    assert "NO GREEN RUN" in text and "GREEN RUN LISTED" not in text and "NOT A DESCENDANT" not in text
    assert "not when it ended" in text


def test_chronology_says_green_when_an_observation_lists_a_green_run_and_only_then() -> None:
    """Control: the same function on a ledger whose observation is rewritten to list the newest run
    as `success` reports a green run, so NO GREEN RUN above is a finding and not a constant. The
    held entry is not touched and still prints as it ended."""
    _needs_history()
    ledger = copy.deepcopy(_ledger())
    next(r for r in _observation(ledger)["runs_since_previous_observation"]["runs"] if int(r["run_id"]) == NEWEST)["state"] = "success"
    found = red.chronology(_REPO, ledger, BRANCH)
    assert found["green_runs_listed"] == [NEWEST]
    text = red.chronology_text(found)
    assert "GREEN RUN LISTED" in text and "NO GREEN RUN" not in text
    assert f"run {NEWEST}, attempt {_run(ledger, NEWEST)['attempt']} `{_run(ledger, NEWEST)['conclusion']}`" in text


def test_chronology_names_a_head_that_does_not_descend_from_the_one_before() -> None:
    """Control: with the creation times of the oldest and the newest run exchanged, the order by
    creation is no longer the order of the commits, and the chronology says which run."""
    _needs_history()
    ledger = copy.deepcopy(_ledger())
    oldest, newest = _run(ledger, min(RUNS)), _run(ledger, NEWEST)
    oldest["created_at"], newest["created_at"] = newest["created_at"], oldest["created_at"]
    found = red.chronology(_REPO, ledger, BRANCH)
    assert found["runs_whose_head_does_not_descend_from_the_head_before"]
    assert "NOT A DESCENDANT" in red.chronology_text(found)


def test_chronology_of_a_branch_the_ledger_does_not_hold_is_refused_not_called_green() -> None:
    _needs_history()
    with pytest.raises(red.LedgerError, match="not evidence that a branch was green"):
        red.chronology(_REPO, _ledger(), "hillclimb/no-such-branch")


def test_the_command_writes_nothing() -> None:
    _needs_history()
    before = {name: (_REPO / name).read_bytes() for name in (red.LEDGER, red.PAGE)}
    done = subprocess.run([sys.executable, str(_REPO / "scripts" / "ci_red_history.py"), "--chronology", BRANCH], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert "NO GREEN RUN" in done.stdout
    for run_id in RUNS:
        assert f"run {run_id}," in done.stdout
    assert {name: (_REPO / name).read_bytes() for name in before} == before
    assert json.loads(before[red.LEDGER]) == _ledger()
