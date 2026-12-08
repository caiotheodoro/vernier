"""Focused controls for the executable close-integration checklist.

The checklist is only worth anything if its invariants are mutation-tested: an order that moves
the red ledger after the privacy absence record, or a gate that treats `completed` alone as
green, must be caught by the checklist's own pure functions rather than by a person reading a
generated page. Nothing here executes a close phase, writes a ledger, or touches the network.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import close_chain as cc  # noqa: E402
import close_endgame as ce  # noqa: E402
import close_integration_checklist as cic  # noqa: E402


def test_the_committed_artifacts_are_byte_identical_to_a_fresh_render() -> None:
    assert (_ROOT / cic.OUT_JSON).read_text() == cic.render_json(_ROOT)
    assert (_ROOT / cic.OUT_MD).read_text() == cic.render_md(_ROOT)


def test_the_composed_wide_order_has_no_ordering_findings() -> None:
    assert cic.ordering_findings(cic.wide_order()) == []


def test_the_committed_close_order_has_no_violations() -> None:
    assert cc.violations(cc.ORDER) == []


def test_the_lane_order_holds_post_delete_then_runbook_package_pushes_snapshots_dossier_run_red_privacy_stamp_close() -> None:
    keys = cic.wide_order()

    def at(key: str) -> int:
        return keys.index(key)

    assert at("post-delete-rehearsal") < at("runbook-rehearsal") < at("waiver-owner-package")
    assert at("waiver-owner-package") < at("held-run-history-rehearsal") < at("close-verifier-adversarial-audit") < at("push-1") < at("snapshots")
    assert at("snapshots") < at("hf-plan-continuity") < at("owner-decision-dossier") < at("ci-runs-record")
    assert at("held-run-history-rehearsal") < at("owner-decision-dossier")
    assert at("ci-runs-record") < at("ci-red-ledger") < at("close-verifier-adversarial-audit-after-ledger") < at("close-runs-settled") < at("close-integration-checklist") < at("privacy-absence")
    assert at("privacy-absence") < at("paper-stamp") < at(cic.PUSH2_FRESHNESS_GATE) < at("push-2")
    assert at("push-2") < at(cic.CANDIDATE_GREEN_GATE) < at("ci-record-close") < at("ci-record-close-stamp") < at(cic.PUSH3_FRESHNESS_GATE) < at("push-3") < at("closed")


@pytest.mark.parametrize(
    "earlier,later",
    [(earlier, later) for earlier, later, _ in cic.ORDERING_INVARIANTS],
)
def test_inverting_each_invariant_is_a_finding(earlier: str, later: str) -> None:
    keys = list(cic.wide_order())
    keys.remove(earlier)
    keys.insert(keys.index(later) + 1, earlier)
    findings = cic.ordering_findings(keys)
    assert findings, f"moving `{earlier}` after `{later}` produced no finding"
    assert any(f"`{earlier}` is not before `{later}`" in finding for finding in findings)


@pytest.mark.parametrize("dropped", ["ci-red-ledger", "close-integration-checklist", "close-verifier-adversarial-audit"])
def test_dropping_a_phase_is_a_finding_not_silent_passage(dropped: str) -> None:
    keys = [key for key in cic.wide_order() if key != dropped]
    findings = cic.ordering_findings(keys)
    assert any(f"`{dropped}` is not in the order at all" in finding for finding in findings)


def test_the_green_gate_admits_exactly_completed_success_and_nothing_else() -> None:
    rows = cic.green_gate_table()
    admitted = [(row["status"], row["conclusion"]) for row in rows if row["admits_close"]]
    assert admitted == [("completed", "success")]
    # the table is exhaustive over the declared inputs
    assert len(rows) == len(cic.GATE_STATUSES) * len(cic.GATE_CONCLUSIONS)
    assert cic.green_gate_findings(rows) == []


def test_completed_alone_is_never_green() -> None:
    for conclusion in (None, "failure", "cancelled", "timed_out", "action_required", "neutral", "skipped"):
        assert ce.green_gate_reason("completed", conclusion) is not None
    for status in ("in_progress", "queued", "waiting", "pending", "requested"):
        assert ce.green_gate_reason(status, "success") is not None


def test_a_gate_table_admitting_completed_alone_fails_its_findings() -> None:
    rows = cic.green_gate_table()
    for row in rows:
        if row["status"] == "completed" and row["conclusion"] is None:
            row["admits_close"] = True
    assert cic.green_gate_findings(rows)


def test_every_step_of_the_wide_order_is_a_checklist_row_in_order() -> None:
    rows = cic.steps()
    assert [row["key"] for row in rows] == list(cic.wide_order())
    assert [row["step"] for row in rows] == list(range(1, len(rows) + 1))
    for row in rows:
        assert row["command"] and row["proceed_only_when"]


def test_the_push_rows_name_the_executable_freshness_gates() -> None:
    rows = {row["key"]: row for row in cic.steps()}
    assert "make close-push-check PUSH=push-2" in rows["push-2"]["proceed_only_when"]
    assert "owner dossier and availability snapshot" in rows["push-2"]["proceed_only_when"]
    assert "make close-push-check PUSH=push-3" in rows["push-3"]["proceed_only_when"]


def test_the_red_ledger_row_is_network_read_and_names_the_strict_tail_in_order() -> None:
    row = {row["key"]: row for row in cic.steps()}["ci-red-ledger"]
    assert row["kind"] == "network-read"
    assert row["command"] == "make ci-red-history-observe && make ci-red-history && make check-ci-red-history STRICT=1"


def test_the_owed_red_enumeration_matches_the_committed_evidence() -> None:
    owed = cic.owed_red_evidence(_ROOT)
    rehearsal = json.loads((_ROOT / cic.W16_REHEARSAL).read_text())
    expected = sorted(
        run_id
        for chronology in rehearsal["branch_chronology_rehearsals"].values()
        for run_id in chronology["held_red_runs"]
    )
    assert sorted(row["run_id"] for row in owed["rehearsed_red_runs"]) == expected
    ledger = json.loads((_ROOT / cic.CI_RED).read_text())
    ledgered = {entry["run_id"] for entry in ledger["red_runs"]}
    for row in owed["rehearsed_red_runs"]:
        assert row["ledgered"] == (row["run_id"] in ledgered)
        assert row["owed_to_the_real_close"] == (row["run_id"] not in ledgered)


def test_the_checklist_invents_no_green_run_and_ledgers_nothing() -> None:
    owed = cic.owed_red_evidence(_ROOT)
    for row in owed["rehearsed_red_runs"]:
        assert row["conclusion"] != "success"
    for row in owed["recorded_red_runs_unledgered"]:
        assert row["conclusion"] != "success"


def test_check_exits_zero_on_the_committed_tree() -> None:
    assert cic.check(_ROOT) == 0


def _with_run_record_mutation(mutate: Callable[[dict[str, Any]], None]) -> str:
    """Render the checklist with `docs/CI-RUNS.json` mutated in memory, restoring the bytes."""
    path = _ROOT / cic.CI_RUNS
    original = path.read_bytes()
    try:
        record = json.loads(original)
        mutate(record)
        path.write_text(json.dumps(record))
        return cic.render_json(_ROOT)
    finally:
        path.write_bytes(original)


def _appended_run(record: dict[str, Any], conclusion: str) -> None:
    branch = sorted(record["branches"])[0]
    runs = record["branches"][branch].get("runs") or []
    added = dict(runs[0])
    added["id"] = max(run["id"] for payload in record["branches"].values() for run in (payload.get("runs") or [])) + 1
    added["status"] = "completed"
    added["conclusion"] = conclusion
    runs.append(added)


def test_the_close_own_green_retake_cannot_stale_the_checklist_fixed_point() -> None:
    """The fixed point the close order relies on: the checklist is regenerated once, after the
    settled ledger, and the close's own green-gated run-record retake — a renewed observation
    timestamp and the candidate's success row — leaves a fresh render byte-identical. Without
    this property the walk could never produce a head whose committed checklist is current."""
    base = cic.render_json(_ROOT)

    def green_retake(record: dict[str, Any]) -> None:
        record["observed_at"] = "2100-01-01T00:00:00Z"
        _appended_run(record, "success")

    assert _with_run_record_mutation(green_retake) == base


def test_a_red_addition_does_stale_the_checklist_so_the_fixed_point_test_is_not_vacuous() -> None:
    base = cic.render_json(_ROOT)
    assert _with_run_record_mutation(lambda record: _appended_run(record, "failure")) != base


def test_the_checklist_is_a_close_record_retaken_between_the_settled_ledger_and_the_absence_record() -> None:
    """The wave-18 verifier's close-order finding: the ledger retake left the checklist stale
    and no close-chain phase retook it. The phase and record are wired, not prose."""
    keys = [phase.key for phase in cc.ORDER]
    at = keys.index("close-integration-checklist")
    assert keys[at - 1] == "close-runs-settled" and keys[at + 1] == "privacy-absence"
    phase = next(phase for phase in cc.ORDER if phase.key == "close-integration-checklist")
    assert phase.retakes == ("close-integration-checklist",) and phase.requires == ("ci-red-ledger",)
    assert tuple(phase.writes) == tuple(cc.CHECKLIST) == (cic.OUT_JSON, cic.OUT_MD)
    record = cc.BY_RECORD["close-integration-checklist"]
    assert record.files == tuple(cc.CHECKLIST)
    assert cic.CI_RUNS in record.reads and cic.CI_RED in record.reads and cic.W16_REHEARSAL in record.reads
    # the close's green-gated retake is tolerated; anything else that moves the ledger or the
    # record stales the checklist and is caught by `close_chain.violations`
    assert cc.RUN_RECORD_AT_CLOSE[0] in record.tolerates
    assert cc.violations(cc.ORDER) == []
