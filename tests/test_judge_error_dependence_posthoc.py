"""Tests for `scripts/judge_error_dependence_posthoc.py` (D158: how far two judges are two readings)."""

from __future__ import annotations

import json
import re
import sys
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from scipy.stats import fisher_exact, hypergeom

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import judge_error_dependence_posthoc as jed  # noqa: E402
from vernier.agreement.dependence import judge_error_dependence  # noqa: E402

from tests.fixtures import make_human_label, make_judge_response  # noqa: E402

_ARTIFACT = _ROOT / "data" / "judge_error_dependence_posthoc.json"
_POSTHOC = _ROOT / "data" / "cluster_posthoc.json"
_REV = _ROOT / "data" / "rater_review_sensitivity_posthoc.json"
_PAPER = _ROOT / "paper" / "vernier.tex"
_TASKS = ("hand_ge1", "manipulation")


@pytest.fixture(scope="module")
def payload() -> dict[str, Any]:
    return jed.run()


def test_committed_artifact_is_what_the_script_writes(payload: dict[str, Any]) -> None:
    assert _ARTIFACT.read_text() == jed.render(payload)
    assert payload["status"] == "post_hoc"
    assert payload["decision"] == "D158"
    assert "not a registered outcome" in payload["registered_quantity"]


def test_overcall_counts_are_the_committed_direction_of_error_counts(payload: dict[str, Any]) -> None:
    """The file splits the figures the paper leads with; it does not recount them its own way."""
    committed = json.loads(_POSTHOC.read_text())["error_direction_both_judges"]["judges"]
    for task in _TASKS:
        block = payload["error_dependence"][task]
        for judge, field, only in (
            ("gemini-2.5-flash", "vendor", "vendor_only_wrong"),
            ("qwen3-vl", "open", "open_only_wrong"),
        ):
            overall = committed[judge]["overall"][task]
            over, under = block["overcalls_given_rater_negative"], block["undercalls_given_rater_positive"]
            assert block["overcall_frames"][field] == overall["over"]
            assert over["both_judges_wrong"] + over[only] == overall["over"]
            assert under["both_judges_wrong"] + under[only] == overall["under"]
            assert over["n"] == overall["at_risk_over"] and under["n"] == overall["at_risk_under"]
            per_corpus = block["per_corpus_overcall_frames"]
            assert sum(c[field] for c in per_corpus.values()) == overall["over"]
            for corpus, cell in per_corpus.items():
                assert cell[field] == committed[judge]["per_corpus"][corpus][task]["over"]


def test_tables_partition_the_labelled_frames(payload: dict[str, Any]) -> None:
    for task in _TASKS:
        block = payload["error_dependence"][task]
        allerr, over, under = (
            block["all_errors"],
            block["overcalls_given_rater_negative"],
            block["undercalls_given_rater_positive"],
        )
        assert allerr["n"] == payload["n_primary"] == over["n"] + under["n"]
        for key in ("both_judges_wrong", "vendor_only_wrong", "open_only_wrong", "neither_wrong"):
            assert allerr[key] == over[key] + under[key]
        frames = block["overcall_frames"]
        assert frames["shared"] == over["both_judges_wrong"]
        assert frames["distinct"] == frames["sum_over_judges"] - frames["shared"]
        assert sum(c["shared"] for c in block["per_corpus_overcall_frames"].values()) == frames["shared"]
        cells = block["review_by_overcall_cell"]
        assert cells["both_judges"]["frames"] == frames["shared"]
        assert sum(c["frames"] for c in cells.values()) == frames["distinct"]
        for c in cells.values():
            assert c["reversed_by_review"] <= c["reviewed"] <= c["frames"]


def test_review_counts_agree_with_the_review_sensitivity_file(payload: dict[str, Any]) -> None:
    """D142 counts, per judge, the over-call frames the review read and reversed; the cells here
    are the same frames split by which judge made the call."""
    rev = json.loads(_REV.read_text())["judges"]
    for task in _TASKS:
        cells = payload["error_dependence"][task]["review_by_overcall_cell"]
        for judge, own in (("gemini-2.5-flash", "vendor_only"), ("qwen3-vl", "open_only")):
            reach = rev[judge]["tipping"][task]["review_reach"]
            for ours, theirs in (
                ("reviewed", "overcall_frames_reviewed"),
                ("reversed_by_review", "overcall_frames_reversed_by_review"),
            ):
                assert cells["both_judges"][ours] + cells[own][ours] == reach[theirs]


def test_exact_tail_is_fishers_one_sided_test_on_one_stratum() -> None:
    for cells in ((4, 5, 2, 13), (6, 4, 4, 19), (2, 2, 0, 116), (0, 3, 2, 10), (0, 0, 0, 7)):
        both, a_only, b_only, neither = cells
        got = jed.shared_at_least_p([cells])
        _, want = fisher_exact([[both, a_only], [b_only, neither]], alternative="greater")
        assert got["p_one_sided_at_least_observed"] == pytest.approx(float(want), rel=1e-12, abs=1e-15)
        n, a, b = sum(cells), both + a_only, both + b_only
        assert got["shared_expected_if_independent"] == pytest.approx(a * b / n)


def test_stratified_tail_is_the_convolution_of_hypergeometrics() -> None:
    strata = [(1, 2, 1, 5), (2, 0, 0, 3), (1, 2, 1, 6)]
    got = jed.shared_at_least_p(strata)["p_one_sided_at_least_observed"]
    dist = {0: 1.0}
    for both, a_only, b_only, neither in strata:
        n, a, b = both + a_only + b_only + neither, both + a_only, both + b_only
        nxt: dict[int, float] = {}
        for s, ps in dist.items():
            for k in range(0, min(a, b) + 1):
                nxt[s + k] = nxt.get(s + k, 0.0) + ps * float(hypergeom.pmf(k, n, a, b))
        dist = nxt
    want = sum(p for s, p in dist.items() if s >= sum(c[0] for c in strata))
    assert got == pytest.approx(want, rel=1e-10)
    # An empty stratum and a stratum with an empty margin change nothing.
    assert jed.shared_at_least_p([*strata, (0, 0, 0, 0), (0, 0, 3, 9)])["p_one_sided_at_least_observed"] == got


def test_hypergeometric_pmf_is_exact_and_sums_to_one() -> None:
    pmf = jed._hypergeom_pmf(33, 10, 10)
    assert sum(pmf.values()) == Fraction(1)
    assert all(isinstance(v, Fraction) for v in pmf.values())


def test_phi_is_the_registered_units_statistic_on_manipulation(payload: dict[str, Any]) -> None:
    """`judge_error_dependence` is the unit the registration's row was built as; on the real
    labels and answers it returns the manipulation phi this file reports."""
    _, labelled, _ = jed.load()
    at = datetime(2026, 9, 1, tzinfo=UTC)
    gold = [
        make_human_label(
            frame_id=f["id"], hands_visible=2 if f["r"]["m"] else f["r"]["h"],
            manipulation=bool(f["r"]["m"]), labelled_at=at,
        )
        for f in labelled
    ]
    responses = {
        name: [
            make_judge_response(frame_id=f["id"], judge=name, hands_visible=2, manipulation=bool(f[key]["m"]))
            for f in labelled
        ]
        for name, key in (("vendor", "g"), ("open", "q"))
    }
    want = judge_error_dependence(responses, gold)
    got = payload["error_dependence"]["manipulation"]["all_errors"]["phi"]
    assert got == pytest.approx(want, rel=1e-12)
    assert payload["summary"]["registered_unit_statistic_manipulation_phi"] == got


def test_phi_is_undefined_and_not_zero_on_an_empty_margin(payload: dict[str, Any]) -> None:
    assert jed.phi(0, 0, 0, 10) is None
    assert jed.phi(3, 0, 0, 7) == 1.0
    assert jed.phi(0, 3, 3, 0) == -1.0


def test_agreement_counts_and_symmetry(payload: dict[str, Any]) -> None:
    pool, labelled, _ = jed.load()
    agreement = payload["judge_judge_agreement"]
    assert agreement["gold_pools"]["n"] == len(pool) == payload["n_gold_pool"]
    assert agreement["primary_labelled"]["n"] == len(labelled)
    for view in ("hand_count_ternary", "hand_ge1", "manipulation"):
        per_corpus = agreement["gold_pools_per_corpus"]
        assert sum(c[view]["n_agree"] for c in per_corpus.values()) == agreement["gold_pools"][view]["n_agree"]
        cell = agreement["gold_pools"][view]
        assert cell["raw_agreement"] == pytest.approx(cell["n_agree"] / len(pool))
        assert cell["kappa"] <= cell["raw_agreement"] and cell["ac1"] <= cell["raw_agreement"]
    # Swapping the two judges changes neither coefficient.
    swapped = jed.agreement_block([{**f, "g": f["q"], "q": f["g"]} for f in pool])
    for view in ("hand_count_ternary", "hand_ge1", "manipulation"):
        for key in ("ac1", "kappa", "raw_agreement"):
            assert swapped[view][key] == pytest.approx(agreement["gold_pools"][view][key], rel=1e-12)


def test_summary_is_derived_from_the_tests_and_reports_the_mixed_result(payload: dict[str, Any]) -> None:
    tests, summary = payload["exact_tests_one_sided_p"], payload["summary"]
    below = sorted(k for k, v in tests.items() if v < payload["alpha"])
    assert summary["exact_tests_below_alpha"] == below
    assert sorted(summary["exact_tests_below_alpha"] + summary["exact_tests_not_below_alpha"]) == sorted(tests)
    assert summary["n_exact_tests"] == len(tests) == 8
    # What the paper says: dependence is shown on manipulation and not on >=1 hand. If either
    # half stops being true the paragraph has to be rewritten, not just its macros.
    assert all(k.startswith("manipulation.") for k in below) and len(below) == 4
    assert not summary["independence_rejected_on_every_test"]
    assert not summary["independence_rejected_on_no_test"]


def test_the_script_writes_no_label_and_reads_no_random_number() -> None:
    source = (_ROOT / "scripts" / "judge_error_dependence_posthoc.py").read_text()
    assert "random" not in source.replace("no random", "").replace("random number", "")
    assert source.count("write_text") == 1 and "_OUT_PATH.write_text" in source


def test_the_paper_no_longer_calls_the_open_judge_independent() -> None:
    prose = re.sub(r"\s+", " ", _PAPER.read_text())
    # These are the result sentences that offered the second judge as independent evidence,
    # and (D162) the recommendation to producers, which used the same word for who runs the
    # judge. `tests/test_check_judge_independence_wording.py` holds every other phrasing.
    for phrase in (
        "independent open judge",
        "independent open-weights judge",
        "Our independent open-weights judge",
        "independent open-weights model",
        "An independent open",
    ):
        assert phrase not in prose, phrase
    abstract = prose[prose.index("\\begin{abstract}") : prose.index("\\end{abstract}")]
    assert "which is not independent evidence" in abstract
    assert "\\vernierDepHandShared{} and \\vernierDepManipShared{} of its over-call frames" in abstract
    assert "\\paragraph{The two judges are not two independent readings.}" in prose
    assert "\\path{data/judge_error_dependence_posthoc.json}" in prose
    assert "it does not add a second sample to it" in prose
    # The deviation table says the registered quantity was reported late and post hoc.
    assert "Judge--judge agreement & The registered pairwise AC1" in prose
    assert "Fleiss' $\\kappa$ across the panel was not computed" in prose


def test_the_papers_wording_matches_the_artifact(payload: dict[str, Any]) -> None:
    """Sentences that are true only for the committed counts, held to those counts."""
    manip = payload["error_dependence"]["manipulation"]
    hand = payload["error_dependence"]["hand_ge1"]
    # "all N of the open judge's under-calls are among the vendor's"
    assert manip["undercalls_given_rater_positive"]["open_only_wrong"] == 0
    assert manip["undercalls_given_rater_positive"]["both_judges_wrong"] > 0
    # "and none of the open-judge-only over-call frames it read"
    assert manip["review_by_overcall_cell"]["open_only"]["reviewed"] > 0
    assert manip["review_by_overcall_cell"]["open_only"]["reversed_by_review"] == 0
    # "on >=1 hand the same test does not reject independence"; manipulation does.
    key = "overcalls_given_rater_negative_and_corpus"
    assert hand["stratified_by_corpus"][key]["p_one_sided_at_least_observed"] >= payload["alpha"]
    assert manip["stratified_by_corpus"][key]["p_one_sided_at_least_observed"] < payload["alpha"]
