"""A precision control for integration-report wording about hosted runs and branch state.

The wave-18 integration report was written while push-1 run `47645210443` was still running.
It did not claim a green close, but it called the integration "sound" and said the run was
"already red in effect" because the `space` job had failed. The wave-18 independent verifier
carried that as nonblocking finding N1: the words were temporally accurate in part, yet too
strong as a characterization once the finished validate job showed substantial non-snapshot
defects. A job failure is job evidence. It is not a run conclusion, and branch preservation is
not a validation verdict.

This module keeps that class visible without editing any report. Reports live outside this
repository; the control is therefore a linter and a generator of replacement wording, not a
rewrite tool and not a gate on anybody's prose:

    python3 scripts/integration_report_wording.py --summary                     # canonical generated wording
    python3 scripts/integration_report_wording.py --run-block FILE              # exact block from an observation record
    python3 scripts/integration_report_wording.py --lint-report FILE            # refuse contradicted/imprecise claims
    python3 scripts/integration_report_wording.py --diff-check-block BASE HEAD          # exact whitespace wording
    python3 scripts/integration_report_wording.py --check-diff-check-artifact           # pinned wave-26 scope evidence
    python3 scripts/integration_report_wording.py --check-wave27-diff-check-artifact    # pinned wave-27 scope evidence
    python3 scripts/integration_report_wording.py --self-test                           # labelled negatives must fail

`--summary` is generated from committed artifacts where it quotes counts: the latest red-ledger
observation in `docs/CI-RED-HISTORY.json` and the executable green gate in
`scripts/close_endgame.py`. It never treats the ledger as a live GitHub observation. Its first
sentence is explicitly time-bounded, and it says what the observation cannot cover.

`--lint-report` reads soft-wrapped Markdown as logical lines and refuses semantic classes including:

- vague positive branch verdicts such as "sound integration", "soundly preserved",
  "validation-green" or "close-ready" when they stand in for exact gate/run states;
- "red in effect" or "green in effect", and job/step evidence promoted to a run conclusion;
- an unfinished status (`in_progress`, `queued`, `waiting`, `pending`) stated with no
  observation time or event, the defect that makes a status sentence go stale silently;
- a claim contradicted by the committed red ledger, such as calling a ledgered attempt 1 red
  run successful or still unfinished. A newer outside observation may add evidence, but it may
  not contradict the immutable committed row without explaining that it is a later attempt;
- a run creation timestamp used as if it were the time an unfinished status was observed.
  `--run-block` therefore requires a machine-readable observation record with an explicit
  `observed_at`; it refuses a record whose observation time is merely copied from `created_at`;
- a strict-red tail count contradicted by `git rev-list` at the report's own pinned final
  integration head, so a later moving HEAD cannot make a historically correct count look stale;
- a blanket positive `git diff --check` claim contradicted by recomputation at the report's own
  pinned base/head. Nonzero whitespace output must be reported by exact exit/finding scope, and
  collective byte-preserved/pinned-evidence wording must survive independent file classification:
  byte-pinned evidence, generator-rendered Markdown whitespace, and unclassified findings are not
  interchangeable. The control never rewrites whitespace in byte-preserved evidence or generated
  pages; `--diff-check-block BASE HEAD` generates exact successor wording, the wave-26 artifact
  independently checks whether each file carrying findings is byte-pinned evidence, and the
  wave-27 artifact keeps generated hard-break whitespace distinct from evidence logs;
- a focused or affected-surface pytest pass/fail total asserted without a committed command-manifest
  batch id, or with totals that do not match the cited batch's recorded observation. The linter
  cannot prove by itself that the row was committed before execution; that temporal provenance is
  explicit in the schema-3 manifest row rather than inferred from prose.

The control is deliberately conservative and small. A report can pass by saying nothing about
hosted runs, whitespace checks or focused-batch totals at all; passing therefore means no detected
contradiction or false precision, not that the report is complete. Completeness remains the integration report
author's obligation.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import close_endgame as ce  # noqa: E402
import focused_pytest_command_manifest as focused_manifest  # noqa: E402

CI_RED = "docs/CI-RED-HISTORY.json"

# Verbatim risky wording from `/home/ubuntu/repos/hillclimb-notes/w18-reports/vernier-integration.md`.
# It is a labelled negative, carried openly so the control demonstrates what it refuses.
WAVE18_SOUNDNESS_CLAIM = "Status: incomplete — sound integration pushed through `aabe389`; close blocked before snapshots by external Zenodo unavailability"
WAVE18_RED_IN_EFFECT_CLAIM = (
    "The true push-1 run `47645210443` was still in progress when the availability blocker was last evaluated. "
    "It is already red in effect because its `space` job failed in the expected stale-snapshot step, "
    "but it must not be ledgered as finished until the hosted run actually finishes."
)
# The wave-19 report's status sentence gave the hosted run's creation timestamp while calling
# the status true "at report time". The verifier correctly read that as a missing observation
# time. It is carried here as a labelled negative; the outside report itself is not rewritten.
WAVE19_CREATION_TIME_CLAIM = (
    "Push of head `7f300c3` triggered hosted run **47658619664** (created 2026-12-06T14:04:06Z), "
    "status `in_progress` at report time."
)
# The wave-22 report's last sentence was careful about close and hosted redness, but still used
# "sound" as a branch adjective. The verifier's lint did not catch the intervening adjective.
WAVE22_SOUND_PROCEDURAL_CLAIM = "This is a sound procedural integration, not a close."
# The wave-26 report's blanket whitespace sentence was false at its own pinned head: the raw
# command exits nonzero because byte-preserved evidence carries trailing whitespace. The claim is
# carried as a labelled negative; neither the report nor the evidence bytes are rewritten here.
WAVE26_DIFF_CHECK_FALSE_CLAIM = "`git diff --check b4f11d8..HEAD` passed."
WAVE26_BASE = "b4f11d827b61c192adc3b5fddb030d969a6268ed"
WAVE26_HEAD = "408fc4f6f8317791549c630a36b35492d2ce1251"
WAVE26_VERIFIER_SHA256 = "0b837773674660d1bf1c59769201b6ed1dc12caeb7cdd99d41f6d418513321a8"
WAVE26_VERIFIER_BYTES = 25679
WAVE26_INTEGRATION_REPORT_SHA256 = "b4ee25c2cf53a550910413f2baa17a0c9e97b33e792e6e0728360b998d2fb7d1"
WAVE26_INTEGRATION_REPORT_BYTES = 13408
DIFFCHECK_SCHEMA = "vernier.integration-report-diffcheck/1"
DIFFCHECK_SCHEMA_V2 = "vernier.integration-report-diffcheck/2"
DIFFCHECK_ARTIFACT_JSON = Path("docs/observations/integration-report-wording/wave26-diffcheck.json")
DIFFCHECK_ARTIFACT_MD = Path("docs/observations/integration-report-wording/wave26-diffcheck.md")
# Wave-27 verifier N1 is narrower than wave-26's false pass claim: the wave-27 integration
# report did recompute a nonzero check, but then collapsed every finding into byte-preserved
# evidence logs. One file is generator-rendered Markdown whose double-space line breaks are
# intentionally regenerated, and some pinned evidence files are reports or Markdown archive
# objects rather than logs. The sentence is carried as a labelled negative; neither outside
# report bytes nor repository evidence/rendering bytes are rewritten.
WAVE27_BASE = "408fc4f6f8317791549c630a36b35492d2ce1251"
WAVE27_HEAD = "54411056f3d97a80a4700c48d12c40d547fd1dc1"
WAVE27_VERIFIER_SHA256 = "ac005b5a236b79f006f61f80d6bfeb5ded3ced05856655d9a29c381ae76137e8"
WAVE27_VERIFIER_BYTES = 13505
WAVE27_INTEGRATION_REPORT_SHA256 = "cd75e31289a642d236e14f8669eb08827ac69e1dc09a718c1a52cf672226310a"
WAVE27_INTEGRATION_REPORT_BYTES = 10793
WAVE27_DIFF_CHECK_IMPRECISE_CLAIM = (
    "Over the whole integration range from the base, the whitespace check is not clean: "
    "it reports findings in byte-preserved evidence logs (verifier logs, archived objects, "
    "the post-delete validate log), which are not to be rewritten."
)
WAVE27_DIFFCHECK_ARTIFACT_JSON = Path("docs/observations/integration-report-wording/wave27-diffcheck.json")
WAVE27_DIFFCHECK_ARTIFACT_MD = Path("docs/observations/integration-report-wording/wave27-diffcheck.md")
WAIVER_OWNER_RENDERING = "docs/WAIVER-OWNER-D149-D211.md"
WAIVER_OWNER_RECORD = "docs/WAIVER-OWNER-D149-D211.json"
WAIVER_OWNER_GENERATOR = "scripts/waiver_owner_decision_package.py"

_UNFINISHED = r"(?:in[_ -]?progress|queued|requested|waiting|pending)"
_TEMPORAL_BINDING = re.compile(
    r"\b(?:as of|at the|at final|at its final|when|observed|observation|api check|final check|before this report|last evaluated|then)\b",
    re.IGNORECASE,
)
_RUN_ID = re.compile(r"\b(\d{8,})\b")
_ATTEMPT = re.compile(r"\battempt\s+(\d+)\b", re.IGNORECASE)


def load_red_ledger(root: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((root / CI_RED).read_text(encoding="utf-8"))
    return loaded


def red_ledger_problems(ledger: dict[str, Any]) -> list[str]:
    """The control reads only the committed red-ledger shape it can explain."""
    problems: list[str] = []
    if ledger.get("schema") != "vernier.ci_red_history.v1":
        problems.append(f"schema is {ledger.get('schema')!r}, not 'vernier.ci_red_history.v1'")
    observations = ledger.get("observations")
    if not isinstance(observations, list) or not observations:
        problems.append("observations is not a non-empty list")
    else:
        latest = observations[-1]
        if not isinstance(latest, dict):
            problems.append("the latest observation is not an object")
        else:
            scalar_types = {
                "observed_at": str,
                "taken_at_commit": str,
                "runs_on_this_history": int,
                "red_runs_already_held": int,
            }
            for key, expected in scalar_types.items():
                if not isinstance(latest.get(key), expected):
                    problems.append(f"the latest observation lacks {key} as {expected.__name__}")
            if not isinstance(latest.get("unfinished"), list) or not isinstance(latest.get("red_runs_added"), list):
                problems.append("the latest observation lacks unfinished and red_runs_added as lists")
            listing = latest.get("listing")
            if not isinstance(listing, dict) or not isinstance(listing.get("runs_read"), int):
                problems.append("the latest observation lacks listing.runs_read as int")
    runs = ledger.get("red_runs")
    if not isinstance(runs, list):
        problems.append("red_runs is not a list")
    else:
        for index, run in enumerate(runs):
            if not isinstance(run, dict) or not isinstance(run.get("run_id"), int) or not isinstance(run.get("attempt"), int):
                problems.append(f"red_runs[{index}] lacks integer run_id and attempt")
            elif not isinstance(run.get("conclusion"), str) or run.get("conclusion") == "success":
                problems.append(f"red_runs[{index}] lacks a non-success conclusion string")
    return problems


def latest_observation(ledger: dict[str, Any]) -> dict[str, Any]:
    return cast(dict[str, Any], ledger["observations"][-1])


def red_attempts(ledger: dict[str, Any]) -> dict[tuple[int, int], dict[str, Any]]:
    """Committed finished red rows by `(run_id, attempt)`. These rows are evidence, never predictions."""
    return {(int(run["run_id"]), int(run["attempt"])): run for run in ledger["red_runs"]}


RUN_OBSERVATION_SCHEMA = "vernier.hosted_run_observation.v1"
_UNFINISHED_STATUSES = {"in_progress", "queued", "requested", "waiting", "pending"}
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def hosted_run_record_problems(record: dict[str, Any]) -> list[str]:
    """Shape problems in the machine-readable evidence behind a generated run paragraph."""
    problems: list[str] = []
    if record.get("schema") != RUN_OBSERVATION_SCHEMA:
        problems.append(f"schema is {record.get('schema')!r}, not {RUN_OBSERVATION_SCHEMA!r}")
    for key in ("run_id", "attempt"):
        if isinstance(record.get(key), bool) or not isinstance(record.get(key), int) or int(record.get(key, 0)) <= 0:
            problems.append(f"{key} is missing or is not a positive integer")
    required_strings = ("head_sha", "status", "created_at", "observed_at")
    for key in required_strings:
        if not isinstance(record.get(key), str) or not str(record.get(key)):
            problems.append(f"{key} is missing or is not a non-empty string")
    head_sha = record.get("head_sha")
    if isinstance(head_sha, str) and not re.fullmatch(r"[0-9a-f]{40}", head_sha):
        problems.append("head_sha is not a full lowercase commit hash")
    conclusion = record.get("conclusion")
    if conclusion is not None and not isinstance(conclusion, str):
        problems.append("conclusion is neither null nor a string")
    for key in ("created_at", "updated_at", "source"):
        if key in record and record[key] is not None and not isinstance(record[key], str):
            problems.append(f"{key} is neither null nor a string")
    for key in ("observed_at", "created_at", "updated_at"):
        value = record.get(key)
        if isinstance(value, str) and not _TIMESTAMP.match(value):
            problems.append(f"{key} is not an exact UTC ISO-8601 second timestamp")
    status = record.get("status")
    if isinstance(status, str) and status not in _UNFINISHED_STATUSES and status != "completed":
        problems.append(f"status {status!r} is not a hosted-run status this control can render exactly")
    if isinstance(conclusion, str) and conclusion not in {
        "success",
        "failure",
        "cancelled",
        "skipped",
        "timed_out",
        "action_required",
        "neutral",
        "stale",
        "startup_failure",
    }:
        problems.append(f"conclusion {conclusion!r} is not a hosted-run conclusion this control can render exactly")
    if status in _UNFINISHED_STATUSES and conclusion is not None:
        problems.append("an unfinished run record cannot carry a conclusion")
    if status == "completed" and not isinstance(conclusion, str):
        problems.append("a completed run record must carry its exact conclusion")
    created_at = record.get("created_at")
    observed_at = record.get("observed_at")
    if (
        status in _UNFINISHED_STATUSES
        and isinstance(created_at, str)
        and isinstance(observed_at, str)
        and created_at == observed_at
    ):
        problems.append("observed_at is identical to created_at; a creation time is not evidence of when the unfinished status was read")
    return problems


def hosted_run_block(record: dict[str, Any]) -> list[str]:
    """A precise report paragraph generated from an observation record, never from memory."""
    problems = hosted_run_record_problems(record)
    if problems:
        raise ValueError("cannot render a hosted-run block: " + "; ".join(problems))
    source = record.get("source")
    evidence = f" ({source})" if isinstance(source, str) and source else ""
    created = record.get("created_at")
    created_sentence = (
        f" Its creation time was {created}; the creation time is not the observation time."
        if isinstance(created, str)
        else ""
    )
    if record["status"] in _UNFINISHED_STATUSES:
        return [
            (
                f"At the hosted-run API observation recorded at {record['observed_at']}{evidence}, run {record['run_id']} "
                f"attempt {record['attempt']} on head `{record['head_sha']}` was status `{record['status']}` with no conclusion."
                f"{created_sentence} An unfinished run is neither red nor green, and no job or step state is promoted "
                "to a run conclusion."
            )
        ]
    return [
        (
            f"At the hosted-run API observation recorded at {record['observed_at']}{evidence}, run {record['run_id']} "
            f"attempt {record['attempt']} on head `{record['head_sha']}` was status `completed` with conclusion `{record['conclusion']}`."
            f"{created_sentence} The executable green gate admits only status `completed` with conclusion `success`; "
            "any other conclusion is not green, and even that exact pair is not by itself a close or owner decision."
        )
    ]


def canonical_summary(ledger: dict[str, Any]) -> list[str]:
    """Replacement wording generated from evidence and executable close semantics."""
    observation = latest_observation(ledger)
    listing = observation.get("listing", {})
    added = len(observation.get("red_runs_added", []))
    already = observation.get("red_runs_already_held", 0)
    unfinished = observation.get("unfinished", [])
    green_refusal_in_progress = ce.green_gate_reason("in_progress", None)
    green_refusal_completed_failure = ce.green_gate_reason("completed", "failure")
    return [
        (
            "The latest committed red-ledger observation was taken at "
            f"{observation['observed_at']} from commit `{observation['taken_at_commit']}`: it read "
            f"{listing.get('runs_read')} workflow runs, {observation.get('runs_on_this_history')} on this history, "
            f"with {len(unfinished)} unfinished; it added {added} red runs beside {already} already held. "
            "It is evidence at that observation time only and does not cover a run created or finished later."
        ),
        (
            "A hosted run is unfinished while its status is not `completed`; an unfinished run is neither red nor green. "
            "A job or step failure is evidence about that job or step, not the run's conclusion."
        ),
        (
            "The green gate admits only status `completed` with conclusion `success`. "
            f"For an unfinished run the gate says: {green_refusal_in_progress}. "
            f"For completed/failure it says: {green_refusal_completed_failure}."
        ),
        (
            "Precise report wording names the exact run id, head, status, conclusion, observation time or event, "
            "and the evidence artifact or API reading behind the statement. Branch preservation, a pushed head, "
            "and expected pre-close failures are not validation-green, soundness, or close-readiness verdicts."
        ),
    ]


def _segments(text: str) -> list[str]:
    """Markdown-aware sentences, the units in which temporal qualification normally applies.

    Reports are soft-wrapped. Splitting first at every newline would put `status` and
    `in_progress` in different fake sentences and let the creation-time defect escape; joining
    every line indiscriminately would merge separate bullets. Headings, list items and table
    rows therefore start logical lines, while continuation text is joined before sentence
    splitting.
    """
    logical: list[str] = []
    current = ""
    structural = re.compile(r"^(?:[-*+]\s+|\d+\.\s+|#+\s+|\||>\s*)")

    def flush() -> None:
        nonlocal current
        if current.strip():
            logical.append(current.strip())
        current = ""

    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped:
            flush()
            continue
        if structural.match(stripped):
            flush()
            current = stripped
        elif current:
            current += " " + stripped
        else:
            current = stripped
    flush()
    segments: list[str] = []
    for line in logical:
        segments.extend(part.strip() for part in re.split(r"(?<=[.!?])\s+", line) if part.strip())
    return segments


def _near_negation_or_criticism(segment: str, start: int) -> bool:
    """Whether the wording is explicitly disclaimed or quoted as a defect, not asserted."""
    prefix = segment[max(0, start - 110) : start].lower()
    markers = (
        "no ",
        "not ",
        "never ",
        "without ",
        "does not claim",
        "do not claim",
        "not a ",
        "not an ",
        "cannot honestly",
        "must not",
        "is not",
        "are not",
        "neither ",
        "refus",
        "criticis",
        "criticiz",
        "false precision",
        "labelled negative",
        "labeled negative",
        "do not say",
        "does not mean",
    )
    if any(marker in prefix for marker in markers):
        return True
    # Verifier reports discuss the bad wording as wording. Quotation alone is not enough --
    # a report can quote itself approvingly -- but quotation plus explicit metalinguistic
    # evaluation is a mention, not an assertion.
    lower = segment.lower()
    evaluative = (
        "calls the branch",
        "says push-1",
        "too strong",
        "should not be read",
        "cannot be read",
        "as a final characterization",
        "the framing problem",
        "the wording risk",
    )
    quoted = any(mark in segment for mark in ("“", "”", '"', "'"))
    return quoted and any(marker in lower for marker in evaluative)


def _positive_match(segment: str, pattern: str) -> re.Match[str] | None:
    """The first non-disclaimed match of `pattern` in one segment."""
    for match in re.finditer(pattern, segment, re.IGNORECASE):
        if not _near_negation_or_criticism(segment, match.start()):
            return match
    return None


def _metalinguistic_run_status(segment: str) -> bool:
    """Whether an unfinished status is being discussed as wording/evidence, not asserted.

    Integration and verifier reports legitimately quote the control's examples and explain that an
    old `in_progress` sentence became a ledger contradiction. That mention is not a fresh claim
    that the run is unfinished. Quotation alone is insufficient; the sentence must carry explicit
    metalinguistic or contradiction vocabulary.
    """
    lower = segment.lower()
    markers = (
        "positive example",
        "negative example",
        "old example",
        "self-test",
        "labelled negative",
        "labeled negative",
        "wording",
        "sentence",
        "ledger contradiction",
        "contradiction the control",
        "contradicts it",
        "control must refuse",
        "is refused",
        "are refused",
    )
    marked_status = any(mark in segment for mark in ("`", "“", "”", '"', "'"))
    return marked_status and any(marker in lower for marker in markers)


def _historical_unfinished_transition(segment: str) -> bool:
    """Whether the sentence narrates a completed transition from an earlier unfinished state.

    A report may honestly say that a run was `in_progress` when first read and later completed
    with an exact conclusion and timestamp. That is not a stale claim that the run is still
    unfinished. The construction is narrow on purpose: both sides of the transition and an
    exact UTC timestamp must be present in the same sentence, in that order.
    """
    lower = segment.lower()
    initial = re.search(
        r"\b(?:initially|at first|when first (?:read|observed|seen))\b[^.!?]{0,80}" + _UNFINISHED,
        lower,
    )
    if initial is None:
        return False
    completion = re.search(
        r"\bcompleted\b[^.!?]{0,50}\b(?:failure|success|cancelled|timed_out|neutral|skipped)\b"
        r"[^.!?]{0,80}\d{4}-\d{2}-\d{2}t\d{2}:\d{2}:\d{2}z",
        lower[initial.end() :],
    )
    return completion is not None


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _valid_diff_rev(value: str) -> bool:
    return bool(re.fullmatch(r"(?:[0-9a-f]{7,40}|HEAD)", value))


def diff_check_observation(root: Path, base: str, head: str) -> dict[str, Any]:
    """Recompute `git diff --check` for two commits and parse its whitespace findings.

    The output pairs each `path:line: message.` header with the offending added line. This
    parser keeps both halves so a nonzero result cannot be reduced to a vague "noisy" claim.
    """
    if not _valid_diff_rev(base) or not _valid_diff_rev(head):
        raise ValueError(f"diff-check revisions must be lowercase hex abbreviations or HEAD, got {base!r} and {head!r}")
    completed = subprocess.run(
        ["git", "-C", str(root), "diff", "--check", base, head],
        capture_output=True,
        text=True,
        check=False,
    )
    findings: list[dict[str, Any]] = []
    unparsed: list[str] = []
    lines = completed.stdout.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        match = re.match(r"^(?P<path>.+):(?P<line>[0-9]+): (?P<message>.+)\.$", line)
        if match and index + 1 < len(lines) and lines[index + 1].startswith("+"):
            findings.append(
                {
                    "path": match.group("path"),
                    "line": int(match.group("line")),
                    "message": match.group("message"),
                    "added_line": lines[index + 1],
                }
            )
            index += 2
            continue
        if line.strip():
            unparsed.append(line)
        index += 1

    counts_by_file: dict[str, int] = {}
    counts_by_message: dict[str, int] = {}
    for finding in findings:
        path = str(finding["path"])
        message = str(finding["message"])
        counts_by_file[path] = counts_by_file.get(path, 0) + 1
        counts_by_message[message] = counts_by_message.get(message, 0) + 1
    file_rows = [
        {"path": path, "finding_count": counts_by_file[path]}
        for path in sorted(counts_by_file)
    ]
    return {
        "schema": "vernier.diff-check-observation/1",
        "base": base,
        "head": head,
        "command": f"git diff --check {base}..{head}",
        "exit_code": completed.returncode,
        "stderr": completed.stderr,
        "stdout_sha256": _sha256_bytes(completed.stdout.encode("utf-8")),
        "finding_count": len(findings),
        "findings": findings,
        "files": file_rows,
        "message_counts": {key: counts_by_message[key] for key in sorted(counts_by_message)},
        "unparsed_output_lines": unparsed,
        "parse_complete": not unparsed,
        "clean": completed.returncode == 0 and not findings and not completed.stdout and not completed.stderr,
    }


def byte_pin_status(root: Path, rel: str) -> dict[str, Any]:
    """Independently recognized byte-pinning evidence for a file named by diff output.

    This is intentionally narrow. It recognizes content-addressed archive objects, verifier-log
    accretion manifests, verifier report-preservation digests, and validate logs whose sibling
    rehearsal record carries a `log_sha256`. A negative result is not an accusation that the file
    is not evidence; it only means this control cannot independently prove the byte pin and
    therefore cannot use the evidence-preservation explanation itself.
    """
    path = root / rel
    data = path.read_bytes()
    actual = _sha256_bytes(data)
    checks: list[dict[str, Any]] = []

    archive = re.fullmatch(r"docs/archive/objects/([0-9a-f]{64})(?:\.[^/]+)?", rel)
    if archive:
        expected = archive.group(1)
        checks.append(
            {
                "mechanism": "content-addressed archive object filename",
                "pin_file": rel,
                "expected_sha256": expected,
                "matches": actual == expected,
            }
        )

    verifier_log = re.fullmatch(
        r"docs/observations/(w[0-9]+-verifier-integration-audit)/verifier-logs/([^/]+)",
        rel,
    )
    if verifier_log:
        audit_dir = verifier_log.group(1)
        wave_number = audit_dir.split("-", 1)[0][1:]
        mechanism = f"wave-{wave_number} verifier-log accretion manifest"
        verifier_prefix = f"docs/observations/{audit_dir}/verifier-logs/"
        manifest_rel = f"docs/observations/{audit_dir}/verifier-log-accretion.json"
        manifest_path = root / manifest_rel
        if manifest_path.is_file():
            try:
                manifest: Any = json.loads(manifest_path.read_text(encoding="utf-8"))
                rows = manifest.get("files") if isinstance(manifest, dict) else None
                if isinstance(rows, list):
                    basename = rel[len(verifier_prefix) :]
                    for row in rows:
                        if isinstance(row, dict) and row.get("file") == basename and isinstance(row.get("sha256"), str):
                            checks.append(
                                {
                                    "mechanism": mechanism,
                                    "pin_file": manifest_rel,
                                    "expected_sha256": row["sha256"],
                                    "matches": actual == row["sha256"],
                                }
                            )
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                checks.append(
                    {
                        "mechanism": mechanism,
                        "pin_file": manifest_rel,
                        "expected_sha256": None,
                        "matches": False,
                    }
                )

    verifier_report = re.fullmatch(
        r"docs/observations/(w[0-9]+-verifier-integration-audit)/reports/([^/]+)",
        rel,
    )
    if verifier_report:
        audit_dir = verifier_report.group(1)
        wave_number = audit_dir.split("-", 1)[0][1:]
        mechanism = f"wave-{wave_number} verifier report-preservation digest"
        audit_rel = f"docs/observations/{audit_dir}/audit.json"
        audit_path = root / audit_rel
        if audit_path.is_file():
            try:
                audit: Any = json.loads(audit_path.read_text(encoding="utf-8"))
                preservation = audit.get("report_preservation") if isinstance(audit, dict) else None
                rows = preservation.get("files") if isinstance(preservation, dict) else None
                if isinstance(rows, list):
                    for row in rows:
                        if isinstance(row, dict) and row.get("file") == rel and isinstance(row.get("sha256"), str):
                            checks.append(
                                {
                                    "mechanism": mechanism,
                                    "pin_file": audit_rel,
                                    "expected_sha256": row["sha256"],
                                    "matches": actual == row["sha256"],
                                }
                            )
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                checks.append(
                    {
                        "mechanism": mechanism,
                        "pin_file": audit_rel,
                        "expected_sha256": None,
                        "matches": False,
                    }
                )

    rehearsal = re.fullmatch(
        r"docs/observations/waiver-rehearsal/(postdelete-failed-[0-9a-f]+-[0-9]{8}T[0-9]{6}Z)\.validate\.log",
        rel,
    )
    if rehearsal:
        record_rel = f"docs/observations/waiver-rehearsal/{rehearsal.group(1)}.json"
        record_path = root / record_rel
        if record_path.is_file():
            try:
                record: Any = json.loads(record_path.read_text(encoding="utf-8"))
                expected_values: list[str] = []
                rehearsal_steps = record.get("removal_rehearsal", {}).get("steps") if isinstance(record, dict) else None
                if isinstance(rehearsal_steps, list):
                    for step in rehearsal_steps:
                        if not isinstance(step, dict) or not str(step.get("step", "")).startswith("make -k validate"):
                            continue
                        observed = step.get("observed")
                        if isinstance(observed, dict) and isinstance(observed.get("log_sha256"), str):
                            expected_values.append(observed["log_sha256"])
                for expected in sorted(set(expected_values)):
                    checks.append(
                        {
                            "mechanism": "post-delete rehearsal record log_sha256",
                            "pin_file": record_rel,
                            "expected_sha256": expected,
                            "matches": actual == expected,
                        }
                    )
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                checks.append(
                    {
                        "mechanism": "post-delete rehearsal record log_sha256",
                        "pin_file": record_rel,
                        "expected_sha256": None,
                        "matches": False,
                    }
                )

    matched = next((check for check in checks if check["matches"] is True), None)
    return {
        "path": rel,
        "bytes": len(data),
        "sha256": actual,
        "byte_pinned_evidence": matched is not None,
        "pinning_mechanism": matched["mechanism"] if matched else None,
        "checks": checks,
    }


def diff_check_file_evidence(root: Path, observation: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for file_row in observation.get("files") or []:
        if not isinstance(file_row, dict) or not isinstance(file_row.get("path"), str):
            continue
        rel = file_row["path"]
        rows.append(
            {
                "path": rel,
                "finding_count": file_row.get("finding_count"),
                "byte_pin": byte_pin_status(root, rel),
            }
        )
    return rows


def generated_rendering_status(root: Path, rel: str) -> dict[str, Any]:
    """Whether a whitespace-carrying file is exactly reproduced by its owning generator.

    This is separate from byte-pinned evidence. The waiver owner page is not a preserved log;
    its two trailing spaces are Markdown hard line breaks emitted by `render`. The control
    recomputes the rendering from the committed JSON record rather than trusting the presence
    of a generated-file comment, and it never edits either side to make the comparison pass.
    """
    result: dict[str, Any] = {
        "path": rel,
        "recognized_generated_rendering": False,
        "matches_generator_rendering": False,
        "checks": [],
    }
    if rel != WAIVER_OWNER_RENDERING:
        return result

    mechanism = "waiver-owner package rendering recomputation"
    check: dict[str, Any] = {
        "mechanism": mechanism,
        "generator": WAIVER_OWNER_GENERATOR,
        "pin_file": WAIVER_OWNER_RECORD,
        "matches": False,
    }
    try:
        record: Any = json.loads((root / WAIVER_OWNER_RECORD).read_text(encoding="utf-8"))
        module = importlib.import_module("waiver_owner_decision_package")
        render = cast(Any, getattr(module, "render", None))
        if not callable(render):
            raise TypeError("waiver_owner_decision_package.render is not callable")
        rendered = render(record)
        if not isinstance(rendered, str):
            raise TypeError("waiver_owner_decision_package.render did not return str")
        check["matches"] = (root / rel).read_text(encoding="utf-8") == rendered
    except Exception as exc:  # the negative must be a failed pin, never a guessed classification
        check["error"] = f"{type(exc).__name__}: {exc}"
    result.update(
        {
            "recognized_generated_rendering": True,
            "matches_generator_rendering": check["matches"] is True,
            "generator": WAIVER_OWNER_GENERATOR,
            "record": WAIVER_OWNER_RECORD,
            "checks": [check],
        }
    )
    return result


def diff_check_file_origin_evidence(root: Path, observation: dict[str, Any]) -> list[dict[str, Any]]:
    """File rows with byte-pin and generated-render provenance kept as separate explanations."""
    rows: list[dict[str, Any]] = []
    for row in diff_check_file_evidence(root, observation):
        rel = str(row["path"])
        generated = generated_rendering_status(root, rel)
        byte_pinned = (row.get("byte_pin") or {}).get("byte_pinned_evidence") is True
        generated_match = generated.get("matches_generator_rendering") is True
        if byte_pinned:
            classification = "independently byte-pinned evidence"
        elif generated_match:
            classification = "generator-rendered markdown whitespace"
        else:
            classification = "not independently classified"
        enriched = dict(row)
        enriched["generated_rendering"] = generated
        enriched["classification"] = classification
        rows.append(enriched)
    return rows


def diff_check_scope_summary(file_evidence: list[dict[str, Any]]) -> dict[str, Any]:
    """Count findings by the exact provenance class a report may claim."""
    classes = (
        ("independently byte-pinned evidence", "byte_pinned_evidence"),
        ("generator-rendered markdown whitespace", "generator_rendered_markdown"),
        ("not independently classified", "unclassified"),
    )
    summary: dict[str, Any] = {
        "file_count": len(file_evidence),
        "finding_count": 0,
    }
    for classification, key in classes:
        rows = [row for row in file_evidence if row.get("classification") == classification]
        findings = sum(int(row.get("finding_count") or 0) for row in rows)
        summary[key] = {
            "file_count": len(rows),
            "finding_count": findings,
            "paths": [str(row["path"]) for row in rows],
        }
    summary["finding_count"] = sum(int(row.get("finding_count") or 0) for row in file_evidence)
    return summary


def diff_check_generated_wording(observation: dict[str, Any], file_evidence: list[dict[str, Any]]) -> str:
    """Exact replacement wording for a report, generated from the recomputed observation."""
    command = observation["command"]
    exit_code = observation["exit_code"]
    finding_count = observation["finding_count"]
    if observation["clean"]:
        return f"`{command}` exits {exit_code} with no whitespace findings."
    files = "; ".join(
        f"`{row['path']}` ({row['finding_count']})"
        for row in file_evidence
    )
    messages = ", ".join(
        f"{message}: {count}"
        for message, count in (observation.get("message_counts") or {}).items()
    )
    message_detail = f" ({messages})" if messages else ""
    pinned = [row for row in file_evidence if (row.get("byte_pin") or {}).get("byte_pinned_evidence") is True]
    if any("classification" in row for row in file_evidence):
        summary = diff_check_scope_summary(file_evidence)
        pinned_scope = summary["byte_pinned_evidence"]
        generated_scope = summary["generator_rendered_markdown"]
        unclassified_scope = summary["unclassified"]

        sentences: list[str] = []
        if pinned_scope["finding_count"] == summary["finding_count"] and pinned_scope["file_count"] == summary["file_count"]:
            sentences.append("Every file carrying a finding is independently byte-pinned evidence; those bytes are not normalized.")
        elif pinned_scope["finding_count"]:
            sentences.append(
                f"Of these, {_count_noun(pinned_scope['finding_count'], 'finding')} in {_count_noun(pinned_scope['file_count'], 'file')} "
                "are independently byte-pinned evidence; those bytes are not normalized."
            )
        else:
            sentences.append(
                "No file carrying a finding is independently byte-pinned evidence, so an evidence-preservation "
                "explanation is not licensed by the whitespace observation alone."
            )
        if generated_scope["finding_count"]:
            sentences.append(
                f"{_count_noun(generated_scope['finding_count'], 'finding')} in {_count_noun(generated_scope['file_count'], 'file')} "
                "are generator-rendered Markdown whitespace reproduced by the owning generator rather than byte-preserved "
                "evidence logs; the generated bytes are not hand-edited."
            )
        if unclassified_scope["finding_count"]:
            sentences.append(
                f"{_count_noun(unclassified_scope['finding_count'], 'finding')} in {_count_noun(unclassified_scope['file_count'], 'file')} "
                "are not independently classified; no evidence-preservation explanation is licensed for them."
            )
        pin_sentence = " ".join(sentences)
    elif file_evidence and len(pinned) == len(file_evidence):
        pin_sentence = "Every file carrying a finding is independently byte-pinned evidence; those bytes are not normalized."
    elif pinned:
        pin_sentence = "Only the files whose byte-pin checks pass may be described as byte-pinned evidence; the rest remain raw findings."
    else:
        pin_sentence = "This control could not independently byte-pin the files carrying findings, so an evidence-preservation explanation is not licensed by the whitespace observation alone."
    return (
        f"`{command}` exits {exit_code} with {finding_count} whitespace findings{message_detail} "
        f"across {len(file_evidence)} files: {files}. {pin_sentence} This is a scoped whitespace "
        "observation only, not validation evidence, and it does not authorize rewriting byte-preserved "
        "evidence to silence the command."
    )


def build_wave26_diffcheck_artifact(root: Path) -> dict[str, Any]:
    observation = diff_check_observation(root, WAVE26_BASE, WAVE26_HEAD)
    evidence = diff_check_file_evidence(root, observation)
    return {
        "schema": DIFFCHECK_SCHEMA,
        "purpose": "machine evidence behind the wave-26 verifier's false diff-check finding and replacement wording for successor reports",
        "range": {"base": WAVE26_BASE, "head": WAVE26_HEAD},
        "verifier_input": {
            "path": "/home/ubuntu/repos/hillclimb-notes/w26-reports/vernier-verifier.md",
            "sha256": WAVE26_VERIFIER_SHA256,
            "bytes": WAVE26_VERIFIER_BYTES,
            "finding": "N1",
            "false_claim": WAVE26_DIFF_CHECK_FALSE_CLAIM,
            "integration_report_path": "/home/ubuntu/repos/hillclimb-notes/w26-reports/vernier-integration.md",
            "integration_report_sha256": WAVE26_INTEGRATION_REPORT_SHA256,
            "integration_report_bytes": WAVE26_INTEGRATION_REPORT_BYTES,
            "boundary": "the outside verifier and integration reports are cited as evidence and are not rewritten",
        },
        "observation": observation,
        "file_evidence": evidence,
        "all_files_with_findings_byte_pinned_evidence": bool(evidence)
        and all((row.get("byte_pin") or {}).get("byte_pinned_evidence") is True for row in evidence),
        "generated_wording": diff_check_generated_wording(observation, evidence),
        "preservation_rule": "No evidence file is whitespace-normalized to make a blanket check pass; correctness is achieved by exact scoping, not by rewriting bytes",
    }


def build_wave27_diffcheck_artifact(root: Path) -> dict[str, Any]:
    observation = diff_check_observation(root, WAVE27_BASE, WAVE27_HEAD)
    evidence = diff_check_file_origin_evidence(root, observation)
    summary = diff_check_scope_summary(evidence)
    return {
        "schema": DIFFCHECK_SCHEMA_V2,
        "title": "Wave-27 integration `git diff --check` observation",
        "purpose": "machine evidence behind the wave-27 verifier's imprecise diff-check scope finding and replacement wording for successor reports",
        "range": {"base": WAVE27_BASE, "head": WAVE27_HEAD},
        "verifier_input": {
            "path": "/home/ubuntu/repos/hillclimb-notes/w27-reports/vernier-verifier.md",
            "sha256": WAVE27_VERIFIER_SHA256,
            "bytes": WAVE27_VERIFIER_BYTES,
            "finding": "N1",
            "imprecise_claim": WAVE27_DIFF_CHECK_IMPRECISE_CLAIM,
            "integration_report_path": "/home/ubuntu/repos/hillclimb-notes/w27-reports/vernier-integration.md",
            "integration_report_sha256": WAVE27_INTEGRATION_REPORT_SHA256,
            "integration_report_bytes": WAVE27_INTEGRATION_REPORT_BYTES,
            "prior_residual": WAVE26_DIFF_CHECK_FALSE_CLAIM,
            "boundary": "the outside verifier and integration reports are cited as evidence and are not rewritten",
        },
        "observation": observation,
        "file_evidence": evidence,
        "classification_summary": summary,
        "all_files_with_findings_byte_pinned_evidence": bool(evidence)
        and all((row.get("byte_pin") or {}).get("byte_pinned_evidence") is True for row in evidence),
        "generated_wording": diff_check_generated_wording(observation, evidence),
        "preservation_rule": "No evidence file or generator-rendered page is whitespace-normalized to make a blanket check pass; correctness is achieved by exact scoping, not by rewriting bytes",
    }


def render_diffcheck_markdown(artifact: dict[str, Any]) -> str:
    observation = artifact["observation"]
    lines = [
        f"# {artifact.get('title', 'Wave-26 integration `git diff --check` observation')}",
        "",
        f"Generated by `scripts/integration_report_wording.py {'--write-wave27-diff-check-artifact' if artifact.get('schema') == DIFFCHECK_SCHEMA_V2 else '--write-diff-check-artifact'}`; do not hand-edit.",
        "",
        f"- Base: `{artifact['range']['base']}`",
        f"- Head: `{artifact['range']['head']}`",
        f"- Command: `{observation['command']}`",
        f"- Exit code: `{observation['exit_code']}`",
        f"- Parsed whitespace findings: `{observation['finding_count']}`",
        f"- Parse complete: `{str(observation['parse_complete']).lower()}`",
        "",
        "## Findings by file",
        "",
    ]
    classified = any("classification" in row for row in artifact["file_evidence"])
    if classified:
        lines.extend(
            [
                "| File | Findings | Classification | Independent byte-pin mechanism | Pin matches | Generator rendering matches |",
                "|---|---:|---|---|---|---|",
            ]
        )
    else:
        lines.extend(
            [
                "| File | Findings | Independent byte-pin mechanism | Pin matches |",
                "|---|---:|---|---|",
            ]
        )
    for row in artifact["file_evidence"]:
        pin = row["byte_pin"]
        if classified:
            generated = row.get("generated_rendering") or {}
            lines.append(
                f"| `{row['path']}` | {row['finding_count']} | {row.get('classification', 'not independently classified')} "
                f"| {pin['pinning_mechanism'] or 'not independently recognized'} "
                f"| {str(pin['byte_pinned_evidence']).lower()} "
                f"| {str(generated.get('matches_generator_rendering', False)).lower()} |"
            )
        else:
            lines.append(
                f"| `{row['path']}` | {row['finding_count']} | {pin['pinning_mechanism'] or 'not independently recognized'} "
                f"| {str(pin['byte_pinned_evidence']).lower()} |"
            )
    if "false_claim" in artifact.get("verifier_input", {}):
        negative_sentence = "The false outside report sentence is carried in the JSON artifact as a labelled negative; neither outside report bytes nor evidence-file bytes are edited by this control."
    else:
        negative_sentence = "The imprecise outside report sentence is carried in the JSON artifact as a labelled negative; neither outside report bytes nor evidence or generator-rendered bytes are edited by this control."
    lines.extend(
        [
            "",
            "## Replacement wording for successor reports",
            "",
            artifact["generated_wording"],
            "",
            "## Boundary",
            "",
            artifact["preservation_rule"] + ". " + negative_sentence,
            "",
        ]
    )
    return "\n".join(lines)


def write_diffcheck_artifact(root: Path) -> tuple[Path, Path]:
    artifact = build_wave26_diffcheck_artifact(root)
    json_text = json.dumps(artifact, indent=2, sort_keys=True) + "\n"
    md_text = render_diffcheck_markdown(artifact)
    json_path = root / DIFFCHECK_ARTIFACT_JSON
    md_path = root / DIFFCHECK_ARTIFACT_MD
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json_text, encoding="utf-8")
    md_path.write_text(md_text, encoding="utf-8")
    return json_path, md_path


def diffcheck_artifact_problems(root: Path) -> list[str]:
    try:
        artifact = build_wave26_diffcheck_artifact(root)
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        return [f"cannot rebuild the wave-26 diff-check artifact: {exc}"]
    expected = {
        DIFFCHECK_ARTIFACT_JSON: json.dumps(artifact, indent=2, sort_keys=True) + "\n",
        DIFFCHECK_ARTIFACT_MD: render_diffcheck_markdown(artifact),
    }
    problems: list[str] = []
    for rel, text in expected.items():
        path = root / rel
        if not path.is_file():
            problems.append(f"{rel} is missing")
        elif path.read_text(encoding="utf-8") != text:
            problems.append(f"{rel} is not the current machine-generated wave-26 diff-check artifact")
    return problems


def write_wave27_diffcheck_artifact(root: Path) -> tuple[Path, Path]:
    artifact = build_wave27_diffcheck_artifact(root)
    json_text = json.dumps(artifact, indent=2, sort_keys=True) + "\n"
    md_text = render_diffcheck_markdown(artifact)
    json_path = root / WAVE27_DIFFCHECK_ARTIFACT_JSON
    md_path = root / WAVE27_DIFFCHECK_ARTIFACT_MD
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json_text, encoding="utf-8")
    md_path.write_text(md_text, encoding="utf-8")
    return json_path, md_path


def wave27_diffcheck_artifact_problems(root: Path) -> list[str]:
    try:
        artifact = build_wave27_diffcheck_artifact(root)
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        return [f"cannot rebuild the wave-27 diff-check artifact: {exc}"]
    expected = {
        WAVE27_DIFFCHECK_ARTIFACT_JSON: json.dumps(artifact, indent=2, sort_keys=True) + "\n",
        WAVE27_DIFFCHECK_ARTIFACT_MD: render_diffcheck_markdown(artifact),
    }
    problems: list[str] = []
    for rel, text in expected.items():
        path = root / rel
        if not path.is_file():
            problems.append(f"{rel} is missing")
        elif path.read_text(encoding="utf-8") != text:
            problems.append(f"{rel} is not the current machine-generated wave-27 diff-check artifact")
    return problems


def _report_base_and_head(text: str) -> tuple[str | None, str | None]:
    def field(names: tuple[str, ...]) -> str | None:
        for name in names:
            match = re.search(rf"(?im)^\s*-?\s*{re.escape(name)}:\s*([^\n]*)", text)
            if match:
                hexes = re.findall(r"(?<![0-9a-f])[0-9a-f]{7,40}(?![0-9a-f])", match.group(1).lower())
                if hexes:
                    return str(hexes[0])
        return None

    return field(("Base",)), field(("Final integration head", "Final pushed head", "Final evidence head"))


def _explicit_diff_range(segment: str, report_head: str | None) -> tuple[str | None, str | None]:
    match = re.search(r"\b([0-9a-f]{7,40})\.\.([0-9a-f]{7,40}|HEAD)\b", segment, re.IGNORECASE)
    if match is None:
        return None, None
    base = match.group(1).lower()
    head = match.group(2)
    if head.upper() == "HEAD":
        if report_head is None:
            return base, None
        return base, report_head
    return base, head.lower()


def _metalinguistic_diff_check(segment: str) -> bool:
    lower = segment.lower()
    markers = (
        "false claim",
        "falsely claimed",
        "did not pass",
        "does not pass",
        "was wrong",
        "is wrong",
        "verifier report",
        "must be corrected",
        "labelled negative",
        "labeled negative",
        "says it passed",
        "report says",
    )
    marked = any(mark in segment for mark in ("`", "“", "”", '"', "'"))
    return marked and any(marker in lower for marker in markers)


def _explicitly_scoped_diff_command(segment: str) -> bool:
    match = re.search(r"\bgit\s+diff\s+--check\b(?P<tail>[^`.;!?]*)", segment, re.IGNORECASE)
    if match is None:
        return False
    tail = match.group("tail")
    return "--cached" in tail or bool(re.search(r"\s--\s+", tail))


def _byte_evidence_scope_claim(segment: str) -> dict[str, Any] | None:
    """A collective byte-preserved/pinned-evidence scope claim, if one is asserted.

    Exact numeric scopes such as "150 findings in 10 files are independently byte-pinned
    evidence" are generated output and are deliberately not matched as collective claims.
    """
    lower = segment.lower()
    evidence = r"byte-(?:preserved|pinned)\s+evidence"
    if not re.search(evidence, lower):
        return None
    logs_only = bool(re.search(evidence + r"\s+logs?\b", lower))
    if re.search(rf"\bsome\s+findings?\s+(?:are\s+|were\s+)?in\s+{evidence}(?:\s+logs?)?\b", lower):
        return {"quantifier": "some", "logs_only": logs_only, "files_claim": False}
    collective_patterns = (
        rf"\bfindings?\s+(?:are\s+|were\s+)?in\s+{evidence}(?:\s+logs?)?\b",
        rf"\b(?:every|all)\s+finding\s+(?:is|was)\s+in\s+{evidence}(?:\s+logs?)?\b",
        rf"\ball\s+(?:of\s+)?the\s+findings\s+(?:are|were)\s+in\s+{evidence}(?:\s+logs?)?\b",
        rf"\bfindings?\s+(?:are|were)\s+[\"'“”]?only\s+in\s+{evidence}(?:\s+logs?)?\b",
    )
    if any(re.search(pattern, lower) for pattern in collective_patterns):
        return {"quantifier": "collective", "logs_only": logs_only, "files_claim": False}
    if re.search(rf"\bevery\s+file\s+carrying\s+a\s+finding\s+(?:is|was)\s+(?:independently\s+)?{evidence}\b", lower):
        return {"quantifier": "collective", "logs_only": logs_only, "files_claim": True}
    return None


def _count_noun(count: int, singular: str, plural: str | None = None) -> str:
    return f"{count} {singular if count == 1 else (plural or singular + 's')}"


def byte_evidence_scope_problems(
    claim: dict[str, Any],
    observation: dict[str, Any],
    file_evidence: list[dict[str, Any]],
) -> list[str]:
    """Compare a byte-evidence scope claim with independently classified findings."""
    summary = diff_check_scope_summary(file_evidence)
    pinned = summary["byte_pinned_evidence"]
    generated = summary["generator_rendered_markdown"]
    unclassified = summary["unclassified"]
    command = observation["command"]
    if claim["quantifier"] == "some":
        if pinned["finding_count"]:
            return []
        return [
            f"a some-findings byte-evidence scope claim is false for `{command}`: no finding is independently byte-pinned evidence"
        ]

    problems: list[str] = []
    complete = pinned["finding_count"] == summary["finding_count"] and pinned["file_count"] == summary["file_count"]
    if not complete:
        problems.append(
            f"a byte-preserved/pinned-evidence scope claim is false for `{command}`: recomputation classifies "
            f"{pinned['finding_count']} of {summary['finding_count']} findings in {pinned['file_count']} of "
            f"{_count_noun(summary['file_count'], 'file')} as independently byte-pinned evidence, "
            f"{generated['finding_count']} findings in {_count_noun(generated['file_count'], 'file')} as generator-rendered Markdown whitespace, "
            f"and {unclassified['finding_count']} findings in {_count_noun(unclassified['file_count'], 'file')} as not independently classified"
        )
    if claim["logs_only"]:
        non_log_paths = [
            path
            for path in pinned["paths"]
            if not re.search(r"\.(?:log|txt)$", path)
        ]
        if non_log_paths:
            problems.append(
                "a byte-preserved/pinned-evidence-log scope claim is imprecise: byte-pinned non-log files also carry findings: "
                + ", ".join(f"`{path}`" for path in non_log_paths)
            )
    return problems


def diff_check_problems(text: str, root: Path) -> list[str]:
    """Recompute and lint exact `git diff --check` claims in an integration report.

    A blanket positive whitespace claim must be machine-scoped to the report's pinned base/head
    (or an explicit range) and must survive recomputation. A nonzero report must carry the exact
    exit/count it states. A collective claim that findings are byte-preserved or byte-pinned
    evidence (or evidence logs) is checked against independently recognized byte pins and
    generator-rendered provenance; a continuation sentence immediately after the sentence naming
    `git diff --check` is still part of that claim. Explicitly path-scoped commands are outside
    this blanket-range control.
    """
    report_base, report_head = _report_base_and_head(text)
    positive_re = re.compile(r"\b(?:passed|passes|clean|zero whitespace findings|no whitespace findings)\b", re.IGNORECASE)
    negative_re = re.compile(r"\b(?:exits?|fails?|failed|reports?|returns?)\b", re.IGNORECASE)
    problems: list[str] = []
    cache: dict[tuple[str, str], dict[str, Any]] = {}

    def observation(base: str, head: str) -> dict[str, Any]:
        key = (base, head)
        if key not in cache:
            cache[key] = diff_check_observation(root, base, head)
        return cache[key]

    segments = _segments(text)
    for segment in segments:
        if not re.search(r"\bgit\s+diff\s+--check\b", segment, re.IGNORECASE):
            continue
        if _metalinguistic_diff_check(segment) or _explicitly_scoped_diff_command(segment):
            continue
        positive_match = None
        for match in positive_re.finditer(segment):
            if not _near_negation_or_criticism(segment, match.start()):
                positive_match = match
                break
        negative = bool(negative_re.search(segment))
        if positive_match is None and not negative:
            continue
        explicit_base, explicit_head = _explicit_diff_range(segment, report_head)
        base = explicit_base or report_base
        head = explicit_head or report_head
        lower = segment.lower()
        count_match = re.search(r"\b(\d+)\s+(?:trailing[-\s]whitespace\s+|whitespace\s+)?findings?\b", lower)
        exit_match = re.search(r"\bexits?\s+(?:with\s+)?(?:code\s+)?(\d+)\b", lower)
        if base is None or head is None:
            if positive_match is not None:
                problems.append(
                    "a positive `git diff --check` claim is not machine-scoped: pin the report base/head, name an explicit range, or use an explicitly path-scoped command"
                )
            elif count_match or exit_match:
                problems.append("an exact nonzero `git diff --check` claim cannot be recomputed because the report does not pin a base and final head")
            continue
        try:
            observed = observation(base, head)
        except ValueError as exc:
            problems.append(f"the `git diff --check` claim cannot be recomputed: {exc}")
            continue
        if observed["exit_code"] not in (0, 2) or not observed["parse_complete"]:
            problems.append(
                f"the `git diff --check` claim cannot be recomputed cleanly for `{base}..{head}`: exit {observed['exit_code']}, parse_complete={observed['parse_complete']}"
            )
            continue
        if positive_match is not None and not observed["clean"]:
            problems.append(
                f"a blanket positive `git diff --check` claim is false for `{base}..{head}`: the recomputed command exits {observed['exit_code']} "
                f"with {observed['finding_count']} whitespace findings; use exact nonzero scoping or a narrower path-scoped command"
            )
        if negative:
            if observed["clean"]:
                problems.append(f"a nonzero `git diff --check` claim is false for `{base}..{head}`: the recomputed command is clean")
            if exit_match and int(exit_match.group(1)) != int(observed["exit_code"]):
                problems.append(
                    f"the stated `git diff --check` exit code is {observed['exit_code']} for `{base}..{head}`, not {exit_match.group(1)}"
                )
            if count_match and int(count_match.group(1)) != int(observed["finding_count"]):
                problems.append(
                    f"the stated `git diff --check` finding count is {observed['finding_count']} for `{base}..{head}`, not {count_match.group(1)}"
                )

    for index, segment in enumerate(segments):
        scope_claim = _byte_evidence_scope_claim(segment)
        if scope_claim is None:
            continue
        context = segment
        continuation = not re.search(r"\bgit\s+diff\s+--check\b", context, re.IGNORECASE)
        command_context = context
        if continuation:
            if index == 0 or not re.search(r"\bgit\s+diff\s+--check\b", segments[index - 1], re.IGNORECASE):
                continue
            command_context = segments[index - 1]
            context = command_context + " " + segment
        # A metalinguistic command sentence does not launder a fresh assertion in the next
        # sentence; conversely, criticism in the scope sentence itself is still a mention.
        metalinguistic = _metalinguistic_diff_check(segment) if continuation else _metalinguistic_diff_check(context)
        if metalinguistic or _explicitly_scoped_diff_command(command_context):
            continue
        explicit_base, explicit_head = _explicit_diff_range(context, report_head)
        base = explicit_base or report_base
        head = explicit_head or report_head
        if base is None or head is None:
            problems.append(
                "a byte-preserved/pinned-evidence scope claim is not machine-scoped: pin the report base/head or name an explicit range"
            )
            continue
        try:
            observed = observation(base, head)
        except ValueError as exc:
            problems.append(f"the byte-evidence scope claim cannot be recomputed: {exc}")
            continue
        if observed["exit_code"] not in (0, 2) or not observed["parse_complete"]:
            problems.append(
                f"the byte-evidence scope claim cannot be recomputed cleanly for `{base}..{head}`: exit {observed['exit_code']}, parse_complete={observed['parse_complete']}"
            )
            continue
        file_evidence = diff_check_file_origin_evidence(root, observed)
        problems.extend(byte_evidence_scope_problems(scope_claim, observed, file_evidence))
    return sorted(set(problems))


def _run_ids(segment: str) -> list[int]:
    return [int(match.group(1)) for match in _RUN_ID.finditer(segment)]


def _attempt(segment: str) -> int:
    match = _ATTEMPT.search(segment)
    return int(match.group(1)) if match else 1


def _rev_list_count(root: Path, base: str, head: str) -> int | None:
    done = subprocess.run(
        ["git", "-C", str(root), "rev-list", "--count", f"{base}..{head}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        return None
    try:
        return int(done.stdout.strip())
    except ValueError:
        return None


def _focused_batch_claim(segment: str) -> tuple[int, int, int] | None:
    """Return `(passed, failed, match_start)` for a focused/affected-surface pytest result claim.

    The detector is deliberately narrow: it fires only when pytest and a batch/surface word are
    present, so ordinary unit-test counts and hosted validate totals stay outside this control.
    """
    lower = segment.lower()
    if "pytest" not in lower or not any(term in lower for term in ("focused", "affected-surface", "affected surface", "batch")):
        return None
    patterns = (
        re.compile(r"(?P<failed>\d+)\s+failed(?:\s*,\s*|\s+and\s+)(?P<passed>\d+)\s+passed", re.IGNORECASE),
        re.compile(r"(?P<passed>\d+)\s+passed(?:\s*,\s*|\s+and\s+)(?P<failed>\d+)\s+failed", re.IGNORECASE),
    )
    for pattern in patterns:
        match = pattern.search(segment)
        if match:
            return int(match.group("passed")), int(match.group("failed")), match.start()
    passed_only = re.search(r"(?P<passed>\d+)\s+passed\b", segment, re.IGNORECASE)
    if passed_only is None:
        return None
    failed = 0
    zero = re.search(r"\b(?:zero|no)\s+failures?\b", segment, re.IGNORECASE)
    explicit = re.search(r"(?P<failed>\d+)\s+failed\b", segment, re.IGNORECASE)
    if explicit and explicit.start() > passed_only.end():
        failed = int(explicit.group("failed"))
    elif zero:
        failed = 0
    return int(passed_only.group("passed")), failed, passed_only.start()


def focused_batch_report_problems(text: str, root: Path) -> list[str]:
    """Require result-bearing focused-pytest report claims to resolve to the committed manifest.

    This is a report-integration control, not proof that a future integration really committed a
    manifest row before executing it. The temporal half is represented explicitly in each
    schema-3 batch row as execution-pinning provenance; the report half here refuses the older
    failure mode in which a load-bearing total is typed with no batch id or with totals that do
    not match the pinned command's recorded observation.
    """
    try:
        record = focused_manifest.build(root)
    except focused_manifest.ManifestError as exc:
        return [f"cannot read the focused pytest command manifest needed to check report batch claims: {exc}"]
    batches = {str(row["id"]): row for row in record.get("batches") or []}
    cited_ids = [batch_id for batch_id in batches if batch_id in text]
    artifact_ref = (
        "docs/observations/focused-pytest-commands/manifest" in text
        or "focused_pytest_command_manifest.py --print-command" in text
        or "focused-pytest-command-manifest" in text
    )
    problems: list[str] = []
    segments = _segments(text)
    for index, segment in enumerate(segments):
        claim = _focused_batch_claim(segment)
        scan_segment = segment
        if claim is None and index:
            # Reports often put the surface label on one line and the counts on the next:
            # "Focused affected-surface pytest completed:" followed by "23 failed, 551 passed".
            # Treat that adjacent pair as one claim without merging distant parts of the report.
            scan_segment = segments[index - 1] + " " + segment
            claim = _focused_batch_claim(scan_segment)
        if claim is None:
            continue
        segment = scan_segment
        passed, failed, start = claim
        lower = segment.lower()
        critique_markers = (
            "not machine-pinned",
            "not pinned",
            "unpinned",
            "never pinned",
            "no exact file list",
            "no executable manifest",
            "unreconstructed",
            "invent evidence",
            "missing exact test selection",
        )
        if _near_negation_or_criticism(segment, start) or any(marker in lower for marker in critique_markers):
            continue
        if not cited_ids:
            problems.append(
                f"focused pytest batch result {passed} passed/{failed} failed is asserted without citing a committed manifest batch id"
            )
            continue
        if not artifact_ref:
            problems.append(
                "a focused pytest batch result cites no path or print-command control that resolves the batch id to the executable command manifest"
            )
        matches = []
        cited_without_result = []
        cited_with_other_result = []
        for batch_id in cited_ids:
            result = batches[batch_id].get("result_observation")
            if not isinstance(result, dict):
                cited_without_result.append(batch_id)
            elif int(result.get("passed", -1)) == passed and int(result.get("failed", -1)) == failed:
                matches.append(batch_id)
            else:
                cited_with_other_result.append(batch_id)
        if not matches:
            if cited_without_result:
                problems.append(
                    f"focused pytest batch result {passed} passed/{failed} failed cites {sorted(cited_without_result)}, which carries no recorded execution result"
                )
            elif cited_with_other_result:
                problems.append(
                    f"focused pytest batch result {passed} passed/{failed} failed does not match the recorded observation for the cited manifest batch id(s) {sorted(cited_with_other_result)}"
                )
    return sorted(set(problems))


def strict_tail_count_problems(text: str, root: Path) -> list[str]:
    """Recompute a report's strict-ledger tail count at the report's own pinned final head.

    The count is a property of two commits, not of the checkout's moving HEAD. A report that
    names `Final integration head` can therefore be checked long after later lanes descend from
    that head. This control is narrow: it recognizes the report shape used for the strict-red
    horizon bullets and stays silent when a report does not pin both sides of the comparison.
    """
    head_match = re.search(r"(?im)^\s*-\s*Final integration head:\s*`([0-9a-f]{40})`\s*$", text)
    if head_match is None:
        return []
    head = head_match.group(1)
    problems: list[str] = []
    for segment in _segments(text):
        lower = segment.lower()
        if "strict" not in lower or "horizon" not in lower:
            continue
        count_match = re.search(r"\b(\d+)\s+commits?\s+after\s+(?:it|the\s+observation's\s+commit)\b", lower)
        if count_match is None:
            continue
        horizon_match = re.search(r"`([0-9a-f]{7,40})`", segment)
        if horizon_match is None:
            problems.append("a strict-ledger tail count is stated without a recomputable horizon commit")
            continue
        claimed = int(count_match.group(1))
        horizon = horizon_match.group(1)
        actual = _rev_list_count(root, horizon, head)
        if actual is None:
            problems.append(f"the strict-ledger tail count cannot be recomputed from `{horizon}` to the report's final head")
        elif claimed != actual:
            problems.append(
                f"the strict-ledger tail count is {actual} commit(s) from `{horizon}` to the report's final head, not {claimed}"
            )
    return sorted(set(problems))


def wording_problems(text: str, ledger: dict[str, Any], root: Path | None = None) -> list[str]:
    """Semantic precision problems in a report. A control, not a style rule."""
    problems: list[str] = []
    rows = red_attempts(ledger)
    for segment in _segments(text):
        lower = segment.lower()

        vague_patterns = (
            (r"\bsound(?:ly)?(?:\s+[a-z-]+){0,2}\s+(?:integration|preserved|branch|tree|close)\b", "soundness is not an executable validation state"),
            (r"\bintegration\s+(?:is|was|remains)?\s*sound\b", "soundness is not an executable validation state"),
            (r"\bvalidation[- ]green\b", "validation-green is a verdict only the exact completed+success gate can bear"),
            (r"\bclose[- ]ready\b|\bready\s+for\s+close\b", "close readiness must be stated gate by gate, not as a branch adjective"),
            (r"\bclean\s+(?:validation|integration|hosted)\b", "clean is not an executable validation state"),
        )
        for pattern, why in vague_patterns:
            if _positive_match(segment, pattern):
                problems.append(f"vague positive branch characterization: {why}; use exact run status/conclusion and named gates")

        effect = _positive_match(segment, r"\b(?:red|green)\s+in\s+effect\b")
        if effect:
            problems.append(
                "`red/green in effect` is not a hosted-run state: an unfinished run is unfinished, and a finished run has an exact conclusion"
            )

        if re.search(r"\b(?:job|step)\b", lower) and re.search(r"\brun\b", lower):
            promotion = re.search(
                r"\brun\b[^.!?]{0,100}\b(?:is|was|already|therefore|thus|so)\b[^.!?]{0,40}\b(?:red|failure|failed|green|success)\b",
                lower,
            )
            negated_outcome = bool(re.search(r"\b(?:is|was)\s+(?:neither|not|never)\b", promotion.group(0))) if promotion else False
            if promotion and not negated_outcome and not _near_negation_or_criticism(segment, promotion.start()):
                problems.append(
                    "job or step evidence is promoted to a run outcome; name the job/step state separately from the run's status and conclusion"
                )

        specific_run_status = bool(_run_ids(segment)) or bool(
            re.search(r"\b(?:hosted|push-\d+|integration|candidate)\s+run\b|\bthe\s+run\s+(?:is|was|remains|remained)\b", lower)
        )
        if (
            re.search(_UNFINISHED, lower)
            and specific_run_status
            and "gate says" not in lower
            and not _metalinguistic_run_status(segment)
            and not _historical_unfinished_transition(segment)
        ):
            if not _TEMPORAL_BINDING.search(segment):
                problems.append(
                    "an unfinished hosted-run status has no observation time or event; bind it with `as of`, `at the ... check`, or the exact observation"
                )
            creation_time = re.search(r"\bcreated(?:_at)?\b[^.!?]{0,80}\d{4}-\d{2}-\d{2}t", lower)
            observed_timestamp = re.search(r"\bobserv(?:ed|ation)\b[^.!?]{0,100}\d{4}-\d{2}-\d{2}t", lower) or re.search(
                r"\d{4}-\d{2}-\d{2}t[^.!?]{0,100}\bobserv(?:ed|ation)\b",
                lower,
            )
            if creation_time and not observed_timestamp:
                problems.append(
                    "the only timestamp tied to an unfinished status is the run creation time; a creation time is not the observation time or API read time"
                )
            for run_id in _run_ids(segment):
                key = (run_id, _attempt(segment))
                if key in rows:
                    problems.append(
                        f"the committed red ledger already records run {run_id} attempt {key[1]} as finished `{rows[key]['conclusion']}`; "
                        "the unfinished wording contradicts it"
                    )

        completed_means_green = re.search(
            r"\b(?:completed|finished)\b[^.!?]{0,60}\b(?:therefore|thus|so|means|implies|hence)\b[^.!?]{0,40}\b(?:green|success|successful)\b",
            lower,
        ) or re.search(
            r"\b(?:green|success|successful)\b[^.!?]{0,50}\bbecause\b[^.!?]{0,40}\b(?:completed|finished)\b",
            lower,
        )
        if completed_means_green and not _near_negation_or_criticism(segment, completed_means_green.start()):
            problems.append("`completed` alone is not green; the executable gate requires conclusion `success` too")

        # Job successes commonly coexist with a failed run (`history` succeeded while validate
        # failed). Mask those job-local success clauses before deciding whether the run itself
        # is being called successful.
        run_outcome_text = re.sub(
            r"\b(?:history|space|validate)`?\s+(?:job\s+)?(?:succeeded|was\s+successful|success)\b",
            " ",
            lower,
        )
        run_outcome_text = re.sub(r"\b(?:job|step)\b[^,;()]{0,60}\b(?:succeeded|successful|success)\b", " ", run_outcome_text)
        success_patterns = (
            r"\brun\b\s+`?\d{8,}`?\s+(?:attempt\s+\d+\s+)?succeeded\b",
            r"\brun\b\s+`?\d{8,}`?[^.!?]{0,40}\b(?:was|is|ended|concluded|finished)\s+(?:as\s+)?`?(?:successful|success|green)`?\b",
            r"\brun\b\s+`?\d{8,}`?[^.!?]{0,80}\bconclusion\s*`?success`?\b",
            r"\brun\b\s+`?\d{8,}`?[^.!?]{0,50}\bcompleted\s*/\s*success\b",
            r"\b(?:green|successful)\s+(?:hosted\s+)?run\b\s+`?\d{8,}`?",
        )
        success_claim = next(
            (match for pattern in success_patterns if (match := re.search(pattern, run_outcome_text))),
            None,
        )
        if success_claim:
            for run_id in _run_ids(segment):
                key = (run_id, _attempt(segment))
                row = rows.get(key)
                if row is not None and not _near_negation_or_criticism(segment, min(success_claim.start(), len(segment) - 1)):
                    problems.append(
                        f"the committed red ledger records run {run_id} attempt {key[1]} as `{row['conclusion']}`; "
                        "a green/success claim needs a different attempt and its own exact evidence"
                    )
    if re.search(r"\bgit\s+diff\s+--check\b", text, re.IGNORECASE):
        problems.extend(diff_check_problems(text, root or _REPO_ROOT))
    return sorted(set(problems))


def self_test(ledger: dict[str, Any]) -> list[str]:
    """The control must fail its labelled negatives and pass the wording it generates."""
    failures: list[str] = []
    for name, text in (
        ("wave-18 soundness title", WAVE18_SOUNDNESS_CLAIM),
        ("wave-18 red-in-effect sentence", WAVE18_RED_IN_EFFECT_CLAIM),
        (
            "completed-alone-green",
            "Hosted run 12345678 completed, therefore the candidate is green and can be closed.",
        ),
        (
            "unbound-status",
            "Hosted run 12345678 is in_progress.",
        ),
        ("wave-19 creation-time-as-observation", WAVE19_CREATION_TIME_CLAIM),
        ("wave-22 sound-procedural-integration", WAVE22_SOUND_PROCEDURAL_CLAIM),
        ("wave-26 blanket diff-check pass", WAVE26_DIFF_CHECK_FALSE_CLAIM),
        (
            "wave-26 scoped false diff-check pass",
            f"Base: `{WAVE26_BASE}`\nFinal integration head: `{WAVE26_HEAD}`\n\n{WAVE26_DIFF_CHECK_FALSE_CLAIM}",
        ),
        (
            "wave-27 imprecise byte-preserved-evidence-log scope",
            f"Base: `{WAVE27_BASE}`\nFinal integration head: `{WAVE27_HEAD}`\n\n"
            "- **N1 (false `git diff --check` claim)** — I make no blanket clean claim.\n"
            f"{WAVE27_DIFF_CHECK_IMPRECISE_CLAIM}",
        ),
    ):
        if not wording_problems(text, ledger):
            failures.append(f"{name} is not refused")
    generated = "\n".join(canonical_summary(ledger))
    if wording_problems(generated, ledger):
        failures.append("the canonical generated wording does not pass its own control")
    precise = (
        # A hypothetical run the committed ledger does not name: precise, time-bound, job/run-separating
        # wording about an unfinished run is exactly what this control must accept. The wave-18 lane's
        # positive example named real run 47645210443 while it was still in progress; that run has since
        # finished red and been ledgered, so the same sentence is now a ledger contradiction and is
        # pinned as a negative below. A positive example may not name a ledgered run for an unfinished
        # status: by the control's own design that is a contradiction, not a style preference.
        "At the final API check before this report was written, hosted run 99999999999 on head "
        "`aabe389e4964d91ab38764eb3cf306085f792b4f` was status `in_progress`; the `space` job had failed "
        "in the stale-snapshot step and the `validate` job was still running. No run conclusion, red-ledger "
        "entry, hosted green conclusion, soundness claim, or close readiness is inferred from those job states."
    )
    if wording_problems(precise, ledger):
        failures.append("precise time-bound job/run wording is refused")
    ledgered_finished = (
        "Hosted run 47645210443 was status `in_progress` at the final API check before this report was written."
    )
    finished_rows = [row for row in ledger.get("red_runs") or [] if str(row.get("run_id")) == "47645210443"]
    if finished_rows and not wording_problems(ledgered_finished, ledger):
        failures.append("unfinished wording about a run the ledger records as finished is not refused")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--summary", action="store_true", help="print canonical precise wording generated from committed evidence")
    parser.add_argument("--run-block", metavar="FILE", type=Path, help="print exact run wording generated from a hosted-run observation JSON record")
    parser.add_argument("--lint-report", metavar="FILE", type=Path, help="refuse imprecise or contradicted hosted-run wording in FILE")
    parser.add_argument("--diff-check-block", nargs=2, metavar=("BASE", "HEAD"), help="print exact recomputed whitespace wording for a commit range")
    parser.add_argument("--write-diff-check-artifact", action="store_true", help="write the pinned wave-26 diff-check observation artifacts")
    parser.add_argument("--check-diff-check-artifact", action="store_true", help="check the pinned wave-26 diff-check observation artifacts")
    parser.add_argument("--write-wave27-diff-check-artifact", action="store_true", help="write the pinned wave-27 diff-check observation artifacts")
    parser.add_argument("--check-wave27-diff-check-artifact", action="store_true", help="check the pinned wave-27 diff-check observation artifacts")
    parser.add_argument("--self-test", action="store_true", help="the control refuses its labelled negatives")
    args = parser.parse_args(argv)
    if not (args.summary or args.run_block or args.lint_report or args.diff_check_block or args.write_diff_check_artifact or args.check_diff_check_artifact or args.write_wave27_diff_check_artifact or args.check_wave27_diff_check_artifact or args.self_test):
        parser.error("one of --summary, --run-block, --lint-report, --diff-check-block, --write/check-diff-check-artifact, --write/check-wave27-diff-check-artifact, --self-test is required")
    ledger = load_red_ledger(args.root)
    shape = red_ledger_problems(ledger)
    if shape:
        for line in shape:
            print(f"integration-report-wording: REFUSING to read the red ledger: {line}", file=sys.stderr)
        return 2
    status = 0
    if args.summary:
        for sentence in canonical_summary(ledger):
            print(sentence)
    if args.run_block:
        try:
            loaded: Any = json.loads(args.run_block.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError(f"top-level JSON value is {type(loaded).__name__}, not an object")
            for sentence in hosted_run_block(loaded):
                print(sentence)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            print(f"integration-report-wording: REFUSING to render the run block: {exc}", file=sys.stderr)
            status = 2
    if args.diff_check_block:
        try:
            base, head = args.diff_check_block
            observed = diff_check_observation(args.root, base, head)
            evidence = diff_check_file_origin_evidence(args.root, observed)
            print(diff_check_generated_wording(observed, evidence))
        except (OSError, ValueError) as exc:
            print(f"integration-report-wording: REFUSING to render the diff-check block: {exc}", file=sys.stderr)
            status = 2
    if args.write_diff_check_artifact:
        try:
            json_path, md_path = write_diffcheck_artifact(args.root)
            print(f"wrote {json_path.relative_to(args.root)} and {md_path.relative_to(args.root)}")
        except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
            print(f"integration-report-wording: REFUSING to write the diff-check artifact: {exc}", file=sys.stderr)
            status = 2
    if args.check_diff_check_artifact:
        artifact_failures = diffcheck_artifact_problems(args.root)
        if artifact_failures:
            for line in artifact_failures:
                print(f"integration-report-wording: REFUSING: {line}")
            status = 1
        else:
            print("integration-report-wording: wave-26 diff-check artifacts are current and byte-pin scoped")
    if args.write_wave27_diff_check_artifact:
        try:
            json_path, md_path = write_wave27_diffcheck_artifact(args.root)
            print(f"wrote {json_path.relative_to(args.root)} and {md_path.relative_to(args.root)}")
        except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
            print(f"integration-report-wording: REFUSING to write the wave-27 diff-check artifact: {exc}", file=sys.stderr)
            status = 2
    if args.check_wave27_diff_check_artifact:
        artifact_failures = wave27_diffcheck_artifact_problems(args.root)
        if artifact_failures:
            for line in artifact_failures:
                print(f"integration-report-wording: REFUSING: {line}")
            status = 1
        else:
            print("integration-report-wording: wave-27 diff-check artifacts are current and exactly scope byte-pinned evidence beside generator-rendered whitespace")
    if args.self_test:
        failures = self_test(ledger)
        if failures:
            for line in failures:
                print(f"integration-report-wording: self-test fails: {line}")
            status = 1
        else:
            print("integration-report-wording: self-test passes: labelled false precision is refused and generated wording passes")
    if args.lint_report:
        text = args.lint_report.read_text(encoding="utf-8")
        problems = sorted(set(wording_problems(text, ledger) + strict_tail_count_problems(text, args.root) + focused_batch_report_problems(text, args.root)))
        if problems:
            for line in problems:
                print(f"integration-report-wording: REFUSING: {line}")
            status = 1
        else:
            print("integration-report-wording: no imprecise or contradicted hosted-run/strict-tail/diff-check wording detected")
    return status


if __name__ == "__main__":
    sys.exit(main())
