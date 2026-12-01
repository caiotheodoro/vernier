"""The paper's sentences about the paired readings under the rater's review labels (D142, D151).

The figures in those sentences are generated macros and `scripts/check_prose_figures.py` pins
each to its artifact field. A macro cannot hold the *words* around it: "on the primary labels
only", "no longer clears", "stay on the side they were on", "thin against rater error" are
readings of the artifact, and would go on being printed if the artifact stopped supporting
them. Each is held here to the fields it rests on, in both directions: the sentence has to be
there while the artifact says so, and has to go when it no longer does.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
_ARTIFACT = _REPO / "data" / "rater_review_sensitivity_posthoc.json"
_PAPER = _REPO / "paper" / "vernier.tex"

_ABSTRACT_ONLY = "the open judge's pooled paired readings reach it on both tasks on the primary labels only"
_ABSTRACT_SUB = "under the rater's own blind review labels its manipulation reading does not ($p = \\vernierRevQwenManipP{}$)"
_SECTION_ONLY = "uncorrected for multiplicity, and on the primary labels only"
_SECTION_SUB = "and the reading no longer clears \\vernierNetAlpha{}"
_VENDOR_STAYS = "the vendor's two pooled readings stay on the side of \\vernierNetAlpha{} they were on"
_THIN = "The open judge's readings are also thin against rater error"
_CONTROLS = "and the rest as controls"
_NOT_FOLDED = "that pass is not folded into the gold labels"
_LIMITATION = "The open judge's pooled manipulation reading does not survive the rater's own review labels"


@pytest.fixture(scope="module")
def rev() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(_ARTIFACT.read_text())
    return data


@pytest.fixture(scope="module")
def prose() -> str:
    lines = [line.split("%")[0] if not line.lstrip().startswith("%") else "" for line in _PAPER.read_text().splitlines()]
    return " ".join(" ".join(lines).split())


def _abstract(prose: str) -> str:
    return prose[prose.index("\\begin{abstract}") : prose.index("\\end{abstract}")]


def _pooled(rev: dict[str, Any], judge: str, task: str, side: str) -> dict[str, Any]:
    cell: dict[str, Any] = rev["judges"][judge]["review_substituted"]["overall"][task][side]
    return cell


def _open_judge_holds_on_primary_only(rev: dict[str, Any]) -> bool:
    primary_both = all(_pooled(rev, "qwen3-vl", t, "primary")["net_overcall_significant"] for t in ("hand_ge1", "manipulation"))
    substituted_both = all(
        _pooled(rev, "qwen3-vl", t, "review_substituted")["net_overcall_significant"] for t in ("hand_ge1", "manipulation")
    )
    return primary_both and not substituted_both


def test_primary_labels_only_is_said_exactly_while_the_artifact_says_so(rev: dict[str, Any], prose: str) -> None:
    holds = _open_judge_holds_on_primary_only(rev)
    changed = rev["summary"]["cells_where_net_overcall_reading_changes"]
    assert holds == any(c.startswith("qwen3-vl.overall.") for c in changed), "the summary and the cells disagree"
    for sentence, where in ((_ABSTRACT_ONLY, _abstract(prose)), (_SECTION_ONLY, prose)):
        assert (sentence in where) == holds, sentence


def test_the_reading_said_to_fail_under_review_labels_is_the_one_that_does(rev: dict[str, Any], prose: str) -> None:
    """The paper names manipulation as the open-judge reading that is lost and prints its p."""
    manip = _pooled(rev, "qwen3-vl", "manipulation", "review_substituted")
    hand = _pooled(rev, "qwen3-vl", "hand_ge1", "review_substituted")
    manip_lost = not manip["net_overcall_significant"] and manip["mcnemar_exact_p"] >= rev["alpha"]
    only_manip = manip_lost and hand["net_overcall_significant"]
    for sentence, where in ((_ABSTRACT_SUB, _abstract(prose)), (_SECTION_SUB, prose), (_LIMITATION, prose)):
        assert (sentence in where) == only_manip, sentence


def test_the_vendor_readings_are_said_to_stand_exactly_while_neither_changes(rev: dict[str, Any], prose: str) -> None:
    unchanged = all(
        _pooled(rev, "gemini-2.5-flash", t, "primary")["net_overcall_significant"]
        == _pooled(rev, "gemini-2.5-flash", t, "review_substituted")["net_overcall_significant"]
        for t in ("hand_ge1", "manipulation")
    )
    assert unchanged == (not any(c.startswith("gemini-2.5-flash.overall.") for c in rev["summary"]["cells_where_net_overcall_reading_changes"]))
    assert (_VENDOR_STAYS in prose) == unchanged


def test_thin_against_rater_error_means_the_open_judge_has_the_smallest_tipping_points(rev: dict[str, Any], prose: str) -> None:
    """ "Thin" is said of the open judge beside the vendor's figure: it holds while each
    open-judge reading tips at the smallest count among the pooled readings that clear the
    level, and at fewer reversals than the vendor's."""
    key = "mcnemar_min_overcall_reversals_to_lose_alpha"
    tip = {
        (j, t): rev["judges"][j]["tipping"][t]["primary"][key]
        for j in ("qwen3-vl", "gemini-2.5-flash")
        for t in ("hand_ge1", "manipulation")
    }
    smallest = rev["summary"]["min_mcnemar_reversals_to_lose_alpha_among_significant_pooled_cells"]
    thin = (
        tip["qwen3-vl", "hand_ge1"] == tip["qwen3-vl", "manipulation"] == smallest
        and 0 < smallest < tip["gemini-2.5-flash", "hand_ge1"]
    )
    assert (_THIN in prose) == thin
    # the vendor's manipulation reading clears nothing as it stands, so the paper gives no
    # tipping point for it; a nonzero one would have to be printed beside the other three
    assert tip["gemini-2.5-flash", "manipulation"] == 0


def test_the_review_pass_is_described_as_the_artifact_and_the_label_files_have_it(rev: dict[str, Any], prose: str) -> None:
    arms = rev["review_pass"]["n_by_arm"]
    assert set(arms) == {"disagreement", "control"}
    assert arms["disagreement"] + arms["control"] == rev["review_pass"]["n_reviewed"]
    assert _CONTROLS in prose
    # "not folded": the artifact is a sensitivity (D080 stands) and says so itself
    assert rev["status"] == "post_hoc" and "D080 stands" in rev["what_is_substituted"]
    assert _NOT_FOLDED in prose
    assert "This is a sensitivity and not a correction" in prose


def test_the_paper_names_the_artifact_and_calls_the_reading_post_hoc(prose: str) -> None:
    assert "\\path{data/rater_review_sensitivity_posthoc.json}" in prose
    deviations = prose[prose.index("Exploratory \\& post hoc") : prose.index("\\label{tab:dev}")]
    assert "its reading under the rater's review labels" in deviations
