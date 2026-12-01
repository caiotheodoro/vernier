"""The committed rehearsal record (`docs/R2-REHEARSAL.{json,md}`, `scripts/r2_rehearsal.py`).

The full rehearsal is `make check-r2-rehearsal`, part of `make validate`; it takes a scratch
checkout and a few dozen processes, so it is not repeated here. These tests hold the committed
record to what it claims and the driver to its refusals. Nothing here writes a label.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import r2_audit as audit_mod  # noqa: E402
import r2_rehearsal as mod  # noqa: E402

_RECORD = json.loads((_REPO / mod.RECORD_JSON).read_text())
_OPEN = {
    "first_rater_extension_meets_the_freeze",
    "second_stage_same_rater",
    "consensus_pass_mechanics",
}
_STEPS = {step["id"]: step for step in _RECORD["steps"]}


def test_reading_copy_is_the_rendering_of_the_record() -> None:
    assert (_REPO / mod.RECORD_MD).read_text() == mod.render_md(_RECORD)
    assert (_REPO / mod.RECORD_JSON).read_text() == mod.render_json(_RECORD)


def test_record_describes_the_tooling_bytes_in_this_tree() -> None:
    assert _RECORD["tooling_sha256"] == {name: mod._sha256(_REPO / name) for name in mod.TOOLING}


def test_record_holds_no_answer_no_frame_id_and_no_placeholder_record() -> None:
    text = (_REPO / mod.RECORD_JSON).read_text() + (_REPO / mod.RECORD_MD).read_text()
    assert not mod._answer_keys(_RECORD)
    assert not mod._UUID.search(text)
    assert mod.PLACEHOLDER_NOTE not in text


def test_no_step_differs_and_the_open_conflicts_stay_reported() -> None:
    summary = _RECORD["summary"]
    assert summary["differs"] == []
    assert set(summary["open_conflict"]) == _OPEN
    assert summary["as_documented"] + len(_OPEN) == summary["steps"] == len(_RECORD["steps"])
    runbook = (_REPO / "docs" / "R2-RUNBOOK.md").read_text()
    for step in _RECORD["steps"]:
        assert step["expectations"]
        if step["status"] == "open_conflict":
            assert f"**{step['conflict'][:2]}." in runbook


def test_blinding_was_measured_and_held() -> None:
    place = _RECORD["placeholder"]
    assert place["sessions_run"] > place["sessions_in_which_the_driver_typed"] > 0
    assert place["images_fetched_or_decoded"] == 0
    assert place["sessions_touching_a_path_outside_their_manifest_and_own_store"] == 0
    assert place["sessions_importing_a_judges_module"] == 0
    for path in place["paths_touched_inside_the_checkout"]:
        assert path.startswith(("data/labels/<rater>/", "data/membership/V2-"))


def test_the_repository_holds_no_rehearsal_store_and_no_placeholder_record() -> None:
    assert _RECORD["repository_label_store"] == {
        "byte_identical_before_and_after": True,
        "rater_directories": sorted(p.name for p in (_REPO / "data" / "labels").iterdir() if p.is_dir()),
        "scratch_directory_removed": True,
    }
    assert not any(p.name.startswith("rehearsal") for p in (_REPO / "data" / "labels").iterdir())
    for path in (_REPO / "data").rglob("*.json"):
        if path.stat().st_size < 5_000_000:
            assert mod.PLACEHOLDER_NOTE not in path.read_text(errors="ignore"), path
    assert not (_REPO / mod.MARKER).exists()


def test_the_driver_refuses_to_type_outside_a_scratch_checkout() -> None:
    labels = _REPO / "data" / "labels"
    before = mod._tree(labels)
    spec = {"argv": ["--rater", mod.RATER, "--pass", "primary", "--frame-manifest", "data/membership/V2-R2-153.json"], "clock": "2031-01-01T00:00:00+00:00", "report": "/dev/null"}
    proc = subprocess.run([sys.executable, str(_REPO / "scripts" / "r2_rehearsal.py"), "--drive", json.dumps(spec)], capture_output=True, text=True, check=False)
    assert proc.returncode == 3 and "not a rehearsal scratch checkout" in proc.stderr
    assert mod._tree(labels) == before


def test_rehearsal_rater_ids_are_plain_names_and_the_script_imports_no_judges() -> None:
    source = (_REPO / "scripts" / "r2_rehearsal.py").read_text()
    assert audit_mod.blinding_problems(source, "r2_rehearsal.py") == []
    for rater in (mod.RATER, mod.OTHER_RATER):
        getattr(audit_mod, "cli_mod")._validate_rater_id(rater)  # noqa: B009


def test_an_open_conflict_that_starts_to_hold_is_reported_as_differing() -> None:
    run = mod.Rehearsal.__new__(mod.Rehearsal)
    run.steps = []
    run.step("a", "r", "s", {}, ("x", False), conflict="C9: x")
    run.step("b", "r", "s", {}, ("x", True), conflict="C9: x")
    run.step("c", "r", "s", {}, ("x", False))
    assert [s["status"] for s in run.steps] == ["open_conflict", "DIFFERS", "DIFFERS"]


# --- the analysis order on two placeholder stores (D135) ---------------------------------------


def _held(step_id: str) -> dict[str, bool]:
    return {e["expected"]: e["held"] for e in _STEPS[step_id]["expectations"]}


def test_patterns_are_a_function_of_the_frame_id_alone_and_differ_only_where_planted() -> None:
    ids = [f"frame-{i}" for i in range(400)]
    planted = mod.planted_frame_ids(ids)
    assert 0 < len(planted) < len(ids) / 2
    for frame_id in ids:
        base, other = mod.pattern_for(frame_id, "base"), mod.pattern_for(frame_id, "planted")
        assert base == mod.pattern_for(frame_id, "base")
        assert (base != other) == (frame_id in planted)
        for hands, moving in (base, other):
            assert hands in ("0", "1", "2") and moving in ("y", "n")
            assert not (hands == "0" and moving == "y")  # rule 12: never typed, so never re-asked
        if frame_id in planted:
            assert sum(a != b for a, b in zip(base, other, strict=True)) == 1


def test_analysis_never_ran_on_a_real_raters_store() -> None:
    source = (_REPO / "scripts" / "r2_rehearsal.py").read_text()
    body = source.split("def _analysis(", 1)[1].split("def _gates(", 1)[0]
    assert '{"RATER": A2_RATER, "R1": A1_RATER}' in body
    assert mod.R1_RATER not in (mod.A1_RATER, mod.A2_RATER)
    assert mod.A1_RATER.startswith("rehearsal-") and mod.A2_RATER.startswith("rehearsal-")
    for rater in (mod.A1_RATER, mod.A2_RATER):
        getattr(audit_mod, "cli_mod")._validate_rater_id(rater)  # noqa: B009


def test_mid_pass_analysis_identifies_nothing_and_releases_no_gate() -> None:
    """C3 (D135) is closed by D140: the step is no longer a recorded conflict, and it can bite,
    since planted differences are among the frames typed so far."""
    step = _STEPS["analysis_before_the_second_rater_has_finished"]
    assert step["status"] == "as_documented" and "conflict" not in step
    assert all(_held(step["id"]).values())
    seen = step["observed"]
    assert seen["gate_status"] == {"R2_G1": "not_evaluated", "R2_G2": "not_evaluated", "M_V2": "not_run"}
    assert 0 < seen["second_placeholder_rater_records"] < seen["first_placeholder_rater_records"]
    assert seen["planted_differences_among_frames_typed_so_far"] > 0
    assert seen["disagreeing_frames_listed_in_the_report"] == 0
    assert seen["frames_of_the_manifest_named_anywhere_in_the_report"] == 0
    assert seen["awaiting_adjudication"] == 0
    assert seen["adjudication_manifests_written"] == {}
    assert set(seen["identification_status"].values()) == {"withheld_until_R2_G1_is_evaluated"}
    leftover = seen["with_a_manifest_left_by_an_earlier_run"]
    assert leftover == {"exit": 2, "premature_manifests_reported": 1, "manifests_written": 0, "left_as_it_was": True}


def test_no_step_is_the_C3_conflict_any_more() -> None:
    assert not [s for s in _RECORD["steps"] if str(s.get("conflict", "")).startswith("C3")]
    source = (_REPO / "scripts" / "r2_rehearsal.py").read_text()
    assert 'conflict="C3' not in source


def test_judge_tables_are_withheld_until_adjudication_is_complete_or_declared_skipped() -> None:
    after = _STEPS["analysis_after_the_first_stage"]
    assert after["status"] == "as_documented"
    assert after["observed"]["gate_status"]["R2_G1"] == "evaluated"
    assert after["observed"]["gate_status"]["R2_G2"] == "withheld_pending_adjudication"
    assert after["observed"]["keys_under_R2_G2"] == ["consensus", "status"]
    planted = after["observed"]["planted_differences"]
    assert after["observed"]["adjudication_manifests_written"] == {f"{mod.STAND_IN}.json": planted}
    assert after["observed"]["awaiting_adjudication"] == planted > 0
    assert after["observed"]["identification_status"] == {
        mod.STAGE_1: "identified",
        mod.STAGE_2: "withheld_until_both_raters_finish_the_manifest",
    }
    consensus = _STEPS["consensus_pass_on_the_manifest_the_analysis_wrote"]
    assert consensus["status"] == "as_documented"
    seen = consensus["observed"]
    assert seen["partial"]["gate_status"]["R2_G2"] == "withheld_pending_adjudication"
    assert seen["partial"]["keys_under_R2_G2"] == ["consensus", "status"]
    assert seen["declared_skipped_while_partial"]["against_consensus_status"] == "not_evaluated"
    assert seen["complete"]["gate_status"]["R2_G2"] == "evaluated"
    assert seen["complete"]["awaiting_adjudication"] == 0
    assert seen["consensus_placeholder_records"] == planted
    assert seen["sessions_touching_a_path_outside_their_manifest_and_own_store"] == 0
    for stage in ("partial", "declared_skipped_while_partial", "complete"):
        assert seen[stage]["gate_status"]["M_V2"] != "evaluated"


def test_record_keeps_no_figure_the_scratch_analysis_computed() -> None:
    """Statuses, key names and counts of placeholders only: no AC1, kappa, interval, p or rate."""

    def numbers(value: object) -> list[float]:
        if isinstance(value, bool):
            return []
        if isinstance(value, (int, float)):
            return [float(value)]
        if isinstance(value, dict):
            return [n for v in value.values() for n in numbers(v)]
        if isinstance(value, list):
            return [n for v in value for n in numbers(v)]
        return []

    for step_id in ("analysis_before_the_second_rater_has_finished", "analysis_after_the_first_stage", "consensus_pass_on_the_manifest_the_analysis_wrote"):
        text = json.dumps(_STEPS[step_id]["observed"]).lower()
        for word in ("ac1", "kappa", "ci", "p_value", "fisher", "verdict", "passed", "rate", "gemini", "qwen"):
            assert f'"{word}' not in text, (step_id, word)
        assert all(n == int(n) and n >= 0 for n in numbers(_STEPS[step_id]["observed"])), step_id
