"""Ask GitHub which runs of the validation workflow exist for a branch, and write that down.

`scripts/check_ci_workflow.py` proves the workflow file *would* run on an integration branch.
It cannot prove GitHub ran it: Actions can be disabled, a filter can be read differently from
how this repository reads it, and a run can fail. D107 left "the reworked CI workflow has not
been observed running on GitHub" open. This script is the observation (`docs/DECISIONS.md`
D110):

    python3 scripts/observe_ci_runs.py --branch <name> [--branch <name> ...]
    python3 scripts/observe_ci_runs.py --all-branches [--branch <name> ...] [--head-sha <sha> ...]
    python3 scripts/observe_ci_runs.py --render      # re-render the .md from the committed .json

`--all-branches` (D126) also asks which branches the remote has and, for the head commit of
each, whether a run of the workflow exists and how it concluded. A branch whose head has no
run is a pushed commit nothing validated; the table lists it as such.

`--contained-in <branch>` (D131, with `--all-branches`) also asks, for every head, whether the
commit is an ancestor of that branch's head, and for a head whose newest run failed, which
steps failed. A worker branch that was merged keeps its red run for ever: nothing is pushed to
it again, and deleting it is the owner's act. What can be said about it is whether the commits
it carries are in a branch whose head the workflow passed, and that is what the extra columns
and the closing sentence say. A red head that is *not* contained is listed by name.

`--runs N` (D153) records the N newest runs of each named branch and not the default five, and
writes N into the snapshot so the rendering states the limit it was taken with. A branch pushed
more than five times loses its older runs from a default record each time it is retaken.

`--head-sha SHA` (D223) asks the workflow's runs for one exact commit, whether or not a branch
still points at it. A closed head is a commit, not a branch name: recording its run later must
not depend on the branch it was pushed to surviving or staying still. The answer goes under
`named_heads`, beside and never inside the table of remote branch heads.

`docs/CI-RUNS.json` is what the API answered, with its timestamp; `docs/CI-RUNS.md` is rendered
from it and from nothing else, so no run id, conclusion or count in it is typed. It needs the
network and is **not** part of `make validate`; `scripts/check_ci_workflow.py` checks offline
that the committed `.md` is the rendering of the committed `.json`.

The filtered listings lag (D178). The runs of a branch are asked with `?branch=` and the runs
of a head with `?head_sha=`. GitHub has been seen to leave a finished run out of both answers
for most of an hour while the workflow's listing asked without a filter, and the run's own URL,
showed it. So the listing is also read without a filter, newest first, and a run it holds for
the branch or the commit asked about that the filtered answer lacks is added to that answer,
read again from the run's own URL. Nothing is ever taken out of a filtered answer, a filtered
listing that was not answered is not replaced, and the same reading is made of an added run as
of any other: a newer red run the filter had not caught up with is added exactly as a green one
is. The snapshot says under `unfiltered_listing` how much was read and names every run added
and where; a run that could not be read from its own URL is added as the listing gave it and
marked, and `scripts/ci_record_close.py` refuses a record that holds one.

A run is recorded for the commit it ran on. Committing this record makes a new commit, whose
own run is by construction not in the record: the snapshot says which commits it saw.

A run table whose first row is green was being read as a green branch. The rendering says, above
every branch and under each table, how many of the runs listed did not conclude `success` and
which, in words made from the rows (`green_chain_lead`, `green_chain_lines`); the durable list is
`scripts/ci_red_history.py`'s.

Read-only: anonymous GETs to api.github.com (a token in `GITHUB_TOKEN`, if set, is sent only to
raise the rate limit and is never written). Nothing is triggered, rerun or cancelled.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
SNAPSHOT_PATH = _ROOT / "docs" / "CI-RUNS.json"
RENDERED_PATH = _ROOT / "docs" / "CI-RUNS.md"
REPO = "caiotheodoro/vernier"
WORKFLOW_FILE = "ci.yml"
API = "https://api.github.com"
RUNS_PER_BRANCH = 5
UNFILTERED_KEY = "unfiltered_listing"
UNFILTERED_PAGES = 3  # of 100 runs each, newest first: what the unfiltered reading covers
OWN_URL, LISTING_ONLY = "the run's own URL", "the unfiltered listing only"
_UA = "vernier-observe-ci-runs (read-only)"


def _get_json(url: str) -> tuple[int, Any]:
    headers = {"User-Agent": _UA, "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, None


def _jobs(run_id: int) -> list[dict[str, Any]] | None:
    code, body = _get_json(f"{API}/repos/{REPO}/actions/runs/{run_id}/jobs?per_page=100")
    if code != 200 or not isinstance(body, dict):
        return None
    return [
        {
            "name": job.get("name"),
            "status": job.get("status"),
            "conclusion": job.get("conclusion"),
            "steps": [
                {"name": step.get("name"), "conclusion": step.get("conclusion")} for step in job.get("steps") or []
            ],
        }
        for job in sorted(body.get("jobs") or [], key=lambda j: str(j.get("name")))
    ]


class Unfiltered:
    """The workflow's runs asked without a filter, and what was added from them to a filtered answer.

    The filtered listings (`?branch=`, `?head_sha=`) are served from an index that has been seen
    to lag a finished run; the unfiltered listing and a run's own URL did not (D178). `merge`
    only ever adds a run to a filtered answer, and an answer that was not given stays not given."""

    def __init__(self, pages: int = UNFILTERED_PAGES) -> None:
        self.http_status: int | None = None
        self.total: int | None = None
        self.pages_read = 0
        self.runs: list[dict[str, Any]] = []
        self.added: list[dict[str, Any]] = []
        self._direct: dict[Any, tuple[int, Any]] = {}
        for page in range(1, pages + 1):
            code, body = _get_json(f"{API}/repos/{REPO}/actions/workflows/{WORKFLOW_FILE}/runs?per_page=100&page={page}")
            self.http_status = code
            if code != 200 or not isinstance(body, dict):
                break
            self.pages_read, self.total = page, body.get("total_count")
            found = body.get("workflow_runs") or []
            self.runs += found
            if len(found) < 100:
                break

    def merge(self, filtered: list[dict[str, Any]], key: str, value: str, to: str, limit: int) -> list[dict[str, Any]]:
        """`filtered` (raw runs, as the API listed them) plus every run read here whose `key` is
        `value` and that `filtered` lacks, newest first, at most `limit`."""
        have = {run.get("id") for run in filtered}
        missing = {
            run["id"]: run for run in self.runs if run.get(key) == value and run.get("id") is not None and run.get("id") not in have
        }
        if not missing:
            return filtered
        # Ranked as the listings gave them, cut to the limit, and only then read one by one: a run
        # older than the filtered answer's window is not a run the filter left out.
        ranked = sorted([*filtered, *missing.values()], key=lambda r: (str(r.get("created_at") or ""), int(r.get("id") or 0)), reverse=True)
        merged: list[dict[str, Any]] = []
        for run in ranked[:limit]:
            if run.get("id") not in missing:
                merged.append(run)
                continue
            if run["id"] not in self._direct:
                self._direct[run["id"]] = _get_json(f"{API}/repos/{REPO}/actions/runs/{run['id']}")
            code, body = self._direct[run["id"]]
            # The run's own answer is taken only when it is of the run the listing named: same id, commit and branch.
            own = code == 200 and isinstance(body, dict) and all(body.get(k) == run.get(k) for k in ("id", "head_sha", "head_branch"))
            chosen = body if own else run
            merged.append(chosen)
            self.added.append(
                {
                    "id": chosen.get("id"),
                    "head_sha": chosen.get("head_sha"),
                    "head_branch": chosen.get("head_branch"),
                    "status": chosen.get("status"),
                    "conclusion": chosen.get("conclusion"),
                    "to": to,
                    "read_from": OWN_URL if own else LISTING_ONLY,
                    "direct_http_status": code,
                }
            )
        return merged

    def record(self) -> dict[str, Any]:
        return {
            "http_status": self.http_status,
            "pages_read": self.pages_read,
            "runs_read": len(self.runs),
            "total_runs": self.total,
            "added": sorted(self.added, key=lambda a: (str(a["to"]), -int(a["id"] or 0))),
        }


def observe_branch(branch: str, limit: int = RUNS_PER_BRANCH, unfiltered: Unfiltered | None = None) -> dict[str, Any]:
    query = urllib.parse.urlencode({"branch": branch, "per_page": limit})
    code, body = _get_json(f"{API}/repos/{REPO}/actions/workflows/{WORKFLOW_FILE}/runs?{query}")
    if code != 200 or not isinstance(body, dict):
        return {"http_status": code, "total_runs": None, "runs": []}
    listed = body.get("workflow_runs") or []
    if unfiltered is not None:
        listed = unfiltered.merge(listed, "head_branch", branch, f"the runs of `{branch}`", limit)
    runs = []
    for run in listed:
        runs.append(
            {
                "id": run.get("id"),
                "url": run.get("html_url"),
                "event": run.get("event"),
                "head_sha": run.get("head_sha"),
                "status": run.get("status"),
                "conclusion": run.get("conclusion"),
                "attempt": run.get("run_attempt"),
                "created_at": run.get("created_at"),
                # Empty when no pull request was open for the head: the run came from the push alone.
                "pull_requests": len(run.get("pull_requests") or []),
                "jobs": _jobs(int(run["id"])) if run.get("id") is not None else None,
            }
        )
    return {"http_status": code, "total_runs": body.get("total_count"), "runs": runs}


def _failed_steps(run_id: int) -> list[str] | None:
    """`job: step` for every failed step of a run; a failed job with no failed step is named alone."""
    jobs = _jobs(run_id)
    if jobs is None:
        return None
    failed: list[str] = []
    for job in jobs:
        if job["conclusion"] != "failure":
            continue
        steps = [str(s["name"]) for s in job["steps"] if s["conclusion"] == "failure"]
        failed += [f"{job['name']}: {name}" for name in steps] or [str(job["name"])]
    return failed


def _is_ancestor(sha: str, of_sha: str) -> bool | None:
    """Whether `sha` is `of_sha` or an ancestor of it, by GitHub's comparison; None if not answered."""
    if sha == of_sha:
        return True
    code, body = _get_json(f"{API}/repos/{REPO}/compare/{of_sha}...{sha}")
    if code != 200 or not isinstance(body, dict) or "ahead_by" not in body:
        return None
    # base...head: `ahead_by` counts commits `sha` has that `of_sha` lacks.
    return bool(body["ahead_by"] == 0)


def observe_named_heads(head_shas: list[str], unfiltered: Unfiltered | None = None) -> dict[str, Any]:
    """The workflow's runs for exact commits, newest first. Unlike a branch table this does not
    move when a branch does; it is how a closed head's owed run can be settled after the fact."""
    heads: list[dict[str, Any]] = []
    for sha in sorted(set(head_shas)):
        query = urllib.parse.urlencode({"head_sha": sha, "per_page": RUNS_PER_BRANCH})
        run_code, run_body = _get_json(f"{API}/repos/{REPO}/actions/workflows/{WORKFLOW_FILE}/runs?{query}")
        runs = None
        if run_code == 200 and isinstance(run_body, dict):
            listed = run_body.get("workflow_runs") or []
            if unfiltered is not None:
                listed = unfiltered.merge(listed, "head_sha", sha, f"the exact commit `{sha[:12]}`", RUNS_PER_BRANCH)
            runs = [
                {
                    "id": run.get("id"),
                    "url": run.get("html_url"),
                    "event": run.get("event"),
                    "head_sha": sha,
                    "head_branch": run.get("head_branch"),
                    "status": run.get("status"),
                    "conclusion": run.get("conclusion"),
                    "created_at": run.get("created_at"),
                }
                for run in listed
            ]
        heads.append({"head_sha": sha, "runs_http_status": run_code, "runs_for_head": runs})
    return {"heads": heads}


def observe_heads(contained_in: str | None = None, unfiltered: Unfiltered | None = None) -> dict[str, Any]:
    """Every branch of the remote, and the runs of the workflow for the commit it points at."""
    import check_ci_workflow

    patterns = check_ci_workflow.push_patterns((_ROOT / check_ci_workflow.WORKFLOW).read_text())
    heads: list[dict[str, Any]] = []
    page = 1
    while True:
        code, body = _get_json(f"{API}/repos/{REPO}/branches?per_page=100&page={page}")
        if code != 200 or not isinstance(body, list):
            return {"http_status": code, "push_filter": patterns, "heads": []}
        for branch in body:
            name, sha = str(branch.get("name")), str((branch.get("commit") or {}).get("sha"))
            query = urllib.parse.urlencode({"head_sha": sha, "per_page": RUNS_PER_BRANCH})
            run_code, run_body = _get_json(f"{API}/repos/{REPO}/actions/workflows/{WORKFLOW_FILE}/runs?{query}")
            runs = None
            if run_code == 200 and isinstance(run_body, dict):
                listed = run_body.get("workflow_runs") or []
                if unfiltered is not None:
                    listed = unfiltered.merge(listed, "head_sha", sha, f"the head of `{name}`", RUNS_PER_BRANCH)
                runs = [
                    {
                        "id": run.get("id"),
                        "url": run.get("html_url"),
                        "event": run.get("event"),
                        "head_branch": run.get("head_branch"),
                        "status": run.get("status"),
                        "conclusion": run.get("conclusion"),
                    }
                    for run in listed
                ]
                if contained_in is not None and runs and runs[0]["conclusion"] == "failure" and runs[0]["id"] is not None:
                    runs[0]["failed_steps"] = _failed_steps(int(runs[0]["id"]))
            heads.append(
                {
                    "branch": name,
                    "head_sha": sha,
                    "push_filter_matches": check_ci_workflow.push_matches(name, patterns),
                    "runs_http_status": run_code,
                    "runs_for_head": runs,
                }
            )
        if len(body) < 100:
            break
        page += 1
    record: dict[str, Any] = {"http_status": 200, "push_filter": patterns, "heads": sorted(heads, key=lambda h: h["branch"])}
    if contained_in is not None:
        # Optional keys: a snapshot without them renders exactly as it did before D131.
        target = next((h for h in heads if h["branch"] == contained_in), None)
        record["contained_in"] = {"branch": contained_in, "head_sha": target["head_sha"] if target else None}
        for head in heads:
            head["ancestor_of_containing_head"] = _is_ancestor(head["head_sha"], target["head_sha"]) if target else None
    return record


def observe(
    branches: list[str], *, all_branches: bool = False, contained_in: str | None = None, runs: int = RUNS_PER_BRANCH, head_shas: list[str] | None = None
) -> dict[str, Any]:
    # Read first, so that a run that starts during the observation is at worst missing from it.
    unfiltered = Unfiltered()
    snapshot: dict[str, Any] = {
        "schema": "vernier.ci_runs/1",
        "observed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repository": REPO,
        "workflow": f".github/workflows/{WORKFLOW_FILE}",
        "branches": {branch: observe_branch(branch, runs, unfiltered) for branch in sorted(set(branches))},
    }
    if runs != RUNS_PER_BRANCH:
        # Optional key: a snapshot without it was taken with RUNS_PER_BRANCH and renders as it always did.
        # It bounds the per-branch tables only; a head's own runs are still read RUNS_PER_BRANCH at a time.
        snapshot["runs_per_branch"] = runs
    if all_branches:
        # Optional key: a snapshot without it renders exactly as it did before D126.
        snapshot["remote_heads"] = observe_heads(contained_in, unfiltered)
    if head_shas:
        # Optional key: a snapshot without it renders exactly as it did before exact-commit reads existed.
        snapshot["named_heads"] = observe_named_heads(head_shas, unfiltered)
    # Optional key (D178): a snapshot without it was taken from the filtered listings alone and renders as it always did.
    snapshot[UNFILTERED_KEY] = unfiltered.record()
    return snapshot


def unfiltered_reasons(snapshot: dict[str, Any]) -> list[str]:
    """Why a snapshot's unfiltered reading cannot be relied on. Empty for a snapshot taken before D178."""
    record = snapshot.get(UNFILTERED_KEY)
    if record is None:
        return []
    if not isinstance(record, dict) or record.get("http_status") != 200:
        status = record.get("http_status") if isinstance(record, dict) else None
        return [f"the workflow's runs were not read without a filter (HTTP {status}): a run the filtered listings lag on cannot be ruled out"]
    return [
        f"run {added.get('id')}, added to {added.get('to')} from the unfiltered listing, was not read from its own URL (HTTP {added.get('direct_http_status')})"
        for added in record.get("added") or []
        if added.get("read_from") != OWN_URL
    ]


def _render_named_heads(record: dict[str, Any]) -> list[str]:
    """Exact-commit reads (`--head-sha`), rendered separately from movable branch heads."""
    lines = [
        "## Commits named exactly",
        "",
        "These rows were asked by commit SHA, not by branch. A branch can move or be deleted; a closed",
        "head is a commit, and a later record settles its owed run only by reading that commit.",
        "",
        "| Commit | Runs read | Newest run | Its event | Started by a push to | Status | Conclusion | Created |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for head in record.get("heads") or []:
        runs = head.get("runs_for_head")
        newest = runs[0] if runs else None
        link = f"[{newest['id']}]({newest['url']})" if newest and newest.get("url") else (str(newest["id"]) if newest else "—")
        lines.append(
            f"| `{str(head.get('head_sha'))[:12]}` | {'not read' if runs is None else len(runs)} | {link} | "
            f"{_cell(newest.get('event')) if newest else '—'} | {_cell(newest.get('head_branch')) if newest else '—'} | "
            f"{_cell(newest.get('status')) if newest else '—'} | {_cell(newest.get('conclusion')) if newest else '—'} | {_cell(newest.get('created_at')) if newest else '—'} |"
        )
    lines.append("")
    return lines


def _render_unfiltered(record: dict[str, Any]) -> list[str]:
    lines = [
        "## The listing without a filter",
        "",
        "The tables above are GitHub's listings filtered by branch and by commit. Those have been seen to",
        "leave out a finished run for a time (`docs/DECISIONS.md` D178), so the workflow's runs were also",
        "read without a filter and a run found there for a branch or a head above, and missing from its",
        "filtered answer, was added to it. Nothing was removed from a filtered answer.",
        "",
    ]
    if record.get("http_status") != 200:
        return [*lines, f"The API answered HTTP {record.get('http_status')}: **the unfiltered listing was not read**, and the tables are the filtered answers alone.", ""]
    lines += [f"Read: {record.get('runs_read')} runs on {record.get('pages_read')} page(s), newest first; the workflow has {record.get('total_runs')} in total.", ""]
    added = record.get("added") or []
    if not added:
        return [*lines, "No run among those read was missing from a filtered answer.", ""]
    lines += [
        "Runs the filtered answers did not hold, added:",
        "",
        "| Run | Commit | Run for | Status | Conclusion | Added to | Read from |",
        "|---|---|---|---|---|---|---|",
        *(
            f"| {a.get('id')} | {_cell(str(a.get('head_sha'))[:12])} | {_cell(a.get('head_branch'))} | {_cell(a.get('status'))} | "
            f"{_cell(a.get('conclusion'))} | {a.get('to')} | {a.get('read_from')} (HTTP {a.get('direct_http_status')}) |"
            for a in added
        ),
        "",
    ]
    return lines


def head_state(head: dict[str, Any]) -> str:
    """One word for what the workflow said about a branch's head commit."""
    runs = head["runs_for_head"]
    if runs is None:
        return "not read"
    if not runs:
        return "no run"
    newest = runs[0]
    return str(newest["conclusion"] or newest["status"])


def _render_heads(record: dict[str, Any]) -> list[str]:
    lines = ["## Every branch of the remote, by its head commit", ""]
    if record["http_status"] != 200:
        return [*lines, f"The API answered HTTP {record['http_status']}: the branch list was not read.", ""]
    heads = record["heads"]
    containing = record.get("contained_in")
    lines += [
        "A run belongs to a commit. This table asks, for the commit each branch pointed at when it",
        "was observed, whether the workflow ran on it. The filter column applies the push filter of",
        f"the workflow in the checkout that made the observation (`{record['push_filter']}`); the",
        "workflow a push actually triggers is the one in the pushed commit, so a branch cut before",
        "the filter covered it matches here and still has no run. The same commit can be the head",
        "of more than one branch; a run started by a push to another branch counts for the commit",
        "and is listed with the branch that started it.",
        "",
        "| Branch | Head | Push filter matches | Runs for the head | Newest run | Its event | Started by a push to | Its conclusion |"
        + (" Failed at | Head is in the containing branch |" if containing else ""),
        "|---|---|---|---|---|---|---|---|" + ("---|---|" if containing else ""),
    ]
    for head in heads:
        runs = head["runs_for_head"]
        newest = runs[0] if runs else None
        link = f"[{newest['id']}]({newest['url']})" if newest else "—"
        event = _cell(newest["event"]) if newest else "—"
        started_by = _cell(newest["head_branch"]) if newest else "—"
        extra = ""
        if containing:
            failed = newest.get("failed_steps") if newest else None
            if newest and newest["conclusion"] == "failure":
                failed_cell = "not read" if failed is None else "; ".join(f"`{name}`" for name in failed) or "no failed step listed"
            else:
                failed_cell = "—"
            extra = f" {failed_cell} | {_contained_word(head.get('ancestor_of_containing_head'))} |"
        lines.append(
            f"| `{head['branch']}` | `{head['head_sha'][:12]}` | {'yes' if head['push_filter_matches'] else 'no'} | "
            f"{'not read' if runs is None else len(runs)} | {link} | {event} | {started_by} | {_cell(head_state(head))} |{extra}"
        )
    states = [head_state(h) for h in heads]
    named = states.count("success") + states.count("failure") + states.count("no run")
    lines += [
        "",
        f"Branches observed: {len(heads)}. Head has a run that concluded `success`: {states.count('success')}; "
        f"`failure`: {states.count('failure')}; no run for the head: {states.count('no run')}; "
        f"anything else (in progress, cancelled, not read): {len(heads) - named}. "
        f"Branches the push filter does not match: {sum(1 for h in heads if not h['push_filter_matches'])}.",
        "",
    ]
    if containing:
        lines += _render_containment(containing, heads)
    return lines


def _contained_word(value: object) -> str:
    if value is True:
        return "yes"
    return "no" if value is False else "not read"


def _render_containment(containing: dict[str, Any], heads: list[dict[str, Any]]) -> list[str]:
    """What the workflow said about the commits of the heads it did not pass.

    A head that is an ancestor of the containing branch's head has every one of its commits in
    that branch's history. If the workflow passed the containing head, the tree those commits
    led to passed the gates; the head's own run stays what it was, and is not restated as green.
    """
    branch = containing["branch"]
    target = next((h for h in heads if h["branch"] == branch), None)
    if target is None or containing.get("head_sha") is None:
        return [f"Containing branch `{branch}`: not among the branches observed, so no head was compared with it.", ""]
    target_state = head_state(target)
    not_green = [h for h in heads if head_state(h) != "success"]
    inside = [h for h in not_green if h.get("ancestor_of_containing_head") is True]
    outside = [h for h in not_green if h.get("ancestor_of_containing_head") is False]
    unread = [h for h in not_green if h.get("ancestor_of_containing_head") is None]
    lines = [
        f"Containing branch: `{branch}` at `{str(containing['head_sha'])[:12]}`, whose own newest run concluded "
        f"{_cell(target_state)}. Heads whose newest run is not `success` (failed, absent, unfinished or not read): "
        f"{len(not_green)}. Of those, ancestors of the containing head: {len(inside)}; not ancestors: {len(outside)}; "
        f"comparison not answered: {len(unread)}.",
        "",
    ]
    if target_state == "success":
        lines += [
            "For an ancestor, every commit the branch carries is in the history of a commit the workflow passed.",
            "What that run validated is the containing head's tree, not the branch's. The branch's own run is",
            "unchanged: it is a record of that commit before the merge, and nothing here reruns or relabels it.",
            "",
        ]
    else:
        lines += ["The containing head has no passing run, so containment says nothing about validation here.", ""]
    if outside:
        lines += ["Not `success` and not contained, so carrying commits no passing run is known to cover:", ""]
        lines += [f"- `{h['branch']}` at `{h['head_sha'][:12]}`: {_cell(head_state(h))}" for h in outside]
        lines.append("")
    return lines


def _render_previous_close(block: dict[str, Any], observed_at: str) -> list[str]:
    """The account `scripts/ci_record_close.py` derives of the head the close before this one left."""
    lines = ["", "## The head the previous close left", ""]
    record = block.get("record")
    if not record:
        return [*lines, f"Not derived: {block['why']}.", ""]
    first = (
        f"The record this one replaces was taken for `{record['branch']}` at `{str(record['head_sha'])[:12]}` "
        f"(observed {record['observed_at']}; its newest run then stood at `{record['state']}`, run {record['run_id']})."
    )
    if not block.get("commits"):
        return [*lines, first, f"Nothing further is recorded here: {block['why']}.", ""]
    left = str(block["left_head"])[:12]
    in_replaced = block["runs_in_replaced_record"]
    lines += [
        first,
        f"After that head, {len(block['commits'])} commit(s) changed nothing but that record, the handoff's status block and the paper",
        f"stamp's revision line: {', '.join(f'`{str(c)[:12]}`' for c in block['commits'])}. The last, `{left}`, committed",
        f"{block['left_head_committed_at']}, is the head that close left. "
        + (f"The replaced record lists run(s) {', '.join(in_replaced)} of it." if in_replaced else "The replaced record lists no run of it: it was written before that commit existed."),
        "",
    ]
    if block["answer"] == "listed":
        lines += [
            f"This record, observed {observed_at}, lists the following of `{left}`. It is written here after the fact, by the",
            "close that came next, and not when the run ended: compare the two dates.",
            "",
            "| Run | Listed under | Event | Attempt | Status | Conclusion | Created |",
            "|---|---|---|---|---|---|---|",
        ]
        for run in block["runs"]:
            lines.append(
                f"| [{run['id']}]({run['url']}) | {run['listed_under']} | {_cell(run['event'])} | {_cell(run['attempt'])} | "
                f"{_cell(run['status'])} | {_cell(run['conclusion'])} | {_cell(run['created_at'])} |"
            )
        lines.append("")
        for run in block["runs"]:
            if run["jobs"] is None:
                lines.append(f"- run {run['id']}: its jobs are not in this record")
            for job in run["jobs"] or []:
                lines.append(f"- run {run['id']}, job `{job['name']}`: {_cell(job['conclusion'])}")
        lines.append("")
    elif block["answer"] == "no run on GitHub":
        lines += [f"When this record was taken ({observed_at}), GitHub listed no run of the workflow on `{left}`.", ""]
    else:
        lines += [
            f"**Not listed.** No run of `{left}` is among the runs this record, observed {observed_at}, lists, so nothing here says how",
            "that head's run ended. The close was told to go on without it.",
            "",
        ]
    return lines


def _cell(value: object) -> str:
    return "—" if value is None else f"`{value}`"


RED_HISTORY_PAGE = "docs/CI-RED-HISTORY.md"
NOT_A_GREEN_CHAIN = "**Not a chain of green runs.**"
READ_NO_BRANCH_AS_GREEN = "**Read no branch below as a chain of green commits.**"


def not_success(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The runs that did not conclude `success`: failed, cancelled, or not finished when read."""
    return [run for run in runs if run.get("conclusion") != "success"]


def run_phrase(run: dict[str, Any]) -> str:
    """One run as prose: its id, the commit it ran on, and how it stood."""
    how = _cell(run.get("conclusion")) if run.get("conclusion") else f"not finished, {_cell(run.get('status'))}"
    return f"{run['id']} on `{str(run['head_sha'])[:12]}` ({how})"


def green_chain_lines(record: dict[str, Any]) -> list[str]:
    """What the run table of one branch says, and does not say, about the commits pushed to it.

    A table whose first row is green was being read as a green branch. The sentence is made
    from the rows and from nothing else, so it cannot be softer than they are.
    """
    runs = record["runs"]
    red = not_success(runs)
    plural = "" if len(runs) == 1 else "s"
    newest = runs[0]
    if red:
        text = f"{NOT_A_GREEN_CHAIN} {len(red)} of the {len(runs)} run{plural} listed did not conclude `success`: " + ", ".join(run_phrase(r) for r in red) + "."
        if newest.get("conclusion") == "success":
            sha = str(newest["head_sha"])[:12]
            text += f" The newest run listed, {newest['id']} on `{sha}`, concluded `success`; that is a statement about `{sha}` and not about the commits the other runs ran on."
        else:
            text += " The newest run listed is among them."
    else:
        text = f"All {len(runs)} run{plural} listed concluded `success`."
    total = record.get("total_runs")
    if isinstance(total, int) and total > len(runs):
        text += f" {total - len(runs)} of this branch's {total} runs are not listed, and nothing here says how they concluded."
    return [text, ""]


def green_chain_lead(snapshot: dict[str, Any]) -> list[str]:
    """The sentence above every branch: how many of the runs listed were not green."""
    listed = [run for record in snapshot["branches"].values() for run in record.get("runs") or []]
    return [
        f"{READ_NO_BRANCH_AS_GREEN} Of the {len(listed)} runs listed under the branches named, {len(not_success(listed))} did not conclude",
        "`success`; each branch's section says which. A green newest run is a statement about the one",
        "commit it ran on. A commit that was never the pushed head of a branch has no run, so no table",
        f"here can show it green or red. `{RED_HISTORY_PAGE}` keeps the runs that did not conclude",
        "`success` after a later record stops listing them, and the commits a decision entry says were",
        "made while a gate refused them.",
        "",
    ]


def render(snapshot: dict[str, Any]) -> str:
    lines = [
        "# CI runs observed on GitHub",
        "",
        "<!-- GENERATED by scripts/observe_ci_runs.py from docs/CI-RUNS.json. Do not edit:",
        "     `make validate` fails if this file is not the rendering of that one. -->",
        "",
        f"Runs of `{snapshot['workflow']}` in `{snapshot['repository']}`, **observed "
        f"{snapshot['observed_at']}** by `scripts/observe_ci_runs.py` (read-only GETs to the GitHub API).",
        "This is a dated observation of the commits listed. A commit made after it, including the",
        "one that committed this file, has a run this file does not show. `docs/CI-COVERAGE.md` says",
        "what the observation is evidence for.",
        "",
        *green_chain_lead(snapshot),
    ]
    for branch, record in snapshot["branches"].items():
        lines += [f"## `{branch}`", ""]
        if record["http_status"] != 200:
            lines += [f"The API answered HTTP {record['http_status']}: nothing was observed for this branch.", ""]
            continue
        if not record["runs"]:
            lines += ["No run of the workflow exists for this branch.", ""]
            continue
        lines += [
            f"Runs of the workflow for this branch, in total: {record['total_runs']}. Newest first, at most {snapshot.get('runs_per_branch', RUNS_PER_BRANCH)}:",
            "",
            "| Run | Event | Commit | Attempt | Status | Conclusion | Open pull requests for the head | Created |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for run in record["runs"]:
            lines.append(
                f"| [{run['id']}]({run['url']}) | {_cell(run['event'])} | {_cell(str(run['head_sha'])[:12])} | "
                f"{run['attempt']} | {_cell(run['status'])} | {_cell(run['conclusion'])} | {run['pull_requests']} | {run['created_at']} |"
            )
        lines.append("")
        lines += green_chain_lines(record)
        lines += ["Per run, each job and the steps of it that did not succeed or were skipped:", ""]
        for run in record["runs"]:
            for job in run["jobs"] or []:
                failed = [s["name"] for s in job["steps"] if s["conclusion"] == "failure"]
                skipped = [s["name"] for s in job["steps"] if s["conclusion"] == "skipped"]
                detail = "".join(
                    f"; {word}: {', '.join(f'`{n}`' for n in names)}"
                    for word, names in (("failed", failed), ("skipped", skipped))
                    if names
                )
                lines.append(f"- run {run['id']}, job `{job['name']}`: {_cell(job['conclusion'])}{detail}")
            if run["jobs"] is None:
                lines.append(f"- run {run['id']}: jobs could not be read")
        lines.append("")
        newest = record["runs"][0]
        if newest["jobs"] is None:
            lines += [f"The jobs of run {newest['id']} could not be read.", ""]
            continue
        lines += [f"Jobs and steps of the newest run, {newest['id']}:", ""]
        for job in newest["jobs"]:
            lines += [
                f"**`{job['name']}`**: status {_cell(job['status'])}, conclusion {_cell(job['conclusion'])}",
                "",
                "| Step | Conclusion |",
                "|---|---|",
                *(f"| {step['name']} | {_cell(step['conclusion'])} |" for step in job["steps"]),
                "",
            ]
    if "remote_heads" in snapshot:
        lines += _render_heads(snapshot["remote_heads"])
    if "named_heads" in snapshot:
        lines += _render_named_heads(snapshot["named_heads"])
    if isinstance(snapshot.get(UNFILTERED_KEY), dict):
        lines += _render_unfiltered(snapshot[UNFILTERED_KEY])
    if snapshot.get("previous_close"):
        # Optional key, written by scripts/ci_record_close.py: a snapshot without it renders as it always did.
        lines += _render_previous_close(snapshot["previous_close"], str(snapshot["observed_at"]))
    return "\n".join(lines).rstrip("\n") + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--branch", action="append", default=[], help="a branch to observe; repeatable")
    parser.add_argument("--all-branches", action="store_true", help="also record, for the head of every branch of the remote, the runs of the workflow")
    parser.add_argument("--contained-in", metavar="BRANCH", help="with --all-branches: for every head, whether it is an ancestor of this branch's head, and the failed steps of a failed newest run")
    parser.add_argument("--runs", type=int, default=RUNS_PER_BRANCH, metavar="N", help=f"how many of a named branch's newest runs to record, 1 to 100 (default {RUNS_PER_BRANCH}); recorded in the snapshot when it is not the default")
    parser.add_argument("--head-sha", action="append", default=[], metavar="SHA", help="an exact commit whose workflow runs are read under named_heads; repeatable")
    parser.add_argument("--render", action="store_true", help="re-render docs/CI-RUNS.md from the committed json; no network")
    args = parser.parse_args(argv)
    if args.contained_in and not args.all_branches:
        parser.error("--contained-in needs --all-branches")
    if not 1 <= args.runs <= 100:
        parser.error("--runs is 1 to 100: one page of the API")
    if args.render:
        snapshot = json.loads(SNAPSHOT_PATH.read_text())
    elif not args.branch and not args.all_branches and not args.head_sha:
        parser.error("name at least one --branch, --head-sha, or --all-branches (or --render)")
    else:
        import re
        bad = [sha for sha in args.head_sha if not re.fullmatch(r"[0-9a-f]{40}", sha)]
        if bad:
            parser.error("--head-sha is a full lowercase commit SHA; got " + ", ".join(bad))
        snapshot = observe(args.branch, all_branches=args.all_branches, contained_in=args.contained_in, runs=args.runs, head_shas=args.head_sha)
        SNAPSHOT_PATH.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n")
    RENDERED_PATH.write_text(render(snapshot))
    for branch, record in snapshot["branches"].items():
        newest = record["runs"][0] if record["runs"] else None
        state = f"{newest['event']} {str(newest['head_sha'])[:12]} {newest['status']}/{newest['conclusion']}" if newest else "no run"
        print(f"observe-ci-runs: {branch}: {state}")
    for head in snapshot.get("remote_heads", {}).get("heads", []):
        print(f"observe-ci-runs: head of {head['branch']} ({head['head_sha'][:12]}): {head_state(head)}")
    for head in snapshot.get("named_heads", {}).get("heads", []):
        print(f"observe-ci-runs: exact commit {head['head_sha'][:12]}: {head_state(head)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
