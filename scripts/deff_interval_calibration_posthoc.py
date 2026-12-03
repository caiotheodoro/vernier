"""Does any interval on a design effect hold its 95%, and how often do the readings err? (post hoc)

D182 (`scripts/deff_jackknife_coverage_posthoc.py`, `data/deff_jackknife_coverage_posthoc.json`)
found that the normal delete-one-cluster jackknife interval D171 put on each design effect does
not hold its level in simulation, printed six alternative intervals for the observed data, and
wrote under "What this does not show":

1. "That any alternative interval has its level either: the studentised intervals are calibrated
   in the populations they are built from and nowhere else."
2. "The parametric families give every cluster one intra-cluster correlation and hold cluster
   sizes fixed; the redrawn-cluster population carries the observed heterogeneity but only at
   the observed value, so both null populations are parametric."

The paper recounts its readings ("above 1", "below 2") under those alternatives, so what the
alternatives are worth is what the recount is worth. This script measures it, with D182's own
arithmetic imported and nothing in D182's file changed.

Intervals, each computed in every replicate as a procedure that sees only that replicate:

- `normal`, `log`: D171's interval and D182's log-scale one.
- `student_t`: the jackknife standard error with the `t(G - 1)` critical value.
- `fixed_<population>` for D182's three observed-truth populations, and `fixed_widest`: D182's
  studentised intervals read as what they are for a new sample, the jackknife standard error
  with the two multipliers D182 committed for this cell in place of -1.96 and 1.96.
- `bootstrap_percentile`, `bootstrap_t`, `bootstrap_bca`: clusters of the replicate redrawn
  with replacement `inner_resamples` times. The percentile interval; the interval with the
  resamples' studentised quantiles (centred as D182 centres them, on the replicate's value
  times `(G - 1)/G`); and the bias-corrected and accelerated interval, with the acceleration
  from the replicate's own leave-one-cluster-out values. D182 printed the first two for the
  observed data from one set of resamples and did not simulate either. BCa is new here.

Populations: D182's six, drawn by D182's `draw`, on streams of this script; and four that answer
item 2:

- `rescaled_clusters_one`, `rescaled_clusters_threshold`: the observed clusters with each
  cluster's departure from the pooled rate (`y_c - p * m_c`) multiplied by one constant, so that
  the redrawn-cluster truth is exactly 1 or the registered threshold, then redrawn with
  replacement. A null population that keeps the observed clusters' sizes and the shape of their
  departures and imposes no family. Its totals are not whole numbers and can leave `[0, m_c]`.
- `size_dependent_observed`, `size_dependent_threshold`: a beta-binomial whose intra-cluster
  correlation grows in proportion to cluster size (`rho_c = c * m_c / max(m)`), `c` solved so
  that the true design effect, `1 + sum(m_c * (m_c - 1) * rho_c) / n`, is the observed one or
  the threshold. Where no `c` below 1 gives the target the population is listed under
  `not_constructible` and not simulated.

For every interval, population and cell the file holds how often the interval contains the
truth, on which side it misses, and how often each reading the paper makes would be made: the
lower limit above 1, the upper limit below the threshold, the lower limit above the threshold.
In a population whose truth is 1 the first is an error; in one whose truth is the threshold the
other two are. The nominal rate of each is half of one minus the level.

Controls, written whatever they show:

- `reproduction`: the normal and log coverage here beside D182's committed ones in the same
  populations, as a z-score on independent streams. The script refuses to write when one
  differs by more than `_REFUSE_Z` standard errors.
- `own_population`: each `fixed_<population>` interval in the population its multipliers came
  from, where it is calibrated by construction, on a fresh stream.
- `benign`: a population made to be easy (many clusters of one size, a moderate correlation),
  where a correct harness must report coverage near the level for the normal interval; and in
  it an interval made to be wrong (half the standard error), whose coverage is known in
  advance if the estimator is normal there.
- `observed_resamples`: the percentile and bootstrap-t intervals for the observed data from this
  script's resamples beside D182's from its own.

For the observed data it adds the `student_t` and `bootstrap_bca` intervals and recounts the
paper's counts under each.

Standing: post hoc and exploratory. No registered verdict is read as changed: H2's verdict
compares the registered statistic with the threshold and uses no interval. The script reads
committed files only, makes no network call, writes no verdict and no boolean.

What it cannot show. Coverage in a population unlike all ten. The replicate count is
`replicates` and a coverage carries the Monte Carlo error the summary states, several times
D182's; a shortfall smaller than that is not seen. The inner resamples are few, which itself
costs a bootstrap interval some coverage at the far quantiles BCa asks for
(`n_bca_limit_at_extreme_resample` counts how often it asked for one beyond the resamples). The
cells are simulated one at a time, so nothing is said about readings made in several cells at
once, which share frames and clusters. Clusters are a simple random sample of clusters and the
judge's answers are taken as given, as in D171 and D182.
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
from scipy.stats import norm
from scipy.stats import t as student_t

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

import deff_jackknife_coverage_posthoc as d182  # noqa: E402
from cluster_posthoc import _Z, canonicalise  # noqa: E402
from h2_design_effect import HEADLINE_TASKS  # noqa: E402

_DATA = _ROOT / "data"
_OUT_PATH = _DATA / "deff_interval_calibration_posthoc.json"
_D182_PATH = _DATA / "deff_jackknife_coverage_posthoc.json"

ARMS = d182.ARMS
LEVELS = tuple(name for name, _ in d182.LEVELS)
EXTRA_POPULATIONS = (
    "rescaled_clusters_one",
    "rescaled_clusters_threshold",
    "size_dependent_observed",
    "size_dependent_threshold",
)
POPULATIONS = (*d182.POPULATIONS, *EXTRA_POPULATIONS)
TRUTH_ONE = ("binomial_deff_one", "rescaled_clusters_one")
TRUTH_THRESHOLD = (
    "beta_binomial_threshold",
    "all_or_nothing_threshold",
    "rescaled_clusters_threshold",
    "size_dependent_threshold",
)
FIXED = tuple(f"fixed_{population}" for population in d182.OBSERVED_TRUTH)
METHODS = (
    "normal",
    "log",
    "student_t",
    *FIXED,
    "fixed_widest",
    "bootstrap_percentile",
    "bootstrap_t",
    "bootstrap_bca",
)
REPLICATES = 400
INNER_RESAMPLES = 199
OBSERVED_RESAMPLES = 9_999
SEED = 20261204
NOMINAL = d182.NOMINAL
_ALPHA = (1.0 - NOMINAL) / 2.0
_REFUSE_Z = 5.0
_OBSERVED_STREAM = 99
_CONTROL_STREAM = 98
_CHUNK_ROWS = 16
# The benign control: clusters, frames per cluster, rate, intra-cluster correlation.
BENIGN = {"n_clusters": 2000, "cluster_size": 5, "rate": 0.5, "intra_cluster_correlation": 0.1}
BAD_SE_FACTOR = 0.5

Floats = npt.NDArray[np.float64]
Interval = tuple[Floats, Floats]


def leave_one_out(y: Floats, m: Floats) -> Floats:
    """The leave-one-cluster-out design effects of one sample, as `d182.jackknife_batch` forms them."""
    g = y.shape[0]
    n, y_sum = m.sum(), y.sum()
    s_yy, s_ym, s_mm = (y * y).sum(), (y * m).sum(), (m * m).sum()
    with np.errstate(divide="ignore", invalid="ignore"):
        n1 = n - m
        p1 = (y_sum - y) / n1
        ss1 = (s_yy - y * y) - 2 * p1 * (s_ym - y * m) + p1 * p1 * (s_mm - m * m)
        out: Floats = ((g - 1) / (g - 2)) * ss1 / (n1 * p1 * (1 - p1))
    return out


def acceleration(left_out: Floats) -> float:
    """BCa's acceleration from leave-one-out values: `sum(d**3) / (6 * sum(d**2)**1.5)`, `d = mean - value`."""
    d = left_out.mean() - left_out
    denominator = float((d * d).sum()) ** 1.5
    return float((d * d * d).sum()) / (6.0 * denominator) if denominator > 0 else 0.0


def bca_levels(fraction_below: float, accel: float, n_resamples: int) -> tuple[float, float]:
    """The two quantile levels BCa reads the resamples at, for the nominal level."""
    clipped = min(max(fraction_below, 0.5 / n_resamples), 1.0 - 0.5 / n_resamples)
    z0 = float(norm.ppf(clipped))
    levels = []
    for z in (-_Z, _Z):
        shifted = z0 + (z0 + z) / (1.0 - accel * (z0 + z))
        levels.append(float(norm.cdf(shifted)))
    return levels[0], levels[1]


def resample(rng: np.random.Generator, y: Floats, m: Floats, n_resamples: int) -> tuple[Floats, Floats]:
    """Design effect and jackknife standard error of `n_resamples` redraws of one sample's clusters."""
    g = y.shape[0]
    deffs: list[Floats] = []
    ses: list[Floats] = []
    done = 0
    while done < n_resamples:
        rows = min(_CHUNK_ROWS, n_resamples - done)
        picks = rng.integers(0, g, size=(rows, g))
        d, s = d182.jackknife_batch(y[picks], m[picks])
        deffs.append(d)
        ses.append(s)
        done += rows
    return np.concatenate(deffs), np.concatenate(ses)


def bootstrap_intervals(
    deff: float, se: float, y: Floats, m: Floats, boot_deff: Floats, boot_se: Floats
) -> dict[str, tuple[float, float]] | None:
    """Percentile, bootstrap-t and BCa limits of one sample from its resamples, and BCa's levels.

    `None` when the sample or too many of its resamples are degenerate.
    """
    g = y.shape[0]
    ok = np.isfinite(boot_deff) & np.isfinite(boot_se) & (boot_se > 0)
    if not (math.isfinite(deff) and math.isfinite(se) and se > 0) or int(ok.sum()) < 20:
        return None
    bd, bs = boot_deff[ok], boot_se[ok]
    n_ok = int(bd.shape[0])
    pct = np.quantile(bd, (_ALPHA, 1.0 - _ALPHA))
    pivot = np.quantile((bd - deff * (g - 1) / g) / bs, (_ALPHA, 1.0 - _ALPHA))
    below = (float(np.sum(bd < deff)) + 0.5 * float(np.sum(bd == deff))) / n_ok
    lo_level, hi_level = bca_levels(below, acceleration(leave_one_out(y, m)), n_ok)
    bca = np.quantile(bd, (lo_level, hi_level))
    return {
        "bootstrap_percentile": (float(pct[0]), float(pct[1])),
        "bootstrap_t": (deff - float(pivot[1]) * se, deff - float(pivot[0]) * se),
        "bootstrap_bca": (float(bca[0]), float(bca[1])),
        "bca_levels": (lo_level, hi_level),
    }


def size_dependent_scale(target_deff: float, m: Floats) -> float | None:
    """`c` with `rho_c = c * m_c / max(m)` giving a true design effect of `target_deff`, if below 1."""
    n, top = float(m.sum()), float(m.max())
    weight = float((m * m * (m - 1.0)).sum()) / (n * top)
    if weight <= 0:
        return None
    c = (target_deff - 1.0) / weight
    return c if 0.0 < c < 1.0 else None


def rescaled_totals(y_obs: Floats, m_obs: Floats, target: float) -> Floats:
    """The observed totals with departures from the pooled rate scaled to a redrawn truth of `target`."""
    g = m_obs.shape[0]
    p = y_obs.sum() / m_obs.sum()
    deff = float(d182.jackknife_batch(y_obs[None, :], m_obs[None, :])[0][0])
    k = math.sqrt(target * g / ((g - 1) * deff))
    out: Floats = p * m_obs + k * (y_obs - p * m_obs)
    return out


def truth_of(population: str, deff_observed: float, threshold: float, g: int) -> float:
    if population in d182.POPULATIONS:
        return d182.truth_of(population, deff_observed, threshold, g)
    if population.endswith("_one"):
        return 1.0
    if population.endswith("_threshold"):
        return threshold
    if population.endswith("_observed"):
        return deff_observed
    raise ValueError(f"unknown population {population!r}")


def draw(
    population: str, rng: np.random.Generator, reps: int, y_obs: Floats, m_obs: Floats, threshold: float
) -> tuple[Floats, Floats] | None:
    """`reps` replicates of cluster totals and sizes; `None` when the population cannot be built."""
    if population in d182.POPULATIONS:
        y, m = d182.draw(population, rng, reps, y_obs, m_obs, threshold)
        return np.ascontiguousarray(y), np.ascontiguousarray(m)
    g = m_obs.shape[0]
    family, _, target_name = population.rpartition("_")
    deff_observed = float(d182.jackknife_batch(y_obs[None, :], m_obs[None, :])[0][0])
    target = truth_of(population, deff_observed, threshold, g)
    if family == "rescaled_clusters":
        y_pop = rescaled_totals(y_obs, m_obs, target)
        picks = rng.integers(0, g, size=(reps, g))
        return y_pop[picks], m_obs[picks]
    if family == "size_dependent":
        c = size_dependent_scale(target, m_obs)
        if c is None:
            return None
        p = float(y_obs.sum() / m_obs.sum())
        rho = c * m_obs / m_obs.max()
        scale = (1.0 - rho) / rho
        rates = rng.beta(p * scale, (1.0 - p) * scale, size=(reps, g))
        y = rng.binomial(m_obs.astype(np.int64), rates).astype(np.float64)
        return y, np.ascontiguousarray(np.broadcast_to(m_obs, (reps, g)))
    raise ValueError(f"unknown population {population!r}")


def count_method(lo: Floats, hi: Floats, ok: npt.NDArray[np.bool_], truth: float, threshold: float) -> dict[str, Any]:
    """Coverage, side of the misses and the paper's three readings, over the replicates."""
    n = int(ok.shape[0])
    covered = int(np.sum(ok & (lo <= truth) & (truth <= hi)))
    above = int(np.sum(ok & (lo > truth)))
    below = int(np.sum(ok & (hi < truth)))
    return {
        "n_covered": covered,
        "n_interval_wholly_above_truth": above,
        "n_interval_wholly_below_truth": below,
        "coverage": covered / n,
        "rate_interval_wholly_above_truth": above / n,
        "rate_interval_wholly_below_truth": below / n,
        "n_lower_limit_above_one": int(np.sum(ok & (lo > 1.0))),
        "n_upper_limit_below_threshold": int(np.sum(ok & (hi < threshold))),
        "n_lower_limit_above_threshold": int(np.sum(ok & (lo > threshold))),
    }


def simple_intervals(
    deff: Floats, se: Floats, g: int, multipliers: dict[str, tuple[float, float]]
) -> dict[str, Interval]:
    """The intervals that need no resampling. `multipliers[name]` is D182's (q0.025, q0.975)."""
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        factor = np.exp(_Z * se / deff)
        t_crit = float(student_t.ppf(1.0 - _ALPHA, g - 1))
        out: dict[str, Interval] = {
            "normal": (deff - _Z * se, deff + _Z * se),
            "log": (deff / factor, deff * factor),
            "student_t": (deff - t_crit * se, deff + t_crit * se),
        }
        for name, (q_lo, q_hi) in multipliers.items():
            out[name] = (deff - q_hi * se, deff - q_lo * se)
        if multipliers:
            out["fixed_widest"] = (
                np.minimum.reduce([out[name][0] for name in multipliers]),
                np.maximum.reduce([out[name][1] for name in multipliers]),
            )
    return out


def evaluate(
    y: Floats,
    m: Floats,
    truth: float,
    threshold: float,
    multipliers: dict[str, tuple[float, float]],
    inner_rng: np.random.Generator,
    inner_resamples: int,
    *,
    extra_se_factors: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Every method's counts over the replicates `y`, `m` (rows) of one population."""
    reps, g = y.shape
    deff, se = d182.jackknife_batch(y, m)
    ok = np.isfinite(deff) & np.isfinite(se) & (se > 0) & (deff > 0)
    d = np.where(ok, deff, 1.0)
    s = np.where(ok, se, 1.0)
    intervals = simple_intervals(d, s, g, multipliers)
    for name, factor in (extra_se_factors or {}).items():
        intervals[name] = (d - _Z * factor * s, d + _Z * factor * s)
    boot = {name: (np.full(reps, np.nan), np.full(reps, np.nan)) for name in METHODS if name.startswith("bootstrap_")}
    boot_ok = np.zeros(reps, dtype=np.bool_)
    n_extreme = 0
    for r in range(reps):
        boot_deff, boot_se = resample(inner_rng, y[r], m[r], inner_resamples)
        if not ok[r]:
            continue
        limits = bootstrap_intervals(float(deff[r]), float(se[r]), y[r], m[r], boot_deff, boot_se)
        if limits is None:
            continue
        boot_ok[r] = True
        for name in boot:
            boot[name][0][r], boot[name][1][r] = limits[name]
        lo_level, hi_level = limits["bca_levels"]
        edge = 1.0 / (inner_resamples + 1)
        n_extreme += int(lo_level < edge or hi_level > 1.0 - edge)
    out: dict[str, Any] = {
        "truth": truth,
        "n_replicates": reps,
        "n_degenerate": reps - int(ok.sum()),
        "n_degenerate_for_bootstrap": reps - int(boot_ok.sum()),
        "n_bca_limit_at_extreme_resample": n_extreme,
        "mean_se_over_sd": float(s[ok].mean() / d[ok].std(ddof=1)),
        "methods": {},
    }
    for name, (lo, hi) in intervals.items():
        out["methods"][name] = count_method(lo, hi, ok, truth, threshold)
    for name, (lo, hi) in boot.items():
        out["methods"][name] = count_method(np.where(boot_ok, lo, 0.0), np.where(boot_ok, hi, 0.0), boot_ok, truth, threshold)
    return out


def seed_key(seed: int, arm: str, task: str, level: str, stream: int, part: int) -> list[int]:
    return [seed, ARMS.index(arm), list(HEADLINE_TASKS).index(task), LEVELS.index(level), stream, part]


def mc_standard_error(reps: int, level: float = NOMINAL) -> float:
    return math.sqrt(level * (1.0 - level) / reps)


def build_cell(
    arm: str,
    task: str,
    level: str,
    y_obs: Floats,
    m_obs: Floats,
    threshold: float,
    committed: dict[str, Any],
    *,
    replicates: int,
    inner_resamples: int,
    observed_resamples: int,
    seed: int,
) -> dict[str, Any]:
    g = int(m_obs.shape[0])
    d_arr, s_arr = d182.jackknife_batch(y_obs[None, :], m_obs[None, :])
    deff, se = float(d_arr[0]), float(s_arr[0])
    for name, mine in (("deff_linearised", deff), ("jackknife_se", se)):
        theirs = float(committed[name])
        if abs(mine - theirs) > 1e-8 * abs(theirs):
            raise SystemExit(f"{arm} {task} {level}: {name} recomputed as {mine!r}, D182 holds {theirs!r}")
    multipliers = {
        f"fixed_{population}": (
            float(committed["populations"][population]["studentised_error_quantiles"]["q0.025"]),
            float(committed["populations"][population]["studentised_error_quantiles"]["q0.975"]),
        )
        for population in d182.OBSERVED_TRUTH
    }
    populations: dict[str, Any] = {}
    not_constructible: list[str] = []
    for index, population in enumerate(POPULATIONS):
        outer = np.random.default_rng(seed_key(seed, arm, task, level, index, 0))
        inner = np.random.default_rng(seed_key(seed, arm, task, level, index, 1))
        drawn = draw(population, outer, replicates, y_obs, m_obs, threshold)
        if drawn is None:
            not_constructible.append(population)
            continue
        populations[population] = evaluate(
            *drawn, truth_of(population, deff, threshold, g), threshold, multipliers, inner, inner_resamples
        )
        if population.startswith("size_dependent"):
            populations[population]["correlation_of_the_largest_cluster"] = size_dependent_scale(
                populations[population]["truth"], m_obs
            )

    rng = np.random.default_rng(seed_key(seed, arm, task, level, _OBSERVED_STREAM, 0))
    boot_deff, boot_se = resample(rng, y_obs, m_obs, observed_resamples)
    limits = bootstrap_intervals(deff, se, y_obs, m_obs, boot_deff, boot_se)
    if limits is None:
        raise SystemExit(f"{arm} {task} {level}: the observed resamples are degenerate")
    t_crit = float(student_t.ppf(1.0 - _ALPHA, g - 1))
    theirs_intervals = committed["observed_intervals"]
    observed = {
        "n_resamples": observed_resamples,
        "acceleration": acceleration(leave_one_out(y_obs, m_obs)),
        "bca_quantile_levels": {"lo": limits["bca_levels"][0], "hi": limits["bca_levels"][1]},
        "intervals": {
            "student_t": {"lo": deff - t_crit * se, "hi": deff + t_crit * se},
            "bootstrap_percentile": {"lo": limits["bootstrap_percentile"][0], "hi": limits["bootstrap_percentile"][1]},
            "bootstrap_t": {"lo": limits["bootstrap_t"][0], "hi": limits["bootstrap_t"][1]},
            "bootstrap_bca": {"lo": limits["bootstrap_bca"][0], "hi": limits["bootstrap_bca"][1]},
        },
        "difference_from_d182_in_jackknife_standard_errors": {
            mine: {
                end: (limits[mine][i] - float(theirs_intervals[theirs][end])) / se
                for i, end in enumerate(("lo", "hi"))
            }
            for mine, theirs in (
                ("bootstrap_percentile", "bootstrap_percentile"),
                ("bootstrap_t", "studentised_cluster_bootstrap"),
            )
        },
    }
    return {
        "n_clusters": g,
        "deff_linearised": deff,
        "jackknife_se": se,
        "fixed_multipliers": {name: {"q0.025": lo, "q0.975": hi} for name, (lo, hi) in multipliers.items()},
        "not_constructible": not_constructible,
        "populations": populations,
        "observed": observed,
    }


def benign_control(replicates: int, inner_resamples: int, seed: int, threshold: float) -> dict[str, Any]:
    """An easy population, and in it an interval that is wrong by construction."""
    g, size = int(BENIGN["n_clusters"]), int(BENIGN["cluster_size"])
    p, rho = float(BENIGN["rate"]), float(BENIGN["intra_cluster_correlation"])
    outer = np.random.default_rng([seed, _CONTROL_STREAM, 0])
    inner = np.random.default_rng([seed, _CONTROL_STREAM, 1])
    scale = (1.0 - rho) / rho
    rates = outer.beta(p * scale, (1.0 - p) * scale, size=(replicates, g))
    y = outer.binomial(size, rates).astype(np.float64)
    m = np.full((replicates, g), float(size))
    truth = 1.0 + rho * (size - 1)
    cell = evaluate(
        y, m, truth, threshold, {}, inner, inner_resamples, extra_se_factors={"normal_with_half_the_standard_error": BAD_SE_FACTOR}
    )
    return {
        **BENIGN,
        "truth": truth,
        "half_standard_error_coverage_if_the_estimator_is_normal": float(2.0 * norm.cdf(BAD_SE_FACTOR * _Z) - 1.0),
        **{k: v for k, v in cell.items() if k != "truth"},
    }


def _z_between(a: float, n_a: int, b: float, n_b: int) -> float:
    pooled = (a * n_a + b * n_b) / (n_a + n_b)
    variance = pooled * (1.0 - pooled) * (1.0 / n_a + 1.0 / n_b)
    return (a - b) / math.sqrt(variance) if variance > 0 else 0.0


def _cells(arms: dict[str, Any], level: str) -> list[tuple[str, str, dict[str, Any]]]:
    return [(arm, task, arms[arm][task][level]) for arm in ARMS for task in HEADLINE_TASKS]


def summarise(arms: dict[str, Any], d182_arms: dict[str, Any], threshold: float, replicates: int) -> dict[str, Any]:
    mc = mc_standard_error(replicates)
    floor = NOMINAL - 2.0 * mc
    out: dict[str, Any] = {
        "nominal": NOMINAL,
        "nominal_rate_of_a_one_sided_miss": _ALPHA,
        "monte_carlo_se_of_a_coverage_at_nominal": mc,
        "a_coverage_below_this_is_counted_as_short": floor,
        "coverage": {},
        "readings_in_null_populations": {},
        "controls": {},
    }
    z_all: list[float] = []
    for level in LEVELS:
        cells = _cells(arms, level)
        per_method: dict[str, Any] = {}
        for method in METHODS:
            rows = [
                (cell["populations"][population]["methods"][method], population, arm, task)
                for arm, task, cell in cells
                for population in cell["populations"]
            ]
            lowest = min(rows, key=lambda row: (row[0]["coverage"], row[1], row[2], row[3]))
            by_population: dict[str, Any] = {}
            for population in POPULATIONS:
                sub = [row[0] for row in rows if row[1] == population]
                if sub:
                    by_population[population] = {
                        "n_cells": len(sub),
                        "coverage_min": min(v["coverage"] for v in sub),
                        "coverage_max": max(v["coverage"] for v in sub),
                        "n_cells_short": sum(v["coverage"] < floor for v in sub),
                        "rate_wholly_above_truth_max": max(v["rate_interval_wholly_above_truth"] for v in sub),
                        "rate_wholly_below_truth_max": max(v["rate_interval_wholly_below_truth"] for v in sub),
                    }
            per_method[method] = {
                "n_cell_populations": len(rows),
                "n_cell_populations_short": sum(row[0]["coverage"] < floor for row in rows),
                "n_populations_with_a_cell_short": sum(v["n_cells_short"] > 0 for v in by_population.values()),
                "coverage_min": lowest[0]["coverage"],
                "coverage_min_population": lowest[1],
                "coverage_max": max(row[0]["coverage"] for row in rows),
                "rate_wholly_above_truth_max": max(row[0]["rate_interval_wholly_above_truth"] for row in rows),
                "rate_wholly_below_truth_max": max(row[0]["rate_interval_wholly_below_truth"] for row in rows),
                "by_population": by_population,
            }
        shortest = min(v["n_cell_populations_short"] for v in per_method.values())
        out["coverage"][level] = {
            "methods": per_method,
            "n_methods": len(METHODS),
            "n_methods_with_no_cell_population_short": sum(v["n_cell_populations_short"] == 0 for v in per_method.values()),
            "fewest_cell_populations_short": shortest,
            "methods_with_the_fewest_short": [k for k, v in per_method.items() if v["n_cell_populations_short"] == shortest],
            "highest_coverage_min": max(v["coverage_min"] for v in per_method.values()),
            "methods_with_the_highest_coverage_min": [
                k
                for k, v in per_method.items()
                if v["coverage_min"] == max(w["coverage_min"] for w in per_method.values())
            ],
            "not_constructible": sorted({(p) for _, _, cell in cells for p in cell["not_constructible"]}),
            "n_bca_limit_at_extreme_resample_max": max(
                v["n_bca_limit_at_extreme_resample"] for _, _, cell in cells for v in cell["populations"].values()
            ),
        }

        readings: dict[str, Any] = {}
        for method in METHODS:

            def rates(populations: tuple[str, ...], key: str, cells: Any = cells, method: str = method) -> list[float]:
                return [
                    cell["populations"][population]["methods"][method][key] / replicates
                    for _, _, cell in cells
                    for population in populations
                    if population in cell["populations"]
                ]

            readings[method] = {
                "truth_one_rate_lower_limit_above_one_max": max(rates(TRUTH_ONE, "n_lower_limit_above_one")),
                "truth_threshold_rate_upper_limit_below_threshold_max": max(
                    rates(TRUTH_THRESHOLD, "n_upper_limit_below_threshold")
                ),
                "truth_threshold_rate_lower_limit_above_threshold_max": max(
                    rates(TRUTH_THRESHOLD, "n_lower_limit_above_threshold")
                ),
                "truth_threshold_rate_upper_limit_below_threshold_by_population": {
                    population: max(r)
                    for population in TRUTH_THRESHOLD
                    if (r := rates((population,), "n_upper_limit_below_threshold"))
                },
            }
        below = [v["truth_threshold_rate_upper_limit_below_threshold_max"] for v in readings.values()]
        out["readings_in_null_populations"][level] = {
            "methods": readings,
            "lowest_max_rate_of_a_false_below_threshold": min(below),
            "methods_with_that_rate": [
                k for k, v in readings.items() if v["truth_threshold_rate_upper_limit_below_threshold_max"] == min(below)
            ],
            "n_methods_with_a_false_below_threshold_rate_over_twice_nominal": sum(b > 2 * _ALPHA for b in below),
            "highest_max_rate_of_a_false_above_one": max(
                v["truth_one_rate_lower_limit_above_one_max"] for v in readings.values()
            ),
            "highest_max_rate_of_a_false_above_threshold": max(
                v["truth_threshold_rate_lower_limit_above_threshold_max"] for v in readings.values()
            ),
        }

        zs: list[float] = []
        for arm, task, cell in cells:
            theirs = d182_arms[arm][task][level]["populations"]
            for population in d182.POPULATIONS:
                for method in ("normal", "log"):
                    zs.append(
                        _z_between(
                            cell["populations"][population]["methods"][method]["coverage"],
                            replicates,
                            float(theirs[population][method]["coverage"]),
                            int(theirs[population]["n_replicates"]),
                        )
                    )
        z_all.extend(zs)
        own = [
            cell["populations"][population]["methods"][f"fixed_{population}"]["coverage"]
            for _, _, cell in cells
            for population in d182.OBSERVED_TRUTH
        ]
        gaps = [
            abs(v)
            for _, _, cell in cells
            for per in cell["observed"]["difference_from_d182_in_jackknife_standard_errors"].values()
            for v in per.values()
        ]
        out["controls"][level] = {
            "reproduction": {
                "n_comparisons": len(zs),
                "largest_absolute_z": max(abs(z) for z in zs),
                "n_beyond_three": sum(abs(z) > 3.0 for z in zs),
            },
            "own_population": {
                "n": len(own),
                "coverage_min": min(own),
                "coverage_max": max(own),
                "coverage_mean": math.fsum(own) / len(own),
                "n_short": sum(v < floor for v in own),
            },
            "observed_resamples": {"largest_absolute_difference_in_jackknife_standard_errors": max(gaps)},
        }
    out["controls"]["refuse_to_write_beyond_z"] = _REFUSE_Z

    observed: dict[str, Any] = {}
    for method in ("student_t", "bootstrap_percentile", "bootstrap_t", "bootstrap_bca"):
        worker = [cell["observed"]["intervals"][method] for _, _, cell in _cells(arms, "worker")]
        factory = [cell["observed"]["intervals"][method] for _, _, cell in _cells(arms, "factory")]
        observed[method] = {
            "worker_lo_min": min(i["lo"] for i in worker),
            "worker_hi_max": max(i["hi"] for i in worker),
            "n_worker_cells_with_interval_above_one": sum(i["lo"] > 1.0 for i in worker),
            "n_worker_cells_with_interval_below_threshold": sum(i["hi"] < threshold for i in worker),
            "factory_lo_min": min(i["lo"] for i in factory),
            "factory_hi_max": max(i["hi"] for i in factory),
            "n_factory_cells_with_interval_above_one": sum(i["lo"] > 1.0 for i in factory),
            "n_factory_cells_with_interval_above_threshold": sum(i["lo"] > threshold for i in factory),
        }
    out["observed_readings_by_interval"] = observed
    out["n_cells_per_level"] = len(_cells(arms, LEVELS[0]))
    if max(abs(z) for z in z_all) > _REFUSE_Z:
        raise SystemExit(
            f"a coverage here differs from D182's committed one by {max(abs(z) for z in z_all):.2f} standard errors; "
            "the two simulations are not of the same thing"
        )
    return out


def build(
    replicates: int = REPLICATES,
    inner_resamples: int = INNER_RESAMPLES,
    observed_resamples: int = OBSERVED_RESAMPLES,
    seed: int = SEED,
) -> dict[str, Any]:
    threshold, cells = d182.observed_cells()
    committed = json.loads(_D182_PATH.read_text())
    if float(committed["threshold"]) != threshold:
        raise SystemExit("data/deff_jackknife_coverage_posthoc.json and the registered records disagree on the threshold")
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
                    inner_resamples=inner_resamples,
                    observed_resamples=observed_resamples,
                    seed=seed,
                )
                for level in LEVELS
            }
    payload = {
        "status": "post_hoc",
        "standing": "exploratory; no registered verdict uses an interval on a design effect",
        "what": (
            "simulated coverage, side of the misses and rate of each of the paper's readings for ten "
            "intervals on the linearised design effect, each applied as a procedure to every replicate, "
            "in D182's six populations and four more; with controls, and two further intervals for the "
            "observed data"
        ),
        "assumes": (
            "clusters a simple random sample of clusters; the judge's answers as given; each cell "
            "simulated alone; the truth of a redrawn-cluster population taken as D182 takes it"
        ),
        "reads": [*json.loads(_D182_PATH.read_text())["reads"], "data/deff_jackknife_coverage_posthoc.json"],
        "replicates": replicates,
        "inner_resamples": inner_resamples,
        "observed_resamples": observed_resamples,
        "seed": seed,
        "seed_key": (
            "[seed, draw, figure, level, population, part] by position in this file's order; part 0 draws "
            f"the replicates and part 1 their resamples; population {_OBSERVED_STREAM} is the observed data's "
            f"resamples; the benign control is [seed, {_CONTROL_STREAM}, part]"
        ),
        "threshold": threshold,
        "populations": list(POPULATIONS),
        "populations_with_truth_one": list(TRUTH_ONE),
        "populations_with_truth_at_threshold": list(TRUTH_THRESHOLD),
        "methods": list(METHODS),
        "arms": arms,
        "benign_control": benign_control(replicates, inner_resamples, seed, threshold),
    }
    canonical: dict[str, Any] = canonicalise(payload)
    # Summarised from the rounded cells, so a reader of the file gets the same counts.
    canonical["summary"] = canonicalise(summarise(canonical["arms"], committed["arms"], threshold, replicates))
    return canonical


def render(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, allow_nan=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare a fresh run with the committed file; write nothing")
    parser.add_argument("--out", type=Path, default=_OUT_PATH, help="where to write (default: the committed file)")
    parser.add_argument("--replicates", type=int, default=REPLICATES)
    parser.add_argument("--inner-resamples", type=int, default=INNER_RESAMPLES)
    parser.add_argument("--observed-resamples", type=int, default=OBSERVED_RESAMPLES)
    args = parser.parse_args(argv)
    defaults = (REPLICATES, INNER_RESAMPLES, OBSERVED_RESAMPLES)
    sizes = (args.replicates, args.inner_resamples, args.observed_resamples)
    if sizes != defaults and (args.check or args.out.resolve() == _OUT_PATH.resolve()):
        raise SystemExit("the committed file is written at the default sizes only; give --out for another size")
    text = render(build(*sizes))
    if args.check:
        if not _OUT_PATH.exists() or _OUT_PATH.read_text() != text:
            print(f"{_OUT_PATH.relative_to(_ROOT)} is not what this script writes; rerun `make deff-interval-calibration`")
            return 1
        print(f"{_OUT_PATH.relative_to(_ROOT)} matches a fresh run")
        return 0
    args.out.write_text(text)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
