"""Does the normal jackknife interval on a design effect hold its 95%? (post hoc)

`data/cluster_posthoc.json` (`design_effect_interval`, D171) gives every design effect of the
two raw-corpus draws a delete-one-cluster jackknife standard error and the interval
`deff +/- 1.96 * se`. The paper reads those intervals ("above 1", "below 2"), and D171 itself
says their coverage is not shown: the statistic is a ratio of variances, cluster sizes are very
unequal, and the factory level has 85 clusters. The ninth wave's verifier listed that as open.
This script measures the coverage by seeded simulation, with the estimator's own arithmetic.

For each of the twelve cells (two draws, three figures, worker and factory level) it reads the
observed `(positives, frames)` per cluster and simulates from five populations:

- `binomial_deff_one`: the observed cluster sizes, frames answering alike with the pooled
  rate and no dependence. The true design effect is 1.
- `beta_binomial_observed`, `beta_binomial_threshold`: the observed cluster sizes, each cluster's
  rate drawn from a beta distribution about the pooled rate with one intra-cluster correlation,
  set so that the true design effect is the observed linearised one, or the registered H2
  threshold.
- `all_or_nothing_observed`, `all_or_nothing_threshold`: the observed cluster sizes; with
  probability equal to the intra-cluster correlation a cluster answers as one frame (all yes or
  all no), and otherwise its frames answer alike and separately. Same first two moments as the
  beta-binomial, hence the same true design effect, with a much heavier tail of cluster totals.
- `cluster_bootstrap`: clusters redrawn with replacement from the observed ones, sizes and
  totals together. It imposes no model. Its true value is the linearised design effect of the
  observed clusters taken as the population (the observed value times `(G-1)/G`).

With cluster sizes fixed, `Var(sum y / n) = p(1-p)/n**2 * sum(m_c * (1 + (m_c - 1) * rho))`
for both parametric families, so the true design effect is `1 + rho * (sum(m_c**2)/n - 1)`
exactly and `rho` is solved from the target.

In each replicate the linearised design effect and its jackknife standard error are computed
as `scripts/cluster_posthoc.py` computes them (in floating point here; the test file holds the
vectorised form to the exact one), and the script counts how often the normal interval, and
the same interval on the log scale, contains the truth, and on which side it misses. It also
keeps the quantiles of the studentised error `(deff - truth) / se`.

From those it writes, for the observed data:

- the interval on the log scale;
- for each population whose truth is the observed value, the interval with the simulated
  quantiles of the studentised error in place of -1.96 and 1.96 (for `cluster_bootstrap` this is
  the bootstrap-t interval), the widest of them, and the cluster bootstrap's percentile
  interval;
- for each null value the paper's reading tests (a design effect of 1, and of the threshold),
  how often a population with that truth gives a studentised distance from the null as large
  as the observed one, on each side;
- the counts the paper prints from D171's block (cells above 1, below the threshold, above it,
  factory interval wholly above the worker one), recounted under each alternative interval.

Before anything is written the script recomputes each cell's design effect and jackknife
standard error and refuses if they are not the committed ones.

Every population and every cell has its own random stream, keyed by the seed and the cell's
position, so one cell can be regenerated alone. The script reads committed files only, makes
no network call, edits no registered record, and writes no verdict and no boolean.

What it cannot show: coverage in a population unlike all five. The parametric families give
every cluster the same intra-cluster correlation; the bootstrap population has the observed
clusters' own heterogeneity but only at the observed value, so the null populations are
parametric only. The judge's answers are taken as given. The clusters are taken as a simple
random sample of clusters, which D171 also assumes.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

from cluster_posthoc import _Z, _load_jsonl_responses, canonicalise  # noqa: E402
from h2_design_effect import HEADLINE_TASKS, outcomes_from_responses  # noqa: E402

_DATA = _ROOT / "data"
_OUT_PATH = _DATA / "deff_jackknife_coverage_posthoc.json"
_INTERVALS_PATH = _DATA / "cluster_posthoc.json"

ARMS = ("S10k-U", "S10k-S")
LEVELS = (("worker", "worker_id"), ("factory", "factory_id"))
POPULATIONS = (
    "binomial_deff_one",
    "beta_binomial_observed",
    "beta_binomial_threshold",
    "all_or_nothing_observed",
    "all_or_nothing_threshold",
    "cluster_bootstrap",
)
# Populations whose truth is (up to the bootstrap's (G-1)/G) the observed design effect.
OBSERVED_TRUTH = ("beta_binomial_observed", "all_or_nothing_observed", "cluster_bootstrap")
NULLS = {
    "deff_one": ("binomial_deff_one",),
    "deff_threshold": ("beta_binomial_threshold", "all_or_nothing_threshold"),
}
REPLICATES = 10_000
SEED = 20261202
NOMINAL = 0.95
_CHUNK_ELEMENTS = 1_000_000
_QUANTILES = (0.005, 0.025, 0.05, 0.5, 0.95, 0.975, 0.995)
# The committed interval block is written at ten significant digits.
_COMMITTED_REL = 1e-8

Floats = npt.NDArray[np.float64]


def jackknife_batch(y: Floats, m: Floats) -> tuple[Floats, Floats]:
    """Linearised design effect and jackknife standard error of each row of `y`, `m`.

    Rows are replicates, columns clusters. The arithmetic is `cluster_posthoc.linearised_deff`
    and `cluster_posthoc.jackknife_deff` in floating point. A replicate in which a pooled or
    leave-one-out rate is 0 or 1 comes back non-finite and is counted by the caller.
    """
    g = y.shape[1]
    n = m.sum(axis=1, keepdims=True)
    y_sum = y.sum(axis=1, keepdims=True)
    s_yy = (y * y).sum(axis=1, keepdims=True)
    s_ym = (y * m).sum(axis=1, keepdims=True)
    s_mm = (m * m).sum(axis=1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        p = y_sum / n
        ss = s_yy - 2 * p * s_ym + p * p * s_mm
        deff = (g / (g - 1)) * ss / (n * p * (1 - p))
        n1 = n - m
        p1 = (y_sum - y) / n1
        ss1 = (s_yy - y * y) - 2 * p1 * (s_ym - y * m) + p1 * p1 * (s_mm - m * m)
        left_out = ((g - 1) / (g - 2)) * ss1 / (n1 * p1 * (1 - p1))
        centred = left_out - left_out.mean(axis=1, keepdims=True)
        se = np.sqrt(((g - 1) / g) * (centred * centred).sum(axis=1))
    return deff[:, 0], se


def largest_share(y: Floats, m: Floats) -> Floats:
    """The largest single cluster's share of `sum((y_c - p * m_c)**2)`, per row.

    The jackknife standard error is poor when one cluster carries the sum of squares; this is the
    statistic by which a simulated population can be set beside the observed clusters.
    """
    p = y.sum(axis=1, keepdims=True) / m.sum(axis=1, keepdims=True)
    sq = (y - p * m) ** 2
    with np.errstate(divide="ignore", invalid="ignore"):
        share: Floats = sq.max(axis=1) / sq.sum(axis=1)
    return share


def kish_factor(m: Floats) -> float:
    """`sum(m_c**2) / n`, the frames-weighted mean cluster size."""
    return float((m * m).sum() / m.sum())


def rho_for(target_deff: float, m: Floats) -> float:
    """The common intra-cluster correlation at which the true design effect is `target_deff`."""
    rho = (target_deff - 1.0) / (kish_factor(m) - 1.0)
    if not 0.0 <= rho < 1.0:
        raise ValueError(f"no intra-cluster correlation in [0, 1) gives a design effect of {target_deff}")
    return rho


def truth_of(population: str, deff_observed: float, threshold: float, g: int) -> float:
    if population == "binomial_deff_one":
        return 1.0
    if population.endswith("_threshold"):
        return threshold
    if population == "cluster_bootstrap":
        return deff_observed * (g - 1) / g
    if population.endswith("_observed"):
        return deff_observed
    raise ValueError(f"unknown population {population!r}")


def draw(
    population: str, rng: np.random.Generator, reps: int, y_obs: Floats, m_obs: Floats, threshold: float
) -> tuple[Floats, Floats]:
    """`reps` replicates of the cluster totals and sizes from `population`."""
    g = m_obs.shape[0]
    p = float(y_obs.sum() / m_obs.sum())
    sizes = m_obs.astype(np.int64)
    if population == "cluster_bootstrap":
        picks = rng.integers(0, g, size=(reps, g))
        return y_obs[picks], m_obs[picks]
    m = np.broadcast_to(m_obs, (reps, g))
    if population == "binomial_deff_one":
        return rng.binomial(sizes, p, size=(reps, g)).astype(np.float64), m
    family, _, target = population.rpartition("_")
    deff_observed = float(jackknife_batch(y_obs[None, :], m_obs[None, :])[0][0])
    rho = rho_for(truth_of(population, deff_observed, threshold, g), m_obs)
    if family == "beta_binomial":
        scale = (1.0 - rho) / rho
        rates = rng.beta(p * scale, (1.0 - p) * scale, size=(reps, g))
        return rng.binomial(sizes, rates).astype(np.float64), m
    if family == "all_or_nothing":
        as_one = rng.random((reps, g)) < rho
        shared = rng.random((reps, g)) < p
        separate = rng.binomial(sizes, p, size=(reps, g))
        return np.where(as_one, shared * sizes, separate).astype(np.float64), m
    raise ValueError(f"unknown population {population!r}")


def simulate(
    population: str, seed_key: list[int], reps: int, y_obs: Floats, m_obs: Floats, threshold: float
) -> tuple[Floats, Floats, Floats]:
    """Design effect, jackknife standard error and largest cluster share of `reps` replicates.

    Drawn in chunks of bounded size; the chunking is part of the random stream.
    """
    rng = np.random.default_rng(seed_key)
    chunk = max(1, _CHUNK_ELEMENTS // m_obs.shape[0])
    deffs: list[Floats] = []
    ses: list[Floats] = []
    shares: list[Floats] = []
    done = 0
    while done < reps:
        r = min(chunk, reps - done)
        y, m = draw(population, rng, r, y_obs, m_obs, threshold)
        d, s = jackknife_batch(y, m)
        deffs.append(d)
        ses.append(s)
        shares.append(largest_share(y, m))
        done += r
    return np.concatenate(deffs), np.concatenate(ses), np.concatenate(shares)


def _interval_counts(lo: Floats, hi: Floats, truth: float, ok: npt.NDArray[np.bool_]) -> dict[str, Any]:
    covered = int(np.sum(ok & (lo <= truth) & (truth <= hi)))
    above = int(np.sum(ok & (lo > truth)))
    below = int(np.sum(ok & (hi < truth)))
    n = int(ok.shape[0])
    return {
        "n_covered": covered,
        "n_interval_wholly_above_truth": above,
        "n_interval_wholly_below_truth": below,
        "coverage": covered / n,
        "rate_interval_wholly_above_truth": above / n,
        "rate_interval_wholly_below_truth": below / n,
    }


def coverage_cell(deff: Floats, se: Floats, truth: float) -> tuple[dict[str, Any], Floats]:
    """Coverage of the two intervals in one population, and the finite studentised errors."""
    ok = np.isfinite(deff) & np.isfinite(se) & (se > 0) & (deff > 0)
    d = np.where(ok, deff, 1.0)
    s = np.where(ok, se, 1.0)
    pivot = ((d - truth) / s)[ok]
    factor = np.exp(_Z * s / d)
    reps = int(deff.shape[0])
    cell = {
        "truth": truth,
        "n_replicates": reps,
        "n_degenerate": reps - int(ok.sum()),
        "mean_deff": float(d[ok].mean()),
        "sd_deff": float(d[ok].std(ddof=1)),
        "mean_jackknife_se": float(s[ok].mean()),
        "mean_se_over_sd": float(s[ok].mean() / d[ok].std(ddof=1)),
        "normal": _interval_counts(d - _Z * s, d + _Z * s, truth, ok),
        "log": _interval_counts(d / factor, d * factor, truth, ok),
        "studentised_error_quantiles": {
            f"q{q:g}": float(v) for q, v in zip(_QUANTILES, np.quantile(pivot, _QUANTILES), strict=True)
        },
        "deff_quantiles": {
            f"q{q:g}": float(v) for q, v in zip((0.025, 0.975), np.quantile(d[ok], (0.025, 0.975)), strict=True)
        },
    }
    return cell, pivot


def mc_standard_error(reps: int, level: float = NOMINAL) -> float:
    """Monte Carlo standard error of a coverage estimated from `reps` replicates at `level`."""
    return math.sqrt(level * (1.0 - level) / reps)


def observed_cells() -> tuple[float, dict[tuple[str, str, str], tuple[Floats, Floats]]]:
    """The registered threshold and each cell's cluster totals, in a fixed (sorted-id) order."""
    cells: dict[tuple[str, str, str], tuple[Floats, Floats]] = {}
    thresholds: set[float] = set()
    for arm in ARMS:
        thresholds.add(float(json.loads((_DATA / f"h2_design_effect.{arm}.json").read_text())["h2_threshold"]))
        by_id = {r["frame_id"]: r for r in json.loads((_DATA / "membership" / f"{arm}.json").read_text())}
        responses = _load_jsonl_responses(_DATA / f"h2_design_effect.{arm}.{arm}.responses.jsonl")
        outcomes, kept = outcomes_from_responses(responses)
        for task in HEADLINE_TASKS:
            for level, field in LEVELS:
                totals: dict[str, list[int]] = {}
                for value, fid in zip(outcomes[task], kept, strict=True):
                    pair = totals.setdefault(str(by_id[fid][field]), [0, 0])
                    pair[0] += int(value)
                    pair[1] += 1
                ids = sorted(totals)
                cells[(arm, task, level)] = (
                    np.array([totals[i][0] for i in ids], dtype=np.float64),
                    np.array([totals[i][1] for i in ids], dtype=np.float64),
                )
    if len(thresholds) != 1:
        raise SystemExit("the two registered records disagree on the threshold")
    return thresholds.pop(), cells


def seed_key(seed: int, arm: str, task: str, level: str, population: str) -> list[int]:
    return [
        seed,
        ARMS.index(arm),
        list(HEADLINE_TASKS).index(task),
        [name for name, _ in LEVELS].index(level),
        POPULATIONS.index(population),
    ]


def _interval(lo: float, hi: float) -> dict[str, float]:
    return {"lo": lo, "hi": hi}


def build_cell(
    arm: str,
    task: str,
    level: str,
    y_obs: Floats,
    m_obs: Floats,
    threshold: float,
    committed: dict[str, Any],
    *,
    replicates: int = REPLICATES,
    seed: int = SEED,
) -> dict[str, Any]:
    """Everything the artifact holds for one cell."""
    g = int(m_obs.shape[0])
    d_arr, s_arr = jackknife_batch(y_obs[None, :], m_obs[None, :])
    deff, se = float(d_arr[0]), float(s_arr[0])
    for name, mine in (("deff_linearised", deff), ("jackknife_se", se)):
        theirs = float(committed[name])
        if abs(mine - theirs) > _COMMITTED_REL * abs(theirs):
            raise SystemExit(
                f"{arm} {task} {level}: {name} recomputed as {mine!r}, committed {theirs!r}; "
                f"rerun `make cluster-posthoc` first"
            )
    if g != int(committed["n_clusters"]):
        raise SystemExit(f"{arm} {task} {level}: {g} clusters, committed {committed['n_clusters']}")

    populations: dict[str, Any] = {}
    pivots: dict[str, Floats] = {}
    share = float(largest_share(y_obs[None, :], m_obs[None, :])[0])
    for population in POPULATIONS:
        d, s, sh = simulate(
            population, seed_key(seed, arm, task, level, population), replicates, y_obs, m_obs, threshold
        )
        populations[population], pivots[population] = coverage_cell(d, s, truth_of(population, deff, threshold, g))
        # Where the observed clusters sit in this population, by two statistics of the jackknife's
        # own difficulty. A rate near 0 or 1 says the population is unlike the data in that respect.
        finite = np.isfinite(s) & np.isfinite(sh)
        populations[population]["observed_data_in_this_population"] = {
            "rate_of_replicates_with_jackknife_se_at_most_observed": float(np.mean(s[finite] <= se)),
            "rate_of_replicates_with_largest_cluster_share_at_least_observed": float(np.mean(sh[finite] >= share)),
            "median_largest_cluster_share": float(np.median(sh[finite])),
        }
        if population != "cluster_bootstrap" and population != "binomial_deff_one":
            populations[population]["intra_cluster_correlation"] = rho_for(populations[population]["truth"], m_obs)

    factor = math.exp(_Z * se / deff)
    intervals: dict[str, dict[str, float]] = {
        "normal": _interval(deff - _Z * se, deff + _Z * se),
        "log": _interval(deff / factor, deff * factor),
    }
    for population in OBSERVED_TRUTH:
        q = populations[population]["studentised_error_quantiles"]
        intervals[f"studentised_{population}"] = _interval(deff - q["q0.975"] * se, deff - q["q0.025"] * se)
    studentised = [intervals[f"studentised_{population}"] for population in OBSERVED_TRUTH]
    intervals["studentised_widest"] = _interval(min(i["lo"] for i in studentised), max(i["hi"] for i in studentised))
    boot = populations["cluster_bootstrap"]["deff_quantiles"]
    intervals["bootstrap_percentile"] = _interval(boot["q0.025"], boot["q0.975"])

    nulls: dict[str, Any] = {}
    for null, null_populations in NULLS.items():
        value = 1.0 if null == "deff_one" else threshold
        t_obs = (deff - value) / se
        per: dict[str, Any] = {}
        for population in null_populations:
            pivot = pivots[population]
            n_at_least = int(np.sum(pivot >= t_obs))
            n_at_most = int(np.sum(pivot <= t_obs))
            per[population] = {
                "n_replicates_with_studentised_distance_at_least_observed": n_at_least,
                "n_replicates_with_studentised_distance_at_most_observed": n_at_most,
                "p_at_least_observed": (n_at_least + 1) / (pivot.shape[0] + 1),
                "p_at_most_observed": (n_at_most + 1) / (pivot.shape[0] + 1),
            }
        nulls[null] = {
            "null_value": value,
            "observed_studentised_distance": t_obs,
            "populations": per,
            "largest_p_at_least_observed": max(v["p_at_least_observed"] for v in per.values()),
            "largest_p_at_most_observed": max(v["p_at_most_observed"] for v in per.values()),
        }

    return {
        "n_clusters": g,
        "n_frames": int(m_obs.sum()),
        "largest_cluster": int(m_obs.max()),
        "kish_factor": kish_factor(m_obs),
        "pooled_rate": float(y_obs.sum() / m_obs.sum()),
        "deff_linearised": deff,
        "jackknife_se": se,
        "largest_cluster_share": share,
        "populations": populations,
        "observed_intervals": intervals,
        "nulls": nulls,
    }


INTERVAL_NAMES = (
    "normal",
    "log",
    "studentised_beta_binomial_observed",
    "studentised_all_or_nothing_observed",
    "studentised_cluster_bootstrap",
    "studentised_widest",
    "bootstrap_percentile",
)


def summarise(arms: dict[str, Any], threshold: float, replicates: int) -> dict[str, Any]:
    """Ranges over cells, and the paper's counts under each interval. Derived from `arms` alone."""
    cells = [arms[a][t] for a in arms for t in arms[a]]
    coverage: dict[str, Any] = {}
    for level, _ in LEVELS:
        per_level: dict[str, Any] = {}
        for kind in ("normal", "log"):
            per_population: dict[str, Any] = {}
            for population in POPULATIONS:
                rows = [c[level]["populations"][population][kind] for c in cells]
                per_population[population] = {
                    "coverage_min": min(r["coverage"] for r in rows),
                    "coverage_max": max(r["coverage"] for r in rows),
                    "rate_wholly_above_truth_max": max(r["rate_interval_wholly_above_truth"] for r in rows),
                    "rate_wholly_below_truth_max": max(r["rate_interval_wholly_below_truth"] for r in rows),
                }
            per_level[kind] = {
                "by_population": per_population,
                "coverage_min": min(v["coverage_min"] for v in per_population.values()),
                "coverage_max": max(v["coverage_max"] for v in per_population.values()),
                "rate_wholly_above_truth_max": max(v["rate_wholly_above_truth_max"] for v in per_population.values()),
                "rate_wholly_below_truth_max": max(v["rate_wholly_below_truth_max"] for v in per_population.values()),
                "n_cell_populations": len(cells) * len(POPULATIONS),
                "n_cell_populations_with_coverage_below_nominal_by_more_than_two_mc_se": sum(
                    1
                    for c in cells
                    for population in POPULATIONS
                    if c[level]["populations"][population][kind]["coverage"]
                    < NOMINAL - 2 * mc_standard_error(replicates)
                ),
            }
        per_level["mean_se_over_sd_min"] = min(
            c[level]["populations"][population]["mean_se_over_sd"] for c in cells for population in POPULATIONS
        )
        per_level["mean_se_over_sd_max"] = max(
            c[level]["populations"][population]["mean_se_over_sd"] for c in cells for population in POPULATIONS
        )
        per_level["n_degenerate_replicates"] = sum(
            c[level]["populations"][population]["n_degenerate"] for c in cells for population in POPULATIONS
        )
        coverage[level] = per_level

    readings: dict[str, Any] = {}
    for name in INTERVAL_NAMES:
        workers = [c["worker"]["observed_intervals"][name] for c in cells]
        factories = [c["factory"]["observed_intervals"][name] for c in cells]
        readings[name] = {
            "worker_lo_min": min(w["lo"] for w in workers),
            "worker_hi_max": max(w["hi"] for w in workers),
            "n_worker_cells_with_interval_above_one": sum(1 for w in workers if w["lo"] > 1.0),
            "n_worker_cells_with_interval_below_threshold": sum(1 for w in workers if w["hi"] < threshold),
            "factory_lo_min": min(f["lo"] for f in factories),
            "factory_hi_max": max(f["hi"] for f in factories),
            "n_factory_cells_with_interval_above_one": sum(1 for f in factories if f["lo"] > 1.0),
            "n_factory_cells_with_interval_above_threshold": sum(1 for f in factories if f["lo"] > threshold),
            "n_cells_with_factory_interval_above_worker_interval": sum(
                1 for w, f in zip(workers, factories, strict=True) if f["lo"] > w["hi"]
            ),
        }
    counted = [k for k in readings["normal"] if k.startswith("n_")]
    alternatives = [name for name in INTERVAL_NAMES if name != "normal"]
    fit: dict[str, Any] = {}
    for level, _ in LEVELS:
        fit[level] = {}
        for population in OBSERVED_TRUTH:
            rows = [c[level]["populations"][population]["observed_data_in_this_population"] for c in cells]
            fit[level][population] = {
                "rate_with_jackknife_se_at_most_observed_min": min(
                    r["rate_of_replicates_with_jackknife_se_at_most_observed"] for r in rows
                ),
                "rate_with_jackknife_se_at_most_observed_max": max(
                    r["rate_of_replicates_with_jackknife_se_at_most_observed"] for r in rows
                ),
                "rate_with_largest_cluster_share_at_least_observed_min": min(
                    r["rate_of_replicates_with_largest_cluster_share_at_least_observed"] for r in rows
                ),
                "rate_with_largest_cluster_share_at_least_observed_max": max(
                    r["rate_of_replicates_with_largest_cluster_share_at_least_observed"] for r in rows
                ),
            }
    nulls = {
        "worker_deff_one_largest_p_at_least_observed": max(
            c["worker"]["nulls"]["deff_one"]["largest_p_at_least_observed"] for c in cells
        ),
        "worker_deff_threshold_largest_p_at_most_observed": max(
            c["worker"]["nulls"]["deff_threshold"]["largest_p_at_most_observed"] for c in cells
        ),
        "factory_deff_one_largest_p_at_least_observed": max(
            c["factory"]["nulls"]["deff_one"]["largest_p_at_least_observed"] for c in cells
        ),
        "factory_deff_threshold_p_at_least_observed_by_cell": [
            c["factory"]["nulls"]["deff_threshold"]["largest_p_at_least_observed"] for c in cells
        ],
        "smallest_p_a_simulation_of_this_size_can_give": 1 / (replicates + 1),
    }
    return {
        "n_cells": len(cells),
        "n_populations": len(POPULATIONS),
        "nominal": NOMINAL,
        "monte_carlo_se_of_a_coverage_at_nominal": mc_standard_error(replicates),
        "coverage": coverage,
        "readings_by_interval": readings,
        "n_alternative_intervals": len(alternatives),
        "alternatives": {
            "fewest_worker_cells_with_interval_above_one": min(
                readings[name]["n_worker_cells_with_interval_above_one"] for name in alternatives
            ),
            "fewest_worker_cells_with_interval_below_threshold": min(
                readings[name]["n_worker_cells_with_interval_below_threshold"] for name in alternatives
            ),
            "n_alternatives_with_every_worker_cell_below_threshold": sum(
                1
                for name in alternatives
                if readings[name]["n_worker_cells_with_interval_below_threshold"] == len(cells)
            ),
            "worker_hi_max": max(readings[name]["worker_hi_max"] for name in alternatives),
            "fewest_factory_cells_with_interval_above_one": min(
                readings[name]["n_factory_cells_with_interval_above_one"] for name in alternatives
            ),
            "fewest_factory_cells_with_interval_above_threshold": min(
                readings[name]["n_factory_cells_with_interval_above_threshold"] for name in alternatives
            ),
            "most_factory_cells_with_interval_above_threshold": max(
                readings[name]["n_factory_cells_with_interval_above_threshold"] for name in alternatives
            ),
            "factory_hi_max": max(readings[name]["factory_hi_max"] for name in alternatives),
        },
        "observed_data_in_each_population": fit,
        "counts_that_differ_from_the_normal_interval": {
            name: [k for k in counted if readings[name][k] != readings["normal"][k]]
            for name in INTERVAL_NAMES
            if name != "normal"
        },
        "nulls": nulls,
    }


def build(replicates: int = REPLICATES, seed: int = SEED) -> dict[str, Any]:
    threshold, cells = observed_cells()
    committed = json.loads(_INTERVALS_PATH.read_text())["design_effect_interval"]
    if float(committed["threshold"]) != threshold:
        raise SystemExit("data/cluster_posthoc.json and the registered records disagree on the threshold")
    arms: dict[str, Any] = {}
    for arm in ARMS:
        arms[arm] = {}
        for task in HEADLINE_TASKS:
            arms[arm][task] = {
                level: build_cell(
                    arm,
                    task,
                    level,
                    *cells[(arm, task, level)],
                    threshold,
                    committed["arms"][arm][task][level],
                    replicates=replicates,
                    seed=seed,
                )
                for level, _ in LEVELS
            }
    payload = {
        "status": "post_hoc",
        "what": (
            "simulated coverage of the normal delete-one-cluster jackknife interval on the linearised "
            "design effect (data/cluster_posthoc.json, design_effect_interval), in six populations per "
            "cell, with the same interval on the log scale, studentised and percentile alternatives "
            "for the observed data, and the paper's counts under each"
        ),
        "assumes": (
            "clusters a simple random sample of clusters; the judge's answers as given; in the "
            "parametric populations one intra-cluster correlation for every cluster and the observed "
            "cluster sizes held fixed; null populations are parametric only"
        ),
        "reads": [
            "data/cluster_posthoc.json",
            "data/h2_design_effect.S10k-U.json",
            "data/h2_design_effect.S10k-S.json",
            "data/h2_design_effect.S10k-U.S10k-U.responses.jsonl",
            "data/h2_design_effect.S10k-S.S10k-S.responses.jsonl",
            "data/membership/S10k-U.json",
            "data/membership/S10k-S.json",
        ],
        "replicates": replicates,
        "seed": seed,
        "seed_key": "[seed, draw, figure, level, population], each by position in this file's order",
        "threshold": threshold,
        "populations": list(POPULATIONS),
        "arms": arms,
    }
    payload["summary"] = summarise(arms, threshold, replicates)
    canonical: dict[str, Any] = canonicalise(payload)
    # The summary is recounted from the rounded cells, so a reader of the file gets the same counts.
    canonical["summary"] = canonicalise(summarise(canonical["arms"], threshold, replicates))
    return canonical


def render(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, allow_nan=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare a fresh run with the committed file; write nothing")
    args = parser.parse_args(argv)
    text = render(build())
    if args.check:
        if not _OUT_PATH.exists() or _OUT_PATH.read_text() != text:
            print(f"{_OUT_PATH.relative_to(_ROOT)} is not what this script writes; rerun `make deff-jackknife-coverage`")
            return 1
        print(f"{_OUT_PATH.relative_to(_ROOT)} matches a fresh run")
        return 0
    _OUT_PATH.write_text(text)
    print(f"wrote {_OUT_PATH.relative_to(_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
