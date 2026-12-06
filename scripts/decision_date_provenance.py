"""Machine provenance for correcting wrong decision-entry heading dates.

Wave 20 carried two calendar-date provenance defects: the integrated headings for D272 and
D278 named 2026-12-08 and 2026-12-07 although both the worker-head commits and the merge
commits were made on 2026-12-06 UTC. The correction does not rewrite either entry's content
or erase the defect: this script reads the pre-correction decision file from the exact
pre-correction integration commit, reads the corrected headings in the work tree, and derives
the worker/merge evidence from git. The committed JSON is therefore a correction artifact,
not a hand-written assertion that the dates are wrong.

The control is deliberately narrow to the two verifier-named entries. It is not a general
decision-log linter and it does not make the committer timestamp of a merge proof of when an
author wrote every sentence. It uses the worker-head and merge commit dates as exact
provenance that the future headings could not be correct for the integrated entries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import integration_composition_report as icr  # noqa: E402

WAVE20_BASE = "7f300c3aa5ced6d8d917c6a1b2703bdc34909585"
WAVE20_PRE_CORRECTION_HEAD = "8104946be5b91b0400ca157ff956a7d3e8ae935b"
WAVE20_INTEGRATION_ENTRY = "D282"
CORRECTED_ENTRIES = ("D272", "D278")
ARTIFACT = Path("docs/observations/integration-report-finalization/w20-decision-date-correction.json")
SCHEMA = "vernier.decision_date_provenance_correction.v1"


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def _commit_time(root: Path, commit: str) -> str:
    return _git(root, "show", "-s", "--format=%cI", commit).strip()


def _utc_day(iso_timestamp: str) -> str:
    return datetime.fromisoformat(iso_timestamp.replace("Z", "+00:00")).astimezone(timezone.utc).date().isoformat()


def heading_dates(decisions_text: str) -> dict[str, str]:
    """UTC date strings in final decision headings; no prose interpretation."""
    found: dict[str, str] = {}
    for match in re.finditer(r"(?m)^## (D\d+) — [^\n]*\((\d{4}-\d{2}-\d{2}) UTC\)$", decisions_text):
        found[match.group(1)] = match.group(2)
    return found


def correction_rows(root: Path) -> list[dict[str, Any]]:
    pre_text = _git(root, "show", f"{WAVE20_PRE_CORRECTION_HEAD}:docs/DECISIONS.md")
    current_text = (root / "docs/DECISIONS.md").read_text(encoding="utf-8")
    pre_dates = heading_dates(pre_text)
    current_dates = heading_dates(current_text)
    composition = icr.build_composition(root, WAVE20_BASE, WAVE20_PRE_CORRECTION_HEAD, 20, WAVE20_INTEGRATION_ENTRY)
    by_entry = {lane.decision_entry: lane for lane in composition.lanes if lane.decision_entry is not None}
    rows: list[dict[str, Any]] = []
    for entry in CORRECTED_ENTRIES:
        lane = by_entry.get(entry)
        if lane is None:
            raise ValueError(f"{entry} is not mapped to a wave-20 worker merge")
        if len(lane.merge_commit) != 40:
            raise ValueError(f"{entry} has malformed merge provenance")
        merge = next(
            merge
            for merge in icr.merge_lane_commits(root, WAVE20_BASE, WAVE20_PRE_CORRECTION_HEAD, 20)
            if merge.commit == lane.merge_commit
        )
        if len(merge.parents) < 2:
            raise ValueError(f"{entry} merge {lane.merge_commit} is not a merge commit")
        worker_head = merge.parents[1]
        worker_time = _commit_time(root, worker_head)
        merge_time = _commit_time(root, lane.merge_commit)
        worker_day = _utc_day(worker_time)
        merge_day = _utc_day(merge_time)
        rows.append(
            {
                "entry": entry,
                "branch": lane.branch,
                "merge_commit": lane.merge_commit,
                "merge_committed_at": merge_time,
                "worker_head": worker_head,
                "worker_head_committed_at": worker_time,
                "incorrect_heading_date": pre_dates.get(entry),
                "corrected_heading_date": current_dates.get(entry),
                "evidence_utc_date": worker_day if worker_day == merge_day else None,
            }
        )
    return rows


def artifact_object(root: Path) -> dict[str, Any]:
    pre_text = _git(root, "show", f"{WAVE20_PRE_CORRECTION_HEAD}:docs/DECISIONS.md")
    return {
        "schema": SCHEMA,
        "wave": 20,
        "base": WAVE20_BASE,
        "pre_correction_head": WAVE20_PRE_CORRECTION_HEAD,
        "pre_correction_decisions_sha256": hashlib.sha256(pre_text.encode("utf-8")).hexdigest(),
        "meaning": (
            "The pre-correction heading date is preserved as evidence. The corrected heading is the shared UTC calendar date "
            "of the worker-head and integration-merge committer timestamps; no entry content or scientific result is rewritten."
        ),
        "corrections": correction_rows(root),
    }


def artifact_problems(artifact: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if artifact.get("schema") != SCHEMA:
        problems.append(f"schema is {artifact.get('schema')!r}, not {SCHEMA!r}")
    rows = artifact.get("corrections")
    if not isinstance(rows, list) or [row.get("entry") for row in rows if isinstance(row, dict)] != list(CORRECTED_ENTRIES):
        problems.append(f"corrections does not carry exactly {', '.join(CORRECTED_ENTRIES)} in order")
        return problems
    for row in rows:
        if not isinstance(row, dict):
            problems.append("a correction row is not an object")
            continue
        entry = row.get("entry", "<unknown>")
        for key in ("branch", "merge_commit", "worker_head", "incorrect_heading_date", "corrected_heading_date", "evidence_utc_date"):
            if not isinstance(row.get(key), str) or not row.get(key):
                problems.append(f"{entry} lacks {key} as a non-empty string")
        if row.get("incorrect_heading_date") == row.get("corrected_heading_date"):
            problems.append(f"{entry} does not record a correction")
        if row.get("corrected_heading_date") != row.get("evidence_utc_date"):
            problems.append(f"{entry} corrected heading is not the commit-evidence UTC date")
        if isinstance(row.get("incorrect_heading_date"), str) and isinstance(row.get("evidence_utc_date"), str):
            if row["incorrect_heading_date"] <= row["evidence_utc_date"]:
                problems.append(f"{entry} incorrect heading is not after the commit-evidence UTC date")
    return problems


def write_artifact(root: Path) -> Path:
    artifact = artifact_object(root)
    problems = artifact_problems(artifact)
    if problems:
        raise ValueError("refusing to write decision-date artifact: " + "; ".join(problems))
    path = root / ARTIFACT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(artifact, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def check_artifact(root: Path) -> list[str]:
    path = root / ARTIFACT
    if not path.exists():
        return [f"{ARTIFACT} is missing"]
    try:
        actual = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"{ARTIFACT} is not JSON: {exc}"]
    problems = artifact_problems(actual)
    try:
        expected = artifact_object(root)
    except (RuntimeError, ValueError) as exc:
        return problems + [f"cannot regenerate artifact: {exc}"]
    if actual != expected:
        problems.append(f"{ARTIFACT} is not the current machine-generated correction artifact")
    return sorted(set(problems))


def self_test(root: Path) -> list[str]:
    failures = check_artifact(root)
    artifact = artifact_object(root)
    mutated = json.loads(json.dumps(artifact))
    mutated["corrections"][0]["corrected_heading_date"] = mutated["corrections"][0]["incorrect_heading_date"]
    if not artifact_problems(mutated):
        failures.append("a no-op date correction is not refused")
    mutated = json.loads(json.dumps(artifact))
    mutated["corrections"][0]["corrected_heading_date"] = "2026-12-07"
    if not artifact_problems(mutated):
        failures.append("a corrected date that differs from commit evidence is not refused")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--write-artifact", action="store_true")
    parser.add_argument("--check-artifact", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if not (args.write_artifact or args.check_artifact or args.self_test):
        parser.error("one action is required")
    try:
        if args.write_artifact:
            print(write_artifact(args.root))
        status = 0
        if args.check_artifact or args.self_test:
            failures = check_artifact(args.root) if args.check_artifact else self_test(args.root)
            if failures:
                for failure in failures:
                    print(f"decision-date-provenance: REFUSING: {failure}")
                status = 1
            else:
                print("decision-date-provenance: correction artifact is machine-current and commit-evidence exact")
        return status
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"decision-date-provenance: REFUSING: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
