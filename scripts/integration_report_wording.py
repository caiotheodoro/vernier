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
    python3 scripts/integration_report_wording.py --lint-report FILE    # refuse contradicted/imprecise claims
    python3 scripts/integration_report_wording.py --self-test           # labelled negatives must fail

`--summary` is generated from committed artifacts where it quotes counts: the latest red-ledger
observation in `docs/CI-RED-HISTORY.json` and the executable green gate in
`scripts/close_endgame.py`. It never treats the ledger as a live GitHub observation. Its first
sentence is explicitly time-bounded, and it says what the observation cannot cover.

`--lint-report` refuses four semantic classes:

- vague positive branch verdicts such as "sound integration", "soundly preserved",
  "validation-green" or "close-ready" when they stand in for exact gate/run states;
- "red in effect" or "green in effect", and job/step evidence promoted to a run conclusion;
- an unfinished status (`in_progress`, `queued`, `waiting`, `pending`) stated with no
  observation time or event, the defect that makes a status sentence go stale silently;
- a claim contradicted by the committed red ledger, such as calling a ledgered attempt 1 red
  run successful or still unfinished. A newer outside observation may add evidence, but it may
  not contradict the immutable committed row without explaining that it is a later attempt.

The control is deliberately conservative and small. A report can pass by saying nothing about
hosted runs at all; passing therefore means no detected contradiction or false precision, not
that the report is complete. Completeness remains the integration report author's obligation.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, cast

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import close_endgame as ce  # noqa: E402

CI_RED = "docs/CI-RED-HISTORY.json"

# Verbatim risky wording from `/home/ubuntu/repos/hillclimb-notes/w18-reports/vernier-integration.md`.
# It is a labelled negative, carried openly so the control demonstrates what it refuses.
WAVE18_SOUNDNESS_CLAIM = "Status: incomplete — sound integration pushed through `aabe389`; close blocked before snapshots by external Zenodo unavailability"
WAVE18_RED_IN_EFFECT_CLAIM = (
    "The true push-1 run `47645210443` was still in progress when the availability blocker was last evaluated. "
    "It is already red in effect because its `space` job failed in the expected stale-snapshot step, "
    "but it must not be ledgered as finished until the hosted run actually finishes."
)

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
    """Lines and sentences, the units in which a temporal qualification normally applies."""
    segments: list[str] = []
    for line in text.splitlines():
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


def _run_ids(segment: str) -> list[int]:
    return [int(match.group(1)) for match in _RUN_ID.finditer(segment)]


def _attempt(segment: str) -> int:
    match = _ATTEMPT.search(segment)
    return int(match.group(1)) if match else 1


def wording_problems(text: str, ledger: dict[str, Any]) -> list[str]:
    """Semantic precision problems in a report. A control, not a style rule."""
    problems: list[str] = []
    rows = red_attempts(ledger)
    for segment in _segments(text):
        lower = segment.lower()

        vague_patterns = (
            (r"\bsound(?:ly)?\s+(?:integration|preserved|branch|tree|close)\b", "soundness is not an executable validation state"),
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
            if promotion and not _near_negation_or_criticism(segment, promotion.start()):
                problems.append(
                    "job or step evidence is promoted to a run outcome; name the job/step state separately from the run's status and conclusion"
                )

        specific_run_status = bool(_run_ids(segment)) or bool(
            re.search(r"\b(?:hosted|push-\d+|integration|candidate)\s+run\b|\bthe\s+run\s+(?:is|was|remains|remained)\b", lower)
        )
        if re.search(_UNFINISHED, lower) and specific_run_status and "gate says" not in lower:
            if not _TEMPORAL_BINDING.search(segment):
                problems.append(
                    "an unfinished hosted-run status has no observation time or event; bind it with `as of`, `at the ... check`, or the exact observation"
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
    parser.add_argument("--lint-report", metavar="FILE", type=Path, help="refuse imprecise or contradicted hosted-run wording in FILE")
    parser.add_argument("--self-test", action="store_true", help="the control refuses its labelled negatives")
    args = parser.parse_args(argv)
    if not (args.summary or args.lint_report or args.self_test):
        parser.error("one of --summary, --lint-report, --self-test is required")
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
        problems = wording_problems(text, ledger)
        if problems:
            for line in problems:
                print(f"integration-report-wording: REFUSING: {line}")
            status = 1
        else:
            print("integration-report-wording: no imprecise or contradicted hosted-run wording detected")
    return status


if __name__ == "__main__":
    sys.exit(main())
