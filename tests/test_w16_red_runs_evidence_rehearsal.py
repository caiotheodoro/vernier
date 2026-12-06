"""Scratch evidence-handling rehearsal for the wave-16 red pushed heads and rescue run.

The authoritative records are not written here. These tests hold the rehearsal to the production
run-record, red-ledger, chronology, close-order and close-report semantics, and hold the committed
packet to a fresh deterministic rehearsal.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import check_registered_boundaries as boundary_gate  # noqa: E402
import w16_red_runs_evidence_rehearsal as rehearsal  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _input() -> dict[str, Any]:
    return rehearsal.load_input(ROOT)


def test_the_committed_input_is_exactly_the_verifier_b1_red_set() -> None:
    found = _input()
    assert rehearsal.input_problems(found) == []
    assert [item["run"]["id"] for item in found["runs"]] == rehearsal.EXPECTED_IDS
    for item, expected in zip(found["runs"], rehearsal.EXPECTED_RUNS, strict=True):
        assert item["run"]["head_sha"] == expected["head_sha"]
        assert item["run"]["head_branch"] == expected["branch"]
        assert item["run"]["conclusion"] == "failure"
        assert item["run"]["run_attempt"] == 1
        assert item["run"]["previous_attempt_url"] is None
        assert item["run"]["pull_requests"] == []
    final = found["verifier_report"]["final_head_validate"]
    assert final["total_failed"] == 19
    assert sum(final["failure_groups"].values()) == 19


def test_the_run_record_carries_every_red_run_but_close_judgement_refuses_each_head() -> None:
    found = rehearsal.rehearse_run_record(_input())
    assert found["render_missing"] == []
    assert sorted(int(run_id) for run_id in found["close_refusals"]) == sorted(rehearsal.EXPECTED_IDS)
    for run_id, refusal in found["close_refusals"].items():
        assert refusal["red_head_is_refused_for_close"]
        assert any(f"run {run_id}" in reason and "concluded `failure`" in reason for reason in refusal["reasons"])
    rows = {row["run_id"]: row for row in found["memory_only_rows"]}
    assert rows[47559219413]["failed_steps"]["validate"] == ["freeze gate (manifest, and no frozen path or registered record changed since the base)"]
    for run_id in rehearsal.INTEGRATED_IDS:
        assert rows[run_id]["failed_steps"]["space"] == ["the built Space is the bytes the publish plan names"]
        assert rows[run_id]["failed_steps"]["validate"] == ["make validate (self-attributing validation log)"]
    assert found["snapshot_is_memory_only"]


def test_the_ledger_appends_all_four_once_and_never_rewrites_a_red_attempt() -> None:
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
    assert len(found["page_lines_carrying_the_runs"]) >= 4
    assert found["ledger_is_memory_only"]


def test_the_real_commits_are_visible_in_branch_chronologies_without_inventing_green_runs() -> None:
    before = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    found = rehearsal.rehearse_branch_chronologies(ROOT, _input())
    integrated = found[rehearsal.INTEGRATED_BRANCH]
    rescue = found[rehearsal.RESCUE_BRANCH]
    assert integrated["held_red_runs"] == rehearsal.INTEGRATED_IDS
    assert integrated["runs_out_of_order"] == []
    assert integrated["every_commit_in_this_history"]
    assert rescue["held_red_runs"] == [rehearsal.RESCUE_ID]
    assert rescue["every_commit_in_this_history"]
    assert integrated["green_runs_listed"] == [] and rescue["green_runs_listed"] == []
    assert "run 47569991540, attempt 1 `failure`" in integrated["chronology_text"]
    assert "run 47559219413, attempt 1 `failure`" in rescue["chronology_text"]
    assert "NO GREEN RUN" in integrated["chronology_text"]
    assert subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=True).stdout == before


def test_the_order_model_and_close_report_wording_controls_hold() -> None:
    order = rehearsal.rehearse_order_model()
    assert order["violations"] == []
    assert order["three_red_candidates_are_modelled"]
    assert order["owed_after_the_order"] == ["push-3"]
    assert order["rescue_branch_is_not_a_close_candidate"]
    wording = rehearsal.rehearse_close_report_wording(_input())
    assert wording["sample_problems"] == []
    by_name = {example["name"]: example["problems"] for example in wording["refused_examples"]}
    assert by_name["all-expected"] and by_name["greenwashed"] and by_name["attempt-erased"] and by_name["rescue-omitted"]
    assert any("chain of green commits" in problem for problem in by_name["all-expected"])
    assert any("calls red run 47569991540 a success" in problem for problem in by_name["greenwashed"])
    assert any("erases a red attempt" in problem for problem in by_name["attempt-erased"])
    assert any("run 47559219413 is absent" in problem for problem in by_name["rescue-omitted"])


def test_every_boolean_in_the_dated_packet_is_openly_admitted_and_multi_word() -> None:
    packet = json.loads((ROOT / rehearsal.OUT_JSON).read_text())
    keys: set[str] = set()

    def walk(value: Any, path: str = "") -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                walk(child, f"{path}.{key}" if path else str(key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, f"{path}[{index}]")
        elif isinstance(value, bool):
            keys.add(path.rsplit(".", 1)[-1])

    walk(packet)
    assert keys
    assert all("_" in key for key in keys)
    assert all(boundary_gate.dated_boolean_admitted(rehearsal.OUT_JSON, key) for key in keys)


def test_the_committed_packet_is_a_fresh_deterministic_rehearsal() -> None:
    assert rehearsal.check(ROOT) == []


def test_the_report_linter_refuses_greenwashing_and_accepts_the_sample(tmp_path: Path) -> None:
    found = _input()
    sample = tmp_path / "sample.md"
    sample.write_text(rehearsal.sample_close_report_wording(found))
    good = subprocess.run(
        [sys.executable, "scripts/w16_red_runs_evidence_rehearsal.py", "--lint-report", str(sample)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert good.returncode == 0
    bad = tmp_path / "bad.md"
    bad.write_text("Run 47569991540 ended success, so the branch is a chain of green commits.")
    refused = subprocess.run(
        [sys.executable, "scripts/w16_red_runs_evidence_rehearsal.py", "--lint-report", str(bad)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused.returncode == 1
    assert "calls red run 47569991540 a success" in refused.stdout
