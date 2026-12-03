"""Tests for `scripts/deff_jackknife_coverage_posthoc.py`: simulated coverage of D171's intervals."""

from __future__ import annotations

import json
import math
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import cluster_posthoc  # noqa: E402
import deff_jackknife_coverage_posthoc as cov  # noqa: E402

_ARTIFACT = _ROOT / "data" / "deff_jackknife_coverage_posthoc.json"
_TOTALS = [(3, 5), (0, 2), (7, 9), (1, 1), (4, 12), (2, 2), (0, 6), (5, 8)]


def _arrays() -> tuple[cov.Floats, cov.Floats]:
    y = np.array([t[0] for t in _TOTALS], dtype=np.float64)
    m = np.array([t[1] for t in _TOTALS], dtype=np.float64)
    return y, m


def test_vectorised_jackknife_is_the_exact_one() -> None:
    y, m = _arrays()
    deff, se = cov.jackknife_batch(np.stack([y, y[::-1]]), np.stack([m, m[::-1]]))
    exact, variance = cluster_posthoc.jackknife_deff(_TOTALS)
    assert deff[0] == pytest.approx(float(exact), rel=1e-12)
    assert se[0] == pytest.approx(math.sqrt(float(variance)), rel=1e-10)
    # Cluster order does not matter.
    assert deff[1] == pytest.approx(deff[0], rel=1e-12) and se[1] == pytest.approx(se[0], rel=1e-10)


def test_a_degenerate_replicate_is_non_finite_and_counted() -> None:
    y = np.array([[0.0, 0.0, 0.0], [1.0, 2.0, 0.0]])
    m = np.array([[2.0, 3.0, 4.0], [2.0, 3.0, 4.0]])
    deff, se = cov.jackknife_batch(y, m)
    assert not np.isfinite(deff[0])
    cell, pivot = cov.coverage_cell(np.array([np.nan, 1.2, 0.9, 1.1]), np.array([0.1, 0.1, 0.0, 0.2]), 1.0)
    assert cell["n_degenerate"] == 2 and pivot.shape[0] == 2
    assert cell["normal"]["n_covered"] == 1  # 1.1 +/- 0.39 holds 1; 1.2 +/- 0.196 does not


def test_intra_cluster_correlation_gives_the_stated_design_effect_exactly() -> None:
    """`Var(sum y) / (n p (1 - p))` under a common correlation, in rationals, is the target."""
    _, m = _arrays()
    target = 1.75
    rho = Fraction(cov.rho_for(target, m))
    sizes = [t[1] for t in _TOTALS]
    n = sum(sizes)
    # Var(y_c) = m_c p (1 - p) (1 + (m_c - 1) rho) for the beta-binomial and for all-or-nothing.
    deff = sum(Fraction(mc) * (1 + (mc - 1) * rho) for mc in sizes) / n
    assert float(deff) == pytest.approx(target, rel=1e-12)
    with pytest.raises(ValueError):
        cov.rho_for(1000.0, m)
    with pytest.raises(ValueError):
        cov.rho_for(0.5, m)


@pytest.mark.parametrize("population", ["beta_binomial_threshold", "all_or_nothing_threshold", "binomial_deff_one"])
def test_parametric_populations_have_the_moments_their_truth_is_derived_from(population: str) -> None:
    y, m = _arrays()
    threshold = 2.0
    rng = np.random.default_rng(7)
    draws, sizes = cov.draw(population, rng, 200_000, y, m, threshold)
    assert np.array_equal(sizes[0], m) and np.array_equal(sizes[-1], m)
    p = float(y.sum() / m.sum())
    n = float(m.sum())
    truth = cov.truth_of(population, 0.0, threshold, m.shape[0])
    empirical = float(draws.sum(axis=1).var() / (n * p * (1 - p)))
    assert float(draws.sum(axis=1).mean() / n) == pytest.approx(p, abs=0.003)
    assert empirical == pytest.approx(truth, rel=0.03)


def test_cluster_bootstrap_redraws_whole_clusters() -> None:
    y, m = _arrays()
    draws, sizes = cov.draw("cluster_bootstrap", np.random.default_rng(3), 50, y, m, 2.0)
    pairs = set(_TOTALS)
    assert {(int(a), int(b)) for a, b in zip(draws.ravel(), sizes.ravel(), strict=True)} <= pairs
    assert cov.truth_of("cluster_bootstrap", 1.6, 2.0, 8) == pytest.approx(1.6 * 7 / 8)


def test_unknown_population_is_rejected() -> None:
    y, m = _arrays()
    with pytest.raises(ValueError):
        cov.draw("gaussian_observed", np.random.default_rng(0), 2, y, m, 2.0)
    with pytest.raises(ValueError):
        cov.truth_of("nonsense", 1.0, 2.0, 8)


def test_normal_interval_reaches_its_level_when_clusters_are_many_and_equal() -> None:
    """The simulation can report 95%: equal clusters, a mild correlation, many of them."""
    m = np.full(4000, 4.0)
    y = np.tile(np.array([2.0, 3.0, 1.0, 2.0]), 1000)
    d, s, _ = cov.simulate("binomial_deff_one", [11], 2000, y, m, 2.0)
    cell, _ = cov.coverage_cell(d, s, 1.0)
    assert cell["n_degenerate"] == 0
    assert abs(cell["normal"]["coverage"] - 0.95) < 4 * cov.mc_standard_error(2000)
    assert cell["mean_se_over_sd"] == pytest.approx(1.0, abs=0.06)


def test_one_cell_regenerates_alone_from_its_seed_key() -> None:
    """Every cell has its own stream: the smallest cell rebuilt alone is the committed one.

    The whole file is compared by `make check-deterministic` and `make check-reproduction`; a
    full rebuild takes minutes and is not repeated here.
    """
    committed = json.loads(_ARTIFACT.read_text())
    threshold, cells = cov.observed_cells()
    intervals = json.loads((_ROOT / "data" / "cluster_posthoc.json").read_text())["design_effect_interval"]
    arm, task, level = "S10k-U", "hand_ge1", "factory"
    fresh = cov.build_cell(
        arm, task, level, *cells[(arm, task, level)], threshold, intervals["arms"][arm][task][level],
        replicates=committed["replicates"], seed=committed["seed"],
    )
    assert cluster_posthoc.canonicalise(fresh) == committed["arms"][arm][task][level]


def test_refuses_an_interval_it_cannot_reproduce() -> None:
    threshold, cells = cov.observed_cells()
    intervals = json.loads((_ROOT / "data" / "cluster_posthoc.json").read_text())["design_effect_interval"]
    arm, task, level = "S10k-S", "hand_eq2", "factory"
    wrong = dict(intervals["arms"][arm][task][level])
    wrong["jackknife_se"] = wrong["jackknife_se"] * 1.001
    with pytest.raises(SystemExit, match="jackknife_se"):
        cov.build_cell(arm, task, level, *cells[(arm, task, level)], threshold, wrong, replicates=10)


def test_artifact_is_post_hoc_and_states_no_verdict() -> None:
    data = json.loads(_ARTIFACT.read_text())
    assert data["status"] == "post_hoc"
    assert data["replicates"] == cov.REPLICATES and data["seed"] == cov.SEED
    assert data["populations"] == list(cov.POPULATIONS)

    def walk(node: object) -> None:
        assert not isinstance(node, bool), "the file holds counts and rates, no boolean"
        if isinstance(node, dict):
            for key, value in node.items():
                assert key not in {"holds", "verdict", "h2_holds", "refutes_h2", "confirmed"}
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    for name in data["reads"]:
        assert (_ROOT / name).exists()


def test_cells_are_consistent_with_the_committed_intervals_and_their_own_counts() -> None:
    data = json.loads(_ARTIFACT.read_text())
    intervals = json.loads((_ROOT / "data" / "cluster_posthoc.json").read_text())["design_effect_interval"]
    for arm, tasks in data["arms"].items():
        for task, levels in tasks.items():
            for level, cell in levels.items():
                theirs = intervals["arms"][arm][task][level]
                assert cell["deff_linearised"] == theirs["deff_linearised"]
                assert cell["jackknife_se"] == theirs["jackknife_se"]
                assert cell["observed_intervals"]["normal"]["lo"] == pytest.approx(theirs["ci95"]["lo"], rel=1e-8)
                assert cell["observed_intervals"]["normal"]["hi"] == pytest.approx(theirs["ci95"]["hi"], rel=1e-8)
                widest = cell["observed_intervals"]["studentised_widest"]
                for population in cov.OBSERVED_TRUTH:
                    one = cell["observed_intervals"][f"studentised_{population}"]
                    assert widest["lo"] <= one["lo"] and widest["hi"] >= one["hi"]
                for population, row in cell["populations"].items():
                    assert set(cell["populations"]) == set(cov.POPULATIONS)
                    live = row["n_replicates"] - row["n_degenerate"]
                    for kind in ("normal", "log"):
                        counts = row[kind]
                        assert (
                            counts["n_covered"]
                            + counts["n_interval_wholly_above_truth"]
                            + counts["n_interval_wholly_below_truth"]
                            == live
                        )
                        assert counts["coverage"] == pytest.approx(counts["n_covered"] / row["n_replicates"])
                    if population.endswith("_threshold"):
                        assert row["truth"] == data["threshold"]
                    if population == "binomial_deff_one":
                        assert row["truth"] == 1.0


def test_summary_is_derived_from_the_cells() -> None:
    data = json.loads(_ARTIFACT.read_text())
    assert data["summary"] == cluster_posthoc.canonicalise(
        cov.summarise(data["arms"], data["threshold"], data["replicates"])
    )
    normal = data["summary"]["readings_by_interval"]["normal"]
    d171 = json.loads((_ROOT / "data" / "cluster_posthoc.json").read_text())["design_effect_interval"]["summary"]
    for key in (
        "n_worker_cells_with_interval_above_one",
        "n_worker_cells_with_interval_below_threshold",
        "n_factory_cells_with_interval_above_one",
        "n_factory_cells_with_interval_above_threshold",
        "n_cells_with_factory_interval_above_worker_interval",
    ):
        assert normal[key] == d171[key], key


# D191: the paper printed the lowest worker coverage over all populations beside the words "a
# heavy-tailed model with the same design effect". That minimum is the heavy-tailed family's at
# the H2 threshold, not at the observed design effect. Each figure is now printed from the
# population its words name, and these tests hold the pairing.
_PAPER = _ROOT / "paper" / "vernier.tex"
_MACROS = _ROOT / "paper" / "generated" / "macros.tex"
_HEAVY = {"Obs": "all_or_nothing_observed", "Thr": "all_or_nothing_threshold"}


def _macro_value(name: str) -> str:
    import re

    found = re.findall(r"\\newcommand\{\\vernier" + name + r"\}\{([^}]*)\}", _MACROS.read_text())
    assert len(found) == 1, f"\\vernier{name} is defined {len(found)} times"
    return str(found[0])


@pytest.mark.parametrize("level", ["Worker", "Factory"])
@pytest.mark.parametrize("truth", ["Obs", "Thr"])
def test_each_heavy_tailed_coverage_macro_prints_its_own_population(level: str, truth: str) -> None:
    normal = json.loads(_ARTIFACT.read_text())["summary"]["coverage"][level.lower()]["normal"]
    value = normal["by_population"][_HEAVY[truth]]["coverage_min"]
    assert _macro_value(f"Djc{level}Heavy{truth}CovMin") == f"{value * 100:.1f}"


@pytest.mark.parametrize("level", ["worker", "factory"])
def test_the_lowest_coverage_is_the_heavy_tailed_familys_so_as_few_as_is_the_minimum(level: str) -> None:
    normal = json.loads(_ARTIFACT.read_text())["summary"]["coverage"][level]["normal"]
    heavy = [normal["by_population"][name]["coverage_min"] for name in _HEAVY.values()]
    assert normal["coverage_min"] == min(heavy)
    assert normal["coverage_min"] == min(p["coverage_min"] for p in normal["by_population"].values())


def test_the_paper_names_the_truth_of_each_heavy_tailed_coverage_figure() -> None:
    import re

    raw = _PAPER.read_text()
    prose = re.sub(r"\s+", " ", raw)
    # The imprecise wording and the unqualified minimum over populations are gone.
    assert "heavy-tailed model with the same design effect" not in prose
    assert not re.search(r"\\vernierDjc(Worker|Factory)CovMin\b", raw)
    assert not re.search(r"Djc(Worker|Factory)CovMin\}", _MACROS.read_text())
    # Worker sentence: each figure sits in the clause that says which truth it was simulated at.
    worker = re.search(
        r"Under a heavy-tailed model they contain it in as few as "
        r"\\vernierDjcWorkerHeavy(\w+?)CovMin\{\}\\% of replicates when the model's true design "
        r"effect is the cell's observed one, and in as few as "
        r"\\vernierDjcWorkerHeavy(\w+?)CovMin\{\}\\% when it is the H2 threshold\.",
        prose,
    )
    assert worker and worker.groups() == ("Obs", "Thr")
    factory = re.search(
        r"in as few as \\vernierDjcFactoryHeavy(\w+?)CovMin\{\}\\% under the heavy-tailed model "
        r"with each cell's observed design effect as the truth "
        r"\(\\vernierDjcFactoryHeavy(\w+?)CovMin\{\}\\% with the H2 threshold as the truth\)",
        prose,
    )
    assert factory and factory.groups() == ("Obs", "Thr")
    # Each of the four macros is used once, so no other sentence prints one under other words.
    for level in ("Worker", "Factory"):
        for truth in _HEAVY:
            assert raw.count(f"\\vernierDjc{level}Heavy{truth}CovMin{{}}") == 1


def test_the_two_heavy_tailed_truths_are_what_the_paper_calls_them() -> None:
    # "observed" and "the H2 threshold": the populations' true design effects, as the script sets them.
    data = json.loads(_ARTIFACT.read_text())
    assert "all_or_nothing_observed" in cov.OBSERVED_TRUTH
    assert "all_or_nothing_threshold" in cov.NULLS["deff_threshold"]
    assert data["threshold"] == 2.0
    assert set(_HEAVY.values()) <= set(data["populations"])


# D192's own test of the wording for the tenth verifier's N2 is not carried: D191 rewrote the same two
# sentences and its tests above hold them (docs/DECISIONS.md D194).
def test_the_paper_says_one_alternative_interval_is_the_envelope_of_three_others() -> None:
    """D192: the paper counts the alternative intervals; one of them is built from three of the
    others and can fail a reading only where one of those does."""
    import re

    prose = re.sub(r"\s+", " ", (_ROOT / "paper" / "vernier.tex").read_text())
    assert "one of them is the widest of three of the others, so they are not as many separate checks" in prose
    payload = json.loads((_ROOT / "data" / "deff_jackknife_coverage_posthoc.json").read_text())
    readings = payload["summary"]["readings_by_interval"]
    parts = [k for k in readings if k.startswith("studentised_") and k != "studentised_widest"]
    assert len(parts) == 3
    assert payload["summary"]["n_alternative_intervals"] == len(readings) - 1 == len(parts) + 3
    widest = readings["studentised_widest"]
    for level in ("worker", "factory"):
        assert widest[f"{level}_hi_max"] == max(readings[k][f"{level}_hi_max"] for k in parts)
        assert widest[f"{level}_lo_min"] == min(readings[k][f"{level}_lo_min"] for k in parts)
    key = "n_worker_cells_with_interval_below_threshold"
    assert widest[key] == min(readings[k][key] for k in parts)
