"""Tests for `scripts/ppi_coverage_posthoc.py` (D113: simulated coverage of the PPI++ intervals)."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import ppi_coverage_posthoc as cov  # noqa: E402

_ARTIFACT = _ROOT / "data" / "ppi_coverage_posthoc.json"


def _reference(table: list[list[int]], unl_pos: int, big_n: int) -> tuple[float, float]:
    """The iid branch of `vernier.estimation.ppi.ppi_estimate`, on per-frame arrays."""
    f = np.array([j for j in (0, 1) for r in (0, 1) for _ in range(table[j][r])], dtype=np.float64)
    y = np.array([r for j in (0, 1) for r in (0, 1) for _ in range(table[j][r])], dtype=np.float64)
    unl = np.array([1.0] * unl_pos + [0.0] * (big_n - unl_pos))
    var_f = float(f.var(ddof=1))
    lam = min(1.0, max(0.0, float(np.cov(f, y, ddof=1)[0, 1]) / var_f)) if var_f > 0 else 0.0
    theta = lam * float(unl.mean()) + float(y.mean()) - lam * float(f.mean())
    variance = float((y - lam * f).var(ddof=1)) / len(y) + lam**2 * float(unl.var(ddof=1)) / big_n
    return theta, math.sqrt(max(variance, 0.0))


@pytest.mark.parametrize(
    ("table", "unl_pos", "big_n"),
    [
        ([[3, 0], [2, 58]], 130, 137),
        ([[2, 0], [3, 58]], 9453, 9800),
        ([[10, 1], [3, 16]], 4000, 9800),
        ([[0, 0], [5, 25]], 100, 170),  # judge constant: lambda falls back to 0
        ([[5, 5], [10, 2]], 80, 170),  # negative covariance: lambda clipped to 0
        ([[12, 0], [0, 18]], 90, 170),  # perfect agreement: lambda 1, zero gold residual
    ],
)
def test_count_arithmetic_is_the_estimators(table: list[list[int]], unl_pos: int, big_n: int) -> None:
    a, b, c, d = (np.array([float(v)]) for row in table for v in row)
    theta, se = cov.ppi_from_counts(a, b, c, d, np.array([float(unl_pos)]), big_n)
    ref_theta, ref_se = _reference(table, unl_pos, big_n)
    assert float(theta[0]) == pytest.approx(ref_theta, abs=1e-12)
    assert float(se[0]) == pytest.approx(ref_se, abs=1e-9)


@pytest.mark.parametrize("scenario", cov.SCENARIOS)
def test_population_is_a_distribution_with_the_stated_truth(scenario: str) -> None:
    pop = cov.population([[2, 0], [3, 58]], 9453, 9800, scenario)
    p_f, q0, q1 = pop["p_judge_positive"], pop["q_given_judge_no"], pop["q_given_judge_yes"]
    assert all(0.0 <= p <= 1.0 for p in (p_f, q0, q1))
    assert pop["true_prevalence"] == pytest.approx(p_f * q1 + (1 - p_f) * q0)


def test_unknown_scenario_is_rejected() -> None:
    with pytest.raises(ValueError):
        cov.population([[2, 0], [3, 58]], 9453, 9800, "optimistic")


def test_large_gold_sample_reaches_nominal_coverage() -> None:
    """The simulator itself is not what produces undercoverage: with ample gold it reports 95%."""
    rng = np.random.default_rng(7)
    pop = cov.population([[200, 40], [60, 700]], 7000, 9800, "plug_in")
    theta, se = cov.simulate_arm(pop, 1000, 9800, 40_000, rng)
    cell = cov.coverage_cell(theta, se, pop["true_prevalence"], 1.96)
    assert abs(cell["coverage"] - cov.LEVEL) < 0.01


def test_committed_artifact_is_byte_identical_to_a_fresh_run() -> None:
    assert _ARTIFACT.read_text() == cov.render(cov.build()), "rerun `make ppi-coverage`"


def test_summary_is_derived_from_the_cells() -> None:
    data = json.loads(_ARTIFACT.read_text())
    prev = [
        s["coverage"]
        for arm in data["prevalence"].values() for corpus in arm.values()
        for cell in corpus.values() for s in cell["scenarios"].values()
    ]
    marg = [
        s["coverage"]
        for arm in data["margins"].values() for comp in arm.values()
        for cell in comp.values() for s in cell["scenarios"].values()
    ]
    summary = data["summary"]
    assert summary["prevalence_min_coverage"] == min(prev)
    assert summary["margin_min_coverage"] == min(marg)
    assert summary["n_scenario_cells"] == len(prev) + len(marg)
    assert data["status"] == "post_hoc"


def test_refuses_an_interval_it_cannot_reproduce(monkeypatch: pytest.MonkeyPatch) -> None:
    committed = cov._committed_margins()
    arm = cov.JUDGE_ARMS[0]
    key = next(iter(committed[arm]))
    committed[arm][key]["hand_count"]["se_pp"] += 0.01
    monkeypatch.setattr(cov, "_committed_margins", lambda: committed)
    with pytest.raises(SystemExit, match="does not match"):
        cov.build(replicates=200)


# ── D118: the fourth population, pairings, the exact test, overdispersion ────────────────────


@pytest.mark.parametrize("table", [[[2, 0], [3, 58]], [[10, 2], [1, 47]], [[9, 0], [4, 17]], [[3, 9], [20, 4]]])
def test_lower_bound_mirrors_upper_bound_around_the_observed_rates(table: list[list[int]]) -> None:
    """In each judge row the rarer answer's rate is ordered lower <= observed <= upper."""
    lower, plug, upper = (cov.population(table, 5000, 9800, s) for s in ("lower_bound", "plug_in", "upper_bound"))
    (n00, n01), (n10, n11) = table
    for key, rare_is_yes in (("q_given_judge_no", n01 <= n00), ("q_given_judge_yes", n11 < n10)):
        lo, mid, hi = (pop[key] if rare_is_yes else 1 - pop[key] for pop in (lower, plug, upper))
        assert lo <= mid + 1e-12 and mid <= hi + 1e-12
        assert lo < hi


def test_d113_populations_draw_what_they_drew_before_the_fourth_was_added() -> None:
    """The three D113 populations use the seed's own stream in D113's order; adding
    `lower_bound` (its own stream) must not move one of their figures."""
    replicates = 500
    rng = np.random.default_rng(cov.SEED)
    tables = cov.observed_tables()
    expected: dict[tuple[str, str, str, str], float] = {}
    for arm in cov.JUDGE_ARMS:
        for corpus, per_task in tables[arm].items():
            for task in cov.TASKS:
                cell = per_task[task]
                for scenario in cov.D113_SCENARIOS:
                    pop = cov.population(cell["table_judge_by_rater"], cell["unlabelled_judge_positive"], cell["n_unlabelled"], scenario)
                    theta, se = cov.simulate_arm(pop, cell["n_gold"], cell["n_unlabelled"], replicates, rng)
                    expected[(arm, corpus, task, scenario)] = cov.coverage_cell(theta, se, pop["true_prevalence"], 2.0)["coverage"]
    built = cov.build(replicates=replicates)
    for (arm, corpus, task, scenario), value in expected.items():
        assert built["prevalence"][arm][corpus][task]["scenarios"][scenario]["coverage"] == value


def test_holm_and_fisher() -> None:
    assert cov.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert cov.holm([0.5, 0.9]) == pytest.approx([1.0, 1.0])
    assert cov.fisher_two_sided(5, 10, 5, 10) == pytest.approx(1.0)
    assert cov.fisher_two_sided(10, 10, 0, 10) == pytest.approx(2 / math.comb(20, 10))


def test_overdispersed_unlabelled_count_has_the_stated_design_effect() -> None:
    """With judge and rater in perfect agreement the estimate is the unlabelled judge rate, so
    its variance is the unlabelled count's: `unl_deff` times the binomial one."""
    pop = {"p_judge_positive": 0.5, "q_given_judge_no": 0.0, "q_given_judge_yes": 1.0, "true_prevalence": 0.5}
    big_n, deff = 5000, 8.0
    plain, _ = cov.simulate_arm(pop, 200, big_n, 60_000, np.random.default_rng(3))
    over, _ = cov.simulate_arm(pop, 200, big_n, 60_000, np.random.default_rng(4), unl_deff=deff)
    binomial = 0.25 / big_n
    assert float(np.var(plain)) == pytest.approx(binomial, rel=0.05)
    assert float(np.var(over)) == pytest.approx(deff * binomial, rel=0.05)


def test_d118_blocks_are_derived_from_the_cells_and_the_committed_design_effects() -> None:
    data = json.loads(_ARTIFACT.read_text())
    summary = data["summary"]
    margin_cells = [(arm, key, task, c) for arm, a in data["margins"].items() for key, k in a.items() for task, c in k.items()]
    for _, _, _, c in margin_cells:
        assert set(c["scenario_pairs"]) == {f"{a}|{b}" for a in cov.SCENARIOS for b in cov.SCENARIOS}
        assert c["min_coverage_any_pair"] == min(p["coverage"] for p in c["scenario_pairs"].values())
        assert c["min_coverage_any_pair"] <= c["min_coverage"]
        cal, old = c["calibrated"], c["d113_three_populations"]["calibrated"]
        assert cal["critical_value"] >= old["critical_value"] >= c["normal"]["critical_value"]
        # the reading flips exactly when the tuned critical value passes the distance from zero
        if c["normal"]["excludes_zero"]:
            assert c["reading_changes"]["calibrated"] == (cal["critical_value"] > c["distance_from_zero_in_se"])
    assert summary["margin_readings_changed_calibrated"] == [
        f"{arm}:{key}:{task}" for arm, key, task, c in margin_cells if c["reading_changes"]["calibrated"]
    ]
    three = summary["d113_three_populations"]
    prev = [c for a in data["prevalence"].values() for co in a.values() for c in co.values()]
    assert three["prevalence_min_coverage"] == min(c["scenarios"][s]["coverage"] for c in prev for s in cov.D113_SCENARIOS)
    assert summary["prevalence_min_coverage"] <= three["prevalence_min_coverage"]

    exact = data["gold_only_exact"]["comparisons"]
    raw = [c["fisher_exact_p_two_sided"] for comp in exact.values() for c in comp.values()]
    assert [c["holm_adjusted_p"] for comp in exact.values() for c in comp.values()] == pytest.approx(cov.holm(raw))
    for comp in exact.values():
        for c in comp.values():
            left, right = c["left"], c["right"]
            assert c["fisher_exact_p_two_sided"] == pytest.approx(
                cov.fisher_two_sided(left["rater_positive"], left["n_gold"], right["rater_positive"], right["n_gold"])
            )

    sens = json.loads((_ROOT / "data" / "cluster_posthoc.json").read_text())["evaluation_cluster_sensitivity"]["arms"]
    for arm, per_task in data["dependence"]["arms"].items():
        block = sens[cov._CLUSTER_ARM[arm]]
        for task, cell in per_task.items():
            assert cell["egocentric_10k_prevalence"]["unlabelled_deff"] == block["egocentric_10k_prevalence"][task]["model1_ego_deff_unl"]
            grid = block["egocentric_minus_epic_margin"][task]["model1_epic_k37_grid"]
            assert [r["unlabelled_deff"] for r in cell["epic_grid"]] == [g["epic_deff_unl"] for g in grid]
