"""Wave 14's validation evidence is archived, including the closed head's own green run.

The wave-14 verifier's N3 was structural: `docs/CI-RUNS.json` at `95d95b8` could not list a run
of that same commit. The evidence archive is the place the project keeps exactly that kind of
late evidence. These tests hold the archived reports, the three run observations, and the two
local validation logs the reports cite. They type run ids and commit prefixes as identifiers;
status, conclusion, Python version and counts are read from the archived bytes.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, cast

_REPO = Path(__file__).resolve().parent.parent
MANIFEST = _REPO / "docs" / "archive" / "MANIFEST.json"
HEAD = "95d95b8b4c1bc27192a7c6b358bbb3e269829328"
BRANCH = "hillclimb/w14-integrated-vernier"
RUNS = {47309593633: "failure", 47322167089: "success", 47331056123: "success"}
FINAL_RUN = 47331056123


def _manifest() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(MANIFEST.read_text()))


def _entries(kind: str) -> list[dict[str, Any]]:
    return [e for e in _manifest()["objects"] if e.get("kind") == kind]


def _object(entry: dict[str, Any]) -> Path:
    return cast(Path, _REPO / entry["object"])


def _reports() -> dict[str, dict[str, Any]]:
    found = [e for e in _entries("report") if e.get("wave") == 14]
    assert {e.get("role") for e in found} == {"integration-report", "independent-verifier-report"}
    return {str(e["role"]): e for e in found}


def _cited(report: dict[str, Any], ending: str) -> dict[str, Any]:
    found = [
        e
        for e in _entries("cited-file")
        if e.get("cited_by") == report["object"] and str(e.get("cited_as", "")).endswith(ending)
    ]
    assert len(found) == 1, f"{ending}: {len(found)} cited objects under {report['title']}"
    return found[0]


def _run_observation(run_id: int) -> dict[str, Any]:
    wanted = f"run {run_id}"
    found = [e for e in _entries("ci-run-observation") if e.get("title") == wanted]
    assert len(found) == 1, f"{wanted}: {len(found)} observations"
    return cast(dict[str, Any], json.loads(_object(found[0]).read_text()))


def test_both_wave_14_reports_are_archived_against_the_same_closed_head() -> None:
    for report in _reports().values():
        assert report["describes"]["branch"] == BRANCH
        assert report["describes"]["commit"] == HEAD
        assert HEAD[:12] in _object(report).read_text()


def test_the_three_wave_14_branch_runs_are_archived_as_they_finished() -> None:
    for run_id, conclusion in RUNS.items():
        observed = _run_observation(run_id)
        assert observed["run"]["id"] == run_id
        assert observed["run"]["head_branch"] == BRANCH
        assert observed["run"]["status"] == "completed"
        assert observed["run"]["conclusion"] == conclusion
        assert observed["jobs"], f"run {run_id}: jobs missing"


def test_the_closed_heads_own_run_is_in_the_archive_even_though_no_run_record_could_hold_it() -> None:
    observed = _run_observation(FINAL_RUN)
    assert observed["run"]["head_sha"] == HEAD
    assert observed["run"]["event"] == "push"
    assert {job["name"]: job["conclusion"] for job in observed["jobs"]} == {
        "history": "success",
        "space": "success",
        "validate": "success",
    }


def test_the_verifiers_final_validate_log_is_the_one_the_report_cites() -> None:
    report = _reports()["independent-verifier-report"]
    log = _object(_cited(report, "orchestrator-validate-95d95b8.log")).read_text()
    first, last = log.splitlines()[0], log.splitlines()[-1]
    assert f"head={HEAD}" in first
    assert "python=Python 3.11.18" in first
    assert last.startswith("rc=0 end=")
    summary = re.search(r"=+\s*(\d+) passed, (\d+) skipped in [0-9.]+s", log)
    assert summary is not None
    assert int(summary.group(1)) > 0 and int(summary.group(2)) >= 0
    rejected = {
        "system-python-rc2.log": "rc=2 end=2026-12-04T13:10:25Z",
        "python315-missing-deps-rc2.log": "rc=2 end=2026-12-04T13:11:43Z",
    }
    for name, ending in rejected.items():
        text = _object(_cited(report, name)).read_text()
        assert f"head={HEAD}" in text.splitlines()[0]
        assert text.rstrip().endswith(ending)


def test_the_integrations_validate_log_is_preserved_and_its_missing_provenance_stays_visible() -> None:
    """The integration log ends rc 0 but, unlike the verifier's orchestrator log, does not say
    which head or interpreter produced it. Archiving it must not upgrade it into that evidence."""
    report = _reports()["integration-report"]
    local = _object(_cited(report, "validate-5350b4c.log")).read_text()
    assert local.rstrip().endswith("rc=0")
    assert "head=" not in local.splitlines()[0] and "python=" not in local.splitlines()[0]


def test_the_red_hosted_log_is_the_cited_bytes() -> None:
    report = _reports()["integration-report"]
    hosted_entry = _cited(report, "hosted-47309593633-validate.log")
    hosted = _run_observation(47309593633)
    excerpt = next(x for x in hosted["log_excerpts"] if x["job"] == "validate")
    assert hosted_entry["sha256"] == excerpt["log_sha256"]
    assert hosted_entry["bytes"] == excerpt["log_bytes"]
