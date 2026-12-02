"""The decision tooling for the two open second-rater conflicts, C1 and C2
(`scripts/r2_decisions.py`, `scripts/r2_c1_blast_radius.py`, `docs/R2-DECISIONS.{json,md}`).

Nothing here is a label. Where a control needs a label store, the script drives the real CLI in
a scratch directory under made-up rater ids with one fixed sequence of keystrokes, and deletes
the directory. These tests hold the record to what a run writes, hold the script's restated
constants to the analysis script's, and check that neither the record nor any command's output
carries an answer field or a frame id.
"""

from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import r2_c1_blast_radius as blast_mod  # noqa: E402
import r2_decisions as dec  # noqa: E402

from vernier.labels.audit import ANSWER_FIELDS  # noqa: E402

_FRAME_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    return dec.build_record()


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value).union(*(_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_keys(v) for v in value)) if value else set()
    return set()


# --- the record ------------------------------------------------------------------------------------


def test_every_control_holds_and_the_label_store_is_untouched(record: dict[str, Any]) -> None:
    assert record["summary"]["not_held"] == []
    assert record["summary"]["controls"] == len(record["controls"]) == record["summary"]["held"]
    assert record["repository_label_store"] == {"byte_identical_before_and_after": True, "scratch_directory_removed": True}


def test_the_committed_record_is_what_a_run_writes(record: dict[str, Any]) -> None:
    assert (_REPO / dec.RECORD_JSON).read_text() == dec.render_json(record)
    assert (_REPO / dec.RECORD_MD).read_text() == dec.render_md(record)


def test_the_record_carries_no_answer_field_no_frame_id_and_no_scratch_path(record: dict[str, Any]) -> None:
    assert not (_keys(record) & ANSWER_FIELDS)
    for text in (dec.render_json(record), dec.render_md(record)):
        assert not _FRAME_ID.search(text)
        assert "/tmp" not in text and not re.search(r"r2-decisions-[a-z0-9_]{8}", text)  # a mkdtemp name; `r2-decisions-status` is a make target
        assert "scratch-r2" not in text  # the placeholder rater id stays in the scratch directory


def test_the_record_refuses_an_answer_field() -> None:
    with pytest.raises(RuntimeError, match="answer field"):
        dec._refuse_answers({"controls": [{"observed": {"manipulation": True}}]})


def test_every_option_names_controls_that_ran_and_no_option_is_marked_chosen(record: dict[str, Any]) -> None:
    ran = {c["id"] for c in record["controls"]}
    shown = set()
    for key in ("C1", "C2"):
        options = record["matrices"][key]["options"]
        assert len({o["id"] for o in options}) == len(options) >= 3
        for option in options:
            assert set(option["shown_by"]) <= ran
            assert set(option["controls_held"]) == set(option["shown_by"])
            assert not ({"chosen", "decided", "recommended", "decision"} & set(option))
            shown |= set(option["shown_by"])
    # a control that supports no option is a statement about the tooling, and must say which
    assert ran - shown <= {"c1.baseline_freeze_holds", "c1.reseal_check_unchanged", "c1.registered_readers_tolerate_growth", "preflight.refuses_a_manifest_before_both_raters_finish"}
    md = dec.render_md(record)
    assert "Both are still open" in md and "not a decision" in md


def test_the_negative_controls_each_planted_something(record: dict[str, Any]) -> None:
    by_id = {c["id"]: c for c in record["controls"]}
    c1 = by_id["c1.reseal_check_negative_controls"]["observed"]
    assert len(c1) == 8 and set(c1.values()) == {"refused"}
    c2 = by_id["c2.companion_negative_controls"]["observed"]
    assert c2.pop("restored_passes") is True
    assert len(c2) == 8 and not any(v["passes"] for v in c2.values())
    # each planted fault is caught by a check of the companion, not only by a blanket failure
    assert all(v["failing"] for v in c2.values())
    strict = by_id["c2.strict_audit_cannot_pass"]["observed"]
    assert strict["strict_not_passing"] == ["presentation_order=warn"]


# --- constants restated from the analysis script, which this one does not import ------------------


def test_restated_constants_equal_the_analysis_script_s() -> None:
    source = (_REPO / "scripts" / "inter_rater_v2.py").read_text()

    def _const(name: str) -> str:
        found = re.search(rf"^{name} = (.+)$", source, flags=re.M)
        assert found, name
        return found.group(1).strip()

    assert _const("ADJUDICATION_RATER") == json.dumps(dec.ADJUDICATION)
    assert int(_const("BATCH_1_N")) == dec.BATCH_1_N
    assert float(_const("RETEST_MIN_DAYS")) == dec.RETEST_GAP_DAYS
    assert """f"V2-ADJUDICATE-{stem.split('-')[-1]}.json\"""" in source
    assert dec.adjudication_stem("V2-R2-153") == "V2-ADJUDICATE-153"
    prereg = (_REPO / "docs" / "PREREG-V2.md").read_text()
    assert f"--min-separation-days {dec.RETEST_GAP_DAYS} --stop-after {dec.RETEST_MAX_FRAMES}" in prereg


def test_the_script_loads_no_judge_code_and_not_the_analysis() -> None:
    code = (
        "import sys; sys.path.insert(0, 'scripts'); sys.path.insert(0, 'src'); import r2_decisions; "
        "bad = sorted(m for m in sys.modules if m.startswith('vernier.judges') or m in ('inter_rater_v2', 'wave4_analysis', 'margin_analysis')); "
        "print(bad); sys.exit(1 if bad else 0)"
    )
    proc = subprocess.run([sys.executable, "-c", code], cwd=_REPO, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr


# --- C1: the re-seal check ---------------------------------------------------------------------------


def _pass(ids: list[str]) -> bytes:
    return json.dumps([{"frame_id": i, "seconds_spent": 1} for i in ids]).encode()


def test_grew_only_accepts_growth_on_allowed_frames_and_nothing_else() -> None:
    sealed = _pass(["a", "b"])
    assert dec.grew_only(sealed, _pass(["a", "b", "x", "y"]), {"x", "y"})[0] == []
    facts = dec.grew_only(sealed, _pass(["a", "b", "x"]), {"x", "y"})[1]
    assert facts["records_appended"] == 1 and facts["manifest_complete_in_the_appended_records"] is False
    for current, allowed in (
        (_pass(["b", "a", "x"]), {"x"}),  # reordered
        (_pass(["a"]), {"x"}),  # shortened
        (_pass(["a", "b", "z"]), {"x"}),  # a frame outside the manifest
        (_pass(["a", "b", "a"]), {"a"}),  # a frame labelled twice
        (b"not json", {"x"}),
        (b"{}", {"x"}),
    ):
        assert dec.grew_only(sealed, current, allowed)[0], current
    changed = json.loads(_pass(["a", "b", "x"]))
    changed[0]["seconds_spent"] = 2
    problems = dec.grew_only(sealed, json.dumps(changed).encode(), {"x"})[0]
    assert problems and "seconds_spent" not in " ".join(problems)  # which key changed is never reported


def test_reseal_facts_needs_the_recorded_digest() -> None:
    sealed, grown = _pass(["a"]), _pass(["a", "x"])
    digest = dec.sha256_bytes(sealed)
    assert dec.reseal_facts(sealed, digest, sealed, {"x"})[0] == "unchanged"
    assert dec.reseal_facts(sealed, digest, grown, {"x"})[0] == "grew_only"
    assert dec.reseal_facts(sealed, None, grown, {"x"})[0] == "refused"
    assert dec.reseal_facts(sealed, "0" * 64, grown, {"x"})[0] == "refused"


def test_reseal_check_on_the_repository_reports_the_first_rater_s_file_unchanged() -> None:
    report = dec.reseal_check(_REPO, dec.R1, dec.STAGE_2, "HEAD")
    assert report["status"] == "unchanged" and report["problems"] == []
    assert report["facts"]["records_appended"] == 0
    assert report["lock_lines_a_reseal_would_replace"] == {}
    assert not (_keys(report) & ANSWER_FIELDS) and not _FRAME_ID.search(json.dumps(report))
    assert dec.reseal_check(_REPO, "nobody-here", dec.STAGE_2, "HEAD")["status"] == "refused"


# --- the consensus preflight and the status, on the repository as it is ---------------------------


def test_the_repository_is_not_ready_for_a_consensus_session_and_has_no_second_rater() -> None:
    st = dec.status(_REPO)
    assert st["second_rater_candidates"] == [] and st["adjudication_manifests_on_disk"] == []
    assert st["c2"]["consensus_store_exists"] is False
    assert st["stores"][dec.R1]["on"][dec.STAGE_2] == 0
    report = dec.adjudication_preflight(_REPO, dec.R1, "some-rater")
    assert report["ready_for_a_consensus_session"] is False
    assert [c for c in report["checks"] if c["status"] == "fail"] == []  # not ready because there is no manifest, not because of a fault
    for bad in (dec.R1, dec.ADJUDICATION, "gpt-4"):
        failing = [c["check"] for c in dec.adjudication_preflight(_REPO, dec.R1, bad)["checks"] if c["status"] == "fail"]
        assert failing == ["second_rater_id"], bad


# --- frames and time ---------------------------------------------------------------------------------


def test_the_estimate_is_arithmetic_on_committed_counts_and_recorded_seconds() -> None:
    est = dec.estimate(_REPO)
    n1 = len(json.loads((_REPO / "data" / "membership" / f"{dec.STAGE_1}.json").read_text()))
    n2 = len(json.loads((_REPO / "data" / "membership" / f"{dec.STAGE_2}.json").read_text()))
    assert est["stages"][f"second rater, {dec.STAGE_1}"]["frames"] == n1
    assert est["stages"][f"first rater, {dec.STAGE_2}"]["frames"] == n2
    paces = est["first_rater_recorded_pace"]
    assert paces["batch_1"]["frames"] == dec.BATCH_1_N and paces["batch_1"]["frames"] + paces["batch_2"]["frames"] == n1
    for block in est["stages"].values():
        for rate, seconds in est["seconds_per_frame_used"].items():
            assert block["minutes_at"][rate] == block["frames"] * seconds / 60
    for name, pace in paces.items():
        assert est["seconds_per_frame_used"][f"{name}_mean"] == pace["seconds_total"] / pace["frames"]
    assert est["money"]["judge_calls"] == 0 and est["money"]["hourly_rate"] is None and est["money"]["person_cost_at"] is None
    assert not (_keys(est) & ANSWER_FIELDS) and not _FRAME_ID.search(json.dumps(est))


def test_a_price_appears_only_when_a_rate_is_passed() -> None:
    est = dec.estimate(_REPO, hourly_rate=60.0)
    stage = f"second rater, {dec.STAGE_1}"
    for rate, minutes in est["stages"][stage]["minutes_at"].items():
        assert est["money"]["person_cost_at"][stage][rate] == minutes / 60 * 60.0
    assert "not a figure of the repository" in est["money"]["about_the_rate"]


# --- the session-notes template ----------------------------------------------------------------------


def test_the_notes_template_asks_the_runbook_s_blinding_questions_and_answers_none() -> None:
    questions = dec.blinding_questions(_REPO)
    runbook = " ".join((_REPO / dec.RUNBOOK).read_text().split())
    assert len(questions) >= 5 and all(" ".join(q.split()) in runbook for q in questions)
    text = dec.notes_template(_REPO, "some-rater", dec.STAGE_1, "primary")
    assert all(q in text for q in questions)
    assert text.count("- answer: ____") == len(questions)
    assert not _FRAME_ID.search(text)
    with pytest.raises(ValueError, match="names a model"):
        dec.notes_template(_REPO, "gpt-4", dec.STAGE_1, "primary")


def test_blinding_questions_refuse_a_runbook_whose_section_moved(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / dec.RUNBOOK).write_text("# a runbook\n\n## Something else\n\n1. item\n")
    with pytest.raises(ValueError, match="no section"):
        dec.blinding_questions(tmp_path)
    (tmp_path / dec.RUNBOOK).write_text(f"{dec.BLINDING_HEADING}\n\n1. one\n3. three\n")
    with pytest.raises(ValueError, match="not numbered"):
        dec.blinding_questions(tmp_path)


# --- the blast-radius record -------------------------------------------------------------------------


def test_the_committed_blast_radius_record_is_complete_and_feeds_the_matrix(record: dict[str, Any]) -> None:
    committed = json.loads((_REPO / blast_mod.RECORD).read_text())
    assert blast_mod.record_problems(committed) == []
    assert committed["generators_not_reproducing_at_baseline"] == []
    assert committed["first_rater_pass"]["placeholders_appended"] == len(json.loads((_REPO / "data" / "membership" / f"{dec.STAGE_2}.json").read_text()))
    past = record["matrices"]["C1"]["past_the_freeze_line"]
    assert past["generators_that_read_the_appended_records"] == committed["generators_that_read_the_appended_records"]
    assert not _FRAME_ID.search(json.dumps(committed))


def test_a_blast_radius_record_with_an_incomplete_baseline_or_an_answer_is_refused() -> None:
    committed = json.loads((_REPO / blast_mod.RECORD).read_text())
    name = committed["gate"]["generators_run"][0]

    incomplete = copy.deepcopy(committed)
    incomplete["baseline"]["generators"][name] = "does_not_reproduce"
    assert any("baseline is incomplete" in p for p in blast_mod.record_problems(incomplete))

    leaking = copy.deepcopy(committed)
    leaking["with_extension_placeholders"]["manipulation"] = True
    assert any("answer field" in p for p in blast_mod.record_problems(leaking))

    wrong = copy.deepcopy(committed)
    wrong["generators_that_read_the_appended_records"] = []
    if committed["generators_that_read_the_appended_records"]:
        assert any("not what the two runs give" in p for p in blast_mod.record_problems(wrong))

    touched = copy.deepcopy(committed)
    touched["repository_label_store"]["first_rater_pass_byte_identical_before_and_after"] = False
    assert any("label store changed" in p for p in blast_mod.record_problems(touched))

    dirty = copy.deepcopy(committed)
    dirty["tracked_inputs_uncommitted_at_run"] = True
    assert blast_mod.record_problems(dirty)


def test_placeholders_say_what_they_are_and_follow_the_seeded_order() -> None:
    primary = (_REPO / blast_mod.R1_PRIMARY).read_bytes()
    manifest = _REPO / "data" / "membership" / f"{blast_mod.EXTENSION}.json"
    grown = json.loads(blast_mod.grown_pass(primary, manifest, blast_mod.R1, 4))
    before = json.loads(primary)
    assert grown[: len(before)] == before and len(grown) == len(before) + 4
    assert all(r["note"] == blast_mod.PLACEHOLDER_NOTE for r in grown[len(before):])
    assert (_REPO / blast_mod.R1_PRIMARY).read_bytes() == primary


# --- wiring ------------------------------------------------------------------------------------------


def test_makefile_wires_the_gate_into_validate() -> None:
    makefile = (_REPO / "Makefile").read_text()
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert " check-r2-decisions " in validate
    assert "check-r2-decisions: check-r2-c1-blast-radius" in makefile
    for target in ("r2-decisions-status", "r2-reseal-check", "r2-adjudication-preflight", "r2-adjudication-audit", "r2-estimate", "r2-notes-template", "r2-c1-blast-radius"):
        assert f"\n{target}:" in makefile, target


def test_the_runbook_points_at_the_record_and_still_calls_both_conflicts_open() -> None:
    runbook = (_REPO / dec.RUNBOOK).read_text()
    assert dec.RECORD_MD in runbook
    assert "C1 and C2 are open and are not repaired here" in runbook
