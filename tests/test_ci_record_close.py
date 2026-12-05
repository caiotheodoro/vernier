"""The close of the CI run record: a pushed head GitHub passed is recorded, or nothing is written.

`scripts/ci_record_close.py`. Each test builds the smallest repository that has the property
and stands in for GitHub with a function that answers what the test says GitHub answered; no
test contacts the network. The last tests run the offline check on this repository.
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

import ci_record_close as crc  # noqa: E402
import ci_runs_status as crs  # noqa: E402
import export_paper_tables as ept  # noqa: E402
import observe_ci_runs as ocr  # noqa: E402

BRANCH = "hillclimb/w9-integrated"
_GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
}  # fmt: skip


@pytest.fixture(autouse=True)
def _git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    """The close commits with the caller's identity; here that is a test's, from the environment."""
    for key, value in _GIT_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env={**os.environ, **_GIT_ENV}).stdout.strip()


def _commit(root: Path, name: str, text: str | None = None) -> str:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(name if text is None else text)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", f"change {name}")
    return _git(root, "rev-parse", "HEAD")


def _stamp_text(rev: str) -> str:
    return f"\\newcommand{{\\vernierGitRev}}{{{rev}}}\n\\newcommand{{\\vernierNPrimary}}{{153}}\n"


def _run(run_id: int, sha: str, *, conclusion: str | None = "success", status: str = "completed", jobs: dict[str, str] | None = None) -> dict[str, Any]:
    jobs = {"history": "success", "space": "success", "validate": "success"} if jobs is None else jobs
    return {
        "id": run_id, "url": f"https://example.invalid/runs/{run_id}", "event": "push", "head_sha": sha,
        "status": status, "conclusion": conclusion, "attempt": 1, "created_at": "2026-01-01T00:00:00Z", "pull_requests": 0,
        "jobs": [{"name": n, "status": "completed", "conclusion": c, "steps": [{"name": "gate", "conclusion": c}]} for n, c in jobs.items()],
    }  # fmt: skip


def _observation(
    sha: str,
    *,
    branch: str = BRANCH,
    run_id: int = 900,
    conclusion: str | None = "success",
    status: str = "completed",
    jobs: dict[str, str] | None = None,
    no_run: bool = False,
    other_runs: dict[str, list[dict[str, Any]]] | None = None,
    named_runs: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """What `observe_ci_runs.observe(..., all_branches=True, contained_in=branch)` returns, in full shape."""
    run = _run(run_id, sha, conclusion=conclusion, status=status, jobs=jobs)
    head_runs = [] if no_run else [{"id": run_id, "url": run["url"], "event": "push", "head_branch": branch, "status": status, "conclusion": conclusion}]
    branches = {branch: {"http_status": 200, "total_runs": 0 if no_run else 1, "runs": [] if no_run else [run]}}
    for name, runs in (other_runs or {}).items():
        branches[name] = {"http_status": 200, "total_runs": len(runs), "runs": runs}
    named = {
        "heads": [
            {"head_sha": head_sha, "runs_http_status": 200, "runs_for_head": runs}
            for head_sha, runs in sorted((named_runs or {}).items())
        ]
    }
    return {
        "schema": "vernier.ci_runs/1", "observed_at": "2026-01-01T00:10:00Z", "repository": "o/r", "workflow": ".github/workflows/ci.yml",
        "runs_per_branch": 10, "branches": dict(sorted(branches.items())),  # as the observer returns them
        "remote_heads": {
            "http_status": 200, "push_filter": ["hillclimb/**"], "contained_in": {"branch": branch, "head_sha": sha},
            "heads": [{"branch": branch, "head_sha": sha, "push_filter_matches": True, "runs_http_status": 200, "runs_for_head": head_runs, "ancestor_of_containing_head": True}],
        },
        **({"named_heads": named} if named_runs is not None else {}),
    }  # fmt: skip


class GitHub:
    """A stand-in for the two network calls. It answers from what the test set, and counts."""

    def __init__(self, head_sha: str, observation: dict[str, Any], *, probes: list[dict[str, Any]] | None = None) -> None:
        self.head_sha, self.observation = head_sha, observation
        self.scripted = list(probes or [])
        self.probe_calls = 0
        self.observe_calls: list[tuple[list[str], str, int, tuple[str, ...]]] = []

    def probe(self, branch: str) -> dict[str, Any]:
        self.probe_calls += 1
        if self.scripted:
            return self.scripted.pop(0)
        head = self.observation["remote_heads"]["heads"][0]
        runs = [{"id": r["id"], "status": r["status"], "conclusion": r["conclusion"]} for r in head["runs_for_head"]]
        return {"http_status": 200, "head_sha": self.head_sha, "runs": runs}

    def observe(self, branches: list[str], contained_in: str, runs: int, *, head_shas: list[str] | None = None) -> dict[str, Any]:
        self.observe_calls.append((branches, contained_in, runs, tuple(head_shas or ())))
        return self.observation


def _stamper(root: Path) -> None:
    """What the generator does to the stamp, without the paper's data: the revision line, from git."""
    (root / crc.STAMP).write_text(_stamp_text(ept.content_revision(root)))


def _integrated(root: Path) -> str:
    """A branch with an old record of another head, a merge after it, a truthful handoff and a current stamp:
    the state an integration leaves, pushed. Returns the head."""
    _git(root, "init", "-q", "-b", BRANCH)
    old = _commit(root, "a")
    (root / "docs").mkdir()
    (root / crc.SNAPSHOT).write_text(json.dumps(_observation(old, branch="hillclimb/w8-close", run_id=100), indent=2, sort_keys=True) + "\n")
    (root / crc.RENDERED).write_text(ocr.render(json.loads((root / crc.SNAPSHOT).read_text())))
    (root / crc.HANDOFF).write_text(f"# handoff\n\nbefore\n{crs.STATUS_BEGIN}\nplaceholder\n{crs.STATUS_END}\nafter\n")
    _commit(root, "b")
    _git(root, "checkout", "-q", "-b", "worker")
    _commit(root, "worker-file")
    _git(root, "checkout", "-q", BRANCH)
    _git(root, "merge", "-q", "--no-ff", "-m", "merge worker", "worker")
    crs.write_status(root)
    _commit(root, "integration-entry")
    _commit(root, crc.STAMP, _stamp_text(ept.content_revision(root)))
    assert crs.check_status(root).startswith("the record predates an integration")
    assert not crc.stamp_reasons(root)
    return _git(root, "rev-parse", "HEAD")


def _close(root: Path, github: GitHub, **kwargs: Any) -> dict[str, Any]:
    said: list[str] = []
    return crc.close(root, prober=github.probe, observer=github.observe, stamper=_stamper, sleep=lambda _s: None, say=said.append, **kwargs)


def _refused(root: Path, github: GitHub, match: str, **kwargs: Any) -> None:
    """The close refuses for the reason given and leaves HEAD and every tracked file as they were."""
    head = _git(root, "rev-parse", "HEAD")
    with pytest.raises(crc.Refusal, match=match):
        _close(root, github, **kwargs)
    assert _git(root, "rev-parse", "HEAD") == head
    assert _git(root, "status", "--porcelain", "--untracked-files=no") == ""


# --- the close ------------------------------------------------------------------------------


def test_an_integrated_head_is_not_closed_before_its_run_is_recorded(tmp_path: Path) -> None:
    _integrated(tmp_path)
    reasons, _ = crc.check_closed(tmp_path)
    assert reasons and "predates an integration" in reasons[0]
    assert crc.main(["--root", str(tmp_path), "--check"]) == 1


def test_close_records_the_green_run_and_retakes_the_stamp_in_two_commits(tmp_path: Path) -> None:
    head = _integrated(tmp_path)
    github = GitHub(head, _observation(head))
    recorded = _close(tmp_path, github)
    assert (recorded["head_sha"], recorded["id"], recorded["branch"]) == (head, 900, BRANCH)
    record_commit, stamp_commit = _git(tmp_path, "rev-list", "--reverse", f"{head}..HEAD").splitlines()
    assert set(_git(tmp_path, "show", "--name-only", "--format=", record_commit).splitlines()) == set(crc.RECORD_FILES)
    assert _git(tmp_path, "show", "--name-only", "--format=", stamp_commit).splitlines() == [crc.STAMP]
    assert ept.committed_stamp(tmp_path) == record_commit[:12]
    written = json.loads((tmp_path / crc.SNAPSHOT).read_text())
    assert {k: v for k, v in written.items() if k != crc.PREVIOUS_CLOSE} == github.observation
    assert written[crc.PREVIOUS_CLOSE]["commits"] == [] and "left no head of its own" in written[crc.PREVIOUS_CLOSE]["why"]
    assert (tmp_path / crc.RENDERED).read_text() == ocr.render(written)
    assert f"The record is {crs.CURRENT}" in (tmp_path / crc.HANDOFF).read_text()
    assert _git(tmp_path, "status", "--porcelain") == ""
    assert crc.check_closed(tmp_path)[0] == []
    assert crc.main(["--root", str(tmp_path), "--check"]) == 0


def test_close_keeps_every_branch_the_record_named_and_never_fewer_runs(tmp_path: Path) -> None:
    head = _integrated(tmp_path)
    github = GitHub(head, _observation(head))
    _close(tmp_path, github, also=["extra"], runs=3)
    assert github.observe_calls == [(sorted([BRANCH, "extra", "hillclimb/w8-close"]), BRANCH, 10, ())]
    assert crc.retake_arguments({"runs_per_branch": 25, "branches": {"x": {}}}, "b", [], 12) == (["b", "x"], 25)
    assert crc.retake_arguments({}, "b", [], 40) == (["b"], 40)


def test_a_closed_head_is_not_retaken_and_needs_no_network(tmp_path: Path) -> None:
    head = _integrated(tmp_path)
    _close(tmp_path, GitHub(head, _observation(head)))
    closed = _git(tmp_path, "rev-parse", "HEAD")
    again = GitHub(head, _observation(head))
    assert _close(tmp_path, again)["id"] == 900
    assert (again.probe_calls, again.observe_calls) == (0, [])
    assert _git(tmp_path, "rev-parse", "HEAD") == closed


def test_a_close_interrupted_before_the_stamp_resumes_with_the_stamp_alone(tmp_path: Path) -> None:
    head = _integrated(tmp_path)
    with pytest.raises(crc.Refusal, match="stamper stopped"):
        crc.close(tmp_path, prober=GitHub(head, _observation(head)).probe, observer=GitHub(head, _observation(head)).observe,
                  stamper=lambda _r: (_ for _ in ()).throw(crc.Refusal(["stamper stopped"])), say=lambda _m: None)  # fmt: skip
    assert _git(tmp_path, "rev-list", "--count", f"{head}..HEAD") == "1"
    reasons, _ = crc.check_closed(tmp_path)
    assert len(reasons) == 1 and "paper stamp" in reasons[0]
    offline = GitHub(head, _observation(head))
    _close(tmp_path, offline)
    assert (offline.probe_calls, offline.observe_calls) == (0, [])
    assert crc.check_closed(tmp_path)[0] == []


# --- refusals: nothing is written -----------------------------------------------------------


def test_refuses_a_tree_with_uncommitted_changes(tmp_path: Path) -> None:
    head = _integrated(tmp_path)
    (tmp_path / "a").write_text("edited")
    with pytest.raises(crc.Refusal, match="uncommitted"):
        _close(tmp_path, GitHub(head, _observation(head)))
    assert _git(tmp_path, "rev-parse", "HEAD") == head


def test_refuses_a_detached_head(tmp_path: Path) -> None:
    head = _integrated(tmp_path)
    _git(tmp_path, "checkout", "-q", "--detach")
    _refused(tmp_path, GitHub(head, _observation(head)), "detached")


def test_refuses_a_head_that_is_not_the_pushed_one(tmp_path: Path) -> None:
    pushed = _integrated(tmp_path)
    _commit(tmp_path, "unpushed")
    github = GitHub(pushed, _observation(pushed))
    _refused(tmp_path, github, "push this commit")
    assert github.observe_calls == []


def test_refuses_a_branch_github_does_not_have(tmp_path: Path) -> None:
    head = _integrated(tmp_path)
    _refused(tmp_path, GitHub(head, _observation(head), probes=[{"http_status": 404, "head_sha": None, "runs": None}]), "HTTP 404")


@pytest.mark.parametrize(
    ("observation", "match"),
    [
        ({"conclusion": "failure"}, "concluded `failure`"),
        ({"conclusion": "cancelled"}, "concluded `cancelled`"),
        ({"conclusion": None, "status": "in_progress"}, "has not finished"),
        ({"no_run": True}, "no run of the workflow"),
    ],
)
def test_refuses_a_head_whose_run_is_not_green(tmp_path: Path, observation: dict[str, Any], match: str) -> None:
    head = _integrated(tmp_path)
    github = GitHub(head, _observation(head, **observation))
    _refused(tmp_path, github, match)
    assert github.observe_calls == [], "the full observation is not taken for a head the probe already refused"


def test_waits_for_a_run_that_has_not_finished_and_only_as_long_as_asked(tmp_path: Path) -> None:
    head = _integrated(tmp_path)
    running = {"http_status": 200, "head_sha": head, "runs": [{"id": 900, "status": "in_progress", "conclusion": None}]}
    patient = GitHub(head, _observation(head), probes=[dict(running), dict(running)])
    assert _close(tmp_path, patient, wait_minutes=30)["id"] == 900
    assert patient.probe_calls == 3


def test_waiting_does_not_outlast_a_red_run(tmp_path: Path) -> None:
    head = _integrated(tmp_path)
    running = {"http_status": 200, "head_sha": head, "runs": [{"id": 900, "status": "queued", "conclusion": None}]}
    red = {"http_status": 200, "head_sha": head, "runs": [{"id": 900, "status": "completed", "conclusion": "failure"}]}
    github = GitHub(head, _observation(head), probes=[running, red])
    _refused(tmp_path, github, "concluded `failure`", wait_minutes=30)
    assert github.probe_calls == 2


@pytest.mark.parametrize(
    ("change", "match"),
    [
        (lambda o, head: o["remote_heads"]["contained_in"].update(head_sha="f" * 40), "not pushed, or something was pushed after it"),
        (lambda o, head: o["remote_heads"].update(http_status=502), "branch list was not read"),
        (lambda o, head: o["branches"][BRANCH]["runs"][0]["jobs"][2].update(conclusion="failure"), "job `validate`: `failure`"),
        (lambda o, head: o["branches"][BRANCH]["runs"][0]["jobs"][1].update(conclusion="skipped"), "job `space`: `skipped`"),
        (lambda o, head: o["branches"][BRANCH]["runs"][0].update(jobs=None), "jobs of run 900 were not read"),
        (lambda o, head: o["branches"][BRANCH].update(runs=[]), "not among the runs listed"),
        (lambda o, head: o["branches"][BRANCH]["runs"][0].update(head_sha="e" * 40), "is listed on eeeeeeeeeeee"),
        (lambda o, head: o["remote_heads"]["heads"][0]["runs_for_head"][0].update(conclusion="failure", failed_steps=["validate: make validate"]), "failed at validate: make validate"),
    ],
)
def test_the_observation_is_judged_before_it_is_written(tmp_path: Path, change: Any, match: str) -> None:
    """The probe said green; the full observation, taken a moment later, does not bear it out."""
    head = _integrated(tmp_path)
    observation = _observation(head)
    green_probe = {"http_status": 200, "head_sha": head, "runs": [{"id": 900, "status": "completed", "conclusion": "success"}]}
    change(observation, head)
    _refused(tmp_path, GitHub(head, observation, probes=[green_probe]), match)


def test_refuses_a_retake_that_drops_a_run_committed_evidence_is_filed_under(tmp_path: Path) -> None:
    head = _integrated(tmp_path)
    _commit(tmp_path, "docs/observations/ci-logs/100/excerpt.json", "{}")
    head = _git(tmp_path, "rev-parse", "HEAD")
    _commit(tmp_path, crc.STAMP, _stamp_text(ept.content_revision(tmp_path)))
    head = _git(tmp_path, "rev-parse", "HEAD")
    _refused(tmp_path, GitHub(head, _observation(head)), "no longer lists run 100")
    moved = _observation(head, other_runs={"hillclimb/w8-close": [_run(100, "d" * 40)]})
    _refused(tmp_path, GitHub(head, moved), "the committed record had it on")


def test_a_gate_that_fails_on_the_written_record_restores_the_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    head = _integrated(tmp_path)
    monkeypatch.setattr(crc, "RECORD_GATES", (*crc.RECORD_GATES, lambda _root: ["a gate over the record found something"]))
    _refused(tmp_path, GitHub(head, _observation(head)), "found something")


def test_refuses_a_stamp_retake_that_changes_another_file(tmp_path: Path) -> None:
    head = _integrated(tmp_path)

    def careless(root: Path) -> None:
        _stamper(root)
        (root / "a").write_text("a generated table moved")

    with pytest.raises(crc.Refusal, match="not `paper/generated/provenance.tex` alone"):
        crc.close(tmp_path, prober=GitHub(head, _observation(head)).probe, observer=GitHub(head, _observation(head)).observe, stamper=careless, say=lambda _m: None)
    assert _git(tmp_path, "status", "--porcelain", "--untracked-files=no") == ""
    assert _git(tmp_path, "rev-list", "--count", f"{head}..HEAD") == "1", "the record is committed; the stamp is not"
    assert crc.check_closed(tmp_path)[0] != []


def test_refuses_a_stamp_retake_that_changes_more_than_the_revision(tmp_path: Path) -> None:
    head = _integrated(tmp_path)

    def careless(root: Path) -> None:
        (root / crc.STAMP).write_text(_stamp_text(ept.content_revision(root)).replace("153", "154"))

    with pytest.raises(crc.Refusal, match="more of `paper/generated/provenance.tex` than its revision line"):
        crc.close(tmp_path, prober=GitHub(head, _observation(head)).probe, observer=GitHub(head, _observation(head)).observe, stamper=careless, say=lambda _m: None)
    assert _git(tmp_path, "status", "--porcelain", "--untracked-files=no") == ""


# --- the offline check refuses a stale record -----------------------------------------------


def _closed(root: Path) -> str:
    head = _integrated(root)
    _close(root, GitHub(head, _observation(head)))
    assert crc.check_closed(root)[0] == []
    return head


def _restamp(root: Path) -> None:
    _commit(root, crc.STAMP, _stamp_text(ept.content_revision(root)))


def test_check_refuses_a_content_commit_after_the_recorded_head(tmp_path: Path) -> None:
    _closed(tmp_path)
    _commit(tmp_path, "src-change")
    _restamp(tmp_path)
    reasons, _ = crc.check_closed(tmp_path)
    assert reasons == ["`src-change` changed after the recorded head"]


def test_check_refuses_a_merge_after_the_recorded_head_even_when_the_handoff_says_so(tmp_path: Path) -> None:
    _closed(tmp_path)
    _git(tmp_path, "checkout", "-q", "-b", "late")
    _commit(tmp_path, "late-file")
    _git(tmp_path, "checkout", "-q", BRANCH)
    _git(tmp_path, "merge", "-q", "--no-ff", "-m", "merge late", "late")
    crs.write_status(tmp_path)
    _commit(tmp_path, "handoff-updated")
    assert crs.check_status(tmp_path).startswith("the record predates"), "the validate gate passes: the handoff is truthful"
    reasons, _ = crc.check_closed(tmp_path)
    assert len(reasons) == 1 and "predates an integration" in reasons[0]


def test_check_refuses_a_handoff_edit_outside_the_status_block(tmp_path: Path) -> None:
    _closed(tmp_path)
    handoff = (tmp_path / crc.HANDOFF).read_text()
    _commit(tmp_path, crc.HANDOFF, handoff.replace("after\n", "after, and the head is green\n"))
    _restamp(tmp_path)
    assert crc.check_closed(tmp_path)[0] == [f"`{crc.HANDOFF}` changed outside its ci-runs-status block after the recorded head"]


def test_check_refuses_a_stamp_file_changed_beyond_its_revision(tmp_path: Path) -> None:
    _closed(tmp_path)
    _commit(tmp_path, crc.STAMP, (tmp_path / crc.STAMP).read_text().replace("153", "154"))
    assert f"`{crc.STAMP}` changed in more than its revision line after the recorded head" in crc.check_closed(tmp_path)[0]


def test_check_refuses_a_stale_stamp(tmp_path: Path) -> None:
    _closed(tmp_path)
    _commit(tmp_path, crc.STAMP, _stamp_text("0" * 12))
    reasons, _ = crc.check_closed(tmp_path)
    assert len(reasons) == 1 and reasons[0].startswith("the paper stamp names 000000000000")


def test_check_refuses_a_record_edited_to_say_green(tmp_path: Path) -> None:
    """A red run recorded by hand as the close would record a green one: the rendering and the jobs give it away."""
    head = _integrated(tmp_path)
    red = _observation(head, conclusion="failure", jobs={"history": "success", "space": "success", "validate": "failure"})
    (tmp_path / crc.SNAPSHOT).write_text(json.dumps(red, indent=2, sort_keys=True) + "\n")
    (tmp_path / crc.RENDERED).write_text(ocr.render(red))
    crs.write_status(tmp_path)
    _commit(tmp_path, "red-recorded")
    _restamp(tmp_path)
    assert any("concluded `failure`" in r for r in crc.check_closed(tmp_path)[0])
    edited = json.loads((tmp_path / crc.SNAPSHOT).read_text())
    edited["remote_heads"]["heads"][0]["runs_for_head"][0]["conclusion"] = "success"
    (tmp_path / crc.SNAPSHOT).write_text(json.dumps(edited, indent=2, sort_keys=True) + "\n")
    crs.write_status(tmp_path)
    _commit(tmp_path, "edited")
    _restamp(tmp_path)
    reasons, _ = crc.check_closed(tmp_path)
    assert any("`completed`/`failure` in the branch's table" in r for r in reasons)
    assert any("job `validate`: `failure`" in r for r in reasons)
    assert any("not the rendering" in r for r in reasons)


def test_check_reads_what_is_committed_not_the_working_copy(tmp_path: Path) -> None:
    _closed(tmp_path)
    (tmp_path / crc.SNAPSHOT).write_text("{}\n")
    reasons, _ = crc.check_closed(tmp_path)
    assert len(reasons) == 1 and "uncommitted changes" in reasons[0]


def test_check_says_when_it_cannot_compare(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / crc.SNAPSHOT).write_text("{}")
    reasons, _ = crc.check_closed(tmp_path)
    assert len(reasons) == 1 and "no git history" in reasons[0]


def test_under_a_pull_request_the_check_is_of_the_pull_requests_head(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _closed(tmp_path)
    closed = _git(tmp_path, "rev-parse", "HEAD")
    _git(tmp_path, "checkout", "-q", "-b", "base", "HEAD~3")
    _commit(tmp_path, "base-moved")
    _git(tmp_path, "merge", "-q", "--no-ff", "-m", "github's merge", closed)
    assert crc.record_reasons(tmp_path)[0] != []
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    assert crc.record_reasons(tmp_path)[0] == []


# --- the head the previous close left --------------------------------------------------------

PREVIOUS = "hillclimb/w8-integrated"


def _next_integration(root: Path) -> tuple[str, str, str]:
    """A closed head on PREVIOUS, then the next wave: a new branch from it, a merge, an entry, a stamp, pushed.
    Returns (the head the first close recorded, the head that close left, the new head)."""
    _git(root, "init", "-q", "-b", PREVIOUS)
    _commit(root, "a")
    (root / "docs").mkdir()
    (root / crc.HANDOFF).write_text(f"# handoff\n\nbefore\n{crs.STATUS_BEGIN}\nplaceholder\n{crs.STATUS_END}\nafter\n")
    _commit(root, crc.STAMP, _stamp_text("0" * 12))
    recorded = _commit(root, crc.STAMP, _stamp_text(ept.content_revision(root)))
    _close(root, GitHub(recorded, _observation(recorded, branch=PREVIOUS, run_id=800)))
    left = _git(root, "rev-parse", "HEAD")
    assert _git(root, "rev-list", "--count", f"{recorded}..{left}") == "2" and crc.check_closed(root)[0] == []
    _git(root, "checkout", "-q", "-b", "worker")
    _commit(root, "worker-file")
    _git(root, "checkout", "-q", "-b", BRANCH, left)
    _git(root, "merge", "-q", "--no-ff", "-m", "merge worker", "worker")
    crs.write_status(root)
    _commit(root, "integration-entry")
    _restamp(root)
    return recorded, left, _git(root, "rev-parse", "HEAD")


def _left_run(left: str, **kwargs: Any) -> dict[str, list[dict[str, Any]]]:
    return {PREVIOUS: [_run(801, left, **kwargs)]}


def test_the_next_close_records_the_run_of_the_head_the_previous_close_left(tmp_path: Path) -> None:
    """The shape of the eighth close: it recorded one commit and left another two commits later,
    whose run no committed file showed. The ninth close writes how it ended, and when it was written."""
    recorded, left, head = _next_integration(tmp_path)
    assert crc.close_commits(tmp_path, recorded, head) == _git(tmp_path, "rev-list", "--reverse", f"{recorded}..{left}").splitlines()
    assert f"the head the previous close left is {left[:12]}" in crc.plan(tmp_path) and "lists no run of it" in crc.plan(tmp_path)
    github = GitHub(head, _observation(head, other_runs=_left_run(left)))
    done = _close(tmp_path, github)
    assert github.observe_calls[0][0] == sorted([BRANCH, PREVIOUS])
    block = json.loads((tmp_path / crc.SNAPSHOT).read_text())[crc.PREVIOUS_CLOSE]
    assert block["record"] == {"branch": PREVIOUS, "head_sha": recorded, "observed_at": "2026-01-01T00:10:00Z", "run_id": 800, "state": "success"}
    assert (block["left_head"], block["answer"], block["runs_in_replaced_record"]) == (left, crc.LISTED, [])
    assert [(r["id"], r["conclusion"], r["listed_under"]) for r in block["runs"]] == [(801, "success", f"the runs of `{PREVIOUS}`")]
    assert [j["name"] for j in block["runs"][0]["jobs"]] == ["history", "space", "validate"]
    page = (tmp_path / crc.RENDERED).read_text()
    assert "## The head the previous close left" in page and f"The last, `{left[:12]}`, committed" in page
    assert "after the fact" in page and "not when the run ended" in page and "- run 801, job `validate`: `success`" in page
    assert crc.check_closed(tmp_path)[0] == []
    assert f"The head the previous close left, {left[:12]}" in crc.closed_sentence(done) and "after the fact: run 801 `success`" in crc.closed_sentence(done)


def test_the_next_close_asks_for_an_owed_closed_head_by_exact_commit_and_can_settle_it_without_its_branch(tmp_path: Path) -> None:
    """A branch name is movable evidence; the closed head is not. The retake derives the owed
    commit from history, asks GitHub for that SHA, and a run found only there settles it."""
    _, left, head = _next_integration(tmp_path)
    named = {
        left: [
            {
                "id": 801, "url": "https://example.invalid/runs/801", "event": "push", "head_branch": PREVIOUS,
                "status": "completed", "conclusion": "success", "created_at": "2026-01-01T00:01:00Z",
            }
        ]
    }
    github = GitHub(head, _observation(head, named_runs=named))
    done = _close(tmp_path, github)
    assert github.observe_calls[0][3] == (left,)
    written = json.loads((tmp_path / crc.SNAPSHOT).read_text())
    assert written["named_heads"]["heads"][0]["head_sha"] == left
    block = written[crc.PREVIOUS_CLOSE]
    assert block["answer"] == crc.LISTED and block["runs"][0]["id"] == 801
    assert block["runs"][0]["listed_under"].startswith(f"the exact-commit read of `{left[:12]}`")
    assert crc.check_closed(tmp_path)[0] == []
    assert "run 801 `success`" in crc.closed_sentence(done)


def test_refuses_a_retake_that_does_not_list_the_run_of_the_head_the_previous_close_left(tmp_path: Path) -> None:
    _, left, head = _next_integration(tmp_path)
    _refused(tmp_path, GitHub(head, _observation(head)), f"lists no run of {left[:12]}, the head the previous close left")
    _close(tmp_path, GitHub(head, _observation(head)), allow_unlisted_previous_close=True)
    assert json.loads((tmp_path / crc.SNAPSHOT).read_text())[crc.PREVIOUS_CLOSE]["answer"] == crc.NOT_LISTED
    assert "**Not listed.**" in (tmp_path / crc.RENDERED).read_text()
    reasons, done = crc.check_closed(tmp_path)
    assert reasons == [] and done is not None and "NOT LISTED" in crc.closed_sentence(done)


def test_a_previous_head_github_ran_nothing_on_is_recorded_as_that(tmp_path: Path) -> None:
    _, left, head = _next_integration(tmp_path)
    observation = _observation(head)
    observation["remote_heads"]["heads"].append({"branch": PREVIOUS, "head_sha": left, "push_filter_matches": True, "runs_http_status": 200, "runs_for_head": [], "ancestor_of_containing_head": True})
    _close(tmp_path, GitHub(head, observation))
    assert json.loads((tmp_path / crc.SNAPSHOT).read_text())[crc.PREVIOUS_CLOSE]["answer"] == crc.NO_RUN
    assert f"GitHub listed no run of the workflow on `{left[:12]}`" in (tmp_path / crc.RENDERED).read_text()


def test_a_failed_run_of_the_previous_head_is_recorded_and_does_not_stop_the_close(tmp_path: Path) -> None:
    """The close is of this head, which is green. What the last head's run did is written down either way."""
    _, left, head = _next_integration(tmp_path)
    red = _left_run(left, conclusion="failure", jobs={"history": "success", "space": "success", "validate": "failure"})
    said: list[str] = []
    github = GitHub(head, _observation(head, other_runs=red))
    crc.close(tmp_path, prober=github.probe, observer=github.observe, stamper=_stamper, sleep=lambda _s: None, say=said.append)
    assert any("NOTE run 801" in line and "`failure`" in line for line in said)
    page = (tmp_path / crc.RENDERED).read_text()
    assert "- run 801, job `validate`: `failure`" in page
    assert crc.check_closed(tmp_path)[0] == []


def test_refuses_while_the_run_of_the_previous_head_has_not_finished(tmp_path: Path) -> None:
    _, left, head = _next_integration(tmp_path)
    _refused(tmp_path, GitHub(head, _observation(head, other_runs=_left_run(left, status="in_progress", conclusion=None))), "run 801 of .* has not finished")


def test_check_refuses_an_account_of_the_previous_head_that_was_edited_or_removed(tmp_path: Path) -> None:
    """A failed run of the last head, retyped as a pass in the account and re-rendered: the tables it was derived from give it away."""
    _, left, head = _next_integration(tmp_path)
    red = _left_run(left, conclusion="failure", jobs={"history": "success", "space": "success", "validate": "failure"})
    _close(tmp_path, GitHub(head, _observation(head, other_runs=red)))
    closed = _git(tmp_path, "rev-parse", "HEAD")
    snapshot = json.loads((tmp_path / crc.SNAPSHOT).read_text())

    def recommit(changed: dict[str, Any]) -> list[str]:
        _git(tmp_path, "checkout", "-q", "-B", BRANCH, closed)
        (tmp_path / crc.SNAPSHOT).write_text(json.dumps(changed, indent=2, sort_keys=True) + "\n")
        (tmp_path / crc.RENDERED).write_text(ocr.render(changed))
        _commit(tmp_path, "edited")
        _restamp(tmp_path)
        return crc.check_closed(tmp_path)[0]

    edited = json.loads(json.dumps(snapshot))
    edited[crc.PREVIOUS_CLOSE]["runs"][0]["conclusion"] = "success"
    edited[crc.PREVIOUS_CLOSE]["runs"][0]["jobs"][2]["conclusion"] = "success"
    assert any("`previous_close` is not what this history and the record's own tables give" in r for r in recommit(edited))
    removed = {k: v for k, v in snapshot.items() if k != crc.PREVIOUS_CLOSE}
    assert any(f"does not say what it shows of the head the previous close left ({left[:12]})" in r for r in recommit(removed))


def test_a_commit_that_changed_anything_else_is_not_a_close_commit(tmp_path: Path) -> None:
    """Only commits whose trees are the recorded head's, the record aside, count as what a close left."""
    recorded, left, head = _next_integration(tmp_path)
    assert head not in crc.close_commits(tmp_path, recorded, head)
    assert crc.close_commits(tmp_path, left, head) == []
    assert crc.runs_on({"branches": {}, "remote_heads": {"heads": [{"branch": "b", "head_sha": left, "runs_for_head": [{"id": 7, "status": "completed", "conclusion": "success"}]}]}}, left)[0]["listed_under"] == "the head of `b`"


def test_a_run_of_the_same_commit_for_another_branch_is_listed_as_that_and_newest_first() -> None:
    """Rehearsed against GitHub: a worker branch pushed at the head the eighth close left had a run of that commit."""
    left = "a" * 40
    runs = [
        {"id": 1000, "head_branch": "worker", "status": "in_progress", "conclusion": None},
        {"id": 999, "head_branch": "integrated", "status": "completed", "conclusion": "success"},
    ]
    snapshot = {"branches": {}, "remote_heads": {"heads": [{"branch": "integrated", "head_sha": left, "runs_http_status": 200, "runs_for_head": runs}]}}
    listed = crc.runs_on(snapshot, left)
    assert [(r["id"], r["listed_under"]) for r in listed] == [(1000, "the head of `integrated`, a run for `worker`"), (999, "the head of `integrated`")]
    block = {"commits": [left], "left_head": left, "answer": crc.LISTED, "runs": listed, "record": {"branch": "integrated"}}
    assert any("1000" in reason and "has not finished" in reason for reason in crc.previous_close_reasons(block))


def _shared_commit(head: str, *, newest: dict[str, Any], own: dict[str, Any] | None = None) -> dict[str, Any]:
    """The head's own green run 900, and a run of the same commit for a branch pushed at it afterwards."""
    observation = _observation(head)
    runs = observation["remote_heads"]["heads"][0]["runs_for_head"]
    runs[0].update(own or {})
    runs.insert(0, {"id": 1000, "url": "https://example.invalid/runs/1000", "event": "push", "head_branch": "hillclimb/w9/worker", **newest})
    return observation


def test_the_head_is_closed_on_its_own_run_when_another_branch_was_pushed_at_the_same_commit(tmp_path: Path) -> None:
    """Rehearsed against GitHub on 7a4da8d: run 46890228866, for a worker branch, was the newest of the
    commit and is in no table of the integrated branch; the close said "raise RUNS" and could not be satisfied."""
    head = _integrated(tmp_path)
    observation = _shared_commit(head, newest={"status": "completed", "conclusion": "success"})
    assert crc.green_run_reasons(observation, BRANCH, head) == []
    assert crc.green_run(observation, BRANCH)["id"] == 900
    recorded = crc.close(tmp_path, prober=GitHub(head, observation).probe, observer=GitHub(head, observation).observe, stamper=_stamper, say=lambda _: None)
    assert recorded["id"] == 900 and crc.check_closed(tmp_path)[0] == []


@pytest.mark.parametrize(
    ("newest", "own", "match"),
    [
        ({"status": "in_progress", "conclusion": None}, None, "run 1000 of .* has not finished"),
        ({"status": "completed", "conclusion": "failure"}, None, "run 1000 of .* concluded `failure`"),
        ({"status": "completed", "conclusion": "success"}, {"conclusion": "failure"}, "run 900 of .*, the one for `hillclimb/w9-integrated`, stands at `failure`"),
        ({"status": "completed", "conclusion": "success"}, {"head_branch": "hillclimb/w9/other"}, "no run of .* was for `hillclimb/w9-integrated`"),
    ],
)
def test_a_run_for_another_branch_does_not_stand_in_for_the_heads_own_and_does_not_hide_a_red_one(
    tmp_path: Path, newest: dict[str, Any], own: dict[str, Any] | None, match: str
) -> None:
    """Nothing is relaxed: the newest run of the commit must still be green, and so must the branch's own."""
    import re

    head = _integrated(tmp_path)
    reasons = crc.green_run_reasons(_shared_commit(head, newest=newest, own=own), BRANCH, head)
    assert len(reasons) == 1 and re.search(match, reasons[0]), reasons


def test_a_list_of_runs_that_names_no_branch_is_read_as_it_always_was() -> None:
    runs = [{"id": 2, "status": "completed", "conclusion": "success"}, {"id": 1, "status": "completed", "conclusion": "failure"}]
    assert crc.branch_run(runs, "any") == runs[0] and crc.branch_run([], "any") is None


def test_a_record_without_the_account_renders_as_it_always_did() -> None:
    snapshot = json.loads((_REPO / crc.SNAPSHOT).read_text())
    if crc.PREVIOUS_CLOSE not in snapshot:
        assert "## The head the previous close left" not in ocr.render(snapshot)
    assert ocr.render({k: v for k, v in snapshot.items() if k != crc.PREVIOUS_CLOSE}) == ocr.render({**snapshot, crc.PREVIOUS_CLOSE: None})


# --- this repository ------------------------------------------------------------------------


def test_the_commands_exist_and_the_strict_check_is_not_in_validate() -> None:
    """The first push of an integrated head cannot pass the strict check (its run does not exist
    yet), so it must not become a prerequisite of `validate`; D140's check stays the one there."""
    makefile = (_REPO / "Makefile").read_text()
    rules = {line.split(":", 1)[0]: line.split(":", 1)[1].split("##")[0].split() for line in makefile.splitlines() if line and line[0].isalpha() and ":" in line and "=" not in line.split(":", 1)[0]}
    assert {"ci-record-close", "check-ci-record-close", "ci-record-close-plan"} <= set(rules)
    assert "check-ci-runs-status" in rules["validate"]
    assert "check-ci-record-close" not in rules["validate"] and "ci-record-close" not in rules["validate"]
    phony = makefile.split(".PHONY:", 1)[1].split("\n\n", 1)[0]
    assert all(f" {name}" in phony for name in ("ci-record-close", "check-ci-record-close", "ci-record-close-plan"))


def test_on_this_repository_the_check_agrees_with_the_handoff_gate() -> None:
    """Whatever state this checkout is in, the strict check never passes where D140's block says
    the record is not of this line, and the plan never raises."""
    if crs.history_available(_REPO):
        pytest.skip("no history to compare in this checkout")
    reasons, recorded = crc.check_closed(_REPO)
    _, word = crs.status_block(_REPO)
    if word != crs.CURRENT:
        assert reasons, f"the record is `{word}` and the strict check passed"
    if not reasons:
        assert recorded is not None and recorded["head_sha"] and recorded["id"]
    assert crc.plan(_REPO)


def test_the_close_never_pushes_or_rewrites_history() -> None:
    source = (_REPO / "scripts" / "ci_record_close.py").read_text()
    code = source.split('"""', 2)[2]
    for word in ('"push"', '"--amend"', '"reset"', '"rebase"', '"--force"', '"tag"', "--no-verify"):
        assert word not in code, word


# --- the order of the runs (scripts/close_runs.py, D203), asked by the close ----------------------


def _record_retaken_inside_the_next_close(root: Path) -> tuple[str, str]:
    """The twelfth close's shape: the order retakes the run record (`make ci-runs-all`) for a red
    pushed head of this close before `make ci-record-close`, so the record the close replaces
    names that head and not the one the close before recorded. Returns (the head the close
    before left, the new head)."""
    _, left, red = _next_integration(root)
    (root / crc.SNAPSHOT).write_text(json.dumps(_observation(red, run_id=850, conclusion="failure", jobs={"history": "success", "space": "success", "validate": "failure"}), indent=2, sort_keys=True) + "\n")
    (root / crc.RENDERED).write_text(ocr.render(json.loads((root / crc.SNAPSHOT).read_text())))
    crs.write_status(root)
    _commit(root, "fix")
    _restamp(root)
    return left, _git(root, "rev-parse", "HEAD")


def test_a_record_retaken_inside_the_close_hides_the_previous_closed_head_from_the_replaced_record_and_not_from_history(tmp_path: Path) -> None:
    """D203's finding, as a refusal. `previous_close` reads the record being replaced, which names
    a red head of this close, so it has nothing to ask. The close's shape in history still names
    the head the close before left, and a reading that lists no run of it writes nothing."""
    left, head = _record_retaken_inside_the_next_close(tmp_path)
    reading = _observation(head)
    block = crc.previous_close(tmp_path, head, json.loads((tmp_path / crc.SNAPSHOT).read_text()), reading)
    assert not block.get("commits") and crc.previous_close_reasons(block) == []
    before = _git(tmp_path, "rev-parse", "HEAD")
    _refused(tmp_path, GitHub(head, reading), f"close runs: no committed run record lists a finished run of {left[:12]}, a head an earlier close left, and this reading of the listing lists none")
    assert _git(tmp_path, "rev-parse", "HEAD") == before and _git(tmp_path, "status", "--porcelain", "--untracked-files=no") == ""


def test_the_same_close_goes_on_when_its_reading_lists_the_previous_closed_heads_run_finished_and_not_while_it_runs(tmp_path: Path) -> None:
    import close_runs

    left, head = _record_retaken_inside_the_next_close(tmp_path)
    _refused(tmp_path, GitHub(head, _observation(head, other_runs=_left_run(left, status="in_progress", conclusion=None))), f"of {left[:12]}, a head an earlier close left, has not finished in this reading")
    _close(tmp_path, GitHub(head, _observation(head, other_runs=_left_run(left, conclusion="failure"))))
    assert crc.check_closed(tmp_path)[0] == []
    seen = close_runs.witness(tmp_path)
    # the first closed head is settled by the close's own first commit; the new closed head is owed, and nothing else
    assert seen["violations"] == [] and seen["owed"] == [_git(tmp_path, "rev-parse", "HEAD")]
    assert [r["state"] for r in seen["closes"][0]["left_head_runs"]] == ["failure"]


def test_a_previous_closed_head_no_reading_lists_goes_by_only_when_asked_and_the_close_says_what_follows(tmp_path: Path) -> None:
    left, head = _record_retaken_inside_the_next_close(tmp_path)
    said: list[str] = []
    assert crc.close_runs_reasons(tmp_path, _observation(head), allow_unlisted=True, say=said.append) == []
    assert len(said) == 1 and left[:12] in said[0] and "going on as asked" in said[0] and "`make close-runs-witness` fails" in said[0]
    assert len(crc.close_runs_reasons(tmp_path, _observation(head), say=said.append)) == 1


def test_a_run_the_reading_lists_unfinished_on_a_commit_since_the_last_close_refuses(tmp_path: Path) -> None:
    left, head = _record_retaken_inside_the_next_close(tmp_path)
    merged = _git(tmp_path, "rev-parse", "worker")
    going = {**_left_run(left), "worker": [_run(860, merged, status="in_progress", conclusion=None)]}
    _refused(tmp_path, GitHub(head, _observation(head, other_runs=going)), f"close runs: run 860 of {merged[:12]} has not finished in this reading: it can still end red")


def test_the_close_asks_the_order_of_the_runs_before_it_writes() -> None:
    import inspect

    source = inspect.getsource(crc.close)
    assert source.index("close_runs_reasons(") < source.index("write_text(")
