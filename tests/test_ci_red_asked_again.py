"""The observations that read latest attempts only, and what a later observation can say of them.

`scripts/ci_red_history.py`; `docs/DECISIONS.md` D215; the thirteenth verifier's N8. An
observation written before D209 kept the runs GitHub listed without `success` and never asked
how the earlier attempts of a run listed as `success` had ended. It is not rewritten. Every
test builds a small repository and a fake of GitHub's endpoints: nothing here reads the network.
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

import ci_red_history as red  # noqa: E402

BRANCH = "hillclimb/w0-integrated"
RECEIPT = "docs/ci-red/ASKED-AGAIN-DRY-RUN.json"
T_OLD = "2026-01-02T00:00:00Z"  # when the observation that read latest attempts only is taken
T_NEW = "2026-01-03T00:00:00Z"  # when the one that asks is taken
BEFORE, BETWEEN = "2026-01-01T12:00:00Z", "2026-01-02T12:00:00Z"


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    }  # fmt: skip
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=env).stdout.strip()


def _work(root: Path, name: str) -> str:
    (root / name).write_text(name)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", f"work: {name}")
    return _git(root, "rev-parse", "HEAD")


def _commit_ledger(root: Path) -> str:
    _git(root, "add", red.LEDGER, red.PAGE)
    _git(root, "commit", "-q", "-m", "ledger")
    return _git(root, "rev-parse", "HEAD")


class GitHub:
    """The listing, a run's jobs, and the two per-attempt endpoints. `attempts[run_id]` is what
    `/attempts/N` answers for each attempt before the listed one, oldest first: a dict laid over
    the listed run, or an `(http status, body)` pair returned as it is."""

    def __init__(self) -> None:
        self.runs: list[dict[str, Any]] = []
        self.attempts: dict[int, list[Any]] = {}
        self.asked: list[str] = []

    def push(self, run_id: int, sha: str, conclusion: str | None, *, attempt: Any = 1, status: str = "completed", **more: Any) -> None:
        self.runs = [r for r in self.runs if r["id"] != run_id]
        self.runs.append(
            {
                "id": run_id, "head_sha": sha, "head_branch": BRANCH, "status": status, "conclusion": conclusion, "run_attempt": attempt,
                "event": "push", "created_at": f"2026-01-01T00:00:{run_id % 60:02d}Z", "html_url": f"https://example.invalid/runs/{run_id}",
                **more,
            }  # fmt: skip
        )

    def ended(self, run_id: int, conclusion: str, *, ended_at: str | None = None, started_at: str | None = None) -> dict[str, Any]:
        """An earlier attempt as GitHub serves one: the run's own fields, under that attempt."""
        return {"conclusion": conclusion, "status": "completed", "updated_at": ended_at, "run_started_at": started_at}

    def fetch(self, url: str) -> tuple[int, Any]:
        self.asked.append(url)
        if "/attempts/" in url:
            run_id = int(url.split("/runs/")[1].split("/")[0])
            number = int(url.split("/attempts/")[1].split("/")[0].split("?")[0])
            if "/jobs?" in url:
                return 200, {"jobs": [{"name": "validate", "conclusion": "failure", "steps": [{"name": "Run make validate", "conclusion": "failure"}]}]}
            given = self.attempts.get(run_id, [])
            if number > len(given) or given[number - 1] is None:
                return 404, None
            answer = given[number - 1]
            if isinstance(answer, tuple):
                return answer
            listed = next(r for r in self.runs if r["id"] == run_id)
            return 200, {**listed, "run_attempt": number, **answer}
        if "/jobs?" in url:
            return 200, {"jobs": [{"name": "validate", "conclusion": "failure", "steps": [{"name": "Run make validate", "conclusion": "failure"}]}]}
        page = int(url.split("page=")[-1])
        ordered = sorted(self.runs, key=lambda r: -r["id"])
        return 200, {"total_count": len(self.runs), "workflow_runs": ordered[(page - 1) * 100 : page * 100]}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "r"
    (root / "docs").mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    (root / red.DECISIONS).write_text("# Decisions\n")
    ledger = red.empty_ledger()
    (root / red.LEDGER).write_text(red.dump(ledger))
    (root / red.PAGE).write_text(red.render(ledger))
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "an empty ledger")
    return root


def _old_reading(root: Path, hub: GitHub, now: str = T_OLD) -> dict[str, Any]:
    """An observation in the form every one before D209 has, committed. The script of that time
    kept the listed runs that did not conclude `success`, asked for no attempt and wrote none of
    the three keys; the fake is read with nothing to answer about attempts, and the keys go."""
    kept, hub.attempts = hub.attempts, {}
    listed = {r["id"]: r["run_attempt"] for r in hub.runs}
    for run in hub.runs:
        if run["status"] == "completed" and run["conclusion"] == "success":
            run["run_attempt"] = 1  # so that nothing is asked: what the script of that time did
    red.observe(root, fetch=hub.fetch, now=now)
    for run in hub.runs:
        run["run_attempt"] = listed[run["id"]]
    hub.attempts = kept
    ledger = json.loads((root / red.LEDGER).read_text())
    seen = next(o for o in ledger[red.OBSERVATIONS] if o["observed_at"] == now)
    for key in (red.LATER_ATTEMPTS, red.ATTEMPT_TIMES, red.ASKED_AGAIN):
        del seen[key]
    (root / red.LEDGER).write_text(red.dump(ledger))
    (root / red.PAGE).write_text(red.render(ledger))
    _commit_ledger(root)
    kept_seen: dict[str, Any] = seen
    return kept_seen


def _ask(root: Path, hub: GitHub, now: str = T_NEW) -> dict[str, Any]:
    return red.observe(root, fetch=hub.fetch, now=now)


def _rewrite(root: Path, change: Any) -> None:
    ledger = json.loads((root / red.LEDGER).read_text())
    change(ledger)
    (root / red.LEDGER).write_text(red.dump(ledger))
    (root / red.PAGE).write_text(red.render(ledger))


def _strict(root: Path) -> list[str]:
    return red.check(root, strict=True)[0]


def _rerun_before(repo: Path) -> tuple[GitHub, str, dict[str, Any]]:
    """Red, run again to green, and only then an observation that read latest attempts only."""
    hub = GitHub()
    sha = _work(repo, "a")
    hub.push(7, sha, "success", attempt=2, run_started_at="2026-01-01T13:00:00Z", updated_at="2026-01-01T14:00:00Z")
    hub.attempts[7] = [hub.ended(7, "failure", ended_at=BEFORE, started_at="2026-01-01T00:00:07Z")]
    return hub, sha, _old_reading(repo, hub)


# --- the horizon ---------------------------------------------------------------------------


def test_strict_does_not_rest_on_an_observation_that_read_latest_attempts_only(repo: Path) -> None:
    hub, _, _ = _rerun_before(repo)
    assert red.load(repo)["red_runs"] == []  # the defect: the run was red and nothing holds it
    errors, notes = red.check(repo, strict=True)
    assert len(errors) == 1 and "read the latest attempt of each run alone" in errors[0] and "ci-red-history-observe" in errors[0]
    assert any(n.startswith("LATEST ATTEMPT ONLY") for n in notes) and any(n.startswith("NOT ASKED AGAIN") for n in notes)
    plain, notes = red.check(repo, strict=False)
    assert plain == [] and any(n.startswith("NOT COMPLETE") and "latest attempt of each run alone" in n for n in notes)
    assert red.NOT_ASKED_AGAIN in (repo / red.PAGE).read_text()


# --- asking again --------------------------------------------------------------------------


def test_a_run_red_before_an_old_reading_is_entered_and_the_old_reading_is_not_rewritten(repo: Path) -> None:
    hub, sha, old = _rerun_before(repo)
    before = json.dumps(old, sort_keys=True)
    seen = _ask(repo, hub)
    ledger = red.load(repo)
    assert [(r["run_id"], r["attempt"], r["conclusion"], r["recorded_from_observation_of"]) for r in ledger["red_runs"]] == [(7, 1, "failure", T_NEW)]
    assert json.dumps(ledger[red.OBSERVATIONS][0], sort_keys=True) == before
    (block,) = seen[red.ASKED_AGAIN]
    assert (block["observed_at"], block["taken_at_commit"]) == (old["observed_at"], old["taken_at_commit"])
    assert (block["runs_it_read_on_its_history"], block["of_them_listed_now"], block["state"]) == (1, 1, red.REACHED)
    (row,) = block["listed_under_a_later_attempt"]
    assert row == {
        "run_id": 7, "head_sha": sha, "attempt": 2, "how_it_stood": red.RED_BEFORE, "first_attempt_without_success": 1,
        "ended_at": BEFORE, "next_attempt_started_at": "2026-01-01T13:00:00Z",
        "that_reading_listed_it": "not among the runs it listed as unfinished, and run again by then: under `success`, or under a later attempt it did not keep",
    }  # fmt: skip
    assert seen[red.ATTEMPT_TIMES] == [
        {"run_id": 7, "attempt": 1, "started_at": "2026-01-01T00:00:07Z", "ended_at": BEFORE},
        {"run_id": 7, "attempt": 2, "started_at": "2026-01-01T13:00:00Z", "ended_at": "2026-01-01T14:00:00Z"},
    ]
    _commit_ledger(repo)
    errors, notes = red.check(repo, strict=True)
    assert errors == []
    assert not any(n.startswith(("LATEST ATTEMPT ONLY", "NOT ASKED AGAIN")) for n in notes)
    assert any(n.startswith("ASKED AGAIN: ") and "every one of the 1 run(s)" in n and "1 of them under a second or later attempt" in n for n in notes)
    (line,) = [n for n in notes if n.startswith("RED BEFORE AN EARLIER READING")]
    assert f"run 7 on {sha[:12]}" in line and f"ended without `success` at {BEFORE}, before the observation of {T_OLD}" in line and T_NEW in line
    page = (repo / red.PAGE).read_text()
    assert "**Corrections.**" in page and f"| {T_OLD} | {T_NEW} | 1 | 1 | 1 | {red.REACHED} |" in page
    assert red.NOT_ASKED_AGAIN not in page


def test_a_run_whose_red_attempt_ended_after_the_old_reading_corrects_nothing(repo: Path) -> None:
    hub = GitHub()
    sha = _work(repo, "a")
    hub.push(7, sha, None, status="in_progress")
    old = _old_reading(repo, hub)
    assert [u["run_id"] for u in old["unfinished"]] == [7]
    hub.push(7, sha, "success", attempt=2, run_started_at=BETWEEN)
    hub.attempts[7] = [hub.ended(7, "failure", ended_at="2026-01-02T06:00:00Z")]
    seen = _ask(repo, hub)
    (row,) = seen[red.ASKED_AGAIN][0]["listed_under_a_later_attempt"]
    assert row["how_it_stood"] == red.RED_AFTER and "that_reading_listed_it" not in row
    assert [r["run_id"] for r in red.load(repo)["red_runs"]] == [7]
    _commit_ledger(repo)
    errors, notes = red.check(repo, strict=True)
    assert errors == [] and not any(n.startswith("RED BEFORE") for n in notes)
    assert "No run is recorded as having ended without `success` before one of these observations" in (repo / red.PAGE).read_text()


def test_an_old_reading_that_listed_the_rerun_as_unfinished_is_said_to_have(repo: Path) -> None:
    """Red, then the rerun in progress when the old reading was taken: it wrote the run down as
    unfinished and the red attempt, already ended, was in no ledger."""
    hub = GitHub()
    sha = _work(repo, "a")
    hub.push(7, sha, None, status="in_progress", attempt=2)
    _old_reading(repo, hub)
    hub.push(7, sha, "success", attempt=2, run_started_at="2026-01-01T23:00:00Z")
    hub.attempts[7] = [hub.ended(7, "timed_out", ended_at=BEFORE)]
    (row,) = _ask(repo, hub)[red.ASKED_AGAIN][0]["listed_under_a_later_attempt"]
    assert (row["how_it_stood"], row["that_reading_listed_it"]) == (red.RED_BEFORE, "among the runs it listed as unfinished")


def test_a_red_attempt_without_a_time_is_not_placed_before_or_after(repo: Path) -> None:
    hub = GitHub()
    sha = _work(repo, "a")
    hub.push(7, sha, "success", attempt=2)
    hub.attempts[7] = [hub.ended(7, "failure")]
    _old_reading(repo, hub)
    (row,) = _ask(repo, hub)[red.ASKED_AGAIN][0]["listed_under_a_later_attempt"]
    assert row["how_it_stood"] == red.RED_UNDATED and row["ended_at"] is None
    _commit_ledger(repo)
    errors, notes = red.check(repo, strict=True)
    assert errors == [] and not any(n.startswith("RED BEFORE") for n in notes)
    assert red.RED_UNDATED in (repo / red.PAGE).read_text()


def test_green_on_every_attempt_held_before_and_listed_red_are_told_apart(repo: Path) -> None:
    hub = GitHub()
    first, second, third = _work(repo, "a"), _work(repo, "b"), _work(repo, "c")
    hub.push(1, first, "failure")  # red when the old reading was taken: it keeps it
    hub.push(2, second, "success")
    hub.push(3, third, "success")
    _old_reading(repo, hub)
    hub.push(1, first, "success", attempt=2)  # run again afterwards
    hub.push(2, second, "success", attempt=3)
    hub.attempts[2] = [hub.ended(2, "success"), hub.ended(2, "success")]
    hub.push(3, third, "failure", attempt=2)  # a green run, run again to red
    seen = _ask(repo, hub)
    rows = {r["run_id"]: r["how_it_stood"] for r in seen[red.ASKED_AGAIN][0]["listed_under_a_later_attempt"]}
    assert rows == {1: red.HELD_BEFORE, 2: red.GREEN_THROUGHOUT, 3: red.RED_LISTED}
    assert not any("/runs/1/attempts/" in url or "/runs/3/attempts/" in url for url in hub.asked)
    _commit_ledger(repo)
    assert _strict(repo) == []


def test_two_old_readings_each_get_their_own_reckoning(repo: Path) -> None:
    hub = GitHub()
    first = _work(repo, "a")
    hub.push(1, first, "success", attempt=2, run_started_at="2026-01-01T13:00:00Z")
    hub.attempts[1] = [hub.ended(1, "failure", ended_at=BEFORE)]
    _old_reading(repo, hub, "2026-01-02T00:00:00Z")
    second = _work(repo, "b")
    hub.push(2, second, "success", attempt=2, created_at="2026-01-02T01:00:00Z", run_started_at="2026-01-02T03:00:00Z")
    hub.attempts[2] = [hub.ended(2, "cancelled", ended_at="2026-01-02T02:00:00Z")]
    _old_reading(repo, hub, "2026-01-02T05:00:00Z")
    seen = _ask(repo, hub)
    one, two = seen[red.ASKED_AGAIN]
    assert (one["runs_it_read_on_its_history"], one["of_them_listed_now"]) == (1, 1) and (two["runs_it_read_on_its_history"], two["of_them_listed_now"]) == (2, 2)
    assert [r["run_id"] for r in one["listed_under_a_later_attempt"]] == [1]
    assert {r["run_id"]: r["how_it_stood"] for r in two["listed_under_a_later_attempt"]} == {1: red.RED_BEFORE, 2: red.RED_BEFORE}
    assert len(red.corrections(red.load(repo))) == 3  # run 1 against each reading, run 2 against the second


def test_a_later_reading_does_not_reckon_again_with_one_that_asked(repo: Path) -> None:
    hub, _, _ = _rerun_before(repo)
    _ask(repo, hub)
    _commit_ledger(repo)
    again = _ask(repo, hub, "2026-01-04T00:00:00Z")
    assert [b["observed_at"] for b in again[red.ASKED_AGAIN]] == [T_OLD]
    assert again[red.ASKED_AGAIN][0]["listed_under_a_later_attempt"][0]["how_it_stood"] == red.HELD_BEFORE
    assert len(red.corrections(red.load(repo))) == 1  # said once, by the reading that found it


# --- what cannot be asked again ------------------------------------------------------------


def test_a_run_gone_from_the_listing_is_counted_as_out_of_reach_and_nothing_makes_it_pass(repo: Path) -> None:
    hub = GitHub()
    hub.push(1, _work(repo, "a"), "success")
    hub.push(2, _work(repo, "b"), "success")
    _old_reading(repo, hub)
    hub.runs = [r for r in hub.runs if r["id"] != 1]  # deleted on GitHub's side
    seen = _ask(repo, hub)
    (block,) = seen[red.ASKED_AGAIN]
    assert (block["runs_it_read_on_its_history"], block["of_them_listed_now"], block["state"]) == (2, 1, red.FEWER_LISTED)
    _commit_ledger(repo)
    errors, notes = red.check(repo, strict=True)
    assert errors == []  # a later reading cannot bring the run back: said, not refused
    (note,) = [n for n in notes if n.startswith("ASKED AGAIN")]
    assert note.startswith("ASKED AGAIN, NOT REACHED") and "1 listed now of 2" in note and red.FEWER_LISTED in note
    assert red.FEWER_LISTED in (repo / red.PAGE).read_text()


def test_more_runs_listed_now_than_the_old_reading_read_is_a_disagreement(repo: Path) -> None:
    hub = GitHub()
    sha = _work(repo, "a")
    hub.push(2, sha, "success")
    _old_reading(repo, hub)
    hub.push(1, sha, "success")  # created before the newest run the old reading listed, and not in it
    (block,) = _ask(repo, hub)[red.ASKED_AGAIN]
    assert (block["of_them_listed_now"], block["state"]) == (2, red.MORE_LISTED)


def test_an_old_reading_taken_on_another_line_of_history_is_not_said_to_be_reached(repo: Path) -> None:
    hub = GitHub()
    hub.push(1, _work(repo, "a"), "success")
    side = _old_reading(repo, hub)["taken_at_commit"]
    # The same ledger, carried to a commit that does not descend from the one it was taken at.
    ledger_text = (repo / red.LEDGER).read_text()
    _git(repo, "checkout", "-q", "--orphan", "other")
    (repo / red.LEDGER).write_text(ledger_text)
    (repo / red.PAGE).write_text(red.render(json.loads(ledger_text)))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "another line")
    (block,) = _ask(repo, hub)[red.ASKED_AGAIN]
    assert block["taken_at_commit"] == side and (block["of_them_listed_now"], block["state"]) == (None, red.NOT_AN_ANCESTOR)
    assert "not counted" in (repo / red.PAGE).read_text()


# --- the fake API says something else: negative controls ------------------------------------


def _other(hub: GitHub, **change: Any) -> tuple[int, Any]:
    listed = next(r for r in hub.runs if r["id"] == 7)
    return 200, {**listed, "run_attempt": 1, "status": "completed", "conclusion": "success", **change}


WRONG_ANSWERS: dict[str, dict[str, Any]] = {
    "about another run": {"id": 8},
    "about another commit": {"head_sha": "0" * 40},
    "about another attempt": {"run_attempt": 2},
    "an attempt number that is a string": {"run_attempt": "1"},
    "an attempt number that is a boolean": {"run_attempt": True},
    "not ended": {"status": "in_progress", "conclusion": None},
    "ended and without a conclusion": {"conclusion": None},
    "ended with an empty conclusion": {"conclusion": ""},
    "queued": {"status": "queued"},
}


@pytest.mark.parametrize("name", sorted(WRONG_ANSWERS))
def test_an_answer_that_is_not_that_attempt_ended_is_unread_and_never_green(repo: Path, name: str) -> None:
    """Each of these, read as it was before, counted as an attempt that had gone green or had
    no ending to report, and STRICT=1 passed."""
    hub = GitHub()
    hub.push(7, _work(repo, "a"), "success", attempt=2)
    hub.attempts[7] = [_other(hub, **WRONG_ANSWERS[name])]
    seen = _ask(repo, hub)
    assert seen[red.LATER_ATTEMPTS][0]["earlier_attempts"] == [{"attempt": 1, "state": red.UNREAD}]
    assert seen[red.ATTEMPT_TIMES] == [{"run_id": 7, "attempt": 2, "started_at": None, "ended_at": None}]
    assert red.load(repo)["red_runs"] == []
    _commit_ledger(repo)
    errors = _strict(repo)
    assert len(errors) == 1 and "attempt(s) 1 could not be read" in errors[0]


@pytest.mark.parametrize("answer", [(500, None), (200, None), (200, []), (200, "failure"), (403, {"message": "rate limited"}), (200, {})])
def test_an_answer_that_is_no_run_at_all_is_unread(repo: Path, answer: tuple[int, Any]) -> None:
    hub = GitHub()
    hub.push(7, _work(repo, "a"), "success", attempt=2)
    hub.attempts[7] = [answer]
    seen = _ask(repo, hub)
    assert seen[red.LATER_ATTEMPTS][0]["earlier_attempts"] == [{"attempt": 1, "state": red.UNREAD}]
    _commit_ledger(repo)
    assert len(_strict(repo)) == 1


def test_an_unread_attempt_of_a_run_an_old_reading_read_stands_as_unread_against_it(repo: Path) -> None:
    hub = GitHub()
    hub.push(7, _work(repo, "a"), "success", attempt=2)
    hub.attempts[7] = [None]
    _old_reading(repo, hub)
    (row,) = _ask(repo, hub)[red.ASKED_AGAIN][0]["listed_under_a_later_attempt"]
    assert row["how_it_stood"] == red.ATTEMPT_UNREAD


@pytest.mark.parametrize("attempt", [None, 0, -1, "2", True, 1.0])
def test_a_finished_run_listed_without_an_attempt_number_writes_nothing(repo: Path, attempt: Any) -> None:
    """`None` was read as a first attempt: a run rerun to green and listed so was never asked about."""
    hub = GitHub()
    hub.push(7, _work(repo, "a"), "success", attempt=attempt)
    before = (repo / red.LEDGER).read_bytes(), (repo / red.PAGE).read_bytes()
    with pytest.raises(red.LedgerError, match="no attempt number for 1 finished run"):
        _ask(repo, hub)
    assert ((repo / red.LEDGER).read_bytes(), (repo / red.PAGE).read_bytes()) == before
    assert not any("/attempts/" in url or "/jobs" in url for url in hub.asked)


def test_a_run_of_another_history_or_unfinished_needs_no_attempt_number(repo: Path) -> None:
    hub = GitHub()
    sha = _work(repo, "a")
    hub.push(7, "f" * 40, "success", attempt=None)
    hub.push(8, sha, None, status="in_progress", attempt=None)
    seen = _ask(repo, hub)
    assert (seen["runs_on_other_commits"], [u["run_id"] for u in seen["unfinished"]]) == (1, [8])


def test_a_reading_dated_before_one_the_ledger_holds_writes_nothing(repo: Path) -> None:
    hub, _, _ = _rerun_before(repo)
    before = (repo / red.LEDGER).read_bytes()
    with pytest.raises(red.LedgerError, match="later than this reading's time"):
        _ask(repo, hub, "2026-01-01T23:00:00Z")
    assert (repo / red.LEDGER).read_bytes() == before


def test_a_reading_dated_before_a_run_github_lists_writes_nothing(repo: Path) -> None:
    hub = GitHub()
    hub.push(7, _work(repo, "a"), "failure", created_at="2026-01-05T00:00:00Z")
    before = (repo / red.LEDGER).read_bytes()
    with pytest.raises(red.LedgerError, match="GitHub lists a run created 2026-01-05T00:00:00Z"):
        _ask(repo, hub)
    assert (repo / red.LEDGER).read_bytes() == before


def test_a_dry_run_makes_the_reading_and_touches_no_file(repo: Path) -> None:
    hub, _, _ = _rerun_before(repo)
    before = (repo / red.LEDGER).read_bytes(), (repo / red.PAGE).read_bytes()
    seen = red.observe(repo, fetch=hub.fetch, now=T_NEW, write=False)
    assert ((repo / red.LEDGER).read_bytes(), (repo / red.PAGE).read_bytes()) == before and _git(repo, "status", "--porcelain") == ""
    assert seen["red_runs_added"] == [7] and seen[red.ASKED_AGAIN][0]["listed_under_a_later_attempt"][0]["how_it_stood"] == red.RED_BEFORE
    written = _ask(repo, hub)
    assert written == seen  # the same reading, written


@pytest.mark.parametrize("argv", [["--check", "--dry-run"], ["--observe", "--out", "x.json"], ["--render", "--dry-run", "--out", "x.json"]])
def test_dry_run_and_out_go_with_observe_only(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        red.main(argv)
    assert stopped.value.code == 2


# --- the reckoning cannot be typed ---------------------------------------------------------


@pytest.fixture
def asked(repo: Path) -> Path:
    hub, _, _ = _rerun_before(repo)
    _ask(repo, hub)
    _commit_ledger(repo)
    assert red.check(repo, strict=True)[0] == []
    return repo


def _block(ledger: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = ledger[red.OBSERVATIONS][-1][red.ASKED_AGAIN][0]
    return found


def _row(ledger: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = _block(ledger)["listed_under_a_later_attempt"][0]
    return found


FORGERIES: dict[str, tuple[Any, str]] = {
    "the old reading is given the key, as if it had asked": (
        lambda ledger: ledger[red.OBSERVATIONS][0].update({red.LATER_ATTEMPTS: []}),
        "that observation asked for earlier attempts itself",
    ),
    "the old reading is removed": (lambda ledger: ledger[red.OBSERVATIONS].pop(0), "the ledger holds no such observation"),
    "the reckoning is about an observation the ledger does not hold": (
        lambda ledger: _block(ledger).update({"observed_at": "2026-01-01T00:00:00Z"}),
        "the ledger holds no such observation",
    ),
    "the reckoning is about the reading that asked": (
        lambda ledger: _block(ledger).update({"observed_at": T_NEW, "taken_at_commit": ledger[red.OBSERVATIONS][-1]["taken_at_commit"]}),
        "asked for earlier attempts itself, or is not dated before this one",
    ),
    "the count the old reading wrote is retyped": (lambda ledger: _block(ledger).update({"runs_it_read_on_its_history": 2}), "and it wrote 1"),
    "a run out of reach is called reached": (
        lambda ledger: _block(ledger).update({"of_them_listed_now": 0}),
        "0 of 1 run(s) listed now does not read as",
    ),
    "the state is retyped": (lambda ledger: _block(ledger).update({"state": red.FEWER_LISTED}), "1 of 1 run(s) listed now does not read as"),
    "the red run is called green on every attempt": (
        lambda ledger: _row(ledger).update({"how_it_stood": red.GREEN_THROUGHOUT}),
        "its attempts are written as ['failure']",
    ),
    "the red attempt is moved after the old reading": (
        lambda ledger: _row(ledger).update({"how_it_stood": red.RED_AFTER}),
        f"attempt ended {BEFORE}, which against {T_OLD} does not read as",
    ),
    "the end of the red attempt is retyped": (lambda ledger: _row(ledger).update({"ended_at": BETWEEN}), "does not read as"),
    "the row is called held before": (lambda ledger: (_row(ledger).update({"how_it_stood": red.HELD_BEFORE}), ledger.update({"red_runs": []})), "does not hold"),
    "a verdict of nobody's": (lambda ledger: _row(ledger).update({"how_it_stood": "fine"}), "is not a thing this script writes"),
    "the reckoning is dropped": (
        lambda ledger: ledger[red.OBSERVATIONS][-1].update({red.ASKED_AGAIN: []}),
        "says nothing of the observation of",
    ),
    "the reckoning is kept and the asking dropped": (
        lambda ledger: ledger[red.OBSERVATIONS][-1].pop(red.LATER_ATTEMPTS),
        "did not itself ask for earlier attempts",
    ),
}


@pytest.mark.parametrize("name", sorted(FORGERIES))
def test_a_typed_reckoning_is_refused(asked: Path, name: str) -> None:
    change, said = FORGERIES[name]
    _rewrite(asked, change)
    errors = red.check(asked)[0]
    assert any(said in error for error in errors), errors


def test_an_old_reading_given_the_key_with_its_reckoning_taken_out_is_refused_by_the_append_only_rule(asked: Path) -> None:
    """The forgery the offline rule cannot see by itself: the old reading is made to look as if
    it had asked, and the later one's block about it is removed to match. The committed version
    of the ledger is what refuses it, so a clone without history says it could not compare."""

    def forge(ledger: dict[str, Any]) -> None:
        ledger[red.OBSERVATIONS][0][red.LATER_ATTEMPTS] = []
        ledger[red.OBSERVATIONS][-1][red.ASKED_AGAIN] = []

    _rewrite(asked, forge)
    errors = red.check(asked)[0]
    changed = [error for error in errors if "An entry is not changed" in error]
    assert any(error.startswith(f"observation of {T_OLD}") for error in changed) and any(error.startswith(f"observation of {T_NEW}") for error in changed), errors


def test_a_reading_that_leaves_an_old_one_out_is_refused_even_before_it_is_committed(repo: Path) -> None:
    hub, _, _ = _rerun_before(repo)
    _ask(repo, hub)  # not committed: the append-only rule has nothing to compare with yet
    _rewrite(repo, lambda ledger: ledger[red.OBSERVATIONS][-1].update({red.ASKED_AGAIN: []}))
    assert any(f"says nothing of the observation of {T_OLD}, which read latest attempts only" in e for e in red.check(repo)[0])


# --- the committed files -------------------------------------------------------------------


def test_every_committed_observation_that_did_not_ask_is_named_on_the_page_with_what_a_later_one_found() -> None:
    """Holds no count. Each committed observation without the key is on the page either as not
    asked again or with the observation that asked, and none of them was changed to say it asked."""
    ledger = red.load(_REPO)
    page = (_REPO / red.PAGE).read_text()
    written = red.reckonings(ledger)
    assert set(written) == {(o["observed_at"], o["taken_at_commit"]) for o in ledger[red.OBSERVATIONS] if red.LATER_ATTEMPTS not in o}
    for (observed_at, _), later in written.items():
        if not later:
            assert f"| {observed_at} | none | | | | {red.NOT_ASKED_AGAIN} |" in page
        for seen, block in later:
            assert f"| {observed_at} | {seen['observed_at']} | {block['runs_it_read_on_its_history']} |" in page
    assert red.observation_errors(ledger) == []


def test_the_committed_dry_run_is_a_reading_of_the_committed_ledgers_old_observations() -> None:
    """`docs/ci-red/ASKED-AGAIN-DRY-RUN.json` is one dry run (`--observe --dry-run --out`), kept beside the
    ledger and not in it. It has to be about the observations the ledger holds that did not ask,
    each of them, with the counts they wrote; no count is typed here."""
    receipt = json.loads((_REPO / RECEIPT).read_text())
    ledger = red.load(_REPO)
    assert receipt["dry_run"] == red.DRY_RUN
    assert receipt["listing"]["state"] == red.COMPLETE and receipt["unfinished"] == []
    assert (receipt["observed_at"], receipt["taken_at_commit"]) not in {(o["observed_at"], o["taken_at_commit"]) for o in ledger[red.OBSERVATIONS]}
    old = {(o["observed_at"], o["taken_at_commit"]): o for o in ledger[red.OBSERVATIONS] if red.LATER_ATTEMPTS not in o and o["observed_at"] < receipt["observed_at"]}
    assert {(b["observed_at"], b["taken_at_commit"]) for b in receipt[red.ASKED_AGAIN]} == set(old)
    held = {int(r["run_id"]): r for r in ledger["red_runs"]} | {int(i): {} for i in receipt["red_runs_added"]}
    assert red._asked_again_errors({**ledger, red.OBSERVATIONS: [*ledger[red.OBSERVATIONS], receipt]}, receipt, "the dry run", held) == []
    for block in receipt[red.ASKED_AGAIN]:
        assert block["runs_it_read_on_its_history"] == old[(block["observed_at"], block["taken_at_commit"])]["runs_on_this_history"]
    assert all(a["state"] != red.UNREAD for r in receipt[red.LATER_ATTEMPTS] for a in r["earlier_attempts"])
    history = subprocess.run(["git", "-C", str(_REPO), "cat-file", "-e", f"{receipt['taken_at_commit']}^{{commit}}"], capture_output=True, check=False)
    if history.returncode != 0:
        pytest.skip("the commit the dry run was taken at is not in this clone")
