"""Restarting an interrupted close without turning a red run into permission to proceed.

`scripts/close_chain.py` orders the records of a close and `scripts/close_runs.py` orders the
hosted runs against them. Neither is an operator decision procedure for the state the fifteenth
close was left in: a polling script stopped at the run-record phase, the run it watched later
completed red, and the redness contained real defects as well as the snapshot staleness the
first pushed head carries by construction. This module is that decision procedure.

The first rule is that `completed` is not a verdict. A finished run is classified before
anything moves:

- the first pushed head may continue to `ci-runs-record` only when every failure is the
  expected snapshot/availability staleness of a head pushed before those records could be of it;
- any unknown failure, any content defect, any stale generated artifact outside that expected
  set, or a red candidate (`push-2`) sends the order back to `content`;
- an unfinished run sends nothing anywhere: no record is read, retaken or committed while it can
  still end red.

After a content repair, the paths it touched are read through `close_chain.impact`. A narrow
repair — one no close record reads — goes back to `ci-runs-record`, because the red run still
has to be recorded and ledgered. A repair that makes a record stale goes back to the first phase
that retakes one of those records; if that is before `push-1`, the first push happens again.
This file also puts the waiver owner package in that model: it reads the committed rehearsal,
so a rehearsal retake silently stales it unless the close order retakes the package before any
pushed head is asked to validate. The held-run in-history rehearsal is likewise a close record:
its measured retake is sequenced after that upstream waiver chain and before the pre-push audit
that reports its freshness, never as a side path that jumps the queue.

    python3 scripts/close_restart.py check                  # pure: controls and this page
    python3 scripts/close_restart.py rehearse               # scratch git only; nothing here written
    python3 scripts/close_restart.py render [--write|--check]   # docs/CLOSE-RESTART.md
    python3 scripts/close_restart.py plan --push push-1 --status completed --conclusion failure \
        --failure-class expected-snapshot-staleness          # machine-readable plan

What this is not. It does not restart the close, run a phase, contact GitHub or decide that a
failure is benign. The failure classes are inputs supplied by the operator's inspection of the
hosted failure; `unknown` is never treated as expected. The scratch rehearsal writes synthetic
placeholder files only and is evidence about bookkeeping, not about any real gate.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import close_chain as cc  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
DOC = "docs/CLOSE-RESTART.md"

EXPECTED_SNAPSHOT_STALENESS = "expected-snapshot-staleness"
STALE_GENERATED_ARTIFACT = "stale-generated-artifact"
CLEAN_ENVIRONMENT_DEFECT = "clean-environment-defect"
CONTENT_DEFECT = "content-defect"
UNKNOWN_DEFECT = "unknown-defect"
FAILURE_CLASSES = (
    EXPECTED_SNAPSHOT_STALENESS,
    STALE_GENERATED_ARTIFACT,
    CLEAN_ENVIRONMENT_DEFECT,
    CONTENT_DEFECT,
    UNKNOWN_DEFECT,
)
BENIGN_PUSH_1_FAILURES = frozenset({EXPECTED_SNAPSHOT_STALENESS})
# At the interrupted run-record phase these three are not standing records yet: the order takes
# or retakes each after the run record. Their `**` inputs therefore cannot make a repair wide.
TERMINAL_CLOSE_RECORDS = frozenset({"privacy-absence", "paper-stamp", "ci-run-record"})

FROZEN_LOCKS = ("docs/FROZEN.sha256", "release/FROZEN-INPUTS.sha256")
ARCHIVE_OBJECTS = "docs/archive/objects/**"

REFUSALS: tuple[str, ...] = (
    "never restart a controller that treats `status == completed` as permission to proceed; completion only ends waiting",
    "never continue at `ci-runs-record` on an unclassified red run; `unknown` goes back to `content`",
    "never close a red candidate: a failed run of `push-2` sends the order to `content`, then the run record and red ledger are retaken before a new absence record",
    "never read or retake the run record while a pushed head's run is unfinished",
    "never edit a frozen input, a frozen lock, a label, a membership file, or a content-addressed evidence-archive object during the repair",
    "never retake the red-run ledger after the privacy absence record or the close; ledger first, its moved procedural artifacts second, absence third, candidate fourth",
    "never keep an old absence record or stamp across a repair commit; both are retaken in their own phases",
)

DECISION_RULES: tuple[tuple[str, str, str], ...] = (
    ("run unfinished", "wait", "completion is the first fact, never a verdict"),
    ("push-1 red only with expected snapshot/availability staleness", "continue at the interrupted run-record phase", "that head is red by construction; the red run is recorded and ledgered"),
    ("push-1 red with any other or unknown failure", "content", "the validation failure is a defect of the content, not of the close's construction"),
    ("push-2 red for any reason", "content", "a red candidate is never closed"),
    ("a repair touches no path any pre-close record reads", "ci-runs-record after the repair commit", "the narrow repair still owes the red run's record and ledger"),
    ("a repair makes a record stale", "the first phase retaking a stale record", "if that phase is before push-1, push-1 is taken again"),
)


@dataclass(frozen=True)
class RunObservation:
    """What the operator's inspection of one hosted run says. `failure_classes` is evidence, not a guess."""

    push: str
    status: str
    conclusion: str | None
    failure_classes: tuple[str, ...] = ()

    def problems(self) -> list[str]:
        out = []
        if self.push not in {"push-1", "push-2"}:
            out.append(f"push `{self.push}` is not one of the close's first two pushes")
        unknown = [c for c in self.failure_classes if c not in FAILURE_CLASSES]
        if unknown:
            out.append(f"failure class(es) not in the controlled vocabulary: {', '.join(unknown)}")
        return out


# The shape of the fifteenth close's interruption, abstracted from the verifier's findings:
# push-1 was red as expected, but not only as expected. The rehearsal-package staleness and the
# clean-environment defect are content work. The repair paths below are the w15-shaped example,
# not a claim that this lane repaired them.
W15_SHAPED_OBSERVATION = RunObservation(
    "push-1",
    "completed",
    "failure",
    (EXPECTED_SNAPSHOT_STALENESS, STALE_GENERATED_ARTIFACT, CLEAN_ENVIRONMENT_DEFECT),
)
W15_SHAPED_REPAIR_PATHS = (
    "scripts/ci_record_close.py",
    "scripts/close_head_settlement_rehearsal.py",
    "tests/test_close_head_settlement_rehearsal.py",
)
W15_SHAPED_STALE = ("waiver-owner-package",)


def frozen_input_patterns(root: Path = _ROOT) -> tuple[str, ...]:
    """Paths a restart repair may never touch: the two locks, every path they pin, and archive objects."""
    paths = set(FROZEN_LOCKS)
    for lock in FROZEN_LOCKS:
        path = root / lock
        if not path.is_file():
            continue
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 1)
            if len(parts) == 2 and all(c in "0123456789abcdef" for c in parts[0].lower()):
                paths.add(parts[1].strip())
    paths.add(ARCHIVE_OBJECTS)
    return tuple(sorted(paths))


def immutable_hits(paths: Sequence[str], immutable: Sequence[str]) -> list[str]:
    """The repair paths that hit an exact frozen input or the archive-object glob."""
    return sorted({p for p in paths for pattern in immutable if p == pattern or fnmatch.fnmatchcase(p, pattern)})


def observation_decision(observation: RunObservation) -> str:
    """`wait`, `continue`, or `content`: the first safe decision after observing a run."""
    if observation.status != "completed":
        return "wait"
    if observation.conclusion == "success":
        return "continue"
    if observation.push == "push-2":
        return "content"
    classes = set(observation.failure_classes)
    if observation.push == "push-1" and classes and classes <= BENIGN_PUSH_1_FAILURES:
        return "continue"
    return "content"


def retake_cascade(initial_stale: Sequence[str]) -> tuple[list[str], list[str]]:
    """The phases that must retake `initial_stale`, following what each retake writes.

    This is `close_chain.impact` with record keys, rather than paths, as part of the input.
    Keys are returned in the order of the close. A record key outside the table is a programming
    error, not something to silence.
    """
    unknown = [key for key in initial_stale if key not in cc.BY_RECORD]
    if unknown:
        raise KeyError(f"unknown close record(s): {', '.join(unknown)}")
    stale = set(initial_stale)
    redo: list[str] = []
    for phase in cc.ORDER:
        if not set(phase.retakes) & stale:
            continue
        redo.append(phase.key)
        for write in phase.writes:
            stale |= {r.key for r in cc.RECORDS if r.key not in phase.retakes and cc.hits(r, write)}
    return redo, [r.key for r in cc.RECORDS if r.key in stale]


def _phases_from(key: str) -> list[str]:
    keys = [p.key for p in cc.ORDER]
    return keys[keys.index(key) :]


def restart_plan(
    observation: RunObservation,
    *,
    repair_paths: Sequence[str] = (),
    already_stale: Sequence[str] = (),
    interrupted_at: str = "ci-runs-record",
    immutable: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Pure apart from reading the frozen locks when `immutable` is not supplied.

    The answer distinguishes the correct action now from the phase at which the close order is
    resumed after a content repair. A plan is only as good as its classification input: an empty
    or unknown failure class never becomes benign by omission.
    """
    problems = observation.problems()
    keys = [p.key for p in cc.ORDER]
    if interrupted_at not in keys:
        problems.append(f"interrupted phase `{interrupted_at}` is not in the close order")
    immutable = tuple(frozen_input_patterns(_ROOT) if immutable is None else immutable)
    frozen_hits = immutable_hits(repair_paths, immutable)
    decision = observation_decision(observation)
    refusals = list(REFUSALS)
    if problems:
        action = "refuse-input"
    elif frozen_hits:
        action = "refuse-immutable-repair"
    elif decision == "wait":
        action = "wait"
    elif decision == "continue":
        action = "continue-close-order"
    else:
        action = "return-to-content"

    impact = cc.impact(repair_paths)
    repair_stale = [key for key in impact["stale"] if key not in TERMINAL_CLOSE_RECORDS]
    already_effective = [key for key in already_stale if key not in TERMINAL_CLOSE_RECORDS]
    initial_stale = sorted(set(already_effective) | set(repair_stale))
    redo, stale_closure = retake_cascade(initial_stale) if initial_stale else ([], [])
    if action == "return-to-content":
        keys = [p.key for p in cc.ORDER]
        run_record_at = keys.index("ci-runs-record")
        if redo and keys.index(redo[0]) < run_record_at:
            resume_after_content = redo[0]
        else:
            # Even a narrow repair cannot skip the run-record phase: the red run that sent the
            # order back to content still has to be carried into the record and then the ledger.
            resume_after_content = "ci-runs-record"
        phases_after_repair = _phases_from(resume_after_content)
        correct_now = "content"
    elif action == "continue-close-order":
        resume_after_content = None
        phases_after_repair = []
        correct_now = interrupted_at
    else:
        resume_after_content = None
        phases_after_repair = []
        correct_now = None

    resume = resume_after_content if action == "return-to-content" else correct_now
    pushes_after_repair = [key for key in phases_after_repair if key in {"push-1", "push-2", "push-3"}]
    restart_kind = None
    if action == "return-to-content":
        restart_kind = "wide" if "push-1" in pushes_after_repair else "narrow"
    if decision == "content" and observation.conclusion != "success":
        if observation.push == "push-2":
            refusals.insert(0, "the observed candidate is red: `ci-record-close` is refused even if the process that watched it has exited")
        elif not set(observation.failure_classes) <= BENIGN_PUSH_1_FAILURES:
            refusals.insert(0, "the observed first push is red outside the expected snapshot-staleness set: the old phase-10 continuation is refused")
    return {
        "schema": "vernier.close_restart_plan/1",
        "action": action,
        "input_problems": problems,
        "correct_phase_now": correct_now,
        "resume_after_content_at": resume_after_content,
        "restart_kind_after_content": restart_kind,
        "observation": {
            "push": observation.push,
            "status": observation.status,
            "conclusion": observation.conclusion,
            "failure_classes": list(observation.failure_classes),
            "decision": decision,
        },
        "interrupted_at": interrupted_at,
        "repair_paths": sorted(repair_paths),
        "immutable_repair_paths": frozen_hits,
        "records_stale_from_the_repair": repair_stale,
        "terminal_close_records_not_counted": [key for key in impact["stale"] if key in TERMINAL_CLOSE_RECORDS],
        "records_already_stale": sorted(already_effective),
        "terminal_records_already_stale_not_counted": sorted(set(already_stale) - set(already_effective)),
        "records_in_the_retake_closure": stale_closure,
        "retake_phases_after_content": redo,
        "phases_from_resume": phases_after_repair if action == "return-to-content" else (_phases_from(interrupted_at) if action == "continue-close-order" and not problems else []),
        "pushes_after_repair": pushes_after_repair,
        "new_snapshot_push_required": "push-1" in pushes_after_repair,
        "refusals": refusals,
        "immutable_inputs_never_edited": list(immutable),
    }


# --- controls --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RestartControl:
    key: str
    observation: RunObservation
    repair_paths: tuple[str, ...]
    already_stale: tuple[str, ...]
    expect: tuple[str, ...]


CONTROLS: tuple[RestartControl, ...] = (
    RestartControl(
        "unfinished-run-waits",
        RunObservation("push-1", "in_progress", None),
        (),
        (),
        ("'action': 'wait'",),
    ),
    RestartControl(
        "expected-only-red-push-1-continues",
        RunObservation("push-1", "completed", "failure", (EXPECTED_SNAPSHOT_STALENESS,)),
        (),
        (),
        ("'action': 'continue-close-order'", "'correct_phase_now': 'ci-runs-record'"),
    ),
    RestartControl(
        "unknown-red-push-1-returns-to-content",
        RunObservation("push-1", "completed", "failure", (UNKNOWN_DEFECT,)),
        (),
        (),
        ("'action': 'return-to-content'", "'correct_phase_now': 'content'"),
    ),
    RestartControl(
        "red-candidate-returns-to-content",
        RunObservation("push-2", "completed", "failure", (EXPECTED_SNAPSHOT_STALENESS,)),
        (),
        (),
        ("'action': 'return-to-content'",),
    ),
    RestartControl(
        "narrow-repair-resumes-at-the-run-record",
        RunObservation("push-2", "completed", "failure", (CONTENT_DEFECT,)),
        ("scripts/anything.py",),
        (),
        ("'resume_after_content_at': 'ci-runs-record'", "'restart_kind_after_content': 'narrow'"),
    ),
    RestartControl(
        "w15-shaped-repair-is-wide-and-resumes-before-push-1",
        W15_SHAPED_OBSERVATION,
        W15_SHAPED_REPAIR_PATHS,
        W15_SHAPED_STALE,
        ("'resume_after_content_at': 'space-stats'", "'new_snapshot_push_required': True", "waiver-owner-package"),
    ),
    RestartControl(
        "a-decision-entry-in-the-repair-moves-the-resume-to-the-page-accounts",
        W15_SHAPED_OBSERVATION,
        (*W15_SHAPED_REPAIR_PATHS, "docs/DECISIONS.md"),
        W15_SHAPED_STALE,
        ("'resume_after_content_at': 'paper-read-accounts'",),
    ),
)


def control_failures() -> list[str]:
    out = []
    for control in CONTROLS:
        plan = restart_plan(
            control.observation,
            repair_paths=control.repair_paths,
            already_stale=control.already_stale,
            immutable=(),
        )
        rendered = repr(plan)
        for want in control.expect:
            if want not in rendered:
                out.append(f"control `{control.key}` did not fire: no plan rendering contains {want!r}")
    return out


# --- scratch rehearsal -----------------------------------------------------------------------------

_GIT_ENV = {
    "GIT_AUTHOR_NAME": "close-restart-rehearsal",
    "GIT_AUTHOR_EMAIL": "rehearsal@example.invalid",
    "GIT_COMMITTER_NAME": "close-restart-rehearsal",
    "GIT_COMMITTER_EMAIL": "rehearsal@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
}
SYNTHETIC = "SYNTHETIC close-restart rehearsal placeholder; not a record of anything\n"


def _git(cwd: Path, *argv: str) -> str:
    env = {**os.environ, **_GIT_ENV, "HOME": str(cwd)}
    return subprocess.run(["git", *argv], cwd=cwd, capture_output=True, text=True, check=True, env=env).stdout.strip()


def _synthetic_phase(work: Path, bare: Path, branch: str, phase: cc.Phase, label: str) -> bool:
    """Do the bookkeeping of one phase in scratch: push if it pushes, commit placeholder writes."""
    if phase.push:
        _git(work, "push", "-q", "origin", f"HEAD:{branch}")
    paths = sorted({cc._bare(write) for write in phase.writes})
    for rel in paths:
        path = work / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(SYNTHETIC + label + "\n")
    if paths:
        _git(work, "add", "-A")
        _git(work, "commit", "-q", "-m", label)
    return bool(paths)


def rehearse_wide_restart() -> dict[str, Any]:
    """Scratch end-to-end restart: interruption, refusal, content repair, wide re-entry, three pushes.

    No command of the real order is run. Every file is a placeholder. The rehearsal exists to
    make the control flow executable: the red observation is not allowed through phase 10, the
    repair is committed as content, and the planner's first retake phase is followed through a
    new push-1, push-2 and push-3 on a scratch remote.
    """
    with tempfile.TemporaryDirectory(prefix="vernier-close-restart-") as tmp:
        root = Path(tmp)
        bare, work = root / "remote.git", root / "work"
        branch = "scratch"
        _git(root, "init", "-q", "--bare", "-b", branch, str(bare))
        _git(root, "clone", "-q", str(bare), str(work))
        (work / "README").write_text(SYNTHETIC)
        _git(work, "add", "README")
        _git(work, "commit", "-q", "-m", "synthetic content before the interrupted close")
        _git(work, "push", "-q", "origin", f"HEAD:{branch}")

        keys = [p.key for p in cc.ORDER]
        interruption = keys.index("ci-runs-record")
        initial_phases: list[str] = []
        for phase in cc.ORDER[1:interruption]:  # content itself is the seed commit
            label = f"interrupted close: {phase.key} (synthetic)"
            if _synthetic_phase(work, bare, branch, phase, label) or phase.push:
                initial_phases.append(phase.key)
        before = _git(work, "rev-parse", "HEAD")
        remote_before = _git(bare, "rev-parse", branch)

        first = restart_plan(
            W15_SHAPED_OBSERVATION,
            repair_paths=W15_SHAPED_REPAIR_PATHS,
            already_stale=W15_SHAPED_STALE,
            immutable=(),
        )
        if first["action"] != "return-to-content" or first["correct_phase_now"] != "content":
            raise AssertionError(f"the w15-shaped observation did not send the restart to content: {first}")
        if _git(work, "rev-parse", "HEAD") != before or _git(bare, "rev-parse", branch) != remote_before:
            raise AssertionError("planning the refusal moved a commit or the scratch remote")

        for rel in W15_SHAPED_REPAIR_PATHS:
            path = work / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(SYNTHETIC + "synthetic content repair\n")
        _git(work, "add", "-A")
        _git(work, "commit", "-q", "-m", "content: repair the red validation defects (synthetic)")

        plan = restart_plan(
            W15_SHAPED_OBSERVATION,
            repair_paths=W15_SHAPED_REPAIR_PATHS,
            already_stale=W15_SHAPED_STALE,
            immutable=(),
        )
        resume = str(plan["resume_after_content_at"])
        if resume != "space-stats" or not plan["new_snapshot_push_required"]:
            raise AssertionError(f"the w15-shaped repair did not resume widely before push-1: {plan}")
        walked: list[str] = []
        pushes = 0
        owner_before_push = False
        for phase in cc.ORDER[keys.index(resume) :]:
            if phase.key == "push-1" and "waiver-owner-package" in walked:
                owner_before_push = True
            label = f"restarted close: {phase.key} (synthetic)"
            _synthetic_phase(work, bare, branch, phase, label)
            walked.append(phase.key)
            pushes += int(phase.push)
        clean = not _git(work, "status", "--porcelain")
        head_is_remote = _git(work, "rev-parse", "HEAD") == _git(bare, "rev-parse", branch)
        if not clean or not head_is_remote or not owner_before_push:
            raise AssertionError(f"scratch restart did not end clean on its remote: clean={clean} remote={head_is_remote} owner_before_push={owner_before_push}")
        return {
            "interrupted_after_phases": initial_phases,
            "refusal_left_head_and_remote_unmoved": True,
            "resume_after_content_at": resume,
            "walked_after_repair": walked,
            "pushes_after_repair": pushes,
            "total_pushes_including_interrupted_push_1": pushes + 1,
            "waiver_owner_package_before_new_push_1": owner_before_push,
            "ended_clean_on_scratch_remote": clean and head_is_remote,
        }


# --- page ------------------------------------------------------------------------------------------


def render() -> str:
    w15 = restart_plan(
        W15_SHAPED_OBSERVATION,
        repair_paths=W15_SHAPED_REPAIR_PATHS,
        already_stale=W15_SHAPED_STALE,
        immutable=(),
    )
    w15_with_entry = restart_plan(
        W15_SHAPED_OBSERVATION,
        repair_paths=(*W15_SHAPED_REPAIR_PATHS, "docs/DECISIONS.md"),
        already_stale=W15_SHAPED_STALE,
        immutable=(),
    )
    lines = [
        "# Restarting an interrupted close",
        "",
        "Generated by `python3 scripts/close_restart.py render --write`; do not edit. It is a control-flow artifact, not a measurement: no hosted run is read here, no close is restarted, and no failure is classified by this file.",
        "",
        "## Decision rules",
        "",
        "| Observation or repair | Safe decision | Why |",
        "|---|---|---|",
    ]
    lines += [f"| {a} | `{b}` | {c} |" for a, b, c in DECISION_RULES]
    lines += [
        "",
        "`completed` is never sufficient. The old failure mode was a poller that stopped waiting when the run completed and then continued the order without deciding whether the redness was only the first push's expected snapshot staleness. The safe controller requires the controlled failure classes above; an unknown class is a content defect for control-flow purposes.",
        "",
        "## The w15-shaped case, abstractly",
        "",
        "The w15-shaped input is a completed red run of `push-1` whose classes contain expected snapshot staleness, stale generated artifacts and a clean-environment defect, with `waiver-owner-package` already stale. Given a repair touching the close rehearsal and its test, the planner says:",
        "",
        f"- correct phase now: `{w15['correct_phase_now']}`",
        f"- resume after the content repair at: `{w15['resume_after_content_at']}`",
        f"- restart kind: `{w15['restart_kind_after_content']}`",
        f"- a new snapshot push is required: `{str(w15['new_snapshot_push_required']).lower()}`",
        f"- retake phases after content: {', '.join(f'`{p}`' for p in w15['retake_phases_after_content'])}",
        "",
        f"If the same repair also writes the decision log — as an openly recorded process repair ordinarily does — the computed first retake moves earlier, to `{w15_with_entry['resume_after_content_at']}`. That difference is the point of the design: the restart phase is computed from the actual repair diff, never memorized from the last failure.",
        "",
        "The concrete w15 restart therefore has two separable answers. The correct phase *now* is `content`, because the red run contains real defects. The correct phase *after* those repairs is the earliest phase this planner computes from the paths actually changed; the owner package is then retaken in its own phase after the rehearsals and before the next first push. The names of real defects are deliberately not encoded as verdicts. They are inputs to the planner; the artifact's claim is the control rule, not a diagnosis.",
        "",
        "## Immutable inputs",
        "",
        "A repair path that hits any of these is refused. The list is read from the two frozen locks at render time; the archive glob is added because those objects are content-addressed and an edited object is no longer the object its name and manifest describe.",
        "",
    ]
    lines += [f"- `{path}`" for path in frozen_input_patterns(_ROOT)]
    lines += [
        "",
        "## Refusals",
        "",
    ]
    lines += [f"- {line}." for line in REFUSALS]
    lines += [
        "",
        "## Scratch rehearsal",
        "",
        "`python3 scripts/close_restart.py rehearse` builds a bare scratch remote and work clone, walks a synthetic close to the run-record interruption, plans the w15-shaped red observation without moving HEAD or the remote, commits a synthetic content repair, and then follows the planner's resume phase through a new `push-1`, `push-2` and `push-3`. It writes placeholders only. The test suite holds that the waiver owner package is walked before the new first push and that the final scratch HEAD is on the scratch remote.",
        "",
        "## Limits",
        "",
        "- The planner does not parse a GitHub log. A person or a separate classifier supplies the controlled failure classes; absence of classification is not the expected-red class. Its shell exit status is zero only for `continue-close-order`; waiting, returning to content and refusals are nonzero even when the plan printed cleanly.",
        "- Path impact is deliberately conservative. It can say a record is stale because a path it reads changed; it cannot prove that the bytes changed the record.",
        "- A narrow restart at `ci-runs-record` is not a shortcut around the ledger. The red run is still recorded and ledgered, and the checklist/audit artifacts the ledger moves are retaken, before a new privacy absence record.",
        "- This artifact changes no owner decision, scientific result, label, membership file, registered record or frozen input.",
        "",
    ]
    return "\n".join(lines)


# --- command line ----------------------------------------------------------------------------------


def _write_or_check(root: Path, write: bool) -> int:
    expected = render()
    path = root / DOC
    if write:
        path.write_text(expected)
        print(f"close-restart: wrote {DOC}")
        return 0
    if not path.is_file() or path.read_text() != expected:
        print(f"close-restart: {DOC} is not what `python3 scripts/close_restart.py render --write` writes now")
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    sub.add_parser("rehearse")
    render_parser = sub.add_parser("render")
    group = render_parser.add_mutually_exclusive_group()
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    plan_parser = sub.add_parser("plan")
    plan_parser.add_argument("--push", required=True, choices=("push-1", "push-2"))
    plan_parser.add_argument("--status", required=True)
    plan_parser.add_argument("--conclusion")
    plan_parser.add_argument("--failure-class", action="append", default=[], choices=FAILURE_CLASSES)
    plan_parser.add_argument("--repair-path", action="append", default=[])
    plan_parser.add_argument("--already-stale", action="append", default=[], choices=cc.ALL_RECORDS)
    plan_parser.add_argument("--interrupted-at", default="ci-runs-record", choices=[p.key for p in cc.ORDER])
    args = parser.parse_args(argv)

    if args.command == "check":
        problems = control_failures()
        if _write_or_check(_ROOT, write=False):
            problems.append("page")
        for problem in problems:
            print(f"close-restart: {problem}")
        print("close-restart check: " + ("FAIL" if problems else "pass"))
        return 1 if problems else 0
    if args.command == "render":
        return _write_or_check(_ROOT, write=args.write)
    if args.command == "rehearse":
        found = rehearse_wide_restart()
        print("close-restart-rehearsal: SYNTHETIC. No command of the real order ran; no record of this checkout was read or written.")
        print(
            "close-restart-rehearsal: the w15-shaped red observation was refused back to content; "
            f"after the synthetic repair the walk resumed at `{found['resume_after_content_at']}`, "
            f"made {found['pushes_after_repair']} pushes, and ended clean on the scratch remote."
        )
        print(
            "close-restart-rehearsal: "
            f"waiver owner package before the new push-1: {'yes' if found['waiver_owner_package_before_new_push_1'] else 'NO'}; "
            f"phases: {', '.join(found['walked_after_repair'])}."
        )
        return 0
    observation = RunObservation(args.push, args.status, args.conclusion, tuple(args.failure_class))
    plan = restart_plan(
        observation,
        repair_paths=args.repair_path,
        already_stale=args.already_stale,
        interrupted_at=args.interrupted_at,
    )
    print(json.dumps(plan, indent=2, sort_keys=True))
    # Shell-safe by default: only an explicit continuation of the close order is success. Waiting,
    # going back to content and every refusal are nonzero even though the plan itself was produced.
    return 0 if plan["action"] == "continue-close-order" else 1


if __name__ == "__main__":
    sys.exit(main())
