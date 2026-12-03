"""What the read of the pages by eye corrected stays corrected (docs/PAPER-READ.md).

Each test holds one sentence of `paper/vernier.tex` to the committed thing it depends on. None
of them reads a PDF or needs a TeX engine.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_PAPER = _ROOT / "paper" / "vernier.tex"
_VARIANCE = _ROOT / "paper" / "generated" / "ppi_variance.tex"


def _prose() -> str:
    return re.sub(r"\s+", " ", _PAPER.read_text())


def _unlabelled_shares(arm: str) -> list[float]:
    """100 minus the `gold %` cell of every row of the generated variance table for one arm."""
    shares = []
    for line in _VARIANCE.read_text().splitlines():
        cells = [c.strip() for c in line.rstrip("\\ ").split("&")]
        if len(cells) == 9 and cells[0].startswith(arm):
            shares.append(100.0 - float(cells[-1]))
    assert len(shares) == 6, (arm, shares)
    return shares


def test_the_unlabelled_variance_share_the_prose_states_is_the_generated_tables() -> None:
    """The section and the caption said "under 1%"; two vendor rows of the table are above it."""
    prose = _prose()
    section = re.search(r"collapsing the iid unlabelled variance term to under (\d+)\\% of total variance", prose)
    caption = re.search(r"iid unlabelled variance share from (\d+)--(\d+)\\% to under (\d+)\\%", prose)
    assert section and caption
    vendor, open_judge = _unlabelled_shares("vendor"), _unlabelled_shares("open")
    for bound in (int(section.group(1)), int(caption.group(3))):
        assert max(vendor) < bound, (vendor, bound)
        # the smallest whole percent that is true, so the sentence does not understate either
        assert max(vendor) >= bound - 1, (vendor, bound)
    assert round(min(open_judge)) == int(caption.group(1))
    assert round(max(open_judge)) == int(caption.group(2))


def test_no_sentence_offers_the_open_judge_as_independent_or_corroborating() -> None:
    """D158 removed three; the read found the recommendation and the conclusion."""
    prose = _prose()
    assert not re.search(r"independent\s+open", prose)
    assert "corroborated by an open-weights judge" not in prose
    conclusion = prose[prose.index("\\label{sec:conclusion}") :]
    assert "not independent evidence" in conclusion[: conclusion.index("Second, video frames")]


def test_a_judge_positive_the_rater_scored_negative_is_not_called_a_hallucination() -> None:
    """The same section says these data cannot tell a common judge error from a rater error."""
    assert "hallucinat" not in _prose()
    assert "these data cannot tell which" in _prose()


def test_the_paper_states_no_interval_between_the_two_releases() -> None:
    """ "A year apart" had no committed source; the upstream findings date both in late 2025."""
    assert "a year apart" not in _prose()


def test_no_sentence_says_the_file_before_a_file_is_named() -> None:
    """The second read (docs/PAPER-READ.md, N1): "the file holds N such tests" stood twelve printed lines before
    the paragraph named any file. The sentence now says which file it means, and the paragraph
    still names it."""
    prose = _prose()
    start = prose.index("The two judges are not two independent readings")
    paragraph = prose[start : prose.index("The directional skew is not uniform", start)]
    assert "the result file behind them holds \\vernierDepNTests{} such tests" in paragraph
    named = paragraph.index("\\path{data/judge_error_dependence_posthoc.json}")
    for m in re.finditer(r"\bthe file\b", paragraph):
        assert m.start() > named, paragraph[m.start() - 60 : m.start() + 40]


def test_the_limitation_says_which_tests_carry_no_correction() -> None:
    """L16: "These tests ... carry no multiplicity correction" stood two sections after a Holm
    correction reported for other tests. The sentence names the paired tests of net over-calling."""
    prose = _prose()
    assert "These paired tests were added post hoc and carry no multiplicity correction." in prose
    assert "These tests were added post hoc" not in prose


def test_the_lowest_factory_limit_is_said_to_be_over_every_cell() -> None:
    """L19: the lowest factory limit, which is over every cell, stood in brackets after the
    count of cells above the worker interval."""
    prose = _prose()
    assert (
        "\\vernierDeffFactoryAboveWorker{}; the lowest factory limit over the \\vernierDeffNCells{} cells is "
        "\\vernierDeffFactoryLoMin{}."
    ) in prose


def test_the_table_of_deviations_names_the_jackknife_intervals_as_post_hoc() -> None:
    """The fourth read: the row listing what was added outside the registration left out the
    jackknife intervals that the clustering section itself calls post hoc."""
    prose = _prose()
    row = prose[prose.index("Exploratory \\& post hoc &") :]
    row = row[: row.index("\\\\")]
    assert "the jackknife intervals for the design effects (\\S\\ref{sec:cluster})" in row


def test_a_work_with_several_authors_takes_a_plural_verb_and_two_titles_keep_their_capitals() -> None:
    assert "\\citet{feng2026noisybutvalid} estimate judge" in _prose()
    bib = (_ROOT / "paper" / "refs.bib").read_text()
    assert "{{Ego4D}: Around the World" in bib
    assert "Annotated? {I}nter-Prompt Reliability" in bib


_POPULATION_WORDS = {
    "all_or_nothing_threshold": "under a heavy-tailed model with the design effect set to the threshold",
    "all_or_nothing_observed": "under a heavy-tailed model with the observed design effect",
}


def test_the_lowest_simulated_coverage_is_ascribed_to_the_population_that_gives_it() -> None:
    """The tenth-wave verifier's N2: the worker minimum was said to be "under a heavy-tailed model
    with the same design effect"; it is the all-or-nothing population at the registered
    threshold. Each level's sentence names the population whose coverage is the level's lowest,
    and the macro beside it is that lowest value."""
    import json

    prose = _prose()
    assert "heavy-tailed model with the same design effect" not in prose
    assert "under the heavy-tailed model" not in prose
    coverage = json.loads((_ROOT / "data" / "deff_jackknife_coverage_posthoc.json").read_text())["summary"]["coverage"]
    for level, name in (("worker", "Worker"), ("factory", "Factory")):
        normal = coverage[level]["normal"]
        lowest = min(normal["by_population"], key=lambda p: normal["by_population"][p]["coverage_min"])
        assert normal["by_population"][lowest]["coverage_min"] == normal["coverage_min"], level
        assert lowest in _POPULATION_WORDS, (level, lowest)
        sentence = f"as few as \\vernierDjc{name}CovMin{{}}\\% {_POPULATION_WORDS[lowest]}"
        assert sentence in prose, (level, lowest)


def test_the_ratio_of_the_two_cluster_size_measures_is_described_as_the_table_prints_it() -> None:
    """The fifth read: the caption of the cluster-size table said the Kish factor is "nearly twice"
    the mean cluster size at both levels; at the factory level the generated table prints more
    than twice. "About twice" is held to every row: each ratio within a quarter of 2."""
    prose = _prose()
    assert "is nearly twice $\\bar{m}$" not in prose
    assert "is about twice $\\bar{m}$ at both levels" in prose
    ratios = []
    for line in (_ROOT / "paper" / "generated" / "cluster_detail.tex").read_text().splitlines():
        cells = [c.strip() for c in line.rstrip("\\ ").split("&")]
        if len(cells) >= 4 and cells[0].startswith("S10k"):
            ratios.append(float(cells[3]) / float(cells[2]))
    assert len(ratios) == 4, ratios
    assert any(r > 2 for r in ratios) and any(r < 2 for r in ratios), ratios
    assert all(abs(r - 2) <= 0.25 for r in ratios), ratios
