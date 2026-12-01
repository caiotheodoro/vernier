"""Three attacks on D133's profile, each left open in D133's own text. (D140, post hoc)

D133 (`scripts/ppi_coverage_profile_posthoc.py`, `data/ppi_coverage_profile_posthoc.json`) walked
the printed PPI++ interval's coverage along one path of populations and wrote, under "what it does
not show", four things no committed figure backed:

1. "The path moves both judge rows together and is one line through a two-parameter family, so
   its minimum is not the family's", and the path "had not bottomed out" in some cells.
   `two_row_surface` here is that family on a grid: the rarer rater answer in the judge-said-no
   row and in the judge-said-yes row each at its own one-sided Clopper-Pearson bound, every
   pairing, plus the limit the path stopped short of (a row with no judge error at all). Each
   cell reports its minimum over the surface beside D133's minimum along the path, and where on
   the surface it lies.
2. "The rater is still the truth." `rater_error` asks what the printed interval covers when it is
   not. The interval is built from the judge-by-rater table, so its distribution does not change;
   its target does. With a rater who calls a true positive negative at rate `fn` and a true
   negative positive at rate `fp`, the true prevalence is `(r - fp) / (1 - fp - fn)` for a
   rater-positive rate `r`, whatever the judge does. The block reports coverage of that true
   prevalence (and of the true margin) for three error shapes over a grid of rates, and marks two
   rates read from the committed blind re-label: the flip rate that would produce the observed
   share of discordant pairs, and the same at the one-sided 95% bound on that share. It also gives,
   for the judge-free exact test, the corpus-specific rater error that would by itself account for
   the whole observed gap.
3. The exact test under dependence "rounds, so its p-values are not monotone in `d`, and a common
   `d` for both corpora is a simplification". `exact_overdispersed` removes both: the gold
   rater-positive counts are beta-binomial with design effect `d` under a common true rate, the
   whole outcome space is enumerated, and the reported p-value is the larger of Fisher's and the
   largest probability, over the common rate, that Fisher's p is at most the observed one. No
   rounding, no Monte Carlo. It is computed with a common `d`, and with `d` on the right-hand
   corpus alone (Ego4D or EPIC-KITCHENS-100) while Egocentric-10K stays independent.

Nothing here replaces a committed figure. `data/ppi_coverage_posthoc.json` and
`data/ppi_coverage_profile_posthoc.json` are read, not written; the script refuses to write when
its own draws disagree with D133's committed coverage on the path beyond Monte Carlo error, when
its Fisher p-values differ from D119's, or when its count of re-label pairs differs from
`data/wave4_analysis.json`.

What it does not do. The surface is a grid, not the family: a minimum between grid points is not
seen, and margins put both corpora at the same grid point. The rater-error block is arithmetic on
assumed error rates; the re-label was made hours after the first pass by the same person
(D076), so its discordance is a floor on rater error, not a measurement of it, and an error the
rater makes the same way twice is invisible to it. The beta-binomial matches a variance; it is
not a redraw of real clusters, and no design effect is committed for Ego4D. No corrected interval
is offered and no registered verdict, printed interval or earlier post-hoc figure is changed.
No network call.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.stats import betabinom, binom, hypergeom

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

import margin_analysis as ma  # noqa: E402
import ppi_coverage_posthoc as base  # noqa: E402
import ppi_coverage_profile_posthoc as prof  # noqa: E402
from cluster_posthoc import canonicalise  # noqa: E402

from vernier.agreement.core import _LABEL_FIELD  # noqa: E402
from vernier.labels.store import HumanLabelStore  # noqa: E402

_OUT_PATH = _ROOT / "data" / "ppi_coverage_surface_posthoc.json"
_D119_PATH = _ROOT / "data" / "ppi_coverage_posthoc.json"
_D133_PATH = _ROOT / "data" / "ppi_coverage_profile_posthoc.json"
_WAVE4_PATH = _ROOT / "data" / "wave4_analysis.json"

SEED = base.SEED
# base uses offsets 0 to 2, the profile 3 and 4
_SURFACE_SEED_OFFSET = 5
_RATER_SEED_OFFSET = 6
# 121 populations per cell: a quarter of the base replicate count keeps the build near the
# profile's cost; the Monte Carlo standard error is in every figure that is compared
SURFACE_REPLICATES = 50_000
RATER_REPLICATES = base.REPLICATES
D119_LEVEL = base.LEVEL
ALPHA = prof.ALPHA
_AGREE_MC_SE = 6.0

# One judge row's population: the rarer rater answer at its one-sided Clopper-Pearson bound.
# ("lower", 1.0) is the limit of the lower bound: that answer never occurs.
ROW_POINTS: tuple[tuple[str, float], ...] = (
    ("lower", 1.0), ("lower", 0.9999), ("lower", 0.99), ("lower", 0.95), ("lower", 0.8), ("lower", 0.5),
    ("upper", 0.5), ("upper", 0.8), ("upper", 0.95), ("upper", 0.99), ("upper", 0.9999),
)

RATER_SCENARIOS = ("plug_in", "lower_bound")
MARGIN_SCENARIOS = ("plug_in",)
ERROR_SHAPES = ("symmetric", "misses_only", "false_alarms_only")
ERROR_RATES = (0.01, 0.02, 0.05, 0.10)
MARGIN_WHERE = ("both", "left_only", "right_only")

DEFF_GRID = prof.DEFF_GRID
NULL_RATE_GRID = tuple(round(0.01 * i, 2) for i in range(1, 100))
DEFF_VARIANTS = ("common", "right_only")

Floats = NDArray[np.float64]


# ── 1. the two-row surface ───────────────────────────────────────────────────────────────────


def population_two_rows(
    table: list[list[int]], unl_pos: int, big_n: int, judge_no: tuple[str, float], judge_yes: tuple[str, float]
) -> dict[str, float]:
    """`prof.population_at` with each judge row at its own side and confidence level."""
    p_no = prof.population_at(table, unl_pos, big_n, *judge_no)
    p_yes = prof.population_at(table, unl_pos, big_n, *judge_yes)
    p_f, q0, q1 = p_no["p_judge_positive"], p_no["q_given_judge_no"], p_yes["q_given_judge_yes"]
    return {"p_judge_positive": p_f, "q_given_judge_no": q0, "q_given_judge_yes": q1,
            "true_prevalence": p_f * q1 + (1 - p_f) * q0}


def _point(p: tuple[str, float]) -> dict[str, Any]:
    return {"side": p[0], "confidence_level": p[1]}


def _in_band(p: tuple[str, float]) -> bool:
    return p[1] <= D119_LEVEL


def _surface_summary(cov: Floats, d133: dict[str, Any], replicates: int) -> dict[str, Any]:
    """Minimum over the grid, beside D133's minimum along the path, with where it lies."""
    k = len(ROW_POINTS)

    def mc_se(c: float) -> float:
        return math.sqrt(max(c * (1 - c), 0.0) / replicates)

    def at(i: int, j: int) -> dict[str, Any]:
        return {"judge_no_row": _point(ROW_POINTS[i]), "judge_yes_row": _point(ROW_POINTS[j])}

    def order(c: tuple[float, int, int]) -> tuple[float, bool, int, int]:
        # among equal coverages (a row with one population on its lower side) prefer the path
        return (c[0], c[1] != c[2], c[1], c[2])

    cells = [(float(cov[i, j]), i, j) for i in range(k) for j in range(k)]
    worst = min(cells, key=order)
    band = [c for c in cells if _in_band(ROW_POINTS[c[1]]) and _in_band(ROW_POINTS[c[2]])]
    worst_band = min(band, key=order)
    diagonal = [c for c in cells if c[1] == c[2]]
    worst_diag = min(diagonal)
    zero = float(cov[0, 0])
    path_min, path_min_band = d133["profile_min_coverage"], d133["profile_min_not_rejected_at_alpha"]
    return {
        "d133_path_min_coverage": path_min,
        "d133_path_min_not_rejected_at_alpha": path_min_band,
        "surface_min_coverage": worst[0],
        "surface_min_coverage_mc_se": mc_se(worst[0]),
        "surface_min_at": at(worst[1], worst[2]),
        "surface_min_rows_differ": bool(worst[1] != worst[2]),
        # the last finite level tried on either side; the first row point is a limit, not an edge
        "surface_min_on_grid_edge": bool(any(ROW_POINTS[i] in (ROW_POINTS[1], ROW_POINTS[-1]) for i in worst[1:])),
        "below_d133_path_min_by": path_min - worst[0],
        "below_d133_path_min_by_in_mc_se": (path_min - worst[0]) / max(mc_se(worst[0]), 1e-12),
        "surface_min_both_rows_not_rejected": worst_band[0],
        "surface_min_both_rows_not_rejected_mc_se": mc_se(worst_band[0]),
        "surface_min_both_rows_not_rejected_at": at(worst_band[1], worst_band[2]),
        "below_d133_path_min_not_rejected_by": path_min_band - worst_band[0],
        "below_d133_path_min_not_rejected_by_in_mc_se": (path_min_band - worst_band[0]) / max(mc_se(worst_band[0]), 1e-12),
        "own_diagonal_min_coverage": worst_diag[0],
        "own_diagonal_min_at": _point(ROW_POINTS[worst_diag[1]]),
        "coverage_at_no_judge_error_limit": zero,
        "coverage_at_no_judge_error_limit_mc_se": mc_se(zero),
    }


def _check_against_d133(label: str, cov: Floats, path: list[dict[str, Any]], replicates: int) -> None:
    """Refuse to write if the diagonal disagrees with D133's committed path at shared levels."""
    committed = {(r["side"], r["confidence_level"]): r for r in path}
    for i, p in enumerate(ROW_POINTS):
        if p not in committed:
            continue
        c = float(cov[i, i])
        tol = _AGREE_MC_SE * math.hypot(math.sqrt(max(c * (1 - c), 0.0) / replicates), committed[p]["coverage_mc_se"]) + 1e-12
        if abs(c - committed[p]["coverage"]) > tol:
            raise SystemExit(
                f"{label} {p}: coverage {c!r} does not match data/ppi_coverage_profile_posthoc.json "
                f"({committed[p]['coverage']!r}) within Monte Carlo error"
            )


def _matrix(values: Floats) -> list[list[float]]:
    return [[float(v) for v in row] for row in values]


def _two_row_surface(tables: dict[str, Any], d133: dict[str, Any], replicates: int, rng: np.random.Generator) -> dict[str, Any]:
    k = len(ROW_POINTS)
    draws: dict[tuple[str, str, str, int, int], tuple[Floats, Floats, float]] = {}
    prevalence: dict[str, Any] = {}
    for arm in base.JUDGE_ARMS:
        prevalence[arm] = {}
        for corpus, per_task in tables[arm].items():
            prevalence[arm][corpus] = {}
            for task in base.TASKS:
                cell = per_task[task]
                committed = d133["error_rate_profile"]["prevalence"][arm][corpus][task]
                cov = np.zeros((k, k))
                truth = np.zeros((k, k))
                # a row with no observed error has one population on the whole lower side: draw it once
                drawn: dict[tuple[float, float], tuple[Floats, Floats]] = {}
                for i, p_no in enumerate(ROW_POINTS):
                    for j, p_yes in enumerate(ROW_POINTS):
                        pop = population_two_rows(cell["table_judge_by_rater"], cell["unlabelled_judge_positive"], cell["n_unlabelled"], p_no, p_yes)
                        rates = (pop["q_given_judge_no"], pop["q_given_judge_yes"])
                        if rates not in drawn:
                            drawn[rates] = base.simulate_arm(pop, cell["n_gold"], cell["n_unlabelled"], replicates, rng)
                        theta, ses = drawn[rates]
                        draws[(arm, corpus, task, i, j)] = (theta, ses, pop["true_prevalence"])
                        cov[i, j] = base.coverage_at(theta, ses, pop["true_prevalence"], base._Z)
                        truth[i, j] = pop["true_prevalence"]
                _check_against_d133(f"{arm} {corpus} {task}", cov, committed["path"], replicates)
                prevalence[arm][corpus][task] = {
                    "table_judge_by_rater": cell["table_judge_by_rater"],
                    **_surface_summary(cov, committed, replicates),
                    "true_prevalence": _matrix(truth),
                    "coverage": _matrix(cov),
                }
    margins: dict[str, Any] = {}
    for arm in base.JUDGE_ARMS:
        margins[arm] = {}
        for key, by_task in d133["error_rate_profile"]["margins"][arm].items():
            left, right = key.split("_minus_")
            margins[arm][key] = {}
            for task in base.TASKS:
                cov = np.zeros((k, k))
                for i in range(k):
                    for j in range(k):
                        lt, ls, ltruth = draws[(arm, left, task, i, j)]
                        rt, rs, rtruth = draws[(arm, right, task, i, j)]
                        cov[i, j] = base.coverage_at(lt - rt, np.sqrt(ls**2 + rs**2), ltruth - rtruth, base._Z)
                _check_against_d133(f"{arm} {key} {task}", cov, by_task[task]["path"], replicates)
                margins[arm][key][task] = {**_surface_summary(cov, by_task[task], replicates), "coverage": _matrix(cov)}
    return {
        "what": (
            "coverage of the printed interval over a grid of populations: the rarer rater answer in the "
            "judge-said-no row and in the judge-said-yes row each at its own one-sided Clopper-Pearson bound; "
            "coverage[i][j] has the judge-said-no row at row_points[i] and the judge-said-yes row at row_points[j]; "
            "both corpora of a margin at the same grid point"
        ),
        "row_points": [_point(p) for p in ROW_POINTS],
        "replicates": replicates,
        "d119_level": D119_LEVEL,
        "reading": (
            "D133's path is the diagonal without its first point; a confidence level of 1 on the lower side is a "
            "row in which the judge never errs; 'both rows not rejected' means each row's confidence level is at "
            "most d119_level, each row tested on its own; a row with no observed error has the same population at "
            "every lower-side level"
        ),
        "prevalence": prevalence,
        "margins": margins,
    }


# ── 2. the rater is not the truth ────────────────────────────────────────────────────────────


def true_rate(rater_positive_rate: float, fp: float, fn: float) -> float | None:
    """The true positive rate behind a rater-positive rate, for a rater with false-positive rate
    `fp` and false-negative rate `fn`; `None` when no true rate in [0, 1] produces it."""
    denom = 1.0 - fp - fn
    if denom <= 0:
        return None
    pi = (rater_positive_rate - fp) / denom
    return pi if 0.0 <= pi <= 1.0 else None


def error_rates(shape: str, rate: float) -> tuple[float, float]:
    """(false-positive rate, false-negative rate) of the rater for one shape."""
    if shape == "symmetric":
        return rate, rate
    if shape == "misses_only":
        return 0.0, rate
    if shape == "false_alarms_only":
        return rate, 0.0
    raise ValueError(f"unknown shape {shape!r}")


def flip_rate_from_discordance(share: float) -> float:
    """The per-pass flip rate `e` at which two independent passes disagree on `share` of frames:
    `2e(1 - e) = share`. Shares of one half or more have no such rate and return one half."""
    return 0.5 if share >= 0.5 else (1.0 - math.sqrt(1.0 - 2.0 * share)) / 2.0


def retest_anchor() -> dict[str, Any]:
    """Discordant primary/re-label pairs per task, on the binary outcome the estimator uses."""
    store = HumanLabelStore(_ROOT / ma._LABEL_STORE_ROOT / ma._RATER)
    primary = store.read_pass("primary")
    retest = {lab.frame_id: lab for lab in store.read_pass("retest")}
    committed = json.loads(_WAVE4_PATH.read_text())["intra_rater"]
    out: dict[str, Any] = {}
    for task in base.TASKS:
        value = _LABEL_FIELD[task]
        # the pairing rule of scripts/wave4_analysis.py (D085, D098): a re-label written before
        # its primary is not a re-read
        pairs = [
            (int(bool(value(lab))), int(bool(value(retest[lab.frame_id]))))
            for lab in primary
            if lab.frame_id in retest and retest[lab.frame_id].labelled_at >= lab.labelled_at
        ]
        n = len(pairs)
        if n != committed[task]["n_pairs"]:
            raise SystemExit(f"{task}: {n} re-label pairs here, {committed[task]['n_pairs']} in data/wave4_analysis.json")
        k = sum(1 for a, b in pairs if a != b)
        upper = base._cp_upper(k, n)
        out[task] = {
            "n_pairs": n,
            "n_discordant_binary": k,
            "n_primary_positive_relabel_negative": sum(1 for a, b in pairs if a == 1 and b == 0),
            "n_primary_negative_relabel_positive": sum(1 for a, b in pairs if a == 0 and b == 1),
            "discordant_share": k / n,
            "discordant_share_upper_bound_one_sided": upper,
            "flip_rate_plug_in": flip_rate_from_discordance(k / n),
            "flip_rate_at_upper_bound": flip_rate_from_discordance(upper),
        }
    return out


def _shifted_row(theta: Floats, se: Floats, rater_truth: float, truth: float | None, sides: bool = True) -> dict[str, Any]:
    """Coverage of `truth` by the interval built around the rater's answer. `truth` is `None`
    when no true rate in [0, 1] gives the rater-positive rate under the assumed error."""
    if truth is None:
        return {"true_value": None}
    row = prof._coverage_row(theta, se, truth)
    out = {
        "true_value": truth,
        "target_shift_pp": (rater_truth - truth) * 100,
        "coverage_of_true_value": row["coverage"],
        "coverage_mc_se": row["coverage_mc_se"],
    }
    if sides:
        out["target_shift_in_median_se"] = (rater_truth - truth) / float(np.median(se))
        out["miss_interval_above_truth"] = row["miss_interval_above_truth"]
        out["miss_interval_below_truth"] = row["miss_interval_below_truth"]
    return out


def _rates_for(task: str, anchor: dict[str, Any]) -> list[tuple[str, float]]:
    rates: list[tuple[str, float]] = [(f"{r:g}", r) for r in ERROR_RATES]
    rates.append(("relabel_plug_in", anchor[task]["flip_rate_plug_in"]))
    rates.append(("relabel_upper_bound", anchor[task]["flip_rate_at_upper_bound"]))
    return rates


def gap_explained_by_differential_error(left_rate: float, right_rate: float) -> dict[str, float]:
    """Corpus-specific rater error that alone turns equal true rates into the observed gap.

    With `hi` the larger rater-positive rate and `lo` the smaller: misses on the lower corpus only
    at rate `1 - lo / hi`, or false alarms on the higher corpus only at rate `(hi - lo) / (1 - lo)`.
    """
    hi, lo = max(left_rate, right_rate), min(left_rate, right_rate)
    return {
        "miss_rate_on_lower_corpus_only": 1.0 - lo / hi if hi > 0 else 0.0,
        "false_alarm_rate_on_higher_corpus_only": (hi - lo) / (1.0 - lo) if lo < 1 else 0.0,
    }


def _rater_error(tables: dict[str, Any], d119: dict[str, Any], replicates: int, rng: np.random.Generator) -> dict[str, Any]:
    anchor = retest_anchor()
    draws: dict[tuple[str, str, str, str], tuple[Floats, Floats, float]] = {}
    prevalence: dict[str, Any] = {}
    flat_prev: list[dict[str, Any]] = []
    for arm in base.JUDGE_ARMS:
        prevalence[arm] = {}
        for corpus, per_task in tables[arm].items():
            prevalence[arm][corpus] = {}
            for task in base.TASKS:
                cell = per_task[task]
                prevalence[arm][corpus][task] = {}
                for scenario in RATER_SCENARIOS:
                    pop = base.population(cell["table_judge_by_rater"], cell["unlabelled_judge_positive"], cell["n_unlabelled"], scenario)
                    theta, ses = base.simulate_arm(pop, cell["n_gold"], cell["n_unlabelled"], replicates, rng)
                    r = pop["true_prevalence"]
                    draws[(arm, corpus, task, scenario)] = (theta, ses, r)
                    rows: list[dict[str, Any]] = []
                    for shape in ERROR_SHAPES:
                        for name, rate in _rates_for(task, anchor):
                            fp, fn = error_rates(shape, rate)
                            row = {"shape": shape, "rate_name": name, "rate": rate, **_shifted_row(theta, ses, r, true_rate(r, fp, fn))}
                            rows.append(row)
                            flat_prev.append({"scenario": scenario, **row})
                    prevalence[arm][corpus][task][scenario] = {
                        "rater_positive_rate": r,
                        "coverage_of_rater_positive_rate": base.coverage_at(theta, ses, r, base._Z),
                        "rows": rows,
                    }
    margins: dict[str, Any] = {}
    flat_marg: list[dict[str, Any]] = []
    for arm in base.JUDGE_ARMS:
        margins[arm] = {}
        for key in d119["margins"][arm]:
            left, right = key.split("_minus_")
            margins[arm][key] = {}
            for task in base.TASKS:
                margins[arm][key][task] = {}
                for scenario in MARGIN_SCENARIOS:
                    lt, ls, lr = draws[(arm, left, task, scenario)]
                    rt, rs, rr = draws[(arm, right, task, scenario)]
                    diff, se = lt - rt, np.sqrt(ls**2 + rs**2)
                    rows = []
                    for shape in ERROR_SHAPES:
                        for name, rate in _rates_for(task, anchor):
                            fp, fn = error_rates(shape, rate)
                            for where in MARGIN_WHERE:
                                l_true = true_rate(lr, fp, fn) if where != "right_only" else lr
                                r_true = true_rate(rr, fp, fn) if where != "left_only" else rr
                                truth = None if l_true is None or r_true is None else l_true - r_true
                                row = {"shape": shape, "rate_name": name, "rate": rate, "error_in": where,
                                       **_shifted_row(diff, se, lr - rr, truth, sides=False)}
                                rows.append(row)
                                flat_marg.append({"scenario": scenario, **row})
                    margins[arm][key][task][scenario] = {
                        "rater_positive_margin_pp": (lr - rr) * 100,
                        "coverage_of_rater_positive_margin": base.coverage_at(diff, se, lr - rr, base._Z),
                        "rows": rows,
                    }
    exact: dict[str, Any] = {}
    for comparison, by_task in d119["gold_only_exact"]["comparisons"].items():
        exact[comparison] = {}
        for task in base.TASKS:
            c = by_task[task]
            lrate = c["left"]["rater_positive"] / c["left"]["n_gold"]
            rrate = c["right"]["rater_positive"] / c["right"]["n_gold"]
            need = gap_explained_by_differential_error(lrate, rrate)
            smallest = min(need.values())
            upper = anchor[task]["flip_rate_at_upper_bound"]
            exact[comparison][task] = {
                "left_rater_positive_rate": lrate,
                "right_rater_positive_rate": rrate,
                **need,
                "smallest_one_corpus_error_rate_explaining_gap": smallest,
                "relabel_flip_rate_at_upper_bound": upper,
                "ratio_to_relabel_flip_rate_at_upper_bound": smallest / upper if upper > 0 else None,
            }

    def worst(rows: list[dict[str, Any]], **match: Any) -> float | None:
        sel = [r["coverage_of_true_value"] for r in rows if r["true_value"] is not None and all(r[k] == v for k, v in match.items())]
        return min(sel) if sel else None

    by_rate: dict[str, Any] = {}
    for name in [n for n, _ in _rates_for(base.TASKS[0], anchor)]:
        by_rate[name] = {
            "prevalence_min_coverage_of_truth_plug_in": worst(flat_prev, rate_name=name, scenario="plug_in"),
            "prevalence_min_coverage_of_truth_lower_bound": worst(flat_prev, rate_name=name, scenario="lower_bound"),
            "margin_min_coverage_of_truth_plug_in_error_in_both": worst(flat_marg, rate_name=name, scenario="plug_in", error_in="both"),
            "margin_min_coverage_of_truth_plug_in_error_in_one": min(
                v for v in (worst(flat_marg, rate_name=name, scenario="plug_in", error_in=w) for w in ("left_only", "right_only"))
                if v is not None
            ),
        }
    return {
        "what": (
            "coverage, by the printed interval, of the true prevalence (or true margin) when the rater's label is "
            "the truth seen through a false-positive rate fp and a false-negative rate fn; the interval's "
            "distribution is the one D113 and D119 simulated, only its target moves"
        ),
        "shapes": {
            "symmetric": "fp = fn = rate",
            "misses_only": "fn = rate, fp = 0: the rater misses what is there",
            "false_alarms_only": "fp = rate, fn = 0: the rater reports what is not there",
        },
        "rates": list(ERROR_RATES),
        "scenarios": {"prevalence": list(RATER_SCENARIOS), "margins": list(MARGIN_SCENARIOS)},
        "replicates": replicates,
        "relabel_anchor": {
            "source": "data/labels/caio/primary.json and retest.json, binarised as the estimator binarises them",
            "model": "two passes that each flip the true answer independently at rate e disagree on 2e(1 - e) of frames",
            "level_of_upper_bound": D119_LEVEL,
            "caveat": (
                "the passes are hours apart and by one person (D076): errors made the same way twice do not show, "
                "so these are floors on the rater's error rate, not estimates of it"
            ),
            "tasks": anchor,
        },
        "by_rate": by_rate,
        "prevalence": prevalence,
        "margins": margins,
        "gold_only_exact": {
            "reading": (
                "rater error at the same rates in both corpora leaves the test's null hypothesis true when the "
                "true rates are equal, so it cannot produce a rejection; only error that differs between corpora "
                "can. Each row gives the smallest error confined to one corpus that turns equal true rates into "
                "the observed rater-positive rates, beside the re-label's upper-bound flip rate"
            ),
            "comparisons": exact,
        },
    }


# ── 3. the exact test with overdispersed counts, no rounding ─────────────────────────────────


def fisher_table(n1: int, n2: int) -> Floats:
    """Fisher's two-sided exact p for every outcome `(x1, x2)` of two samples of sizes `n1`, `n2`."""
    out = np.ones((n1 + 1, n2 + 1))
    for s in range(n1 + n2 + 1):
        lo, hi = max(0, s - n2), min(n1, s)
        x1 = np.arange(lo, hi + 1)
        pmf = hypergeom.pmf(x1, n1 + n2, s, n1)
        # the usual two-sided rule: every table no more likely than the one observed
        p = np.array([pmf[pmf <= v * (1 + 1e-7)].sum() for v in pmf])
        out[x1, s - x1] = np.minimum(p, 1.0)
    return out


def count_pmf(n: int, rate: float, deff: float) -> Floats:
    """pmf of a positive count on `n` frames with mean `n * rate` and `deff` times the binomial
    variance: binomial at 1, beta-binomial above."""
    x = np.arange(n + 1)
    if deff <= 1.0:
        return np.asarray(binom.pmf(x, n, rate), dtype=np.float64)
    rho = (deff - 1.0) / (n - 1)  # deff = 1 + (n - 1) * rho
    k = 1.0 / rho - 1.0
    return np.asarray(betabinom.pmf(x, n, rate * k, (1 - rate) * k), dtype=np.float64)


def overdispersed_p(
    table: Floats, observed_p: float, n1: int, n2: int, d1: float, d2: float, rates: tuple[float, ...] = NULL_RATE_GRID
) -> tuple[float, float]:
    """(largest over the common rate, the rate attaining it) of the probability that Fisher's p
    is at most `observed_p`, the two counts independent with design effects `d1` and `d2`."""
    extreme = table <= observed_p * (1 + 1e-7)
    best, best_rate = -1.0, rates[0]
    for rate in rates:
        prob = float(count_pmf(n1, rate, d1) @ extreme @ count_pmf(n2, rate, d2))
        if prob > best:
            best, best_rate = prob, rate
    return best, best_rate


def _exact_overdispersed(d119: dict[str, Any], d133: dict[str, Any]) -> dict[str, Any]:
    comparisons = d119["gold_only_exact"]["comparisons"]
    keys = [(c, t) for c in comparisons for t in base.TASKS]
    tests = []
    for c, t in keys:
        cell = comparisons[c][t]
        n1, n2 = cell["left"]["n_gold"], cell["right"]["n_gold"]
        x1, x2 = cell["left"]["rater_positive"], cell["right"]["rater_positive"]
        table = fisher_table(n1, n2)
        observed = float(table[x1, x2])
        if abs(observed - cell["fisher_exact_p_two_sided"]) > 1e-8:
            raise SystemExit(f"{c}:{t}: Fisher p {observed!r} does not reproduce data/ppi_coverage_posthoc.json")
        tests.append((table, observed, n1, n2, (x1 + x2) / (n1 + n2)))
    variants: dict[str, Any] = {}
    for variant in DEFF_VARIANTS:
        grid: list[dict[str, Any]] = []
        for d in DEFF_GRID:
            d1 = d if variant == "common" else 1.0
            raw: list[float] = []
            rows: dict[str, dict[str, Any]] = {}
            for (c, t), (table, observed, n1, n2, pooled) in zip(keys, tests, strict=True):
                sup, at_rate = overdispersed_p(table, observed, n1, n2, d1, d)
                at_pooled, _ = overdispersed_p(table, observed, n1, n2, d1, d, (pooled,))
                size, _ = overdispersed_p(table, ALPHA, n1, n2, d1, d)
                p = max(observed, sup)
                raw.append(p)
                rows[f"{c}:{t}"] = {
                    "fisher_exact_p_two_sided": observed,
                    "tail_probability_at_pooled_rate": at_pooled,
                    "tail_probability_largest_over_common_rate": sup,
                    "common_rate_attaining_it": at_rate,
                    "p_value": p,
                    "size_of_unadjusted_fisher_test_at_alpha": size,
                }
            for name, adj in zip(rows, base.holm(raw), strict=True):
                rows[name]["holm_adjusted_p"] = adj
            grid.append({"design_effect": d, "tests": rows})
        at_one = grid[0]["tests"]
        for (c, t), name in zip(keys, at_one, strict=True):
            if abs(at_one[name]["holm_adjusted_p"] - comparisons[c][t]["holm_adjusted_p"]) > 1e-8:
                raise SystemExit(f"{variant} {name}: the test at design effect 1 does not reproduce data/ppi_coverage_posthoc.json")
        rejecting = sorted(name for name, test in at_one.items() if test["holm_adjusted_p"] < ALPHA)
        first_loss: dict[str, float | None] = {}
        for name in rejecting:
            lost = [row["design_effect"] for row in grid if not row["tests"][name]["holm_adjusted_p"] < ALPHA]
            first_loss[name] = lost[0] if lost else None
        finite = [v for v in first_loss.values() if v is not None]
        variants[variant] = {
            "design_effect_on": "both corpora" if variant == "common" else "the right-hand corpus only; the left-hand corpus (Egocentric-10K) independent",
            "rejecting_at_independence": rejecting,
            "first_design_effect_losing_rejection": first_loss,
            "first_design_effect_losing_any_rejection": min(finite) if finite else None,
            "largest_size_of_unadjusted_test_on_grid": max(t["size_of_unadjusted_fisher_test_at_alpha"] for row in grid for t in row["tests"].values()),
            "by_design_effect": grid,
        }
    return {
        "what": (
            "D119's gold-only exact test with the two rater-positive counts beta-binomial (design effect d) "
            "under a common true rate; every outcome enumerated; p_value is the larger of Fisher's p and the "
            "largest probability over the common rate that Fisher's p is at most the observed one; "
            "Holm-adjusted over the same family"
        ),
        "alpha": ALPHA,
        "grid": {"from": DEFF_GRID[0], "to": DEFF_GRID[-1], "n": len(DEFF_GRID)},
        "common_rate_grid": {"from": NULL_RATE_GRID[0], "to": NULL_RATE_GRID[-1], "n": len(NULL_RATE_GRID)},
        "d133_rounded_effective_counts_first_loss": d133["gold_only_exact_design_effect"]["first_design_effect_losing_any_rejection"],
        "max_committed_gold_deff_any_corpus": d133["gold_only_exact_design_effect"]["max_committed_gold_deff_any_corpus"],
        "caveat": (
            "no gold design effect is committed for Ego4D; the beta-binomial matches a variance and is one "
            "overdispersed family among many; the largest over the common rate is taken on a grid"
        ),
        "variants": variants,
    }


# ── build ────────────────────────────────────────────────────────────────────────────────────


def _summary(surface: dict[str, Any], rater: dict[str, Any], exact: dict[str, Any], d133: dict[str, Any]) -> dict[str, Any]:
    prev = [c for a in surface["prevalence"].values() for co in a.values() for c in co.values()]
    marg = [c for a in surface["margins"].values() for k in a.values() for c in k.values()]

    def n_below(cells: list[dict[str, Any]], key: str) -> int:
        return sum(1 for c in cells if c[key] > _AGREE_MC_SE)

    anchor = rater["relabel_anchor"]["tasks"]
    gaps = [v for c in rater["gold_only_exact"]["comparisons"].values() for v in c.values()]
    rejecting = exact["variants"]["common"]["rejecting_at_independence"]
    rejecting_gaps = [
        rater["gold_only_exact"]["comparisons"][name.split(":")[0]][name.split(":")[1]] for name in rejecting
    ]
    return {
        "n_prevalence_cells": len(prev),
        "n_margin_cells": len(marg),
        "d133_profile_prevalence_min_coverage": d133["summary"]["profile_prevalence_min_coverage"],
        "d133_profile_margin_min_coverage": d133["summary"]["profile_margin_min_coverage"],
        "d133_profile_prevalence_min_coverage_not_rejected": d133["summary"]["profile_prevalence_min_coverage_not_rejected"],
        "d133_profile_margin_min_coverage_not_rejected": d133["summary"]["profile_margin_min_coverage_not_rejected"],
        "surface_prevalence_min_coverage": min(c["surface_min_coverage"] for c in prev),
        "surface_margin_min_coverage": min(c["surface_min_coverage"] for c in marg),
        "surface_prevalence_min_coverage_both_rows_not_rejected": min(c["surface_min_both_rows_not_rejected"] for c in prev),
        "surface_margin_min_coverage_both_rows_not_rejected": min(c["surface_min_both_rows_not_rejected"] for c in marg),
        "n_prevalence_cells_below_d133_path_min": n_below(prev, "below_d133_path_min_by_in_mc_se"),
        "n_margin_cells_below_d133_path_min": n_below(marg, "below_d133_path_min_by_in_mc_se"),
        "n_prevalence_cells_below_d133_path_min_where_not_rejected": n_below(prev, "below_d133_path_min_not_rejected_by_in_mc_se"),
        "n_margin_cells_below_d133_path_min_where_not_rejected": n_below(marg, "below_d133_path_min_not_rejected_by_in_mc_se"),
        "max_prevalence_shortfall_below_d133_path_min": max(c["below_d133_path_min_by"] for c in prev),
        "max_margin_shortfall_below_d133_path_min": max(c["below_d133_path_min_by"] for c in marg),
        "max_prevalence_shortfall_below_d133_path_min_where_not_rejected": max(c["below_d133_path_min_not_rejected_by"] for c in prev),
        "max_margin_shortfall_below_d133_path_min_where_not_rejected": max(c["below_d133_path_min_not_rejected_by"] for c in marg),
        "n_prevalence_cells_surface_min_rows_differ": sum(1 for c in prev if c["surface_min_rows_differ"]),
        "n_margin_cells_surface_min_rows_differ": sum(1 for c in marg if c["surface_min_rows_differ"]),
        "n_prevalence_cells_surface_min_on_grid_edge": sum(1 for c in prev if c["surface_min_on_grid_edge"]),
        "n_margin_cells_surface_min_on_grid_edge": sum(1 for c in marg if c["surface_min_on_grid_edge"]),
        "prevalence_min_coverage_at_no_judge_error_limit": min(c["coverage_at_no_judge_error_limit"] for c in prev),
        "margin_min_coverage_at_no_judge_error_limit": min(c["coverage_at_no_judge_error_limit"] for c in marg),
        "relabel_n_pairs": {t: anchor[t]["n_pairs"] for t in base.TASKS},
        "relabel_n_discordant_binary": {t: anchor[t]["n_discordant_binary"] for t in base.TASKS},
        "relabel_flip_rate_plug_in": {t: anchor[t]["flip_rate_plug_in"] for t in base.TASKS},
        "relabel_flip_rate_at_upper_bound": {t: anchor[t]["flip_rate_at_upper_bound"] for t in base.TASKS},
        "rater_error_by_rate": rater["by_rate"],
        "exact_smallest_one_corpus_error_explaining_any_gap": min(g["smallest_one_corpus_error_rate_explaining_gap"] for g in gaps),
        "exact_smallest_one_corpus_error_explaining_a_rejected_gap": (
            min(g["smallest_one_corpus_error_rate_explaining_gap"] for g in rejecting_gaps) if rejecting_gaps else None
        ),
        "exact_smallest_ratio_to_relabel_upper_bound_for_a_rejected_gap": (
            min(g["ratio_to_relabel_flip_rate_at_upper_bound"] for g in rejecting_gaps) if rejecting_gaps else None
        ),
        "exact_d133_rounded_first_design_effect_losing_any_rejection": exact["d133_rounded_effective_counts_first_loss"],
        "exact_overdispersed_first_design_effect_losing_any_rejection_common": exact["variants"]["common"]["first_design_effect_losing_any_rejection"],
        "exact_overdispersed_first_design_effect_losing_any_rejection_right_only": exact["variants"]["right_only"]["first_design_effect_losing_any_rejection"],
        "exact_max_committed_gold_deff_any_corpus": exact["max_committed_gold_deff_any_corpus"],
        "exact_largest_size_of_unadjusted_test_on_grid_common": exact["variants"]["common"]["largest_size_of_unadjusted_test_on_grid"],
    }


def build(surface_replicates: int = SURFACE_REPLICATES, rater_replicates: int = RATER_REPLICATES, seed: int = SEED) -> dict[str, Any]:
    tables = base.observed_tables()
    d119 = json.loads(_D119_PATH.read_text())
    d133 = json.loads(_D133_PATH.read_text())
    surface = _two_row_surface(tables, d133, surface_replicates, np.random.default_rng(seed + _SURFACE_SEED_OFFSET))
    rater = _rater_error(tables, d119, rater_replicates, np.random.default_rng(seed + _RATER_SEED_OFFSET))
    exact = _exact_overdispersed(d119, d133)
    return {
        "decision": "D140",
        "status": "post_hoc",
        "question": (
            "what D133's path minimum owes to moving both judge rows together, what the printed interval covers "
            "when the rater errs, and what the exact test owes to rounding and to a common design effect"
        ),
        "extends": "data/ppi_coverage_profile_posthoc.json and data/ppi_coverage_posthoc.json (read, not written)",
        "level": base.LEVEL,
        "seeds": {"two_row_surface": seed + _SURFACE_SEED_OFFSET, "rater_error": seed + _RATER_SEED_OFFSET},
        "not_covered": [
            "populations between grid points, and margins with the two corpora at different grid points",
            "rater error measured against a second rater: none exists (R2-G1 has no verdict)",
            "Ego4D clustering: no design effect is committed for it",
            "a corrected interval: none is offered",
        ],
        "summary": _summary(surface, rater, exact, d133),
        "two_row_surface": surface,
        "rater_error": rater,
        "exact_overdispersed": exact,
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
