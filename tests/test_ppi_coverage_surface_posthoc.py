"""Tests for `scripts/ppi_coverage_surface_posthoc.py` (D143, rebuilt as D151: three attacks on D133's profile)."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scipy.stats import fisher_exact

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import ppi_coverage_posthoc as base  # noqa: E402
import ppi_coverage_profile_posthoc as prof  # noqa: E402
import ppi_coverage_surface_posthoc as surf  # noqa: E402

_ARTIFACT = _ROOT / "data" / "ppi_coverage_surface_posthoc.json"
_D119 = _ROOT / "data" / "ppi_coverage_posthoc.json"
_D133 = _ROOT / "data" / "ppi_coverage_profile_posthoc.json"

_TABLES = [
    ([[2, 0], [3, 58]], 9453, 9800),
    ([[10, 1], [3, 16]], 4000, 9800),
    ([[1, 6], [9, 2]], 80, 170),  # both rows the other way round
]


@pytest.fixture(scope="module")
def artifact() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(_ARTIFACT.read_text())
    return loaded


@pytest.fixture(scope="module")
def d119() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(_D119.read_text())
    return loaded


@pytest.fixture(scope="module")
def d133() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(_D133.read_text())
    return loaded


def _cells(block: dict[str, Any]) -> list[dict[str, Any]]:
    return [c for a in block.values() for co in a.values() for c in co.values()]


# ── the surface ──────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("table", "unl_pos", "big_n"), _TABLES)
def test_the_diagonal_of_the_surface_is_d133s_path(table: list[list[int]], unl_pos: int, big_n: int) -> None:
    for point in surf.ROW_POINTS:
        assert surf.population_two_rows(table, unl_pos, big_n, point, point) == prof.population_at(table, unl_pos, big_n, *point)


@pytest.mark.parametrize(("table", "unl_pos", "big_n"), _TABLES)
def test_each_row_moves_on_its_own_and_the_limit_has_no_judge_error(table: list[list[int]], unl_pos: int, big_n: int) -> None:
    (n00, n01), (n10, n11) = table
    a, b = ("lower", 0.95), ("upper", 0.99)
    mixed = surf.population_two_rows(table, unl_pos, big_n, a, b)
    assert mixed["q_given_judge_no"] == prof.population_at(table, unl_pos, big_n, *a)["q_given_judge_no"]
    assert mixed["q_given_judge_yes"] == prof.population_at(table, unl_pos, big_n, *b)["q_given_judge_yes"]
    assert mixed["true_prevalence"] == pytest.approx(
        mixed["p_judge_positive"] * mixed["q_given_judge_yes"] + (1 - mixed["p_judge_positive"]) * mixed["q_given_judge_no"]
    )
    limit = surf.population_two_rows(table, unl_pos, big_n, surf.ROW_POINTS[0], surf.ROW_POINTS[0])
    assert (limit["q_given_judge_no"] if n01 <= n00 else 1 - limit["q_given_judge_no"]) == 0.0
    assert (1 - limit["q_given_judge_yes"] if n10 <= n11 else limit["q_given_judge_yes"]) == 0.0


def test_surface_summaries_are_derived_from_the_matrices_and_from_d133(artifact: dict[str, Any], d133: dict[str, Any]) -> None:
    block = artifact["two_row_surface"]
    points = [(p["side"], p["confidence_level"]) for p in block["row_points"]]
    assert points == list(surf.ROW_POINTS)
    band = [i for i, p in enumerate(points) if p[1] <= base.LEVEL]
    for kind, d133_kind in (("prevalence", "prevalence"), ("margins", "margins")):
        for arm, by_a in block[kind].items():
            for key, by_b in by_a.items():
                for task, cell in by_b.items():
                    ref = d133["error_rate_profile"][d133_kind][arm][key][task]
                    cov = np.array(cell["coverage"])
                    assert cov.shape == (len(points), len(points))
                    assert cell["surface_min_coverage"] == cov.min()
                    i, j = points.index((cell["surface_min_at"]["judge_no_row"]["side"], cell["surface_min_at"]["judge_no_row"]["confidence_level"])), \
                        points.index((cell["surface_min_at"]["judge_yes_row"]["side"], cell["surface_min_at"]["judge_yes_row"]["confidence_level"]))
                    assert cov[i, j] == cov.min()
                    assert cell["surface_min_rows_differ"] is (i != j)
                    assert cell["surface_min_both_rows_not_rejected"] == cov[np.ix_(band, band)].min()
                    assert cell["own_diagonal_min_coverage"] == np.diag(cov).min()
                    assert cell["coverage_at_no_judge_error_limit"] == cov[0, 0]
                    assert cell["d133_path_min_coverage"] == ref["profile_min_coverage"]
                    assert cell["d133_path_min_not_rejected_at_alpha"] == ref["profile_min_not_rejected_at_alpha"]
                    assert cell["below_d133_path_min_by"] == pytest.approx(ref["profile_min_coverage"] - cov.min(), abs=1e-9)
                    # the committed path and this diagonal are two streams of the same populations
                    committed = {(r["side"], r["confidence_level"]): r for r in ref["path"]}
                    for n, p in enumerate(points):
                        if p in committed:
                            se = math.hypot(committed[p]["coverage_mc_se"], math.sqrt(cov[n, n] * (1 - cov[n, n]) / block["replicates"]))
                            assert abs(cov[n, n] - committed[p]["coverage"]) <= 6 * se + 1e-9
    s = artifact["summary"]
    prev, marg = _cells(block["prevalence"]), _cells(block["margins"])
    assert (s["n_prevalence_cells"], s["n_margin_cells"]) == (len(prev), len(marg)) == (12, 8)
    assert s["surface_prevalence_min_coverage"] == min(c["surface_min_coverage"] for c in prev)
    assert s["surface_margin_min_coverage"] == min(c["surface_min_coverage"] for c in marg)
    assert s["surface_prevalence_min_coverage_both_rows_not_rejected"] == min(c["surface_min_both_rows_not_rejected"] for c in prev)
    assert s["n_prevalence_cells_below_d133_path_min"] == sum(1 for c in prev if c["below_d133_path_min_by_in_mc_se"] > 6)
    assert s["n_margin_cells_below_d133_path_min_where_not_rejected"] == sum(1 for c in marg if c["below_d133_path_min_not_rejected_by_in_mc_se"] > 6)
    assert s["n_prevalence_cells_surface_min_rows_differ"] == sum(1 for c in prev if c["surface_min_rows_differ"])
    assert s["d133_profile_prevalence_min_coverage"] == d133["summary"]["profile_prevalence_min_coverage"]
    assert s["d133_profile_margin_min_coverage"] == d133["summary"]["profile_margin_min_coverage"]


# ── rater error ──────────────────────────────────────────────────────────────────────────────


def test_true_rate_inverts_the_misclassification() -> None:
    for pi in (0.0, 0.3, 0.92, 1.0):
        for shape in surf.ERROR_SHAPES:
            fp, fn = surf.error_rates(shape, 0.07)
            r = pi * (1 - fn) + (1 - pi) * fp
            assert surf.true_rate(r, fp, fn) == pytest.approx(pi, abs=1e-12)
    assert surf.true_rate(0.9, 0.0, 0.0) == 0.9
    assert surf.true_rate(0.02, 0.05, 0.0) is None  # fewer positives than the false alarms alone give
    assert surf.true_rate(0.98, 0.0, 0.05) is None
    assert surf.true_rate(0.5, 0.5, 0.5) is None


def test_flip_rate_reproduces_the_discordant_share() -> None:
    for share in (0.0, 0.05, 0.2, 0.49):
        e = surf.flip_rate_from_discordance(share)
        assert 2 * e * (1 - e) == pytest.approx(share, abs=1e-12)
        assert 0 <= e < 0.5
    assert surf.flip_rate_from_discordance(0.6) == 0.5


def test_relabel_anchor_counts_the_pairs_the_registered_analysis_counts(artifact: dict[str, Any]) -> None:
    anchor = surf.retest_anchor()
    committed = json.loads((_ROOT / "data" / "wave4_analysis.json").read_text())["intra_rater"]
    for task in base.TASKS:
        a = anchor[task]
        assert a["n_pairs"] == committed[task]["n_pairs"]
        assert a["n_discordant_binary"] == a["n_primary_positive_relabel_negative"] + a["n_primary_negative_relabel_positive"]
        assert a["discordant_share_upper_bound_one_sided"] == base._cp_upper(a["n_discordant_binary"], a["n_pairs"])
        assert a["flip_rate_plug_in"] <= a["flip_rate_at_upper_bound"]
        stored = artifact["rater_error"]["relabel_anchor"]["tasks"][task]
        assert stored["n_discordant_binary"] == a["n_discordant_binary"]
        assert stored["flip_rate_at_upper_bound"] == pytest.approx(a["flip_rate_at_upper_bound"], rel=1e-9)
        assert artifact["summary"]["relabel_n_discordant_binary"][task] == a["n_discordant_binary"]


def test_rater_error_only_moves_the_target(artifact: dict[str, Any], d119: dict[str, Any]) -> None:
    block = artifact["rater_error"]
    for arm, by_corpus in block["prevalence"].items():
        for corpus, by_task in by_corpus.items():
            for task, by_scenario in by_task.items():
                for scenario, cell in by_scenario.items():
                    ref = d119["prevalence"][arm][corpus][task]["scenarios"][scenario]
                    # the same population D119 simulated, from another stream
                    assert abs(cell["coverage_of_rater_positive_rate"] - ref["coverage"]) <= 6 * math.sqrt(2) * ref["coverage_mc_se"] + 1e-9
                    r = cell["rater_positive_rate"]
                    names = {row["rate_name"] for row in cell["rows"]}
                    assert names == {"0.01", "0.02", "0.05", "0.1", "relabel_plug_in", "relabel_upper_bound"}
                    for row in cell["rows"]:
                        fp, fn = surf.error_rates(row["shape"], row["rate"])
                        truth = surf.true_rate(r, fp, fn)
                        if truth is None:
                            assert row == {"shape": row["shape"], "rate_name": row["rate_name"], "rate": row["rate"], "true_value": None}
                            continue
                        assert row["true_value"] == pytest.approx(truth, rel=1e-8)
                        assert row["target_shift_pp"] == pytest.approx((r - truth) * 100, abs=1e-6)
                        if row["rate"] == 0.0:
                            assert row["coverage_of_true_value"] == cell["coverage_of_rater_positive_rate"]
                        # misses hide positives, false alarms invent them
                        if row["shape"] == "misses_only":
                            assert truth >= r
                        if row["shape"] == "false_alarms_only":
                            assert truth <= r


def test_margin_rows_with_error_in_one_corpus_leave_the_other_alone(artifact: dict[str, Any]) -> None:
    block = artifact["rater_error"]
    for arm, by_key in block["margins"].items():
        for key, by_task in by_key.items():
            left, right = key.split("_minus_")
            for task, by_scenario in by_task.items():
                assert set(by_scenario) == set(surf.MARGIN_SCENARIOS)
                for scenario, cell in by_scenario.items():
                    lr = block["prevalence"][arm][left][task][scenario]["rater_positive_rate"]
                    rr = block["prevalence"][arm][right][task][scenario]["rater_positive_rate"]
                    assert cell["rater_positive_margin_pp"] == pytest.approx((lr - rr) * 100, abs=1e-6)
                    for row in cell["rows"]:
                        fp, fn = surf.error_rates(row["shape"], row["rate"])
                        lt = lr if row["error_in"] == "right_only" else surf.true_rate(lr, fp, fn)
                        rt = rr if row["error_in"] == "left_only" else surf.true_rate(rr, fp, fn)
                        if lt is None or rt is None:
                            assert row["true_value"] is None
                        else:
                            assert row["true_value"] == pytest.approx(lt - rt, abs=1e-8)


def test_gap_explained_by_one_corpus_error_closes_the_gap(artifact: dict[str, Any], d119: dict[str, Any]) -> None:
    need = surf.gap_explained_by_differential_error(0.9, 0.6)
    assert surf.true_rate(0.6, 0.0, need["miss_rate_on_lower_corpus_only"]) == pytest.approx(0.9)
    assert surf.true_rate(0.9, need["false_alarm_rate_on_higher_corpus_only"], 0.0) == pytest.approx(0.6)
    assert surf.gap_explained_by_differential_error(0.6, 0.9) == need
    block = artifact["rater_error"]["gold_only_exact"]["comparisons"]
    for comparison, by_task in d119["gold_only_exact"]["comparisons"].items():
        for task, c in by_task.items():
            row = block[comparison][task]
            assert row["left_rater_positive_rate"] == pytest.approx(c["left"]["rater_positive"] / c["left"]["n_gold"], rel=1e-9)
            assert row["smallest_one_corpus_error_rate_explaining_gap"] == min(
                row["miss_rate_on_lower_corpus_only"], row["false_alarm_rate_on_higher_corpus_only"]
            )


# ── the exact test ───────────────────────────────────────────────────────────────────────────


def test_fisher_table_is_scipys_fisher_exact() -> None:
    table = surf.fisher_table(9, 6)
    for x1 in range(10):
        for x2 in range(7):
            ref = fisher_exact([[x1, 9 - x1], [x2, 6 - x2]]).pvalue
            assert table[x1, x2] == pytest.approx(ref, abs=1e-12)


def test_count_pmf_has_the_mean_and_the_design_effect() -> None:
    n, rate = 30, 0.63
    x = np.arange(n + 1)
    for deff in (1.0, 1.35, 2.5):
        pmf = surf.count_pmf(n, rate, deff)
        assert pmf.sum() == pytest.approx(1.0, abs=1e-10)
        mean = float(pmf @ x)
        var = float(pmf @ (x - mean) ** 2)
        assert mean == pytest.approx(n * rate, abs=1e-8)
        assert var == pytest.approx(deff * n * rate * (1 - rate), rel=1e-8)


def test_fisher_is_conservative_at_independence_and_overdispersion_inflates_it() -> None:
    table = surf.fisher_table(20, 12)
    observed = float(table[17, 5])
    at_one = surf.overdispersed_p(table, observed, 20, 12, 1.0, 1.0)[0]
    assert at_one <= observed + 1e-12  # a conditional test is valid unconditionally
    previous = at_one
    for d in (1.2, 1.6, 2.0, 3.0):
        p = surf.overdispersed_p(table, observed, 20, 12, d, d)[0]
        assert p > previous
        previous = p
    one_sided = surf.overdispersed_p(table, observed, 20, 12, 1.0, 3.0)[0]
    assert at_one < one_sided < previous


def test_exact_block_reproduces_d119_at_independence_and_reads_the_tipping_points_off_the_grid(
    artifact: dict[str, Any], d119: dict[str, Any], d133: dict[str, Any]
) -> None:
    block = artifact["exact_overdispersed"]
    assert set(block["variants"]) == set(surf.DEFF_VARIANTS)
    comparisons = d119["gold_only_exact"]["comparisons"]
    for name, variant in block["variants"].items():
        grid = variant["by_design_effect"]
        assert [r["design_effect"] for r in grid] == list(surf.DEFF_GRID)
        for test_name, test in grid[0]["tests"].items():
            c, t = test_name.split(":")
            assert test["p_value"] == test["fisher_exact_p_two_sided"] == comparisons[c][t]["fisher_exact_p_two_sided"]
            assert test["holm_adjusted_p"] == pytest.approx(comparisons[c][t]["holm_adjusted_p"], abs=1e-9)
        assert variant["rejecting_at_independence"] == sorted(
            f"{c}:{t}" for c, by_t in comparisons.items() for t, cell in by_t.items() if cell["rejects_equal_rates"]
        )
        for row in grid:
            holm = base.holm([t["p_value"] for t in row["tests"].values()])
            for test, adj in zip(row["tests"].values(), holm, strict=True):
                assert test["p_value"] == max(test["fisher_exact_p_two_sided"], test["tail_probability_largest_over_common_rate"])
                assert test["tail_probability_at_pooled_rate"] <= test["tail_probability_largest_over_common_rate"] + 1e-9
                assert test["holm_adjusted_p"] == pytest.approx(adj, abs=1e-9)
        for test_name, first in variant["first_design_effect_losing_rejection"].items():
            p = [(r["design_effect"], r["tests"][test_name]["holm_adjusted_p"]) for r in grid]
            # no rounding: the adjusted p never falls as the design effect grows
            assert all(b[1] >= a[1] - 1e-9 for a, b in zip(p, p[1:], strict=False))
            assert first == next((d for d, v in p if not v < block["alpha"]), None)
        firsts = [v for v in variant["first_design_effect_losing_rejection"].values() if v is not None]
        assert variant["first_design_effect_losing_any_rejection"] == (min(firsts) if firsts else None)
        assert artifact["summary"][f"exact_overdispersed_first_design_effect_losing_any_rejection_{name}"] == variant["first_design_effect_losing_any_rejection"]
    assert block["d133_rounded_effective_counts_first_loss"] == d133["summary"]["exact_first_design_effect_losing_any_rejection"]
    assert block["max_committed_gold_deff_any_corpus"] == d133["gold_only_exact_design_effect"]["max_committed_gold_deff_any_corpus"]


# ── the build ────────────────────────────────────────────────────────────────────────────────


def test_artifact_is_labelled_post_hoc_and_carries_no_verdict(artifact: dict[str, Any]) -> None:
    assert artifact["status"] == "post_hoc"
    assert artifact["decision"] == "D151"

    def keys(value: Any) -> set[str]:
        if isinstance(value, dict):
            return set(value) | {k for v in value.values() for k in keys(v)}
        if isinstance(value, list):
            return {k for v in value for k in keys(v)}
        return set()

    assert not {"holds", "verdict", "rejects_equal_rates"} & keys(artifact)


def test_small_build_is_deterministic_and_leaves_the_earlier_artifacts_alone() -> None:
    before = (_D119.read_bytes(), _D133.read_bytes())
    a = surf.render(surf.build(surface_replicates=1500, rater_replicates=3000))
    b = surf.render(surf.build(surface_replicates=1500, rater_replicates=3000))
    assert a == b
    assert (_D119.read_bytes(), _D133.read_bytes()) == before


def test_wired_into_the_gates() -> None:
    for script in ("check_deterministic_artifacts.py", "check_reproduction.py", "check_registered_boundaries.py"):
        assert "ppi_coverage_surface_posthoc" in (_ROOT / "scripts" / script).read_text()
    assert "ppi-coverage-surface:" in (_ROOT / "Makefile").read_text()
    assert "!data/ppi_coverage_surface_posthoc.json" in (_ROOT / ".gitignore").read_text()
