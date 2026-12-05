"""Close the CI run record on a pushed head GitHub passed, or refuse.

After an integration the run record (`docs/CI-RUNS.{json,md}`) is of an earlier head, and the
handoff says so (`scripts/ci_runs_status.py`, D140). Closing it has been a list of commands in
a verifier's report: wait for the pushed head's run, `make ci-runs-all` with the right `ALSO`
and `RUNS`, `make ci-runs-status`, commit, retake the paper's build stamp alone, commit. Each
step has been missed once: a record taken without the branch (D134), a retake that would have
dropped a run committed reports rest on (D153), a stamp left naming the commit before the
record (the sixth verifier's blocking finding 2). This script is that list, in order, with a
refusal where a step's precondition does not hold:

    python3 scripts/ci_record_close.py            # offline: where the record stands, and the plan
    python3 scripts/ci_record_close.py --check    # offline: is this head closed? exit 1 if not
    python3 scripts/ci_record_close.py --close    # NETWORK, read-only; makes two local commits
    python3 scripts/ci_record_close.py --previous-close   # offline: the head the previous close left

What `--close` does, and where it stops:

1. Refuses a tree with uncommitted changes to tracked files, a detached HEAD, a shallow clone.
2. Asks GitHub for the head of the branch and the workflow's runs on it (the listing filtered by
   commit, plus any run of the commit that only the unfiltered listing shows yet, read from the
   run's own URL: D178; a red run found that way refuses as any red run does). Refuses unless the
   head is this commit (so: pushed, and nothing pushed after it), its newest run is completed
   and concluded `success`. `--wait MINUTES` polls a run that has not finished; nothing else
   is retried.
3. Takes the full observation in memory (`scripts/observe_ci_runs.py`, the branches the
   committed record names plus this one, at least as many runs per branch as it had, and every
   owed closed head by exact commit) and judges it before writing: the branch head it names is this commit, the run of this commit
   is in the branch's table with every job `success`, and every run the committed reports and
   log excerpts under `docs/observations/` are filed under is still listed for the same commit.
   A judgement that fails writes nothing.
4. Writes the record and the handoff's status block, runs the offline gates that read them,
   and restores the three files if one fails. Commits exactly those three files.
5. Retakes the paper's build stamp with the generator (`scripts/export_paper_tables.py`),
   refuses if anything but the stamp's revision line changed, commits that file alone.
6. Runs `--check` on the result. Pushes nothing: the push is the caller's.

What `--check` holds, offline and exactly. The record names a branch head H; H is in this
history with no merge commit between it and HEAD; the record's run of H concluded `success` in
every job; the tree at HEAD differs from the tree at H in nothing but the record, the handoff's
generated status block and the stamp's revision line; the handoff block and the stamp are the
ones this HEAD needs. Together: the tree GitHub passed is this tree, apart from the statement
that it passed. It is not in `make validate`: the first push of an integrated head cannot pass
it, since that head's run does not exist yet (D139, D140). It is the gate for a final head.

The head the previous close left. The commits a close makes are pushed and have a run the
record that made them cannot show. The eighth integration's close recorded 4f5f0e9 and left
7a4da8d; the run of 7a4da8d ended green and was in no committed file until a verifier read it
from GitHub, a wave later. The next close is the first that can record it, so it does, by
derivation and not by memory. From the record being replaced it takes the head that record
named; from history, the line of commits after that head whose trees differ from it only in
the record, the handoff's status block and the stamp's revision line; the last is the head
that close left. `--close` refuses when the retake lists no run of that commit (name its
branch in `--also`, raise `--runs`; `--allow-unlisted-previous-close` writes that it is not
listed instead) or lists one that has not finished. It does not refuse a run that failed: it
records it. The account goes into the record under `previous_close` with the two dates that
show it is late, the date the head was committed and the date of this observation, and
`docs/CI-RUNS.md` renders it. `--check` rederives the account from the commit the record names
and the record's own tables and fails when the two differ, so it cannot be typed.
GitHub lists runs by commit, so a branch pushed at that same commit without a commit of its own
has a run of it too (a ninth-wave worker branch pushed at 7a4da8d did); the account lists every
run of the commit, says which branch each was for, and waits for all of them.
The same holds for the head being closed. Its newest run, whichever branch it was for, must
have concluded success, as before; the run the record cites, with its jobs, is the newest one
that was for the branch itself, and it must be green too. Before the ninth wave the newest run
of the commit was looked up in the branch's table, where another branch's run never is, and
the close refused with "raise RUNS", which no value of RUNS could satisfy.

The red runs before the green one. The retake lists the branch's earlier runs and the exact-commit
rows of owed closed heads; the ones that were not green belong in `docs/CI-RED-HISTORY.json` (`scripts/ci_red_history.py`). The
close cannot put them there: a ledger commit after the green head would make the tree differ
from the one GitHub passed, and `--check` would then refuse the head. So the ledger has to
hold them already, in the pushed head itself (`make ci-red-history-observe`, committed before
the push), and `--close` refuses, with nothing written, when its retake lists a red run the
ledger lacks (D198). `--allow-ledger-behind` goes on and says the ledger is behind; `make
check-ci-red-history STRICT=1` then fails at the closed head until a later head carries them.

The order of the runs. `scripts/close_runs.py` (D203) holds which commit of a close can hold
which hosted run, and `--close` asks it of the candidate with the retake in memory
(`close_runs_reasons`), with nothing written when it refuses: a head an earlier close left,
found by the shape of that close in history and not from the record being replaced, has a
finished run in a committed record or in the retake; no run listed on a commit since the last
close is unfinished; a red one a committed record lists is in this head's ledger; and a
candidate that carries `scripts/close_chain.py` is the stamp alone on the absence record alone.

What this does not hold. The commits the close makes have runs of their own that the record
cannot show; `--check` shows only that their trees differ from a passed tree in the record
itself. The next close records how the last of them ended; until then nothing does. Whether GitHub still has the run needs the network. The retake asks for every owed closed head by exact commit SHA (`named_heads`), so the answer does not depend on the branch it was pushed to surviving or still pointing there. A run that concluded `success`
because the workflow no longer runs a gate is `scripts/check_ci_workflow.py`'s to catch, not
this script's. The availability snapshot, the publish plan and the paper candidate record are
not retaken here: none of them hashes a file the close writes, and step 4 runs the gate that
would say otherwise. No decision entry is written; entries are dated records a person writes.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ci_runs_status as crs  # noqa: E402

SNAPSHOT = crs.SNAPSHOT
RENDERED = "docs/CI-RUNS.md"
HANDOFF = crs.HANDOFF
STAMP = "paper/generated/provenance.tex"
RECORD_FILES = (SNAPSHOT, RENDERED, HANDOFF)
OBSERVATION_DIRS = ("docs/observations/ci-runs", "docs/observations/ci-logs")
MIN_RUNS = 10
PREVIOUS_CLOSE = "previous_close"
LISTED, NO_RUN, NOT_LISTED = "listed", "no run on GitHub", "not listed"
POLL_SECONDS = 60
_REV_LINE = re.compile(r"\\newcommand\{\\vernierGitRev\}\{[^}]*\}")
_STATUS_BLOCK = re.compile(re.escape(crs.STATUS_BEGIN) + r".*?" + re.escape(crs.STATUS_END), re.DOTALL)

Observer = Callable[..., dict[str, Any]]
Prober = Callable[[str], dict[str, Any]]
Stamper = Callable[[Path], None]
GitEnv = Mapping[str, str] | None
Gate = Callable[[Path], list[str]]


class Refusal(Exception):
    """A precondition does not hold. Carries every reason found, not the first."""

    def __init__(self, reasons: list[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def controlled_git_environment(overrides: Mapping[str, str]) -> dict[str, str]:
    """The process environment for a git subprocess that must not inherit ambient git state.

    Every `GIT_*` variable and `EMAIL` is dropped before `overrides` is applied: an ambient
    author, committer, `-c` config payload, or hook setting is therefore neither the
    identity nor part of the configuration of the command. `HOME` is ordinary environment
    here; a caller that needs a clean home passes one in `overrides`.
    """
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_") and key != "EMAIL"}
    env.update(overrides)
    return env


def _git(repo: Path, *args: str, git_env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = controlled_git_environment(git_env) if git_env is not None else None
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False, env=env)


def _git_out(repo: Path, *args: str, git_env: Mapping[str, str] | None = None) -> str:
    done = _git(repo, *args, git_env=git_env)
    if done.returncode != 0:
        raise Refusal([f"git {' '.join(args)} failed: {done.stderr.strip()}"])
    return done.stdout.strip()


# --- the record, judged without the network -------------------------------------------------


def green_run_reasons(snapshot: dict[str, Any], branch: str, head_sha: str) -> list[str]:
    """Why `snapshot` is not a record of a green run of `head_sha` as the head of `branch`.

    Empty when it is. Pure: the same judgement is applied to an observation before it is
    written and to the committed record afterwards.
    """
    import observe_ci_runs as ocr

    heads_record = snapshot.get("remote_heads")
    if not isinstance(heads_record, dict):
        return ["the record was taken without --all-branches: it names no branch head"]
    # D178: a record that says it read the unfiltered listing must have read it, and every run it
    # added from there must have been read from the run's own URL. A record without the key is older.
    unread = ocr.unfiltered_reasons(snapshot)
    if unread:
        return unread
    if heads_record.get("http_status") != 200:
        return [f"the branch list was not read (HTTP {heads_record.get('http_status')})"]
    containing = heads_record.get("contained_in") or {}
    if containing.get("branch") != branch:
        return [f"the record was taken for `{containing.get('branch')}`, not for `{branch}`"]
    if containing.get("head_sha") != head_sha:
        return [
            f"GitHub's head of `{branch}` is {str(containing.get('head_sha'))[:12]}, not {head_sha[:12]}: "
            "the commit is not pushed, or something was pushed after it"
        ]
    head = next((h for h in heads_record.get("heads", []) if h.get("branch") == branch), None)
    runs = (head or {}).get("runs_for_head")
    if runs is None:
        return [f"the runs of {head_sha[:12]} were not read"]
    if not runs:
        return [f"GitHub has no run of the workflow on {head_sha[:12]}"]
    newest = runs[0]
    if newest.get("status") != "completed":
        return [f"run {newest.get('id')} of {head_sha[:12]} has not finished (status `{newest.get('status')}`)"]
    if newest.get("conclusion") != "success":
        failed = newest.get("failed_steps")
        at = f", failed at {'; '.join(failed)}" if failed else ""
        return [f"run {newest.get('id')} of {head_sha[:12]} concluded `{newest.get('conclusion')}`{at}: a head that is not green is not closed"]
    # The newest run of the commit has to be green, whichever branch it was for. The run whose jobs
    # the record must carry is the branch's own: GitHub lists a head's runs by commit, and a branch
    # pushed at this commit with no commit of its own has a run of it that the branch's table,
    # which is listed by branch, never holds.
    own = branch_run(runs, branch)
    if own is None:
        others = ", ".join(sorted({f"`{r.get('head_branch')}`" for r in runs}))
        return [f"no run of {head_sha[:12]} was for `{branch}` (its runs were for {others}): the branch's own run is the one recorded"]
    if own.get("id") != newest.get("id") and (own.get("status") != "completed" or own.get("conclusion") != "success"):
        return [f"run {own.get('id')} of {head_sha[:12]}, the one for `{branch}`, stands at `{own.get('conclusion') or own.get('status')}`: a head that is not green is not closed"]
    table = (snapshot.get("branches") or {}).get(branch)
    if not isinstance(table, dict) or table.get("http_status") != 200:
        return [f"the record has no table of runs for `{branch}`, so the jobs of run {own.get('id')} are not in it"]
    listed = next((r for r in table.get("runs") or [] if r.get("id") == own.get("id")), None)
    if listed is None:
        return [f"run {own.get('id')} is not among the runs listed for `{branch}`: raise RUNS"]
    reasons: list[str] = []
    if listed.get("head_sha") != head_sha:
        reasons.append(f"run {listed.get('id')} is listed on {str(listed.get('head_sha'))[:12]}, not on {head_sha[:12]}")
    if listed.get("status") != "completed" or listed.get("conclusion") != "success":
        reasons.append(f"run {listed.get('id')} is listed as `{listed.get('status')}`/`{listed.get('conclusion')}` in the branch's table")
    jobs = listed.get("jobs")
    if not jobs:
        reasons.append(f"the jobs of run {listed.get('id')} were not read")
    else:
        reasons += [
            f"run {listed.get('id')}, job `{job.get('name')}`: `{job.get('conclusion') or job.get('status')}`"
            for job in jobs
            if job.get("conclusion") != "success"
        ]
    return reasons


def branch_run(runs: list[dict[str, Any]], branch: str) -> dict[str, Any] | None:
    """Of a head's runs, newest first, the newest that was for `branch`. A list that names no
    branch at all (a record older than that field) is the branch's own, as it was always read."""
    if not any(run.get("head_branch") for run in runs):
        return runs[0] if runs else None
    return next((run for run in runs if run.get("head_branch") == branch), None)


def green_run(snapshot: dict[str, Any], branch: str) -> dict[str, Any]:
    """The run a record that passed `green_run_reasons` holds for its branch head."""
    head = next(h for h in snapshot["remote_heads"]["heads"] if h.get("branch") == branch)
    own = branch_run(head["runs_for_head"], branch)
    assert own is not None  # `green_run_reasons` passed
    run_id = own["id"]
    listed = next(r for r in snapshot["branches"][branch]["runs"] if r.get("id") == run_id)
    return {"id": run_id, "attempt": listed.get("attempt"), "jobs": [str(j.get("name")) for j in listed.get("jobs") or []]}


def listed_runs(snapshot: dict[str, Any]) -> dict[str, Any]:
    """run id -> the commit the record lists it on, from every place it lists a run."""
    runs: dict[str, Any] = {}
    for record in (snapshot.get("branches") or {}).values():
        for run in record.get("runs") or []:
            runs[str(run.get("id"))] = run.get("head_sha")
    for head in (snapshot.get("remote_heads") or {}).get("heads", []):
        for run in head.get("runs_for_head") or []:
            runs.setdefault(str(run.get("id")), head.get("head_sha"))
    return runs


def runs_filed(repo: Path) -> dict[str, str]:
    """run id -> the directory under docs/observations/ that committed evidence of it sits in,
    the runs held under `ci-runs-held/` included (D229: the fourteenth integration's first
    phase-10 retake dropped the held run 46605091535 and the close's own judgement had not
    counted the held directories among the evidence)."""
    import observe_ci_runs as ocr

    return ocr.evidence_runs(repo)


def dropped_run_reasons(repo: Path, previous: dict[str, Any], taken: dict[str, Any]) -> list[str]:
    """A retake must not lose a run committed evidence is filed under (D153)."""
    import observe_ci_runs as ocr

    return ocr.dropped_evidence_reasons(repo, previous, taken)


def retake_arguments(previous: dict[str, Any], branch: str, also: list[str], runs: int | None) -> tuple[list[str], int]:
    """The branches to list run by run and the number of runs each: never fewer than the committed record had."""
    branches = sorted({branch, *also, *(previous.get("branches") or {})})
    had = int(previous.get("runs_per_branch") or 0)
    return branches, max(had, MIN_RUNS, runs or 0)


# --- the tree between the recorded head and HEAD ---------------------------------------------


def _show(repo: Path, rev: str, path: str) -> str | None:
    done = _git(repo, "show", f"{rev}:{path}")
    return done.stdout if done.returncode == 0 else None


def tree_delta_reasons(repo: Path, base: str, rev: str) -> list[str]:
    """Why the tree at `rev` is not the tree at `base` apart from the record of `base`'s run."""
    names = _git_out(repo, "diff", "--name-only", base, rev, "--").splitlines()
    reasons = [f"`{name}` changed after the recorded head" for name in names if name not in (*RECORD_FILES, STAMP)]
    if HANDOFF in names:
        was, now = _show(repo, base, HANDOFF), _show(repo, rev, HANDOFF)
        if was is None or now is None or _STATUS_BLOCK.sub("", was) != _STATUS_BLOCK.sub("", now):
            reasons.append(f"`{HANDOFF}` changed outside its ci-runs-status block after the recorded head")
    if STAMP in names:
        was, now = _show(repo, base, STAMP), _show(repo, rev, STAMP)
        if was is None or now is None or _REV_LINE.sub("", was) != _REV_LINE.sub("", now):
            reasons.append(f"`{STAMP}` changed in more than its revision line after the recorded head")
    return reasons


def stamp_reasons(repo: Path) -> list[str]:
    """The stamp at HEAD names the content commit (D111). A tree without the paper has no stamp to hold."""
    import export_paper_tables as ept

    if _show(repo, "HEAD", STAMP) is None:
        return [f"`{STAMP}` is not committed"]
    have, want = ept.committed_stamp(repo), ept.content_revision(repo)
    return [] if have and have == want else [f"the paper stamp names {have or 'nothing'}; the content commit is {want or 'unknown'}"]


def rendering_reasons(repo: Path) -> list[str]:
    import check_ci_workflow

    return check_ci_workflow.check_runs_record(repo)


def observation_reasons(repo: Path) -> list[str]:
    """`check-ci-observations`, where the repository has committed run reports to hold."""
    if not any((repo / rel).is_dir() for rel in OBSERVATION_DIRS):
        return []
    import check_ci_observations

    findings, _ = check_ci_observations.check(repo)
    return [f"check-ci-observations: {f}" for f in findings]


def handoff_reasons(repo: Path) -> list[str]:
    try:
        crs.check_status(repo)
    except crs.StatusError as exc:
        return [str(exc).split("\n", 1)[0]]
    return []


RECORD_GATES: tuple[Gate, ...] = (rendering_reasons, observation_reasons, handoff_reasons)


def record_reasons(repo: Path) -> tuple[list[str], dict[str, Any] | None]:
    """Why the committed record does not close HEAD, the stamp aside; and what it records."""
    why_not = crs.history_available(repo)
    if why_not:
        return [f"nothing can be compared: {why_not}"], None
    if _git(repo, "diff", "--quiet", "HEAD", "--", *RECORD_FILES, STAMP).returncode != 0:
        return ["the record, the handoff or the stamp has uncommitted changes: the check is of what is committed"], None
    path = repo / SNAPSHOT
    if not path.is_file():
        return [f"{SNAPSHOT} is missing"], None
    snapshot = json.loads(path.read_text())
    recorded = crs.recorded_head(snapshot)
    if recorded is None:
        return [f"the record {crs.UNNAMED}: it was taken without --contained-in"], None
    branch, head_sha = recorded["branch"], recorded["head_sha"]
    rev = crs.evaluated_rev(repo)
    where = crs.standing(repo, head_sha, rev)
    if where is None:
        return [f"the recorded commit {head_sha[:12]} is not in this clone"], recorded
    if where != crs.CURRENT:
        verb = "" if where == crs.BEHIND else "is "
        return [f"the record {verb}{where}: it was taken for `{branch}` at {head_sha[:12]}"], recorded
    reasons = green_run_reasons(snapshot, branch, head_sha)
    reasons += tree_delta_reasons(repo, head_sha, rev)
    reasons += previous_close_check_reasons(repo, snapshot, head_sha)
    for gate in RECORD_GATES:
        reasons += gate(repo)
    if not reasons:
        recorded = {**recorded, **green_run(snapshot, branch), "observed_at": snapshot.get("observed_at"), PREVIOUS_CLOSE: snapshot.get(PREVIOUS_CLOSE)}
    return reasons, recorded


def check_closed(repo: Path) -> tuple[list[str], dict[str, Any] | None]:
    reasons, recorded = record_reasons(repo)
    if recorded is not None and not reasons:
        reasons += stamp_reasons(repo)
    return reasons, recorded


def closed_sentence(recorded: dict[str, Any]) -> str:
    return (
        f"closed: run {recorded['id']} (attempt {recorded.get('attempt')}; jobs {', '.join(recorded['jobs'])}) concluded success on "
        f"{recorded['head_sha'][:12]}, the head of `{recorded['branch']}` when observed {recorded.get('observed_at')}. "
        "This tree is that commit's apart from the record, the handoff's status block and the paper stamp; "
        "the commits that hold them have runs the record cannot show." + previous_close_sentence(recorded.get(PREVIOUS_CLOSE))
    )


# --- the head the previous close left --------------------------------------------------------


def close_commits(repo: Path, base: str, tip: str) -> list[str]:
    """The single line of commits after `base`, toward `tip`, whose trees are `base`'s apart from
    the record of `base`'s run. Oldest first; empty when the first commit after `base` changed
    anything else, or when two such commits share a parent (nothing says which a close made)."""
    listed = _git(repo, "rev-list", "--ancestry-path", "--parents", f"{base}..{tip}")
    if listed.returncode != 0:
        return []
    children: dict[str, list[str]] = {}
    for line in listed.stdout.splitlines():
        sha, *parents = line.split()
        if len(parents) == 1:
            children.setdefault(parents[0], []).append(sha)
    chain: list[str] = []
    at = base
    while True:
        after = [sha for sha in children.get(at, []) if not tree_delta_reasons(repo, base, sha)]
        if len(after) != 1:
            return chain
        chain.append(after[0])
        at = after[0]


def runs_on(snapshot: dict[str, Any], sha: str) -> list[dict[str, Any]]:
    """Every run `snapshot` lists on the commit `sha`, newest first: from a branch's table, with
    its jobs, or else from the list of remote heads, which has no jobs."""
    found: dict[str, dict[str, Any]] = {}
    for branch, record in sorted((snapshot.get("branches") or {}).items()):
        for run in record.get("runs") or []:
            if run.get("head_sha") == sha and str(run.get("id")) not in found:
                jobs = run.get("jobs")
                found[str(run.get("id"))] = {
                    "id": run.get("id"), "url": run.get("url"), "event": run.get("event"), "status": run.get("status"),
                    "conclusion": run.get("conclusion"), "attempt": run.get("attempt"), "created_at": run.get("created_at"),
                    "listed_under": f"the runs of `{branch}`",
                    "jobs": None if jobs is None else [{"name": j.get("name"), "conclusion": j.get("conclusion")} for j in jobs],
                }  # fmt: skip
    for source in ("remote_heads", "named_heads"):
        for head in (snapshot.get(source) or {}).get("heads", []):
            for run in (head.get("runs_for_head") or []) if head.get("head_sha") == sha else []:
                if str(run.get("id")) not in found:
                    where = (
                        f"the head of `{head.get('branch')}`" + _pushed_as(run, head)
                        if source == "remote_heads"
                        else f"the exact-commit read of `{sha[:12]}`" + _pushed_as(run, head)
                    )
                    found[str(run.get("id"))] = {
                        "id": run.get("id"), "url": run.get("url"), "event": run.get("event"), "status": run.get("status"),
                        "conclusion": run.get("conclusion"), "attempt": None, "created_at": run.get("created_at"),
                        "listed_under": where, "jobs": None,
                    }  # fmt: skip
    return sorted(found.values(), key=lambda run: (len(str(run["id"])), str(run["id"])), reverse=True)


def _pushed_as(run: dict[str, Any], head: dict[str, Any]) -> str:
    """Runs are read by commit: a branch pushed at the same commit has a run of it under its own name."""
    pushed = run.get("head_branch")
    return f", a run for `{pushed}`" if pushed and pushed != head.get("branch") else ""


def _github_has_no_run(snapshot: dict[str, Any], sha: str) -> bool:
    """A remote or exactly named head at `sha` whose runs were read, and there were none."""
    heads = [
        h
        for source in ("remote_heads", "named_heads")
        for h in (snapshot.get(source) or {}).get("heads", [])
        if h.get("head_sha") == sha
    ]
    return bool(heads) and all(h.get("runs_http_status") == 200 and h.get("runs_for_head") == [] for h in heads)


def previous_close(repo: Path, head_sha: str, previous: dict[str, Any], taken: dict[str, Any]) -> dict[str, Any]:
    """What `taken`, a record of `head_sha`, shows of the head the close before it left.

    `previous` is the record committed at `head_sha`: the one `taken` replaces. Nothing here is
    chosen: the commits come from history, the runs from `taken`'s own tables."""
    was = crs.recorded_head(previous)
    if was is None:
        return {"record": None, "why": "the record this one replaces names no head, so no close is known to have come before"}
    base = was["head_sha"]
    record = {"branch": was["branch"], "head_sha": base, "observed_at": previous.get("observed_at"), "run_id": was["run_id"], "state": was["state"]}
    if _git(repo, "cat-file", "-e", f"{base}^{{commit}}").returncode != 0 or _git(repo, "merge-base", "--is-ancestor", base, head_sha).returncode != 0:
        return {"record": record, "why": "the head the replaced record names is not in this commit's history, so what was committed after it cannot be read"}
    commits = close_commits(repo, base, head_sha)
    if not commits:
        return {"record": record, "commits": [], "why": "no commit after that head changed the record alone: that close left no head of its own"}
    left = commits[-1]
    runs = runs_on(taken, left)
    return {
        "record": record,
        "commits": commits,
        "left_head": left,
        "left_head_committed_at": datetime.fromtimestamp(int(_git_out(repo, "show", "-s", "--format=%ct", left)), UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "answer": LISTED if runs else NO_RUN if _github_has_no_run(taken, left) else NOT_LISTED,
        "runs": runs,
        "runs_in_replaced_record": sorted(run_id for run_id, sha in listed_runs(previous).items() if sha == left),
    }


def previous_close_reasons(block: dict[str, Any], *, allow_unlisted: bool = False) -> list[str]:
    """Why a retake must not be written for what it shows of the head the previous close left.
    A run that failed is not a reason: the record is where a failure is written down."""
    if not block.get("commits"):
        return []
    left = str(block["left_head"])[:12]
    if block["answer"] == NOT_LISTED:
        if allow_unlisted:
            return []
        return [
            f"the retake lists no run of {left}, the head the previous close left on `{block['record']['branch']}`: name its branch in ALSO or raise RUNS "
            "(`--allow-unlisted-previous-close` records that it is not listed)"
        ]
    return [
        f"run {run.get('id')} of {left}, the head the previous close left, has not finished (status `{run.get('status')}`)"
        for run in block["runs"]
        if run.get("status") != "completed"
    ]


def previous_close_check_reasons(repo: Path, snapshot: dict[str, Any], head_sha: str) -> list[str]:
    """The record's account of the head the previous close left is the one history and the record's own tables give."""
    replaced = _show(repo, head_sha, SNAPSHOT)
    try:
        previous = json.loads(replaced) if replaced else {}
    except ValueError:
        previous = {}
    want = previous_close(repo, head_sha, previous if isinstance(previous, dict) else {}, {k: v for k, v in snapshot.items() if k != PREVIOUS_CLOSE})
    have = snapshot.get(PREVIOUS_CLOSE)
    if have == want:
        return []
    if have is None:
        left = f" ({str(want['left_head'])[:12]})" if want.get("commits") else ""
        return [f"the record does not say what it shows of the head the previous close left{left}: it was not written by `make ci-record-close`"]
    return ["the record's `previous_close` is not what this history and the record's own tables give: it was edited, or taken on another history"]


def previous_close_sentence(block: dict[str, Any] | None) -> str:
    if not block or not block.get("commits"):
        return ""
    left = str(block["left_head"])[:12]
    if block["answer"] == LISTED:
        ended = "; ".join(f"run {run['id']} `{run.get('conclusion') or run.get('status')}`" for run in block["runs"])
        return f" The head the previous close left, {left} (committed {block['left_head_committed_at']}), is recorded here after the fact: {ended}."
    if block["answer"] == NO_RUN:
        return f" The head the previous close left, {left}: GitHub listed no run of it."
    return f" The head the previous close left, {left}: NOT LISTED, the record does not say how its run ended."




def owed_closed_heads(repo: Path, tip: str = "HEAD") -> list[dict[str, Any]]:
    """Closed heads whose finished runs no committed record lists, newest close last, with the
    branch their close was made on. Derived from history by `close_runs.witness`; `tip` itself is
    left out when it is the closed head, since no commit can record its own run."""
    import close_runs

    head = _git_out(repo, "rev-parse", tip)
    seen = close_runs.witness(repo, head)
    if "error" in seen:
        return []
    return [
        {
            "left_head": close["left_head"],
            "branch": close["branch"],
            "candidate": close["candidate"],
            "left_head_committed_at": close.get("left_head_committed_at"),
        }
        for close in seen["closes"]
        if close["owed"] and close["left_head"] != head
    ]


def owed_closed_head_shas(repo: Path, tip: str = "HEAD") -> list[str]:
    """The exact commits a retake must ask GitHub about to settle every owed closed head."""
    return [row["left_head"] for row in owed_closed_heads(repo, tip)]


def red_ledger_reasons(repo: Path, taken: dict[str, Any], *, allow: bool = False, say: Callable[[str], None] = print) -> list[str]:
    """Why the retake cannot be committed over this head: it lists a red run the ledger of the
    head does not hold, or one the ledger contradicts. A tree without a ledger has none to be behind."""
    import ci_red_history

    if not (repo / ci_red_history.LEDGER).is_file():
        return []
    try:
        ledger = ci_red_history.load(repo)
    except (ci_red_history.LedgerError, ValueError) as exc:
        return [str(exc)]
    contradictions, missing = ci_red_history.snapshot_errors(ledger, taken)
    if missing and allow:
        say(f"red ledger: BEHIND by {len(missing)} red run(s) the retake lists ({'; '.join(missing)}); going on as asked. `make check-ci-red-history STRICT=1` fails at this head")
        missing = []
    return contradictions + [
        f"the retake lists a red run {ci_red_history.LEDGER} does not hold: {m}. A ledger commit after this head would change the tree GitHub passed, so the head "
        "that is closed has to carry it: `make ci-red-history-observe`, commit the two files, push, and close that head when it is green "
        "(or `--allow-ledger-behind`, which leaves the ledger behind and says so)"
        for m in missing
    ]


def close_runs_reasons(repo: Path, taken: dict[str, Any] | None, *, allow_unlisted: bool = False, say: Callable[[str], None] = print) -> list[str]:
    """Why the order of a close's runs (`scripts/close_runs.py`, D203) does not let this head be
    closed. `previous_close` above reads the head the close before left from the record being
    replaced, and the order retakes that record before the close, so it can name a red head of
    this close and say nothing of the one before (D203). This asks history instead: every close
    is found by its shape, and each head one left must have a finished run in a committed record
    or in `taken`; no run listed on a commit since the last close may be unfinished; a red one
    must be in the ledger; a candidate under the order is the stamp alone on the absence record
    alone. `allow_unlisted` lets a closed head no reading lists go by, and says so."""
    import close_runs

    seen = close_runs.preclose(repo, candidate=True, taken=taken)
    if "error" in seen:
        return [f"the order of the close's runs cannot be read: {seen['error']}"]
    out = []
    for left in seen["no_run_on_github"]:
        say(f"close runs: GitHub lists no run of {left[:12]}, a head an earlier close left; `make close-runs-witness` goes on printing it as OWED")
    for reason in seen["reasons"]:
        if allow_unlisted and "this reading of the listing lists none" in reason:
            say(f"close runs: {reason}; going on as asked. `make close-runs-witness` fails on the closed head until a record lists it, and after that still says this close was made without it")
        else:
            out.append(f"close runs: {reason} (`make close-runs-preclose CANDIDATE=1`, docs/CLOSE-RUNS.md)")
    return out


# --- the network ----------------------------------------------------------------------------


def probe_github(branch: str) -> dict[str, Any]:
    """The branch's head on GitHub and the workflow's runs on that commit. Read-only GETs: the
    head, the runs filtered by commit, one page of the runs without a filter, and the own URL of
    each run the filter did not list (D178)."""
    import observe_ci_runs as ocr

    code, body = ocr._get_json(f"{ocr.API}/repos/{ocr.REPO}/branches/{urllib.parse.quote(branch, safe='')}")
    if code != 200 or not isinstance(body, dict):
        return {"http_status": code, "head_sha": None, "runs": None}
    sha = str((body.get("commit") or {}).get("sha"))
    query = urllib.parse.urlencode({"head_sha": sha, "per_page": ocr.RUNS_PER_BRANCH})
    run_code, run_body = ocr._get_json(f"{ocr.API}/repos/{ocr.REPO}/actions/workflows/{ocr.WORKFLOW_FILE}/runs?{query}")
    if run_code != 200 or not isinstance(run_body, dict):
        return {"http_status": code, "head_sha": sha, "runs": None}
    unfiltered = ocr.Unfiltered(pages=1)
    listed = unfiltered.merge(run_body.get("workflow_runs") or [], "head_sha", sha, f"the head of `{branch}`", ocr.RUNS_PER_BRANCH)
    runs = [{"id": r.get("id"), "status": r.get("status"), "conclusion": r.get("conclusion")} for r in listed]
    return {"http_status": code, "head_sha": sha, "runs": runs, ocr.UNFILTERED_KEY: unfiltered.record()}


def observe_github(branches: list[str], contained_in: str, runs: int, *, head_shas: list[str] | None = None) -> dict[str, Any]:
    import observe_ci_runs as ocr

    return ocr.observe(branches, all_branches=True, contained_in=contained_in, runs=runs, head_shas=head_shas)


def probe_reasons(probe: dict[str, Any], branch: str, head_sha: str) -> tuple[list[str], bool]:
    """(why the head cannot be closed now, whether waiting could change that)."""
    if probe.get("http_status") != 200 or not probe.get("head_sha"):
        return [f"GitHub did not answer for `{branch}` (HTTP {probe.get('http_status')}): is the branch pushed?"], False
    if probe["head_sha"] != head_sha:
        return [f"GitHub's head of `{branch}` is {str(probe['head_sha'])[:12]}, not {head_sha[:12]}: push this commit, or check out the pushed one"], False
    runs = probe.get("runs")
    if runs is None:
        return [f"the runs of {head_sha[:12]} were not read"], False
    import observe_ci_runs as ocr

    unread = ocr.unfiltered_reasons(probe)
    if unread:
        return unread, False
    if not runs:
        return [f"GitHub has no run of the workflow on {head_sha[:12]} yet"], True
    newest = runs[0]
    if newest.get("status") != "completed":
        return [f"run {newest.get('id')} of {head_sha[:12]} has not finished (status `{newest.get('status')}`)"], True
    if newest.get("conclusion") != "success":
        return [f"run {newest.get('id')} of {head_sha[:12]} concluded `{newest.get('conclusion')}`: a head that is not green is not closed (`make ci-runs-all` records a red run)"], False
    return [], False


def retake_stamp(repo: Path) -> None:
    """The generator writes the stamp; nothing here types a revision."""
    done = subprocess.run([sys.executable, str(repo / "scripts" / "export_paper_tables.py")], cwd=repo, capture_output=True, text=True)
    if done.returncode != 0:
        raise Refusal([f"scripts/export_paper_tables.py failed: {(done.stderr or done.stdout).strip()[-400:]}"])


# --- the close ------------------------------------------------------------------------------


def _dirty(repo: Path) -> list[str]:
    """Tracked paths whose working copy or index differs from HEAD."""
    return [name for name in _git_out(repo, "diff", "--name-only", "HEAD", "--").splitlines() if name]


def _restore(repo: Path, *paths: str) -> None:
    _git(repo, "checkout", "HEAD", "--", *paths)


def _commit(repo: Path, message: str, *paths: str, git_env: Mapping[str, str] | None = None) -> str:
    _git_out(repo, "add", "--", *paths, git_env=git_env)
    _git_out(repo, "commit", "-q", "-m", message, "--", *paths, git_env=git_env)
    return _git_out(repo, "rev-parse", "HEAD", git_env=git_env)


def _stamp_step(repo: Path, stamper: Stamper, say: Callable[[str], None], git_env: Mapping[str, str] | None = None) -> None:
    import export_paper_tables as ept

    if not stamp_reasons(repo):
        say("stamp: already names the content commit")
        return
    try:
        stamper(repo)
        changed = _dirty(repo)
        if changed != [STAMP]:
            raise Refusal([f"retaking the stamp changed {changed or 'nothing'}, not `{STAMP}` alone: a generated table is stale, which is not the close's to commit"])
        was, now = _show(repo, "HEAD", STAMP) or "", (repo / STAMP).read_text()
        if _REV_LINE.sub("", was) != _REV_LINE.sub("", now):
            raise Refusal([f"retaking the stamp changed more of `{STAMP}` than its revision line"])
    except Refusal:
        left = _dirty(repo)
        if left:
            _restore(repo, *left)
        raise
    rev = ept.content_revision(repo)
    _commit(repo, f"paper: build stamp names the content commit {rev} (D111)", STAMP, git_env=git_env)
    say(f"stamp: committed, names {rev}")


def close(
    repo: Path,
    *,
    also: list[str] | None = None,
    runs: int | None = None,
    wait_minutes: float = 0,
    allow_unlisted_previous_close: bool = False,
    allow_ledger_behind: bool = False,
    prober: Prober = probe_github,
    observer: Observer = observe_github,
    stamper: Stamper = retake_stamp,
    sleep: Callable[[float], None] = time.sleep,
    say: Callable[[str], None] = print,
    git_env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Record the green run of the pushed HEAD and retake what depends on it. Raises `Refusal`
    with nothing written when a precondition fails. Returns what the record holds.

    `git_env` is a test seam: when given, the close's own git writes run under
    `controlled_git_environment(git_env)`. The real close passes none and keeps the
    operator's ordinary git identity and configuration.
    """
    import observe_ci_runs as ocr

    why_not = crs.history_available(repo)
    if why_not:
        raise Refusal([f"nothing can be compared: {why_not}"])
    dirty = _dirty(repo)
    if dirty:
        raise Refusal([f"tracked files have uncommitted changes ({', '.join(dirty[:5])}): the record is of a commit"])
    branch = _git_out(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if branch == "HEAD":
        raise Refusal(["HEAD is detached: the record is taken for a branch head"])
    head_sha = _git_out(repo, "rev-parse", "HEAD")

    # Already closed, or closed but for the stamp (an interrupted close): no network needed.
    reasons, recorded = record_reasons(repo)
    if recorded is not None and not reasons:
        _stamp_step(repo, stamper, say, git_env=git_env)
        final, recorded = check_closed(repo)
        if final or recorded is None:
            raise Refusal(final)
        say("record: already of this line and green; not retaken")
        return recorded

    deadline = time.monotonic() + wait_minutes * 60
    while True:
        probed = prober(branch)
        blocked, may_change = probe_reasons(probed, branch, head_sha)
        for added in (probed.get(ocr.UNFILTERED_KEY) or {}).get("added") or []:
            say(f"probe: run {added.get('id')} of {str(added.get('head_sha'))[:12]} was not in the listing filtered by commit; read from {added.get('read_from')} as `{added.get('conclusion') or added.get('status')}`")
        if not blocked:
            break
        if not may_change or time.monotonic() >= deadline:
            raise Refusal(blocked)
        say(f"waiting: {blocked[0]}")
        sleep(POLL_SECONDS)

    previous = json.loads((repo / SNAPSHOT).read_text()) if (repo / SNAPSHOT).is_file() else {}
    branches, per_branch = retake_arguments(previous, branch, also or [], runs)
    settlement_shas = owed_closed_head_shas(repo)
    owed_word = f", and {len(settlement_shas)} owed closed head(s) by exact commit" if settlement_shas else ""
    say(f"observing {len(branches)} named branches ({per_branch} runs each) and every remote head{owed_word}, contained in `{branch}`")
    taken = observer(branches, branch, per_branch, head_shas=settlement_shas)
    judged = green_run_reasons(taken, branch, head_sha) + dropped_run_reasons(repo, previous, taken)
    left = previous_close(repo, head_sha, previous, taken)
    judged += previous_close_reasons(left, allow_unlisted=allow_unlisted_previous_close)
    judged += red_ledger_reasons(repo, taken, allow=allow_ledger_behind, say=say)
    judged += close_runs_reasons(repo, taken, allow_unlisted=allow_unlisted_previous_close, say=say)
    if judged:
        raise Refusal(judged)
    taken = {**taken, PREVIOUS_CLOSE: left}
    if left.get("commits"):
        say(f"previous close:{previous_close_sentence(left)}")
        for run in left["runs"]:
            if run.get("conclusion") != "success":
                say(f"previous close: NOTE run {run.get('id')} of {str(left['left_head'])[:12]} concluded `{run.get('conclusion')}`; it is recorded, not hidden, and this close goes on")

    try:
        (repo / SNAPSHOT).write_text(json.dumps(taken, indent=2, sort_keys=True) + "\n")
        (repo / RENDERED).write_text(ocr.render(taken))
        crs.write_status(repo)
        _, word = crs.status_block(repo)
        after = [] if word == crs.CURRENT else [f"after the retake the record is still `{word}`"]
        for gate in RECORD_GATES:
            after += gate(repo)
        if after:
            raise Refusal(after)
    except (Refusal, crs.StatusError) as exc:
        _restore(repo, *RECORD_FILES)
        raise Refusal(exc.reasons if isinstance(exc, Refusal) else [str(exc)]) from exc
    run = green_run(taken, branch)
    _commit(
        repo,
        f"ci-runs: the run record retaken for {branch} at {head_sha[:12]}, whose run {run['id']} concluded success in every job; "
        "the handoff says which commit the record is of (make ci-record-close, D140)",
        *RECORD_FILES,
        git_env=git_env,
    )
    say(f"record: committed, run {run['id']} on {head_sha[:12]}")
    _stamp_step(repo, stamper, say, git_env=git_env)
    final, recorded = check_closed(repo)
    if final or recorded is None:
        raise Refusal([f"the close was committed and its own check fails; nothing was pushed: {r}" for r in final])
    return recorded


def previous_close_plan(repo: Path, previous: dict[str, Any]) -> list[str]:
    """Offline: which commit the next close will have to find a run of, read from the committed record and history."""
    why_not = crs.history_available(repo)
    if why_not:
        return [f"the head the previous close left cannot be read: {why_not}"]
    block = previous_close(repo, _git_out(repo, "rev-parse", crs.evaluated_rev(repo)), previous, previous)
    if not block.get("commits"):
        return [f"the head the previous close left: none to record ({block['why']})."]
    held = f"the committed record lists run(s) {', '.join(block['runs_in_replaced_record'])} of it" if block["runs_in_replaced_record"] else "the committed record lists no run of it"
    return [
        f"the head the previous close left is {str(block['left_head'])[:12]} (committed {block['left_head_committed_at']}; {len(block['commits'])} commit(s) after "
        f"{str(block['record']['head_sha'])[:12]} on `{block['record']['branch']}`): {held};",
        "  `--close` must find its run in the retake and writes how it ended, with both dates, or refuses.",
    ]


def plan(repo: Path) -> str:
    reasons, recorded = check_closed(repo)
    lines = []
    if recorded is not None and not reasons:
        return closed_sentence(recorded)
    lines.append("not closed:")
    lines += [f"  - {r}" for r in reasons]
    previous = json.loads((repo / SNAPSHOT).read_text()) if (repo / SNAPSHOT).is_file() else {}
    branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    branches, per_branch = retake_arguments(previous, branch, [], None)
    filed = runs_filed(repo)
    lines += previous_close_plan(repo, previous)
    owed = owed_closed_heads(repo)
    lines += [
        f"`--close` on a pushed, green `{branch}` would: observe {len(branches)} named branches ({per_branch} runs each), every remote head, and {len(owed)} owed closed head(s) by exact commit;",
        f"  keep listed the {len(filed)} run(s) committed evidence is filed under ({', '.join(sorted(filed)) or 'none'});",
        f"  commit {', '.join(RECORD_FILES)}; then commit {STAMP} alone. It pushes nothing.",
    ]
    lines += [
        f"  exact-commit settlement read: `{row['left_head']}` (closed on `{row['branch']}`)."
        for row in owed
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="offline; exit 1 unless the record closes this head")
    mode.add_argument("--close", action="store_true", help="NETWORK, read-only; record the pushed head's green run and retake the stamp, in two local commits")
    mode.add_argument("--previous-close", action="store_true", help="offline; print which head the previous close left and what the committed record lists of it")
    parser.add_argument("--also", action="append", default=[], metavar="BRANCH", help="with --close: a further branch to list run by run; repeatable")
    parser.add_argument("--runs", type=int, default=None, metavar="N", help=f"with --close: runs per named branch; never fewer than the committed record had or {MIN_RUNS}")
    parser.add_argument("--wait", type=float, default=0, metavar="MINUTES", help="with --close: poll this long for a run that has not finished")
    parser.add_argument("--allow-unlisted-previous-close", action="store_true", help="with --close: when no run of the head the previous close left is listed, write that and go on")
    parser.add_argument("--allow-ledger-behind", action="store_true", help="with --close: when the retake lists a red run docs/CI-RED-HISTORY.json lacks, say so and go on")
    args = parser.parse_args(argv)
    repo = args.root.resolve()
    if args.runs is not None and not 1 <= args.runs <= 100:
        parser.error("--runs is 1 to 100: one page of the API")
    try:
        if args.close:
            done = close(repo, also=args.also, runs=args.runs, wait_minutes=args.wait, allow_unlisted_previous_close=args.allow_unlisted_previous_close, allow_ledger_behind=args.allow_ledger_behind)
            print(f"ci-record-close: {closed_sentence(done)}")
            print("ci-record-close: nothing was pushed. Push the branch; the run of the pushed commits is not in the record and cannot be.")
        elif args.previous_close:
            previous = json.loads((repo / SNAPSHOT).read_text()) if (repo / SNAPSHOT).is_file() else {}
            print("ci-record-close: " + "\n".join(previous_close_plan(repo, previous)))
        elif args.check:
            reasons, recorded = check_closed(repo)
            if reasons or recorded is None:
                raise Refusal(reasons)
            print(f"ci-record-close: {closed_sentence(recorded)}")
        else:
            print(plan(repo))
    except Refusal as exc:
        for reason in exc.reasons:
            print(f"ci-record-close: REFUSING: {reason}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
