"""Scratch five-run red-evidence rehearsal for the wave-17 enlargement of verifier B1.

The authoritative run record and red ledger are not written here. These tests hold the rehearsal
to the production run-record, red-ledger, chronology, close-endgame and close-report semantics,
and hold the committed packet to a fresh deterministic rehearsal.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import close_endgame  # noqa: E402
import w17_red_run_ledgering_rehearsal as rehearsal  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PYTHON = sys.executable


def _input() -> dict[str, Any]:
    return rehearsal.load_input(ROOT)


def test_the_committed_inputs_are_exactly_the_enlarged_five_run_red_set() -> None:
    found = _input()
    assert rehearsal.input_problems(found) == []
    assert [item["run"]["id"] for item in found["runs"]] == rehearsal.EXPECTED_IDS
    wave17 = found["runs"][-1]
    assert wave17["run"]["head_sha"] == rehearsal.W17_RUN["head_sha"]
    assert wave17["run"]["head_branch"] == rehearsal.W17_BRANCH
    assert wave17["run"]["conclusion"] == "failure"
    assert wave17["run"]["run_attempt"] == 1
    assert wave17["run"]["previous_attempt_url"] is None
    assert wave17["run"]["pull_requests"] == []
    assert found["w16_input"]["sha256"] == rehearsal.EXPECTED_W16_INPUT_SHA256
    evidence = found["verifier_report"]["wave17_run_evidence"]
    assert evidence["focused_batch"] == {"failed": 2, "passed": 207}
    assert evidence["validate_never_reached_the_test_suite"] is True


def test_the_run_record_carries_all_five_red_runs_but_close_judgement_refuses_each_head() -> None:
    found = rehearsal.rehearse_run_record(_input())
    assert found["render_missing"] == []
    assert sorted(int(run_id) for run_id in found["close_refusals"]) == sorted(rehearsal.EXPECTED_IDS)
    for run_id, refusal in found["close_refusals"].items():
        assert refusal["red_head_is_refused_for_close"]
        assert any(f"run {run_id}" in reason and "concluded `failure`" in reason for reason in refusal["reasons"])
    rows = {row["run_id"]: row for row in found["memory_only_rows"]}
    wave17 = rows[rehearsal.W17_ID]
    assert wave17["failed_steps"]["space"] == ["release hygiene on the built Space"]
    assert wave17["failed_steps"]["validate"] == ["make validate (self-attributing validation log)"]
    assert rows[rehearsal.RESCUE_ID]["failed_steps"]["validate"] == ["freeze gate (manifest, and no frozen path or registered record changed since the base)"]
    assert found["snapshot_is_memory_only"]


def test_the_ledger_appends_all_five_once_and_never_rewrites_a_red_attempt() -> None:
    found = rehearsal.rehearse_ledger(_input())
    assert sorted(found["first_update_added"]) == sorted(rehearsal.EXPECTED_IDS)
    assert found["second_update_added"] == []
    assert found["snapshot_errors_after_update"] == [] and found["snapshot_missing_after_update"] == []
    assert sorted(int(run_id) for run_id in found["exact_memory_only_entries"]) == sorted(rehearsal.EXPECTED_IDS)
    for run_id in rehearsal.EXPECTED_IDS:
        entry = found["exact_memory_only_entries"][str(run_id)]
        assert entry["attempt"] == 1 and entry["conclusion"] == "failure"
        others = found["hypothetical_later_green_attempts"]["other_attempts"][str(run_id)]
        assert others[0]["attempt"] == 2 and others[0]["conclusion"] == "success"
    assert found["hypothetical_later_green_attempts"]["red_attempts_kept"]
    assert found["contradictory_same_attempt_is_detected"]
    assert len(found["required_sentences_present"]) == 4
    assert len(found["page_lines_carrying_the_runs"]) >= 5
    assert found["ledger_is_memory_only"]


def test_the_real_commits_are_visible_in_branch_chronologies_without_inventing_green_runs() -> None:
    ledger_paths = [ROOT / "docs/CI-RUNS.json", ROOT / "docs/CI-RUNS.md", ROOT / "docs/CI-RED-HISTORY.json", ROOT / "docs/CI-RED-HISTORY.md"]
    before = [path.read_bytes() if path.exists() else None for path in ledger_paths]
    found = rehearsal.rehearse_branch_chronologies(ROOT, _input())
    integrated = found[rehearsal.INTEGRATED_BRANCH]
    rescue = found[rehearsal.RESCUE_BRANCH]
    wave17 = found[rehearsal.W17_BRANCH]
    assert integrated["held_red_runs"] == rehearsal.INTEGRATED_IDS
    assert integrated["runs_out_of_order"] == []
    assert integrated["every_commit_in_this_history"]
    assert rescue["held_red_runs"] == [rehearsal.RESCUE_ID]
    assert rescue["every_commit_in_this_history"]
    assert wave17["held_red_runs"] == [rehearsal.W17_ID]
    assert wave17["every_commit_in_this_history"]
    assert all(not chronology["green_runs_listed"] for chronology in found.values())
    assert "run 47604959066, attempt 1 `failure`" in wave17["chronology_text"]
    assert "NO GREEN RUN" in wave17["chronology_text"]
    assert [path.read_bytes() if path.exists() else None for path in ledger_paths] == before


def test_the_real_close_order_uses_the_postledger_audit_before_the_order_gate_and_the_checklist_before_privacy() -> None:
    order = rehearsal.rehearse_order_model()
    tail = order["real_close_tail_after_forward_repair"]
    assert tail == list(close_endgame.NARROW_TAIL)
    assert "close-verifier-adversarial-audit" not in tail
    assert "close-verifier-adversarial-audit-after-ledger" in tail
    assert order["close_endgame_order_control_failures"] == []
    assert order["run_record_is_before_red_ledger"]
    assert order["red_ledger_is_before_postledger_audit"]
    assert order["postledger_audit_is_before_run_order_gate"]
    assert order["run_order_gate_is_before_checklist"]
    assert order["red_ledger_is_before_checklist"]
    assert order["checklist_is_before_privacy_absence"]
    assert order["red_ledger_is_before_run_order_gate"]
    assert order["red_ledger_is_before_privacy_absence"]
    assert order["prepush_audit_is_before_initial_push"]
    assert order["prepush_audit_is_distinct_from_postledger_retake"]
    assert order["candidate_close_is_behind_completed_success_gate"]
    assert order["completed_failure_is_not_green"]
    assert tail.index("ci-runs-record") < tail.index("ci-red-ledger") < tail.index("close-verifier-adversarial-audit-after-ledger") < tail.index("close-runs-settled") < tail.index("close-integration-checklist") < tail.index("privacy-absence")
    wide = order["wide_restart_order_after_validate_held_repair"]
    assert wide[0] == "content"
    assert wide.index("close-verifier-adversarial-audit") < wide.index("push-1")
    assert wide.index("close-verifier-adversarial-audit") < wide.index("close-verifier-adversarial-audit-after-ledger")
    assert wide.index("wait-finished-and-classified(push-1)") < wide.index("ci-runs-record")
    assert wide.index("ci-runs-record") < wide.index("ci-red-ledger") < wide.index("close-verifier-adversarial-audit-after-ledger") < wide.index("close-runs-settled") < wide.index("close-integration-checklist") < wide.index("privacy-absence")
    assert order["red_ledger_order_in_wide_restart"]
    assert order["lane_does_not_classify_repair_as_narrow_or_wide"]
    assert order["owed_historical_rows_are_evidence_not_candidate_count"]


def test_the_close_report_wording_controls_carry_wave17_and_refuse_omissions() -> None:
    wording = rehearsal.rehearse_close_report_wording(_input())
    assert wording["sample_problems"] == []
    assert "run 47604959066" in wording["sample_wording"]
    assert "never reaches the test suite" in wording["sample_wording"]
    assert "ci-runs-record" in wording["sample_wording"] and "ci-red-ledger" in wording["sample_wording"]
    assert "`close-verifier-adversarial-audit` current before `push-1`" in wording["sample_wording"]
    assert "close-verifier-adversarial-audit-after-ledger" in wording["sample_wording"]
    assert "Whether the repair is a narrow fix or a wide restart" in wording["sample_wording"]
    by_name = {example["name"]: example["problems"] for example in wording["refused_examples"]}
    assert by_name["all-expected"] and by_name["greenwashed"] and by_name["attempt-erased"]
    assert any("run 47559219413 is absent" in problem for problem in by_name["rescue-omitted"])
    assert any("run 47604959066 is absent" in problem for problem in by_name["wave17-omitted"])
    assert "the post-ledger adversarial-audit retake is absent" in by_name["postledger-audit-omitted"]
    assert by_name["suite-overstated"]


def test_the_committed_packet_is_a_fresh_deterministic_rehearsal() -> None:
    assert rehearsal.check(ROOT) == []


def test_the_report_linter_refuses_greenwashing_and_accepts_the_sample(tmp_path: Path) -> None:
    found = _input()
    sample = tmp_path / "sample.md"
    sample.write_text(rehearsal.sample_close_report_wording(found))
    good = subprocess.run(
        [PYTHON, "scripts/w17_red_run_ledgering_rehearsal.py", "--lint-report", str(sample)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert good.returncode == 0
    bad = tmp_path / "bad.md"
    bad.write_text("Run 47604959066 ended success, so the branch is a chain of green commits.")
    refused = subprocess.run(
        [PYTHON, "scripts/w17_red_run_ledgering_rehearsal.py", "--lint-report", str(bad)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused.returncode == 1
    assert "calls red run 47604959066 a success" in refused.stdout
