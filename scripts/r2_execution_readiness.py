"""Operator execution-readiness package for the registered second-rater study.

    python3 scripts/r2_execution_readiness.py           # rewrite docs/R2-EXECUTION-READINESS.{json,md}
    python3 scripts/r2_execution_readiness.py --check   # compare, byte for byte

The package is for the operator, not for the rater. It binds four things that were previously
spread across the runbook, the owner packet and the design arithmetic:

- recruitment and screening instructions that do not tell a candidate anything a blind rater
  must not know;
- which blinding properties are machine-checked, which need a human attestation, and which no
  program can establish;
- the exact input-hash, preflight, session, audit-export, stage-packet and import-check
  commands, in execution order; and
- the power and workload implications of the already-committed hypothetical design arithmetic.

It decides nothing. In particular it does not decide whether `docs/R2-RATER-SHEET.md` may be
handed to the rater under `docs/PREREG-V2.md`'s "reads `docs/RUBRIC.md` and nothing else",
and it does not decide conflict C1 or C2. Those remain owner decisions.

**No-label invariant.** This script reads frozen input bytes and the committed design
artifacts. It does not read `data/labels/caio/`, does not write under `data/labels/`, does not
call the labelling CLI, does not create a placeholder answer, and never simulates a human
label. The power figures are copied from artifacts that already disclose that they are
arithmetic on hypothetical second raters; they are not forecasts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
JSON_PATH = Path("docs/R2-EXECUTION-READINESS.json")
MD_PATH = Path("docs/R2-EXECUTION-READINESS.md")
SCHEMA = "vernier.r2_execution_readiness/1"

INPUTS_SHA = Path("docs/R2-INPUTS.sha256")
PREREG_SHA = Path("docs/PREREG-V2.md.sha256")
PREREG = Path("docs/PREREG-V2.md")
RUBRIC = Path("docs/RUBRIC.md")
MANIFESTS = (Path("data/membership/V2-R2-153.json"), Path("data/membership/V2-EXTRA-117.json"))
DESIGN = Path("docs/R2-ADJUDICATION-DESIGN.json")
POWER = Path("docs/R2-POWER-DESIGN.json")

# Names of machine checks already implemented elsewhere. This package references rather than
# re-implements them: duplication would create a second audit semantics.
MACHINE_BLINDING_EVIDENCE: tuple[dict[str, str], ...] = (
    {
        "property": "the registered manifests carry frame identity only and are disjoint",
        "checked_by": "scripts/r2_audit.py: manifests_blind, manifests_from_frozen_pools",
        "operator_command": "make r2-preflight RATER=$R2",
    },
    {
        "property": "the labelling path imports no judge module and holds no path to a judge artifact",
        "checked_by": "scripts/r2_audit.py: labelling_path_blind; tests/test_inter_rater_v2_blinding.py",
        "operator_command": "make r2-audit",
    },
    {
        "property": "a rater id naming a model or resolving as a path is refused",
        "checked_by": "scripts/human_labels_cli.py: _validate_rater_id; scripts/r2_preflight.py: rater_id",
        "operator_command": "make r2-preflight RATER=$R2",
    },
    {
        "property": "a zero-frame dry run writes only session_start/session_end in a scratch store",
        "checked_by": "scripts/r2_preflight.py: cli_rehearsal, real_store_untouched",
        "operator_command": "make r2-preflight RATER=$R2",
    },
    {
        "property": "the audit log's hash chain verifies and no event carries an answer field",
        "checked_by": "scripts/r2_audit.py: audit_chain",
        "operator_command": "make r2-audit RATER=$R2",
    },
    {
        "property": "before both raters finish a manifest, the analysis compares no answers and writes no adjudication manifest",
        "checked_by": "scripts/inter_rater_v2.py; tests/test_inter_rater_v2_blinding.py",
        "operator_command": "make inter-rater-v2 RATER=$R2  # only after the stage audit; an early run is not part of the order",
    },
)

HUMAN_ATTESTATIONS: tuple[dict[str, str], ...] = (
    {
        "topic": "prior exposure",
        "ask": "Have you seen anyone else's answers for these frames, or any automated answer for them?",
        "write_down": "the answer, the date, and what was seen if anything was; never the answer content",
    },
    {
        "topic": "project exposure",
        "ask": "Have you read the project paper, write-up, blog post, Space page, or repository?",
        "write_down": "the answer and enough detail to describe the exposure without reproducing project content",
    },
    {
        "topic": "expectation exposure",
        "ask": "Has anyone told you what answers are expected, how often any answer occurs, or which outcome the project hopes for?",
        "write_down": "the answer and the kind of source, in words that transmit neither the expectation nor a direct identifier onward",
    },
    {
        "topic": "session isolation",
        "ask": "Are you alone at the screen, and will you avoid opening anything else while labelling?",
        "write_down": "the answer at the first session and every later change",
    },
    {
        "topic": "project connection",
        "ask": "Are you a co-author or otherwise connected to the project?",
        "write_down": "the answer; a connection is disclosed, not hidden",
    },
)

IMPOSSIBLE_FOR_PROGRAMS: tuple[str, ...] = (
    "what the rater read or saw outside the labelling process",
    "who typed, or whether attention was paid",
    "whether the viewer displayed the newly written image rather than a stale one",
    "whether the machine clock was correct rather than merely monotonic",
    "whether the operator or rater discussed a frame outside the recorded protocol",
)

RATER_INVITATION = """You are being asked to annotate egocentric image frames for a measurement study. You would inspect one image at a time and answer questions about visible hands and object manipulation by following a written rubric.

You may be eligible only if you have not seen anyone else's answers for these frames, any automated answer for them, or project write-ups about them. Please do not search for the project, its repository, its paper, or its results before deciding: finding them can itself create exposure.

The work can be split across sessions. Breaks are yours to take, and there is no target pace. After independent annotation is complete, you may be asked to return for a joint review session; whether that happens and how long it takes cannot be known in advance.

Before starting, ask the operator anything you need to know about scheduling, compensation, privacy, withdrawal, or whether this work is appropriate for you. You may decline or stop. Do not discuss individual frames with anyone until the operator tells you the whole study is finished.
"""

OPERATOR_RECRUITMENT_RULES: tuple[str, ...] = (
    "Use a pseudonymous plain rater id of lowercase letters, digits and hyphens, chosen before the dry run; do not commit a legal name, email address, telephone number or other direct identifier.",
    "Do not give a candidate a repository checkout. The checkout contains the first rater's labels, judge outputs and result documents.",
    "Do not quote aggregate results, category counts, power numbers or expected outcomes in recruitment material.",
    "Ask the screening questions before the candidate reads the rubric. If any answer reveals exposure, stop before the first label and put the handling before the owner; this package does not decide whether that exposure disqualifies or becomes a recorded deviation.",
    "Keep screening answers and scheduling/privacy arrangements out of git except for the blinding answers the runbook requires in SESSION-NOTES.md, written without direct identifiers.",
    "Tell the candidate that independent labelling may be followed by a joint review session whose length is unknown. Do not say that review frames are selected because of disagreement before the registered analysis has reached that stage.",
)

# Exact commands. `R2`, `C1OPT` and `C2OPT` are shell variables because the rater id and
# owner options are operator choices. Every dependent block first refuses to run while they are unset;
# everything else is literal.
COMMAND_BLOCKS: tuple[dict[str, Any], ...] = (
    {
        "phase": "before approaching a candidate",
        "commands": [
            "git status --porcelain -- docs/RUBRIC.md docs/PREREG-V2.md data/membership scripts/human_labels_cli.py src/vernier/labels",
            "sha256sum -c docs/PREREG-V2.md.sha256",
            "sha256sum -c docs/R2-INPUTS.sha256",
            "python3 scripts/build_v2_r2_manifests.py --check",
        ],
        "stop_if": "any line is dirty, any hash fails, or the manifest builder does not reproduce the registered bytes",
    },
    {
        "phase": "machine preparation before the first session",
        "commands": [
            ": \"${R2:?set R2 to the pseudonymous rater id first}\"",
            "make r2-verify-inputs",
            "make r2-preflight RATER=$R2 IMAGES=1",
            "mkdir -p scratch/r2-operator/$R2/V2-R2-153.primary",
            "make r2-stage-packet RATER=$R2 MANIFEST=V2-R2-153 OUT=scratch/r2-operator/$R2/V2-R2-153.primary",
        ],
        "stop_if": "preflight has any failure or warning, or the packet command refuses the stage",
    },
    {
        "phase": "one labelling session",
        "commands": [
            ": \"${R2:?set R2 to the pseudonymous rater id first}\"",
            "python3 scripts/human_labels_cli.py --rater $R2 --pass primary --frame-manifest data/membership/V2-R2-153.json",
            "make r2-audit RATER=$R2",
            "make r2-import-check PACKET=scratch/r2-operator/$R2/V2-R2-153.primary/packet.json",
        ],
        "stop_if": "the audit or import check exits non-zero; do not begin another session until the cause is recorded",
    },
    {
        "phase": "finishing the 153-frame stage",
        "commands": [
            ": \"${R2:?set R2 to the pseudonymous rater id first}\"",
            "make r2-import-check PACKET=scratch/r2-operator/$R2/V2-R2-153.primary/packet.json COMPLETE=1 OUT=scratch/r2-operator/$R2/V2-R2-153.primary/import.json",
            "make r2-consistency RATER=$R2 OUT=scratch/r2-operator/$R2/V2-R2-153.primary/consistency.json",
            "make check-label-rules",
            "make r2-audit-export RATER=$R2 STAGE=V2-R2-153.primary",
            "git add data/labels/$R2/",
            "python3 scripts/check_frozen.py --write",
            "make check-frozen",
            "git add docs/FROZEN.sha256 && git commit",
        ],
        "stop_if": "any command exits non-zero; never edit a label file or audit log to make a check pass",
    },
    {
        "phase": "analysis only after the stage audit and export",
        "commands": [
            ": \"${R2:?set R2 to the pseudonymous rater id first}\"",
            "make inter-rater-v2 RATER=$R2",
        ],
        "stop_if": "the strict audit, complete import check, consistency check or export has not passed",
    },
    {
        "phase": "audit continuity if a later extension stage is authorised",
        "commands": [
            ": \"${R2:?set R2 to the pseudonymous rater id first}\"",
            "make r2-preflight RATER=$R2 MANIFEST=V2-EXTRA-117 IMAGES=1",
            "mkdir -p scratch/r2-operator/$R2/V2-EXTRA-117.primary",
            "make r2-stage-packet RATER=$R2 MANIFEST=V2-EXTRA-117 OUT=scratch/r2-operator/$R2/V2-EXTRA-117.primary",
            "make r2-audit-export RATER=$R2 STAGE=V2-EXTRA-117.primary PRIOR=data/labels/$R2/audit_export.V2-R2-153.primary.json",
        ],
        "stop_if": "the owner has not chosen a C1 option before the first extension label; the export command is shown here for the end of that stage, not to run now",
    },
    {
        "phase": "consensus pass only after the analysis writes its manifest",
        "commands": [
            ": \"${R2:?set R2 to the pseudonymous rater id first}\"",
            ": \"${C1OPT:?set C1OPT to the owner-chosen C1 option first}\"",
            ": \"${C2OPT:?set C2OPT to the owner-chosen C2 option first}\"",
            "make r2-adjudication-packet RATER=$R2 MANIFEST=V2-ADJUDICATE-153 OUT=scratch/r2-operator/$R2/V2-ADJUDICATE-153.primary C1=$C1OPT C2=$C2OPT",
            "python3 scripts/human_labels_cli.py --rater adjudication --pass primary --frame-manifest data/membership/V2-ADJUDICATE-153.json",
            "python3 scripts/r2_audit.py --rater adjudication",
            "make r2-import-check PACKET=scratch/r2-operator/$R2/V2-ADJUDICATE-153.primary/packet.json COMPLETE=1 OUT=scratch/r2-operator/$R2/V2-ADJUDICATE-153.primary/import.json",
        ],
        "stop_if": "the owner has not chosen C1 and C2, or either rater has opened judge output for a disagreement before consensus is complete",
    },
)


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text())


def _parse_sha256sum_file(path: Path) -> dict[str, str]:
    rows: dict[str, str] = {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        digest, filename = line.split(maxsplit=1)
        rows[filename.strip()] = digest
    return rows


def _input_rows(root: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for filename, recorded in sorted(_parse_sha256sum_file(root / INPUTS_SHA).items()):
        actual = sha256file(root / filename)
        rows.append({"file": filename, "recorded_sha256": recorded, "actual_sha256": actual, "comparison": "match" if actual == recorded else "differs"})
    return rows


def sha256file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _manifest_facts(root: Path) -> dict[str, Any]:
    facts: dict[str, Any] = {}
    seen: set[str] = set()
    overlap = 0
    for path in MANIFESTS:
        rows = _load_json(root / path)
        ids = [str(row.get("frame_id", "")) for row in rows]
        keysets = sorted({tuple(sorted(row)) for row in rows})
        overlap += len(seen & set(ids))
        seen |= set(ids)
        samples: dict[str, int] = {}
        for row in rows:
            sample = str(row.get("sample", ""))
            samples[sample] = samples.get(sample, 0) + 1
        facts[path.stem] = {
            "file": str(path),
            "sha256": sha256file(root / path),
            "records": len(rows),
            "unique_frame_ids": len(set(ids)),
            "duplicate_frame_ids": len(rows) - len(set(ids)),
            "record_key_shapes": len(keysets),
            "samples": dict(sorted(samples.items())),
        }
    facts["overlap_frame_ids_between_manifests"] = overlap
    return facts


def _power_summary(root: Path) -> dict[str, Any]:
    design = _load_json(root / DESIGN)["r2_g1_design"]
    power = _load_json(root / POWER)
    tolerance = dict(design["tolerance"])
    tolerance["ternary_hand_count"] = power["ternary_tolerance_exact"]
    compact_tolerance: dict[str, Any] = {}
    for task, row in sorted(tolerance.items()):
        compact_tolerance[task] = {
            "n": row["n"],
            "bar_met_by_every_answer_vector_up_to_disagreeing_frames": row["bar_met_by_every_answer_vector_up_to_disagreeing_frames"],
            "bar_met_by_no_answer_vector_from_disagreeing_frames": row["bar_met_by_no_answer_vector_from_disagreeing_frames"],
            "ac1_range_at_those": row["ac1_range_at_those"],
            "raw_agreement_at_those": row["raw_agreement_at_those"],
            "method": row["method"],
        }
    workload = design["consensus_workload"]
    g2_rows: list[dict[str, Any]] = []
    first_counts = power["r2_g2_power"]["first_rater_reference_no_frames"]
    wanted = {first_counts["at_least_one_hand"]: "at least one hand", first_counts["active_manipulation"]: "active manipulation"}
    for row in power["r2_g2_power"]["by_reference_no_frames"]:
        if row["reference_no_frames"] not in wanted:
            continue
        by_under = {
            str(u["undercall_rate_percent"]): u["smallest_overcall_rate_percent_with_p_replicated_at_least_0.8"]
            for u in row["by_undercall_rate"]
        }
        g2_rows.append(
            {
                "task_at_first_rater_margin": wanted[row["reference_no_frames"]],
                "reference_no_frames": row["reference_no_frames"],
                "smallest_overcall_rate_percent_with_power_at_least_0_8_by_undercall_rate_percent": dict(sorted(by_under.items(), key=lambda kv: int(kv[0]))),
            }
        )
    return {
        "source_files": [str(DESIGN), str(POWER)],
        "registered_bar": design["bar"],
        "r2_g1_exact_tolerance": compact_tolerance,
        "consensus_workload": {
            "n": workload["n"],
            "at_the_largest_grid_shares_where_each_task_meets_the_bar_with_probability_0.95": workload[
                "at_the_largest_grid_shares_where_each_task_meets_the_bar_with_probability_0.95"
            ],
            "expected_frames_to_adjudicate_between": workload["expected_frames_to_adjudicate_between"],
            "absolute_possible_frames_between": [0, workload["n"]],
        },
        "r2_g2_power_at_first_rater_reference_margins": sorted(g2_rows, key=lambda row: str(row["task_at_first_rater_margin"])),
        "limits": power["r2_g2_power"]["limits"],
        "not_computed": power["not_computed"],
        "reading": "planning arithmetic only; no disagreement rate or error rate is claimed likely, and none of this may be told to the rater",
    }


def _commands_by_phase() -> dict[str, list[str]]:
    return {str(block["phase"]): list(block["commands"]) for block in COMMAND_BLOCKS}


def record(root: Path = _ROOT) -> dict[str, Any]:
    input_rows = _input_rows(root)
    prereg_recorded = _parse_sha256sum_file(root / PREREG_SHA).get(str(PREREG), "")
    prereg_actual = sha256file(root / PREREG)
    mismatches = [row["file"] for row in input_rows if row["comparison"] != "match"]
    if prereg_actual != prereg_recorded:
        mismatches.append(str(PREREG))
    manifests = _manifest_facts(root)
    rec: dict[str, Any] = {
        "schema": SCHEMA,
        "written_by": "scripts/r2_execution_readiness.py",
        "decides": "nothing",
        "record_kind": "operator_execution_readiness_package",
        "audience": "operator only; not for the rater because it names operator-only power arithmetic and first-rater category margins",
        "no_label_statement": "no human label is read, written, simulated or required; the package is built before any second-rater label exists",
        "frozen_input_verification": {
            "rows": input_rows,
            "prereg_sidecar": {"file": str(PREREG), "recorded_sha256": prereg_recorded, "actual_sha256": prereg_actual, "comparison": "match" if prereg_actual == prereg_recorded else "differs"},
            "inputs_sha256_file_sha256": sha256file(root / INPUTS_SHA),
            "summary": "all_match" if not mismatches else "mismatch:" + ",".join(mismatches),
        },
        "manifest_shape": manifests,
        "supporting_document_sha256": {
            "docs/R2-RUNBOOK.md": sha256file(root / "docs/R2-RUNBOOK.md"),
            "docs/R2-RATER-SHEET.md": sha256file(root / "docs/R2-RATER-SHEET.md"),
            "docs/R2-TOOLING.md": sha256file(root / "docs/R2-TOOLING.md"),
            "docs/R2-CONFLICTS.md": sha256file(root / "docs/R2-CONFLICTS.md"),
            "docs/R2-OWNER-PACKET.md": sha256file(root / "docs/R2-OWNER-PACKET.md"),
        },
        "recruitment_package": {
            "operator_rules": list(OPERATOR_RECRUITMENT_RULES),
            "rater_safe_invitation_text": RATER_INVITATION.strip(),
            "screening_questions": list(HUMAN_ATTESTATIONS),
        },
        "blinding_checks": {
            "machine_checkable": list(MACHINE_BLINDING_EVIDENCE),
            "human_attested": list(HUMAN_ATTESTATIONS),
            "impossible_for_a_program": list(IMPOSSIBLE_FOR_PROGRAMS),
        },
        "audit_continuity": {
            "what_the_log_proves": "append-only continuity unless the pass file and log are rewritten together; it is a hash chain, not a signature",
            "what_the_stage_packet_pins": "the input bytes, the seeded order digest, the initial pass-file bytes, the audit-log length and last hash before the stage",
            "what_the_import_check_adds": "grew-only evolution, added records attested by CLI events, sessions on the packet stage, and completion when COMPLETE=1",
            "what_the_export_pins": "the strict audit state, the number of log events and the last log hash at the end of a stage; PRIOR verifies that a later log extends the earlier pinned prefix",
            "operator_rule": "copy packet, import-report and export digests into the decision entry when they are produced, not retrospectively",
        },
        "command_blocks": list(COMMAND_BLOCKS),
        "commands_by_phase": _commands_by_phase(),
        "power_implications": _power_summary(root),
        "open_owner_decisions": [
            "whether docs/R2-RATER-SHEET.md may be handed to the rater under the registration's 'reads docs/RUBRIC.md and nothing else' sentence",
            "C1: how a pass file sealed after one stage is carried into the extension stage",
            "C2: what the consensus pass is held to when the strict auditor's presentation_order warning is inherent",
            "how any candidate exposure discovered during screening is handled before the first label",
        ],
        "not_a_substitute_for": [
            "docs/PREREG-V2.md, which is the specification and wins over this package",
            "the owner's decision entry for C1, C2 and the rater-sheet question",
            "the strict audit, stage packet, import check and frozen-input commands themselves",
        ],
    }
    if _has_boolean(rec):
        raise RuntimeError("the execution-readiness JSON must carry no booleans (registered-boundary dated-record rule)")
    return rec


def _has_boolean(value: Any) -> bool:
    if isinstance(value, bool):
        return True
    if isinstance(value, dict):
        return any(_has_boolean(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_boolean(v) for v in value)
    return False


def _fmt_range(value: Any) -> str:
    if isinstance(value, list):
        return " to ".join(str(v) for v in value)
    return str(value)


def _rate_map_text(row: dict[str, Any]) -> str:
    rates = row["smallest_overcall_rate_percent_with_power_at_least_0_8_by_undercall_rate_percent"]
    ordered = sorted(rates, key=lambda key: int(key))
    return ", ".join(f"under-call {key}% needs over-call {rates[key]}%" for key in ordered)


def render_md(rec: dict[str, Any]) -> str:
    power = rec["power_implications"]
    lines: list[str] = [
        "# R2 execution-readiness package for the operator",
        "",
        "Generated by `scripts/r2_execution_readiness.py` (`make r2-execution-readiness`) from",
        "`docs/R2-EXECUTION-READINESS.json`; `make check-r2-execution-readiness` compares both. Do not edit by hand.",
        "",
        "**Operator only.** This page names operator-only power arithmetic and first-rater category margins.",
        "Do not give it to the rater. The only text below intended for a candidate is the quoted invitation block,",
        "and even that is subject to the owner's unresolved decision about what counts as reading beyond the rubric.",
        "",
        "**No second-rater label exists and none is simulated.** This package reads frozen input bytes and committed",
        "design artifacts, not `data/labels/caio/`; it writes nothing under `data/labels/` and creates no placeholder",
        "answer. It decides neither the rater-sheet question nor conflicts C1/C2. `docs/PREREG-V2.md` wins over it.",
        "",
        "## 1. Frozen input verification",
        "",
        f"Committed verification summary: `{rec['frozen_input_verification']['summary']}`.",
        "",
        "| file | recorded SHA-256 | current comparison |",
        "|---|---|---|",
    ]
    for row in rec["frozen_input_verification"]["rows"]:
        lines.append(f"| `{row['file']}` | `{row['recorded_sha256']}` | {row['comparison']} |")
    side = rec["frozen_input_verification"]["prereg_sidecar"]
    lines += [
        f"| `{side['file']}` (sidecar) | `{side['recorded_sha256']}` | {side['comparison']} |",
        "",
        "Run these before approaching a candidate and again on the labelling machine:",
        "",
        "```sh",
        *rec["commands_by_phase"]["before approaching a candidate"],
        "```",
        "",
        "`make r2-verify-inputs` is the short form for the four lines of `docs/R2-INPUTS.sha256`; the separate",
        "sidecar command pins the registration file itself. Stop on any mismatch. Never label from a changed manifest.",
        "",
        "## 2. Recruitment package",
        "",
        "Operator rules:",
        "",
    ]
    lines += [f"- {rule}" for rule in rec["recruitment_package"]["operator_rules"]]
    lines += [
        "",
        "Text that may be read or sent to a candidate, verbatim, before any rubric is handed over:",
        "",
        "```text",
        rec["recruitment_package"]["rater_safe_invitation_text"],
        "```",
        "",
        "Screening questions. Ask them exactly enough that the candidate understands exposure, but do not answer them",
        "for the candidate and do not explain what the project expects:",
        "",
        "| topic | ask | what the operator writes down |",
        "|---|---|---|",
    ]
    for row in rec["recruitment_package"]["screening_questions"]:
        lines.append(f"| {row['topic']} | {row['ask']} | {row['write_down']} |")
    lines += [
        "",
        "If an answer reveals exposure, stop before the first label. The registration defines the second rater as",
        "unexposed, while the runbook also requires honest recording of exposure; this package does not resolve a",
        "conflict between those readings. The owner decides and dates the handling before any label is written.",
        "",
        "## 3. Instruction package on the day",
        "",
        "The rater reads `docs/RUBRIC.md`. Whether `docs/R2-RATER-SHEET.md` may also be handed over is still an owner",
        "decision (carried since D117). Until it is decided, the operator may not treat this package as permission to",
        "use the sheet. The operator still does the following, which no command can do:",
        "",
        "- gives the rubric as a file or printout, not the repository;",
        "- closes editors, browsers and file managers showing `data/`, `space/`, judge output or result prose;",
        "- leaves the screen after starting the CLI and does not watch answers;",
        "- tells the rater to close each image window before the next frame and to stop with Ctrl-C for a fault;",
        "- records the blinding answers, interruptions, viewer problems and clock checks in `SESSION-NOTES.md` without",
        "  recording intended answers or direct identifiers.",
        "",
        "## 4. Blinding: checked, attested, impossible",
        "",
        "In the operator-command column, `$R2` is the same shell variable the exact command blocks guard below.",
        "",
        "| machine-checkable property | existing check | operator command |",
        "|---|---|---|",
    ]
    for row in rec["blinding_checks"]["machine_checkable"]:
        lines.append(f"| {row['property']} | `{row['checked_by']}` | `{row['operator_command']}` |")
    lines += [
        "",
        "Human attestations are the screening questions above plus the session-isolation answers recorded at the first",
        "session. No program can establish:",
        "",
    ]
    lines += [f"- {item}" for item in rec["blinding_checks"]["impossible_for_a_program"]]
    lines += [
        "",
        "## 5. Exact execution commands",
        "",
        "`R2` is a shell variable holding the pseudonymous rater id chosen before the dry run. Every block that needs",
        "it begins with a guard that refuses to run until it is set; `C1OPT` and `C2OPT` are the owner-chosen conflict",
        "options. Stage directories below use `scratch/r2-operator/$R2/...`, which is gitignored; preserve the packet",
        "and reports outside the checkout if they are needed after scratch cleanup. Their digests belong in the decision",
        "entry when produced.",
    ]
    for block in rec["command_blocks"]:
        lines += ["", f"### {block['phase']}", "", "```sh", *block["commands"], "```", "", f"Stop rule: {block['stop_if']}."]
    lines += [
        "",
        "## 6. Audit continuity",
        "",
        f"- The log: {rec['audit_continuity']['what_the_log_proves']}.",
        f"- The stage packet: {rec['audit_continuity']['what_the_stage_packet_pins']}.",
        f"- The import check: {rec['audit_continuity']['what_the_import_check_adds']}.",
        f"- The export: {rec['audit_continuity']['what_the_export_pins']}.",
        f"- Operator rule: {rec['audit_continuity']['operator_rule']}.",
        "",
        "A waiver (`--accept-store-drift`) is evidence of drift, not repair. An unattested label is reported as such.",
        "A deleted or rewritten log is not cured by retyping labels; retyping would be a new label-collection event and",
        "is not authorised anywhere in the registered protocol.",
        "",
        "## 7. Power and workload implications, operator-only",
        "",
        power["reading"] + ".",
        "",
        "| quantity | implication for execution |",
        "|---|---|",
    ]
    tol = power["r2_g1_exact_tolerance"]
    lines.append(
        "| R2-G1 point-estimate tolerance | At "
        + str(tol["active_manipulation"]["n"])
        + " frames, every hypothetical answer vector still meets the bar up to "
        + str(tol["active_manipulation"]["bar_met_by_every_answer_vector_up_to_disagreeing_frames"])
        + " disagreeing frames on manipulation and up to "
        + str(tol["ternary_hand_count"]["bar_met_by_every_answer_vector_up_to_disagreeing_frames"])
        + " on ternary hand count; no vector meets it from "
        + str(tol["active_manipulation"]["bar_met_by_no_answer_vector_from_disagreeing_frames"])
        + " or more disagreeing frames on manipulation, or from "
        + str(tol["ternary_hand_count"]["bar_met_by_no_answer_vector_from_disagreeing_frames"])
        + " or more on ternary hand count. This is a property of arithmetic, not a target or forecast. |"
    )
    workload = power["consensus_workload"]
    lines += [
        f"| Consensus workload | At the design grid shares {workload['at_the_largest_grid_shares_where_each_task_meets_the_bar_with_probability_0.95']}, the hypothetical consensus pass expectation is {_fmt_range(workload['expected_frames_to_adjudicate_between'])} frames depending on task overlap; operationally the possible range remains {_fmt_range(workload['absolute_possible_frames_between'])} frames. Recruit and schedule for uncertainty, not for the modelled value. |",
        "| R2-G2 power | The first-rater reference margins are small: " + "; ".join(
            f"{row['task_at_first_rater_margin']} has {row['reference_no_frames']} reference-no frames; for power at least 0.8, "
            + _rate_map_text(row)
            for row in power["r2_g2_power_at_first_rater_reference_margins"]
        ) + ". This warns against promising a decisive replication; it does not authorise changing the frozen sample. |",
        "",
        "Limits copied from the power record: " + power["limits"] + ". Not computed there: " + "; ".join(power["not_computed"]) + ".",
        "",
        "## 8. Open before execution",
        "",
    ]
    lines += [f"- {item}" for item in rec["open_owner_decisions"]]
    lines += [
        "",
        "Until the rater-sheet, C1 and C2 owner decisions are made in dated entries, execution readiness means exactly that:",
        "the machine and inputs can be verified, recruitment can be conducted without unblinding, and the operator has",
        "a rehearsal-backed command path. It does not mean the first label may be written.",
    ]
    return "\n".join(lines) + "\n"


def write(root: Path = _ROOT) -> None:
    rec = record(root)
    (root / JSON_PATH).write_text(render_json(rec))
    (root / MD_PATH).write_text(render_md(rec))


def check(root: Path = _ROOT) -> int:
    rec = record(root)
    problems: list[str] = []
    for path, want in ((JSON_PATH, render_json(rec)), (MD_PATH, render_md(rec))):
        actual_path = root / path
        if not actual_path.is_file():
            problems.append(f"{path} is missing")
        elif actual_path.read_text() != want:
            problems.append(f"{path} is not what scripts/r2_execution_readiness.py writes now")
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    print("r2-execution-readiness: generated files are current; no label read, written or simulated")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="compare the committed generated files instead of rewriting them")
    args = parser.parse_args(argv)
    if args.check:
        return check(_ROOT)
    write(_ROOT)
    print(f"wrote {JSON_PATH} and {MD_PATH}; no label read, written or simulated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
