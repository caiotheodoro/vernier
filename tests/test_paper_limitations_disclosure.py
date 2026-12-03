"""The Limitations and the table of deviations name what D181, D182 and D192 added (D200).

The eleventh-wave verifier's N3 (docs/PAPER-READ.md, L29 and L30): the section that says it
collects every limitation had no item for the one-sided dependence tests, the weak comparison of
gold with unlabelled frames, or the jackknife intervals that do not hold their level, and the
deviations table's row of what was added outside the registration named none of them.

Each test holds one added sentence to the committed result file it restates. The added text
types no number: every figure in it is a macro `scripts/export_paper_tables.py` writes, which
`scripts/check_prose_figures.py` pins to its source. None of the tests reads a PDF.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_PAPER = _ROOT / "paper" / "vernier.tex"
_MACROS = _ROOT / "paper" / "generated" / "macros.tex"
_DEPENDENCE = _ROOT / "data" / "judge_error_dependence_posthoc.json"
_COVERAGE = _ROOT / "data" / "deff_jackknife_coverage_posthoc.json"

_ITEMS = {
    "gold": "The check that the gold frames resemble the unlabelled frames is weak.",
    "jackknife": "The jackknife intervals on the design effects do not hold their level.",
    "side": "The tests of shared judge error are one-sided, and no side or family was registered.",
}


def _prose() -> str:
    return re.sub(r"\s+", " ", _PAPER.read_text())


def _limitations() -> str:
    prose = _prose()
    start = prose.index("\\label{sec:limitations}")
    return prose[start : prose.index("\\end{itemize}", start)]


def _item(key: str) -> str:
    """One `\\item` of the Limitations, from its bold heading to the next item."""
    section = _limitations()
    heading = "\\item \\textbf{" + _ITEMS[key] + "}"
    assert section.count(heading) == 1, heading
    body = section[section.index(heading) + len(heading) :]
    return body.split("\\item ", 1)[0].strip()


def _macro(name: str) -> str:
    found = re.findall(r"\\newcommand\{\\vernier" + name + r"\}\{([^}]*)\}", _MACROS.read_text())
    assert len(found) == 1, f"\\vernier{name} is defined {len(found)} times"
    return str(found[0])


def _dependence() -> dict[str, Any]:
    return dict(json.loads(_DEPENDENCE.read_text()))


def _coverage_summary() -> dict[str, Any]:
    return dict(json.loads(_COVERAGE.read_text())["summary"])


def test_the_section_that_says_it_collects_every_limitation_has_the_three_items() -> None:
    section = _limitations()
    assert "Every limitation of this audit is collected here once" in section
    for key in _ITEMS:
        assert _item(key)


@pytest.mark.parametrize("key", sorted(_ITEMS))
def test_an_added_item_types_no_number_of_its_own(key: str) -> None:
    """AGENTS.md rule 2. What is left after the macros, the references and the name of the
    hypothesis are removed holds no digit."""
    body = _item(key)
    assert re.search(r"\\vernier[A-Za-z]+\{\}", body), "the item cites no generated figure"
    bare = re.sub(r"\\vernier[A-Za-z]+\{\}", "", body)
    bare = re.sub(r"\\S\\ref\{[^}]*\}", "", bare).replace("H2", "")
    assert not re.search(r"\d", bare), re.findall(r"[^ ]*\d[^ ]*", bare)


@pytest.mark.parametrize("key", sorted(_ITEMS))
def test_every_macro_an_added_item_uses_is_defined_and_already_stated_where_its_result_is(key: str) -> None:
    """The Limitations restate; they introduce no figure the reporting section does not print."""
    prose = _prose()
    before = prose[: prose.index("\\label{sec:limitations}")]
    for name in set(re.findall(r"\\vernier([A-Za-z]+)\{\}", _item(key))):
        assert _macro(name) != ""
        assert f"\\vernier{name}{{}}" in before, name


def test_the_side_item_is_the_sidedness_block() -> None:
    body = _item("side")
    side = _dependence()["sidedness_sensitivity"]["summary"]
    by_side = side["by_side"]
    count = "n_families_with_a_correction_in_which_it_is_below_alpha"
    # "Read two-sided, the raw value ... is A or B": the two two-sided readings, smaller first.
    assert (
        "Read two-sided, the raw value of the manipulation over-call test is "
        "\\vernierDepTwoSidedRawMin{} or \\vernierDepTwoSidedRawMax{}, by the convention taken"
    ) in body
    raw = sorted(by_side[k]["quoted_manipulation_test_raw_p"] for k in ("point_probability", "doubled"))
    assert side["n_two_sided_readings"] == 2
    assert _macro("DepTwoSidedRawMin") == f"{raw[0]:.3f}"
    assert _macro("DepTwoSidedRawMax") == f"{raw[1]:.3f}"
    # Every two-sided value is above the one-sided one: the item cannot be read as helping.
    assert raw[0] > by_side["one_sided"]["quoted_manipulation_test_raw_p"]
    # "... below the level in X or Y of the Z families": in the order the raw values were given.
    assert (
        "after Holm's correction it is below the level in \\vernierDepPointFamRejects{} or "
        "\\vernierDepDoubledFamRejects{} of the \\vernierDepFamN{} families we could name"
    ) in body
    point, doubled = by_side["point_probability"], by_side["doubled"]
    assert point["quoted_manipulation_test_raw_p"] < doubled["quoted_manipulation_test_raw_p"]
    assert _macro("DepPointFamRejects") == str(point[count])
    assert _macro("DepDoubledFamRejects") == str(doubled[count])
    assert _macro("DepFamN") == str(side["n_families_with_a_correction"])
    # "turns on choices of side and family": the count differs by convention and is never all.
    assert point[count] != doubled[count]
    assert max(point[count], doubled[count]) < side["n_families_with_a_correction"]
    assert "(\\S\\ref{sec:errdir})" in body


def test_the_gold_item_is_the_selection_check_and_its_power_block() -> None:
    body = _item("gold")
    data = _dependence()
    check, power = data["gold_selection_check"]["summary"], data["gold_selection_power"]["summary"]
    # "None of its N exact tests separates the two rates"
    assert "None of its \\vernierGoldSelN{} exact tests separates the two rates" in body
    assert _macro("GoldSelN") == str(check["n_tests"]) == str(power["n_cells"])
    assert check["n_below_alpha_raw"] == 0 and check["n_below_alpha_after_holm"] == 0
    # "... none could have separated a difference smaller than A to B pp, depending on the cell"
    assert (
        "none could have separated a difference smaller than \\vernierGoldPowDetectMin{} to "
        "\\vernierGoldPowDetectMax{}\\,pp, depending on the cell"
    ) in body
    assert _macro("GoldPowDetectMin") == f"{power['smallest_detectable_abs_difference_pp_min']:.1f}"
    assert _macro("GoldPowDetectMax") == f"{power['smallest_detectable_abs_difference_pp_max']:.1f}"
    assert "the largest difference seen is \\vernierGoldSelMaxDiff{}\\,pp" in body
    assert _macro("GoldSelMaxDiff") == f"{check['max_abs_gold_minus_unlabelled_pp']:.1f}"
    # The pooled tests: none below the level under either convention, and said not to be independent.
    assert "The \\vernierGoldPowPooledN{} tests over the three corpora together do not separate them either" in body
    assert _macro("GoldPowPooledN") == str(power["n_pooled_tests"])
    assert power["n_pooled_below_alpha_point_probability"] == 0
    assert power["n_pooled_below_alpha_doubled"] == 0
    assert "are not independent of one another" in body
    assert "(\\S\\ref{sec:prevalence})" in body


def test_the_gold_item_does_not_call_the_check_more_than_weak() -> None:
    """D181 and D192 call it weak reassurance; the heading says weak and the item says what the
    check cannot see and that it is post hoc."""
    body = _item("gold")
    assert "is invisible to this check" in body
    assert "No unlabelled frame has a rater label" in body
    assert body.endswith("are post hoc.")
    for word in ("confirm", "validate", "establish", "rules out", "representative"):
        assert word not in body, word


def test_the_jackknife_item_is_the_coverage_simulation() -> None:
    body = _item("jackknife")
    summary = _coverage_summary()
    heavy = {"all_or_nothing_observed", "all_or_nothing_threshold"}
    for level in ("worker", "factory"):
        normal = summary["coverage"][level]["normal"]
        # "In most of the cells and populations simulated, at the worker level and at the factory level"
        short = normal["n_cell_populations_with_coverage_below_nominal_by_more_than_two_mc_se"]
        assert 2 * short > normal["n_cell_populations"], level
        # "... and least often in the heavy-tailed populations"
        lowest = min(normal["by_population"], key=lambda k: normal["by_population"][k]["coverage_min"])
        assert lowest in heavy, (level, lowest)
        # "an interval lies wholly above the truth in at most X% ... in any population"
        above = normal["rate_wholly_above_truth_max"]
        assert above == max(p["rate_wholly_above_truth_max"] for p in normal["by_population"].values())
        assert _macro(f"Djc{level.capitalize()}AboveMax") == f"{above * 100:.1f}"
        # "The misses are on one side": above the truth less often than below it, in every population.
        for name, pop in normal["by_population"].items():
            assert pop["rate_wholly_above_truth_max"] < pop["rate_wholly_below_truth_max"], (level, name)
    assert (
        "In most of the cells and populations simulated, at the worker level and at the factory level, "
        "the nominal intervals of \\S\\ref{sec:cluster} contain the true design effect less often than "
        "their level says, and least often in the heavy-tailed populations."
    ) in body
    assert (
        "an interval lies wholly above the truth in at most \\vernierDjcWorkerAboveMax{}\\% of replicates "
        "at the worker level and \\vernierDjcFactoryAboveMax{}\\% at the factory level in any population"
    ) in body
    # "... stands in every cell under X of the Y alternative intervals computed and not under the others"
    assert (
        "that the worker design effects lie below the H2 threshold stands in every cell under "
        "\\vernierDjcAltAllBelow{} of the \\vernierDjcNAlt{} alternative intervals computed and not "
        "under the others"
    ) in body
    alt = summary["alternatives"]
    assert _macro("DjcAltAllBelow") == str(alt["n_alternatives_with_every_worker_cell_below_threshold"])
    assert _macro("DjcNAlt") == str(summary["n_alternative_intervals"])
    assert alt["n_alternatives_with_every_worker_cell_below_threshold"] < summary["n_alternative_intervals"]
    assert alt["fewest_worker_cells_with_interval_below_threshold"] < summary["n_cells"]


def test_the_jackknife_item_leaves_the_registered_verdict_and_claims_no_repaired_interval() -> None:
    body = _item("jackknife")
    assert "H2's registered verdict compares the registered statistic with the threshold and does not use these intervals." in body
    assert "The simulation is post hoc" in body
    assert "not all populations" in body
    assert "no alternative interval is shown to hold its level either" in body
    # The paper's own reading of H2 is what it was, in the section that reports it.
    prose = _prose()
    assert "None reaches the pre-registered H2 threshold of 2, so H2 fails as stated" in prose
    assert "shown by the points and by most of the intervals, not by all of them" in prose


def test_the_deviations_row_names_the_three_additions_with_where_each_is_reported() -> None:
    prose = _prose()
    row = prose[prose.index("Exploratory \\& post hoc &") :]
    row = row[: row.index("\\\\")]
    for phrase in (
        "the two-sided readings of the judge-error-dependence tests and the families their correction "
        "is taken over (\\S\\ref{sec:errdir})",
        "the comparison of the gold frames with the unlabelled frames and the differences it could have "
        "detected (\\S\\ref{sec:prevalence})",
        "the simulated coverage of the jackknife intervals and the alternative intervals beside them "
        "(\\S\\ref{sec:cluster})",
    ):
        assert phrase in row, phrase
    assert row.rstrip().endswith("were added outside the frozen registration and are reported as exploratory or post hoc.")
    # What the row listed before is still listed.
    for kept in (
        "the jackknife intervals for the design effects (\\S\\ref{sec:cluster})",
        "the simulated coverage of the gold-corrected intervals (Appendix~\\ref{app:coverage})",
        "its reading under the rater's review labels",
        "the constant-baseline check on the probe (\\S\\ref{sec:secondary})",
    ):
        assert kept in row, kept
    assert not re.search(r"\d", re.sub(r"9\{,\}800-frame", "", row)), "the row gained a typed number"


def test_each_addition_is_called_post_hoc_or_unregistered_where_its_result_is_reported() -> None:
    """The row says "reported as exploratory or post hoc"; the reporting sections have to say so."""
    prose = _prose()
    assert "The tests are also one-sided, a side taken after the counts were known and not registered." in prose
    assert "post hoc, same file" in prose  # the gold-against-unlabelled comparison
    assert "hold their level in simulation (post hoc, \\path{data/deff_jackknife_coverage_posthoc.json}" in prose
    for path in (_DEPENDENCE, _COVERAGE):
        assert "post" in json.dumps(json.loads(path.read_text()).get("status", "")).lower(), path.name
