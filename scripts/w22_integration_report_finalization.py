"""Machine-final wave-22 strict-red-count correction, bounded by exact evidence.

The outside wave-22 integration report was written before its final reconciliation commit was
part of the strict-red recount. Its red/stale-state bullet therefore says 20 commits follow the
strict-ledger horizon, while the authoritative wave-22 verifier independently counted 21 at the
final head. This module does not edit either outside report. It preserves their bytes as pinned
inputs, requires an exact completed-run observation for the wave-22 head, recomputes the count
from the pinned horizon and final head with git, writes a machine-readable count artifact, and
renders a narrow correction report.

"Machine-final" is narrow: the 20-count sentence is superseded for the wave-22 final evidence
head. This is not a green validation claim, a repair of the wave-21 audit provenance defect, a
close claim, a red-ledger completion claim, or an owner, waiver, held-run, publication, tag,
deposit, pull-request or arXiv decision.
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

import integration_report_wording as wording  # noqa: E402

OBS_DIR = Path("docs/observations/integration-report-finalization")
DRAFT_SOURCE = OBS_DIR / "w22-draft-source.md"
VERIFIER_INPUT = OBS_DIR / "w22-verifier-input.md"
FINAL_REPORT = OBS_DIR / "w22-final.md"
COUNT_ARTIFACT = OBS_DIR / "w22-strict-red-count.json"
DRAFT_SOURCE_SHA256 = "dfe8deb1a35fe11464109a294f029aca33bdef639daf28f9462421f122ed9f41"
VERIFIER_INPUT_SHA256 = "0a8050b16b4b601a90fed7bd864f6f4c077eb6ff7492082054953b9e8c8f7428"

WAVE22_BASE = "57f460fb3a802855eb807810be62fdbbe6125ee1"
WAVE22_HEAD = "186e405d145f3f3b142ad2335094414f607b0d23"
INTEGRATION_BRANCH = "hillclimb/w22-integrated-vernier"
STRICT_LEDGER = Path("docs/CI-RED-HISTORY.json")
STRICT_HORIZON = "451b270679a963d6c0100c4b0c9f553d322c51a0"

EXPECTED_OBSERVATIONS = {
    "final_head": {
        "file": "run-47742503708.json",
        "run_id": 47742503708,
        "attempt": 1,
        "head_sha": WAVE22_HEAD,
        "status": "completed",
        "conclusion": "failure",
    },
}

REQUIRED_DRAFT_PHRASES = (
    "The strict ledger horizon is still the wave-21 observation at `451b270679a9`",
    "20 commits after it are more than run-record changes",
    "80 passed in 58.93 seconds",
)
REQUIRED_VERIFIER_PHRASES = (
    "The strict-red paragraph says 20 commits follow the ledger horizon",
    "strict checker and `git rev-list` both count **21**",
    "pre-final-commit count not retaken after the reconciliation commit",
    "79 passed, 1 failed",
    "clone-object-database dependent",
)


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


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
    for phrase in REQUIRED_DRAFT_PHRASES:
        if phrase not in draft:
            problems.append(f"draft input lacks required pre-correction wording: {phrase}")
    for phrase in REQUIRED_VERIFIER_PHRASES:
        if phrase not in verifier:
            problems.append(f"verifier input lacks required correction wording: {phrase}")
    return problems


def strict_ledger_horizon_observation(root: Path) -> dict[str, Any]:
    """The committed ledger row behind the pinned horizon, stable even after later appends."""
    loaded: Any = json.loads((root / STRICT_LEDGER).read_text(encoding="utf-8"))
    observations = loaded.get("observations") if isinstance(loaded, dict) else None
    if not isinstance(observations, list):
        raise ValueError(f"{STRICT_LEDGER} has no observations list")
    for row in reversed(observations):
        if isinstance(row, dict) and row.get("taken_at_commit") == STRICT_HORIZON:
            return row
    raise ValueError(f"{STRICT_HORIZON} is not a taken_at_commit observation in {STRICT_LEDGER}")


def strict_ledger_problems(root: Path) -> list[str]:
    """The pinned horizon must be real committed ledger evidence, not a typed commit-shaped string."""
    try:
        strict_ledger_horizon_observation(root)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return [str(exc)]
    return []


def compute_strict_red_count(root: Path) -> dict[str, Any]:
    """Recount the exact wave-22 final-head range; never transcribe the count."""
    horizon = _git(root, "rev-parse", STRICT_HORIZON).strip()
    head = _git(root, "rev-parse", WAVE22_HEAD).strip()
    if horizon != STRICT_HORIZON:
        raise RuntimeError(f"{STRICT_HORIZON} resolves to {horizon}")
    if head != WAVE22_HEAD:
        raise RuntimeError(f"{WAVE22_HEAD} resolves to {head}")
    ancestry = subprocess.run(
        ["git", "-C", str(root), "merge-base", "--is-ancestor", STRICT_HORIZON, WAVE22_HEAD],
        capture_output=True,
        text=True,
        check=False,
    )
    if ancestry.returncode != 0:
        raise RuntimeError(f"{STRICT_HORIZON} is not an ancestor of {WAVE22_HEAD}: {ancestry.stderr.strip()}")
    revision_range = f"{STRICT_HORIZON}..{WAVE22_HEAD}"
    commits = tuple(_git(root, "rev-list", "--reverse", revision_range).splitlines())
    merge_count_text = _git(root, "rev-list", "--count", "--merges", revision_range).strip()
    horizon_observation = strict_ledger_horizon_observation(root)
    horizon_observation_bytes = json.dumps(horizon_observation, sort_keys=True, separators=(",", ":")).encode("utf-8")
    evidence: dict[str, Any] = {
        "schema": "vernier.w22_strict_red_count.v1",
        "strict_ledger_horizon_commit": STRICT_HORIZON,
        "strict_ledger_horizon_evidence": {
            "observed_at": horizon_observation.get("observed_at"),
            "taken_at_commit": horizon_observation.get("taken_at_commit"),
            "observation_sha256": hashlib.sha256(horizon_observation_bytes).hexdigest(),
        },
        "wave22_final_head": WAVE22_HEAD,
        "revision_range": revision_range,
        "commit_count": len(commits),
        "merge_commit_count": int(merge_count_text),
        "commits_after_horizon": list(commits),
        "count_method": f"len(commits_after_horizon), where commits_after_horizon is git rev-list --reverse {revision_range}; merge count uses --merges on the same range",
        "meaning": "procedural strict-red recount at the pinned wave-22 final evidence head; not validation green, ledger completion, or a close claim",
    }
    problems = strict_count_problems(evidence)
    if problems:
        raise RuntimeError("internally inconsistent strict-red count evidence: " + "; ".join(problems))
    return evidence


def strict_count_problems(evidence: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    commits = evidence.get("commits_after_horizon")
    if evidence.get("schema") != "vernier.w22_strict_red_count.v1":
        problems.append(f"schema is {evidence.get('schema')!r}")
    if evidence.get("strict_ledger_horizon_commit") != STRICT_HORIZON:
        problems.append("the horizon is not the pinned strict-ledger observation commit")
    if evidence.get("wave22_final_head") != WAVE22_HEAD:
        problems.append("the recounted head is not the pinned wave-22 final evidence head")
    horizon_evidence = evidence.get("strict_ledger_horizon_evidence")
    if not isinstance(horizon_evidence, dict):
        problems.append("strict_ledger_horizon_evidence is not an object")
    else:
        if horizon_evidence.get("taken_at_commit") != STRICT_HORIZON:
            problems.append("strict_ledger_horizon_evidence does not name the pinned horizon")
        if not isinstance(horizon_evidence.get("observed_at"), str) or not str(horizon_evidence.get("observed_at")):
            problems.append("strict_ledger_horizon_evidence lacks a non-empty observed_at")
        digest = horizon_evidence.get("observation_sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            problems.append("strict_ledger_horizon_evidence lacks a sha256 digest")
    if not isinstance(commits, list) or not commits or not all(isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit) for commit in commits):
        problems.append("commits_after_horizon is not a non-empty list of full commit hashes")
        commits = []
    if isinstance(commits, list):
        if len(set(commits)) != len(commits):
            problems.append("the recount range contains duplicate commit hashes")
        if commits[-1] != WAVE22_HEAD:
            problems.append("the recount range does not end at the pinned wave-22 final head")
        if STRICT_HORIZON in commits:
            problems.append("the horizon commit is incorrectly inside the after-horizon range")
        if evidence.get("commit_count") != len(commits):
            problems.append(f"commit_count is {evidence.get('commit_count')!r}, not len(commits)={len(commits)}")
    if not isinstance(evidence.get("merge_commit_count"), int) or int(evidence.get("merge_commit_count", -1)) < 0:
        problems.append("merge_commit_count is not a non-negative integer")
    return sorted(set(problems))


def render_count_artifact(evidence: dict[str, Any]) -> str:
    return json.dumps(evidence, indent=2, sort_keys=True) + "\n"


def _line_containing(text: str, phrase: str) -> str:
    for line in text.splitlines():
        if phrase in line:
            return line.strip()
    raise ValueError(f"input lacks a line containing {phrase!r}")


def _quote(text: str) -> str:
    return "\n".join("> " + line if line else ">" for line in text.splitlines())


def render_final_report(root: Path) -> tuple[str, str]:
    draft = _pinned_text(root, DRAFT_SOURCE, DRAFT_SOURCE_SHA256)
    verifier = _pinned_text(root, VERIFIER_INPUT, VERIFIER_INPUT_SHA256)
    input_failures = input_problems(draft, verifier)
    if input_failures:
        raise ValueError("pinned inputs do not permit wave-22 finalization: " + "; ".join(input_failures))
    ledger_failures = strict_ledger_problems(root)
    if ledger_failures:
        raise ValueError("strict-ledger evidence does not permit wave-22 finalization: " + "; ".join(ledger_failures))
    records = load_observations(root)
    evidence_problems = observation_problems(records)
    if evidence_problems:
        raise ValueError("exact hosted-run evidence does not permit wave-22 finalization: " + "; ".join(evidence_problems))

    count_evidence = compute_strict_red_count(root)
    count_artifact = render_count_artifact(count_evidence)
    count_digest = hashlib.sha256(count_artifact.encode("utf-8")).hexdigest()
    final_run_block = "\n".join(wording.hosted_run_block(records["final_head"]))
    wrong_bullet = _line_containing(draft, "20 commits after it are more than run-record changes")
    verifier_count_correction = _line_containing(verifier, "The strict-red paragraph says 20 commits follow the ledger horizon")
    verifier_batch_correction = _line_containing(verifier, "The claimed 80-test focused batch did not pass here")
    count = count_evidence["commit_count"]
    merge_count = count_evidence["merge_commit_count"]

    corrected_bullet = (
        "- `python3 scripts/ci_red_history.py --check --strict` exits 1. The strict ledger horizon is still "
        "the wave-21 observation at `451b270679a9`; "
        f"{count} commits after it are more than run-record changes, and the run record does not yet name "
        f"`{INTEGRATION_BRANCH}`. This is expected close-order debt, not a reason to rewrite history."
    )

    parts = [
        "# Wave-22 vernier integration report (machine-final strict-red-count correction; not a close)",
        "",
        f"Integration branch: `{INTEGRATION_BRANCH}`",
        f"Base: `hillclimb/w21-integrated-vernier` at `{WAVE22_BASE}`",
        f"Final evidence head: `{WAVE22_HEAD}`",
        "",
        "This report is machine-final only in the narrow sense that the draft's strict-red count sentence is superseded by a machine recount at the pinned final evidence head. It is not a validation-success verdict, a close report, a red-ledger completion report, a repair of the wave-21 audit provenance defect, an owner decision, or a publication decision.",
        "",
        "## Exact hosted-run evidence",
        "",
        final_run_block,
        "",
        "The exact wave-22 final-head run is completed with conclusion `failure`. The executable green gate therefore does not admit it. This correction does not infer job-log test counts from the run object.",
        "",
        "## Strict-red count correction",
        "",
        "The preserved draft contains the pre-final-commit count:",
        "",
        _quote(wrong_bullet),
        "",
        "The authoritative verifier input corrects it:",
        "",
        _quote(verifier_count_correction),
        "",
        (
            f"This control independently recomputed the range `{STRICT_HORIZON}..{WAVE22_HEAD}` with git. "
            f"The machine-readable artifact `{COUNT_ARTIFACT}` has sha256 `{count_digest}` and lists every commit hash in that range. "
            f"Its count is the length of that list: {count} commits, of which {merge_count} are merge commits. "
            "The number in this paragraph is rendered from that artifact computation, not transcribed."
        ),
        "",
        "For the wave-22 final evidence head and the ledger state described by the draft, the corrected bullet is:",
        "",
        corrected_bullet,
        "",
        "This is a historical correction about the pinned final evidence head. If a later lawful close-order phase retakes the ledger horizon, that later state needs its own exact-head recount; this artifact neither predicts nor blocks it.",
        "",
        "## Adjacent report defect explicitly not repaired here",
        "",
        "The draft's focused-test and wave-21-audit currency claims are not carried forward as clone-independent truth. The authoritative verifier input says:",
        "",
        _quote(verifier_batch_correction),
        "",
        "This lane corrects the strict-red count only. It does not repair or hide the clone-object-dependent wave-21 audit artifact; that remains a separate blocking repair. Because that defect is known, no machine-final endorsement of the draft's 80-test batch claim is made here.",
        "",
        "## Non-claims",
        "",
        "No red run is greenwashed. No full post-delete rehearsal success, runbook rehearsal, owner package retake, publication snapshot, owner dossier final currency, privacy absence, paper stamp, strict red-ledger continuation, close record, owner decision, waiver decision, held-run disposition, tag, deposit, upload, pull request or arXiv action is claimed here.",
        "",
        "## Source and mutation boundary",
        "",
        (
            f"The immutable draft input is `{DRAFT_SOURCE}` with sha256 `{DRAFT_SOURCE_SHA256}`. "
            f"The authoritative verifier input is `{VERIFIER_INPUT}` with sha256 `{VERIFIER_INPUT_SHA256}`. "
            "The outside reports are not edited. A change to either pinned input, the exact hosted-run record, "
            "the committed red-ledger evidence for the pinned horizon, the git history in the pinned recount range, "
            "or this renderer makes `--check-final` fail until the finalization is regenerated and reviewed in a new commit."
        ),
        "",
    ]
    rendered = "\n".join(parts)
    wording_issues = wording.wording_problems(rendered, wording.load_red_ledger(root))
    if wording_issues:
        raise ValueError("generated wave-22 final report fails the hosted-run wording control: " + "; ".join(wording_issues))
    return rendered, count_artifact


def write_final(root: Path) -> tuple[Path, Path]:
    rendered, count_artifact = render_final_report(root)
    count_path = root / COUNT_ARTIFACT
    final_path = root / FINAL_REPORT
    count_path.parent.mkdir(parents=True, exist_ok=True)
    count_path.write_text(count_artifact, encoding="utf-8")
    final_path.write_text(rendered, encoding="utf-8")
    return final_path, count_path


def check_final(root: Path) -> list[str]:
    failures: list[str] = []
    final_path = root / FINAL_REPORT
    count_path = root / COUNT_ARTIFACT
    if not final_path.exists():
        failures.append(f"{FINAL_REPORT} is missing")
    if not count_path.exists():
        failures.append(f"{COUNT_ARTIFACT} is missing")
    try:
        expected_report, expected_count = render_final_report(root)
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        return [f"cannot regenerate final report: {exc}"]
    if final_path.exists() and final_path.read_text(encoding="utf-8") != expected_report:
        failures.append(f"{FINAL_REPORT} is not the current machine-generated final report")
    if count_path.exists() and count_path.read_text(encoding="utf-8") != expected_count:
        failures.append(f"{COUNT_ARTIFACT} is not the current machine-generated strict-red count artifact")
    return failures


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
    mutated["final_head"]["conclusion"] = "success"
    if not observation_problems(mutated):
        failures.append("a greenwashed final record is not refused")
    count_evidence = compute_strict_red_count(root)
    wrong_count = json.loads(json.dumps(count_evidence))
    wrong_count["commit_count"] = int(wrong_count["commit_count"]) - 1
    if not strict_count_problems(wrong_count):
        failures.append("a count inconsistent with the enumerated range is not refused")
    wrong_end = json.loads(json.dumps(count_evidence))
    wrong_end["commits_after_horizon"][-1] = "0" * 40
    if not strict_count_problems(wrong_end):
        failures.append("a range not ending at the pinned final head is not refused")
    draft = _pinned_text(root, DRAFT_SOURCE, DRAFT_SOURCE_SHA256)
    verifier = _pinned_text(root, VERIFIER_INPUT, VERIFIER_INPUT_SHA256)
    if not input_problems(draft.replace("20 commits after it", "21 commits after it"), verifier):
        failures.append("a draft without the pre-correction 20-count wording is not refused")
    if not input_problems(draft, verifier.replace("both count **21**", "both count **20**")):
        failures.append("verifier input without the 21-count correction evidence is not refused")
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
            final_path, count_path = write_final(args.root)
            print(final_path)
            print(count_path)
        status = 0
        if args.check_final or args.self_test:
            failures = check_final(args.root) if args.check_final else self_test(args.root)
            if failures:
                for failure in failures:
                    print(f"w22-integration-report-finalization: REFUSING: {failure}")
                status = 1
            else:
                print("w22-integration-report-finalization: machine-final strict-red-count correction is current and exact-evidence backed")
        return status
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"w22-integration-report-finalization: REFUSING: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
