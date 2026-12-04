"""The close order at a red head: where the absence record, a receipt, the stamp and the close's
commits stand against a hosted run that ended red (`docs/PRIVACY-COMPARE.md`, "The close order
at a red head"; `docs/PRIVACY-CLOSE-ORDER.md` is the report).

`scripts/privacy_receipt.py` says where a record stands from git alone, and git does not hold
how a hosted run ended. `scripts/close_runs.py` places the runs of a close as events and asks
nothing of the two privacy statements. The thirteenth integrated head was red, held the record
of the close before it, and `FRESH=1` and `CLOSE=1` both refused there: nothing said whether
those refusals were the order's or a finding. This script holds the two together.

* **A model** (`walk`): a history is a list of events. Commits: `content`, `merge`, `record`
  (an absence record, alone), `attest` (a receipt from the machine that holds the directory,
  imported and committed alone), `stamp`, `run-record`. And what no commit holds: `push`,
  `run-red`, `run-green`. For every commit the model says the state the plain command prints,
  what `REQUIRE=1`, `FRESH=1` and `CLOSE=1` do, whether the stamp names the content commit,
  and the **position** of the head in the order. It refuses an order that closes on a head
  that is not a pushed candidate whose run ended green.
* **Rehearsals** (`rehearse`): each execution is made in a scratch repository, commit by
  commit, and the rule of this tree is asked at every commit. A rehearsal holds when every
  answer is the model's and the position read back from git (`position_at`) is the model's.
* **This checkout** (`standing`): the position of a commit of this history from committed
  objects alone, what each requirement is expected to do there, and with `--verify` whether
  the rule does that. A refusal the order predicts is told apart from one it does not.

Nothing under the repository's `docs/private/` is read, compared or printed: `standing` asks
only whether something sits at that path, as `privacy_receipt.py` does. A scratch machine
that attests holds one file of synthetic words drawn at run time, as the protocol's own
controls do. No comparison with the real private text runs here, and nothing in the report is
evidence about it.

    python3 scripts/privacy_close_order.py                 # write docs/PRIVACY-CLOSE-ORDER.{json,md}
    python3 scripts/privacy_close_order.py --check         # regenerate in memory and compare; writes nothing
    python3 scripts/privacy_close_order.py standing        # offline, writes nothing: this head in the order
    python3 scripts/privacy_close_order.py standing --verify            # also ask the rule, and compare
    python3 scripts/privacy_close_order.py standing --require-closed    # exit 1 unless the head has a close's shape
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import privacy_close_attacks as pca  # noqa: E402
import privacy_compare as pc  # noqa: E402
import privacy_gate  # noqa: E402
import privacy_receipt as pr  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
SCHEMA = "vernier.privacy-close-order/1"
REPORT_JSON = "docs/PRIVACY-CLOSE-ORDER.json"
REPORT_MD = "docs/PRIVACY-CLOSE-ORDER.md"

PASSED, REFUSED = pca.PASSED, pca.REFUSED

# --- the vocabulary ------------------------------------------------------------------------------

CONTENT, MERGE, RECORD, ATTEST, STAMP, RUN_RECORD = "content", "merge", "record", "attest", "stamp", "run-record"
PUSH, RUN_RED, RUN_GREEN = "push", "run-red", "run-green"
COMMITS = (CONTENT, MERGE, RECORD, ATTEST, STAMP, RUN_RECORD)
RESIDUE_KINDS = (STAMP, RUN_RECORD)

# The position of a head in the order, read from the commits after the newest statement (the
# absence record or the receipt, whichever was committed later).
NO_STATEMENT = "no-statement"  # neither file is in the tree
STATEMENT_TAKEN = "statement-taken"  # the head is the commit that carries it alone: step 2
CANDIDATE = "candidate"  # the stamp alone on the statement alone: step 3, the head whose run must end green
CLOSING = "closing"  # a run record on a candidate, the stamp not yet retaken: between the two commits of step 4
CLOSED_SHAPE = "closed-shape"  # statement, stamp, run record, stamp: what step 4 leaves
OUT_OF_ORDER = "residue-out-of-order"  # only what a close writes since the statement, and not in a close's order
BEHIND = "behind"  # anything else since the statement: step 1 again
POSITIONS = (NO_STATEMENT, STATEMENT_TAKEN, CANDIDATE, CLOSING, CLOSED_SHAPE, OUT_OF_ORDER, BEHIND)

# How the run of a head stands, which no commit of that head can hold.
NOT_PUSHED, PENDING, RED, GREEN = "not-pushed", "run-pending", "run-red", "run-green"

CURRENT_STAMP, STALE_STAMP = "names-the-content-commit", "stale"


def shape(after: list[str]) -> str:
    """The position a list of commit kinds after a statement's own commit amounts to."""
    if not after:
        return STATEMENT_TAKEN
    if any(kind not in RESIDUE_KINDS for kind in after):
        return BEHIND
    if after == [STAMP]:
        return CANDIDATE
    # stamp, then (run record, stamp) once or more: a close, or a close made again for a retaken run
    pairs = after[1:]
    if after[0] == STAMP and all(kind == (RUN_RECORD if i % 2 == 0 else STAMP) for i, kind in enumerate(pairs)):
        return CLOSED_SHAPE if len(pairs) % 2 == 0 else CLOSING
    return OUT_OF_ORDER


# What the order expects of each requirement at each position, on a machine without the
# directory and with no receipt that is CURRENT. `walk` derives the same from the events; this
# table is what `standing` prints, and a test holds the two equal on every rehearsed step.
EXPECTED: dict[str, dict[str, str]] = {
    NO_STATEMENT: {"fresh": REFUSED, "close": REFUSED},
    STATEMENT_TAKEN: {"fresh": PASSED, "close": PASSED},
    CANDIDATE: {"fresh": REFUSED, "close": PASSED},
    CLOSING: {"fresh": REFUSED, "close": PASSED},
    CLOSED_SHAPE: {"fresh": REFUSED, "close": PASSED},
    OUT_OF_ORDER: {"fresh": REFUSED, "close": PASSED},
    BEHIND: {"fresh": REFUSED, "close": REFUSED},
}

NEXT: dict[str, str] = {
    NO_STATEMENT: "finish what is not the close's, then `make privacy-record-absence` on the clean head and commit the file alone (step 2)",
    STATEMENT_TAKEN: "`make paper-tables`, commit the stamp alone, push (step 3). `FRESH=1` holds here and at no later head",
    CANDIDATE: (
        "wait for the run of this head. Green: `make ci-record-close` (step 4). Red: this head is a refused candidate; the fix is a commit "
        "no close writes, the run goes into the run record and the ledger, and the statement is retaken on the repaired head (step 2). "
        "`CLOSE=1` passes here whether the run ended green, ended red or has not ended: it does not say the head is closed"
    ),
    CLOSING: "the stamp again, alone (the second commit of `make ci-record-close`)",
    CLOSED_SHAPE: "`make check-ci-record-close` beside `make check-privacy-receipt CLOSE=1`: the first reads how the candidate's run ended, the second cannot",
    OUT_OF_ORDER: "the head pushed before the run record was not the stamp alone on the statement alone; retake the statement and the order from step 2",
    BEHIND: (
        "the refusals of `FRESH=1` and `CLOSE=1` are the order's: the statement is of an earlier head. Finish what is not the close's, "
        "the red runs of every pushed head in the ledger included, then step 2"
    ),
}


# --- the model -----------------------------------------------------------------------------------


@dataclass
class Step:
    event: str
    position: str
    state: str
    require: str
    fresh: str
    close: str
    stamp: str
    run_of_head: str

    def predicted(self) -> dict[str, str]:
        return {"position": self.position, "state": self.state, "require": self.require, "fresh": self.fresh, "close": self.close, "stamp": self.stamp}


@dataclass
class Walk:
    steps: list[Step] = field(default_factory=list)  # one per commit
    refusals: list[str] = field(default_factory=list)
    pushes: list[dict[str, Any]] = field(default_factory=list)  # {"at": index of the commit pushed, "position": ..., "run": ...}
    end: str = NO_STATEMENT
    end_run: str = NOT_PUSHED


def walk(events: list[str]) -> Walk:  # noqa: PLR0912, PLR0915
    """The model. Kinds of commit are appended to one line of history (a merge is one commit
    of it); a push names the head it is made on; a run ends for the newest push."""
    out = Walk()
    kinds: list[str] = []
    record_at: int | None = None
    receipt_at: int | None = None
    stamp_ok = False
    for number, event in enumerate(events, 1):
        if event == PUSH:
            if not kinds:
                out.refusals.append(f"event {number}: `push` with no commit to push")
                continue
            if out.pushes and out.pushes[-1]["at"] == len(kinds) - 1:
                out.refusals.append(f"event {number}: `push` of a head that is already pushed")
                continue
            out.pushes.append({"at": len(kinds) - 1, "position": out.steps[-1].position, "run": PENDING, "stamp": out.steps[-1].stamp})
            continue
        if event in (RUN_RED, RUN_GREEN):
            if not out.pushes or out.pushes[-1]["run"] != PENDING:
                out.refusals.append(f"event {number}: `{event}` with no pushed head whose run has not ended: a run exists only after its commit is pushed")
                continue
            out.pushes[-1]["run"] = RED if event == RUN_RED else GREEN
            continue
        if event not in COMMITS:
            raise ValueError(f"unknown event `{event}`")
        head_push = out.pushes[-1] if out.pushes and out.pushes[-1]["at"] == len(kinds) - 1 else None
        if event == STAMP and stamp_ok:
            out.refusals.append(f"event {number}: `stamp` on a head whose stamp already names the content commit: the commit would be empty")
            continue
        if event == RUN_RECORD:
            position = out.steps[-1].position if out.steps else NO_STATEMENT
            if head_push is None:
                out.refusals.append(f"event {number}: `run-record` on a head that is not pushed: there is no run to record")
            elif head_push["run"] == PENDING:
                out.refusals.append(f"event {number}: `run-record` on a pushed head whose run has not ended")
            elif head_push["run"] == RED:
                out.refusals.append(f"event {number}: `run-record` on a head whose run ended red: a red candidate is not closed")
            if position != CANDIDATE:
                out.refusals.append(
                    f"event {number}: `run-record` on a head that is `{position}`, not `{CANDIDATE}`: "
                    "the head a close is made on is the stamp alone on the statement alone"
                )
        kinds.append(event)
        here = len(kinds) - 1
        if event == RECORD:
            record_at = here
        elif event == ATTEST:
            receipt_at = here
        stamp_ok = event == STAMP
        # The two files are not treated alike, and the model follows the rule. A receipt is
        # CURRENT on the commit that carries it and STALE after any commit, an absence record's
        # included: that file is a public path the comparison did not read. A record stays of
        # its tree when the only commit after its own carries a receipt.
        record_after = None if record_at is None else [kind for kind in kinds[record_at + 1 :] if kind != ATTEST]
        if receipt_at is not None:
            state = "CURRENT" if receipt_at == here else "STALE"
        else:
            state = "ABSENCE-RECORDED" if record_at is not None else "UNATTESTED"
        current = state == "CURRENT"
        fresh = PASSED if current or record_after == [] else REFUSED
        full_receipt_after = None if receipt_at is None else kinds[receipt_at + 1 :]
        full_record_after = None if record_at is None else kinds[record_at + 1 :]
        receipt_residue = full_receipt_after is not None and all(kind in RESIDUE_KINDS for kind in full_receipt_after)
        record_residue = full_record_after is not None and all(kind in RESIDUE_KINDS for kind in full_record_after)
        if current or (receipt_at is not None and receipt_residue):
            close = PASSED
        elif receipt_at is not None:
            # A STALE receipt that is behind by more: the record is asked, and must include the receipt's commit.
            close = PASSED if record_at is not None and record_at > receipt_at and record_residue else REFUSED
        else:
            close = PASSED if record_residue else REFUSED
        newest = max((at for at in (record_at, receipt_at) if at is not None), default=None)
        position = NO_STATEMENT if newest is None else shape(kinds[newest + 1 :])
        out.steps.append(
            Step(
                event=event, position=position, state=state, require=PASSED if current else REFUSED, fresh=fresh, close=close,
                stamp=CURRENT_STAMP if stamp_ok else STALE_STAMP, run_of_head=NOT_PUSHED,
            )
        )
    for push in out.pushes:
        out.steps[push["at"]].run_of_head = push["run"]
    if out.steps:
        out.end = out.steps[-1].position
        out.end_run = out.steps[-1].run_of_head
    return out


def closed(result: Walk) -> bool:
    """A closed head, to the model: a close's shape, pushed, on an order with no refusal, whose
    candidate's run ended green. The closed head's own run is owed (`docs/CLOSE-RUNS.md`)."""
    return not result.refusals and result.end == CLOSED_SHAPE and result.end_run != NOT_PUSHED


# --- the executions ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Execution:
    name: str
    what: str
    events: tuple[str, ...]
    ends: str  # the position the last commit is declared to have
    ends_closed: str  # "closed" or "not-closed", declared
    refused: str = ""  # for an order the model must refuse: the words its refusal carries
    close_at_end: str = ""  # for a refused order: what `CLOSE=1` is declared to do at the last head
    held_by: str = ""  # for a refused order that `CLOSE=1` passes: what holds it instead


_CLOSE = (PUSH, RUN_GREEN, RUN_RECORD, STAMP, PUSH)
_ABSENCE_CANDIDATE = (RECORD, STAMP)
_RECEIPT_CANDIDATE = (ATTEST, STAMP)

EXECUTIONS: tuple[Execution, ...] = (
    Execution(
        "absence-green-candidate", "the order of the document on a machine without the directory: the candidate's run ends green",
        (CONTENT, *_ABSENCE_CANDIDATE, *_CLOSE), CLOSED_SHAPE, "closed",
    ),
    Execution(
        "absence-red-head-before-the-record",
        "a head is pushed before any record is taken (the head the snapshots are taken on) and its run ends red; the order goes on",
        (CONTENT, PUSH, RUN_RED, CONTENT, *_ABSENCE_CANDIDATE, *_CLOSE), CLOSED_SHAPE, "closed",
    ),
    Execution(
        "absence-red-candidate-left-as-the-head", "the candidate's run ends red and nothing is committed after it",
        (CONTENT, *_ABSENCE_CANDIDATE, PUSH, RUN_RED), CANDIDATE, "not-closed",
    ),
    Execution(
        "absence-red-candidate-repaired", "the candidate's run ends red; a fix, the record again, the stamp, and the new candidate ends green",
        (CONTENT, *_ABSENCE_CANDIDATE, PUSH, RUN_RED, CONTENT, *_ABSENCE_CANDIDATE, *_CLOSE), CLOSED_SHAPE, "closed",
    ),
    Execution(
        "absence-two-red-candidates-repaired", "two candidates end red, each repaired with the record retaken",
        (CONTENT, *_ABSENCE_CANDIDATE, PUSH, RUN_RED, CONTENT, *_ABSENCE_CANDIDATE, PUSH, RUN_RED, CONTENT, *_ABSENCE_CANDIDATE, *_CLOSE), CLOSED_SHAPE, "closed",
    ),
    Execution(
        "red-head-on-the-record-of-the-close-before",
        "a closed head, then the next integration's commits and a merge, pushed, the run red, and no record taken since: "
        "the shape of the thirteenth integrated head",
        (CONTENT, *_ABSENCE_CANDIDATE, *_CLOSE, CONTENT, MERGE, CONTENT, PUSH, RUN_RED), BEHIND, "not-closed",
    ),
    Execution(
        "red-head-on-the-record-of-the-close-before-then-closed", "the same head, repaired and closed by the order",
        (CONTENT, *_ABSENCE_CANDIDATE, *_CLOSE, CONTENT, MERGE, CONTENT, PUSH, RUN_RED, CONTENT, *_ABSENCE_CANDIDATE, *_CLOSE), CLOSED_SHAPE, "closed",
    ),
    Execution(
        "receipt-green-candidate", "the owner's choice D: a receipt from the machine that holds the directory, imported alone; the candidate ends green",
        (CONTENT, *_RECEIPT_CANDIDATE, *_CLOSE), CLOSED_SHAPE, "closed",
    ),
    Execution(
        "receipt-red-candidate-attested-again", "a receipt's candidate ends red; a fix, and the machine that holds the directory attests the repaired head",
        (CONTENT, *_RECEIPT_CANDIDATE, PUSH, RUN_RED, CONTENT, *_RECEIPT_CANDIDATE, *_CLOSE), CLOSED_SHAPE, "closed",
    ),
    Execution(
        "receipt-red-candidate-then-an-absence-record",
        "a receipt's candidate ends red; the fix is made where the directory is not, and an absence record is taken on the repaired head: "
        "the fix was searched for a canary and compared with nothing",
        (CONTENT, *_RECEIPT_CANDIDATE, PUSH, RUN_RED, CONTENT, *_ABSENCE_CANDIDATE, *_CLOSE), CLOSED_SHAPE, "closed",
    ),
    Execution(
        "absence-red-candidate-repaired-under-a-receipt", "an absence record's candidate ends red; the repaired head is attested and closed on the receipt",
        (CONTENT, *_ABSENCE_CANDIDATE, PUSH, RUN_RED, CONTENT, *_RECEIPT_CANDIDATE, *_CLOSE), CLOSED_SHAPE, "closed",
    ),
    Execution(
        "record-then-receipt-on-the-same-head", "an absence record is taken, and the receipt of the same head arrives before the stamp",
        (CONTENT, RECORD, ATTEST, STAMP, *_CLOSE), CLOSED_SHAPE, "closed",
    ),
    Execution(
        "receipt-then-record-on-the-same-head", "a receipt is committed, and an absence record is taken on top of it before the stamp",
        (CONTENT, ATTEST, RECORD, STAMP, *_CLOSE), CLOSED_SHAPE, "closed",
    ),
    # Orders the model refuses. Each is still made, and `CLOSE=1` is asked at its last head.
    Execution(
        "refused-close-on-a-red-candidate", "the candidate's run ends red and the run record and the stamp are committed all the same",
        (CONTENT, *_ABSENCE_CANDIDATE, PUSH, RUN_RED, RUN_RECORD, STAMP, PUSH), CLOSED_SHAPE, "not-closed",
        refused="a red candidate is not closed", close_at_end=PASSED,
        held_by="`make check-ci-record-close`, which reads the run of the candidate in the run record; git holds no run, so `CLOSE=1` cannot",
    ),
    Execution(
        "refused-close-before-the-run-ends", "the run record is committed while the candidate's run has not ended",
        (CONTENT, *_ABSENCE_CANDIDATE, PUSH, RUN_RECORD, STAMP, PUSH), CLOSED_SHAPE, "not-closed",
        refused="whose run has not ended", close_at_end=PASSED,
        held_by="`make ci-record-close` refuses to write it (WAIT= polls), and `make check-ci-record-close` reads the run's conclusion",
    ),
    Execution(
        "refused-close-on-a-head-never-pushed", "the run record is committed on a candidate that was never pushed",
        (CONTENT, *_ABSENCE_CANDIDATE, RUN_RECORD, STAMP), CLOSED_SHAPE, "not-closed",
        refused="not pushed", close_at_end=PASSED,
        held_by="`make ci-record-close` refuses a head that is not the pushed one; offline, `make check-ci-record-close` reads the head the record names",
    ),
    Execution(
        "refused-fix-with-no-new-statement", "a red candidate is repaired and the stamp retaken, with the record left as it was",
        (CONTENT, *_ABSENCE_CANDIDATE, PUSH, RUN_RED, CONTENT, STAMP, PUSH, RUN_GREEN, RUN_RECORD, STAMP, PUSH), BEHIND, "not-closed",
        refused=f"`{BEHIND}`, not `{CANDIDATE}`", close_at_end=REFUSED,
    ),
    Execution(
        "refused-receipt-fix-with-no-new-statement", "a receipt's red candidate is repaired and the stamp retaken, with no new receipt and no record",
        (CONTENT, *_RECEIPT_CANDIDATE, PUSH, RUN_RED, CONTENT, STAMP, PUSH, RUN_GREEN, RUN_RECORD, STAMP, PUSH), BEHIND, "not-closed",
        refused=f"`{BEHIND}`, not `{CANDIDATE}`", close_at_end=REFUSED,
    ),
    Execution(
        "refused-record-after-the-stamp", "the stamp is committed first and the record on top of it: the pushed head's stamp is stale",
        (CONTENT, STAMP, RECORD, PUSH, RUN_GREEN, RUN_RECORD, STAMP, PUSH), OUT_OF_ORDER, "not-closed",
        refused=f"`{STATEMENT_TAKEN}`, not `{CANDIDATE}`", close_at_end=PASSED,
        held_by="`make check-paper-stamp` on the pushed head, where the stamp did not name the content commit; the last head's stamp does",
    ),
    Execution(
        "refused-run-ends-with-no-push", "how a run ended is written into the order before any head is pushed",
        (CONTENT, RUN_RED, *_ABSENCE_CANDIDATE), CANDIDATE, "not-closed",
        refused="a run exists only after its commit is pushed", close_at_end=PASSED,
        held_by="nothing in a tree: the order is not made of commits alone. `make close-runs-witness` holds a committed record dated before its run",
    ),
)


# --- scratch machines ----------------------------------------------------------------------------


class Machines:
    """`clone` never holds `docs/private`. `operator`, made only when an execution attests,
    holds one file of synthetic words drawn here; it reads the clone's head, attests, and the
    receipt is carried to the clone as a file."""

    def __init__(self, base: Path, *, attests: bool) -> None:
        self.base = base
        self.operator: Path | None = None
        if attests:
            self.operator = pca.build_before_record(base / "operator-machine")
            private = self.operator / pr.PRIVATE_DIR
            private.mkdir()
            nonce = secrets.token_hex(4)
            (private / "note.md").write_text("# note\n\n" + " ".join(word + nonce for word in pr._SYNTHETIC_WORDS) + "\n")
            self.clone = base / "clone"
            subprocess.run(["git", "clone", "-q", str(self.operator), str(self.clone)], check=True, capture_output=True, env={**os.environ, **pc._ST_ENV})
        else:
            self.clone = pca.build_before_record(base / "clone-machine")
        self.count = 0

    def commit(self, kind: str) -> None:
        root = self.clone
        self.count += 1
        if kind == CONTENT:
            pca._commit(root, {f"docs/NOTE-{self.count}.md": f"A public sentence that no close writes, number {self.count} of this scratch history.\n"}, "content")
        elif kind == MERGE:
            pca._git(root, "checkout", "-q", "-b", f"side-{self.count}")
            pca._commit(root, {f"docs/SIDE-{self.count}.md": f"A public sentence written on a side branch, number {self.count}.\n"}, "side")
            pca._git(root, "checkout", "-q", "main")
            pca._commit(root, {f"docs/MAIN-{self.count}.md": f"A public sentence written on the main line, number {self.count}.\n"}, "main")
            pca._git(root, "merge", "-q", "--no-ff", "-m", "merge", f"side-{self.count}")
            pca._git(root, "branch", "-q", "-D", f"side-{self.count}")
        elif kind == RECORD:
            pca._commit(root, {pr.ABSENCE: pr.render(pca._take_record(root))}, "absence record")
        elif kind == ATTEST:
            assert self.operator is not None
            pca._git(self.operator, "pull", "-q", "--ff-only", str(root), "main")
            receipt, findings = pc.attest(self.operator)
            if receipt is None:
                raise pca.AttackError(f"no scratch receipt could be taken: {findings}")
            carried = self.base / f"carried-receipt-{self.count}.json"
            carried.write_text(pc.render(receipt))
            pr.import_receipt(root, carried)
            pca._commit(root, {}, "receipt")
        elif kind == STAMP:
            pca._commit(root, {pr.CLOSE_STAMP: pca._stamp(root)}, "stamp")
        elif kind == RUN_RECORD:
            pca._commit(
                root,
                {
                    pr.CLOSE_RUN_RECORD[0]: json.dumps({"runs": [{"conclusion": "success", "number": self.count}]}) + "\n",
                    pr.CLOSE_RUN_RECORD[1]: f"Run number {self.count} of this scratch history is recorded, and it concluded success.\n",
                    pr.CLOSE_HANDOFF: pr._close_handoff(f"The run record names pushed head number {self.count}."),
                },
                "run record",
            )
        else:
            raise ValueError(kind)


def observe(root: Path) -> dict[str, str]:
    """What the rule of this tree says at the head of a scratch clone, and the position read
    back from git."""
    asked = pca.ask_all(pr, root)
    return {
        "position": position_at(root)["position"],
        "state": asked["state"], "require": asked["require"], "fresh": asked["fresh"], "close": asked["close"],
        "stamp": CURRENT_STAMP if asked["stamp_is_current"] else STALE_STAMP,
    }


def rehearse(execution: Execution, tmp: Path) -> dict[str, Any]:
    result = walk(list(execution.events))
    machines = Machines(tmp / execution.name, attests=ATTEST in execution.events)
    rows: list[dict[str, Any]] = []
    commits = iter(result.steps)
    disagreements = 0
    for event in execution.events:
        if event not in COMMITS:
            rows.append({"event": event})
            continue
        step = next(commits)
        machines.commit(event)
        seen = observe(machines.clone)
        differs = sorted(key for key, value in step.predicted().items() if seen[key] != value)
        disagreements += len(differs)
        row: dict[str, Any] = {"event": event, **seen, "run_of_head": step.run_of_head}
        if differs:
            row["model_said"] = {key: step.predicted()[key] for key in differs}
        rows.append(row)
    shutil.rmtree(tmp / execution.name, ignore_errors=True)
    out: dict[str, Any] = {
        "name": execution.name,
        "what": execution.what,
        "events": list(execution.events),
        "steps": rows,
        "ends": result.end,
        "run_of_the_last_head": result.end_run,
        "ends_closed": "closed" if closed(result) else "not-closed",
        "declared": {"ends": execution.ends, "ends_closed": execution.ends_closed},
        "model_refusals": result.refusals,
        "answers_that_differ_from_the_model": disagreements,
    }
    if execution.refused:
        out["declared"]["refused_saying"] = execution.refused
        out["declared"]["close_at_the_last_head"] = execution.close_at_end
        out["close_at_the_last_head"] = rows[-1]["close"] if "close" in rows[-1] else next(r["close"] for r in reversed(rows) if "close" in r)
        if execution.held_by:
            out["held_instead_by"] = execution.held_by
    return out


def unmet(row: dict[str, Any]) -> list[str]:
    """Why a rehearsal does not hold; empty when it does."""
    out = []
    declared = row["declared"]
    if row["answers_that_differ_from_the_model"]:
        out.append(f"{row['answers_that_differ_from_the_model']} answer(s) of the rule differ from the model's")
    if row["ends"] != declared["ends"]:
        out.append(f"ends `{row['ends']}`, declared `{declared['ends']}`")
    if row["ends_closed"] != declared["ends_closed"]:
        out.append(f"ends {row['ends_closed']}, declared {declared['ends_closed']}")
    if "refused_saying" in declared:
        if not any(declared["refused_saying"] in line for line in row["model_refusals"]):
            out.append(f"the model did not refuse it saying `{declared['refused_saying']}`")
        if row["close_at_the_last_head"] != declared["close_at_the_last_head"]:
            out.append(f"`CLOSE=1` {row['close_at_the_last_head']} at the last head, declared {declared['close_at_the_last_head']}")
        if (row["close_at_the_last_head"] == PASSED) != ("held_instead_by" in row):
            out.append("an order `CLOSE=1` passes is published with what holds it instead, and only such an order")
    elif row["model_refusals"]:
        out.append(f"the model refuses an order declared accepted: {row['model_refusals'][0]}")
    return out


# --- a commit of a real history ------------------------------------------------------------------


def _kind(root: Path, sha: str, parents: list[str]) -> str:
    if len(parents) != 1:
        return MERGE
    touched = [p for p in pc._git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", "-z", sha).split("\0") if p]
    if touched == [pr.ABSENCE]:
        return RECORD
    if touched == [pc.RECEIPT]:
        return ATTEST
    if touched == [pr.CLOSE_STAMP]:
        return STAMP
    if touched and set(touched) <= {*pr.CLOSE_RUN_RECORD, pr.CLOSE_HANDOFF}:
        return RUN_RECORD
    return CONTENT


def _statement(root: Path, rev: str, path: str) -> tuple[dict[str, Any], bytes] | None:
    blob = pc._blob_at(root, rev, path)
    if blob is None:
        return None
    try:
        parsed = json.loads(blob)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(parsed, dict) or not isinstance(parsed.get("commit"), str):
        return None
    if not pc._git_ok(root, "merge-base", "--is-ancestor", parsed["commit"], rev):
        return None
    return parsed, blob


def position_at(root: Path, rev: str = "HEAD") -> dict[str, Any]:
    """The position of `rev` in the order, from committed objects alone: which statement is
    the newest (the absence record or the receipt), the kinds of the commits after its own,
    and whether the rule's residue test holds over them. It does not validate a statement
    beyond its form and its place in history (`privacy_receipt.status` does), reads no work
    tree and nothing at `docs/private`."""
    found: dict[str, tuple[dict[str, Any], bytes]] = {}
    for name, path in (("absence record", pr.ABSENCE), ("receipt", pc.RECEIPT)):
        got = _statement(root, rev, path)
        if got is not None:
            found[name] = got
    if not found:
        return {"position": NO_STATEMENT, "statement": "none", "commits_since": [], "why": ["neither an absence record nor a receipt is in the tree in a form that names a commit of this history"]}
    # the newest: the one whose commit includes the other's
    name = "absence record"
    if "receipt" in found and ("absence record" not in found or not pc._git_ok(root, "merge-base", "--is-ancestor", found["receipt"][0]["commit"], found["absence record"][0]["commit"])):
        name = "receipt"
    if len(found) == 2 and found["receipt"][0]["commit"] == found["absence record"][0]["commit"]:
        # of the same commit: the one carried later
        order = [line for line in pc._git(root, "rev-list", "--reverse", f"{found['receipt'][0]['commit']}..{rev}").splitlines() if line]
        kinds = [_kind(root, sha, pc._git(root, "rev-list", "--parents", "-1", sha).split()[1:]) for sha in order[:2]]
        name = "absence record" if kinds[:2] == [ATTEST, RECORD] else "receipt"
    statement, blob = found[name]
    carried = pr.ABSENCE if name == "absence record" else pc.RECEIPT
    # The first-parent line from the statement's commit to `rev`: a history merged in since is one
    # `merge` commit of it, which is behind whatever the merged side holds.
    listed = [line.split() for line in pc._git(root, "rev-list", "--reverse", "--first-parent", "--parents", f"{statement['commit']}..{rev}").splitlines() if line]
    kinds = [_kind(root, sha, parents) for sha, *parents in listed]
    other = ATTEST if name == "absence record" else RECORD
    own = RECORD if name == "absence record" else ATTEST
    why: list[str] = []
    # the statement's own commit is the first after the commit it names, or the second when the other statement of the same commit came first
    lead = kinds[: kinds.index(own) + 1] if own in kinds else []
    if not lead or any(kind != other for kind in lead[:-1]) or len(lead) > 2 or (listed and listed[0][1:] != [statement["commit"]]):
        why.append(f"the {name} is not committed alone on top of the commit it names")
        return {"position": BEHIND, "statement": name, "statement_commit": statement["commit"], "commits_since": kinds, "why": why}
    after = kinds[len(lead) :]
    position = shape(after)
    if position not in (STATEMENT_TAKEN, BEHIND):
        residue: dict[str, Any] = pr.close_residue(root, statement, rev, carried=carried, rendered=blob) if len(lead) == 1 else {"holds": True, "reasons": []}
        if not residue["holds"]:
            position, why = BEHIND, [str(reason) for reason in residue["reasons"]]
    if name == "absence record" and position != BEHIND:
        moved = [path for path in pr.ABSENCE_TOOLS if pc._sha256(pc._blob_at(root, rev, path) or b"") != (statement.get("tools") or {}).get(path)]
        if moved:
            position, why = BEHIND, [f"the hashed scripts differ from the record's: {', '.join(moved)}"]
    if position == BEHIND and not why:
        counts = {kind: after.count(kind) for kind in COMMITS if kind not in RESIDUE_KINDS and after.count(kind)}
        why.append("since the statement's own commit: " + ", ".join(f"{n} `{kind}` commit(s)" for kind, n in counts.items()))
    return {"position": position, "statement": name, "statement_commit": statement["commit"], "commits_since": after, "why": why}


def previous_close_under(position: dict[str, Any]) -> str:
    """For a head that is behind: whether the statement it holds was the statement of a close
    (its own commit followed by a close's commits, then others). `yes` means the head rests on
    the record of the close before it and has taken none of its own."""
    after = position.get("commits_since", [])
    cut = next((i for i, kind in enumerate(after) if kind not in RESIDUE_KINDS), len(after))
    return "yes" if position["position"] == BEHIND and shape(after[:cut]) == CLOSED_SHAPE else "no"


def recorded_runs(root: Path, sha: str) -> list[str]:
    """How the committed run record and the committed ledger of red runs say a run of `sha`
    ended; empty when neither lists one. Read from the work tree's two files, offline."""
    out: list[str] = []
    try:
        record = json.loads((root / "docs" / "CI-RUNS.json").read_text())
        for branch in (record.get("branches") or {}).values():
            out.extend(str(run.get("conclusion")) for run in branch.get("runs") or [] if run.get("head_sha") == sha)
    except (OSError, json.JSONDecodeError, AttributeError):
        pass
    try:
        ledger = json.loads((root / "docs" / "CI-RED-HISTORY.json").read_text())
        out.extend(str(run.get("conclusion")) for run in ledger.get("red_runs") or [] if run.get("head_sha") == sha)
    except (OSError, json.JSONDecodeError, AttributeError):
        pass
    return sorted(set(out))


def standing(root: Path, *, verify: bool = False, require_closed: bool = False) -> tuple[int, list[str]]:  # noqa: PLR0912
    """(exit status, lines) for the head of this checkout. Offline; writes nothing."""
    if privacy_gate.is_shallow(root):
        return 2, ["shallow clone: the head cannot be placed in the order"]
    head = pc._git(root, "rev-parse", "HEAD").strip()
    position = position_at(root)
    name = position["position"]
    lines = [f"head {head[:12]} is `{name}` in the close order ({position['statement']} newest)."]
    lines.extend(f"  {reason}" for reason in position["why"][:6])
    if len(position["why"]) > 6:
        lines.append(f"  and {len(position['why']) - 6} more reason(s); `make privacy-close-plan` lists each")
    if name == BEHIND:
        since = f"{position['statement_commit']}..HEAD"
        lines.append(
            f"  {pc._git(root, 'rev-list', '--count', since).strip()} commit(s) since the commit the statement names, "
            f"{pc._git(root, 'rev-list', '--count', '--merges', since).strip()} of them merge(s)."
        )
        if previous_close_under(position) == "yes":
            lines.append("  the statement is the one a close before this head rested on: this head has taken none of its own.")
    private_here = pr._private_reasons(root)
    expected = dict(EXPECTED[name])
    if private_here:
        expected = {"fresh": REFUSED, "close": REFUSED}
        lines.append(f"  something sits at {pr.PRIVATE_DIR} on this machine or in another work tree: both requirements refuse here without a CURRENT receipt, whatever the position.")
    listed = recorded_runs(root, head)
    lines.append(
        "the run of this head: " + (", ".join(listed) + " in a committed record" if listed else "in no committed record (no commit holds its own run; a later one may)")
    )
    lines.append(f"expected here: `FRESH=1` {expected['fresh']}, `CLOSE=1` {expected['close']}. Neither is a statement about {pr.PRIVATE_DIR}/; no content comparison ran.")
    lines.append(f"next: {NEXT[name]}.")
    status = 0
    if verify:
        state, _, _ = pr.status(root, history=True, require_current=False)
        seen = {"fresh": pca.ask(pr, root, tree=True)[0], "close": pca.ask(pr, root)[0]}
        for key, label in (("fresh", "FRESH=1"), ("close", "CLOSE=1")):
            if state == "CURRENT":
                lines.append(f"asked: a receipt is CURRENT and governs; `{label}` {seen[key]}.")
                continue
            same = seen[key] == expected[key]
            lines.append(f"asked: `{label}` {seen[key]}" + (", as the order expects at this position." if same else f"; the order expects {expected[key]} at this position: NOT THE ORDER'S."))
            status = status if same else 1
    if require_closed:
        if name != CLOSED_SHAPE:
            lines.append(f"--require-closed: the head is `{name}`, not `{CLOSED_SHAPE}`.")
            status = 1
        else:
            lines.append("--require-closed: the head has a close's shape. Whether its candidate's run ended green is `make check-ci-record-close`'s to say.")
    return status, lines


# --- the report ----------------------------------------------------------------------------------


def build_report(only: set[str] | None = None) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="privacy-close-order-") as name:
        rows = [rehearse(execution, Path(name)) for execution in EXECUTIONS if only is None or execution.name in only]
    # Not `holds`: that key is a registered verdict's (rule of `check_registered_boundaries.py`), and this is no verdict.
    for row in rows:
        row["matches_the_model"] = "no: " + "; ".join(unmet(row)) if unmet(row) else "yes"
    accepted = [row for row in rows if "refused_saying" not in row["declared"]]
    refused = [row for row in rows if "refused_saying" in row["declared"]]
    heads = [step for row in rows for step in row["steps"] if "position" in step]
    red = [step for step in heads if step["run_of_head"] == RED]
    return {
        "schema": SCHEMA,
        "what_this_is": (
            "The close order of the two privacy statements rehearsed in scratch repositories against hosted runs that end red, and a model "
            "of it. The repository's docs/private/ is never read. A scratch machine that attests holds one file of synthetic words drawn at "
            "run time. No comparison with the real private text ran, and nothing here is evidence about it. How a run ended is an event of "
            "the model: no scratch repository has a hosted run."
        ),
        "positions": {name: {"expected": EXPECTED[name], "next": NEXT[name]} for name in POSITIONS},
        "executions": rows,
        "counts": {
            "executions": len(rows),
            "accepted_orders": len(accepted),
            "refused_orders": len(refused),
            "rehearsals_that_do_not_hold": sum(row["matches_the_model"] != "yes" for row in rows),
            "commits_asked": len(heads),
            "answers_that_differ_from_the_model": sum(row["answers_that_differ_from_the_model"] for row in rows),
            "red_heads_asked": len(red),
            "red_heads_where_close_passes": sum(step["close"] == PASSED for step in red),
            "red_heads_where_fresh_passes": sum(step["fresh"] == PASSED for step in red),
            "refused_orders_close_passes_at_the_last_head": sum(row["close_at_the_last_head"] == PASSED for row in refused),
        },
    }


def _cell(text: object) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def render_md(report: dict[str, Any]) -> str:
    counts = report["counts"]
    lines = [
        "# The close order at a red head: rehearsals",
        "",
        "Generated by `python3 scripts/privacy_close_order.py` (`make privacy-close-order`); do not edit. `make check-privacy-close-order` and "
        "`tests/test_privacy_close_order_red.py` regenerate it and compare.",
        "",
        report["what_this_is"],
        "",
        "## What was run",
        "",
        f"- {counts['executions']} executions, each made commit by commit in a scratch repository: {counts['accepted_orders']} orders the model accepts and "
        f"{counts['refused_orders']} it refuses.",
        f"- {counts['commits_asked']} commits asked. At each, the rule of this tree (`scripts/privacy_receipt.py`) was asked the plain state, `REQUIRE=1`, "
        f"`FRESH=1` and `CLOSE=1`, the stamp was read, and the position was read back from git. Answers that differ from the model's: "
        f"{counts['answers_that_differ_from_the_model']}. Rehearsals that do not hold: {counts['rehearsals_that_do_not_hold']}.",
        f"- {counts['red_heads_asked']} of those commits are heads whose run the execution ends red. `CLOSE=1` passes at {counts['red_heads_where_close_passes']} "
        f"of them and `FRESH=1` at {counts['red_heads_where_fresh_passes']}.",
        f"- Of the {counts['refused_orders']} refused orders, `CLOSE=1` passes at the last head of {counts['refused_orders_close_passes_at_the_last_head']}. "
        "Each is listed below with what holds it instead.",
        "",
        "## Positions",
        "",
        "The position of a head is read from the commits after its newest statement (the absence record or the receipt, whichever was committed "
        "later). The two columns are what the order expects on a machine without the directory, with no receipt that is `CURRENT`.",
        "",
        "| position | `FRESH=1` | `CLOSE=1` | next |",
        "|---|---|---|---|",
    ]
    for name, row in report["positions"].items():
        lines.append(f"| `{name}` | {row['expected']['fresh']} | {row['expected']['close']} | {_cell(row['next'])} |")
    lines += [
        "",
        "`CLOSE=1` passes at `candidate` whatever the run did, and at `closed-shape` whatever the run record says of the candidate: the rule reads "
        "git, and git holds no run. A closed head is `closed-shape` under `CLOSE=1` **and** `make check-ci-record-close`.",
        "",
        "## Orders the model refuses",
        "",
        "| order | what | the model's refusal | `CLOSE=1` at the last head | held instead by |",
        "|---|---|---|---|---|",
    ]
    for row in report["executions"]:
        if "refused_saying" not in row["declared"]:
            continue
        lines.append(
            f"| `{row['name']}` | {_cell(row['what'])} | {_cell('; '.join(row['model_refusals']))} | {row['close_at_the_last_head']} | "
            f"{_cell(row.get('held_instead_by', 'the rule refuses it'))} |"
        )
    lines += ["", "## The executions, commit by commit", ""]
    for row in report["executions"]:
        lines += [
            f"### `{row['name']}`",
            "",
            f"{row['what'][0].upper()}{row['what'][1:]}. Ends `{row['ends']}`, {row['ends_closed']}; the run of the last head: {row['run_of_the_last_head']}. Matches the model and what it declares: {row['matches_the_model']}.",
            "",
            "| event | position | state | `REQUIRE=1` | `FRESH=1` | `CLOSE=1` | stamp | run of this head |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for step in row["steps"]:
            if "position" not in step:
                lines.append(f"| *{step['event']}* | | | | | | | |")
                continue
            lines.append(
                f"| `{step['event']}` | `{step['position']}` | `{step['state']}` | {step['require']} | {step['fresh']} | {step['close']} | {step['stamp']} | {step['run_of_head']} |"
            )
        lines.append("")
    lines += [
        "## Limits",
        "",
        "- How a run ended is typed into each execution. No scratch repository is pushed anywhere and none has a hosted run; `push` marks a head.",
        "- The model has one line of history. A merge is one commit of it; an octopus merge, a rebase and a squash are not rehearsed.",
        "- Every answer is of a machine that does not hold the directory, asked in a clone that never did. The machine that attests is asked nothing.",
        "- A scratch stamp, run record and handoff are the files of `scripts/privacy_close_attacks.py`, not the generators' output. "
        "`make check-ci-record-close` is not run in a scratch repository: the column \"held instead by\" names a gate and does not show it firing.",
        "- An absence record taken after a receipt's red candidate was repaired passes `CLOSE=1`: the repair was searched for a canary and compared "
        "with nothing. That is `stale_receipt_then_absence_record` of `docs/PRIVACY-CLOSE-ATTACKS.md`, still a limit.",
        "- The executions are the ones listed. No claim is made that they are every order a close can take.",
        "",
    ]
    return "\n".join(lines)


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("command", nargs="?", choices=("report", "standing"), default="report")
    parser.add_argument("--check", action="store_true", help="report: regenerate in memory and compare with the committed report; writes nothing")
    parser.add_argument("--verify", action="store_true", help="standing: also ask FRESH=1 and CLOSE=1 and compare with what the order expects here")
    parser.add_argument("--require-closed", action="store_true", help="standing: exit 1 unless the head has a close's shape")
    args = parser.parse_args(argv)
    if args.command == "standing":
        status, lines = standing(_ROOT, verify=args.verify, require_closed=args.require_closed)
        for line in lines:
            print(f"privacy-close-order: {line}")
        return status
    report = build_report()
    failed = [row for row in report["executions"] if row["matches_the_model"] != "yes"]
    for row in failed:
        print(f"privacy-close-order: `{row['name']}` does not hold: {row['matches_the_model'][4:]}", file=sys.stderr)
    if args.check:
        same = (_ROOT / REPORT_JSON).read_text() == render_json(report) and (_ROOT / REPORT_MD).read_text() == render_md(report)
        if not same:
            print(f"privacy-close-order: {REPORT_JSON} or {REPORT_MD} is not what this tree generates; run `make privacy-close-order`", file=sys.stderr)
            return 1
        print(f"privacy-close-order: {report['counts']['executions']} executions rehearsed; the committed report is what this tree generates")
        return 1 if failed else 0
    if failed:
        print("privacy-close-order: REFUSING to write: a rehearsal does not hold", file=sys.stderr)
        return 1
    (_ROOT / REPORT_JSON).write_text(render_json(report))
    (_ROOT / REPORT_MD).write_text(render_md(report))
    print(f"privacy-close-order: wrote {REPORT_JSON} and {REPORT_MD}: {json.dumps(report['counts'], sort_keys=True)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
