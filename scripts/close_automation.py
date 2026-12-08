"""Operate the close without turning a finished red hosted run into a green one.

    python3 scripts/close_automation.py recovery-plan             # offline: the order after a red candidate
    python3 scripts/close_automation.py run-snapshots --branch B  # NETWORK: the snapshot phase, resumable; publishes nothing
    python3 scripts/close_automation.py run-phase10 --branch B    # NETWORK: the post-snapshot privacy tail, resumable
    python3 scripts/close_automation.py close-candidate --branch B  # NETWORK: the candidate/closed-head tail, resumable

The wave-15 close was continued by a temporary shell script whose polling loop stopped when a
run's status became `completed`, without looking at its conclusion. That is correct only as a
readiness check for the first pushed head, whose red run is expected and must be ledgered; it
is never evidence that a candidate may be closed. This module makes the distinction explicit:

- `classify_run` returns `green` only for status `completed` *and* conclusion `success`;
- every other completed conclusion, including a missing one, is terminal `red` for that poll;
- a red candidate is not passed to `make ci-record-close`. The automation records the red run
  in its state and stops with the exact forward-recovery order of `scripts/close_runs.py`,
  plus the operational push-admission gates that model does not write:
  fix first, then the run record, the red ledger, the ledger-dependent audit retake,
  the offline run-order gate, the checklist regeneration, a new absence record, a new stamp,
  the executable push freshness gate, and only then a new candidate push. A wide content fix
  restarts the whole close order instead.

State is written atomically under `.git/close-automation-state.json` before each step and after
it. An interruption therefore leaves a precise in-progress record rather than a shell script
whose position is unknowable. A later `resume` refuses unrelated work, rolls back only the
step's declared generated files when the interrupted head is still checked out, recognizes the
automation's own already-made commit, and reruns the idempotent close command when interruption
happened inside it. It never deletes a commit and never force-pushes: a pushed red candidate
remains history and is repaired forward, in the order above.

This is operational tooling. It writes no scientific result and does not weaken the underlying
gates: every generated artifact is still produced and checked by the same `make` commands.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ci_record_close as crc  # noqa: E402
import close_chain as cc  # noqa: E402
import close_runs as cr  # noqa: E402
import snapshot_fixed_point as sfp  # noqa: E402

COMPLETED = "completed"
SUCCESS = "success"
GREEN = "green"
RED = "red"
UNFINISHED = "unfinished"
STATE_SCHEMA = "vernier.close-automation/1"
STATE_NAME = "close-automation-state.json"
POLL_SECONDS = 60.0

Probe = Callable[[str], Mapping[str, Any]]
Runner = Callable[[Path, tuple[str, ...]], subprocess.CompletedProcess[str]]
Sleep = Callable[[float], None]
Clock = Callable[[], float]
Say = Callable[[str], None]


class Refusal(Exception):
    """The automation stops before doing the next thing. `reasons` are operator-facing."""

    def __init__(self, reasons: Sequence[str]):
        self.reasons = list(reasons)
        super().__init__("; ".join(self.reasons))


class RedCandidate(Refusal):
    """The pushed candidate finished red. It is not closed; recovery is forward-only."""

    def __init__(self, run: "HostedRun", recovery: Sequence[str], wide_recovery: Sequence[str]):
        self.run = run
        self.recovery = tuple(recovery)
        self.wide_recovery = tuple(wide_recovery)
        super().__init__(
            [
                f"run {run.run_id} of the candidate concluded `{run.conclusion}`: a red candidate is not closed; "
                "repair forward in the recovery order printed by `recovery-plan`"
            ]
        )


@dataclass(frozen=True)
class HostedRun:
    run_id: int
    status: str | None
    conclusion: str | None


@dataclass(frozen=True)
class WaitReport:
    outcome: str
    run: HostedRun


@dataclass(frozen=True)
class Step:
    key: str
    commands: tuple[tuple[str, ...], ...] = ()
    writes: tuple[str, ...] = ()
    commit_message: str | None = None
    kind: str = "commands"  # commands, close-command, push


def hosted_run(payload: Mapping[str, Any]) -> HostedRun:
    """One run object from GitHub, validated enough that a missing conclusion cannot pass."""
    try:
        run_id = int(payload["id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise Refusal(["a hosted-run answer has no integer `id`; it is not evidence of success"]) from exc
    status = payload.get("status")
    conclusion = payload.get("conclusion")
    if status is not None and not isinstance(status, str):
        raise Refusal(["a hosted-run answer has a non-string `status`; it is not evidence of success"])
    if conclusion is not None and not isinstance(conclusion, str):
        raise Refusal(["a hosted-run answer has a non-string `conclusion`; it is not evidence of success"])
    return HostedRun(run_id, status, conclusion)


def newest_run(probe: Mapping[str, Any]) -> HostedRun | None:
    """The probe's newest row. Rows are already newest-first in `ci_record_close.probe_github`."""
    rows = probe.get("runs")
    if rows is None:
        raise Refusal(["the probe did not read the hosted runs; absence of evidence is not success"])
    if not isinstance(rows, list):
        raise Refusal(["the probe's `runs` is not a list; it is not evidence of success"])
    if not rows:
        return None
    first = rows[0]
    if not isinstance(first, Mapping):
        raise Refusal(["the probe's newest run is not an object; it is not evidence of success"])
    return hosted_run(first)


def classify_run(run: HostedRun) -> str:
    """Exactly one conclusion is green. `completed` alone is only the end of a run."""
    if run.status != COMPLETED:
        return UNFINISHED
    if run.conclusion == SUCCESS:
        return GREEN
    return RED


def wait_for_hosted_run(
    probe_once: Callable[[], Mapping[str, Any]],
    *,
    timeout_minutes: float,
    poll_seconds: float = POLL_SECONDS,
    sleep: Sleep = time.sleep,
    monotonic: Clock = time.monotonic,
) -> WaitReport:
    """Poll until the newest run ends. Green means exactly completed+success; red is terminal."""
    deadline = monotonic() + timeout_minutes * 60.0
    while True:
        run = newest_run(probe_once())
        if run is not None:
            outcome = classify_run(run)
            if outcome in (GREEN, RED):
                return WaitReport(outcome, run)
        if monotonic() >= deadline:
            where = f"run {run.run_id} is still `{run.status}`" if run else "no run is listed"
            raise Refusal([f"the hosted run did not finish within {timeout_minutes} minute(s): {where}"])
        sleep(poll_seconds)


def _with_operational_gates(keys: Sequence[str]) -> tuple[str, ...]:
    """Close-run keys plus the operational admission steps the pure run model does not write.

    The model in `close_runs` proves hosted-run and ledger causality, and the ledger-moved
    procedural artifacts are first-class phases of it. These additional keys are local, offline
    ordering obligations: prove generated-record freshness before either final push.
    """
    out: list[str] = []
    for key in keys:
        if key == "push-2":
            out.append("push-2-freshness-gate")
        if key == "push-3":
            out.append("push-3-freshness-gate")
        out.append(key)
    return tuple(out)


def recovery_order(*, wide_fix: bool = False) -> tuple[str, ...]:
    """The forward order after a red candidate, including operational no-write/admission gates.

    Narrow fix: repair content, then retake the run record, red ledger and the two procedural
    artifacts the ledger moves before a new absence record or candidate exists. Wide fix: the
    whole close order starts again, including push-1.
    The red candidate itself is never rolled back out of the pushed history.
    """
    close_tail = (
        "ci-record-close",
        "ci-record-close-stamp",
        "push-3",
        "closed",
    )
    if wide_fix:
        return _with_operational_gates(tuple(p.key for p in cc.ORDER))
    return _with_operational_gates(
        (
            "fix",
            "ci-runs-record",
            "ci-red-ledger",
            "close-verifier-adversarial-audit-after-ledger",
            "close-runs-settled",
            "close-integration-checklist",
            "privacy-absence",
            "paper-stamp",
            "push-2",
            *close_tail,
        )
    )


SNAPSHOT_COMMIT_MESSAGE = "integration: retake publish plan and availability snapshot"


def snapshot_steps(branch: str, remote: str) -> tuple[Step, ...]:
    """The close order's snapshot phase as one atomic, resumable operation.

    The conceptual close order already says `make space && make hf-plan && make availability`
    and one commit of the four snapshot files. This is the operational form of that sentence:
    the fixed-point check runs after both probes and before anything is committed, the commit
    is exactly the four files (or is refused by `_commit_exact`), and a second check runs after
    it. The checks also ask the remote for the branch head, so a push racing either probe is
    red rather than silently baked into the snapshots. No step contacts the Hub for
    publication; the probes are read-only observations.
    """
    fixed = (
        "python3",
        "scripts/snapshot_fixed_point.py",
        "--branch",
        branch,
        "--remote",
        remote,
    )
    return (
        Step(
            "snapshots",
            (
                ("make", "space"),
                ("make", "hf-plan"),
                ("make", "availability"),
                (*fixed, "--check-precommit"),
            ),
            (*cc.PLAN, *cc.AVAILABILITY),
            SNAPSHOT_COMMIT_MESSAGE,
        ),
        Step(
            "snapshot-byte-fixed-point",
            ((*fixed, "--check-postcommit"),),
        ),
    )


def pushed_head_errors(repo: Path, branch: str, remote: str) -> list[str]:
    """Why local HEAD is not exactly the branch head the remote serves."""
    return sfp.pushed_head_errors(repo, branch, remote)


def phase10_steps(
    branch: str,
    *,
    remote: str,
    also: Sequence[str],
    head_shas: Sequence[str],
    runs: int,
    include_owner_dossier: bool = True,
) -> tuple[Step, ...]:
    """The post-snapshot close tail as idempotent automation steps.

    Publish-plan continuity and then the owner dossier are regenerated in an initial or wide
    pass, in exactly the dependency order the dossier hash-pins; the held-run packet gate is a
    no-write precondition because the dossier byte-pins the rehearsal, packet and rendering.
    In a narrow red-candidate recovery all three must already be current; the steps are then
    no-write gates, because silently regenerating either downstream record would mean the repair
    was not the narrow repair the operator classified.
    The ledger-dependent close checklist and adversarial audit are regenerated immediately after
    the ledger in both passes, before the privacy tail; the two pushes are separately behind
    `close-push-check` admission gates.
    The ledger step itself is the strict tail in order: a whole-listing live observation at
    the content head, then the offline copy from the run record, then the strict ledger gate,
    all before the ledger/page commit that the strict horizon must see as record-only.
    """
    observe = ["make", "ci-runs-all", f"BRANCH={branch}", f"RUNS={runs}"]
    if also:
        observe.append(f"ALSO={' '.join(sorted(set(also)))}")
    if head_shas:
        observe.append(f"HEAD_SHA={' '.join(head_shas)}")
    heldrun_gate = Step(
        "held-run-history-rehearsal-current",
        (("make", "check-ci-held-owner-packet"),),
        kind="commands",
    )
    owner_steps: tuple[Step, ...]
    if include_owner_dossier:
        owner_steps = (
            heldrun_gate,
            Step(
                "hf-plan-continuity",
                (
                    ("make", "hf-plan-continuity"),
                    ("make", "check-hf-plan-continuity", "FRESH=1"),
                ),
                cc.CONTINUITY,
                "integration: retake publish-plan continuity after snapshots",
            ),
            Step(
                "owner-decision-dossier",
                (("make", "owner-decision-dossier"),),
                cc.OWNER_DOSSIER,
                "integration: retake owner decision dossier after snapshots",
            ),
        )
    else:
        owner_steps = (
            heldrun_gate,
            Step(
                "hf-plan-continuity-current",
                (("make", "check-hf-plan-continuity", "FRESH=1"),),
                kind="commands",
            ),
            Step(
                "owner-decision-dossier-current",
                (("make", "check-owner-decision-dossier"),),
                kind="commands",
            ),
        )
    return (
        *owner_steps,
        Step(
            "ci-runs-record",
            (tuple(observe), ("make", "ci-runs-status")),
            (cc.RUN_RECORD[0], cc.RUN_RECORD[1], cc.HANDOFF),
            "integration: retake run record after pushed-head runs finish",
        ),
        Step(
            "ci-red-ledger",
            (
                ("make", "ci-red-history-observe"),
                ("make", "ci-red-history"),
                ("make", "check-ci-red-history", "STRICT=1"),
            ),
            (cc.LEDGER[0], cc.LEDGER[1]),
            "integration: observe and ledger pushed red runs",
        ),
        Step(
            "close-verifier-adversarial-audit-after-ledger",
            (("make", "close-verifier-adversarial-audit"),),
            cc.ADVERSARIAL_AUDIT,
            "integration: retake adversarial close audit after red ledger",
        ),
        Step("close-runs-settled", (("make", "close-runs-preclose"),)),
        Step(
            "close-integration-checklist",
            (("make", "close-integration-checklist"),),
            (cc.CHECKLIST[0], cc.CHECKLIST[1]),
            "integration: regenerate close-integration checklist of the settled ledger",
        ),
        Step(
            "privacy-absence",
            (("make", "privacy-record-absence"),),
            (cc.ABSENCE,),
            "integration: record privacy absence for candidate",
        ),
        Step(
            "paper-stamp",
            (("make", "paper-tables"),),
            (cc.STAMP,),
            "integration: stamp paper candidate",
        ),
        Step(
            "push-2-freshness-gate",
            (("make", "close-push-check", "PUSH=push-2"),),
            kind="commands",
        ),
        Step("push-2", (("git", "push", remote, f"HEAD:refs/heads/{branch}"),), kind="push"),
    )


def closed_head_commands() -> tuple[tuple[str, ...], ...]:
    """The offline closed-head checks, parsed from the close-chain authority rather than copied."""
    return tuple(tuple(shlex.split(part.strip())) for part in cc.CLOSED.command.split("&&"))


def candidate_steps(branch: str, *, remote: str, wait_minutes: float) -> tuple[Step, ...]:
    """The candidate/closed-head tail. The close command is idempotent and is never called for a red candidate."""
    return (
        Step(
            "ci-record-close",
            (("make", "ci-record-close", f"WAIT={wait_minutes}"),),
            (cc.RUN_RECORD[0], cc.RUN_RECORD[1], cc.HANDOFF, cc.STAMP),
            kind="close-command",
        ),
        Step(
            "push-3-freshness-gate",
            (("make", "close-push-check", "PUSH=push-3"),),
            kind="commands",
        ),
        Step("push-3", (("git", "push", remote, f"HEAD:refs/heads/{branch}"),), kind="push"),
        Step("closed", closed_head_commands()),
    )


def _git(repo: Path, *argv: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *argv], capture_output=True, text=True)
    if done.returncode != 0:
        raise Refusal([f"git {' '.join(argv)} failed: {(done.stderr or done.stdout).strip()}"])
    return done.stdout.strip()


def _git_ok(repo: Path, *argv: str) -> bool:
    return subprocess.run(["git", "-C", str(repo), *argv], capture_output=True, text=True).returncode == 0


def _git_dir(repo: Path) -> Path:
    raw = _git(repo, "rev-parse", "--git-dir")
    path = Path(raw)
    return path if path.is_absolute() else (repo / path).resolve()


def state_path(repo: Path) -> Path:
    return _git_dir(repo) / STATE_NAME


def write_state(path: Path, state: Mapping[str, Any]) -> None:
    """Atomically replace the automation state; a crash cannot leave half a JSON object."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(state, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def load_state(repo: Path, branch: str) -> dict[str, Any]:
    path = state_path(repo)
    head = _git(repo, "rev-parse", "HEAD")
    if not path.is_file():
        return {
            "schema": STATE_SCHEMA,
            "branch": branch,
            "created_head": head,
            "steps": {},
            "red_candidates": [],
            "cycle": 1,
            "completed_cycles": [],
        }
    try:
        state = json.loads(path.read_text())
    except ValueError as exc:
        raise Refusal([f"{path} is not valid JSON; inspect or remove it deliberately"]) from exc
    if not isinstance(state, dict) or state.get("schema") != STATE_SCHEMA:
        raise Refusal([f"{path} is not a {STATE_SCHEMA} state file; not guessing at it"])
    if state.get("branch") != branch:
        raise Refusal([f"the close-automation state is for `{state.get('branch')}`, not `{branch}`"])
    state.setdefault("steps", {})
    state.setdefault("red_candidates", [])
    state.setdefault("cycle", 1)
    state.setdefault("completed_cycles", [])
    return state


def _step_done(state: Mapping[str, Any], key: str) -> bool:
    """Whether this recovery cycle, not merely some earlier candidate cycle, finished `key`."""
    row = state.get("steps", {}).get(key, {})
    return bool(row.get("done")) and row.get("cycle", state.get("cycle", 1)) == state.get("cycle", 1)


def subprocess_runner(repo: Path, argv: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(argv), cwd=repo, capture_output=True, text=True)


def _tracked_dirty(repo: Path) -> list[str]:
    return [line for line in _git(repo, "diff", "--name-only", "HEAD", "--").splitlines() if line]


def _untracked(repo: Path) -> list[str]:
    return [line for line in _git(repo, "ls-files", "--others", "--exclude-standard").splitlines() if line]


def _changed(repo: Path) -> list[str]:
    return sorted(set(_tracked_dirty(repo)) | set(_untracked(repo)))


def _commit_exact(repo: Path, writes: Sequence[str], message: str) -> str | None:
    """Commit exactly `writes` if they differ; return the new head, or None when there is nothing."""
    changed = _changed(repo)
    unexpected = sorted(set(changed) - set(writes))
    if unexpected:
        raise Refusal([f"the step changed files outside its declared writes ({', '.join(unexpected[:5])}); nothing is committed"])
    interesting = sorted(set(changed) & set(writes))
    if not interesting:
        return None
    _git(repo, "add", "--", *writes)
    if _git_ok(repo, "diff", "--cached", "--quiet", "--"):
        return None
    _git(repo, "commit", "-q", "-m", message, "--", *writes)
    return _git(repo, "rev-parse", "HEAD")


def _restore_writes(repo: Path, head: str, writes: Sequence[str]) -> None:
    """Restore only declared generated files to the step's starting head; delete only files absent there."""
    for path in writes:
        if _git_ok(repo, "cat-file", "-e", f"{head}:{path}"):
            _git(repo, "checkout", head, "--", path)
        else:
            target = repo / path
            if target.exists() or target.is_symlink():
                target.unlink()


def _own_commit_completed(repo: Path, start_head: str, writes: Sequence[str], message: str) -> bool:
    """Whether interruption happened after this automation's exact commit but before state write."""
    if _changed(repo):
        return False
    count = _git(repo, "rev-list", "--count", f"{start_head}..HEAD")
    if count != "1":
        return False
    if _git(repo, "log", "-1", "--format=%B", "HEAD").strip() != message.strip():
        return False
    changed = set(_git(repo, "diff", "--name-only", start_head, "HEAD", "--").splitlines())
    return changed == set(writes)


class CloseAutomation:
    """The operational controller. All destructive ambiguity is a refusal, never a guess."""

    def __init__(
        self,
        repo: Path,
        branch: str,
        *,
        runner: Runner = subprocess_runner,
        prober: Probe = crc.probe_github,
        sleep: Sleep = time.sleep,
        monotonic: Clock = time.monotonic,
        say: Say = print,
    ) -> None:
        self.repo, self.branch = repo, branch
        self.runner, self.prober = runner, prober
        self.sleep, self.monotonic, self.say = sleep, monotonic, say

    def _save(self, state: dict[str, Any]) -> None:
        write_state(state_path(self.repo), state)

    def _prepare_step(self, step: Step, state: dict[str, Any], *, resume: bool) -> bool:
        """Resolve an interrupted step. Returns True when it is already complete."""
        progress = state.get("in_progress")
        if not progress:
            return False
        if progress.get("step") != step.key:
            raise Refusal([f"the close-automation state is interrupted in `{progress.get('step')}`, not `{step.key}`; resume from the first incomplete step"])
        start_head = str(progress.get("head"))
        head = _git(self.repo, "rev-parse", "HEAD")
        if step.commit_message and _own_commit_completed(self.repo, start_head, step.writes, step.commit_message):
            self.say(f"{step.key}: interrupted after its commit; accepting the exact commit and continuing")
            return True
        if step.kind == "close-command" and not _tracked_dirty(self.repo):
            self.say(f"{step.key}: interrupted inside the idempotent close command; rerunning it")
            return False
        if head != start_head:
            raise Refusal([f"{step.key} was interrupted at {start_head[:12]}, but HEAD is {head[:12]}; inspect the commits deliberately"])
        changed = _changed(self.repo)
        if not changed:
            return False  # interruption before the command wrote anything: rerun it
        unexpected = sorted(set(changed) - set(step.writes))
        if unexpected:
            raise Refusal([f"{step.key} was interrupted with unrelated changes ({', '.join(unexpected[:5])}); the automation will not remove them"])
        if not resume:
            raise Refusal([f"{step.key} was interrupted with generated files still written; rerun with `--resume` to restore only {list(step.writes)} and retry"])
        _restore_writes(self.repo, start_head, step.writes)
        state.setdefault("interruption_recoveries", []).append({"step": step.key, "restored": list(step.writes), "head": start_head})
        self.say(f"{step.key}: restored only the step's declared generated files; retrying")
        return False

    def _run_step(self, step: Step, state: dict[str, Any], *, resume: bool) -> None:
        already = self._prepare_step(step, state, resume=resume)
        if not already:
            head = _git(self.repo, "rev-parse", "HEAD")
            state["in_progress"] = {"step": step.key, "head": head, "writes": list(step.writes)}
            self._save(state)
            for argv in step.commands:
                done = self.runner(self.repo, argv)
                if done.returncode != 0:
                    detail = (done.stderr or done.stdout).strip()[-600:]
                    state["last_error"] = {"step": step.key, "command": list(argv), "exit": done.returncode, "output": detail}
                    self._save(state)
                    raise Refusal([f"{step.key}: `{' '.join(argv)}` exited {done.returncode}: {detail}"])
            if step.commit_message:
                try:
                    made = _commit_exact(self.repo, step.writes, step.commit_message)
                except Refusal as exc:
                    state["last_error"] = {"step": step.key, "command": ["commit"], "exit": None, "output": "; ".join(exc.reasons)}
                    self._save(state)
                    raise
                if made:
                    self.say(f"{step.key}: committed {made[:12]}")
        state.setdefault("steps", {})[step.key] = {
            "done": True,
            "cycle": state.get("cycle", 1),
            "head": _git(self.repo, "rev-parse", "HEAD"),
        }
        state.pop("in_progress", None)
        state.pop("last_error", None)
        self._save(state)
        self.say(f"{step.key}: done")

    def _run_steps(self, steps: Sequence[Step], *, resume: bool) -> dict[str, Any]:
        state = load_state(self.repo, self.branch)
        if _changed(self.repo) and not state.get("in_progress"):
            raise Refusal(["tracked or untracked files have uncommitted changes; close automation starts only from a committed, exactly known tree"])
        for step in steps:
            if _step_done(state, step.key):
                self.say(f"{step.key}: already done in this close-automation cycle; skipped")
                continue
            self._run_step(step, state, resume=resume)
        return state

    def wait_for_remote_head_run(self, *, timeout_minutes: float, require_success: bool) -> WaitReport:
        """Wait on the branch head visible to GitHub. Red ends the wait as red, never as success."""
        local = _git(self.repo, "rev-parse", "HEAD")

        def once() -> Mapping[str, Any]:
            probe = self.prober(self.branch)
            remote = probe.get("head_sha")
            if probe.get("http_status") != 200 or not isinstance(remote, str):
                raise Refusal([f"GitHub did not answer for `{self.branch}` (HTTP {probe.get('http_status')})"])
            if require_success and remote != local:
                raise Refusal([f"GitHub's head of `{self.branch}` is {remote[:12]}, not local HEAD {local[:12]}; push first"])
            if not require_success and not _git_ok(self.repo, "merge-base", "--is-ancestor", remote, local):
                raise Refusal([f"GitHub's head of `{self.branch}` is {remote[:12]}, which is not an ancestor of local HEAD {local[:12]}; the automation cannot tell which pushed head it is waiting on"])
            return probe

        report = wait_for_hosted_run(
            once,
            timeout_minutes=timeout_minutes,
            sleep=self.sleep,
            monotonic=self.monotonic,
        )
        word = "green" if report.outcome == GREEN else "red"
        self.say(f"hosted run {report.run.run_id}: completed / {report.run.conclusion} ({word})")
        return report

    def run_snapshots(self, *, remote: str = "origin", resume: bool = False) -> dict[str, Any]:
        """Both dated snapshots on the pushed head, one exact commit, then the byte check.

        The pushed-head equality precondition applies only to a fresh start. An interrupted
        step is resumed under the state machine instead: requiring equality there would make a
        correctly made snapshot commit impossible to validate, because that commit is
        deliberately one ahead of the pushed head.
        """
        state = load_state(self.repo, self.branch)
        if not state.get("in_progress") and not _step_done(state, "snapshots"):
            errors = pushed_head_errors(self.repo, self.branch, remote)
            if errors:
                raise Refusal(errors)
        return self._run_steps(snapshot_steps(self.branch, remote), resume=resume)

    def run_phase10(
        self,
        *,
        remote: str = "origin",
        runs: int = 10,
        timeout_minutes: float = 180,
        resume: bool = False,
        wide_restart: bool = False,
    ) -> dict[str, Any]:
        """Wait for the first pushed head to finish, then execute the post-snapshot tail in close-chain order.

        The first head is allowed to be red — usually it is — but the conclusion is recorded and
        the ledger phase is what carries it. No red outcome is relabelled or treated as green.
        """
        state = load_state(self.repo, self.branch)
        if state.get("red_candidates"):
            red_head = str(state["red_candidates"][-1]["head"])
            head = _git(self.repo, "rev-parse", "HEAD")
            if head == red_head:
                raise Refusal(["the red candidate is still HEAD: the recovery order starts with a fix commit before the run record, ledger, absence record or a new candidate push"])
            if not _git_ok(self.repo, "merge-base", "--is-ancestor", red_head, head):
                raise Refusal(["the red candidate is not an ancestor of HEAD: recovery is forward-only; do not reset or rewrite the pushed red head"])
            self.say("wait-push-1: skipped in a red-candidate recovery cycle; the red run that caused it is already finished and recorded in the state")
        elif not _step_done(state, "wait-push-1"):
            report = self.wait_for_remote_head_run(timeout_minutes=timeout_minutes, require_success=False)
            state.setdefault("steps", {})["wait-push-1"] = {
                "done": True,
                "cycle": state.get("cycle", 1),
                "run_id": report.run.run_id,
                "status": report.run.status,
                "conclusion": report.run.conclusion,
                "outcome": report.outcome,
            }
            self._save(state)
        rows = cr.settlement_rows(self.repo)
        if rows.get("violations"):
            raise Refusal([f"close-runs settlement cannot be planned: {rows['violations']}"])
        steps = phase10_steps(
            self.branch,
            remote=remote,
            also=rows.get("also_argument", "").split(),
            head_shas=rows.get("head_sha_argument", "").split(),
            runs=runs,
            include_owner_dossier=not state.get("red_candidates") or wide_restart,
        )
        return self._run_steps(steps, resume=resume)

    def close_candidate(
        self,
        *,
        remote: str = "origin",
        wait_minutes: float = 180,
        resume: bool = False,
    ) -> dict[str, Any]:
        """Close only a candidate whose newest hosted run is completed with conclusion success."""
        state = load_state(self.repo, self.branch)
        if not _step_done(state, "candidate-probe"):
            report = self.wait_for_remote_head_run(timeout_minutes=wait_minutes, require_success=True)
            if report.outcome != GREEN:
                narrow_order = recovery_order()
                wide_order = recovery_order(wide_fix=True)
                red = {
                    "head": _git(self.repo, "rev-parse", "HEAD"),
                    "run_id": report.run.run_id,
                    "conclusion": report.run.conclusion,
                    "narrow_recovery_order": list(narrow_order),
                    "wide_recovery_order": list(wide_order),
                }
                state.setdefault("red_candidates", []).append(red)
                state.setdefault("completed_cycles", []).append(
                    {
                        "cycle": state.get("cycle", 1),
                        "red_candidate": red,
                        "steps": state.get("steps", {}),
                    }
                )
                state["steps"] = {}
                state["cycle"] = int(state.get("cycle", 1)) + 1
                self._save(state)
                raise RedCandidate(report.run, narrow_order, wide_order)
            state.setdefault("steps", {})["candidate-probe"] = {
                "done": True,
                "cycle": state.get("cycle", 1),
                "run_id": report.run.run_id,
                "conclusion": report.run.conclusion,
                "outcome": report.outcome,
            }
            self._save(state)
        return self._run_steps(candidate_steps(self.branch, remote=remote, wait_minutes=wait_minutes), resume=resume)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    sub = parser.add_subparsers(dest="mode", required=True)
    plan = sub.add_parser("recovery-plan", help="offline: print the forward order after a red candidate")
    plan.add_argument("--wide-fix", action="store_true")
    snap = sub.add_parser("run-snapshots", help="NETWORK, read-only probes plus one local commit: the snapshot phase with its byte fixed point")
    snap.add_argument("--branch", required=True)
    snap.add_argument("--remote", default="origin")
    snap.add_argument("--resume", action="store_true", help="restore only the interrupted step's declared generated files and retry")
    for name in ("run-phase10", "close-candidate"):
        p = sub.add_parser(name)
        p.add_argument("--branch", required=True)
        p.add_argument("--remote", default="origin")
        p.add_argument("--timeout-minutes", type=float, default=180.0)
        p.add_argument("--resume", action="store_true", help="restore only the interrupted step's declared generated files and retry")
        if name == "run-phase10":
            p.add_argument("--wide-restart", action="store_true", help="the red candidate was repaired through the whole close order, so regenerate the post-snapshot owner dossier rather than only gate it")
    args = parser.parse_args(argv)
    try:
        if args.mode == "recovery-plan":
            for key in recovery_order(wide_fix=args.wide_fix):
                print(key)
            return 0
        automation = CloseAutomation(args.root, args.branch)
        if args.mode == "run-snapshots":
            automation.run_snapshots(remote=args.remote, resume=args.resume)
        elif args.mode == "run-phase10":
            automation.run_phase10(remote=args.remote, timeout_minutes=args.timeout_minutes, resume=args.resume, wide_restart=getattr(args, "wide_restart", False))
        else:
            automation.close_candidate(remote=args.remote, wait_minutes=args.timeout_minutes, resume=args.resume)
        return 0
    except RedCandidate as exc:
        for reason in exc.reasons:
            print(f"close-automation: RED CANDIDATE: {reason}", file=sys.stderr)
        print("close-automation: recovery order for a narrow fix (no validate-held record moves):", file=sys.stderr)
        for key in exc.recovery:
            print(f"  {key}", file=sys.stderr)
        print("close-automation: if the fix moves a validate-held record, the whole order restarts:", file=sys.stderr)
        for key in exc.wide_recovery:
            print(f"  {key}", file=sys.stderr)
        return 3
    except Refusal as exc:
        for reason in exc.reasons:
            print(f"close-automation: refused: {reason}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
