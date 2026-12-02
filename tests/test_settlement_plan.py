"""A wave's status corrections are recorded from a plan file, all of them or none, through the archive's own rules.

`scripts/settlement_plan.py`. The repositories are `tests/test_evidence_archive.py`'s; no network.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import evidence_archive as ea  # noqa: E402
import settlement_plan as sp  # noqa: E402
# `_no_branch_from_the_workflow` is the archive tests' autouse fixture and has to be in this module to be used here:
# rule 11 of the archive reads $GITHUB_REF_NAME, and on a run for an integrated branch the small repositories below
# were read as that integration's tree and refused for the waves they do not hold (run 46926212125 on fa268b7).
from tests.test_evidence_archive import (  # noqa: E402, F401
    RUN_A,
    RUN_B,
    _findings,
    _git,
    _manifest,
    _no_branch_from_the_workflow,
    _second_report,
    repo,
)


def _plan(*items: dict[str, Any], wave: int = 1) -> dict[str, Any]:
    return {"schema": sp.PLAN_SCHEMA, "wave": wave, "settlements": list(items)}


def test_a_plan_of_settlements_is_recorded_whole_names_reports_by_role_and_can_be_run_again(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, rel = repo
    verifier = _second_report(root, tmp_path, sha, f"verifier, head {sha[:7]}.\n- check-x: ok; the integrator had not rerun it.\n")
    by_run = {"report": "integration-report", "quote": f"run {RUN_B} was in progress when written.", "by": str(RUN_B)}
    by_report = {"report": "integration-report", "quote": "See docs/AVAILABILITY.md.", "by": "independent-verifier-report", "by_quote": "check-x: ok; the integrator had not rerun it."}
    done, skipped = sp.settle_plan(root, _plan(by_run, by_report), now="2026-02-01T00:00:00Z")
    assert len(done) == 2 and skipped == []
    recorded = _manifest(root)["settlements"]
    assert {(s["report"], s["kind"]) for s in recorded} == {(rel, ea.SETTLED_BY_RUN), (rel, ea.SETTLED_BY_REPORT)}
    assert {s["by"] for s in recorded if s["kind"] == ea.SETTLED_BY_REPORT} == {verifier}
    # recorded when the plan was applied, at the commit it was applied on: not when the evidence was written
    assert all(s["recorded"] == {"at_commit": _git(root, "rev-parse", "HEAD"), "utc": "2026-02-01T00:00:00Z"} for s in recorded)
    assert (root / ea.INDEX).read_text() == ea.render(root, _manifest(root)) and "check-x: ok; the integrator had not rerun it." in (root / ea.INDEX).read_text()
    before = (root / ea.MANIFEST).read_bytes()
    done, skipped = sp.settle_plan(root, _plan(by_run, by_report), now="2026-03-01T00:00:00Z")
    assert done == [] and len(skipped) == 2 and (root / ea.MANIFEST).read_bytes() == before
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "settled by plan")
    assert _findings(root) == []


def test_a_plan_with_one_item_that_does_not_hold_records_nothing(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, _ = repo
    good = {"report": "integration-report", "quote": f"run {RUN_B} was in progress when written.", "by": str(RUN_B)}
    before = (root / ea.MANIFEST).read_bytes()
    for bad, match in (
        ({"report": "integration-report", "quote": "the run was still going", "by": str(RUN_B)}, "its quote is not, character for character"),
        ({"report": "integration-report", "quote": "See docs/AVAILABILITY.md.", "by": "46000000009"}, "is not in the archive: a run needs an observation"),
        ({"report": "independent-verifier-report", "quote": "x", "by": str(RUN_A)}, "wave 1 has no archived 'independent-verifier-report'"),
        ({"report": "integration-report", "quote": "See docs/AVAILABILITY.md.", "by": str(RUN_A), "note": "it passed"}, "it has no free text"),
    ):
        with pytest.raises(SystemExit, match=match):
            sp.settle_plan(root, _plan(good, bad))
        assert (root / ea.MANIFEST).read_bytes() == before
    with pytest.raises(SystemExit, match="a plan is"):
        sp.settle_plan(root, {"wave": 1, "settlements": []})
    with pytest.raises(SystemExit, match="wave 2 has no archived"):
        sp.settle_plan(root, _plan(good, wave=2))


def test_the_committed_plans_are_plans_and_carry_no_free_text() -> None:
    """A plan is typed and is held to nothing until it is applied; what can be held now is its shape."""
    plans = sorted((_REPO / "scripts" / "settlement_plans").glob("wave-*.json"))
    assert plans, "the wave-8 plan is part of this lane"
    for path in plans:
        plan = json.loads(path.read_text())
        assert plan["schema"] == sp.PLAN_SCHEMA and path.name == f"wave-{plan['wave']}.json"
        for item in plan["settlements"]:
            assert set(item) <= sp._PLAN_ITEM_FIELDS and item["report"] in ea.ROLES
            assert item["quote"] == item["quote"].strip() and "\n" not in item["quote"]
            assert (item["by"] in ea.ROLES) == ("by_quote" in item) and (item["by"] in ea.ROLES or item["by"].isdigit())
    manifest = json.loads((_REPO / ea.MANIFEST).read_text())
    for path in plans:
        plan = json.loads(path.read_text())
        reports = {e["role"]: e for e in manifest["objects"] if e["kind"] == ea.REPORT and e.get("wave") == plan["wave"]}
        if len(reports) < 2:
            continue  # the wave is not archived in this tree yet: the plan is applied by the integration
        for item in plan["settlements"]:
            assert ea._quoted_line((_REPO / reports[item["report"]]["object"]).read_text(), item["quote"]) is not None, item["quote"]
            if item["by"] in ea.ROLES:
                assert ea._quoted_line((_REPO / reports[item["by"]]["object"]).read_text(), item["by_quote"]) is not None, item["by_quote"]


def test_makefile_wires_the_settlement_plan() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "\tpython3 scripts/settlement_plan.py --plan $(or $(PLAN),scripts/settlement_plans/wave-$(WAVE).json)\n" in makefile
    assert ".PHONY: evidence-archive-settle ci-record-previous-close\n" in makefile
