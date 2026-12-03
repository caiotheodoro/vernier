"""Tests for `scripts/judge_error_dependence_posthoc.py` (D158: how far two judges are two readings)."""

from __future__ import annotations

import json
import math
import re
import sys
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from scipy.stats import fisher_exact, hypergeom
from scipy.stats.contingency import odds_ratio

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
    assert payload["audit"]["decision"] == "D162" and payload["audit"]["status"] == "post_hoc"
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
    # The result sentences that offered the second judge as independent evidence (D158), and
    # the recommendation that a buyer re-run "an independent open-weights judge" (D162): that
    # one was about who runs the judge, and now says so in those words.
    assert "judge that the vendor does not operate" in prose
    assert not re.search(r"independent[^.]{0,40}\bjudge", prose)
    for phrase in (
        "independent open judge",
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


# ── D162: the hostile reading of the blocks above ────────────────────────────────────────────

_QUOTED = "overcalls_given_rater_negative_and_corpus"
_D158_KEYS = (
    "decision", "status", "registered_quantity", "alpha", "multiplicity", "tests", "truth", "judges",
    "n_gold_pool", "n_primary", "judge_judge_agreement", "error_dependence", "exact_tests_one_sided_p",
    "summary",
)

_D162_KEYS = (
    "decision", "status", "scope", "multiplicity", "fragility", "overcall_odds_ratio",
    "review_label_sensitivity", "ppi_arm_dependence", "summary",
)


def test_the_audit_is_one_added_block_and_d158s_fields_keep_their_names(payload: dict[str, Any]) -> None:
    assert tuple(payload) == (
        *_D158_KEYS, "audit", "holm_family_sensitivity", "sidedness_sensitivity", "gold_selection_check",
        "gold_selection_power",
    )
    assert tuple(payload["audit"]) == _D162_KEYS
    assert payload["multiplicity"] == "none applied; every p-value is raw"
    assert set(payload["audit"]["multiplicity"]["holm_p"]) == set(payload["exact_tests_one_sided_p"])


def test_holm_and_bonferroni_are_the_textbook_procedures() -> None:
    tails = {"a": Fraction(1, 100), "b": Fraction(4, 100), "c": Fraction(3, 100), "d": Fraction(1, 2)}
    got = jed.multiplicity_block(tails, Fraction(1, 20))
    assert got["bonferroni_p"] == {"a": 0.04, "b": 0.16, "c": 0.12, "d": 1.0}
    # Step-down: 4*0.01, then max(0.04, 3*0.03), then max(0.09, 2*0.04), then max(0.09, 0.5).
    assert got["holm_p"] == {"a": 0.04, "c": 0.09, "b": 0.09, "d": 0.5}
    assert got["below_alpha_after_holm"] == ["a"]
    assert got["below_alpha_raw_and_not_after_holm"] == ["b", "c"]


def test_holm_on_the_artifact_is_monotone_and_never_below_raw(payload: dict[str, Any]) -> None:
    raw, block = payload["exact_tests_one_sided_p"], payload["audit"]["multiplicity"]
    order = sorted(raw, key=lambda k: raw[k])
    holm = [block["holm_p"][k] for k in order]
    assert holm == sorted(holm)
    for k in raw:
        assert raw[k] <= block["holm_p"][k] <= block["bonferroni_p"][k] <= 1.0
        assert block["bonferroni_p"][k] == pytest.approx(min(1.0, 8 * raw[k]), rel=1e-9)
    assert block["holm_p"][order[0]] == pytest.approx(8 * raw[order[0]], rel=1e-9)
    summary = payload["audit"]["summary"]
    assert summary["quoted_manipulation_test_holm_p"] == block["holm_p"][f"manipulation.{_QUOTED}"]
    assert summary["n_tests_below_alpha_after_holm"] == len(block["below_alpha_after_holm"])


def test_fragility_threshold_is_the_hypergeometric_critical_value() -> None:
    for cells in ((4, 5, 2, 13), (6, 4, 4, 19), (1, 6, 5, 20)):
        both, a_only, b_only = cells[:3]
        n, a, b = sum(cells), both + a_only, both + b_only
        got = jed.fragility_block([cells], Fraction(1, 20))
        k = got["smallest_shared_count_that_rejects"]
        assert float(hypergeom.sf(k - 1, n, a, b)) < 0.05 <= float(hypergeom.sf(k - 2, n, a, b))
        assert got["rejects"] is (both >= k)
        assert got["shared_frames_from_the_other_verdict"] == (both - k + 1 if both >= k else k - both)
        assert got["smallest_p_attainable"] == pytest.approx(float(hypergeom.sf(min(a, b) - 1, n, a, b)), rel=1e-9)
        assert got["p_with_one_more_shared_frame"] == pytest.approx(float(hypergeom.sf(both, n, a, b)), rel=1e-9)
    # No count rejects when the margins leave no room.
    assert jed.fragility_block([(1, 0, 0, 1)], Fraction(1, 20))["smallest_shared_count_that_rejects"] is None


def test_fragility_on_the_artifact_agrees_with_the_reported_p_values(payload: dict[str, Any]) -> None:
    for name, block in payload["audit"]["fragility"].items():
        assert block["rejects"] is (payload["exact_tests_one_sided_p"][name] < payload["alpha"])
        assert block["shared_frames_from_the_other_verdict"] >= 1
        if block["rejects"]:
            assert block["p_with_one_fewer_shared_frame"] is not None
        else:
            assert block["shared_observed"] < block["smallest_shared_count_that_rejects"]


def test_odds_ratio_interval_is_the_exact_conditional_interval() -> None:
    for cells in ((4, 5, 2, 13), (6, 4, 4, 19), (2, 2, 1, 116), (3, 1, 7, 9)):
        both, a_only, b_only, neither = cells
        got = jed.odds_ratio_block([cells])
        want = odds_ratio([[both, a_only], [b_only, neither]], kind="conditional").confidence_interval(0.95)
        assert got["ci95"]["lo"] == pytest.approx(float(want.low), rel=1e-6)
        assert got["ci95"]["hi"] == pytest.approx(float(want.high), rel=1e-6)
        assert got["sample_odds_ratio"] == pytest.approx(both * neither / (a_only * b_only))
    # No shared frame: the lower limit is zero. Every possible frame shared: no upper limit.
    assert jed.odds_ratio_block([(0, 3, 2, 10)])["ci95"]["lo"] == 0.0
    top = jed.odds_ratio_block([(2, 0, 3, 10)])
    assert top["ci95"]["hi"] is None and top["sample_odds_ratio"] is None


def test_stratified_odds_ratio_limits_put_the_stated_mass_in_each_tail() -> None:
    strata = [(1, 2, 1, 5), (2, 1, 1, 3), (1, 2, 1, 6)]
    got = jed.odds_ratio_block(strata)
    weights = jed._conditional_weights(strata)
    observed = sum(c[0] for c in strata)

    def upper_tail(psi: float, at_least: int) -> float:
        total = sum(w * psi**s for s, w in weights.items())
        return sum(w * psi**s for s, w in weights.items() if s >= at_least) / total

    assert upper_tail(got["ci95"]["lo"], observed) == pytest.approx(0.025, rel=1e-6)
    assert 1 - upper_tail(got["ci95"]["hi"], observed + 1) == pytest.approx(0.025, rel=1e-6)
    # One stratum's weights are the central hypergeometric counts.
    assert jed._conditional_weights([(4, 5, 2, 13)]) == {
        k: v * math.comb(24, 6) for k, v in jed._hypergeom_pmf(24, 9, 6).items()
    }


def test_review_label_sensitivity_reruns_the_tests_on_the_substituted_labels(payload: dict[str, Any]) -> None:
    _, labelled, review = jed.load()
    block = payload["audit"]["review_label_sensitivity"]
    assert block["n_frames_with_a_review_label"] == len(review)
    # With no review label the block is the file's own tests.
    same = jed.review_label_sensitivity(labelled, {}, Fraction(1, 20))
    for name, value in payload["exact_tests_one_sided_p"].items():
        assert same["tests"][name]["p_one_sided_at_least_observed"] == value
    # A reversal removes a shared over-call: the manipulation count falls by the reversals D158 reports.
    manip = payload["error_dependence"]["manipulation"]
    reversed_shared = manip["review_by_overcall_cell"]["both_judges"]["reversed_by_review"]
    key = "manipulation.overcalls_given_rater_negative"
    assert block["tests"][key]["shared_observed"] == manip["overcall_frames"]["shared"] - reversed_shared


def test_ppi_arms_are_recomputed_not_restated(payload: dict[str, Any]) -> None:
    """Each arm's value and standard error equals what `vernier.estimation.ppi` gives on the same
    frames, and the correlation is the plain covariance formula in floating point."""
    import numpy as np

    pool, labelled, _ = jed.load()
    block = payload["audit"]["ppi_arm_dependence"]
    margins = json.loads((_ROOT / "data" / "margin_exploratory.json").read_text())
    for corpus in ("egocentric-10k", "epic-kitchens-100", "ego4d"):
        gold = [f for f in labelled if f["corpus"] == corpus]
        rest = [f for f in pool if f["corpus"] == corpus and not f.get("r")]
        for task, mtask in (("hand_ge1", "hand_count"), ("manipulation", "manipulation")):
            cell = block["prevalence"][corpus][task]
            committed = margins["vendor_full_arm"]["prevalence"][corpus][mtask]
            assert cell["vendor_arm"]["value"] == pytest.approx(committed["value"], abs=1e-9)
            assert cell["n_gold_shared"] == committed["n_gold"] == len(gold)
            assert cell["vendor_arm"]["n_unlabelled"] == committed["n_unlabelled"]
            assert cell["open_arm"]["n_unlabelled"] == len(rest)
            y = np.array([float(jed._binary(task, f["r"])) for f in gold])
            residual = {}
            for arm, key in (("vendor_arm", "g"), ("open_arm", "q")):
                f = np.array([float(jed._binary(task, x[key])) for x in gold])
                residual[arm] = y - cell[arm]["lambda"] * f
            cov = float(np.cov(residual["vendor_arm"], residual["open_arm"], ddof=1)[0, 1]) / len(gold)
            want = cov / (cell["vendor_arm"]["se"] * cell["open_arm"]["se"])
            assert cell["correlation_of_the_two_estimates"] == pytest.approx(want, rel=1e-6)
            assert 0.0 < cell["correlation_of_the_two_estimates"] < 1.0
            # Positive covariance: the difference of the arms is tighter than independence says.
            assert cell["se_of_vendor_minus_open_pp"] < cell["se_of_vendor_minus_open_if_independent_pp"]
    for name, per_task in block["margins"].items():
        for task, mtask in (("hand_ge1", "hand_count"), ("manipulation", "manipulation")):
            cell = per_task[task]
            assert cell["vendor_arm_margin_pp"] == pytest.approx(
                margins["vendor_full_arm"]["comparisons"][name][mtask]["corrected_margin_pp"], abs=1e-7
            )
            assert cell["open_arm_margin_pp"] == pytest.approx(
                margins["comparisons"][name][mtask]["corrected_margin_pp"], abs=1e-7
            )
    summary = block["summary"]
    assert summary["n_prevalence_cells"] == 6 and summary["n_margins"] == 4


def test_ppi_arm_matches_the_estimator_on_a_small_example() -> None:
    """`_ppi_arm` against the unit the paper's intervals come from."""
    from vernier.estimation.ppi import _Z, ppi_estimate

    at = datetime(2026, 9, 1, tzinfo=UTC)
    truth = [1, 1, 0, 1, 0, 1, 1, 0, 1, 1]
    judge_gold = [1, 1, 1, 1, 0, 1, 0, 0, 1, 1]
    judge_rest = [1, 0, 1, 1, 1, 0, 1, 1, 0, 1, 1, 1]
    gold = [
        make_human_label(frame_id=f"g{i}", hands_visible=2, manipulation=bool(v), labelled_at=at)
        for i, v in enumerate(truth)
    ]
    judged = [
        make_judge_response(frame_id=f"g{i}", judge="j", hands_visible=2, manipulation=bool(v))
        for i, v in enumerate(judge_gold)
    ] + [
        make_judge_response(frame_id=f"u{i}", judge="j", hands_visible=2, manipulation=bool(v))
        for i, v in enumerate(judge_rest)
    ]
    want = ppi_estimate(gold, judged, cluster_by=None, why_not_clustered="test")
    got = jed._ppi_arm(
        [Fraction(v) for v in truth], [Fraction(v) for v in judge_gold], [Fraction(v) for v in judge_rest]
    )
    assert float(got["value"]) == pytest.approx(want.value, rel=1e-12)
    assert math.sqrt(float(got["variance"])) == pytest.approx((want.ci.hi - want.ci.lo) / (2 * _Z), rel=1e-10)


def test_the_papers_d162_sentences_hold_for_the_committed_counts(payload: dict[str, Any]) -> None:
    prose = re.sub(r"\s+", " ", _PAPER.read_text())
    audit, summary = payload["audit"], payload["audit"]["summary"]
    # "under Holm's correction ... the manipulation over-call test no longer rejects"
    assert "the manipulation over-call test no longer rejects" in prose
    assert summary["quoted_manipulation_test_below_alpha_after_holm"] is False
    # "the N that still do are those that also count the shared under-calls"
    survivors = audit["multiplicity"]["below_alpha_after_holm"]
    assert survivors and all(k.startswith("manipulation.errors_given_rater_label") for k in survivors)
    # "\vernierDepHandShort{} shared frame short ... \vernierDepManipSlack{} above": singular.
    assert summary["quoted_hand_test_shared_frames_short_of_rejecting"] == 1
    assert summary["quoted_manipulation_test_shared_frames_above_not_rejecting"] == 1
    # "overlap: the data do not show the two tasks to differ in dependence"
    assert audit["overcall_odds_ratio"]["task_intervals_overlap"]["corpus_stratified_intervals_overlap"] is True
    assert summary["tasks_differ_in_overcall_dependence"] is False
    assert "do not show the two tasks to differ in dependence" in prose
    # The review-label p-value is printed without a verdict; the paragraph's "Neither verdict is
    # secure" must not be read as "the review labels overturn it" if they do not.
    assert summary["quoted_manipulation_test_below_alpha_under_review_labels"] is True
    assert "not two estimates of a margin" in prose
    assert "partly the gold sample agreeing with itself" in prose
    r = audit["ppi_arm_dependence"]["summary"]
    assert 0.0 < r["margin_correlation_min"] <= r["margin_correlation_max"] < 1.0


def test_independent_judge_is_gone_from_the_documents_that_carried_it() -> None:
    """D158 and D161 left "independent judge" in four files to the owner and this test capped
    the count there (D162). D174 qualified those sentences, so the cap is nought everywhere;
    `tests/test_check_judge_independence_wording.py` holds every other phrasing."""
    pattern = re.compile(r"independent(?: open)?(?:-weights)? judge", re.IGNORECASE)
    for name in ("docs/WRITEUP.md", "docs/blog-vernier.md", "space/README.md", ".zenodo.json",
                 "README.md", "CITATION.cff", "llms.txt", "docs/DATASET_CARD.md", "docs/EVALS_CARD.md",
                 "docs/MODEL_CARD.md", "paper/vernier.tex"):
        assert not pattern.search(re.sub(r"\s+", " ", (_ROOT / name).read_text())), name


# ── D171: Holm's verdict under every family the tests' names define ──────────────────────────


def test_informative_strata_drop_the_strata_that_cannot_move_the_shared_count() -> None:
    # (both, a_only, b_only, neither): a judge wrong on no frame, or on every frame, fixes it.
    assert jed._informative([(0, 0, 3, 7), (2, 1, 1, 6), (0, 0, 0, 0), (4, 0, 0, 0)]) == ((2, 1, 1, 6),)
    moving, fixed = [(2, 1, 1, 6)], [(2, 1, 1, 6), (0, 0, 3, 7)]
    assert jed.shared_at_least_p(moving)["p_one_sided_at_least_observed"] == pytest.approx(
        jed.shared_at_least_p(fixed)["p_one_sided_at_least_observed"], rel=1e-15
    )


def test_holm_helper_is_the_procedure_the_d162_block_uses() -> None:
    tails = {"a": Fraction(1, 100), "b": Fraction(4, 100), "c": Fraction(3, 100), "d": Fraction(1, 2)}
    block = jed.multiplicity_block(tails, Fraction(1, 20))
    assert {k: float(v) for k, v in jed._holm(tails).items()} == block["holm_p"]


def test_family_block_restates_d162_and_the_raw_value_at_its_two_ends(payload: dict[str, Any]) -> None:
    block, raw = payload["holm_family_sensitivity"], payload["exact_tests_one_sided_p"]
    assert block["decision"] == "D171" and block["status"] == "post_hoc"
    assert "after every p-value was known" in block["how_the_families_were_chosen"]
    families = block["families"]
    quoted = f"manipulation.{_QUOTED}"
    assert families["all_tests_both_tasks"]["holm_p"] == payload["audit"]["multiplicity"]["holm_p"]
    assert families["quoted_test_alone"]["holm_p"] == {quoted: raw[quoted]}
    for family in families.values():
        assert family["n_tests"] == len(family["members"]) == len(family["holm_p"])
        assert quoted in family["members"]
        for name, adjusted in family["holm_p"].items():
            assert raw[name] <= adjusted <= min(1.0, family["n_tests"] * raw[name]) + 1e-15
        assert family["below_alpha_after_holm"] == sorted(
            k for k, v in family["holm_p"].items() if v < payload["alpha"]
        )
    # Two tests, the quoted one the smaller: Holm is twice the raw value.
    assert families["quoted_test_both_tasks"]["holm_p"][quoted] == pytest.approx(2 * raw[quoted], rel=1e-9)
    # Identical tests have one p-value, and the distinct family holds one name of each.
    for group in block["identical_tests"]:
        assert len({raw[k] for k in group}) == 1 and len(group) > 1
    assert block["n_distinct_tests"] == len(raw) - sum(len(g) - 1 for g in block["identical_tests"])
    assert families["distinct_tests_both_tasks"]["n_tests"] == block["n_distinct_tests"]
    summary = block["summary"]
    corrected = {n: f for n, f in families.items() if f["n_tests"] > 1}
    values = [f["quoted_manipulation_test_holm_p"] for f in corrected.values()]
    assert summary["n_families_with_a_correction"] == len(corrected)
    assert summary["quoted_manipulation_test_holm_p_min"] == min(values)
    assert summary["quoted_manipulation_test_holm_p_max"] == max(values)
    assert summary["families_in_which_the_quoted_manipulation_test_is_below_alpha"] == [
        n for n, f in corrected.items() if quoted in f["below_alpha_after_holm"]
    ]


def test_the_papers_d171_sentences_hold_for_the_committed_counts(payload: dict[str, Any]) -> None:
    prose = re.sub(r"\s+", " ", _PAPER.read_text())
    block = payload["holm_family_sensitivity"]
    summary = block["summary"]
    # "That verdict belongs to the family as much as to the data": it differs between families.
    assert "That verdict belongs to the family as much as to the data" in prose
    rejects = summary["n_families_in_which_the_quoted_manipulation_test_is_below_alpha"]
    assert 0 < rejects < summary["n_families_with_a_correction"]
    # "only N of the M tests are distinct"
    assert block["n_distinct_tests"] < payload["summary"]["n_exact_tests"]
    # "the family of all M is the largest", and the value D162 printed is the top of the range.
    largest = max(block["families"].values(), key=lambda f: f["n_tests"])
    assert largest is block["families"]["all_tests_both_tasks"]
    d162 = payload["audit"]["summary"]["quoted_manipulation_test_holm_p"]
    assert summary["quoted_manipulation_test_holm_p_max"] == d162
    # The >=1 hand test is below the level in no family, so the sentence about it stands.
    assert summary["n_families_in_which_the_quoted_hand_test_is_below_alpha"] == 0


# D181: the side of the tests, and the gold frames against the unlabelled frames.


def test_two_sided_values_are_fishers_and_twice_the_smaller_tail() -> None:
    for both, a_only, b_only, neither in ((3, 2, 4, 20), (0, 5, 6, 30), (7, 1, 1, 9), (2, 9, 8, 3)):
        observed, _, dist = jed._shared_distribution([(both, a_only, b_only, neither)])
        two = jed._two_sided(dist, observed)
        table = [[both, a_only], [b_only, neither]]
        assert float(two["point_probability"]) == pytest.approx(fisher_exact(table)[1], rel=1e-9)
        upper = fisher_exact(table, alternative="greater")[1]
        lower = fisher_exact(table, alternative="less")[1]
        assert float(two["doubled"]) == pytest.approx(min(1.0, 2 * min(upper, lower)), rel=1e-9)
        assert two["point_probability"] >= min(upper, lower) - 1e-12


def test_sidedness_block_keeps_d171s_column_and_never_lowers_a_value(payload: dict[str, Any]) -> None:
    block, d171 = payload["sidedness_sensitivity"], payload["holm_family_sensitivity"]
    assert block["decision"] == "D181" and block["status"] == "post_hoc"
    assert "no side was registered" in block["how_the_side_was_chosen"]
    raw = payload["exact_tests_one_sided_p"]
    assert set(block["families"]) == set(d171["families"])
    for name, family in block["families"].items():
        theirs = d171["families"][name]
        assert family["n_tests"] == theirs["n_tests"]
        assert family["one_sided"]["below_alpha_after_holm"] == theirs["below_alpha_after_holm"]
        assert family["one_sided"]["quoted_manipulation_test_holm_p"] == theirs["quoted_manipulation_test_holm_p"]
        for side in ("doubled", "point_probability"):
            assert (
                family[side]["quoted_manipulation_test_holm_p"]
                >= family["one_sided"]["quoted_manipulation_test_holm_p"]
            )
            assert set(family[side]["below_alpha_after_holm"]) <= set(family["one_sided"]["below_alpha_after_holm"])
    for name, value in raw.items():
        assert block["raw_p"]["doubled"][name] == pytest.approx(min(1.0, 2 * value), rel=1e-12)
        assert value <= block["raw_p"]["point_probability"][name] <= block["raw_p"]["doubled"][name]
    by_side = block["summary"]["by_side"]
    assert by_side["one_sided"]["n_families_with_a_correction_in_which_it_is_below_alpha"] == (
        d171["summary"]["n_families_in_which_the_quoted_manipulation_test_is_below_alpha"]
    )
    # The pooled 2x2 tests are one stratum, so the point-probability value is scipy's Fisher test.
    for task in _TASKS:
        over = payload["error_dependence"][task]["overcalls_given_rater_negative"]
        assert block["raw_p"]["point_probability"][f"{task}.overcalls_given_rater_negative"] == pytest.approx(
            over["fisher_exact_p_two_sided"], rel=1e-9
        )


def test_the_papers_d178_sentences_hold_for_the_committed_counts(payload: dict[str, Any]) -> None:
    prose = re.sub(r"\s+", " ", _PAPER.read_text())
    summary = payload["sidedness_sensitivity"]["summary"]
    by_side = summary["by_side"]
    # "the raw value is A or B, by the outcomes no likelier than the observed one or by twice the
    # smaller tail": the smaller is the first convention's and the larger the second's.
    assert "by the outcomes no likelier than the observed one or by twice the smaller tail" in prose
    assert summary["quoted_manipulation_test_two_sided_raw_p_min"] == (
        by_side["point_probability"]["quoted_manipulation_test_raw_p"]
    )
    assert summary["quoted_manipulation_test_two_sided_raw_p_max"] == (
        by_side["doubled"]["quoted_manipulation_test_raw_p"]
    )
    # "The tests are also one-sided": every observed count is in the upper tail, so a two-sided
    # reading can only raise a value; and the paper gives no two-sided verdict in words.
    assert "The tests are also one-sided, a side taken after the counts were known and not registered" in prose
    assert payload["sidedness_sensitivity"]["tests_with_the_observed_count_in_the_lower_tail"] == []
    # "no exact test separates": none of the gold-selection tests is below the level, raw.
    gold = payload["gold_selection_check"]["summary"]
    assert "no exact test separates the model's positive rate on the gold frames" in prose
    assert gold["n_below_alpha_raw"] == 0 and gold["n_below_alpha_after_holm"] == 0
    assert "weak reassurance" in prose
    # The jackknife intervals are called what they are (the ninth verifier's nonblocking 3). D181 wrote
    # "a normal approximation whose coverage we have not validated"; D182 then measured the coverage, and
    # in the integrated paper its sentence replaces that parenthesis: the intervals are nominal and the
    # paper says they do not hold their level.
    assert "nominal 95\\% intervals that lie above 1" in prose
    assert "coverage we have not validated" not in prose
    assert "Those intervals do not hold their level in simulation" in prose
    assert "the same jackknife intervals" not in prose
    assert "deleting one factory at a time" in prose


def test_gold_selection_cells_are_a_recount_and_scipys_test(payload: dict[str, Any]) -> None:
    block = payload["gold_selection_check"]
    assert block["decision"] == "D181" and block["status"] == "post_hoc"
    assert "no unlabelled frame has a rater label" in block["what_it_cannot_show"]
    pool = json.loads((_ROOT / "space" / "public" / "data" / "frames.json").read_text())
    stored = {r["frame_id"]: r for r in json.loads((_ROOT / "data" / "rung1_stored_labels.json").read_text())}
    arms = payload["audit"]["ppi_arm_dependence"]["prevalence"]
    n = 0
    for corpus, per_task in block["cells"].items():
        in_pool = [f for f in pool if f["corpus"] == corpus]
        gold = [f for f in in_pool if f.get("r")]
        members = json.loads((_ROOT / "data" / "membership" / f"{jed._ARM_SAMPLE[corpus]}.json").read_text())
        outside = [stored[m["frame_id"]] for m in members if m["frame_id"] not in {f["id"] for f in in_pool}]
        for task, per_arm in per_task.items():
            def positive(answer: dict[str, Any], task: str = task) -> bool:
                return answer["h"] >= 1 if task == "hand_ge1" else bool(answer["m"])

            expected = {
                "vendor": (
                    sum(positive(f["g"]) for f in gold),
                    sum(positive({"h": r["hands_visible"], "m": r["manipulation"]}) for r in outside),
                    len(outside),
                ),
                "open": (
                    sum(positive(f["q"]) for f in gold),
                    sum(positive(f["q"]) for f in in_pool if not f.get("r")),
                    len(in_pool) - len(gold),
                ),
            }
            for arm, cell in per_arm.items():
                n += 1
                pos_gold, pos_un, n_un = expected[arm]
                assert (cell["n_gold"], cell["model_positive_on_gold"]) == (len(gold), pos_gold)
                assert (cell["n_unlabelled"], cell["model_positive_on_unlabelled"]) == (n_un, pos_un)
                # The sets compared are the ones the gold-corrected estimate of that arm uses.
                assert cell["n_unlabelled"] == arms[corpus][task][f"{arm}_arm"]["n_unlabelled"]
                assert cell["n_gold"] == arms[corpus][task]["n_gold_shared"]
                table = [[pos_gold, len(gold) - pos_gold], [pos_un, n_un - pos_un]]
                assert cell["fisher_exact_p_two_sided"] == pytest.approx(fisher_exact(table)[1], rel=1e-7)
    summary = block["summary"]
    assert summary["n_tests"] == n
    values = [a["fisher_exact_p_two_sided"] for t in block["cells"].values() for c in t.values() for a in c.values()]
    assert summary["min_raw_p"] == min(values)
    assert summary["n_below_alpha_raw"] == sum(v < payload["alpha"] for v in values)


def test_gold_selection_power_is_scipys_test_walked_over_every_count(payload: dict[str, Any]) -> None:
    """D192: the range a cell's test does not put below the level, recomputed with scipy's Fisher
    test count by count; the first count outside it on each side is below the level and the
    stated difference is that count's."""
    block, selection = payload["gold_selection_power"], payload["gold_selection_check"]
    assert block["decision"] == "D192" and block["status"] == "post_hoc"
    assert "no unlabelled frame has a rater label" in block["what_it_cannot_show"]
    assert "not four independent looks" in block["what_it_cannot_show"]
    alpha = payload["alpha"]
    detectable = []
    for corpus, per_task in block["cells"].items():
        for task, per_arm in per_task.items():
            for arm, cell in per_arm.items():
                src = selection["cells"][corpus][task][arm]
                n_gold, n_un = src["n_gold"], src["n_unlabelled"]
                total = src["model_positive_on_gold"] + src["model_positive_on_unlabelled"]

                def p_at(k: int, n_gold: int = n_gold, n_un: int = n_un, total: int = total) -> float:
                    return float(fisher_exact([[k, n_gold - k], [total - k, n_un - (total - k)]])[1])

                def diff(k: int, n_gold: int = n_gold, n_un: int = n_un, total: int = total) -> float:
                    return 100 * (k / n_gold - (total - k) / n_un)

                possible = range(max(0, total - n_un), min(n_gold, total) + 1)
                kept = [k for k in possible if p_at(k) >= alpha * (1 - 1e-9)]
                lo, hi = cell["gold_positive_counts_not_below_alpha"]
                assert kept == list(range(lo, hi + 1))
                assert lo <= src["model_positive_on_gold"] <= hi
                above = diff(hi + 1) if hi + 1 in possible else None
                below = diff(lo - 1) if lo - 1 in possible else None
                assert cell["smallest_difference_below_alpha_gold_higher_pp"] == (
                    None if above is None else pytest.approx(above)
                )
                assert cell["smallest_difference_below_alpha_gold_lower_pp"] == (
                    None if below is None else pytest.approx(below)
                )
                assert above is None or above > 0
                assert below is None or below < 0
                sides = [abs(v) for v in (above, below) if v is not None]
                assert cell["smallest_detectable_abs_difference_pp"] == pytest.approx(min(sides))
                # What the test cannot see is at least as large as what it was shown.
                assert cell["largest_abs_difference_not_below_alpha_pp"] >= abs(src["gold_minus_unlabelled_pp"]) - 1e-9
                detectable.append(min(sides))
    summary = block["summary"]
    assert summary["n_cells"] == len(detectable) == selection["summary"]["n_tests"]
    assert summary["smallest_detectable_abs_difference_pp_min"] == pytest.approx(min(detectable))
    assert summary["smallest_detectable_abs_difference_pp_max"] == pytest.approx(max(detectable))
    assert not any(isinstance(v, bool) for v in summary.values())


def test_gold_selection_pooled_test_is_the_convolution_over_corpora(payload: dict[str, Any]) -> None:
    """D192: one test per task and arm over the three corpora, recomputed in floating point with
    scipy's hypergeometric distribution and numpy's convolution."""
    import numpy as np
    from scipy.stats import hypergeom

    block, selection = payload["gold_selection_power"], payload["gold_selection_check"]
    assert set(block["pooled_over_corpora"]) == {f"{t}.{a}" for t in _TASKS for a in ("vendor", "open")}
    for name, pooled in block["pooled_over_corpora"].items():
        task, arm = name.split(".")
        dist = np.array([1.0])
        observed = n_gold_all = 0
        expected = 0.0
        for per_task in selection["cells"].values():
            cell = per_task[task][arm]
            n_gold, n_un = cell["n_gold"], cell["n_unlabelled"]
            total = cell["model_positive_on_gold"] + cell["model_positive_on_unlabelled"]
            dist = np.convolve(dist, hypergeom.pmf(np.arange(n_gold + 1), n_gold + n_un, total, n_gold))
            observed += cell["model_positive_on_gold"]
            n_gold_all += n_gold
            expected += n_gold * total / (n_gold + n_un)
        assert (pooled["n_gold"], pooled["model_positive_on_gold"]) == (n_gold_all, observed)
        assert pooled["n_gold"] == payload["n_primary"]
        assert pooled["expected_if_gold_is_a_chance_draw"] == pytest.approx(expected)
        point = dist[dist <= dist[observed] * (1 + 1e-9)].sum()
        doubled = min(1.0, 2 * min(dist[observed:].sum(), dist[: observed + 1].sum()))
        assert pooled["p_two_sided_point_probability"] == pytest.approx(point, rel=1e-6)
        assert pooled["p_two_sided_doubled"] == pytest.approx(doubled, rel=1e-6)
    summary = block["summary"]
    values = block["pooled_over_corpora"].values()
    assert summary["n_pooled_tests"] == len(values)
    assert summary["pooled_min_p_point_probability"] == min(v["p_two_sided_point_probability"] for v in values)
    assert summary["pooled_min_p_doubled"] == min(v["p_two_sided_doubled"] for v in values)
    assert summary["pooled_n_gold_min"] == summary["pooled_n_gold_max"] == payload["n_primary"]


def test_the_papers_d186_sentences_hold_for_the_committed_counts(payload: dict[str, Any]) -> None:
    prose = re.sub(r"\s+", " ", _PAPER.read_text())
    summary = payload["gold_selection_power"]["summary"]
    # "the smallest difference a cell's test could have separated is A to B pp": a range over cells,
    # and every cell has one.
    assert "the smallest difference a cell's test could have separated is" in prose
    assert summary["smallest_detectable_abs_difference_pp_min"] <= summary["smallest_detectable_abs_difference_pp_max"]
    # "none separates the two rates either": no pooled test is below the level under either reading,
    # and the value printed is the smaller convention's.
    assert "none separates the two rates either" in prose
    assert summary["n_pooled_below_alpha_point_probability"] == 0
    assert summary["n_pooled_below_alpha_doubled"] == 0
    assert summary["pooled_min_p_point_probability"] <= summary["pooled_min_p_doubled"]
    # "exact tests of all N gold frames": every pooled test holds every gold frame.
    assert "exact tests of all \\vernierGoldPowPooledNGold{} gold frames" in prose
    assert "not independent of one another" in prose
    assert "weak reassurance" in prose


def test_the_papers_d195_sentence_on_the_blind_side_holds_for_the_committed_cells(payload: dict[str, Any]) -> None:
    """D195: the low end of the paper's range of separable differences comes from a cell whose test
    is blind on one side, and the paper says how many such cells there are and why."""
    prose = re.sub(r"\s+", " ", _PAPER.read_text())
    block, selection = payload["gold_selection_power"], payload["gold_selection_check"]
    assert (
        "In \\vernierGoldPowNoHigher{} of those cells the test could not have separated a gold rate above "
        "the unlabelled one at any size" in prose
    )
    assert "every gold frame answering yes would not be below the level" in prose
    blind = []
    lowest = None
    for corpus, per_task in block["cells"].items():
        for task, per_arm in per_task.items():
            for arm, cell in per_arm.items():
                n_gold = selection["cells"][corpus][task][arm]["n_gold"]
                top = cell["gold_positive_counts_not_below_alpha"][1]
                # no count above the run exists exactly when the run ends at every gold frame positive
                assert (cell["smallest_difference_below_alpha_gold_higher_pp"] is None) == (top == n_gold)
                if top == n_gold:
                    blind.append((corpus, task, arm))
                if lowest is None or cell["smallest_detectable_abs_difference_pp"] < lowest[0]:
                    lowest = (cell["smallest_detectable_abs_difference_pp"], (corpus, task, arm))
    summary = block["summary"]
    assert len(blind) == summary["n_cells_in_which_no_higher_gold_rate_is_below_alpha"] > 0
    # the sentence names one side only: no cell is blind to a lower gold rate
    assert summary["n_cells_in_which_no_lower_gold_rate_is_below_alpha"] == 0
    # why the sentence is needed: the range's low end is a blind cell's lower side
    assert lowest is not None and lowest[1] in blind
    assert lowest[0] == summary["smallest_detectable_abs_difference_pp_min"]
    # "the model answers yes so often there": each blind cell's unlabelled rate is above every other cell's
    rate = {
        (c, t, a): cell["rate_on_unlabelled"]
        for c, per_task in selection["cells"].items()
        for t, per_arm in per_task.items()
        for a, cell in per_arm.items()
    }
    assert min(rate[k] for k in blind) > max(v for k, v in rate.items() if k not in blind)
    macros = (_PAPER.parent / "generated" / "macros.tex").read_text()
    assert f"\\newcommand{{\\vernierGoldPowNoHigher}}{{{len(blind)}}}" in macros
