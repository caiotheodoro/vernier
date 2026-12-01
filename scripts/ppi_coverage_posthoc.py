"""Does the gold-corrected interval hold its 95% at the gold sizes this project has? (D113)

Every gold-corrected interval in the paper is `estimate +/- 1.96 * se`, with the standard error
from the large-sample variance of PPI++ (`src/vernier/estimation/ppi.py`). That formula is exact
only as the number of gold frames grows. Here the gold arms hold 30 to 63 frames, the outcome
is a yes/no label, the judge disagrees with the rater on a handful of frames per arm, some
cells of the judge-by-rater table are empty, and the tuning weight lambda is estimated on the
same gold frames and clipped to [0, 1]. Under those conditions nothing guarantees a `+/- 1.96 * se`
interval its stated coverage. The paper's reading of the comparative margin ("the
published lead lies inside the interval", "the interval excludes zero") is a reading of exactly
those intervals, so it is worth knowing how often they contain the truth.

This script measures that by simulation, with the estimator's own arithmetic and nothing else:

1. For each judge arm, corpus and task, read the observed judge-by-rater table on the gold
   frames and the judge's positive count on the unlabelled pool.
2. Build a population from it under three scenarios (`SCENARIOS`). The judge-positive rate is
   always the pooled observed one; the scenarios differ in how the rater's answer given the
   judge's answer is filled in where the gold table is thin:
     - `plug_in`: the observed cell rates, empty cells left empty;
     - `jeffreys`: every cell count plus one half, so no cell is impossible;
     - `upper_bound`: in each judge row, the rarer rater answer set to its one-sided 95%
       Clopper-Pearson upper bound, i.e. as many judge errors as the gold sample cannot rule
       out.
3. Draw `n` gold frames and `N` unlabelled frames from that population, independently, many
   times; compute the PPI++ estimate and its interval each time exactly as
   `estimation/ppi.py` does (the vectorised form here is checked against that function in
   `tests/test_ppi_coverage_posthoc.py`, and against the committed estimates before anything
   is written); count how often the interval contains the population's true prevalence.
4. Do the same for each margin between two corpora, with the summed variance
   `scripts/margin_analysis.py` uses.

It then reports two alternative intervals for the observed margins and prevalences, and whether
any reading of the paper changes under them:

- `student_t`: the same standard error with a Student-t critical value. Degrees of freedom are
  `n - 1` for one arm and Welch-Satterthwaite over the two gold terms for a margin, both fixed
  at the observed table's value; its simulated coverage is reported beside the normal one.
- `calibrated`: the same standard error with the critical value that would have given 95%
  coverage in the least favourable of the three scenarios (the 95th percentile of
  |estimate - truth| / se over the replicates). When more than 5% of replicates in a scenario
  have a zero standard error and a wrong estimate, no finite multiplier exists and the cell says
  so instead of printing one.

D118 (a hostile re-read of D113) adds four things, each on its own random stream so that every
figure D113 wrote is reproduced bit for bit:

- `lower_bound`, a fourth population: the mirror of `upper_bound`, with the rarer rater answer in
  each judge row at its one-sided 95% Clopper-Pearson *lower* bound. D113's three populations
  all hold as many judge errors as were observed or more. A Wald-type interval is at its worst
  when errors are rarer than observed, because a gold sample that shows none of them reports a
  near-zero standard error around a wrong estimate. The data exclude that direction no more
  than they exclude `upper_bound`.
- every ordered pair of populations for a margin (left corpus in one, right corpus in another),
  not only the matched pairs. `calibrated` is now the critical value that reaches the level in
  the least favourable of those pairs; D113's three-population value is kept beside it as
  `d113_three_populations`, with its coverage in the populations it was not tuned on.
- `gold_only_exact`: Fisher's exact test of the rater's positive rate between two corpora on the
  gold frames alone. It uses no judge output, no large-sample variance and no tuning weight, so
  it is the reading of "the lead excludes zero" that does not lean on the interval under attack.
- `dependence`: the same coverage when the unlabelled judge-positive count is overdispersed by
  the design effects `data/cluster_posthoc.json` commits (measured for Egocentric-10K, a
  three-point grid for EPIC-KITCHENS-100). The evaluation frames carry no cluster identifier, so
  this is a variance-matched beta-binomial count, not a redraw of real clusters; gold frames
  stay independent (the committed gold factors are 1.00 to 1.16).

What this does not do. Outside `dependence`, frames are drawn independently. The rater is taken
as the truth, as everywhere else in the project. The four scenarios are populations near the
observed tables, not a guarantee over all populations: `lower_bound` is not the worst
population either, only the first one tried on that side. The calibrated multiplier is post hoc,
depends strongly on which populations it is tuned on, and is reported to show that, not as a
repair; no committed estimate or interval is replaced by it.

Reads `data/margin_exploratory.json`, `data/cluster_posthoc.json`, the frozen labels and judge
output through `scripts/margin_analysis.py`; writes `data/ppi_coverage_posthoc.json`. No network call.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.stats import beta, fisher_exact, norm
from scipy.stats import t as student_t

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

import margin_analysis as ma  # noqa: E402
from cluster_posthoc import canonicalise  # noqa: E402

from vernier.agreement.core import _LABEL_FIELD, _RESPONSE_FIELD  # noqa: E402
from vernier.sampling.membership import load_membership  # noqa: E402

_OUT_PATH = _ROOT / "data" / "ppi_coverage_posthoc.json"
_MARGIN_PATH = _ROOT / "data" / "margin_exploratory.json"

LEVEL = 0.95
_Z = float(norm.ppf(1 - (1 - LEVEL) / 2))
REPLICATES = 200_000
SEED = 20261130
D113_SCENARIOS = ("plug_in", "jeffreys", "upper_bound")
SCENARIOS = (*D113_SCENARIOS, "lower_bound")
# D118 draws come from their own generators, so D113's stream and figures are untouched.
_LOWER_BOUND_SEED_OFFSET = 1
_DEPENDENCE_SEED_OFFSET = 2
_DEPENDENCE_SCENARIOS = ("plug_in", "lower_bound")
_CLUSTER_PATH = _ROOT / "data" / "cluster_posthoc.json"
_CLUSTER_ARM = {"open_judge_gold_pool": "open_judge_arm", "vendor_full_arm": "vendor_full_arm"}
_EGO, _EPIC = "egocentric-10k", "epic-kitchens-100"
TASKS = ("hand_count", "manipulation")
JUDGE_ARMS = ("open_judge_gold_pool", "vendor_full_arm")
_RECONCILE_TOL = 1e-9
_SAMPLE_OF = {corpus: sample for sample, corpus in ma._CORPUS_NAME.items()}

Floats = NDArray[np.float64]


# ── the estimator, on counts ─────────────────────────────────────────────────────────────────


def ppi_from_counts(
    n00: Floats, n01: Floats, n10: Floats, n11: Floats, unl_pos: Floats, big_n: int
) -> tuple[Floats, Floats]:
    """PPI++ estimate and standard error from the gold 2x2 counts `n[judge][rater]` and the
    judge-positive count on `big_n` unlabelled frames. The arithmetic of
    `vernier.estimation.ppi.ppi_estimate` with `cluster_by=None`, vectorised over replicates."""
    n = n00 + n01 + n10 + n11
    mean_f = (n10 + n11) / n
    mean_y = (n01 + n11) / n
    var_f = n / (n - 1) * mean_f * (1 - mean_f)
    cov = n / (n - 1) * (n11 / n - mean_f * mean_y)
    with np.errstate(divide="ignore", invalid="ignore"):
        lam = np.where(var_f > 0, np.clip(cov / np.where(var_f > 0, var_f, 1.0), 0.0, 1.0), 0.0)
    mean_unl = unl_pos / big_n
    theta = lam * mean_unl + mean_y - lam * mean_f
    # residual y - lam*f takes the values 0, 1, -lam, 1-lam on the four cells
    mean_r = (n01 + n10 * (-lam) + n11 * (1 - lam)) / n
    mean_r2 = (n01 + n10 * lam**2 + n11 * (1 - lam) ** 2) / n
    var_resid = n / (n - 1) * np.maximum(mean_r2 - mean_r**2, 0.0)
    var_unl = big_n / (big_n - 1) * mean_unl * (1 - mean_unl)
    gold_term = var_resid / n
    unl_term = lam**2 * var_unl / big_n
    return theta, np.sqrt(gold_term + unl_term)


def _gold_term(n00: float, n01: float, n10: float, n11: float) -> float:
    """The gold-residual part of the variance for one observed table (for the Welch df)."""
    a = np.array([n00], dtype=np.float64), np.array([n01], dtype=np.float64)
    b = np.array([n10], dtype=np.float64), np.array([n11], dtype=np.float64)
    # an unlabelled pool with zero variance leaves only the gold term
    _, se = ppi_from_counts(a[0], a[1], b[0], b[1], np.array([0.0]), 2)
    return float(se[0] ** 2)


# ── populations ──────────────────────────────────────────────────────────────────────────────


def _cp_upper(k: int, n: int, level: float = LEVEL) -> float:
    """One-sided Clopper-Pearson upper bound for `k` of `n`."""
    if n == 0:
        return 0.5
    if k >= n:
        return 1.0
    return float(beta.ppf(level, k + 1, n - k))


def _cp_lower(k: int, n: int, level: float = LEVEL) -> float:
    """One-sided Clopper-Pearson lower bound for `k` of `n`."""
    if n == 0:
        return 0.5
    if k <= 0:
        return 0.0
    return float(beta.ppf(1 - level, k, n - k + 1))


def population(table: list[list[int]], unl_pos: int, big_n: int, scenario: str) -> dict[str, float]:
    """(P(judge=1), P(rater=1 | judge=0), P(rater=1 | judge=1)) and the true prevalence."""
    (n00, n01), (n10, n11) = table
    n = n00 + n01 + n10 + n11
    p_f = (n10 + n11 + unl_pos) / (n + big_n)
    if scenario == "plug_in":
        q0 = n01 / (n00 + n01) if n00 + n01 else 0.0
        q1 = n11 / (n10 + n11) if n10 + n11 else 1.0
    elif scenario == "jeffreys":
        q0 = (n01 + 0.5) / (n00 + n01 + 1.0)
        q1 = (n11 + 0.5) / (n10 + n11 + 1.0)
    elif scenario == "upper_bound":
        # judge said no: the rarer rater answer is "yes" (an under-call) unless the row says otherwise
        q0 = _cp_upper(n01, n00 + n01) if n01 <= n00 else 1.0 - _cp_upper(n00, n00 + n01)
        # judge said yes: the rarer rater answer is "no" (an over-call) unless the row says otherwise
        q1 = 1.0 - _cp_upper(n10, n10 + n11) if n10 <= n11 else _cp_upper(n11, n10 + n11)
    elif scenario == "lower_bound":
        # the mirror of `upper_bound`: the same rarer answers, at their lower bound
        q0 = _cp_lower(n01, n00 + n01) if n01 <= n00 else 1.0 - _cp_lower(n00, n00 + n01)
        q1 = 1.0 - _cp_lower(n10, n10 + n11) if n10 <= n11 else _cp_lower(n11, n10 + n11)
    else:
        raise ValueError(f"unknown scenario {scenario!r}")
    return {"p_judge_positive": p_f, "q_given_judge_no": q0, "q_given_judge_yes": q1,
            "true_prevalence": p_f * q1 + (1 - p_f) * q0}


def simulate_arm(
    pop: dict[str, float], n: int, big_n: int, replicates: int, rng: np.random.Generator, unl_deff: float = 1.0
) -> tuple[Floats, Floats]:
    """`replicates` independent (estimate, se) pairs from one population.

    `unl_deff > 1` overdisperses the unlabelled judge-positive count: beta-binomial with the
    same mean and `unl_deff` times the binomial variance (D118, `dependence`). The gold table
    stays multinomial."""
    p_f, q0, q1 = pop["p_judge_positive"], pop["q_given_judge_no"], pop["q_given_judge_yes"]
    cells = [(1 - p_f) * (1 - q0), (1 - p_f) * q0, p_f * (1 - q1), p_f * q1]
    counts = rng.multinomial(n, cells, size=replicates).astype(np.float64)
    if unl_deff > 1.0:
        rho = (unl_deff - 1.0) / (big_n - 1)  # deff = 1 + (N - 1) * rho
        k = 1.0 / rho - 1.0
        p_draw = rng.beta(p_f * k, (1 - p_f) * k, size=replicates)
        unl = rng.binomial(big_n, p_draw).astype(np.float64)
    else:
        unl = rng.binomial(big_n, p_f, size=replicates).astype(np.float64)
    return ppi_from_counts(counts[:, 0], counts[:, 1], counts[:, 2], counts[:, 3], unl, big_n)


def coverage_cell(theta: Floats, se: Floats, truth: float, t_crit: float) -> dict[str, Any]:
    """Coverage of `theta +/- z*se`, where it misses, the multiplier that would give 95%, and the
    coverage of the same interval at the Student-t critical value `t_crit`."""
    err = theta - truth
    lo_miss = err - _Z * se > 0  # whole interval above the truth
    hi_miss = err + _Z * se < 0  # whole interval below the truth
    r = len(theta)
    cov = 1.0 - float(np.mean(lo_miss | hi_miss))
    zero_se = se <= 0
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(zero_se, np.where(np.abs(err) > 1e-12, np.inf, 0.0), np.abs(err) / np.where(zero_se, 1.0, se))
    crit = float(np.quantile(ratio, LEVEL, method="higher"))
    cell: dict[str, Any] = {
        "coverage": cov,
        "coverage_mc_se": math.sqrt(max(cov * (1 - cov), 0.0) / r),
        "coverage_student_t": float(np.mean(np.abs(err) <= t_crit * se)),
        "miss_interval_above_truth": float(np.mean(lo_miss)),
        "miss_interval_below_truth": float(np.mean(hi_miss)),
        "share_zero_se": float(np.mean(zero_se)),
        "mean_se_over_sd_of_estimate": float(np.mean(se) / np.std(theta)) if float(np.std(theta)) > 0 else None,
        "calibrated_critical_value": crit if math.isfinite(crit) else None,
    }
    return cell


def coverage_at(theta: Floats, se: Floats, truth: float, crit: float) -> float:
    """Share of replicates whose `theta +/- crit*se` contains `truth`."""
    return float(np.mean(np.abs(theta - truth) <= crit * se))


def fisher_two_sided(left_pos: int, left_n: int, right_pos: int, right_n: int) -> float:
    """Fisher's exact two-sided p for equal positive rates in two independent samples."""
    return float(fisher_exact([[left_pos, left_n - left_pos], [right_pos, right_n - right_pos]]).pvalue)


def holm(pvalues: list[float]) -> list[float]:
    """Holm step-down adjusted p-values, in the order given."""
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    adjusted = [0.0] * len(pvalues)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(pvalues) - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted


# ── observed inputs ──────────────────────────────────────────────────────────────────────────


def observed_tables() -> dict[str, dict[str, dict[str, dict[str, Any]]]]:
    """arm -> corpus -> task -> {table[judge][rater], n_gold, n_unlabelled, unlabelled_positive}."""
    primary = ma._load_labels()
    out: dict[str, dict[str, dict[str, dict[str, Any]]]] = {a: {} for a in JUDGE_ARMS}
    for sample in ma._SAMPLES:
        ids = {f.frame_id for f in load_membership(sample, ma._MEMBERSHIP_ROOT)}
        gold = [lab for lab in primary if lab.frame_id in ids]
        gold_ids = {lab.frame_id for lab in gold}
        pools = {"open_judge_gold_pool": ma._load_judged(sample), "vendor_full_arm": ma._vendor_full_arm(sample, gold)}
        for arm, judged in pools.items():
            ok = {j.frame_id: j for j in judged if j.status == "ok"}
            per_task: dict[str, dict[str, Any]] = {}
            for task in TASKS:
                table = [[0, 0], [0, 0]]
                for lab in gold:
                    f = int(bool(_RESPONSE_FIELD[task](ok[lab.frame_id])))
                    y = int(bool(_LABEL_FIELD[task](lab)))
                    table[f][y] += 1
                unl = [int(bool(_RESPONSE_FIELD[task](j))) for fid, j in ok.items() if fid not in gold_ids]
                per_task[task] = {
                    "table_judge_by_rater": table,
                    "n_gold": len(gold),
                    "n_unlabelled": len(unl),
                    "unlabelled_judge_positive": int(sum(unl)),
                }
            out[arm][ma._CORPUS_NAME[sample]] = per_task
    return out


def _observed_estimate(cell: dict[str, Any]) -> tuple[float, float]:
    (n00, n01), (n10, n11) = cell["table_judge_by_rater"]
    a, b, c, d = (np.array([float(v)]) for v in (n00, n01, n10, n11))
    theta, se = ppi_from_counts(a, b, c, d, np.array([float(cell["unlabelled_judge_positive"])]), cell["n_unlabelled"])
    return float(theta[0]), float(se[0])


def _committed_margins() -> dict[str, Any]:
    d = json.loads(_MARGIN_PATH.read_text())
    return {"open_judge_gold_pool": d["comparisons"], "vendor_full_arm": d["vendor_full_arm"]["comparisons"]}


def _verdicts(point: float, half: float, published: float) -> dict[str, Any]:
    lo, hi = point - half, point + half
    return {
        "ci_pp": {"lo": lo, "hi": hi},
        "published_inside": bool(lo <= published <= hi),
        "excludes_zero": bool(lo > 0 or hi < 0),
    }


# ── assembly ─────────────────────────────────────────────────────────────────────────────────


def _d113_view(cells: dict[str, Any]) -> dict[str, Any]:
    """The figures D113 reported for a cell, over its three populations."""
    three = [cells[s] for s in D113_SCENARIOS]
    return {
        "min_coverage": min(s["coverage"] for s in three),
        "min_coverage_student_t": min(s["coverage_student_t"] for s in three),
        "max_miss_interval_above_truth": max(s["miss_interval_above_truth"] for s in three),
        "max_miss_interval_below_truth": max(s["miss_interval_below_truth"] for s in three),
    }


def _calibrated(point: float, se: float, published: float, crits: list[float | None]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    if any(c is None for c in crits):
        why = "more than 5% of replicates in a population have a zero standard error and a wrong estimate"
        return {"critical_value": None, "why": why}, None
    c = max(max(v for v in crits if v is not None), _Z)  # never narrower than the interval the paper prints
    cal = _verdicts(point, c * se, published)
    return {"critical_value": c, "widening_factor": c / _Z, **cal}, cal


def _changed(cal: dict[str, Any] | None, normal: dict[str, Any]) -> bool | None:
    if cal is None:
        return None
    return bool(cal["published_inside"] != normal["published_inside"] or cal["excludes_zero"] != normal["excludes_zero"])


def _gold_only_exact(tables: dict[str, dict[str, dict[str, dict[str, Any]]]], comparisons: list[str]) -> dict[str, Any]:
    """Fisher's exact test of the rater's positive rate between corpora, on gold frames alone."""

    def rater(corpus: str, task: str) -> tuple[int, int]:
        seen = set()
        for arm in JUDGE_ARMS:
            (n00, n01), (n10, n11) = tables[arm][corpus][task]["table_judge_by_rater"]
            seen.add((n01 + n11, n00 + n01 + n10 + n11))
        if len(seen) != 1:  # the rater's labels do not depend on which judge is beside them
            raise SystemExit(f"{corpus} {task}: the gold rater margin differs between judge arms: {sorted(seen)}")
        return seen.pop()

    keys = [(c, t) for c in comparisons for t in TASKS]
    raw: list[float] = []
    cells: list[dict[str, Any]] = []
    for comparison, task in keys:
        left, right = comparison.split("_minus_")
        (lp, ln), (rp, rn) = rater(left, task), rater(right, task)
        p = fisher_two_sided(lp, ln, rp, rn)
        raw.append(p)
        cells.append({
            "left": {"rater_positive": lp, "n_gold": ln},
            "right": {"rater_positive": rp, "n_gold": rn},
            "difference_pp": (lp / ln - rp / rn) * 100,
            "fisher_exact_p_two_sided": p,
        })
    adjusted = holm(raw)
    out: dict[str, Any] = {
        "what": "rater-positive rate on the gold frames of two corpora; no judge output, no large-sample variance",
        "family": "the four comparison-by-task tests, Holm-adjusted",
        "alpha": 1 - LEVEL,
        "comparisons": {},
    }
    for (comparison, task), cell, adj in zip(keys, cells, adjusted, strict=True):
        cell["holm_adjusted_p"] = adj
        cell["rejects_equal_rates"] = bool(adj < 1 - LEVEL)
        out["comparisons"].setdefault(comparison, {})[task] = cell
    return out


def _dependence(
    tables: dict[str, dict[str, dict[str, dict[str, Any]]]],
    iid: dict[tuple[str, str, str, str], tuple[Floats, Floats, float]],
    replicates: int,
    rng: np.random.Generator,
) -> dict[str, Any]:
    """Coverage of the printed (independent-frames) interval when the unlabelled judge-positive
    count carries the design effects committed in `data/cluster_posthoc.json`."""
    sens = json.loads(_CLUSTER_PATH.read_text())["evaluation_cluster_sensitivity"]["arms"]
    margin_key = f"{_EGO}_minus_{_EPIC}"
    arms: dict[str, Any] = {}
    for arm in JUDGE_ARMS:
        block = sens[_CLUSTER_ARM[arm]]
        arms[arm] = {}
        for task in TASKS:
            ego_deff = float(block["egocentric_10k_prevalence"][task]["model1_ego_deff_unl"])
            grid = block["egocentric_minus_epic_margin"][task]["model1_epic_k37_grid"]
            ego_cell, epic_cell = tables[arm][_EGO][task], tables[arm][_EPIC][task]
            ego_draws: dict[str, tuple[Floats, Floats, float]] = {}
            ego_out: dict[str, Any] = {}
            for scenario in _DEPENDENCE_SCENARIOS:
                pop = population(ego_cell["table_judge_by_rater"], ego_cell["unlabelled_judge_positive"], ego_cell["n_unlabelled"], scenario)
                theta, ses = simulate_arm(pop, ego_cell["n_gold"], ego_cell["n_unlabelled"], replicates, rng, unl_deff=ego_deff)
                ego_draws[scenario] = (theta, ses, pop["true_prevalence"])
                it, ise, itruth = iid[(arm, _EGO, task, scenario)]
                ego_out[scenario] = {
                    "coverage": coverage_at(theta, ses, pop["true_prevalence"], _Z),
                    "coverage_independent_frames": coverage_at(it, ise, itruth, _Z),
                }
            epic_out: list[dict[str, Any]] = []
            for point in grid:
                epic_deff = float(point["epic_deff_unl"])
                row: dict[str, Any] = {
                    "scenario": point["scenario"], "rho_epic": point["rho_epic"],
                    "unlabelled_deff": epic_deff, "gold_deff_not_simulated": point["epic_deff_gold"],
                    "epic_prevalence": {}, "margin": {},
                }
                for scenario in _DEPENDENCE_SCENARIOS:
                    pop = population(epic_cell["table_judge_by_rater"], epic_cell["unlabelled_judge_positive"], epic_cell["n_unlabelled"], scenario)
                    theta, ses = simulate_arm(pop, epic_cell["n_gold"], epic_cell["n_unlabelled"], replicates, rng, unl_deff=epic_deff)
                    it, ise, itruth = iid[(arm, _EPIC, task, scenario)]
                    row["epic_prevalence"][scenario] = {
                        "coverage": coverage_at(theta, ses, pop["true_prevalence"], _Z),
                        "coverage_independent_frames": coverage_at(it, ise, itruth, _Z),
                    }
                    lt, ls, ltruth = ego_draws[scenario]
                    ilt, ils, iltruth = iid[(arm, _EGO, task, scenario)]
                    row["margin"][scenario] = {
                        "coverage": coverage_at(lt - theta, np.sqrt(ls**2 + ses**2), ltruth - pop["true_prevalence"], _Z),
                        "coverage_independent_frames": coverage_at(ilt - it, np.sqrt(ils**2 + ise**2), iltruth - itruth, _Z),
                    }
                epic_out.append(row)
            arms[arm][task] = {
                "egocentric_10k_prevalence": {
                    "unlabelled_deff": ego_deff,
                    "gold_deff_not_simulated": block["egocentric_10k_prevalence"][task]["model1_ego_deff_gold"],
                    "scenarios": ego_out,
                },
                "epic_grid": epic_out,
                margin_key: "see epic_grid[].margin",
            }
    by_scenario: dict[str, Any] = {}
    for scenario in _DEPENDENCE_SCENARIOS:
        prev_cells = [
            c[scenario]
            for a in arms.values() for t in a.values()
            for c in [t["egocentric_10k_prevalence"]["scenarios"], *(row["epic_prevalence"] for row in t["epic_grid"])]
        ]
        margin_cells = [row["margin"][scenario] for a in arms.values() for t in a.values() for row in t["epic_grid"]]
        by_scenario[scenario] = {
            "n_prevalence_cells": len(prev_cells),
            "prevalence_min_coverage": min(c["coverage"] for c in prev_cells),
            "prevalence_max_coverage_drop": max(c["coverage_independent_frames"] - c["coverage"] for c in prev_cells),
            "n_margin_cells": len(margin_cells),
            "margin_min_coverage": min(c["coverage"] for c in margin_cells),
            "margin_max_coverage_drop": max(c["coverage_independent_frames"] - c["coverage"] for c in margin_cells),
        }
    return {
        "model": (
            "unlabelled judge-positive count beta-binomial with the committed design effect times the "
            "binomial variance; gold frames independent; coverage is of the printed interval, whose "
            "standard error assumes independent frames"
        ),
        "design_effects_from": "data/cluster_posthoc.json#evaluation_cluster_sensitivity",
        "scenarios": list(_DEPENDENCE_SCENARIOS),
        "not_covered": [
            "gold frames sharing a cluster (committed gold factors are in gold_deff_not_simulated)",
            "Ego4D: no design effect is committed for it",
            "dependence between an arm's gold frames and its unlabelled frames",
        ],
        "by_scenario": by_scenario,
        "arms": arms,
    }


def build(replicates: int = REPLICATES, seed: int = SEED) -> dict[str, Any]:
    tables = observed_tables()
    committed = _committed_margins()
    rng = np.random.default_rng(seed)
    # D118: separate streams, so the three D113 populations draw exactly what they drew before.
    rng_lower = np.random.default_rng(seed + _LOWER_BOUND_SEED_OFFSET)
    rng_dep = np.random.default_rng(seed + _DEPENDENCE_SEED_OFFSET)

    prevalence: dict[str, Any] = {}
    draws: dict[tuple[str, str, str, str], tuple[Floats, Floats, float]] = {}
    for arm in JUDGE_ARMS:
        prevalence[arm] = {}
        for corpus, per_task in tables[arm].items():
            prevalence[arm][corpus] = {}
            for task in TASKS:
                cell = per_task[task]
                est, se = _observed_estimate(cell)
                n = cell["n_gold"]
                t_crit = float(student_t.ppf(1 - (1 - LEVEL) / 2, n - 1))
                published = ma._PUBLISHED[_SAMPLE_OF[corpus]][task]
                scen: dict[str, Any] = {}
                for scenario in SCENARIOS:
                    pop = population(cell["table_judge_by_rater"], cell["unlabelled_judge_positive"], cell["n_unlabelled"], scenario)
                    stream = rng if scenario in D113_SCENARIOS else rng_lower
                    theta, ses = simulate_arm(pop, n, cell["n_unlabelled"], replicates, stream)
                    draws[(arm, corpus, task, scenario)] = (theta, ses, pop["true_prevalence"])
                    scen[scenario] = {"population": pop, **coverage_cell(theta, ses, pop["true_prevalence"], t_crit)}
                prevalence[arm][corpus][task] = {
                    **cell,
                    "published": published,
                    "observed": {
                        "value": est,
                        "se": se,
                        "normal_ci": {"lo": est - _Z * se, "hi": est + _Z * se},
                        "published_inside": bool(abs(published - est) <= _Z * se),
                    },
                    "student_t": {
                        "df": n - 1,
                        "critical_value": t_crit,
                        "ci": {"lo": est - t_crit * se, "hi": est + t_crit * se},
                        "published_inside": bool(abs(published - est) <= t_crit * se),
                    },
                    "scenarios": scen,
                    "min_coverage": min(s["coverage"] for s in scen.values()),
                    "min_coverage_scenario": min(scen, key=lambda k: scen[k]["coverage"]),
                    "min_coverage_student_t": min(s["coverage_student_t"] for s in scen.values()),
                    "max_miss_interval_above_truth": max(s["miss_interval_above_truth"] for s in scen.values()),
                    "max_miss_interval_below_truth": max(s["miss_interval_below_truth"] for s in scen.values()),
                    "d113_three_populations": _d113_view(scen),
                }

    margins: dict[str, Any] = {}
    for arm in JUDGE_ARMS:
        margins[arm] = {}
        for key, by_task in committed[arm].items():
            left, right = key.split("_minus_")
            margins[arm][key] = {}
            for task in TASKS:
                com = by_task[task]
                lcell, rcell = tables[arm][left][task], tables[arm][right][task]
                (lest, lse), (rest, rse) = _observed_estimate(lcell), _observed_estimate(rcell)
                point, se = (lest - rest) * 100, math.sqrt(lse**2 + rse**2) * 100
                # Refuse to describe an interval this script cannot reproduce.
                if abs(point - com["corrected_margin_pp"]) > _RECONCILE_TOL or abs(se - com["se_pp"]) > _RECONCILE_TOL:
                    raise SystemExit(
                        f"{arm} {key} {task}: recomputed margin {point!r} +/- {se!r} does not match "
                        f"data/margin_exploratory.json ({com['corrected_margin_pp']!r}, {com['se_pp']!r})"
                    )
                gl = _gold_term(*[float(v) for row in lcell["table_judge_by_rater"] for v in row])
                gr = _gold_term(*[float(v) for row in rcell["table_judge_by_rater"] for v in row])
                denom = gl**2 / (lcell["n_gold"] - 1) + gr**2 / (rcell["n_gold"] - 1)
                df = (gl + gr) ** 2 / denom if denom > 0 else float(min(lcell["n_gold"], rcell["n_gold"]) - 1)
                t_crit = float(student_t.ppf(1 - (1 - LEVEL) / 2, df))
                # every ordered pair of populations: the left corpus in one, the right in another
                pairs: dict[str, Any] = {}
                pair_draws: dict[str, tuple[Floats, Floats, float]] = {}
                for ls_name in SCENARIOS:
                    for rs_name in SCENARIOS:
                        lt, ls, ltruth = draws[(arm, left, task, ls_name)]
                        rt, rs, rtruth = draws[(arm, right, task, rs_name)]
                        name = f"{ls_name}|{rs_name}"
                        pair_draws[name] = (lt - rt, np.sqrt(ls**2 + rs**2), ltruth - rtruth)
                        pairs[name] = {
                            "true_margin_pp": (ltruth - rtruth) * 100,
                            **coverage_cell(*pair_draws[name], t_crit),
                        }
                scen = {s: pairs[f"{s}|{s}"] for s in SCENARIOS}
                mixed = {
                    name: {k: cell[k] for k in ("coverage", "calibrated_critical_value", "true_margin_pp")}
                    for name, cell in pairs.items()
                }
                published = com["published_margin_pp"]
                normal = _verdicts(point, _Z * se, published)
                tee = _verdicts(point, t_crit * se, published)
                cal_block, cal = _calibrated(point, se, published, [c["calibrated_critical_value"] for c in pairs.values()])
                old_block, old = _calibrated(point, se, published, [scen[s]["calibrated_critical_value"] for s in D113_SCENARIOS])
                if old_block["critical_value"] is not None:
                    # how the three-population multiplier does in the populations it was not tuned on
                    c_old = old_block["critical_value"]
                    old_block["coverage_in_lower_bound"] = coverage_at(*pair_draws["lower_bound|lower_bound"], c_old)
                    old_block["min_coverage_any_pair"] = min(coverage_at(*d, c_old) for d in pair_draws.values())
                worst_pair = min(mixed, key=lambda k: mixed[k]["coverage"])
                block: dict[str, Any] = {
                    "corrected_margin_pp": point,
                    "se_pp": se,
                    "published_margin_pp": published,
                    "distance_from_zero_in_se": abs(point) / se,
                    "normal": {"critical_value": _Z, **normal},
                    "student_t": {"df": df, "critical_value": t_crit, **tee},
                    "scenarios": scen,
                    "scenario_pairs": mixed,
                    "min_coverage": min(s["coverage"] for s in scen.values()),
                    "min_coverage_student_t": min(s["coverage_student_t"] for s in scen.values()),
                    "min_coverage_scenario": min(scen, key=lambda k: scen[k]["coverage"]),
                    "min_coverage_any_pair": mixed[worst_pair]["coverage"],
                    "min_coverage_pair": worst_pair,
                    "calibrated": cal_block,
                    "d113_three_populations": {
                        "min_coverage": min(scen[s]["coverage"] for s in D113_SCENARIOS),
                        "min_coverage_student_t": min(scen[s]["coverage_student_t"] for s in D113_SCENARIOS),
                        "calibrated": old_block,
                        "reading_changes_calibrated": _changed(old, normal),
                    },
                    "reading_changes": {"student_t": _changed(tee, normal), "calibrated": _changed(cal, normal)},
                }
                margins[arm][key][task] = block

    comparisons = list(committed[JUDGE_ARMS[0]])
    gold_only = _gold_only_exact(tables, comparisons)
    dependence = _dependence(tables, draws, replicates, rng_dep)

    prev_cells = [c for a in prevalence.values() for co in a.values() for c in co.values()]
    margin_cells = [c for a in margins.values() for k in a.values() for c in k.values()]
    all_cov = [s["coverage"] for c in prev_cells + margin_cells for s in c["scenarios"].values()]
    three_cov = [c["scenarios"][s]["coverage"] for c in prev_cells + margin_cells for s in D113_SCENARIOS]
    widen = [c["calibrated"]["widening_factor"] for c in margin_cells if c["calibrated"]["critical_value"] is not None]
    old_cal = [c["d113_three_populations"]["calibrated"] for c in margin_cells]
    old_widen = [c["widening_factor"] for c in old_cal if c["critical_value"] is not None]
    changed = [
        f"{arm}:{key}:{task}"
        for arm, a in margins.items() for key, k in a.items() for task, c in k.items()
        if c["reading_changes"]["calibrated"]
    ]
    headline = margins["vendor_full_arm"][f"{_EGO}_minus_{_EPIC}"]
    exact = [c for comp in gold_only["comparisons"].values() for c in comp.values()]
    summary = {
        "n_prevalence_cells": len(prev_cells),
        "n_margin_cells": len(margin_cells),
        "n_scenario_cells": len(all_cov),
        "n_scenario_cells_below_nominal_minus_one_point": sum(1 for v in all_cov if v < LEVEL - 0.01),
        "min_coverage_any": min(all_cov),
        "max_coverage_any": max(all_cov),
        "prevalence_min_coverage": min(c["min_coverage"] for c in prev_cells),
        "prevalence_max_coverage": max(s["coverage"] for c in prev_cells for s in c["scenarios"].values()),
        "prevalence_min_coverage_student_t": min(c["min_coverage_student_t"] for c in prev_cells),
        "prevalence_max_one_sided_miss_above_truth": max(c["max_miss_interval_above_truth"] for c in prev_cells),
        "prevalence_max_one_sided_miss_below_truth": max(c["max_miss_interval_below_truth"] for c in prev_cells),
        "n_prevalence_readings_changed_student_t": sum(
            1 for c in prev_cells if c["student_t"]["published_inside"] != c["observed"]["published_inside"]
        ),
        "n_prevalence_cells_worst_in_lower_bound": sum(1 for c in prev_cells if c["min_coverage_scenario"] == "lower_bound"),
        "margin_min_coverage": min(c["min_coverage"] for c in margin_cells),
        "margin_max_coverage": max(s["coverage"] for c in margin_cells for s in c["scenarios"].values()),
        "margin_min_coverage_any_pair": min(c["min_coverage_any_pair"] for c in margin_cells),
        "margin_min_coverage_student_t": min(c["min_coverage_student_t"] for c in margin_cells),
        "margin_max_widening_factor": max(widen) if widen else None,
        "n_margin_cells_without_finite_calibration": sum(1 for c in margin_cells if c["calibrated"]["critical_value"] is None),
        "n_margin_readings_changed_student_t": sum(1 for c in margin_cells if c["reading_changes"]["student_t"]),
        "n_margin_readings_changed_calibrated": len(changed),
        "margin_readings_changed_calibrated": changed,
        "headline_vendor_epic_manipulation_min_coverage": headline["manipulation"]["min_coverage"],
        "headline_vendor_epic_hand_count_min_coverage": headline["hand_count"]["min_coverage"],
        "gold_only_exact_n_tests": len(exact),
        "gold_only_exact_n_rejecting_equal_rates": sum(1 for c in exact if c["rejects_equal_rates"]),
        "dependence_min_coverage": min(
            min(b["prevalence_min_coverage"], b["margin_min_coverage"]) for b in dependence["by_scenario"].values()
        ),
        "dependence_max_coverage_drop": max(
            max(b["prevalence_max_coverage_drop"], b["margin_max_coverage_drop"]) for b in dependence["by_scenario"].values()
        ),
        # what D113 reported, over its three populations; unchanged by D118
        "d113_three_populations": {
            "n_scenario_cells": len(three_cov),
            "n_scenario_cells_below_nominal_minus_one_point": sum(1 for v in three_cov if v < LEVEL - 0.01),
            "prevalence_min_coverage": min(c["d113_three_populations"]["min_coverage"] for c in prev_cells),
            "prevalence_max_coverage": max(c["scenarios"][s]["coverage"] for c in prev_cells for s in D113_SCENARIOS),
            "prevalence_min_coverage_student_t": min(c["d113_three_populations"]["min_coverage_student_t"] for c in prev_cells),
            "prevalence_max_one_sided_miss_above_truth": max(c["d113_three_populations"]["max_miss_interval_above_truth"] for c in prev_cells),
            "prevalence_max_one_sided_miss_below_truth": max(c["d113_three_populations"]["max_miss_interval_below_truth"] for c in prev_cells),
            "margin_min_coverage": min(c["d113_three_populations"]["min_coverage"] for c in margin_cells),
            "margin_max_coverage": max(c["scenarios"][s]["coverage"] for c in margin_cells for s in D113_SCENARIOS),
            "margin_min_coverage_student_t": min(c["d113_three_populations"]["min_coverage_student_t"] for c in margin_cells),
            "margin_max_widening_factor": max(old_widen) if old_widen else None,
            "n_margin_readings_changed_calibrated": sum(
                1 for c in margin_cells if c["d113_three_populations"]["reading_changes_calibrated"]
            ),
            "calibrated_min_coverage_in_lower_bound": min(c["coverage_in_lower_bound"] for c in old_cal if c["critical_value"] is not None),
            "calibrated_min_coverage_any_pair": min(c["min_coverage_any_pair"] for c in old_cal if c["critical_value"] is not None),
        },
    }
    return {
        "decision": "D113, extended by D118",
        "status": "post_hoc",
        "question": "how often a nominal 95% PPI++ interval contains the truth at the gold sizes held",
        "level": LEVEL,
        "replicates": replicates,
        "seed": seed,
        "seeds": {
            "d113_scenarios": seed,
            "lower_bound": seed + _LOWER_BOUND_SEED_OFFSET,
            "dependence": seed + _DEPENDENCE_SEED_OFFSET,
        },
        "scenarios": {
            "plug_in": "observed gold cell rates; empty cells stay empty",
            "jeffreys": "each gold cell count plus one half",
            "upper_bound": "in each judge row the rarer rater answer at its one-sided 95% Clopper-Pearson upper bound",
            "lower_bound": "in each judge row the rarer rater answer at its one-sided 95% Clopper-Pearson lower bound (D118)",
        },
        "not_covered": [
            "clustering of gold frames; `dependence` overdisperses the unlabelled count only (see data/cluster_posthoc.json)",
            "rater error: the single rater is taken as the truth",
            "populations far from the observed tables, and populations between the four tried",
        ],
        "summary": summary,
        "prevalence": prevalence,
        "margins": margins,
        "gold_only_exact": gold_only,
        "dependence": dependence,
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
