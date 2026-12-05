"""Scratch evidence-handling rehearsal for red hosted run 47548913490 (wave 16).

The authoritative records are not written here. These tests hold the rehearsal to the production
run-record, red-ledger, chronology and close-order semantics, and hold the committed packet to a
fresh deterministic rehearsal.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import red_run_evidence_rehearsal as rehearsal  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _input() -> dict[str, Any]:
    return rehearsal.load_input(ROOT)


def test_the_committed_input_is_the_red_push_1_run_the_verifier_describes() -> None:
    found = _input()
    assert rehearsal.input_problems(found) == []
    assert found["run"]["id"] == 47548913490
    assert found["run"]["head_sha"] == rehearsal.EXPECTED_HEAD
    assert found["run"]["conclusion"] == "failure"
    assert found["run"]["run_attempt"] == 1
    groups = found["verifier_report"]["failure_groups"]
    assert groups["expected_pre_close_snapshot_availability"] == 4
    assert groups["real_generated_artifact_waiver_owner_package"] == 3
    assert groups["real_clean_environment_close_head_settlement"] == 1
    assert sum(groups[key] for key in ("expected_pre_close_snapshot_availability", "real_generated_artifact_waiver_owner_package", "real_clean_environment_close_head_settlement")) == groups["validate_total_failed"]


def test_the_run_record_carries_the_red_run_but_the_close_judgement_refuses_it() -> None:
    found = rehearsal.rehearse_run_record(_input())
    assert found["red_head_is_refused_for_close"]
    assert any("run 47548913490" in reason and "concluded `failure`" in reason for reason in found["close_refusal_reasons"])
    assert found["render_missing"] == []
    assert found["snapshot_is_memory_only"]


def test_the_ledger_appends_once_and_never_rewrites_a_red_attempt() -> None:
    found = rehearsal.rehearse_ledger(_input())
    assert found["first_update_added"] == [47548913490]
    assert found["second_update_added"] == []
    assert found["snapshot_errors_after_update"] == [] and found["snapshot_missing_after_update"] == []
    assert found["entry"]["attempt"] == 1 and found["entry"]["conclusion"] == "failure"
    assert found["hypothetical_later_green_attempt"]["red_attempt_kept"]
    assert found["hypothetical_later_green_attempt"]["other_attempts"][0]["attempt"] == 2
    assert found["hypothetical_later_green_attempt"]["other_attempts"][0]["conclusion"] == "success"
    assert found["contradictory_same_attempt_is_detected"]
    assert len(found["required_sentences_present"]) == 4 and found["page_carries_run"]


def test_the_scratch_chronology_keeps_the_real_red_head_visible_beside_labelled_green_futures() -> None:
    before = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    found = rehearsal.rehearse_branch_chronology(ROOT, _input())
    assert found["held_red_runs"] == [47548913490]
    assert found["green_runs_listed"] == [rehearsal.SYNTHETIC_CANDIDATE_RUN_ID, rehearsal.SYNTHETIC_CLOSED_RUN_ID]
    assert found["green_on_another_attempt"] == []
    assert found["runs_out_of_order"] == []
    assert "run 47548913490, attempt 1 `failure`" in found["chronology_text"]
    assert "GREEN RUN LISTED" in found["chronology_text"]
    assert found["scratch_repository_removed"]
    assert subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=True).stdout == before


def test_the_order_model_and_final_report_wording_controls_hold() -> None:
    order = rehearsal.rehearse_order_model()
    assert order["violations"] == []
    assert order["push_1_is_the_red_intermediate"]
    assert order["owed_after_the_order"] == ["push-3"]
    wording = rehearsal.rehearse_final_report_wording(_input())
    assert wording["sample_problems"] == []
    by_name = {example["name"]: example["problems"] for example in wording["refused_examples"]}
    assert by_name["all-expected"] and by_name["greenwashed"] and by_name["attempt-erased"]
    assert any("chain of green commits" in problem for problem in by_name["all-expected"])
    assert any("calls the red run a success" in problem for problem in by_name["greenwashed"])
    assert any("erases the red attempt" in problem for problem in by_name["attempt-erased"])


def test_the_committed_packet_is_a_fresh_deterministic_rehearsal() -> None:
    assert rehearsal.check(ROOT) == []


def test_the_report_linter_refuses_a_greenwashing_report_and_accepts_the_sample(tmp_path: Path) -> None:
    found = _input()
    sample = tmp_path / "sample.md"
    sample.write_text(rehearsal.sample_final_report_wording(found))
    good = subprocess.run(
        [sys.executable, "scripts/red_run_evidence_rehearsal.py", "--lint-report", str(sample)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert good.returncode == 0
    bad = tmp_path / "bad.md"
    bad.write_text("Run 47548913490 ended success, so the branch is a chain of green commits.")
    refused = subprocess.run(
        [sys.executable, "scripts/red_run_evidence_rehearsal.py", "--lint-report", str(bad)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused.returncode == 1
    assert "calls the red run a success" in refused.stdout
