"""GitHub's filtered run listings lag; the observation and the close read past the lag, and no further.

`scripts/observe_ci_runs.py` asks for a branch's runs with `?branch=` and for a head's with
`?head_sha=`. The ninth integration's close refused three times while both answers left out a
run that the listing without a filter, and the run's own URL, showed as finished
(`docs/DECISIONS.md` D178). Each test here stands in for the API with a function that answers
per URL, so the lag is stated exactly: which listing holds which run. No test contacts the
network.

What is held: a run the filter left out is added, read from its own URL; nothing is removed; a
filtered listing that did not answer is not replaced; a red run found only without the filter
refuses the close as any red run does; an unfiltered listing that was not read, or a run that
could not be read from its own URL, refuses the close; a record taken before D178 reads as it
always did.
"""

from __future__ import annotations

import json
import sys
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import ci_record_close as crc  # noqa: E402
import observe_ci_runs as ocr  # noqa: E402

from tests.test_ci_record_close import BRANCH, _git, _git_identity, _integrated, _stamper  # noqa: E402, F401

SHA = "a" * 40
JOBS = ("history", "space", "validate")


def _raw(run_id: int, sha: str = SHA, *, branch: str = BRANCH, conclusion: str | None = "success", status: str = "completed", created: str | None = None) -> dict[str, Any]:
    """A run as the API lists it."""
    return {
        "id": run_id, "html_url": f"https://example.invalid/runs/{run_id}", "event": "push", "head_sha": sha, "head_branch": branch,
        "status": status, "conclusion": conclusion, "run_attempt": 1, "created_at": created or f"2026-01-01T00:{run_id % 60:02d}:00Z",
        "pull_requests": [],
    }  # fmt: skip


class Api:
    """GitHub, per URL. `runs` is every run that exists; `lagging` are the ids the two filtered
    listings do not show yet. The unfiltered listing and a run's own URL show every run."""

    def __init__(self, runs: list[dict[str, Any]], *, head: str = SHA, lagging: set[int] | None = None, job_conclusions: dict[int, str] | None = None) -> None:
        self.runs = sorted(runs, key=lambda r: (r["created_at"], r["id"]), reverse=True)
        self.head, self.lagging = head, set(lagging or ())
        self.job_conclusions = job_conclusions or {}
        self.status: dict[str, int] = {}  # "unfiltered" | "filtered" | "direct" -> a status other than 200
        self.asked: list[str] = []

    def get(self, url: str) -> tuple[int, Any]:
        self.asked.append(url)
        parsed = urllib.parse.urlparse(url)
        path, query = parsed.path.split(f"/repos/{ocr.REPO}", 1)[1], dict(urllib.parse.parse_qsl(parsed.query))
        if path == "/branches":
            return 200, [{"name": BRANCH, "commit": {"sha": self.head}}]
        if path.startswith("/branches/"):
            return (200, {"commit": {"sha": self.head}}) if urllib.parse.unquote(path[len("/branches/"):]) == BRANCH else (404, None)
        if path.startswith("/compare/"):
            return 200, {"ahead_by": 0}
        if path.endswith("/jobs"):
            run_id = int(path.split("/")[-2])
            word = self.job_conclusions.get(run_id) or next(r["conclusion"] for r in self.runs if r["id"] == run_id)
            return 200, {"jobs": [{"name": n, "status": "completed", "conclusion": word, "steps": [{"name": "gate", "conclusion": word}]} for n in JOBS]}
        if path.startswith("/actions/runs/"):
            if self.status.get("direct", 200) != 200:
                return self.status["direct"], None
            found = [r for r in self.runs if r["id"] == int(path.rsplit("/", 1)[1])]
            return (200, found[0]) if found else (404, None)
        assert path == f"/actions/workflows/{ocr.WORKFLOW_FILE}/runs", url
        limit = int(query.get("per_page", 30))
        if "branch" not in query and "head_sha" not in query:
            if self.status.get("unfiltered", 200) != 200:
                return self.status["unfiltered"], None
            start = (int(query.get("page", 1)) - 1) * limit
            return 200, {"total_count": len(self.runs), "workflow_runs": self.runs[start : start + limit]}
        if self.status.get("filtered", 200) != 200:
            return self.status["filtered"], None
        key, value = ("head_branch", query["branch"]) if "branch" in query else ("head_sha", query["head_sha"])
        shown = [r for r in self.runs if r[key] == value and r["id"] not in self.lagging]
        return 200, {"total_count": len(shown), "workflow_runs": shown[:limit]}

    def direct_reads(self) -> list[int]:
        paths = [urllib.parse.urlparse(u).path for u in self.asked]
        return [int(p.rsplit("/", 1)[1]) for p in paths if "/actions/runs/" in p and not p.endswith("/jobs")]


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Any:
    def install(runs: list[dict[str, Any]], **kwargs: Any) -> Api:
        made = Api(runs, **kwargs)
        monkeypatch.setattr(ocr, "_get_json", made.get)
        return made

    return install


def _observe() -> dict[str, Any]:
    return ocr.observe([BRANCH], all_branches=True, contained_in=BRANCH, runs=10)


def _ids(snapshot: dict[str, Any]) -> tuple[list[int], list[int]]:
    """(the branch's table, the head's runs), as listed."""
    head = snapshot["remote_heads"]["heads"][0]
    return [r["id"] for r in snapshot["branches"][BRANCH]["runs"]], [r["id"] for r in head["runs_for_head"]]


# --- the observation ------------------------------------------------------------------------


def test_without_lag_the_observation_is_the_filtered_answers_and_says_nothing_was_added(api: Any) -> None:
    made = api([_raw(1, "b" * 40), _raw(2)])
    snapshot = _observe()
    assert _ids(snapshot) == ([2, 1], [2])
    assert snapshot[ocr.UNFILTERED_KEY] == {"http_status": 200, "pages_read": 1, "runs_read": 2, "total_runs": 2, "added": []}
    assert made.direct_reads() == []
    assert crc.green_run_reasons(snapshot, BRANCH, SHA) == []
    assert "No run among those read was missing from a filtered answer." in ocr.render(snapshot)


def test_a_finished_run_both_filtered_listings_leave_out_is_added_from_its_own_url(api: Any) -> None:
    # What the ninth integration met: the head's run is finished and green, and neither filter lists it.
    made = api([_raw(1, "b" * 40), _raw(2)], lagging={2})
    snapshot = _observe()
    assert _ids(snapshot) == ([2, 1], [2])
    added = snapshot[ocr.UNFILTERED_KEY]["added"]
    assert [(a["id"], a["to"], a["read_from"], a["direct_http_status"]) for a in added] == [
        (2, f"the head of `{BRANCH}`", ocr.OWN_URL, 200),
        (2, f"the runs of `{BRANCH}`", ocr.OWN_URL, 200),
    ]
    assert made.direct_reads() == [2]  # read once, used twice
    listed = snapshot["branches"][BRANCH]["runs"][0]
    assert (listed["head_sha"], listed["conclusion"], [j["conclusion"] for j in listed["jobs"]]) == (SHA, "success", ["success"] * 3)
    assert crc.green_run_reasons(snapshot, BRANCH, SHA) == []
    text = ocr.render(snapshot)
    assert "Runs the filtered answers did not hold, added:" in text and f"| 2 | `{SHA[:12]}` |" in text
    # The filtered count is GitHub's and is not corrected by hand.
    assert snapshot["branches"][BRANCH]["total_runs"] == 1


def test_the_state_read_from_the_runs_own_url_is_the_one_recorded(api: Any) -> None:
    # The unfiltered listing is read first; the run finishes red before its own URL is read.
    made = api([_raw(2, status="in_progress", conclusion=None)], lagging={2})
    seen = made.get

    def finishing(url: str) -> tuple[int, Any]:
        code, body = seen(url)
        if url.endswith("/actions/runs/2"):
            body = {**body, "status": "completed", "conclusion": "failure"}
        return code, body

    ocr._get_json = finishing  # the fixture's monkeypatch restores it
    snapshot = _observe()
    head_run = snapshot["remote_heads"]["heads"][0]["runs_for_head"][0]
    assert (head_run["status"], head_run["conclusion"]) == ("completed", "failure")


def test_nothing_is_removed_and_a_run_older_than_the_window_is_not_one_the_filter_left_out(api: Any) -> None:
    old = [_raw(i, f"{i:040x}", created=f"2025-01-01T00:{i:02d}:00Z") for i in range(1, 9)]
    made = api([*old, _raw(50)])
    snapshot = ocr.observe([BRANCH], runs=5)
    assert [r["id"] for r in snapshot["branches"][BRANCH]["runs"]] == [50, 8, 7, 6, 5]
    assert snapshot[ocr.UNFILTERED_KEY]["added"] == [] and made.direct_reads() == []


def test_a_newer_red_run_only_the_unfiltered_listing_shows_is_added_and_refuses(api: Any) -> None:
    # The filter lists the green first run; a later red run of the same commit has not reached it.
    api([_raw(2), _raw(3, conclusion="failure")], lagging={3})
    snapshot = _observe()
    assert _ids(snapshot) == ([3, 2], [3, 2])
    reasons = crc.green_run_reasons(snapshot, BRANCH, SHA)
    assert reasons and "run 3" in reasons[0] and "concluded `failure`" in reasons[0]
    probe = crc.probe_github(BRANCH)
    assert [r["id"] for r in probe["runs"]] == [3, 2]
    blocked, may_change = crc.probe_reasons(probe, BRANCH, SHA)
    assert "run 3" in blocked[0] and "`failure`" in blocked[0] and may_change is False


def test_a_lagging_run_with_a_job_that_did_not_succeed_refuses(api: Any) -> None:
    api([_raw(2)], lagging={2}, job_conclusions={2: "failure"})
    reasons = crc.green_run_reasons(_observe(), BRANCH, SHA)
    assert len(reasons) == len(JOBS) and all("`failure`" in r for r in reasons)


def test_a_run_of_another_commit_or_another_branch_is_not_added(api: Any) -> None:
    api([_raw(7, "c" * 40, branch="hillclimb/other"), _raw(8, SHA, branch="hillclimb/other")])
    snapshot = _observe()
    # The head's runs are read by commit, so the other branch's run of it is there, as GitHub lists it; the branch's table has neither.
    assert _ids(snapshot) == ([], [8])
    assert snapshot[ocr.UNFILTERED_KEY]["added"] == []
    assert any("no run of" in r and "was for" in r for r in crc.green_run_reasons(snapshot, BRANCH, SHA))


def test_a_filtered_listing_that_did_not_answer_is_not_replaced(api: Any) -> None:
    made = api([_raw(2)])
    made.status["filtered"] = 502
    snapshot = _observe()
    assert snapshot["branches"][BRANCH] == {"http_status": 502, "total_runs": None, "runs": []}
    head = snapshot["remote_heads"]["heads"][0]
    assert (head["runs_http_status"], head["runs_for_head"]) == (502, None)
    assert snapshot[ocr.UNFILTERED_KEY]["added"] == []
    assert crc.green_run_reasons(snapshot, BRANCH, SHA) == [f"the runs of {SHA[:12]} were not read"]
    assert crc.probe_github(BRANCH)["runs"] is None


def test_an_unfiltered_listing_that_was_not_read_is_recorded_and_refuses(api: Any) -> None:
    made = api([_raw(2)])
    made.status["unfiltered"] = 403
    snapshot = _observe()
    assert snapshot[ocr.UNFILTERED_KEY] == {"http_status": 403, "pages_read": 0, "runs_read": 0, "total_runs": None, "added": []}
    assert _ids(snapshot) == ([2], [2])  # the filtered answers stand as they were given
    reasons = crc.green_run_reasons(snapshot, BRANCH, SHA)
    assert len(reasons) == 1 and "not read without a filter (HTTP 403)" in reasons[0]
    assert "**the unfiltered listing was not read**" in ocr.render(snapshot)
    blocked, may_change = crc.probe_reasons(crc.probe_github(BRANCH), BRANCH, SHA)
    assert "not read without a filter (HTTP 403)" in blocked[0] and may_change is False


def test_a_run_that_cannot_be_read_from_its_own_url_is_marked_and_refuses(api: Any) -> None:
    made = api([_raw(2)], lagging={2})
    made.status["direct"] = 404
    snapshot = _observe()
    assert _ids(snapshot) == ([2], [2])  # kept: leaving it out could hide a red run
    assert {(a["read_from"], a["direct_http_status"]) for a in snapshot[ocr.UNFILTERED_KEY]["added"]} == {(ocr.LISTING_ONLY, 404)}
    reasons = crc.green_run_reasons(snapshot, BRANCH, SHA)
    assert len(reasons) == 2 and all("was not read from its own URL (HTTP 404)" in r for r in reasons)
    assert ocr.LISTING_ONLY in ocr.render(snapshot)


def test_an_own_url_that_answers_for_another_commit_is_not_taken_as_the_run(api: Any) -> None:
    made = api([_raw(2)], lagging={2})
    seen = made.get
    ocr._get_json = lambda url: (200, {**seen(url)[1], "head_sha": "d" * 40}) if url.endswith("/actions/runs/2") else seen(url)
    added = _observe()[ocr.UNFILTERED_KEY]["added"]
    assert added and all(a["read_from"] == ocr.LISTING_ONLY and a["head_sha"] == SHA for a in added)


def test_the_unfiltered_listing_is_read_a_bounded_number_of_pages_and_says_how_many(api: Any) -> None:
    runs = [_raw(i, f"{i:040x}", created=f"2025-01-01T00:00:00Z") for i in range(1, 100 * ocr.UNFILTERED_PAGES + 51)]
    made = api(runs)
    record = ocr.Unfiltered().record()
    assert (record["pages_read"], record["runs_read"], record["total_runs"]) == (ocr.UNFILTERED_PAGES, 100 * ocr.UNFILTERED_PAGES, len(runs))
    assert len([u for u in made.asked if "page=" in u]) == ocr.UNFILTERED_PAGES
    assert f"the workflow has {len(runs)} in total" in "\n".join(ocr._render_unfiltered(record))


def test_no_boolean_is_written_under_the_new_key(api: Any) -> None:
    # `scripts/check_registered_boundaries.py` rule 19 refuses a boolean in a dated record under an unlisted key.
    api([_raw(2)], lagging={2})

    def booleans(value: Any) -> bool:
        if isinstance(value, bool):
            return True
        return any(booleans(v) for v in (value.values() if isinstance(value, dict) else value if isinstance(value, list) else []))

    assert not booleans(_observe()[ocr.UNFILTERED_KEY])


# --- a record taken before D178 --------------------------------------------------------------


def test_a_record_without_the_key_reads_and_renders_as_it_always_did(api: Any) -> None:
    api([_raw(2)])
    snapshot = _observe()
    older = {k: v for k, v in snapshot.items() if k != ocr.UNFILTERED_KEY}
    assert ocr.unfiltered_reasons(older) == [] and crc.green_run_reasons(older, BRANCH, SHA) == []
    assert "## The listing without a filter" not in ocr.render(older)
    assert ocr.render(snapshot).startswith(ocr.render(older).rstrip("\n"))
    committed = json.loads((_REPO / crc.SNAPSHOT).read_text())
    if ocr.UNFILTERED_KEY not in committed:
        assert "## The listing without a filter" not in (_REPO / crc.RENDERED).read_text()


# --- the close, through the real probe and the real observer ---------------------------------


def _close(root: Path, **kwargs: Any) -> tuple[dict[str, Any], list[str]]:
    said: list[str] = []
    return crc.close(root, stamper=_stamper, sleep=lambda _s: None, say=said.append, **kwargs), said


def test_the_close_goes_through_while_both_filtered_listings_lag(tmp_path: Path, api: Any) -> None:
    head = _integrated(tmp_path)
    made = api([_raw(900, head)], head=head, lagging={900})
    recorded, said = _close(tmp_path)
    assert (recorded["head_sha"], recorded["id"], recorded["jobs"]) == (head, 900, list(JOBS))
    assert any("run 900" in line and "was not in the listing filtered by commit" in line for line in said)
    written = json.loads((tmp_path / crc.SNAPSHOT).read_text())
    assert {a["id"] for a in written[ocr.UNFILTERED_KEY]["added"]} == {900}
    assert "Runs the filtered answers did not hold, added:" in (tmp_path / crc.RENDERED).read_text()
    assert crc.check_closed(tmp_path)[0] == []
    assert crc.main(["--root", str(tmp_path), "--check"]) == 0
    # Read-only: every request was a GET through the one function, and none went anywhere but the listings named.
    assert all(f"/repos/{ocr.REPO}/" in url for url in made.asked)


def test_the_close_does_not_wait_for_the_filter_to_catch_up(tmp_path: Path, api: Any) -> None:
    head = _integrated(tmp_path)
    api([_raw(900, head)], head=head, lagging={900})
    slept: list[float] = []
    crc.close(tmp_path, stamper=_stamper, sleep=slept.append, say=lambda _m: None, wait_minutes=30)
    assert slept == []


@pytest.mark.parametrize(
    ("run", "kwargs", "match"),
    [
        (dict(conclusion="failure"), {}, "concluded `failure`"),
        (dict(status="in_progress", conclusion=None), {}, "has not finished"),
        ({}, {"job_conclusions": {900: "cancelled"}}, "job `validate`: `cancelled`"),
    ],
)
def test_a_lagging_run_that_is_not_green_refuses_the_close_with_nothing_written(tmp_path: Path, api: Any, run: dict[str, Any], kwargs: dict[str, Any], match: str) -> None:
    head = _integrated(tmp_path)
    api([_raw(900, head, **run)], head=head, lagging={900}, **kwargs)
    with pytest.raises(crc.Refusal, match=match):
        _close(tmp_path)
    assert _git(tmp_path, "rev-parse", "HEAD") == head
    assert _git(tmp_path, "status", "--porcelain", "--untracked-files=no") == ""


@pytest.mark.parametrize(("which", "match"), [("unfiltered", "not read without a filter"), ("direct", "was not read from its own URL")])
def test_the_close_refuses_when_the_reading_past_the_lag_could_not_be_made(tmp_path: Path, api: Any, which: str, match: str) -> None:
    head = _integrated(tmp_path)
    made = api([_raw(900, head)], head=head, lagging={900} if which == "direct" else set())
    made.status[which] = 503
    with pytest.raises(crc.Refusal, match=match):
        _close(tmp_path)
    assert _git(tmp_path, "rev-parse", "HEAD") == head
    assert _git(tmp_path, "status", "--porcelain", "--untracked-files=no") == ""


def test_a_committed_record_edited_to_drop_the_marking_of_an_unread_run_is_still_refused_by_what_it_says(api: Any) -> None:
    # The check reads the record: one that says a run was added from the listing only does not close a head.
    made = api([_raw(2)], lagging={2})
    made.status["direct"] = 500
    snapshot = _observe()
    assert crc.green_run_reasons(snapshot, BRANCH, SHA)
    # and one whose key says the listing was not read does not either, whatever its tables say.
    snapshot[ocr.UNFILTERED_KEY] = {"http_status": None}
    assert "not read without a filter" in crc.green_run_reasons(snapshot, BRANCH, SHA)[0]
    snapshot[ocr.UNFILTERED_KEY] = "read"
    assert "not read without a filter" in crc.green_run_reasons(snapshot, BRANCH, SHA)[0]
