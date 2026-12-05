"""Regression controls for the late decision entry on commit `3fb352e`'s two assertion changes.

The old assertions were right for the records that existed when they were written and wrong as
universals once D211's conditional fourth file passed. These tests pin both readings as behavior,
not as prose: all four named files failing with no counterfactual is still `not decidable`; the
fourteenth integration's shape, three required files failing because the conditional file passed,
is `does not hold` under the floor rule and `both rules refuse` as a run outcome.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import history_waiver_followup as hwf  # noqa: E402
import waiver_rule_decision as pkg  # noqa: E402


def _case(files: tuple[str, ...]) -> dict[str, Any]:
    return {
        "targets_failed": sorted((*hwf.SNAPSHOT_GATES, "test")),
        "test_files_failed": sorted(files),
        "tracked_files_written": [],
        "counterfactual": None,
    }


def _record_with_files(tmp_path: Path, name: str, files: tuple[str, ...], baseline: tuple[str, ...]) -> Path:
    record = json.loads((_REPO / hwf.REPORT_JSON).read_text())
    step = pkg._validate_step(record["removal_rehearsal"])
    assert step is not None
    observed = step["observed"]
    observed["test_files_failed"] = sorted(files)
    observed["baseline_test_files_failed"] = sorted(baseline)
    observed["expected_test_files"] = sorted(files)
    path = tmp_path / name
    path.write_text(json.dumps(record))
    return path


def test_the_old_assertions_case_and_the_new_records_case_are_both_pinned(tmp_path: Path) -> None:
    all_named = pkg.read_case(_case(hwf.SNAPSHOT_TESTS))
    assert all_named[pkg.EQUALITY]["reading"] == pkg.HOLDS
    assert all_named[pkg.FLOOR]["reading"] == pkg.UNDECIDABLE
    assert pkg.outcome_of(all_named).startswith("not decidable")

    conditional_passed = pkg.read_case(_case(hwf.REQUIRED_SNAPSHOT_TESTS))
    assert conditional_passed[pkg.EQUALITY]["reading"] == pkg.REFUSES
    assert conditional_passed[pkg.FLOOR]["reading"] == pkg.REFUSES
    assert pkg.outcome_of(conditional_passed) == "both rules refuse"

    written_input = _case(hwf.SNAPSHOT_TESTS)
    written_input["tracked_files_written"] = ["docs/DECISIONS.md"]
    written = pkg.read_case(written_input)
    assert written[pkg.EQUALITY]["reading"] == pkg.REFUSES
    assert written[pkg.FLOOR]["reading"] == pkg.REFUSES
    assert pkg.outcome_of(written) == "both rules refuse"

    all_four_path = _record_with_files(tmp_path, "all-four.json", hwf.SNAPSHOT_TESTS, hwf.CONDITIONAL_SNAPSHOT_TESTS)
    assert pkg.read_run(all_four_path)["outcome"].startswith("not decidable")
    three_path = _record_with_files(tmp_path, "three-required.json", hwf.REQUIRED_SNAPSHOT_TESTS, ())
    assert pkg.read_run(three_path)["outcome"] == "both rules refuse"


def test_the_late_entry_is_present_once_and_carries_the_exact_reversal() -> None:
    text = (_REPO / "docs" / "DECISIONS.md").read_text()
    entries = re.finditer(r"^## (D\d+) — [^\n]*\n(.*?)(?=^## D\d+ |\Z)", text, re.M | re.S)
    matches = [found.group(2) for found in entries if "3fb352e55cc6c3c0b1a23a61cddbf22fdd699632" in found.group(2)]
    assert len(matches) == 1
    body = matches[0]
    for phrase in (
        "3fb352e55cc6c3c0b1a23a61cddbf22fdd699632",
        "This entry is late",
        "`not decidable`",
        "`does not hold`",
        "`both rules refuse`",
        "tests/test_decision_entry_3fb352e_assertion_repair.py",
        "**Reversal.** Revert this entry's commit together with commit `3fb352e55cc6c3c0b1a23a61cddbf22fdd699632`",
    ):
        assert phrase in body
