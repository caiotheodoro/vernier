"""Rehearse the five permanent red pushed runs owed to the real close in scratch, never in the real ledgers.

The seventeenth verifier's blocking findings B1 and B3 are authoritative for this rehearsal:
wave-17 push run `47604959066` completed red on `a3fe20ab6b7ad74ecb112788992641ba19a420bf`,
in addition to the three red wave-16 pushed heads and the red wave-15 rescue run. The real
integration still has to write the run-record and red-ledger observations; this script must not
do that for it. It reads the committed wave-17 API/verifier excerpt plus the committed wave-16
input excerpt, walks the production semantics against memory-only snapshots and the real git
objects, and writes a dated scratch packet under `docs/observations/red-runs-wave17/`:

    python3 scripts/w17_red_run_ledgering_rehearsal.py --write   # rewrite the packet
    python3 scripts/w17_red_run_ledgering_rehearsal.py --check   # the committed packet is this rehearsal
    python3 scripts/w17_red_run_ledgering_rehearsal.py --lint-report FILE  # wording control, exit 1 on a problem

What is rehearsed:

- a run-record-shaped snapshot carries all five completed red runs with their exact heads, first
  attempts, branches and job/step evidence, while the production close judgement refuses each red head;
- the append-only red ledger gains each run once, does not duplicate it, agrees with the record
  afterwards, and would keep a red first attempt beside a hypothetical later green attempt rather
  than rewriting it;
- the real commits are already in this history, so the branch chronologies need no synthetic red
  or green commits; no green run is invented;
- the production close-endgame order is printed exactly where the integration must use it: repair
  forward, retake `docs/CI-RUNS.*`, write `docs/CI-RED-HISTORY.*`, retake the adversarial audit
  in its post-ledger phase, run `close-runs-settled`, regenerate the checklist, and only then
  take the privacy absence record; and
- close-report wording carries every red row and does not call the redness wholly expected, green,
  erased, or irrelevant.

What this is not. It does not read GitHub, write `docs/CI-RUNS.*`, write `docs/CI-RED-HISTORY.*`,
decide whether the integration is ready, close any head, repair release hygiene, or certify a final
report. Observation timestamps in the memory-only rows are the fixed input excerpts' times, not a
prediction of the integration's future observation time. The real records are the integration's to
make after the real repair and close order reach those phases.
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
import close_endgame  # noqa: E402
import close_runs  # noqa: E402
import observe_ci_runs as observe  # noqa: E402
import w16_red_runs_evidence_rehearsal as w16  # noqa: E402

INPUT = "docs/observations/red-runs-wave17/rehearsal-input.json"
OUT_JSON = "docs/observations/red-runs-wave17/rehearsal.json"
OUT_MD = "docs/observations/red-runs-wave17/rehearsal.md"
SCHEMA = "vernier.w17_red_run_ledgering_rehearsal.v2"
EXPECTED_REPORT_SHA256 = "f45566b72fad8c0ef08e1a889b612be98c40208a65da48c728ad00242d8aaac3"
EXPECTED_W16_INPUT_SHA256 = "4c31a6eb25d9ec44838063b8d87451e6e99b4adedb93e7870ee1a8c219221c40"
W17_BRANCH = "hillclimb/w17-integrated-vernier"
W17_RUN = {
    "id": 47604959066,
    "branch": W17_BRANCH,
    "head_sha": "a3fe20ab6b7ad74ecb112788992641ba19a420bf",
    "ordinal": "wave-17 pushed head",
    "created_at": "2026-12-06T03:46:49Z",
    "updated_at": "2026-12-06T03:49:13Z",
    "jobs": {"history": "success", "space": "failure", "validate": "failure"},
}
EXPECTED_RUNS: tuple[dict[str, Any], ...] = (*w16.EXPECTED_RUNS, W17_RUN)
EXPECTED_IDS = [int(row["id"]) for row in EXPECTED_RUNS]
INTEGRATED_BRANCH = w16.INTEGRATED_BRANCH
RESCUE_BRANCH = w16.RESCUE_BRANCH
INTEGRATED_IDS = w16.INTEGRATED_IDS
RESCUE_ID = w16.RESCUE_ID
W17_ID = 47604959066


class RehearsalError(Exception):
    pass


def load_input(root: Path) -> dict[str, Any]:
    """Read the wave-17 excerpt and the wave-16 excerpt it extends, normalized as five API items."""
    path = root / INPUT
    if not path.is_file():
        raise RehearsalError(f"{INPUT} is missing")
    raw = json.loads(path.read_text())
    if not isinstance(raw, dict) or raw.get("schema") != "vernier.w17_red_run_rehearsal_input.v1":
        raise RehearsalError(f"{INPUT}: schema is not vernier.w17_red_run_rehearsal_input.v1")
    w16_found = w16.load_input(root)
    wave17 = raw.get("wave17_run") or {}
    item = {"run": wave17.get("run") or {}, "jobs": wave17.get("jobs") or []}
    return {
        "schema": raw["schema"],
        "repository": raw.get("repository"),
        "workflow": raw.get("workflow"),
        "fetched_at": raw.get("fetched_at"),
        "verifier_report": raw.get("verifier_report") or {},
        "w16_input": {
            "path": w16.INPUT,
            "sha256": hashlib.sha256((root / w16.INPUT).read_bytes()).hexdigest(),
            "declared_sha256": (raw.get("w16_input") or {}).get("sha256"),
            "data": w16_found,
        },
        "runs": [*w16_found["runs"], item],
    }


def input_problems(found: dict[str, Any]) -> list[str]:
    """Why the committed excerpts cannot be the input to this exact five-run rehearsal."""
    problems: list[str] = []
    w16_found = (found.get("w16_input") or {}).get("data") or {}
    problems += [f"wave-16 input: {problem}" for problem in w16.input_problems(w16_found)]
    if (found.get("w16_input") or {}).get("sha256") != EXPECTED_W16_INPUT_SHA256:
        problems.append("the wave-16 input digest is not the committed digest this extension names")
    if (found.get("w16_input") or {}).get("declared_sha256") != (found.get("w16_input") or {}).get("sha256"):
        problems.append("the wave-17 excerpt's declared wave-16 input digest does not match the file")
    items = found.get("runs") or []
    if len(items) != len(EXPECTED_RUNS):
        problems.append(f"the combined input carries {len(items)} runs, not {len(EXPECTED_RUNS)}")
        return problems
    if [int((item.get("run") or {}).get("id") or 0) for item in items] != EXPECTED_IDS:
        problems.append(f"the combined input run order is {[int((item.get('run') or {}).get('id') or 0) for item in items]}, not {EXPECTED_IDS}")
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

    report = found.get("verifier_report") or {}
    quotes = "\n".join(str(q) for q in report.get("quotes") or [])
    for needle in (
        str(W17_ID),
        str(W17_RUN["head_sha"]),
        "Run `47604959066` completed failure.",
        "fifth completed red run owed to the real close",
        "all completed red pushed history absent from the real run record/red ledger",
        "forbidden zip artifacts",
        "boundary comparison JSON over the tracked-file cap",
        "1,080,777 bytes",
        "three `docs/archive/objects/*.zip`",
        "207 passed, 2 failed",
        "disclosure is not completion",
    ):
        if needle not in quotes:
            problems.append(f"the verifier excerpts do not carry {needle!r}")
    if report.get("sha256") != EXPECTED_REPORT_SHA256:
        problems.append("the verifier report digest is not the authoritative wave-17 report digest")
    evidence = report.get("wave17_run_evidence") or {}
    if (evidence.get("focused_batch") or {}) != {"failed": 2, "passed": 207}:
        problems.append(f"the focused-batch evidence is {evidence.get('focused_batch')}, not 207 passed and 2 failed")
    release = evidence.get("release_hygiene_refusals") or {}
    expected_release = {
        "forbidden_zip_objects": 3,
        "oversize_bytes": 1080777,
        "oversize_json": "docs/REGISTERED-BOUNDARY-FUZZ-RULES-1-22.json",
    }
    if release != expected_release:
        problems.append(f"the release-hygiene evidence is {release}, not {expected_release}")
    if evidence.get("validate_never_reached_the_test_suite") is not True:
        problems.append("the evidence does not state that validate never reached the test suite")
    item = items[-1]
    failed_steps = {
        str(job.get("name")): [str(step.get("name")) for step in job.get("steps") or [] if step.get("conclusion") == "failure"]
        for job in item.get("jobs") or []
    }
    if failed_steps.get("space") != ["release hygiene on the built Space"]:
        problems.append(f"the wave-17 space failed steps are {failed_steps.get('space')}, not the release-hygiene step")
    if failed_steps.get("validate") != ["make validate (self-attributing validation log)"]:
        problems.append(f"the wave-17 validate failed steps are {failed_steps.get('validate')}, not make validate")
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
    branches: dict[str, list[dict[str, Any]]] = {INTEGRATED_BRANCH: [], RESCUE_BRANCH: [], W17_BRANCH: []}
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
    focus_item = focus or (branches[W17_BRANCH][0] if branches[W17_BRANCH] else found["runs"][0])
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
    for branch, expected_ids in ((INTEGRATED_BRANCH, INTEGRATED_IDS), (RESCUE_BRANCH, [RESCUE_ID]), (W17_BRANCH, [W17_ID])):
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
    """The production close-order and endgame controls the real integration must use.

    The `close_runs.executed(2)` model remains a control for red candidates repaired forward; it
    is not a claim that the five owed historical rows were all close candidates. The real order
    preparation is the narrow endgame tail: after the content repair, the run record is retaken,
    the red ledger is written from it, the adversarial audit is retaken in its post-ledger phase,
    the offline run-order gate runs, the checklist is regenerated from the settled ledger, and
    only then the privacy absence record and candidate path continue. In a wide restart the
    pre-push audit-currency phase remains a separate earlier use of the same audit record.
    """
    order = close_runs.executed(2)
    walked = close_runs.walk(order)
    red_events = [event for event in order if isinstance(event, close_runs.RunEnds) and event.conclusion != close_runs.SUCCESS]
    tail = list(close_endgame.narrow_tail())
    wide = list(close_endgame.endgame_order(wide_fix=True))
    return {
        "execution": "close_runs.executed(2): the first push and two repair candidates red, then a green candidate",
        "violations": walked.violations,
        "owed_after_the_order": walked.owed,
        "red_run_endings": [{"push": event.push, "conclusion": event.conclusion} for event in red_events],
        "three_red_candidates_are_modelled": len(red_events) == 3,
        "rescue_branch_is_not_a_close_candidate": True,
        "owed_historical_rows_are_evidence_not_candidate_count": True,
        "real_close_tail_after_forward_repair": tail,
        "wide_restart_order_after_validate_held_repair": wide,
        "close_endgame_order_control_failures": close_endgame.order_control_failures(),
        "run_record_is_before_red_ledger": tail.index("ci-runs-record") < tail.index("ci-red-ledger"),
        "red_ledger_is_before_postledger_audit": tail.index("ci-red-ledger") < tail.index("close-verifier-adversarial-audit-after-ledger"),
        "postledger_audit_is_before_run_order_gate": tail.index("close-verifier-adversarial-audit-after-ledger") < tail.index("close-runs-settled"),
        "run_order_gate_is_before_checklist": tail.index("close-runs-settled") < tail.index("close-integration-checklist"),
        "red_ledger_is_before_checklist": tail.index("ci-red-ledger") < tail.index("close-integration-checklist"),
        "checklist_is_before_privacy_absence": tail.index("close-integration-checklist") < tail.index("privacy-absence"),
        "red_ledger_is_before_run_order_gate": tail.index("ci-red-ledger") < tail.index("close-runs-settled"),
        "red_ledger_is_before_privacy_absence": tail.index("ci-red-ledger") < tail.index("privacy-absence"),
        "prepush_audit_is_before_initial_push": wide.index("close-verifier-adversarial-audit") < wide.index("push-1"),
        "prepush_audit_is_distinct_from_postledger_retake": wide.index("close-verifier-adversarial-audit") < wide.index("close-verifier-adversarial-audit-after-ledger"),
        "candidate_close_is_behind_completed_success_gate": tail.index("wait-completed-success(push-2)") < tail.index("ci-record-close"),
        "completed_failure_is_not_green": close_endgame.green_gate_reason("completed", "failure") is not None,
        "red_ledger_order_in_wide_restart": wide.index("ci-runs-record") < wide.index("ci-red-ledger") < wide.index("close-verifier-adversarial-audit-after-ledger") < wide.index("close-runs-settled") < wide.index("close-integration-checklist") < wide.index("privacy-absence"),
        "lane_does_not_classify_repair_as_narrow_or_wide": True,
    }


def _run_fact(row: dict[str, Any]) -> str:
    return f"run {row['id']} on `{row['head_sha']}` (`{row['branch']}`) concluded `failure` on attempt 1"


def sample_close_report_wording(found: dict[str, Any]) -> str:
    w16_final = found["w16_input"]["data"]["verifier_report"]["final_head_validate"]
    groups = w16_final["failure_groups"]
    evidence = found["verifier_report"]["wave17_run_evidence"]
    release = evidence["release_hygiene_refusals"]
    first, second, third, rescue, wave17 = EXPECTED_RUNS
    return (
        "Five completed red pushed runs are owed to the real close as permanent pushed history. "
        f"The wave-15 rescue branch is red: {_run_fact(rescue)}, with `validate` failure while `space` and `history` succeeded. "
        "The wave-16 integrated branch was pushed three times before closure, and all three pushed-head runs are permanent red history: "
        f"{_run_fact(first)}; {_run_fact(second)}; and {_run_fact(third)}. "
        f"For wave-16 final head `{third['head_sha']}`, the hosted validate job ended {w16_final['total_failed']} failed, "
        f"{w16_final['total_passed']} passed, {w16_final['total_skipped']} skipped; the verifier divides those failures into "
        f"{groups['expected_pre_close_snapshot_hub']} expected pre-close snapshot/Hub staleness failures, "
        f"{groups['close_order_staleness_not_retaken']} close-order staleness failures not yet retaken, and "
        f"{groups['real_current_tree_defects']} real current-tree defects. "
        f"The wave-17 pushed head is red too: {_run_fact(wave17)}. Its `space` and `validate` jobs fail in release hygiene: "
        f"{release['oversize_json']} is {release['oversize_bytes']} bytes, over the tracked-file cap, and "
        f"{release['forbidden_zip_objects']} archived zip objects are forbidden file types; `history` succeeds. The validate job never reaches the test suite, "
        f"while the verifier's separate focused batch ended {evidence['focused_batch']['passed']} passed and {evidence['focused_batch']['failed']} failed. "
        "Whether the repair is a narrow fix or a wide restart, the wide order proves `close-verifier-adversarial-audit` current before `push-1`; once the close reaches hosted-run evidence the invariant order is `ci-runs-record`, then `ci-red-ledger`, then `close-verifier-adversarial-audit-after-ledger`, then `close-runs-settled`, then `close-integration-checklist`, then the privacy absence record; "
        "these rows must remain visible in the run record (`docs/CI-RUNS.*`) and the red-run ledger (`docs/CI-RED-HISTORY.*`), "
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
    w16_final = found["w16_input"]["data"]["verifier_report"]["final_head_validate"]
    groups = w16_final["failure_groups"]
    evidence = found["verifier_report"]["wave17_run_evidence"]
    release = evidence["release_hygiene_refusals"]
    required = [
        ("five" in lower and "permanent red" in lower, "the five-run permanent red set is absent"),
        ("three" in lower and "pushed" in lower and "wave-16" in lower, "the three pushed wave-16 heads are absent"),
        ("rescue" in lower, "the wave-15 rescue branch is absent"),
        ("wave-17" in lower, "the wave-17 pushed head is absent"),
        ("failure" in lower, "the failure conclusions are absent"),
        (str(w16_final["total_failed"]) in text and str(w16_final["total_passed"]) in text and str(w16_final["total_skipped"]) in text, "the wave-16 final-head validate counts are absent"),
        (str(groups["expected_pre_close_snapshot_hub"]) in text or "four" in lower, "the wave-16 expected snapshot/Hub failure count is absent"),
        (str(groups["close_order_staleness_not_retaken"]) in text or "three" in lower, "the wave-16 close-order staleness count is absent"),
        (str(groups["real_current_tree_defects"]) in text or "twelve" in lower, "the wave-16 real current-tree defect count is absent"),
        (str(release["oversize_bytes"]) in text and str(release["forbidden_zip_objects"]) in text, "the wave-17 release-hygiene counts are absent"),
        ("never reaches the test suite" in lower or "never reached the test suite" in lower, "the fact that wave-17 validate never reached the test suite is absent"),
        (str(evidence["focused_batch"]["passed"]) in text and str(evidence["focused_batch"]["failed"]) in text, "the verifier's focused-batch counts are absent"),
        (re.search(r"(?<![a-z0-9-])close-verifier-adversarial-audit(?![a-z0-9-])", lower) is not None, "the pre-push adversarial-audit currency phase is absent"),
        ("close-verifier-adversarial-audit-after-ledger" in lower, "the post-ledger adversarial-audit retake is absent"),
        ("ci-runs-record" in lower and "ci-red-ledger" in lower and "close-integration-checklist" in lower and "close-runs-settled" in lower and "privacy absence" in lower, "the real close ordering is absent"),
        ("run record" in lower or "docs/ci-runs" in lower, "the run record is not named"),
        ("red-run ledger" in lower or "docs/ci-red-history" in lower, "the red-run ledger is not named"),
        ("close report" in lower and "final integration report" in lower, "the close report or final integration report is not named"),
        ("does not rewrite attempt 1" in lower or ("attempt 1" in lower and "rewrite" in lower), "attempt-1 immutability is absent"),
        ("no commit records its own run" in lower, "the closed-head self-reference limit is absent"),
    ]
    problems += [message for holds, message in required if not holds]
    forbidden = [
        (r"\ball\s+(of\s+the\s+)?(nineteen|19)\s+failures\s+(were|are)\s+expected\b", "says all nineteen wave-16 final-head validate failures were expected"),
        (r"\bentirely\s+expected\b", "says the redness was entirely expected"),
        (r"\ba\s+(linear\s+)?chain\s+of\s+green\s+commits\b", "describes the branch as a chain of green commits"),
        (r"\bno\s+longer\s+matters\b", "erases a red attempt because of a later state"),
        (r"\berased\s+by\s+the\s+green\b", "says a later green run erases a red one"),
        (r"\bonly\s+snapshot\b|\bonly\s+expected\s+snapshot\b", "reduces the redness to expected snapshot staleness alone"),
        (r"\bvalidate\s+reached\s+the\s+test\s+suite\b", "claims the wave-17 validate job reached the test suite"),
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
        "wave17-omitted": sample.replace(f"run {W17_ID}", "run 00000000000"),
        "postledger-audit-omitted": sample.replace("`close-verifier-adversarial-audit-after-ledger`", "`close-verifier-adversarial-audit`"),
        "suite-overstated": sample.replace("never reaches the test suite", "reached the test suite"),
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
        "input_is_exact_five_run_verifier_red_set": not problems,
        "run_record_rows_carry_exact_evidence": not run_record["render_missing"],
        "close_judgement_refuses_every_red_head": all(row["red_head_is_refused_for_close"] for row in run_record["close_refusals"].values()),
        "ledger_adds_five_runs_exactly_once": sorted(ledger["first_update_added"]) == sorted(EXPECTED_IDS) and ledger["second_update_added"] == [],
        "ledger_and_record_agree_after_update": not ledger["snapshot_errors_after_update"] and not ledger["snapshot_missing_after_update"],
        "red_first_attempts_immutable_in_rerun_control": ledger["hypothetical_later_green_attempts"]["red_attempts_kept"],
        "contradictory_same_attempt_success_detected": ledger["contradictory_same_attempt_is_detected"],
        "integrated_chronology_keeps_three_red_heads_ordered": chronologies[INTEGRATED_BRANCH]["held_red_runs"] == INTEGRATED_IDS and not chronologies[INTEGRATED_BRANCH]["runs_out_of_order"],
        "rescue_chronology_keeps_real_red_commit": chronologies[RESCUE_BRANCH]["held_red_runs"] == [RESCUE_ID],
        "wave17_chronology_keeps_real_red_commit": chronologies[W17_BRANCH]["held_red_runs"] == [W17_ID] and chronologies[W17_BRANCH]["every_commit_in_this_history"],
        "no_synthetic_green_run_invented": all(not chronology["green_runs_listed"] for chronology in chronologies.values()),
        "order_model_carries_red_candidates_forward": order["three_red_candidates_are_modelled"] and order["owed_after_the_order"] == ["push-3"] and not order["violations"],
        "real_close_order_places_red_ledger_before_privacy": order["run_record_is_before_red_ledger"] and order["red_ledger_is_before_postledger_audit"] and order["postledger_audit_is_before_run_order_gate"] and order["run_order_gate_is_before_checklist"] and order["red_ledger_is_before_checklist"] and order["checklist_is_before_privacy_absence"] and order["prepush_audit_is_before_initial_push"] and order["prepush_audit_is_distinct_from_postledger_retake"] and order["red_ledger_is_before_run_order_gate"] and order["red_ledger_is_before_privacy_absence"] and order["red_ledger_order_in_wide_restart"],
        "close_endgame_controls_have_no_failure": order["close_endgame_order_control_failures"] == [],
        "completed_failure_is_not_closeable": order["completed_failure_is_not_green"],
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
            "w16_input_path": w16.INPUT,
            "w16_input_sha256": found["w16_input"]["sha256"],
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
        "wave16_final_head_validate_evidence": found["w16_input"]["data"]["verifier_report"]["final_head_validate"],
        "wave17_run_evidence": found["verifier_report"]["wave17_run_evidence"],
        "ci_runs_rehearsal": run_record,
        "ci_red_history_rehearsal": ledger,
        "branch_chronology_rehearsals": chronologies,
        "close_order_model": order,
        "close_report_wording_rehearsal": wording,
        "integration_handoff": [
            "Repair the real content defects first; this rehearsal fixes nothing and does not make release hygiene green.",
            "After the repair is classified by the real close controller, follow its order exactly. In either repair class the hosted-evidence tail is `ci-runs-record`, `ci-red-ledger`, `close-verifier-adversarial-audit-after-ledger`, `close-runs-settled`, `close-integration-checklist`, `privacy-absence`, `paper-stamp`, `push-2-freshness-gate`, `push-2`, the completed-plus-success gate, `ci-record-close`, `ci-record-close-stamp`, `push-3-freshness-gate`, `push-3`, and the closed checks; a validate-held repair uses the wide restart before that tail, including the separate pre-push `close-verifier-adversarial-audit` currency phase.",
            "At the real run-record phase, retake `docs/CI-RUNS.*` with the branches and exact owed closed heads the close planner prints; include the wave-15 rescue branch, all three wave-16 pushed heads and wave-17 pushed head whenever the observation lists them.",
            "Write the real red ledger, retake the adversarial audit in `close-verifier-adversarial-audit-after-ledger` before `close-runs-settled`, and regenerate the checklist after settlement and before the privacy absence record. Runs 47559219413, 47569991540, 47571117296, 47571313754 and 47604959066 must remain visible as first-attempt failures whenever the real record or whole-listing observation lists them.",
            "Run close-runs-preclose before the absence record; do not close a red candidate, and do not treat `completed` without conclusion `success` as green.",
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
    final = result["wave16_final_head_validate_evidence"]
    wave17 = result["wave17_run_evidence"]
    lines = [
        "# Five permanent red pushed runs: evidence-handling and close-order rehearsal",
        "",
        f"Generated by `python3 scripts/w17_red_run_ledgering_rehearsal.py --write` from `{INPUT}`; do not edit.",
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
        f"The wave-17 input excerpt was fetched `{result['input']['fetched_at']}`; the wave-16 input it extends is `{result['input']['w16_input_path']}`. For wave-16 final head `e2aeade1dd323d93c058d0de84d11a562cf87cc1`, the verifier reports validate as {final['total_failed']} failed, {final['total_passed']} passed, {final['total_skipped']} skipped: {final['failure_groups']['expected_pre_close_snapshot_hub']} expected pre-close snapshot/Hub staleness, {final['failure_groups']['close_order_staleness_not_retaken']} close-order staleness not yet retaken, and {final['failure_groups']['real_current_tree_defects']} real current-tree defects. For wave-17, release hygiene refuses `{wave17['release_hygiene_refusals']['oversize_json']}` at {wave17['release_hygiene_refusals']['oversize_bytes']} bytes and {wave17['release_hygiene_refusals']['forbidden_zip_objects']} archived zip objects; validate never reaches the test suite, while the verifier's separate focused batch ended {wave17['focused_batch']['passed']} passed and {wave17['focused_batch']['failed']} failed.",
        "",
        "## CI-RUNS rehearsal",
        "",
        "A memory-only run-record-shaped snapshot carries the five rows as data. The production rendering lines that carry them are:",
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
        f"The production order model `{result['close_order_model']['execution']}` has no violation and leaves {result['close_order_model']['owed_after_the_order']} owed at the end. The rescue branch is evidence to ledger, not a candidate in the integrated branch's close order. The owed historical rows are evidence; that model's red-candidate count is not a count of them.",
        "",
        "The invariant hosted-evidence close tail after forward repair is:",
        "",
        "```text",
        "\n".join(result["close_order_model"]["real_close_tail_after_forward_repair"]),
        "```",
        "",
        "In particular `ci-runs-record` precedes `ci-red-ledger`; `ci-red-ledger` precedes `close-verifier-adversarial-audit-after-ledger`; the post-ledger audit precedes `close-runs-settled`; settlement precedes `close-integration-checklist`; and both ledger-moved procedural artifacts precede `privacy-absence`. The candidate close is behind the completed-plus-success gate. In the wide restart the distinct pre-push `close-verifier-adversarial-audit` currency phase precedes `push-1`, while the same hosted-evidence tail ordering holds after the ledger; this rehearsal deliberately does not classify the coming repair as narrow or wide.",
        "",
        "If the repair moves a validate-held record, the production wide restart order is:",
        "",
        "```text",
        "\n".join(result["close_order_model"]["wide_restart_order_after_validate_held_repair"]),
        "```",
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
        "- The input is five API excerpts across two committed inputs plus verbatim verifier excerpts; it is not a live observation now.",
        "- The rehearsal does not repair release hygiene, the adversarial audit, boundary/fuzz/adoption surfaces, the held-run packet, post-delete rehearsal, or any other blocking defect.",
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
                print(f"w17-red-run-ledgering-rehearsal: {problem}")
            if not problems:
                print("w17-red-run-ledgering-rehearsal: wording carries every red run, the rescue run, ledger placement, failure split, attempt semantics and self-reference limit")
            return 1 if problems else 0
        if args.write:
            write(_ROOT)
            print(f"w17-red-run-ledgering-rehearsal: wrote {OUT_JSON} and {OUT_MD}; scratch only, no real ledger touched")
            return 0
        problems = check(_ROOT)
        for problem in problems:
            print(f"w17-red-run-ledgering-rehearsal: {problem}")
        if not problems:
            print("w17-red-run-ledgering-rehearsal: committed packet is the fresh five-run scratch rehearsal; no real ledger touched")
        return 1 if problems else 0
    except (RehearsalError, OSError, json.JSONDecodeError) as error:
        print(f"w17-red-run-ledgering-rehearsal: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
