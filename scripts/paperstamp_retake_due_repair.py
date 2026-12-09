"""Wave-28 paper-stamp lane evidence: evaluate the close-order inputs, do not retake out of order.

    python3 scripts/paperstamp_retake_due_repair.py --write   # write the blocker evidence
    python3 scripts/paperstamp_retake_due_repair.py --check   # byte-for-byte fixed-point check

The verifier's B2 finding says the paper stamp is due. That fact alone does not make
`make paper-tables` lawful: in the close order the stamp is the commit immediately after a fresh
privacy-absence record, which itself is late in the close. This module evaluates the immutable
wave-27 integrated head the worker branch was cut from, reads the affected records from git
objects, derives the stamp mismatch and the upstream blockers, and writes machine-visible blocker
evidence. It runs no rehearsal, retakes no snapshot or stamp, writes no owner decision, and takes
no publication, deposit, tag, pull-request, arXiv or close action.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ci_held_owner_packet as held_packet  # noqa: E402
import close_chain as cc  # noqa: E402
import dinov2_observations as obs  # noqa: E402
import export_paper_tables as paper_tables  # noqa: E402
import history_waiver_cleanup as hwc  # noqa: E402
import history_waiver_followup as hwf  # noqa: E402
import runbook_closeorder_conditional as runbook_lane  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
INTEGRATION_HEAD = "54411056f3d97a80a4700c48d12c40d547fd1dc1"
INTEGRATION_BRANCH = "hillclimb/w27-integrated-vernier"
OUT_DIR = Path("docs/observations/paperstamp-retake-due-repair")
JSON_PATH = OUT_DIR / "blocker.json"
MD_PATH = OUT_DIR / "blocker.md"
SCHEMA = "vernier.paperstamp-retake-due-repair/1"
LANE = "paperstamp-retake-due-repair"

EVALUATED_INPUTS = (
    "paper/generated/provenance.tex",
    "docs/PRIVACY-ABSENCE.json",
    "docs/HISTORY-WAIVER-FOLLOWUP.json",
    "docs/HISTORY-WAIVER-OWNER-CHECK.json",
    "docs/HISTORY-WAIVER-CLEANUP.md",
    "docs/DECISIONS.md",
    "scripts/secret_scan.py",
    "docs/PRIVACY-CI.md",
    "docs/HANDOFF.md",
    "docs/CI-RUNS.json",
    "docs/CI-RED-HISTORY.json",
    held_packet.REHEARSAL,
)
GENERATOR_INPUTS = (
    "scripts/paperstamp_retake_due_repair.py",
    "scripts/close_chain.py",
    "scripts/export_paper_tables.py",
    "scripts/runbook_closeorder_conditional.py",
    "scripts/ci_held_owner_packet.py",
    "scripts/dinov2_observations.py",
)
NOT_DECIDED = (
    "owner",
    "waiver",
    "held-run",
    "publication",
    "deposit",
    "tag",
    "pull-request",
    "arXiv",
    "close",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode())


def _git(root: Path, *args: str, text: bool = True) -> Any:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=text, check=False)
    if done.returncode != 0:
        err = done.stderr if text else done.stderr.decode(errors="replace")
        raise RuntimeError(f"git {' '.join(args)} failed: {err.strip()}")
    return done.stdout


def git_text(root: Path, commit: str, rel: str) -> str:
    return cast(str, _git(root, "show", f"{commit}:{rel}"))


def git_bytes(root: Path, commit: str, rel: str) -> bytes:
    return cast(bytes, _git(root, "show", f"{commit}:{rel}", text=False))


def tree_files(root: Path, commit: str, *prefixes: str) -> list[str]:
    out = cast(str, _git(root, "ls-tree", "-r", "--name-only", commit, "--", *prefixes))
    return sorted(line for line in out.splitlines() if line)


def is_ancestor(root: Path, older: str, newer: str) -> bool | None:
    if not older or not re.fullmatch(r"[0-9a-f]{40}", older):
        return None
    done = subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], cwd=root, check=False)
    return done.returncode == 0 if done.returncode in (0, 1) else None


def committed_stamp_at(root: Path, commit: str) -> str | None:
    blob = git_text(root, commit, paper_tables._PROVENANCE_PATH)
    match = paper_tables._REV_LINE.search(blob)
    return match.group(1) if match else None


def content_revision_at(root: Path, commit: str) -> str:
    """`export_paper_tables.content_revision`, evaluated at an immutable commit with no work tree."""
    others = (".", f":(exclude){paper_tables._PROVENANCE_PATH}")
    rev = cast(str, _git(root, "log", "-1", "--format=%H", commit, "--", *others)).strip()
    return rev[: paper_tables._REV_LENGTH] if rev else ""


def diff_maps(old: dict[str, str], new: dict[str, str]) -> dict[str, list[str]]:
    keys = sorted(set(old) | set(new))
    return {
        "changed": sorted(k for k in keys if k in old and k in new and old[k] != new[k]),
        "added": sorted(k for k in keys if k not in old and k in new),
        "removed": sorted(k for k in keys if k in old and k not in new),
    }


def rehearsal_inputs_at(root: Path, commit: str) -> dict[str, Any]:
    """The held-run in-history rehearsal's input fingerprint, from objects at `commit`."""
    programs = {rel: sha256_bytes(git_bytes(root, commit, rel)) for rel in held_packet.REHEARSAL_INPUT_FILES}
    # `ci_held_owner_packet.rehearsal_report_files` fingerprints every held report first and
    # every admitted report second, each group sorted. Reproduce that ordering exactly: the
    # aggregate input fingerprint is order-sensitive, so one globally sorted tree walk would be
    # a different digest even when every byte string were unchanged.
    report_paths = [*tree_files(root, commit, obs.HELD_DIR), *tree_files(root, commit, obs.RUNS_DIR)]
    reports = {rel: sha256_bytes(git_bytes(root, commit, rel)) for rel in report_paths}
    lines = [f"report {rel} {digest}" for rel, digest in reports.items()]
    lines += [f"program {rel} {digest}" for rel, digest in programs.items()]
    return {
        "input_files": programs,
        "report_files": reports,
        "inputs_sha256": sha256_text("\n".join(lines)),
    }


def heldrun_rehearsal_at(root: Path, commit: str) -> dict[str, Any]:
    stored = json.loads(git_text(root, commit, held_packet.REHEARSAL))
    now = rehearsal_inputs_at(root, commit)
    old_programs = {str(k): str(v) for k, v in (stored.get("input_files") or {}).items()}
    old_reports = {str(k): str(v) for k, v in (stored.get("report_files") or {}).items()}
    programs = diff_maps(old_programs, now["input_files"])
    reports = diff_maps(old_reports, now["report_files"])
    stale = bool(
        stored.get("inputs_sha256") != now["inputs_sha256"]
        or any(programs.values())
        or any(reports.values())
        or not stored.get("report_files")
    )
    return {
        "stored_at_commit": stored.get("at_commit"),
        "stored_inputs_sha256": stored.get("inputs_sha256"),
        "evaluated_inputs_sha256": now["inputs_sha256"],
        "stored_schema": stored.get("schema"),
        "expected_schema": held_packet.REHEARSAL_SCHEMA,
        "decision_in_stored_rehearsal": stored.get("decision"),
        "program_drift": programs,
        "report_file_drift": reports,
        "stale_at_evaluated_content": stale,
        "retake_command": held_packet.REHEARSED_BY,
    }


def waiver_blockers_at(root: Path, commit: str, texts: dict[str, str]) -> dict[str, Any]:
    followup = json.loads(texts["docs/HISTORY-WAIVER-FOLLOWUP.json"])
    owner = json.loads(texts["docs/HISTORY-WAIVER-OWNER-CHECK.json"])
    removal_texts = {
        str(hwc.SCAN_PATH): texts["scripts/secret_scan.py"],
        str(hwc.PRIVACY_DOC): texts["docs/PRIVACY-CI.md"],
        str(hwc.HANDOFF_DOC): texts["docs/HANDOFF.md"],
    }
    removal_digest = runbook_lane.patch_digest_from_texts(removal_texts)
    next_entry = runbook_lane.next_decision_entry(texts["docs/DECISIONS.md"])
    waivers_present = not hwc.waiver_table_is_empty(texts["scripts/secret_scan.py"])
    post = runbook_lane.postdelete_problems(root, commit, followup, removal_digest, next_entry, waivers_present=waivers_present)
    runbook = runbook_lane.runbook_problems(
        root, commit, owner, texts["docs/HISTORY-WAIVER-CLEANUP.md"], removal_digest, waivers_present=waivers_present
    )
    rehearsal = followup["removal_rehearsal"]
    return {
        "post_delete_rehearsal": {
            "stands_at_evaluated_content": not post,
            "problems": post,
            "head_commit": rehearsal["head_commit"],
            "removal_inputs_sha256": rehearsal["removal_inputs_sha256"],
            "evaluated_removal_inputs_sha256": removal_digest,
            "appended_entries": hwf.rehearsed_entry(rehearsal) or [],
            "evaluated_next_free_entry": next_entry,
            "validate_ran": bool(rehearsal.get("validate_ran")),
        },
        "runbook_rehearsal": {
            "stands_at_evaluated_content": not runbook,
            "problems": runbook,
        },
    }


def absence_at(root: Path, commit: str, texts: dict[str, str]) -> dict[str, Any]:
    record = json.loads(texts["docs/PRIVACY-ABSENCE.json"])
    record_commit = str(record.get("commit") or "")
    ancestor = is_ancestor(root, record_commit, commit)
    count: int | None = None
    if ancestor:
        out = cast(str, _git(root, "rev-list", "--count", f"{record_commit}..{commit}")).strip()
        count = int(out)
    return {
        "schema": record.get("schema"),
        "record_commit": record_commit,
        "record_tree": record.get("tree"),
        "record_commit_is_evaluated_commit": record_commit == commit,
        "record_commit_is_ancestor_of_evaluated_commit": ancestor,
        "commits_between_record_and_evaluated_commit": count,
        "lawful_input_for_paper_stamp": (
            "a fresh privacy-absence record taken on the clean content head after the settled red ledger and "
            "close-integration checklist, committed alone immediately before the paper-stamp commit"
        ),
        "present_at_evaluated_content": False,
    }


def hosted_run_inputs_at(texts: dict[str, str]) -> dict[str, Any]:
    """The run-record/ledger inputs the close needs for the evaluated integration branch."""
    run_record = json.loads(texts["docs/CI-RUNS.json"])
    ledger = json.loads(texts["docs/CI-RED-HISTORY.json"])
    branch_row = (run_record.get("branches") or {}).get(INTEGRATION_BRANCH)
    runs = (branch_row or {}).get("runs") or []
    ledger_rows = [row for row in ledger.get("red_runs") or [] if row.get("branch") == INTEGRATION_BRANCH]
    return {
        "branch": INTEGRATION_BRANCH,
        "run_record_schema": run_record.get("schema"),
        "run_record_observed_at": run_record.get("observed_at"),
        "branch_named_in_run_record": branch_row is not None,
        "runs_listed_for_branch": len(runs),
        "run_ids_listed_for_branch": [row.get("id") for row in runs],
        "red_ledger_schema": ledger.get("schema"),
        "red_ledger_rows_for_branch": len(ledger_rows),
        "red_ledger_run_ids_for_branch": [row.get("run_id") for row in ledger_rows],
        "ledger_settlement_input_present": branch_row is not None,
        "network_observation_taken_by_this_lane": False,
    }


def close_order_facts() -> dict[str, Any]:
    keys = [phase.key for phase in cc.ORDER]
    stamp = next(phase for phase in cc.ORDER if phase.key == "paper-stamp")
    position = keys.index("paper-stamp") + 1
    previous = cc.ORDER[position - 2]
    privacy = next(phase for phase in cc.ORDER if phase.key == "privacy-absence")
    return {
        "paper_stamp_phase": stamp.key,
        "paper_stamp_position": position,
        "paper_stamp_command": stamp.command,
        "paper_stamp_commit_rule": "committed alone; never amend",
        "immediately_previous_phase": previous.key,
        "immediately_previous_position": position - 1,
        "privacy_absence_position": keys.index("privacy-absence") + 1,
        "privacy_absence_requires": list(privacy.requires),
        "paper_stamp_retakes": list(stamp.retakes),
        "full_order_before_paper_stamp": keys[: position - 1],
        "later_order_after_paper_stamp": keys[position:],
    }


def evaluate(root: Path) -> dict[str, Any]:
    texts = {rel: git_text(root, INTEGRATION_HEAD, rel) for rel in EVALUATED_INPUTS}
    have = committed_stamp_at(root, INTEGRATION_HEAD)
    want = content_revision_at(root, INTEGRATION_HEAD)
    stamp_due = have != want
    waiver = waiver_blockers_at(root, INTEGRATION_HEAD, texts)
    held = heldrun_rehearsal_at(root, INTEGRATION_HEAD)
    absence = absence_at(root, INTEGRATION_HEAD, texts)
    hosted = hosted_run_inputs_at(texts)
    order = close_order_facts()

    upstream_blockers: list[dict[str, Any]] = []
    if waiver["post_delete_rehearsal"]["problems"]:
        upstream_blockers.append(
            {
                "record": "post-delete-rehearsal",
                "close_order_position": [phase.key for phase in cc.ORDER].index("post-delete-rehearsal") + 1,
                "problems": waiver["post_delete_rehearsal"]["problems"],
            }
        )
    if waiver["runbook_rehearsal"]["problems"]:
        upstream_blockers.append(
            {
                "record": "runbook-rehearsal",
                "close_order_position": [phase.key for phase in cc.ORDER].index("runbook-rehearsal") + 1,
                "problems": waiver["runbook_rehearsal"]["problems"],
            }
        )
    if held["stale_at_evaluated_content"]:
        changed = held["program_drift"]["changed"]
        upstream_blockers.append(
            {
                "record": "held-run-history-rehearsal",
                "close_order_position": [phase.key for phase in cc.ORDER].index("held-run-history-rehearsal") + 1,
                "problems": [
                    "the stored in-history rehearsal was taken on other gate/tolerance program bytes"
                    + (f": changed {', '.join(changed)}" if changed else "")
                ],
            }
        )
    if not hosted["branch_named_in_run_record"]:
        upstream_blockers.append(
            {
                "record": "ci-run-record",
                "close_order_position": [phase.key for phase in cc.ORDER].index("ci-runs-record") + 1,
                "problems": [
                    f"docs/CI-RUNS.json does not name `{INTEGRATION_BRANCH}`, so the pushed integration branch's finished runs are outside the committed run record"
                ],
            }
        )
    if not hosted["ledger_settlement_input_present"]:
        upstream_blockers.append(
            {
                "record": "ci-red-ledger",
                "close_order_position": [phase.key for phase in cc.ORDER].index("ci-red-ledger") + 1,
                "problems": [
                    "the ledger-settlement input is absent: the committed run record does not name the evaluated integration branch; this lane harvests no hosted run itself"
                ],
            }
        )
    upstream_blockers.append(
        {
            "record": "privacy-absence",
            "close_order_position": order["privacy_absence_position"],
            "problems": [
                "the direct predecessor input of paper-stamp has not been lawfully retaken: the committed record names "
                f"{absence['record_commit'][:12] if absence['record_commit'] else 'no commit'}, not fresh post-ledger content at the evaluated head"
            ],
        }
    )

    execution_allowed = stamp_due and not upstream_blockers
    exact_blocker = (
        "paper-stamp is due, but `make paper-tables` is not lawful at the evaluated content: "
        + "; ".join(f"{row['record']} does not stand" for row in upstream_blockers)
    )
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "lane": LANE,
        "evaluated_commit": INTEGRATION_HEAD,
        "verifier_finding": "B2: paper-stamp retake is due",
        "paper_stamp": {
            "committed_stamp": have,
            "content_commit_stamp": want,
            "retake_due": stamp_due,
            "path": paper_tables._PROVENANCE_PATH,
        },
        "close_order": order,
        "lawful_retake_inputs": [
            "a clean tracked work tree",
            "every earlier close-order input stands, including the post-delete and runbook rehearsals, the held-run in-history rehearsal, the settled red ledger and the close-integration checklist",
            "a fresh privacy-absence record of the clean content head, committed alone immediately before the stamp",
            "`make paper-tables` changes no generated table or figure content; only paper/generated/provenance.tex is staged",
            "paper/generated/provenance.tex is committed alone in its own commit and never amended",
        ],
        "upstream_blockers": upstream_blockers,
        "privacy_absence": absence,
        "hosted_run_inputs": hosted,
        "waiver_rehearsals": waiver,
        "heldrun_in_history_rehearsal": held,
        "execution": {
            "paper_tables_executed_by_this_lane": False,
            "paper_stamp_committed_by_this_lane": False,
            "execution_allowed_at_evaluated_content": execution_allowed,
            "reason": exact_blocker,
        },
        "exact_blocker": exact_blocker,
        "required_order_before_paper_stamp_can_be_reconsidered": order["full_order_before_paper_stamp"],
        "not_decided_by_this_lane": list(NOT_DECIDED),
        "decision_entry_policy": (
            "No docs/DECISIONS.md entry is added in this worker lane: writing the next entry here would itself move "
            "the waiver rehearsal's next-free-entry blocker and every content commit would move the stamp again. "
            "This generated blocker artifact is the lane checkpoint; any ordinary integration decision entry belongs to later final content."
        ),
        "evaluated_input_digests": [
            {"path": rel, "sha256": sha256_bytes(git_bytes(root, INTEGRATION_HEAD, rel))} for rel in EVALUATED_INPUTS
        ],
        "generator_input_digests": [
            {"path": rel, "sha256": sha256_bytes((root / rel).read_bytes())} for rel in GENERATOR_INPUTS
        ],
    }
    return report


def render(report: dict[str, Any]) -> str:
    stamp = report["paper_stamp"]
    order = report["close_order"]
    waiver = report["waiver_rehearsals"]
    held = report["heldrun_in_history_rehearsal"]
    absence = report["privacy_absence"]
    hosted = report["hosted_run_inputs"]
    lines = [
        "# Paper-stamp retake lane: exact close-order blocker",
        "",
        "<!-- Rendered by scripts/paperstamp_retake_due_repair.py from blocker.json. Do not edit. -->",
        "",
        f"Evaluated content: `{report['evaluated_commit']}` (the wave-27 integrated head this worker branch was cut from).",
        "",
        f"**Verifier finding:** {report['verifier_finding']}.",
        "",
        "## Stamp fact",
        "",
        f"`{stamp['path']}` at the evaluated commit carries `{stamp['committed_stamp']}`; the newest non-stamp content commit there stamps as `{stamp['content_commit_stamp']}`. The retake is therefore due: **{str(stamp['retake_due']).lower()}**.",
        "",
        "That due stamp is not by itself permission to run `make paper-tables`. In `scripts/close_chain.py`, `paper-stamp` is phase "
        f"{order['paper_stamp_position']}, immediately after `{order['immediately_previous_phase']}` at phase {order['immediately_previous_position']}; the stamp is committed alone and never amended.",
        "",
        "## Lawful retake inputs",
        "",
    ]
    lines += [f"- {item}" for item in report["lawful_retake_inputs"]]
    lines += [
        "",
        "## Blockers at the evaluated content",
        "",
    ]
    for row in report["upstream_blockers"]:
        lines.append(f"- `{row['record']}` (close-order phase {row['close_order_position']}): " + "; ".join(row["problems"]) + ".")
    lines += [
        "",
        "Machine-checkable details:",
        "",
        f"- post-delete rehearsal: validate ran **{str(waiver['post_delete_rehearsal']['validate_ran']).lower()}**, appended {', '.join(f'`{x}`' for x in waiver['post_delete_rehearsal']['appended_entries']) or 'no entry'}, while the next free entry at the evaluated content is `{waiver['post_delete_rehearsal']['evaluated_next_free_entry']}`.",
        f"- runbook rehearsal: {'; '.join(waiver['runbook_rehearsal']['problems'])}.",
        f"- held-run in-history rehearsal: stored input fingerprint `{held['stored_inputs_sha256']}`, evaluated input fingerprint `{held['evaluated_inputs_sha256']}`, changed gate/tolerance programs: {', '.join(f'`{x}`' for x in held['program_drift']['changed']) or 'none'}.",
        f"- hosted-run inputs: `{hosted['branch']}` named in the run record: **{str(hosted['branch_named_in_run_record']).lower()}**; red-ledger rows for it: `{hosted['red_ledger_rows_for_branch']}`. This lane takes no network observation and harvests no run.",
        f"- privacy absence: committed record names `{absence['record_commit']}`; it is not the fresh post-ledger record the close order requires before the stamp.",
        "",
        "## What this lane did",
        "",
        "This lane did **not** execute `make paper-tables`, commit a stamp, run a rehearsal, retake a snapshot, ledger a run, write an owner decision, publish, deposit, tag, open a pull request, take an arXiv action or close. The exact blocker is machine-visible in `blocker.json`.",
        "",
        report["decision_entry_policy"],
        "",
        "## Limits",
        "",
        "This is procedural blocker evidence at one immutable commit, not validation-green evidence and not a close record. It does not prove that every environment-dependent record stands; the named upstream failures are sufficient to forbid the stamp regardless. The first recovery work remains the rehearsal and close-order cascade in `docs/CLOSE-CHAIN.md`, at integration scope and then-current content. No frozen input, label, membership manifest, registered record or scientific result artifact is an input to or output of this lane.",
        "",
    ]
    return "\n".join(lines)


def canonical(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, ensure_ascii=False) + "\n"


def write(root: Path) -> int:
    report = evaluate(root)
    if not report["paper_stamp"]["retake_due"]:
        print("paperstamp-retake-due-repair: the stamp is not due; a due-retake blocker artifact would be false evidence", file=sys.stderr)
        return 2
    if report["execution"]["execution_allowed_at_evaluated_content"]:
        print("paperstamp-retake-due-repair: the inputs stand; a blocker artifact would be false evidence", file=sys.stderr)
        return 2
    (root / OUT_DIR).mkdir(parents=True, exist_ok=True)
    (root / JSON_PATH).write_text(canonical(report))
    (root / MD_PATH).write_text(render(report))
    print(f"paperstamp-retake-due-repair: wrote {JSON_PATH} and {MD_PATH}; stamp retake correctly not executed.")
    return 0


def check(root: Path) -> int:
    report = evaluate(root)
    problems: list[str] = []
    if not (root / JSON_PATH).exists() or (root / JSON_PATH).read_text() != canonical(report):
        problems.append(f"{JSON_PATH} is not the generated blocker evidence")
    if not (root / MD_PATH).exists() or (root / MD_PATH).read_text() != render(report):
        problems.append(f"{MD_PATH} is not the rendering of {JSON_PATH}")
    if not report["paper_stamp"]["retake_due"]:
        problems.append("the stamp is not due at the evaluated commit, so this lane evidence is the wrong artifact")
    if report["execution"]["execution_allowed_at_evaluated_content"]:
        problems.append("the close-order inputs stand at the evaluated commit, so blocker evidence is the wrong artifact")
    if report["execution"]["paper_tables_executed_by_this_lane"] is not False:
        problems.append("the execution record does not say the stamp retake was not executed")
    for problem in problems:
        print(f"paperstamp-retake-due-repair: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("paperstamp-retake-due-repair: blocker evidence current; out-of-order stamp retake correctly not executed.")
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
