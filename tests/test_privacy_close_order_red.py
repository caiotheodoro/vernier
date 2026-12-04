"""`scripts/privacy_close_order.py`: the close order of the absence record and the receipt against
hosted runs that end red (`docs/PRIVACY-COMPARE.md`, "The close order at a red head";
`docs/PRIVACY-CLOSE-ORDER.md`).

Every repository made here is a scratch one under a temporary directory. The repository's own
`docs/private/` is never read. A scratch machine that attests holds synthetic words drawn at run
time. How a run ended is an event of the model: nothing here has a hosted run, and no test claims
a comparison with the real private text ran.
"""

from __future__ import annotations

import json
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import privacy_close_order as pco  # noqa: E402
import privacy_receipt as pr  # noqa: E402

# The thirteenth integrated head (red; its verifier's B2 and N2), and the twelfth's closed head.
THIRTEENTH_HEAD = "0cff5563cca694067f1d862a04274ed3f213bc92"
TWELFTH_CLOSED_HEAD = "617f0d53954f47e08e66c3b22538c54e5fc51231"


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    return pco.build_report()


def _heads(report: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return [(row["name"], step) for row in report["executions"] for step in row["steps"] if "position" in step]


# --- the model alone: no repository --------------------------------------------------------------


def test_the_shape_of_the_commits_after_a_statement_is_its_position() -> None:
    s, r, c = pco.STAMP, pco.RUN_RECORD, pco.CONTENT
    assert pco.shape([]) == pco.STATEMENT_TAKEN
    assert pco.shape([s]) == pco.CANDIDATE
    assert pco.shape([s, r]) == pco.CLOSING
    assert pco.shape([s, r, s]) == pco.CLOSED_SHAPE
    assert pco.shape([s, r, s, r]) == pco.CLOSING  # a close made again for a retaken run
    assert pco.shape([s, r, s, r, s]) == pco.CLOSED_SHAPE
    for misordered in ([r], [r, s], [s, s], [s, r, r], [s, r, s, s]):
        assert pco.shape(misordered) == pco.OUT_OF_ORDER, misordered
    for behind in ([c], [s, c], [s, r, s, c], [pco.MERGE], [s, pco.RECORD], [s, pco.ATTEST]):
        assert pco.shape(behind) == pco.BEHIND, behind


def test_every_execution_is_declared_once_and_the_model_refuses_exactly_the_orders_declared_refused() -> None:
    names = [execution.name for execution in pco.EXECUTIONS]
    assert len(set(names)) == len(names)
    for execution in pco.EXECUTIONS:
        result = pco.walk(list(execution.events))
        assert bool(result.refusals) == bool(execution.refused), execution.name
        assert result.end == execution.ends, execution.name
        assert ("closed" if pco.closed(result) else "not-closed") == execution.ends_closed, execution.name
        if execution.refused:
            assert any(execution.refused in line for line in result.refusals), execution.name
            assert execution.close_at_end in (pco.PASSED, pco.REFUSED)
            # an order CLOSE=1 passes is declared with what holds it instead, and only such an order
            assert bool(execution.held_by) == (execution.close_at_end == pco.PASSED), execution.name
        else:
            assert not execution.close_at_end and not execution.held_by, execution.name
    # A refused order is never closed to the model, whatever its last head looks like.
    assert not any(pco.closed(pco.walk(list(e.events))) for e in pco.EXECUTIONS if e.refused)
    assert {e.ends for e in pco.EXECUTIONS if e.refused} >= {pco.CLOSED_SHAPE}


def test_a_red_run_never_leads_to_a_closed_head_without_a_new_statement() -> None:
    """Every order over a small alphabet that ends closed to the model: after the run that
    ended red there is a new statement, and a run that ended green after it. A fix is not
    required by the model: a record retaken on the same tree and pushed again is a new
    candidate with a run of its own."""
    import itertools

    alphabet = (pco.CONTENT, pco.RECORD, pco.STAMP, pco.RUN_RECORD, pco.PUSH, pco.RUN_RED, pco.RUN_GREEN)
    closed = 0
    for length in range(1, 9):
        for tail in itertools.product(alphabet, repeat=length):
            events = [pco.CONTENT, pco.RECORD, pco.STAMP, pco.PUSH, pco.RUN_RED, *tail]
            result = pco.walk(events)
            if not pco.closed(result):
                continue
            closed += 1
            assert pco.RECORD in tail, events
            assert pco.RUN_GREEN in tail[tail.index(pco.RECORD) :], events
    assert closed > 0  # the search reaches a closed head: content, record, stamp, push, run-green, run-record, stamp, push


def test_the_model_closes_only_on_a_pushed_green_candidate() -> None:
    green = [pco.CONTENT, pco.RECORD, pco.STAMP, pco.PUSH, pco.RUN_GREEN, pco.RUN_RECORD, pco.STAMP, pco.PUSH]
    assert pco.closed(pco.walk(green))
    assert not pco.closed(pco.walk(green[:-1]))  # the closed head is not pushed
    for at, swap in ((4, pco.RUN_RED), (4, None), (3, None)):
        events = [e for i, e in enumerate(green) if not (i == at and swap is None)]
        if swap is not None:
            events[at] = swap
        result = pco.walk(events)
        assert result.refusals and not pco.closed(result), events


# --- the rehearsals ------------------------------------------------------------------------------


def test_the_committed_report_is_what_this_tree_generates(report: dict[str, Any]) -> None:
    assert (_ROOT / pco.REPORT_JSON).read_text() == pco.render_json(report)
    assert (_ROOT / pco.REPORT_MD).read_text() == pco.render_md(report)


def test_every_rehearsal_holds_and_the_rule_answers_as_the_model_at_every_commit(report: dict[str, Any]) -> None:
    assert [row["name"] for row in report["executions"]] == [e.name for e in pco.EXECUTIONS]
    for row in report["executions"]:
        assert pco.unmet(row) == [] and row["matches_the_model"] == "yes", row["name"]
        assert all("model_said" not in step for step in row["steps"]), row["name"]
    counts = report["counts"]
    assert counts["answers_that_differ_from_the_model"] == 0 and counts["rehearsals_that_do_not_hold"] == 0
    assert counts["commits_asked"] == len(_heads(report)) > 0


def test_the_table_of_positions_is_what_the_rule_did_wherever_no_receipt_was_current(report: dict[str, Any]) -> None:
    seen = set()
    for name, step in _heads(report):
        if step["state"] == "CURRENT":
            assert (step["require"], step["fresh"], step["close"]) == (pco.PASSED, pco.PASSED, pco.PASSED), name
            continue
        assert step["require"] == pco.REFUSED, name
        assert {"fresh": step["fresh"], "close": step["close"]} == pco.EXPECTED[step["position"]], (name, step)
        seen.add(step["position"])
    assert seen == set(pco.POSITIONS)  # every position of the table was reached by some rehearsal


def test_fresh_holds_at_no_red_head_and_close_passes_at_a_red_candidate(report: dict[str, Any]) -> None:
    """The finding the report publishes: `CLOSE=1` reads git, and a candidate whose run ended
    red is the same commits as one whose run ended green."""
    red = [(name, step) for name, step in _heads(report) if step["run_of_head"] == pco.RED]
    assert red and all(step["fresh"] == pco.REFUSED for _, step in red)
    assert {step["position"] for _, step in red if step["close"] == pco.PASSED} == {pco.CANDIDATE}
    assert {step["position"] for _, step in red if step["close"] == pco.REFUSED} == {pco.NO_STATEMENT, pco.BEHIND}
    # The thirteenth head's shape: behind, on the record of the close before, both requirements refuse.
    row = next(r for r in report["executions"] if r["name"] == "red-head-on-the-record-of-the-close-before")
    last = [step for step in row["steps"] if "position" in step][-1]
    assert (last["position"], last["fresh"], last["close"], last["run_of_head"]) == (pco.BEHIND, pco.REFUSED, pco.REFUSED, pco.RED)
    assert row["ends_closed"] == "not-closed"


def test_the_two_statements_are_not_treated_alike_on_one_head(report: dict[str, Any]) -> None:
    by_name = {row["name"]: [s for s in row["steps"] if "position" in s] for row in report["executions"]}
    record_then_receipt = by_name["record-then-receipt-on-the-same-head"]
    receipt_then_record = by_name["receipt-then-record-on-the-same-head"]
    # a receipt on top of a record governs; a record on top of a receipt puts the receipt STALE
    assert [s["state"] for s in record_then_receipt[1:3]] == ["ABSENCE-RECORDED", "CURRENT"]
    assert [s["state"] for s in receipt_then_record[1:3]] == ["CURRENT", "STALE"]
    assert receipt_then_record[2]["require"] == pco.REFUSED and receipt_then_record[2]["fresh"] == pco.PASSED


def test_the_report_holds_no_boolean_no_commit_id_and_no_date(report: dict[str, Any]) -> None:
    """Rule 19 of the registered-boundary gate admits a boolean in a record under docs/ only by a
    list this lane does not move; and a report with an id or a date would not regenerate."""
    import re

    def walk(node: object) -> None:
        assert not isinstance(node, bool)
        if isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(report)
    text = pco.render_json(report) + pco.render_md(report)
    assert not re.search(r"\b[0-9a-f]{12,40}\b", text) and not re.search(r"\b20\d\d-\d\d-\d\d", text)


def test_a_model_with_a_wrong_residue_rule_is_caught_by_a_rehearsal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    execution = next(e for e in pco.EXECUTIONS if e.name == "refused-fix-with-no-new-statement")
    monkeypatch.setattr(pco, "RESIDUE_KINDS", (pco.STAMP, pco.RUN_RECORD, pco.CONTENT))
    row = pco.rehearse(execution, tmp_path)
    assert row["answers_that_differ_from_the_model"] > 0 and pco.unmet(row)


# --- a head of a history -------------------------------------------------------------------------


def _has(commit: str) -> bool:
    return subprocess.run(["git", "-C", str(_ROOT), "cat-file", "-e", f"{commit}^{{commit}}"], capture_output=True, check=False).returncode == 0


def test_the_thirteenth_integrated_head_is_behind_on_the_record_of_the_twelfth_close() -> None:
    if not (_has(THIRTEENTH_HEAD) and _has(TWELFTH_CLOSED_HEAD)):
        pytest.skip("this clone lacks the thirteenth integrated head or the twelfth's closed head")
    closed = pco.position_at(_ROOT, TWELFTH_CLOSED_HEAD)
    assert closed["position"] == pco.CLOSED_SHAPE and closed["statement"] == "absence record"
    assert [pco.position_at(_ROOT, f"{TWELFTH_CLOSED_HEAD}~{n}")["position"] for n in (1, 2, 3)] == [pco.CLOSING, pco.CANDIDATE, pco.STATEMENT_TAKEN]
    red = pco.position_at(_ROOT, THIRTEENTH_HEAD)
    assert red["position"] == pco.BEHIND and red["statement_commit"] == closed["statement_commit"]
    assert pco.MERGE in red["commits_since"] and pco.RECORD not in red["commits_since"]
    assert pco.previous_close_under(red) == "yes" and pco.previous_close_under(closed) == "no"
    assert pco.EXPECTED[red["position"]] == {"fresh": pco.REFUSED, "close": pco.REFUSED}


def test_standing_follows_a_scratch_head_through_the_order_and_prints_nothing_private(tmp_path: Path) -> None:
    machines = pco.Machines(tmp_path / "scratch", attests=False)
    root = machines.clone
    seen = []
    for kind in (pco.CONTENT, pco.RECORD, pco.STAMP):
        machines.commit(kind)
        seen.append(pco.position_at(root)["position"])
    assert seen == [pco.NO_STATEMENT, pco.STATEMENT_TAKEN, pco.CANDIDATE]
    status, lines = pco.standing(root, verify=True, require_closed=True)
    assert status == 1 and any("--require-closed" in line and pco.CANDIDATE in line for line in lines)
    assert any("`CLOSE=1` passes here whether the run ended green, ended red or has not ended" in line for line in lines)
    for kind in (pco.RUN_RECORD, pco.STAMP):
        machines.commit(kind)
    status, lines = pco.standing(root, verify=True, require_closed=True)
    assert status == 0 and not any("NOT THE ORDER'S" in line for line in lines), lines
    assert any("check-ci-record-close" in line for line in lines)
    # A machine that holds something at docs/private: both requirements are expected to refuse and do,
    # and nothing in the directory is read or printed.
    token = secrets.token_hex(16)
    (root / pr.PRIVATE_DIR).mkdir()
    (root / pr.PRIVATE_DIR / "note.md").write_text(f"a scratch sentence holding {token}\n")
    status, lines = pco.standing(root, verify=True)
    assert status == 0 and token not in "\n".join(lines)
    assert any("`FRESH=1` refused, `CLOSE=1` refused" in line for line in lines)
    # A fix after the close: behind, and the refusals are the order's.
    (root / pr.PRIVATE_DIR / "note.md").unlink()
    (root / pr.PRIVATE_DIR).rmdir()
    machines.commit(pco.CONTENT)
    status, lines = pco.standing(root, verify=True)
    assert status == 0 and pco.position_at(root)["position"] == pco.BEHIND
    assert any("this head has taken none of its own" in line for line in lines)


def test_the_script_opens_nothing_under_the_repositorys_private_directory() -> None:
    source = (_ROOT / "scripts" / "privacy_close_order.py").read_text()
    # the only uses of the path: the rule's own presence test, a message, and the scratch operator's directory
    uses = [line.strip() for line in source.splitlines() if "PRIVATE_DIR" in line]
    assert all("_private_reasons" in line or line.startswith(("lines.append(", "private = self.operator /")) or "expected here" in line for line in uses), uses
    assert "docs/private" not in json.dumps([line for line in source.splitlines() if "open(" in line or "read_text" in line or "read_bytes" in line])
