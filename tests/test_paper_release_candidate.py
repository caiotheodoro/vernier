"""`scripts/paper_release_candidate.py` -- the page checks name what is wrong on a page, the
committed record renders to the committed document, and a paper edit makes the record stale
(D118). The PDF itself is read only by `make paper-rc`, which needs tectonic and poppler."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import build_paper_source as bps  # noqa: E402
import build_release as br  # noqa: E402
import paper_release_candidate as prc  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent
_APP = {"A": "First appendix", "B": "Second appendix"}


def _page(n: int, body: str, *, rev: str = "abc123", card: str = "ddd", number: int | None = None) -> str:
    return f"Running title          Section\n{body}\ncommit {rev} · card {card}          {n if number is None else number}\n"


def _good() -> list[str]:
    return [
        _page(1, "Title"),
        _page(2, "Table 1: a caption\nFigure 1: another"),
        _page(
            3,
            "Appendix index\n   A     4    what it holds\n   B     4    what it holds\n"
            "Table 2: the index",
        ),
        _page(
            4,
            "A    First appendix\nB    Second appendix\n"
            "  Table 1      2   one.tex    data/a.json\n  Figure 1     2   fig.tex    data/a.json\n"
            "Table 3: provenance",
        ),
    ]


def test_clean_pages_have_no_problem_and_every_page_is_stamped() -> None:
    got = prc.inspect_pages(_good(), rev="abc123", digest="ddd", appendices=_APP)
    assert got["problems"] == []
    assert [r["stamped"] for r in got["pages"]] == [True] * 4
    assert got["appendix_index"] == {"A": {"printed": 4, "heading_on": 4}, "B": {"printed": 4, "heading_on": 4}}
    assert got["provenance_pages_checked"] == 2
    assert got["pages"][1]["captions"] == ["Figure 1", "Table 1"]


@pytest.mark.parametrize(
    ("page", "old", "new", "says"),
    [
        (1, "commit abc123 · card ddd", "", "page 2: no build stamp"),
        (1, "commit abc123", "commit fff999", "page 2: footer names commit fff999"),
        (1, "card ddd", "card eee", "page 2: footer names card eee"),
        (0, "          1\n", "          7\n", "page 1: prints page number 7"),
        (1, "another", "see Table ??", "page 2: prints an unresolved reference"),
        (2, "B     4", "B     5", "appendix B: the index says page 5, the heading is on page 4"),
        (3, "B    Second appendix", "", "appendix B (Second appendix): heading not found"),
        (3, "Figure 1     2", "Figure 1     3", "Figure 1: the provenance table says page 3, the caption is on page 2"),
        (3, "Table 1      2", "Table 9      2", "Table 9: listed in the provenance table, caption not found"),
    ],
)
def test_each_defect_on_a_page_is_named(page: int, old: str, new: str, says: str) -> None:
    pages = _good()
    assert old in pages[page]
    pages[page] = pages[page].replace(old, new)
    problems = prc.inspect_pages(pages, rev="abc123", digest="ddd", appendices=_APP)["problems"]
    assert any(says in p for p in problems), problems


def test_appendix_titles_come_from_the_sections_after_appendix() -> None:
    tex = "\\section{Main}\n\\appendix\n\\section*{Appendix index}\n\\section{One \\texttt{x}}\n% \\section{no}\n\\section{Two}\n"
    assert prc.appendix_titles(tex) == {"A": "One x", "B": "Two"}
    assert prc.appendix_titles("\\section{Main}\n") == {}


def test_the_committed_paper_has_the_appendices_the_index_lists() -> None:
    tex = (_REPO / "paper" / "vernier.tex").read_text()
    titles = prc.appendix_titles(tex)
    assert len(titles) >= 7 and all(titles.values())
    index = tex.split("\\section*{Appendix index}", 1)[1].split("\\end{tabular}", 1)[0]
    assert index.count("\\pageref{app:") == len(titles)


def test_every_digest_the_paper_prints_is_the_committed_files() -> None:
    n, problems = prc.check_printed_digests(_REPO)
    assert n > 0 and problems == []


def test_a_changed_result_file_is_caught_by_the_printed_digest(tmp_path: Path) -> None:
    (tmp_path / "paper" / "generated").mkdir(parents=True)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "a.json").write_text("{}\n")
    digest = br._sha256(b"{}\n")[:16]
    row = f"\\path{{data/a.json}} & 3 & \\texttt{{{digest}}} & 1 \\\\\n"
    table = tmp_path / "paper" / "generated" / "source_digests.tex"
    table.write_text(row)
    assert prc.check_printed_digests(tmp_path) == (1, [])
    (tmp_path / "data" / "a.json").write_text("{ }\n")
    _, problems = prc.check_printed_digests(tmp_path)
    assert len(problems) == 2 and "bytes" in problems[0] and "digest" in problems[1]


def test_the_footer_card_digest_is_the_committed_cards_content_digest() -> None:
    printed = prc.stamp_macros(_REPO)["vernierCardDigest"]
    assert prc.check_card_digest(_REPO, printed) == []
    assert prc.check_card_digest(_REPO, "0" * 16) != []


def test_the_paper_says_the_footer_digest_is_not_the_file_digest() -> None:
    """The footer prints the card's content_digest; the digest table prints the file's SHA-256.
    They differ by construction, and the paper has to say so where it prints both."""
    card = json.loads((_REPO / "MEASUREMENT_CARD.json").read_text())
    file_digest = br._sha256((_REPO / "MEASUREMENT_CARD.json").read_bytes())
    assert card["content_digest"].removeprefix("sha256:") != file_digest
    tex = (_REPO / "paper" / "vernier.tex").read_text()
    assert "content\\_digest" in tex


def test_the_committed_record_renders_to_the_committed_document() -> None:
    record = _REPO / prc.RECORD
    if not record.exists():
        pytest.skip("no candidate recorded")
    rec = json.loads(record.read_text())
    assert rec["schema"] == prc.SCHEMA
    assert (_REPO / prc.RENDERED).read_text() == prc.render(rec)
    assert rec["inspection"]["problems"] == []
    assert rec["inspection"]["pages_stamped"] == rec["pdf"]["pages"] == len(rec["inspection"]["pages"])
    assert rec["actions_taken"] == {"tagged": False, "deposited": False, "uploaded": False, "version_renamed": False}


def test_the_recorded_candidate_is_an_ancestor_when_history_holds_it() -> None:
    record = _REPO / prc.RECORD
    if not record.exists():
        pytest.skip("no candidate recorded")
    commit = json.loads(record.read_text())["candidate"]["commit"]
    if not prc._git_ok(_REPO, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}"):
        pytest.skip("the candidate commit is not in this clone")
    assert prc._git_ok(_REPO, "merge-base", "--is-ancestor", commit, "HEAD")


_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
    "PATH": "/usr/bin:/bin:/usr/local/bin",
}


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=_ENV
    ).stdout.strip()


def _recorded_repo(root: Path) -> dict[str, object]:
    (root / "paper" / "generated").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "paper" / "vernier.tex").write_text("one\n")
    (root / "paper" / bps.STAMP).write_text("stamp 0\n")
    (root / "MEASUREMENT_CARD.json").write_text("{}\n")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "paper")
    commit = _git(root, "rev-parse", "HEAD")
    rec = {
        "schema": prc.SCHEMA,
        "candidate": {
            "commit": commit, "commit_date": "2026-01-02T03:04:05Z", "stamp_commit": commit,
            "stamp_printed": commit[:12], "card_digest_printed": "ddd", "claims": 1, "card_verdict": "V",
        },
        "archive": {"file": "a.tar.gz", "bytes": 1, "sha256": "s", "tar_sha256": "t", "prefix": "a"},
        "archive_files": 1,
        "pdf": {
            "file": "a.pdf", "bytes": 1, "pages": 1, "page_size": "letter", "sha256": "p", "engine": "e",
            "source_date_epoch": 0, "creation_date": "d", "fonts": 1, "fonts_embedded": 1, "font_types": ["T"],
        },
        "pdflatex_from_bbl": "not run: pdflatex is not on PATH",
        "inspection": {
            "pages": [{"page": 1, "stamped": True, "header": "", "characters": 1, "captions": []}],
            "pages_stamped": 1, "appendix_index": {}, "provenance_page_entries_checked": 0,
            "captions_found": 0, "result_file_digests_checked": 0, "problems": [],
        },
        "release_metadata": {
            "citation_cff": {"version": "v", "date_released": "d", "doi": "x"},
            "zenodo_json": {"version": "v", "publication_date": "d"},
            "version_tag": None, "check_release_metadata": "pass",
        },
        "release_bundles": None,
        "actions_taken": {"tagged": False, "deposited": False, "uploaded": False, "version_renamed": False},
    }
    (root / prc.RECORD).write_text(json.dumps(rec))
    (root / prc.RENDERED).write_text(prc.render(rec))
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "record")
    return rec


def _commit(repo: Path, rel: str, text: str) -> None:
    (repo / rel).write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"edit {rel}")


def test_check_passes_after_the_record_and_after_a_stamp_only_commit(tmp_path: Path) -> None:
    _recorded_repo(tmp_path)
    assert prc.check(tmp_path)["paper_at_head"] == "the candidate's, the build stamp aside"
    _commit(tmp_path, f"paper/{bps.STAMP}", "stamp 1\n")
    assert prc.check(tmp_path)["rendering"] == "ok"


@pytest.mark.parametrize("rel", ["paper/vernier.tex", "MEASUREMENT_CARD.json"])
def test_check_refuses_a_record_of_an_older_paper(tmp_path: Path, rel: str) -> None:
    _recorded_repo(tmp_path)
    _commit(tmp_path, rel, "two\n")
    with pytest.raises(prc.CandidateError, match="older paper"):
        prc.check(tmp_path)


def test_check_refuses_an_edited_rendering_and_an_unrelated_candidate(tmp_path: Path) -> None:
    rec = _recorded_repo(tmp_path)
    (tmp_path / prc.RENDERED).write_text(prc.render(rec) + "typed by hand\n")
    with pytest.raises(prc.CandidateError, match="not the rendering"):
        prc.check(tmp_path)
    (tmp_path / prc.RENDERED).write_text(prc.render(rec))
    _git(tmp_path, "checkout", "-q", "--orphan", "other")
    _git(tmp_path, "commit", "-q", "-m", "unrelated root")
    with pytest.raises(prc.CandidateError, match="not an ancestor"):
        prc.check(tmp_path)


# ── D130: the handoff says whether the record is current, and the paper says the Hub is behind ──

_HUB_SENTENCE = "The Hugging Face copies were published with an earlier version and have not been republished"


def test_the_paper_says_the_hub_copies_are_behind_exactly_while_the_snapshot_says_so() -> None:
    """The availability paragraph sends the reader to three Hub repositories. While the committed
    snapshot says they hold another card, lack a result file the paper reads, or serve the
    retracted figure, the paper has to say so; once none of that holds, the sentence has to go.
    Each clause of the sentence is checked against the snapshot field it rests on."""
    hub = json.loads((_REPO / "docs" / "AVAILABILITY.json").read_text())["hub"]
    other_card = hub["dataset"]["card_digest"] != hub["repo_card_digest"]
    table = (_REPO / "paper" / "generated" / "source_digests.tex").read_text()
    paper_reads = {path for path, _, _ in prc._DIGEST_ROW.findall(table)}
    missing = sorted(
        f["repo_path"] for f in hub["dataset"]["files"].values()
        if not f["on_hub"] and f["repo_path"] in paper_reads
    )
    retracted = hub["space"]["serves_retracted_manipulation_ece"]
    tex = " ".join((_REPO / "paper" / "vernier.tex").read_text().split())
    if other_card and missing and retracted:
        assert _HUB_SENTENCE in tex
        assert "their measurement card is not the one this PDF is built against" in tex
        assert "they lack result files added since" in tex
        assert "the viewer still shows the manipulation calibration figure retracted" in tex
    else:
        assert _HUB_SENTENCE not in tex, (
            "docs/AVAILABILITY.json no longer supports every clause of the paper's sentence about "
            "the Hub copies; reword or remove it"
        )


def _with_handoff(root: Path) -> None:
    (root / prc.HANDOFF).write_text(f"before\n{prc.STATUS_BEGIN}\n{prc.STATUS_END}\nafter\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "handoff")


def test_the_status_block_is_current_then_stale_and_the_check_follows_the_tree(tmp_path: Path) -> None:
    _recorded_repo(tmp_path)
    _with_handoff(tmp_path)
    with pytest.raises(prc.CandidateError, match="does not say what is true"):
        prc.check_status(tmp_path)  # an empty block says nothing
    assert "The record is current" in prc.write_status(tmp_path)
    assert prc.check_status(tmp_path) == "current"
    text = (tmp_path / prc.HANDOFF).read_text()
    assert text.startswith("before\n") and text.endswith("\nafter\n")

    _commit(tmp_path, f"paper/{bps.STAMP}", "stamp 1\n")
    assert prc.check_status(tmp_path) == "current"  # a stamp-only commit changes nothing

    _commit(tmp_path, "paper/vernier.tex", "two\n")
    with pytest.raises(prc.CandidateError, match="does not say what is true"):
        prc.check_status(tmp_path)  # the handoff still says current
    block = prc.write_status(tmp_path)
    assert "The record is stale" in block and "`paper/vernier.tex`" in block
    assert prc.check_status(tmp_path) == "stale, and the handoff says so"

    _commit(tmp_path, "MEASUREMENT_CARD.json", "{ }\n")
    with pytest.raises(prc.CandidateError, match="does not say what is true"):
        prc.check_status(tmp_path)  # stale for one file is not stale for two
    assert "`MEASUREMENT_CARD.json`" in prc.write_status(tmp_path)


def test_a_hand_edit_inside_the_block_and_a_missing_block_are_refused(tmp_path: Path) -> None:
    _recorded_repo(tmp_path)
    _with_handoff(tmp_path)
    prc.write_status(tmp_path)
    handoff = tmp_path / prc.HANDOFF
    handoff.write_text(handoff.read_text().replace("The record is current", "The record is final"))
    with pytest.raises(prc.CandidateError, match="does not say what is true"):
        prc.check_status(tmp_path)
    handoff.write_text("no block here\n")
    with pytest.raises(prc.CandidateError, match="exactly one paper-rc-status block"):
        prc.check_status(tmp_path)


def test_the_block_does_not_depend_on_which_commit_is_head(tmp_path: Path) -> None:
    _recorded_repo(tmp_path)
    _with_handoff(tmp_path)
    first = prc.write_status(tmp_path)
    _commit(tmp_path, "docs/other.md", "unrelated\n")
    assert prc.status_block(tmp_path) == first


def test_the_committed_handoff_says_what_is_true_of_the_committed_record() -> None:
    record = _REPO / prc.RECORD
    if not record.exists():
        pytest.skip("no candidate recorded")
    if prc.status_block(_REPO) is None:
        pytest.skip("the candidate commit is not in this clone")
    prc.check_status(_REPO)


def test_a_read_entry_has_to_be_a_decision_heading_and_is_rendered(tmp_path: Path) -> None:
    rec = _recorded_repo(tmp_path)
    assert "No read of this candidate's pages by eye was recorded" in prc.render(rec)
    assert "D777 records what a read of every page of this candidate found" in prc.render(
        {**rec, "page_read_entry": "D777"}
    )
    (tmp_path / "docs" / "DECISIONS.md").write_text("## D777 — a read\n\ntext mentioning D778\n")
    assert prc.read_entry_exists(tmp_path, "D777")
    assert not prc.read_entry_exists(tmp_path, "D778")
    with pytest.raises(prc.CandidateError, match="no such entry heading"):
        prc.build(tmp_path, tmp_path / "dist", "D778")


def test_the_committed_record_names_a_read_entry_that_exists() -> None:
    record = _REPO / prc.RECORD
    if not record.exists():
        pytest.skip("no candidate recorded")
    entry = json.loads(record.read_text()).get("page_read_entry")
    if entry is None:
        pytest.skip("the record names no read")
    assert prc.read_entry_exists(_REPO, entry)
