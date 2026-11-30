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

What this does not do. Frames are drawn independently, so nothing here speaks to clustering
(`data/cluster_posthoc.json` does). The rater is taken as the truth, as everywhere else in the
project. The three scenarios are populations near the observed tables, not a guarantee over
all populations. The calibrated multiplier is post hoc and is reported as a sensitivity check;
no committed estimate or interval is replaced by it.

Reads `data/margin_exploratory.json`, the frozen labels and judge output through
`scripts/margin_analysis.py`; writes `data/ppi_coverage_posthoc.json`. No network call.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.stats import beta, norm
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
SCENARIOS = ("plug_in", "jeffreys", "upper_bound")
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
    else:
        raise ValueError(f"unknown scenario {scenario!r}")
    return {"p_judge_positive": p_f, "q_given_judge_no": q0, "q_given_judge_yes": q1,
            "true_prevalence": p_f * q1 + (1 - p_f) * q0}


def simulate_arm(
    pop: dict[str, float], n: int, big_n: int, replicates: int, rng: np.random.Generator
) -> tuple[Floats, Floats]:
    """`replicates` independent (estimate, se) pairs from one population."""
    p_f, q0, q1 = pop["p_judge_positive"], pop["q_given_judge_no"], pop["q_given_judge_yes"]
    cells = [(1 - p_f) * (1 - q0), (1 - p_f) * q0, p_f * (1 - q1), p_f * q1]
    counts = rng.multinomial(n, cells, size=replicates).astype(np.float64)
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


def build(replicates: int = REPLICATES, seed: int = SEED) -> dict[str, Any]:
    tables = observed_tables()
    committed = _committed_margins()
    rng = np.random.default_rng(seed)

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
                    theta, ses = simulate_arm(pop, n, cell["n_unlabelled"], replicates, rng)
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
                    "min_coverage_student_t": min(s["coverage_student_t"] for s in scen.values()),
                    "max_miss_interval_above_truth": max(s["miss_interval_above_truth"] for s in scen.values()),
                    "max_miss_interval_below_truth": max(s["miss_interval_below_truth"] for s in scen.values()),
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
                scen = {}
                for scenario in SCENARIOS:
                    lt, ls, ltruth = draws[(arm, left, task, scenario)]
                    rt, rs, rtruth = draws[(arm, right, task, scenario)]
                    scen[scenario] = {
                        "true_margin_pp": (ltruth - rtruth) * 100,
                        **coverage_cell(lt - rt, np.sqrt(ls**2 + rs**2), ltruth - rtruth, t_crit),
                    }
                crits = [s["calibrated_critical_value"] for s in scen.values()]
                published = com["published_margin_pp"]
                normal = _verdicts(point, _Z * se, published)
                tee = _verdicts(point, t_crit * se, published)
                block: dict[str, Any] = {
                    "corrected_margin_pp": point,
                    "se_pp": se,
                    "published_margin_pp": published,
                    "normal": {"critical_value": _Z, **normal},
                    "student_t": {"df": df, "critical_value": t_crit, **tee},
                    "scenarios": scen,
                    "min_coverage": min(s["coverage"] for s in scen.values()),
                    "min_coverage_student_t": min(s["coverage_student_t"] for s in scen.values()),
                    "min_coverage_scenario": min(scen, key=lambda k: scen[k]["coverage"]),
                }
                if any(c is None for c in crits):
                    block["calibrated"] = {"critical_value": None, "why": "more than 5% of replicates in a scenario have a zero standard error and a wrong estimate"}
                    cal = None
                else:
                    c = max(max(crits), _Z)  # never narrower than the interval the paper prints
                    cal = _verdicts(point, c * se, published)
                    block["calibrated"] = {"critical_value": c, "widening_factor": c / _Z, **cal}
                block["reading_changes"] = {
                    "student_t": tee["published_inside"] != normal["published_inside"] or tee["excludes_zero"] != normal["excludes_zero"],
                    "calibrated": None if cal is None else (cal["published_inside"] != normal["published_inside"] or cal["excludes_zero"] != normal["excludes_zero"]),
                }
                margins[arm][key][task] = block

    prev_cells = [c for a in prevalence.values() for co in a.values() for c in co.values()]
    margin_cells = [c for a in margins.values() for k in a.values() for c in k.values()]
    all_cov = [s["coverage"] for c in prev_cells + margin_cells for s in c["scenarios"].values()]
    widen = [c["calibrated"]["widening_factor"] for c in margin_cells if c["calibrated"]["critical_value"] is not None]
    headline = margins["vendor_full_arm"]["egocentric-10k_minus_epic-kitchens-100"]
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
        "margin_min_coverage": min(c["min_coverage"] for c in margin_cells),
        "margin_max_coverage": max(s["coverage"] for c in margin_cells for s in c["scenarios"].values()),
        "margin_min_coverage_student_t": min(c["min_coverage_student_t"] for c in margin_cells),
        "margin_max_widening_factor": max(widen) if widen else None,
        "n_margin_cells_without_finite_calibration": sum(1 for c in margin_cells if c["calibrated"]["critical_value"] is None),
        "n_margin_readings_changed_student_t": sum(1 for c in margin_cells if c["reading_changes"]["student_t"]),
        "n_margin_readings_changed_calibrated": sum(1 for c in margin_cells if c["reading_changes"]["calibrated"]),
        "headline_vendor_epic_manipulation_min_coverage": headline["manipulation"]["min_coverage"],
        "headline_vendor_epic_hand_count_min_coverage": headline["hand_count"]["min_coverage"],
    }
    return {
        "decision": "D113",
        "status": "post_hoc",
        "question": "how often a nominal 95% PPI++ interval contains the truth at the gold sizes held",
        "level": LEVEL,
        "replicates": replicates,
        "seed": seed,
        "scenarios": {
            "plug_in": "observed gold cell rates; empty cells stay empty",
            "jeffreys": "each gold cell count plus one half",
            "upper_bound": "in each judge row the rarer rater answer at its one-sided 95% Clopper-Pearson upper bound",
        },
        "not_covered": [
            "clustering: frames are drawn independently (see data/cluster_posthoc.json)",
            "rater error: the single rater is taken as the truth",
            "populations far from the observed tables",
        ],
        "summary": summary,
        "prevalence": prevalence,
        "margins": margins,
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
