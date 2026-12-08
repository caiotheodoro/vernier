"""The owner's decision package on the waiver rehearsal's rule decides nothing and is computed.

`scripts/waiver_rule_decision.py` writes `docs/WAIVER-RULE-DECISION.{json,md}` from four evidence
files under `docs/observations/waiver-rehearsal/`. These tests hold:

- the two committed files are what the script computes now, and every link of the causal chain
  stands on the evidence;
- the two run files are the unmerged branch's, byte for byte, where the clone holds that branch;
- the script's reading of each rule is that rule's own: the equality reading is the committed
  records' and the full run's, and the floor-and-counterfactual reading is what the unmerged
  rule's `validate_verdict`, loaded from the commit that was rehearsed, gives on every case;
- the constructed cases are marked as constructed and differ where they are said to;
- the package changes nothing: the rule in the checkout is still equality with four names, the
  rehearsal does not import the package, and no target of it is a prerequisite of validate;
- the preflight refuses the situation the tenth wave's run was started in.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import history_waiver_followup as hwf  # noqa: E402
import waiver_rehearsal_chain as chain  # noqa: E402
import waiver_rule_decision as pkg  # noqa: E402


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    return pkg.build(_REPO)


def _holds_source() -> bool:
    return pkg.has_commit(_REPO, pkg.SOURCE_COMMIT) and pkg.has_commit(_REPO, pkg.REHEARSED_COMMIT)


def _booleans(node: Any, path: str = "") -> list[str]:
    if isinstance(node, bool):
        return [path]
    if isinstance(node, dict):
        return [p for k, v in node.items() for p in _booleans(v, f"{path}.{k}")]
    if isinstance(node, list):
        return [p for i, v in enumerate(node) for p in _booleans(v, f"{path}[{i}]")]
    return []


def test_the_committed_package_is_what_the_script_computes() -> None:
    assert pkg.check(_REPO) == []


def test_every_link_of_the_causal_chain_stands_and_names_where_it_is_read_from(record: dict[str, Any]) -> None:
    assert record["causal_chain_stands"] == pkg.YES
    assert [link["link"] for link in record["causal_chain"]] == list(range(1, len(record["causal_chain"]) + 1))
    for link in record["causal_chain"]:
        assert link["stands"] == pkg.YES, link
        assert "docs/observations/waiver-rehearsal/" in link["read_from"] or "computed here" in link["read_from"]


def test_a_chain_whose_evidence_says_otherwise_does_not_stand(tmp_path: Path) -> None:
    for rel in pkg.EVIDENCE:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes((_REPO / rel).read_bytes())
    cause = json.loads((tmp_path / pkg.CAUSE).read_text())
    cause["commits"]["rehearsed"]["gate"]["exit"] = 0  # had the gate passed on the commit, the failure would not be the commit's
    (tmp_path / pkg.CAUSE).write_text(json.dumps(cause))
    built = pkg.build(tmp_path)
    assert built["causal_chain_stands"] == pkg.NO
    assert built["whose_failure"].startswith("not established")
    assert [link["link"] for link in built["causal_chain"] if link["stands"] == pkg.NO] == [2]


def test_the_record_carries_no_boolean(record: dict[str, Any]) -> None:
    """Each reading needs a third word (not observed), so none is a boolean; and a boolean named
    `holds` on a dated record is what scripts/check_registered_boundaries.py exists to refuse."""
    assert _booleans(record) == []
    assert _booleans(json.loads((_REPO / pkg.RECORD).read_text())) == []


def test_the_two_run_files_are_the_unmerged_branchs_byte_for_byte(record: dict[str, Any]) -> None:
    by_path = {e["path"]: e for e in record["evidence_files"]}
    for rel in pkg.EVIDENCE:
        assert by_path[rel]["git_blob"] == pkg.git_blob_id((_REPO / rel).read_bytes())
    if not _holds_source():
        pytest.skip(f"this clone does not hold {pkg.SOURCE_BRANCH}")
    for rel in pkg.IMPORTED:
        theirs = subprocess.run(["git", "rev-parse", f"{pkg.SOURCE_COMMIT}:{rel}"], cwd=_REPO, capture_output=True, text=True, check=True).stdout.strip()
        assert by_path[rel]["git_blob"] == theirs


def test_the_equality_reading_is_the_rule_in_this_checkout() -> None:
    """The committed record's validate step was decided by `rehearse_removal`'s own comparison."""
    step = pkg._validate_step(hwf.load(_REPO)["removal_rehearsal"])
    assert step is not None
    reading = pkg.read_case(pkg._case_from_step(step))
    if "baseline_test_files_failed" in step["observed"]:  # a record of D211's rule: its own function reads it
        seen = step["observed"]
        assert hwf.removal_leaves_only_the_snapshots(seen["targets_failed"], seen["test_files_failed"], seen["also_changed"], seen["baseline_test_files_failed"]) == step["ok"]
    else:  # a record of D149's typed list
        assert (reading[pkg.EQUALITY]["reading"] == pkg.HOLDS) == step["ok"]
    # No counterfactual is observed by either rule's rehearsal, so the unmerged floor rule cannot say
    # `holds` of the committed record. Until the fourteenth integration's record (taken at b98baf3
    # under D211's rule) this line asserted `not decidable` outright, because every committed record
    # had all four named files failing. That record has three: the conditional fourth file passed
    # before and after the removal, so the floor's second statement is no, and its reading is
    # `does not hold`. The assertion now follows the record; the hosted run of d08ef12 failed on the
    # old one.
    floor_met = set(hwf.SNAPSHOT_TESTS) <= set(step["observed"]["test_files_failed"])
    assert reading[pkg.FLOOR]["reading"] == (pkg.UNDECIDABLE if floor_met else pkg.REFUSES)


def test_the_readings_of_the_full_run_are_what_its_own_file_says(record: dict[str, Any]) -> None:
    full = json.loads((_REPO / pkg.FULL_RUN).read_text())
    row = next(r for r in record["runs"] if r["id"].startswith("full-run-"))
    assert row["not_named_and_failed"] == full["under_d149_equality"]["not_named_and_failed"]
    assert row[pkg.EQUALITY]["reading"] == pkg.REFUSES and not full["under_d149_equality"]["test_files_failed_equal_the_four_named"]
    assert {k: v == pkg.YES for k, v in row[pkg.FLOOR]["statements"].items()} == full["under_d178_rule"]
    probe = next(r for r in record["runs"] if r["id"].startswith("narrowed-probe-"))
    assert {k: v == pkg.YES for k, v in probe[pkg.FLOOR]["statements"].items()} == full["narrowed_probe_before_it"]["validate_step_observed"]["verdict"]


def test_the_floor_reading_is_the_unmerged_rules_own_on_every_case(tmp_path: Path) -> None:
    if not _holds_source():
        pytest.skip(f"this clone does not hold {pkg.SOURCE_BRANCH}")
    text = subprocess.run(["git", "show", f"{pkg.REHEARSED_COMMIT}:scripts/history_waiver_followup.py"], cwd=_REPO, capture_output=True, text=True, check=True).stdout
    path = tmp_path / "hwf_as_rehearsed.py"
    path.write_text(text)
    spec = importlib.util.spec_from_file_location("hwf_as_rehearsed", path)
    assert spec is not None and spec.loader is not None
    theirs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(theirs)
    assert theirs.SNAPSHOT_TESTS == hwf.SNAPSHOT_TESTS and theirs.SNAPSHOT_GATES == hwf.SNAPSHOT_GATES
    compared = 0
    for case in [*pkg.cases(_REPO), *pkg.constructed_cases(_REPO)]:
        if case.get("counterfactual") is None or case["tracked_files_written"] is None:
            continue
        verdict = theirs.validate_verdict(case["targets_failed"], case["test_files_failed"], case["tracked_files_written"], case["counterfactual"])
        ours = pkg.floor_reading(case["targets_failed"], case["test_files_failed"], case["tracked_files_written"], case["counterfactual"])
        assert {k: v == pkg.YES for k, v in ours["statements"].items()} == verdict, case["id"]
        assert case["counterfactual"]["holds"] == theirs.counterfactual_holds(case["counterfactual"]), case["id"]
        compared += 1
    assert compared == 2 + len(pkg.constructed_cases(_REPO))  # the probe, the full run, every construction


def test_no_run_on_file_holds_under_the_unmerged_rule_or_separates_the_rules(record: dict[str, Any]) -> None:
    summary = record["summary"]
    assert summary["full_runs_that_hold_under_floor_and_counterfactual"] == 0
    assert summary["runs_on_which_the_two_rules_differ"] == []
    assert summary["of_those_said_to_hold_when_committed"] == summary["committed_records_of_the_equality_rule"]
    assert record["decides"].startswith("nothing")


def test_the_wave22_negative_retake_is_an_observed_run_without_changing_the_negative_result(record: dict[str, Any]) -> None:
    row = next(r for r in record["runs"] if r["id"] == "not-held-run-6af3dc8")
    assert row["source"] == pkg.W22_NEGATIVE
    assert row["rehearsed_commit"] == "6af3dc85abfbafb5399564a43f117cf9eebb8489"
    assert row["said_then"] == "does not hold"
    assert row[pkg.EQUALITY]["reading"] == "does not hold"
    assert row[pkg.FLOOR]["reading"] == "does not hold"
    assert row["the_two_rules"] == "agree"
    assert "post-delete shape failures before its validation step" in row["what"]
    assert pkg.W22_NEGATIVE in {e["path"] for e in record["evidence_files"]}
    assert "wave-19, first wave-21, wave-22 and wave-23 records" in record["summary"]["survivorship"]
    assert record["summary"]["full_runs_that_hold_under_floor_and_counterfactual"] == 0


def test_the_wave23_negative_retake_is_an_observed_run_with_shape_rows_holding(record: dict[str, Any]) -> None:
    row = next(r for r in record["runs"] if r["id"] == "not-held-run-172c797")
    assert row["source"] == pkg.W23_NEGATIVE
    assert row["rehearsed_commit"] == "172c7976e291e2c08b2f52165722616441c452ea"
    assert row["said_then"] == "does not hold"
    assert row[pkg.EQUALITY]["reading"] == "does not hold"
    assert row[pkg.FLOOR]["reading"] == "does not hold"
    assert row["the_two_rules"] == "agree"
    assert "repaired pre-validation shape rows holding" in row["what"]
    assert pkg.W23_NEGATIVE in {e["path"] for e in record["evidence_files"]}
    assert record["summary"]["runs_on_file"] == 15


def test_the_constructed_cases_are_marked_and_differ_where_they_are_said_to(record: dict[str, Any]) -> None:
    assert all(r["kind"] == pkg.OBSERVED for r in record["runs"])
    by_id = {c["id"]: c for c in record["constructed_cases"]}
    assert all(c["kind"] == pkg.CONSTRUCTED and c["edit"] for c in by_id.values())
    assert by_id["constructed-fifth-failure-absent"]["outcome"] == "both rules hold"
    assert by_id["constructed-fifth-file-holds-a-snapshot"]["outcome"] == "floor-and-counterfactual holds, equality refuses"
    assert by_id["constructed-named-file-fails-for-another-cause"]["outcome"] == "equality holds, floor-and-counterfactual refuses"
    assert by_id["constructed-named-file-passes"]["outcome"] == "both rules refuse"
    assert by_id["constructed-tracked-file-written"]["outcome"] == "both rules refuse"
    assert {c["outcome"] for c in by_id.values()} == {o["outcome"] for o in record["outcomes_decided_before_the_run"]}


def test_the_harvested_records_are_in_this_history() -> None:
    rows = json.loads((_REPO / pkg.RECORD_HISTORY).read_text())["records"]
    assert rows
    if not all(pkg.has_commit(_REPO, row["first_committed_in"]) for row in rows):
        pytest.skip("a shallow clone does not hold the commits the records were committed in")
    again = {(r["rehearsed_commit"], r["observed_at"]): r for r in pkg.harvest(_REPO)["records"]}
    for row in rows:  # a record retaken after the harvest adds a row to git and takes none away
        assert again[(row["rehearsed_commit"], row["observed_at"])] == row


def test_the_package_changes_nothing_and_names_the_rules_authority() -> None:
    assert pkg.checkout_rule() == pkg.BASELINE  # D211 changed the rule, in its own entry; this package did not
    record = pkg.build(_REPO)
    assert record["rule_authority"]["owner_adjudicated"] == pkg.NO
    assert record["rule_authority"]["entries"] == ["D211", "D222"]
    rendered = (_REPO / pkg.RENDERING).read_text()
    assert "integration's authority, not the owner's" in rendered
    assert len(hwf.SNAPSHOT_TESTS) == 4 and len(hwf.REQUIRED_SNAPSHOT_TESTS) == 3
    for script in ("history_waiver_followup.py", "history_waiver_owner.py", "waiver_rehearsal_chain.py", "history_waiver_cleanup.py"):
        assert "waiver_rule_decision" not in (_REPO / "scripts" / script).read_text()
    validate = next(line for line in (_REPO / "Makefile").read_text().splitlines() if line.startswith("validate:"))
    assert "waiver-rule-decision" not in validate and "waiver-rehearsal-preflight" not in validate


def test_the_late_entry_records_the_assertions_changed_during_the_close() -> None:
    decisions = (_REPO / "docs" / "DECISIONS.md").read_text()
    start = decisions.index("A hostile reading of the fourteenth close and of its verifier")
    entry = decisions[start:]  # content, not the lane's temporary entry number: integrations renumber entries
    assert "`3fb352e` changed two assertions" in entry
    assert "missing dated record, written late" in entry
    assert "does not make it owner-approved" in entry
    assert "N2 is the one finding this entry closes" in entry


# --- the preflight --------------------------------------------------------------------------------


def _chain(*, stale: tuple[str, ...] = (), running: dict[str, Any] | None = None) -> Any:
    problems = {s.key: (["stale"] if s.key in stale else []) for s in chain.STEPS}
    return SimpleNamespace(
        CHEAP_GATES=chain.CHEAP_GATES, NARROW_TESTS=chain.NARROW_TESTS, BY_KEY=chain.BY_KEY, POST_DELETE=chain.POST_DELETE,
        still_running=lambda events: running, journal_read=lambda root: [], detect=lambda root: (problems, set()), order=chain.order,
    )  # fmt: skip


def _answers(found: dict[str, Any]) -> dict[str, str]:
    return {c["check"]: c["answer"] for c in found["checks"]}


def test_preflight_refuses_the_situation_the_tenth_waves_run_was_started_in(tmp_path: Path) -> None:
    asked: list[str] = []

    def runner(root: Path, command: str) -> tuple[int, str]:
        asked.append(command)
        return (2 if command == f"make {pkg.CAUSE_GATE}" else 0), ""

    found = pkg.preflight(_REPO, rule=pkg.BASELINE, keep_log=tmp_path / "validate.log", runner=runner, chain=_chain())
    assert asked == [f"make {g}" for g in chain.CHEAP_GATES] and f"make {pkg.CAUSE_GATE}" in asked
    assert _answers(found)["the cheap gates pass on this commit"] == "FAILS"
    assert found["verdict"] == pkg.NO_GO


def test_preflight_asks_each_prerequisite_and_says_when_the_baseline_was_not_asked(tmp_path: Path) -> None:
    found = pkg.preflight(_REPO, rule=pkg.BASELINE, keep_log=tmp_path / "validate.log", runner=lambda root, command: (0, ""), chain=_chain())
    answers = _answers(found)
    assert answers["the checkout carries the rule to be rehearsed"] == "ok"
    assert answers["the cheap gates pass on this commit"] == "ok"
    assert answers["the validate log is kept in a file outside the tree"] == "ok"
    assert answers["nothing but the snapshots' and the waiver's own files fails on this commit before the removal"] == pkg.NOT_ASKED
    assert found["tier"].startswith("partial")
    assert str(tmp_path / "validate.log") in found["command"]


def test_preflight_refuses_the_other_rule_a_log_inside_the_tree_a_stale_patch_and_a_running_step() -> None:
    quiet = lambda root, command: (0, "")  # noqa: E731
    found = pkg.preflight(_REPO, rule=pkg.FLOOR, keep_log=_REPO / "docs" / "validate.log", runner=quiet, chain=_chain(stale=("removal-patch", "space-stats"), running={"command": "make x", "pid": 1}))
    answers = _answers(found)
    assert answers["the checkout carries the rule to be rehearsed"] == "FAILS"
    assert answers["the rule's files here are still the base the unmerged rule was cut from (plan, step 2)"] == "FAILS"  # D211 edited the rule's script and tests on this line: the plan's checkout of the unmerged files would lose it
    assert answers["the validate log is kept in a file outside the tree"] == "FAILS"
    assert answers["every record the rehearsal comes after is of this checkout"] == "FAILS"
    assert answers["space/public/data/stats.json is what `make space-stats` writes now"] == "FAILS"
    assert answers["no step of the chain is still running here"] == "FAILS"
    assert found["verdict"] == pkg.NO_GO
    assert pkg.preflight(_REPO, rule=pkg.BASELINE, keep_log=None, skip_gates=True, chain=_chain())["verdict"] == pkg.NO_GO  # no log kept


_LOG = """\
FAILED tests/test_hf_publish.py::test_offline_gate_passes_on_the_committed_tree - AssertionError
FAILED tests/test_ci_runs_status.py::test_this_repositorys_handoff_says_what_is_true_of_its_record
ERROR tests/test_history_waiver_followup.py::test_the_committed_record - RuntimeError
========== 2 failed, 100 passed, 1 error in 12.34s ==========
make: *** [Makefile:77: test] Error 1
make: *** [Makefile:464: check-ci-runs-status] Error 2
make: *** [Makefile:300: check-hf-publish] Error 1
make: Target 'validate' not remade because of errors.
"""


def test_a_baseline_separates_what_the_commit_already_fails_from_what_the_removal_leaves() -> None:
    head = "a" * 40
    baseline = pkg.baseline_from_log(_LOG, head)
    assert baseline["targets_failed"] == ["check-ci-runs-status", "check-hf-publish", "test"]
    assert baseline["test_files_failed"] == ["tests/test_ci_runs_status.py", "tests/test_hf_publish.py", "tests/test_history_waiver_followup.py"]
    forbidden, tolerated = pkg.baseline_problems(baseline, head, tuple(chain.NARROW_TESTS))
    assert [f.split("`")[1] for f in forbidden] == ["check-ci-runs-status", "tests/test_ci_runs_status.py"]  # the tenth wave's fifth failure
    assert {t.split("`")[1] for t in tolerated} == {"check-hf-publish", "test", "tests/test_hf_publish.py", "tests/test_history_waiver_followup.py"}
    assert pkg.baseline_problems(baseline, "b" * 40, ())[0][0].startswith("the baseline is of")
    assert "no pytest summary" in pkg.baseline_problems(pkg.baseline_from_log("make: *** [Makefile:1: lint] Error 1\n", head), head, ())[0][0]


def test_read_run_names_the_outcome_and_refuses_what_is_not_a_full_rehearsal(tmp_path: Path) -> None:
    found = pkg.read_run(_REPO / pkg.FULL_RUN)
    assert found["outcome"] == "both rules refuse" and found["steps_before_validate_not_as_expected"] == []
    # The committed record, read by the two rules of this package (D149's typed equality and the
    # unmerged floor), neither of which is the rule it was taken under since D211. With all four
    # named files failing it was `not decidable` (no counterfactual); a record of D211's rule whose
    # conditional fourth file passed is refused by both, and says of itself that it holds. Asserted
    # as `not decidable` outright until the fourteenth integration's record made that untrue.
    on_file = pkg.read_run(_REPO / hwf.REPORT_JSON)
    rehearsal = hwf.load(_REPO)["removal_rehearsal"]
    step = pkg._validate_step(rehearsal)
    assert step is not None
    if not rehearsal["validate_ran"]:
        carried = hwf.carried_validation(rehearsal)
        assert carried is not None
        marker = on_file["validation_carried_forward"]
        assert marker["source_head_commit"] == carried["source_head_commit"] == on_file["rehearsed_commit"]
        assert marker["mechanics_record_head_commit"] == rehearsal["head_commit"]
        assert marker["not_a_full_rehearsal_of_the_mechanics_record_head"] is True
    if set(hwf.SNAPSHOT_TESTS) <= set(step["observed"]["test_files_failed"]):
        assert on_file["outcome"].startswith("not decidable")
    else:
        assert on_file["outcome"] == "both rules refuse"
        assert "baseline_test_files_failed" in step["observed"]  # only a record of D211's rule can hold with three
    narrowed = tmp_path / "narrowed.json"
    full = json.loads((_REPO / pkg.FULL_RUN).read_text())["removal_rehearsal"]
    narrowed.write_text(json.dumps({**full, "validate_narrowed_to": {"targets": []}}))
    with pytest.raises(pkg.PackageError, match="narrowed"):
        pkg.read_run(narrowed)


def test_the_plan_and_the_templates_name_what_the_run_lacked() -> None:
    steps = pkg.plan(_REPO)
    assert [s["step"] for s in steps] == list(range(1, len(steps) + 1))
    runs = [s["run"] for s in steps]
    gate, preflight, rehearsal = (next(i for i, r in enumerate(runs) if needle in r) for needle in (f"make {pkg.CAUSE_GATE}", "make waiver-rehearsal-preflight", "rehearse-removal --validate"))
    assert gate < preflight < rehearsal
    for option in pkg.options():
        text = pkg.template(option["option"])
        assert "**Frozen files.** None touched." in text and "**Reversal.**" in text and "<the owner's sentence" in text
    with pytest.raises(pkg.PackageError):
        pkg.template("adopt-something-else")
