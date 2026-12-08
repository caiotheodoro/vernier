"""The owner's decision between the two rules for the waiver's post-delete rehearsal, as a package that can be run.

`scripts/history_waiver_followup.py rehearse-removal --validate` applies the waiver's removal in a
scratch clone and runs `make -k validate` there. Two rules exist for reading what failed:

- **equality** (`docs/DECISIONS.md` D149; the rule this checkout carries): the targets that failed
  are the two snapshot gates and `test`, the test files that failed are the four named in
  `SNAPSHOT_TESTS`, and no tracked file was written. A list of what may fail is typed.
- **floor and counterfactual** (written on `hillclimb/w9/vernier-snapshot-d149-rehearsal-decision`
  and cut again on `hillclimb/w10/vernier-waiver-d149-full-rehearsal`; never merged): the named
  gates and files must fail, and whatever failed, named or not, must pass once the snapshots'
  record of the stale file is brought up to the tree.

Five integrations declined to merge the second rule because no full rehearsal had held under it.
The tenth wave ran one to its end on `2a376e0`; it did not hold under either rule, for a cause in
the commit rehearsed. Its branch was not merged, so its evidence was on no integrated line.

This module adopts neither rule and changes no rule's code. It reads four evidence files under
`docs/observations/waiver-rehearsal/` and the rule's constants, and writes what a decision needs:

- **evidence**: every run on file, with what failed in it.
- **readings**: both rules, written here as functions of a run's observations and of nothing
  else, applied to every run, beside what each run's own record said. Each reading is one of
  three words, since a run decided under the equality rule observed no counterfactual.
- **causal chain**: why the tenth wave's run failed, link by link, each link naming the file and
  the field it is read from.
- **constructed cases**: the full run's observations edited by program into the situations in
  which the two rules differ. They are constructions and are marked as such: no run on file is
  one of them.
- **options** and **plan**: what each choice needs, and the next rehearsal as steps that can be run.

`preflight` asks, of the checkout it is run in, whether a full rehearsal started now could be
decided by anything other than the removal: the question the tenth wave's run did not ask.
`baseline` parses a `make -k validate` log of the commit itself, so that a failure the commit
already has is not read as one the removal left. `read-run` applies both rules to a record a
rehearsal wrote. None of them runs `make validate`, and none writes a tracked file.

    python3 scripts/waiver_rule_decision.py --write | --check
    python3 scripts/waiver_rule_decision.py harvest            # git history -> the committed records' evidence file
    python3 scripts/waiver_rule_decision.py reproduce-cause    # two scratch worktrees, one cheap gate in each
    python3 scripts/waiver_rule_decision.py preflight --rule equality|floor-and-counterfactual --keep-log PATH [--baseline FILE] [--skip-gates]
    python3 scripts/waiver_rule_decision.py baseline --from-log LOG --commit SHA --out FILE
    python3 scripts/waiver_rule_decision.py read-run RECORD.json
    python3 scripts/waiver_rule_decision.py plan | template OPTION
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import history_waiver_followup as hwf  # noqa: E402
import snapshot_freshness as sf  # noqa: E402

RECORD = "docs/WAIVER-RULE-DECISION.json"
RENDERING = "docs/WAIVER-RULE-DECISION.md"
SCHEMA = "vernier.waiver_rule_decision/1"
EVIDENCE_DIR = "docs/observations/waiver-rehearsal"
FULL_RUN = f"{EVIDENCE_DIR}/d178-full-run.json"
TERMINATED_RUN = f"{EVIDENCE_DIR}/d171-terminated-run.json"
RECORD_HISTORY = f"{EVIDENCE_DIR}/followup-record-history.json"
CAUSE = f"{EVIDENCE_DIR}/cause-reproduction.json"
W19_NEGATIVE = f"{EVIDENCE_DIR}/w19-failed-HISTORY-WAIVER-FOLLOWUP.json"
W21_NEGATIVE = f"{EVIDENCE_DIR}/w21-failed-HISTORY-WAIVER-FOLLOWUP.json"
W22_NEGATIVE = f"{EVIDENCE_DIR}/postdelete-failed-6af3dc85abfb-20261207T023654Z.json"
W23_NEGATIVE = f"{EVIDENCE_DIR}/postdelete-failed-172c7976e291-20261207T080746Z.json"
NEGATIVE_ANALYSIS = "docs/POSTDELETE-NEGATIVE-EVIDENCE.md"
W19_NEGATIVE_ANALYSIS = NEGATIVE_ANALYSIS
EVIDENCE = (TERMINATED_RUN, FULL_RUN, RECORD_HISTORY, CAUSE, W19_NEGATIVE, W21_NEGATIVE, W22_NEGATIVE, W23_NEGATIVE)

# The unmerged branch the two run files are taken from, byte for byte, and the commits they name.
# In those two files "D171", "D172", "D178" and "D179" are that branch's entries (readable at the
# commits below), not this line's entries of the same numbers.
SOURCE_BRANCH = "hillclimb/w10/vernier-waiver-d149-full-rehearsal"
SOURCE_COMMIT = "de0397c62f59c98ea96b8de046d6b06e12892120"
REHEARSED_COMMIT = "2a376e065786759519fe8eb6299ec72699e31af2"
IMPORTED = (TERMINATED_RUN, FULL_RUN)
# The four files that carry the floor-and-counterfactual rule at REHEARSED_COMMIT.
RULE_FILES = (
    "scripts/history_waiver_followup.py",
    "tests/test_history_waiver_followup.py",
    "tests/test_history_waiver_owner.py",
    "tests/test_waiver_rehearsal_rule.py",
)
CAUSE_GATE = "check-ci-runs-status"

EQUALITY, FLOOR = "equality", "floor-and-counterfactual"
RULES = (EQUALITY, FLOOR)
# D211: D149's equality with one name made conditional on a baseline observed before the removal.
# This package was written before it and compares the two rules above; it reads no run by this one.
BASELINE = "equality-with-baseline"
HOLDS, REFUSES, UNDECIDABLE = "holds", "does not hold", "not decidable"
YES, NO, NOT_OBSERVED = "yes", "no", "not observed"
OBSERVED, CONSTRUCTED = "observed", "constructed"

EQUALITY_STATEMENTS = (
    "targets_failed_equal_the_snapshot_gates_and_test",
    "test_files_failed_equal_the_named",
    "no_tracked_file_written",
)
FLOOR_STATEMENTS = (
    "every_snapshot_gate_failed",
    "every_named_snapshot_test_file_failed",
    "every_failure_passes_once_the_snapshots_describe_the_tree",
    "no_tracked_file_written",
)


class PackageError(Exception):
    """Evidence that is missing or is not what this module can read."""


def _word(value: bool | None) -> str:
    return NOT_OBSERVED if value is None else (YES if value else NO)


def _reading(statements: dict[str, str]) -> str:
    if NO in statements.values():
        return REFUSES
    return UNDECIDABLE if NOT_OBSERVED in statements.values() else HOLDS


# --- the two rules, as functions of a run's observations ------------------------------------------


def equality_reading(targets: list[str], files: list[str], written: list[str] | None) -> dict[str, Any]:
    """D149's rule: what failed is exactly what is named."""
    statements = {
        EQUALITY_STATEMENTS[0]: _word(sorted(targets) == sorted((*hwf.SNAPSHOT_GATES, "test"))),
        EQUALITY_STATEMENTS[1]: _word(sorted(files) == sorted(hwf.SNAPSHOT_TESTS)),
        EQUALITY_STATEMENTS[2]: _word(None if written is None else not written),
    }
    return {"statements": statements, "reading": _reading(statements)}


def counterfactual_holds(observed: dict[str, Any]) -> bool:
    """Whether a counterfactual's observations say every failure was the snapshots': the unmerged
    rule's `counterfactual_holds`, written again from its text at REHEARSED_COMMIT."""
    control, treated = observed.get("alone_before_the_restatement") or {}, observed.get("after_the_restatement") or {}
    files = observed.get("test_files_rerun") or []
    return bool(
        observed.get("stale_files")
        and files
        and observed.get("targets_rerun")
        and control.get("test_files_failing") == files
        and all((observed.get("records_restated") or {}).get(name) for name in (sf.AVAILABILITY, sf.PLAN))
        and observed.get("files_touched")
        and set(observed["files_touched"]) <= set(sf.SNAPSHOT_FILES)
        and treated.get("snapshot_freshness_exit") == 0
        and treated.get("pytest_exit") == 0
        and treated.get("test_files_failing") == []
        and treated.get("make_exit") == 0
        and treated.get("targets_failing") == []
        and observed.get("restored") is True
    )


def floor_reading(targets: list[str], files: list[str], written: list[str] | None, counterfactual: dict[str, Any] | None) -> dict[str, Any]:
    """The unmerged rule: the named must fail, and every failure must be cured by the restatement."""
    third: bool | None = None
    if counterfactual is not None:
        third = (
            counterfactual_holds(counterfactual)
            and counterfactual.get("test_files_rerun") == sorted(files)
            and counterfactual.get("targets_rerun") == sorted(t for t in targets if t != "test")
        )
    statements = {
        FLOOR_STATEMENTS[0]: _word(set(hwf.SNAPSHOT_GATES) <= set(targets) and "test" in targets),
        FLOOR_STATEMENTS[1]: _word(set(hwf.SNAPSHOT_TESTS) <= set(files)),
        FLOOR_STATEMENTS[2]: _word(third),
        FLOOR_STATEMENTS[3]: _word(None if written is None else not written),
    }
    return {"statements": statements, "reading": _reading(statements)}


def not_named(targets: list[str], files: list[str]) -> list[str]:
    named = {*hwf.SNAPSHOT_GATES, "test", *hwf.SNAPSHOT_TESTS}
    return sorted({*targets, *files} - named)


def read_case(case: dict[str, Any]) -> dict[str, Any]:
    targets, files, written, cf = case["targets_failed"], case["test_files_failed"], case.get("tracked_files_written"), case.get("counterfactual")
    eq, fl = equality_reading(targets, files, written), floor_reading(targets, files, written, cf)
    decided = UNDECIDABLE not in (eq["reading"], fl["reading"])
    compared = ("differ" if eq["reading"] != fl["reading"] else "agree") if decided else "cannot be compared: one is not decidable"
    if case.get("named_then") not in (None, len(hwf.SNAPSHOT_TESTS)):
        # read with a name that was typed after the run: neither reading is what a rule would have said then
        compared = "not compared: the run predates a name typed today"
    return {
        "not_named_and_failed": not_named(targets, files),
        "named_and_passed": sorted({*hwf.SNAPSHOT_GATES, "test", *hwf.SNAPSHOT_TESTS} - {*targets, *files}),
        EQUALITY: eq,
        FLOOR: fl,
        "the_two_rules": compared,
    }


# --- evidence -------------------------------------------------------------------------------------


def _load(root: Path, rel: str) -> dict[str, Any]:
    path = root / rel
    if not path.is_file():
        raise PackageError(f"{rel} is missing")
    loaded: dict[str, Any] = json.loads(path.read_text())
    return loaded


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git_blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def _validate_step(rehearsal: dict[str, Any]) -> dict[str, Any] | None:
    for step in rehearsal.get("steps") or []:
        if str(step.get("step", "")).startswith("make -k validate on the committed tree"):
            found: dict[str, Any] = step
            return found
    return None


def _case_from_step(step: dict[str, Any]) -> dict[str, Any]:
    observed = step["observed"]
    return {
        "targets_failed": observed["targets_failed"],
        "test_files_failed": observed["test_files_failed"],
        "tracked_files_written": observed.get("also_changed"),
        "counterfactual": observed.get("counterfactual"),
        "pytest": observed.get("pytest"),
    }


def _seconds(started: str, ended: str) -> int:
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    return int((datetime.strptime(ended, fmt) - datetime.strptime(started, fmt)).total_seconds())


def cases(root: Path) -> list[dict[str, Any]]:
    """Every run on file, oldest first within each source, as the observations a rule reads."""
    out: list[dict[str, Any]] = []
    for row in _load(root, RECORD_HISTORY)["records"]:
        out.append({
            "id": f"committed-record-{row['rehearsed_commit'][:7]}",
            "kind": OBSERVED,
            "what": "a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json",
            "source": f"{RECORD_HISTORY} (record commit {row['first_committed_in'][:7]})",
            "rehearsed_commit": row["rehearsed_commit"],
            "decided_then_by": "the list of names in force when it ran, for equality",
            "said_then": HOLDS if row["step_ok"] else REFUSES,
            "named_then": row["named_test_files_then"],
            "targets_failed": row["targets_failed"],
            "test_files_failed": row["test_files_failed"],
            "tracked_files_written": row["tracked_files_written"],
            "counterfactual": None,
            "pytest": row["pytest"],
        })  # fmt: skip
    ended = _load(root, TERMINATED_RUN)
    out.append({
        "id": f"terminated-run-{ended['head_commit'][:7]}",
        "kind": OBSERVED,
        "what": "a full rehearsal under the floor-and-counterfactual rule, terminated from outside during its counterfactual; it wrote no record and its kept log was parsed",
        "source": TERMINATED_RUN,
        "rehearsed_commit": ended["head_commit"],
        "decided_then_by": "nothing: it did not finish",
        "said_then": UNDECIDABLE,
        "targets_failed": ended["targets_failed"],
        "test_files_failed": ended["test_files_failed"],
        "tracked_files_written": None,
        "counterfactual": None,
        "pytest": ended["pytest_summary"],
    })  # fmt: skip
    full = _load(root, FULL_RUN)
    probe = full["narrowed_probe_before_it"]
    out.append({
        "id": f"narrowed-probe-{probe['head_commit'][:7]}",
        "kind": OBSERVED,
        "what": "a narrowed run: two gates and four test files only. Not a rehearsal; it says nothing of the rest of `make validate`",
        "source": f"{FULL_RUN} (narrowed_probe_before_it)",
        "rehearsed_commit": probe["head_commit"],
        "decided_then_by": "the floor-and-counterfactual rule, on the narrowed set",
        "said_then": HOLDS if all(probe["validate_step_observed"]["verdict"].values()) else REFUSES,
        "targets_failed": probe["validate_step_observed"]["targets_failed"],
        "test_files_failed": probe["validate_step_observed"]["test_files_failed"],
        "tracked_files_written": probe["validate_step_observed"]["also_changed"],
        "counterfactual": probe["validate_step_observed"]["counterfactual"],
        "pytest": probe["validate_step_observed"]["pytest"],
    })  # fmt: skip
    step = _validate_step(full["removal_rehearsal"])
    if step is None:
        raise PackageError(f"{FULL_RUN} holds no validate step")
    out.append({
        "id": f"full-run-{full['head_commit'][:7]}",
        "kind": OBSERVED,
        "what": "the one full rehearsal under the floor-and-counterfactual rule that ran to its end",
        "source": f"{FULL_RUN} (removal_rehearsal)",
        "rehearsed_commit": full["head_commit"],
        "decided_then_by": "the floor-and-counterfactual rule",
        "said_then": HOLDS if step["ok"] else REFUSES,
        "seconds_start_to_end": _seconds(full["started_utc"], full["ended_utc"]),
        **_case_from_step(step),
    })  # fmt: skip
    for rel, whose, shape_note in (
        (W19_NEGATIVE, "the wave-19 integration's", ""),
        (W21_NEGATIVE, "the first wave-21 integration's", ""),
        (W22_NEGATIVE, "the wave-22 post-delete retake's", ", with post-delete shape failures before its validation step"),
        (W23_NEGATIVE, "the wave-23 repaired post-delete retake's", ", with the repaired pre-validation shape rows holding and validation failures remaining"),
    ):
        negative = _load(root, rel)
        negative_step = _validate_step(negative["removal_rehearsal"])
        if negative_step is None:
            raise PackageError(f"{rel} holds no validate step")
        out.append({
            "id": f"not-held-run-{negative['removal_rehearsal']['head_commit'][:7]}",
            "kind": OBSERVED,
            "what": f"{whose} completed full rehearsal under D211's equality-with-baseline rule{shape_note}; it did not hold, so its record was left uncommitted and is preserved byte for byte here",
            "source": rel,
            "rehearsed_commit": negative["removal_rehearsal"]["head_commit"],
            "decided_then_by": "D211's equality-with-baseline rule",
            "said_then": HOLDS if negative_step["ok"] else REFUSES,
            **_case_from_step(negative_step),
        })  # fmt: skip
    return out


def full_run_case(root: Path) -> dict[str, Any]:
    return next(c for c in cases(root) if c["id"].startswith("full-run-"))


def constructed_cases(root: Path) -> list[dict[str, Any]]:
    """The full run's observations edited into the situations a rule exists for. No run on file
    is one of these; each says which edit made it."""
    base = full_run_case(root)
    uncured_files = base["counterfactual"]["after_the_restatement"]["test_files_failing"]
    uncured_targets = base["counterfactual"]["after_the_restatement"]["targets_failing"]

    def start(name: str, what: str, edit: str) -> dict[str, Any]:
        case = copy.deepcopy({k: base[k] for k in ("targets_failed", "test_files_failed", "tracked_files_written", "counterfactual")})
        return {"id": name, "kind": CONSTRUCTED, "what": what, "edit": edit, "source": f"{FULL_RUN}, edited by scripts/waiver_rule_decision.py", **case}

    def cure(case: dict[str, Any]) -> None:
        cf = case["counterfactual"]
        cf["after_the_restatement"] |= {"pytest_exit": 0, "test_files_failing": [], "make_exit": 0, "targets_failing": []}
        cf["holds"] = counterfactual_holds(cf)

    def drop(case: dict[str, Any], files: list[str], targets: list[str]) -> None:
        cf = case["counterfactual"]
        case["test_files_failed"] = [f for f in case["test_files_failed"] if f not in files]
        case["targets_failed"] = [t for t in case["targets_failed"] if t not in targets]
        cf["test_files_rerun"] = [f for f in cf["test_files_rerun"] if f not in files]
        cf["targets_rerun"] = [t for t in cf["targets_rerun"] if t not in targets]
        cf["alone_before_the_restatement"]["test_files_failing"] = [f for f in cf["alone_before_the_restatement"]["test_files_failing"] if f not in files]

    out = []
    a = start(
        "constructed-fifth-failure-absent",
        "the full run had the commit rehearsed passed its own gates: the failure the restatement did not cure is taken out",
        "the uncured gate and test file removed from what failed and from the counterfactual",
    )
    drop(a, uncured_files, uncured_targets)
    cure(a)
    out.append(a)
    b = start(
        "constructed-fifth-file-holds-a-snapshot",
        "a test file that is not named fails and the restatement cures it: a new file that holds a snapshot to the tree, as tests/test_hf_dry_run.py was before D149 named it",
        "the uncured failure kept as a failure, and recorded as passing after the restatement",
    )
    cure(b)
    out.append(b)
    c = start(
        "constructed-named-file-fails-for-another-cause",
        "exactly the named gates and files fail, and one named file still fails after the restatement: a failure that is not the snapshots' inside a file that is named",
        "the uncured failure removed, then the first named file recorded as still failing after the restatement",
    )
    drop(c, uncured_files, uncured_targets)
    cure(c)
    c["counterfactual"]["after_the_restatement"] |= {"pytest_exit": 1, "test_files_failing": [hwf.SNAPSHOT_TESTS[0]]}
    c["counterfactual"]["holds"] = counterfactual_holds(c["counterfactual"])
    out.append(c)
    d = start(
        "constructed-named-file-passes",
        "one named file does not fail: a gate that stopped looking",
        "the uncured failure removed, then the first named file removed from what failed",
    )
    drop(d, uncured_files, uncured_targets)
    cure(d)
    drop(d, [hwf.SNAPSHOT_TESTS[0]], [])
    out.append(d)
    e = start(
        "constructed-tracked-file-written",
        "what failed is exactly what is named and `make -k validate` wrote a tracked file",
        "the uncured failure removed, then one tracked file recorded as written",
    )
    drop(e, uncured_files, uncured_targets)
    cure(e)
    e["tracked_files_written"] = [hwf.SPACE_STATS]
    out.append(e)
    return out


# --- the causal chain -----------------------------------------------------------------------------


def causal_chain(root: Path) -> list[dict[str, Any]]:
    """Why the full run did not hold. Each link is read from a field of an evidence file; `stands`
    is whether that field says what the link says. A link that does not stand breaks the chain."""
    full, cause = _load(root, FULL_RUN), _load(root, CAUSE)
    step = _validate_step(full["removal_rehearsal"])
    assert step is not None
    observed = step["observed"]
    cf = observed["counterfactual"]
    before, after = cause["commits"]["rehearsed"], cause["commits"]["block_regenerated"]
    earlier = [s for s in full["removal_rehearsal"]["steps"] if s is not step]
    reading = read_case(_case_from_step(step))
    extra_targets = sorted(set(observed["targets_failed"]) - {*hwf.SNAPSHOT_GATES, "test"})
    extra_files = sorted(set(observed["test_files_failed"]) - set(hwf.SNAPSHOT_TESTS))
    links: list[tuple[str, str, bool, Any]] = [
        (
            "The commit rehearsed has a merge commit between the commit its run record is of and itself.",
            f"{CAUSE}: commits.rehearsed.merges_since_the_run_record",
            before["commit"] == full["head_commit"] and len(before["merges_since_the_run_record"]) > 0,
            {"commit": before["commit"], "run_record_is_of": before["run_record_is_of"], "merge_commits": before["merges_since_the_run_record"]},
        ),
        (
            f"`make {CAUSE_GATE}` refuses on that commit as committed, with no removal applied: the handoff's generated block does not say the record predates an integration.",
            f"{CAUSE}: commits.rehearsed.gate; {FULL_RUN}: same_gate_on_the_commit_rehearsed_before_any_removal",
            before["gate"]["exit"] != 0
            and full["same_gate_on_the_commit_rehearsed_before_any_removal"]["exit_nonzero"] is True
            and full["same_gate_on_the_commit_rehearsed_before_any_removal"]["commit"] == before["commit"],
            {"exit": before["gate"]["exit"], "last_line": before["gate"]["last_line"]},
        ),
        (
            f"The chain's list of gates to ask before a slow step already named `{CAUSE_GATE}` on that commit, and only `waiver_rehearsal_chain.py run` asks it. "
            "The rehearsal was started by the rehearsal command itself, which asks nothing first.",
            f"{CAUSE}: commits.rehearsed.chain_cheap_gates; {FULL_RUN}: generated_by",
            CAUSE_GATE in before["chain_cheap_gates"] and "history_waiver_followup.py rehearse-removal" in full["generated_by"] and "waiver_rehearsal_chain" not in full["generated_by"],
            {"chain_cheap_gates": before["chain_cheap_gates"], "started_by": full["generated_by"].split(";")[0]},
        ),
        (
            "Every step of the rehearsal before `make -k validate` was as expected: the removal itself did what it says.",
            f"{FULL_RUN}: removal_rehearsal.steps",
            all(s["ok"] for s in earlier),
            {"steps_before_validate": len(earlier), "as_expected": sum(1 for s in earlier if s["ok"])},
        ),
        (
            "On the tree the removal leaves, the named gates and files failed, and so did that one gate and the test file that asks the same question.",
            f"{FULL_RUN}: removal_rehearsal.steps[validate].observed",
            extra_targets == [CAUSE_GATE] and len(extra_files) == 1 and reading["named_and_passed"] == [],
            {"not_named_and_failed": reading["not_named_and_failed"], "pytest": observed["pytest"]},
        ),
        (
            "The counterfactual ran to its end. Brought up to the tree, the snapshots cured every named failure and did not cure that gate or that file; the tree was restored.",
            f"{FULL_RUN}: removal_rehearsal.steps[validate].observed.counterfactual",
            cf["after_the_restatement"]["targets_failing"] == extra_targets and cf["after_the_restatement"]["test_files_failing"] == extra_files and cf["restored"] is True,
            {"still_failing_after_the_restatement": [*cf["after_the_restatement"]["targets_failing"], *cf["after_the_restatement"]["test_files_failing"]]},
        ),
        (
            "Both rules refuse the run, each for that failure and for nothing else.",
            "computed here from the same observations; the file's under_d149_equality and under_d178_rule say the same",
            reading[EQUALITY]["reading"] == REFUSES
            and reading[FLOOR]["reading"] == REFUSES
            and [k for k, v in reading[FLOOR]["statements"].items() if v == NO] == [FLOOR_STATEMENTS[2]]
            and reading[EQUALITY]["statements"][EQUALITY_STATEMENTS[2]] == YES
            and full["under_d149_equality"]["not_named_and_failed"] == reading["not_named_and_failed"]
            and [k for k, v in full["under_d178_rule"].items() if not v] == [FLOOR_STATEMENTS[2]],
            {EQUALITY: reading[EQUALITY]["reading"], FLOOR: reading[FLOOR]["reading"]},
        ),
        (
            f"One command cures the gate: on the branch's later commit, where `make ci-runs-status` had regenerated the block, `make {CAUSE_GATE}` passes. No rehearsal was run on that commit.",
            f"{CAUSE}: commits.block_regenerated.gate",
            after["gate"]["exit"] == 0 and before["commit"] in after["ancestors_checked"],
            {"commit": after["commit"], "exit": after["gate"]["exit"], "last_line": after["gate"]["last_line"]},
        ),
    ]
    return [{"link": i + 1, "says": says, "read_from": source, "stands": YES if ok else NO, "observed": seen} for i, (says, source, ok, seen) in enumerate(links)]


# --- options and plan -----------------------------------------------------------------------------

LOG_PLACEHOLDER = "<a file outside the tree>"
REHEARSAL_COMMAND = f"python3 scripts/history_waiver_followup.py rehearse-removal --validate --keep-log {LOG_PLACEHOLDER}"


def options() -> list[dict[str, Any]]:
    return [
        {
            "option": "keep-equality",
            "what": "D149's rule stays. Nothing is merged.",
            "needs": ["nothing to run beyond what every decision entry already costs (D156): the chain retakes the record"],
            "costs": [
                "a new test file that holds a snapshot to the tree makes every rehearsal refuse until an entry adds its name, as D149 did for the fourth",
                "a failure with another cause inside a named file is accepted: equality reads names and not causes (the constructed case below)",
            ],
            "reversal": "none needed: it is the present state",
        },
        {
            "option": "adopt-floor-and-counterfactual",
            "what": "The unmerged rule replaces equality, after one full rehearsal holds under it on the commit that carries it.",
            "needs": [
                "the rule's four files brought onto the integrated head without a merge commit, or with `make ci-runs-status` run and committed after one",
                "its entry's number taken from this line (the files say D178, which is another entry here)",
                "`preflight --rule floor-and-counterfactual` ending in GO on the commit to be rehearsed",
                "one full rehearsal run to its end, not stopped from outside, whose record holds; the record committed alone, with no entry after it",
            ],
            "costs": [
                "the committed record, which is of the equality rule, is refused by `make waiver-followup-check` from the commit that carries the rule until that rehearsal's record replaces it",
                "each rehearsal runs the failed files twice more and the failed gates once more (the counterfactual)",
                "what the restatement cures is accepted without a name: a failure cured by it is taken to be the snapshots', which is the rule's assumption and not a finding",
            ],
            "reversal": "restore the four files as at the integrated head and retake the record under equality",
        },
        {
            "option": "preflight-before-every-rehearsal",
            "what": "Independent of the rule: no full rehearsal is started on a commit `preflight` does not pass. It can be taken with either option above.",
            "needs": ["nothing: `make waiver-rehearsal-preflight` is in this tree; it is not a prerequisite of `make validate` and changes no rule"],
            "costs": ["the cheap gates are run once more before each rehearsal; with a baseline, one `make -k validate` log of the commit itself is needed"],
            "reversal": "do not run it",
        },
    ]


def plan(root: Path) -> list[dict[str, Any]]:
    """The next full rehearsal that could decide whether the unmerged rule holds, as steps."""
    cause = _load(root, CAUSE)
    files = " ".join(RULE_FILES)
    return [
        {"step": 1, "run": "git switch -c <branch> <the integrated head>", "why": "a line with no merge commit of its own", "writes": "nothing tracked"},
        {
            "step": 2,
            "run": f"git checkout {REHEARSED_COMMIT[:12]} -- {files}",
            "why": "the rule's four files as rehearsed. `preflight` says whether the three that exist here are still byte-identical to the base those were cut from; "
            "if not, the rule has to be cut again by hand and this plan does not cover it",
            "precondition": {"blobs_at_the_base_the_rule_was_cut_from": cause["rule_files_at_base"]},
            "writes": files,
        },
        {
            "step": 3,
            "run": "append the rule's entry to docs/DECISIONS.md under the next free number; replace the rule's own references to its entry (it says D178) in the four files; make space-stats; git commit",
            "why": "one entry, before the rehearsal: an entry appended after it makes the record stale (D156)",
            "writes": "docs/DECISIONS.md, the four files, space/public/data/stats.json",
        },
        {
            "step": 4,
            "run": f"make {CAUSE_GATE} || (make ci-runs-status && git commit -am 'handoff: run-record block regenerated')",
            "why": "the step the tenth wave's run lacked (causal chain, links 1 to 3)",
            "writes": "docs/HANDOFF.md, only if the gate refused",
        },
        {
            "step": 5,
            "run": f"python3 scripts/waiver_rule_decision.py baseline --from-log <a kept `make -k validate` log of this commit> --commit $(git rev-parse HEAD) --out {LOG_PLACEHOLDER}",
            "why": "optional and the only complete answer: what already fails on the commit before any removal. Without it `preflight` asks the cheap gates only and says so",
            "writes": "nothing tracked",
        },
        {
            "step": 6,
            "run": f"make waiver-rehearsal-preflight RULE={FLOOR} LOG={LOG_PLACEHOLDER} [BASELINE=<step 5's file>]",
            "why": "GO or NO-GO, with the reason. Stop on NO-GO",
            "writes": "nothing",
        },
        {"step": 7, "run": "make waiver-chain-narrow", "why": "minutes: the waiver's own test files on the tree the removal leaves. A probe, not a record", "writes": "nothing tracked"},
        {
            "step": 8,
            "run": REHEARSAL_COMMAND,
            "why": "the one long run. One process; it shows no CPU time of its own while its children work and must not be stopped from outside",
            "writes": "docs/HISTORY-WAIVER-FOLLOWUP.{json,md}",
        },
        {
            "step": 9,
            "run": "python3 scripts/waiver_rule_decision.py read-run docs/HISTORY-WAIVER-FOLLOWUP.json",
            "why": "both rules applied to the run, and which of the outcomes below it is",
            "writes": "nothing",
        },
    ]


OUTCOMES = [
    {
        "outcome": "both rules hold",
        "means": "the unmerged rule has held on a full run, which is the condition five integrations named. It does not show the rules differ: on such a tree they accept the same thing",
        "then": "commit the record alone. The choice between the rules is then the owner's, on the constructed cases and the costs, not on this run",
    },
    {
        "outcome": "both rules refuse",
        "means": "something failed that is not the snapshots'. Read `not_named_and_failed` and the counterfactual's residue; ask whether the commit itself fails the same gate",
        "then": "do not commit the record as the record; keep it under docs/observations/waiver-rehearsal/; restore the equality rule's files",
    },
    {
        "outcome": "floor-and-counterfactual holds, equality refuses",
        "means": "a file that is not named failed and the restatement cured it: the first observed case of the rules differing, in the direction the unmerged rule was written for",
        "then": "commit the record; the owner decides with an observed case in hand",
    },
    {
        "outcome": "equality holds, floor-and-counterfactual refuses",
        "means": "exactly the named failed and the restatement did not cure one of them: a failure equality cannot see",
        "then": "do not commit the record as the record; the failure is to be explained before either rule is trusted on this tree",
    },
]


def outcome_of(reading: dict[str, Any]) -> str:
    eq, fl = reading[EQUALITY]["reading"], reading[FLOOR]["reading"]
    if UNDECIDABLE in (eq, fl):
        return "not decidable under one rule: the record holds no counterfactual or no account of written files"
    if eq == fl:
        return "both rules hold" if eq == HOLDS else "both rules refuse"
    return "floor-and-counterfactual holds, equality refuses" if fl == HOLDS else "equality holds, floor-and-counterfactual refuses"


# --- the record -----------------------------------------------------------------------------------


def checkout_rule() -> str:
    if hasattr(hwf, "validate_verdict"):
        return FLOOR
    return BASELINE if hasattr(hwf, "CONDITIONAL_SNAPSHOT_TESTS") else EQUALITY


def build(root: Path) -> dict[str, Any]:
    observed = [{**{k: v for k, v in c.items() if k != "counterfactual"}, "counterfactual_observed": YES if c.get("counterfactual") else NO, **read_case(c)} for c in cases(root)]
    constructed = [{**{k: v for k, v in c.items() if k != "counterfactual"}, **read_case(c)} for c in constructed_cases(root)]
    for row in constructed:
        row["outcome"] = outcome_of(row)
    chain = causal_chain(root)
    full = next(r for r in observed if r["id"].startswith("full-run-"))
    records = [r for r in observed if r["id"].startswith("committed-record-")]
    comparable = [r for r in observed if r["the_two_rules"] in ("agree", "differ")]
    differing = [r["id"] for r in observed if r["the_two_rules"] == "differ"]
    return {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/waiver_rule_decision.py --write",
        "decides": "nothing. Neither rule is adopted here and no rule's code is changed",
        "rule_in_this_checkout": checkout_rule(),
        "rule_authority": (
            {
                "owner_adjudicated": NO,
                "entries": ["D211", "D222"],
                "what": (
                    "D211 put equality-with-baseline in the rehearsal script on the integration's authority, not the owner's; "
                    "D222 adjusted one refusal of that check on the same authority. This package compares the two older rules and adopts neither."
                ),
            }
            if checkout_rule() == BASELINE
            else {
                "owner_adjudicated": NOT_OBSERVED,
                "entries": [],
                "what": "this package was written while the checkout carried D149's equality; authority beyond that is not read here",
            }
        ),
        "named": {"gates": list(hwf.SNAPSHOT_GATES), "test_files": list(hwf.SNAPSHOT_TESTS)},
        "evidence_files": [
            {
                "path": rel,
                "sha256": _sha256((root / rel).read_bytes()),
                "git_blob": git_blob_id((root / rel).read_bytes()),
                "origin": (
                    f"byte for byte from {SOURCE_BRANCH} at {SOURCE_COMMIT}"
                    if rel in IMPORTED
                    else "the wave-19 integrator checkout's exact uncommitted record after a rehearsal that did not hold"
                    if rel == W19_NEGATIVE
                    else "the exact uncommitted record after the completed first wave-21 integration rehearsal that did not hold"
                    if rel == W21_NEGATIVE
                    else "the exact uncommitted record after the completed wave-22 post-delete rehearsal retake that did not hold"
                    if rel == W22_NEGATIVE
                    else "the exact copied record after the completed wave-23 repaired post-delete rehearsal retake that did not hold"
                    if rel == W23_NEGATIVE
                    else "written by this script from git history or from scratch worktrees"
                ),
            }
            for rel in EVIDENCE
        ],
        "numbering_note": (
            f"In {TERMINATED_RUN} and {FULL_RUN}, and in their file names, D171, D172, D178 and D179 are the entries of the unmerged branches that wrote them "
            f"(readable in docs/DECISIONS.md at {SOURCE_COMMIT[:12]}). On this line those numbers are other entries. The files are kept byte for byte."
        ),
        "runs": observed,
        "summary": {
            "runs_on_file": len(observed),
            "committed_records_of_the_equality_rule": len(records),
            "of_those_said_to_hold_when_committed": sum(1 for r in records if r["said_then"] == HOLDS),
            "of_those_failing_exactly_the_names_of_today": sum(1 for r in records if r[EQUALITY]["reading"] == HOLDS),
            "full_runs_with_a_counterfactual_observed_to_its_end": sum(1 for r in observed if r["counterfactual_observed"] == YES and not r["id"].startswith("narrowed-probe-")),
            "full_runs_that_hold_under_floor_and_counterfactual": sum(1 for r in observed if r[FLOOR]["reading"] == HOLDS and not r["id"].startswith("narrowed-probe-")),
            "runs_on_which_both_rules_are_decidable": len(comparable),
            "runs_on_which_the_two_rules_differ": differing,
            "full_run_seconds_start_to_end": full["seconds_start_to_end"],
            "survivorship": (
                "a rehearsal's record is committed as the record only when it holds, so the committed records are not a sample of rehearsals: "
                "the ones that did not hold are in docs/DECISIONS.md as prose (D149, D170), in the two run files here, and in the preserved wave-19, first wave-21, wave-22 and wave-23 records "
                f"{W19_NEGATIVE}, {W21_NEGATIVE}, {W22_NEGATIVE} and {W23_NEGATIVE}; these four wave-19/wave-21/wave-22/wave-23 records are read here as observations. The first two are classified in {NEGATIVE_ANALYSIS}; the wave-22 and wave-23 retakes' detailed validation logs are preserved beside their records, and this comparison reads only the rule-decision shape, deciding nothing"
            ),
        },
        "causal_chain": chain,
        "causal_chain_stands": YES if all(link["stands"] == YES for link in chain) else NO,
        "whose_failure": (
            "the commit rehearsed: not the removal's, not either rule's"
            if all(link["stands"] == YES for link in chain)
            else "not established: a link of the chain does not stand"
        ),
        "constructed_cases": constructed,
        "options": options(),
        "plan": plan(root),
        "outcomes_decided_before_the_run": OUTCOMES,
        "what_this_does_not_show": [
            "that the unmerged rule holds on a full run: none has",
            "that the two rules differ on any tree that has existed: the constructed cases are edits of one run's observations",
            "that a failure the restatement cures is harmless, or that a retake of the snapshots would write what the restatement wrote",
            "anything about the hosts the snapshots describe",
            "that the commit rehearsed had no other failure of its own: one was found because it surfaced; `baseline` is the question that would have asked",
        ],
    }


def render(record: dict[str, Any]) -> str:  # noqa: C901, PLR0915 - one linear document
    o: list[str] = []
    w = o.append
    w("# The waiver rehearsal's rule: the owner's decision, as a package\n")
    w(f"<!-- Rendered by scripts/waiver_rule_decision.py from {RECORD}. Do not edit: tests/test_waiver_rule_decision.py fails if this file is not that rendering. -->\n")
    w(
        "**This page decides nothing.** `scripts/history_waiver_followup.py rehearse-removal --validate` reads what fails in "
        "`make -k validate` on the tree the waiver's removal leaves. Two rules are compared here: *equality* with a typed list "
        "(`docs/DECISIONS.md` D149), which this checkout carried when this package was written, and *floor and counterfactual*, "
        "written twice on unmerged branches. Which one the rehearsal uses is the owner's decision. This page puts every run on file "
        "under both rules, says why the one full run of the second rule did not hold, and gives the next rehearsal as steps.\n"
    )
    if record["rule_in_this_checkout"] == BASELINE:
        w(
            "**Since this page was written the checkout's rule has changed** (`docs/DECISIONS.md` D211, adjusted in D222): it is D149's equality with "
            "one name, `tests/test_hf_dry_run.py`, expected to fail if and only if it failed on the commit itself before the removal. "
            "**That change was made on the integration's authority, not the owner's; this package does not adopt it.** "
            "Wherever this page speaks of *equality*, read that rule as D149 typed it; the readings below are of "
            "D149's rule and of the unmerged one, and no run on this page was read by D211's. The full runs D211 rests on are "
            "`docs/observations/waiver-rehearsal/w13-integration-run-*.json`.\n"
        )
    w(f"Rule in this checkout: **{record['rule_in_this_checkout']}**. Named gates: {', '.join(f'`{g}`' for g in record['named']['gates'])}, and `test`. Named test files: {', '.join(f'`{t}`' for t in record['named']['test_files'])}.\n")
    w(f"> {record['numbering_note']}\n")

    s = record["summary"]
    w("## What is on file\n")
    w(f"- Runs on file: {s['runs_on_file']}.")
    w(
        f"- Committed records of the equality rule: {s['committed_records_of_the_equality_rule']}, of which {s['of_those_said_to_hold_when_committed']} were said to hold "
        f"when committed and {s['of_those_failing_exactly_the_names_of_today']} fail exactly the names typed today (the others predate a name, and their readings in the table are with today's names, not what a rule said then)."
    )
    w(f"- Full runs whose counterfactual was observed to its end: {s['full_runs_with_a_counterfactual_observed_to_its_end']}.")
    w(f"- Full runs that hold under floor and counterfactual: **{s['full_runs_that_hold_under_floor_and_counterfactual']}**.")
    w(f"- Runs on which both rules can be decided and compared: {s['runs_on_which_both_rules_are_decidable']} (one of them the narrowed probe). Runs on which they differ: **{len(s['runs_on_which_the_two_rules_differ'])}**.")
    w(f"- The full run took {s['full_run_seconds_start_to_end']} seconds from start to end, on a shared machine.")
    w(f"- Survivorship: {s['survivorship']}.\n")

    w("## Every run, under both rules\n")
    w("Each reading is `holds`, `does not hold` or `not decidable` (a statement of the rule was not observed in that run).\n")
    w("| run | rehearsed | said then | not named and failed | equality | floor and counterfactual | the two |")
    w("|---|---|---|---|---|---|---|")
    for r in record["runs"]:
        extra = ", ".join(f"`{x}`" for x in r["not_named_and_failed"]) or "none"
        w(f"| `{r['id']}` | `{r['rehearsed_commit'][:7]}` | {r['said_then']} | {extra} | {r[EQUALITY]['reading']} | {r[FLOOR]['reading']} | {r['the_two_rules']} |")
    w("")
    for r in record["runs"]:
        w(f"- `{r['id']}`: {r['what']}. Source: {r['source']}. pytest: {', '.join(r['pytest'] or []) or 'not recorded'}.")
        missing = ", ".join(f"`{x}`" for x in r["named_and_passed"])
        if missing:
            w(f"  Named today and not failing there: {missing}.")
    w("")

    w("## Why the full run did not hold\n")
    w(f"The chain stands: **{record['causal_chain_stands']}**. Whose failure: **{record['whose_failure']}**.\n")
    for link in record["causal_chain"]:
        w(f"{link['link']}. {link['says']}  ")
        w(f"   *Read from* {link['read_from']}. *Stands:* {link['stands']}. *Observed:* `{json.dumps(link['observed'], ensure_ascii=False)}`")
    w("")

    w("## Where the two rules differ: constructed cases\n")
    w(
        "No run on file is one of these. Each is the full run's observations with one edit, made by program, so that the rules can be "
        "seen side by side on the situations they were written for. They are not evidence that such a tree has existed.\n"
    )
    w("| case | equality | floor and counterfactual | outcome |")
    w("|---|---|---|---|")
    for c in record["constructed_cases"]:
        w(f"| `{c['id']}` | {c[EQUALITY]['reading']} | {c[FLOOR]['reading']} | {c['outcome']} |")
    w("")
    for c in record["constructed_cases"]:
        w(f"- `{c['id']}`: {c['what']}. Edit: {c['edit']}.")
    w("")

    w("## The options\n")
    for opt in record["options"]:
        w(f"### `{opt['option']}`\n")
        w(f"{opt['what']}\n")
        w("Needs:\n")
        for n in opt["needs"]:
            w(f"- {n}")
        w("\nCosts:\n")
        for c in opt["costs"]:
            w(f"- {c}")
        w(f"\nReversal: {opt['reversal']}.\n")
    w("`python3 scripts/waiver_rule_decision.py template <option>` prints the skeleton of the entry the owner writes.\n")

    w("## The next rehearsal, as steps\n")
    w("For the second option. Nothing here was run to write this page except the cheap gate of the causal chain.\n")
    for st in record["plan"]:
        w(f"{st['step']}. `{st['run']}`  ")
        w(f"   {st['why']}. Writes: {st['writes']}.")
    w("")
    w("What is done with the result, decided before the run:\n")
    w("| outcome | what it means | then |")
    w("|---|---|---|")
    for out in record["outcomes_decided_before_the_run"]:
        w(f"| {out['outcome']} | {out['means']} | {out['then']} |")
    w("")

    w("## Evidence files\n")
    w("| file | sha256 | git blob | origin |")
    w("|---|---|---|---|")
    for e in record["evidence_files"]:
        w(f"| `{e['path']}` | `{e['sha256']}` | `{e['git_blob']}` | {e['origin']} |")
    w("")
    w("## What this does not show\n")
    for line in record["what_this_does_not_show"]:
        w(f"- {line}")
    return "\n".join(o) + "\n"


def write(root: Path) -> None:
    record = build(root)
    (root / RECORD).write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    (root / RENDERING).write_text(render(record))


def check(root: Path) -> list[str]:
    try:
        record = build(root)
    except (PackageError, KeyError) as err:
        return [f"the package cannot be computed: {err!r}"]
    problems = []
    for rel, want in ((RECORD, json.dumps(record, indent=2, ensure_ascii=False) + "\n"), (RENDERING, render(record))):
        path = root / rel
        if not path.is_file() or path.read_text() != want:
            problems.append(f"{rel} is not what `make waiver-rule-decision` writes now")
    problems.extend(f"causal chain: link {link['link']} does not stand ({link['read_from']})" for link in record["causal_chain"] if link["stands"] != YES)
    return problems


# --- evidence writers: git history and scratch worktrees -------------------------------------------


def _git(root: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *argv], cwd=root, capture_output=True, text=True, check=False)


def _git_out(root: Path, *argv: str) -> str:
    done = _git(root, *argv)
    if done.returncode != 0:
        raise PackageError(f"git {' '.join(argv)}: {done.stderr.strip()}")
    return done.stdout


def has_commit(root: Path, commit: str) -> bool:
    return _git(root, "cat-file", "-e", f"{commit}^{{commit}}").returncode == 0


def harvest(root: Path, rev: str = "HEAD") -> dict[str, Any]:
    """Every rehearsal record that was committed as docs/HISTORY-WAIVER-FOLLOWUP.json on `rev`'s
    history and ran `make validate`, oldest first, one row per rehearsal."""
    rel = str(hwf.REPORT_JSON)
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for commit in reversed(_git_out(root, "log", "--format=%H", rev, "--", rel).split()):
        shown = _git(root, "show", f"{commit}:{rel}")
        if shown.returncode != 0:
            continue
        rehearsal = json.loads(shown.stdout).get("removal_rehearsal") or {}
        step = _validate_step(rehearsal)
        if not rehearsal.get("validate_ran") or step is None:
            continue
        key = (rehearsal["head_commit"], rehearsal["observed_at"])
        if key in rows:
            continue
        observed = step["observed"]
        rows[key] = {
            "rehearsed_commit": rehearsal["head_commit"],
            "observed_at": rehearsal["observed_at"],
            "first_committed_in": commit,
            "record_blob": _git_out(root, "rev-parse", f"{commit}:{rel}").strip(),
            "python": rehearsal.get("python"),
            "step_expectation": step["expect"],
            "step_ok": bool(step["ok"]),
            "named_test_files_then": len(observed["test_files_failed"]) if step["ok"] else None,
            "pytest": observed.get("pytest"),
            "targets_failed": observed["targets_failed"],
            "test_files_failed": observed["test_files_failed"],
            "tracked_files_written": observed.get("also_changed"),
        }
    out = list(rows.values())
    return {
        "what": (
            f"Every rehearsal record committed as {rel} that ran `make validate`, read from git history by `python3 scripts/waiver_rule_decision.py harvest`. "
            "One row per rehearsal. A record is committed only when it holds, so this is not a sample of rehearsals."
        ),
        "read_up_to_record_commit": out[-1]["first_committed_in"] if out else None,
        "records": out,
    }


def _chain_cheap_gates(text: str) -> list[str]:
    found = re.search(r"^CHEAP_GATES = \(([^)]*)\)", text, re.M)
    return re.findall(r'"([\w.-]+)"', found.group(1)) if found else []


def reproduce_cause(root: Path, scratch: Path, python: str = sys.executable) -> dict[str, Any]:
    """The causal chain's git half, observed: on the commit rehearsed and on the branch's commit
    after the block was regenerated, the merges since the run record and the one cheap gate,
    each in a scratch worktree that is removed. Runs nothing else."""
    for commit in (REHEARSED_COMMIT, SOURCE_COMMIT):
        if not has_commit(root, commit):
            raise PackageError(f"this clone does not hold {commit}; `git fetch origin {SOURCE_BRANCH}`")
    env = {**os.environ, "PATH": f"{Path(python).parent}{os.pathsep}{os.environ.get('PATH', '')}"}

    def observe(commit: str) -> dict[str, Any]:
        ci = json.loads(_git_out(root, "show", f"{commit}:docs/CI-RUNS.json"))
        of = ci["remote_heads"]["contained_in"]["head_sha"]
        merges = _git_out(root, "rev-list", "--merges", f"{of}..{commit}").split()
        tree = scratch / f"wt-{commit[:12]}"
        _git_out(root, "worktree", "add", "--detach", "-f", str(tree), commit)
        try:
            run = subprocess.run(["make", CAUSE_GATE], cwd=tree, capture_output=True, text=True, check=False, env=env)
        finally:
            _git_out(root, "worktree", "remove", "--force", str(tree))
        lines = [ln for ln in (run.stdout + run.stderr).splitlines() if ln.startswith("ci-runs-status:")]
        return {
            "commit": commit,
            "run_record_is_of": of,
            "merges_since_the_run_record": merges,
            "chain_cheap_gates": _chain_cheap_gates(_git_out(root, "show", f"{commit}:scripts/waiver_rehearsal_chain.py")),
            "gate": {"command": f"make {CAUSE_GATE}", "exit": run.returncode, "last_line": lines[-1] if lines else ""},
        }

    before, after = observe(REHEARSED_COMMIT), observe(SOURCE_COMMIT)
    after["ancestors_checked"] = [REHEARSED_COMMIT] if _git(root, "merge-base", "--is-ancestor", REHEARSED_COMMIT, SOURCE_COMMIT).returncode == 0 else []
    base = _git_out(root, "merge-base", REHEARSED_COMMIT, "HEAD").strip()
    return {
        "what": (
            f"`make {CAUSE_GATE}` on the commit the tenth wave rehearsed and on that branch's commit after the handoff block was regenerated, each as committed in a "
            "scratch worktree, with no removal applied; and the merge commits between each commit and the commit its run record is of. Written by "
            "`python3 scripts/waiver_rule_decision.py reproduce-cause`. Nothing else was run: no rehearsal and no `make validate`."
        ),
        "python": ".".join(str(n) for n in sys.version_info[:3]),
        "commits": {"rehearsed": before, "block_regenerated": after},
        "rule_base": base,
        "rule_files_at_base": {rel: _git_out(root, "rev-parse", f"{base}:{rel}").strip() for rel in RULE_FILES if _git(root, "cat-file", "-e", f"{base}:{rel}").returncode == 0},
        "rule_files_as_rehearsed": {rel: _git_out(root, "rev-parse", f"{REHEARSED_COMMIT}:{rel}").strip() for rel in RULE_FILES},
    }


# --- preflight: could a rehearsal started now be decided by anything but the removal? --------------

Runner = Callable[[Path, str], tuple[int, str]]
GO, NO_GO, NOT_ASKED = "GO", "NO-GO", "not asked"


def _shell(root: Path, command: str) -> tuple[int, str]:
    done = subprocess.run(["bash", "-c", command], cwd=root, capture_output=True, text=True, check=False)
    return done.returncode, done.stdout + done.stderr


def parse_validate_log(log: str) -> dict[str, list[str]]:
    """What failed in a `make -k validate` log, with the rehearsal's own expression for targets and
    one for test files that also takes pytest's ERROR lines."""
    files = sorted({m for m in re.findall(r"^(?:FAILED|ERROR) (tests/[\w./-]+\.py)", log, re.M)})
    return {"targets_failed": sorted(set(hwf._MAKE_FAILED.findall(log))), "test_files_failed": files}


def baseline_from_log(log: str, commit: str) -> dict[str, Any]:
    return {
        "schema": "vernier.waiver_rehearsal_baseline/1",
        "what": "what failed in `make -k validate` on the commit itself, before any removal; parsed from a kept log",
        "commit": commit,
        "log_sha256": _sha256(log.encode()),
        "log_lines": len(log.splitlines()),
        "pytest": hwf._PYTEST_SUMMARY.findall(log),
        **parse_validate_log(log),
    }


def baseline_problems(baseline: dict[str, Any], head: str, waiver_tests: tuple[str, ...]) -> tuple[list[str], list[str]]:
    """(what forbids a rehearsal, what is tolerated and why). A failure of the commit itself is
    forbidden unless it is one the removal is expected to leave anyway (the snapshots') or is in
    the waiver's own test files, which the narrow probe asks about on the tree the removal leaves."""
    if baseline.get("commit") != head:
        return [f"the baseline is of {str(baseline.get('commit'))[:12]}, not of HEAD {head[:12]}"], []
    if not baseline.get("pytest"):
        return ["the baseline's log holds no pytest summary: `make -k validate` did not reach or finish the suite"], []
    snapshots = {*hwf.SNAPSHOT_GATES, "test", *hwf.SNAPSHOT_TESTS}
    failed = [*baseline["targets_failed"], *baseline["test_files_failed"]]
    forbidden = [f"`{name}` fails on this commit before any removal; under either rule it would be read as a failure the removal left" for name in failed if name not in snapshots and name not in waiver_tests]
    tolerated = [f"`{name}`: the snapshots are already stale on this commit; the removal is expected to leave the same failure" for name in failed if name in snapshots]
    tolerated += [f"`{name}`: one of the waiver's own test files; `make waiver-chain-narrow` asks whether it passes on the tree the removal leaves" for name in failed if name in waiver_tests]
    return forbidden, tolerated


def preflight(  # noqa: C901, PLR0912, PLR0913 - one question per line
    root: Path,
    *,
    rule: str,
    keep_log: Path | None,
    baseline: dict[str, Any] | None = None,
    skip_gates: bool = False,
    runner: Runner = _shell,
    chain: Any = None,
) -> dict[str, Any]:
    """Ask every prerequisite. Offline; writes nothing. `chain` is scripts/waiver_rehearsal_chain
    (a parameter so a test can stand in for the checkout's records)."""
    if chain is None:
        import waiver_rehearsal_chain as chain  # noqa: PLC0415
    checks: list[dict[str, Any]] = []

    def ask(name: str, ok: bool | None, detail: str) -> None:
        checks.append({"check": name, "answer": NOT_ASKED if ok is None else ("ok" if ok else "FAILS"), "detail": detail})

    head = _git_out(root, "rev-parse", "HEAD").strip()
    dirty = _git_out(root, "status", "--porcelain", "--untracked-files=no").splitlines()
    ask("the work tree has no change to a tracked file", not dirty, ", ".join(line[3:] for line in dirty[:6]) or "clean: the rehearsal tests HEAD as committed")
    carried = checkout_rule()
    ask("the checkout carries the rule to be rehearsed", carried == rule, f"asked for `{rule}`; scripts/history_waiver_followup.py carries `{carried}`")
    if rule == FLOOR and carried != FLOOR:
        cause = _load(root, CAUSE)
        moved = [rel for rel, blob in cause["rule_files_at_base"].items() if not (root / rel).is_file() or git_blob_id((root / rel).read_bytes()) != blob]
        ask(
            "the rule's files here are still the base the unmerged rule was cut from (plan, step 2)",
            not moved,
            f"changed since {cause['rule_base'][:12]}: {', '.join(moved)}" if moved else f"byte-identical to {cause['rule_base'][:12]}: `git checkout {REHEARSED_COMMIT[:12]} -- <the four files>` loses nothing",
        )
    version = sys.version_info[:2]
    recorded = _load(root, FULL_RUN)["python"]
    ask("Python is the minor version the runs on file used", f"{version[0]}.{version[1]}" == recorded.rpartition(".")[0], f"this is {version[0]}.{version[1]}; the full run on file used {recorded}")
    ask("PYTHONPATH names src", "src" in os.environ.get("PYTHONPATH", "").split(os.pathsep), f"PYTHONPATH={os.environ.get('PYTHONPATH', '')!r}; the runs on file had `src`")
    if keep_log is None:
        ask("the validate log is kept in a file outside the tree", False, "no --keep-log: a run that does not hold cannot be explained without its log")
    else:
        resolved = keep_log.resolve()
        inside = resolved.is_relative_to(root.resolve()) and not resolved.is_relative_to((root / ".git").resolve()) and not resolved.is_relative_to((root / ".tmp").resolve())
        ask("the validate log is kept in a file outside the tree", not inside and resolved.parent.is_dir(), f"{keep_log}" + (" is inside the work tree" if inside else "" if resolved.parent.is_dir() else ": its directory does not exist"))
    running = chain.still_running(chain.journal_read(root))
    ask("no step of the chain is still running here", running is None, f"`{running['command']}` (pid {running['pid']})" if running else "none")

    merges = "not asked"
    try:
        of = json.loads((root / "docs/CI-RUNS.json").read_text())["remote_heads"]["contained_in"]["head_sha"]
        merges = str(len(_git_out(root, "rev-list", "--merges", f"{of}..HEAD").split()))
    except (PackageError, KeyError, OSError, ValueError) as err:
        merges = f"could not be asked ({err})"
    if skip_gates:
        ask("the cheap gates pass on this commit", None, f"--skip-gates. Merge commits since the run record's commit: {merges}")
    else:
        failing = [gate for gate in chain.CHEAP_GATES if runner(root, f"make {gate}")[0] != 0]
        ask(
            "the cheap gates pass on this commit",
            not failing,
            (f"{', '.join(f'`make {g}`' for g in failing)} fail(s): the rehearsal's `make validate` would fail on the same" if failing else f"{', '.join(chain.CHEAP_GATES)}")
            + f". Merge commits since the run record's commit: {merges}",
        )

    problems, unusable = chain.detect(root)
    order = chain.order(problems, unusable)
    step = chain.BY_KEY[chain.POST_DELETE]
    waiting = [dep for dep in step.after if problems.get(dep)]
    ask("every record the rehearsal comes after is of this checkout", not waiting, ", ".join(waiting) or ", ".join(step.after))
    blocked = order["blocked"].get(chain.POST_DELETE)
    ask("the rehearsal is not blocked by a record it needs", blocked is None, blocked or "the runbook record exists and holds no failed step")
    stale_stats = bool(problems.get("space-stats"))
    ask("space/public/data/stats.json is what `make space-stats` writes now", not stale_stats, "; ".join(problems.get("space-stats", [])) or "current")

    if baseline is None:
        ask("nothing but the snapshots' and the waiver's own files fails on this commit before the removal", None, "no --baseline: only the cheap gates were asked. Any other gate or test file that already fails here would be read as left by the removal")
    else:
        forbidden, tolerated = baseline_problems(baseline, head, tuple(chain.NARROW_TESTS))
        ask("nothing but the snapshots' and the waiver's own files fails on this commit before the removal", not forbidden, "; ".join(forbidden or tolerated) or "nothing failed")

    failed = [c for c in checks if c["answer"] == "FAILS"]
    unasked = [c for c in checks if c["answer"] == NOT_ASKED]
    return {
        "head_commit": head,
        "rule": rule,
        "checks": checks,
        "verdict": NO_GO if failed else GO,
        "tier": "complete: a baseline of this commit was read" if baseline is not None and not unasked else "partial: " + "; ".join(c["check"] + " was not asked" for c in unasked),
        "command": REHEARSAL_COMMAND.replace(LOG_PLACEHOLDER, str(keep_log)) if keep_log else REHEARSAL_COMMAND,
    }


def print_preflight(found: dict[str, Any]) -> None:
    print(f"waiver-rehearsal-preflight: HEAD {found['head_commit'][:12]}, rule `{found['rule']}`")
    for c in found["checks"]:
        print(f"  [{c['answer']:>9}] {c['check']}: {c['detail']}")
    print(f"waiver-rehearsal-preflight: {found['verdict']} ({found['tier']}).")
    if found["verdict"] == GO:
        print(f"  the rehearsal, one process, not to be stopped from outside: {found['command']}")
        print("  then: python3 scripts/waiver_rule_decision.py read-run docs/HISTORY-WAIVER-FOLLOWUP.json")


# --- reading a run, the plan, the template --------------------------------------------------------


def read_run(path: Path) -> dict[str, Any]:
    loaded = json.loads(path.read_text())
    rehearsal = loaded.get("removal_rehearsal") or loaded
    step = _validate_step(rehearsal)
    carried = hwf.carried_validation(rehearsal)
    source: dict[str, Any] | None = None
    if step is not None and not rehearsal.get("validate_ran") and carried:
        candidate = carried.get("source_rehearsal")
        if isinstance(candidate, dict) and candidate.get("validate_ran"):
            source = candidate
    if step is None or (not rehearsal.get("validate_ran") and source is None):
        raise PackageError(f"{path} holds no `make -k validate` step: not a full rehearsal")
    if rehearsal.get("validate_narrowed_to"):
        raise PackageError(f"{path} is a narrowed run: a probe, not a rehearsal")
    earlier_failed = [s["step"] for s in rehearsal["steps"] if s is not step and not s["ok"]]
    reading = read_case(_case_from_step(step))
    evidence_commit = source["head_commit"] if source else rehearsal["head_commit"]
    out = {"rehearsed_commit": evidence_commit, "steps_before_validate_not_as_expected": earlier_failed, "record_says": HOLDS if rehearsal.get("all_ok") else REFUSES, **reading, "outcome": outcome_of(reading)}
    if source:
        out["validation_carried_forward"] = {
            "source_head_commit": source["head_commit"],
            "source_observed_at": source["observed_at"],
            "mechanics_record_head_commit": rehearsal["head_commit"],
            "not_a_full_rehearsal_of_the_mechanics_record_head": True,
        }
    return out


def template(option: str) -> str:
    chosen = next((o for o in options() if o["option"] == option), None)
    if chosen is None:
        raise PackageError(f"no option `{option}`; one of: {', '.join(o['option'] for o in options())}")
    lines = [
        f"## D<next> — <the owner's sentence: the waiver rehearsal's rule is ...> (`{option}`) (<date> UTC)",
        "",
        f"**What is decided.** {chosen['what']}",
        "",
        f"**On what evidence.** `{RENDERING}` as committed at <commit>: <which rows of its tables the decision rests on, named>. <If a full rehearsal was run for this: its record's commit and what `read-run` printed.>",
        "",
        "**What was needed, and whether it was done.**",
        *[f"- {n}: <done at commit ... / not done, because ...>" for n in chosen["needs"]],
        "",
        "**What it costs, accepted.**",
        *[f"- {c}" for c in chosen["costs"]],
        "",
        "**Gates.** <none removed or made conditional / which, and why>",
        "",
        "**Frozen files.** None touched.",
        "",
        f"**Reversal.** {chosen['reversal']}.",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:  # noqa: C901, PLR0911, PLR0912
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("harvest")
    rc = sub.add_parser("reproduce-cause")
    rc.add_argument("--scratch", type=Path, default=None)
    pf = sub.add_parser("preflight")
    pf.add_argument("--rule", choices=(*RULES, BASELINE), required=True)
    pf.add_argument("--keep-log", type=Path, default=None)
    pf.add_argument("--baseline", type=Path, default=None)
    pf.add_argument("--skip-gates", action="store_true")
    pf.add_argument("--json", action="store_true")
    bl = sub.add_parser("baseline")
    bl.add_argument("--from-log", type=Path, required=True)
    bl.add_argument("--commit", required=True)
    bl.add_argument("--out", type=Path, required=True)
    rr = sub.add_parser("read-run")
    rr.add_argument("record", type=Path)
    sub.add_parser("plan")
    tp = sub.add_parser("template")
    tp.add_argument("option")
    args = ap.parse_args(argv)
    root = _REPO_ROOT
    try:
        if args.cmd == "harvest":
            (root / RECORD_HISTORY).write_text(json.dumps(harvest(root), indent=2, ensure_ascii=False) + "\n")
            print(f"waiver-rule-decision: wrote {RECORD_HISTORY}")
            return 0
        if args.cmd == "reproduce-cause":
            with tempfile.TemporaryDirectory(prefix="vernier-waiver-cause-", dir=args.scratch) as tmp:
                found = reproduce_cause(root, Path(tmp))
            (root / CAUSE).write_text(json.dumps(found, indent=2, ensure_ascii=False) + "\n")
            print(f"waiver-rule-decision: wrote {CAUSE}")
            return 0
        if args.cmd == "preflight":
            base = json.loads(args.baseline.read_text()) if args.baseline else None
            found = preflight(root, rule=args.rule, keep_log=args.keep_log, baseline=base, skip_gates=args.skip_gates)
            print(json.dumps(found, indent=2)) if args.json else print_preflight(found)
            return 0 if found["verdict"] == GO else 1
        if args.cmd == "baseline":
            out = args.out.resolve()
            if out.is_relative_to(root.resolve()) and not out.is_relative_to((root / ".git").resolve()) and not out.is_relative_to((root / ".tmp").resolve()):
                raise PackageError("--out is inside the work tree: a baseline is of one commit on one machine and is not committed")
            out.write_text(json.dumps(baseline_from_log(args.from_log.read_text(), args.commit), indent=2) + "\n")
            print(f"waiver-rule-decision: wrote {args.out}")
            return 0
        if args.cmd == "read-run":
            found = read_run(args.record)
            print(json.dumps(found, indent=2, ensure_ascii=False))
            print(f"waiver-rule-decision: {found['outcome']}. Nothing is adopted by this reading.")
            return 0
        if args.cmd == "plan":
            for st in plan(root):
                print(f"{st['step']}. {st['run']}\n     {st['why']}. Writes: {st['writes']}.")
            return 0
        if args.cmd == "template":
            print(template(args.option), end="")
            return 0
        if args.write:
            write(root)
            print(f"waiver-rule-decision: wrote {RECORD} and {RENDERING}. NOT DECIDED: neither rule is adopted.")
            return 0
        if args.check:
            problems = check(root)
            for p in problems:
                print(f"waiver-rule-decision: {p}", file=sys.stderr)
            if not problems:
                print("waiver-rule-decision: the package is what the script computes now, and the causal chain stands. NOT DECIDED: neither rule is adopted.")
            return 1 if problems else 0
    except PackageError as err:
        print(f"waiver-rule-decision: REFUSING: {err}", file=sys.stderr)
        return 2
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
