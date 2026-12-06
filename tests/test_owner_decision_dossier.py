"""The owner-decision consolidation dossier links seven open questions and decides none.

The dossier is an audit artifact: every consequence and reversal is copied or derived from the
packet that owns the question, every evidence file is hashed, and the output carries no JSON
boolean for the registered-boundary gate to classify. These tests hold the generated files to
the evidence and pin the seven open states so a silent decision or a stale input fails loudly.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import owner_decision_dossier as odd  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent


def _record() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((_REPO / odd.RECORD).read_text())
    return loaded


def test_the_record_and_page_are_exactly_what_the_evidence_gives() -> None:
    dossier = odd.build(_REPO)
    assert (_REPO / odd.RECORD).read_text() == odd._text(dossier)
    assert (_REPO / odd.RENDERED).read_text() == odd.render(dossier)
    assert odd.check(_REPO) == []


def test_the_dossier_decides_nothing_and_the_page_says_so() -> None:
    record = _record()
    page = (_REPO / odd.RENDERED).read_text()
    assert record["decided"] == "no"
    assert "**NOT DECIDED.**" in page
    assert page.rstrip().endswith("This dossier decides nothing.")


def test_exactly_the_seven_lane_questions_are_present() -> None:
    record = _record()
    assert sorted(record["questions"]) == sorted(odd.QUESTION_ORDER)
    assert len(record["questions"]) == 7
    for question in record["questions"].values():
        assert question["state"].startswith("open")
        assert question["choices"], question["title"]
        assert question["evidence_files"], question["title"]
        for choice in question["choices"].values():
            assert choice["what_it_is"]
            assert choice["exact_consequences"]
            assert choice["reversal"]


def test_the_waiver_rule_link_carries_the_exact_divergence() -> None:
    facts = _record()["questions"]["waiver-rule"]["current_facts"]
    assert facts["decided"] == "no"
    assert facts["rule_in_checkout"] == "equality-with-baseline"
    assert facts["committed_rehearsal_reading_under_d149"] == "does not hold"
    assert facts["committed_rehearsal_reading_under_d211"] == "holds"
    assert "changed on the integration's authority" in facts["rule_authority"]


def test_the_held_run_is_whole_undecided_and_priced_in_three_dispositions() -> None:
    question = _record()["questions"]["held-run"]
    facts = question["current_facts"]
    assert facts["decision_status"] == "NOT DECIDED"
    assert facts["held_runs"] == ["46605091535"]
    assert facts["evidence_whole"] == "yes"
    assert facts["artifact_digest"].startswith("sha256:")
    assert sorted(question["choices"]) == ["release", "retain", "withdraw"]
    assert question["choices"]["retain"]["exact_consequences"]["ends_not_closed"] == "yes"
    assert question["choices"]["withdraw"]["exact_consequences"]["ends_not_closed"] == "no"


def test_the_paper_read_private_comparison_upload_deletion_and_publication_states_stay_open() -> None:
    questions = _record()["questions"]
    paper = questions["human-paper-read"]["current_facts"]
    assert paper["attestations_in_ledger"] == 0
    assert paper["person_pages_read"] == 0
    assert paper["person_pages_still_required"] == 27
    privacy = questions["private-comparison"]["current_facts"]
    assert privacy["real_comparison_evidence_consolidated"] == "none"
    assert privacy["close_late_absence_record_read"] == "no"
    assert privacy["synthetic_rehearsals_failed"] == 0
    assert "not evidence that the real docs/private/ has ever been compared" in privacy["what_the_rehearsal_is_not"]
    hub = questions["hub-upload"]["current_facts"]
    assert hub["uploaded"] == "no"
    assert hub["plans_recording_an_upload"] == 0
    deletion = questions["waiver-branch-deletion"]["current_facts"]
    assert deletion["branch_still_reaching_the_blob"] == ["refs/heads/hillclimb/w1/vernier-artifact-release"]
    assert deletion["post_delete_record"] == "none"
    publication = questions["publication-state"]["current_facts"]
    assert publication["citation_version"] == "paper-v2.1"
    assert publication["citation_version_is_deposited"] == "no"
    assert publication["concept_doi_resolves_to_version"] == "paper-v2.0"
    assert publication["prereg_v2_tag_on_github"] == "no"


def test_dependency_links_include_direct_dependencies_and_honest_nondependencies() -> None:
    links = {row["link"]: row for row in _record()["dependency_links"]}
    assert len(links) == 7
    assert links["waiver-rule -> waiver-branch-deletion"]["kind"] == "direct ordering dependency"
    assert "restoring D149" in links["waiver-rule -> waiver-branch-deletion"]["exact_consequence"]
    assert links["waiver-branch-deletion -> publication-state"]["kind"] == "retake dependency"
    assert links["private-comparison -> publication-state"]["kind"] == "publication boundary"
    assert links["held-run -> publication-state"]["kind"] == "no direct dependency found in the evidence"
    assert links["waiver-rule -> held-run"]["kind"] == "independent owner questions"


def test_every_evidence_hash_is_of_the_committed_bytes() -> None:
    record = _record()
    assert len(record["evidence"]) == len({row["file"] for row in record["evidence"]})
    for row in record["evidence"]:
        data = (_REPO / row["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == row["sha256"]
        assert len(data) == row["bytes"]


def test_the_close_late_absence_record_is_named_but_not_evidence() -> None:
    record = _record()
    assert odd.PRIVACY_ABSENCE not in {row["file"] for row in record["evidence"]}
    assert record["close_late_evidence_not_read"] == [
        {
            "file": odd.PRIVACY_ABSENCE,
            "reason": (
                "close-late evidence: retaken after the dated snapshots in the close order; reading it here "
                "would make this dossier impossible to keep current without widening the privacy close residue"
            ),
        }
    ]
    assert "does not consolidate its current absence or receipt state" in "\n".join(record["limits"])
    page = (_REPO / odd.RENDERED).read_text()
    assert "## Close-late evidence not read" in page
    assert "`docs/PRIVACY-ABSENCE.json`" in page and "without widening the privacy close residue" in page


def test_no_protected_or_frozen_input_is_evidence() -> None:
    protected_files = {p for p in odd.PROTECTED_PATHS if not p.endswith("/")}
    protected_dirs = [p for p in odd.PROTECTED_PATHS if p.endswith("/")]
    for row in _record()["evidence"]:
        assert row["file"] not in protected_files
        assert not any(row["file"].startswith(directory) for directory in protected_dirs)


def test_the_record_holds_no_json_boolean() -> None:
    def scan(value: Any) -> list[str]:
        if isinstance(value, bool):
            return ["a boolean"]
        if isinstance(value, dict):
            return [found for item in value.values() for found in scan(item)]
        if isinstance(value, list):
            return [found for item in value for found in scan(item)]
        return []

    assert scan(_record()) == []


def test_every_consistency_check_is_printed_as_standing() -> None:
    rows = _record()["consistency_checks"]
    assert len(rows) == 8
    assert [row["answer"] for row in rows] == ["yes"] * len(rows)
