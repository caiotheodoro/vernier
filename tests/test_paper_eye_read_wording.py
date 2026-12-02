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
