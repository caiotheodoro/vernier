"""The safe endgame of a real close after pushed heads have gone red.

`close_chain.py` orders records, `close_runs.py` orders hosted runs, `close_restart.py` chooses
the restart phase, and `close_automation.py` is the resumable controller. This module is the
small endgame contract an operator can check before using them together after red pushed heads:

- never restart the retired `/tmp/w15-close-phase10.sh` poller: it treated `completed` as enough;
- compute the restart phase from the run classification and the repair diff, never from memory;
- after a narrow repair, retake the run record, then the red ledger, then the two procedural
  artifacts the ledger moves, then the offline run-order gate, the privacy absence record,
  the paper stamp, and only then push a candidate;
- after a repair that moves validate-held records, restart widely through the whole close order,
  including the post-snapshot owner-dossier retake;
- `ci-record-close` has a green-only gate: the newest candidate run must be both `completed` and
  conclusion `success`. Every other completed conclusion is red, and an unfinished run is not
  evidence either way;
- the closed head is checked only with the offline closed-head commands. Its own push-3 run is
  owed to the next reading because no commit records its own run.

    python3 scripts/close_endgame.py check      # pure controls and this page
    python3 scripts/close_endgame.py rehearse   # scratch git only; nothing here written
    python3 scripts/close_endgame.py render [--write|--check]

This is operational control flow. It reads no network, writes no scientific result, decides no
owner question, and never treats a rehearsal as a real close.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import close_automation as ca  # noqa: E402
import close_chain as cc  # noqa: E402
import close_restart as crst  # noqa: E402
import close_runs as cr  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
DOC = "docs/CLOSE-ENDGAME.md"
LEGACY_POLLER = "/tmp/w15-close-phase10.sh"
FIRST_PUSH_GATE = "wait-finished-and-classified(push-1)"
CANDIDATE_GREEN_GATE = "wait-completed-success(push-2)"
PUSH2_FRESHNESS_GATE = "push-2-freshness-gate"
PUSH3_FRESHNESS_GATE = "push-3-freshness-gate"
CLOSED_CHECKS = "offline-closed-head-checks"
NARROW_TAIL = (
    "ci-runs-record",
    "ci-red-ledger",
    "close-verifier-adversarial-audit-after-ledger",
    "close-runs-settled",
    "close-integration-checklist",
    "privacy-absence",
    "paper-stamp",
    PUSH2_FRESHNESS_GATE,
    "push-2",
    CANDIDATE_GREEN_GATE,
    "ci-record-close",
    "ci-record-close-stamp",
    PUSH3_FRESHNESS_GATE,
    "push-3",
    "closed",
)


# --- the order -------------------------------------------------------------------------------------


def endgame_order(*, wide_fix: bool = False) -> tuple[str, ...]:
    """The forward order after a red candidate, with the two hosted-run gates made explicit.

    `close_automation.recovery_order` is the authority for the phase keys. This function adds no
    phase and removes none; it inserts only the observations that the automation already performs:
    the first pushed head must finish and be classified before its listing is read, and the
    candidate must be completed+success before `ci-record-close` may run.
    """
    keys = ca.recovery_order(wide_fix=wide_fix)
    out: list[str] = []
    for key in keys:
        if wide_fix and key == "ci-runs-record":
            out.append(FIRST_PUSH_GATE)
        if key == "push-2" and PUSH2_FRESHNESS_GATE not in keys:
            out.append(PUSH2_FRESHNESS_GATE)
        if key == "ci-record-close":
            out.append(CANDIDATE_GREEN_GATE)
        if key == "push-3" and PUSH3_FRESHNESS_GATE not in keys:
            out.append(PUSH3_FRESHNESS_GATE)
        out.append(key)
    return tuple(out)


def narrow_tail() -> tuple[str, ...]:
    """The exact narrow endgame tail from the first retaken run record to the closed checks."""
    order = endgame_order()
    return tuple(order[order.index("ci-runs-record") :])


def green_gate_reason(status: str | None, conclusion: str | None) -> str | None:
    """None only for the one green answer. Every other answer is an operator-facing refusal."""
    outcome = ca.classify_run(ca.HostedRun(0, status, conclusion))
    if outcome == ca.GREEN:
        return None
    if outcome == ca.UNFINISHED:
        return f"the candidate run is `{status}`; completion is not yet known, and success written early is not evidence"
    return f"the candidate run completed with conclusion `{conclusion}`; only `success` may be closed"


def legacy_restart_reason(command: str) -> str | None:
    """Refuse the retired shell continuation by name. The safe controller is in this repository."""
    normalized = command.strip()
    if normalized == LEGACY_POLLER or normalized.endswith("w15-close-phase10.sh"):
        return (
            f"{LEGACY_POLLER} is retired: it stopped at `status == completed` without requiring "
            "conclusion `success`; use scripts/close_automation.py after classifying the run"
        )
    return None


def order_control_failures() -> list[str]:
    """Pure controls for the composition itself."""
    out: list[str] = []
    if narrow_tail() != NARROW_TAIL:
        out.append(f"the narrow endgame tail drifted: {narrow_tail()!r}")
    narrow = endgame_order()
    for earlier, later, why in (
        ("ci-runs-record", "ci-red-ledger", "the listing is retaken before the ledger so every finished red run is in view"),
        ("ci-red-ledger", "close-verifier-adversarial-audit-after-ledger", "the audit retake follows the ledger it compares evidence with"),
        ("close-verifier-adversarial-audit-after-ledger", "privacy-absence", "the ledger-moved procedural artifacts are settled before the absence record"),
        ("ci-red-ledger", "close-integration-checklist", "the checklist is regenerated after the ledger it enumerates"),
        ("close-integration-checklist", "privacy-absence", "the absence record is committed after the final checklist regeneration"),
        ("paper-stamp", PUSH2_FRESHNESS_GATE, "the push admission gate runs on the stamped candidate tree"),
        (PUSH2_FRESHNESS_GATE, "push-2", "no candidate is pushed while a generated close record it carries is stale"),
        ("ci-red-ledger", "privacy-absence", "the ledger cannot move after the absence record"),
        ("privacy-absence", "paper-stamp", "the stamp names the content commit the absence record is part of"),
        ("paper-stamp", PUSH2_FRESHNESS_GATE, "the candidate freshness gate is after the final stamp"),
        (PUSH2_FRESHNESS_GATE, "push-2", "the candidate cannot be pushed before its generated-record admission check"),
        (CANDIDATE_GREEN_GATE, "ci-record-close", "the close command is behind the green-only gate"),
        ("ci-record-close", "ci-record-close-stamp", "the close's run-record commit is followed by the second stamp"),
        ("ci-record-close-stamp", PUSH3_FRESHNESS_GATE, "the closed-head freshness gate is after the second stamp"),
        (PUSH3_FRESHNESS_GATE, "push-3", "the closed head cannot be pushed before its generated-record admission check"),
    ):
        if narrow.index(earlier) >= narrow.index(later):
            out.append(f"{why}: `{earlier}` is not before `{later}`")
    wide = endgame_order(wide_fix=True)
    if wide[0] != "content" or wide.index(FIRST_PUSH_GATE) > wide.index("ci-runs-record"):
        out.append("the wide restart does not classify the first push before reading the listing")
    if "owner-decision-dossier" not in wide:
        out.append("the wide restart omits the post-snapshot owner-decision dossier retake")
    if not (wide.index("owner-decision-dossier") < wide.index("ci-runs-record") < wide.index("privacy-absence")):
        out.append("the owner-decision dossier is not retaken after the snapshots and before the privacy absence record")
    if "held-run-history-rehearsal" not in wide or not (wide.index("waiver-owner-package") < wide.index("held-run-history-rehearsal") < wide.index("close-verifier-adversarial-audit") < wide.index("push-1")):
        out.append("the wide restart does not retake the held-run rehearsal after the upstream waiver chain and before the pre-push audit")
    if green_gate_reason("completed", "success") is not None:
        out.append("completed+success is refused by the green gate")
    for status, conclusion in (("completed", "failure"), ("completed", None), ("completed", "cancelled"), ("in_progress", "success"), ("queued", None)):
        if green_gate_reason(status, conclusion) is None:
            out.append(f"the green gate accepted {status}/{conclusion}")
    if legacy_restart_reason(LEGACY_POLLER) is None:
        out.append("the retired w15 close poller is not refused")
    if legacy_restart_reason("python3 scripts/close_automation.py close-candidate") is not None:
        out.append("the safe in-repository controller is mistaken for the retired poller")
    # The executable order without the explicit observation gates remains the order the run model
    # accepts. This guards against this file inventing a parallel close order.
    model_keys = tuple(
        event.key.split("/", 1)[0]
        for event in cr.executed(1)
        if not isinstance(event, cr.RunEnds)
    )
    automation_keys = tuple(
        key
        for key in narrow
        if key not in {CANDIDATE_GREEN_GATE, PUSH2_FRESHNESS_GATE, PUSH3_FRESHNESS_GATE}
    )
    if automation_keys not in (model_keys,):
        # `executed` numbers repeated phases (`privacy-absence/2`); compare after stripping those.
        stripped = tuple(key.split("/", 1)[0] for key in model_keys)
        if automation_keys != stripped[stripped.index("fix") :]:
            out.append("the narrow order is not the red-candidate execution accepted by close_runs")
    return out


# --- scratch end-to-end rehearsal ------------------------------------------------------------------

_GIT_ENV = {
    "GIT_AUTHOR_NAME": "close-endgame-rehearsal",
    "GIT_AUTHOR_EMAIL": "rehearsal@example.invalid",
    "GIT_COMMITTER_NAME": "close-endgame-rehearsal",
    "GIT_COMMITTER_EMAIL": "rehearsal@example.invalid",
    "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
    "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
}
SYNTHETIC = "SYNTHETIC close-endgame rehearsal placeholder; not a record of anything\n"


def _git(cwd: Path, *argv: str) -> str:
    env = {**os.environ, **_GIT_ENV, "HOME": str(cwd)}
    done = subprocess.run(["git", *argv], cwd=cwd, capture_output=True, text=True, env=env)
    if done.returncode != 0:
        raise AssertionError(f"git {' '.join(argv)} failed in the scratch rehearsal: {(done.stderr or done.stdout).strip()}")
    return done.stdout.strip()


def _phase_paths(phase: cc.Phase) -> list[str]:
    """Concrete synthetic files for a phase's declared writes. Glob/part-only notation is bareed."""
    paths: list[str] = []
    for write in phase.writes:
        rel = cc._bare(write)
        if rel == "**" or "*" in rel:
            continue
        if rel not in paths:
            paths.append(rel)
    return paths


def _synthetic_phase(work: Path, branch: str, phase: cc.Phase, label: str) -> bool:
    """Do the bookkeeping shape of one phase: commit placeholder writes, or push if it pushes."""
    if phase.push:
        _git(work, "push", "-q", "origin", f"HEAD:{branch}")
        return True
    paths = _phase_paths(phase)
    for rel in paths:
        path = work / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(SYNTHETIC + label + "\n")
    if paths:
        _git(work, "add", "--", *paths)
        _git(work, "commit", "-q", "-m", label)
    return bool(paths)


def _phase_by_key(key: str) -> cc.Phase:
    return next(phase for phase in cc.ORDER if phase.key == key)


def _synthetic_ordered_step(work: Path, branch: str, key: str, label: str) -> bool:
    """Do the bookkeeping shape of one tail key, including non-`close_chain` operational gates.

    The artifact retake is a commit-shaped step in the real automation, so the scratch rehearsal
    gives it a synthetic file and commit. The admission gates write nothing, exactly like the real
    `make close-push-check` steps they stand for.
    """
    if key in (PUSH2_FRESHNESS_GATE, PUSH3_FRESHNESS_GATE):
        return False
    return _synthetic_phase(work, branch, _phase_by_key(key), label)


def rehearse_red_candidate_endgame() -> dict[str, Any]:
    """Scratch end-to-end recovery from one red candidate to one synthetically green close.

    The rehearsal executes no real make target and no network operation. It exists so the exact
    ordering is executable: legacy restart refusal and the red close refusal move neither HEAD nor
    the scratch remote; the repair is a forward commit; the record/ledger/absence/stamp/push tail
    happens in order; and only a completed+success answer permits the synthetic close commands.
    """
    with tempfile.TemporaryDirectory(prefix="vernier-close-endgame-") as tmp:
        root = Path(tmp)
        bare, work = root / "remote.git", root / "work"
        branch = "scratch-close"
        _git(root, "init", "-q", "--bare", "-b", branch, str(bare))
        _git(root, "clone", "-q", str(bare), str(work))
        (work / "README").write_text(SYNTHETIC)
        _git(work, "add", "README")
        _git(work, "commit", "-q", "-m", "synthetic content before the close")
        _git(work, "push", "-q", "origin", f"HEAD:{branch}")

        first_cycle = ("ci-runs-record", "ci-red-ledger", "close-verifier-adversarial-audit-after-ledger", "close-runs-settled", "close-integration-checklist", "privacy-absence", "paper-stamp", PUSH2_FRESHNESS_GATE, "push-2")
        for key in first_cycle:
            _synthetic_ordered_step(work, branch, key, f"first candidate cycle: {key} (synthetic)")
        red_head = _git(work, "rev-parse", "HEAD")
        red_remote = _git(bare, "rev-parse", branch)

        # Two refusals are executable facts, not prose: neither may move a commit or a ref.
        legacy_reason = legacy_restart_reason(f"sh {LEGACY_POLLER}")
        red_reason = green_gate_reason("completed", "failure")
        if legacy_reason is None or red_reason is None:
            raise AssertionError("the legacy restart or the red candidate was not refused")
        if _git(work, "rev-parse", "HEAD") != red_head or _git(bare, "rev-parse", branch) != red_remote:
            raise AssertionError("a refusal moved HEAD or the scratch remote")

        # A narrow repair is forward-only. It deliberately touches the same narrow example path the
        # close-runs model uses: no validate-held record reads it in the model.
        repair = work / "scripts" / "anything.py"
        repair.parent.mkdir(parents=True, exist_ok=True)
        repair.write_text(SYNTHETIC + "synthetic narrow repair\n")
        _git(work, "add", "--", "scripts/anything.py")
        _git(work, "commit", "-q", "-m", "content: repair the red candidate narrowly (synthetic)")

        walked: list[str] = []
        for key in first_cycle:
            _synthetic_ordered_step(work, branch, key, f"recovery cycle: {key} (synthetic)")
            walked.append(key)
        if green_gate_reason("completed", "failure") is None:
            raise AssertionError("a second red answer was accepted at the candidate gate")
        gate_before_close = green_gate_reason("completed", "success")
        if gate_before_close is not None:
            raise AssertionError(f"completed+success was not accepted at the candidate gate: {gate_before_close}")
        walked.append(CANDIDATE_GREEN_GATE)
        for key in ("ci-record-close", "ci-record-close-stamp", PUSH3_FRESHNESS_GATE, "push-3", "closed"):
            _synthetic_ordered_step(work, branch, key, f"recovery close: {key} (synthetic)")
            walked.append(key)

        clean = not _git(work, "status", "--porcelain")
        head_is_remote = _git(work, "rev-parse", "HEAD") == _git(bare, "rev-parse", branch)
        expected_tail = narrow_tail()
        recovery_tail = tuple(walked)
        if recovery_tail != expected_tail:
            raise AssertionError(f"the scratch recovery tail differs from the contract: {recovery_tail!r} != {expected_tail!r}")
        if not clean or not head_is_remote:
            raise AssertionError(f"the scratch close did not end clean on its scratch remote: clean={clean}, remote={head_is_remote}")
        positions = {key: recovery_tail.index(key) for key in recovery_tail}
        return {
            "schema": "vernier.close-endgame-rehearsal/1",
            "legacy_restart_refused_before_any_move": "yes",
            "red_candidate_close_refused_before_repair": "yes",
            "repair_was_forward_of_the_red_candidate": "yes",
            "first_candidate_cycle": list(first_cycle),
            "recovery_tail_after_repair": list(recovery_tail),
            "record_before_ledger": positions["ci-runs-record"] < positions["ci-red-ledger"],
            "ledger_before_checklist": positions["ci-red-ledger"] < positions["close-integration-checklist"],
            "checklist_before_adversarial_audit": positions["close-integration-checklist"] < positions["close-verifier-adversarial-audit-after-ledger"],
            "ledger_moved_artifacts_before_settlement": positions["close-verifier-adversarial-audit-after-ledger"] < positions["close-runs-settled"],
            "ledger_before_privacy_absence": positions["ci-red-ledger"] < positions["privacy-absence"],
            "privacy_absence_before_stamp": positions["privacy-absence"] < positions["paper-stamp"],
            "stamp_before_candidate_push": positions["paper-stamp"] < positions["push-2"],
            "green_gate_before_close": positions[CANDIDATE_GREEN_GATE] < positions["ci-record-close"],
            "second_stamp_before_final_push": positions["ci-record-close-stamp"] < positions["push-3"],
            "synthetic_closed_checks_last": recovery_tail[-1] == "closed",
            "ended_clean_on_scratch_remote": clean and head_is_remote,
            "scratch_repository_removed": True,
        }


# --- page -------------------------------------------------------------------------------------------


def render() -> str:
    restart = crst.restart_plan(
        crst.W15_SHAPED_OBSERVATION,
        repair_paths=crst.W15_SHAPED_REPAIR_PATHS,
        already_stale=crst.W15_SHAPED_STALE,
        immutable=(),
    )
    narrow = endgame_order()
    wide = endgame_order(wide_fix=True)
    lines = [
        "# The safe endgame of a real close after red pushed heads",
        "",
        "Generated by `python3 scripts/close_endgame.py render --write`; do not edit. This is operational control flow, not a measurement and not evidence that any real close has happened. It composes `docs/CLOSE-CHAIN.md`, `docs/CLOSE-RUNS.md`, `docs/CLOSE-RESTART.md` and `scripts/close_automation.py`; it does not replace their gates.",
        "",
        "## Non-negotiable entry conditions",
        "",
        f"- Never restart `{LEGACY_POLLER}` or a copy of it. Its defect was semantic: `completed` ended its wait even when the conclusion was not `success`.",
        "- Never treat `completed` as green. The candidate gate is exactly status `completed` plus conclusion `success`; a missing conclusion, cancellation, failure, timeout or action-required answer is red, and an unfinished run is only unfinished.",
        "- Never close the red candidate that is already pushed. Repair forward; do not reset, force-push or edit pushed red history.",
        "- Never retake the red ledger after the privacy absence record or close. Ledger first, the two artifacts it moves second, absence third, stamp fourth, candidate push fifth.",
        "- Never keep an old owner-decision dossier across the snapshot retake. It is regenerated after the publish-plan/availability continuity records and before the run-record/privacy tail.",
        "- Never push the candidate or the closed head on memory. `make close-push-check PUSH=push-2` must exit 0 before the candidate push, and `make close-push-check PUSH=push-3` before the final push; the first push alone may carry the not-yet-taken snapshots and dossier stale.",
        "",
        "## Correct restart phase",
        "",
        "The restart phase is computed by `scripts/close_restart.py` from the observed push, conclusion, controlled failure classes, actual repair paths and already-stale records. For the abstract w15-shaped input the generated answer is:",
        "",
        f"- correct phase now: `{restart['correct_phase_now']}`",
        f"- resume after the content repair at: `{restart['resume_after_content_at']}`",
        f"- restart kind: `{restart['restart_kind_after_content']}`",
        f"- retake phases after content: {', '.join(f'`{key}`' for key in restart['retake_phases_after_content'])}",
        "",
        "A narrow repair resumes at `ci-runs-record` rather than skipping ahead: the red run that caused the recovery is permanent pushed evidence and still has to be recorded and ledgered. A wide repair resumes at the first stale retake phase; when that phase precedes `push-1`, the first push is a new pushed head too.",
        "",
        "## Required post-snapshot retake: the owner dossier",
        "",
        "The owner-decision dossier is validate-held evidence and hash-pins the publish-plan, continuity and availability artifacts. Those artifacts are retaken only after `push-1`, so the close order retakes the dossier immediately after `hf-plan-continuity` and before `ci-runs-record`. The dossier deliberately does **not** byte-pin `docs/PRIVACY-ABSENCE.json`: the close must rewrite that record later, and byte-pinning it would make dossier freshness, absence freshness and green validation circular. It still reads the absence record's stable semantic fields, so a real change in comparison, receipt, presence or finding counts changes the dossier.",
        "",
        "## Exact narrow endgame tail",
        "",
        "After a narrow forward repair, the order is:",
        "",
        "| step | key | meaning |",
        "|---:|---|---|",
    ]
    meanings = {
        "fix": "the content repair commit; forward-only",
        "ci-runs-record": "retake the hosted-run listing only after every pushed head's run has finished",
        "ci-red-ledger": "copy every finished non-success run into the append-only red ledger",
        "close-integration-checklist": "retake the executable checklist after the ledger move it renders",
        "close-verifier-adversarial-audit-after-ledger": "retake the adversarial close-evidence audit after the same ledger move",
        PUSH2_FRESHNESS_GATE: "prove every generated close record the candidate carries is current before pushing it",
        PUSH3_FRESHNESS_GATE: "prove every generated close record the closed head carries is current before pushing it",
        "close-runs-settled": "offline refusal control: no owed, unfinished or unledgered red run remains in scope",
        "close-integration-checklist": "regenerate the walkable checklist so its owed-red enumeration is of the settled ledger",
        "privacy-absence": "new absence record, committed alone after the ledger is settled",
        "paper-stamp": "new paper stamp, committed alone after the absence record",
        PUSH2_FRESHNESS_GATE: "offline admission proof that no required generated record is stale on the candidate",
        "push-2": "push the candidate; this starts a new hosted run",
        CANDIDATE_GREEN_GATE: "wait for the newest candidate run; continue only on completed+success",
        "ci-record-close": "the close command retakes the run record only behind the green-only gate",
        "ci-record-close-stamp": "the same close's second commit retakes the stamp",
        PUSH3_FRESHNESS_GATE: "offline admission proof that every close record stands on the closed head",
        "push-3": "push the closed head; its own run remains owed to the next reading",
        "closed": "offline closed-head checks only; no claim is made about push-3's later hosted run",
    }
    for index, key in enumerate(narrow, 1):
        lines.append(f"| {index} | `{key}` | {meanings.get(key, 'close-order phase')} |")
    lines += [
        "",
        "The wide order is the whole close order, not a shortcut:",
        "",
        "`" + "` → `".join(wide) + "`",
        "",
        "## Refusal controls held by programs",
        "",
        "- `close_endgame.green_gate_reason` accepts only `completed`/`success` and returns an operator-facing reason otherwise.",
        "- `close_endgame.legacy_restart_reason` refuses the retired w15 poller by name and does not mistake the in-repository controller for it.",
        "- `close_chain.violations` refuses a ledger after the absence record or close, a missing second stamp, a late content fix and a missing owner-package retake.",
        "- `close_runs.walk` refuses reading the listing while a run is unfinished, closing a red candidate, closing with an unledgered red head and pretending a commit can record its own run.",
        "- `close_restart.restart_plan` refuses frozen-input repair paths and sends an unknown red classification back to content.",
        "- `close_automation` stores a red candidate in its state, starts the next cycle only after a forward repair commit, and does not invoke `make ci-record-close` for that red candidate. In a narrow recovery it runs the owner dossier as a no-write freshness gate; only an initial or explicitly wide pass regenerates that post-snapshot record.",
        "",
        "## Scratch end-to-end rehearsal",
        "",
        "`python3 scripts/close_endgame.py rehearse` builds a bare scratch remote and work clone, creates a synthetic first candidate cycle, proves that the legacy restart and the red-candidate close refusals move neither HEAD nor the scratch remote, commits a narrow repair forward, walks the exact recovery tail, accepts only a synthetic completed+success answer at the candidate gate, performs the two synthetic close commits and final push, and requires a clean worktree whose HEAD is on the scratch remote. It writes placeholders only and removes its temporary repository.",
        "",
        "## Limits",
        "",
        "- This artifact does not inspect a real GitHub log or classify a real failure. The controlled failure classes remain operator evidence.",
        "- A synthetic green answer is not validation. Only the real hosted run of the real candidate can satisfy the real gate.",
        "- The final push's run cannot be recorded by the close that makes it; settlement moves forward to the next honest reading.",
        "- No frozen input, label, membership file, registered record, owner decision or scientific result is changed by this control-flow artifact.",
        "",
    ]
    return "\n".join(lines)


# --- command line -----------------------------------------------------------------------------------


def _write_or_check(root: Path, write: bool) -> int:
    expected = render()
    path = root / DOC
    if write:
        path.write_text(expected)
        print(f"close-endgame: wrote {DOC}")
        return 0
    if not path.is_file() or path.read_text() != expected:
        print(f"close-endgame: {DOC} is not what `python3 scripts/close_endgame.py render --write` writes now")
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
    args = parser.parse_args(argv)

    if args.command == "check":
        problems = order_control_failures()
        if _write_or_check(_ROOT, write=False):
            problems.append("page")
        for problem in problems:
            print(f"close-endgame: {problem}")
        print("close-endgame check: " + ("FAIL" if problems else "pass"))
        return 1 if problems else 0
    if args.command == "render":
        return _write_or_check(_ROOT, write=args.write)
    found = rehearse_red_candidate_endgame()
    print("close-endgame-rehearsal: SYNTHETIC. No real close command, make target, network operation or hosted run was used.")
    print(
        "close-endgame-rehearsal: legacy restart and red close were refused without moving HEAD or the scratch remote; "
        "the forward repair walked the exact record/ledger/procedural-artifact/privacy/stamp/push tail and the synthetic green gate preceded the close."
    )
    print("close-endgame-rehearsal: tail: " + ", ".join(found["recovery_tail_after_repair"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
