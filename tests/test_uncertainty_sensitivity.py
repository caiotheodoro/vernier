"""Tests for `scripts/uncertainty_sensitivity.py` (D108 post-hoc uncertainty/sensitivity views)."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import uncertainty_sensitivity as us  # noqa: E402

_ARTIFACT = _ROOT / "data" / "uncertainty_sensitivity.json"
_REPORT = _ROOT / "docs" / "UNCERTAINTY-SENSITIVITY.md"


@pytest.fixture(scope="module")
def fresh() -> dict[str, Any]:
    return us.run()


@pytest.fixture(scope="module")
def committed() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(_ARTIFACT.read_text())
    return loaded


# ---- helpers, on inputs whose answer is known by hand ---------------------------------


def test_wilson_matches_a_hand_computed_interval() -> None:
    ci = us.wilson(0, 10, z=2.0)
    assert ci["lo"] == 0.0
    assert ci["hi"] == pytest.approx(4 / 14)
    with pytest.raises(ValueError):
        us.wilson(0, 0)


def test_count_from_rate_refuses_a_wrong_denominator() -> None:
    assert us.count_from_rate(0.9085, 2000) == 1817
    with pytest.raises(ValueError):
        us.count_from_rate(0.9085, 1999)


def test_cluster_ratio_stats_is_iid_when_every_cluster_is_one_frame() -> None:
    values = [1.0, 0.0, 1.0, 1.0, 0.0, 0.0, 1.0, 0.0]
    stats = us.cluster_ratio_stats(values, [f"c{i}" for i in range(len(values))])
    n, p = len(values), 0.5
    # Singletons: the linearised variance is the unbiased sample variance of the mean.
    assert stats["se_linearised"] == pytest.approx(math.sqrt(p * (1 - p) / (n - 1)))
    assert stats["se_jackknife"] == pytest.approx(stats["se_linearised"])
    assert stats["deff_linearised"] == pytest.approx(n / (n - 1))


def test_cluster_ratio_stats_design_effect_is_cluster_size_under_perfect_clustering() -> None:
    m, k = 5, 40
    values = [float(c % 2) for c in range(k) for _ in range(m)]
    clusters = [f"c{c}" for c in range(k) for _ in range(m)]
    stats = us.cluster_ratio_stats(values, clusters)
    assert stats["deff_linearised"] == pytest.approx(m * (k * m) / (k * m - m))
    assert stats["n_effective"] == pytest.approx(k - 1)
    assert stats["ci_jackknife_t"]["df"] == k - 1


def test_cluster_ratio_stats_names_the_cluster_that_moves_the_estimate_most() -> None:
    values = [1.0] * 10 + [0.0] * 6 + [1.0, 0.0] * 4
    clusters = ["a"] * 10 + ["b"] * 6 + [f"s{i}" for i in range(8)]
    loo = us.cluster_ratio_stats(values, clusters)["leave_one_cluster_out"]
    assert loo["most_influential_cluster"] == "a"
    assert loo["most_influential_cluster_size"] == 10
    assert loo["most_influential_shift_pp"] == pytest.approx((4 / 14 - 14 / 24) * 100)
    with pytest.raises(ValueError):
        us.cluster_ratio_stats([1.0, 0.0], ["a", "a"])


def test_paired_difference_bounds_bracket_the_true_paired_variance() -> None:
    # 100 frames: 5 flip 1->0, 2 flip 0->1, so diff = 0.03 and discordance = 0.07.
    a = [1.0] * 60 + [1.0] * 5 + [0.0] * 2 + [0.0] * 33
    b = [1.0] * 60 + [0.0] * 5 + [1.0] * 2 + [0.0] * 33
    n = len(a)
    pa, pb = sum(a) / n, sum(b) / n
    true_se_pp = math.sqrt((0.07 - 0.03**2) / n) * 100
    capped = us.paired_difference_bounds(pa, pb, n, discordance_cap=0.07)
    assert capped["diff_pp"] == pytest.approx(3.0)
    assert capped["se_max_pp"] == pytest.approx(true_se_pp)
    assert capped["discordance_cap_source"] == "recorded"
    free = us.paired_difference_bounds(pa, pb, n, discordance_cap=None)
    assert free["se_min_pp"] <= true_se_pp <= free["se_max_pp"]
    assert free["discordance_cap_source"] == "frechet"
    assert free["discordance_max"] == pytest.approx(min(pa + pb, 2 - pa - pb))
    with pytest.raises(ValueError):
        us.paired_difference_bounds(pa, pb, n, discordance_cap=0.01)


def test_manski_bounds_contain_the_answered_rate_and_have_the_missing_share_as_width() -> None:
    b = us.manski_bounds(90, 98, 2)
    assert b["all_missing_negative"] == pytest.approx(0.90)
    assert b["all_missing_positive"] == pytest.approx(0.92)
    assert b["all_missing_negative"] <= b["answered_only"] <= b["all_missing_positive"]
    assert b["width_pp"] == pytest.approx(2.0)


def test_auroc_and_risk_coverage_on_a_perfectly_ranked_toy() -> None:
    conf = [0.9, 0.8, 0.7, 0.6]
    correct = [True, True, False, False]
    assert us.auroc_error_detection(conf, correct) == 1.0
    assert us.auroc_error_detection(conf, [True] * 4) is None
    assert us.auroc_error_detection([0.5, 0.5], [True, False]) == 0.5
    rows = us.risk_coverage(conf, correct, (0.0, 0.75, 0.95))
    assert [r["coverage"] for r in rows] == [1.0, 0.5, 0.0]
    assert [r["selective_accuracy"] for r in rows] == [0.5, 1.0, None]


def test_equal_mass_ece_is_the_gap_when_every_bin_is_overconfident() -> None:
    conf = [0.99, 0.98, 0.97, 0.96, 0.95, 0.94]
    correct = [True, False, True, False, True, False]
    gap = sum(conf) / 6 - 0.5
    for bins in (1, 2, 3):
        assert us.equal_mass_ece(conf, correct, bins) == pytest.approx(gap)


def test_floor_search_agrees_with_the_cascade_lower_bound() -> None:
    from vernier.distil.cascade import _wilson_lower_bound

    conf = [0.99] * 30 + [0.6] * 30
    correct = [True] * 30 + [True, False] * 15
    found = us.best_coverage_clearing_floor(conf, correct, 0.8)
    hit = found["largest_coverage_with_lower_bound_at_floor"]
    assert hit["coverage"] == 0.5 and hit["threshold"] == 0.99
    assert hit["wilson_lower_one_sided_95"] == pytest.approx(_wilson_lower_bound(30, 30, 0.95))
    assert us.best_coverage_clearing_floor([0.9, 0.8], [False, False], 0.8)[
        "largest_coverage_with_lower_bound_at_floor"
    ] is None


# ---- the committed artifact ------------------------------------------------------------


def test_committed_artifact_and_report_equal_a_fresh_run_byte_for_byte(fresh: dict[str, Any]) -> None:
    assert _ARTIFACT.read_text() == us.render(fresh)
    assert _REPORT.read_text() == us.render_report(fresh)


def test_artifact_is_labelled_post_hoc_and_names_its_decision(committed: dict[str, Any]) -> None:
    assert committed["status"] == "post_hoc_exploratory"
    assert committed["decision"] == "D108"
    assert "## D108" in (_ROOT / "docs" / "DECISIONS.md").read_text()


def test_clustering_block_agrees_with_the_registered_h2_artifacts(committed: dict[str, Any]) -> None:
    for arm in ("S10k-U", "S10k-S"):
        h2 = json.loads((_ROOT / "data" / f"h2_design_effect.{arm}.json").read_text())
        block = committed["clustering"]["arms"][arm]
        assert block["n_ok"] == h2["n_ok"]
        for task, t in block["tasks"].items():
            reg = h2["tasks"][task]
            assert t["worker"]["point_estimate"] == pytest.approx(reg["point_estimate"], rel=1e-9)
            assert t["factory"]["point_estimate"] == pytest.approx(reg["point_estimate"], rel=1e-9)
            assert t["worker"]["n_clusters"] == h2["clusters"]["n_clusters"]
            # Three estimators of one quantity: closed forms within 15% of the bootstrap.
            assert t["worker"]["deff_linearised"] == pytest.approx(reg["design_effect"], rel=0.15)
            assert t["worker"]["deff_jackknife"] == pytest.approx(t["worker"]["deff_linearised"], rel=0.05)
            # The registered H2 verdict is not re-decided; the flag must not contradict it silently.
            assert t["worker_deff_reaches_h2_threshold_any_estimator"] is (
                max(t["worker"]["deff_linearised"], t["worker"]["deff_jackknife"], reg["design_effect"])
                >= h2["h2_threshold"]
            )
            lo = t["worker"]["leave_one_cluster_out"]
            assert lo["min_estimate"] <= t["worker"]["point_estimate"] <= lo["max_estimate"]


def test_factory_design_effect_agrees_with_the_posthoc_bootstrap(committed: dict[str, Any]) -> None:
    posthoc = json.loads((_ROOT / "data" / "cluster_posthoc.json").read_text())["raw_corpus_clustering"]
    for arm, block in committed["clustering"]["arms"].items():
        for task, t in block["tasks"].items():
            assert t["factory"]["n_clusters"] == posthoc[arm]["factory_clusters"]["n_clusters"]
            assert t["factory"]["deff_linearised"] == pytest.approx(
                posthoc[arm]["tasks"][task]["factory_deff"], rel=0.25
            )


def test_prompt_variant_block_restates_the_committed_sweep(committed: dict[str, Any]) -> None:
    e5 = json.loads((_ROOT / "data" / "e5_full_n2000.json").read_text())
    sweep = committed["prompt_variants"]["sweep"]
    for fam, key in (("hand_count", "hand_count"), ("manipulation", "manipulation")):
        rates = e5[f"{key}_rates_by_variant"]
        block = sweep[fam]
        assert set(block["variants"]) == set(rates)
        for v, b in block["variants"].items():
            assert b["k"] / b["n"] == pytest.approx(rates[v])
            assert b["wilson"]["lo"] < rates[v] < b["wilson"]["hi"]
        assert block["observed_spread_pp"] == pytest.approx(e5["H3"][f"{key}_spread_pp"])
        assert block["spread_upper_bound_familywise_pp"] >= block["observed_spread_pp"]
        assert block["spread_upper_bound_familywise_deff_inflated_pp"] >= block["spread_upper_bound_familywise_pp"]
        assert block["per_frame_instability"]["rate"] == pytest.approx(1 - e5[f"{key}_ipr_par"]["ipr"])
        for c in block["pairwise_contrasts"].values():
            assert c["discordance_min"] <= c["discordance_max"] <= block["per_frame_instability"]["rate"] + 1e-12
            assert c["ci_conservative_pp"]["lo"] <= c["ci_narrowest_pp"]["lo"] + 1e-9
            assert c["ci_conservative_pp"]["hi"] >= c["ci_narrowest_pp"]["hi"] - 1e-9
    h3 = sweep["H3_sensitivity"]
    assert h3["committed_manipulation_spread_at_least_5pp"] is e5["H3"]["manipulation_spread_at_least_5pp"]
    assert h3["committed_p3_glove_moves_hand_count_by_at_least_2pp"] is e5["H3"]["p3_glove_moves_hand_count_by_at_least_2pp"]
    assert abs(h3["glove_shift_observed_pp"]) == pytest.approx(abs(e5["H3"]["p3_glove_diff_pp"]))


def test_applied_design_effect_is_the_largest_registered_worker_one(committed: dict[str, Any]) -> None:
    applied = committed["prompt_variants"]["cluster_caveat"]["applied_design_effect"]["design_effect"]
    registered = [
        json.loads((_ROOT / "data" / f"h2_design_effect.{arm}.json").read_text())["design_effect_max"]
        for arm in ("S10k-U", "S10k-S")
    ]
    assert applied == pytest.approx(max(registered))


def test_non_response_counts_match_the_registered_runs(committed: dict[str, Any]) -> None:
    nr = committed["abstention_calibration"]["judge_non_response"]
    for arm in ("S10k-U", "S10k-S"):
        h2 = json.loads((_ROOT / "data" / f"h2_design_effect.{arm}.json").read_text())
        assert nr[arm]["n_answered"] == h2["n_ok"]
        assert nr[arm]["n_total"] == h2["n_responses"]
        for b in nr[arm]["bounds"].values():
            assert b["all_missing_negative"] <= b["answered_only"] <= b["all_missing_positive"]
    e2 = json.loads((_ROOT / "data" / "e2_full_n10000.json").read_text())
    for variant, block in e2["per_variant"].items():
        assert nr[f"E10k-ego.{variant}"]["n_missing"] == block["n_total"] - block["n_ok"]


def test_selective_prevalence_is_monotone_in_abstention_and_starts_at_the_registered_rate(
    committed: dict[str, Any],
) -> None:
    arms = committed["abstention_calibration"]["selective_prevalence_raw_corpus"]["arms"]
    for arm, block in arms.items():
        h2 = json.loads((_ROOT / "data" / f"h2_design_effect.{arm}.json").read_text())
        grid = block["by_threshold"]
        assert block["n_ok_without_logprob"] == 0
        assert grid[0]["n_abstained"] == 0
        assert grid[0]["hand_ge1"]["rate_among_answered"] == pytest.approx(
            h2["tasks"]["hand_ge1"]["point_estimate"], rel=1e-9
        )
        abstained = [g["n_abstained"] for g in grid]
        assert abstained == sorted(abstained)


def test_judge_calibration_reproduces_the_committed_ece_and_never_scores_manipulation(
    committed: dict[str, Any],
) -> None:
    jc = committed["abstention_calibration"]["judge_hand_count_calibration"]
    wave4 = json.loads((_ROOT / "data" / "wave4_analysis.json").read_text())
    assert jc["committed_ece"]["reproduced"] is True
    assert jc["overall"]["n"] == wave4["H7_calibration"]["hand_count"]["n"] == wave4["n_primary"]
    assert jc["overall"]["ece_equal_width"]["10"] == pytest.approx(wave4["H7_calibration"]["hand_count"]["ece"])
    assert jc["overall"]["accuracy"] == pytest.approx(wave4["H4"]["hand_count"]["raw_agreement"])
    assert jc["manipulation"]["status"] == "not_computed"
    ci = jc["overall"]["ece_10_equal_width_bootstrap_ci"]
    assert ci["lo"] <= jc["overall"]["ece_equal_width"]["10"] <= ci["hi"]
    assert sum(v["n"] for v in jc["per_corpus"].values()) == jc["overall"]["n"]
    full = jc["overall"]["risk_coverage"][0]
    assert full["coverage"] == 1.0 and full["selective_accuracy"] == pytest.approx(jc["overall"]["accuracy"])


def test_probe_view_matches_the_committed_h6_figures_and_does_not_overturn_them(
    committed: dict[str, Any],
) -> None:
    pa = committed["abstention_calibration"]["probe_abstention"]
    wave4 = json.loads((_ROOT / "data" / "wave4_analysis.json").read_text())["h6_a8_baseline"]
    rung1 = json.loads((_ROOT / "data" / "rung1_distillation.json").read_text())
    ev = pa["human_gold_evaluation_half"]
    assert ev["n"] == rung1["n_eval_gold"]
    assert pa["human_gold_calibration_half"]["n"] == rung1["n_calibration_gold"]
    assert ev["accuracy"] == pytest.approx(wave4["human_gold_eval_split"]["hand_count_ternary"]["raw_agreement"])
    assert pa["teacher_fidelity_holdout"]["accuracy"] == pytest.approx(rung1["fidelity_vs_gemini_2_5_flash"])
    # The registered run calibrated on the calibration half and found the floor unreachable.
    assert pa["human_gold_calibration_half"]["floor_search"]["largest_coverage_with_lower_bound_at_floor"] is None
    assert pa["registered_result"] == {
        "source": "data/rung1_distillation.json",
        "floor_reached": rung1["floor_reached"],
        "holds": rung1["holds"],
    }
    for name in ("human_gold_evaluation_half", "human_gold_calibration_half", "human_gold_both_halves"):
        hit = pa[name]["floor_search"]["largest_coverage_with_lower_bound_at_floor"]
        assert pa[name]["optimistic_search_reaches_target_coverage"] is (
            hit is not None and hit["coverage"] >= rung1["target_coverage"]
        )


def test_report_is_marked_generated_and_carries_the_negative_results(committed: dict[str, Any]) -> None:
    text = _REPORT.read_text()
    assert "GENERATED by scripts/uncertainty_sensitivity.py" in text
    assert "Post hoc and exploratory" in text
    assert "H6 holds no" in text
    assert "(H2) on any of boot, lin, jack" in text


def test_the_h2_column_says_which_level_and_which_threshold_it_compares(committed: dict[str, Any]) -> None:
    """The column once read "H2 threshold reached by any" beside factory design effects above
    the threshold, with "no" in every row (D120). It is the worker level, and it now says so."""
    text = _REPORT.read_text()
    assert "H2 threshold reached by any" not in text
    tasks = [t for a in committed["clustering"]["arms"].values() for t in a["tasks"].values()]
    thresholds = {t["h2_threshold"] for t in tasks}
    assert len(thresholds) == 1
    bar = f"{thresholds.pop():.0f}"
    header = next(line for line in text.splitlines() if line.startswith("| draw | task | rate % | worker deff boot"))
    assert header.rstrip(" |").endswith(f"worker deff ≥ {bar} (H2) on any of boot, lin, jack")
    assert "The factory columns are post hoc and are not part of that comparison" in text
    # The ambiguity was real: the factory level does exceed the threshold where the column says no.
    assert any(
        t["factory"]["deff_linearised"] >= t["h2_threshold"] and not t["worker_deff_reaches_h2_threshold_any_estimator"]
        for t in tasks
    )


# ---- D232: PPI++ variance-only cluster decomposition ---------------------------------


def test_ppi_variance_components_rebuild_the_estimators_printed_se() -> None:
    import numpy as np
    import ppi_coverage_posthoc as ppi_cov

    table = [[3, 0], [2, 58]]
    unl_pos, big_n = 131, 137
    comp = us.ppi_variance_components(table, unl_pos, big_n)
    counts = [np.array([float(table[i][j])]) for i in (0, 1) for j in (0, 1)]
    _theta, se = ppi_cov.ppi_from_counts(counts[0], counts[1], counts[2], counts[3], np.array([float(unl_pos)]), big_n)
    assert comp["printed_se"] == pytest.approx(float(se[0]), abs=1e-12)
    assert comp["gold_variance"] + comp["unlabelled_variance"] == pytest.approx(comp["printed_variance"])
    assert comp["gold_share_of_printed_variance"] + comp["unlabelled_share_of_printed_variance"] == pytest.approx(1.0)


def test_normal_scale_coverage_is_nominal_without_inflation_and_falls_with_inflation() -> None:
    assert us.normal_scale_coverage(1.0) == pytest.approx(0.95)
    assert us.normal_scale_coverage(1.1) < us.normal_scale_coverage(1.05) < 0.95
    with pytest.raises(ValueError):
        us.normal_scale_coverage(0.0)


def test_ppi_cluster_variance_block_reconciles_inputs_and_copies_no_verdict(committed: dict[str, Any]) -> None:
    block = committed["ppi_cluster_variance"]
    assert block["summary"]["max_abs_diff_from_committed_printed_se"] < 1e-10
    assert block["summary"]["min_normal_scale_coverage_prevalence"] < 0.95
    cluster = json.loads((_ROOT / "data" / "cluster_posthoc.json").read_text())["evaluation_cluster_sensitivity"]["arms"]
    profile = json.loads((_ROOT / "data" / "ppi_coverage_profile_posthoc.json").read_text())["gold_clustering"]["arms"]
    for arm in ("open_judge_gold_pool", "vendor_full_arm"):
        arm_key = {"open_judge_gold_pool": "open_judge_arm", "vendor_full_arm": "vendor_full_arm"}[arm]
        for task in ("hand_count", "manipulation"):
            ego = block["prevalence"][arm]["egocentric-10k"][task]
            row = ego["cluster_scenarios"]["egocentric_committed_model1"]
            committed_deffs = cluster[arm_key]["egocentric_10k_prevalence"][task]
            assert row["both"]["gold_deff"] == pytest.approx(committed_deffs["model1_ego_deff_gold"])
            assert row["both"]["unlabelled_deff"] == pytest.approx(committed_deffs["model1_ego_deff_unl"])
            mc = row["mc_comparison"]["plug_in"]
            committed_mc = profile[arm][task]["egocentric_10k_prevalence"]["scenarios"]["plug_in"]
            assert mc["coverage_independent_frames_monte_carlo"] == committed_mc["coverage_independent_frames"]
            assert mc["coverage_both_clustered_monte_carlo"] == committed_mc["coverage_both_clustered"]
            assert row["both"]["normal_scale_coverage"] == pytest.approx(
                us.normal_scale_coverage(row["both"]["se_inflation_ratio"]), abs=2e-10
            )
            epic_rows = block["prevalence"][arm]["epic-kitchens-100"][task]["cluster_scenarios"]
            assert len(epic_rows) == 3
            assert all(r["both"]["se_inflation_ratio"] >= 1.0 for r in epic_rows.values())
            ego4d = block["prevalence"][arm]["ego4d"][task]["cluster_scenarios"]
            assert ego4d["status"] == "not_computed"
            margin_rows = block["margins"]["egocentric-10k_minus_epic-kitchens-100"][arm][task]["cluster_scenarios"]
            assert len(margin_rows) == 3
            for row_m in margin_rows.values():
                assert row_m["printed_variance"] == pytest.approx(
                    block["margins"]["egocentric-10k_minus_epic-kitchens-100"][arm][task]["printed_variance"]
                )


def test_d232_boundary_is_generated_and_judge_agreement_counts_match_their_source(committed: dict[str, Any]) -> None:
    assert committed["extended_by"] == "D232"
    assert "## D232" in (_ROOT / "docs" / "DECISIONS.md").read_text()
    block = committed["ppi_cluster_variance"]
    dep = json.loads((_ROOT / "data" / "judge_error_dependence_posthoc.json").read_text())
    for task, row in block["judge_agreement_upper_bound"]["overcall_frames"].items():
        assert row == dep["error_dependence"][task]["overcall_frames"]
    assert block["judge_agreement_upper_bound"]["exact_tests_below_alpha"] == dep["summary"]["exact_tests_below_alpha"]
    text = _REPORT.read_text()
    assert "## 4. PPI++ intervals: variance-only cluster decomposition" in text
    assert "## 5. Registered/post-hoc boundary and judge agreement" in text
    assert "not two independent opinions" in text
    assert "not a measurement of it" in text
    assert "No interval is corrected and no registered verdict is re-decided" in text
