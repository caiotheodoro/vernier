"""Tests for `scripts/ppi_coverage_profile_posthoc.py` (D130: three attacks on D119's simulation)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import ppi_coverage_posthoc as base  # noqa: E402
import ppi_coverage_profile_posthoc as prof  # noqa: E402

_ARTIFACT = _ROOT / "data" / "ppi_coverage_profile_posthoc.json"
_D119 = _ROOT / "data" / "ppi_coverage_posthoc.json"

_TABLES = [
    ([[2, 0], [3, 58]], 9453, 9800),
    ([[10, 1], [3, 16]], 4000, 9800),
    ([[8, 2], [3, 47]], 100, 110),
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


@pytest.mark.parametrize(("table", "unl_pos", "big_n"), _TABLES)
def test_the_path_passes_through_d119s_two_bound_populations(table: list[list[int]], unl_pos: int, big_n: int) -> None:
    for side in prof.SIDES:
        assert prof.population_at(table, unl_pos, big_n, side, base.LEVEL) == base.population(table, unl_pos, big_n, f"{side}_bound")


@pytest.mark.parametrize(("table", "unl_pos", "big_n"), _TABLES)
def test_a_higher_confidence_moves_the_population_further_from_the_table(table: list[list[int]], unl_pos: int, big_n: int) -> None:
    (n00, n01), (n10, n11) = table

    def rarer(pop: dict[str, float]) -> tuple[float, float]:
        e0 = pop["q_given_judge_no"] if n01 <= n00 else 1 - pop["q_given_judge_no"]
        e1 = 1 - pop["q_given_judge_yes"] if n10 <= n11 else pop["q_given_judge_yes"]
        return e0, e1

    lower = [rarer(prof.population_at(table, unl_pos, big_n, "lower", c)) for c in prof.PROFILE_LEVELS]
    upper = [rarer(prof.population_at(table, unl_pos, big_n, "upper", c)) for c in prof.PROFILE_LEVELS]
    for row in (0, 1):
        assert all(a[row] >= b[row] for a, b in zip(lower, lower[1:], strict=False))
        assert all(a[row] <= b[row] for a, b in zip(upper, upper[1:], strict=False))
        assert lower[0][row] <= upper[0][row]


def test_unclustered_draws_are_the_base_scripts_draws() -> None:
    pop = base.population([[3, 1], [6, 53]], 9000, 9800, "plug_in")
    a = prof.simulate_arm_clustered(pop, 63, 9800, 500, np.random.default_rng(7))
    b = base.simulate_arm(pop, 63, 9800, 500, np.random.default_rng(7))
    assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1], equal_nan=True)


def test_clustered_gold_counts_keep_their_mean_and_gain_the_design_effect(monkeypatch: pytest.MonkeyPatch) -> None:
    pop = {"p_judge_positive": 0.8, "q_given_judge_no": 0.0, "q_given_judge_yes": 0.9, "true_prevalence": 0.72}
    seen: dict[str, Any] = {}

    def capture(n00: Any, n01: Any, n10: Any, n11: Any, unl: Any, big_n: int) -> tuple[Any, Any]:
        seen["counts"] = np.stack([n00, n01, n10, n11], axis=1)
        return n00, n00

    monkeypatch.setattr(base, "ppi_from_counts", capture)
    n, deff = 60, 1.5
    prof.simulate_arm_clustered(pop, n, 5000, 200_000, np.random.default_rng(11), gold_deff=deff)
    counts = seen["counts"]
    cells = np.array([0.2, 0.0, 0.08, 0.72])
    assert np.all(counts.sum(axis=1) == n)
    assert np.all(counts[:, 1] == 0)  # an impossible cell stays impossible
    assert counts.mean(axis=0) == pytest.approx(n * cells, abs=0.05)
    for i in (0, 2, 3):
        assert counts[:, i].var() / (n * cells[i] * (1 - cells[i])) == pytest.approx(deff, rel=0.03)


def test_exact_test_at_design_effect_one_is_d119s_and_counts_shrink(d119: dict[str, Any]) -> None:
    comparisons = d119["gold_only_exact"]["comparisons"]
    rows = prof.exact_under_design_effect(comparisons, (1.0, 2.0))
    for name, test in rows[0]["tests"].items():
        c, t = name.split(":")
        assert test["fisher_exact_p_two_sided"] == pytest.approx(comparisons[c][t]["fisher_exact_p_two_sided"], abs=1e-9)
        assert test["holm_adjusted_p"] == pytest.approx(comparisons[c][t]["holm_adjusted_p"], abs=1e-9)
        assert test["effective_left"]["n"] == comparisons[c][t]["left"]["n_gold"]
        halved = rows[1]["tests"][name]
        assert halved["effective_left"]["n"] == round(comparisons[c][t]["left"]["n_gold"] / 2)
        assert halved["effective_right"]["rater_positive"] == round(comparisons[c][t]["right"]["rater_positive"] / 2)
        assert halved["fisher_exact_p_two_sided"] >= test["fisher_exact_p_two_sided"]


def test_artifact_is_post_hoc_and_copies_d119_unchanged(artifact: dict[str, Any], d119: dict[str, Any]) -> None:
    assert artifact["status"] == "post_hoc"
    assert artifact["decision"] == "D130"
    assert artifact["replicates"] == d119["replicates"]
    assert set(artifact["seeds"].values()).isdisjoint(d119["seeds"].values())
    s = artifact["summary"]
    assert s["d119_prevalence_min_coverage"] == d119["summary"]["prevalence_min_coverage"]
    assert s["d119_margin_min_coverage"] == d119["summary"]["margin_min_coverage"]
    for arm, by_corpus in artifact["error_rate_profile"]["prevalence"].items():
        for corpus, by_task in by_corpus.items():
            for task, cell in by_task.items():
                was = d119["prevalence"][arm][corpus][task]
                assert cell["d119_four_population_min_coverage"] == was["min_coverage"]
                assert cell["table_judge_by_rater"] == was["table_judge_by_rater"]
                for row in cell["path"]:
                    if row["confidence_level"] == d119["level"]:
                        ref = was["scenarios"][f"{row['side']}_bound"]
                        assert row["population"] == pytest.approx(ref["population"], abs=1e-9)
                        # a different random stream: agreement within Monte Carlo error only
                        assert abs(row["coverage"] - ref["coverage"]) <= 6 * (row["coverage_mc_se"] + ref["coverage_mc_se"]) + 1e-9


def test_summary_is_derived_from_the_cells(artifact: dict[str, Any]) -> None:
    profile, s = artifact["error_rate_profile"], artifact["summary"]
    prev = [c for a in profile["prevalence"].values() for co in a.values() for c in co.values()]
    marg = [c for a in profile["margins"].values() for k in a.values() for c in k.values()]
    assert (s["n_prevalence_cells"], s["n_margin_cells"]) == (len(prev), len(marg)) == (12, 8)
    for cells, kind in ((prev, "prevalence"), (marg, "margin")):
        for c in cells:
            assert len(c["path"]) == len(prof.SIDES) * len(prof.PROFILE_LEVELS)
            assert c["profile_min_coverage"] == min(r["coverage"] for r in c["path"])
            inside = [r["coverage"] for r in c["path"] if r["confidence_level"] <= profile["d119_level"]]
            assert c["profile_min_not_rejected_at_alpha"] == min(inside)
            assert c["profile_min_coverage"] <= c["profile_min_not_rejected_at_alpha"]
            for r in c["path"]:
                assert r["one_sided_rejection_size"] == pytest.approx(1 - r["confidence_level"])
                assert r["coverage"] == pytest.approx(1 - r["miss_interval_above_truth"] - r["miss_interval_below_truth"], abs=1e-9)
        assert s[f"profile_{kind}_min_coverage"] == min(c["profile_min_coverage"] for c in cells)
        assert s[f"profile_{kind}_min_coverage_not_rejected"] == min(c["profile_min_not_rejected_at_alpha"] for c in cells)
        assert s[f"n_{kind}_cells_below_d119_min_somewhere"] == sum(c["covers_less_than_d119_min_somewhere"] for c in cells)
        assert s[f"n_{kind}_cells_below_d119_min_somewhere"] >= s[f"n_{kind}_cells_below_d119_min_where_not_rejected"]
        assert s[f"n_{kind}_cells_min_at_last_grid_level"] == sum(
            c["profile_min_at"]["confidence_level"] == prof.PROFILE_LEVELS[-1] for c in cells
        )


def test_gold_clustering_uses_the_committed_design_effects_and_d119s_coverage(artifact: dict[str, Any], d119: dict[str, Any]) -> None:
    block = artifact["gold_clustering"]
    sens = json.loads((_ROOT / "data" / "cluster_posthoc.json").read_text())["evaluation_cluster_sensitivity"]["arms"]
    deffs = []
    for arm, by_task in block["arms"].items():
        for task, cell in by_task.items():
            src = sens[base._CLUSTER_ARM[arm]]
            assert cell["egocentric_10k_prevalence"]["gold_deff"] == src["egocentric_10k_prevalence"][task]["model1_ego_deff_gold"]
            deffs.append(cell["egocentric_10k_prevalence"]["gold_deff"])
            was = d119["dependence"]["arms"][arm][task]
            for scenario, out in cell["egocentric_10k_prevalence"]["scenarios"].items():
                ref = was["egocentric_10k_prevalence"]["scenarios"][scenario]
                assert out["coverage_unlabelled_clustered_d119"] == ref["coverage"]
                assert out["coverage_independent_frames"] == ref["coverage_independent_frames"]
            for row, point, ref_row in zip(cell["epic_grid"], src["egocentric_minus_epic_margin"][task]["model1_epic_k37_grid"], was["epic_grid"], strict=True):
                assert row["gold_deff"] == point["epic_deff_gold"] == ref_row["gold_deff_not_simulated"]
                deffs.append(row["gold_deff"])
    assert block["max_committed_gold_deff"] == max(deffs)
    assert artifact["summary"]["gold_clustering_max_committed_gold_deff"] == max(deffs)
    assert artifact["summary"]["gold_clustering_min_coverage_both"] == min(b["min_coverage_both_clustered"] for b in block["by_scenario"].values())


def test_exact_tipping_point_is_read_off_the_grid(artifact: dict[str, Any]) -> None:
    block = artifact["gold_only_exact_design_effect"]
    grid = block["by_design_effect"]
    assert [r["design_effect"] for r in grid] == list(prof.DEFF_GRID)
    for name, first in block["first_design_effect_losing_rejection"].items():
        assert grid[0]["tests"][name]["rejects_equal_rates"]
        for row in grid:
            if first is None or row["design_effect"] < first:
                assert row["tests"][name]["rejects_equal_rates"]
            elif row["design_effect"] == first:
                assert not row["tests"][name]["rejects_equal_rates"]
    firsts = [v for v in block["first_design_effect_losing_rejection"].values() if v is not None]
    assert block["first_design_effect_losing_any_rejection"] == (min(firsts) if firsts else None)
    assert artifact["summary"]["exact_first_design_effect_losing_any_rejection"] == block["first_design_effect_losing_any_rejection"]
    survive = not firsts or min(firsts) > block["max_committed_gold_deff_any_corpus"]
    assert block["all_rejections_survive_max_committed_gold_deff"] is survive


def test_small_build_is_deterministic_and_leaves_d119s_artifact_alone() -> None:
    before = _D119.read_bytes()
    a = prof.render(prof.build(replicates=3000))
    b = prof.render(prof.build(replicates=3000))
    assert a == b
    assert _D119.read_bytes() == before


def test_wired_into_the_gates() -> None:
    for script in ("check_deterministic_artifacts.py", "check_reproduction.py", "check_registered_boundaries.py"):
        assert "ppi_coverage_profile_posthoc" in (_ROOT / "scripts" / script).read_text()
    assert "ppi-coverage-profile:" in (_ROOT / "Makefile").read_text()
