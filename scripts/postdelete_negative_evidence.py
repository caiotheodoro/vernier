"""The completed post-delete rehearsals that did not hold, preserved and read as negative evidence.

The wave-19 integration ran `scripts/history_waiver_followup.py rehearse-removal --validate` to
completion on commit `9ab0a654f9ec62493af2a41f70f9ff9ef8c6ccf0`. The first full wave-21 integration
rehearsal ran the same command to completion on commit `6469fa7840d6bdb78c087f94a07c99e7e6a60634`.
Both records ended negative, so neither became the committed `docs/HISTORY-WAIVER-FOLLOWUP.json`.
This module reads the exact harvested bytes under `docs/observations/waiver-rehearsal/` and writes a
small analysis artifact; it does not rerun a rehearsal and does not repair away either result.

    python3 scripts/postdelete_negative_evidence.py --write
    python3 scripts/postdelete_negative_evidence.py --check

The analysis separates three things the raw records themselves do not separate: the post-delete
mechanics that held, the snapshot casualties D211 expects, and the extra integration-composition
failures that made each rehearsal red. It also states the evidence's limits: neither rehearsed commit
is its wave's final integrated head, the detailed validation log bytes were not harvested with either
wrapper record, and a completed negative rehearsal is not the pending close-order retake. The
interrupted second wave-21 attempt is a different evidence kind and is not counted here as a positive
or negative completion.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parent))

import history_waiver_followup as hwf  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = Path("docs/observations/waiver-rehearsal")
RECORD_JSON = EVIDENCE_DIR / "w19-failed-HISTORY-WAIVER-FOLLOWUP.json"
RECORD_MD = EVIDENCE_DIR / "w19-failed-HISTORY-WAIVER-FOLLOWUP.md"
WRAPPER_LOG = EVIDENCE_DIR / "w19-postdelete-wrapper.log"
W21_RECORD_JSON = EVIDENCE_DIR / "w21-failed-HISTORY-WAIVER-FOLLOWUP.json"
W21_RECORD_MD = EVIDENCE_DIR / "w21-failed-HISTORY-WAIVER-FOLLOWUP.md"
OUT_JSON = Path("docs/POSTDELETE-NEGATIVE-EVIDENCE.json")
OUT_MD = Path("docs/POSTDELETE-NEGATIVE-EVIDENCE.md")
SCHEMA = "vernier.postdelete_negative_evidence/2"

WAVE19_INTEGRATED_HEAD = "7f300c3aa5ced6d8d917c6a1b2703bdc34909585"
LATER_COMMITS = (
    "f42603616360d00359ead159d8e3e296fb3b1960",
    "d33f0fccfd88c831d5392d050839c41a30341f9c",
    "7f300c3aa5ced6d8d917c6a1b2703bdc34909585",
)
WAVE21_INTEGRATED_HEAD = "57f460fb3a802855eb807810be62fdbbe6125ee1"
WAVE21_LATER_COMMITS = (
    "0a6ed7a755f889be9369bad4b2752862d93d1443",
    "21d6d4d36b665af50f6d052aa09b15de19e06efe",
    "46806f32d7a9d1c6236915648f47456060c31678",
    "ce0c860618fa5fa89d120a9b281bc60cc0b70854",
    "140593a0b6ec86bad1da37d39dca745453ccdb6c",
    "57f460fb3a802855eb807810be62fdbbe6125ee1",
)

# The item-level causes are analysis, not output of the rehearsal harness. Each basis names the
# authoritative wave-19 verifier finding or the later commit that bounds what this stale record can say.
TARGET_CAUSES = {
    "typecheck": {
        "classification": "unexpected strict-typecheck composition defect",
        "wave19_integrated_head": "still open",
        "basis": "verifier finding B1: strict mypy failed on the new close-integration-checklist test annotations",
    },
    "test": {
        "classification": "expected target, but with unexpected test-file failures inside it",
        "wave19_integrated_head": "the target is expected whenever the snapshot casualties exist; its extra files are classified below",
        "basis": "the D211 rule expects `test` because the snapshot files fail; equality of the target list fails only when another target also fails",
    },
    "check-hf-publish": {
        "classification": "expected post-delete snapshot casualty",
        "wave19_integrated_head": "expected before the close snapshots are retaken",
        "basis": "D211: the removal appends a decision entry, moving the Space statistics hashed by the publish plan",
    },
    "check-release-metadata": {
        "classification": "expected post-delete snapshot casualty",
        "wave19_integrated_head": "expected before the close snapshots are retaken",
        "basis": "D211: the removal appends a decision entry, moving the Space statistics hashed by release metadata",
    },
}
FILE_CAUSES = {
    "tests/test_check_release_metadata.py": {
        "classification": "expected post-delete snapshot casualty",
        "wave19_integrated_head": "expected before the close snapshots are retaken",
        "basis": "D211 required snapshot test file",
    },
    "tests/test_hf_publish.py": {
        "classification": "expected post-delete snapshot casualty",
        "wave19_integrated_head": "expected before the close snapshots are retaken",
        "basis": "D211 required snapshot test file",
    },
    "tests/test_snapshot_freshness.py": {
        "classification": "expected post-delete snapshot casualty",
        "wave19_integrated_head": "expected before the close snapshots are retaken",
        "basis": "D211 required snapshot test file",
    },
    "tests/test_ci_held_owner_packet.py": {
        "classification": "unexpected held-run evidence/archive composition defect",
        "wave19_integrated_head": "still open",
        "basis": "verifier finding B2: the held-run history rehearsal was stale and twelve wave-18 cited files were neither held nor declared not held",
    },
    "tests/test_integration_report_wording.py": {
        "classification": "unexpected stale time-bound wording expectation after the red ledger moved",
        "wave19_integrated_head": "superseded before the final wave-19 head; not evidence about that head without a retake",
        "basis": "commits f426036 and d33f0fc repaired the self-test and examples after the rehearsed commit; the verifier's focused final-head batch passed",
    },
    "tests/test_postdelete_execution_readiness.py": {
        "classification": "unexpected generated procedural-artifact currency defect",
        "wave19_integrated_head": "still open",
        "basis": "verifier finding B2: the execution-readiness package pinned older hashes of close-chain and waiver scripts",
    },
    "tests/test_validation_log_hosted_artifact.py": {
        "classification": "unexpected accreted hosted-artifact census expectation",
        "wave19_integrated_head": "superseded before the final wave-19 head; not evidence about that head without a retake",
        "basis": "commit d33f0fc repaired the census after the rehearsed commit; the verifier's focused final-head batch passed",
    },
    "tests/test_w17_red_run_ledgering_rehearsal.py": {
        "classification": "unexpected unreconciled close-order key composition defect",
        "wave19_integrated_head": "still open",
        "basis": "verifier finding B2: the wave-17 rehearsal indexed the old adversarial-audit phase key after the post-ledger retake was renamed",
    },
}

# Wave 21 has the same expected snapshot casualties but a different unexpected set. Its final-head
# column is deliberately bounded: the exact final head remained red for other reasons, while these
# classes were absent from the final hosted failure list or their static checker was independently
# reproduced as current there. That is supersession of this intermediate evidence, not a green claim.
W21_TARGET_CAUSES = {
    "test": {
        "classification": "expected target, but with unexpected test-file failures inside it",
        "wave21_integrated_head": "the target is expected whenever the snapshot casualties exist; its extra files are classified below",
        "basis": "the D211 rule expects `test` because the snapshot files fail; equality of the target list fails only when another target also fails",
    },
    "check-hf-publish": {
        "classification": "expected post-delete snapshot casualty",
        "wave21_integrated_head": "expected before the close snapshots are retaken",
        "basis": "D211: the removal appends a decision entry, moving the Space statistics hashed by the publish plan",
    },
    "check-release-metadata": {
        "classification": "expected post-delete snapshot casualty",
        "wave21_integrated_head": "expected before the close snapshots are retaken",
        "basis": "D211: the removal appends a decision entry, moving the Space statistics hashed by release metadata",
    },
}
W21_FILE_CAUSES = {
    "tests/test_check_release_metadata.py": {
        "classification": "expected post-delete snapshot casualty",
        "wave21_integrated_head": "expected before the close snapshots are retaken",
        "basis": "D211 required snapshot test file",
    },
    "tests/test_hf_publish.py": {
        "classification": "expected post-delete snapshot casualty",
        "wave21_integrated_head": "expected before the close snapshots are retaken",
        "basis": "D211 required snapshot test file",
    },
    "tests/test_snapshot_freshness.py": {
        "classification": "expected post-delete snapshot casualty",
        "wave21_integrated_head": "expected before the close snapshots are retaken",
        "basis": "D211 required snapshot test file",
    },
    "tests/test_close_verifier_adversarial_audit.py": {
        "classification": "unexpected generated adversarial-audit currency defect",
        "wave21_integrated_head": "superseded before the final wave-21 head; not evidence about that head without a retake",
        "basis": "the exact final-head verifier checks reproduced the adversarial audit as current after cascade repairs",
    },
    "tests/test_heldrun_rehearsal_execution_readiness.py": {
        "classification": "unexpected generated held-run readiness currency defect",
        "wave21_integrated_head": "superseded before the final wave-21 head; not evidence about that head without a retake",
        "basis": "this test file is absent from the exact final-head hosted failure list after the readiness evidence was retaken",
    },
    "tests/test_owner_publication_cascade.py": {
        "classification": "unexpected owner/publication cascade composition defect",
        "wave21_integrated_head": "superseded before the final wave-21 head; not evidence about that head without a retake",
        "basis": "the exact final-head verifier checks reproduced the owner/publication cascade as current",
    },
    "tests/test_validation_log_hosted_artifact.py": {
        "classification": "unexpected accreted hosted-artifact census expectation",
        "wave21_integrated_head": "superseded before the final wave-21 head; not evidence about that head without a retake",
        "basis": "this test file is absent from the exact final-head hosted failure list after the artifact wiring repair",
    },
    "tests/test_w20_integration_audit.py": {
        "classification": "unexpected generated wave-20 audit currency defect",
        "wave21_integrated_head": "superseded before the final wave-21 head; not evidence about that head without a retake",
        "basis": "the exact final-head verifier checks reproduced the wave-20 integration audit as current",
    },
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _file_fact(root: Path, rel: Path, origin: str) -> dict[str, Any]:
    path = root / rel
    return {
        "path": str(rel),
        "sha256": sha256_file(path),
        "bytes": len(path.read_bytes()),
        "origin": origin,
    }


def _validate_step(rehearsal: dict[str, Any]) -> dict[str, Any]:
    for step in rehearsal["steps"]:
        if step["step"] == hwf.VALIDATE_STEP:
            return cast(dict[str, Any], step)
    raise ValueError(f"the harvested record has no step {hwf.VALIDATE_STEP!r}")


def _classify(item: str, table: dict[str, dict[str, str]]) -> dict[str, str]:
    cause = table.get(item)
    if cause is None:
        head_keys = [key for key in ("wave19_integrated_head", "wave21_integrated_head") if any(key in row for row in table.values())]
        head_key = head_keys[0] if head_keys else "wave19_integrated_head"
        return {
            "item": item,
            "classification": "not classified by this artifact",
            head_key: "not classified",
            "basis": "no cause is asserted",
        }
    return {"item": item, **cause}


def _case_shape(root: Path, record_json: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    harvested = json.loads((root / record_json).read_text())
    rehearsal = harvested["removal_rehearsal"]
    validate = _validate_step(rehearsal)
    observed = validate["observed"]
    return harvested, rehearsal, validate, observed


def _shape_fields(rehearsal: dict[str, Any], validate: dict[str, Any], observed: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    expected_files = sorted(observed["expected_test_files"])
    actual_files = sorted(observed["test_files_failed"])
    expected_targets = sorted((*hwf.SNAPSHOT_GATES, "test"))
    actual_targets = sorted(observed["targets_failed"])
    steps_before = [s for s in rehearsal["steps"] if s is not validate]
    baseline_files = sorted(observed["baseline_test_files_failed"])
    unexpected_files = sorted(set(actual_files) - set(expected_files))
    missing_files = sorted(set(expected_files) - set(actual_files))
    unexpected_targets = sorted(set(actual_targets) - set(expected_targets))
    missing_targets = sorted(set(expected_targets) - set(actual_targets))
    mechanics = {
        "steps_before_validate": len(steps_before),
        "steps_before_validate_ok": sum(bool(s["ok"]) for s in steps_before),
        "all_steps_before_validate_ok": all(bool(s["ok"]) for s in steps_before),
        "failed_steps": [s["step"] for s in rehearsal["steps"] if not s["ok"]],
        "reading": "the removal mechanics, cascade, commit and expected snapshot-freshness probe were as expected; the red step is the full validation step",
    }
    shape = {
        "exit": observed["exit"],
        "pytest_summary": list(observed["pytest"]),
        "targets_expected_by_d211": expected_targets,
        "targets_failed": actual_targets,
        "unexpected_targets": unexpected_targets,
        "missing_expected_targets": missing_targets,
        "test_files_expected_by_the_record": expected_files,
        "test_files_failed": actual_files,
        "unexpected_test_files": unexpected_files,
        "missing_expected_test_files": missing_files,
        "baseline_test_files_failed": baseline_files,
        "conditional_hf_dry_run": {
            "failed_before_removal": "tests/test_hf_dry_run.py" in baseline_files,
            "failed_after_removal": "tests/test_hf_dry_run.py" in actual_files,
            "reading": "passed both sides of the removal in this run, exactly as D211's conditional rule requires when the baseline is clean",
        },
        "tracked_files_written": list(observed["also_changed"]),
        "validate_log_sha256_in_record": observed["log_sha256"],
    }
    return mechanics, shape


def _classifications(shape: dict[str, Any], target_causes: dict[str, dict[str, str]], file_causes: dict[str, dict[str, str]]) -> list[dict[str, str]]:
    classifications = [_classify(item, target_causes) for item in shape["targets_failed"]]
    classifications.extend(_classify(item, file_causes) for item in shape["test_files_failed"])
    return classifications


def _wave19_case(root: Path) -> dict[str, Any]:
    _harvested, rehearsal, validate, observed = _case_shape(root, RECORD_JSON)
    mechanics, shape = _shape_fields(rehearsal, validate, observed)
    wrapper = (root / WRAPPER_LOG).read_text()
    return {
        "wave": "wave-19",
        "evidence_files": [
            _file_fact(root, RECORD_JSON, "the integrator checkout's exact uncommitted docs/HISTORY-WAIVER-FOLLOWUP.json after the failed rehearsal"),
            _file_fact(root, RECORD_MD, "the integrator checkout's exact uncommitted rendered followup page after the failed rehearsal"),
            _file_fact(root, WRAPPER_LOG, "the exact outer wrapper output preserved as /tmp/w19-waiver-rehearse.log"),
        ],
        "negative_record": {
            "head_commit": rehearsal["head_commit"],
            "observed_at": rehearsal["observed_at"],
            "python": rehearsal["python"],
            "validate_ran": rehearsal["validate_ran"],
            "all_ok": rehearsal["all_ok"],
            "wrapper_says_does_not_hold": "DOES NOT HOLD" in wrapper,
            "worktree_clean_in_originating_checkout": rehearsal["worktree_clean"],
            "completion": "completed negative rehearsal",
            "scratch_decision_entries": list(next(s for s in rehearsal["steps"] if s["step"] == "docs/DECISIONS.md")["observed"]["appended"]),
            "scope": (
                f"a rehearsal of {rehearsal['head_commit']}, which is an ancestor of but not the final wave-19 integrated head "
                f"{WAVE19_INTEGRATED_HEAD}; it is not a measurement of that final head"
            ),
            "commits_between_rehearsal_and_wave19_integrated_head": list(LATER_COMMITS),
        },
        "mechanics": mechanics,
        "validation_shape": shape,
        "failure_classification": _classifications(shape, TARGET_CAUSES, FILE_CAUSES),
        "limits": [
            "the detailed validation log bytes were not harvested with the record; only its SHA-256 is in the record, so no line-level log verification is possible from the committed evidence",
            "the pytest summary in the record names no errors, but the preserved evidence cannot independently rule out ERROR lines because the full log is absent",
            "the originating integrator worktree was dirty; the rehearsal harness says the scratch tree is the committed HEAD, so this is a provenance limitation rather than evidence that dirty files entered the scratch tree",
            "two unexpected test files had targeted repairs in commits after the rehearsed commit, so this record overstates the final wave-19 head if read without its scope",
            "the record is negative evidence about the wave-19 composition at the rehearsed commit, not proof that the removal mechanics failed and not a final-head post-delete verdict",
        ],
    }


def _wave21_case(root: Path) -> dict[str, Any]:
    _harvested, rehearsal, validate, observed = _case_shape(root, W21_RECORD_JSON)
    mechanics, shape = _shape_fields(rehearsal, validate, observed)
    return {
        "wave": "wave-21-first-rehearsal",
        "evidence_files": [
            _file_fact(root, W21_RECORD_JSON, "the exact uncommitted docs/HISTORY-WAIVER-FOLLOWUP.json after the completed first wave-21 integration rehearsal that did not hold"),
            _file_fact(root, W21_RECORD_MD, "the exact rendered followup page after the completed first wave-21 integration rehearsal that did not hold"),
        ],
        "negative_record": {
            "head_commit": rehearsal["head_commit"],
            "observed_at": rehearsal["observed_at"],
            "python": rehearsal["python"],
            "validate_ran": rehearsal["validate_ran"],
            "all_ok": rehearsal["all_ok"],
            "worktree_clean_in_originating_checkout": rehearsal["worktree_clean"],
            "completion": "completed negative rehearsal",
            "scratch_decision_entries": list(next(s for s in rehearsal["steps"] if s["step"] == "docs/DECISIONS.md")["observed"]["appended"]),
            "wrapper_log": "The outer wrapper output was not harvested; completion is read from the record's validate_ran, all_ok and step outcomes, not inferred as a success",
            "scope": (
                f"a rehearsal of {rehearsal['head_commit']}, which is an ancestor of but not the final wave-21 integrated head "
                f"{WAVE21_INTEGRATED_HEAD}; it is not a measurement of that final head"
            ),
            "commits_between_rehearsal_and_wave21_integrated_head": list(WAVE21_LATER_COMMITS),
        },
        "mechanics": mechanics,
        "validation_shape": shape,
        "failure_classification": _classifications(shape, W21_TARGET_CAUSES, W21_FILE_CAUSES),
        "limits": [
            "the detailed validation log bytes were not harvested with the record; only its SHA-256 is in the record, so no line-level log verification is possible from the committed evidence",
            "the outer wrapper output was not harvested beside this record, so this artifact does not quote a wrapper verdict line; the negative completion is carried by the record itself",
            "the pytest summary in the record names no errors, but the preserved evidence cannot independently rule out ERROR lines because the full log is absent",
            "the unexpected failure classes had static or hosted repairs before the final wave-21 head, so this record overstates that head if read without its scope",
            "the record is negative evidence about the wave-21 composition at the rehearsed intermediate commit, not proof that the removal mechanics failed and not a final-head post-delete verdict",
        ],
    }


def build(root: Path) -> dict[str, Any]:
    w19 = _wave19_case(root)
    w21 = _wave21_case(root)
    return {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/postdelete_negative_evidence.py --write",
        "decides": "nothing. This artifact preserves and classifies negative evidence; it does not retake the rehearsal, adopt a rule, classify an interrupted attempt as completed, or claim a close",
        "evidence_files": [*w19["evidence_files"], *w21["evidence_files"]],
        "negative_record": w19["negative_record"],
        "mechanics": w19["mechanics"],
        "validation_shape": w19["validation_shape"],
        "failure_classification": w19["failure_classification"],
        "limits": w19["limits"],
        "wave21_negative": w21,
        "completed_negative_records": [
            {
                "wave": w19["wave"],
                "head_commit": w19["negative_record"]["head_commit"],
                "completion": w19["negative_record"]["completion"],
                "analysis_location": "the top-level wave-19 fields retained from schema 1",
            },
            {
                "wave": w21["wave"],
                "head_commit": w21["negative_record"]["head_commit"],
                "completion": w21["negative_record"]["completion"],
                "analysis_location": "wave21_negative",
            },
        ],
        "retake_boundary": {
            "evidence_kind": "completed negative evidence",
            "pending_retake_reading": "pending means the close order still owes a post-delete rehearsal of the final integration content; neither preserved negative record is that retake and neither excuses it",
            "negative_not_pending": "a completed negative record is evidence about the commit it rehearsed; it is not the live committed followup record and is never substituted for it",
            "interruption_distinction": "an interrupted attempt, including the second wave-21 attempt described by the wave-21 verifier, is neither positive nor negative completion evidence until separately harvested as interruption evidence",
            "scratch_entry_distinction": "a decision-entry number inside a preserved scratch rehearsal belongs to that discarded scratch clone; it never reserves or denotes an entry on the integration line, even when the same number is later used there",
            "composition_reading": "the wave-19 and first wave-21 records are composed side by side because both completed and both did not hold; their different scopes and missing evidence remain explicit",
        },
    }


def _rows(items: list[str]) -> str:
    return ", ".join(f"`{item}`" for item in items) or "none"


def _render_failure_table(record: dict[str, Any], wave: str, head_key: str) -> list[str]:
    lines = [
        f"## Classification of the {wave} failures",
        "",
        "The first table is direct evidence from the record; the cause column is analysis bounded by verifier findings and later commit evidence, not a claim made by the rehearsal harness itself.",
        "",
        f"| item | classification | at the final {wave} head | basis |",
        "|---|---|---|---|",
    ]
    for cause in record["failure_classification"]:
        lines.append(f"| `{cause['item']}` | {cause['classification']} | {cause[head_key]} | {cause['basis']} |")
    return lines


def _render_wave21(w21: dict[str, Any]) -> list[str]:
    neg = w21["negative_record"]
    mech = w21["mechanics"]
    shape = w21["validation_shape"]
    lines = [
        "## Scope of the first wave-21 rehearsal",
        "",
        f"The rehearsal ran at `{neg['observed_at']}` on committed head `{neg['head_commit']}` with Python `{neg['python']}`. `validate_ran` is `{str(neg['validate_ran']).lower()}` and `all_ok` is `{str(neg['all_ok']).lower()}`. {neg['wrapper_log']}.",
        "",
        neg["scope"] + ".",
        "",
        "Commits between the rehearsed commit and the wave-21 integrated head: " + ", ".join(f"`{c[:12]}`" for c in neg["commits_between_rehearsal_and_wave21_integrated_head"]) + ".",
        "",
        "## What held and what failed in the first wave-21 rehearsal",
        "",
        f"Steps before the full validation step: {mech['steps_before_validate_ok']} of {mech['steps_before_validate']} as expected. Failed steps: {_rows(mech['failed_steps'])}. {mech['reading']}.",
        "",
        f"The validation step exited `{shape['exit']}`; its pytest summary was `{'; '.join(shape['pytest_summary'])}`. Tracked files written during validation: {_rows(shape['tracked_files_written'])}.",
        "",
        "| comparison | expected | observed | unexpected | missing |",
        "|---|---|---|---|---|",
        f"| make targets | {_rows(shape['targets_expected_by_d211'])} | {_rows(shape['targets_failed'])} | {_rows(shape['unexpected_targets'])} | {_rows(shape['missing_expected_targets'])} |",
        f"| test files | {_rows(shape['test_files_expected_by_the_record'])} | {_rows(shape['test_files_failed'])} | {_rows(shape['unexpected_test_files'])} | {_rows(shape['missing_expected_test_files'])} |",
        "",
        f"`tests/test_hf_dry_run.py`: failed before removal `{str(shape['conditional_hf_dry_run']['failed_before_removal']).lower()}`, failed after removal `{str(shape['conditional_hf_dry_run']['failed_after_removal']).lower()}`. {shape['conditional_hf_dry_run']['reading']}.",
        "",
    ]
    lines.extend(_render_failure_table(w21, "wave-21", "wave21_integrated_head"))
    lines.extend(["", "### Limits of the wave-21 evidence", ""])
    lines.extend(f"- {limit}" for limit in w21["limits"])
    return lines


def render(record: dict[str, Any]) -> str:
    neg = record["negative_record"]
    mech = record["mechanics"]
    shape = record["validation_shape"]
    lines = [
        "# Post-delete negative evidence: the completed rehearsals that did not hold",
        "",
        f"<!-- Rendered by scripts/postdelete_negative_evidence.py from {OUT_JSON}. Do not edit: tests/test_postdelete_negative_evidence.py fails if this file is not that rendering. -->",
        "",
        "**This page carries negative results forward. It does not retake a rehearsal, weaken the rehearsal rule, treat an interrupted attempt as completed, or claim that the final wave-19 head was rehearsed.**",
        "",
        "## What exactly is preserved",
        "",
        "| file | sha256 | bytes | origin |",
        "|---|---|---:|---|",
    ]
    for evidence in record["evidence_files"]:
        lines.append(f"| `{evidence['path']}` | `{evidence['sha256']}` | {evidence['bytes']} | {evidence['origin']} |")
    lines.extend(
        [
            "",
            "## Scope of the wave-19 rehearsal",
            "",
            f"The rehearsal ran at `{neg['observed_at']}` on committed head `{neg['head_commit']}` with Python `{neg['python']}`. `validate_ran` is `{str(neg['validate_ran']).lower()}` and `all_ok` is `{str(neg['all_ok']).lower()}`; the wrapper says `DOES NOT HOLD`: `{str(neg['wrapper_says_does_not_hold']).lower()}`.",
            "",
            neg["scope"] + ".",
            "",
            "Commits between the rehearsed commit and the wave-19 integrated head: " + ", ".join(f"`{c[:12]}`" for c in neg["commits_between_rehearsal_and_wave19_integrated_head"]) + ".",
            "",
            "## What held and what failed in the wave-19 rehearsal",
            "",
            f"Steps before the full validation step: {mech['steps_before_validate_ok']} of {mech['steps_before_validate']} as expected. Failed steps: {_rows(mech['failed_steps'])}. {mech['reading']}.",
            "",
            f"The validation step exited `{shape['exit']}`; its pytest summary was `{'; '.join(shape['pytest_summary'])}`. No tracked file was written: `{str(not shape['tracked_files_written']).lower()}`.",
            "",
            "| comparison | expected | observed | unexpected | missing |",
            "|---|---|---|---|---|",
            f"| make targets | {_rows(shape['targets_expected_by_d211'])} | {_rows(shape['targets_failed'])} | {_rows(shape['unexpected_targets'])} | {_rows(shape['missing_expected_targets'])} |",
            f"| test files | {_rows(shape['test_files_expected_by_the_record'])} | {_rows(shape['test_files_failed'])} | {_rows(shape['unexpected_test_files'])} | {_rows(shape['missing_expected_test_files'])} |",
            "",
            f"`tests/test_hf_dry_run.py`: failed before removal `{str(shape['conditional_hf_dry_run']['failed_before_removal']).lower()}`, failed after removal `{str(shape['conditional_hf_dry_run']['failed_after_removal']).lower()}`. {shape['conditional_hf_dry_run']['reading']}.",
            "",
        ]
    )
    w19_record = {
        "failure_classification": record["failure_classification"],
    }
    lines.extend(_render_failure_table(w19_record, "wave-19", "wave19_integrated_head"))
    lines.extend(["", "### Limits of the wave-19 evidence", ""])
    lines.extend(f"- {limit}" for limit in record["limits"])
    lines.append("")
    lines.extend(_render_wave21(record["wave21_negative"]))
    boundary = record["retake_boundary"]
    lines.extend(
        [
            "",
            "## Pending-retake boundary",
            "",
            f"- Evidence kind: {boundary['evidence_kind']}.",
            f"- {boundary['pending_retake_reading']}.",
            f"- {boundary['negative_not_pending']}.",
            f"- {boundary['interruption_distinction']}.",
            f"- {boundary['scratch_entry_distinction']}.",
            f"- {boundary['composition_reading']}.",
            "",
        ]
    )
    return "\n".join(lines)


def write(root: Path) -> None:
    record = build(root)
    (root / OUT_JSON).write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    (root / OUT_MD).write_text(render(record))


def check(root: Path) -> list[str]:
    try:
        record = build(root)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return [f"the negative evidence cannot be read: {exc!r}"]
    problems = []
    if (root / OUT_JSON).read_text() != json.dumps(record, indent=2, ensure_ascii=False) + "\n":
        problems.append(f"{OUT_JSON} is not what `scripts/postdelete_negative_evidence.py --write` writes now")
    if (root / OUT_MD).read_text() != render(record):
        problems.append(f"{OUT_MD} is not what `scripts/postdelete_negative_evidence.py --write` writes now")
    neg = record["negative_record"]
    if not neg["validate_ran"] or neg["all_ok"] or not neg["wrapper_says_does_not_hold"]:
        problems.append("the harvested wave-19 evidence is not the completed DOES-NOT-HOLD rehearsal this artifact exists to preserve")
    if record["mechanics"]["failed_steps"] != [hwf.VALIDATE_STEP]:
        problems.append("the wave-19 only failed step is not the full validation step")
    if not record["validation_shape"]["unexpected_test_files"] or not record["validation_shape"]["unexpected_targets"]:
        problems.append("the wave-19 record has no unexpected failure to classify")
    w21 = record["wave21_negative"]
    w21_neg = w21["negative_record"]
    if not w21_neg["validate_ran"] or w21_neg["all_ok"] or w21_neg["completion"] != "completed negative rehearsal":
        problems.append("the harvested wave-21 evidence is not a completed negative rehearsal")
    if w21["mechanics"]["failed_steps"] != [hwf.VALIDATE_STEP]:
        problems.append("the wave-21 only failed step is not the full validation step")
    if not w21["validation_shape"]["unexpected_test_files"]:
        problems.append("the wave-21 record has no unexpected test-file failure to classify")
    if w21["validation_shape"]["tracked_files_written"] != ["docs/POSTDELETE-EXECUTION-READINESS.json"]:
        problems.append("the wave-21 tracked write during validation is not the readiness JSON the record observed")
    boundary = record["retake_boundary"]
    if "neither preserved negative record is that retake" not in boundary["pending_retake_reading"]:
        problems.append("the pending-retake boundary no longer says the negative evidence is not the owed retake")
    if "neither positive nor negative completion evidence" not in boundary["interruption_distinction"]:
        problems.append("the interruption boundary no longer refuses to count an interrupted attempt as a completed result")
    if [r["wave"] for r in record["completed_negative_records"]] != ["wave-19", "wave-21-first-rehearsal"]:
        problems.append("the completed-negative table does not carry wave 19 and the first wave-21 rehearsal side by side")
    for evidence in record["evidence_files"]:
        path = root / evidence["path"]
        if not path.is_file():
            problems.append(f"evidence file is missing: {evidence['path']}")
            continue
        if sha256_file(path) != evidence["sha256"] or len(path.read_bytes()) != evidence["bytes"]:
            problems.append(f"evidence file is not the bytes pinned in the analysis: {evidence['path']}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write:
        write(root)
        print(f"postdelete-negative-evidence: wrote {OUT_JSON} and {OUT_MD}")
        return 0
    problems = check(root)
    for problem in problems:
        print(f"postdelete-negative-evidence: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("postdelete-negative-evidence: harvested negative evidence current; DOES NOT HOLD is visible; wave-21 is pinned beside it; no interrupted attempt, retake or close is claimed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
