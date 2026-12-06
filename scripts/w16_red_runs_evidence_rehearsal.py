"""Rehearse the wave-16 red pushed heads and the wave-15 rescue run in scratch, never in the real ledgers.

The sixteenth verifier's blocking finding B1 is authoritative for this rehearsal: all three
pushed heads of `hillclimb/w16-integrated-vernier` completed red, and the wave-15 rescue
branch run completed red too. The integration still has to make the real run-record and
red-ledger records; this script must not do that for it. It reads one committed input excerpt
(`docs/observations/red-runs-wave16/rehearsal-input.json`), walks the production semantics
against memory-only snapshots and the real git objects, and writes a dated rehearsal packet:

    python3 scripts/w16_red_runs_evidence_rehearsal.py --write   # rewrite the packet
    python3 scripts/w16_red_runs_evidence_rehearsal.py --check   # the committed packet is this rehearsal
    python3 scripts/w16_red_runs_evidence_rehearsal.py --lint-report FILE  # wording control, exit 1 on a problem

What is rehearsed:

- a run-record-shaped snapshot carries all four completed red runs with their exact heads,
  first attempts, branches and job/step evidence, while the production close judgement refuses
  each red head;
- the append-only red ledger gains each run once, does not duplicate it, agrees with the record
  afterwards, and would keep a red first attempt beside a hypothetical later green attempt rather
  than rewriting it;
- the real commits are already in this history, so the branch chronologies need no synthetic
  red commits; no green run is invented;
- close-report wording carries every red row and does not call the redness wholly expected,
  green, erased, or irrelevant.

What this is not. It does not read GitHub, write `docs/CI-RUNS.*`, write
`docs/CI-RED-HISTORY.*`, decide whether the integration is ready, close any head, or certify a
final report. Observation timestamps in the memory-only rows are the fixed input excerpt's time,
not a prediction of the integration's future observation time. The real records are the
integration's to make after the real repair and close order reach those phases.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ci_record_close as close  # noqa: E402
import ci_red_history as red  # noqa: E402
import close_runs  # noqa: E402
import observe_ci_runs as observe  # noqa: E402

INPUT = "docs/observations/red-runs-wave16/rehearsal-input.json"
OUT_JSON = "docs/W16-RED-RUNS-EVIDENCE-REHEARSAL.json"
OUT_MD = "docs/W16-RED-RUNS-EVIDENCE-REHEARSAL.md"
SCHEMA = "vernier.w16_red_runs_evidence_rehearsal.v1"
EXPECTED_REPORT_SHA256 = "79dd99369dd27a1d7c4459a2b98a83bf458146130b7bf03caa15a8524e2a9fb5"
INTEGRATED_BRANCH = "hillclimb/w16-integrated-vernier"
RESCUE_BRANCH = "hillclimb/w15/vernier-integration-local-rescue"

EXPECTED_RUNS: tuple[dict[str, Any], ...] = (
    {
        "id": 47569991540,
        "branch": INTEGRATED_BRANCH,
        "head_sha": "724980b4f708adb4871bfb40861de0d93c1d53af",
        "ordinal": "first wave-16 pushed head",
        "created_at": "2026-12-05T21:14:02Z",
        "updated_at": "2026-12-05T21:56:02Z",
        "jobs": {"history": "success", "space": "failure", "validate": "failure"},
    },
    {
        "id": 47571117296,
        "branch": INTEGRATED_BRANCH,
        "head_sha": "a88a8b6eeee6230c1fb38cc8cce66f4e9afda2b9",
        "ordinal": "second wave-16 pushed head",
        "created_at": "2026-12-05T21:25:41Z",
        "updated_at": "2026-12-05T21:53:26Z",
        "jobs": {"history": "success", "space": "failure", "validate": "failure"},
    },
    {
        "id": 47571313754,
        "branch": INTEGRATED_BRANCH,
        "head_sha": "e2aeade1dd323d93c058d0de84d11a562cf87cc1",
        "ordinal": "third and final pushed wave-16 head",
        "created_at": "2026-12-05T21:27:48Z",
        "updated_at": "2026-12-05T22:10:07Z",
        "jobs": {"history": "success", "space": "failure", "validate": "failure"},
    },
    {
        "id": 47559219413,
        "branch": RESCUE_BRANCH,
        "head_sha": "8b7c9bcdb7c75abea5e3aeb0a386efdf5fbfff47",
        "ordinal": "wave-15 rescue branch run",
        "created_at": "2026-12-05T19:22:24Z",
        "updated_at": "2026-12-05T19:24:28Z",
        "jobs": {"history": "success", "space": "success", "validate": "failure"},
    },
)
EXPECTED_IDS = [int(row["id"]) for row in EXPECTED_RUNS]
INTEGRATED_IDS = EXPECTED_IDS[:3]
RESCUE_ID = EXPECTED_IDS[3]


class RehearsalError(Exception):
    pass


def load_input(root: Path) -> dict[str, Any]:
    path = root / INPUT
    if not path.is_file():
        raise RehearsalError(f"{INPUT} is missing")
    found = json.loads(path.read_text())
    if not isinstance(found, dict) or found.get("schema") != "vernier.w16_red_runs_rehearsal_input.v1":
        raise RehearsalError(f"{INPUT}: schema is not vernier.w16_red_runs_rehearsal_input.v1")
    return found


def input_problems(found: dict[str, Any]) -> list[str]:
    """Why the committed excerpt cannot be the input to this exact rehearsal."""
    problems: list[str] = []
    items = found.get("runs") or []
    if len(items) != len(EXPECTED_RUNS):
        problems.append(f"the input carries {len(items)} runs, not {len(EXPECTED_RUNS)}")
        return problems
    for index, (item, expected) in enumerate(zip(items, EXPECTED_RUNS, strict=True)):
        run = item.get("run") or {}
        where = f"runs[{index}] ({expected['id']})"
        fixed = {
            "id": expected["id"],
            "head_branch": expected["branch"],
            "head_sha": expected["head_sha"],
            "status": "completed",
            "conclusion": "failure",
            "run_attempt": 1,
            "event": "push",
            "created_at": expected["created_at"],
            "updated_at": expected["updated_at"],
        }
        for key, want in fixed.items():
            if run.get(key) != want:
                problems.append(f"{where}: run.{key} is {run.get(key)!r}, not {want!r}")
        if run.get("previous_attempt_url") is not None:
            problems.append(f"{where}: previous_attempt_url is not null for a first attempt")
        if run.get("pull_requests") != []:
            problems.append(f"{where}: pull_requests is not the empty list the API returned")
        conclusions = {str(job.get("name")): job.get("conclusion") for job in item.get("jobs") or []}
        if conclusions != expected["jobs"]:
            problems.append(f"{where}: job conclusions are {conclusions}, not {expected['jobs']}")
        if any(job.get("run_id") != expected["id"] for job in item.get("jobs") or []):
            problems.append(f"{where}: a job row belongs to another run")
        if str(run.get("updated_at")) > str(found.get("fetched_at")):
            problems.append(f"{where}: the input was fetched before the run's last update")
    quotes = "\n".join(str(q) for q in (found.get("verifier_report") or {}).get("quotes") or [])
    for run in EXPECTED_RUNS:
        for needle in (str(run["id"]), str(run["head_sha"])):
            if needle not in quotes:
                problems.append(f"the verifier excerpts do not carry {needle}")
    for needle in (
        "All are red:",
        "The wave-15 rescue run",
        "None of the wave-16 intermediate runs or this rescue run is yet carried",
        "permanent pushed history",
        "docs/CI-RUNS.*`, `docs/CI-RED-HISTORY.*`, the close report and final integration report",
    ):
        if needle not in quotes:
            problems.append(f"the verifier excerpts do not carry {needle!r}")
    if (found.get("verifier_report") or {}).get("sha256") != EXPECTED_REPORT_SHA256:
        problems.append("the verifier report digest is not the authoritative wave-16 report digest")
    final = ((found.get("verifier_report") or {}).get("final_head_validate") or {})
    groups = final.get("failure_groups") or {}
    expected_groups = {
        "expected_pre_close_snapshot_hub": 4,
        "close_order_staleness_not_retaken": 3,
        "real_current_tree_defects": 12,
    }
    if groups != expected_groups:
        problems.append(f"the final-head failure groups are {groups}, not {expected_groups}")
    for key, want in (("total_failed", 19), ("total_passed", 3628), ("total_skipped", 8)):
        if final.get(key) != want:
            problems.append(f"final_head_validate.{key} is {final.get(key)!r}, not {want!r}")
    if final.get("head_sha") != EXPECTED_RUNS[2]["head_sha"]:
        problems.append("final_head_validate.head_sha is not the third wave-16 pushed head")
    if sum(groups.values()) != final.get("total_failed"):
        problems.append("the final-head failure groups do not sum to the validate failure total")
    if "`19 failed, 3628 passed, 8 skipped`" not in quotes:
        problems.append("the verifier excerpts do not carry the final-head validate counts")
    if "six `test_ci_held_owner_packet` failures, four `test_fuzz_registered_boundaries` failures" not in quotes:
        problems.append("the verifier excerpts do not carry the real current-tree defect split")
    return problems


def _jobs(item: dict[str, Any]) -> list[dict[str, Any]]:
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
        for job in sorted(item.get("jobs") or [], key=lambda j: str(j.get("name")))
    ]


def recorded_run(item: dict[str, Any]) -> dict[str, Any]:
    """The API excerpt in the shape `docs/CI-RUNS.json` gives a run."""
    row = red._as_recorded(item["run"], _jobs(item))
    row["pull_requests"] = len(item["run"].get("pull_requests") or [])
    return row


def items_by_branch(found: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    branches: dict[str, list[dict[str, Any]]] = {INTEGRATED_BRANCH: [], RESCUE_BRANCH: []}
    for item in found.get("runs") or []:
        branches[str(item["run"]["head_branch"])].append(item)
    for rows in branches.values():
        rows.sort(key=lambda item: (str(item["run"].get("created_at")), int(item["run"].get("id") or 0)), reverse=True)
    return branches


def synthetic_snapshot(found: dict[str, Any], *, focus: dict[str, Any] | None = None) -> dict[str, Any]:
    """A run-record-shaped snapshot. It is in memory only and is never written.

    With `focus`, the remote-head part names that run's branch and commit, so the production
    close judgement is exercised as if that red head were the pushed head being considered.
    """
    branches = items_by_branch(found)
    branch_rows = {
        branch: {"http_status": 200, "total_runs": len(items), "runs": [recorded_run(item) for item in items]}
        for branch, items in branches.items()
        if items
    }
    focus_item = focus or (branches[INTEGRATED_BRANCH][0] if branches[INTEGRATED_BRANCH] else found["runs"][0])
    focus_run = focus_item["run"]
    focus_branch = str(focus_run["head_branch"])
    focus_sha = str(focus_run["head_sha"])
    heads = []
    for branch, items in branches.items():
        if not items:
            continue
        newest = items[0]["run"]
        sha = str(newest["head_sha"])
        heads.append(
            {
                "branch": branch,
                "head_sha": sha,
                "runs_for_head": [dict(item["run"], head_branch=branch) for item in items if item["run"]["head_sha"] == sha],
                "runs_http_status": 200,
                "ancestor_of_containing_head": branch != focus_branch or sha == focus_sha,
                "push_filter_matches": True,
            }
        )
    # For close-judgement rehearsal of an older pushed head, the focus commit is not the newest
    # branch head in the full chronology. The remote-head shape is deliberately focused: it asks
    # the production judgement what it would say if this red commit were the candidate now.
    if focus is not None:
        heads = [
            {
                "branch": focus_branch,
                "head_sha": focus_sha,
                "runs_for_head": [dict(focus_run, head_branch=focus_branch)],
                "runs_http_status": 200,
                "ancestor_of_containing_head": True,
                "push_filter_matches": True,
            }
        ]
    return {
        "schema": "vernier.ci_runs/1",
        "repository": found["repository"],
        "workflow": found["workflow"],
        "runs_per_branch": 10,
        "observed_at": found["fetched_at"],
        "unfiltered_listing": {"http_status": 200, "pages_read": 1, "runs_read": len(found["runs"]), "total_runs": len(found["runs"]), "added": []},
        "remote_heads": {
            "http_status": 200,
            "push_filter": ["main", "sprint/**", "hillclimb/**", "integration/**", "release/**"],
            "contained_in": {"branch": focus_branch, "head_sha": focus_sha},
            "heads": heads,
        },
        "branches": branch_rows,
    }


def _failed_steps(recorded: dict[str, Any]) -> dict[str, list[str]]:
    return {
        str(job["name"]): [str(step["name"]) for step in job.get("steps") or [] if step.get("conclusion") == "failure"]
        for job in recorded.get("jobs") or []
    }


def rehearse_run_record(found: dict[str, Any]) -> dict[str, Any]:
    snapshot = synthetic_snapshot(found)
    rendered = observe.render(snapshot)
    rows: list[dict[str, Any]] = []
    refusals: dict[str, Any] = {}
    missing: list[str] = []
    for item in found["runs"]:
        run = item["run"]
        run_id = int(run["id"])
        recorded = recorded_run(item)
        branch = str(run["head_branch"])
        sha = str(run["head_sha"])
        rows.append(
            {
                "run_id": run_id,
                "branch": branch,
                "ordinal": next(row["ordinal"] for row in EXPECTED_RUNS if row["id"] == run_id),
                "ci_runs_row": recorded,
                "failed_steps": _failed_steps(recorded),
            }
        )
        for needle in (str(run_id), sha[:12], "`failure`"):
            if needle not in rendered:
                missing.append(f"{needle} for run {run_id}")
        focused = synthetic_snapshot(found, focus=item)
        reasons = close.green_run_reasons(focused, branch, sha)
        refusals[str(run_id)] = {
            "head_sha": sha,
            "branch": branch,
            "reasons": reasons,
            "red_head_is_refused_for_close": any("not green is not closed" in reason for reason in reasons),
        }
    rendered_lines = [line for line in rendered.splitlines() if any(str(run_id) in line for run_id in EXPECTED_IDS)]
    return {
        "memory_only_rows": rows,
        "rendered_lines_carrying_the_runs": rendered_lines,
        "render_missing": missing,
        "close_refusals": refusals,
        "snapshot_is_memory_only": True,
        "observed_at_is_input_excerpt_time": found["fetched_at"],
    }


def rehearse_ledger(found: dict[str, Any]) -> dict[str, Any]:
    snapshot = synthetic_snapshot(found)
    ledger = red.empty_ledger()
    added = red.update(ledger, snapshot)
    errors_after, missing_after = red.snapshot_errors(ledger, snapshot)
    duplicate_added = red.update(ledger, snapshot)
    actual_ledger = deepcopy(ledger)
    actual_rendered = red.render(actual_ledger)
    entries = {
        str(row["run_id"]): {
            "run_id": row.get("run_id"),
            "branch": row.get("branch"),
            "head_sha": row.get("head_sha"),
            "event": row.get("event"),
            "attempt": row.get("attempt"),
            "conclusion": row.get("conclusion"),
            "created_at": row.get("created_at"),
            "url": row.get("url"),
            "jobs": row.get("jobs"),
            "recorded_from_observation_of": row.get("recorded_from_observation_of"),
        }
        for row in actual_ledger["red_runs"]
        if int(row["run_id"]) in EXPECTED_IDS
    }

    # Attempt semantics control, explicitly hypothetical: if GitHub ever reruns one of these runs
    # and the newer attempt is green, `update` may append that attempt beside the red one. It may
    # not rewrite the first attempt's failure.
    rerun_snapshot = deepcopy(snapshot)
    for record in rerun_snapshot["branches"].values():
        for row in record["runs"]:
            if int(row["id"]) in EXPECTED_IDS:
                row["attempt"] = 2
                row["conclusion"] = "success"
                row["jobs"] = None
    added_by_hypothetical = red.update(ledger, rerun_snapshot)
    after_entries = {int(row["run_id"]): row for row in ledger["red_runs"] if int(row["run_id"]) in EXPECTED_IDS}
    contradiction_snapshot = deepcopy(snapshot)
    for record in contradiction_snapshot["branches"].values():
        for row in record["runs"]:
            if int(row["id"]) in EXPECTED_IDS:
                row["conclusion"] = "success"
    contradiction_errors, contradiction_missing = red.snapshot_errors(ledger, contradiction_snapshot)
    return {
        "first_update_added": added,
        "second_update_added": duplicate_added,
        "snapshot_errors_after_update": errors_after,
        "snapshot_missing_after_update": missing_after,
        "exact_memory_only_entries": entries,
        "required_sentences_present": [sentence for sentence in red.REQUIRED_SENTENCES if sentence in actual_rendered],
        "page_lines_carrying_the_runs": [line for line in actual_rendered.splitlines() if any(str(run_id) in line for run_id in EXPECTED_IDS)],
        "hypothetical_later_green_attempts": {
            "label": "HYPOTHETICAL control only; every input run is attempt 1 and no later attempt is asserted",
            "added_by_update": added_by_hypothetical,
            "red_attempts_kept": all(row.get("attempt") == 1 and row.get("conclusion") == "failure" for row in after_entries.values()),
            "other_attempts": {str(run_id): row.get("other_attempts") or [] for run_id, row in sorted(after_entries.items())},
        },
        "contradictory_same_attempt_is_detected": bool(contradiction_errors) and not contradiction_missing,
        "contradiction_errors": contradiction_errors,
        "ledger_is_memory_only": True,
    }


def rehearse_branch_chronologies(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    """Place the memory-only ledger entries on the real commits already present in this history."""
    snapshot = synthetic_snapshot(found)
    ledger = red.empty_ledger()
    red.update(ledger, snapshot)
    out: dict[str, Any] = {}
    for branch, expected_ids in ((INTEGRATED_BRANCH, INTEGRATED_IDS), (RESCUE_BRANCH, [RESCUE_ID])):
        chronology = red.chronology(root, ledger, branch, rev="HEAD")
        out[branch] = {
            "held_red_runs": [row["run_id"] for row in chronology["runs"]],
            "expected_order": expected_ids,
            "green_runs_listed": chronology["green_runs_listed"],
            "green_on_another_attempt": chronology["green_on_another_attempt"],
            "runs_out_of_order": chronology["runs_whose_head_does_not_descend_from_the_head_before"],
            "every_commit_in_this_history": all(row["commit_in_this_clone"] and row["in_the_history_of_the_commit_read"] for row in chronology["runs"]),
            "chronology_text": red.chronology_text(chronology),
        }
    return out


def rehearse_order_model() -> dict[str, Any]:
    """The production close-order model with three red candidates repaired forward, then a green one."""
    order = close_runs.executed(2)
    walked = close_runs.walk(order)
    red_events = [event for event in order if isinstance(event, close_runs.RunEnds) and event.conclusion != close_runs.SUCCESS]
    return {
        "execution": "close_runs.executed(2): the first push and two repair candidates red, then a green candidate",
        "violations": walked.violations,
        "owed_after_the_order": walked.owed,
        "red_run_endings": [{"push": event.push, "conclusion": event.conclusion} for event in red_events],
        "three_red_candidates_are_modelled": len(red_events) == 3,
        "rescue_branch_is_not_a_close_candidate": True,
    }


def _run_fact(row: dict[str, Any]) -> str:
    return f"run {row['id']} on `{row['head_sha']}` (`{row['branch']}`) concluded `failure` on attempt 1"


def sample_close_report_wording(found: dict[str, Any]) -> str:
    final = found["verifier_report"]["final_head_validate"]
    groups = final["failure_groups"]
    first, second, third, rescue = EXPECTED_RUNS
    return (
        "The wave-16 integrated branch was pushed three times before closure, and all three pushed-head runs are permanent red history: "
        f"{_run_fact(first)}; {_run_fact(second)}; and {_run_fact(third)}. "
        f"For final head `{third['head_sha']}`, the hosted validate job ended {final['total_failed']} failed, "
        f"{final['total_passed']} passed, {final['total_skipped']} skipped; the verifier divides those failures into "
        f"{groups['expected_pre_close_snapshot_hub']} expected pre-close snapshot/Hub staleness failures, "
        f"{groups['close_order_staleness_not_retaken']} close-order staleness failures not yet retaken, and "
        f"{groups['real_current_tree_defects']} real current-tree defects. "
        f"The wave-15 rescue branch is red too: {_run_fact(rescue)}, with `validate` failure while `space` and `history` succeeded. "
        "These rows must remain visible in the run record (`docs/CI-RUNS.*`) and the red-run ledger (`docs/CI-RED-HISTORY.*`), "
        "and the close report and final integration report must carry them. A later green candidate or closed-head run does not rewrite attempt 1 "
        "of any red run. No commit records its own run: the newest closed head's run remains owed until a descendant run-record retake settles it."
    )


def close_report_wording_problems(text: str, found: dict[str, Any]) -> list[str]:
    """Semantic problems in wording about these red runs. A control, not a style rule."""
    lower = text.lower()
    problems: list[str] = []
    for row in EXPECTED_RUNS:
        if str(row["id"]) not in text:
            problems.append(f"run {row['id']} is absent")
        if str(row["head_sha"]) not in text and str(row["head_sha"])[:12] not in text:
            problems.append(f"the head commit of run {row['id']} is absent")
    final = found["verifier_report"]["final_head_validate"]
    groups = final["failure_groups"]
    required = [
        ("three" in lower and "pushed" in lower and "wave-16" in lower, "the three pushed wave-16 heads are absent"),
        ("rescue" in lower, "the wave-15 rescue branch is absent"),
        ("failure" in lower, "the failure conclusions are absent"),
        (str(final["total_failed"]) in text and str(final["total_passed"]) in text and str(final["total_skipped"]) in text, "the final-head validate counts are absent"),
        (str(groups["expected_pre_close_snapshot_hub"]) in text or "four" in lower, "the expected snapshot/Hub failure count is absent"),
        (str(groups["close_order_staleness_not_retaken"]) in text or "three" in lower, "the close-order staleness count is absent"),
        (str(groups["real_current_tree_defects"]) in text or "twelve" in lower, "the real current-tree defect count is absent"),
        ("run record" in lower or "docs/ci-runs" in lower, "the run record is not named"),
        ("red-run ledger" in lower or "docs/ci-red-history" in lower, "the red-run ledger is not named"),
        ("close report" in lower and "final integration report" in lower, "the close report or final integration report is not named"),
        ("does not rewrite attempt 1" in lower or ("attempt 1" in lower and "rewrite" in lower), "attempt-1 immutability is absent"),
        ("no commit records its own run" in lower, "the closed-head self-reference limit is absent"),
    ]
    problems += [message for holds, message in required if not holds]
    forbidden = [
        (r"\ball\s+(of\s+the\s+)?(nineteen|19)\s+failures\s+(were|are)\s+expected\b", "says all nineteen final-head validate failures were expected"),
        (r"\bentirely\s+expected\b", "says the redness was entirely expected"),
        (r"\ba\s+(linear\s+)?chain\s+of\s+green\s+commits\b", "describes the branch as a chain of green commits"),
        (r"\bno\s+longer\s+matters\b", "erases a red attempt because of a later state"),
        (r"\berased\s+by\s+the\s+green\b", "says a later green run erases a red one"),
        (r"\bonly\s+snapshot\b|\bonly\s+expected\s+snapshot\b", "reduces the redness to expected snapshot staleness alone"),
    ]
    problems += [message for pattern, message in forbidden if re.search(pattern, lower)]
    for row in EXPECTED_RUNS:
        if re.search(rf"run\s+{row['id']}\s+[^\n.]{{0,80}}\bsuccess\b", lower):
            problems.append(f"calls red run {row['id']} a success")
    return sorted(set(problems))


def rehearse_close_report_wording(found: dict[str, Any]) -> dict[str, Any]:
    sample = sample_close_report_wording(found)
    first = EXPECTED_RUNS[0]
    refused = {
        "all-expected": (
            f"Run {first['id']} failed only because the snapshots are stale; all 19 failures were expected. "
            "The later green run means the branch is a chain of green commits."
        ),
        "greenwashed": f"Hosted run {first['id']} ended success after the fixes.",
        "attempt-erased": sample + " If a run is rerun green, the first red attempt no longer matters.",
        "rescue-omitted": sample.replace(f"run {RESCUE_ID}", "run 00000000000"),
    }
    return {
        "sample_wording": sample,
        "sample_problems": close_report_wording_problems(sample, found),
        "refused_examples": [
            {"name": name, "text": text, "problems": close_report_wording_problems(text, found)}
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
    chronologies = rehearse_branch_chronologies(root, found)
    order = rehearse_order_model()
    wording = rehearse_close_report_wording(found)
    checks = {
        "input_is_exact_verifier_red_set": not problems,
        "run_record_rows_carry_exact_evidence": not run_record["render_missing"],
        "close_judgement_refuses_every_red_head": all(row["red_head_is_refused_for_close"] for row in run_record["close_refusals"].values()),
        "ledger_adds_four_runs_exactly_once": sorted(ledger["first_update_added"]) == sorted(EXPECTED_IDS) and ledger["second_update_added"] == [],
        "ledger_and_record_agree_after_update": not ledger["snapshot_errors_after_update"] and not ledger["snapshot_missing_after_update"],
        "red_first_attempts_immutable_in_rerun_control": ledger["hypothetical_later_green_attempts"]["red_attempts_kept"],
        "contradictory_same_attempt_success_detected": ledger["contradictory_same_attempt_is_detected"],
        "integrated_chronology_keeps_three_red_heads_ordered": chronologies[INTEGRATED_BRANCH]["held_red_runs"] == INTEGRATED_IDS and not chronologies[INTEGRATED_BRANCH]["runs_out_of_order"],
        "rescue_chronology_keeps_real_red_commit": chronologies[RESCUE_BRANCH]["held_red_runs"] == [RESCUE_ID],
        "no_synthetic_green_run_invented": not chronologies[INTEGRATED_BRANCH]["green_runs_listed"] and not chronologies[RESCUE_BRANCH]["green_runs_listed"],
        "order_model_carries_three_red_candidates_forward": order["three_red_candidates_are_modelled"] and order["owed_after_the_order"] == ["push-3"] and not order["violations"],
        "sample_close_report_wording_passes_control": wording["sample_problems"] == [],
        "refused_wording_examples_are_refused": all(example["problems"] for example in wording["refused_examples"]),
    }
    return {
        "schema": SCHEMA,
        "status": "scratch rehearsal only; not a run record, not a red-ledger observation, not a close record, not an integration close report",
        "input": {
            "path": INPUT,
            "sha256": digest,
            "fetched_at": found["fetched_at"],
            "verifier_report_sha256": found["verifier_report"]["sha256"],
        },
        "subjects": [
            {
                **{key: row[key] for key in ("id", "branch", "head_sha", "ordinal", "created_at")},
                "status": "completed",
                "conclusion": "failure",
                "attempt": 1,
                "jobs": row["jobs"],
            }
            for row in EXPECTED_RUNS
        ],
        "final_head_validate_evidence": found["verifier_report"]["final_head_validate"],
        "ci_runs_rehearsal": run_record,
        "ci_red_history_rehearsal": ledger,
        "branch_chronology_rehearsals": chronologies,
        "close_order_model": order,
        "close_report_wording_rehearsal": wording,
        "integration_handoff": [
            "Repair the real content defects first; this rehearsal fixes nothing.",
            "After every pushed head's hosted run has finished and the close reaches the run-record phase, retake the real `docs/CI-RUNS.*` with the branches and exact owed closed heads the close planner prints.",
            "Write the real red ledger before the privacy absence record. Runs 47569991540, 47571117296, 47571313754 and rescue run 47559219413 must remain visible as first-attempt failures whenever the real record or whole-listing observation lists them.",
            "Run close-runs-preclose before the absence record; do not close a red candidate.",
            "Use the sample wording only as a semantic checklist for the close report and final integration report, not as a substitute for the real records.",
            "Never erase red history: a later green attempt, candidate or closed head is additional evidence beside the red first attempts, never a rewrite of them.",
        ],
        "checks": checks,
    }


def _yes_no(value: bool) -> str:
    return "yes" if value else "NO"


def _job_cell(jobs: dict[str, str]) -> str:
    return ", ".join(f"`{name}` {conclusion}" for name, conclusion in sorted(jobs.items()))


def render_markdown(result: dict[str, Any]) -> str:
    ledger = result["ci_red_history_rehearsal"]
    wording = result["close_report_wording_rehearsal"]
    final = result["final_head_validate_evidence"]
    lines = [
        "# Wave-16 red pushed heads and rescue run: evidence-handling rehearsal",
        "",
        f"Generated by `python3 scripts/w16_red_runs_evidence_rehearsal.py --write` from `{INPUT}`; do not edit.",
        "",
        "**This is a scratch rehearsal, not the run record, not the red-run ledger, not an observation appended to either, not a close record, and not the close report.** The integration performs the real records. The memory-only observation timestamp is the input excerpt's fetch time, not a prediction of the real retake. No green run or later attempt is invented.",
        "",
        "## Input facts",
        "",
        "| Run | Branch | Head | Ordinal | Attempt | Conclusion | Jobs | Created |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in result["subjects"]:
        lines.append(
            f"| `{row['id']}` | `{row['branch']}` | `{row['head_sha']}` | {row['ordinal']} | {row['attempt']} | `{row['conclusion']}` | {_job_cell(row['jobs'])} | `{row['created_at']}` |"
        )
    lines += [
        "",
        f"The input excerpt was fetched `{result['input']['fetched_at']}`. For final head `e2aeade1dd323d93c058d0de84d11a562cf87cc1`, the verifier reports validate as {final['total_failed']} failed, {final['total_passed']} passed, {final['total_skipped']} skipped: {final['failure_groups']['expected_pre_close_snapshot_hub']} expected pre-close snapshot/Hub staleness, {final['failure_groups']['close_order_staleness_not_retaken']} close-order staleness not yet retaken, and {final['failure_groups']['real_current_tree_defects']} real current-tree defects.",
        "",
        "## CI-RUNS rehearsal",
        "",
        "A memory-only run-record-shaped snapshot carries the four rows as data. The production rendering lines that carry them are:",
        "",
        "```markdown",
        *result["ci_runs_rehearsal"]["rendered_lines_carrying_the_runs"],
        "```",
        "",
        "The production close judgement refuses each red head:",
        "",
    ]
    for run_id, refusal in sorted(result["ci_runs_rehearsal"]["close_refusals"].items(), key=lambda pair: int(pair[0])):
        first_reason = next((reason for reason in refusal["reasons"] if "not green is not closed" in reason), refusal["reasons"][0] if refusal["reasons"] else "NO REFUSAL (bad control)")
        lines.append(f"- run `{run_id}` on `{refusal['head_sha']}`: ``{first_reason}``")
    lines += [
        "",
        "## CI-RED-HISTORY rehearsal",
        "",
        f"- First append-only update added: {ledger['first_update_added']}; second identical update added: {ledger['second_update_added']}.",
        "- Exact memory-only ledger entries (the real observation time and surrounding ledger remain integration work):",
        "",
        "| Run | Branch | Head | Attempt | Conclusion | Failed steps |",
        "|---|---|---|---|---|---|",
    ]
    for run_id, entry in sorted(ledger["exact_memory_only_entries"].items(), key=lambda pair: int(pair[0])):
        failed = []
        for job in entry.get("jobs") or []:
            failed += [f"{job['name']}: {step}" for step in job.get("failed_steps") or []]
        lines.append(
            f"| `{run_id}` | `{entry['branch']}` | `{entry['head_sha']}` | {entry['attempt']} | `{entry['conclusion']}` | {'; '.join(failed) or 'none'} |"
        )
    lines += [
        "",
        f"- Hypothetical rerun control only: synthetic later green attempts are represented as `other_attempts`; every red first attempt is kept: {_yes_no(ledger['hypothetical_later_green_attempts']['red_attempts_kept'])}.",
        f"- Contradictory same-attempt success rows are detected: {_yes_no(ledger['contradictory_same_attempt_is_detected'])}.",
        "",
        "## Branch chronology rehearsal",
        "",
    ]
    for branch, chronology in result["branch_chronology_rehearsals"].items():
        lines += [
            f"### `{branch}`",
            "",
            "```text",
            chronology["chronology_text"],
            "```",
            "",
        ]
    lines += [
        "No green run ids appear in those chronologies. Unlike the wave-15 scratch chronology, none is needed here: the rehearsal does not invent a future repair.",
        "",
        "## Close-order model rehearsal",
        "",
        f"The production order model `{result['close_order_model']['execution']}` has no violation and leaves {result['close_order_model']['owed_after_the_order']} owed at the end. The rescue branch is evidence to ledger, not a candidate in the integrated branch's close order.",
        "",
        "## Close-report wording rehearsal",
        "",
        "Sample wording that passes the semantic control (still not the close report):",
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
        *[f"- {_yes_no(value)} — {name.replace('_', ' ')}" for name, value in result["checks"].items()],
        "",
        "## Integration handoff",
        "",
        *[f"{number}. {step}" for number, step in enumerate(result["integration_handoff"], start=1)],
        "",
        "## Limits",
        "",
        "- The input is four API excerpts plus verbatim verifier excerpts; it is not a live observation now.",
        "- The rehearsal does not repair the held-run packet, boundary/fuzz/adoption surfaces, post-delete rehearsal, or any other blocking defect.",
        "- The semantic wording control is conservative and intentionally simple; a report can use different words, but it may not erase a red push, omit the rescue run, misclassify all failures as expected, or invent attempt semantics.",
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
    parser.add_argument("--lint-report", metavar="FILE", help="check close-report wording in FILE against these runs' semantic control")
    args = parser.parse_args(argv)
    try:
        if args.lint_report:
            found = load_input(_ROOT)
            text = Path(args.lint_report).read_text()
            problems = close_report_wording_problems(text, found)
            for problem in problems:
                print(f"w16-red-runs-evidence-rehearsal: {problem}")
            if not problems:
                print("w16-red-runs-evidence-rehearsal: wording carries every red run, the rescue run, ledger placement, failure split, attempt semantics and self-reference limit")
            return 1 if problems else 0
        if args.write:
            write(_ROOT)
            print(f"w16-red-runs-evidence-rehearsal: wrote {OUT_JSON} and {OUT_MD}; scratch only, no real ledger touched")
            return 0
        problems = check(_ROOT)
        for problem in problems:
            print(f"w16-red-runs-evidence-rehearsal: {problem}")
        if not problems:
            print("w16-red-runs-evidence-rehearsal: committed packet is the fresh scratch rehearsal; no real ledger touched")
        return 1 if problems else 0
    except (RehearsalError, OSError, json.JSONDecodeError) as error:
        print(f"w16-red-runs-evidence-rehearsal: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
