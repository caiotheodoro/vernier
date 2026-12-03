"""The candidate record, the page accounts and the ledger agree, and no page lets a program's
read pass for a person's (D202)."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import paper_rc_reconcile as rec  # noqa: E402
import paper_read_coverage as cov  # noqa: E402
import paper_read_debt as debt  # noqa: E402
import paper_release_candidate as prc  # noqa: E402


@pytest.fixture(scope="module")
def built() -> dict[str, Any]:
    if prc.status_block(_REPO) is None:
        pytest.skip("the candidate commit is not in this clone")
    return rec.build(_REPO)


def test_the_committed_files_are_what_the_records_give_and_nothing_disagrees(built: dict[str, Any]) -> None:
    assert rec.check(_REPO)["problems"] == []
    assert json.loads((_REPO / rec.RECORD).read_text()) == built
    assert (_REPO / rec.RENDERED).read_text() == rec.render(built)


def test_the_two_kinds_of_reader_are_separate_lists_and_no_person_is_counted(built: dict[str, Any]) -> None:
    ledger = json.loads((_REPO / cov.LEDGER).read_text())
    assert built["attestations_by_a_person_in_the_ledger"] == len(ledger["reads_by_a_person"])
    for key in ("reads_of_the_candidate_records_pages", "reads_of_the_pages_of_the_measured_paper"):
        side = built[key]
        assert set(side) == {"pages", "a_program", "a_person"}
        for kind in ("a_program", "a_person"):
            assert sorted(side[kind]["read"] + side[kind]["not_read"]) == list(range(1, side["pages"] + 1))
        if not ledger["reads_by_a_person"]:
            assert side["a_person"]["read"] == []
            assert side["a_person"]["not_read"] == list(range(1, side["pages"] + 1))
    assert debt.no_boolean(built) == []
    if not ledger["reads_by_a_person"]:
        page = rec.render(built)
        assert f"**{rec.NO_PERSON} of either" in page
        assert "no person has read any page" in built["if_the_record_were_rebuilt_now"]["person_side"]


def test_a_programs_read_of_every_page_takes_nothing_off_the_persons_side(built: dict[str, Any]) -> None:
    r = built["if_the_record_were_rebuilt_now"]
    if "pages" not in r:
        pytest.skip("the page account is of an earlier paper")
    assert sorted(r["pages_a_program_has_read"] + r["pages_a_program_would_have_to_read_first"]) == list(range(1, r["pages"] + 1))
    said_ready = r["program_side"].startswith("every page")
    assert said_ready == (r["pages_a_program_would_have_to_read_first"] == [])
    assert "person" not in r["program_side"]
    assert built["reads_of_the_pages_of_the_measured_paper"]["a_person"]["not_read"] == list(range(1, r["pages"] + 1))


def test_the_records_pages_are_counted_from_the_ledger_and_agree_with_the_coverage_file(built: dict[str, Any]) -> None:
    s = json.loads((_REPO / cov.RECORD).read_text())["summary"]
    side = built["reads_of_the_candidate_records_pages"]
    assert len(side["a_program"]["read"]) == s["pages_read_at_reading_size_by_a_program"]
    assert len(side["a_person"]["read"]) == s["pages_read_at_reading_size_by_a_person"]
    assert side["pages"] == s["pages"] == built["candidate_record"]["pages"]


def test_a_stale_record_is_called_stale_and_is_not_a_disagreement(built: dict[str, Any]) -> None:
    changed = prc.changed_since(_REPO, built["candidate_record"]["commit"])
    assert built["candidate_record"]["state"] == (rec.STALE if changed else rec.CURRENT)
    assert built["candidate_record"]["paper_files_changed_since"] == (changed or [])
    assert f"**It is {built['candidate_record']['state']}.**" in rec.render(built)
    _, block, _ = prc._split_handoff((_REPO / prc.HANDOFF).read_text())
    assert ("is stale" in block) == (built["candidate_record"]["state"] == rec.STALE)


def test_a_coverage_file_that_counts_other_reads_than_the_ledger_gives_is_a_disagreement(
    built: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    real = cov._load

    def tampered(repo: Path, rel: str) -> dict[str, Any]:
        got = copy.deepcopy(real(repo, rel))
        if rel == cov.RECORD:
            got["summary"]["pages_read_at_reading_size_by_a_person"] = 3
        return got

    monkeypatch.setattr(cov, "_load", tampered)
    out = rec.build(_REPO)["disagreements"]
    assert any(cov.RECORD in d for d in out)


def test_an_account_that_names_another_candidate_record_is_a_disagreement(built: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    real = cov._load

    def tampered(repo: Path, rel: str) -> dict[str, Any]:
        got = copy.deepcopy(real(repo, rel))
        if rel == debt.RECORD:
            got["candidate_record"]["commit"] = "0" * 40
        return got

    monkeypatch.setattr(cov, "_load", tampered)
    out = rec.build(_REPO)["disagreements"]
    assert any(debt.RECORD in d and "candidate record" in d for d in out)


@pytest.mark.parametrize(
    "sentence",
    [
        "D193 records a read of every page by eye.",
        "The pages were proofread before the record was written.",
        "Every page was read by a person.",
        "Pages 1 to 27 were read at reading size by the author.",
        "The author has read the candidate.",
        "A human-read copy is on file.",
    ],
)
def test_a_sentence_that_claims_a_read_that_is_not_a_programs_is_caught(sentence: str) -> None:
    assert rec.conflations(f"Before. {sentence} After, a program read page 3.") == [sentence]


@pytest.mark.parametrize(
    "sentence",
    [
        "No person has read any page of this candidate, and nothing here says one has.",
        "- Pages read at reading size by a person: **0 of 26**.",
        "A person's read enters the ledger only as that person's attestation.",
        "When an author reads the candidate, the entry holds the name.",
        "D193 (program, on `7605de7`) read pages 6 to 26.",
        "- Pages a program has read at reading size: **27 of 27** (1 to 27).",
        "Naming an entry is not a person's read.",
    ],
)
def test_a_denial_a_count_of_none_a_condition_and_a_programs_read_pass(sentence: str) -> None:
    assert rec.conflations(sentence) == []


def test_headings_and_table_header_rows_are_labels_and_a_claim_in_a_row_is_not() -> None:
    page = "## Read by a person\n\n| Page | Read by a person |\n|---|---|\n| 3 | read by a person |\n"
    assert rec.conflations(page) == ["| 3 | read by a person |"]


def test_the_generated_pages_and_the_help_lines_hold_no_such_sentence_and_carry_their_denial() -> None:
    ledger = json.loads((_REPO / cov.LEDGER).read_text())
    texts = rec.scanned_texts(_REPO)
    assert set(rec.MUST_SAY) <= set(texts)
    assert any(k.startswith("Makefile (paper-rc)") for k in texts) and any("status block" in k for k in texts)
    assert rec.wording_problems(_REPO, len(ledger["reads_by_a_person"])) == []


def test_a_page_without_its_denial_or_with_a_claim_is_refused(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    for rel, must in rec.MUST_SAY.items():
        (tmp_path / rel).write_text(f"Text.\n\n{must}.\n")
    assert rec.wording_problems(tmp_path, 0) == []
    (tmp_path / debt.RENDERED).write_text("Pages a program has read: 27 of 27.\n")
    (tmp_path / prc.RENDERED).write_text(f"{rec.MUST_SAY[prc.RENDERED]}\n\nD777 records a read of every page by eye.\n")
    (tmp_path / "Makefile").write_text("paper-rc: paper-source  ## READ=Dnnn names the read of the pages by eye.\n")
    out = rec.wording_problems(tmp_path, 0)
    assert len(out) == 3
    assert any(debt.RENDERED in p and "does not carry" in p for p in out)
    assert any(prc.RENDERED in p and "by eye" in p for p in out)
    assert any(p.startswith("Makefile (paper-rc)") for p in out)
    # with a person's read attested the ledger's own rules decide what may be said
    assert rec.wording_problems(tmp_path, 1) == []


def test_the_candidate_page_never_lets_a_named_entry_pass_for_a_persons_read() -> None:
    record = json.loads((_REPO / prc.RECORD).read_text())
    for entry in (None, "D777"):
        page = prc.render({**record, "page_read_entry": entry})
        assert rec.conflations(page) == []
        assert rec.MUST_SAY[prc.RENDERED] in page
