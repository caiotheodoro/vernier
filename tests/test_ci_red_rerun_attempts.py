"""A run that failed and was run again to `success` is listed by GitHub as `success`.

`docs/DECISIONS.md` D202. GitHub's listing of a workflow's runs gives each run once, under its
latest attempt. Before D202 an observation (`scripts/ci_red_history.py --observe`) kept the rows
that did not conclude `success` and skipped the others, so the red first attempt of a rerun was
in the ledger only if a reading had been taken between the two attempts; and the horizon said
"every one that had finished without `success` is in the ledger" all the same. Every test builds
a small repository and a fake of GitHub's endpoints: nothing here reads the network.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))
sys.path.insert(0, str(_REPO / "tests"))

import ci_red_history as red  # noqa: E402
from test_ci_red_completeness import BRANCH, GitHub, _commit_ledger, _git, _observe, _record, _strict, _work, repo  # noqa: E402, F401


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


def test_a_run_rerun_to_green_before_any_reading_is_entered_under_its_red_attempt(repo: Path) -> None:  # noqa: F811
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


def test_a_green_rerun_of_a_green_run_adds_nothing_and_is_written_down(repo: Path) -> None:  # noqa: F811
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


def test_every_attempt_after_the_first_red_one_is_kept_beside_it(repo: Path) -> None:  # noqa: F811
    hub = GitHubWithAttempts()
    hub.push(7, _work(repo, "a"), "success", attempt=4)
    hub.earlier[7] = ["success", "cancelled", "failure"]
    _observe(repo, hub, 1)
    (run,) = red.load(repo)["red_runs"]
    assert (run["attempt"], run["conclusion"]) == (2, "cancelled")
    assert [(o["attempt"], o["conclusion"]) for o in run["other_attempts"]] == [(3, "failure"), (4, "success")]


def test_an_earlier_attempt_that_cannot_be_read_is_written_as_unread_and_strict_refuses(repo: Path) -> None:  # noqa: F811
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


def test_a_run_green_on_its_only_attempt_is_not_asked_about(repo: Path) -> None:  # noqa: F811
    hub = GitHubWithAttempts()
    hub.push(7, _work(repo, "a"), "success")
    seen = _observe(repo, hub, 1)
    assert hub.attempts_read == [] and seen[red.LATER_ATTEMPTS] == []
    assert "No finished run on this history was listed as `success` under a second or later attempt" in (repo / red.PAGE).read_text()


def test_an_observation_that_says_an_attempt_was_red_and_a_ledger_without_the_run_is_refused(repo: Path) -> None:  # noqa: F811
    hub = GitHubWithAttempts()
    hub.push(7, _work(repo, "a"), "success", attempt=2)
    hub.earlier[7] = ["failure"]
    _observe(repo, hub, 1)
    ledger = json.loads((repo / red.LEDGER).read_text())
    ledger["red_runs"] = []
    (repo / red.LEDGER).write_text(red.dump(ledger))
    (repo / red.PAGE).write_text(red.render(ledger))
    assert any("attempt 1 of run 7 ended `failure` before a later attempt went green" in e for e in red.check(repo)[0])


def test_an_observation_from_before_this_reading_is_said_to_have_read_latest_attempts_only(repo: Path) -> None:  # noqa: F811
    hub = GitHubWithAttempts()
    hub.push(7, _work(repo, "a"), "failure")
    _observe(repo, hub, 1)
    ledger = json.loads((repo / red.LEDGER).read_text())
    del ledger[red.OBSERVATIONS][0][red.LATER_ATTEMPTS]  # the form every observation before D202 has
    (repo / red.LEDGER).write_text(red.dump(ledger))
    (repo / red.PAGE).write_text(red.render(ledger))
    _commit_ledger(repo)
    errors, notes = red.check(repo, strict=True)
    assert errors == []
    assert any(n.startswith("LATEST ATTEMPT ONLY") and red.LATEST_ATTEMPT_ONLY in n for n in notes)
    assert "Earlier attempts the observation" not in (repo / red.PAGE).read_text()


def test_the_run_record_does_not_bridge_a_run_it_lists_green_under_a_later_attempt(repo: Path) -> None:  # noqa: F811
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
