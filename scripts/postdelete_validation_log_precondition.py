"""Validation-bearing post-delete rehearsal: the log it must leave, the gap, the lawful next step.

    python3 scripts/postdelete_validation_log_precondition.py --write
    python3 scripts/postdelete_validation_log_precondition.py --check
    python3 scripts/postdelete_validation_log_precondition.py --status
    python3 scripts/postdelete_validation_log_precondition.py --verify-log LOG [--record RECORD.json]

Two different `validation-log-v2` files stand on the path to a validation-bearing post-delete
rehearsal, and they are easy to confuse because both wrap `make validate`:

* the **admission log** is taken on the integration checkout and must be green at exactly its
  HEAD; `scripts/closeorder_rehearsal_precondition_cascade.py --admit` reads it;
* the **rehearsal log** is written inside the scratch clone by
  `scripts/history_waiver_followup.py rehearse-removal --validate --keep-log LOG`, on the commit
  the removal leaves. It is expected to exit nonzero: D211 says which gates and test files must
  fail there and that no other may. The committed record holds only its SHA-256.

This module states the exact properties of the second one, reads a kept log against the record
that names its digest, and reports what the committed record lacks. It never runs a rehearsal,
never runs validation, uses no network and decides no owner, waiver, held-run or close question.
A log that fails a property is refused; a log that satisfies every envelope property but whose
failures are not D211's is a completed rehearsal that does not hold, and is reported as such.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import history_waiver_followup as hwf
import validation_log

_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = Path("docs/observations/postdelete-validation-log-precondition")
JSON_PATH = OUT_DIR / "packet.json"
MD_PATH = OUT_DIR / "packet.md"
SCHEMA = "vernier.postdelete-validation-log-precondition/1"
GENERATED_BY = "python3 scripts/postdelete_validation_log_precondition.py --write"
PRESERVED_DIR = Path("docs/observations/waiver-rehearsal")
PRESERVED_LOG_SUFFIX = ".validate.log"

REHEARSAL_COMMAND = "make -k validate"
REHEARSAL_GENERATED_BY = "scripts/history_waiver_followup.py rehearse-removal --validate"
ADMISSION_COMMANDS = ("make validate", "make -k validate")
ADMISSION_GATE = "python3 scripts/closeorder_rehearsal_precondition_cascade.py --admit --validation-log <log>"
SCRATCH_PREFIX = "vernier-waiver-removal-"
SCRATCH_CLONE = "work"
_FAILED_TEST = re.compile(r"^FAILED (tests/[\w.]+)::", re.MULTILINE)
_HEX40 = re.compile(r"[0-9a-f]{40}")

# Each property names the line of the producing program that makes it true of an honest run.
LOG_PROPERTIES: tuple[dict[str, str], ...] = (
    {
        "id": "envelope-canonical",
        "property": "the bytes are a well-formed validation-log-v2: one header line, one trailer line, UTC times in order, absolute paths, a final newline",
        "source": "scripts/validation_log.py validate_text",
    },
    {
        "id": "command-exact",
        "property": f"command is exactly `{REHEARSAL_COMMAND}`; `make validate` without -k stops at the first failing gate and cannot show that no other gate failed",
        "source": "scripts/history_waiver_followup.py rehearse_removal: provenance_header(['make', '-k', 'validate'], work)",
    },
    {
        "id": "worktree-clean",
        "property": "worktree is `clean`: the scratch clone commits the removal before it validates",
        "source": "scripts/history_waiver_followup.py rehearse_removal: the commit step precedes the header",
    },
    {
        "id": "python-3-11-as-recorded",
        "property": "python is `Python 3.11.x` and is the interpreter version the record names",
        "source": "the record's `python` field and the header are written by the same process",
    },
    {
        "id": "head-is-scratch-commit",
        "property": "head is a full commit id that is neither the record's head_commit nor the integration HEAD: it is the commit made in the scratch clone, one the integration repository never holds",
        "source": "scripts/history_waiver_followup.py rehearse_removal: `git commit` in the scratch clone before the header is read",
    },
    {
        "id": "cwd-is-scratch-clone",
        "property": f"cwd ends in `{SCRATCH_PREFIX}<random>/{SCRATCH_CLONE}`: the harness's own temporary clone, not the integration checkout",
        "source": f"scripts/history_waiver_followup.py rehearse_removal: tempfile.TemporaryDirectory(prefix='{SCRATCH_PREFIX}')",
    },
    {
        "id": "started-after-rehearsal",
        "property": "start is not before the record's observed_at, which is taken when the rehearsal begins",
        "source": "the record's `observed_at` is written before any step runs",
    },
    {"id": "rc-as-recorded", "property": "rc equals the exit status the record's validate step observed", "source": "wrap_captured_output(..., run.returncode, ...) and the step's `exit`"},
    {
        "id": "rc-nonzero",
        "property": "rc is not 0: D211 requires the two snapshot gates and the test suite to fail on the tree the removal leaves, so a zero exit cannot be this log",
        "source": "scripts/history_waiver_followup.py removal_leaves_only_the_snapshots",
    },
    {
        "id": "digest-as-recorded",
        "property": "the SHA-256 of the log's bytes is the record's validate-step `log_sha256`",
        "source": "scripts/history_waiver_followup.py rehearse_removal: `log_sha256: _sha256(log)` of the wrapped bytes",
    },
    {
        "id": "failures-as-recorded",
        "property": "the failing make targets and failing test files read again from the log's bytes equal the record's, and every pytest summary the record holds is in the log",
        "source": "the same expressions the rehearsal applies to the same bytes",
    },
)
RECORD_PROPERTIES: tuple[dict[str, str], ...] = (
    {
        "id": "record-validation-bearing",
        "property": f"validate_ran and validate_requested are true, generated_by is `{REHEARSAL_GENERATED_BY}`, and the record neither carries another record's validation rows nor is a narrowed probe",
    },
    {"id": "record-steps-complete", "property": "the baseline, scratch-commit and validate steps are each present exactly once and the scratch commit left a clean tree"},
    {"id": "record-rule-consistent", "property": "the record's own D211 reading and carried-validation provenance raise no problem (`rule_problems`, `carried_validation_problems`)"},
)
VERDICT_PROPERTY = {
    "id": "d211-holds",
    "property": "the failures read from the log are exactly D211's: the two snapshot gates and `test`, the three required snapshot test files, a conditional one if and only if it failed before the removal, and no tracked file written; and every recorded step is ok",
}
NOT_MACHINE_CHECKABLE = (
    "that the log's head is a child of the record's head_commit carrying exactly the removal edit: the scratch clone is deleted when the rehearsal ends, so no later reader holds that commit",
    "that python_executable is the environment the heavyweight environment contract probed: the field is machine-local provenance",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)


def rehearsal_of(record: dict[str, Any]) -> dict[str, Any] | None:
    """The removal rehearsal of a follow-up record, or of a preserved copy that is one."""
    reh = record.get("removal_rehearsal", record if "steps" in record else None)
    return reh if isinstance(reh, dict) else None


def _steps(reh: dict[str, Any], name: str) -> list[dict[str, Any]]:
    return [s for s in reh.get("steps") or [] if isinstance(s, dict) and s.get("step") == name]


def validate_step(reh: dict[str, Any]) -> dict[str, Any] | None:
    rows = _steps(reh, hwf.VALIDATE_STEP)
    return rows[0] if len(rows) == 1 else None


def record_findings(reh: dict[str, Any]) -> list[dict[str, str]]:
    """Why a rehearsal record is not a validation-bearing one. Empty means it is."""
    out: list[dict[str, str]] = []

    def add(key: str, detail: str) -> None:
        out.append({"id": key, "detail": detail})

    if reh.get("validate_ran") is not True:
        add("record-validation-bearing", "`make validate` was not part of the run (validate_ran is not true)")
    if reh.get("validate_requested") is not True:
        add("record-validation-bearing", "validate_requested is not true")
    if reh.get("generated_by") != REHEARSAL_GENERATED_BY:
        add("record-validation-bearing", f"generated_by is not `{REHEARSAL_GENERATED_BY}`")
    if hwf.CARRIED_VALIDATION in reh:
        add("record-validation-bearing", "the validation rows are carried from another record; they are not validation of this record's head_commit")
    if reh.get("validate_narrowed_to"):
        add("record-validation-bearing", "the record is a narrowed probe, not the full validation")
    for name in hwf.CARRIED_VALIDATION_STEPS:
        count = len(_steps(reh, name))
        if hwf.CARRIED_VALIDATION in reh and name in (reh[hwf.CARRIED_VALIDATION].get("step_names") or []):
            continue
        if count != 1:
            add("record-steps-complete", f"step '{name}' is present {count} time(s), not once")
    commit = _steps(reh, hwf.COMMIT_STEP)
    if len(commit) == 1 and hwf.CARRIED_VALIDATION not in reh:
        seen = commit[0].get("observed") or {}
        if seen.get("exit") != 0 or seen.get("clean") is not True:
            add("record-steps-complete", "the scratch commit did not leave a clean tree")
    if reh.get("worktree_clean") is not True:
        add("record-steps-complete", "the rehearsed checkout was not clean")
    try:
        consistency = [*hwf.rule_problems(reh), *hwf.carried_validation_problems(reh)]
    except (KeyError, TypeError, AttributeError) as exc:
        consistency = [f"the record cannot be read by the rule: {exc!r}"]
    for problem in consistency:
        add("record-rule-consistent", problem)
    return out


def derived_from_log(text: str) -> dict[str, Any]:
    """What the rehearsal's own expressions read from the log's bytes."""
    return {"targets_failed": sorted(set(hwf._MAKE_FAILED.findall(text))), "test_files_failed": sorted(set(_FAILED_TEST.findall(text))), "pytest": hwf._PYTEST_SUMMARY.findall(text)}


def log_findings(text: str, reh: dict[str, Any], *, integration_head: str | None = None) -> list[dict[str, str]]:
    """Which rehearsal-log property the bytes do not have, against the record that names them."""
    format_problems = validation_log.validate_text(text)
    if format_problems:
        return [{"id": "envelope-canonical", "detail": problem} for problem in format_problems]
    fields = validation_log.parse_provenance(text)
    if fields is None:
        return [{"id": "envelope-canonical", "detail": "the envelope did not parse"}]
    out: list[dict[str, str]] = []

    def add(key: str, detail: str) -> None:
        out.append({"id": key, "detail": detail})

    if fields["command"] != REHEARSAL_COMMAND:
        add("command-exact", f"the command is `{fields['command']}`")
    if fields["worktree"] != "clean":
        add("worktree-clean", "the log is evidence of a dirty scratch tree")
    if not fields["python"].startswith("Python 3.11."):
        add("python-3-11-as-recorded", f"the log used {fields['python']}")
    if fields["python"] != f"Python {reh.get('python')}":
        add("python-3-11-as-recorded", f"the log used {fields['python']} and the record names {reh.get('python')}")
    recorded_head = reh.get("head_commit")
    if not isinstance(recorded_head, str) or not _HEX40.fullmatch(recorded_head):
        add("head-is-scratch-commit", "the record names no full head_commit to tell the scratch commit from")
    elif fields["head"] == recorded_head:
        add("head-is-scratch-commit", "the log's head is the rehearsed commit itself; the removal was not committed before validation, or this is not the rehearsal's log")
    if integration_head is not None and fields["head"] == integration_head:
        add("head-is-scratch-commit", "the log's head is the integration HEAD: this is a log of the checkout, not of the tree the removal leaves")
    cwd = PurePosixPath(fields["cwd"])
    if cwd.name != SCRATCH_CLONE or not cwd.parent.name.startswith(SCRATCH_PREFIX):
        add("cwd-is-scratch-clone", f"cwd is `{fields['cwd']}`")
    observed_at = reh.get("observed_at")
    if not isinstance(observed_at, str) or fields["start"] < observed_at:
        add("started-after-rehearsal", f"the log started at {fields['start']} and the record was observed at {observed_at}")
    step = validate_step(reh)
    seen = step.get("observed") if step else None
    if not isinstance(seen, dict):
        add("digest-as-recorded", f"the record has no single step '{hwf.VALIDATE_STEP}' to hold the log to")
        return out
    if str(seen.get("exit")) != fields["rc"]:
        add("rc-as-recorded", f"the log's rc is {fields['rc']} and the record's exit is {seen.get('exit')}")
    if fields["rc"] == "0":
        add("rc-nonzero", "the validation exited 0; the snapshot gates cannot have failed")
    if sha256_bytes(text.encode()) != seen.get("log_sha256"):
        add("digest-as-recorded", "the SHA-256 of these bytes is not the record's log_sha256")
    derived = derived_from_log(text)
    for key in ("targets_failed", "test_files_failed"):
        if derived[key] != seen.get(key):
            add("failures-as-recorded", f"{key} read from the log is {derived[key]} and the record holds {seen.get(key)}")
    missing = [summary for summary in seen.get("pytest") or [] if summary not in derived["pytest"]]
    if missing:
        add("failures-as-recorded", f"the record's pytest summary is not in the log: {missing}")
    return out


def d211_holds(text: str, reh: dict[str, Any]) -> bool:
    """D211, read from the log's bytes and the record's baseline; never from the record's verdict."""
    step = validate_step(reh)
    baseline_rows = _steps(reh, hwf.BASELINE_STEP)
    if step is None or len(baseline_rows) != 1 or not isinstance(step.get("observed"), dict):
        return False
    derived = derived_from_log(text)
    baseline = hwf.baseline_failed_of(baseline_rows[0].get("observed"))
    written = step["observed"].get("also_changed")
    if not isinstance(written, list):
        return False
    return hwf.removal_leaves_only_the_snapshots(derived["targets_failed"], derived["test_files_failed"], written, baseline)


def read_log(text: str, record: dict[str, Any], *, integration_head: str | None = None) -> dict[str, Any]:
    """One kept log against one record: properties, then the D211 verdict, kept apart."""
    reh = rehearsal_of(record)
    if reh is None:
        return {"classification": "refused", "record_findings": [{"id": "record-validation-bearing", "detail": "no removal rehearsal is recorded"}], "log_findings": [], "d211_holds": False}
    on_record = record_findings(reh)
    on_log = log_findings(text, reh, integration_head=integration_head)
    fields = validation_log.portable_execution_key(text)
    holds = not on_record and not on_log and d211_holds(text, reh) and reh.get("all_ok") is True
    if on_record or on_log:
        classification = "refused"
    elif holds:
        classification = "validation-bearing-and-holds"
    else:
        classification = "validation-bearing-does-not-hold"
    return {
        "classification": classification,
        "record_head_commit": reh.get("head_commit"),
        "log_execution_key": fields,
        "log_sha256": sha256_bytes(text.encode()),
        "derived_from_log": derived_from_log(text) if fields else None,
        "record_findings": on_record,
        "log_findings": on_log,
        "d211_holds": holds,
        "record_all_ok": reh.get("all_ok"),
    }


CLASSIFICATIONS = {
    "refused": "a required property is missing: the bytes are not evidence about this record, in either direction",
    "validation-bearing-does-not-hold": "every property holds and the failures are not D211's: a completed rehearsal that does not hold; preserve it as failed evidence",
    "validation-bearing-and-holds": "every property holds and the failures are exactly D211's: the only reading under which the record may be committed as the validation-bearing rehearsal",
}


def preserved_logs(root: Path) -> list[Path]:
    return sorted(p.relative_to(root) for p in (root / PRESERVED_DIR).glob(f"*{PRESERVED_LOG_SUFFIX}"))


def preserved_controls(root: Path) -> list[dict[str, Any]]:
    """The kept logs of earlier completed rehearsals, read by the same rules. Real bytes: they
    show the properties are ones an honest run has, and that a run that did not hold reads so."""
    rows = []
    for rel in preserved_logs(root):
        record_rel = rel.with_name(rel.name[: -len(PRESERVED_LOG_SUFFIX)] + ".json")
        data = (root / rel).read_bytes()
        row: dict[str, Any] = {"log": str(rel), "log_bytes": len(data), "record": str(record_rel)}
        if not (root / record_rel).is_file():
            row["classification"] = "refused"
            row["record_findings"] = [{"id": "record-validation-bearing", "detail": "no record is kept beside the log"}]
        else:
            row["record_sha256"] = sha256_bytes((root / record_rel).read_bytes())
            row.update(read_log(data.decode(), json.loads((root / record_rel).read_text())))
        rows.append(row)
    return rows


def committed_record_state(root: Path) -> dict[str, Any]:
    """What the committed follow-up record is, as validation evidence, and what it lacks."""
    path = root / hwf.REPORT_JSON
    reh = rehearsal_of(json.loads(path.read_text())) if path.is_file() else None
    if reh is None:
        return {"path": str(hwf.REPORT_JSON), "recorded": False, "gap": [{"id": "record-validation-bearing", "detail": "no removal rehearsal is recorded"}]}
    state: dict[str, Any] = {
        "path": str(hwf.REPORT_JSON),
        "sha256": sha256_bytes(path.read_bytes()),
        "recorded": True,
        "head_commit": reh.get("head_commit"),
        "observed_at": reh.get("observed_at"),
        "generated_by": reh.get("generated_by"),
        "validate_requested": reh.get("validate_requested"),
        "validate_ran": reh.get("validate_ran"),
        "all_ok": reh.get("all_ok"),
    }
    gap = record_findings(reh)
    digest: str | None = None
    carried = hwf.carried_validation(reh)
    if carried is not None:
        source = carried.get("source_rehearsal") or {}
        step = validate_step(source) or {}
        seen = step.get("observed") or {}
        digest = seen.get("log_sha256")
        state["carried_validation"] = {
            "source_head_commit": carried.get("source_head_commit"),
            "source_observed_at": carried.get("source_observed_at"),
            "source_validate_ran": carried.get("source_validate_ran"),
            "not_validation_of_head_commit": carried.get("not_validation_of_head_commit"),
            "source_validate_exit": seen.get("exit"),
            "source_targets_failed": seen.get("targets_failed"),
            "source_test_files_failed": seen.get("test_files_failed"),
            "source_log_sha256": digest,
        }
    elif reh.get("validate_ran"):
        digest = ((validate_step(reh) or {}).get("observed") or {}).get("log_sha256")
        state["validate_log_sha256"] = digest
    kept = [str(rel) for rel in preserved_logs(root) if sha256_bytes((root / rel).read_bytes()) == digest] if digest else []
    state["log_bytes_kept_in_tree"] = {"digest": digest, "searched": f"{PRESERVED_DIR}/*{PRESERVED_LOG_SUFFIX}", "found": kept}
    if digest and not kept:
        gap.append(
            {
                "id": "log-bytes-not-kept",
                "detail": "the validation log this record's rows were read from is in the tree only as its SHA-256; no kept file has that digest, so its properties cannot be read again",
            }
        )
    state["gap"] = gap
    return state


def lawful_next_step() -> list[dict[str, str]]:
    return [
        {
            "step": "admission",
            "command": ADMISSION_GATE,
            "requires": f"a validation-log-v2 of the integration checkout: rc=0, worktree=clean, command one of {', '.join(f'`{c}`' for c in ADMISSION_COMMANDS)}, Python 3.11, head equal to HEAD",
            "note": "a different file from the rehearsal log; it is never accepted in its place, nor the rehearsal log in its",
        },
        {
            "step": "preflight-and-probe",
            "command": "blocks 1 to 4 of docs/POSTDELETE-EXECUTION-READINESS.md",
            "requires": "a clean tree, Python 3.11, the lock, the cheap gates, a GO preflight and the narrowed probe",
            "note": "the probe is a control, never evidence of the full validation shape",
        },
        {
            "step": "the-one-rehearsal",
            "command": 'python3 scripts/history_waiver_followup.py rehearse-removal --validate --keep-log "$LOGDIR/postdelete-validate.log"',
            "requires": "block 5 of the same package, unchanged: no timeout, one process, the log kept outside the work tree",
            "note": "the `make waiver-followup-rehearse` recipe with the argument that keeps the log; without --keep-log only the digest survives",
        },
        {
            "step": "read-the-kept-log",
            "command": 'python3 scripts/postdelete_validation_log_precondition.py --verify-log "$LOGDIR/postdelete-validate.log"',
            "requires": "exit 0, classification `validation-bearing-and-holds`, before anything is staged",
            "note": "exit 1 is a completed rehearsal that does not hold (failure branch, block 7); exit 2 is a refusal: the log and record do not belong together, so neither branch is taken until that is understood",
        },
        {
            "step": "success-branch",
            "command": "block 6 of docs/POSTDELETE-EXECUTION-READINESS.md",
            "requires": "the previous step exited 0 and the wrapper exited 0",
            "note": f"then `{GENERATED_BY}` in its own commit: this packet is held to the record's bytes and is stale once the record is retaken",
        },
    ]


def evaluate(root: Path) -> dict[str, Any]:
    state = committed_record_state(root)
    controls = preserved_controls(root)
    return {
        "schema": SCHEMA,
        "generated_by": GENERATED_BY,
        "purpose": "state the exact validation-log-v2 a validation-bearing post-delete rehearsal must leave, read kept logs by that statement, and name what the committed record lacks; execute nothing",
        "two_logs": {
            "admission_log": {
                "taken_on": "the integration checkout",
                "head": "exactly the integration HEAD",
                "rc": "0",
                "worktree": "clean",
                "commands": list(ADMISSION_COMMANDS),
                "python": "Python 3.11.x",
                "read_by": ADMISSION_GATE,
            },
            "rehearsal_log": {
                "taken_on": "the scratch clone, on the commit the removal leaves",
                "head": "the scratch commit; never the integration HEAD",
                "rc": "nonzero, as the record observed it",
                "worktree": "clean",
                "commands": [REHEARSAL_COMMAND],
                "python": "Python 3.11.x, as the record names it",
                "read_by": "python3 scripts/postdelete_validation_log_precondition.py --verify-log <log>",
            },
            "not_interchangeable": "a green exact-head log says nothing of the tree the removal leaves; a rehearsal log says nothing of the integration HEAD and is red by design",
        },
        "rehearsal_log_properties": list(LOG_PROPERTIES),
        "record_properties": list(RECORD_PROPERTIES),
        "verdict_property": VERDICT_PROPERTY,
        "classifications": CLASSIFICATIONS,
        "not_machine_checkable": list(NOT_MACHINE_CHECKABLE),
        "committed_record": state,
        "current_gap": {"validation_bearing_record_committed": state.get("recorded") is True and not state["gap"], "findings": state["gap"]},
        "preserved_log_controls": {
            "what": "every kept validation log of an earlier completed post-delete rehearsal, read by the same rules against the record kept beside it",
            "rows": controls,
            "by_classification": {name: sum(1 for row in controls if row["classification"] == name) for name in CLASSIFICATIONS},
        },
        "lawful_next_step": lawful_next_step(),
        "execution": {"rehearsal_executed": False, "validation_executed": False, "network_used": False, "tracked_files_written": [str(JSON_PATH), str(MD_PATH)]},
        "not_decided": ["owner", "waiver", "held-run", "publication", "deposit", "tag", "pull-request", "arXiv", "close"],
        "limits": [
            "this packet is not a rehearsal, not validation evidence and not an admission",
            "it does not say whether an admission log exists; that is asked live of the admission gate with the log in hand",
            "it does not say whether the record is of this checkout's removal edit and decision entries; `--status` asks `make waiver-rehearsal-order`'s own function live",
            "a preserved log that reads `validation-bearing-does-not-hold` stays failed evidence of the commit it names",
        ],
    }


def render(report: dict[str, Any]) -> str:
    state = report["committed_record"]
    lines = [
        "# Validation-bearing post-delete rehearsal: log precondition",
        "",
        "<!-- Rendered by scripts/postdelete_validation_log_precondition.py from packet.json. Do not edit. -->",
        "",
        "This packet executes nothing. It runs no rehearsal and no validation, uses no network, and decides no owner, waiver, held-run, publication, deposit, tag, pull-request, arXiv or close question.",
        "",
        "## Two logs, not one",
        "",
        "| | admission log | rehearsal log |",
        "|---|---|---|",
    ]
    admission, rehearsal = (report["two_logs"]["admission_log"], report["two_logs"]["rehearsal_log"])
    for key in ("taken_on", "head", "rc", "worktree", "commands", "python", "read_by"):
        cells = [", ".join(f"`{c}`" for c in row[key]) if isinstance(row[key], list) else (f"`{row[key]}`" if key == "read_by" else row[key]) for row in (admission, rehearsal)]
        lines.append(f"| {key.replace('_', ' ')} | {cells[0]} | {cells[1]} |")
    lines.extend(["", f"They are not interchangeable: {report['two_logs']['not_interchangeable']}.", "", "## Required properties of the rehearsal log", ""])
    for row in report["rehearsal_log_properties"]:
        lines.append(f"- `{row['id']}`: {row['property']}. Made true by: {row['source']}.")
    lines.extend(["", "Required of the record that names the log:", ""])
    for row in report["record_properties"]:
        lines.append(f"- `{row['id']}`: {row['property']}.")
    lines.extend(["", f"The verdict, read only after every property above holds — `{report['verdict_property']['id']}`: {report['verdict_property']['property']}.", ""])
    for name, meaning in report["classifications"].items():
        lines.append(f"- `{name}`: {meaning}.")
    lines.extend(["", "Not machine-checkable, and not claimed:", ""])
    lines.extend(f"- {item}." for item in report["not_machine_checkable"])
    lines.extend(["", "## Current gap", ""])
    if not state.get("recorded"):
        lines.append(f"`{state['path']}` records no removal rehearsal.")
    else:
        lines.append(
            f"`{state['path']}` (SHA-256 `{state['sha256']}`) was observed at {state['observed_at']} on commit `{state['head_commit']}` by `{state['generated_by']}`: "
            f"validate_requested `{str(state['validate_requested']).lower()}`, validate_ran `{str(state['validate_ran']).lower()}`, all_ok `{str(state['all_ok']).lower()}`."
        )
        carried = state.get("carried_validation")
        if carried:
            lines.extend(
                [
                    "",
                    f"Its validation rows are carried from the rehearsal of `{carried['source_head_commit']}` observed at {carried['source_observed_at']} "
                    f"(exit {carried['source_validate_exit']}; failing targets {', '.join(f'`{t}`' for t in carried['source_targets_failed'])}; log SHA-256 `{carried['source_log_sha256']}`). "
                    f"The record itself says they are not validation of `{carried['not_validation_of_head_commit']}`.",
                ]
            )
        kept = state["log_bytes_kept_in_tree"]
        lines.extend(["", f"Kept files under `{kept['searched']}` with that digest: {', '.join(f'`{p}`' for p in kept['found']) or 'none'}."])
    lines.extend(["", f"A validation-bearing record is committed: **{str(report['current_gap']['validation_bearing_record_committed']).lower()}**.", ""])
    for row in report["current_gap"]["findings"]:
        lines.append(f"- `{row['id']}`: {row['detail']}")
    controls = report["preserved_log_controls"]
    lines.extend(
        [
            "",
            "## The same rules on the kept logs",
            "",
            f"{controls['what'][0].upper()}{controls['what'][1:]}.",
            "",
            "| log | bytes | record head | log head | rc | classification | findings |",
            "|---|---:|---|---|---:|---|---|",
        ]
    )
    for row in controls["rows"]:
        env = row.get("log_execution_key") or {}
        findings = [f"{f['id']}: {f['detail']}" for f in (*row.get("record_findings", []), *row.get("log_findings", []))]
        lines.append(
            f"| `{Path(row['log']).name}` | {row['log_bytes']} | `{(row.get('record_head_commit') or '')[:12]}` | `{env.get('head', '')[:12]}` | {env.get('rc', '')} | `{row['classification']}` | {'; '.join(findings) or 'none'} |"
        )
    lines.extend(["", "Counts by classification: " + ", ".join(f"`{name}` {count}" for name, count in controls["by_classification"].items()) + ".", "", "## Lawful next step", ""])
    for index, row in enumerate(report["lawful_next_step"], 1):
        lines.extend([f"{index}. **{row['step']}** — `{row['command']}`", f"   - requires: {row['requires']}", f"   - {row['note']}"])
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}." for item in report["limits"])
    lines.append("")
    return "\n".join(lines)


def write(root: Path) -> int:
    report = evaluate(root)
    (root / OUT_DIR).mkdir(parents=True, exist_ok=True)
    (root / JSON_PATH).write_text(canonical(report))
    (root / MD_PATH).write_text(render(report))
    print(f"postdelete-validation-log-precondition: wrote {JSON_PATH} and {MD_PATH}; no rehearsal or validation executed.")
    return 0


def check_problems(root: Path) -> list[str]:
    report = evaluate(root)
    problems: list[str] = []
    if not (root / JSON_PATH).is_file() or (root / JSON_PATH).read_text() != canonical(report):
        problems.append(f"{JSON_PATH} is not the generated packet; run `{GENERATED_BY}`")
    if not (root / MD_PATH).is_file() or (root / MD_PATH).read_text() != render(report):
        problems.append(f"{MD_PATH} is not the rendering of {JSON_PATH}")
    return problems


def check(root: Path) -> int:
    problems = check_problems(root)
    for problem in problems:
        print(f"postdelete-validation-log-precondition: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("postdelete-validation-log-precondition: packet current; no rehearsal or validation executed.")
    return 0


def _head(root: Path) -> str | None:
    done = _git(root, "rev-parse", "HEAD")
    return done.stdout.strip() if done.returncode == 0 else None


def status(root: Path) -> int:
    """Live: the committed record's gap, plus whether it is of this checkout. Exit 1 while a gap is open."""
    import history_waiver_owner as owner

    state = committed_record_state(root)
    not_of_checkout = owner.post_delete_rehearsal_problems(root)
    result = {
        "schema": "vernier.postdelete-validation-log-status/1",
        "head_commit": _head(root),
        "committed_record": state,
        "record_not_of_this_checkout": not_of_checkout,
        "validation_bearing_record_current": not state["gap"] and not not_of_checkout,
        "commands_this_status_does_not_run": [hwf.VALIDATE_STEP, "make waiver-followup-rehearse", ADMISSION_GATE],
    }
    print(canonical(result), end="")
    return 0 if result["validation_bearing_record_current"] else 1


def verify_log(root: Path, log_path: Path, record_path: Path | None) -> int:
    """Read one kept log against one record. 0 holds, 1 completed and does not hold, 2 refused."""
    record_file = record_path or root / hwf.REPORT_JSON
    try:
        text = log_path.read_bytes().decode()
        record = json.loads(record_file.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(canonical({"classification": "refused", "log_findings": [{"id": "envelope-canonical", "detail": f"unreadable input: {exc}"}]}), end="")
        return 2
    reading = read_log(text, record, integration_head=_head(root))
    name = str(reading["classification"])
    print(canonical({"schema": "vernier.postdelete-validation-log-reading/1", "log": str(log_path), "record": str(record_file), **reading, "meaning": CLASSIFICATIONS[name]}), end="")
    return {"validation-bearing-and-holds": 0, "validation-bearing-does-not-hold": 1}.get(name, 2)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--status", action="store_true")
    mode.add_argument("--verify-log", type=Path, metavar="LOG")
    parser.add_argument("--record", type=Path, help="the record naming the log's digest (default: the committed follow-up record)")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.record is not None and args.verify_log is None:
        parser.error("--record is only read with --verify-log")
    if args.write:
        return write(root)
    if args.check:
        return check(root)
    if args.status:
        return status(root)
    return verify_log(root, args.verify_log, args.record)


if __name__ == "__main__":
    sys.exit(main())
