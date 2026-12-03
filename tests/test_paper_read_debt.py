"""The paper in the tree: what a program has read and what a person has not (D195).

None of these builds a PDF or needs poppler: the digests are read as stored, and the functions
that take page text are given page text.
"""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import paper_read_coverage as cov  # noqa: E402
import paper_read_debt as debt  # noqa: E402
import paper_release_candidate as prc  # noqa: E402


def _stored() -> dict[str, Any]:
    out: dict[str, Any] = json.loads((_ROOT / debt.RECORD).read_text())
    return out


def _page(n: int, body: str, rev: str = "abc123def456") -> str:
    return f"When a Model Judge Certifies a Dataset      1 Introduction\n\n{body}\n\ncommit {rev} · card d36c0ac5d583d264      {n}\n"


def test_the_committed_files_are_what_the_ledger_the_record_and_the_tree_give() -> None:
    assert debt.check(_ROOT)["problems"] == []


def test_the_two_columns_are_kept_apart_and_no_person_is_counted() -> None:
    """A program's read takes nothing off the pages no person has read."""
    rec = _stored()
    s = rec["summary"]
    every = list(range(1, s["pages"] + 1))
    assert sorted(s["pages_read_by_a_program"] + s["pages_no_program_has_read"]) == every
    assert sorted(s["pages_read_by_a_person"] + s["pages_no_person_has_read"]) == every
    ledger = json.loads((_ROOT / cov.LEDGER).read_text())
    if not ledger["reads_by_a_person"]:
        assert s["pages_read_by_a_person"] == [] and s["pages_no_person_has_read"] == every
        text = (_ROOT / debt.RENDERED).read_text()
        assert "**No person has read any page of this paper, and nothing a program did above changes that.**" in text
        assert f"- Pages no person has read: **{len(every)} of {len(every)}**" in text
    assert "are two different things and are not added together" in (_ROOT / debt.RENDERED).read_text()


def test_a_page_counts_only_under_its_own_number_with_its_own_words() -> None:
    rec = _stored()
    ledger = json.loads((_ROOT / cov.LEDGER).read_text())
    for row in rec["pages"]:
        digest = rec["measured"]["page_text_sha256"][str(row["page"])]
        for b in row["read_at_reading_size_by"]:
            read = next(r for r in ledger["reads"] if r["entry"] == b["entry"])
            assert read["page_text_sha256"][str(row["page"])] == digest
        for b in row["same_words_read_under_another_page_number"]:
            assert b["as_page"] != row["page"]
    # a read of the same words under another number is named and not counted
    moved = [r for r in rec["pages"] if r["same_words_read_under_another_page_number"] and not r["read_at_reading_size_by"]]
    for r in moved:
        assert r["page"] in rec["summary"]["pages_no_program_has_read"]


def test_a_changed_word_puts_the_page_back_in_what_a_program_has_not_read(tmp_path: Path) -> None:
    measured = copy.deepcopy(_stored()["measured"])
    page = str(_stored()["summary"]["pages_read_by_a_program"][0])
    measured["page_text_sha256"][page] = "0" * 64
    rec = debt.build(_ROOT, measured)
    assert int(page) in rec["summary"]["pages_no_program_has_read"]
    assert rec["pages"][int(page) - 1]["words"] == debt.NOT_RECORDS_PAGE


def test_a_measurement_of_another_paper_is_said_to_be_of_an_earlier_paper() -> None:
    measured = copy.deepcopy(_stored()["measured"])
    measured["paper_content_sha256"] = "0" * 64
    rec = debt.build(_ROOT, measured)
    assert rec["measurement_is"] == debt.OF_AN_EARLIER_PAPER
    assert "**The measurement is of an earlier paper.**" in debt.render(rec)
    assert "**The measurement is of the paper in this tree:**" not in debt.render(rec)


def test_the_content_digest_leaves_the_stamp_out_and_nothing_else() -> None:
    files = debt.paper_files(_ROOT)
    assert "paper/generated/provenance.tex" not in files
    assert "paper/vernier.tex" in files and "paper/generated/macros.tex" in files
    assert set(prc.RECORDED_OUTSIDE_PAPER) <= set(files)


def test_the_stamp_and_the_content_commit_do_not_move_a_page_digest() -> None:
    a = debt.measure_pages([_page(1, "A sentence. Built from commit abc123def456.")], pdf_sha256="x", built_at="y", content_digest="z", poppler="p")
    b = debt.measure_pages(
        [_page(1, "A sentence. Built from commit 0123456789ab.", rev="0123456789ab")], pdf_sha256="x", built_at="y", content_digest="z", poppler="p"
    )
    c = debt.measure_pages([_page(1, "Another sentence. Built from commit abc123def456.")], pdf_sha256="x", built_at="y", content_digest="z", poppler="p")
    assert a["page_text_sha256"] == b["page_text_sha256"] != c["page_text_sha256"]
    assert a["stamp_rev"] == "abc123def456" and b["stamp_rev"] == "0123456789ab"


def test_a_build_whose_footers_disagree_is_refused() -> None:
    with pytest.raises(debt.DebtError, match="expected exactly one"):
        debt.footer_rev([_page(1, "x"), _page(2, "y", rev="0123456789ab")])
    with pytest.raises(debt.DebtError, match="expected exactly one"):
        debt.footer_rev(["a page with no footer\n"])


def test_the_record_holds_no_boolean() -> None:
    """A state is a word and a set of pages a list, so rule 19's lists need no entry for it."""
    assert debt.no_boolean(_stored()) == []
    assert debt.no_boolean({"a": [1, {"b": True}]}) == ["a[1].b"]


def test_the_read_block_is_a_programs_and_carries_the_measured_digests() -> None:
    stored = _stored()
    entry = json.loads((_ROOT / cov.LEDGER).read_text())["reads"][-1]["entry"]
    block = debt.read_block(_ROOT, entry, "1-2", "how")
    assert block["reader_kind"] == "program"
    assert block["pages_at_reading_size"] == [1, 2]
    assert block["page_text_sha256"] == {p: stored["measured"]["page_text_sha256"][p] for p in ("1", "2")}
    assert block["pdf_sha256"] == stored["measured"]["pdf_sha256"] and block["candidate"] == stored["measured"]["built_at"]
    with pytest.raises(debt.DebtError, match="no such entry"):
        debt.read_block(_ROOT, "D999", "1", "how")
    with pytest.raises(debt.DebtError, match="not within"):
        debt.read_block(_ROOT, entry, "1-99", "how")


def test_pages_are_parsed_and_printed_as_ranges() -> None:
    assert debt.parse_pages("9-11, 19,24", 26) == [9, 10, 11, 19, 24]
    assert debt._ranges([9, 10, 11, 19, 24]) == "9 to 11, 19, 24"
    assert debt._ranges([]) == "none"


def test_a_paper_edit_fails_the_check_until_the_account_says_it_is_of_an_earlier_paper(tmp_path: Path) -> None:
    """In a copy: one word changed in the paper, and the stored account still claiming the tree."""
    repo = tmp_path / "repo"
    subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", str(_ROOT), str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "checkout", "-q", "HEAD", "--", "paper", "docs", *prc.RECORDED_OUTSIDE_PAPER], check=True)
    for rel in (debt.RECORD, debt.RENDERED, cov.LEDGER, prc.RECORD, "docs/DECISIONS.md", "docs/PAPER-READ.md"):
        shutil.copy(_ROOT / rel, repo / rel)
    assert debt.check(repo)["problems"] == []
    tex = repo / "paper" / "vernier.tex"
    tex.write_text(tex.read_text().replace("Every limitation of this audit", "Each limitation of this audit", 1))
    problems = debt.check(repo)["problems"]
    assert len(problems) == 1 and "differs in: measurement_is" in problems[0]
    debt.write(repo, debt.build(repo, json.loads((repo / debt.RECORD).read_text())["measured"]))
    assert debt.check(repo)["problems"] == []
    assert "**The measurement is of an earlier paper.**" in (repo / debt.RENDERED).read_text()
    with pytest.raises(debt.DebtError, match="earlier paper"):
        debt.read_block(repo, json.loads((repo / cov.LEDGER).read_text())["reads"][-1]["entry"], "1", "how")
