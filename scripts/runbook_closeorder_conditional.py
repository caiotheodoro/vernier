"""Wave-26 conditional close-order lane evidence: evaluate the gate, do not improvise the close.

    python3 scripts/runbook_closeorder_conditional.py --write   # write the blocker evidence
    python3 scripts/runbook_closeorder_conditional.py --check   # byte-for-byte fixed-point check

The lane contract is conditional: execute the runbook rehearsal, the waiver-owner package cascade,
and the held-run in-history rehearsal/owner-packet cascade in encoded close order **if and only
if** the post-delete rehearsal holds at the correct content; otherwise report the exact blocker.
That gate is evaluated against the immutable wave-25 integration commit this worker branch was cut
from, not against whatever later integration content a merge may create. The evaluation is offline
and lightweight: it reads committed blobs with `git show`, compares the rehearsal's recorded
removal-input digest and decision-entry number, and uses the close-order and owner rehearsal
scripts' own ordering rules. It runs none of the post-delete rehearsal, the runbook rehearsal or
the held-run in-history rehearsal, writes no owner package or packet, and decides no owner, waiver,
held-run or publication question.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import close_chain as cc  # noqa: E402
import heldrun_rehearsal_execution_readiness as hrr  # noqa: E402
import history_waiver_cleanup as hwc  # noqa: E402
import history_waiver_followup as hwf  # noqa: E402
import history_waiver_owner as hwo  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
INTEGRATION_HEAD = "b4f11d827b61c192adc3b5fddb030d969a6268ed"
OUT_DIR = Path("docs/observations/runbook-closeorder-conditional")
JSON_PATH = OUT_DIR / "blocker.json"
MD_PATH = OUT_DIR / "blocker.md"
SCHEMA = "vernier.runbook-closeorder-conditional/2"

EVALUATED_INPUTS = (
    "docs/HISTORY-WAIVER-FOLLOWUP.json",
    "docs/HISTORY-WAIVER-OWNER-CHECK.json",
    "docs/HISTORY-WAIVER-CLEANUP.md",
    "docs/DECISIONS.md",
    "scripts/secret_scan.py",
    "docs/PRIVACY-CI.md",
    "docs/HANDOFF.md",
)
GENERATOR_INPUTS = (
    "scripts/runbook_closeorder_conditional.py",
    "scripts/history_waiver_cleanup.py",
    "scripts/history_waiver_followup.py",
    "scripts/history_waiver_owner.py",
    "scripts/close_chain.py",
    "scripts/heldrun_rehearsal_execution_readiness.py",
)
WAIVER_OWNER_PACKAGE_CASCADE = (
    "make waiver-runbook-rehearse",
    "make waiver-owner-check",
    "commit exactly docs/HISTORY-WAIVER-OWNER-CHECK.json and docs/HISTORY-WAIVER-OWNER-CHECK.md",
    "make waiver-owner-d149-d211",
    "make check-waiver-owner-d149-d211",
    "commit exactly docs/WAIVER-OWNER-D149-D211.json and docs/WAIVER-OWNER-D149-D211.md",
)
HELD_RUN_REHEARSAL_STEP = (
    "execute the exact two-commit held-run in-history rehearsal procedure in "
    "docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.md"
)
ENCODED_CLOSEORDER_CASCADE = (
    *WAIVER_OWNER_PACKAGE_CASCADE,
    "python3 scripts/postdelete_execution_readiness.py --check",
    "python3 scripts/heldrun_rehearsal_execution_readiness.py --check",
    HELD_RUN_REHEARSAL_STEP,
    "python3 scripts/close_chain.py status",
)
NOT_DECIDED = ("owner", "waiver", "held-run", "publication", "deposit", "tag", "pull-request", "arXiv", "close")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def git_show(root: Path, commit: str, rel: str) -> str:
    done = subprocess.run(["git", "show", f"{commit}:{rel}"], cwd=root, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"git show {commit}:{rel} failed: {done.stderr.strip()}")
    return done.stdout


def is_ancestor(root: Path, commit: str, head: str) -> bool | None:
    exists = subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=root, capture_output=True, check=False)
    if exists.returncode != 0:
        return None
    done = subprocess.run(["git", "merge-base", "--is-ancestor", commit, head], cwd=root, capture_output=True, check=False)
    return done.returncode == 0


def patch_digest_from_texts(texts: dict[str, str]) -> str:
    """The digest `history_waiver_followup` would compute, from file texts rather than a worktree."""
    edits = hwc.removal_edits(lambda path: texts[str(path)])
    out: list[str] = []
    for path, (old, new) in sorted(edits.items()):
        diff = difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True), f"a/{path}", f"b/{path}")
        out.append(f"diff --git a/{path} b/{path}\n")
        out.extend(diff)
    return sha256_text("".join(out))


def next_decision_entry(decisions: str) -> str:
    highest = max(int(n) for n in re.findall(r"^## D(\d{3}) ", decisions, re.M))
    return f"D{highest + 1:03d}"


def postdelete_problems(
    root: Path, commit: str, followup: dict[str, Any], removal_digest: str, next_entry: str, *, waivers_present: bool
) -> list[str]:
    """`history_waiver_owner.post_delete_rehearsal_problems`, evaluated at an immutable commit."""
    rehearsal = followup.get("removal_rehearsal")
    if not rehearsal:
        return ["not recorded"]
    problems = [f"step '{s['step']}' was not as expected" for s in rehearsal["steps"] if not s["ok"]]
    if not rehearsal.get("validate_ran"):
        problems.append("`make validate` was not part of the run")
    if waivers_present:
        if rehearsal["removal_inputs_sha256"] != removal_digest:
            problems.append("the removal edit changed since it was rehearsed")
        appended = hwf.rehearsed_entry(rehearsal)
        expected = [next_entry]
        if appended is None:
            problems.append(f"removal rehearsal: no step '{hwf.DECISIONS_STEP}' recording the entry the removal appended")
        elif appended != expected:
            problems.append(
                f"removal rehearsal: it appended {', '.join(appended) or 'no entry'}, and the next free entry in "
                f"docs/DECISIONS.md is now {expected[0]}; run `make waiver-followup-rehearse`"
            )
        if is_ancestor(root, rehearsal["head_commit"], commit) is False:
            problems.append("it was observed on a commit that is not in HEAD's history")
    return problems


def runbook_problems(
    root: Path, commit: str, owner: dict[str, Any], cleanup_page: str, removal_digest: str, *, waivers_present: bool
) -> list[str]:
    """`history_waiver_owner.runbook_rehearsal_problems`, less clone-ref discovery, at the commit."""
    rehearsal = owner.get("runbook_rehearsal")
    if not rehearsal:
        return ["not recorded"]
    problems = [f"step '{s['step']}' was not as expected" for s in rehearsal["steps"] if not s["ok"]]
    if waivers_present:
        if rehearsal["runbook_sha256"] != hwo.runbook_digest(hwo.runbook_commands(cleanup_page)):
            problems.append("the runbook prints other command lines than the ones rehearsed")
        if rehearsal["removal_inputs_sha256"] != removal_digest:
            problems.append("the removal edit changed since it was rehearsed")
        if is_ancestor(root, rehearsal["head_commit"], commit) is False:
            problems.append("it was observed on a commit that is not in HEAD's history")
    return problems


def recovery_order(order: dict[str, Any]) -> list[str]:
    """The forward order for the evaluated rehearsal state, or none when the owner rule blocks it."""
    if order["blocked"] or not order["order"]:
        return []
    if order["order"][0] == hwo.POST_DELETE:
        return [
            hwo.POST_DELETE,
            "commit exactly docs/HISTORY-WAIVER-FOLLOWUP.json and docs/HISTORY-WAIVER-FOLLOWUP.md",
            *ENCODED_CLOSEORDER_CASCADE,
        ]
    if order["order"] == [hwo.RUNBOOK]:
        return list(ENCODED_CLOSEORDER_CASCADE)
    return []


def evaluate(root: Path) -> dict[str, Any]:
    texts = {rel: git_show(root, INTEGRATION_HEAD, rel) for rel in EVALUATED_INPUTS}
    followup = json.loads(texts["docs/HISTORY-WAIVER-FOLLOWUP.json"])
    owner = json.loads(texts["docs/HISTORY-WAIVER-OWNER-CHECK.json"])
    removal_texts = {
        str(hwc.SCAN_PATH): texts["scripts/secret_scan.py"],
        str(hwc.PRIVACY_DOC): texts["docs/PRIVACY-CI.md"],
        str(hwc.HANDOFF_DOC): texts["docs/HANDOFF.md"],
    }
    removal_digest = patch_digest_from_texts(removal_texts)
    next_entry = next_decision_entry(texts["docs/DECISIONS.md"])
    waivers_present = not hwc.waiver_table_is_empty(texts["scripts/secret_scan.py"])
    post = postdelete_problems(root, INTEGRATION_HEAD, followup, removal_digest, next_entry, waivers_present=waivers_present)
    runbook = runbook_problems(
        root, INTEGRATION_HEAD, owner, texts["docs/HISTORY-WAIVER-CLEANUP.md"], removal_digest, waivers_present=waivers_present
    )
    order = hwo.retake_order(post, runbook)
    rehearsal = followup["removal_rehearsal"]
    appended = hwf.rehearsed_entry(rehearsal) or []
    holds = not post
    blocker = "; ".join(post)
    held_phase = next(phase for phase in cc.ORDER if phase.key == "held-run-history-rehearsal")
    held_position = next(index for index, phase in enumerate(cc.ORDER, 1) if phase.key == held_phase.key)
    forbidden_reason = "the post-delete rehearsal does not hold at the evaluated content, so the conditional lane's execution branch is forbidden"
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "lane": "runbook-heldrun-closeorder-conditional-execution",
        "evaluated_commit": INTEGRATION_HEAD,
        "conditional_rule": "Execute the runbook rehearsal, then the waiver-owner package cascade and the held-run in-history rehearsal/owner-packet cascade in their encoded close order if and only if the post-delete rehearsal holds at correct current content; otherwise renew the exact blocker.",
        "postdelete_rehearsal": {
            "holds_at_correct_content": holds,
            "head_commit": rehearsal["head_commit"],
            "removal_inputs_sha256": rehearsal["removal_inputs_sha256"],
            "evaluated_removal_inputs_sha256": removal_digest,
            "appended_entries": appended,
            "evaluated_next_free_entry": next_entry,
            "validate_ran": bool(rehearsal.get("validate_ran")),
            "all_ok": bool(rehearsal.get("all_ok")),
            "problems": post,
        },
        "runbook_rehearsal": {"problems": runbook},
        "retake_order": order,
        "exact_blocker": blocker,
        "heldrun_in_history_rehearsal": {
            "close_chain_phase": held_phase.key,
            "close_chain_position": held_position,
            "required_upstream_records": list(held_phase.requires),
            "close_chain_command": held_phase.command,
            "execution_readiness_package": str(hrr.MD_PATH),
            "heavy_rehearsal_command_inside_that_procedure": hrr.HEAVY_COMMAND,
            "bootstrap_commit_message": hrr.BOOTSTRAP_MESSAGE,
            "retake_commit_message": hrr.RETAKE_MESSAGE,
            "bootstrap_stage_paths": list(hrr.BOOTSTRAP_PATHS),
            "retake_stage_paths": list(hrr.RETAKE_PATHS),
            "executed_by_this_lane": False,
            "reason": forbidden_reason,
        },
        "execution": {
            "postdelete_rehearsal_executed_by_this_lane": False,
            "runbook_rehearsal_executed_by_this_lane": False,
            "waiver_owner_package_executed_by_this_lane": False,
            "owner_package_cascade_executed_by_this_lane": False,
            "heldrun_in_history_rehearsal_executed_by_this_lane": False,
            "heldrun_owner_packet_cascade_executed_by_this_lane": False,
            "reason": forbidden_reason,
        },
        "required_order_before_execution_can_be_reconsidered": recovery_order(order),
        "encoded_waiver_owner_package_cascade_after_a_current_postdelete_rehearsal": list(WAIVER_OWNER_PACKAGE_CASCADE),
        "encoded_closeorder_cascade_after_a_current_postdelete_rehearsal": list(ENCODED_CLOSEORDER_CASCADE),
        "not_decided_by_this_lane": list(NOT_DECIDED),
        "negative_evidence_note": "The stale successful rehearsal remains committed evidence of its own rehearsal head; the later failed rehearsal records remain under docs/observations/waiver-rehearsal/. Neither is rewritten or treated as current success evidence.",
        "decision_entry_policy": f"No docs/DECISIONS.md entry is added in this worker lane: writing {next_entry} here would itself move the next-free-entry blocker and further invalidate the rehearsal being evaluated. This generated blocker artifact is the lane checkpoint; any ordinary integration decision entry belongs to later final content.",
        "evaluated_input_digests": [{"path": rel, "sha256": sha256_text(texts[rel])} for rel in EVALUATED_INPUTS],
        "generator_input_digests": [
            {"path": rel, "sha256": hashlib.sha256((root / rel).read_bytes()).hexdigest()} for rel in GENERATOR_INPUTS
        ],
    }
    return report


def render(report: dict[str, Any]) -> str:
    post = report["postdelete_rehearsal"]
    order = report["retake_order"]
    lines = [
        "# Runbook/close-order conditional lane: exact blocker",
        "",
        "<!-- Rendered by scripts/runbook_closeorder_conditional.py from blocker.json. Do not edit. -->",
        "",
        f"Evaluated content: `{report['evaluated_commit']}` (the wave-25 integrated head this worker branch was cut from).",
        "",
        f"**Conditional gate:** {report['conditional_rule']}",
        "",
        f"**Gate result:** the post-delete rehearsal does **not** hold at correct content: {report['exact_blocker']}.",
        "",
        "The machine-checkable comparisons are:",
        "",
        f"- rehearsed removal-input digest `{post['removal_inputs_sha256']}`;",
        f"- removal-input digest at the evaluated content `{post['evaluated_removal_inputs_sha256']}`;",
        f"- entry/entries the rehearsal appended: {', '.join(f'`{x}`' for x in post['appended_entries']) or 'none'};",
        f"- next free decision entry at the evaluated content: `{post['evaluated_next_free_entry']}`.",
        "",
        "Because the gate is false, this lane executed none of the following: post-delete rehearsal, runbook rehearsal, waiver-owner package cascade, held-run in-history rehearsal, or held-run owner-packet cascade. It wrote no owner decision and changed no owner, waiver, held-run, publication, deposit, tag, pull-request, arXiv or close state; each remains NOT DECIDED by this lane.",
        "",
        f"No `docs/DECISIONS.md` entry is added in this worker lane: writing {post['evaluated_next_free_entry']} here would itself move the next-free-entry blocker and further invalidate the rehearsal being evaluated. This generated artifact is the lane checkpoint; any ordinary integration decision entry belongs to later final content.",
        "",
        "## Encoded recovery order",
        "",
        f"The owner-order rule returns {', then '.join(f'`{x}`' for x in order['order'])} because {order['why']}. After a current post-delete rehearsal, the encoded close order puts the waiver-owner package before the held-run in-history rehearsal; the full cascade is:",
        "",
    ]
    lines.extend(
        f"{n}. `{step}`" if step.startswith(("make ", "python3 ")) else f"{n}. {step}"
        for n, step in enumerate(report["encoded_closeorder_cascade_after_a_current_postdelete_rehearsal"], 1)
    )
    held = report["heldrun_in_history_rehearsal"]
    lines.extend(
        [
            "",
            "The held-run step is close-chain phase "
            f"`{held['close_chain_phase']}` at position {held['close_chain_position']}, requires "
            + ", ".join(f"`{key}`" for key in held["required_upstream_records"])
            + f", and is executed only through `{held['execution_readiness_package']}`. Its heavyweight nested command is `{held['heavy_rehearsal_command_inside_that_procedure']}`; this artifact does not run it.",
        ]
    )
    lines.extend(
        [
            "",
            "## Limits",
            "",
            "This is procedural blocker evidence only. It is not a rehearsal, a validation result, a close record, or a green claim. The first recovery command is the heavyweight post-delete rehearsal; this artifact does not authorize it or the later multi-clone held-run rehearsal in a worker-only lane. They belong to integration scope at then-current repaired content. The stale successful rehearsal is evidence only of the commit it names; preserved failed rehearsals remain negative evidence and are not rewritten. No frozen input, label, membership manifest, registered record or scientific result artifact is an input to or output of this lane.",
            "",
        ]
    )
    return "\n".join(lines)


def canonical(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, ensure_ascii=False) + "\n"


def write(root: Path) -> int:
    report = evaluate(root)
    if report["postdelete_rehearsal"]["holds_at_correct_content"]:
        print("runbook-closeorder-conditional: the gate holds; a blocker artifact would be false evidence", file=sys.stderr)
        return 2
    (root / OUT_DIR).mkdir(parents=True, exist_ok=True)
    (root / JSON_PATH).write_text(canonical(report))
    (root / MD_PATH).write_text(render(report))
    print(f"runbook-closeorder-conditional: wrote {JSON_PATH} and {MD_PATH}; exact blocker recorded; nothing executed.")
    return 0


def check(root: Path) -> int:
    report = evaluate(root)
    problems: list[str] = []
    if not (root / JSON_PATH).exists() or (root / JSON_PATH).read_text() != canonical(report):
        problems.append(f"{JSON_PATH} is not the generated blocker evidence")
    if not (root / MD_PATH).exists() or (root / MD_PATH).read_text() != render(report):
        problems.append(f"{MD_PATH} is not the rendering of {JSON_PATH}")
    if report["postdelete_rehearsal"]["holds_at_correct_content"]:
        problems.append("the post-delete rehearsal holds at the evaluated content, so blocker evidence is the wrong artifact")
    for problem in problems:
        print(f"runbook-closeorder-conditional: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("runbook-closeorder-conditional: blocker evidence current; execution correctly not taken.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    return write(root) if args.write else check(root)


if __name__ == "__main__":
    sys.exit(main())
