"""Finalize the wave-20 integration report only when exact evidence exists.

The wave-20 report outside this repository was an honest draft: it said the final hosted run
was still in progress because that was true when the sentence was written. Once the run
finished, the sentence became stale. This module does not edit or erase that outside report.
It preserves the draft bytes as an input, requires machine-readable exact observations of the
three hosted runs relevant to the draft's final state, and renders a machine-final replacement
report from those records plus the machine-derived merge composition.

"Final" is deliberately narrow. It means the report no longer depends on a then-current
unfinished-status sentence. It does **not** mean validation success, close readiness, owner
decision, publication, or that the operational cascade is repaired. If the exact observation
records are absent, malformed, for the wrong head, unfinished, or observed before their final
update, the renderer refuses rather than producing a report with transitional evidence.

The report is deterministic offline after the observation records and draft input are
committed. Network access is needed to create newer observation records, never to check the
committed artifact.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import decision_date_provenance as ddp  # noqa: E402
import integration_composition_report as icr  # noqa: E402
import integration_report_wording as wording  # noqa: E402

WAVE20_BASE = "7f300c3aa5ced6d8d917c6a1b2703bdc34909585"
WAVE20_HEAD = "8104946be5b91b0400ca157ff956a7d3e8ae935b"
WAVE20_INTEGRATION_ENTRY = "D282"
INTEGRATION_BRANCH = "hillclimb/w20-integrated-vernier"
OBS_DIR = Path("docs/observations/integration-report-finalization")
DRAFT_SOURCE = OBS_DIR / "w20-draft-source.md"
FINAL_REPORT = OBS_DIR / "w20-final.md"
DRAFT_SOURCE_SHA256 = "2629c4a5641ca43af2ac2f5e6c477b518462e9888ff4d4f5d5b8189186e20127"

EXPECTED_OBSERVATIONS = {
    "first_snapshot_head": {
        "file": "run-47684720018.json",
        "run_id": 47684720018,
        "attempt": 1,
        "head_sha": "a73c58f006ea5d3af311f031cfaced4a40e91b9b",
        "status": "completed",
        "conclusion": "failure",
    },
    "report_wording_worker_head": {
        "file": "run-47678871858.json",
        "run_id": 47678871858,
        "attempt": 1,
        "head_sha": "d162c1b2dcfba6b007a3752c2c84c87c7bf20bcd",
        "status": "completed",
        "conclusion": "failure",
    },
    "final_head": {
        "file": "run-47685294283.json",
        "run_id": 47685294283,
        "attempt": 1,
        "head_sha": WAVE20_HEAD,
        "status": "completed",
        "conclusion": "failure",
    },
}


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def _parse_timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def load_observations(root: Path) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for label, expected in EXPECTED_OBSERVATIONS.items():
        path = root / OBS_DIR / str(expected["file"])
        loaded: Any = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(f"{path} is not a JSON object")
        records[label] = loaded
    return records


def observation_problems(records: dict[str, dict[str, Any]]) -> list[str]:
    """Exact-evidence requirements for finalizing the draft; absence is a refusal."""
    problems: list[str] = []
    if set(records) != set(EXPECTED_OBSERVATIONS):
        problems.append(f"observation labels are {sorted(records)}, not {sorted(EXPECTED_OBSERVATIONS)}")
    for label, expected in EXPECTED_OBSERVATIONS.items():
        record = records.get(label)
        if record is None:
            continue
        for problem in wording.hosted_run_record_problems(record):
            problems.append(f"{label}: {problem}")
        for key in ("run_id", "attempt", "head_sha", "status", "conclusion"):
            if record.get(key) != expected[key]:
                problems.append(f"{label}: {key} is {record.get(key)!r}, not {expected[key]!r}")
        observed_at = record.get("observed_at")
        updated_at = record.get("updated_at")
        if isinstance(observed_at, str) and isinstance(updated_at, str):
            try:
                if _parse_timestamp(observed_at) < _parse_timestamp(updated_at):
                    problems.append(f"{label}: observed_at precedes the completed run object's updated_at")
            except ValueError:
                problems.append(f"{label}: observed_at or updated_at cannot be parsed")
        else:
            problems.append(f"{label}: updated_at is required for exact completed-run evidence")
    return sorted(set(problems))


def _section(text: str, title: str) -> str:
    match = re.search(rf"(?m)^## {re.escape(title)}\s*$", text)
    if match is None:
        raise ValueError(f"draft source lacks section {title!r}")
    rest = text[match.end() :]
    following = re.search(r"(?m)^## ", rest)
    return rest[: following.start()].strip() if following else rest.strip()


def _date_correction_lines(date_artifact: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for row in date_artifact["corrections"]:
        lines.append(
            "- `{entry}`: the pre-correction heading date was `{wrong}`; the worker head `{worker}` "
            "was committed at `{worker_time}` and the integration merge `{merge}` at `{merge_time}`. "
            "The corrected heading date is `{right}`. Only the heading calendar date is corrected; "
            "the entry body and the pre-correction commit remain evidence.".format(
                entry=row["entry"],
                wrong=row["incorrect_heading_date"],
                worker=row["worker_head"],
                worker_time=row["worker_head_committed_at"],
                merge=row["merge_commit"],
                merge_time=row["merge_committed_at"],
                right=row["corrected_heading_date"],
            )
        )
    return lines


def render_final_report(root: Path) -> str:
    source_path = root / DRAFT_SOURCE
    source = source_path.read_text(encoding="utf-8")
    source_digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    if source_digest != DRAFT_SOURCE_SHA256:
        raise ValueError(f"{DRAFT_SOURCE} digest is {source_digest}, not the pinned draft input {DRAFT_SOURCE_SHA256}")
    if "draft in progress" not in source or "was still `in_progress` when this report was written" not in source:
        raise ValueError(f"{DRAFT_SOURCE} is not the draft-with-transitional-final-run evidence this finalizer preserves")

    records = load_observations(root)
    evidence_problems = observation_problems(records)
    if evidence_problems:
        raise ValueError("exact hosted-run evidence does not permit finalization: " + "; ".join(evidence_problems))

    date_problems = ddp.check_artifact(root)
    if date_problems:
        raise ValueError("decision-date correction evidence does not permit finalization: " + "; ".join(date_problems))
    date_artifact: dict[str, Any] = json.loads((root / ddp.ARTIFACT).read_text(encoding="utf-8"))

    composition = icr.build_composition(root, WAVE20_BASE, WAVE20_HEAD, 20, WAVE20_INTEGRATION_ENTRY)
    composition_block = icr.render_composition_block(composition).strip()
    composition_issues = icr.composition_problems(composition_block, composition)
    if composition_issues:
        raise ValueError("the machine-generated composition block contradicts itself: " + "; ".join(composition_issues))

    scan_repair_commit = _git(root, "rev-parse", "613b7e4").strip()
    integration_authored = _section(source, "Integration-authored work so far")
    validation = _section(source, "Validation so far").replace(
        "They are being repaired in the prescribed order, not waived.",
        "At that intermediate point they were being repaired in the prescribed order, not waived.",
    )
    nonclaims = _section(source, "Non-claims")

    final_record = records["final_head"]
    final_run_block = "\n".join(wording.hosted_run_block(final_record))
    first_run_block = "\n".join(wording.hosted_run_block(records["first_snapshot_head"]))
    worker_run_block = "\n".join(wording.hosted_run_block(records["report_wording_worker_head"]))

    parts = [
        "# Wave-20 vernier integration report (machine-final evidence report; not a close)",
        "",
        f"Integration branch: `{INTEGRATION_BRANCH}`",
        f"Base: `hillclimb/w19-integrated-vernier` at `{WAVE20_BASE}`",
        f"Final evidence head: `{WAVE20_HEAD}`",
        "",
        "This report is machine-final only in the narrow sense that its hosted-run sentences are generated from exact completed-run observation records rather than transitional draft state. It is not a validation success verdict, a close report, an owner decision, a publication decision, or evidence that the operational cascade disclosed in the draft has been repaired.",
        "",
        "## Exact evidence that permits finalization",
        "",
        final_run_block,
        "",
        first_run_block,
        "",
        worker_run_block,
        "",
        "The exact final-head run is completed with conclusion `failure`. The executable green gate therefore does not admit it. This report deliberately does not infer which tests failed from the run object alone; job-log analysis belongs in the red-evidence and repair cascade, not in this finalization control.",
        "",
        composition_block,
        "",
        "## Worker decision-date provenance correction",
        "",
        "The pre-correction decision file is read from the exact pre-correction head named in the machine artifact; the correction is derived from worker-head and merge committer timestamps rather than typed back into the log silently.",
        "",
        *_date_correction_lines(date_artifact),
        "",
        "## Integration-authored work carried forward",
        "",
        "The following section is carried forward from the preserved draft because its claims are scoped to the commits and operations they name. The worker-run parenthetical is precise history: the same sentence states the later completed failure and exact timestamp.",
        "",
        integration_authored,
        "",
        "## Intermediate validation claims, explicitly not final-head evidence",
        "",
        f"The draft's validation list is retained only as evidence about intermediate states before waiver-removal retake commit `{scan_repair_commit}`. No bullet in it is evidence about `{WAVE20_HEAD}`; the exact final-head evidence above controls the final-state assessment.",
        "",
        validation,
        "",
        "## Transitional draft sections not carried forward",
        "",
        "The draft sections titled `Current incomplete operation`, `Interim update after push decision`, `Snapshot retake and push`, `Hosted red evidence and narrow freeze-gate repair`, and `Final state reached before this subagent exhausted its execution window` are not copied into this final body. They contain then-current statements about operations still running or conclusions not yet available. They are preserved unchanged in the draft source rather than rewritten.",
        "",
        "## Non-claims",
        "",
        nonclaims,
        "",
        "## Source and mutation boundary",
        "",
        f"The immutable draft input is `{DRAFT_SOURCE}` with sha256 `{source_digest}`. This generated report and the correction artifacts live inside the repository; the outside report is not edited by this control. A change to any exact hosted-run record, the draft input, the machine composition, or the date-correction artifact makes `--check-final` fail until the finalization is regenerated and reviewed in a new commit.",
        "",
    ]
    rendered = "\n".join(parts)
    ledger = wording.load_red_ledger(root)
    wording_issues = wording.wording_problems(rendered, ledger)
    if wording_issues:
        raise ValueError("generated final report fails the hosted-run wording control: " + "; ".join(wording_issues))
    return rendered


def write_final(root: Path) -> Path:
    rendered = render_final_report(root)
    path = root / FINAL_REPORT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rendered, encoding="utf-8")
    return path


def check_final(root: Path) -> list[str]:
    path = root / FINAL_REPORT
    if not path.exists():
        return [f"{FINAL_REPORT} is missing"]
    try:
        expected = render_final_report(root)
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        return [f"cannot regenerate final report: {exc}"]
    if path.read_text(encoding="utf-8") != expected:
        return [f"{FINAL_REPORT} is not the current machine-generated final report"]
    return []


def self_test(root: Path) -> list[str]:
    failures = check_final(root)
    records = load_observations(root)
    mutated = json.loads(json.dumps(records))
    mutated["final_head"]["status"] = "in_progress"
    mutated["final_head"]["conclusion"] = None
    if not observation_problems(mutated):
        failures.append("an unfinished exact-head record is not refused")
    mutated = json.loads(json.dumps(records))
    mutated["final_head"]["head_sha"] = "0" * 40
    if not observation_problems(mutated):
        failures.append("a final record for the wrong head is not refused")
    mutated = json.loads(json.dumps(records))
    mutated["final_head"]["observed_at"] = "2026-12-06T18:00:00Z"
    if not observation_problems(mutated):
        failures.append("an observation older than the final update is not refused")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--write-final", action="store_true")
    parser.add_argument("--check-final", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if not (args.write_final or args.check_final or args.self_test):
        parser.error("one action is required")
    try:
        if args.write_final:
            print(write_final(args.root))
        status = 0
        if args.check_final or args.self_test:
            failures = check_final(args.root) if args.check_final else self_test(args.root)
            if failures:
                for failure in failures:
                    print(f"integration-report-finalization: REFUSING: {failure}")
                status = 1
            else:
                print("integration-report-finalization: machine-final report is current and exact-evidence backed")
        return status
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"integration-report-finalization: REFUSING: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
