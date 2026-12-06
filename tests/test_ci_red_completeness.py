"""How far the red-run ledger reaches, and that no commit is said to have observed itself.

`scripts/ci_red_history.py --observe`, `--check --strict` and `--plan`; `docs/DECISIONS.md` D198;
the eleventh verifier's N4. Every test builds a small repository and a fake of GitHub's listing:
nothing here reads the network.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import ci_record_close  # noqa: E402
import ci_red_history as red  # noqa: E402

BRANCH = "hillclimb/w0-integrated"


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    }  # fmt: skip
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=env).stdout.strip()


def _commit(root: Path, message: str) -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", message)
    return _git(root, "rev-parse", "HEAD")


def _work(root: Path, name: str) -> str:
    (root / name).write_text(name)
    return _commit(root, f"work: {name}")


class GitHub:
    """The workflow's runs, as the two endpoints `--observe` reads would give them."""

    def __init__(self) -> None:
        self.runs: list[dict[str, Any]] = []
        self.total: int | None = None  # what `total_count` says; the true count unless set
        self.status = 200
        self.jobs_read: list[int] = []

    def push(self, run_id: int, sha: str, conclusion: str | None, *, branch: str = BRANCH, status: str = "completed", attempt: int = 1) -> None:
        self.runs = [r for r in self.runs if r["id"] != run_id]
        self.runs.append(
            {
                "id": run_id, "head_sha": sha, "head_branch": branch, "status": status, "conclusion": conclusion, "run_attempt": attempt,
                "event": "push", "created_at": f"2026-01-01T00:00:{run_id % 60:02d}Z", "html_url": f"https://example.invalid/runs/{run_id}",
            }  # fmt: skip
        )

    def fetch(self, url: str) -> tuple[int, Any]:
        if "/jobs?" in url:
            run_id = int(url.split("/runs/")[1].split("/")[0])
            self.jobs_read.append(run_id)
            return 200, {"jobs": [{"name": "validate", "conclusion": "failure", "steps": [{"name": "Run make validate", "conclusion": "failure"}]}]}
        if self.status != 200:
            return self.status, None
        page = int(url.split("page=")[-1])
        ordered = sorted(self.runs, key=lambda r: -r["id"])
        return 200, {"total_count": len(self.runs) if self.total is None else self.total, "workflow_runs": ordered[(page - 1) * 100 : page * 100]}


def _observe(root: Path, hub: GitHub, minute: int) -> dict[str, Any]:
    return red.observe(root, fetch=hub.fetch, now=f"2026-01-02T00:{minute:02d}:00Z")


def _commit_ledger(root: Path) -> str:
    _git(root, "add", red.LEDGER, red.PAGE)
    _git(root, "commit", "-q", "-m", "ledger")
    return _git(root, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "r"
    (root / "docs").mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    (root / red.DECISIONS).write_text("# Decisions\n")
    ledger = red.empty_ledger()
    (root / red.LEDGER).write_text(red.dump(ledger))
    (root / red.PAGE).write_text(red.render(ledger))
    _commit(root, "an empty ledger")
    return root


def _strict(root: Path) -> list[str]:
    return red.check(root, strict=True)[0]


# --- the limitation --------------------------------------------------------------------------


def test_strict_refuses_a_head_whose_history_was_never_observed(repo: Path) -> None:
    """The eleventh verifier's N4: three red pushed heads, a record taken before them, and
    `STRICT=1` passed. It now fails, and the lenient check says NOT COMPLETE and passes."""
    _work(repo, "a")
    errors, notes = red.check(repo)
    assert errors == []
    assert any(n.startswith("NOT COMPLETE: no observation") for n in notes)
    assert any("no observation" in e and "make ci-red-history-observe" in e for e in _strict(repo))


def test_an_observation_adds_every_red_run_on_this_history_whichever_branch_it_was_pushed_to(repo: Path) -> None:
    hub = GitHub()
    first = _work(repo, "a")
    second = _work(repo, "b")
    hub.push(1, first, "failure")
    hub.push(2, first, "failure", branch="hillclimb/w0/a-worker")
    hub.push(3, second, "success")
    hub.push(4, "f" * 40, "failure", branch="elsewhere")  # a commit that is not in this history
    seen = _observe(repo, hub, 1)
    assert seen["red_runs_added"] == [1, 2] and seen["taken_at_commit"] == second
    assert (seen["runs_on_this_history"], seen["runs_on_other_commits"], seen["concluded_success"], seen["concluded_otherwise"]) == (3, 1, 1, 2)
    ledger = red.load(repo)
    assert {r["run_id"]: r["branch"] for r in ledger["red_runs"]} == {1: BRANCH, 2: "hillclimb/w0/a-worker"}
    assert ledger["red_runs"][0]["jobs"][0]["failed_steps"] == ["Run make validate"]
    assert sorted(hub.jobs_read) == [1, 2], "jobs are read for the runs added and for no other"
    page = (repo / red.PAGE).read_text()
    assert red.NO_COMMIT_RECORDS_ITS_OWN_RUN in page and "| 2026-01-02T00:01:00Z |" in page


def test_a_second_observation_changes_no_entry_and_reads_no_job_again(repo: Path) -> None:
    hub = GitHub()
    hub.push(1, _work(repo, "a"), "failure")
    _observe(repo, hub, 1)
    before = red.load(repo)["red_runs"]
    _commit_ledger(repo)
    hub.jobs_read.clear()
    seen = _observe(repo, hub, 2)
    assert seen["red_runs_added"] == [] and seen["red_runs_already_held"] == 1 and hub.jobs_read == []
    assert red.load(repo)["red_runs"] == before


def test_a_listing_not_read_to_its_end_writes_nothing(repo: Path) -> None:
    hub = GitHub()
    hub.push(1, _work(repo, "a"), "failure")
    before = (repo / red.LEDGER).read_text()
    hub.total = 2  # GitHub counts a run the pages did not give
    with pytest.raises(red.LedgerError, match="not read to the end"):
        _observe(repo, hub, 1)
    hub.total, hub.status = None, 502
    with pytest.raises(red.LedgerError, match="HTTP 502"):
        _observe(repo, hub, 1)
    assert (repo / red.LEDGER).read_text() == before


def test_a_listing_of_more_than_one_page_is_read_whole(repo: Path) -> None:
    hub = GitHub()
    sha = _work(repo, "a")
    for run_id in range(1, 151):
        hub.push(run_id, sha, "success")
    hub.push(151, sha, "failure")
    seen = _observe(repo, hub, 1)
    assert seen["listing"] == {"http_status": 200, "pages_read": 2, "runs_read": 151, "total_runs": 151, "state": red.COMPLETE}
    assert seen["red_runs_added"] == [151]


# --- the horizon and the tail ----------------------------------------------------------------


def test_the_commit_that_carries_an_observation_is_an_unobserved_tail_and_passes(repo: Path) -> None:
    hub = GitHub()
    pushed = _work(repo, "a")
    hub.push(1, pushed, "failure")
    _observe(repo, hub, 1)
    _, notes = red.check(repo)
    assert any("taken at this commit and is not committed in it" in n for n in notes)
    _commit_ledger(repo)
    errors, notes = red.check(repo, strict=True)
    assert errors == [], errors
    assert any(n.startswith("HORIZON") and pushed[:12] in n for n in notes)
    tail = next(n for n in notes if n.startswith("UNOBSERVED TAIL"))
    assert "1 commit(s)" in tail and "No commit records its own run." in tail


def test_no_passing_check_says_the_head_itself_was_observed(repo: Path) -> None:
    """The ledger inside a commit cannot name that commit: whatever is committed, the horizon
    the check prints is an ancestor, and the head is in the tail it says it cannot speak for."""
    hub = GitHub()
    hub.push(1, _work(repo, "a"), "failure")
    _observe(repo, hub, 1)
    head = _commit_ledger(repo)
    ledger = red.load(repo)
    assert all(o["taken_at_commit"] != head for o in ledger["observations"])
    _, notes = red.check(repo, strict=True)
    assert not any(head[:12] in n for n in notes if n.startswith("HORIZON"))


def test_work_committed_after_the_observation_is_refused_by_strict(repo: Path) -> None:
    hub = GitHub()
    hub.push(1, _work(repo, "a"), "failure")
    _observe(repo, hub, 1)
    _commit_ledger(repo)
    later = _work(repo, "the fix")
    errors = _strict(repo)
    assert len(errors) == 1 and "more than a record of runs" in errors[0] and later[:12] in errors[0]
    assert red.check(repo)[0] == [], "and the lenient check passes, saying NOT COMPLETE"
    # The red run of the fix, had it been pushed, is found by the next observation and by nothing before it.
    hub.push(2, later, "failure")
    seen = _observe(repo, hub, 2)
    assert seen["red_runs_added"] == [2]
    assert [r["run_id"] for r in seen["runs_since_previous_observation"]["runs"]] == [2]
    _commit_ledger(repo)
    assert _strict(repo) == []


def test_only_the_generated_ledger_moved_close_artifacts_are_record_only(repo: Path) -> None:
    """The strict horizon admits the artifact *outputs* because the close retakes them after the
    ledger; it does not admit their generators or inputs, which are content."""
    hub = GitHub()
    hub.push(1, _work(repo, "a"), "failure")
    _observe(repo, hub, 1)
    _commit_ledger(repo)
    for rel in red.RECORD_ONLY:
        if rel.startswith("docs/observations/"):
            path = repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("generated\n" if rel.endswith(".md") else "{}\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "retake generated close artifacts")
    assert _strict(repo) == []
    (repo / "scripts").mkdir()
    (repo / "scripts" / "close_integration_checklist.py").write_text("content\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "edit a generator")
    assert any("more than a record of runs" in line for line in _strict(repo))


def test_a_merge_after_the_observation_is_refused_by_strict(repo: Path) -> None:
    hub = GitHub()
    hub.push(1, _work(repo, "a"), "failure")
    _observe(repo, hub, 1)
    _commit_ledger(repo)
    _git(repo, "checkout", "-q", "-b", "side", "HEAD~1")
    _commit(repo, "an empty commit on a side branch")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", "-m", "merge", "side")
    assert any("merge commit" in e for e in _strict(repo))


def test_a_run_unfinished_when_observed_is_refused_until_it_is_observed_finished(repo: Path) -> None:
    hub = GitHub()
    sha = _work(repo, "a")
    hub.push(1, sha, None, status="in_progress")
    seen = _observe(repo, hub, 1)
    assert seen["unfinished"] == [{"run_id": 1, "head_sha": sha, "status": "in_progress"}] and seen["red_runs_added"] == []
    _commit_ledger(repo)
    assert any("run 1" in e and "`in_progress`" in e for e in _strict(repo))
    hub.push(1, sha, "failure")
    seen = _observe(repo, hub, 2)
    assert seen["red_runs_added"] == [1]
    assert seen["runs_since_previous_observation"]["runs"] == [], "the run is of a commit the first observation covered, not of the tail"
    _commit_ledger(repo)
    assert _strict(repo) == []


def test_the_next_observation_lists_the_run_of_the_tail_commit_green_or_red(repo: Path) -> None:
    hub = GitHub()
    hub.push(1, _work(repo, "a"), "failure")
    _observe(repo, hub, 1)
    tail = _commit_ledger(repo)
    hub.push(2, tail, "success")
    seen = _observe(repo, hub, 2)
    since = seen["runs_since_previous_observation"]
    assert since["commits"] == 1
    assert since["runs"] == [{"run_id": 2, "head_sha": tail, "branch": BRANCH, "attempt": 1, "state": "success"}]
    assert f"| 2 | `{tail[:12]}` |" in (repo / red.PAGE).read_text()


def test_a_rerun_that_went_green_is_kept_beside_the_red_attempt(repo: Path) -> None:
    hub = GitHub()
    hub.push(1, _work(repo, "a"), "failure")
    _observe(repo, hub, 1)
    _commit_ledger(repo)
    hub.push(1, _git(repo, "rev-parse", "HEAD~1"), "success", attempt=2)
    _observe(repo, hub, 2)
    run = red.load(repo)["red_runs"][0]
    assert run["conclusion"] == "failure" and run["other_attempts"][0]["conclusion"] == "success"


# --- what an observation may not say ---------------------------------------------------------


def _rewrite(root: Path, change: Any) -> None:
    ledger = json.loads((root / red.LEDGER).read_text())
    change(ledger)
    (root / red.LEDGER).write_text(red.dump(ledger))
    (root / red.PAGE).write_text(red.render(ledger))


@pytest.fixture
def observed(repo: Path) -> Path:
    hub = GitHub()
    hub.push(1, _work(repo, "a"), "failure")
    _observe(repo, hub, 1)
    _commit_ledger(repo)
    return repo


def test_removing_or_editing_a_committed_observation_is_refused(observed: Path) -> None:
    _rewrite(observed, lambda ledger: ledger["observations"].clear())
    assert any("observation of 2026-01-02T00:01:00Z" in e and "no longer in it" in e for e in red.check(observed)[0])
    _git(observed, "checkout", "-q", "--", ".")
    _rewrite(observed, lambda ledger: ledger["observations"][0].update(concluded_otherwise=0))
    assert any("An entry is not changed" in e for e in red.check(observed)[0])


def test_an_observation_dated_before_a_run_it_added_existed_is_refused(observed: Path) -> None:
    _rewrite(observed, lambda ledger: ledger["observations"][0].update(observed_at="2025-12-31T00:00:00Z"))
    assert any("dated before run 1 was created" in e for e in red.check(observed)[0])


def test_an_observation_that_claims_a_run_the_ledger_lacks_is_refused(observed: Path) -> None:
    _rewrite(observed, lambda ledger: ledger["observations"][0]["red_runs_added"].append(99))
    assert any("says it added run 99" in e for e in red.check(observed)[0])


def test_an_observation_retyped_onto_another_commit_does_not_move_the_horizon(observed: Path) -> None:
    """Typing a commit that is not an ancestor gains nothing: strict then finds no observation."""
    _rewrite(observed, lambda ledger: ledger["observations"][0].update(taken_at_commit="f" * 40))
    assert any("no observation" in e for e in _strict(observed))


# --- the run record as a second, narrower witness ---------------------------------------------


def _record(head: str, *rows: tuple[int, str, str], total: int | None = None) -> dict[str, Any]:
    runs = [{"id": i, "head_sha": sha, "status": "completed", "conclusion": c, "attempt": 1} for i, sha, c in rows]
    return {
        "observed_at": "2026-01-03T00:00:00Z",
        "branches": {BRANCH: {"runs": runs, "total_runs": len(runs) if total is None else total}},
        "remote_heads": {"contained_in": {"branch": BRANCH, "head_sha": head}},
    }


def _closed(repo: Path, *, rows_reach_back: bool, red_in_ledger: bool = True) -> tuple[Path, str, str]:
    """Push `a` (red), observe, commit the ledger, fix, push the fix (green), close the record on it."""
    hub = GitHub()
    first = _work(repo, "a")
    hub.push(1, first, "failure")
    if red_in_ledger:
        _observe(repo, hub, 1)
        _commit_ledger(repo)
    green = _work(repo, "the fix")
    rows = [(2, green, "success")] + ([(1, first, "failure")] if rows_reach_back else [])
    (repo / red.SNAPSHOT).write_text(json.dumps(_record(green, *rows, total=5)))
    _git(repo, "add", red.SNAPSHOT)
    _git(repo, "commit", "-q", "-m", "the run record of the green head")
    return repo, first, green


def test_a_run_record_that_reaches_back_to_the_observation_bridges_the_work_after_it(repo: Path) -> None:
    root, _, green = _closed(repo, rows_reach_back=True)
    errors, notes = red.check(root, strict=True)
    assert errors == [], errors
    bridge = next(n for n in notes if n.startswith("RUN RECORD, ONE BRANCH"))
    assert green[:12] in bridge and "on another branch is in no observation" in bridge
    assert any(n.startswith("UNOBSERVED TAIL") for n in notes)


def test_a_run_record_whose_rows_stop_short_of_the_observation_does_not_bridge(repo: Path) -> None:
    root, _, _ = _closed(repo, rows_reach_back=False)
    assert any("do not reach back to a commit the observation covered" in e for e in _strict(root))


def test_work_after_the_run_records_head_is_not_bridged(repo: Path) -> None:
    root, _, _ = _closed(repo, rows_reach_back=True)
    _work(root, "more")
    assert any("the run record does not bridge them" in e for e in _strict(root))


# --- the close ---------------------------------------------------------------------------------


def test_the_close_refuses_a_retake_that_lists_a_red_run_the_heads_ledger_lacks(repo: Path) -> None:
    first = _work(repo, "a")
    green = _work(repo, "the fix")
    taken = _record(green, (2, green, "success"), (1, first, "failure"))
    said: list[str] = []
    reasons = ci_record_close.red_ledger_reasons(repo, taken, say=said.append)
    assert len(reasons) == 1 and "run 1" in reasons[0] and "make ci-red-history-observe" in reasons[0]
    assert ci_record_close.red_ledger_reasons(repo, taken, allow=True, say=said.append) == []
    assert len(said) == 1 and "BEHIND by 1 red run(s)" in said[0]


def test_the_close_goes_on_when_the_head_carries_its_predecessors_red_runs(repo: Path) -> None:
    hub = GitHub()
    first = _work(repo, "a")
    hub.push(1, first, "failure")
    _observe(repo, hub, 1)
    green = _commit_ledger(repo)
    assert ci_record_close.red_ledger_reasons(repo, _record(green, (2, green, "success"), (1, first, "failure"))) == []
    (repo / red.LEDGER).unlink()
    assert ci_record_close.red_ledger_reasons(repo, _record(green, (1, first, "failure"))) == [], "a tree without a ledger has none to be behind"


def test_a_ledger_commit_after_the_green_head_is_what_the_close_check_would_refuse(repo: Path) -> None:
    """Why the order is observe, commit, push, close and not close, then ledger."""
    base = _work(repo, "a")
    (repo / red.LEDGER).write_text(red.dump({**red.empty_ledger(), "note": "x"}))
    after = _commit(repo, "a ledger commit after the head GitHub passed")
    assert any(red.LEDGER in r for r in ci_record_close.tree_delta_reasons(repo, base, after))


# --- the plan and the targets ------------------------------------------------------------------


def test_the_plan_gives_the_order_and_says_when_nothing_is_left(repo: Path) -> None:
    hub = GitHub()
    hub.push(1, _work(repo, "a"), "failure")
    plan = red.plan(repo)
    assert "cannot be said to reach this commit" in plan
    assert plan.index("make ci-red-history-observe") < plan.index("push;") < plan.index("make ci-record-close")
    _observe(repo, hub, 1)
    _commit_ledger(repo)
    assert "reaches this commit as far as a commit can know" in red.plan(repo)


def test_the_make_targets_exist_and_validate_is_not_loosened() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "\tpython3 scripts/ci_red_history.py --observe\n" in makefile
    assert "\tpython3 scripts/ci_red_history.py --plan\n" in makefile
    assert "$(if $(ALLOW_LEDGER_BEHIND),--allow-ledger-behind)" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "ci-red-history-observe" not in validate, "a network step is not a prerequisite of validate"
    for gate in ("check-ci-workflow", "check-ci-observations", "check-ci-runs-status", "test"):
        assert f" {gate} " in validate


def test_the_committed_ledgers_observations_agree_with_it() -> None:
    ledger = red.load(_REPO)
    assert red.observation_errors(ledger) == []
    held = {r["run_id"] for r in ledger["red_runs"]}
    for seen in ledger["observations"]:
        assert seen["listing"]["state"] == red.COMPLETE
        assert set(seen["red_runs_added"]) <= held
        assert seen["concluded_otherwise"] == len(seen["red_runs_added"]) + seen["red_runs_already_held"]


# --- a run that was run again (D209) ----------------------------------------------------------
#
# GitHub's listing gives each run once, under its latest attempt. Before D209 an observation kept
# the rows that did not conclude `success` and skipped the others, so the red first attempt of a
# run rerun to green was in the ledger only if a reading had been taken between the two attempts;
# and the horizon said "every one that had finished without `success` is in the ledger" all the same.


class GitHubWithAttempts(GitHub):
    """`GitHub`, with the two per-attempt endpoints. `earlier[run_id]` is the conclusion of each
    attempt before the listed one, oldest first; None for an attempt GitHub will not give."""

    def __init__(self) -> None:
        super().__init__()
        self.earlier: dict[int, list[str | None]] = {}
        self.attempts_read: list[tuple[int, int]] = []

    def fetch(self, url: str) -> tuple[int, Any]:
        if "/attempts/" in url:
            run_id = int(url.split("/runs/")[1].split("/")[0])
            number = int(url.split("/attempts/")[1].split("/")[0].split("?")[0])
            if "/jobs?" in url:
                return 200, {"jobs": [{"name": "validate", "conclusion": "failure", "steps": [{"name": "Run make validate", "conclusion": "failure"}]}]}
            self.attempts_read.append((run_id, number))
            conclusion = self.earlier.get(run_id, [])[number - 1] if number <= len(self.earlier.get(run_id, [])) else None
            if conclusion is None:
                return 404, None
            listed = next(r for r in self.runs if r["id"] == run_id)
            return 200, {**listed, "run_attempt": number, "conclusion": conclusion, "status": "completed"}
        return super().fetch(url)


def test_a_run_rerun_to_green_before_any_reading_is_entered_under_its_red_attempt(repo: Path) -> None:
    """The defect: red, rerun, green, and only then the first observation."""
    hub = GitHubWithAttempts()
    sha = _work(repo, "a")
    hub.push(7, sha, "success", attempt=2)
    hub.earlier[7] = ["failure"]
    seen = _observe(repo, hub, 1)
    ledger = red.load(repo)
    assert [(r["run_id"], r["attempt"], r["conclusion"], r["head_sha"]) for r in ledger["red_runs"]] == [(7, 1, "failure", sha)]
    assert ledger["red_runs"][0]["other_attempts"] == [{"attempt": 2, "conclusion": "success", "recorded_from_observation_of": seen["observed_at"]}]
    assert ledger["red_runs"][0]["jobs"][0]["failed_steps"] == ["Run make validate"]
    assert seen["red_runs_added"] == [7]
    # The listing called the run green, and the counts of the listing are left as the listing gave them.
    assert (seen["concluded_success"], seen["concluded_otherwise"], seen["red_runs_already_held"]) == (1, 0, 0)
    assert seen[red.LATER_ATTEMPTS] == [{"run_id": 7, "head_sha": sha, "attempt": 2, "earlier_attempts": [{"attempt": 1, "state": "failure"}]}]
    _commit_ledger(repo)
    assert _strict(repo) == []
    page = (repo / red.PAGE).read_text()
    assert "attempt 2: `success`" in page and "| 7 | `" + sha[:12] + "` | 2 | attempt 1: `failure` |" in page


def test_a_green_rerun_of_a_green_run_adds_nothing_and_is_written_down(repo: Path) -> None:
    hub = GitHubWithAttempts()
    sha = _work(repo, "a")
    hub.push(7, sha, "success", attempt=3)
    hub.earlier[7] = ["success", "success"]
    seen = _observe(repo, hub, 1)
    assert red.load(repo)["red_runs"] == [] and seen["red_runs_added"] == []
    assert [a["state"] for a in seen[red.LATER_ATTEMPTS][0]["earlier_attempts"]] == ["success", "success"]
    assert hub.attempts_read == [(7, 1), (7, 2)]
    _commit_ledger(repo)
    assert _strict(repo) == []


def test_every_attempt_after_the_first_red_one_is_kept_beside_it(repo: Path) -> None:
    hub = GitHubWithAttempts()
    hub.push(7, _work(repo, "a"), "success", attempt=4)
    hub.earlier[7] = ["success", "cancelled", "failure"]
    _observe(repo, hub, 1)
    (run,) = red.load(repo)["red_runs"]
    assert (run["attempt"], run["conclusion"]) == (2, "cancelled")
    assert [(o["attempt"], o["conclusion"]) for o in run["other_attempts"]] == [(3, "failure"), (4, "success")]


def test_an_earlier_attempt_that_cannot_be_read_is_written_as_unread_and_strict_refuses(repo: Path) -> None:
    hub = GitHubWithAttempts()
    hub.push(7, _work(repo, "a"), "success", attempt=2)
    hub.earlier[7] = [None]
    seen = _observe(repo, hub, 1)
    assert seen[red.LATER_ATTEMPTS][0]["earlier_attempts"] == [{"attempt": 1, "state": red.UNREAD}]
    assert red.load(repo)["red_runs"] == []
    _commit_ledger(repo)
    errors = _strict(repo)
    assert len(errors) == 1 and "attempt(s) 1 could not be read" in errors[0] and "whether the run was red first" in errors[0]
    assert red.check(repo, strict=False)[0] == []
    # Read at the next observation, the gap closes and the red attempt is entered.
    hub.earlier[7] = ["failure"]
    _observe(repo, hub, 2)
    _commit_ledger(repo)
    assert _strict(repo) == [] and [r["run_id"] for r in red.load(repo)["red_runs"]] == [7]


def test_a_run_green_on_its_only_attempt_is_not_asked_about(repo: Path) -> None:
    hub = GitHubWithAttempts()
    hub.push(7, _work(repo, "a"), "success")
    seen = _observe(repo, hub, 1)
    assert hub.attempts_read == [] and seen[red.LATER_ATTEMPTS] == []
    assert "No finished run on this history was listed as `success` under a second or later attempt" in (repo / red.PAGE).read_text()


def test_an_observation_that_says_an_attempt_was_red_and_a_ledger_without_the_run_is_refused(repo: Path) -> None:
    hub = GitHubWithAttempts()
    hub.push(7, _work(repo, "a"), "success", attempt=2)
    hub.earlier[7] = ["failure"]
    _observe(repo, hub, 1)
    ledger = json.loads((repo / red.LEDGER).read_text())
    ledger["red_runs"] = []
    (repo / red.LEDGER).write_text(red.dump(ledger))
    (repo / red.PAGE).write_text(red.render(ledger))
    assert any("attempt 1 of run 7 ended `failure` before a later attempt went green" in e for e in red.check(repo)[0])


def test_an_observation_from_before_this_reading_is_said_to_have_read_latest_attempts_only(repo: Path) -> None:
    hub = GitHubWithAttempts()
    hub.push(7, _work(repo, "a"), "failure")
    _observe(repo, hub, 1)
    ledger = json.loads((repo / red.LEDGER).read_text())
    for key in (red.LATER_ATTEMPTS, red.ATTEMPT_TIMES, red.ASKED_AGAIN):  # the form every observation before D209 has
        del ledger[red.OBSERVATIONS][0][key]
    (repo / red.LEDGER).write_text(red.dump(ledger))
    (repo / red.PAGE).write_text(red.render(ledger))
    _commit_ledger(repo)
    errors, notes = red.check(repo, strict=True)
    # D209 printed the line and passed; since D215 a strict check does not rest on such a reading.
    assert len(errors) == 1 and "read the latest attempt of each run alone" in errors[0]
    assert red.check(repo, strict=False)[0] == []
    assert any(n.startswith("LATEST ATTEMPT ONLY") and red.LATEST_ATTEMPT_ONLY in n for n in notes)
    assert "Earlier attempts the observation" not in (repo / red.PAGE).read_text()


def test_the_run_record_does_not_bridge_a_run_it_lists_green_under_a_later_attempt(repo: Path) -> None:
    """The run record lists a run under one attempt too, and asks for no earlier one."""
    hub = GitHubWithAttempts()
    first = _work(repo, "a")
    hub.push(1, first, "failure")
    _observe(repo, hub, 1)
    _commit_ledger(repo)
    green = _work(repo, "the fix")
    record = _record(green, (2, green, "success"), (1, first, "failure"), total=5)
    (repo / red.SNAPSHOT).write_text(json.dumps(record))
    _git(repo, "add", red.SNAPSHOT)
    _git(repo, "commit", "-q", "-m", "the run record of the green head")
    assert _strict(repo) == []
    record["branches"][BRANCH]["runs"][0]["attempt"] = 2
    (repo / red.SNAPSHOT).write_text(json.dumps(record))
    _git(repo, "add", red.SNAPSHOT)
    _git(repo, "commit", "-q", "-m", "the same record, the head's run under a second attempt")
    errors = _strict(repo)
    assert len(errors) == 1 and "as `success` under attempt 2, and how its earlier attempts ended is in no reading" in errors[0]


def test_the_committed_ledger_names_which_observations_asked() -> None:
    """Holds no count: each committed observation either names what it asked or is said, on the
    page's own terms, to have read latest attempts only; and none has an attempt left unread."""
    ledger = red.load(_REPO)
    page = (_REPO / red.PAGE).read_text()
    assert "an observation that names nothing read the latest attempt alone" in " ".join(page.split())
    for seen in ledger[red.OBSERVATIONS]:
        heading = f"### Earlier attempts the observation of {seen['observed_at']} asked for"
        assert (heading in page) == (red.LATER_ATTEMPTS in seen)
        for run in seen.get(red.LATER_ATTEMPTS) or []:
            assert all(a["state"] != red.UNREAD for a in run["earlier_attempts"])
