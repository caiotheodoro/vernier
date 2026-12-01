"""Three attacks on D119's coverage simulation, each left open in D119's own text. (D133, post hoc)

D119 (`scripts/ppi_coverage_posthoc.py`, `data/ppi_coverage_posthoc.json`) added a fourth
population on the fewer-judge-errors side and reported the four-population minimum coverage. It
also wrote three things it did not back with a committed figure:

1. "`lower_bound` ... is not the worst one: an exploratory run during this pass, not committed,
   found some cells covering less at error rates between `lower_bound` and zero". That is a
   finding with no artifact. `error_rate_profile` here is the artifact: the same simulation along
   the whole one-parameter path D119's `lower_bound` and `upper_bound` sit on, the rarer rater
   answer in each judge row at its one-sided Clopper-Pearson bound of confidence `c`, for `c` from
   0.5 to 0.9999 on each side. `c = 0.95` is D119's population. Each population carries the size
   of the one-sided exact test at which the observed gold row rejects it (`1 - c`), so a reader
   can tell a coverage figure in a population the data do not reject from one in a population
   they do. The choice of 0.95 for that bound was D119's and had no other standing; the profile
   shows what the reported floor owes to it.
2. "gold frames stay independent (the committed gold factors are recorded in the block as not
   simulated)". `gold_clustering` simulates them: the gold judge-by-rater table drawn
   Dirichlet-multinomial with the committed gold design effect, with and without D119's
   overdispersed unlabelled count, for Egocentric-10K and the EPIC-KITCHENS-100 grid.
3. The exact test the margin readings were re-based on "too assumes independent frames".
   `gold_only_exact_design_effect` repeats that test on effective counts (count / d, rounded) over
   a grid of common design effects `d` and reports the first `d` at which a Holm-adjusted
   rejection is lost, beside the largest gold design effect the project has committed for any
   corpus. No design effect is committed for Ego4D, so this is a tipping point, not an estimate.

Nothing here replaces a committed figure. `data/ppi_coverage_posthoc.json` is read, not written;
this script draws from its own generators and writes `data/ppi_coverage_profile_posthoc.json`.

What it does not do. The path in (1) moves both judge rows together and is one line through a
two-dimensional family; the minimum along it is an upper bound on the family's infimum, not the
infimum. The rater is still taken as the truth. (2) matches a variance; it is not a redraw of
real clusters, and gold and unlabelled frames of one arm are still drawn independently of each
other. (3) rounds effective counts to integers, so its p-values are not monotone in `d`; the
first failure is reported, not the last success. No corrected interval is offered. No network call.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

import ppi_coverage_posthoc as base  # noqa: E402
from cluster_posthoc import canonicalise  # noqa: E402

_OUT_PATH = _ROOT / "data" / "ppi_coverage_profile_posthoc.json"
_D119_PATH = _ROOT / "data" / "ppi_coverage_posthoc.json"
_CLUSTER_PATH = _ROOT / "data" / "cluster_posthoc.json"

REPLICATES = base.REPLICATES
SEED = base.SEED
# base uses offsets 0 to 2
_PROFILE_SEED_OFFSET = 3
_GOLD_CLUSTER_SEED_OFFSET = 4
D119_LEVEL = base.LEVEL
PROFILE_LEVELS = (0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.975, 0.99, 0.995, 0.999, 0.9999)
SIDES = ("lower", "upper")
ALPHA = 0.05
# (committed figures are rounded on write, hence the 1e-8 in the exact-test reconciliation)
# the committed coverage at c = 0.95 comes from another random stream; agreement is required
# within this many Monte Carlo standard errors of the difference
_AGREE_MC_SE = 6.0
DEFF_GRID = tuple(round(1.0 + 0.05 * i, 2) for i in range(41))  # 1.00 .. 3.00
_GOLD_CLUSTER_SCENARIOS = ("plug_in", "lower_bound")

Floats = NDArray[np.float64]


# ── 1. the error-rate profile ────────────────────────────────────────────────────────────────


def population_at(table: list[list[int]], unl_pos: int, big_n: int, side: str, level: float) -> dict[str, float]:
    """`base.population`'s `lower_bound` / `upper_bound` at a confidence `level` other than 0.95."""
    (n00, n01), (n10, n11) = table
    n = n00 + n01 + n10 + n11
    p_f = (n10 + n11 + unl_pos) / (n + big_n)
    if side == "lower":
        bound = base._cp_lower
    elif side == "upper":
        bound = base._cp_upper
    else:
        raise ValueError(f"unknown side {side!r}")
    q0 = bound(n01, n00 + n01, level) if n01 <= n00 else 1.0 - bound(n00, n00 + n01, level)
    q1 = 1.0 - bound(n10, n10 + n11, level) if n10 <= n11 else bound(n11, n10 + n11, level)
    return {"p_judge_positive": p_f, "q_given_judge_no": q0, "q_given_judge_yes": q1,
            "true_prevalence": p_f * q1 + (1 - p_f) * q0}


def _coverage_row(theta: Floats, se: Floats, truth: float) -> dict[str, Any]:
    err = theta - truth
    above = err - base._Z * se > 0
    below = err + base._Z * se < 0
    cov = 1.0 - float(np.mean(above | below))
    return {
        "coverage": cov,
        "coverage_mc_se": math.sqrt(max(cov * (1 - cov), 0.0) / len(theta)),
        "miss_interval_above_truth": float(np.mean(above)),
        "miss_interval_below_truth": float(np.mean(below)),
        "share_zero_se": float(np.mean(se <= 0)),
    }


def _profile_summary(rows: list[dict[str, Any]], d119_min: float) -> dict[str, Any]:
    """Minimum along the path, inside and outside the band D119's bound drew."""
    inside = [r for r in rows if r["confidence_level"] <= D119_LEVEL]
    worst = min(rows, key=lambda r: r["coverage"])
    worst_in = min(inside, key=lambda r: r["coverage"])
    return {
        "d119_four_population_min_coverage": d119_min,
        "profile_min_coverage": worst["coverage"],
        "profile_min_at": {"side": worst["side"], "confidence_level": worst["confidence_level"]},
        "profile_min_not_rejected_at_alpha": worst_in["coverage"],
        "profile_min_not_rejected_at": {"side": worst_in["side"], "confidence_level": worst_in["confidence_level"]},
        "covers_less_than_d119_min_somewhere": bool(worst["coverage"] < d119_min - _AGREE_MC_SE * worst["coverage_mc_se"]),
        "covers_less_than_d119_min_where_not_rejected": bool(
            worst_in["coverage"] < d119_min - _AGREE_MC_SE * worst_in["coverage_mc_se"]
        ),
        "below_d119_min_by": d119_min - worst["coverage"],
        "below_d119_min_by_where_not_rejected": d119_min - worst_in["coverage"],
    }


def _check_against_d119(label: str, row: dict[str, Any], committed: dict[str, Any]) -> None:
    """Refuse to write if this stream disagrees with the committed one at D119's own population."""
    tol = _AGREE_MC_SE * math.hypot(row["coverage_mc_se"], committed["coverage_mc_se"]) + 1e-12
    if abs(row["coverage"] - committed["coverage"]) > tol:
        raise SystemExit(
            f"{label}: coverage {row['coverage']!r} at c={D119_LEVEL} does not match "
            f"data/ppi_coverage_posthoc.json ({committed['coverage']!r}) within Monte Carlo error"
        )


def _error_rate_profile(tables: dict[str, Any], d119: dict[str, Any], replicates: int, rng: np.random.Generator) -> dict[str, Any]:
    draws: dict[tuple[str, str, str, str, float], tuple[Floats, Floats, float]] = {}
    prevalence: dict[str, Any] = {}
    for arm in base.JUDGE_ARMS:
        prevalence[arm] = {}
        for corpus, per_task in tables[arm].items():
            prevalence[arm][corpus] = {}
            for task in base.TASKS:
                cell = per_task[task]
                committed = d119["prevalence"][arm][corpus][task]
                rows: list[dict[str, Any]] = []
                for side in SIDES:
                    for level in PROFILE_LEVELS:
                        pop = population_at(cell["table_judge_by_rater"], cell["unlabelled_judge_positive"], cell["n_unlabelled"], side, level)
                        theta, ses = base.simulate_arm(pop, cell["n_gold"], cell["n_unlabelled"], replicates, rng)
                        draws[(arm, corpus, task, side, level)] = (theta, ses, pop["true_prevalence"])
                        row = {
                            "side": side, "confidence_level": level, "one_sided_rejection_size": 1.0 - level,
                            "population": pop, **_coverage_row(theta, ses, pop["true_prevalence"]),
                        }
                        if level == D119_LEVEL:
                            _check_against_d119(f"{arm} {corpus} {task} {side}", row, committed["scenarios"][f"{side}_bound"])
                        rows.append(row)
                prevalence[arm][corpus][task] = {
                    "table_judge_by_rater": cell["table_judge_by_rater"],
                    "n_gold": cell["n_gold"],
                    "n_unlabelled": cell["n_unlabelled"],
                    **_profile_summary(rows, committed["min_coverage"]),
                    "path": rows,
                }
    margins: dict[str, Any] = {}
    for arm in base.JUDGE_ARMS:
        margins[arm] = {}
        for key, by_task in d119["margins"][arm].items():
            left, right = key.split("_minus_")
            margins[arm][key] = {}
            for task in base.TASKS:
                rows = []
                for side in SIDES:
                    for level in PROFILE_LEVELS:
                        lt, ls, ltruth = draws[(arm, left, task, side, level)]
                        rt, rs, rtruth = draws[(arm, right, task, side, level)]
                        row = {
                            "side": side, "confidence_level": level, "one_sided_rejection_size": 1.0 - level,
                            "true_margin_pp": (ltruth - rtruth) * 100,
                            **_coverage_row(lt - rt, np.sqrt(ls**2 + rs**2), ltruth - rtruth),
                        }
                        if level == D119_LEVEL:
                            _check_against_d119(f"{arm} {key} {task} {side}", row, by_task[task]["scenarios"][f"{side}_bound"])
                        rows.append(row)
                margins[arm][key][task] = {**_profile_summary(rows, by_task[task]["min_coverage"]), "path": rows}
    return {
        "what": (
            "coverage of the printed interval along the path D119's lower_bound and upper_bound lie on: in each "
            "judge row the rarer rater answer at its one-sided Clopper-Pearson bound of confidence c; both corpora "
            "of a margin at the same side and c"
        ),
        "confidence_levels": list(PROFILE_LEVELS),
        "d119_level": D119_LEVEL,
        "alpha": ALPHA,
        "reading": (
            "a population at confidence c is one the observed gold row rejects in a one-sided exact test of size "
            "1 - c; 'not rejected' means c <= d119_level"
        ),
        "prevalence": prevalence,
        "margins": margins,
    }


# ── 2. clustered gold frames ─────────────────────────────────────────────────────────────────


def simulate_arm_clustered(
    pop: dict[str, float], n: int, big_n: int, replicates: int, rng: np.random.Generator,
    gold_deff: float = 1.0, unl_deff: float = 1.0,
) -> tuple[Floats, Floats]:
    """`base.simulate_arm` with the gold table Dirichlet-multinomial: every cell count keeps its
    mean and has `gold_deff` times its multinomial variance."""
    p_f, q0, q1 = pop["p_judge_positive"], pop["q_given_judge_no"], pop["q_given_judge_yes"]
    cells = np.array([(1 - p_f) * (1 - q0), (1 - p_f) * q0, p_f * (1 - q1), p_f * q1], dtype=np.float64)
    if gold_deff > 1.0:
        rho = (gold_deff - 1.0) / (n - 1)  # deff = 1 + (n - 1) * rho
        k = 1.0 / rho - 1.0
        g = rng.gamma(np.where(cells > 0, cells * k, 1.0), size=(replicates, 4)) * (cells > 0)
        p_draw = g / g.sum(axis=1, keepdims=True)
        # guard the last cell against rounding above one
        p_draw[:, :3] = np.minimum(p_draw[:, :3], 1.0)
        counts = rng.multinomial(n, p_draw).astype(np.float64)
    else:
        counts = rng.multinomial(n, cells, size=replicates).astype(np.float64)
    if unl_deff > 1.0:
        rho_u = (unl_deff - 1.0) / (big_n - 1)
        ku = 1.0 / rho_u - 1.0
        unl = rng.binomial(big_n, rng.beta(p_f * ku, (1 - p_f) * ku, size=replicates)).astype(np.float64)
    else:
        unl = rng.binomial(big_n, p_f, size=replicates).astype(np.float64)
    return base.ppi_from_counts(counts[:, 0], counts[:, 1], counts[:, 2], counts[:, 3], unl, big_n)


def _gold_clustering(tables: dict[str, Any], d119: dict[str, Any], replicates: int, rng: np.random.Generator) -> dict[str, Any]:
    sens = json.loads(_CLUSTER_PATH.read_text())["evaluation_cluster_sensitivity"]["arms"]
    ego, epic = base._EGO, base._EPIC
    arms: dict[str, Any] = {}
    cells_out: list[dict[str, Any]] = []
    gold_deffs: list[float] = []

    def one(cell: dict[str, Any], scenario: str, gold_deff: float, unl_deff: float) -> tuple[Floats, Floats, float]:
        pop = base.population(cell["table_judge_by_rater"], cell["unlabelled_judge_positive"], cell["n_unlabelled"], scenario)
        theta, ses = simulate_arm_clustered(pop, cell["n_gold"], cell["n_unlabelled"], replicates, rng, gold_deff, unl_deff)
        return theta, ses, pop["true_prevalence"]

    def cov(d: tuple[Floats, Floats, float]) -> float:
        return base.coverage_at(d[0], d[1], d[2], base._Z)

    def cov_margin(left: tuple[Floats, Floats, float], right: tuple[Floats, Floats, float]) -> float:
        return base.coverage_at(left[0] - right[0], np.sqrt(left[1] ** 2 + right[1] ** 2), left[2] - right[2], base._Z)

    for arm in base.JUDGE_ARMS:
        block = sens[base._CLUSTER_ARM[arm]]
        committed_arm = d119["dependence"]["arms"][arm]
        arms[arm] = {}
        for task in base.TASKS:
            ego_gold = float(block["egocentric_10k_prevalence"][task]["model1_ego_deff_gold"])
            ego_unl = float(block["egocentric_10k_prevalence"][task]["model1_ego_deff_unl"])
            gold_deffs.append(ego_gold)
            ego_cell, epic_cell = tables[arm][ego][task], tables[arm][epic][task]
            committed_task = committed_arm[task]
            ego_draws: dict[str, dict[str, tuple[Floats, Floats, float]]] = {}
            ego_out: dict[str, Any] = {}
            for scenario in _GOLD_CLUSTER_SCENARIOS:
                ego_draws[scenario] = {
                    "gold_only": one(ego_cell, scenario, ego_gold, 1.0),
                    "both": one(ego_cell, scenario, ego_gold, ego_unl),
                }
                was = committed_task["egocentric_10k_prevalence"]["scenarios"][scenario]
                ego_out[scenario] = {
                    "coverage_independent_frames": was["coverage_independent_frames"],
                    "coverage_unlabelled_clustered_d119": was["coverage"],
                    "coverage_gold_clustered": cov(ego_draws[scenario]["gold_only"]),
                    "coverage_both_clustered": cov(ego_draws[scenario]["both"]),
                }
                cells_out.append({"kind": "prevalence", "scenario": scenario, **ego_out[scenario]})
            grid_out: list[dict[str, Any]] = []
            for point, was_row in zip(block["egocentric_minus_epic_margin"][task]["model1_epic_k37_grid"], committed_task["epic_grid"], strict=True):
                epic_gold, epic_unl = float(point["epic_deff_gold"]), float(point["epic_deff_unl"])
                gold_deffs.append(epic_gold)
                row: dict[str, Any] = {
                    "scenario": point["scenario"], "rho_epic": point["rho_epic"],
                    "gold_deff": epic_gold, "unlabelled_deff": epic_unl, "epic_prevalence": {}, "margin": {},
                }
                for scenario in _GOLD_CLUSTER_SCENARIOS:
                    g_only = one(epic_cell, scenario, epic_gold, 1.0)
                    both = one(epic_cell, scenario, epic_gold, epic_unl)
                    wp, wm = was_row["epic_prevalence"][scenario], was_row["margin"][scenario]
                    row["epic_prevalence"][scenario] = {
                        "coverage_independent_frames": wp["coverage_independent_frames"],
                        "coverage_unlabelled_clustered_d119": wp["coverage"],
                        "coverage_gold_clustered": cov(g_only),
                        "coverage_both_clustered": cov(both),
                    }
                    row["margin"][scenario] = {
                        "coverage_independent_frames": wm["coverage_independent_frames"],
                        "coverage_unlabelled_clustered_d119": wm["coverage"],
                        "coverage_gold_clustered": cov_margin(ego_draws[scenario]["gold_only"], g_only),
                        "coverage_both_clustered": cov_margin(ego_draws[scenario]["both"], both),
                    }
                    cells_out.append({"kind": "prevalence", "scenario": scenario, **row["epic_prevalence"][scenario]})
                    cells_out.append({"kind": "margin", "scenario": scenario, **row["margin"][scenario]})
                grid_out.append(row)
            arms[arm][task] = {
                "egocentric_10k_prevalence": {"gold_deff": ego_gold, "unlabelled_deff": ego_unl, "scenarios": ego_out},
                "epic_grid": grid_out,
            }
    by_scenario: dict[str, Any] = {}
    for scenario in _GOLD_CLUSTER_SCENARIOS:
        sel = [c for c in cells_out if c["scenario"] == scenario]
        by_scenario[scenario] = {
            "n_cells": len(sel),
            "min_coverage_both_clustered": min(c["coverage_both_clustered"] for c in sel),
            "min_coverage_unlabelled_clustered_d119": min(c["coverage_unlabelled_clustered_d119"] for c in sel),
            "max_drop_from_gold_clustering_alone": max(c["coverage_independent_frames"] - c["coverage_gold_clustered"] for c in sel),
            "max_further_drop_beyond_d119": max(c["coverage_unlabelled_clustered_d119"] - c["coverage_both_clustered"] for c in sel),
        }
    return {
        "model": (
            "gold judge-by-rater table Dirichlet-multinomial with the committed gold design effect times the "
            "multinomial variance; unlabelled judge-positive count beta-binomial as in D119 where 'both'; coverage "
            "is of the printed interval, whose standard error assumes independent frames"
        ),
        "design_effects_from": "data/cluster_posthoc.json#evaluation_cluster_sensitivity",
        "scenarios": list(_GOLD_CLUSTER_SCENARIOS),
        "max_committed_gold_deff": max(gold_deffs),
        "not_covered": [
            "Ego4D: no design effect is committed for it",
            "dependence between an arm's gold frames and its unlabelled frames",
            "real clusters: the evaluation frames carry no cluster identifier",
        ],
        "by_scenario": by_scenario,
        "arms": arms,
    }


# ── 3. the exact test under a common design effect ───────────────────────────────────────────


def exact_under_design_effect(comparisons: dict[str, Any], grid: tuple[float, ...] = DEFF_GRID) -> list[dict[str, Any]]:
    """Fisher's exact test on effective counts `round(count / d)`, Holm-adjusted over the family,
    at each common design effect `d`."""
    keys = [(c, t) for c in comparisons for t in base.TASKS]
    out: list[dict[str, Any]] = []
    for d in grid:
        eff = []
        for c, t in keys:
            cell = comparisons[c][t]
            ln, rn = round(cell["left"]["n_gold"] / d), round(cell["right"]["n_gold"] / d)
            lp = min(round(cell["left"]["rater_positive"] / d), ln)
            rp = min(round(cell["right"]["rater_positive"] / d), rn)
            eff.append((lp, ln, rp, rn))
        raw = [base.fisher_two_sided(*e) for e in eff]
        adj = base.holm(raw)
        out.append({
            "design_effect": d,
            "tests": {
                f"{c}:{t}": {
                    "effective_left": {"rater_positive": e[0], "n": e[1]},
                    "effective_right": {"rater_positive": e[2], "n": e[3]},
                    "fisher_exact_p_two_sided": p, "holm_adjusted_p": a, "rejects_equal_rates": bool(a < ALPHA),
                }
                for (c, t), e, p, a in zip(keys, eff, raw, adj, strict=True)
            },
        })
    return out


def _exact_design_effect(d119: dict[str, Any], max_gold_deff: float) -> dict[str, Any]:
    comparisons = d119["gold_only_exact"]["comparisons"]
    grid = exact_under_design_effect(comparisons)
    at_one = grid[0]["tests"]
    for name, test in at_one.items():
        c, t = name.split(":")
        if abs(test["holm_adjusted_p"] - comparisons[c][t]["holm_adjusted_p"]) > 1e-8:
            raise SystemExit(f"{name}: the test at design effect 1 does not reproduce data/ppi_coverage_posthoc.json")
    rejecting = sorted(name for name, test in at_one.items() if test["rejects_equal_rates"])
    first_loss: dict[str, float | None] = {}
    for name in rejecting:
        lost = [row["design_effect"] for row in grid if not row["tests"][name]["rejects_equal_rates"]]
        first_loss[name] = lost[0] if lost else None
    finite = [v for v in first_loss.values() if v is not None]
    first_any = min(finite) if finite else None
    return {
        "what": (
            "D119's gold-only exact test on effective counts round(count / d), the same d for both corpora and "
            "every test, Holm-adjusted over the same family"
        ),
        "alpha": ALPHA,
        "grid": {"from": DEFF_GRID[0], "to": DEFF_GRID[-1], "n": len(DEFF_GRID)},
        "rejecting_at_independence": rejecting,
        "first_design_effect_losing_rejection": first_loss,
        "first_design_effect_losing_any_rejection": first_any,
        "max_committed_gold_deff_any_corpus": max_gold_deff,
        "all_rejections_survive_max_committed_gold_deff": bool(first_any is None or first_any > max_gold_deff),
        "caveat": "no gold design effect is committed for Ego4D; rounding makes p non-monotone in d",
        "by_design_effect": grid,
    }


# ── build ────────────────────────────────────────────────────────────────────────────────────


def build(replicates: int = REPLICATES, seed: int = SEED) -> dict[str, Any]:
    tables = base.observed_tables()
    d119 = json.loads(_D119_PATH.read_text())
    profile = _error_rate_profile(tables, d119, replicates, np.random.default_rng(seed + _PROFILE_SEED_OFFSET))
    gold = _gold_clustering(tables, d119, replicates, np.random.default_rng(seed + _GOLD_CLUSTER_SEED_OFFSET))
    exact = _exact_design_effect(d119, gold["max_committed_gold_deff"])

    prev = [c for a in profile["prevalence"].values() for co in a.values() for c in co.values()]
    marg = [c for a in profile["margins"].values() for k in a.values() for c in k.values()]
    summary = {
        "n_prevalence_cells": len(prev),
        "n_margin_cells": len(marg),
        "d119_prevalence_min_coverage": d119["summary"]["prevalence_min_coverage"],
        "d119_margin_min_coverage": d119["summary"]["margin_min_coverage"],
        "profile_prevalence_min_coverage": min(c["profile_min_coverage"] for c in prev),
        "profile_prevalence_min_coverage_not_rejected": min(c["profile_min_not_rejected_at_alpha"] for c in prev),
        "profile_margin_min_coverage": min(c["profile_min_coverage"] for c in marg),
        "profile_margin_min_coverage_not_rejected": min(c["profile_min_not_rejected_at_alpha"] for c in marg),
        "n_prevalence_cells_below_d119_min_somewhere": sum(1 for c in prev if c["covers_less_than_d119_min_somewhere"]),
        "n_prevalence_cells_below_d119_min_where_not_rejected": sum(1 for c in prev if c["covers_less_than_d119_min_where_not_rejected"]),
        "n_margin_cells_below_d119_min_somewhere": sum(1 for c in marg if c["covers_less_than_d119_min_somewhere"]),
        "n_margin_cells_below_d119_min_where_not_rejected": sum(1 for c in marg if c["covers_less_than_d119_min_where_not_rejected"]),
        # a minimum at the far end of the grid means the path was still falling where it stopped
        "n_prevalence_cells_min_at_last_grid_level": sum(1 for c in prev if c["profile_min_at"]["confidence_level"] == PROFILE_LEVELS[-1]),
        "n_margin_cells_min_at_last_grid_level": sum(1 for c in marg if c["profile_min_at"]["confidence_level"] == PROFILE_LEVELS[-1]),
        "max_prevalence_shortfall_below_d119_min": max(c["below_d119_min_by"] for c in prev),
        "max_margin_shortfall_below_d119_min": max(c["below_d119_min_by"] for c in marg),
        "max_prevalence_shortfall_below_d119_min_where_not_rejected": max(c["below_d119_min_by_where_not_rejected"] for c in prev),
        "max_margin_shortfall_below_d119_min_where_not_rejected": max(c["below_d119_min_by_where_not_rejected"] for c in marg),
        "gold_clustering_max_committed_gold_deff": gold["max_committed_gold_deff"],
        "gold_clustering_max_drop_alone": max(b["max_drop_from_gold_clustering_alone"] for b in gold["by_scenario"].values()),
        "gold_clustering_max_further_drop_beyond_d119": max(b["max_further_drop_beyond_d119"] for b in gold["by_scenario"].values()),
        "gold_clustering_min_coverage_both": min(b["min_coverage_both_clustered"] for b in gold["by_scenario"].values()),
        "exact_first_design_effect_losing_any_rejection": exact["first_design_effect_losing_any_rejection"],
        "exact_all_rejections_survive_max_committed_gold_deff": exact["all_rejections_survive_max_committed_gold_deff"],
    }
    return {
        "decision": "D133",
        "status": "post_hoc",
        "question": "what D119's coverage floor owes to its choice of bound, to independent gold frames, and what its exact test owes to independent frames",
        "extends": "data/ppi_coverage_posthoc.json (read, not written)",
        "level": base.LEVEL,
        "replicates": replicates,
        "seeds": {"error_rate_profile": seed + _PROFILE_SEED_OFFSET, "gold_clustering": seed + _GOLD_CLUSTER_SEED_OFFSET},
        "not_covered": [
            "judge rows moved separately: the path is one line through a two-parameter family",
            "rater error: the single rater is taken as the truth",
            "Ego4D clustering: no design effect is committed for it",
            "a corrected interval: none is offered",
        ],
        "summary": summary,
        "error_rate_profile": profile,
        "gold_clustering": gold,
        "gold_only_exact_design_effect": exact,
    }


def render(payload: dict[str, Any]) -> str:
    return json.dumps(canonicalise(payload), indent=2, allow_nan=False) + "\n"


def main() -> int:
    payload = build()
    _OUT_PATH.write_text(render(payload))
    print(json.dumps(canonicalise(payload["summary"]), indent=2))
    print(f"\nwrote {_OUT_PATH.relative_to(_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
