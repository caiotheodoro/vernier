"""Tests for `scripts/check_judge_independence_wording.py` (D171).

D158 took "independent" off the open judge in three sentences of the paper and D162 off a
fourth. The seventh and eighth waves' verifiers found the word still in `docs/WRITEUP.md`,
`docs/blog-vernier.md`, `space/README.md` and `.zenodo.json`. These tests hold the rule instead
of the phrases: the live tree is clean, each sentence that was removed is refused again if it
comes back, in its own file and in a new phrasing, and the qualified forms the project uses
stay allowed.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import check_judge_independence_wording as gate  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent

# The wording as it stood on `hillclimb/w8-integrated-vernier` (7a4da8d), by file, and the
# paper's sentence as it stood before D162. The verifier's nonblocking item 4 named the first
# three files; `.zenodo.json` is D169's fourth; the last two were found by running the gate.
_REMOVED: tuple[tuple[str, str], ...] = (
    ("docs/WRITEUP.md", "An independent judge lands within a point on two of three figures, on two releases a year apart."),
    ("docs/WRITEUP.md", "it is the same figure the independent judge missed by six points on both releases"),
    ("docs/blog-vernier.md", '"title":"An independent judge against Build AI\'s published figures, both releases",'),
    ("docs/blog-vernier.md", "An independent judge landing within a point on two of three figures, on two releases a year apart, is a real result."),
    ("space/README.md", "The scale shows what an independent open judge says on the same frames."),
    (
        "paper/vernier.tex",
        "Re-running an independent\nopen-weights judge costs roughly \\$9 per 10{,}000 frames on commodity GPU capacity and requires no\nproprietary API.",
    ),
    (".zenodo.json", "An independent open judge (Qwen3-VL-8B-Instruct-FP8) shows the same asymmetry (6/24 vs. 0/129; 10/33 vs. 2/120)."),
    ("scripts/generate_qwen_comparison_labels.py", "It needs the live judge's own answers, as a second, independent judge arm."),
    ("space/src/views/Hero.tsx", "            ? `Independently ${pct(naive.rate)}%.`"),
)


def test_the_live_tree_has_no_unqualified_sentence_and_no_stale_list_entry() -> None:
    findings = gate.find_findings(_ROOT)
    assert findings == [], "\n".join(f.render() for f in findings)
    assert gate.stale_list_entries(_ROOT) == []
    assert gate.main() == 0


def test_the_scan_reads_every_surface_the_wording_was_found_on() -> None:
    scoped = {p.relative_to(_ROOT).as_posix() for p in gate.scoped_files(_ROOT)}
    for rel in {rel for rel, _ in _REMOVED} | {"README.md", "CITATION.cff", "llms.txt", "docs/HANDOFF.md", "docs/DATASET_CARD.md"}:
        assert rel in scoped, rel
    # Frozen files are never edited, so a finding in one could not be fixed; they are not read.
    for rel in ("docs/PRE-REGISTRATION.md", "docs/PREREG-V2.md", "docs/RUBRIC.md", "docs/DECISIONS.md"):
        assert rel not in scoped, rel
    assert not any(rel.startswith(("docs/archive/", "docs/observations/", "docs/private/")) for rel in scoped)


@pytest.mark.parametrize(("rel", "sentence"), _REMOVED)
def test_each_removed_sentence_is_refused_alone(rel: str, sentence: str) -> None:
    assert gate.scan_text(sentence, rel), sentence


@pytest.mark.parametrize(("rel", "sentence"), _REMOVED)
def test_each_removed_sentence_is_refused_if_it_returns_to_its_file(rel: str, sentence: str) -> None:
    """The mutation the gate exists for: the old sentence appended to the file as it is now."""
    text = (_ROOT / rel).read_text()
    assert gate.scan_text(text, rel) == []
    mutated = text.rstrip("\n") + "\n\n" + sentence + "\n"
    found = gate.scan_text(mutated, rel)
    assert len(found) == 1, [f.render() for f in found]
    assert found[0].line > text.count("\n")


@pytest.mark.parametrize(
    "sentence",
    [
        # Phrasings no list of exact phrases held.
        "Our independent Qwen3-VL run agrees with the published table.",
        "An independent VLM reproduces two of the three figures.",
        "The open judge is independent of the vendor's, and agrees.",
        "The two judges are independent, so their agreement is evidence.",
        "The open judge errs independently of the vendor's judge.",
        "Qwen3-VL gives an independent confirmation of the manipulation rate.",
        "A second, independent, open-weights judge shows the same asymmetry.",
        "The judge arms are two independent opinions on each frame.",
        "Independently, the open-weights model lands within a point.",
        "<h1>Independently 91.3%.</h1>",
        # A negation elsewhere in the sentence qualifies nothing.
        "No interval was published, and an independent judge agrees with the figure anyway.",
        "An independent open-weights judge costs little and requires no proprietary API.",
    ],
)
def test_unqualified_phrasings_are_refused(sentence: str) -> None:
    assert gate.classify(sentence) is not None, sentence


@pytest.mark.parametrize(
    "sentence",
    [
        # The qualified forms the project uses.
        "A second, open judge shows the same asymmetry on the same frames, which is not independent evidence.",
        "The two judge arms are not two independent opinions.",
        "The two judges are not two independent readings.",
        "If the two judges erred independently given the rater's label, fewer frames would be shared.",
        "For the open judge the same test does not reject independence.",
        "On active manipulation, independence of the two judges given the rater's label is rejected.",
        "It is the table re-run with an open judge, and is not a second independent reading of the frames.",
        "A panel whose errors correlate buys less than three independent opinions from its judges.",
        # "Independent" said of something that is not a judge.
        "Generalisation requires a second independent rater on the gold frames, not a model judge.",
        "Their 10,000 frames are not 10,000 independent observations.",
        "An independent re-run at a different seed reproduced the structure.",
        "vernier is an independent measurement of that claim.",
        "Has independent validation of a VLM quality judge on egocentric video already been published?",
        "No published work takes a statistic produced by a VLM judge, collects independent human gold, and re-estimates it.",
        "The open judge was run on 10,000 independent redraws of each arm.",
    ],
)
def test_qualified_and_unrelated_sentences_pass(sentence: str) -> None:
    assert gate.classify(sentence) is None, sentence


def test_a_finding_names_its_file_line_and_rule() -> None:
    text = "First line.\n\nThe result holds.\nAn independent judge agrees with it.\n"
    (finding,) = gate.scan_text(text, "docs/X.md")
    assert (finding.path, finding.line, finding.rule) == ("docs/X.md", 4, "independent in front of a judge")
    assert finding.render().startswith("docs/X.md:4: [independent in front of a judge] ")


def test_a_qualification_in_the_next_sentence_does_not_cover_the_one_before() -> None:
    text = "An independent judge agrees with the table. That is not independent evidence.\n"
    assert len(gate.scan_text(text, "docs/X.md")) == 1


def test_an_allowed_fragment_passes_only_in_its_own_file(monkeypatch: pytest.MonkeyPatch) -> None:
    sentence = "The judges are independent within each stratum under the null."
    assert gate.scan_text(sentence, "docs/X.md")
    monkeypatch.setattr(gate, "_ALLOWED", (("docs/X.md", "judges are independent within each stratum", "a null hypothesis"),))
    assert gate.scan_text(sentence, "docs/X.md") == []
    assert gate.scan_text(sentence, "docs/Y.md")


def test_a_refused_fragment_fails_despite_its_negation(monkeypatch: pytest.MonkeyPatch) -> None:
    sentence = "The table does not stand alone because an independent judge agrees too."
    assert gate.scan_text(sentence, "docs/X.md") == []
    monkeypatch.setattr(gate, "_REFUSED_ANYWAY", (("docs/X.md", "an independent judge agrees too", "the negation is of something else"),))
    assert len(gate.scan_text(sentence, "docs/X.md")) == 1


def test_a_list_entry_that_matches_nothing_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "X.md").write_text("The judges were compared\nunder the null.\n")
    monkeypatch.setattr(gate, "_ALLOWED", (("docs/X.md", "compared under the null", "wrapped across a line"),))
    monkeypatch.setattr(gate, "_REFUSED_ANYWAY", ())
    assert gate.stale_list_entries(tmp_path) == []
    monkeypatch.setattr(gate, "_ALLOWED", (("docs/X.md", "a sentence that was rewritten", "r"), ("docs/GONE.md", "x", "r")))
    assert len(gate.stale_list_entries(tmp_path)) == 2
    monkeypatch.setattr(gate, "_REPO_ROOT", tmp_path)
    assert gate.main() == 1
    assert "2 stale list entr" in capsys.readouterr().err


def test_main_fails_on_a_tree_with_the_old_sentence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "WRITEUP.md").write_text("An independent judge lands within a point.\n")
    (tmp_path / "docs" / "DECISIONS.md").write_text("The paper stops calling it an independent judge.\n")
    monkeypatch.setattr(gate, "_REPO_ROOT", tmp_path)
    monkeypatch.setattr(gate, "_ALLOWED", ())
    assert gate.main() == 1
    err = capsys.readouterr().err
    assert "docs/WRITEUP.md:1:" in err and "DECISIONS" not in err.split("check-judge-wording:")[0]


def test_every_allowed_entry_carries_a_reason_and_is_still_a_match() -> None:
    for rel, fragment, reason in gate._ALLOWED:
        assert reason.strip(), (rel, fragment)
        text = (_ROOT / rel).read_text()
        # Without the entry the sentence is a finding: an entry that excuses nothing is noise.
        # (Counted, not searched for: a finding prints the first 300 characters of its sentence.)
        assert len(_findings_without(text, rel, fragment)) == len(gate.scan_text(text, rel)) + 1, (rel, fragment)


def _findings_without(text: str, rel: str, fragment: str) -> list[gate.Finding]:
    saved = gate._ALLOWED
    gate._ALLOWED = tuple(entry for entry in saved if (entry[0], entry[1]) != (rel, fragment))
    try:
        return gate.scan_text(text, rel)
    finally:
        gate._ALLOWED = saved


def test_the_replacements_say_what_the_second_judge_is_not() -> None:
    """The sentences that replaced the removed ones qualify the second judge where it is
    introduced, and name the file and the entries the qualification rests on."""

    def flat(rel: str) -> str:
        return re.sub(r"\s+", " ", (_ROOT / rel).read_text())

    writeup = flat("docs/WRITEUP.md")
    assert "It is not a second independent reading of the frames" in writeup
    assert "(`data/judge_error_dependence_posthoc.json`, `docs/DECISIONS.md` D158 and D162, post hoc;" in writeup
    assert "whether that overlap is more than chance is not settled there" in writeup
    blog = flat("docs/blog-vernier.md")
    assert "It is not a second independent reading of the frames" in blog
    assert "(`data/judge_error_dependence_posthoc.json`, decisions D158 and D162, computed post hoc;" in blog
    assert "whether that overlap is more than chance is not settled there" in blog
    description = json.loads((_ROOT / ".zenodo.json").read_text())["description"]
    assert "on the same frames against the same rater, which is not independent evidence" in description
    # The deposit description says of the open judge what the paper's abstract says of it.
    assert "on the same frames against the same rater, which is not independent" in flat("paper/vernier.tex")
    assert "independent" not in flat("space/README.md").split("## ")[0].split("shows three things at once")[1].split(".")[0]
    hero = flat("space/src/views/Hero.tsx")
    assert "`Open judge ${pct(naive.rate)}%.`" in hero and '"No open-judge run here."' in hero
    assert "Independently" not in hero


def test_the_overlap_the_replacements_assert_is_what_the_artifact_holds() -> None:
    """WRITEUP and the blog say some of the two judges' over-calls are on the same frames and
    that whether the overlap is more than chance is not settled. No figure is printed; both
    halves are held to the file: shared over-call frames exist on each task, and (D162) no
    over-call test rejects independence after Holm's correction."""
    payload = json.loads((_ROOT / "data" / "judge_error_dependence_posthoc.json").read_text())
    rows = _overcall_rows(payload)
    assert {task for task, _, _ in rows} == {"hand_ge1", "manipulation"}
    for task, shared, open_total in rows:
        assert 0 < shared <= open_total, (task, shared, open_total)
    survivors = payload["audit"]["multiplicity"]["below_alpha_after_holm"]
    assert not [name for name in survivors if "overcalls" in name], survivors
    assert not payload["summary"]["independence_rejected_on_every_test"]
    assert not payload["summary"]["independence_rejected_on_no_test"]


def _overcall_rows(payload: dict[str, Any]) -> list[tuple[str, int, int]]:
    rows: list[tuple[str, int, int]] = []
    for task, block in payload["error_dependence"].items():
        over = block["overcalls_given_rater_negative"]
        shared = int(over["both_judges_wrong"])
        rows.append((task, shared, shared + int(over["open_only_wrong"])))
    return rows
