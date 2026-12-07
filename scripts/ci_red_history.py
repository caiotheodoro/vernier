"""Keep the runs and commits that were not green where a later green run cannot cover them.

An integrated branch is pushed several times before its head passes. Each push is a commit
the workflow ran on, and the runs before the last are red: the tenth integration left four
(46990470155, 47001772776, 47008478802, 47010077933) under one green one. The integration
also made a commit while a gate refused it (`966395d`, `docs/DECISIONS.md` D185) and added
the line the gate wanted in the next. Both were disclosed, the runs as rows of
`docs/CI-RUNS.md` and the commit as a clause of a decision entry, and both disclosures are
easy to lose. A run record is retaken for the next branch with a bounded number of rows and a
branch pushed more often than that loses its oldest; a clause in an entry is not a list. The
wave-10 verifier's item N3 is that the history reads as a chain of green commits when it is
not one.

    python3 scripts/ci_red_history.py --update                 # add the record's red runs to the ledger, rewrite the page
    python3 scripts/ci_red_history.py --render                 # rewrite the page from the ledger
    python3 scripts/ci_red_history.py --check [--strict]       # offline gate
    python3 scripts/ci_red_history.py --reproduce COMMIT       # rerun a listed commit's gate in scratch worktrees, write what it did
    python3 scripts/ci_red_history.py --observe                # NETWORK, read-only: read every run GitHub lists, add the red ones on this history
    python3 scripts/ci_red_history.py --observe --dry-run [--out FILE]   # the same reading, printed (or written to FILE); the ledger and the page are not touched
    python3 scripts/ci_red_history.py --plan                   # offline: how far the ledger can be known to reach, and what to run next
    python3 scripts/ci_red_history.py --chronology BRANCH      # offline, writes nothing: a branch's held runs in the order they were created

`docs/CI-RED-HISTORY.json` is the ledger, in three lists.

`red_runs` is copied by `--update` from `docs/CI-RUNS.json`: every finished run under a named
branch whose conclusion is not `success`, with its jobs and the steps that failed. No row is
typed. An entry is never changed or removed; a run the record later shows under another
attempt gets the attempt added beside it.

`gate_red_commits` is entered by hand, one per commit a decision entry says was made while a
gate refused it. An entry quotes the sentence of the entry that says so, and `--check` fails
unless `docs/DECISIONS.md` holds that sentence under that decision and the sentence names the
commit. `--reproduce` checks the commit and the commit that fixed it out in two scratch
worktrees, runs the gate's command in each, and writes the two exit codes and the last lines;
an entry without that block says the claim is the entry's and was not rerun.

A run the record lists only under `named_heads` (an exact-commit read of a closed head) is not
copied by `--update`: that row carries no jobs or attempt. It is still compared with the ledger,
so a red one the ledger lacks refuses the close; `ci-red-history-observe`, which reads the run
directly, is the remedy (D224).

`observations` is written by `--observe` (D198), one entry per reading of GitHub. The run record
lists a bounded number of runs for the branches it names, so a red run on a branch it does not
name, or older than its window, never reached the ledger; and `--strict` compared the ledger with
a record that may have been taken before the runs in question existed, so it passed at a head
whose own red runs it had no way to know of (the eleventh verifier's N4). An observation reads
the workflow's whole listing, page by page until GitHub's count is met, keeps every finished
run that did not conclude `success` on a commit of the history it was taken at, and writes down
what it read: when, at which commit, how many runs, how many of them on this history, which
were unfinished. It refuses to write when the listing could not be read to its end.

A run that was run again (D209). GitHub's listing gives a run once, under its latest attempt: a
run that failed and was rerun to `success` is listed as `success`, and an observation that kept
only the rows not concluding `success` would never hold its red attempt unless a reading had
caught it between the two. An observation therefore asks, for every finished run on this history
that is listed as `success` under a second or later attempt and that the ledger does not hold,
how each earlier attempt ended (`/actions/runs/ID/attempts/N`), adds the run under its first
attempt that did not conclude `success`, and writes under `green_on_a_later_attempt` what it
asked and what it was told. An attempt it could not read is written as `unread`, and `--strict`
does not pass on such an observation. An observation without that key was written before this
and read latest attempts only; the check says so beside the horizon and does not fail on it.

The observations that did not ask (D215). They are not rewritten: an observation is a dated
reading and the append-only rule holds it whole. An observation that asks also writes, under
`earlier_readings_asked_again`, one block per observation before it that read latest attempts
only: how many runs that one read on its history, how many of those are listed now (on its
commit or an ancestor, created no later than the newest run it listed), and for each of them
listed under a second or later attempt how it stood when that observation was taken, by
GitHub's times for the attempts (`attempt_times`). Equal counts mean every run the earlier
observation read was within reach of the later one's asking. Fewer mean a run is gone from the
listing, and whether it was red first can no longer be asked: that is printed and cannot be
made to pass. A run whose attempt had ended without `success` before the earlier observation,
and that the ledger did not hold until the later one, is printed by `--check` and on the page
as a correction of what was said in between. `--strict` no longer passes on a horizon that read
latest attempts only. A reading is refused, with nothing written, when a finished run of this
history is listed without an attempt number, when it would be dated before an observation the
ledger holds or before a run GitHub lists, and when what it would write does not agree with
the ledger; an answer about an earlier attempt that names another run, commit or attempt, or
gives no ending, is `unread`.

What a commit can and cannot say about itself. A run exists only after its commit is pushed, so
the ledger inside a commit never holds that commit's own run, and no ordering of commands
changes that. What the ledger can say is where its knowledge ends: the newest observation taken
at an ancestor of the commit checked (the horizon), and the commits after it (the tail). The
tail is honest when every commit in it changes only what a record of runs is made of: this
ledger and its page, the run record, the handoff's status block, the paper stamp's revision
line, and the two generated close-order artifacts whose contents the ledger moves. Such a
commit, pushed, has a run nothing committed can show until the next observation,
which lists it under `runs_since_previous_observation`, green or red. A tail that holds any
other change, or a merge, is work whose runs nobody has looked for.

The order that follows, for a branch that will be closed (`docs/CI-COVERAGE.md` has it as a
table). Push; when the run has finished and is red, fix, and before the next push run `make
ci-red-history-observe` and commit the two files: the pushed commit then carries every earlier
red run. When a pushed head is green, `make ci-record-close` retakes the run record on top of
it; it refuses when its retake lists a red run this ledger lacks, because the remedy (a ledger
commit) would make the tree differ from the one GitHub passed. Then `--check --strict` passes,
offline, and says which commits it cannot speak for.

A branch's runs in order (`--chronology`, D214). The page lists a branch's runs newest first and
says nothing of how its pushed heads stand to one another. `--chronology BRANCH` reads the ledger
and the history and writes nothing: the branch's held runs oldest first, each with its attempt
and any other attempt written beside it, the commit it ran on and that commit's committer date,
whether the head before it is an ancestor and how many commits lie between the two, and how long
after the previous head's run was created the commit was made. It then counts what the
observations' lists of runs since their predecessors hold for the branch, `success` and not, and
says `NO GREEN RUN` when none of them lists a `success` run of it and no held run has a green
attempt written beside it. The ledger holds when a run was
created and not when it ended, so the order of pushes is what it can give and whether a push
waited for the run before it is not; a committer date is what the commit says of itself.

`docs/CI-RED-HISTORY.md` is the rendering of the ledger and of nothing else.

`--check` (in `make test` through `tests/test_ci_red_history.py`, and `make
check-ci-red-history`) holds:

- the page is the rendering of the ledger, and carries the sentences in `REQUIRED_SENTENCES`;
- every run and commit that any committed version of the ledger in this history held is still
  in it, unchanged (append-only; skipped, and said to be, without git history);
- a run in both the ledger and the run record has the same commit, and the same conclusion
  under the same attempt;
- a gate-red commit's quoted sentence is in its decision entry and names the commit; with
  history, the commit and its fix exist, the fix descends from the commit, and both are
  ancestors of the commit checked;
- every run an observation says it added is in the ledger, no observation is dated before a run
  it added was created, and no observation that a committed version held is gone or changed;
- with `--strict`, every red run the run record lists is in the ledger, and the ledger reaches
  the commit checked as far as a commit can know: an observation was taken at an ancestor, its
  listing was read to the end, no run on this history was unfinished when it was read, and no
  commit after it changes anything but the record of runs, or the run record bridges the ones
  that do: it names a later head, lists the runs of its branch back to a commit the observation
  covered, and nothing after that head is more than the record. A bridge is of one branch, and
  the check says so. Without `--strict` each of these is
  printed as `NOT CURRENT` or `NOT COMPLETE` and passes, since most commits of a branch are
  made between observations.
- an integration settles the ledger before the absence record of its close, from a reading
  taken after every pushed head's run has finished (`scripts/close_chain.py`): the ledger is not
  a file a close writes, so a ledger commit after `make ci-record-close` fails
  `make check-ci-record-close` and `make check-privacy-receipt CLOSE=1`.

What this is not. An observation is a reading of what GitHub listed at one time, not of what
ran: a run GitHub no longer lists, a run of a commit pushed or rerun after the reading, and a
run of another workflow are not in it. A commit that was never a pushed head has no hosted run,
and of those only the commits an entry names are listed. Absence from the ledger is not
evidence that a commit was green. Only `--observe` reads GitHub; every check is offline.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
LEDGER = "docs/CI-RED-HISTORY.json"
PAGE = "docs/CI-RED-HISTORY.md"
SNAPSHOT = "docs/CI-RUNS.json"
DECISIONS = "docs/DECISIONS.md"
SCHEMA = "vernier.ci_red_history.v1"
WORKFLOW = ".github/workflows/ci.yml"
LAST_LINES = 3
OBSERVATIONS = "observations"
RUN_RECORD_PAGE = "docs/CI-RUNS.md"
HANDOFF = "docs/HANDOFF.md"
STAMP = "paper/generated/provenance.tex"
# What a commit may change and still be a record of runs and nothing else. The handoff and the
# stamp are held to their generated parts by `scripts/ci_record_close.py`'s own rule. The
# close-order observation artifacts and the integration audits that render run/ledger evidence
# are admitted narrowly because the close order regenerates them from the run record/ledger
# immediately after the ledger and before the absence record; their generators and inputs are
# not admitted. Admitting the outputs is what makes a byte-current audit possible at all: an
# audit committed outside this class would itself be the non-record tail its strict row reports.
CLOSE_ARTIFACT_OUTPUTS = (
    "docs/observations/close-integration-checklist/checklist.json",
    "docs/observations/close-integration-checklist/checklist.md",
    "docs/observations/close-verifier-adversarial-audit/audit.json",
    "docs/observations/close-verifier-adversarial-audit/audit.md",
    "docs/observations/w20-integration-audit/audit.json",
    "docs/observations/w20-integration-audit/audit.md",
    "docs/observations/w21-integration-audit/audit.json",
    "docs/observations/w21-integration-audit/audit.md",
)
RECORD_ONLY = (LEDGER, PAGE, SNAPSHOT, RUN_RECORD_PAGE, HANDOFF, STAMP, *CLOSE_ARTIFACT_OUTPUTS)
MAX_PAGES = 100  # of 100 runs each: far above what the repository has; a listing longer than this is refused, not cut
COMPLETE, INCOMPLETE = "read to the end", "not read to the end"
Fetch = Callable[[str], tuple[int, Any]]
_UNFINISHED = ("queued", "in_progress", "waiting", "pending", "requested", None)  # GitHub's statuses of a run that has not concluded

NOT_LINEAR_GREEN = (
    "**The history of this repository is not a linear chain of green commits, and a green run at "
    "the head of a branch does not make it one.**"
)
NOT_A_SEARCH = "**This page is not a search, and absence from it is not evidence that a commit was green.**"
NOTHING_REMOVED = "**Nothing is removed from this page.**"
NO_COMMIT_RECORDS_ITS_OWN_RUN = "**No commit records its own run.**"
REQUIRED_SENTENCES = (NOT_LINEAR_GREEN, NOT_A_SEARCH, NOTHING_REMOVED, NO_COMMIT_RECORDS_ITS_OWN_RUN)
UNREAD = "unread"  # an earlier attempt of a run GitHub would not give: how it ended is not known
LATER_ATTEMPTS = "green_on_a_later_attempt"
LATEST_ATTEMPT_ONLY = (
    "this observation was written before earlier attempts were asked for (D209): a run it counted under `success` "
    "on a second or later attempt, if there was one, was not asked how its earlier attempts ended"
)
# What an observation that asks for earlier attempts says of the observations before it that did
# not (D215). Nothing of an earlier observation is rewritten: the later one carries the reckoning.
ASKED_AGAIN = "earlier_readings_asked_again"
ATTEMPT_TIMES = "attempt_times"
REACHED = "every run it read on its history is listed now"
FEWER_LISTED = "fewer runs are listed now than it read: a run it read is gone from GitHub's listing and cannot be asked"
MORE_LISTED = "more runs are listed now, created no later than the newest it read, than it read: the two listings disagree"
NOT_AN_ANCESTOR = "taken at a commit that is not an ancestor of this one: the runs of its history were not all asked"
HELD_BEFORE = "held by the ledger before this reading"
GREEN_THROUGHOUT = "`success` on every attempt"
ATTEMPT_UNREAD = "an earlier attempt could not be read"
RED_BEFORE = "an attempt had ended without `success` before that reading, and the ledger it wrote did not hold the run"
RED_AFTER = "its first attempt without `success` ended after that reading"
RED_UNDATED = "an attempt ended without `success`, and GitHub gave no time to set against that reading"
RED_LISTED = "listed without `success` under a later attempt and entered by this reading; its earlier attempts were not asked"
UNFINISHED_NOW = "unfinished at this reading"
_VERDICTS = (HELD_BEFORE, GREEN_THROUGHOUT, ATTEMPT_UNREAD, RED_BEFORE, RED_AFTER, RED_UNDATED, RED_LISTED, UNFINISHED_NOW)
_RED_VERDICTS = (RED_BEFORE, RED_AFTER, RED_UNDATED)
NOT_ASKED_AGAIN = (
    "no later observation in the ledger has asked again about the runs this one read: whether one of them was red before it and "
    "green when it was read is not known"
)
DRY_RUN = (
    "a dry run of `scripts/ci_red_history.py --observe`: the reading an observation would have made, written beside the ledger "
    "and not into it. No check rests on it, and the runs it would have added are not in the ledger"
)
NOT_RERUN = "The claim is the decision entry's; the gate was not rerun on the commit for this page."

_SHA = re.compile(r"[0-9a-f]{40}")
_DECISION = re.compile(r"D\d+")


class LedgerError(Exception):
    pass


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)


def history_available(root: Path) -> str | None:
    """None when history can be read; otherwise why not."""
    if _git(root, "rev-parse", "--verify", "-q", "HEAD").returncode != 0:
        return "no git history here"
    if _git(root, "rev-parse", "--is-shallow-repository").stdout.strip() == "true":
        return "the clone is shallow"
    return None


def empty_ledger() -> dict[str, Any]:
    return {"schema": SCHEMA, "red_runs": [], "gate_red_commits": [], OBSERVATIONS: []}


def load(root: Path) -> dict[str, Any]:
    path = root / LEDGER
    if not path.is_file():
        raise LedgerError(f"{LEDGER} is missing")
    ledger = json.loads(path.read_text())
    if not isinstance(ledger, dict) or ledger.get("schema") != SCHEMA:
        raise LedgerError(f"{LEDGER}: schema is not {SCHEMA}")
    for key in ("red_runs", "gate_red_commits"):
        if not isinstance(ledger.get(key), list):
            raise LedgerError(f"{LEDGER}: `{key}` is not a list")
    if not isinstance(ledger.setdefault(OBSERVATIONS, []), list):
        raise LedgerError(f"{LEDGER}: `{OBSERVATIONS}` is not a list")
    return ledger


def dump(ledger: dict[str, Any]) -> str:
    return json.dumps(ledger, indent=2, sort_keys=True) + "\n"


# --- runs ---------------------------------------------------------------------------------


def is_red(run: dict[str, Any]) -> bool:
    """A finished run that did not conclude `success`. An unfinished run is not red yet."""
    return run.get("status") == "completed" and run.get("conclusion") != "success"


def _entry(branch: str, run: dict[str, Any], observed_at: str) -> dict[str, Any]:
    jobs = None
    if run.get("jobs") is not None:
        jobs = [
            {
                "name": job["name"],
                "conclusion": job.get("conclusion"),
                "failed_steps": [step["name"] for step in job.get("steps") or [] if step.get("conclusion") == "failure"],
            }
            for job in run["jobs"]
        ]
    return {
        "run_id": int(run["id"]),
        "branch": branch,
        "head_sha": str(run["head_sha"]),
        "event": run.get("event"),
        "attempt": run.get("attempt"),
        "conclusion": run.get("conclusion"),
        "created_at": run.get("created_at"),
        "url": run.get("url"),
        "jobs": jobs,
        "recorded_from_observation_of": observed_at,
    }


def red_runs_of(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """The red runs the run record lists under its named branches, as ledger entries."""
    observed_at = str(snapshot.get("observed_at"))
    return [
        _entry(branch, run, observed_at)
        for branch, record in (snapshot.get("branches") or {}).items()
        for run in record.get("runs") or []
        if is_red(run)
    ]


def _sorted_runs(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(runs, key=lambda r: (str(r["branch"]), -int(r["run_id"])))


def update(ledger: dict[str, Any], snapshot: dict[str, Any]) -> list[int]:
    """Add the record's red runs the ledger lacks. Returns the ids added. Changes no entry,
    except to note beside it an attempt of the same run the record shows and the entry does not."""
    held = {int(r["run_id"]): r for r in ledger["red_runs"]}
    added = []
    observed_at = str(snapshot.get("observed_at"))
    for branch, record in (snapshot.get("branches") or {}).items():
        for run in record.get("runs") or []:
            have = held.get(int(run["id"]))
            if have is None:
                if is_red(run):
                    held[int(run["id"])] = _entry(branch, run, observed_at)
                    ledger["red_runs"].append(held[int(run["id"])])
                    added.append(int(run["id"]))
            elif run.get("status") == "completed" and have.get("attempt") != run.get("attempt"):
                # The run was run again. The red attempt stays; the other is written beside it, green or not.
                others = have.setdefault("other_attempts", [])
                if run.get("attempt") not in [o["attempt"] for o in others]:
                    others.append({"attempt": run.get("attempt"), "conclusion": run.get("conclusion"), "recorded_from_observation_of": observed_at})
    ledger["red_runs"] = _sorted_runs(ledger["red_runs"])
    return added


def _rows_listed(snapshot: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Every run row the run record lists, branch tables first and exact-commit reads after them.
    An exact row carries no jobs or attempt, so `--update` does not copy it; the detailed reading
    of `ci-red-history-observe` is the remedy. It still counts against the ledger here: a red run
    the record shows cannot be passed over because it was asked by SHA rather than by branch."""
    rows = [
        (branch, run)
        for branch, record in (snapshot.get("branches") or {}).items()
        for run in record.get("runs") or []
    ]
    for head in ((snapshot.get("named_heads") or {}).get("heads") or []):
        sha = str(head.get("head_sha"))
        for run in head.get("runs_for_head") or []:
            branch = str(run.get("head_branch") or f"exact commit {sha[:12]}")
            rows.append((branch, {**run, "head_sha": run.get("head_sha") or sha}))
    return rows


def snapshot_errors(ledger: dict[str, Any], snapshot: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(contradictions between ledger and run record, red runs of the record not in the ledger)."""
    held = {int(r["run_id"]): r for r in ledger["red_runs"]}
    errors, missing, seen = [], [], set()
    for branch, run in _rows_listed(snapshot):
        if run.get("id") is None or int(run["id"]) in seen:
            continue
        seen.add(int(run["id"]))
        have = held.get(int(run["id"]))
        if have is None:
            if is_red(run):
                missing.append(f"run {run['id']} on {str(run['head_sha'])[:12]} ({branch}, {run.get('conclusion')})")
            continue
        if have["head_sha"] != run["head_sha"]:
            errors.append(f"run {run['id']}: the ledger says commit {have['head_sha'][:12]}, {SNAPSHOT} says {str(run['head_sha'])[:12]}")
        attempts = {have.get("attempt"): have.get("conclusion"), **{o["attempt"]: o["conclusion"] for o in have.get("other_attempts", [])}}
        if run.get("attempt") in attempts and run.get("status") == "completed" and attempts[run.get("attempt")] != run.get("conclusion"):
            errors.append(
                f"run {run['id']}, attempt {run.get('attempt')}: the ledger says `{attempts[run.get('attempt')]}`, {SNAPSHOT} says `{run.get('conclusion')}`"
            )
    return errors, missing


# --- gate-red commits ----------------------------------------------------------------------


def decision_body(decisions: str, number: str) -> str | None:
    """The text of one decision entry, heading to the next heading."""
    match = re.search(rf"^## {re.escape(number)} — .*?(?=^## D\d+ — |\Z)", decisions, flags=re.M | re.S)
    return match.group(0) if match else None


def gate_red_errors(root: Path, ledger: dict[str, Any], *, head: str | None) -> list[str]:
    errors: list[str] = []
    decisions_path = root / DECISIONS
    decisions = decisions_path.read_text() if decisions_path.is_file() else ""
    seen: set[str] = set()
    for entry in ledger["gate_red_commits"]:
        commit = str(entry.get("commit", ""))
        where = f"{LEDGER}: gate-red commit {commit[:12] or '?'}"
        for key in ("commit", "fixed_by"):
            if not _SHA.fullmatch(str(entry.get(key, ""))):
                errors.append(f"{where}: `{key}` is not a full commit id")
        for key in ("subject", "gate", "command", "decision", "disclosure"):
            if not isinstance(entry.get(key), str) or not entry[key].strip():
                errors.append(f"{where}: `{key}` is missing")
        if commit in seen:
            errors.append(f"{where}: listed twice")
        seen.add(commit)
        number, quote = str(entry.get("decision", "")), str(entry.get("disclosure", ""))
        if not _DECISION.fullmatch(number):
            errors.append(f"{where}: `decision` is not a decision number")
            continue
        body = decision_body(decisions, number)
        if body is None:
            errors.append(f"{where}: {DECISIONS} has no entry {number}")
        elif quote and quote not in body:
            errors.append(f"{where}: {number} does not hold the sentence quoted as its disclosure")
        if quote and commit[:7] not in quote:
            errors.append(f"{where}: the quoted disclosure does not name the commit ({commit[:7]})")
        if head is None or errors:
            continue
        for key in ("commit", "fixed_by"):
            if _git(root, "cat-file", "-e", f"{entry[key]}^{{commit}}").returncode != 0:
                errors.append(f"{where}: `{key}` {entry[key][:12]} is not a commit of this history")
            elif _git(root, "merge-base", "--is-ancestor", entry[key], head).returncode != 0:
                errors.append(f"{where}: `{key}` {entry[key][:12]} is not an ancestor of {head[:12]}")
        if errors:
            continue
        if entry["commit"] == entry["fixed_by"] or _git(root, "merge-base", "--is-ancestor", entry["commit"], entry["fixed_by"]).returncode != 0:
            errors.append(f"{where}: `fixed_by` does not descend from the commit")
        subject = _git(root, "log", "-1", "--format=%s", entry["commit"]).stdout.strip()
        if subject != entry["subject"]:
            errors.append(f"{where}: its subject is {subject!r}, not the one recorded")
        reproduction = entry.get("reproduction")
        if reproduction is not None:
            if reproduction.get("command") != entry["command"]:
                errors.append(f"{where}: the reproduction ran another command than the one recorded")
            if reproduction.get("at_commit", {}).get("exit_code") in (0, None):
                errors.append(f"{where}: the reproduction does not show the gate refusing the commit")
            if reproduction.get("at_fixed_by", {}).get("exit_code") != 0:
                errors.append(f"{where}: the reproduction does not show the gate passing at `fixed_by`")
    return errors


def _run_gate(root: Path, commit: str, command: str, scratch: Path) -> dict[str, Any]:
    tree = scratch / commit[:12]
    added = _git(root, "worktree", "add", "--detach", str(tree), commit)
    if added.returncode != 0:
        raise LedgerError(f"git worktree add failed for {commit[:12]}: {added.stderr.strip()}")
    try:
        proc = subprocess.run(shlex.split(command), cwd=tree, capture_output=True, text=True, check=False)
    finally:
        _git(root, "worktree", "remove", "--force", str(tree))
    lines = [line for line in (proc.stdout + proc.stderr).splitlines() if line.strip()]
    return {"exit_code": proc.returncode, "last_lines": lines[-LAST_LINES:]}


def reproduce(root: Path, commit: str, *, now: str | None = None) -> dict[str, Any]:
    """Run a listed commit's gate at the commit and at its fix, each in a scratch worktree,
    and write what happened into the entry. Writes whatever the gate did, refusal or not."""
    ledger = load(root)
    matches = [e for e in ledger["gate_red_commits"] if str(e["commit"]).startswith(commit)]
    if len(matches) != 1:
        raise LedgerError(f"{commit}: names {len(matches)} gate-red commits of {LEDGER}")
    entry = matches[0]
    with tempfile.TemporaryDirectory(prefix="ci-red-history-") as tmp:
        scratch = Path(tmp)
        entry["reproduction"] = {
            "utc": now or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "command": entry["command"],
            "where": "a detached scratch worktree of each commit, removed afterwards",
            "at_commit": _run_gate(root, entry["commit"], entry["command"], scratch),
            "at_fixed_by": _run_gate(root, entry["fixed_by"], entry["command"], scratch),
        }
    (root / LEDGER).write_text(dump(ledger))
    (root / PAGE).write_text(render(ledger))
    result: dict[str, Any] = entry["reproduction"]
    return result


# --- append-only ---------------------------------------------------------------------------


def _identity(ledger: dict[str, Any]) -> dict[str, Any]:
    """What an entry may never lose: a run's commit, attempt and conclusion; a commit's decision;
    an observation whole, since it is a dated reading and has nothing to add later."""
    runs = {f"run {r['run_id']}": (r["head_sha"], r["attempt"], r["conclusion"], r["branch"]) for r in ledger.get("red_runs", [])}
    commits = {f"commit {c['commit'][:12]}": (c["commit"], c["fixed_by"], c["decision"], c["disclosure"]) for c in ledger.get("gate_red_commits", [])}
    seen = {
        f"observation of {o['observed_at']} at {str(o['taken_at_commit'])[:12]}": json.dumps(o, sort_keys=True)
        for o in ledger.get(OBSERVATIONS, [])
    }
    return {**runs, **commits, **seen}


def append_only_errors(root: Path, ledger: dict[str, Any], head: str) -> tuple[list[str], int]:
    """Every entry of every committed version of the ledger reachable from `head` is in `ledger`."""
    log = _git(root, "log", "--format=%H", head, "--", LEDGER)
    if log.returncode != 0:
        raise LedgerError(f"git log failed: {log.stderr.strip()}")
    now = _identity(ledger)
    errors: list[str] = []
    versions = log.stdout.split()
    for commit in versions:
        shown = _git(root, "show", f"{commit}:{LEDGER}")
        if shown.returncode != 0:
            continue  # the commit removed the file; the versions before it are still read
        try:
            then = _identity(json.loads(shown.stdout))
        except (ValueError, KeyError, TypeError):
            errors.append(f"{LEDGER} at {commit[:12]} cannot be read as a ledger")
            continue
        for key, value in then.items():
            if key not in now:
                errors.append(f"{key}: in {LEDGER} at {commit[:12]} and no longer in it. Nothing is removed from the ledger")
            elif now[key] != value:
                errors.append(f"{key}: {LEDGER} at {commit[:12]} said {value}, it now says {now[key]}. An entry is not changed")
    return sorted(set(errors)), len(versions)


# --- observations --------------------------------------------------------------------------


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _default_fetch(url: str) -> tuple[int, Any]:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import observe_ci_runs

    return observe_ci_runs._get_json(url)


def _api() -> tuple[str, str, str]:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import observe_ci_runs

    return observe_ci_runs.API, observe_ci_runs.REPO, observe_ci_runs.WORKFLOW_FILE


def read_listing(fetch: Fetch) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Every run of the workflow GitHub lists, without a filter (the filtered listings have been
    seen to lag a finished run, D178), and how the reading went. The reading is `COMPLETE` only
    when the last page was short and the runs read, each once, are as many as GitHub counts."""
    api, repo, workflow = _api()
    runs: dict[int, dict[str, Any]] = {}
    status: int | None = None
    total: Any = None
    pages = 0
    ended = False
    for page in range(1, MAX_PAGES + 1):
        status, body = fetch(f"{api}/repos/{repo}/actions/workflows/{workflow}/runs?per_page=100&page={page}")
        if status != 200 or not isinstance(body, dict):
            break
        pages, total = page, body.get("total_count")
        found = body.get("workflow_runs") or []
        for run in found:
            if run.get("id") is not None:
                runs[int(run["id"])] = run
        if len(found) < 100:
            ended = True
            break
    state = COMPLETE if ended and isinstance(total, int) and total == len(runs) else INCOMPLETE
    listing = {"http_status": status, "pages_read": pages, "runs_read": len(runs), "total_runs": total, "state": state}
    return sorted(runs.values(), key=lambda r: -int(r["id"])), listing


def _jobs_of(fetch: Fetch, run_id: int) -> list[dict[str, Any]] | None:
    api, repo, _ = _api()
    status, body = fetch(f"{api}/repos/{repo}/actions/runs/{run_id}/jobs?per_page=100")
    if status != 200 or not isinstance(body, dict):
        return None
    return [
        {
            "name": job.get("name"),
            "conclusion": job.get("conclusion"),
            "steps": [{"name": step.get("name"), "conclusion": step.get("conclusion")} for step in job.get("steps") or []],
        }
        for job in sorted(body.get("jobs") or [], key=lambda j: str(j.get("name")))
    ]


def _as_recorded(run: dict[str, Any], jobs: list[dict[str, Any]] | None) -> dict[str, Any]:
    """A run of the API's listing in the run record's form, which `_entry` and `update` read."""
    return {
        "id": run.get("id"),
        "url": run.get("html_url"),
        "event": run.get("event"),
        "head_sha": run.get("head_sha"),
        "status": run.get("status"),
        "conclusion": run.get("conclusion"),
        "attempt": run.get("run_attempt"),
        "created_at": run.get("created_at"),
        "jobs": jobs,
    }


def _earlier_attempts(fetch: Fetch, run: dict[str, Any]) -> list[dict[str, Any] | None]:
    """Each attempt of `run` before the one the listing shows, as GitHub gives it, oldest first;
    None for one that could not be read."""
    api, repo, _ = _api()
    found: list[dict[str, Any] | None] = []
    for number in range(1, int(run.get("run_attempt") or 1)):
        status, body = fetch(f"{api}/repos/{repo}/actions/runs/{int(run['id'])}/attempts/{number}")
        found.append(body if status == 200 and _is_that_attempt(body, run, number) else None)
    return found


def _is_that_attempt(body: Any, run: dict[str, Any], number: int) -> bool:
    """Whether `body` can be read as attempt `number` of `run`, ended. An answer about another
    run, another commit or another attempt, or one without an ending (an attempt before a later
    one has ended, whatever the answer says), is not a reading of how the attempt ended (D215)."""
    return (
        isinstance(body, dict)
        and type(body.get("run_attempt")) is int
        and body["run_attempt"] == number
        and type(body.get("id")) is int
        and body["id"] == int(run["id"])
        and body.get("head_sha") == run.get("head_sha")
        and body.get("status") == "completed"
        and isinstance(body.get("conclusion"), str)
        and bool(body["conclusion"])
    )


def _window(root: Path, earlier: dict[str, Any], runs: list[dict[str, Any]]) -> set[int] | None:
    """The runs of `runs` an earlier observation would have read on its history, were they
    listed then: on its commit or an ancestor of it, and created no later than the newest run it
    listed. None when its commit is not in this clone."""
    at = str(earlier.get("taken_at_commit"))
    if _git(root, "cat-file", "-e", f"{at}^{{commit}}").returncode != 0:
        return None
    theirs = set(_git(root, "rev-list", at).stdout.split())
    newest = earlier.get("newest_run_created_at")
    if not isinstance(newest, str):
        return set()
    return {int(r["id"]) for r in runs if r.get("head_sha") in theirs and isinstance(r.get("created_at"), str) and r["created_at"] <= newest}


def _verdict(earlier: dict[str, Any], asked: dict[str, Any], times: dict[tuple[int, int], dict[str, Any]]) -> dict[str, Any]:
    """How a run this reading asked about stood when `earlier` was taken. The only times used
    are GitHub's: when the first attempt without `success` was last updated (its end, as far as
    GitHub gives one) and when the attempt after it started."""
    states = [a["state"] for a in asked["earlier_attempts"]]
    red = next((a["attempt"] for a in asked["earlier_attempts"] if a["state"] not in ("success", UNREAD)), None)
    if red is None:
        return {"how_it_stood": ATTEMPT_UNREAD if UNREAD in states else GREEN_THROUGHOUT}
    ended = times.get((asked["run_id"], red), {}).get("ended_at")
    rerun = times.get((asked["run_id"], red + 1), {}).get("started_at")
    then = str(earlier["observed_at"])
    found: dict[str, Any] = {"first_attempt_without_success": red, "ended_at": ended, "next_attempt_started_at": rerun}
    if not isinstance(ended, str):
        return {"how_it_stood": RED_UNDATED, **found}
    if ended > then:
        return {"how_it_stood": RED_AFTER, **found}
    if asked["run_id"] in {int(u["run_id"]) for u in earlier.get("unfinished") or []}:
        listed = "among the runs it listed as unfinished"
    elif isinstance(rerun, str) and rerun <= then:
        listed = "not among the runs it listed as unfinished, and run again by then: under `success`, or under a later attempt it did not keep"
    else:
        listed = "the next attempt had not started by GitHub's times: it read the attempt without `success` as the latest and did not keep it, or the times are not the attempts' own"
    return {"how_it_stood": RED_BEFORE, **found, "that_reading_listed_it": listed}


def _asked_again(
    root: Path,
    ledger: dict[str, Any],
    head: str,
    observed_at: str,
    ours: list[dict[str, Any]],
    held_before: set[int],
    later_attempts: list[dict[str, Any]],
    times: dict[tuple[int, int], dict[str, Any]],
) -> list[dict[str, Any]]:
    """For each observation in the ledger that read latest attempts only: whether the runs it
    read are all listed now, and how each of them that is listed under a later attempt stood
    when it was taken. Reads nothing from GitHub: it reckons with what this reading read."""
    asked = {r["run_id"]: r for r in later_attempts}
    by_id = {int(r["id"]): r for r in ours}
    found: list[dict[str, Any]] = []
    for earlier in ledger.get(OBSERVATIONS, []):
        if LATER_ATTEMPTS in earlier or str(earlier.get("observed_at")) >= observed_at:
            continue
        block: dict[str, Any] = {
            "observed_at": earlier["observed_at"],
            "taken_at_commit": earlier["taken_at_commit"],
            "runs_it_read_on_its_history": earlier.get("runs_on_this_history"),
            "of_them_listed_now": None,
            "state": NOT_AN_ANCESTOR,
            "listed_under_a_later_attempt": [],
        }
        found.append(block)
        window = _window(root, earlier, ours)
        if window is None or _git(root, "merge-base", "--is-ancestor", str(earlier["taken_at_commit"]), head).returncode != 0:
            continue
        block["of_them_listed_now"] = len(window)
        read = earlier.get("runs_on_this_history")
        block["state"] = REACHED if len(window) == read else FEWER_LISTED if isinstance(read, int) and len(window) < read else MORE_LISTED
        for run_id in sorted(window):
            run = by_id[run_id]
            attempt = run.get("run_attempt")
            if not isinstance(attempt, int) or attempt < 2:
                continue
            row: dict[str, Any] = {"run_id": run_id, "head_sha": run.get("head_sha"), "attempt": attempt}
            if run.get("status") != "completed":
                row["how_it_stood"] = UNFINISHED_NOW
            elif run_id in held_before:
                row["how_it_stood"] = HELD_BEFORE
            elif run_id in asked:
                row.update(_verdict(earlier, asked[run_id], times))
            else:
                row["how_it_stood"] = RED_LISTED
            block["listed_under_a_later_attempt"].append(row)
    return found


def _attempt_jobs(fetch: Fetch, run_id: int, number: int) -> list[dict[str, Any]] | None:
    api, repo, _ = _api()
    status, body = fetch(f"{api}/repos/{repo}/actions/runs/{run_id}/attempts/{number}/jobs?per_page=100")
    if status != 200 or not isinstance(body, dict):
        return None
    return [
        {
            "name": job.get("name"),
            "conclusion": job.get("conclusion"),
            "steps": [{"name": step.get("name"), "conclusion": step.get("conclusion")} for step in job.get("steps") or []],
        }
        for job in sorted(body.get("jobs") or [], key=lambda j: str(j.get("name")))
    ]


def _nearest(root: Path, ledger: dict[str, Any], rev: str) -> tuple[dict[str, Any], int] | None:
    """The observation taken at an ancestor of `rev` (or at it) with the fewest commits since,
    and that number; the later reading when two were taken at one commit."""
    best: tuple[dict[str, Any], int] | None = None
    for seen in ledger.get(OBSERVATIONS, []):
        at = str(seen.get("taken_at_commit"))
        if not _SHA.fullmatch(at) or _git(root, "merge-base", "--is-ancestor", at, rev).returncode != 0:
            continue
        count = int(_git(root, "rev-list", "--count", f"{at}..{rev}").stdout.strip() or 0)
        if best is None or (count, str(best[0]["observed_at"])) < (best[1], str(seen["observed_at"])):
            best = (seen, count)
    return best


def observe(root: Path, *, fetch: Fetch | None = None, now: str | None = None, write: bool = True) -> dict[str, Any]:
    """Read GitHub's whole listing of the workflow's runs, add to the ledger every finished run
    that did not conclude `success` on a commit of this history, and append what was read.
    Returns the observation. Raises `LedgerError`, with nothing written, when history cannot be
    read here, the listing could not be read to its end, a finished run of this history is
    listed without an attempt number, or the reading would be dated before an observation the
    ledger holds or before a run it lists. Read-only on GitHub's side. With `write=False` the
    same reading is made and returned and no file is touched."""
    fetch = fetch or _default_fetch
    why_not = history_available(root)
    if why_not:
        raise LedgerError(f"an observation is taken at a commit, and {why_not}")
    ledger = load(root) if (root / LEDGER).is_file() else empty_ledger()
    head = _git(root, "rev-parse", "HEAD").stdout.strip()
    observed_at = now or _utc_now()
    runs, listing = read_listing(fetch)
    if listing["state"] != COMPLETE:
        raise LedgerError(
            f"GitHub's listing of the workflow's runs was {INCOMPLETE} (HTTP {listing['http_status']}, {listing['runs_read']} run(s) read of "
            f"{listing['total_runs']}, {listing['pages_read']} page(s)): nothing is written, since an observation says what it covered. Run it again"
        )
    history = set(_git(root, "rev-list", head).stdout.split())
    ours = [r for r in runs if r.get("head_sha") in history]
    finished = [r for r in ours if r.get("status") == "completed"]
    # Refusals of D215, each before anything is written. An attempt number is what decides
    # whether a run listed as `success` is asked about: a listing that gives none for a finished
    # run cannot be read as "first attempt". A reading dated before one the ledger holds, or
    # before a run it lists, has a clock that cannot order it against the others.
    no_attempt = [int(r["id"]) for r in finished if type(r.get("run_attempt")) is not int or r["run_attempt"] < 1]
    if no_attempt:
        raise LedgerError(
            f"GitHub's listing gives no attempt number for {len(no_attempt)} finished run(s) on this history (first: run {min(no_attempt)}): whether "
            "one of them was run again cannot be said, and nothing is written"
        )
    after = sorted(str(o.get("observed_at")) for o in ledger.get(OBSERVATIONS, []) if str(o.get("observed_at")) > observed_at)
    if after:
        raise LedgerError(f"the ledger holds an observation of {after[-1]}, later than this reading's time {observed_at}: nothing is written. Check the clock")
    newest = max((str(r.get("created_at")) for r in runs if isinstance(r.get("created_at"), str)), default=None)
    if newest is not None and newest > observed_at:
        raise LedgerError(f"GitHub lists a run created {newest}, later than this reading's time {observed_at}: nothing is written. Check the clock")
    held = {int(r["run_id"]) for r in ledger["red_runs"]}
    times: dict[tuple[int, int], dict[str, Any]] = {}
    by_branch: dict[str, dict[str, Any]] = {}
    later_attempts: list[dict[str, Any]] = []
    for run in finished:
        if run.get("conclusion") == "success" and int(run["id"]) not in held:
            if int(run.get("run_attempt") or 1) < 2:
                continue  # green on its only attempt: counted below, not copied
            # Green on a later attempt (D209): the listing shows the latest attempt alone, so each
            # earlier one is asked for. The first that was not `success` is the run's entry; the
            # attempts after it, the green one included, are written beside it by `update`.
            earlier = _earlier_attempts(fetch, run)
            for number, a in enumerate([*earlier, run], start=1):
                if a is not None:
                    times[(int(run["id"]), number)] = {"started_at": a.get("run_started_at"), "ended_at": a.get("updated_at")}
            later_attempts.append(
                {
                    "run_id": int(run["id"]),
                    "head_sha": run.get("head_sha"),
                    "attempt": run.get("run_attempt"),
                    "earlier_attempts": [
                        {"attempt": number, "state": UNREAD if a is None else a.get("conclusion") if a.get("status") == "completed" else a.get("status")}
                        for number, a in enumerate(earlier, start=1)
                    ],
                }
            )
            rows = by_branch.setdefault(str(run.get("head_branch")), {"runs": []})["runs"]
            was_red = False
            for number, attempt in enumerate(earlier, start=1):
                if attempt is None or not (was_red or is_red(attempt)):
                    continue
                rows.append(_as_recorded(attempt, None if was_red else _attempt_jobs(fetch, int(run["id"]), number)))
                was_red = True
            if was_red:
                rows.append(_as_recorded(run, None))
            continue
        jobs = None if int(run["id"]) in held else _jobs_of(fetch, int(run["id"]))
        by_branch.setdefault(str(run.get("head_branch")), {"runs": []})["runs"].append(_as_recorded(run, jobs))
    asked_again = _asked_again(root, ledger, head, observed_at, ours, set(held), later_attempts, times)
    added = update(ledger, {"observed_at": observed_at, "branches": by_branch})
    listed_red = {int(r["id"]) for r in finished if r.get("conclusion") != "success"}
    previous = _nearest(root, ledger, head)
    since: dict[str, Any] = {"previous_observation": None, "runs": []}
    if previous is not None:
        between = set(_git(root, "rev-list", f"{previous[0]['taken_at_commit']}..{head}").stdout.split())
        since = {
            "previous_observation": {"observed_at": previous[0]["observed_at"], "taken_at_commit": previous[0]["taken_at_commit"]},
            "commits": len(between),
            "runs": [
                {
                    "run_id": int(r["id"]),
                    "head_sha": r.get("head_sha"),
                    "branch": r.get("head_branch"),
                    "attempt": r.get("run_attempt"),
                    "state": r.get("conclusion") if r.get("status") == "completed" else r.get("status"),
                }
                for r in ours
                if r.get("head_sha") in between
            ],
        }
    observation = {
        "observed_at": observed_at,
        "taken_at_commit": head,
        "repository": _api()[1],
        "workflow": WORKFLOW,
        "listing": listing,
        "newest_run_created_at": max((str(r.get("created_at")) for r in runs), default=None),
        "runs_on_this_history": len(ours),
        "runs_on_other_commits": len(runs) - len(ours),
        "concluded_success": sum(1 for r in finished if r.get("conclusion") == "success"),
        "concluded_otherwise": sum(1 for r in finished if r.get("conclusion") != "success"),
        "unfinished": [{"run_id": int(r["id"]), "head_sha": r.get("head_sha"), "status": r.get("status")} for r in ours if r.get("status") != "completed"],
        "runs_of_the_commit_itself": [int(r["id"]) for r in ours if r.get("head_sha") == head],
        "red_runs_added": sorted(added),
        "red_runs_already_held": len(listed_red) - len(listed_red & set(added)),
        LATER_ATTEMPTS: later_attempts,
        ATTEMPT_TIMES: [{"run_id": run_id, "attempt": number, **when} for (run_id, number), when in sorted(times.items())],
        ASKED_AGAIN: asked_again,
        "runs_since_previous_observation": since,
    }
    ledger[OBSERVATIONS].append(observation)
    ledger[OBSERVATIONS].sort(key=lambda o: (str(o["observed_at"]), str(o["taken_at_commit"])))
    wrong = observation_errors(ledger)
    if wrong:
        raise LedgerError(f"the reading does not agree with the ledger it would be written into, and nothing is written: {wrong[0]}")
    if write:
        (root / LEDGER).write_text(dump(ledger))
        (root / PAGE).write_text(render(ledger))
    return observation


def observation_errors(ledger: dict[str, Any]) -> list[str]:
    """What an observation says of itself has to agree with the ledger it is in. Offline."""
    errors: list[str] = []
    held = {int(r["run_id"]): r for r in ledger["red_runs"]}
    keys = set()
    for seen in ledger.get(OBSERVATIONS, []):
        where = f"{LEDGER}: the observation of {seen.get('observed_at')}"
        if not _SHA.fullmatch(str(seen.get("taken_at_commit", ""))):
            errors.append(f"{where} names no full commit id")
            continue
        key = (seen.get("observed_at"), seen["taken_at_commit"])
        if key in keys:
            errors.append(f"{where} is listed twice")
        keys.add(key)
        if (seen.get("listing") or {}).get("state") != COMPLETE:
            errors.append(f"{where} is of a listing {INCOMPLETE}: such a reading is not written")
        for run_id in seen.get("red_runs_added") or []:
            run = held.get(int(run_id))
            if run is None:
                errors.append(f"{where} says it added run {run_id}, which the ledger does not hold")
            elif str(run.get("created_at")) > str(seen.get("observed_at")):
                errors.append(f"{where} is dated before run {run_id} was created ({run.get('created_at')}): a reading cannot hold a run that did not exist yet")
        for run in (seen.get("runs_since_previous_observation") or {}).get("runs") or []:
            if run.get("state") not in ("success", *_UNFINISHED) and int(run["run_id"]) not in held:
                errors.append(f"{where} lists run {run['run_id']} as `{run.get('state')}`, and the ledger does not hold it")
        for run in seen.get(LATER_ATTEMPTS) or []:
            for attempt in run.get("earlier_attempts") or []:
                if attempt.get("state") not in ("success", UNREAD, *_UNFINISHED) and int(run["run_id"]) not in held:
                    errors.append(
                        f"{where} says attempt {attempt.get('attempt')} of run {run['run_id']} ended `{attempt.get('state')}` before a later attempt "
                        "went green, and the ledger does not hold the run"
                    )
        errors += _asked_again_errors(ledger, seen, where, held)
    return errors


def _asked_again_errors(ledger: dict[str, Any], seen: dict[str, Any], where: str, held: dict[int, dict[str, Any]]) -> list[str]:
    """What an observation says of the observations before it has to be about observations the
    ledger holds, that read latest attempts only, and has to follow from what both wrote down."""
    if ASKED_AGAIN not in seen:
        return []
    if LATER_ATTEMPTS not in seen:
        return [f"{where} reckons with earlier observations and did not itself ask for earlier attempts"]
    errors: list[str] = []
    earlier = {(o.get("observed_at"), o.get("taken_at_commit")): o for o in ledger.get(OBSERVATIONS, [])}
    owed = {key for key, o in earlier.items() if LATER_ATTEMPTS not in o and str(key[0]) < str(seen.get("observed_at"))}
    asked = {int(r["run_id"]): r for r in seen.get(LATER_ATTEMPTS) or []}
    for block in seen[ASKED_AGAIN]:
        key = (block.get("observed_at"), block.get("taken_at_commit"))
        about = f"{where}, on the observation of {key[0]}"
        if key not in earlier:
            errors.append(f"{about}: the ledger holds no such observation")
            continue
        if key not in owed:
            errors.append(f"{about}: that observation asked for earlier attempts itself, or is not dated before this one")
            continue
        owed.discard(key)
        then = earlier[key]
        read, listed, state = block.get("runs_it_read_on_its_history"), block.get("of_them_listed_now"), block.get("state")
        if read != then.get("runs_on_this_history"):
            errors.append(f"{about}: it is said to have read {read} run(s) on its history, and it wrote {then.get('runs_on_this_history')}")
        expected = NOT_AN_ANCESTOR if listed is None else REACHED if listed == read else FEWER_LISTED if isinstance(read, int) and listed < read else MORE_LISTED
        if state != expected:
            errors.append(f"{about}: {listed} of {read} run(s) listed now does not read as {state!r}")
        for row in block.get("listed_under_a_later_attempt") or []:
            run_id, verdict = int(row["run_id"]), row.get("how_it_stood")
            if verdict not in _VERDICTS:
                errors.append(f"{about}: run {run_id} stands as {verdict!r}, which is not a thing this script writes")
            elif verdict in (HELD_BEFORE, RED_LISTED, *_RED_VERDICTS) and run_id not in held:
                errors.append(f"{about}: run {run_id} is said to be a red run, and the ledger does not hold it")
            elif verdict in (GREEN_THROUGHOUT, ATTEMPT_UNREAD, *_RED_VERDICTS) and run_id not in asked:
                errors.append(f"{about}: run {run_id} stands as {verdict!r}, and this observation did not ask for its earlier attempts")
            elif verdict in (GREEN_THROUGHOUT, ATTEMPT_UNREAD, *_RED_VERDICTS):
                states = [a.get("state") for a in asked[run_id].get("earlier_attempts") or []]
                red = [s for s in states if s not in ("success", UNREAD)]
                fits = (
                    (verdict == GREEN_THROUGHOUT and not red and UNREAD not in states)
                    or (verdict == ATTEMPT_UNREAD and not red and UNREAD in states)
                    or (verdict in _RED_VERDICTS and bool(red))
                )
                if not fits:
                    errors.append(f"{about}: run {run_id} stands as {verdict!r}, and its attempts are written as {states}")
                ended = row.get("ended_at")
                dated = RED_UNDATED if not isinstance(ended, str) else RED_AFTER if ended > str(key[0]) else RED_BEFORE
                if verdict in _RED_VERDICTS and verdict != dated:
                    errors.append(f"{about}: run {run_id}'s attempt ended {ended}, which against {key[0]} does not read as {verdict!r}")
    errors += [f"{where} says nothing of the observation of {key[0]}, which read latest attempts only and is dated before it" for key in sorted(owed, key=str)]
    return errors


def _beyond_the_record(root: Path, base: str, rev: str) -> list[str]:
    """Why the commits after `base` are more than a record of runs. Empty when each of them
    changes only the files in `RECORD_ONLY`, none is a merge, and the handoff and the stamp
    differ in their generated parts alone (`scripts/ci_record_close.py`'s rule)."""
    reasons: list[str] = []
    merges = int(_git(root, "rev-list", "--merges", "--count", f"{base}..{rev}").stdout.strip() or 0)
    if merges:
        reasons.append(f"{merges} merge commit(s)")
    for commit in _git(root, "rev-list", "--reverse", "--no-merges", f"{base}..{rev}").stdout.split():
        names = [n for n in _git(root, "show", "--format=", "--name-only", commit).stdout.splitlines() if n and n not in RECORD_ONLY]
        if names:
            subject = _git(root, "log", "-1", "--format=%s", commit).stdout.strip()
            reasons.append(f"{commit[:12]} (\"{subject[:60]}\") changes {names[0]}" + (f" and {len(names) - 1} other file(s)" if len(names) > 1 else ""))
    if not reasons:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import ci_record_close

        reasons += [
            r
            for r in ci_record_close.tree_delta_reasons(root, base, rev)
            if not r.startswith((f"`{LEDGER}`", f"`{PAGE}`", *(f"`{path}`" for path in CLOSE_ARTIFACT_OUTPUTS)))
        ]
    return reasons


def _record_bridge(root: Path, snapshot: dict[str, Any] | None, at: str, rev: str, held: frozenset[int] = frozenset()) -> tuple[str | None, str]:
    """(what the run record adds between the observation's commit `at` and `rev`, or None; why not).

    The run record is a second, narrower witness: it lists runs of the one branch it was taken
    for. It bridges the commits after an observation when it names a head H after `at`, nothing
    after H changes more than the record of runs, every run it lists for the branch on a commit
    after `at` had finished, and its table reaches back to a commit the observation covered (or
    lists every run the branch has), so that no run of the branch lies between the two unseen.
    The record gives a run under one attempt and asks for no earlier one, so a run it lists as
    `success` under a second or later attempt, and that the ledger (`held`) does not hold, is a
    run whose first ending nobody read: the record does not bridge it (D209)."""
    if not snapshot:
        return None, "there is no run record"
    containing = (snapshot.get("remote_heads") or {}).get("contained_in") or {}
    branch, head = containing.get("branch"), str(containing.get("head_sha"))
    if not branch or not _SHA.fullmatch(head):
        return None, "the run record names no branch head"
    if _git(root, "merge-base", "--is-ancestor", at, head).returncode != 0 or _git(root, "merge-base", "--is-ancestor", head, rev).returncode != 0:
        return None, f"the run record's head {head[:12]} does not lie between the observation's commit and this one"
    after = _beyond_the_record(root, head, rev) if head != _git(root, "rev-parse", rev).stdout.strip() else []
    if after:
        return None, f"the commits after the run record's head {head[:12]} are more than a record of runs ({after[0]})"
    table = (snapshot.get("branches") or {}).get(branch) or {}
    rows = table.get("runs") or []
    span = set(_git(root, "rev-list", f"{at}..{head}").stdout.split())
    unfinished = [r for r in rows if r.get("head_sha") in span and r.get("status") != "completed"]
    if unfinished:
        return None, f"the run record lists run {unfinished[0].get('id')} of `{branch}` as unfinished"
    rerun = [r for r in rows if r.get("head_sha") in span and r.get("conclusion") == "success" and int(r.get("attempt") or 1) > 1 and int(r["id"]) not in held]
    if rerun:
        return None, (
            f"the run record lists run {rerun[0].get('id')} of `{branch}` as `success` under attempt {rerun[0].get('attempt')}, "
            "and how its earlier attempts ended is in no reading"
        )
    if not any(r.get("head_sha") == head for r in rows):
        return None, f"the run record lists no run of its own head {head[:12]} under `{branch}`"
    whole = isinstance(table.get("total_runs"), int) and table["total_runs"] <= len(rows)
    if not whole and not any(r.get("head_sha") not in span for r in rows):
        return None, f"the run record's {len(rows)} rows for `{branch}` do not reach back to a commit the observation covered: a run of the branch may lie between them unseen"
    return (
        f"RUN RECORD, ONE BRANCH: the commits from {at[:12]} to {head[:12]} are more than a record of runs, and the run record observed {snapshot.get('observed_at')} "
        f"lists the runs of `{branch}` on them without a gap ({sum(1 for r in rows if r.get('head_sha') in span)} run(s)). "
        "A run of one of those commits on another branch is in no observation until the next one"
    ), ""


def completeness(root: Path, ledger: dict[str, Any], rev: str = "HEAD", snapshot: dict[str, Any] | None = None) -> tuple[list[str], list[str]]:
    """(why the ledger cannot be said to reach `rev`, what it can be said to reach). Offline.

    Never says that `rev`'s own run is known: the observation it rests on was taken before
    `rev` existed, or at it and is then not committed in it."""
    nearest = _nearest(root, ledger, rev)
    if nearest is None:
        return [
            f"no observation in {LEDGER} was taken at this commit or an ancestor of it: which runs GitHub had for this history was never read as a whole. "
            "Run `make ci-red-history-observe`"
        ], []
    seen, count = nearest
    at = str(seen["taken_at_commit"])
    gaps: list[str] = []
    reach = [
        f"HORIZON: the observation of {seen['observed_at']}, taken at {at[:12]}, read {seen['listing']['runs_read']} run(s) of the workflow, "
        f"{seen['runs_on_this_history']} of them on commits of that history; every one that had finished without `success` is in the ledger"
    ]
    if LATER_ATTEMPTS not in seen:
        reach.append(f"LATEST ATTEMPT ONLY: {LATEST_ATTEMPT_ONLY}")
        # D215: D209 printed this and passed. A reading that never asked cannot be the one a
        # strict check rests on, any more than one with an attempt it could not read.
        gaps.append(
            f"the observation of {seen['observed_at']} read the latest attempt of each run alone: a run of this history that failed and was run again "
            "to `success` before it is in no reading. Run `make ci-red-history-observe`, which asks for every earlier attempt"
        )
    reach += earlier_readings(ledger, seen)
    for run in seen.get(LATER_ATTEMPTS) or []:
        unread = [str(a.get("attempt")) for a in run.get("earlier_attempts") or [] if a.get("state") == UNREAD]
        if unread:
            gaps.append(
                f"run {run['run_id']} on {str(run['head_sha'])[:12]} is listed as `success` under attempt {run.get('attempt')}, and attempt(s) "
                f"{', '.join(unread)} could not be read when the observation of {seen['observed_at']} was taken: whether the run was red first "
                "is in no observation. Run `make ci-red-history-observe` again"
            )
    for run in seen.get("unfinished") or []:
        gaps.append(
            f"run {run['run_id']} on {str(run['head_sha'])[:12]} was `{run['status']}` when the observation of {seen['observed_at']} was taken: "
            "how it ended is in no observation. Run `make ci-red-history-observe` once it has finished"
        )
    if count == 0:
        reach.append("the observation was taken at this commit and is not committed in it: commit the ledger and its page")
        return gaps, reach
    beyond = _beyond_the_record(root, at, rev)
    bridge, why_no_bridge = _record_bridge(root, snapshot, at, rev, frozenset(int(r["run_id"]) for r in ledger["red_runs"])) if beyond else (None, "")
    if bridge:
        reach.append(bridge)
        reach.append(
            f"UNOBSERVED TAIL: the commits after the run record's head, each changing only the record of runs. {NO_COMMIT_RECORDS_ITS_OWN_RUN[2:-2]} "
            "A run of a tail commit, once pushed, is in no committed file until the next observation lists it"
        )
    elif beyond:
        gaps.append(
            f"{count} commit(s) after the observation's commit {at[:12]} are more than a record of runs ({'; '.join(beyond[:3])}"
            f"{'; ...' if len(beyond) > 3 else ''}): a run of any of them, and any run created after {seen['observed_at']}, is in no observation, "
            f"and the run record does not bridge them ({why_no_bridge}). "
            "Run `make ci-red-history-observe` and commit the ledger before the push that is meant to be the last"
        )
    else:
        reach.append(
            f"UNOBSERVED TAIL: {count} commit(s) after {at[:12]}, each changing only the record of runs. {NO_COMMIT_RECORDS_ITS_OWN_RUN[2:-2]} "
            "A run of a tail commit, once pushed, is in no committed file until the next observation lists it"
        )
    return gaps, reach


def reckonings(ledger: dict[str, Any]) -> dict[tuple[str, str], list[tuple[dict[str, Any], dict[str, Any]]]]:
    """For each observation that read latest attempts only, every (later observation, what it
    wrote of it), oldest first."""
    found: dict[tuple[str, str], list[tuple[dict[str, Any], dict[str, Any]]]] = {
        (str(o["observed_at"]), str(o["taken_at_commit"])): [] for o in ledger.get(OBSERVATIONS, []) if LATER_ATTEMPTS not in o
    }
    for later in sorted(ledger.get(OBSERVATIONS, []), key=lambda o: str(o["observed_at"])):
        for block in later.get(ASKED_AGAIN) or []:
            key = (str(block.get("observed_at")), str(block.get("taken_at_commit")))
            if key in found:
                found[key].append((later, block))
    return found


def corrections(ledger: dict[str, Any]) -> list[str]:
    """One sentence per run that a later observation found had ended without `success` before an
    observation that read latest attempts only, and that the ledger that observation wrote did
    not hold. Each is a place where that observation's page said less than had happened."""
    found: list[str] = []
    for (observed_at, _), written in reckonings(ledger).items():
        said: set[int] = set()
        for later, block in written:
            for row in block.get("listed_under_a_later_attempt") or []:
                if row.get("how_it_stood") == RED_BEFORE and int(row["run_id"]) not in said:
                    said.add(int(row["run_id"]))
                    found.append(
                        f"run {row['run_id']} on {str(row['head_sha'])[:12]}: attempt {row['first_attempt_without_success']} had ended without `success` at "
                        f"{row['ended_at']}, before the observation of {observed_at}, and the ledger that observation wrote did not hold the run "
                        f"(found by the observation of {later['observed_at']})"
                    )
    return found


def earlier_readings(ledger: dict[str, Any], seen: dict[str, Any]) -> list[str]:
    """What can be said, at the horizon `seen`, of the observations before it that read latest
    attempts only. Notes, not findings: a run GitHub no longer lists cannot be asked about by
    any later reading, so none of this can be made to pass by running something."""
    notes: list[str] = []
    for (observed_at, _), usable in reckonings(ledger).items():
        if observed_at > str(seen["observed_at"]):
            continue
        if not usable:
            notes.append(f"NOT ASKED AGAIN: the observation of {observed_at} read latest attempts only, and {NOT_ASKED_AGAIN}")
            continue
        later, block = usable[-1]
        rows = block.get("listed_under_a_later_attempt") or []
        if block.get("state") == REACHED:
            notes.append(
                f"ASKED AGAIN: the observation of {later['observed_at']} found every one of the {block['runs_it_read_on_its_history']} run(s) the observation of "
                f"{observed_at} read on its history still listed, {len(rows)} of them under a second or later attempt"
            )
        else:
            notes.append(
                f"ASKED AGAIN, NOT REACHED: the observation of {later['observed_at']} could not reach every run the observation of {observed_at} read "
                f"({block.get('of_them_listed_now')} listed now of {block.get('runs_it_read_on_its_history')}): {block.get('state')}"
            )
    notes += [f"RED BEFORE AN EARLIER READING: {line}" for line in corrections(ledger)]
    return notes


# --- the page ------------------------------------------------------------------------------


def _jobs_cell(run: dict[str, Any]) -> str:
    if run.get("jobs") is None:
        return "jobs not read"
    parts = []
    for job in run["jobs"]:
        if job.get("conclusion") == "success":
            continue
        steps = "; ".join(job["failed_steps"])
        parts.append(f"`{job['name']}`: `{job.get('conclusion')}`" + (f" at {steps}" if steps else ""))
    return "<br>".join(parts).replace("|", "\\|") if parts else "none"


def render(ledger: dict[str, Any]) -> str:
    runs, commits = _sorted_runs(ledger["red_runs"]), ledger["gate_red_commits"]
    observations = ledger.get(OBSERVATIONS, [])
    branches: dict[str, list[dict[str, Any]]] = {}
    for run in runs:
        branches.setdefault(run["branch"], []).append(run)
    lines = [
        "# Runs and commits that were not green",
        "",
        "<!-- GENERATED by scripts/ci_red_history.py from docs/CI-RED-HISTORY.json. Do not edit:",
        "     `make check-ci-red-history` fails if this file is not the rendering of that one. -->",
        "",
        NOT_LINEAR_GREEN,
        f"This page keeps {len(runs)} hosted run(s) of `{WORKFLOW}`, on {len(branches)} branch(es), that finished with a conclusion other than",
        f"`success`, and {len(commits)} commit(s) that a decision entry says were made while a gate refused them. Each run",
        "ran on a commit that was pushed; a checkout of an intermediate commit, a bisect or a reading of the",
        "Actions tab can land on any of them. `docs/CI-RUNS.md` is the dated record of what GitHub ran; this",
        "page is what stays when that record is retaken and stops listing a run.",
        "",
        NOT_A_SEARCH,
        "A run is here because a committed run record listed it (`make ci-red-history` copies those from",
        "`docs/CI-RUNS.json`) or because an observation listed at the foot of this page read it from GitHub's",
        "listing of the workflow's runs (`make ci-red-history-observe`). A red run that neither saw is not here:",
        "one GitHub no longer listed, one created after the last observation, one on a commit that was not in",
        "the history the observation was taken at. A commit that was never the pushed head of a branch has no",
        "hosted run, and of those only the commits a decision entry names are listed. No commit between two",
        "pushed heads was tested for this page unless it is listed below.",
        "GitHub lists a run once, under its latest attempt. A run that failed and was run again to `success`",
        "is listed as `success`: an observation that names what it asked about earlier attempts (below) asked",
        "for each of them, and an observation that names nothing read the latest attempt alone.",
        "",
        NO_COMMIT_RECORDS_ITS_OWN_RUN,
        "A run exists only after its commit is pushed, so the ledger inside a commit never holds that commit's",
        "own run. `make check-ci-red-history STRICT=1` says where the ledger's knowledge ends: the newest",
        "observation taken at an ancestor of the commit checked, and the commits after it. It passes when those",
        "commits change only the record of runs, and names them as an unobserved tail; it fails when they",
        "change anything else, since nobody has then looked for their runs.",
        "",
        NOTHING_REMOVED,
        "`make check-ci-red-history` fails when a run or a commit that any committed version of the ledger held",
        "is missing or changed, when a quoted disclosure is not in the decision entry it is quoted from, and",
        "when this page is not the rendering of the ledger.",
        "",
        "## Hosted runs that did not conclude `success`",
        "",
    ]
    if not runs:
        lines += ["None is recorded.", ""]
    for branch, held in branches.items():
        lines += [
            f"### `{branch}`",
            "",
            f"{len(held)} run(s). Newest first.",
            "",
            "| Run | Commit | Event | Attempt | Conclusion | Jobs that did not succeed, and the steps that failed | Created | Copied from the record observed |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for run in held:
            others = "".join(f"; attempt {o['attempt']}: `{o['conclusion']}`" for o in run.get("other_attempts", []))
            lines.append(
                f"| [{run['run_id']}]({run['url']}) | `{run['head_sha'][:12]}` | `{run['event']}` | {run['attempt']} | `{run['conclusion']}`{others} | "
                f"{_jobs_cell(run)} | {run['created_at']} | {run['recorded_from_observation_of']} |"
            )
        lines.append("")
    lines += ["## Commits made while a gate refused them", ""]
    if not commits:
        lines += ["None is recorded.", ""]
    for entry in commits:
        lines += [
            f"### `{entry['commit'][:12]}`",
            "",
            f"- Commit: `{entry['commit']}`, \"{entry['subject']}\".",
            f"- Gate: {entry['gate']} (`{entry['command']}`).",
            f"- Fixed by: `{entry['fixed_by'][:12]}`, a later commit of the same history. No commit between the two, if there is one, was run for this page.",
            f"- Disclosed in `{DECISIONS}` {entry['decision']}, in these words:",
            "",
            f"  > {entry['disclosure']}",
            "",
        ]
        reproduction = entry.get("reproduction")
        if reproduction is None:
            lines += [f"- {NOT_RERUN}", ""]
            continue
        lines += [
            f"- Rerun {reproduction['utc']} by `scripts/ci_red_history.py --reproduce`, in {reproduction['where']}:",
            "",
        ]
        for key, commit in (("at_commit", entry["commit"]), ("at_fixed_by", entry["fixed_by"])):
            lines += [f"  At `{commit[:12]}`, exit code {reproduction[key]['exit_code']}; the last lines printed:", "", "  ```"]
            lines += [f"  {line}" for line in reproduction[key]["last_lines"]]
            lines += ["  ```", ""]
    lines += ["## Observations of GitHub's listing", ""]
    if not observations:
        lines += ["None is recorded: every run above was copied from a committed run record.", ""]
    else:
        lines += [
            "Each row is one reading of every run of the workflow GitHub listed, taken at a commit of this history.",
            "\"On this history\" counts the runs whose commit is that commit or an ancestor of it. The runs counted",
            "under `success` are not listed anywhere on this page.",
            "",
            "| Observed | Taken at | Runs GitHub listed | On this history | `success` | Not `success` | Unfinished then | Red runs added to the ledger | Already held |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for seen in observations:
            unfinished = ", ".join(f"{u['run_id']} on `{str(u['head_sha'])[:12]}` (`{u['status']}`)" for u in seen["unfinished"]) or "none"
            lines.append(
                f"| {seen['observed_at']} | `{seen['taken_at_commit'][:12]}` | {seen['listing']['runs_read']} of {seen['listing']['total_runs']} | "
                f"{seen['runs_on_this_history']} | {seen['concluded_success']} | {seen['concluded_otherwise']} | {unfinished} | "
                f"{len(seen['red_runs_added'])} | {seen['red_runs_already_held']} |"
            )
        lines.append("")
        for seen in observations:
            if LATER_ATTEMPTS not in seen:
                continue
            asked = seen[LATER_ATTEMPTS]
            lines += [f"### Earlier attempts the observation of {seen['observed_at']} asked for", ""]
            if not asked:
                lines += ["No finished run on this history was listed as `success` under a second or later attempt, outside the runs the ledger already held.", ""]
                continue
            lines += ["| Run | Commit | Listed as `success` under attempt | How each earlier attempt ended |", "|---|---|---|---|"]
            lines += [
                f"| {r['run_id']} | `{str(r['head_sha'])[:12]}` | {r['attempt']} | "
                + "; ".join(f"attempt {a['attempt']}: `{a['state']}`" for a in r["earlier_attempts"])
                + " |"
                for r in asked
            ]
            lines.append("")
        legacy = reckonings(ledger)
        if legacy:
            lines += [
                "### Observations that read the latest attempt alone, and what a later one found",
                "",
                "An observation is never rewritten. One that asks for earlier attempts also writes, for each observation",
                "before it that did not, how many of the runs that one read on its history are listed now, and how each of",
                "them listed under a second or later attempt stood when that one was taken. Where every run is still listed,",
                "the later reading has asked what the earlier could not. Where fewer are listed, a run it read is gone from",
                "GitHub's listing, and whether it was red and run again can no longer be asked by anyone.",
                "",
                "| Observation that read latest attempts only | Asked again by the observation of | Runs it read on its history | Of them listed now | Under a second or later attempt | State |",
                "|---|---|---|---|---|---|",
            ]
            for (observed_at, _), written in legacy.items():
                if not written:
                    lines.append(f"| {observed_at} | none | | | | {NOT_ASKED_AGAIN} |")
                for later, block in written:
                    listed = "not counted" if block.get("of_them_listed_now") is None else block["of_them_listed_now"]
                    lines.append(
                        f"| {observed_at} | {later['observed_at']} | {block.get('runs_it_read_on_its_history')} | {listed} | "
                        f"{len(block.get('listed_under_a_later_attempt') or [])} | {block.get('state')} |"
                    )
            lines.append("")
            rows = [
                (observed_at, later, row)
                for (observed_at, _), written in legacy.items()
                for later, block in written
                for row in block.get("listed_under_a_later_attempt") or []
            ]
            if rows:
                lines += [
                    "| Run | Commit | Listed under attempt | Against the observation of | As the observation of | How it stood |",
                    "|---|---|---|---|---|---|",
                ]
                lines += [
                    f"| {row['run_id']} | `{str(row['head_sha'])[:12]}` | {row['attempt']} | {observed_at} | {later['observed_at']} | {row['how_it_stood']}"
                    + (f" (attempt {row['first_attempt_without_success']}, ended {row['ended_at']}; the next started {row['next_attempt_started_at']})" if "first_attempt_without_success" in row else "")
                    + (f"; {row['that_reading_listed_it']}" if "that_reading_listed_it" in row else "")
                    + " |"
                    for observed_at, later, row in rows
                ]
                lines.append("")
            found = corrections(ledger)
            if found:
                lines += [
                    "**Corrections.** Each line is a run that had ended without `success` before an observation above was taken and that",
                    "the ledger that observation wrote did not hold. The committed pages rendered between that observation and the one",
                    "that found the run said less than had happened, and they are not rewritten:",
                    "",
                    *[f"- {line}." for line in found],
                    "",
                ]
            elif any(written for written in legacy.values()):
                lines += ["No run is recorded as having ended without `success` before one of these observations while the ledger it wrote did not hold it.", ""]
        for seen in observations:
            since = seen["runs_since_previous_observation"]
            if since.get("previous_observation") is None:
                continue
            before = since["previous_observation"]
            lines += [
                f"### What the observation of {seen['observed_at']} found after `{str(before['taken_at_commit'])[:12]}`",
                "",
                f"{since['commits']} commit(s) lie between the commit the observation of {before['observed_at']} was taken at and",
                f"`{seen['taken_at_commit'][:12]}`. None of their runs could be in the ledger those commits carried. GitHub listed",
                f"{len(since['runs'])} run(s) on them:",
                "",
            ]
            if since["runs"]:
                lines += ["| Run | Commit | Branch | Attempt | How it stood |", "|---|---|---|---|---|"]
                lines += [f"| {r['run_id']} | `{str(r['head_sha'])[:12]}` | `{r['branch']}` | {r['attempt']} | `{r['state']}` |" for r in since["runs"]]
                lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


# --- the gate ------------------------------------------------------------------------------


def check(root: Path, *, strict: bool = False) -> tuple[list[str], list[str]]:
    """(errors, notes)."""
    try:
        ledger = load(root)
    except (LedgerError, ValueError) as exc:
        return [str(exc)], []
    errors: list[str] = []
    notes: list[str] = []
    ids = [r.get("run_id") for r in ledger["red_runs"]]
    if len(ids) != len(set(ids)):
        errors.append(f"{LEDGER}: a run is listed twice")
    for run in ledger["red_runs"]:
        if run.get("conclusion") == "success":
            errors.append(f"{LEDGER}: run {run.get('run_id')} concluded `success` and is not a red run")
        if not _SHA.fullmatch(str(run.get("head_sha", ""))):
            errors.append(f"{LEDGER}: run {run.get('run_id')} names no full commit id")
    errors += observation_errors(ledger)
    if errors:
        return errors, notes
    page = root / PAGE
    try:
        expected = render(ledger)
    except (KeyError, TypeError) as exc:
        return [f"{LEDGER} cannot be rendered: {exc!r}"], notes
    if not page.is_file() or page.read_text() != expected:
        errors.append(f"{PAGE} is not the rendering of {LEDGER}: run `python3 scripts/ci_red_history.py --render`")
    errors += [f"{PAGE}: the rendering lacks the sentence {sentence!r}" for sentence in REQUIRED_SENTENCES if sentence not in expected]
    snapshot_path = root / SNAPSHOT
    snapshot: dict[str, Any] | None = None
    if snapshot_path.is_file():
        snapshot = json.loads(snapshot_path.read_text())
        assert snapshot is not None
        contradictions, missing = snapshot_errors(ledger, snapshot)
        errors += contradictions
        if missing and strict:
            errors += [f"{SNAPSHOT} lists a red run the ledger does not hold: {m}. Run `make ci-red-history`" for m in missing]
        elif missing:
            notes.append(f"NOT CURRENT: {len(missing)} red run(s) of {SNAPSHOT} are not in the ledger yet ({'; '.join(missing)}). Run `make ci-red-history`")
    else:
        notes.append(f"{SNAPSHOT} is absent: the ledger was compared with no run record")
    why_not = history_available(root)
    head = None if why_not else _git(root, "rev-parse", "HEAD").stdout.strip()
    errors += gate_red_errors(root, ledger, head=head)
    if head is None:
        notes.append(f"NOT compared with earlier versions of the ledger, and no commit looked up: {why_not}")
    else:
        lost, versions = append_only_errors(root, ledger, head)
        errors += lost
        notes.append(f"{versions} committed version(s) of the ledger read: none held an entry the ledger lacks" if not lost else f"{versions} committed version(s) read")
    if head is None:
        if strict:
            errors.append(f"how far the ledger reaches cannot be said: {why_not}")
    else:
        gaps, reach = completeness(root, ledger, head, snapshot)
        notes += reach
        if strict:
            errors += gaps
        else:
            notes += [f"NOT COMPLETE: {gap}" for gap in gaps]
    notes.append(
        f"{len(ledger['red_runs'])} red run(s) on {len({r['branch'] for r in ledger['red_runs']})} branch(es) and "
        f"{len(ledger['gate_red_commits'])} gate-red commit(s) are kept, and {PAGE} says so"
    )
    return errors, notes


def _when(text: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


def chronology(root: Path, ledger: dict[str, Any], branch: str, rev: str = "HEAD") -> dict[str, Any]:
    """The runs the ledger holds for `branch`, oldest first, each against the head before it, and
    what the observations' lists of runs since their predecessors say of the branch. Offline;
    reads the ledger given and the history, writes nothing. Every held run is one that did not
    conclude `success` under the attempt it is entered under: a green run is seen here only where
    an observation listed it among the runs on the commits after its predecessor's."""
    why_not = history_available(root)
    if why_not:
        raise LedgerError(f"a chronology places runs on commits, and {why_not}")
    held = sorted((r for r in ledger["red_runs"] if r["branch"] == branch), key=lambda r: (str(r["created_at"]), int(r["run_id"])))
    if not held:
        raise LedgerError(f"{LEDGER} holds no run of `{branch}`. Absence from the ledger is not evidence that a branch was green")
    rows: list[dict[str, Any]] = []
    for run in held:
        sha = str(run["head_sha"])
        shown = _git(root, "show", "-s", "--format=%cI%x00%s", sha)
        known = shown.returncode == 0
        date, _, subject = shown.stdout.strip().partition("\x00") if known else ("", "", "")
        committed = _when(date)
        row: dict[str, Any] = {
            "run_id": int(run["run_id"]),
            "attempt": run.get("attempt"),
            "conclusion": run.get("conclusion"),
            "other_attempts": [{"attempt": o["attempt"], "conclusion": o["conclusion"]} for o in run.get("other_attempts", [])],
            "created_at": run.get("created_at"),
            "head_sha": sha,
            "commit_in_this_clone": known,
            "committed_at": committed.strftime("%Y-%m-%dT%H:%M:%SZ") if committed else None,
            "subject": subject,
            "jobs": _jobs_cell(run).replace("<br>", "; "),
            "in_the_history_of_the_commit_read": known and _git(root, "merge-base", "--is-ancestor", sha, rev).returncode == 0,
            "previous": None,
        }
        if rows:
            before = rows[-1]
            both = known and before["commit_in_this_clone"]
            created_before = _when(before["created_at"])
            row["previous"] = {
                "run_id": before["run_id"],
                "head_sha": before["head_sha"],
                "same_commit": before["head_sha"] == sha,
                "is_ancestor": both and _git(root, "merge-base", "--is-ancestor", before["head_sha"], sha).returncode == 0,
                "commits_between": int(_git(root, "rev-list", "--count", f"{before['head_sha']}..{sha}").stdout.strip() or 0) if both else None,
                "seconds_from_its_run_created_to_this_commit": int((committed - created_before).total_seconds()) if committed and created_before else None,
            }
        rows.append(row)
    listed: list[dict[str, Any]] = []
    for seen in ledger.get(OBSERVATIONS, []):
        runs = [r for r in (seen.get("runs_since_previous_observation") or {}).get("runs", []) if r.get("branch") == branch]
        if runs:
            listed.append(
                {
                    "observed_at": seen["observed_at"],
                    "taken_at_commit": seen["taken_at_commit"],
                    "asked_earlier_attempts": LATER_ATTEMPTS in seen,
                    "success": sorted(int(r["run_id"]) for r in runs if r.get("state") == "success"),
                    "not_success": sorted(int(r["run_id"]) for r in runs if r.get("state") != "success"),
                }
            )
    out_of_order = [
        row["run_id"] for row in rows if row["previous"] and not row["previous"]["same_commit"] and row["previous"]["is_ancestor"] is not True
    ]
    return {
        "branch": branch,
        "runs": rows,
        "listed_since_a_previous_observation": listed,
        "green_runs_listed": sorted(run for seen in listed for run in seen["success"]),
        "green_on_another_attempt": [row["run_id"] for row in rows if any(o["conclusion"] == "success" for o in row["other_attempts"])],
        "runs_whose_head_does_not_descend_from_the_head_before": out_of_order,
    }


def chronology_text(found: dict[str, Any]) -> str:
    branch, rows = found["branch"], found["runs"]
    lines = [
        f"ci-red-history: `{branch}`: {len(rows)} run(s) held, oldest first by the time GitHub created them. Each finished without `success`",
        "  under the attempt it is entered under; a run that was green on its only attempt is not held.",
    ]
    for number, row in enumerate(rows, start=1):
        others = "".join(f"; attempt {o['attempt']} `{o['conclusion']}`" for o in row["other_attempts"])
        lines.append(f"  {number}. run {row['run_id']}, attempt {row['attempt']} `{row['conclusion']}`{others}, created {row['created_at']}")
        if not row["commit_in_this_clone"]:
            lines.append(f"     on {row['head_sha'][:12]}, which this clone does not hold")
        else:
            where = "" if row["in_the_history_of_the_commit_read"] else "; NOT in the history of the commit read"
            lines.append(f"     on {row['head_sha'][:12]}, committed {row['committed_at']} (\"{row['subject'][:60]}\"){where}")
        lines.append(f"     {row['jobs']}")
        before = row["previous"]
        if before is None:
            lines.append("     the oldest run of the branch the ledger holds")
        elif before["same_commit"]:
            lines.append(f"     the same commit as run {before['run_id']}: a second run of one head")
        elif before["is_ancestor"]:
            waited = before["seconds_from_its_run_created_to_this_commit"]
            said = "" if waited is None else f"; committed {waited} s after run {before['run_id']} was created" if waited >= 0 else f"; committed {-waited} s BEFORE run {before['run_id']} was created"
            lines.append(f"     {before['commits_between']} commit(s) after {before['head_sha'][:12]}, which is its ancestor{said}")
        else:
            lines.append(f"     NOT A DESCENDANT of {before['head_sha'][:12]}, the head of run {before['run_id']}: the branch was moved, or the two were created out of order")
    for seen in found["listed_since_a_previous_observation"]:
        asked = "asked how earlier attempts ended" if seen["asked_earlier_attempts"] else "read latest attempts only"
        lines.append(
            f"  the observation of {seen['observed_at']} at {str(seen['taken_at_commit'])[:12]} ({asked}) lists, on the commits after its predecessor's, "
            f"{len(seen['success'])} `success` run(s) of the branch and {len(seen['not_success'])} other(s)"
        )
    if found["green_on_another_attempt"]:
        again = ", ".join(str(r) for r in found["green_on_another_attempt"])
        lines.append(f"  GREEN ON ANOTHER ATTEMPT: {again}. The run was run again; the attempt it is entered under stays as it ended")
    if found["green_runs_listed"]:
        lines.append(f"  GREEN RUN LISTED: {', '.join(str(r) for r in found['green_runs_listed'])}. A green run does not make the runs above green")
    elif not found["green_on_another_attempt"]:
        lines.append("  NO GREEN RUN: no observation lists a `success` run of this branch among the runs after its predecessor's. A run on an older")
        lines.append("  commit, or one created or run again after the newest observation, is not something this can speak for.")
    lines.append("  The ledger holds when a run was created, not when it ended: whether a push waited for the run before it is not known here.")
    return "\n".join(lines)


def plan(root: Path) -> str:
    """Offline: where the ledger stands at HEAD and the next command, in the order that keeps a
    closed head closed."""
    errors, notes = check(root, strict=True)
    lines = [f"  {note}" for note in notes if note.startswith(("HORIZON", "RUN RECORD", "UNOBSERVED TAIL", "the observation was taken"))]
    if not errors:
        return "\n".join(
            ["ci-red-history: the ledger reaches this commit as far as a commit can know.", *lines, "  next: nothing here. `make ci-record-close` on a pushed green head does not change the ledger."]
        )
    return "\n".join(
        [
            "ci-red-history: the ledger cannot be said to reach this commit:",
            *[f"  - {error}" for error in errors],
            *lines,
            "  next, in this order: wait for the pushed head's run to finish; `make ci-red-history-observe`; commit the ledger and its page alone;",
            "  push; when that head is green, `make ci-record-close`; then `make check-ci-red-history STRICT=1`.",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--update", action="store_true", help=f"add the red runs of {SNAPSHOT} to the ledger and rewrite the page")
    mode.add_argument("--render", action="store_true", help="rewrite the page from the ledger")
    mode.add_argument("--check", action="store_true", help="offline gate")
    mode.add_argument("--reproduce", metavar="COMMIT", help="rerun a listed gate-red commit's gate at the commit and at its fix, in scratch worktrees")
    mode.add_argument("--observe", action="store_true", help="NETWORK, read-only: read every run GitHub lists and add the red ones on this history to the ledger")
    mode.add_argument("--plan", action="store_true", help="offline: how far the ledger can be known to reach at HEAD, and what to run next")
    mode.add_argument("--chronology", metavar="BRANCH", help="offline, writes nothing: the runs the ledger holds for BRANCH, oldest first, each against the head before it")
    parser.add_argument("--dry-run", action="store_true", help="with --observe: make the reading and print it; write neither the ledger nor the page")
    parser.add_argument("--out", type=Path, help="with --observe --dry-run: write the reading to this file and print the summary")
    parser.add_argument("--strict", action="store_true", help=f"with --check: fail when {SNAPSHOT} lists a red run the ledger lacks, or the ledger cannot be said to reach this commit")
    parser.add_argument("--root", type=Path, default=_ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    root: Path = args.root
    if (args.dry_run or args.out) and not (args.observe and args.dry_run):
        parser.error("--dry-run goes with --observe, and --out with --observe --dry-run")
    try:
        if args.check:
            errors, notes = check(root, strict=args.strict)
            for note in notes:
                print(f"check-ci-red-history: {note}")
            for error in errors:
                print(f"check-ci-red-history: {error}", file=sys.stderr)
            if errors:
                print(f"check-ci-red-history: REFUSING, {len(errors)} finding(s).", file=sys.stderr)
            return 1 if errors else 0
        if args.reproduce:
            result = reproduce(root, args.reproduce)
            print(f"ci-red-history: at the commit, exit code {result['at_commit']['exit_code']}; at its fix, {result['at_fixed_by']['exit_code']}")
            return 0
        if args.observe:
            seen = observe(root, write=not args.dry_run)
            if args.dry_run and args.out is None:
                print(json.dumps(seen, indent=2, sort_keys=True))
                return 0
            if args.out is not None:
                args.out.write_text(json.dumps({"dry_run": DRY_RUN, **seen}, indent=2, sort_keys=True) + "\n")
            print(
                f"ci-red-history: {seen['listing']['runs_read']} run(s) read, {seen['runs_on_this_history']} on this history; "
                f"{len(seen['red_runs_added'])} red run(s) added, {seen['red_runs_already_held']} already held, {len(seen['unfinished'])} unfinished"
            )
            for run in seen["unfinished"]:
                print(f"ci-red-history: run {run['run_id']} on {str(run['head_sha'])[:12]} is `{run['status']}`: observe again once it has finished")
            for block in seen[ASKED_AGAIN]:
                print(
                    f"ci-red-history: the observation of {block['observed_at']} read latest attempts only: {block['of_them_listed_now']} of the "
                    f"{block['runs_it_read_on_its_history']} run(s) it read on its history are listed now, "
                    f"{len(block['listed_under_a_later_attempt'])} under a second or later attempt ({block['state']})"
                )
            if args.dry_run:
                print(f"ci-red-history: a dry run. Neither {LEDGER} nor {PAGE} was written; the reading is in {args.out}.")
                return 0
            print(f"ci-red-history: nothing was committed. Commit {LEDGER} and {PAGE} alone, before the next push.")
            return 0
        if args.plan:
            print(plan(root))
            return 0
        if args.chronology:
            print(chronology_text(chronology(root, load(root), args.chronology)))
            return 0
        ledger = load(root) if (root / LEDGER).is_file() else empty_ledger()
        if args.update:
            added = update(ledger, json.loads((root / SNAPSHOT).read_text()))
            (root / LEDGER).write_text(dump(ledger))
            print(f"ci-red-history: {len(added)} run(s) added, {len(ledger['red_runs'])} kept")
        (root / PAGE).write_text(render(ledger))
        return 0
    except LedgerError as exc:
        print(f"ci-red-history: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
