"""The close-order rehearsal sequence as data, and a live preflight that starts none of it.

    python3 scripts/closeorder_rehearsal_sequence.py --write
    python3 scripts/closeorder_rehearsal_sequence.py --check
    python3 scripts/closeorder_rehearsal_sequence.py --preflight [--step KEY] [--validation-log FILE] [--json]

Three heavyweight rehearsals stand between a green exact-head validation and the close:
`make waiver-followup-rehearse` (the validation-bearing post-delete rehearsal),
`make waiver-runbook-rehearse`, and the held-run owner packet's in-history rehearsal inside its
two-commit procedure. Their order was held by three programs that each know a part of it
(`scripts/close_chain.py`, `scripts/waiver_rehearsal_chain.py`,
`scripts/heldrun_rehearsal_execution_readiness.py`). This module joins the parts into one ordered
plan, checks that the three models agree, and gives each step named preflight controls.

`--write`/`--check` maintain the committed plan. The plan holds only what the programs encode:
it stores no live freshness reading, so a rehearsal that succeeds does not make it false.
`--preflight` reads the checkout as it stands and says, step by step, which record stands, which
step is next, and whether that step is GO or NO-GO. Exit 0 is GO for the next owed step (or
nothing owed), 1 is NO-GO, 2 is a plan whose models disagree.

Nothing here runs a rehearsal, runs validation, uses the network, writes a tracked file other
than the plan, or decides an owner, waiver, held-run, publication or close question.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ci_held_owner_packet as held_packet  # noqa: E402
import close_chain as cc  # noqa: E402
import closeorder_rehearsal_precondition_cascade as cascade  # noqa: E402
import dinov2_observations as obs  # noqa: E402
import heldrun_rehearsal_execution_readiness as held_readiness  # noqa: E402
import history_waiver_owner as owner  # noqa: E402
import postdelete_execution_readiness as postdelete_readiness  # noqa: E402
import waiver_owner_decision_package as waiver_package  # noqa: E402
import waiver_rehearsal_chain as waiver_chain  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = Path("docs/observations/closeorder-rehearsal-sequence")
JSON_PATH = OUT_DIR / "sequence-plan.json"
MD_PATH = OUT_DIR / "sequence-plan.md"
SCHEMA = "vernier.closeorder-rehearsal-sequence/1"
PREFLIGHT_SCHEMA = "vernier.closeorder-rehearsal-sequence-preflight/1"
GENERATED_BY = "python3 scripts/closeorder_rehearsal_sequence.py --write"
CHECKED_BY = "python3 scripts/closeorder_rehearsal_sequence.py --check"
PREFLIGHT_COMMAND = "python3 scripts/closeorder_rehearsal_sequence.py --preflight --validation-log <canonical validation log of HEAD>"

ADMISSION = "admission"
PREREQUISITES = "pre-rehearsal-input-freshness"
POST_DELETE = waiver_chain.POST_DELETE
RUNBOOK = waiver_chain.RUNBOOK
WAIVER_PACKAGE = "waiver-owner-package"
HELD = "held-run-history-rehearsal"
FOLLOWERS = "generated-followers"
FINAL_VALIDATION = "final-exact-head-validation"
REHEARSALS = (POST_DELETE, RUNBOOK, HELD)

NOT_DECIDED = ("owner", "waiver", "held-run", "publication", "deposit", "tag", "pull-request", "arXiv", "close")
OUT_OF_ORDER_LABEL = "worker-scope freshness retake; not a close-order rehearsal"
GO, NO_GO = "GO", "NO-GO"

# Control ids. Each is a question `--preflight` asks of the checkout; none starts a command.
C_LOG = "green-exact-head-validation-log"
C_CLEAN = "clean-work-tree"
C_PYTHON = "python-3-11"
C_ORDER = "retake-order-exists"
C_ASKABLE = "every-prerequisite-could-be-asked"
C_PREREQ = "prerequisite-records-of-this-checkout"
C_POSTDELETE_PACKAGE = "postdelete-execution-package-go"
C_UPSTREAM = "upstream-steps-complete"
C_HELD_PREFLIGHT = "heldrun-two-commit-preflight-go"
C_HELD_PACKAGE = "heldrun-execution-package-current"
C_LOG_FINAL = "green-exact-head-validation-log-after-the-last-rehearsal-commit"

CONTROL_MEANING = {
    C_LOG: "a canonical validation log with rc=0, a clean worktree, `make validate` or `make -k validate`, Python 3.11 and head equal to HEAD (`closeorder_rehearsal_precondition_cascade.validation_log_blockers`)",
    C_CLEAN: "`git status --porcelain` is empty: every rehearsal clones the commit, not the work tree",
    C_PYTHON: "the interpreter asking is Python 3.11",
    C_ORDER: "`history_waiver_owner.retake_order` is not circular and `close_chain.violations` of the encoded order is empty",
    C_ASKABLE: "no prerequisite's freshness question failed to start (`waiver_rehearsal_chain.CANNOT_ASK`); an unasked question is not a current record",
    C_PREREQ: "every prerequisite record is of this checkout (`waiver_rehearsal_chain.detect`)",
    C_POSTDELETE_PACKAGE: "`postdelete_execution_readiness.preflight` ends in GO",
    C_UPSTREAM: "every step this one depends on is complete, in order; a record that reads current while an earlier step is owed is provisional",
    C_HELD_PREFLIGHT: "`heldrun_rehearsal_execution_readiness.preflight` reports no finding",
    C_HELD_PACKAGE: "`heldrun_rehearsal_execution_readiness.check` reports no finding",
    C_LOG_FINAL: "the same log rule as admission, asked of the head that holds the last rehearsal commit; the admission log is of an earlier head and does not answer it",
}


def canonical(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip() or done.stdout.strip() or "git failed")
    return done.stdout.strip()


def _phase(key: str) -> Any:
    return next((phase for phase in cc.ORDER if phase.key == key), None)


def _positions() -> dict[str, int]:
    return {phase.key: position for position, phase in enumerate(cc.ORDER, 1)}


def prerequisite_keys() -> list[str]:
    """Records that must be of this checkout before the first rehearsal, by either model."""
    wanted: set[str] = set()
    for key in (POST_DELETE, RUNBOOK):
        wanted.update(waiver_chain.BY_KEY[key].after)
        wanted.update(_phase(key).requires)
    wanted -= set(REHEARSALS)
    chain_order = [step.key for step in waiver_chain.STEPS]
    return sorted(wanted, key=lambda key: (chain_order.index(key) if key in chain_order else len(chain_order), key))


def steps() -> list[dict[str, Any]]:
    """The sequence. Every dependency, command and path is read from the program that owns it."""
    positions = _positions()
    prerequisites = prerequisite_keys()

    def phase_facts(key: str) -> dict[str, Any]:
        phase = _phase(key)
        chain_step = waiver_chain.BY_KEY.get(key)
        return {
            "close_chain_phase": key,
            "close_chain_position": positions[key],
            "close_chain_requires": list(phase.requires),
            "waiver_chain_after": list(chain_step.after) if chain_step else None,
        }

    return [
        {
            "key": ADMISSION,
            "kind": "gate",
            "heavy": False,
            "command": cascade.lawful_cascade()[0]["command"],
            "depends_on": [],
            "preflight_controls": [C_LOG, C_CLEAN, C_PYTHON, C_ORDER],
            "complete_when": "every control holds; asked again before each heavyweight step, because a commit moves HEAD away from the log",
            "commit_paths_exactly": [],
        },
        {
            "key": PREREQUISITES,
            "kind": "freshness",
            "heavy": False,
            "command": "python3 scripts/waiver_rehearsal_chain.py status --json",
            "depends_on": [],
            "records": prerequisites,
            "retake_commands": {key: waiver_chain.BY_KEY[key].command for key in prerequisites},
            "preflight_controls": [C_ASKABLE, C_PREREQ],
            "complete_when": "every named record is of this checkout; a stale one is retaken by its own command in waiver-chain order and committed before the first rehearsal",
            "commit_paths_exactly": [],
        },
        {
            "key": POST_DELETE,
            "kind": "rehearsal",
            "heavy": True,
            "command": cascade.POSTDELETE_COMMAND,
            "validation_bearing": True,
            "depends_on": [ADMISSION, PREREQUISITES],
            **phase_facts(POST_DELETE),
            "preflight_controls": [C_LOG, C_CLEAN, C_PYTHON, C_ORDER, C_UPSTREAM, C_POSTDELETE_PACKAGE],
            "complete_when": "`history_waiver_owner.post_delete_rehearsal_problems` is empty; a record whose run did not include `make validate` is not complete",
            "commit_paths_exactly": list(cc.FOLLOWUP),
        },
        {
            "key": RUNBOOK,
            "kind": "rehearsal",
            "heavy": True,
            "command": cascade.RUNBOOK_COMMAND,
            "depends_on": [POST_DELETE],
            **phase_facts(RUNBOOK),
            "preflight_controls": [C_CLEAN, C_PYTHON, C_ORDER, C_UPSTREAM],
            "complete_when": "`history_waiver_owner.runbook_rehearsal_problems` is empty after the post-delete record is committed",
            "commit_paths_exactly": list(cc.OWNER),
        },
        {
            "key": WAIVER_PACKAGE,
            "kind": "generated-package",
            "heavy": False,
            "command": _phase(WAIVER_PACKAGE).command + " && make check-waiver-owner-d149-d211",
            "depends_on": [POST_DELETE, RUNBOOK],
            **phase_facts(WAIVER_PACKAGE),
            "preflight_controls": [C_CLEAN, C_UPSTREAM],
            "complete_when": "`waiver_owner_decision_package.check` is empty",
            "commit_paths_exactly": list(cc.WAIVER_OWNER_PACKAGE),
        },
        {
            "key": HELD,
            "kind": "rehearsal",
            "heavy": True,
            "command": cascade.HELDRUN_COMMAND,
            "only_inside": str(held_readiness.MD_PATH),
            "depends_on": [POST_DELETE, RUNBOOK, WAIVER_PACKAGE],
            **phase_facts(HELD),
            "preflight_controls": [C_CLEAN, C_PYTHON, C_UPSTREAM, C_HELD_PACKAGE, C_HELD_PREFLIGHT],
            "complete_when": "`ci_held_owner_packet.rehearsal_input_drift` is not stale and `ci_held_owner_packet.check` reports no finding",
            "commit_paths_exactly": list(held_readiness.RETAKE_PATHS),
            "two_commit_procedure": held_readiness.path_contract(),
        },
        {
            "key": FOLLOWERS,
            "kind": "generated-followers",
            "heavy": False,
            "command": cascade.GENERATED_BY,
            "depends_on": [HELD],
            "preflight_controls": [C_UPSTREAM],
            "complete_when": "the committed precondition cascade packet is what its generator writes now; every rehearsal commit above moves it, so it is asked last",
            "commit_paths_exactly": [str(cascade.JSON_PATH), str(cascade.MD_PATH)],
        },
        {
            "key": FINAL_VALIDATION,
            "kind": "validation",
            "heavy": True,
            "command": "make validate",
            "depends_on": [FOLLOWERS],
            "preflight_controls": [C_UPSTREAM, C_LOG_FINAL],
            "complete_when": "a canonical green log of the head that holds every commit above; this module reads such a log and never produces one",
            "commit_paths_exactly": [],
        },
    ]


def model_problems(plan_steps: list[dict[str, Any]]) -> list[str]:
    """Where the sequence disagrees with the close chain, the waiver chain or the held-run package."""
    problems: list[str] = []
    index = {row["key"]: position for position, row in enumerate(plan_steps)}
    if len(index) != len(plan_steps):
        problems.append("a step key is repeated")
    for row in plan_steps:
        for dep in row["depends_on"]:
            if dep not in index:
                problems.append(f"`{row['key']}` depends on `{dep}`, which is not a step")
            elif index[dep] >= index[row["key"]]:
                problems.append(f"`{row['key']}` depends on `{dep}`, which does not come before it")
        for control in row["preflight_controls"]:
            if control not in CONTROL_MEANING:
                problems.append(f"`{row['key']}` names control `{control}`, which has no meaning")
        if row["heavy"] and row["kind"] == "rehearsal" and C_UPSTREAM not in row["preflight_controls"]:
            problems.append(f"`{row['key']}` is a rehearsal without the upstream-order control")

    def closure(key: str) -> set[str]:
        seen: set[str] = set()
        todo = [key]
        while todo:
            current = todo.pop()
            for dep in next((row["depends_on"] for row in plan_steps if row["key"] == current), []):
                if dep not in seen:
                    seen.add(dep)
                    todo.append(dep)
        return seen

    covered_by_prerequisites = set(next((row.get("records", []) for row in plan_steps if row["key"] == PREREQUISITES), []))
    phased = [row for row in plan_steps if row.get("close_chain_phase")]
    for row in phased:
        before = closure(row["key"])
        have = before | (covered_by_prerequisites if PREREQUISITES in before else set())
        for source, wanted in (("close chain requires", row["close_chain_requires"]), ("waiver chain orders it after", row["waiver_chain_after"] or [])):
            for key in wanted:
                if key not in have:
                    problems.append(f"`{row['key']}`: the {source} `{key}`, which the sequence does not put before it")
    for earlier, later in zip(phased, phased[1:], strict=False):
        if earlier["close_chain_position"] >= later["close_chain_position"]:
            problems.append(f"`{earlier['key']}` precedes `{later['key']}` here but not in the close chain")
    heavy_keys = [row["key"] for row in plan_steps if row["kind"] == "rehearsal"]
    if heavy_keys != list(REHEARSALS):
        problems.append(f"the rehearsals are {heavy_keys}, not {list(REHEARSALS)}")
    if not plan_steps or plan_steps[-1]["key"] != FINAL_VALIDATION:
        problems.append("the sequence does not end in a fresh exact-head validation")
    held_row = next((row for row in plan_steps if row["key"] == HELD), None)
    if held_row is not None:
        package = held_readiness.close_order_position(_ROOT)
        if sorted(package["upstream_rehearsal_preconditions"]) != sorted(held_row["depends_on"]):
            problems.append("the held-run package's upstream preconditions are not this sequence's dependencies of the held-run step")
        if held_readiness.HEAVY_COMMAND != held_row["command"]:
            problems.append("the held-run package names another heavyweight command")
    problems.extend(f"close chain: {problem}" for problem in cc.violations(cc.ORDER))
    return problems


def held_dependencies() -> dict[str, Any]:
    """What the held-run retake depends on by bytes, and what it depends on by order only."""
    waiver_artifacts = sorted({*cc.FOLLOWUP, *cc.OWNER, *cc.WAIVER_OWNER_PACKAGE})
    programs = list(held_packet.REHEARSAL_INPUT_FILES)
    return {
        "fingerprinted_program_inputs": programs,
        "fingerprinted_report_directories": [str(obs.HELD_DIR), str(obs.RUNS_DIR)],
        "waiver_artifacts": waiver_artifacts,
        "fingerprinted_programs_that_are_waiver_artifacts": sorted(set(programs) & set(waiver_artifacts)),
        "order_dependencies": list(_phase(HELD).requires),
        "reading": (
            "the retake's fingerprint is its programs and the report files under the two directories; the upstream waiver steps are a sequencing "
            "dependency of the close order, enforced by the held-run package's preflight, not an input of the measurement"
        ),
        "out_of_order_rule": {
            "label": OUT_OF_ORDER_LABEL,
            "applies_when": f"the two-commit retake is run while `{C_UPSTREAM}` does not hold for `{HELD}`",
            "consequence": (
                "it can make the packet's own freshness gates current and is a deviation to disclose in a decision entry; it does not complete "
                f"`{HELD}` in this sequence, and `--preflight` keeps answering {NO_GO} for the step until the upstream steps are complete"
            ),
        },
        "live_reading_is_printed_by": "python3 scripts/closeorder_rehearsal_sequence.py --preflight --step " + HELD,
    }


def plan() -> dict[str, Any]:
    plan_steps = steps()
    return {
        "schema": SCHEMA,
        "generated_by": GENERATED_BY,
        "checked_by": CHECKED_BY,
        "purpose": (
            "one ordered, machine-checked sequence for the close-order rehearsals and the gates around them, with named preflight controls; "
            "a plan and a preflight, not a rehearsal"
        ),
        "live_state_policy": (
            "no freshness reading, digest of a rehearsal record or validation result is stored here; `--preflight` reads them from the checkout, "
            "so the plan stays true across the retakes it describes and changes only when a program that owns part of the order changes"
        ),
        "steps": plan_steps,
        "controls": [{"id": key, "holds_when": meaning} for key, meaning in CONTROL_MEANING.items()],
        "model_agreement": {
            "sources": ["scripts/close_chain.py", "scripts/waiver_rehearsal_chain.py", "scripts/heldrun_rehearsal_execution_readiness.py", "scripts/closeorder_rehearsal_precondition_cascade.py"],
            "problems": model_problems(plan_steps),
        },
        "held_run_dependencies": held_dependencies(),
        "evidence_classes": {
            "completed": "the command reached its end and its record is committed; green or red as recorded",
            "interrupted": "incomplete: neither red nor green, never read as a completed positive or negative rehearsal, and retaken from the same step",
            "provisional": "a later record that reads current while an earlier step is owed; asked again after the earlier step is committed",
        },
        "outside_this_sequence": [
            "a test expectation that pins an earlier recorded observation is reset only in the open, with a decision entry, never by this sequence",
            "an owner ruling (a waiver, a held-run disposition) is the owner's dated entry; no step here stands for it",
            "if no green exact-head validation log can exist, admission stays NO-GO and the sequence does not start; this module does not resolve that",
        ],
        "execution": {
            "rehearsals_executed": [],
            "validation_executed": False,
            "network_used": False,
            "tracked_files_written_by_preflight": [],
        },
        "not_decided": list(NOT_DECIDED),
    }


def render(value: dict[str, Any]) -> str:
    lines = [
        "# Close-order rehearsal sequence plan",
        "",
        f"<!-- Rendered by scripts/closeorder_rehearsal_sequence.py from {JSON_PATH.name}. Do not edit. -->",
        "",
        "A plan and a preflight. It runs no rehearsal and no validation, and decides none of: " + ", ".join(value["not_decided"]) + ".",
        "",
        value["live_state_policy"][0].upper() + value["live_state_policy"][1:] + ".",
        "",
        f"Ask the checkout with `{PREFLIGHT_COMMAND}`.",
        "",
        "## Sequence",
        "",
    ]
    for number, row in enumerate(value["steps"], 1):
        heavy = " (heavyweight)" if row["heavy"] else ""
        lines.append(f"{number}. **{row['key']}**{heavy} — `{row['command']}`")
        if row.get("only_inside"):
            lines.append(f"   - only inside the two-commit procedure of `{row['only_inside']}`")
        if row["depends_on"]:
            lines.append("   - after: " + ", ".join(f"`{key}`" for key in row["depends_on"]))
        if row.get("records"):
            lines.append("   - records: " + ", ".join(f"`{key}`" for key in row["records"]))
        lines.append("   - controls: " + ", ".join(f"`{key}`" for key in row["preflight_controls"]))
        lines.append(f"   - complete when: {row['complete_when']}")
        if row["commit_paths_exactly"]:
            lines.append("   - commit exactly: " + ", ".join(f"`{path}`" for path in row["commit_paths_exactly"]))
    lines += ["", "## Preflight controls", ""]
    lines.extend(f"- `{row['id']}`: {row['holds_when']}" for row in value["controls"])
    agreement = value["model_agreement"]
    lines += ["", "## Agreement of the order models", "", "Read from " + ", ".join(f"`{path}`" for path in agreement["sources"]) + "."]
    if agreement["problems"]:
        lines.extend(f"- DISAGREES: {problem}" for problem in agreement["problems"])
    else:
        lines.append("The sequence, the close chain, the waiver chain and the held-run package agree on the order.")
    held = value["held_run_dependencies"]
    lines += [
        "",
        "## Held-run in-history rehearsal: byte dependencies and order dependencies",
        "",
        "Fingerprinted programs: " + ", ".join(f"`{path}`" for path in held["fingerprinted_program_inputs"]) + ".",
        "",
        "Fingerprinted report directories: " + ", ".join(f"`{path}`" for path in held["fingerprinted_report_directories"]) + ".",
        "",
        "Fingerprinted programs that are waiver artifacts: "
        + (", ".join(f"`{path}`" for path in held["fingerprinted_programs_that_are_waiver_artifacts"]) or "none")
        + ". Order dependencies: "
        + ", ".join(f"`{key}`" for key in held["order_dependencies"])
        + ".",
        "",
        held["reading"][0].upper() + held["reading"][1:] + ".",
        "",
        f"Out of order (**{held['out_of_order_rule']['label']}**): applies when {held['out_of_order_rule']['applies_when']}; {held['out_of_order_rule']['consequence']}.",
        "",
        "## Evidence classes",
        "",
    ]
    lines.extend(f"- **{key}**: {meaning}" for key, meaning in value["evidence_classes"].items())
    lines += ["", "## Outside this sequence", ""]
    lines.extend(f"- {item}" for item in value["outside_this_sequence"])
    lines.append("")
    return "\n".join(lines)


def check(root: Path) -> list[str]:
    value = plan()
    problems = [f"order models disagree: {problem}" for problem in value["model_agreement"]["problems"]]
    if not (root / JSON_PATH).is_file() or (root / JSON_PATH).read_text() != canonical(value):
        problems.append(f"{JSON_PATH} is not the generated plan: `{GENERATED_BY}`")
    if not (root / MD_PATH).is_file() or (root / MD_PATH).read_text() != render(value):
        problems.append(f"{MD_PATH} is not the rendering of {JSON_PATH}: `{GENERATED_BY}`")
    return problems


def _control(key: str, holds: bool, detail: Any) -> dict[str, Any]:
    return {"id": key, "holds": bool(holds), "detail": detail}


def live_facts(root: Path, validation_path: Path | None) -> dict[str, Any]:
    """Every live reading the preflight uses, each from the program that owns it. Starts nothing."""
    head = _git(root, "rev-parse", "HEAD")
    if validation_path is None:
        log_blockers = [{"id": "exact-head-validation-evidence-missing", "detail": "no canonical validation log was supplied"}]
    else:
        try:
            log_blockers = cascade.validation_log_blockers(validation_path.read_text(), current_head=head)
        except (OSError, UnicodeDecodeError) as exc:
            log_blockers = [{"id": "exact-head-validation-evidence-unreadable", "detail": str(exc)}]
    dirty = [line for line in _git(root, "status", "--porcelain").splitlines() if line]
    post = owner.post_delete_rehearsal_problems(root)
    runbook = owner.runbook_rehearsal_problems(root)
    chain_problems, _unusable = waiver_chain.detect(root)
    held_findings, _notes = held_packet.check(root)
    held_preflight, held_preflight_notes = held_readiness.preflight(root)
    drift = held_packet.rehearsal_input_drift(root)
    reports = sorted(held_packet.rehearsal_report_files(root))
    waiver_artifacts = {*cc.FOLLOWUP, *cc.OWNER, *cc.WAIVER_OWNER_PACKAGE}
    return {
        "head": head,
        "log_blockers": log_blockers,
        "dirty": dirty,
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
        "retake_order": owner.retake_order(post, runbook),
        "close_chain_violations": cc.violations(cc.ORDER),
        "chain_problems": chain_problems,
        "post_delete_problems": post,
        "runbook_problems": runbook,
        "waiver_package_problems": waiver_package.check(root),
        "postdelete_package": postdelete_readiness.preflight(root),
        "held_package_problems": held_readiness.check(root),
        "held_preflight_findings": held_preflight,
        "held_preflight_notes": held_preflight_notes,
        "held_drift": cascade.compact_drift(drift),
        "held_packet_findings": held_findings,
        "held_fingerprinted_reports_that_are_waiver_artifacts": sorted(set(reports) & waiver_artifacts),
        "cascade_packet_current": (root / cascade.JSON_PATH).is_file() and (root / cascade.JSON_PATH).read_text() == cascade.canonical(cascade.evaluate(root)),
    }


def evaluate_preflight(facts: dict[str, Any], plan_steps: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Pure: the step states and the verdict that follow from the live facts."""
    plan_steps = plan_steps if plan_steps is not None else steps()
    disagreements = model_problems(plan_steps)
    prerequisites = next(row["records"] for row in plan_steps if row["key"] == PREREQUISITES)
    stale = {key: facts["chain_problems"].get(key, []) for key in prerequisites if facts["chain_problems"].get(key)}
    unasked = {key: reasons for key, reasons in stale.items() if any(reason.startswith(waiver_chain.CANNOT_ASK) for reason in reasons)}
    order = facts["retake_order"]
    drift = facts["held_drift"]
    record_stands = {
        ADMISSION: not facts["log_blockers"] and not facts["dirty"] and facts["python"] == "3.11" and not order["blocked"] and not facts["close_chain_violations"],
        PREREQUISITES: not stale,
        POST_DELETE: not facts["post_delete_problems"],
        RUNBOOK: not facts["runbook_problems"],
        WAIVER_PACKAGE: not facts["waiver_package_problems"],
        HELD: not drift["stale"] and not facts["held_packet_findings"],
        FOLLOWERS: bool(facts["cascade_packet_current"]),
        FINAL_VALIDATION: not facts["log_blockers"],
    }
    why_not = {
        ADMISSION: [row["detail"] for row in facts["log_blockers"]],
        PREREQUISITES: [f"{key}: {reason}" for key, reasons in stale.items() for reason in reasons],
        POST_DELETE: facts["post_delete_problems"],
        RUNBOOK: facts["runbook_problems"],
        WAIVER_PACKAGE: facts["waiver_package_problems"],
        HELD: [*facts["held_packet_findings"], *(["the committed rehearsal is stale by its input fingerprints"] if drift["stale"] else [])],
        FOLLOWERS: [] if facts["cascade_packet_current"] else ["the committed precondition cascade packet is not what its generator writes now"],
        FINAL_VALIDATION: [row["detail"] for row in facts["log_blockers"]],
    }
    rows: list[dict[str, Any]] = []
    complete: dict[str, bool] = {}
    for row in plan_steps:
        key = row["key"]
        owed_upstream = [dep for dep in row["depends_on"] if dep != ADMISSION and not complete.get(dep, False)]
        upstream_ok = not owed_upstream
        # Admission gates the start of work, not the standing of a record: a record that stands
        # needs no admission, and the final validation is its own log question.
        complete[key] = record_stands[key] and upstream_ok
        controls: list[dict[str, Any]] = []
        for control in row["preflight_controls"]:
            if control in (C_LOG, C_LOG_FINAL):
                controls.append(_control(control, not facts["log_blockers"], facts["log_blockers"]))
            elif control == C_CLEAN:
                controls.append(_control(control, not facts["dirty"], f"{len(facts['dirty'])} path(s) differ from HEAD"))
            elif control == C_PYTHON:
                controls.append(_control(control, facts["python"] == "3.11", facts["python"]))
            elif control == C_ORDER:
                controls.append(_control(control, not order["blocked"] and not facts["close_chain_violations"], [order["why"], *facts["close_chain_violations"]]))
            elif control == C_ASKABLE:
                controls.append(_control(control, not unasked, unasked))
            elif control == C_PREREQ:
                controls.append(_control(control, not stale, stale))
            elif control == C_POSTDELETE_PACKAGE:
                failing = [check_row for check_row in facts["postdelete_package"]["checks"] if check_row["answer"] != "ok"]
                controls.append(_control(control, facts["postdelete_package"]["verdict"] == GO, failing))
            elif control == C_UPSTREAM:
                controls.append(_control(control, upstream_ok, owed_upstream))
            elif control == C_HELD_PACKAGE:
                controls.append(_control(control, not facts["held_package_problems"], facts["held_package_problems"]))
            elif control == C_HELD_PREFLIGHT:
                controls.append(_control(control, not facts["held_preflight_findings"], facts["held_preflight_findings"]))
        go = all(control["holds"] for control in controls)
        if complete[key]:
            state = "complete"
        elif record_stands[key] and not upstream_ok:
            state = "provisional"
        else:
            state = "owed"
        out = {
            "key": key,
            "command": row["command"],
            "heavy": row["heavy"],
            "state": state,
            "record_stands": record_stands[key],
            "record_problems": why_not[key],
            "controls": controls,
            "start": GO if go else NO_GO,
        }
        if key == HELD:
            out["drift"] = drift
            out["fingerprinted_reports_that_are_waiver_artifacts"] = facts["held_fingerprinted_reports_that_are_waiver_artifacts"]
            if not upstream_ok:
                out["a_retake_now_would_be"] = OUT_OF_ORDER_LABEL
        rows.append(out)
    work = [row for row in rows if row["key"] != ADMISSION and row["state"] != "complete"]
    next_step = work[0] if work else None
    if disagreements:
        verdict = NO_GO
    elif next_step is None:
        verdict = GO
    else:
        verdict = next_step["start"]
    return {
        "schema": PREFLIGHT_SCHEMA,
        "head_commit": facts["head"],
        "model_problems": disagreements,
        "steps": rows,
        "nothing_owed": next_step is None and not disagreements,
        "next_step": next_step["key"] if next_step else None,
        "next_command": next_step["command"] if next_step else None,
        "verdict": verdict,
        "blocking_controls": [control["id"] for control in next_step["controls"] if not control["holds"]] if next_step else [],
        "commands_this_preflight_does_not_run": [row["command"] for row in plan_steps if row["heavy"]],
        "not_decided": list(NOT_DECIDED),
    }


def preflight_exit(result: dict[str, Any], step: str | None) -> int:
    if result["model_problems"]:
        return 2
    if step is None:
        return 0 if result["verdict"] == GO else 1
    row = next(row for row in result["steps"] if row["key"] == step)
    if row["state"] == "complete":
        return 0
    return 0 if result["next_step"] == step and row["start"] == GO else 1


def print_preflight(result: dict[str, Any], step: str | None) -> None:
    tag = "closeorder-rehearsal-sequence"
    for problem in result["model_problems"]:
        print(f"{tag}: order models disagree: {problem}", file=sys.stderr)
    for row in result["steps"]:
        if step is not None and row["key"] != step:
            continue
        print(f"{tag}: {row['key']}: {row['state']}; start {row['start']}")
        for problem in row["record_problems"]:
            print(f"{tag}:   record: {problem}")
        for control in row["controls"]:
            if not control["holds"]:
                print(f"{tag}:   control `{control['id']}` does not hold: {json.dumps(control['detail'], ensure_ascii=False)}")
        if row.get("a_retake_now_would_be"):
            print(f"{tag}:   a retake now would be: {row['a_retake_now_would_be']}")
    if result["nothing_owed"]:
        print(f"{tag}: nothing owed at {result['head_commit'][:12]}; no rehearsal or validation executed.")
    else:
        print(f"{tag}: next step `{result['next_step']}` (`{result['next_command']}`): {result['verdict']}; no rehearsal or validation executed.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--preflight", action="store_true")
    parser.add_argument("--step", choices=[row["key"] for row in steps()])
    parser.add_argument("--validation-log", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write:
        value = plan()
        (root / OUT_DIR).mkdir(parents=True, exist_ok=True)
        (root / JSON_PATH).write_text(canonical(value))
        (root / MD_PATH).write_text(render(value))
        print(f"closeorder-rehearsal-sequence: wrote {JSON_PATH} and {MD_PATH}; no rehearsal or validation executed.")
        return 2 if value["model_agreement"]["problems"] else 0
    if args.check:
        problems = check(root)
        for problem in problems:
            print(f"closeorder-rehearsal-sequence: {problem}", file=sys.stderr)
        if problems:
            return 1
        print("closeorder-rehearsal-sequence: plan current and the order models agree; no rehearsal or validation executed.")
        return 0
    result = evaluate_preflight(live_facts(root, args.validation_log))
    if args.json:
        print(canonical(result), end="")
    else:
        print_preflight(result, args.step)
    return preflight_exit(result, args.step)


if __name__ == "__main__":
    sys.exit(main())
