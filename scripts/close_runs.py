"""The hosted runs of a close, as events in its order: which commit can hold which run.

`scripts/close_chain.py` (D197) walks the close as phases that write paths. It has pushes and
no runs: nothing in it says that a push starts a hosted run, that the run ends later, that a
commit made before the run ended cannot hold how it ended, or that the last push of a close
has a run no commit of that close can hold. The twelfth wave's verifier wrote the two
consequences down as N3 (the first pushed head of a close is red, and so was a candidate) and
N4 (the closed head's run is in no committed record). This file holds both as an order a
program checks, twice: as a model, and against the history of this repository.

The model. An execution is the phases of `close_chain` with `RunEnds(push, conclusion)` between
them. `walk` reports

- a reading of GitHub's listing taken while a pushed head's run has not ended (it can end red
  after the ledger is settled);
- a commit said to hold a run of a head pushed after it, or of a run that had not ended: no
  commit records its own run;
- `ci-record-close` on a head whose run has not ended, or did not conclude success;
- a close on a candidate that does not carry, in its ledger, a red run of an earlier head;
- a close made while the run of the head the close before it left is in no record;
- a run that is in no record after the last phase, other than the last push's.

and returns what the order leaves owed: the run of the closed head, which the next reading
lists. `executed` generates the order as it is run with no red candidate, with a red candidate
repaired by a commit no record of `make validate` reads (the twelfth integration's), and with
one repaired by a commit they do read (the whole order again). Each must walk clean under both
this walk and `close_chain.violations`. `CONTROLS` are the orders that pretend otherwise; each
must be refused, for its reason.

The witness. `witness(root)` reads git objects and the committed run records and ledgers and
finds every close in history by its shape (a commit that changes the run record alone, on a
head the record says concluded success, then the stamp alone). For each it reports the head
the close left, whether a committed record lists a finished run of it (`SETTLED`, and by which
commit) or none does (`OWED`), the pushed heads between the close before and the candidate
with how each run ended and what the head was in the order, and, for a close made under the
order, that the candidate is the stamp alone on the absence record alone and carries every red
run of those heads. It refuses a history in which a close was made, or a whole listing was
read, after a closed head and no record lists that head's run.

    python3 scripts/close_runs.py check                 # pure: the model, the controls, the page
    python3 scripts/close_runs.py witness [--settled]   # offline: this history; --settled fails while a run is owed
    python3 scripts/close_runs.py render [--write|--check]   # docs/CLOSE-RUNS.md

What this is not. It reads no network and observes nothing: `OWED` is what a commit can say
of its own run, and it stays `OWED` until `make ci-red-history-observe` or a retake of the run
record is committed after it. Dates are the committer's and GitHub's as recorded; a forged
date is not seen. A run GitHub no longer lists, or one no committed record ever listed, is not
a pushed head here. The page gives no cause of any red run.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import close_chain as cc  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
DOC = "docs/CLOSE-RUNS.md"
PREVIOUS = "the head the close before left"
NO_COMMIT_RECORDS_ITS_OWN_RUN = "no commit records its own run"
SUCCESS = "success"
FAILURE = "failure"

# --- the model ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RunEnds:
    """GitHub finishes the run of the head pushed by the phase `push`."""

    push: str
    conclusion: str

    @property
    def key(self) -> str:
        return f"run-ends({self.push}, {self.conclusion})"


@dataclass(frozen=True)
class Holds:
    """A phase whose commit is said to hold how the runs of `pushes` ended, whatever it read."""

    phase: cc.Phase
    pushes: tuple[str, ...]

    @property
    def key(self) -> str:
        return self.phase.key


Event = cc.Phase | RunEnds | Holds


def reads_the_listing(phase: cc.Phase) -> bool:
    """The phase writes the run record from GitHub, and is not the close's own retake."""
    return cc.RUN_RECORD[0] in phase.writes


def writes_the_ledger(phase: cc.Phase) -> bool:
    return "ci-red-ledger" in phase.retakes


def is_the_close(phase: cc.Phase) -> bool:
    return "ci-run-record" in phase.retakes


@dataclass
class Walk:
    violations: list[str] = field(default_factory=list)
    owed: list[str] = field(default_factory=list)  # pushes whose run no phase recorded
    pushes: list[str] = field(default_factory=list)
    ended: dict[str, str] = field(default_factory=dict)
    red_by_the_order: list[str] = field(default_factory=list)


def walk(order: Sequence[Event], *, previous: str | None = SUCCESS) -> Walk:
    """Pure. `previous` is how the run of the head the close before left ended (None: there was
    no close before). That run exists when the order starts and is in no record."""
    out = Walk()
    pushed: list[str] = []
    ended: dict[str, str] = {}
    recorded: set[str] = set()  # runs some commit holds (the run record or the ledger)
    read: set[str] = set()  # runs the last reading of the listing saw finished
    ledger: set[str] = set()  # red runs the ledger holds
    ledger_at_push: dict[str, frozenset[str]] = {}
    if previous is not None:
        pushed.append(PREVIOUS)
        ended[PREVIOUS] = previous
    for event in order:
        if isinstance(event, RunEnds):
            if event.push not in pushed:
                out.violations.append(
                    f"the run of `{event.push}` ends before `{event.push}`: a run exists only after its commit is pushed"
                )
            elif event.push in ended:
                out.violations.append(f"the run of `{event.push}` ends twice")
            else:
                ended[event.push] = event.conclusion
            continue
        phase = event.phase if isinstance(event, Holds) else event
        if isinstance(event, Holds):
            for push in event.pushes:
                if push not in pushed:
                    out.violations.append(
                        f"`{phase.key}` holds the run of `{push}`, which is pushed after it: {NO_COMMIT_RECORDS_ITS_OWN_RUN}"
                    )
                elif push not in ended:
                    out.violations.append(
                        f"`{phase.key}` holds how the run of `{push}` ended, and it had not ended"
                    )
                else:
                    recorded.add(push)
        if reads_the_listing(phase):
            for push in pushed:
                if push not in ended:
                    out.violations.append(
                        f"`{phase.key}` reads the listing while the run of `{push}` has not ended: it can still end red"
                    )
            read = set(ended)
            recorded |= read
        if writes_the_ledger(phase):
            ledger |= {push for push in read if ended[push] != SUCCESS}
        if is_the_close(phase):
            candidate = next((p for p in reversed(pushed) if p != PREVIOUS), None)
            if candidate is None:
                out.violations.append(f"`{phase.key}` has no pushed head to close")
            elif candidate not in ended:
                out.violations.append(
                    f"`{phase.key}` on `{candidate}`, whose run has not ended"
                )
            elif ended[candidate] != SUCCESS:
                out.violations.append(
                    f"`{phase.key}` on `{candidate}`, whose run concluded {ended[candidate]}: a red candidate is not closed"
                )
            else:
                recorded.add(candidate)
            if candidate is not None:
                for push in pushed:
                    if (
                        push != candidate
                        and ended.get(push, SUCCESS) != SUCCESS
                        and push not in ledger_at_push[candidate]
                    ):
                        out.violations.append(
                            f"`{phase.key}`: the candidate `{candidate}` does not carry the red run of `{push}` in its ledger"
                        )
            if previous is not None and PREVIOUS not in recorded:
                out.violations.append(
                    f"`{phase.key}` closes while the run of {PREVIOUS} is in no record"
                )
        if phase.push:
            pushed.append(phase.key)
            ledger_at_push[phase.key] = frozenset(ledger)
    ours = [p for p in pushed if p != PREVIOUS]
    out.pushes, out.ended = ours, {p: c for p, c in ended.items() if p != PREVIOUS}
    out.owed = [p for p in pushed if p not in recorded]
    for push in out.owed:
        if not ours or push != ours[-1]:
            where = PREVIOUS if push == PREVIOUS else f"`{push}`"
            out.violations.append(
                f"the run of {where} is in no record at the end, and it is not the last push"
            )
    if ours and ours[-1] in recorded:
        out.violations.append(
            f"the run of `{ours[-1]}`, the last push, is in a record of the order that pushed it: {NO_COMMIT_RECORDS_ITS_OWN_RUN}"
        )
    return out


def phases(order: Sequence[Event]) -> tuple[cc.Phase, ...]:
    """The order as `close_chain.violations` reads it: the phases, without the runs."""
    return tuple(
        e.phase if isinstance(e, Holds) else e
        for e in order
        if not isinstance(e, RunEnds)
    )


# --- the order as it is run -----------------------------------------------------------------------

NARROW_FIX = cc.Phase(
    "fix",
    "(a commit that repairs what the candidate's run failed at)",
    ("scripts/anything.py",),
    what="a path no record held by `make validate` reads",
)
_BY_KEY = {p.key: p for p in cc.ORDER}


def _again(key: str, n: int) -> cc.Phase:
    phase = _BY_KEY[key]
    return cc.Phase(
        f"{key}/{n}",
        phase.command,
        phase.writes,
        phase.retakes,
        phase.requires,
        phase.pushed,
        phase.push,
        phase.what,
    )


def _with_runs(
    order: Sequence[cc.Phase], first: str, candidate: str, candidate_ends: str
) -> list[Event]:
    """`order` with the run of its first push ending red before the listing is read, and the
    candidate's run ending before whatever follows the candidate's push."""
    out: list[Event] = []
    first_open = True
    for phase in order:
        if first_open and reads_the_listing(phase):
            out.append(RunEnds(first, FAILURE))
            first_open = False
        out.append(phase)
        if phase.key == candidate:
            out.append(RunEnds(candidate, candidate_ends))
    return out


def executed(red_candidates: int = 0, *, wide_fix: bool = False) -> tuple[Event, ...]:
    """The order of `docs/CLOSE-CHAIN.md` as it is run when `red_candidates` candidates end red.
    A narrow fix moves no record `make validate` holds, so the order goes back to the run record;
    a wide one moves some, and the whole order is run again, its first push included."""
    keys = [p.key for p in cc.ORDER]
    cut = keys.index("push-2") + 1
    out = _with_runs(
        cc.ORDER[:cut], "push-1", "push-2", FAILURE if red_candidates else SUCCESS
    )
    last = "push-2"
    for n in range(2, red_candidates + 2):
        ends = FAILURE if n <= red_candidates else SUCCESS
        if wide_fix:
            again = [_again(key, n) for key in keys[:cut]]
            out += _with_runs(again, f"push-1/{n}", f"push-2/{n}", ends)
        else:
            out.append(NARROW_FIX)
            out += [
                _again(key, n)
                for key in (
                    "ci-runs-record",
                    "ci-red-ledger",
                    "privacy-absence",
                    "paper-stamp",
                    "push-2",
                )
            ]
            out.append(RunEnds(f"push-2/{n}", ends))
        last = f"push-2/{n}"
    assert last  # the candidate that ended green
    return (*out, *cc.ORDER[cut:])


EXECUTIONS: tuple[tuple[str, str, tuple[Event, ...]], ...] = (
    ("no-red-candidate", "the order of docs/CLOSE-CHAIN.md, the candidate green", executed(0)),
    ("one-red-candidate-narrow-fix", "the candidate ends red and is repaired by a commit no record of `make validate` reads (the twelfth integration's close)", executed(1)),
    ("two-red-candidates-narrow-fix", "two candidates end red, each repaired so", executed(2)),
    ("one-red-candidate-wide-fix", "the candidate ends red and the repair moves a record `make validate` holds: the whole order again, its first push included", executed(1, wide_fix=True)),
)  # fmt: skip


def first_push_reasons(order: Sequence[cc.Phase] = cc.ORDER) -> list[str]:
    """Pure. Why the first pushed head of the order cannot pass `make validate`, from the tables:
    a record `make validate` holds is retaken by a phase that reads the remote for HEAD, so the
    head that phase is run on is pushed before the record is of it. Empty when the tables give
    no such reason, which `check` reports: the page's sentence would then be unsupported."""
    keys = [p.key for p in order]
    first = next((p for p in order if p.push), None)
    if first is None:
        return []
    return [
        f"`{phase.key}` retakes `{key}`, which `make validate` holds, and reads the remote for HEAD: `{first.key}` comes before it"
        for phase in order
        if phase.pushed and keys.index(phase.key) > keys.index(first.key)
        for key in phase.retakes
        if key in cc.VALIDATE_HELD
    ]


# --- orders that pretend otherwise ----------------------------------------------------------------


@dataclass(frozen=True)
class Control:
    key: str
    what: str
    order: tuple[Event, ...]
    expect: tuple[str, ...]  # each must be a substring of some violation of `walk`
    previous: str | None = SUCCESS


def _replaced(order: Sequence[Event], key: str, *by: Event) -> tuple[Event, ...]:
    return tuple(q for e in order for q in (by if e.key == key else (e,)))


def _without(order: Sequence[Event], *keys: str) -> tuple[Event, ...]:
    return tuple(e for e in order if e.key not in keys)


def _after(order: Sequence[Event], key: str, *more: Event) -> tuple[Event, ...]:
    return tuple(q for e in order for q in ((e, *more) if e.key == key else (e,)))


_GREEN, _RED = executed(0), executed(1)
_P1_ENDS, _P2_ENDS, _P2_RED = (
    RunEnds("push-1", FAILURE).key,
    RunEnds("push-2", SUCCESS).key,
    RunEnds("push-2", FAILURE).key,
)

CONTROLS: tuple[Control, ...] = (
    Control(
        "the-closed-head-holds-its-own-run",
        "the close's second commit is said to hold the run of the push that follows it (N4, pretended away)",
        _replaced(_GREEN, "ci-record-close-stamp", Holds(cc.CLOSE_STAMP, ("push-3",))),
        (
            "`ci-record-close-stamp` holds the run of `push-3`, which is pushed after it: no commit records its own run",
        ),
    ),  # fmt: skip
    Control(
        "the-closed-heads-run-recorded-after-the-close",
        "a commit after the last push holds its run: the head it was a run of is no longer the head",
        (
            *_GREEN,
            RunEnds("push-3", SUCCESS),
            Holds(
                cc.Phase("late-record", "(a commit)", cc.RUN_RECORD_AT_CLOSE),
                ("push-3",),
            ),
        ),
        (
            "the run of `push-3`, the last push, is in a record of the order that pushed it",
        ),
    ),  # fmt: skip
    Control(
        "the-ledger-holds-the-first-push-before-it-is-pushed",
        "the ledger written before the first push and said to hold that head's red run (N3, pretended away)",
        _replaced(
            _without(_GREEN, "ci-runs-record"),
            "runbook-rehearsal",
            cc.RUNBOOK,
            Holds(cc.LEDGER_PHASE, ("push-1",)),
        ),
        (
            "`ci-red-ledger` holds the run of `push-1`, which is pushed after it: no commit records its own run",
        ),
    ),  # fmt: skip
    Control(
        "the-listing-read-before-the-first-run-ends",
        "the run record taken while the run of the snapshot head is still going",
        _replaced(
            _without(_GREEN, _P1_ENDS),
            "ci-runs-record",
            cc.RUN_RECORD_PHASE,
            RunEnds("push-1", FAILURE),
        ),
        (
            "`ci-runs-record` reads the listing while the run of `push-1` has not ended",
            "the candidate `push-2` does not carry the red run of `push-1` in its ledger",
        ),
    ),  # fmt: skip
    Control(
        "a-run-ends-before-its-push",
        "how a run ended is written into the order before the head is pushed",
        _replaced(
            _without(_GREEN, _P1_ENDS),
            "runbook-rehearsal",
            cc.RUNBOOK,
            RunEnds("push-1", FAILURE),
        ),
        ("the run of `push-1` ends before `push-1`",),
    ),  # fmt: skip
    Control(
        "close-before-the-candidates-run-ends",
        "`make ci-record-close` without waiting for the candidate's run",
        _after(
            _without(_GREEN, _P2_ENDS),
            "ci-record-close-stamp",
            RunEnds("push-2", SUCCESS),
        ),
        ("`ci-record-close` on `push-2`, whose run has not ended",),
    ),  # fmt: skip
    Control(
        "close-on-a-red-candidate",
        "the candidate's run ends red and the close goes on",
        _replaced(_GREEN, _P2_ENDS, RunEnds("push-2", FAILURE)),
        (
            "`ci-record-close` on `push-2`, whose run concluded failure: a red candidate is not closed",
        ),
    ),  # fmt: skip
    Control(
        "red-candidate-repaired-and-never-ledgered",
        "a red candidate is repaired and the new candidate pushed with the ledger as it was",
        _without(_RED, "ci-runs-record/2", "ci-red-ledger/2"),
        (
            "the candidate `push-2/2` does not carry the red run of `push-2` in its ledger",
            "the run of `push-2` is in no record at the end",
        ),
    ),  # fmt: skip
    Control(
        "red-candidate-ledgered-after-the-new-candidate-is-pushed",
        "the red candidate's run is ledgered, but after the push of the candidate that is closed",
        (
            *_without(
                _RED,
                "ci-runs-record/2",
                "ci-red-ledger/2",
                "ci-record-close",
                "ci-record-close-stamp",
                "push-3",
                "closed",
            ),
            _again("ci-runs-record", 2),
            _again("ci-red-ledger", 2),
            cc.CLOSE_RECORD,
            cc.CLOSE_STAMP,
            cc.PUSH_CLOSED,
            cc.CLOSED,
        ),
        (
            "the candidate `push-2/2` does not carry the red run of `push-2` in its ledger",
        ),
    ),  # fmt: skip
    Control(
        "the-previous-closed-head-never-observed",
        "a close made without any reading of the listing: the run of the head the close before left is in no record",
        _without(
            _replaced(_GREEN, _P1_ENDS, RunEnds("push-1", SUCCESS)), "ci-runs-record"
        ),
        (
            f"`ci-record-close` closes while the run of {PREVIOUS} is in no record",
            f"the run of {PREVIOUS} is in no record at the end",
        ),
    ),  # fmt: skip
    Control(
        "the-previous-closed-head-ended-red-and-is-not-ledgered",
        "the head the close before left ended red, the listing is read and the ledger is not written",
        _without(_GREEN, "ci-red-ledger"),
        (
            f"the candidate `push-2` does not carry the red run of `{PREVIOUS}` in its ledger",
        ),
        previous=FAILURE,
    ),  # fmt: skip
)


def control_failures(controls: Sequence[Control] = CONTROLS) -> list[str]:
    out = []
    for control in controls:
        found = walk(control.order, previous=control.previous).violations
        for want in control.expect:
            if not any(want in line for line in found):
                out.append(
                    f"control `{control.key}` did not fire: no violation contains {want!r} (got {found or 'none'})"
                )
    return out


def model_errors() -> list[str]:
    """Pure. Every reason the model does not hold: an execution that is refused by either walk,
    one that owes anything but its last push, a control that does not fire, a first push the
    tables give no reason for."""
    out = []
    for key, _, order in EXECUTIONS:
        for previous in (SUCCESS, FAILURE, None):
            done = walk(order, previous=previous)
            out += [
                f"execution `{key}` (previous close: {previous}): {line}"
                for line in done.violations
            ]
            if done.owed != done.pushes[-1:]:
                out.append(
                    f"execution `{key}` (previous close: {previous}) owes {done.owed}, not its last push alone"
                )
        out += [
            f"execution `{key}`, by close_chain: {line}"
            for line in cc.violations(phases(order))
        ]
    out += control_failures()
    if not first_push_reasons():
        out.append(
            "the tables give no reason for the first pushed head to fail `make validate`: the page's sentence about it is unsupported"
        )
    return out


# --- the witness: this history --------------------------------------------------------------------


def _git(root: Path, *args: str) -> str | None:
    done = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    )
    return done.stdout.strip() if done.returncode == 0 else None


def _json_at(root: Path, rev: str, path: str) -> dict[str, Any] | None:
    text = _git(root, "show", f"{rev}:{path}")
    try:
        loaded = json.loads(text) if text else None
    except ValueError:
        return None
    return loaded if isinstance(loaded, dict) else None


def _names(root: Path, rev: str) -> list[str] | None:
    """The paths `rev` changed against its one parent; None for a merge or a root."""
    parents = (_git(root, "show", "-s", "--format=%P", rev) or "").split()
    if len(parents) != 1:
        return None
    return (_git(root, "diff", "--name-only", parents[0], rev, "--") or "").splitlines()


def _date(root: Path, rev: str) -> str:
    stamp = int(_git(root, "show", "-s", "--format=%ct", rev) or 0)
    return datetime.fromtimestamp(stamp, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _finished(state: Any) -> bool:
    return state not in (
        None,
        "queued",
        "in_progress",
        "waiting",
        "pending",
        "requested",
        "not read",
        "no run",
    )


def runs_in_snapshot(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """Every run a run record lists, as (id, head, state, created_at): the branches' tables, the
    remote heads, and what it says of the head the previous close left."""
    out = []
    for record in (snapshot.get("branches") or {}).values():
        for run in record.get("runs") or []:
            state = (
                run.get("conclusion")
                if run.get("status") == "completed"
                else run.get("status")
            )
            out.append(
                {
                    "id": run.get("id"),
                    "head_sha": run.get("head_sha"),
                    "state": state,
                    "created_at": run.get("created_at"),
                }
            )
    for head in (snapshot.get("remote_heads") or {}).get("heads") or []:
        for run in head.get("runs_for_head") or []:
            state = (
                run.get("conclusion")
                if run.get("status") == "completed"
                else run.get("status")
            )
            out.append(
                {
                    "id": run.get("id"),
                    "head_sha": head.get("head_sha"),
                    "state": state,
                    "created_at": None,
                }
            )
    block = snapshot.get("previous_close") or {}
    for run in block.get("runs") or []:
        state = (
            run.get("conclusion")
            if run.get("status") == "completed"
            else run.get("status")
        )
        out.append(
            {
                "id": run.get("id"),
                "head_sha": block.get("left_head"),
                "state": state,
                "created_at": run.get("created_at"),
            }
        )
    return [r for r in out if r["id"] is not None and r["head_sha"]]


def runs_in_ledger(ledger: dict[str, Any]) -> list[dict[str, Any]]:
    """Every run a ledger names: the red runs, and the runs each observation listed on the
    commits since the one before it, green or red, finished or not."""
    out = [
        {
            "id": r.get("run_id"),
            "head_sha": r.get("head_sha"),
            "state": r.get("conclusion"),
            "created_at": r.get("created_at"),
        }
        for r in ledger.get("red_runs") or []
    ]
    for seen in ledger.get("observations") or []:
        for run in (seen.get("runs_since_previous_observation") or {}).get(
            "runs"
        ) or []:
            out.append(
                {
                    "id": run.get("run_id"),
                    "head_sha": run.get("head_sha"),
                    "state": run.get("state"),
                    "created_at": None,
                }
            )
        for run in seen.get("unfinished") or []:
            out.append(
                {
                    "id": run.get("run_id"),
                    "head_sha": run.get("head_sha"),
                    "state": run.get("status"),
                    "created_at": None,
                }
            )
    return [r for r in out if r["id"] is not None and r["head_sha"]]


def known_runs(root: Path, tip: str) -> dict[str, list[dict[str, Any]]]:
    """By commit: every run some committed run record or ledger in `tip`'s history lists on it,
    with the first commit that holds the run finished (`held_by`) or None while every commit
    that names it names it unfinished. Oldest commit first, so the first holder is found."""
    found: dict[int, dict[str, Any]] = {}
    for path, read in (
        (cc.RUN_RECORD[0], runs_in_snapshot),
        (cc.LEDGER[0], runs_in_ledger),
    ):
        for commit in reversed(
            (
                _git(root, "log", "--topo-order", "--format=%H", tip, "--", path) or ""
            ).split()
        ):
            loaded = _json_at(root, commit, path)
            for run in read(loaded) if loaded else []:
                have = found.setdefault(
                    int(run["id"]),
                    {**run, "id": int(run["id"]), "held_by": None, "held_in": None},
                )
                have["created_at"] = have["created_at"] or run["created_at"]
                if _finished(run["state"]) and (
                    have["held_by"] is None
                    or _git(
                        root, "merge-base", "--is-ancestor", commit, have["held_by"]
                    )
                    == ""
                    and commit != have["held_by"]
                ):
                    have.update(state=run["state"], held_by=commit, held_in=path)
    by_commit: dict[str, list[dict[str, Any]]] = {}
    for run in sorted(found.values(), key=lambda r: r["id"]):
        by_commit.setdefault(str(run["head_sha"]), []).append(run)
    return by_commit


def closes(root: Path, tip: str = "HEAD") -> list[dict[str, Any]]:
    """Every close in `tip`'s history, oldest first, by its shape: a commit that changes the run
    record (and the handoff) alone, whose record names its one parent as a head with a run that
    concluded success, followed by the commits that change the record of that run alone."""
    import ci_record_close as crc
    import ci_runs_status as crs

    out = []
    for commit in reversed(
        (
            _git(
                root, "log", "--topo-order", "--format=%H", tip, "--", cc.RUN_RECORD[0]
            )
            or ""
        ).split()
    ):
        snapshot = _json_at(root, commit, cc.RUN_RECORD[0])
        recorded = crs.recorded_head(snapshot) if snapshot else None
        parents = (_git(root, "show", "-s", "--format=%P", commit) or "").split()
        if (
            recorded is None
            or recorded["state"] != SUCCESS
            or parents != [recorded["head_sha"]]
        ):
            continue
        chain = crc.close_commits(root, recorded["head_sha"], tip)
        if not chain or chain[0] != commit:
            continue
        stamp = next((c for c in chain[1:2] if _names(root, c) == [cc.STAMP]), None)
        out.append(
            {
                "branch": recorded["branch"],
                "candidate": recorded["head_sha"],
                "run_id": recorded["run_id"],
                "record_commit": commit,
                "left_head": stamp or commit,
                "second_stamp": stamp is not None,
            }
        )
    return out


def _role(
    root: Path, sha: str, candidate: str, line: set[str], snapshot_heads: set[str]
) -> str:
    if sha == candidate:
        return "candidate"
    if sha not in line:
        return "head of a merged branch"
    if sha in snapshot_heads:
        return "snapshot head"
    parent = _git(root, "rev-parse", "--verify", "-q", f"{sha}^")
    if (
        _names(root, sha) == [cc.STAMP]
        and parent
        and _names(root, parent) == [cc.ABSENCE]
    ):
        return "refused candidate"
    return "other pushed head"


def witness(root: Path, tip: str = "HEAD") -> dict[str, Any]:
    """Offline; writes nothing. Each close of `tip`'s history held to the order of its runs."""
    head = _git(root, "rev-parse", tip)
    if head is None or _git(root, "rev-parse", "--is-shallow-repository") != "false":
        return {
            "error": "history cannot be read here (no commit, or a shallow clone): nothing is said"
        }
    runs = known_runs(root, head)
    ledger_now = _json_at(root, head, cc.LEDGER[0]) or {}
    found = closes(root, head)
    violations: list[str] = []
    for index, close in enumerate(found):
        candidate, left = close["candidate"], close["left_head"]
        before = found[index - 1]["left_head"] if index else None
        span = set(
            (
                _git(
                    root,
                    "rev-list",
                    *([f"{before}..{candidate}"] if before else [candidate]),
                )
                or ""
            ).split()
        )
        line = set(
            (
                _git(
                    root,
                    "rev-list",
                    "--first-parent",
                    *([f"{before}..{candidate}"] if before else [candidate]),
                )
                or ""
            ).split()
        )
        under_the_order = (
            _git(root, "cat-file", "-e", f"{candidate}:scripts/close_chain.py")
            is not None
        )
        ledger_then = _json_at(root, candidate, cc.LEDGER[0])
        held_then = (
            None
            if ledger_then is None
            else {int(r["run_id"]) for r in ledger_then.get("red_runs") or []}
        )
        snapshot_heads = {
            parent
            for sha in line
            for names in [_names(root, sha) or []]
            if cc.PLAN[0] in names and cc.AVAILABILITY[0] in names
            for parent in [(_git(root, "rev-parse", f"{sha}^") or "")]
        }
        close["under_the_order"] = under_the_order
        close["candidate_committed_at"], close["left_head_committed_at"] = (
            _date(root, candidate),
            _date(root, left),
        )
        close["pushed_heads"] = []
        for sha in sorted(span & set(runs), key=lambda s: (_date(root, s), s)):
            for run in runs[sha]:
                red = _finished(run["state"]) and run["state"] != SUCCESS
                carried = (
                    None if not red or held_then is None else run["id"] in held_then
                )
                close["pushed_heads"].append(
                    {
                        "head_sha": sha,
                        "run_id": run["id"],
                        "state": run["state"],
                        "role": _role(root, sha, candidate, line, snapshot_heads),
                        "in_the_candidates_ledger": carried,
                    }
                )
                if red and carried is False and under_the_order:
                    violations.append(
                        f"the close at {left[:12]}: the candidate {candidate[:12]} does not carry red run {run['id']} of {sha[:12]} in its ledger"
                    )
                if (
                    run["held_by"]
                    and run["created_at"]
                    and _date(root, run["held_by"]) < str(run["created_at"])
                ):
                    violations.append(
                        f"run {run['id']} of {sha[:12]} was created {run['created_at']}, and {run['held_by'][:12]}, committed {_date(root, run['held_by'])}, holds how it ended: {NO_COMMIT_RECORDS_ITS_OWN_RUN}"
                    )
        if under_the_order:
            parent = _git(root, "rev-parse", "--verify", "-q", f"{candidate}^") or ""
            close["candidate_is_the_stamp_alone"] = _names(root, candidate) == [
                cc.STAMP
            ]
            close["before_it_the_absence_record_alone"] = bool(parent) and _names(
                root, parent
            ) == [cc.ABSENCE]
            if not close["candidate_is_the_stamp_alone"]:
                violations.append(
                    f"the close at {left[:12]}: the candidate {candidate[:12]} is not a commit of the stamp alone"
                )
            elif not close["before_it_the_absence_record_alone"]:
                violations.append(
                    f"the close at {left[:12]}: the commit before the candidate {candidate[:12]} is not the absence record alone"
                )
            if not close["second_stamp"]:
                violations.append(
                    f"the close at {close['record_commit'][:12]} has no second commit of the stamp alone"
                )
        settled = [run for run in runs.get(left, []) if run["held_by"]]
        close["left_head_runs"] = [
            {
                "run_id": r["id"],
                "state": r["state"],
                "held_by": r["held_by"],
                "held_in": r["held_in"],
            }
            for r in settled
        ]
        close["owed"] = not settled
        later = found[index + 1] if index + 1 < len(found) else None
        if later is not None and not any(
            _git(root, "merge-base", "--is-ancestor", r["held_by"], later["left_head"])
            is not None
            for r in settled
        ):
            violations.append(
                f"the close at {later['left_head'][:12]} was made while the run of {left[:12]}, {PREVIOUS}, was in no record"
            )
        if not settled:
            for seen in ledger_now.get("observations") or []:
                at = str(seen.get("taken_at_commit"))
                after = (
                    at != left
                    and _git(root, "merge-base", "--is-ancestor", left, at) is not None
                )
                if (
                    after
                    or (
                        at == left
                        and str(seen.get("observed_at"))
                        > close["left_head_committed_at"]
                    )
                ) and not any(
                    r["head_sha"] == left
                    for r in runs_in_ledger({"observations": [seen]})
                ):
                    violations.append(
                        f"the observation of {seen.get('observed_at')}, taken at {at[:12]} after the closed head {left[:12]}, lists no run of it"
                    )
    return {
        "head": head,
        "closes": found,
        "violations": violations,
        "owed": [c["left_head"] for c in found if c["owed"]],
    }


def print_witness(root: Path, *, settled: bool = False, every: bool = False) -> int:
    seen = witness(root)
    if "error" in seen:
        print(f"close-runs: {seen['error']}")
        return 2
    for close in seen["closes"]:
        left = close["left_head"]
        print(
            f"close of `{close['branch']}`: candidate {close['candidate'][:12]} (run {close['run_id']}, success), closed head {left[:12]}"
            + (
                ""
                if close["under_the_order"]
                else " [before the order of docs/CLOSE-CHAIN.md]"
            )
        )
        merged = [
            p for p in close["pushed_heads"] if p["role"] == "head of a merged branch"
        ]
        if merged and not every:
            red = [p for p in merged if p["state"] != SUCCESS]
            lacking = [p for p in red if p["in_the_candidates_ledger"] is False]
            print(
                f"    {len(merged)} run(s) on heads of merged branches, {len(red)} not success, {len(lacking)} of those not in the candidate's ledger (`--all` lists them)"
            )
        for pushed in (
            close["pushed_heads"]
            if every
            else [p for p in close["pushed_heads"] if p not in merged]
        ):
            carried = {
                None: "",
                True: "; in the candidate's ledger",
                False: "; NOT in the candidate's ledger",
            }[pushed["in_the_candidates_ledger"]]
            print(
                f"    {pushed['head_sha'][:12]} run {pushed['run_id']} `{pushed['state']}` ({pushed['role']}{carried})"
            )
        if close["owed"]:
            print(
                f"  OWED: no committed record lists a finished run of {left[:12]}; {NO_COMMIT_RECORDS_ITS_OWN_RUN}, and the next reading of the listing lists it"
            )
        for run in close["left_head_runs"]:
            print(
                f"  SETTLED: run {run['run_id']} of {left[:12]} `{run['state']}`, first held by {run['held_by'][:12]} in {run['held_in']}"
            )
    for line in seen["violations"]:
        print(f"close-runs: {line}", file=sys.stderr)
    owed = seen["owed"]
    if seen["violations"]:
        print(
            f"close-runs: REFUSING, {len(seen['violations'])} finding(s).",
            file=sys.stderr,
        )
        return 1
    if owed and settled:
        print(
            f"close-runs: NOT SETTLED: {len(owed)} closed head(s) with a run in no record. `make ci-red-history-observe`, then commit the ledger and its page alone.",
            file=sys.stderr,
        )
        return 1
    print(
        f"close-runs: {len(seen['closes'])} close(s) read; {len(owed)} closed head(s) owed a reading"
        + (f" ({', '.join(o[:12] for o in owed)})" if owed else "")
        + "."
    )
    return 0


# --- the page -------------------------------------------------------------------------------------


def _show(order: Sequence[Event]) -> str:
    return " → ".join(
        f"*{e.key}*" if isinstance(e, RunEnds) else f"`{e.key}`" for e in order
    )


def render() -> str:
    lines = [
        "# The hosted runs of a close, as events in its order",
        "",
        "Generated by `python3 scripts/close_runs.py render --write` from the tables in that script and in `scripts/close_chain.py`; do not edit. "
        "It holds no measurement, observes nothing and names no run: it is which commit of a close can hold which hosted run, and the orders that pretend otherwise. "
        "`make check-close-runs` (and `tests/test_close_runs.py` inside `make test`) holds this page to the tables and every refused order to its refusal. "
        "`make close-runs-witness` holds the history of a checkout to the same rules and prints it; nothing it prints is copied here.",
        "",
        "## What a commit cannot hold",
        "",
        "A hosted run exists only after its commit is pushed, and ends later still. "
        f"So {NO_COMMIT_RECORDS_ITS_OWN_RUN}, and a close has two runs that its order has to place and cannot avoid:",
        "",
        "1. **The first pushed head is red.** From the tables of `docs/CLOSE-CHAIN.md`:",
        *[f"   - {line}" for line in first_push_reasons()],
        "   That head is pushed with those records stale, and its run is written into the ledger by a later commit, before the absence record.",
        "2. **The closed head's run is owed.** The last push of a close is of the commits that record the candidate's run. "
        "Nothing after it may be committed without undoing the close, so its own run is in no record of that close. "
        "It is owed to the next reading of GitHub's listing, which is the first network step of the next close.",
        "",
        "## The order with its runs",
        "",
        "Each line is an execution `walk` accepts and `close_chain.violations` accepts; *run-ends* is GitHub finishing a run. Checked for a previous close whose head ended green, ended red, and for no previous close.",
        "",
        "| Execution | Pushes | Red by the order | Owed at the end |",
        "|---|---|---|---|",
    ]
    for key, what, order in EXECUTIONS:
        done = walk(order)
        red = [p for p in done.pushes if done.ended.get(p) not in (None, SUCCESS)]
        lines.append(
            f"| `{key}`: {what} | {len(done.pushes)} | {', '.join(f'`{p}`' for p in red)} | {', '.join(f'`{p}`' for p in done.owed)} |"
        )
    lines += ["", "In full:", ""]
    lines += [f"- `{key}`: {_show(order)}" for key, _, order in EXECUTIONS]
    lines += [
        "",
        "## What `walk` holds",
        "",
        "- A phase that writes the run record from GitHub is a reading. It is refused while the run of any pushed head has not ended.",
        "- A reading puts every finished run in a record; the ledger phase copies the red ones of the last reading into the ledger.",
        "- `ci-record-close` is refused unless the candidate's run has ended and concluded success, every other red run was in the ledger when the candidate was pushed, "
        f"and the run of {PREVIOUS} is in a record.",
        "- After the last phase every run but the last push's is in a record, and the last push's is not.",
        "",
        "## Orders that are refused",
        "",
        "Each is walked and must be refused with the lines shown; `check` fails when one is not.",
        "",
    ]
    for control in CONTROLS:
        lines.append(f"- **`{control.key}`**: {control.what}.")
        found = walk(control.order, previous=control.previous).violations
        lines += [
            f"  - {line}"
            for line in found
            if any(want in line for want in control.expect)
        ]
    lines += [
        "",
        "## The same rules on a history",
        "",
        "`make close-runs-witness` finds every close in the history of the checkout by its shape and, from the committed run records and ledgers at every commit that changed one, prints for each:",
        "",
        "- the pushed heads between the close before and the candidate, how each run ended, and what the head was: the candidate, a snapshot head (the parent of the commit that holds both snapshots), "
        "a refused candidate (the stamp alone on the absence record alone, and not closed), the head of a merged branch, or another pushed head;",
        "- `SETTLED` with the first commit that holds a finished run of the closed head, or `OWED` when none does.",
        "",
        "It exits 1 when",
        "",
        "- a later close was made, or a whole listing was read at a later commit, and no record lists a run of an earlier closed head;",
        "- a commit holds how a run ended and is dated before the run was created;",
        "- for a close whose candidate carries `scripts/close_chain.py`: the candidate is not the stamp alone on the absence record alone, the close has no second stamp, "
        "or the candidate's ledger lacks a red run of a head pushed before it.",
        "",
        "`make close-runs-witness SETTLED=1` also exits 1 while any closed head is owed. It is the check to run after the ledger phase of the next close, not on a closed head: on a closed head it fails by construction.",
        "",
        "## Commands",
        "",
        "```",
        "make check-close-runs                # offline, pure: the executions are accepted, every refused order is refused, this page is current",
        "make close-runs-witness              # offline, writes nothing: every close of this history; exit 1 on a finding",
        "make close-runs-witness SETTLED=1    # also exit 1 while a closed head's run is in no record",
        "make close-runs-page                 # rewrite this page",
        "```",
        "",
        "## Limits",
        "",
        "- The model has no clock. *run-ends* is placed by hand in each execution; the walk says what follows from where it is placed, not when GitHub finishes.",
        "- A narrow fix is a path no record of `make validate` reads. `close_chain` reads paths, not bytes, so a repair under `tests/` is a wide fix to it even when the count of tests does not move.",
        "- The witness sees a pushed head only through a run some committed record lists. A head pushed and never listed, and a run GitHub stopped listing, are not in it.",
        "- Dates are the committer's and GitHub's, as recorded. The date rule catches a record written before its run existed, not a forged date.",
        "- A close before `scripts/close_chain.py` existed is printed and not held to the shape of the candidate or to the ledger.",
        "- The cause of a red run is not stated. What a head was in the order is its place in history, not why its run failed.",
        "- Whether the first push could go to a ref the workflow does not run on is not examined here: the chain asks only that some remote-tracking ref holds HEAD "
        "(`waiver_rehearsal_chain.head_is_on_a_remote`). That head would then have no hosted run at all, which is a different statement from a red one in the ledger, and choosing between them is the owner's.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("check", help="pure: the model, the controls, the page")
    w = sub.add_parser("witness", help="offline: every close of this history")
    w.add_argument(
        "--settled",
        action="store_true",
        help="fail while a closed head's run is in no record",
    )
    w.add_argument(
        "--all",
        action="store_true",
        help="list the runs on heads of merged branches too",
    )
    r = sub.add_parser("render", help=f"print {DOC}")
    r.add_argument("--write", action="store_true")
    r.add_argument("--check", action="store_true")
    parser.add_argument("--root", type=Path, default=_ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    root: Path = args.root
    page = root / DOC
    if args.mode == "witness":
        return print_witness(root, settled=args.settled, every=args.all)
    if args.mode == "render":
        if args.write:
            page.write_text(render())
            return 0
        if args.check:
            current = page.is_file() and page.read_text() == render()
            print(
                f"close-runs: {DOC} is {'current' if current else 'NOT the rendering of the tables: `make close-runs-page`'}"
            )
            return 0 if current else 1
        print(render(), end="")
        return 0
    errors = model_errors()
    if not (page.is_file() and page.read_text() == render()):
        errors.append(
            f"{DOC} is not the rendering of the tables: `make close-runs-page`"
        )
    for error in errors:
        print(f"check-close-runs: {error}", file=sys.stderr)
    if errors:
        print(f"check-close-runs: REFUSING, {len(errors)} finding(s).", file=sys.stderr)
        return 1
    print(
        f"check-close-runs: {len(EXECUTIONS)} execution(s) accepted by both walks, {len(CONTROLS)} refused order(s) refused for their reasons, the page is current."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
