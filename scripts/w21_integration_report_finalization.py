"""Machine-final wave-21 integration evidence report, bounded by exact evidence.

The outside wave-21 integration report was an honest preservation checkpoint: its unfinished
sentences were true when written. The wave-21 verifier later established two exact completed
hosted failures and, more importantly, that part of the final red set was a deterministic
cascade/fixture composition defect rather than mere snapshot or rehearsal currency. This module
does not edit either outside report. It preserves their bytes as pinned inputs, reads two
machine-readable completed-run observations, and renders a replacement evidence report whose
hosted-run wording and failure taxonomy are evidence-backed.

"Machine-final" is narrow: the transitional report sentences are superseded. It is not a green
validation claim, a close claim, a ledger completion claim, or an owner, waiver, held-run,
publication, tag, deposit, pull-request or arXiv decision.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import integration_report_wording as wording  # noqa: E402

OBS_DIR = Path("docs/observations/integration-report-finalization")
DRAFT_SOURCE = OBS_DIR / "w21-draft-source.md"
VERIFIER_INPUT = OBS_DIR / "w21-verifier-input.md"
FINAL_REPORT = OBS_DIR / "w21-final.md"
DRAFT_SOURCE_SHA256 = "59f8ab186397c933d0eede026c245a63244788ec3722969b9eb839d83bb50df2"
VERIFIER_INPUT_SHA256 = "0dcd6c50b487d2ca52f7460af1dee370f2947f8486cee3dad8896ed491ad3e8f"

WAVE21_BASE = "8104946be5b91b0400ca157ff956a7d3e8ae935b"
WAVE21_HEAD = "57f460fb3a802855eb807810be62fdbbe6125ee1"
INTEGRATION_BRANCH = "hillclimb/w21-integrated-vernier"

EXPECTED_OBSERVATIONS = {
    "first_preservation_head": {
        "file": "run-47710021766.json",
        "run_id": 47710021766,
        "attempt": 1,
        "head_sha": "6469fa7840d6bdb78c087f94a07c99e7e6a60634",
        "status": "completed",
        "conclusion": "failure",
    },
    "final_preservation_head": {
        "file": "run-47716097675.json",
        "run_id": 47716097675,
        "attempt": 1,
        "head_sha": WAVE21_HEAD,
        "status": "completed",
        "conclusion": "failure",
    },
}

REQUIRED_VERIFIER_PHRASES = (
    "Blocking finding B2",
    "substantive cascade/fixture composition defect",
    "scripts/waiver_rule_decision.py` in the readiness dependency closure",
    "not merely rehearsal currency",
    "Update the integration report's failure taxonomy",
)


def _parse_timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _pinned_text(root: Path, rel: Path, expected_sha256: str) -> str:
    text = (root / rel).read_text(encoding="utf-8")
    actual = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if actual != expected_sha256:
        raise ValueError(f"{rel} digest is {actual}, not the pinned input {expected_sha256}")
    return text


def load_observations(root: Path) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for label, expected in EXPECTED_OBSERVATIONS.items():
        loaded: Any = json.loads((root / OBS_DIR / str(expected["file"])).read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(f"{expected['file']} is not a JSON object")
        records[label] = loaded
    return records


def observation_problems(records: dict[str, dict[str, Any]]) -> list[str]:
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


def input_problems(draft: str, verifier: str) -> list[str]:
    problems: list[str] = []
    for phrase in (
        "close-order validation is still in progress",
        "still-unrehearsed waiver/snapshot currency classes",
        "At final report write time it is still running",
    ):
        if phrase not in draft:
            problems.append(f"draft input lacks the transitional wording this finalization supersedes: {phrase}")
    for phrase in REQUIRED_VERIFIER_PHRASES:
        if phrase not in verifier:
            problems.append(f"verifier input lacks required evidence wording: {phrase}")
    return problems


def _section(text: str, heading_pattern: str) -> str:
    match = re.search(heading_pattern, text, flags=re.MULTILINE)
    if match is None:
        raise ValueError(f"input lacks section matching {heading_pattern!r}")
    rest = text[match.start() :]
    following = re.search(r"(?m)^## ", rest[len(match.group(0)) :])
    if following:
        end = len(match.group(0)) + following.start()
        return rest[:end].strip()
    return rest.strip()


def _quote(section: str) -> str:
    return "\n".join("> " + line if line else ">" for line in section.splitlines())


def render_final_report(root: Path) -> str:
    draft = _pinned_text(root, DRAFT_SOURCE, DRAFT_SOURCE_SHA256)
    verifier = _pinned_text(root, VERIFIER_INPUT, VERIFIER_INPUT_SHA256)
    input_failures = input_problems(draft, verifier)
    if input_failures:
        raise ValueError("pinned inputs do not permit wave-21 finalization: " + "; ".join(input_failures))
    records = load_observations(root)
    evidence_problems = observation_problems(records)
    if evidence_problems:
        raise ValueError("exact hosted-run evidence does not permit wave-21 finalization: " + "; ".join(evidence_problems))

    final_run_block = "\n".join(wording.hosted_run_block(records["final_preservation_head"]))
    first_run_block = "\n".join(wording.hosted_run_block(records["first_preservation_head"]))
    checkpoint_disposition = _section(draft, r"(?m)^## Checkpoint disposition\s*$")
    cascade_defect = _section(verifier, r"(?m)^## 7\. Blocking finding B2 — .+$")

    parts = [
        "# Wave-21 vernier integration report (machine-final evidence report; not a close)",
        "",
        f"Integration branch: `{INTEGRATION_BRANCH}`",
        f"Base: `hillclimb/w20-integrated-vernier` at `{WAVE21_BASE}`",
        f"Final preservation head: `{WAVE21_HEAD}`",
        "",
        "This report is machine-final only in the narrow sense that transitional hosted-run and rehearsal sentences in the preserved draft are superseded by exact completed-run records and the authoritative verifier input. It is not a validation-success verdict, a close report, a red-ledger completion report, an owner decision, a publication decision, or evidence that the operational close-order cascade has completed.",
        "",
        "## Exact hosted-run evidence",
        "",
        final_run_block,
        "",
        first_run_block,
        "",
        "Neither completed run is green. This finalization deliberately does not infer job-log test counts from the run objects; the verifier input below is the evidence for the failure taxonomy.",
        "",
        "## Corrections to the draft's failure taxonomy and rehearsal state",
        "",
        "1. The draft described the final failing files as confined to still-unrehearsed waiver/snapshot currency classes. The authoritative verifier evidence quoted below corrects that taxonomy: the cleanup fixture, part of the followup path, and the owner-test setup errors include a deterministic dependency-contract/fixture composition defect. That defect cannot be repaired merely by rerunning the close-order rehearsal or retaking dated snapshots.",
        "2. The draft's first-run paragraph conflated hosted-run failure classes with classes observed in the separate post-removal rehearsal. The hosted-run artifact and the rehearsal record are distinct evidence objects and must not be merged causally.",
        "3. The second full post-delete rehearsal is no longer an in-progress operation. It left no completion evidence, no keep-log, and no live process; it is interruption evidence only, neither positive nor negative completion.",
        "",
        "## Authoritative verifier evidence for the cascade/fixture defect",
        "",
        _quote(cascade_defect),
        "",
        "## Preserved checkpoint disposition",
        "",
        "The checkpoint disposition below is carried from the pinned draft input as composition history. It is not reclassified as close evidence.",
        "",
        checkpoint_disposition,
        "",
        "## Non-claims",
        "",
        "No red run is greenwashed. No full post-delete rehearsal completion is claimed. No runbook rehearsal, owner package retake, publication snapshot, owner dossier final currency, privacy absence, paper stamp, strict red-ledger continuation, close record, owner decision, waiver decision, held-run disposition, tag, deposit, upload, pull request or arXiv action is claimed here.",
        "",
        "## Source and mutation boundary",
        "",
        f"The immutable draft input is `{DRAFT_SOURCE}` with sha256 `{DRAFT_SOURCE_SHA256}`. The authoritative verifier input is `{VERIFIER_INPUT}` with sha256 `{VERIFIER_INPUT_SHA256}`. The outside reports are not edited. A change to either input, an exact hosted-run record, or this renderer makes `--check-final` fail until the finalization is regenerated and reviewed in a new commit.",
        "",
    ]
    rendered = "\n".join(parts)
    wording_issues = wording.wording_problems(rendered, wording.load_red_ledger(root))
    if wording_issues:
        raise ValueError("generated wave-21 final report fails the hosted-run wording control: " + "; ".join(wording_issues))
    return rendered


def write_final(root: Path) -> Path:
    path = root / FINAL_REPORT
    path.write_text(render_final_report(root), encoding="utf-8")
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
    mutated["final_preservation_head"]["status"] = "in_progress"
    mutated["final_preservation_head"]["conclusion"] = None
    if not observation_problems(mutated):
        failures.append("an unfinished exact-head record is not refused")
    mutated = json.loads(json.dumps(records))
    mutated["final_preservation_head"]["head_sha"] = "0" * 40
    if not observation_problems(mutated):
        failures.append("a final record for the wrong head is not refused")
    draft = _pinned_text(root, DRAFT_SOURCE, DRAFT_SOURCE_SHA256)
    verifier = _pinned_text(root, VERIFIER_INPUT, VERIFIER_INPUT_SHA256)
    if not input_problems(draft, verifier.replace("substantive cascade/fixture composition defect", "currency defect")):
        failures.append("verifier input without the cascade/fixture taxonomy evidence is not refused")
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
                    print(f"w21-integration-report-finalization: REFUSING: {failure}")
                status = 1
            else:
                print("w21-integration-report-finalization: machine-final report is current and exact-evidence backed")
        return status
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"w21-integration-report-finalization: REFUSING: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
