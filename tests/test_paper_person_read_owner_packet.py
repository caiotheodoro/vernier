"""The owner packet for the absent person read of the paper (D225).

The positive formatting fixture is marked as a schema fixture and asserts no read. It exists to
test the executable shape checks; nothing here writes the ledger or simulates a human read.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import paper_person_read_owner_packet as packet  # noqa: E402
import paper_rc_reconcile as reconcile  # noqa: E402
import paper_read_coverage as cov  # noqa: E402
import paper_read_debt as debt  # noqa: E402
import paper_release_candidate as prc  # noqa: E402


def _stored() -> dict[str, Any]:
    out: dict[str, Any] = json.loads((_ROOT / packet.RECORD).read_text())
    return out


def test_the_committed_packet_is_fresh_and_every_negative_control_is_refused() -> None:
    result = packet.check(_ROOT)
    assert result["problems"] == []
    fresh = result["packet"]
    assert fresh == packet.build(_ROOT)
    assert (_ROOT / packet.RENDERED).read_text() == packet.render(fresh)
    assert debt.no_boolean(fresh) == []
    assert [c["observed"] for c in fresh["negative_controls"]] == ["refused"] * len(fresh["negative_controls"])
    assert len(fresh["negative_controls"]) == 9


def test_the_page_account_keeps_program_and_person_reads_separate_and_unsummed() -> None:
    built = packet.build(_ROOT)
    rc = json.loads((_ROOT / prc.RECORD).read_text())
    rows = built["page_accounting"]
    assert [r["page"] for r in rows] == list(range(1, rc["pdf"]["pages"] + 1))
    assert all(len(r["text_sha256"]) == 64 for r in rows)
    sep = built["separation"]
    assert sep["combined_total"] == "not computed"
    assert sep["program_pages_read_at_reading_size"] != sep["person_pages_read_at_reading_size"]
    if sep["attestations_in_ledger"] == 0:
        assert sep["person_read_state"] == "no attestation"
        assert sep["person_pages_read_at_reading_size"] == []
        assert sep["person_pages_still_required"] == list(range(1, rc["pdf"]["pages"] + 1))
        assert f"**{packet.NO_PERSON} of this candidate.**" in (_ROOT / packet.RENDERED).read_text()
    for row in rows:
        assert row["program_read"] in {"yes", "no"}
        assert row["person_read"] in {"yes", "no"}
        assert not (row["person_read"] == "yes" and not row["person_read_entries"])


def test_the_attestation_schema_is_exact_and_matches_the_ledger_gate() -> None:
    schema = packet.build(_ROOT)["attestation_schema"]
    assert schema["schema"] == packet.ATTESTATION_SCHEMA
    assert schema["exact_keys"] == list(cov.ATTESTATION_KEYS)
    assert set(schema["types"]) == set(cov.ATTESTATION_KEYS)
    assert schema["additional_keys"] == "refused"
    assert "never that the named person read anything" in schema["passing_means"]


@pytest.fixture
def prospective_attestation(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A schema fixture whose own text denies that it is evidence of a read."""
    rc = json.loads((_ROOT / prc.RECORD).read_text())
    name = "Schema Fixture, not a reader"
    digest = rc["pdf"]["sha256"]

    def entry_text(repo: Path, entry: str) -> str | None:
        if entry == "D999":
            return f"## D999 — schema fixture\n\n{name} names {digest}; no read is asserted.\n"
        return None

    monkeypatch.setattr(prc, "read_entry_text", entry_text)
    return {
        "name": name,
        "date": "2026-12-05",
        "pdf_sha256": digest,
        "pages": list(range(1, rc["pdf"]["pages"] + 1)),
        "decision_entry": "D999",
        "statement": "schema validation fixture only; no read is asserted",
    }


def test_a_well_formed_prospective_attestation_validates_and_formats_without_writing(
    prospective_attestation: dict[str, Any]
) -> None:
    assert packet.validate_attestation(_ROOT, prospective_attestation) == []
    objects = packet.insertion_objects(_ROOT, prospective_attestation)
    assert objects["reads_by_a_person_element"] == prospective_attestation
    read = objects["reads_element"]
    assert read["reader_kind"] == "person"
    assert read["pages_at_reading_size"] == prospective_attestation["pages"]
    rc = json.loads((_ROOT / prc.RECORD).read_text())
    digests = {int(r["page"]): r["text_sha256"] for r in rc["inspection"]["pages"]}
    assert read["page_text_sha256"] == {str(p): digests[p] for p in prospective_attestation["pages"]}
    assert "does not establish" in objects["warning"]
    ledger = json.loads((_ROOT / cov.LEDGER).read_text())
    assert ledger["reads_by_a_person"] == []
    assert all(r["reader_kind"] == "program" for r in ledger["reads"])


@pytest.mark.parametrize(
    ("change", "wanted"),
    [
        ({"pdf_sha256": "0" * 64}, "not the candidate record's"),
        ({"date": "2026-02-30"}, "real calendar date"),
        ({"pages": [1]}, "pages missing"),
        ({"decision_entry": "D99"}, "D followed by three digits"),
        ({"statement": ""}, "lacks statement"),
    ],
)
def test_a_prospective_attestation_is_refused_for_shape_digest_or_coverage(
    prospective_attestation: dict[str, Any], change: dict[str, Any], wanted: str
) -> None:
    prospective_attestation.update(change)
    problems = packet.validate_attestation(_ROOT, prospective_attestation)
    assert any(wanted in p for p in problems), problems


def test_an_extra_key_and_a_partial_explicit_read_are_treated_as_different_cases(
    prospective_attestation: dict[str, Any]
) -> None:
    extra = dict(prospective_attestation, agent_note="outside the schema")
    assert any("outside the attestation schema" in p for p in packet.validate_attestation(_ROOT, extra))
    partial = dict(prospective_attestation, pages=[1])
    assert packet.validate_attestation(_ROOT, partial, require_all_pages=False) == []
    assert any("pages missing" in p for p in packet.validate_attestation(_ROOT, partial, require_all_pages=True))


def test_negative_controls_are_malformed_or_forged_inputs_not_a_valid_person_read() -> None:
    controls = packet.build(_ROOT)["negative_controls"]
    assert any("relabelled" in c["case"] for c in controls)
    assert any("no matching person read" in c["case"] for c in controls)
    text = (_ROOT / packet.RENDERED).read_text()
    assert "none constructs a valid person read" in text
    assert "No human read is simulated" in ( _ROOT / "scripts" / "paper_person_read_owner_packet.py" ).read_text()


def test_the_rollback_plan_is_a_reversal_commit_and_protects_frozen_inputs() -> None:
    rollback = packet.build(_ROOT)["rollback"]
    steps = "\n".join(rollback["steps"])
    assert "new dated decision entry" in steps
    assert "remove the matching object" in steps
    assert "make check-frozen" in steps
    assert "never force-push" in steps
    assert "editing the original decision entry" in rollback["not_a_rollback"]
    protected = packet.build(_ROOT)["protected_paths_never_part_of_this_package"]
    for path in ("docs/PRE-REGISTRATION.md", "docs/PREREG-V2.md", "docs/RUBRIC.md", "data/membership/", "data/labels/"):
        assert path in protected


def test_the_targets_are_phony_outside_validate_and_held_by_this_test_file() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    phony = makefile.split(".PHONY:", 1)[1].split("\n\n", 1)[0]
    assert "paper-person-read-owner-packet" in phony and "check-paper-person-read-owner-packet" in phony
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:")).split("##", 1)[0]
    assert "check-paper-person-read-owner-packet" not in validate
    help_line = makefile.split("\npaper-person-read-owner-packet:", 1)[1].splitlines()[0]
    assert "simulates no person's read" in help_line
    assert "writes no attestation" in help_line
