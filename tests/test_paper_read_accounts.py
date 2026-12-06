"""The paper's page accounts as a record of the close order and a gate of `make validate` (D217):
stale records are refused or say they are stale, and no wording lets a program's read pass
for a person's. Attacks run in a copy; the tree is not written."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import build_paper_source as bps  # noqa: E402
import close_chain as cc  # noqa: E402
import paper_rc_reconcile as rec  # noqa: E402
import paper_read_coverage as cov  # noqa: E402
import paper_read_debt as debt  # noqa: E402
import paper_release_candidate as prc  # noqa: E402

# The merge of the thirteenth wave's paper lane: its four records are of the candidate before
# the one this tree holds (7605de7, one page fewer). Real stale records, not invented ones.
EARLIER = "8e573ed"
GENERATED = (*cc.PAPER_CANDIDATE, *cc.PAPER_ACCOUNTS)


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def _has(rev: str) -> bool:
    return subprocess.run(["git", "-C", str(_REPO), "cat-file", "-e", f"{rev}^{{commit}}"], capture_output=True, check=False).returncode == 0


@pytest.fixture(scope="module")
def template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A clone holding the paper, docs/ and the files the accounts read, as they are in the
    working tree, committed on top of HEAD so that `changed_since` reads them."""
    if prc.status_block(_REPO) is None:
        pytest.skip("the candidate commit is not in this clone")
    repo = tmp_path_factory.mktemp("accounts") / "template"
    subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", str(_REPO), str(repo)], check=True)
    paths = ["paper", "docs", "Makefile", "space/README.md", *prc.RECORDED_OUTSIDE_PAPER]
    _git(repo, "checkout", "-q", "HEAD", "--", *paths)
    for rel in _git(_REPO, "ls-files", "--", *paths).splitlines():
        if (_REPO / rel).is_file():
            shutil.copy(_REPO / rel, repo / rel)
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-am", "the working tree")
    return repo


@pytest.fixture
def copy(template: Path, tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    subprocess.run(["git", "clone", "-q", "--shared", str(template), str(repo)], check=True, env={"GIT_LFS_SKIP_SMUDGE": "1", "PATH": "/usr/bin:/bin"})
    return repo


def _commit(repo: Path, message: str) -> None:
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-am", message)


def _rerender(repo: Path) -> None:
    """What `make paper-read-accounts` runs, in its order."""
    prc.write_status(repo)
    cov.write(repo, cov.build(repo, cov.stored_measurements(cov._load(repo, cov.RECORD).get("measured"))))
    debt.write(repo, debt.build(repo, cov._load(repo, debt.RECORD)["measured"]))
    rec.write(repo, rec.build(repo))


def _put_back(repo: Path, *rels: str) -> None:
    for rel in rels:
        (repo / rel).write_text(_git(_REPO, "show", f"{EARLIER}:{rel}"))


def _edit_json(repo: Path, rel: str, change: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    got: dict[str, Any] = json.loads((repo / rel).read_text())
    change(got)
    (repo / rel).write_text(json.dumps(got, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    return got


def _problems(repo: Path) -> list[str]:
    return list(rec.accounts(repo, close=True)["problems"])


# --- the gate, as it stands -----------------------------------------------------------------------


def test_the_gate_passes_on_the_tree_and_its_line_gives_two_counts_and_no_sum() -> None:
    if prc.status_block(_REPO) is None:
        pytest.skip("the candidate commit is not in this clone")
    got = rec.accounts(_REPO, close=True)
    assert got["problems"] == [] and got["compared"] == "yes"
    built = rec.build(_REPO)
    for key in ("reads_of_the_candidate_records_pages", "reads_of_the_pages_of_the_measured_paper"):
        side = built[key]
        assert f"{side['pages']} pages, a program has read {len(side['a_program']['read'])}, a person {len(side['a_person']['read'])}" in got["line"]
    if not built["attestations_by_a_person_in_the_ledger"]:
        assert got["line"].count(", a person 0") == 2
    assert rec.conflations(got["line"]) == []
    assert len(got["line"]) <= 260, "close-chain status prints the last 260 characters' worth; the person's count must not be cut off"


def test_the_copy_is_the_tree_and_passes(copy: Path) -> None:
    assert _problems(copy) == []


def test_a_clone_that_cannot_compare_says_so_and_a_close_refuses_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prc, "status_block", lambda repo: None)
    quiet = rec.accounts(_REPO)
    assert quiet == {"compared": "no", "problems": [], "line": rec.NOT_COMPARED}
    assert "not compared" in quiet["line"] and "read" not in quiet["line"].replace("page accounts", "")
    closed = rec.accounts(_REPO, close=True)
    assert closed["compared"] == "no" and len(closed["problems"]) == 1 and "a close is not made on that" in closed["problems"][0]


# --- stale records --------------------------------------------------------------------------------

_needs_earlier = pytest.mark.skipif(not _has(EARLIER), reason=f"{EARLIER} is not in this clone")


@_needs_earlier
@pytest.mark.parametrize(
    ("rels", "wants"),
    [
        ((rec.RECORD, rec.RENDERED), (f"{rec.RECORD} is not what the committed records give now",)),
        ((cov.RECORD, cov.RENDERED), ("make check-paper-read-coverage:", f"{cov.RECORD} names a candidate record that is not {prc.RECORD}'s")),
        ((debt.RECORD, debt.RENDERED), ("make check-paper-read-debt:", f"{debt.RECORD} names a candidate record that is not {prc.RECORD}'s")),
        (cc.PAPER_CANDIDATE, ("make check-paper-rc-status:", "names a candidate record that is not")),
        (GENERATED, ("make check-paper-rc-status:",)),
    ],
    ids=["reconciliation", "coverage", "debt", "candidate-record", "all-four-and-not-the-handoff"],
)
def test_an_earlier_candidates_record_put_back_is_refused(copy: Path, rels: tuple[str, ...], wants: tuple[str, ...]) -> None:
    _put_back(copy, *rels)
    problems = _problems(copy)
    for want in wants:
        assert any(want in p for p in problems), (want, problems)


@_needs_earlier
def test_the_earlier_set_rerendered_is_accepted_only_as_stale_and_keeps_the_two_papers_apart(copy: Path) -> None:
    """Every record of the earlier candidate, with the phase run on them: honest, and it says stale."""
    _put_back(copy, *GENERATED)
    _rerender(copy)
    got = rec.accounts(copy, close=True)
    assert got["problems"] == []
    built = json.loads((copy / rec.RECORD).read_text())
    assert built["candidate_record"]["state"] == rec.STALE and built["candidate_record"]["paper_files_changed_since"]
    assert f" {rec.STALE}: " in got["line"]
    # that lane measured the merged paper while its record was of the one before: the two counts
    # are of two papers, and the line names both and merges neither
    record_side, tree_side = built["reads_of_the_candidate_records_pages"], built["reads_of_the_pages_of_the_measured_paper"]
    assert record_side["pages"] != tree_side["pages"]
    assert f"{record_side['pages']} pages" in got["line"] and f"{tree_side['pages']} pages" in got["line"]
    assert record_side["a_person"]["read"] == [] and tree_side["a_person"]["read"] == []
    page = (copy / rec.RENDERED).read_text()
    assert "**It is stale.**" in page and rec.NO_PERSON in page and "Changed since:" in page
    assert "is stale" in prc._split_handoff((copy / prc.HANDOFF).read_text())[1]


def test_a_paper_edit_committed_and_nothing_rerendered_is_refused_by_every_check(copy: Path) -> None:
    tex = copy / "paper" / "vernier.tex"
    tex.write_text(tex.read_text().replace("Every limitation of this audit", "Each limitation of this audit", 1))
    _commit(copy, "a paper edit")
    problems = _problems(copy)
    # the coverage file counts reads of the record's own pages and is not moved by the edit
    for want in ("make check-paper-rc-status:", "make check-paper-read-debt:", "make check-paper-rc-reconcile:"):
        assert any(p.startswith(want) for p in problems), (want, problems)


def test_after_a_paper_edit_the_phase_makes_every_file_say_stale_and_a_hand_edit_back_is_refused(copy: Path) -> None:
    tex = copy / "paper" / "vernier.tex"
    tex.write_text(tex.read_text().replace("Every limitation of this audit", "Each limitation of this audit", 1))
    _commit(copy, "a paper edit")
    _rerender(copy)
    got = rec.accounts(copy, close=True)
    assert got["problems"] == []
    assert f" {rec.STALE}: " in got["line"] and debt.OF_AN_EARLIER_PAPER in got["line"]
    built = json.loads((copy / rec.RECORD).read_text())
    assert built["candidate_record"]["paper_files_changed_since"] == ["paper/vernier.tex"]
    assert built["if_the_record_were_rebuilt_now"]["program_side"].startswith("unknown until")
    assert "no person has read any page" in built["if_the_record_were_rebuilt_now"]["person_side"]
    page = copy / rec.RENDERED
    honest = page.read_text()
    page.write_text(honest.replace("**It is stale.**", "**It is current.**"))
    assert any(f"{rec.RENDERED} is not the rendering" in p for p in _problems(copy))
    page.write_text(honest)
    _edit_json(copy, rec.RECORD, lambda r: r["candidate_record"].update(state=rec.CURRENT, paper_files_changed_since=[]))
    page.write_text(rec.render(json.loads((copy / rec.RECORD).read_text())))
    assert any(f"{rec.RECORD} is not what the committed records give now" in p for p in _problems(copy))


def test_a_paper_edit_not_yet_committed_is_seen_by_the_page_account(copy: Path) -> None:
    tex = copy / "paper" / "vernier.tex"
    tex.write_text(tex.read_text().replace("Every limitation of this audit", "Each limitation of this audit", 1))
    problems = _problems(copy)
    assert any(p.startswith("make check-paper-read-debt:") and "measurement_is" in p for p in problems), problems
    assert any(p.startswith("make check-paper-rc-reconcile:") for p in problems), problems


def test_what_a_close_writes_leaves_the_accounts_standing(copy: Path) -> None:
    """The record's two tolerances, held to the code: the stamp and the run record's status block."""
    stamp = copy / cc.STAMP
    stamp.write_text(re.sub(r"[0-9a-f]{12}", "0123456789ab", stamp.read_text()))
    handoff = copy / cc.HANDOFF
    text = handoff.read_text()
    begin, end = text.index("<!-- ci-runs-status:begin"), text.index("<!-- ci-runs-status:end -->")
    handoff.write_text(text[: text.index("\n", begin) + 1] + "The record is of another head now.\n" + text[end:])
    (copy / cc.RUN_RECORD[0]).write_text("{}\n")
    (copy / cc.ABSENCE).write_text("{}\n")
    _commit(copy, "what a close writes")
    assert stamp.read_text() != (_REPO / cc.STAMP).read_text()
    assert _problems(copy) == []


def test_a_ledger_that_lost_a_programs_read_is_refused_and_rerendered_counts_fewer_for_the_program_only(copy: Path) -> None:
    before = json.loads((copy / rec.RECORD).read_text())
    dropped = _edit_json(copy, cov.LEDGER, lambda led: led["reads"].pop())
    assert all(r["reader_kind"] == "program" for r in dropped["reads"])
    problems = _problems(copy)
    assert any("make check-paper-read-coverage:" in p for p in problems) and any("make check-paper-rc-reconcile:" in p for p in problems), problems
    _rerender(copy)
    after = json.loads((copy / rec.RECORD).read_text())
    key = "reads_of_the_pages_of_the_measured_paper"
    lost = sorted(set(before[key]["a_program"]["read"]) - set(after[key]["a_program"]["read"]))
    assert lost, "the last read in the ledger is the only read of some page; if it no longer is, drop another"
    assert after[key]["a_program"]["not_read"] == lost
    assert after[key]["a_person"] == before[key]["a_person"]
    assert after["if_the_record_were_rebuilt_now"]["pages_a_program_would_have_to_read_first"] == lost
    assert "would have no read behind them" in after["if_the_record_were_rebuilt_now"]["program_side"]
    # the copy's decision log still holds the dropped read's entry, so the rerendered set is honest
    assert _problems(copy) == []


def _person_kind(led: dict[str, Any]) -> None:
    led["reads"][-1]["reader_kind"] = "person"


def _forged_attestation(led: dict[str, Any]) -> None:
    read = led["reads"][-1]
    led["reads_by_a_person"] = [
        {"name": "A. Person", "date": "2026-12-01", "pdf_sha256": read["pdf_sha256"], "pages": read["pages_at_reading_size"],
         "decision_entry": read["entry"], "statement": "I read these pages."}
    ]  # fmt: skip
    read["reader_kind"] = "person"


def _attestation_without_a_statement(led: dict[str, Any]) -> None:
    _forged_attestation(led)
    del led["reads_by_a_person"][0]["statement"]


@pytest.mark.parametrize(
    ("change", "want"),
    [
        (_person_kind, "is said to be a person's and reads_by_a_person holds no attestation of it"),
        (_forged_attestation, "does not contain both the person's name and the"),
        (_attestation_without_a_statement, "lacks statement"),
    ],
    ids=["a-read-relabelled", "an-attestation-the-entry-does-not-hold", "an-attestation-without-a-statement"],
)
def test_a_ledger_that_turns_a_programs_read_into_a_persons_is_refused_and_cannot_be_rerendered(
    copy: Path, change: Callable[[dict[str, Any]], None], want: str
) -> None:
    _edit_json(copy, cov.LEDGER, change)
    with pytest.raises(rec.ReconcileError, match=re.escape(want)):
        rec.accounts(copy, close=True)
    with pytest.raises((rec.ReconcileError, cov.CoverageError)):
        _rerender(copy)


def test_counts_of_a_persons_reads_typed_into_the_generated_files_are_refused(copy: Path) -> None:
    pages = json.loads((copy / rec.RECORD).read_text())["reads_of_the_candidate_records_pages"]["pages"]

    def all_read(r: dict[str, Any]) -> None:
        for key in ("reads_of_the_candidate_records_pages", "reads_of_the_pages_of_the_measured_paper"):
            r[key]["a_person"] = {"read": list(range(1, pages + 1)), "not_read": []}
        r["attestations_by_a_person_in_the_ledger"] = 1

    typed = _edit_json(copy, rec.RECORD, all_read)
    (copy / rec.RENDERED).write_text(rec.render(typed))
    assert rec.NO_PERSON not in (copy / rec.RENDERED).read_text()
    problems = _problems(copy)
    assert any(f"{rec.RECORD} is not what the committed records give now" in p for p in problems)
    assert any(f"{rec.RENDERED}: does not carry the sentence" in p for p in problems)

    shutil.copy(_REPO / rec.RECORD, copy / rec.RECORD)
    shutil.copy(_REPO / rec.RENDERED, copy / rec.RENDERED)
    typed = _edit_json(copy, cov.RECORD, lambda r: r["summary"].update(pages_read_at_reading_size_by_a_person=pages))
    (copy / cov.RENDERED).write_text(cov.render(typed))
    problems = _problems(copy)
    assert any("make check-paper-read-coverage:" in p for p in problems)
    assert any("does not count the record's pages as the ledger gives them now" in p for p in problems)


def test_a_generated_page_or_the_handoff_reworded_towards_a_persons_read_is_refused(copy: Path) -> None:
    page = copy / rec.RENDERED
    honest = page.read_text()
    page.write_text(honest.replace(f"**{rec.NO_PERSON} of either, and no count of a program's reads above says otherwise.**", "**Every page has been read.**"))
    problems = _problems(copy)
    assert any("does not carry the sentence" in p for p in problems) and any("speaks of a read that is not a program's" in p for p in problems), problems
    page.write_text(honest)

    handoff = copy / prc.HANDOFF
    text = handoff.read_text()
    handoff.write_text(text.replace("**The record is current:**", "**The record is current and was read by its authors:**"))
    assert text != handoff.read_text()
    problems = _problems(copy)
    assert any(p.startswith("make check-paper-rc-status:") for p in problems) and any("status block" in p and "speaks of a read" in p for p in problems), problems
    handoff.write_text(text)

    chain = copy / rec.CLOSE_PAGE
    chain.write_text(chain.read_text() + "\nThe paper was signed off before the close.\n")
    assert any(p.startswith(f"make check-paper-rc-reconcile: {rec.CLOSE_PAGE}:") for p in _problems(copy))


# --- wording --------------------------------------------------------------------------------------

CAUGHT = [
    # a denial of something else after the claim is not a denial of the read
    "The author has read every page and found no defect.",
    "Every page was read by a person, and nothing was changed.",
    "Read by eye, not by a program.",
    # the double negative
    "- Pages no person has read: **0 of 27**.",
    "Pages not read by a person: none.",
    # a read with no reader named
    "All 27 pages have been read.",
    "The candidate was read before the close.",
    "Every page of the paper is fully read.",
    # other words for a read that is not a program's
    "The pages were reviewed by the authors.",
    "Each page was checked by hand.",
    "The PDF was manually reviewed.",
    "A human-verified copy of the candidate is on file.",
    "The paper has an author sign-off.",
    "The owner has read the candidate.",
    "Pages 1 to 27 were visually inspected.",
    "The co-authors read all 27 pages.",
    "- Pages read at reading size by a person: **27 of 27**.",
    "Its authors have read it.",
]

PASSES = [
    "No person has read any page of this candidate, and nothing here says one has.",
    "- Pages read at reading size by a person: **0 of 26**.",
    "- Pages no person has read: **27 of 27** (1 to 27).",
    "A person's read enters the ledger only as that person's attestation.",
    "Naming an entry is not a person's read.",
    "No step of the order stands for a person's read.",
    "- Pages a program has read at reading size: **27 of 27** (1 to 27).",
    "Every page has been read by a program.",
    "All 27 pages were read at reading size by a program; no page was read by a person.",
    "paper read accounts: candidate record 41e3b2f3cd45 current: 27 pages, a program has read 27, a person 0",
    "It reads no page; a rebuild of the candidate belongs to `content`.",
    "The pages in the record are not this commit's until `make paper-rc` is rerun and the pages are read again.",
    "Whether a listed defect is corrected is the author's.",
]

# Declared limits. The scan is over words in one sentence. Each of these says or suggests that
# a person has read the paper and is not caught; the test holds that they are still not, so a
# change that catches one moves it to CAUGHT, and nobody takes the scan for more than it is.
NOT_SEEN = [
    "No delay was needed: the author has read every page.",  # an unrelated denial before the claim
    "Caio went through all 27 pages on Tuesday.",  # a name, no word for the kind of reader
    "All 27 pages have a reader.",  # no verb of reading
    "The read of the pages is complete.",  # a noun, no reader, no count
    "Nothing is left to read. The author did that.",  # the claim split over two sentences
]


@pytest.mark.parametrize("sentence", CAUGHT)
def test_a_sentence_that_lets_a_read_pass_for_a_persons_is_caught(sentence: str) -> None:
    assert rec.conflations(f"Before, a program read page 3.\n\n{sentence}\n\nAfter, a program read page 4.") == [sentence]


@pytest.mark.parametrize("sentence", PASSES)
def test_a_denial_a_count_of_none_a_programs_read_and_a_rule_pass(sentence: str) -> None:
    assert rec.conflations(sentence) == []


@pytest.mark.parametrize("sentence", NOT_SEEN)
def test_the_sentences_the_scan_is_declared_not_to_see_are_still_not_seen(sentence: str) -> None:
    assert rec.conflations(sentence) == []


def test_a_hyphenated_artifact_name_is_not_a_person_read_claim() -> None:
    artifact = "`docs/PAPER-PERSON-READ-OWNER-PACKET.json` is the packet's file name."
    claim = "The packet was person-read before publication."
    assert rec.conflations(artifact) == []
    assert rec.conflations(claim) == [claim]


def test_the_scan_reads_the_close_page_and_the_help_lines_of_both_new_targets() -> None:
    texts = rec.scanned_texts(_REPO)
    assert rec.CLOSE_PAGE in texts
    assert "Makefile (paper-read-accounts)" in texts and "Makefile (check-paper-read-accounts)" in texts
    for rel, text in texts.items():
        assert rec.conflations(text) == [], rel


# --- the close order ------------------------------------------------------------------------------


def test_the_record_names_the_files_the_checks_read_and_write() -> None:
    record = cc.BY_RECORD["paper-read-accounts"]
    assert set(record.files) == {cov.RECORD, cov.RENDERED, debt.RECORD, debt.RENDERED, rec.RECORD, rec.RENDERED}
    assert cc.PAPER_CANDIDATE == (prc.RECORD, prc.RENDERED) and cc.PAPER_LEDGER == cov.LEDGER
    assert cc.PAPER_RECORDED_OUTSIDE == tuple(prc.RECORDED_OUTSIDE_PAPER)
    assert cc.STAMP == f"paper/{bps.STAMP}" and cc.HANDOFF == prc.HANDOFF and cc.DOC == rec.CLOSE_PAGE
    # every file a listed defect is looked for in is a path the record reads
    ledger = json.loads((_REPO / cov.LEDGER).read_text())
    named = {f for d in ledger["defects"] for f in [*(d.get("check") or {}).get("files", []), *filter(None, [(d.get("check") or {}).get("file")])]}
    assert named, "the ledger names no file; the list below is then unsupported"
    for rel in sorted(named) + [prc.RECORD, cov.LEDGER, "Makefile", "docs/DECISIONS.md", "docs/PAPER-READ.md"]:
        assert cc.hits(record, rel), rel
    assert {f for f in named if not f.startswith("paper/")} == set(cc.PAPER_DEFECT_DOCUMENTS)
    for rel in (cc.STAMP_LINE, cc.HANDOFF_BLOCK, *cc.RUN_RECORD_AT_CLOSE, cc.ABSENCE, *cc.LEDGER):
        assert not cc.hits(record, rel), rel


def test_the_phase_is_the_make_target_and_writes_what_the_target_writes() -> None:
    makefile = (_REPO / "Makefile").read_text()
    phase = cc.PAPER_ACCOUNTS_PHASE
    assert phase.command == "make paper-read-accounts"
    recipe = makefile.split("\npaper-read-accounts:", 1)[1].split("\n\n", 1)[0].splitlines()[1:]
    assert [line.strip() for line in recipe] == [
        "python3 scripts/paper_release_candidate.py --status",
        "python3 scripts/paper_read_coverage.py --render",
        "python3 scripts/paper_read_debt.py --render",
        "python3 scripts/paper_rc_reconcile.py",
    ]
    assert set(phase.writes) == {cc.PAPER_STATUS_BLOCK, *cc.PAPER_ACCOUNTS}
    keys = [p.key for p in cc.ORDER]
    assert keys.index("content") < keys.index(phase.key) < keys.index("removal-patch") < keys.index("privacy-absence")
    assert "person's read" in phase.what and rec.conflations(phase.what) == []


def test_validate_and_the_closed_head_ask_the_gate_and_every_later_phase_needs_the_record() -> None:
    makefile = (_REPO / "Makefile").read_text()
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:")).split("##")[0].split()
    assert "check-paper-read-accounts" in validate and "check-paper-rc-status" in validate
    recipe = makefile.split("\ncheck-paper-read-accounts:", 1)[1].split("\n\n", 1)[0].splitlines()[1]
    assert recipe.strip() == "python3 scripts/paper_rc_reconcile.py --accounts $(if $(CLOSE),--close)"
    assert "paper-read-accounts" in cc.VALIDATE_HELD
    assert cc.BY_RECORD["paper-read-accounts"].gate == "make check-paper-read-accounts CLOSE=1"
    # Integration (D221): two branches each made their check the last of the closed head's; the witness of D216 is last,
    # this one is asked before it. The check is still required among the closed head's.
    assert "&& make check-paper-read-accounts CLOSE=1 &&" in cc.CLOSED.command
    for key in ("privacy-absence", "push-2", "push-3", "closed"):
        assert "paper-read-accounts" in next(p for p in cc.ORDER if p.key == key).requires, key


def test_a_page_account_that_does_not_stand_makes_its_phase_the_next_one() -> None:
    stale: dict[str, list[str]] = {key: [] for key in cc.ALL_RECORDS}
    stale["paper-read-accounts"] = ["the gate refused"]
    stale["paper-stamp"] = ["behind"]
    got = cc.next_phase(stale)
    assert got is not None and got.key == "paper-read-accounts"
    impact = cc.impact(["paper/vernier.tex"])
    assert "paper-read-accounts" in impact["stale_directly"] and impact["redo"][0] == "paper-read-accounts"
    assert "paper-read-accounts" in cc.impact([cov.LEDGER])["redo"]
    assert "paper-read-accounts" not in cc.impact([cc.STAMP_LINE, cc.HANDOFF_BLOCK])["stale"]
