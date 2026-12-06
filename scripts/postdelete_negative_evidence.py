"""The wave-19 post-delete rehearsal that did not hold, preserved and read as negative evidence.

The wave-19 integration ran `scripts/history_waiver_followup.py rehearse-removal --validate` to
completion on commit `9ab0a654f9ec62493af2a41f70f9ff9ef8c6ccf0`. Because the record ended
`DOES NOT HOLD`, the harness's nonzero exit left it uncommitted in the integrator checkout. This
module reads the exact harvested bytes under `docs/observations/waiver-rehearsal/` and writes a
small analysis artifact; it does not rerun the rehearsal and does not repair away the result.

    python3 scripts/postdelete_negative_evidence.py --write
    python3 scripts/postdelete_negative_evidence.py --check

The analysis separates three things the raw record itself does not separate: the post-delete
mechanics that held, the snapshot casualties D211 expects, and the extra integration-composition
failures that made the rehearsal red. It also states the evidence's limits: the rehearsed commit
is not the final wave-19 integrated head, and the detailed validation log bytes were not harvested
with the wrapper record.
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
OUT_JSON = Path("docs/POSTDELETE-NEGATIVE-EVIDENCE.json")
OUT_MD = Path("docs/POSTDELETE-NEGATIVE-EVIDENCE.md")
SCHEMA = "vernier.postdelete_negative_evidence/1"

WAVE19_INTEGRATED_HEAD = "7f300c3aa5ced6d8d917c6a1b2703bdc34909585"
LATER_COMMITS = (
    "f42603616360d00359ead159d8e3e296fb3b1960",
    "d33f0fccfd88c831d5392d050839c41a30341f9c",
    "7f300c3aa5ced6d8d917c6a1b2703bdc34909585",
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
        return {
            "item": item,
            "classification": "not classified by this artifact",
            "wave19_integrated_head": "not classified",
            "basis": "no cause is asserted",
        }
    return {"item": item, **cause}


def build(root: Path) -> dict[str, Any]:
    harvested = json.loads((root / RECORD_JSON).read_text())
    rehearsal = harvested["removal_rehearsal"]
    validate = _validate_step(rehearsal)
    observed = validate["observed"]
    expected_files = sorted(observed["expected_test_files"])
    actual_files = sorted(observed["test_files_failed"])
    expected_targets = sorted((*hwf.SNAPSHOT_GATES, "test"))
    actual_targets = sorted(observed["targets_failed"])
    steps_before = [s for s in rehearsal["steps"] if s is not validate]
    baseline_files = sorted(observed["baseline_test_files_failed"])
    wrapper = (root / WRAPPER_LOG).read_text()
    unexpected_files = sorted(set(actual_files) - set(expected_files))
    missing_files = sorted(set(expected_files) - set(actual_files))
    unexpected_targets = sorted(set(actual_targets) - set(expected_targets))
    missing_targets = sorted(set(expected_targets) - set(actual_targets))
    classifications = [_classify(item, TARGET_CAUSES) for item in actual_targets]
    classifications.extend(_classify(item, FILE_CAUSES) for item in actual_files)
    return {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/postdelete_negative_evidence.py --write",
        "decides": "nothing. This artifact preserves and classifies negative evidence; it does not retake the rehearsal, adopt a rule, or claim a close",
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
            "scope": (
                f"a rehearsal of {rehearsal['head_commit']}, which is an ancestor of but not the final wave-19 integrated head "
                f"{WAVE19_INTEGRATED_HEAD}; it is not a measurement of that final head"
            ),
            "commits_between_rehearsal_and_wave19_integrated_head": list(LATER_COMMITS),
        },
        "mechanics": {
            "steps_before_validate": len(steps_before),
            "steps_before_validate_ok": sum(bool(s["ok"]) for s in steps_before),
            "all_steps_before_validate_ok": all(bool(s["ok"]) for s in steps_before),
            "failed_steps": [s["step"] for s in rehearsal["steps"] if not s["ok"]],
            "reading": "the removal mechanics, cascade, commit and expected snapshot-freshness probe were as expected; the red step is the full validation step",
        },
        "validation_shape": {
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
        },
        "failure_classification": classifications,
        "limits": [
            "the detailed validation log bytes were not harvested with the record; only its SHA-256 is in the record, so no line-level log verification is possible from the committed evidence",
            "the pytest summary in the record names no errors, but the preserved evidence cannot independently rule out ERROR lines because the full log is absent",
            "the originating integrator worktree was dirty; the rehearsal harness says the scratch tree is the committed HEAD, so this is a provenance limitation rather than evidence that dirty files entered the scratch tree",
            "two unexpected test files had targeted repairs in commits after the rehearsed commit, so this record overstates the final wave-19 head if read without its scope",
            "the record is negative evidence about the wave-19 composition at the rehearsed commit, not proof that the removal mechanics failed and not a final-head post-delete verdict",
        ],
    }


def _rows(items: list[str]) -> str:
    return ", ".join(f"`{item}`" for item in items) or "none"


def render(record: dict[str, Any]) -> str:
    neg = record["negative_record"]
    mech = record["mechanics"]
    shape = record["validation_shape"]
    lines = [
        "# Post-delete negative evidence: the completed wave-19 rehearsal that did not hold",
        "",
        f"<!-- Rendered by scripts/postdelete_negative_evidence.py from {OUT_JSON}. Do not edit: tests/test_postdelete_negative_evidence.py fails if this file is not that rendering. -->",
        "",
        "**This page carries a negative result forward. It does not retake the rehearsal, weaken the rehearsal rule, or claim that the final wave-19 head was rehearsed.**",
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
            "## Scope",
            "",
            f"The rehearsal ran at `{neg['observed_at']}` on committed head `{neg['head_commit']}` with Python `{neg['python']}`. `validate_ran` is `{str(neg['validate_ran']).lower()}` and `all_ok` is `{str(neg['all_ok']).lower()}`; the wrapper says `DOES NOT HOLD`: `{str(neg['wrapper_says_does_not_hold']).lower()}`.",
            "",
            neg["scope"] + ".",
            "",
            "Commits between the rehearsed commit and the wave-19 integrated head: " + ", ".join(f"`{c[:12]}`" for c in neg["commits_between_rehearsal_and_wave19_integrated_head"]) + ".",
            "",
            "## What held and what failed",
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
            "## Classification",
            "",
            "The first table is direct evidence from the record; the cause column is analysis bounded by the wave-19 verifier report and later commit evidence, not a claim made by the rehearsal harness itself.",
            "",
            "| item | classification | at the final wave-19 head | basis |",
            "|---|---|---|---|",
        ]
    )
    for cause in record["failure_classification"]:
        lines.append(f"| `{cause['item']}` | {cause['classification']} | {cause['wave19_integrated_head']} | {cause['basis']} |")
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {limit}" for limit in record["limits"])
    lines.append("")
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
        problems.append("the harvested evidence is not the completed DOES-NOT-HOLD rehearsal this artifact exists to preserve")
    if record["mechanics"]["failed_steps"] != [hwf.VALIDATE_STEP]:
        problems.append("the only failed step is not the full validation step")
    if not record["validation_shape"]["unexpected_test_files"] or not record["validation_shape"]["unexpected_targets"]:
        problems.append("the record has no unexpected failure to classify")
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
    print("postdelete-negative-evidence: harvested negative evidence current; DOES NOT HOLD is visible; no retake or close claimed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
