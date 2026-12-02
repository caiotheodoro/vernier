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

What `--close` does, and where it stops:

1. Refuses a tree with uncommitted changes to tracked files, a detached HEAD, a shallow clone.
2. Asks GitHub for the head of the branch and the workflow's runs on it. Refuses unless the
   head is this commit (so: pushed, and nothing pushed after it), its newest run is completed
   and concluded `success`. `--wait MINUTES` polls a run that has not finished; nothing else
   is retried.
3. Takes the full observation in memory (`scripts/observe_ci_runs.py`, the branches the
   committed record names plus this one, at least as many runs per branch as it had) and
   judges it before writing: the branch head it names is this commit, the run of this commit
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

What this does not hold. The commits the close makes have runs of their own that the record
cannot show; `--check` shows only that their trees differ from a passed tree in the record
itself. Whether GitHub still has the run needs the network. A run that concluded `success`
because the workflow no longer runs a gate is `scripts/check_ci_workflow.py`'s to catch, not
this script's. The availability snapshot, the publish plan and the paper candidate record are
not retaken here: none of them hashes a file the close writes, and step 4 runs the gate that
would say otherwise. No decision entry is written; entries are dated records a person writes.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.parse
from collections.abc import Callable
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
POLL_SECONDS = 60
_REV_LINE = re.compile(r"\\newcommand\{\\vernierGitRev\}\{[^}]*\}")
_STATUS_BLOCK = re.compile(re.escape(crs.STATUS_BEGIN) + r".*?" + re.escape(crs.STATUS_END), re.DOTALL)

Observer = Callable[[list[str], str, int], dict[str, Any]]
Prober = Callable[[str], dict[str, Any]]
Stamper = Callable[[Path], None]
Gate = Callable[[Path], list[str]]


class Refusal(Exception):
    """A precondition does not hold. Carries every reason found, not the first."""

    def __init__(self, reasons: list[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)


def _git_out(repo: Path, *args: str) -> str:
    done = _git(repo, *args)
    if done.returncode != 0:
        raise Refusal([f"git {' '.join(args)} failed: {done.stderr.strip()}"])
    return done.stdout.strip()


# --- the record, judged without the network -------------------------------------------------


def green_run_reasons(snapshot: dict[str, Any], branch: str, head_sha: str) -> list[str]:
    """Why `snapshot` is not a record of a green run of `head_sha` as the head of `branch`.

    Empty when it is. Pure: the same judgement is applied to an observation before it is
    written and to the committed record afterwards.
    """
    heads_record = snapshot.get("remote_heads")
    if not isinstance(heads_record, dict):
        return ["the record was taken without --all-branches: it names no branch head"]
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
    table = (snapshot.get("branches") or {}).get(branch)
    if not isinstance(table, dict) or table.get("http_status") != 200:
        return [f"the record has no table of runs for `{branch}`, so the jobs of run {newest.get('id')} are not in it"]
    listed = next((r for r in table.get("runs") or [] if r.get("id") == newest.get("id")), None)
    if listed is None:
        return [f"run {newest.get('id')} is not among the runs listed for `{branch}`: raise RUNS"]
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


def green_run(snapshot: dict[str, Any], branch: str) -> dict[str, Any]:
    """The run a record that passed `green_run_reasons` holds for its branch head."""
    head = next(h for h in snapshot["remote_heads"]["heads"] if h.get("branch") == branch)
    run_id = head["runs_for_head"][0]["id"]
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
    """run id -> the directory under docs/observations/ that committed evidence of it sits in."""
    filed: dict[str, str] = {}
    for rel in OBSERVATION_DIRS:
        base = repo / rel
        for directory in sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []:
            filed.setdefault(directory.name, f"{rel}/{directory.name}")
    return filed


def dropped_run_reasons(repo: Path, previous: dict[str, Any], taken: dict[str, Any]) -> list[str]:
    """A retake must not lose a run committed evidence is filed under (D153)."""
    before, after = listed_runs(previous), listed_runs(taken)
    reasons = []
    for run_id, where in runs_filed(repo).items():
        if run_id in before and run_id not in after:
            reasons.append(f"the retake no longer lists run {run_id}, which `{where}/` is filed under: name its branch in ALSO or raise RUNS")
        elif run_id in before and before[run_id] != after[run_id]:
            reasons.append(f"the retake lists run {run_id} on {str(after[run_id])[:12]}; the committed record had it on {str(before[run_id])[:12]}")
    return reasons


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
    for gate in RECORD_GATES:
        reasons += gate(repo)
    if not reasons:
        recorded = {**recorded, **green_run(snapshot, branch), "observed_at": snapshot.get("observed_at")}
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
        "the commits that hold them have runs the record cannot show."
    )


# --- the network ----------------------------------------------------------------------------


def probe_github(branch: str) -> dict[str, Any]:
    """The branch's head on GitHub and the workflow's runs on that commit. Two read-only GETs."""
    import observe_ci_runs as ocr

    code, body = ocr._get_json(f"{ocr.API}/repos/{ocr.REPO}/branches/{urllib.parse.quote(branch, safe='')}")
    if code != 200 or not isinstance(body, dict):
        return {"http_status": code, "head_sha": None, "runs": None}
    sha = str((body.get("commit") or {}).get("sha"))
    query = urllib.parse.urlencode({"head_sha": sha, "per_page": ocr.RUNS_PER_BRANCH})
    run_code, run_body = ocr._get_json(f"{ocr.API}/repos/{ocr.REPO}/actions/workflows/{ocr.WORKFLOW_FILE}/runs?{query}")
    runs = None
    if run_code == 200 and isinstance(run_body, dict):
        runs = [{"id": r.get("id"), "status": r.get("status"), "conclusion": r.get("conclusion")} for r in run_body.get("workflow_runs") or []]
    return {"http_status": code, "head_sha": sha, "runs": runs}


def observe_github(branches: list[str], contained_in: str, runs: int) -> dict[str, Any]:
    import observe_ci_runs as ocr

    return ocr.observe(branches, all_branches=True, contained_in=contained_in, runs=runs)


def probe_reasons(probe: dict[str, Any], branch: str, head_sha: str) -> tuple[list[str], bool]:
    """(why the head cannot be closed now, whether waiting could change that)."""
    if probe.get("http_status") != 200 or not probe.get("head_sha"):
        return [f"GitHub did not answer for `{branch}` (HTTP {probe.get('http_status')}): is the branch pushed?"], False
    if probe["head_sha"] != head_sha:
        return [f"GitHub's head of `{branch}` is {str(probe['head_sha'])[:12]}, not {head_sha[:12]}: push this commit, or check out the pushed one"], False
    runs = probe.get("runs")
    if runs is None:
        return [f"the runs of {head_sha[:12]} were not read"], False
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


def _commit(repo: Path, message: str, *paths: str) -> str:
    _git_out(repo, "add", "--", *paths)
    _git_out(repo, "commit", "-q", "-m", message, "--", *paths)
    return _git_out(repo, "rev-parse", "HEAD")


def _stamp_step(repo: Path, stamper: Stamper, say: Callable[[str], None]) -> None:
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
    _commit(repo, f"paper: build stamp names the content commit {rev} (D111)", STAMP)
    say(f"stamp: committed, names {rev}")


def close(
    repo: Path,
    *,
    also: list[str] | None = None,
    runs: int | None = None,
    wait_minutes: float = 0,
    prober: Prober = probe_github,
    observer: Observer = observe_github,
    stamper: Stamper = retake_stamp,
    sleep: Callable[[float], None] = time.sleep,
    say: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Record the green run of the pushed HEAD and retake what depends on it. Raises `Refusal`
    with nothing written when a precondition fails. Returns what the record holds."""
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
        _stamp_step(repo, stamper, say)
        final, recorded = check_closed(repo)
        if final or recorded is None:
            raise Refusal(final)
        say("record: already of this line and green; not retaken")
        return recorded

    deadline = time.monotonic() + wait_minutes * 60
    while True:
        blocked, may_change = probe_reasons(prober(branch), branch, head_sha)
        if not blocked:
            break
        if not may_change or time.monotonic() >= deadline:
            raise Refusal(blocked)
        say(f"waiting: {blocked[0]}")
        sleep(POLL_SECONDS)

    previous = json.loads((repo / SNAPSHOT).read_text()) if (repo / SNAPSHOT).is_file() else {}
    branches, per_branch = retake_arguments(previous, branch, also or [], runs)
    say(f"observing {len(branches)} named branches ({per_branch} runs each) and every remote head, contained in `{branch}`")
    taken = observer(branches, branch, per_branch)
    judged = green_run_reasons(taken, branch, head_sha) + dropped_run_reasons(repo, previous, taken)
    if judged:
        raise Refusal(judged)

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
    )
    say(f"record: committed, run {run['id']} on {head_sha[:12]}")
    _stamp_step(repo, stamper, say)
    final, recorded = check_closed(repo)
    if final or recorded is None:
        raise Refusal([f"the close was committed and its own check fails; nothing was pushed: {r}" for r in final])
    return recorded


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
    lines += [
        f"`--close` on a pushed, green `{branch}` would: observe {len(branches)} named branches ({per_branch} runs each) and every remote head;",
        f"  keep listed the {len(filed)} run(s) committed evidence is filed under ({', '.join(sorted(filed)) or 'none'});",
        f"  commit {', '.join(RECORD_FILES)}; then commit {STAMP} alone. It pushes nothing.",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="offline; exit 1 unless the record closes this head")
    mode.add_argument("--close", action="store_true", help="NETWORK, read-only; record the pushed head's green run and retake the stamp, in two local commits")
    parser.add_argument("--also", action="append", default=[], metavar="BRANCH", help="with --close: a further branch to list run by run; repeatable")
    parser.add_argument("--runs", type=int, default=None, metavar="N", help=f"with --close: runs per named branch; never fewer than the committed record had or {MIN_RUNS}")
    parser.add_argument("--wait", type=float, default=0, metavar="MINUTES", help="with --close: poll this long for a run that has not finished")
    args = parser.parse_args(argv)
    repo = args.root.resolve()
    if args.runs is not None and not 1 <= args.runs <= 100:
        parser.error("--runs is 1 to 100: one page of the API")
    try:
        if args.close:
            print(f"ci-record-close: {closed_sentence(close(repo, also=args.also, runs=args.runs, wait_minutes=args.wait))}")
            print("ci-record-close: nothing was pushed. Push the branch; the run of the pushed commits is not in the record and cannot be.")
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
