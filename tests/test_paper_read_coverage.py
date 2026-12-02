"""Who has read which page of the paper candidate, and what a program can decide (D183).

None of these builds a PDF or needs poppler: the measurements are read as stored, and the
functions that take page text are given page text.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import paper_read_coverage as cov  # noqa: E402


def _ledger() -> dict[str, Any]:
    out: dict[str, Any] = json.loads((_ROOT / cov.LEDGER).read_text())
    return out


def _record() -> dict[str, Any]:
    out: dict[str, Any] = json.loads((_ROOT / cov.RECORD).read_text())
    return out


def test_the_committed_files_are_what_the_ledger_and_the_tree_give() -> None:
    assert cov.check(_ROOT)["problems"] == []


def test_no_person_is_said_to_have_read_a_page_and_the_rendering_says_so() -> None:
    ledger, rec = _ledger(), _record()
    assert all(r["reader_kind"] == "program" for r in ledger["reads"]) or ledger["reads_by_a_person"]
    if not ledger["reads_by_a_person"]:
        assert rec["summary"]["pages_read_at_reading_size_by_a_person"] == 0
        assert "**No person has read any page of this candidate, and nothing here says one has.**" in (_ROOT / cov.RENDERED).read_text()


def test_a_read_marked_as_a_persons_is_refused_without_an_attestation() -> None:
    ledger = _ledger()
    ledger["reads"][-1]["reader_kind"] = "person"
    assert any("holds no attestation" in p for p in cov.ledger_problems(_ROOT, ledger))


def test_an_attestation_needs_every_field() -> None:
    ledger = _ledger()
    ledger["reads_by_a_person"] = [{"name": "A. Reader", "date": "2026-12-02"}]
    problems = cov.ledger_problems(_ROOT, ledger)
    assert any("lacks pdf_sha256, pages, decision_entry, statement" in p for p in problems)


def test_an_attestation_is_refused_when_its_entry_does_not_hold_the_name_and_the_digest() -> None:
    """A program that typed a name into the ledger would also have to have written the person's entry."""
    ledger = _ledger()
    read = ledger["reads"][-1]
    ledger["reads_by_a_person"] = [
        {
            "name": "A. Reader",
            "date": "2026-12-02",
            "pdf_sha256": read["pdf_sha256"],
            "pages": read["pages_at_reading_size"],
            "decision_entry": read["entry"],
            "statement": "I read these pages.",
        }
    ]
    read["reader_kind"] = "person"
    assert any("does not contain both the person's name" in p for p in cov.ledger_problems(_ROOT, ledger))


def test_a_read_counts_for_a_page_only_while_the_page_prints_the_same_words(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rec = _record()
    assert all(row["read_at_reading_size_by"] for row in rec["coverage"]) or rec["summary"]["pages_with_no_read_at_reading_size"]
    ledger = _ledger()
    page = str(ledger["reads"][-1]["pages_at_reading_size"][0])
    for r in ledger["reads"]:
        if page in r["page_text_sha256"]:
            r["page_text_sha256"][page] = "0" * 64
    real = cov._load
    monkeypatch.setattr(cov, "_load", lambda repo, rel: ledger if rel == cov.LEDGER else real(repo, rel))
    fresh = cov.build(_ROOT, rec["measured"])
    assert int(page) in fresh["summary"]["pages_with_no_read_at_reading_size"]


def test_every_defect_the_prose_lists_is_in_the_ledger_and_is_the_authors_to_decide() -> None:
    ledger = _ledger()
    assert cov.ledger_problems(_ROOT, ledger) == []
    dropped = copy.deepcopy(ledger)
    dropped["defects"] = dropped["defects"][1:]
    assert any("which the ledger does not" in p for p in cov.ledger_problems(_ROOT, dropped))
    other = copy.deepcopy(ledger)
    other["defects"][0]["decided_by"] = "program"
    assert any("is the author's" in p for p in cov.ledger_problems(_ROOT, other))


def test_the_exact_test_and_the_printed_precision() -> None:
    assert cov._mcnemar_exact(9, 0) == pytest.approx(2 / 2**9)
    assert cov._mcnemar_exact(2, 2) == 1.0
    assert cov._mcnemar_exact(0, 0) == 1.0
    assert cov._agrees("0.0039", cov._mcnemar_exact(9, 0))
    assert not cov._agrees("0.004", 0.0051)
    assert cov._agrees("−1.7", 100.0 * (1 - 2) / 60)


def test_table_cells_catch_a_cell_that_does_not_follow_from_its_counts() -> None:
    good = "gemini-2.5-flash   pooled            153                9:0      +5.9 0.0039           10:4      +3.9    0.180"
    bad = good.replace("+3.9    0.180", "+4.9    0.180")
    assert cov.table_cells([good])["comparisons_that_hold"] == 4
    res = cov.table_cells([bad])
    assert (res["comparisons"], res["comparisons_that_hold"]) == (4, 3)


def test_a_reference_note_is_held_to_the_pages_that_cite_it() -> None:
    pages = [
        "When a Model Judge Certifies a Dataset      1   Introduction\nAs shown [2] and clipped to [0, 1].\n",
        "When a Model Judge Certifies a Dataset      References\n [1] A. One. Title. 2020. (Cited on p. 1.)\n [2] B. Two. Title. 2021. (Cited on p. 1.)\n",
    ]
    res = cov.back_references(pages)
    assert [(r["reference"], r["agree"]) for r in res["rows"]] == [(1, False), (2, True)]


def test_the_running_header_is_held_to_the_headings_on_the_page() -> None:
    titles = ["1 Introduction", "2 Related work"]
    pages = [
        "When a Model Judge Certifies a Dataset      1   Introduction\n1   Introduction\ntext\n",
        "When a Model Judge Certifies a Dataset      2   Related work\nmore text\n2   Related work\ntext\n",
        "When a Model Judge Certifies a Dataset      2   Related work\ntext\n",
    ]
    rows = cov.running_headers(pages, titles)
    assert [r["header_is_the_only_section_on_the_page"] for r in rows] == [True, False, True]


def test_the_stored_measurements_name_the_pdf_they_are_of() -> None:
    rec = _record()
    m = rec["measured"]
    assert len(m["pdf_sha256"]) == 64 and m["pages"] == len(m["page_text_sha256"])
    assert rec["summary"]["measurements_are_of_the_candidate_record"] == (m["pdf_sha256"] == rec["candidate_record"]["pdf_sha256"])
