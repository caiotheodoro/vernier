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

    python3 scripts/integration_report_wording.py --summary             # canonical generated wording
    python3 scripts/integration_report_wording.py --run-block FILE      # exact block from an observation record
    python3 scripts/integration_report_wording.py --lint-report FILE    # refuse contradicted/imprecise claims
    python3 scripts/integration_report_wording.py --test-batch-block ID   # exact wording for a manifested pytest batch
    python3 scripts/integration_report_wording.py --self-test           # labelled negatives must fail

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
- a focused or composed pytest pass total with no same-sentence machine-manifest batch id
  carrying that exact recorded result, unless the sentence explicitly carries the missing
  selection as a limitation rather than as executable evidence.

The control is deliberately conservative and small. A report can pass by saying nothing about
hosted runs at all; passing therefore means no detected contradiction or false precision, not
that the report is complete. Completeness remains the integration report author's obligation.
"""

from __future__ import annotations

import argparse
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


_PYTEST_PASS_TOTAL = re.compile(r"\b(?:(\d+)\s+passed|passed\s+(\d+)\s+tests?)\b", re.IGNORECASE)
_PYTEST_SLASH_TOTAL = re.compile(r"\bpass(?:ed|es)?\s+(\d+)\s*/\s*\d+\b|\b(\d+)\s*/\s*\d+\s+passed\b", re.IGNORECASE)
_PYTEST_LIMITATION_MARKERS = (
    "unreconstructed",
    "not executable",
    "non-executable",
    "no exact test selection",
    "exact test selection was not recorded",
    "exact test selections were not recorded",
    "lacks a pinned",
    "lacks an executable",
    "missing exact",
    "not in the manifest",
    "not itself in the manifest",
    "cannot be reconstructed",
    "would invent",
    "invent evidence",
    "inventing historical",
)


def _pytest_pass_totals(segment: str) -> list[int]:
    totals: list[int] = []
    for match in _PYTEST_PASS_TOTAL.finditer(segment):
        raw = match.group(1) or match.group(2)
        if raw is not None:
            totals.append(int(raw))
    for match in _PYTEST_SLASH_TOTAL.finditer(segment):
        raw = match.group(1) or match.group(2)
        if raw is not None:
            totals.append(int(raw))
    return totals


def focused_pytest_reporting_problems(text: str, manifest_record: dict[str, Any]) -> list[str]:
    """Refuse pytest pass totals that are not pinned to a manifest batch or bounded as missing.

    This is deliberately a reporting control, not a test runner. It does not infer that a
    manifest-recorded pass is validation; it only refuses the recurrence of the wave-25 N1
    defect in which an integration report carried a bare composed-batch total with no executable
    selection a reader could run or audit.
    """
    problems: list[str] = []
    batches = [row for row in manifest_record.get("batches", []) if isinstance(row, dict)]
    for segment in _segments(text):
        lower = segment.lower()
        mentions_manifest_batch = any(str(batch.get("id")) in segment for batch in batches)
        if "pytest" not in lower and not mentions_manifest_batch:
            continue
        totals = _pytest_pass_totals(segment)
        if not totals:
            continue
        if any(marker in lower for marker in _PYTEST_LIMITATION_MARKERS):
            continue
        for claimed in totals:
            matching: list[str] = []
            named: list[str] = []
            for batch in batches:
                batch_id = str(batch.get("id"))
                if batch_id not in segment:
                    continue
                named.append(batch_id)
                result = batch.get("result_observation")
                if isinstance(result, dict) and result.get("passed") == claimed and result.get("failed") == 0:
                    matching.append(batch_id)
            if matching:
                continue
            if named:
                problems.append(
                    f"the pytest pass total {claimed} does not equal the zero-failure recorded observation of the named manifest batch(es) {sorted(set(named))}"
                )
            else:
                problems.append(
                    f"the pytest pass total {claimed} has no same-sentence machine-manifest batch id; pin the batch id or state the missing exact selection as a limitation"
                )
    return sorted(set(problems))


def load_current_focused_manifest(root: Path) -> dict[str, Any]:
    """The current generated focused-command manifest, or a refusal to use stale provenance."""
    problems = focused_manifest.check(root)
    if problems:
        raise ValueError("focused pytest command manifest is not current: " + "; ".join(problems))
    return focused_manifest.build(root)


def focused_batch_block(record: dict[str, Any], batch_id: str) -> list[str]:
    """Copyable report wording for one manifested pytest batch, with provenance and limits."""
    batch = next((row for row in record.get("batches", []) if row.get("id") == batch_id), None)
    if batch is None:
        raise ValueError(f"no focused pytest manifest batch id {batch_id!r}")
    command = batch["command"]
    lines = [
        f"Focused pytest batch `{batch_id}` is pinned in `{focused_manifest.OUT_JSON}`; its canonical command from the repository root is `{command['shell']}`."
    ]
    composition = batch.get("integration_composition")
    if isinstance(composition, dict):
        lines.append(
            f"The batch is an integration-composed `{composition['type']}` selection over `{composition['base_commit']}..{composition['head_commit']}`, "
            "mechanically verified against git. It is not the integration's unrecorded historical invocation."
        )
    result = batch.get("result_observation")
    if isinstance(result, dict):
        provenance = str(result.get("command_provenance", ""))
        if provenance:
            provenance = provenance[0].upper() + provenance[1:]
            if not provenance.endswith((".", "!", "?")):
                provenance += "."
        lines.append(
            f"Recorded observation for `{batch_id}`: {result['passed']} passed, {result['failed']} failed, attributed to `{result['source']}` "
            f"({result.get('scope', 'scope not recorded')}). {provenance} "
            "This is a focused internal-consistency result, not the full suite, hosted validation, rehearsal evidence, or close evidence."
        )
    else:
        lines.append(
            f"No execution result is recorded for `{batch_id}` in the manifest; the command must be run and separately recorded before any pass claim is made."
        )
    return lines


def wording_problems(text: str, ledger: dict[str, Any]) -> list[str]:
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
    fake_manifest = {
        "batches": [
            {
                "id": "integration-composed-example",
                "result_observation": {"passed": 410, "failed": 0, "source": "self-test", "scope": "labelled control example"},
            }
        ]
    }
    unmanifested_pytest = "Integration ran the focused composed pytest batch: 410 passed."
    if not focused_pytest_reporting_problems(unmanifested_pytest, fake_manifest):
        failures.append("an unmanifested composed pytest pass total is not refused")
    manifested_pytest = "Recorded observation for `integration-composed-example`: 410 passed, 0 failed, attributed to `self-test`."
    if focused_pytest_reporting_problems(manifested_pytest, fake_manifest):
        failures.append("a same-sentence manifest-pinned pytest observation is refused")
    bounded_pytest = "The historical composed pytest claim of 410 passed is not executable because no exact test selection was recorded; reconstructing it would invent evidence."
    if focused_pytest_reporting_problems(bounded_pytest, fake_manifest):
        failures.append("an explicitly unreconstructed historical pytest limitation is refused")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--summary", action="store_true", help="print canonical precise wording generated from committed evidence")
    parser.add_argument("--run-block", metavar="FILE", type=Path, help="print exact run wording generated from a hosted-run observation JSON record")
    parser.add_argument("--lint-report", metavar="FILE", type=Path, help="refuse imprecise or contradicted hosted-run wording in FILE")
    parser.add_argument("--test-batch-block", metavar="ID", help="print exact report wording for a machine-manifested focused pytest batch")
    parser.add_argument("--self-test", action="store_true", help="the control refuses its labelled negatives")
    args = parser.parse_args(argv)
    if not (args.summary or args.run_block or args.lint_report or args.self_test or args.test_batch_block):
        parser.error("one of --summary, --run-block, --lint-report, --self-test, --test-batch-block is required")
    ledger = load_red_ledger(args.root)
    shape = red_ledger_problems(ledger)
    if shape:
        for line in shape:
            print(f"integration-report-wording: REFUSING to read the red ledger: {line}", file=sys.stderr)
        return 2
    status = 0
    focused_record: dict[str, Any] | None = None
    if args.lint_report or args.test_batch_block:
        try:
            focused_record = load_current_focused_manifest(args.root)
        except ValueError as exc:
            print(f"integration-report-wording: REFUSING to use focused-test provenance: {exc}", file=sys.stderr)
            return 2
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
    if args.test_batch_block:
        try:
            assert focused_record is not None
            for sentence in focused_batch_block(focused_record, args.test_batch_block):
                print(sentence)
        except ValueError as exc:
            print(f"integration-report-wording: REFUSING to render the test batch block: {exc}", file=sys.stderr)
            status = 2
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
        assert focused_record is not None
        problems = sorted(set(wording_problems(text, ledger) + strict_tail_count_problems(text, args.root) + focused_pytest_reporting_problems(text, focused_record)))
        if problems:
            for line in problems:
                print(f"integration-report-wording: REFUSING: {line}")
            status = 1
        else:
            print("integration-report-wording: no imprecise or contradicted hosted-run/strict-tail wording detected")
    return status


if __name__ == "__main__":
    sys.exit(main())
