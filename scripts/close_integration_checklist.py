"""The corrected close endgame dependency graph as an executable integration checklist.

`close_chain.py` orders records, `close_runs.py` orders hosted runs, `close_restart.py` chooses
the restart phase, `close_endgame.py` is the post-red endgame contract, and `close_automation.py`
is the resumable controller. None of them is a document an integrator can walk top to bottom
while executing a real close. This module consolidates their composition into one generated
checklist — every step of the wide close order in dependency order, with its exact command, the
records it takes, and the condition under which the walk may proceed past it — plus the two
machine-checked orderings the close lives or dies by:

- **no-green-before-success.** The only answer that admits `ci-record-close` is status
  `completed` with conclusion `success` on the candidate's own newest run. `completed` alone is
  not green; a missing, cancelled, failed, timed-out, neutral, skipped or action-required
  conclusion is red, and an unfinished run is only unfinished. The truth table below is
  exhaustive and generated from `close_endgame.green_gate_reason`, not written down by hand.
- **red-ledger ordering.** The run record is retaken first, the red ledger second, the
  adversarial audit retake third, the offline settlement gate fourth, this checklist's
  regeneration fifth, the privacy absence record sixth, the paper stamp seventh, and the
  candidate push eighth. The ledger is never retaken after the absence record or the close,
  and the checklist is never regenerated after it either: its owed-red enumeration depends
  only on artifacts that are final once the ledger is settled, so the one regeneration
  survives the close it describes — the fixed point the close order relies on. Every
  invariant is verified by position in the actual composed order at render and check time;
  a regression in any of the composed scripts fails this checklist rather than the
  checklist drifting to meet it.

    python3 scripts/close_integration_checklist.py check      # pure controls and both artifacts
    python3 scripts/close_integration_checklist.py render [--write|--check]

This is operational control flow. It reads no network, writes no scientific result, decides no
owner question, executes no close phase, and never treats a checklist as a close. The owed-red
enumeration is derived from committed artifacts at render time; it is only as current as they
are, and any pushed head they do not cover enters through the `ci-runs-record` retake itself.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import close_chain as cc  # noqa: E402
import close_endgame as ce  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
OUT_JSON = "docs/observations/close-integration-checklist/checklist.json"
OUT_MD = "docs/observations/close-integration-checklist/checklist.md"
SCHEMA = "vernier.close-integration-checklist/1"
W16_REHEARSAL = "docs/W16-RED-RUNS-EVIDENCE-REHEARSAL.json"
CI_RUNS = "docs/CI-RUNS.json"
CI_RED = "docs/CI-RED-HISTORY.json"

FIRST_PUSH_GATE = ce.FIRST_PUSH_GATE
CANDIDATE_GREEN_GATE = ce.CANDIDATE_GREEN_GATE
PUSH2_FRESHNESS_GATE = ce.PUSH2_FRESHNESS_GATE
PUSH3_FRESHNESS_GATE = ce.PUSH3_FRESHNESS_GATE

# The dependency chain the lane is executed in: post-delete rehearsal, then the runbook and
# owner package, then the held-run in-history rehearsal, then the pre-push audit and the
# pushes/snapshots/dossier/run-record/red-ledger/privacy/stamp/close
# tail. Each pair must hold by position in the composed order; `why` is the operator-facing
# reason the order may not invert.
ORDERING_INVARIANTS: tuple[tuple[str, str, str], ...] = (
    ("content", "post-delete-rehearsal", "the removal rehearsal validates the tree the content phase left"),
    ("post-delete-rehearsal", "runbook-rehearsal", "the runbook rehearsal reads the post-delete rehearsal"),
    ("runbook-rehearsal", "waiver-owner-package", "the owner package is regenerated after the rehearsals it reads"),
    ("waiver-owner-package", "held-run-history-rehearsal", "the held-run multi-clone retake is not allowed to jump the upstream waiver rehearsals and owner package"),
    ("held-run-history-rehearsal", "close-verifier-adversarial-audit", "the cheap procedural audit is proven current after the rehearsal freshness it reports, before any head is exposed to hosted validation"),
    ("waiver-owner-package", "close-verifier-adversarial-audit", "the cheap procedural audit is proven current after the rehearsals, before any head is exposed to hosted validation"),
    ("close-verifier-adversarial-audit", "push-1", "the first pushed head validates with the adversarial close-evidence audit current"),
    ("waiver-owner-package", "push-1", "the first push carries the validate-held owner package"),
    ("push-1", "snapshots", "the dated snapshots are of the pushed head and cannot predate it"),
    ("snapshots", "hf-plan-continuity", "continuity is recorded after the plan the commit holds"),
    ("hf-plan-continuity", "owner-decision-dossier", "the dossier hash-pins the snapshots and is retaken after them"),
    ("held-run-history-rehearsal", "owner-decision-dossier", "the dossier byte-pins the held-run rehearsal, packet and rendering, so the final dossier retake may not precede the rehearsal record it binds"),
    ("owner-decision-dossier", "ci-runs-record", "the dossier retake precedes the run-record/privacy tail"),
    (FIRST_PUSH_GATE, "ci-runs-record", "the listing is not read while any pushed head's run is unfinished"),
    ("ci-runs-record", "ci-red-ledger", "the listing is retaken before the ledger so every finished red run is in view"),
    ("ci-red-ledger", "close-verifier-adversarial-audit-after-ledger", "the adversarial audit is retaken after the ledger whose red-run coverage it compares"),
    ("close-verifier-adversarial-audit-after-ledger", "close-runs-settled", "the ledger-moved audit retake is before settlement"),
    ("ci-red-ledger", "close-runs-settled", "settlement is proven after the ledger, never before it"),
    ("ci-red-ledger", "close-integration-checklist", "the checklist is regenerated after the ledger whose state it enumerates"),
    ("close-runs-settled", "close-integration-checklist", "the checklist is of the settled ledger, not of one a refused gate still owes"),
    ("close-integration-checklist", "privacy-absence", "the absence record is committed after the final checklist regeneration; nothing later in the walk may stale it"),
    ("close-runs-settled", "privacy-absence", "the absence record is committed after the ledger is settled"),
    ("ci-red-ledger", "privacy-absence", "the ledger is never retaken after the absence record or the close"),
    ("privacy-absence", "paper-stamp", "the stamp names the content commit the absence record is part of"),
    ("paper-stamp", PUSH2_FRESHNESS_GATE, "the candidate freshness gate is after the final stamp"),
    (PUSH2_FRESHNESS_GATE, "push-2", "the candidate cannot be pushed before its generated-record admission check"),
    ("push-2", CANDIDATE_GREEN_GATE, "the candidate's own run is the only run the green gate reads"),
    (CANDIDATE_GREEN_GATE, "ci-record-close", "the close command is behind the green-only gate; completed alone is not green"),
    ("ci-record-close", "ci-record-close-stamp", "the close's run-record commit is followed by the second stamp"),
    ("ci-record-close-stamp", PUSH3_FRESHNESS_GATE, "the closed-head freshness gate is after the second stamp"),
    (PUSH3_FRESHNESS_GATE, "push-3", "the closed head cannot be pushed before its generated-record admission check"),
    ("push-3", "closed", "the offline closed-head checks are last; push-3's own run stays owed"),
)

# Exhaustive inputs for the no-green-before-success truth table. The verdicts are computed,
# never transcribed: exactly one cell may admit the close.
GATE_STATUSES = ("completed", "in_progress", "queued", "requested", "waiting", "pending")
GATE_CONCLUSIONS = ("success", "failure", "cancelled", "skipped", "timed_out", "action_required", "neutral", None)


# --- the composed order ---------------------------------------------------------------------------


def wide_order() -> tuple[str, ...]:
    """The full close order with the two hosted-run gates explicit, composed by `close_endgame`."""
    return ce.endgame_order(wide_fix=True)


def ordering_findings(keys: Sequence[str], invariants: Sequence[tuple[str, str, str]] = ORDERING_INVARIANTS) -> list[str]:
    """Pure. Every ordering invariant `keys` violates, as an operator-facing sentence.

    A missing phase is a finding too: the invariant cannot hold by position if either side of it
    is absent. This function is the mutation-tested core of the checklist; the render and the
    check both consume it, so a reordered or incomplete composition fails before a human walks it.
    """
    out: list[str] = []
    for earlier, later, why in invariants:
        if earlier not in keys:
            out.append(f"{why}: `{earlier}` is not in the order at all")
        elif later not in keys:
            out.append(f"{why}: `{later}` is not in the order at all")
        elif keys.index(earlier) >= keys.index(later):
            out.append(f"{why}: `{earlier}` is not before `{later}`")
    return out


def green_gate_table() -> list[dict[str, Any]]:
    """The exhaustive no-green-before-success truth table, computed from the real gate."""
    rows: list[dict[str, Any]] = []
    for status in GATE_STATUSES:
        for conclusion in GATE_CONCLUSIONS:
            reason = ce.green_gate_reason(status, conclusion)
            rows.append(
                {
                    "status": status,
                    "conclusion": conclusion,
                    "admits_close": reason is None,
                    "refusal": reason,
                }
            )
    return rows


def green_gate_findings(rows: Sequence[dict[str, Any]] | None = None) -> list[str]:
    """Pure controls over the truth table: exactly one admission, and it is completed+success."""
    rows = list(rows) if rows is not None else green_gate_table()
    out: list[str] = []
    admitted = [(row["status"], row["conclusion"]) for row in rows if row["admits_close"]]
    if admitted != [("completed", "success")]:
        out.append(f"the green gate admits exactly {admitted!r}; only [('completed', 'success')] may be admitted")
    for row in rows:
        if not row["admits_close"] and not row["refusal"]:
            out.append(f"the refusal for {row['status']}/{row['conclusion']} carries no operator-facing reason")
    return out


# --- checklist steps ------------------------------------------------------------------------------


def _kind(key: str, phase: cc.Phase | None) -> str:
    if key in (FIRST_PUSH_GATE, CANDIDATE_GREEN_GATE):
        return "hosted-gate"
    if key in (PUSH2_FRESHNESS_GATE, PUSH3_FRESHNESS_GATE):
        return "offline-gate"
    if phase is None:
        return "gate"
    if phase.push:
        return "push"
    if phase.pushed or "<this branch>" in phase.command or "ci-red-history-observe" in phase.command or phase.key in ("ci-runs-record", "ci-record-close"):
        return "network-read"
    if phase.writes:
        return "offline-write"
    return "offline-gate"


def _proceed(key: str, phase: cc.Phase | None) -> str:
    if key == FIRST_PUSH_GATE:
        return (
            "every pushed head's hosted run has finished and each is classified; an unfinished run blocks, "
            "and a red one is owed to the ledger below rather than hidden"
        )
    if key == CANDIDATE_GREEN_GATE:
        return (
            "the newest candidate run is status `completed` AND conclusion `success`; every other answer is red "
            "or unfinished and refuses the close — `completed` alone is never green"
        )
    if key == PUSH2_FRESHNESS_GATE:
        return "`make close-push-check PUSH=push-2` exits 0; it writes nothing"
    if key == PUSH3_FRESHNESS_GATE:
        return "`make close-push-check PUSH=push-3` exits 0; it writes nothing"
    if phase is None:
        return "the gate's own checks exit 0"
    if phase.push:
        if key == "push-2":
            return (
                "`make close-push-check PUSH=push-2` exits 0: every validate-held record is of this head, including "
                "the post-snapshot owner dossier and availability snapshot; the ledger is settled behind it, the absence "
                "record and stamp are the last two content commits; the push starts a hosted run that owes the green gate"
            )
        if key == "push-3":
            return (
                "`make close-push-check PUSH=push-3` exits 0: both close commits exist and every close record stands; "
                "the closed head's own run remains owed to the next reading"
            )
        return "the validate-held records this push carries are of this head"
    if phase.key == "ci-runs-record":
        return "only after the run of every pushed head has finished; retakes carry forward every branch the record names"
    if phase.key == "ci-red-ledger":
        return "`make check-ci-red-history STRICT=1` exits 0; every finished non-success run is copied exactly once"
    if phase.key == "close-verifier-adversarial-audit-after-ledger":
        return "the audit is regenerated after the same ledger move; its own check exits 0 before settlement continues"
    if phase.key == "close-runs-settled":
        return "refuses while a red run is unledgered, a listed run is unfinished, or a closed head's run is in no record"
    if phase.key == "close-integration-checklist":
        return (
            "the ledger is settled and final: this regeneration is the only retake of the checklist in the walk, "
            "and nothing after it — the absence record, the stamp, or the close's own green-gated run-record retake — "
            "may change what it enumerates"
        )
    if phase.key == "privacy-absence":
        return "committed alone; `make check-privacy-receipt FRESH=1` passes here and only here"
    if phase.key == "paper-stamp":
        return "committed alone, immediately after the absence record"
    if phase.key == "ci-record-close":
        return "the green gate has already admitted this exact candidate head; the command itself refuses a red head"
    if phase.key == "closed":
        return "every closed-head check exits 0; no claim is made about push-3's later hosted run"
    return "the phase command exits 0 and the records it retakes are of this head"


def steps() -> list[dict[str, Any]]:
    """One row per step of the wide close order, derived from the composed phase objects."""
    by_key = {phase.key: phase for phase in cc.ORDER}
    rows: list[dict[str, Any]] = []
    commands = {
        PUSH2_FRESHNESS_GATE: "make close-push-check PUSH=push-2",
        PUSH3_FRESHNESS_GATE: "make close-push-check PUSH=push-3",
    }
    for index, key in enumerate(wide_order(), 1):
        phase = by_key.get(key)
        rows.append(
            {
                "step": index,
                "key": key,
                "kind": _kind(key, phase),
                "command": phase.command if phase is not None else commands.get(key, "(observe the hosted run; write nothing)"),
                "requires": list(phase.requires) if phase is not None else [],
                "retakes": list(phase.retakes) if phase is not None else [],
                "proceed_only_when": _proceed(key, phase),
                "what": phase.what if phase is not None else "",
            }
        )
    return rows


# --- owed red evidence ----------------------------------------------------------------------------


def owed_red_evidence(root: Path) -> dict[str, Any]:
    """The red runs committed evidence expects the ledger to carry, cross-checked against it.

    Sources are committed artifacts only: the wave-16 red-run evidence rehearsal (which fixes
    the exact immutable first-attempt rows of the wave-15 rescue and the three wave-16 heads)
    and the committed run record and red ledger. Nothing here is a ledger entry, a ledger write,
    or evidence about a run the committed artifacts do not name. A head pushed after the run
    record's newest observation — any wave-17-or-later push among them — is not visible here at
    all and enters only through the real `ci-runs-record` retake.
    """
    ledger = json.loads((root / CI_RED).read_text())
    record = json.loads((root / CI_RUNS).read_text())
    rehearsal = json.loads((root / W16_REHEARSAL).read_text())
    ledgered = {entry["run_id"] for entry in ledger["red_runs"]}
    entries = rehearsal["ci_red_history_rehearsal"]["exact_memory_only_entries"]

    rehearsed: list[dict[str, Any]] = []
    for branch, chronology in sorted(rehearsal["branch_chronology_rehearsals"].items()):
        for run_id in chronology["held_red_runs"]:
            detail = entries.get(str(run_id), {})
            rehearsed.append(
                {
                    "run_id": run_id,
                    "branch": branch,
                    "head_sha": detail.get("head_sha"),
                    "conclusion": detail.get("conclusion"),
                    "created_at": detail.get("created_at"),
                    "evidenced_by": W16_REHEARSAL,
                    "in_committed_run_record": _in_run_record(record, run_id),
                    "ledgered": run_id in ledgered,
                    "owed_to_the_real_close": run_id not in ledgered,
                }
            )

    recorded_red: list[dict[str, Any]] = []
    for branch, payload in sorted(record["branches"].items()):
        for run in payload.get("runs") or []:
            if run.get("status") == "completed" and run.get("conclusion") not in (None, "success"):
                recorded_red.append(
                    {
                        "run_id": run["id"],
                        "branch": branch,
                        "head_sha": run.get("head_sha"),
                        "conclusion": run.get("conclusion"),
                        "ledgered": run["id"] in ledgered,
                        "owed_to_the_real_close": run["id"] not in ledgered,
                    }
                )
    unledgered_recorded = [row for row in recorded_red if not row["ledgered"]]
    return {
        "rehearsed_red_runs": rehearsed,
        "rehearsed_unledgered": [row["run_id"] for row in rehearsed if not row["ledgered"]],
        "recorded_red_runs_unledgered": sorted(row["run_id"] for row in unledgered_recorded),
        "coverage_note": (
            "only as current as the committed artifacts: any head pushed after the run record's newest observation "
            "is invisible here and enters through the real `ci-runs-record` retake; the ledger phase copies every "
            "finished non-success run the retaken record lists, in push order, before the privacy absence record. "
            "The record's observation timestamp is deliberately not carried here: the close's own green-gated retake "
            "renews it without adding a red run, and a checklist that carried it could never survive the close it "
            "describes — the fixed point is that everything this enumeration depends on is final once the ledger "
            "is settled"
        ),
    }


def _in_run_record(record: dict[str, Any], run_id: int) -> bool:
    return any(run.get("id") == run_id for payload in record["branches"].values() for run in (payload.get("runs") or []))


# --- artifacts ------------------------------------------------------------------------------------


def render_json(root: Path) -> str:
    findings = ordering_findings(wide_order())
    gate_rows = green_gate_table()
    payload = {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/close_integration_checklist.py render --write",
        "nature": "operational control flow; not a measurement, not a close, not evidence that any close has happened",
        "wide_order": list(wide_order()),
        "narrow_tail": list(ce.endgame_order()),
        "steps": steps(),
        "ordering_invariants": [
            {"earlier": earlier, "later": later, "why": why, "holds": not any(why in finding and f"`{earlier}`" in finding for finding in findings)}
            for earlier, later, why in ORDERING_INVARIANTS
        ],
        "ordering_findings": findings,
        "close_chain_order_violations": cc.violations(cc.ORDER),
        "green_gate_truth_table": gate_rows,
        "green_gate_findings": green_gate_findings(gate_rows),
        "owed_red_evidence": owed_red_evidence(root),
        "ledger_ordering_rule": "ledger first, ledger-moved procedural artifacts and checklist regeneration next, absence then, stamp then, candidate push last; the ledger is never retaken after the absence record or the close",
        "green_rule": "only status `completed` with conclusion `success` on the candidate's own newest run admits ci-record-close",
    }
    return json.dumps(payload, indent=1, sort_keys=True) + "\n"


def render_md(root: Path) -> str:
    order = wide_order()
    findings = ordering_findings(order)
    gate_rows = green_gate_table()
    owed = owed_red_evidence(root)
    lines = [
        "# The executable integration checklist of the real close",
        "",
        "Generated by `python3 scripts/close_integration_checklist.py render --write`; do not edit. This is operational control flow, not a measurement, not a close, and not evidence that any close has happened. It consolidates `scripts/close_chain.py`, `scripts/close_endgame.py`, `scripts/close_runs.py` and `scripts/close_automation.py` into one walkable order; it does not replace their gates, and it executes nothing.",
        "",
        "## How to walk it",
        "",
        "Start from `make close-chain-status`, not from memory: it names which records are not of this checkout and which phase is next. Then walk the steps below in order, top to bottom. A step is done when its proceed condition is true, not when its command has merely run. Never skip ahead past a refused gate; a refusal is repaired forward, never around.",
        "",
        "## The two orderings the close lives or dies by",
        "",
        "**No green before success.** The only answer that admits `ci-record-close` is the candidate's own newest run at status `completed` with conclusion `success`. `completed` alone is not green. The exhaustive truth table is computed from `close_endgame.green_gate_reason`:",
        "",
        "| status \\ conclusion | " + " | ".join("`success`" if c == "success" else ("`(none)`" if c is None else f"`{c}`") for c in GATE_CONCLUSIONS) + " |",
        "|---|" + "---|" * len(GATE_CONCLUSIONS),
    ]
    for status in GATE_STATUSES:
        cells = []
        for conclusion in GATE_CONCLUSIONS:
            row = next(r for r in gate_rows if r["status"] == status and r["conclusion"] == conclusion)
            cells.append("**admits**" if row["admits_close"] else "refuses")
        lines.append(f"| `{status}` | " + " | ".join(cells) + " |")
    lines += [
        "",
        "**Red-ledger ordering.** Ledger first, the checklist and adversarial-audit retakes second, absence third, stamp fourth, candidate push fifth. The ledger is never retaken after the privacy absence record or the close, and settlement is proven after the ledger and its moved artifacts, never before them. Each invariant below is verified by position in the composed order at render time; a regression in any composed script fails `python3 scripts/close_integration_checklist.py check`.",
        "",
        "| earlier | later | why |",
        "|---|---|---|",
    ]
    for earlier, later, why in ORDERING_INVARIANTS:
        lines.append(f"| `{earlier}` | `{later}` | {why} |")
    lines += [
        "",
        f"Composed-order findings at render time: {len(findings)}; `close_chain.violations` of the committed order: {len(cc.violations(cc.ORDER))}. Both must be zero for this checklist to be current.",
        "",
        "## The steps",
        "",
        "| step | key | kind | command | proceed only when |",
        "|---:|---|---|---|---|",
    ]
    for row in steps():
        lines.append(f"| {row['step']} | `{row['key']}` | {row['kind']} | `{row['command']}` | {row['proceed_only_when']} |")
    lines += [
        "",
        "## Owed red evidence at render time",
        "",
        "Derived from committed artifacts only — the wave-16 red-run evidence rehearsal, the committed run record and the committed red ledger. This section ledgers nothing and decides nothing; it states what the real ledger phase must end up carrying.",
        "",
        "| run | branch | head | conclusion | in the committed run record | ledgered |",
        "|---:|---|---|---|---|---|",
    ]
    for row in owed["rehearsed_red_runs"]:
        lines.append(
            f"| {row['run_id']} | `{row['branch']}` | `{str(row['head_sha'])[:12]}` | `{row['conclusion']}` "
            f"| {'yes' if row['in_committed_run_record'] else 'no'} | {'yes' if row['ledgered'] else '**no — owed**'} |"
        )
    lines += [
        "",
        f"Rehearsed and unledgered: {len(owed['rehearsed_unledgered'])} run(s). Recorded red runs the committed ledger does not hold: {len(owed['recorded_red_runs_unledgered'])}. {owed['coverage_note']}.",
        "",
        "## Limits",
        "",
        "- This checklist executes nothing and observes nothing live. The enumeration of owed red runs is only as current as the committed artifacts; a head pushed after the run record's newest observation is invisible here and enters through the real `ci-runs-record` retake.",
        "- A walked checklist is not a close. The close is the chain of real commits, real pushes and the real hosted green run; this artifact only keeps their order honest.",
        "- No frozen input, label, membership file, registered record, owner decision or scientific result is changed by this control-flow artifact.",
        "",
    ]
    return "\n".join(lines)


# --- command line -----------------------------------------------------------------------------------


def check(root: Path) -> int:
    problems: list[str] = []
    problems.extend(ordering_findings(wide_order()))
    problems.extend(green_gate_findings())
    chain_violations = cc.violations(cc.ORDER)
    if chain_violations:
        problems.append(f"close_chain.violations of the committed order is not empty: {chain_violations!r}")
    narrow = ce.endgame_order()
    for earlier, later in (("ci-runs-record", "ci-red-ledger"), ("ci-red-ledger", "close-integration-checklist"), ("close-integration-checklist", "privacy-absence"), ("ci-red-ledger", "privacy-absence"), ("privacy-absence", "paper-stamp"), ("paper-stamp", "push-2"), (CANDIDATE_GREEN_GATE, "ci-record-close")):
        if narrow.index(earlier) >= narrow.index(later):
            problems.append(f"the narrow recovery order inverts `{earlier}` and `{later}`")
    for path, expected in ((root / OUT_JSON, render_json(root)), (root / OUT_MD, render_md(root))):
        if not path.is_file() or path.read_text() != expected:
            problems.append(f"{path.relative_to(root)} is not what `python3 scripts/close_integration_checklist.py render --write` writes now")
    for problem in problems:
        print(f"close-integration-checklist: {problem}")
    print("close-integration-checklist check: " + ("FAIL" if problems else "pass"))
    return 1 if problems else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    render_parser = sub.add_parser("render")
    group = render_parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "check":
        return check(_ROOT)
    if args.write:
        for rel, content in ((OUT_JSON, render_json(_ROOT)), (OUT_MD, render_md(_ROOT))):
            path = _ROOT / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
            print(f"close-integration-checklist: wrote {rel}")
        return 0
    problems = []
    for rel, content in ((OUT_JSON, render_json(_ROOT)), (OUT_MD, render_md(_ROOT))):
        path = _ROOT / rel
        if not path.is_file() or path.read_text() != content:
            problems.append(rel)
    if problems:
        print("close-integration-checklist: stale: " + ", ".join(problems))
        return 1
    print("close-integration-checklist: both artifacts current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
