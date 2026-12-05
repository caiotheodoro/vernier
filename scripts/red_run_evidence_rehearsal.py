"""Rehearse the evidence handling of red hosted run 47548913490 in scratch, never in the real ledgers.

The fifteenth integration's push-1 head had a completed red hosted run when the independent
verifier read it. The integration still has to make the real run-record and red-ledger records;
this script must not do that for it. It reads one committed input excerpt
(`docs/observations/red-run-47548913490/rehearsal-input.json`), walks the production semantics
against synthetic snapshots and scratch git objects, and writes a dated rehearsal packet:

    python3 scripts/red_run_evidence_rehearsal.py --write   # rewrite the packet
    python3 scripts/red_run_evidence_rehearsal.py --check   # the committed packet is this rehearsal
    python3 scripts/red_run_evidence_rehearsal.py --lint-report FILE  # wording control, exit 1 on a problem

What is rehearsed:

- the run-record judgement refuses to close the red head, while still rendering the run as data;
- the append-only red ledger gains run 47548913490 once, does not duplicate it, and would keep a
  red first attempt beside a hypothetical later green attempt rather than rewriting it;
- a scratch branch chronology can keep the real push-1 commit visible beside synthetic later green
  pushes, with the synthetic parts labelled as synthetic;
- final-report wording carries the verifier's failure split and does not call the push-1 redness
  wholly expected, green, erased, or irrelevant.

What this is not. It does not read GitHub, write `docs/CI-RUNS.*`, write
`docs/CI-RED-HISTORY.*`, decide whether the integration is ready, or certify a final report. The
two future runs and two future commits in the chronology are synthetic placeholders inside a
scratch repository. The real records are the integration's to make after the real runs finish.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ci_record_close as close  # noqa: E402
import ci_red_history as red  # noqa: E402
import close_runs  # noqa: E402
import observe_ci_runs as observe  # noqa: E402

INPUT = "docs/observations/red-run-47548913490/rehearsal-input.json"
OUT_JSON = "docs/RED-RUN-47548913490-EVIDENCE-REHEARSAL.json"
OUT_MD = "docs/RED-RUN-47548913490-EVIDENCE-REHEARSAL.md"
SCHEMA = "vernier.red_run_evidence_rehearsal.v1"
EXPECTED_RUN_ID = 47548913490
EXPECTED_HEAD = "490041b0b7aa9f78979384e882a399b1b24145dc"
EXPECTED_BRANCH = "hillclimb/w15-integrated-vernier"
# Deliberately outside the range of the real hosted runs discussed here. They exist only in the
# scratch chronology, so a future real run id can never be confused with them.
SYNTHETIC_CANDIDATE_RUN_ID = 990000000001
SYNTHETIC_CLOSED_RUN_ID = 990000000002


class RehearsalError(Exception):
    pass


def load_input(root: Path) -> dict[str, Any]:
    path = root / INPUT
    if not path.is_file():
        raise RehearsalError(f"{INPUT} is missing")
    found = json.loads(path.read_text())
    if not isinstance(found, dict) or found.get("schema") != "vernier.red_run_rehearsal_input.v1":
        raise RehearsalError(f"{INPUT}: schema is not vernier.red_run_rehearsal_input.v1")
    return found


def input_problems(found: dict[str, Any]) -> list[str]:
    """Why the committed excerpt cannot be the input to this exact rehearsal."""
    problems: list[str] = []
    run = found.get("run") or {}
    expected = {
        "id": EXPECTED_RUN_ID,
        "head_sha": EXPECTED_HEAD,
        "head_branch": EXPECTED_BRANCH,
        "status": "completed",
        "conclusion": "failure",
        "run_attempt": 1,
    }
    for key, want in expected.items():
        if run.get(key) != want:
            problems.append(f"run.{key} is {run.get(key)!r}, not {want!r}")
    if run.get("previous_attempt_url") is not None:
        problems.append("run.previous_attempt_url is not null for a first attempt")
    jobs = found.get("jobs") or []
    names = sorted(str(job.get("name")) for job in jobs)
    if names != ["history", "space", "validate"]:
        problems.append(f"the jobs are {names}, not history/space/validate")
    conclusions = {str(job.get("name")): job.get("conclusion") for job in jobs}
    if conclusions != {"history": "success", "space": "failure", "validate": "failure"}:
        problems.append(f"the job conclusions are {conclusions}")
    if any(job.get("run_id") != EXPECTED_RUN_ID for job in jobs):
        problems.append("a job row belongs to another run")
    groups = ((found.get("verifier_report") or {}).get("failure_groups") or {})
    split = [
        int(groups.get("expected_pre_close_snapshot_availability") or 0),
        int(groups.get("real_generated_artifact_waiver_owner_package") or 0),
        int(groups.get("real_clean_environment_close_head_settlement") or 0),
    ]
    if sum(split) != int(groups.get("validate_total_failed") or -1):
        problems.append("the verifier's validate failure split does not sum to its total")
    quotes = "\n".join(str(q) for q in (found.get("verifier_report") or {}).get("quotes") or [])
    for needle in ("completed / failure", "not** only expected snapshot staleness", "Three real generated-artifact failures", "One real clean-environment failure"):
        if needle not in quotes:
            problems.append(f"the verifier excerpt does not carry {needle!r}")
    # The failure counts are not trusted because they are present in the JSON. Each must be
    # carried by the verbatim verifier excerpts themselves.
    count_by_word = {"four": 4, "three": 3, "one": 1}
    for word, key in (
        ("Four", "expected_pre_close_snapshot_availability"),
        ("Three", "real_generated_artifact_waiver_owner_package"),
        ("One", "real_clean_environment_close_head_settlement"),
    ):
        if int(groups.get(key) or -1) != count_by_word[word.lower()]:
            problems.append(f"the verifier group {key} does not match its fixed word mapping")
        if not re.search(rf"\b{word} .*failures?", quotes):
            problems.append(f"the verifier excerpts do not carry the {word.lower()}-failure group")
    validate_counts = re.search(r"`validate`: failure, `(\d+) failed, (\d+) passed, (\d+) skipped`", quotes)
    if validate_counts is None:
        problems.append("the verifier excerpts do not carry the validate failed/passed/skipped counts")
    else:
        for index, key in enumerate(("validate_total_failed", "validate_total_passed", "validate_total_skipped"), start=1):
            if int(groups.get(key) or -1) != int(validate_counts.group(index)):
                problems.append(f"the verifier group {key} is not the count in the excerpt")
    if str(run.get("updated_at")) > str(found.get("fetched_at")):
        problems.append("the input was fetched before the run's last update")
    return problems


def _jobs(found: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "name": job.get("name"),
            "status": job.get("status"),
            "conclusion": job.get("conclusion"),
            "steps": [
                {"name": step.get("name"), "conclusion": step.get("conclusion")}
                for step in job.get("steps") or []
            ],
        }
        for job in sorted(found.get("jobs") or [], key=lambda j: str(j.get("name")))
    ]


def recorded_run(found: dict[str, Any]) -> dict[str, Any]:
    """The API excerpt in the shape `docs/CI-RUNS.json` gives a run."""
    row = red._as_recorded(found["run"], _jobs(found))
    row["pull_requests"] = []
    return row


def synthetic_snapshot(found: dict[str, Any]) -> dict[str, Any]:
    """A one-branch run-record-shaped snapshot. It is in memory only and is never written."""
    run = found["run"]
    branch, sha = str(run["head_branch"]), str(run["head_sha"])
    row = recorded_run(found)
    api_row = dict(run, head_branch=branch)
    return {
        "schema": "vernier.ci_runs/1",
        "repository": found["repository"],
        "workflow": found["workflow"],
        "runs_per_branch": 10,
        "observed_at": found["fetched_at"],
        "unfiltered_listing": {"http_status": 200, "pages_read": 1, "runs_read": 1, "total_runs": 1, "added": []},
        "remote_heads": {
            "http_status": 200,
            "push_filter": ["main", "sprint/**", "hillclimb/**", "integration/**", "release/**"],
            "contained_in": {"branch": branch, "head_sha": sha},
            "heads": [
                {
                    "branch": branch,
                    "head_sha": sha,
                    "runs_for_head": [api_row],
                    "runs_http_status": 200,
                    "ancestor_of_containing_head": True,
                    "push_filter_matches": True,
                }
            ],
        },
        "branches": {branch: {"http_status": 200, "total_runs": 1, "runs": [row]}},
    }


def rehearse_run_record(found: dict[str, Any]) -> dict[str, Any]:
    snapshot = synthetic_snapshot(found)
    branch, sha = str(found["run"]["head_branch"]), str(found["run"]["head_sha"])
    refusal = close.green_run_reasons(snapshot, branch, sha)
    rendered = observe.render(snapshot)
    required_in_render = [str(EXPECTED_RUN_ID), sha[:12], "failure", "the built Space is the bytes the publish plan names", "Run make validate"]
    missing = [needle for needle in required_in_render if needle not in rendered]
    return {
        "close_refusal_reasons": refusal,
        "red_head_is_refused_for_close": any("not green is not closed" in reason for reason in refusal),
        "rendered_run_record_page_carries": required_in_render,
        "render_missing": missing,
        "snapshot_is_memory_only": True,
    }


def rehearse_ledger(found: dict[str, Any]) -> dict[str, Any]:
    snapshot = synthetic_snapshot(found)
    ledger = red.empty_ledger()
    added = red.update(ledger, snapshot)
    errors_before, missing_before = red.snapshot_errors(ledger, snapshot)
    duplicate_added = red.update(ledger, snapshot)
    entry = next((r for r in ledger["red_runs"] if int(r["run_id"]) == EXPECTED_RUN_ID), None)
    rendered = red.render(ledger)
    required_sentences = [sentence for sentence in red.REQUIRED_SENTENCES if sentence in rendered]

    # Attempt semantics control, explicitly hypothetical: if GitHub ever reruns the same run and
    # the newer attempt is green, `update` may append that attempt beside the red one. It may not
    # rewrite the first attempt's failure.
    rerun_snapshot = json.loads(json.dumps(snapshot))
    branch = str(found["run"]["head_branch"])
    rerun = rerun_snapshot["branches"][branch]["runs"][0]
    rerun["attempt"] = 2
    rerun["conclusion"] = "success"
    rerun["jobs"] = None
    added_by_hypothetical = red.update(ledger, rerun_snapshot)
    entry_after: dict[str, Any] = next((r for r in ledger["red_runs"] if int(r["run_id"]) == EXPECTED_RUN_ID), {})
    contradiction_snapshot = json.loads(json.dumps(snapshot))
    contradiction_snapshot["branches"][branch]["runs"][0]["conclusion"] = "success"
    contradiction_errors, contradiction_missing = red.snapshot_errors(ledger, contradiction_snapshot)
    return {
        "first_update_added": added,
        "second_update_added": duplicate_added,
        "snapshot_errors_after_update": errors_before,
        "snapshot_missing_after_update": missing_before,
        "entry": {
            "run_id": entry.get("run_id") if entry else None,
            "attempt": entry.get("attempt") if entry else None,
            "conclusion": entry.get("conclusion") if entry else None,
            "head_sha": entry.get("head_sha") if entry else None,
            "branch": entry.get("branch") if entry else None,
            "failed_steps": {job["name"]: job["failed_steps"] for job in (entry or {}).get("jobs") or []},
        },
        "required_sentences_present": required_sentences,
        "page_carries_run": str(EXPECTED_RUN_ID) in rendered,
        "hypothetical_later_green_attempt": {
            "label": "HYPOTHETICAL control only; the input run is attempt 1 and no later attempt is asserted",
            "added_by_update": added_by_hypothetical,
            "red_attempt_kept": entry_after.get("attempt") == 1 and entry_after.get("conclusion") == "failure",
            "other_attempts": entry_after.get("other_attempts") or [],
        },
        "contradictory_same_attempt_is_detected": bool(contradiction_errors) and not contradiction_missing,
        "contradiction_errors": contradiction_errors,
    }


def _when(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


def _scratch_git(cwd: Path, *args: str, env_times: dict[str, str] | None = None) -> str:
    env = {
        "PATH": "/usr/bin:/bin:/usr/local/bin",
        "HOME": str(cwd),
        "GIT_AUTHOR_NAME": "red-run rehearsal",
        "GIT_AUTHOR_EMAIL": "red-run-rehearsal@example.invalid",
        "GIT_COMMITTER_NAME": "red-run rehearsal",
        "GIT_COMMITTER_EMAIL": "red-run-rehearsal@example.invalid",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        **(env_times or {}),
    }
    done = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RehearsalError(f"git {' '.join(args)} failed in scratch: {done.stderr.strip()}")
    return done.stdout.strip()


def _synthetic_commit(scratch: Path, parent: str, subject: str, when: datetime) -> str:
    tree = _scratch_git(scratch, "rev-parse", f"{parent}^{{tree}}")
    stamp = when.strftime("%Y-%m-%dT%H:%M:%SZ")
    env = {"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
    return _scratch_git(scratch, "commit-tree", tree, "-p", parent, "-m", subject, env_times=env)


def rehearse_branch_chronology(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    """Place the real red push-1 commit before synthetic green push-2/push-3 commits in scratch."""
    run = found["run"]
    branch, sha = str(run["head_branch"]), str(run["head_sha"])
    created = _when(str(run["created_at"]))
    with tempfile.TemporaryDirectory(prefix="vernier-red-run-chronology-") as tmp:
        scratch = Path(tmp)
        _scratch_git(scratch, "init", "-q")
        fetched = _scratch_git(scratch, "fetch", "-q", str(root), sha)
        if fetched:
            raise RehearsalError(f"unexpected output from scratch fetch: {fetched}")
        candidate_at = created + timedelta(minutes=45)
        closed_at = created + timedelta(minutes=75)
        candidate = _synthetic_commit(scratch, sha, "SYNTHETIC push-2 candidate for red-run chronology rehearsal", candidate_at)
        closed = _synthetic_commit(scratch, candidate, "SYNTHETIC push-3 closed head for red-run chronology rehearsal", closed_at)
        _scratch_git(scratch, "update-ref", "refs/heads/scratch", closed)
        _scratch_git(scratch, "symbolic-ref", "HEAD", "refs/heads/scratch")
        ledger = red.empty_ledger()
        red.update(ledger, synthetic_snapshot(found))
        observed_at = (created + timedelta(minutes=90)).strftime("%Y-%m-%dT%H:%M:%SZ")
        ledger[red.OBSERVATIONS].append(
            {
                "observed_at": observed_at,
                "taken_at_commit": closed,
                red.LATER_ATTEMPTS: [],
                "runs_since_previous_observation": {
                    "runs": [
                        {
                            "run_id": SYNTHETIC_CANDIDATE_RUN_ID,
                            "head_sha": candidate,
                            "branch": branch,
                            "attempt": 1,
                            "state": "success",
                        },
                        {
                            "run_id": SYNTHETIC_CLOSED_RUN_ID,
                            "head_sha": closed,
                            "branch": branch,
                            "attempt": 1,
                            "state": "success",
                        },
                    ]
                },
            }
        )
        chronology = red.chronology(scratch, ledger, branch, rev=closed)
        text = red.chronology_text(chronology)
        # Raises, and so leaves no packet at all, unless the real push-1 commit is the candidate's ancestor.
        _scratch_git(scratch, "merge-base", "--is-ancestor", sha, candidate)
        red_head_is_ancestor = True
    return {
        "real_red_head_is_ancestor_of_synthetic_candidate": red_head_is_ancestor,
        "synthetic_objects_labelled": {
            "candidate_run_id": SYNTHETIC_CANDIDATE_RUN_ID,
            "closed_run_id": SYNTHETIC_CLOSED_RUN_ID,
            "candidate_commit": candidate,
            "closed_commit": closed,
        },
        "held_red_runs": [row["run_id"] for row in chronology["runs"]],
        "green_runs_listed": chronology["green_runs_listed"],
        "green_on_another_attempt": chronology["green_on_another_attempt"],
        "runs_out_of_order": chronology["runs_whose_head_does_not_descend_from_the_head_before"],
        "chronology_text": text,
        "scratch_repository_removed": not scratch.exists(),
    }


def rehearse_order_model() -> dict[str, Any]:
    """The production close-order model under the facts relevant here: push-1 red, push-2 green."""
    order = next(order for name, _what, order in close_runs.EXECUTIONS if name == "no-red-candidate")
    walked = close_runs.walk(order)
    red_events = [event for event in order if isinstance(event, close_runs.RunEnds) and event.conclusion != close_runs.SUCCESS]
    green_events = [event for event in order if isinstance(event, close_runs.RunEnds) and event.conclusion == close_runs.SUCCESS]
    return {
        "execution": "no-red-candidate",
        "violations": walked.violations,
        "pushes": walked.pushes,
        "owed_after_the_order": walked.owed,
        "red_run_endings": [{"push": event.push, "conclusion": event.conclusion} for event in red_events],
        "green_run_endings": [{"push": event.push, "conclusion": event.conclusion} for event in green_events],
        "push_1_is_the_red_intermediate": [event.push for event in red_events] == ["push-1"],
    }


def sample_final_report_wording(found: dict[str, Any]) -> str:
    run = found["run"]
    groups = found["verifier_report"]["failure_groups"]
    return (
        f"Hosted run {run['id']} on push-1 head `{run['head_sha']}` concluded `failure` on attempt "
        f"{run['run_attempt']}. The redness is not solely expected snapshot staleness: the independent verifier "
        f"divides the validate job's {groups['validate_total_failed']} failures into "
        f"{groups['expected_pre_close_snapshot_availability']} expected pre-close snapshot/availability failures, "
        f"{groups['real_generated_artifact_waiver_owner_package']} real generated-artifact failures in the waiver owner package, "
        f"and {groups['real_clean_environment_close_head_settlement']} real clean-environment failure in the close-head settlement rehearsal; "
        "the verifier also records the `space` job as failure and `history` as success. The final report must keep this run visible "
        "as a red intermediate in the run record (`docs/CI-RUNS.*`) and the red-run ledger (`docs/CI-RED-HISTORY.*`); "
        "a later green candidate or closed-head run does not rewrite attempt 1. No commit records its own run: "
        "the newest closed head's run remains owed until a descendant run-record retake settles it."
    )


def final_report_wording_problems(text: str, found: dict[str, Any]) -> list[str]:
    """Semantic problems in wording about this red run. A control, not a style rule."""
    run = found["run"]
    lower = text.lower()
    problems: list[str] = []
    required = [
        (str(run["id"]) in text, "the exact run id is absent"),
        (str(run["head_sha"]) in text or str(run["head_sha"])[:12] in text, "the push-1 head commit is absent"),
        ("push-1" in lower, "the run is not placed at push-1"),
        ("failure" in lower, "the run's failure conclusion is absent"),
        ("not solely expected" in lower or "not only expected" in lower, "the wording does not reject the claim that the redness was only expected"),
        (re.search(r"\b(four|4)\s+expected\b", lower) is not None, "the four expected snapshot/availability failures are absent"),
        (re.search(r"\b(three|3)\s+real\s+generated-artifact\b", lower) is not None, "the three real generated-artifact failures are absent"),
        (re.search(r"\b(one|1)\s+real\s+clean-environment\b", lower) is not None, "the one real clean-environment failure is absent"),
        ("run record" in lower or "docs/ci-runs" in lower, "the run record is not named"),
        ("red-run ledger" in lower or "docs/ci-red-history" in lower, "the red-run ledger is not named"),
        ("does not rewrite attempt 1" in lower or "attempt 1" in lower and "rewrite" in lower, "attempt-1 immutability is absent"),
        ("no commit records its own run" in lower, "the closed-head self-reference limit is absent"),
    ]
    problems += [message for holds, message in required if not holds]
    forbidden = [
        (r"failed\s+(only|solely)\s+because", "says the run failed only because of the expected snapshot state"),
        (r"\ball\s+(of\s+the\s+)?(eight|8)\s+failures\s+(were|are)\s+expected\b", "says all eight validate failures were expected"),
        (r"\bentirely\s+expected\b", "says the redness was entirely expected"),
        (r"\ba\s+(linear\s+)?chain\s+of\s+green\s+commits\b", "describes the branch as a chain of green commits"),
        (rf"run\s+{run['id']}\s+[^\n.]{{0,80}}\bsuccess\b", "calls the red run a success"),
        (r"\bno\s+longer\s+matters\b", "erases the red attempt because of a later state"),
        (r"\berased\s+by\s+the\s+green\b", "says a later green run erases the red one"),
    ]
    problems += [message for pattern, message in forbidden if re.search(pattern, lower)]
    return sorted(set(problems))


def rehearse_final_report_wording(found: dict[str, Any]) -> dict[str, Any]:
    sample = sample_final_report_wording(found)
    refused = {
        "all-expected": (
            f"Run {found['run']['id']} failed only because the snapshots are stale; all 8 failures were expected. "
            "The later green run means the branch is a chain of green commits."
        ),
        "greenwashed": f"Hosted run {found['run']['id']} on push-1 ended success after the fixes.",
        "attempt-erased": sample + " If the run is rerun green, the first red attempt no longer matters.",
    }
    return {
        "sample_wording": sample,
        "sample_problems": final_report_wording_problems(sample, found),
        "refused_examples": [
            {"name": name, "text": text, "problems": final_report_wording_problems(text, found)}
            for name, text in refused.items()
        ],
        "control_is_semantic_not_style": True,
    }


def rehearse(root: Path) -> dict[str, Any]:
    found = load_input(root)
    problems = input_problems(found)
    if problems:
        raise RehearsalError("the rehearsal input is inconsistent: " + "; ".join(problems))
    digest = hashlib.sha256((root / INPUT).read_bytes()).hexdigest()
    run_record = rehearse_run_record(found)
    ledger = rehearse_ledger(found)
    order = rehearse_order_model()
    chronology = rehearse_branch_chronology(root, found)
    wording = rehearse_final_report_wording(found)
    checks = {
        "run-record refuses the red head for close": run_record["red_head_is_refused_for_close"] and not run_record["render_missing"],
        "ledger adds the run exactly once": ledger["first_update_added"] == [EXPECTED_RUN_ID] and ledger["second_update_added"] == [],
        "ledger and record agree after the rehearsal update": not ledger["snapshot_errors_after_update"] and not ledger["snapshot_missing_after_update"],
        "the red first attempt is immutable in the hypothetical rerun control": ledger["hypothetical_later_green_attempt"]["red_attempt_kept"],
        "a contradictory same attempt is detected": ledger["contradictory_same_attempt_is_detected"],
        "the order model leaves only push-3 owed": order["owed_after_the_order"] == ["push-3"] and not order["violations"],
        "the scratch chronology keeps the red run visible beside synthetic green runs": chronology["held_red_runs"] == [EXPECTED_RUN_ID] and chronology["green_runs_listed"] == [SYNTHETIC_CANDIDATE_RUN_ID, SYNTHETIC_CLOSED_RUN_ID],
        "the sample final-report wording passes its own control": wording["sample_problems"] == [],
        "each refused wording example is refused": all(example["problems"] for example in wording["refused_examples"]),
    }
    return {
        "schema": SCHEMA,
        "status": "scratch rehearsal only; not a run record, not a red-ledger observation, not an integration close record",
        "input": {
            "path": INPUT,
            "sha256": digest,
            "fetched_at": found["fetched_at"],
            "verifier_report_sha256": found["verifier_report"]["sha256"],
        },
        "subject": {
            "run_id": EXPECTED_RUN_ID,
            "branch": EXPECTED_BRANCH,
            "push": "push-1",
            "head_sha": EXPECTED_HEAD,
            "status": found["run"]["status"],
            "conclusion": found["run"]["conclusion"],
            "attempt": found["run"]["run_attempt"],
            "created_at": found["run"]["created_at"],
            "updated_at": found["run"]["updated_at"],
            "jobs": {job["name"]: {"conclusion": job["conclusion"], "failed_steps": [step["name"] for step in job["steps"] if step["conclusion"] == "failure"]} for job in found["jobs"]},
            "verifier_failure_groups": found["verifier_report"]["failure_groups"],
        },
        "run_record_rehearsal": run_record,
        "red_ledger_rehearsal": ledger,
        "close_order_model": order,
        "branch_chronology_rehearsal": chronology,
        "final_report_wording_rehearsal": wording,
        "integration_handoff": [
            "Repair the real content defects first; this rehearsal fixes nothing.",
            "After every pushed head's hosted run has finished, retake the real run record with the branches and exact owed closed heads the close planner prints.",
            "Write the real red ledger before the privacy absence record; run 47548913490 must remain visible as push-1 red if the real record lists it.",
            "Run close-runs-preclose before the absence record; do not close a red candidate.",
            "Use the sample wording only as a semantic checklist for the integration report, not as a substitute for the real records.",
        ],
        "checks": checks,
    }


def _yes_no(value: bool) -> str:
    return "yes" if value else "NO"


def render_markdown(result: dict[str, Any]) -> str:
    subject = result["subject"]
    groups = subject["verifier_failure_groups"]
    ledger = result["red_ledger_rehearsal"]
    chronology = result["branch_chronology_rehearsal"]
    wording = result["final_report_wording_rehearsal"]
    lines = [
        "# Red run 47548913490: evidence-handling rehearsal",
        "",
        f"Generated by `python3 scripts/red_run_evidence_rehearsal.py --write` from `{INPUT}`; do not edit.",
        "",
        "**This is a scratch rehearsal, not the run record, not the red-run ledger, not an observation appended to either, and not the integration report.** The integration performs the real records. The two future commits and two green runs in the chronology below are synthetic placeholders and are labelled as such.",
        "",
        "## Input facts",
        "",
        f"- Run `{subject['run_id']}` on `{subject['branch']}`, push `{subject['push']}`, head `{subject['head_sha']}`: `{subject['status']}` / `{subject['conclusion']}`, attempt `{subject['attempt']}`.",
        f"- Created `{subject['created_at']}`, last updated `{subject['updated_at']}`; the input excerpt was fetched `{result['input']['fetched_at']}`.",
        "- Jobs: " + ", ".join(f"`{name}` {job['conclusion']}" for name, job in sorted(subject["jobs"].items())) + ".",
        f"- Verifier failure split for validate: {groups['expected_pre_close_snapshot_availability']} expected pre-close snapshot/availability, {groups['real_generated_artifact_waiver_owner_package']} real generated-artifact, {groups['real_clean_environment_close_head_settlement']} real clean-environment; total {groups['validate_total_failed']} failed, {groups['validate_total_passed']} passed, {groups['validate_total_skipped']} skipped.",
        "",
        "## Run-record rehearsal",
        "",
        "A memory-only run-record-shaped snapshot carries the run as data, and the production close judgement refuses to close that head:",
        "",
        *[f"- ``{reason}``" for reason in result["run_record_rehearsal"]["close_refusal_reasons"]],
        "",
        f"The production rendering carries the run id, head, failure conclusion and failed steps: {_yes_no(not result['run_record_rehearsal']['render_missing'])}.",
        "",
        "## Red-ledger rehearsal",
        "",
        f"- First append-only update added: {ledger['first_update_added']}; second identical update added: {ledger['second_update_added']}.",
        f"- The entry remains attempt {ledger['entry']['attempt']} / `{ledger['entry']['conclusion']}` on `{ledger['entry']['head_sha']}`.",
        f"- Hypothetical rerun control only: a synthetic later green attempt is represented as `other_attempts` `{json.dumps(ledger['hypothetical_later_green_attempt']['other_attempts'], sort_keys=True)}`; the red first attempt is kept: {_yes_no(ledger['hypothetical_later_green_attempt']['red_attempt_kept'])}.",
        f"- A contradictory same-attempt success row is detected: {_yes_no(ledger['contradictory_same_attempt_is_detected'])}.",
        "",
        "## Close-order and branch chronology rehearsal",
        "",
        "The production order model with push-1 red and the candidate green has no violation; only push-3 remains owed at the end. The scratch chronology text is:",
        "",
        "```text",
        chronology["chronology_text"],
        "```",
        "",
        "The green run ids in that text are synthetic. They rehearse placement and disclosure; they are not predictions of real GitHub run ids.",
        "",
        "## Final-report wording rehearsal",
        "",
        "Sample wording that passes the semantic control (still not the final report):",
        "",
        "> " + wording["sample_wording"],
        "",
        "Refused examples and the first problems the control finds:",
        "",
    ]
    for example in wording["refused_examples"]:
        first = example["problems"][0] if example["problems"] else "NO PROBLEM FOUND (bad control)"
        lines.append(f"- `{example['name']}`: {first}")
    lines += [
        "",
        "## Checks",
        "",
        *[f"- {_yes_no(value)} — {name}" for name, value in result["checks"].items()],
        "",
        "## Integration handoff",
        "",
        *[f"{number}. {step}" for number, step in enumerate(result["integration_handoff"], start=1)],
        "",
        "## Limits",
        "",
        "- The input is one API excerpt plus verbatim verifier excerpts; it is not a live observation now.",
        "- The rehearsal does not repair the stale waiver owner package or the clean-environment settlement defect.",
        "- The semantic wording control is conservative and intentionally simple; a report can use different words, but it may not erase the red push, misclassify all failures as expected, or invent attempt semantics.",
    ]
    return "\n".join(lines).rstrip() + "\n"


def outputs(result: dict[str, Any]) -> tuple[str, str]:
    return json.dumps(result, indent=2, sort_keys=True) + "\n", render_markdown(result)


def write(root: Path) -> None:
    as_json, as_md = outputs(rehearse(root))
    (root / OUT_JSON).write_text(as_json)
    (root / OUT_MD).write_text(as_md)


def check(root: Path) -> list[str]:
    as_json, as_md = outputs(rehearse(root))
    problems = []
    for path, want in ((OUT_JSON, as_json), (OUT_MD, as_md)):
        actual_path = root / path
        if not actual_path.is_file():
            problems.append(f"{path} is missing")
        elif actual_path.read_text() != want:
            problems.append(f"{path} is not what the rehearsal writes")
    result = rehearse(root)
    problems += [name for name, holds in result["checks"].items() if not holds]
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="rewrite the committed rehearsal packet")
    mode.add_argument("--check", action="store_true", help="compare the committed packet with a fresh rehearsal")
    parser.add_argument("--lint-report", metavar="FILE", help="check final-report wording in FILE against this run's semantic control")
    args = parser.parse_args(argv)
    try:
        if args.lint_report:
            found = load_input(_ROOT)
            text = Path(args.lint_report).read_text()
            problems = final_report_wording_problems(text, found)
            for problem in problems:
                print(f"red-run-evidence-rehearsal: {problem}")
            if not problems:
                print("red-run-evidence-rehearsal: wording carries the red run, its failure split, ledger placement, attempt semantics and self-reference limit")
            return 1 if problems else 0
        if args.write:
            write(_ROOT)
            print(f"red-run-evidence-rehearsal: wrote {OUT_JSON} and {OUT_MD}; scratch only, no real ledger touched")
            return 0
        problems = check(_ROOT)
        for problem in problems:
            print(f"red-run-evidence-rehearsal: {problem}")
        if not problems:
            print("red-run-evidence-rehearsal: committed packet is the fresh scratch rehearsal; no real ledger touched")
        return 1 if problems else 0
    except (RehearsalError, OSError, json.JSONDecodeError) as error:
        print(f"red-run-evidence-rehearsal: {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
