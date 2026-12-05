"""Post-hoc uncertainty and sensitivity views of the existing measurements (`docs/DECISIONS.md` D108).

Reads only committed artifacts under `data/`; makes zero network or API calls, draws no frame,
collects no label and modifies no registered artifact. Everything here is **post hoc and
exploratory**: no hypothesis in `docs/PRE-REGISTRATION.md` is re-decided by it, and where a
block touches a registered verdict it says which committed figure it is a sensitivity view of.

Three blocks, each a different way of asking how much the committed numbers could move:

- `clustering`: on the two raw-corpus draws (`S10k-U`, `S10k-S`), the only arms that carry
  cluster ids. Per headline task and per cluster level (`worker_id`, `factory_id`): the
  Taylor-linearised cluster-robust standard error of the ratio mean and the design effect it
  implies, the delete-one-cluster jackknife standard error with a `t(K-1)` interval, the
  effective sample size, and leave-one-cluster-out influence (how far one worker or one
  factory can move the estimate). These are closed-form companions to the cluster bootstrap
  already in `data/h2_design_effect.*.json` and `data/cluster_posthoc.json`; agreement between
  three estimators is the point. Also `draw_design_sensitivity`: the stratified-minus-uniform
  difference with intervals at each cluster level.
- `prompt_variants`: the H3 sweep (`data/e5_full_n2000.json`) and the P0a/P0b pair
  (`data/e2_full_n10000.json`) committed only per-variant rates and the unanimity statistics,
  not per-frame answers. So paired differences get **bounds**, not point variances: the
  discordance between two variants on the same frames is at most the non-unanimous share
  (`1 - IPR`) where that was recorded and at most the Frechet bound otherwise, and the
  variance of a paired difference is `(d - diff^2) / n`. The upper bound on `d` gives a
  conservative interval. Each interval is repeated with the largest measured raw-corpus
  worker design effect applied, because the sweep frames carry no cluster id.
- `abstention_calibration`: (a) judge non-response on every arm, with worst-case (Manski)
  bounds on each headline rate if every missing answer had been a 0 or a 1; (b) the
  raw-corpus rates recomputed with low-confidence answers withheld, across a threshold grid;
  (c) reliability of the judge's hand-count confidence against the 153 human labels under
  several binnings, with a bootstrap interval, a Brier score, the AUROC of confidence as an
  error detector, and a risk-coverage table; (d) the same risk-coverage view of the rung-1
  probe on its own held-out gold, including the largest coverage at which a Wilson lower
  bound clears the registered floor.

The judge's stored confidence is the hand-count call's logprob (D097). Nothing here reads it
as a manipulation confidence.

Byte-stable the same way `scripts/cluster_posthoc.py` is: `math.fsum` for accumulations whose
last digit could move, and every float written at ten significant digits.
`tests/test_uncertainty_sensitivity.py` asserts the committed JSON and the generated
`docs/UNCERTAINTY-SENSITIVITY.md` equal a fresh run byte for byte.
"""

from __future__ import annotations

import itertools
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import norm
from scipy.stats import t as student_t

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

from cluster_posthoc import _load_jsonl_responses, canonicalise  # noqa: E402
from h2_design_effect import HEADLINE_TASKS, outcomes_from_responses  # noqa: E402
from h6_a8_audit import reproduce_gold_split  # noqa: E402
import ppi_coverage_posthoc as ppi_cov  # noqa: E402
from margin_analysis import _SAMPLES, _load_judged, _load_labels  # noqa: E402

from vernier.calibration import ece, reliability_bins  # noqa: E402
from vernier.estimation.bootstrap import CLUSTER_BOOTSTRAP_B, CLUSTER_BOOTSTRAP_SEED  # noqa: E402
from vernier.models import FrameRef, HumanLabel, JudgeResponse  # noqa: E402

_DATA = _ROOT / "data"
_OUT_PATH = _DATA / "uncertainty_sensitivity.json"
_REPORT_PATH = _ROOT / "docs" / "UNCERTAINTY-SENSITIVITY.md"
_Z = float(norm.ppf(0.975))
_ARMS = ("S10k-U", "S10k-S")
_LEVELS = (("worker", "worker_id"), ("factory", "factory_id"))
_CONFIDENCE_THRESHOLDS = (0.0, 0.5, 0.7, 0.9, 0.95, 0.99, 0.999, 0.9999)
_EQUAL_WIDTH_BINNINGS = (5, 10, 15, 20)
_EQUAL_MASS_BINNINGS = (3, 5, 10)
_H3_MANIPULATION_SPREAD_PP = 5.0
_H3_GLOVE_SHIFT_PP = 2.0
_GLOVE_VARIANT = "P3"
_BASE_VARIANT = "P0b"


# --------------------------------------------------------------------------------------
# Small exact helpers
# --------------------------------------------------------------------------------------


def wilson(k: int, n: int, z: float = _Z) -> dict[str, float]:
    """Wilson score interval for `k` of `n`, as proportions."""
    if n <= 0:
        raise ValueError("wilson: n must be positive")
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    centre = (p + z2 / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n) / denom
    return {"lo": max(0.0, centre - half), "hi": min(1.0, centre + half)}


def count_from_rate(rate: float, n: int) -> int:
    """The integer count a committed rate was computed from. Refuses a rate that is not `k/n`
    to within float noise, so a denominator guessed wrong fails loudly."""
    k = round(rate * n)
    if abs(rate * n - k) > 1e-6:
        raise ValueError(f"rate {rate!r} is not an integer count over n={n}")
    return int(k)


def cluster_ratio_stats(values: list[float], cluster_ids: list[str]) -> dict[str, Any]:
    """Closed-form cluster uncertainty for the ratio mean `sum(y) / N`.

    - Linearised (Taylor) variance: `K/(K-1) * sum_c (s_c - p*m_c)^2 / N^2`, with `s_c` and
      `m_c` cluster `c`'s sum and size. The usual cluster-robust sandwich for a mean.
    - Delete-one-cluster jackknife: `(K-1)/K * sum_c (p_(-c) - mean(p_(-c)))^2`.
    - Design effect: linearised variance over the binomial `p(1-p)/N`.
    - Influence: the largest move in the estimate from dropping one cluster.
    """
    if len(values) != len(cluster_ids):
        raise ValueError("values and cluster_ids must have the same length")
    sums: dict[str, float] = {}
    sizes: dict[str, int] = {}
    for v, c in zip(values, cluster_ids, strict=True):
        sums[c] = sums.get(c, 0.0) + float(v)
        sizes[c] = sizes.get(c, 0) + 1
    k = len(sums)
    if k < 2:
        raise ValueError("need at least two clusters")
    n = len(values)
    total = math.fsum(sums.values())
    p = total / n
    resid_sq = math.fsum((sums[c] - p * sizes[c]) ** 2 for c in sums)
    var_lin = (k / (k - 1)) * resid_sq / (n * n)
    var_iid = p * (1.0 - p) / n

    loo = {c: (total - sums[c]) / (n - sizes[c]) for c in sums}
    loo_mean = math.fsum(loo.values()) / k
    var_jack = ((k - 1) / k) * math.fsum((x - loo_mean) ** 2 for x in loo.values())
    se_jack = math.sqrt(var_jack)
    t_crit = float(student_t.ppf(0.975, k - 1))

    # Ties broken by cluster id so the named cluster does not depend on dict order.
    most = max(sorted(loo), key=lambda c: abs(loo[c] - p))
    deff = var_lin / var_iid if var_iid > 0 else None
    return {
        "n_clusters": k,
        "n_observations": n,
        "point_estimate": p,
        "se_iid_binomial": math.sqrt(var_iid),
        "se_linearised": math.sqrt(var_lin),
        "se_jackknife": se_jack,
        "ci_linearised_z": {"lo": p - _Z * math.sqrt(var_lin), "hi": p + _Z * math.sqrt(var_lin)},
        "ci_jackknife_t": {"lo": p - t_crit * se_jack, "hi": p + t_crit * se_jack, "df": k - 1},
        "deff_linearised": deff,
        "deff_jackknife": (var_jack / var_iid) if var_iid > 0 else None,
        "n_effective": (n / deff) if deff else None,
        "leave_one_cluster_out": {
            "min_estimate": min(loo.values()),
            "max_estimate": max(loo.values()),
            "most_influential_cluster": most,
            "most_influential_cluster_size": sizes[most],
            "most_influential_shift_pp": (loo[most] - p) * 100.0,
        },
    }


def paired_difference_bounds(
    p_a: float, p_b: float, n: int, *, discordance_cap: float | None, z: float = _Z
) -> dict[str, Any]:
    """Interval bounds for `p_a - p_b` when both rates are over the same `n` frames and only
    the marginals are known.

    With `d` the share of frames on which the two answers differ, `Var(diff) = (d - diff^2)/n`.
    `d` is at least `|diff|` and at most the Frechet bound `min(p_a + p_b, 2 - p_a - p_b)`;
    `discordance_cap`, when given, is a tighter recorded upper bound (e.g. `1 - IPR`). The
    interval at the largest admissible `d` is conservative; the one at the smallest is the
    narrowest the data could support. Neither is a point estimate of the variance.
    """
    diff = p_a - p_b
    d_min = abs(diff)
    d_frechet = min(p_a + p_b, 2.0 - p_a - p_b)
    d_max = d_frechet if discordance_cap is None else min(d_frechet, discordance_cap)
    if d_max < d_min - 1e-12:
        raise ValueError(f"discordance cap {discordance_cap!r} is below |diff| = {d_min!r}")
    d_max = max(d_max, d_min)

    def _se(d: float) -> float:
        return math.sqrt(max(0.0, d - diff * diff) / n)

    se_hi, se_lo = _se(d_max), _se(d_min)
    return {
        "diff_pp": diff * 100.0,
        "n": n,
        "discordance_min": d_min,
        "discordance_max": d_max,
        "discordance_cap_source": "recorded" if discordance_cap is not None and discordance_cap <= d_frechet else "frechet",
        "se_max_pp": se_hi * 100.0,
        "se_min_pp": se_lo * 100.0,
        "ci_conservative_pp": {"lo": (diff - z * se_hi) * 100.0, "hi": (diff + z * se_hi) * 100.0},
        "ci_narrowest_pp": {"lo": (diff - z * se_lo) * 100.0, "hi": (diff + z * se_lo) * 100.0},
        "z": z,
    }


def manski_bounds(k_positive: int, n_answered: int, n_missing: int) -> dict[str, float]:
    """Worst-case bounds on a rate over `n_answered + n_missing` frames when the missing
    answers could each have been 0 or 1. No assumption about why they are missing."""
    n_total = n_answered + n_missing
    return {
        "answered_only": k_positive / n_answered,
        "all_missing_negative": k_positive / n_total,
        "all_missing_positive": (k_positive + n_missing) / n_total,
        "width_pp": (n_missing / n_total) * 100.0,
    }


def equal_mass_ece(confidences: list[float], correct: list[bool], n_bins: int) -> float:
    """ECE over `n_bins` bins of (near-)equal count, ordered by confidence. Ties in
    confidence are broken by input order, which is the label-store order and is fixed."""
    order = sorted(range(len(confidences)), key=lambda i: (confidences[i], i))
    n = len(order)
    total = 0.0
    for b in range(n_bins):
        idxs = order[(b * n) // n_bins : ((b + 1) * n) // n_bins]
        if not idxs:
            continue
        conf = math.fsum(confidences[i] for i in idxs) / len(idxs)
        acc = sum(1 for i in idxs if correct[i]) / len(idxs)
        total += (len(idxs) / n) * abs(acc - conf)
    return total


def auroc_error_detection(confidences: list[float], correct: list[bool]) -> float | None:
    """P(confidence of a correct answer > confidence of a wrong one), ties counted half.
    `None` when either class is empty."""
    pos = [c for c, ok in zip(confidences, correct, strict=True) if ok]
    neg = [c for c, ok in zip(confidences, correct, strict=True) if not ok]
    if not pos or not neg:
        return None
    wins = 0.0
    for a in pos:
        for b in neg:
            wins += 1.0 if a > b else (0.5 if a == b else 0.0)
    return wins / (len(pos) * len(neg))


def risk_coverage(
    confidences: list[float], correct: list[bool], thresholds: tuple[float, ...]
) -> list[dict[str, Any]]:
    """Answer only where confidence >= threshold; report coverage and accuracy on the answered."""
    n = len(confidences)
    rows: list[dict[str, Any]] = []
    for thr in thresholds:
        kept = [ok for c, ok in zip(confidences, correct, strict=True) if c >= thr]
        row: dict[str, Any] = {
            "threshold": thr,
            "n_answered": len(kept),
            "n_abstained": n - len(kept),
            "coverage": len(kept) / n,
        }
        if kept:
            k = sum(1 for ok in kept if ok)
            row["n_correct"] = k
            row["selective_accuracy"] = k / len(kept)
            row["selective_accuracy_wilson"] = wilson(k, len(kept))
        else:
            row["n_correct"] = 0
            row["selective_accuracy"] = None
            row["selective_accuracy_wilson"] = None
        rows.append(row)
    return rows


def best_coverage_clearing_floor(
    confidences: list[float], correct: list[bool], floor: float
) -> dict[str, Any]:
    """Over every threshold the data admits (each distinct confidence), the largest coverage
    whose selective accuracy has a one-sided 95% Wilson lower bound at or above `floor`.

    Post hoc and optimistic: the threshold is chosen on the same frames it is scored on.
    A `None` here is therefore a stronger negative than the registered split-sample one.
    """
    z_one_sided = float(norm.ppf(0.95))
    n = len(confidences)
    best: dict[str, Any] | None = None
    best_point: dict[str, Any] | None = None
    for thr in sorted(set(confidences)):
        kept = [ok for c, ok in zip(confidences, correct, strict=True) if c >= thr]
        k = sum(1 for ok in kept if ok)
        lower = wilson(k, len(kept), z_one_sided)["lo"]
        cand = {
            "threshold": thr,
            "coverage": len(kept) / n,
            "n_answered": len(kept),
            "selective_accuracy": k / len(kept),
            "wilson_lower_one_sided_95": lower,
        }
        if lower >= floor and (best is None or cand["coverage"] > best["coverage"]):
            best = cand
        if k / len(kept) >= floor and (best_point is None or cand["coverage"] > best_point["coverage"]):
            best_point = cand
    return {
        "floor": floor,
        "threshold_selected_in_sample": True,
        "largest_coverage_with_lower_bound_at_floor": best,
        "largest_coverage_with_point_accuracy_at_floor": best_point,
    }


def _bootstrap_percentile(
    stat: Any, n: int, *, B: int, seed: int
) -> dict[str, float]:
    """Percentile interval of `stat(index_array)` under iid resampling of `n` rows."""
    rng = np.random.default_rng(seed)
    draws: list[float] = []
    for _ in range(B):
        value = stat(rng.integers(0, n, size=n))
        if value is not None:
            draws.append(float(value))
    lo, hi = np.percentile(np.asarray(draws), [2.5, 97.5])
    return {"lo": float(lo), "hi": float(hi), "B": B, "n_defined_draws": len(draws)}


# --------------------------------------------------------------------------------------
# Block A: clustering
# --------------------------------------------------------------------------------------


def _load_arm(arm: str) -> tuple[list[JudgeResponse], dict[str, FrameRef]]:
    membership = [
        FrameRef.model_validate(r) for r in json.loads((_DATA / "membership" / f"{arm}.json").read_text())
    ]
    responses = _load_jsonl_responses(_DATA / f"h2_design_effect.{arm}.{arm}.responses.jsonl")
    return responses, {f.frame_id: f for f in membership}


def _clustering() -> dict[str, Any]:
    arms: dict[str, Any] = {}
    per_arm_stats: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    for arm in _ARMS:
        responses, by_id = _load_arm(arm)
        outcomes, kept = outcomes_from_responses(responses)
        ids = {
            level: [str(getattr(by_id[fid], field)) for fid in kept] for level, field in _LEVELS
        }
        h2 = json.loads((_DATA / f"h2_design_effect.{arm}.json").read_text())
        tasks: dict[str, Any] = {}
        per_arm_stats[arm] = {}
        for task in HEADLINE_TASKS:
            block: dict[str, Any] = {}
            per_arm_stats[arm][task] = {}
            for level, _field in _LEVELS:
                stats = cluster_ratio_stats(outcomes[task], ids[level])
                per_arm_stats[arm][task][level] = stats
                block[level] = stats
            committed = h2["tasks"][task]
            block["committed_worker_bootstrap"] = {
                "source": f"data/h2_design_effect.{arm}.json",
                "design_effect": float(committed["design_effect"]),
                "ci": {"lo": float(committed["cluster"]["lo"]), "hi": float(committed["cluster"]["hi"])},
            }
            block["worker_deff_linearised_minus_bootstrap"] = float(
                block["worker"]["deff_linearised"]
            ) - float(committed["design_effect"])
            block["h2_threshold"] = float(h2["h2_threshold"])
            block["worker_deff_reaches_h2_threshold_any_estimator"] = bool(
                max(
                    float(block["worker"]["deff_linearised"]),
                    float(block["worker"]["deff_jackknife"]),
                    float(committed["design_effect"]),
                )
                >= float(h2["h2_threshold"])
            )
            tasks[task] = block
        arms[arm] = {"n_ok": len(kept), "tasks": tasks}

    draw: dict[str, Any] = {}
    for task in HEADLINE_TASKS:
        u, s = per_arm_stats["S10k-U"][task], per_arm_stats["S10k-S"][task]
        diff = float(s["worker"]["point_estimate"]) - float(u["worker"]["point_estimate"])
        entry: dict[str, Any] = {"stratified_minus_uniform_pp": diff * 100.0}
        for label, key, level in (
            ("iid", "se_iid_binomial", "worker"),
            ("worker", "se_linearised", "worker"),
            ("factory", "se_linearised", "factory"),
        ):
            se = math.sqrt(float(u[level][key]) ** 2 + float(s[level][key]) ** 2)
            entry[label] = {
                "se_pp": se * 100.0,
                "ci_pp": {"lo": (diff - _Z * se) * 100.0, "hi": (diff + _Z * se) * 100.0},
                "excludes_zero": bool(abs(diff) > _Z * se),
            }
        draw[task] = entry
    return {
        "arms": arms,
        "draw_design_sensitivity": {
            "what": (
                "S10k-S (stratified by factory) minus S10k-U (uniform), same judge and prompt. "
                "The two draws are treated as independent; they come from one corpus and share "
                "workers and factories, so at the cluster levels this understates the "
                "covariance and the interval is wider than a paired analysis would give."
            ),
            "tasks": draw,
        },
    }


# --------------------------------------------------------------------------------------
# Block B: prompt variants
# --------------------------------------------------------------------------------------


def _max_worker_deff() -> dict[str, Any]:
    best: tuple[float, str, str] | None = None
    for arm in _ARMS:
        h2 = json.loads((_DATA / f"h2_design_effect.{arm}.json").read_text())
        for task in HEADLINE_TASKS:
            d = float(h2["tasks"][task]["design_effect"])
            if best is None or d > best[0]:
                best = (d, arm, task)
    assert best is not None
    return {"design_effect": best[0], "arm": best[1], "task": best[2]}


def _sweep_family(
    rates: dict[str, float], ipr_par: dict[str, Any], deff: float
) -> dict[str, Any]:
    n = int(ipr_par["n_frames_with_all_variants_ok"])
    variants = sorted(rates)
    non_unanimous = 1.0 - float(ipr_par["ipr"])
    k_non_unanimous = count_from_rate(non_unanimous, n)
    pairs = list(itertools.combinations(variants, 2))
    # Bonferroni over the family of pairwise contrasts: the spread is their maximum.
    z_family = float(norm.ppf(1.0 - 0.05 / (2 * len(pairs))))
    per_variant = {}
    for v in variants:
        k = count_from_rate(rates[v], n)
        per_variant[v] = {"k": k, "n": n, "rate": rates[v], "wilson": wilson(k, n)}

    contrasts: dict[str, Any] = {}
    spread_upper = 0.0
    spread_upper_deff = 0.0
    any_excludes_zero = False
    for a, b in pairs:
        single = paired_difference_bounds(rates[a], rates[b], n, discordance_cap=non_unanimous)
        family = paired_difference_bounds(
            rates[a], rates[b], n, discordance_cap=non_unanimous, z=z_family
        )
        half_family = z_family * float(family["se_max_pp"])
        abs_diff = abs(float(single["diff_pp"]))
        spread_upper = max(spread_upper, abs_diff + half_family)
        spread_upper_deff = max(spread_upper_deff, abs_diff + half_family * math.sqrt(deff))
        excludes = abs_diff > half_family
        any_excludes_zero = any_excludes_zero or excludes
        contrasts[f"{a}-{b}"] = {
            **single,
            "ci_conservative_familywise_pp": family["ci_conservative_pp"],
            "ci_conservative_familywise_deff_inflated_pp": {
                "lo": float(single["diff_pp"]) - half_family * math.sqrt(deff),
                "hi": float(single["diff_pp"]) + half_family * math.sqrt(deff),
            },
            "familywise_conservative_ci_excludes_zero": bool(excludes),
        }
    observed_spread = (max(rates.values()) - min(rates.values())) * 100.0
    return {
        "n_frames": n,
        "variants": per_variant,
        "per_frame_instability": {
            "what": "share of frames on which the variants did not all return the same answer (1 - IPR)",
            "k": k_non_unanimous,
            "n": n,
            "rate": non_unanimous,
            "wilson": wilson(k_non_unanimous, n),
        },
        "pairwise_contrasts": contrasts,
        "n_pairwise_contrasts": len(pairs),
        "z_familywise": z_family,
        "observed_spread_pp": observed_spread,
        "spread_upper_bound_familywise_pp": spread_upper,
        "spread_upper_bound_familywise_deff_inflated_pp": spread_upper_deff,
        "any_contrast_distinguishable_from_zero_familywise": bool(any_excludes_zero),
    }


def _prompt_variants() -> dict[str, Any]:
    e5 = json.loads((_DATA / "e5_full_n2000.json").read_text())
    e2 = json.loads((_DATA / "e2_full_n10000.json").read_text())
    deff = _max_worker_deff()
    d = float(deff["design_effect"])

    hand = _sweep_family(e5["hand_count_rates_by_variant"], e5["hand_count_ipr_par"], d)
    manip = _sweep_family(e5["manipulation_rates_by_variant"], e5["manipulation_ipr_par"], d)

    glove = hand["pairwise_contrasts"][f"{_BASE_VARIANT}-{_GLOVE_VARIANT}"]
    glove_abs_upper = max(
        abs(float(glove["ci_conservative_pp"]["lo"])), abs(float(glove["ci_conservative_pp"]["hi"]))
    )
    glove_half = _Z * float(glove["se_max_pp"])
    glove_abs_upper_deff = abs(float(glove["diff_pp"])) + glove_half * math.sqrt(d)

    p0a, p0b = e2["per_variant"]["P0a"], e2["per_variant"]["P0b"]
    n_pair = min(int(p0a["n_ok"]), int(p0b["n_ok"]))
    p0_pair: dict[str, Any] = {}
    for key in ("hand_ge1_rate", "hand_eq2_rate", "active_manipulation_rate"):
        ka = count_from_rate(float(p0a[key]), int(p0a["n_ok"]))
        kb = count_from_rate(float(p0b[key]), int(p0b["n_ok"]))
        bounds = paired_difference_bounds(float(p0a[key]), float(p0b[key]), n_pair, discordance_cap=None)
        se_indep = math.sqrt(
            float(p0a[key]) * (1 - float(p0a[key])) / int(p0a["n_ok"])
            + float(p0b[key]) * (1 - float(p0b[key])) / int(p0b["n_ok"])
        )
        diff = float(p0a[key]) - float(p0b[key])
        p0_pair[key] = {
            "P0a": {"k": ka, "n": int(p0a["n_ok"]), "wilson": wilson(ka, int(p0a["n_ok"]))},
            "P0b": {"k": kb, "n": int(p0b["n_ok"]), "wilson": wilson(kb, int(p0b["n_ok"]))},
            "paired_bounds": bounds,
            "ci_if_independent_pp": {
                "lo": (diff - _Z * se_indep) * 100.0,
                "hi": (diff + _Z * se_indep) * 100.0,
                "note": (
                    "what an unpaired analysis would report; the two variants ran on the same "
                    "frames, so this is neither a bound nor the right interval -- shown only "
                    "because it is what a reader would otherwise compute"
                ),
            },
            "conservative_ci_excludes_zero": bool(
                float(bounds["ci_conservative_pp"]["lo"]) > 0 or float(bounds["ci_conservative_pp"]["hi"]) < 0
            ),
        }

    return {
        "why_bounds_not_estimates": (
            "data/e5_full_n2000.json and data/e2_full_n10000.json record per-variant rates and "
            "(for the sweep) IPR/PAR, not per-frame answers. The covariance between two "
            "variants on the same frames is therefore not identified; only its admissible "
            "range is. Every paired interval here is at an end of that range."
        ),
        "cluster_caveat": {
            "what": (
                "P2k and E10k-ego frames carry no cluster id (UPSTREAM-FINDINGS F9). The "
                "'deff_inflated' figures multiply the interval half-width by the square root "
                "of the largest worker design effect measured on the raw corpus. A sensitivity "
                "figure: the evaluation release's own clustering is unmeasured."
            ),
            "applied_design_effect": deff,
        },
        "sweep": {
            "source": "data/e5_full_n2000.json",
            "hand_count": hand,
            "manipulation": manip,
            "H3_sensitivity": {
                "is": "a sensitivity view of the committed H3 verdicts, not a re-decision",
                "manipulation_spread_threshold_pp": _H3_MANIPULATION_SPREAD_PP,
                "manipulation_spread_observed_pp": manip["observed_spread_pp"],
                "manipulation_spread_upper_bound_pp": manip["spread_upper_bound_familywise_pp"],
                "manipulation_spread_upper_bound_deff_inflated_pp": manip[
                    "spread_upper_bound_familywise_deff_inflated_pp"
                ],
                "manipulation_spread_upper_bound_below_threshold": bool(
                    float(manip["spread_upper_bound_familywise_deff_inflated_pp"]) < _H3_MANIPULATION_SPREAD_PP
                ),
                "committed_manipulation_spread_at_least_5pp": bool(e5["H3"]["manipulation_spread_at_least_5pp"]),
                "glove_shift_threshold_pp": _H3_GLOVE_SHIFT_PP,
                "glove_shift_observed_pp": glove["diff_pp"],
                "glove_abs_shift_upper_bound_pp": glove_abs_upper,
                "glove_abs_shift_upper_bound_deff_inflated_pp": glove_abs_upper_deff,
                "glove_abs_shift_upper_bound_below_threshold": bool(glove_abs_upper_deff < _H3_GLOVE_SHIFT_PP),
                "committed_p3_glove_moves_hand_count_by_at_least_2pp": bool(
                    e5["H3"]["p3_glove_moves_hand_count_by_at_least_2pp"]
                ),
                "spread_ordering": {
                    "committed_manipulation_spread_exceeds_hand_count_spread": bool(
                        e5["H3"]["manipulation_spread_exceeds_hand_count_spread"]
                    ),
                    "manipulation_observed_spread_exceeds_hand_count_upper_bound": bool(
                        float(manip["observed_spread_pp"]) > float(hand["spread_upper_bound_familywise_pp"])
                    ),
                    "note": (
                        "the ordering is robust to sampling noise only if the manipulation "
                        "spread exceeds the upper bound on the hand-count spread"
                    ),
                },
            },
        },
        "p0a_vs_p0b": {
            "source": "data/e2_full_n10000.json",
            "n_paired_assumed": n_pair,
            "note": (
                "No unanimity statistic was recorded for this pair, so the discordance cap is "
                "the Frechet bound and the conservative interval is very wide by construction."
            ),
            "rates": p0_pair,
        },
    }


# --------------------------------------------------------------------------------------
# Block C: abstention and calibration
# --------------------------------------------------------------------------------------


def _non_response() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for arm in _ARMS:
        responses, _ = _load_arm(arm)
        outcomes, kept = outcomes_from_responses(responses)
        n_missing = len(responses) - len(kept)
        out[arm] = {
            "source": f"data/h2_design_effect.{arm}.{arm}.responses.jsonl",
            "status_counts": dict(sorted(Counter(r.status for r in responses).items())),
            "n_total": len(responses),
            "n_answered": len(kept),
            "n_missing": n_missing,
            "non_response_rate": n_missing / len(responses),
            "non_response_wilson": wilson(n_missing, len(responses)),
            "bounds": {
                task: manski_bounds(int(sum(outcomes[task])), len(kept), n_missing) for task in HEADLINE_TASKS
            },
        }
    e2 = json.loads((_DATA / "e2_full_n10000.json").read_text())
    for variant, block in e2["per_variant"].items():
        n_ok, n_total = int(block["n_ok"]), int(block["n_total"])
        out[f"E10k-ego.{variant}"] = {
            "source": "data/e2_full_n10000.json",
            "status_counts": dict(sorted(block["status_counts"].items())),
            "n_total": n_total,
            "n_answered": n_ok,
            "n_missing": n_total - n_ok,
            "non_response_rate": (n_total - n_ok) / n_total,
            "non_response_wilson": wilson(n_total - n_ok, n_total),
            "bounds": {
                task: manski_bounds(count_from_rate(float(block[f"{task}_rate"]), n_ok), n_ok, n_total - n_ok)
                for task in HEADLINE_TASKS
            },
        }
    return out


def _selective_prevalence() -> dict[str, Any]:
    """Raw-corpus hand rates with low-confidence hand-count answers withheld."""
    out: dict[str, Any] = {}
    for arm in _ARMS:
        responses, by_id = _load_arm(arm)
        rows = [
            r
            for r in responses
            if r.status == "ok" and r.hands_visible is not None and r.manipulation is not None
        ]
        missing_conf = sum(1 for r in rows if r.confidence.kind != "logprob" or r.confidence.value is None)
        rows = [r for r in rows if r.confidence.kind == "logprob" and r.confidence.value is not None]
        conf = [float(r.confidence.value) for r in rows]  # type: ignore[arg-type]
        workers = [str(by_id[r.frame_id].worker_id) for r in rows]
        grid: list[dict[str, Any]] = []
        for thr in _CONFIDENCE_THRESHOLDS:
            keep = [i for i, c in enumerate(conf) if c >= thr]
            abstain_flags = [0.0 if c >= thr else 1.0 for c in conf]
            entry: dict[str, Any] = {
                "threshold": thr,
                "n_answered": len(keep),
                "n_abstained": len(conf) - len(keep),
                "abstention_rate": 1.0 - len(keep) / len(conf),
            }
            if 0 < len(keep) < len(conf):
                stats = cluster_ratio_stats(abstain_flags, workers)
                entry["abstention_rate_worker_ci"] = stats["ci_linearised_z"]
                entry["abstention_worker_deff"] = stats["deff_linearised"]
            else:
                entry["abstention_rate_worker_ci"] = None
                entry["abstention_worker_deff"] = None
            hands = [int(r.hands_visible) for r in rows]  # type: ignore[arg-type]
            for task, flags in (
                ("hand_ge1", [float(h >= 1) for h in hands]),
                ("hand_eq2", [float(h == 2) for h in hands]),
            ):
                vals = [flags[i] for i in keep]
                kept_workers = [workers[i] for i in keep]
                stats = cluster_ratio_stats(vals, kept_workers)
                all_rate = math.fsum(flags) / len(flags)
                entry[task] = {
                    "rate_among_answered": stats["point_estimate"],
                    "worker_ci": stats["ci_linearised_z"],
                    "shift_vs_no_abstention_pp": (float(stats["point_estimate"]) - all_rate) * 100.0,
                }
            grid.append(entry)
        quantiles = [0.0, 0.01, 0.05, 0.1, 0.25, 0.5]
        out[arm] = {
            "n_ok_with_logprob": len(conf),
            "n_ok_without_logprob": missing_conf,
            "confidence_quantiles": {
                f"q{int(q * 100):02d}": float(np.quantile(np.asarray(conf), q, method="lower")) for q in quantiles
            },
            "by_threshold": grid,
        }
    return {
        "what": (
            "Hand-count rates among frames the judge answered with hand-count confidence at or "
            "above a threshold. Not a corrected prevalence: the withheld frames are real frames "
            "and their answers are unknown, not absent. It shows how far the headline moves if "
            "the judge's least confident answers are the ones that are wrong. Manipulation is "
            "omitted: the stored confidence belongs to the hand-count call (D097)."
        ),
        "arms": out,
    }


def _judge_pairs() -> list[tuple[HumanLabel, JudgeResponse, str]]:
    judged: dict[str, tuple[JudgeResponse, str]] = {}
    for sample in _SAMPLES:
        for r in _load_judged(sample):
            judged[r.frame_id] = (r, sample)
    pairs: list[tuple[HumanLabel, JudgeResponse, str]] = []
    for label in _load_labels():
        hit = judged.get(label.frame_id)
        if hit is None or hit[0].status != "ok":
            continue
        if hit[0].confidence.kind != "logprob" or hit[0].confidence.value is None:
            continue
        pairs.append((label, hit[0], hit[1]))
    return pairs


def _calibration_view(
    conf: list[float], correct: list[bool], *, B: int, seed: int, thresholds: tuple[float, ...]
) -> dict[str, Any]:
    n = len(conf)
    k = sum(1 for c in correct if c)
    conf_arr, ok_arr = np.asarray(conf), np.asarray(correct, dtype=bool)

    def _ece10(idx: Any) -> float:
        return ece(reliability_bins([float(x) for x in conf_arr[idx]], [bool(x) for x in ok_arr[idx]]))

    def _gap(idx: Any) -> float:
        return float(conf_arr[idx].mean() - ok_arr[idx].mean())

    def _auroc(idx: Any) -> float | None:
        return auroc_error_detection([float(x) for x in conf_arr[idx]], [bool(x) for x in ok_arr[idx]])

    mean_conf = math.fsum(conf) / n
    brier = math.fsum((c - (1.0 if ok else 0.0)) ** 2 for c, ok in zip(conf, correct, strict=True)) / n
    auroc = auroc_error_detection(conf, correct)
    return {
        "n": n,
        "n_correct": k,
        "accuracy": k / n,
        "accuracy_wilson": wilson(k, n),
        "mean_confidence": mean_conf,
        "overconfidence_gap": mean_conf - k / n,
        "overconfidence_gap_bootstrap_ci": _bootstrap_percentile(_gap, n, B=B, seed=seed),
        "brier": brier,
        "brier_of_constant_base_rate": (k / n) * (1 - k / n),
        "ece_equal_width": {
            str(b): ece(reliability_bins(conf, correct, n_bins=b)) for b in _EQUAL_WIDTH_BINNINGS
        },
        "ece_equal_mass": {str(b): equal_mass_ece(conf, correct, b) for b in _EQUAL_MASS_BINNINGS},
        "ece_10_equal_width_bootstrap_ci": _bootstrap_percentile(_ece10, n, B=B, seed=seed),
        "auroc_confidence_detects_correctness": auroc,
        "auroc_bootstrap_ci": _bootstrap_percentile(_auroc, n, B=B, seed=seed) if auroc is not None else None,
        "n_errors_at_confidence_ge_0_99": sum(
            1 for c, ok in zip(conf, correct, strict=True) if c >= 0.99 and not ok
        ),
        "n_errors": n - k,
        "risk_coverage": risk_coverage(conf, correct, thresholds),
    }


def _judge_calibration(*, B: int, seed: int) -> dict[str, Any]:
    pairs = _judge_pairs()
    conf = [float(r.confidence.value) for _, r, _ in pairs]  # type: ignore[arg-type]
    correct = [lab.hands_visible == r.hands_visible for lab, r, _ in pairs]
    wave4 = json.loads((_DATA / "wave4_analysis.json").read_text())["H7_calibration"]["hand_count"]
    overall = _calibration_view(conf, correct, B=B, seed=seed, thresholds=_CONFIDENCE_THRESHOLDS)
    per_corpus: dict[str, Any] = {}
    for sample in _SAMPLES:
        idx = [i for i, (_, _, s) in enumerate(pairs) if s == sample]
        per_corpus[sample] = _calibration_view(
            [conf[i] for i in idx], [correct[i] for i in idx], B=B, seed=seed, thresholds=_CONFIDENCE_THRESHOLDS
        )
    return {
        "judge": "qwen3-vl",
        "prompt_variant": "P0b",
        "task": "hand_count",
        "reference": "human gold, primary pass (one rater)",
        "confidence": "logprob of the hand-count call's answer token",
        "committed_ece": {
            "source": "data/wave4_analysis.json#H7_calibration.hand_count",
            "ece": float(wave4["ece"]),
            "n": int(wave4["n"]),
            "reproduced": bool(
                int(wave4["n"]) == len(conf)
                and math.isclose(float(wave4["ece"]), float(overall["ece_equal_width"]["10"]), rel_tol=1e-9)
            ),
        },
        "manipulation": {
            "status": "not_computed",
            "why": "the committed P0b responses hold no manipulation-call confidence (D097)",
        },
        "overall": overall,
        "per_corpus": per_corpus,
        "cluster_caveat": (
            "iid bootstrap over frames; no gold frame carries a cluster id, so these intervals "
            "are a lower bound on width"
        ),
    }


def _probe_abstention(*, B: int, seed: int) -> dict[str, Any]:
    preds = json.loads((_DATA / "h6_a8_predictions.json").read_text())
    rung1 = json.loads((_DATA / "rung1_distillation.json").read_text())
    floor = float(rung1["target_floor"])
    primary = _load_labels()
    by_label = {lab.frame_id: lab for lab in primary}
    calibration, evaluation = reproduce_gold_split(
        primary, n_calibration=int(rung1["n_calibration_gold"]), n_eval=int(rung1["n_eval_gold"])
    )
    thresholds = (0.0, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99, 0.999)

    def _view(rows: list[dict[str, Any]], reference: dict[str, int]) -> dict[str, Any]:
        conf = [float(r["probe_max_proba"]) for r in rows]
        correct = [int(r["probe_hands_visible"]) == reference[r["frame_id"]] for r in rows]
        view = _calibration_view(conf, correct, B=B, seed=seed, thresholds=thresholds)
        view["floor_search"] = best_coverage_clearing_floor(conf, correct, floor)
        view["target_coverage"] = float(rung1["target_coverage"])
        hit = view["floor_search"]["largest_coverage_with_lower_bound_at_floor"]
        view["optimistic_search_reaches_target_coverage"] = bool(
            hit is not None and float(hit["coverage"]) >= float(rung1["target_coverage"])
        )
        return view

    gold_ref = {fid: int(lab.hands_visible) for fid, lab in by_label.items()}
    eval_ids = {lab.frame_id for lab in evaluation}
    cal_ids = {lab.frame_id for lab in calibration}
    gold_rows = preds["gold"]
    stored = {
        r["frame_id"]: int(r["hands_visible"])
        for r in json.loads((_DATA / "rung1_stored_labels.json").read_text())
        if r.get("hands_visible") is not None
    }
    return {
        "probe": "rung-1 (DINOv2-small features + linear probe), committed weights, not retrained",
        "source": "data/h6_a8_predictions.json",
        "task": "hand_count (ternary)",
        "confidence": "probe max class probability",
        "registered_result": {
            "source": "data/rung1_distillation.json",
            "floor_reached": bool(rung1["floor_reached"]),
            "holds": bool(rung1["holds"]),
        },
        "human_gold_evaluation_half": _view([r for r in gold_rows if r["frame_id"] in eval_ids], gold_ref),
        "human_gold_calibration_half": _view([r for r in gold_rows if r["frame_id"] in cal_ids], gold_ref),
        "human_gold_both_halves": _view(gold_rows, gold_ref),
        "teacher_fidelity_holdout": {
            "reference": "gemini-2.5-flash stored labels (a judge, not ground truth; fidelity, not accuracy)",
            **_view(preds["holdout"], stored),
        },
        "note": (
            "The floor search picks its threshold on the frames it scores, which favours the "
            "probe. The registered H6 result used a held-out split and stands; this view can "
            "only show whether an optimistic re-reading would have changed it."
        ),
    }


# --------------------------------------------------------------------------------------
# Block D: PPI++ printed variance under cluster design effects (D232)
# --------------------------------------------------------------------------------------


def ppi_variance_components(
    table: list[list[int]], unl_pos: int, big_n: int
) -> dict[str, float]:
    """The two terms of the printed PPI++ variance at one observed table.

    This is the arithmetic of `ppi_coverage_posthoc.ppi_from_counts`, with the gold-residual
    and unlabelled-judge terms returned separately. It changes no estimator and inflates no
    term by itself.
    """
    n00, n01, n10, n11 = (float(table[0][0]), float(table[0][1]), float(table[1][0]), float(table[1][1]))
    n = n00 + n01 + n10 + n11
    if n <= 1.0 or big_n <= 1:
        raise ValueError("need at least two gold and two unlabelled frames")
    mean_f = (n10 + n11) / n
    mean_y = (n01 + n11) / n
    var_f = n / (n - 1.0) * mean_f * (1.0 - mean_f)
    cov = n / (n - 1.0) * (n11 / n - mean_f * mean_y)
    lam = min(max(cov / var_f if var_f > 0.0 else 0.0, 0.0), 1.0)
    mean_unl = float(unl_pos) / big_n
    mean_r = (n01 + n10 * (-lam) + n11 * (1.0 - lam)) / n
    mean_r2 = (n01 + n10 * lam**2 + n11 * (1.0 - lam) ** 2) / n
    var_resid = n / (n - 1.0) * max(mean_r2 - mean_r**2, 0.0)
    var_unl = big_n / (big_n - 1.0) * mean_unl * (1.0 - mean_unl)
    gold = var_resid / n
    unl = lam**2 * var_unl / big_n
    total = gold + unl
    return {
        "lambda": lam,
        "gold_variance": gold,
        "unlabelled_variance": unl,
        "printed_variance": total,
        "printed_se": math.sqrt(total),
        "gold_share_of_printed_variance": gold / total if total > 0.0 else 0.0,
        "unlabelled_share_of_printed_variance": unl / total if total > 0.0 else 0.0,
    }


def normal_scale_coverage(se_inflation_ratio: float, z: float = _Z) -> float:
    """Coverage of a fixed `z`-times-printed-SE interval when the estimate is centred normal
    and its true standard error is `se_inflation_ratio` times the printed one.

    This is a variance-only benchmark, not a corrected coverage claim for PPI++.
    """
    if se_inflation_ratio <= 0.0 or not math.isfinite(se_inflation_ratio):
        raise ValueError("se_inflation_ratio must be positive and finite")
    return 2.0 * float(norm.cdf(z / se_inflation_ratio)) - 1.0


def _inflated_variance_view(gold: float, unl: float, gold_deff: float, unl_deff: float) -> dict[str, Any]:
    total = gold + unl
    if total <= 0.0:
        raise ValueError("the printed PPI++ variance is zero")

    def one(dg: float, du: float) -> dict[str, float]:
        inflated = dg * gold + du * unl
        ratio = math.sqrt(inflated / total)
        coverage = normal_scale_coverage(ratio)
        return {
            "gold_deff": dg,
            "unlabelled_deff": du,
            "inflated_variance": inflated,
            "variance_inflation_factor": inflated / total,
            "se_inflation_ratio": ratio,
            "normal_scale_coverage": coverage,
            "nominal_coverage_minus_normal_scale_pp": (ppi_cov.LEVEL - coverage) * 100.0,
        }

    return {
        "printed_variance": total,
        "gold_only": one(gold_deff, 1.0),
        "unlabelled_only": one(1.0, unl_deff),
        "both": one(gold_deff, unl_deff),
    }


def _mc_variance_comparison(normal_row: dict[str, Any], mc_row: dict[str, Any]) -> dict[str, Any]:
    """Set one Monte Carlo clustered-coverage row beside the variance-only benchmark."""
    independent = float(mc_row["coverage_independent_frames"])
    both = float(mc_row["coverage_both_clustered"])
    benchmark = float(normal_row["both"]["normal_scale_coverage"])
    return {
        "coverage_independent_frames_monte_carlo": independent,
        "coverage_both_clustered_monte_carlo": both,
        "monte_carlo_drop_from_clustering": independent - both,
        "variance_only_drop_from_nominal": float(normal_row["both"]["nominal_coverage_minus_normal_scale_pp"]) / 100.0,
        "monte_carlo_both_minus_variance_only_coverage": both - benchmark,
        "variance_only_coverage_minus_monte_carlo_both": benchmark - both,
    }


def _ppi_cluster_variance() -> dict[str, Any]:
    """Variance-only decomposition of the printed PPI++ intervals under the committed
    design-effect sensitivity, reconciled to the Monte Carlo clustered-frame rows.

    No frame is redrawn here. The normal-scale number answers one narrow question: if the
    estimator were centred normal and clustering merely multiplied the two variance terms,
    what coverage would the printed critical value have? Differences between it and the
    committed simulation are evidence about everything that narrow question leaves out;
    they are not a corrected interval and not a verdict.
    """
    tables = ppi_cov.observed_tables()
    d119 = json.loads((_DATA / "ppi_coverage_posthoc.json").read_text())
    profile = json.loads((_DATA / "ppi_coverage_profile_posthoc.json").read_text())
    cluster = json.loads((_DATA / "cluster_posthoc.json").read_text())["evaluation_cluster_sensitivity"]["arms"]
    margins_committed = json.loads((_DATA / "margin_exploratory.json").read_text())
    comparisons = {
        "open_judge_gold_pool": margins_committed["comparisons"],
        "vendor_full_arm": margins_committed["vendor_full_arm"]["comparisons"],
    }
    key = "egocentric-10k_minus_epic-kitchens-100"
    ego, epic = ppi_cov._EGO, ppi_cov._EPIC

    prevalence: dict[str, Any] = {}
    margin_rows_all: list[dict[str, Any]] = []
    prevalence_rows_all: list[dict[str, Any]] = []
    se_diffs: list[float] = []
    scenario_rows: list[dict[str, Any]] = []

    for arm in ppi_cov.JUDGE_ARMS:
        arm_key = ppi_cov._CLUSTER_ARM[arm]
        prevalence[arm] = {}
        for corpus, per_task in tables[arm].items():
            prevalence[arm][corpus] = {}
            for task in ppi_cov.TASKS:
                cell = per_task[task]
                comp = ppi_variance_components(
                    cell["table_judge_by_rater"], cell["unlabelled_judge_positive"], cell["n_unlabelled"]
                )
                committed_se = float(d119["prevalence"][arm][corpus][task]["observed"]["se"])
                se_diff = abs(float(comp["printed_se"]) - committed_se)
                se_diffs.append(se_diff)
                out: dict[str, Any] = {
                    "table_judge_by_rater": cell["table_judge_by_rater"],
                    "n_gold": cell["n_gold"],
                    "n_unlabelled": cell["n_unlabelled"],
                    **comp,
                    "committed_printed_se": committed_se,
                    "abs_diff_from_committed_printed_se": se_diff,
                }
                if corpus == ego:
                    deffs = cluster[arm_key]["egocentric_10k_prevalence"][task]
                    row = _inflated_variance_view(
                        float(comp["gold_variance"]), float(comp["unlabelled_variance"]),
                        float(deffs["model1_ego_deff_gold"]), float(deffs["model1_ego_deff_unl"]),
                    )
                    row["scenario"] = "egocentric_committed_model1"
                    row["mc_comparison"] = {
                        scenario: _mc_variance_comparison(
                            row, profile["gold_clustering"]["arms"][arm][task]["egocentric_10k_prevalence"]["scenarios"][scenario]
                        )
                        for scenario in ("plug_in", "lower_bound")
                    }
                    out["cluster_scenarios"] = {"egocentric_committed_model1": row}
                    prevalence_rows_all.append(row)
                    scenario_rows.append({"kind": "prevalence", **row})
                elif corpus == epic:
                    scenarios: dict[str, Any] = {}
                    prof_rows = profile["gold_clustering"]["arms"][arm][task]["epic_grid"]
                    cl_rows = cluster[arm_key]["egocentric_minus_epic_margin"][task]["model1_epic_k37_grid"]
                    for prof_point, cl_point in zip(prof_rows, cl_rows, strict=True):
                        name = f"epic_k37_{cl_point['scenario']}"
                        row = _inflated_variance_view(
                            float(comp["gold_variance"]), float(comp["unlabelled_variance"]),
                            float(cl_point["epic_deff_gold"]), float(cl_point["epic_deff_unl"]),
                        )
                        row["scenario"] = name
                        row["rho_epic"] = float(cl_point["rho_epic"])
                        row["mc_comparison"] = {
                            scenario: _mc_variance_comparison(row, prof_point["epic_prevalence"][scenario])
                            for scenario in ("plug_in", "lower_bound")
                        }
                        scenarios[name] = row
                        prevalence_rows_all.append(row)
                        scenario_rows.append({"kind": "prevalence", **row})
                    out["cluster_scenarios"] = scenarios
                else:
                    out["cluster_scenarios"] = {
                        "status": "not_computed",
                        "why": "no design effect is committed for Ego4D; the evaluation frames carry no cluster id",
                    }
                prevalence[arm][corpus][task] = out

    margins: dict[str, Any] = {key: {}}
    for arm in ppi_cov.JUDGE_ARMS:
        arm_key = ppi_cov._CLUSTER_ARM[arm]
        margins[key][arm] = {}
        for task in ppi_cov.TASKS:
            parts = {}
            for side, corpus in (("left", ego), ("right", epic)):
                cell = tables[arm][corpus][task]
                parts[side] = ppi_variance_components(
                    cell["table_judge_by_rater"], cell["unlabelled_judge_positive"], cell["n_unlabelled"]
                )
            gold = sum(float(p["gold_variance"]) for p in parts.values())
            unl = sum(float(p["unlabelled_variance"]) for p in parts.values())
            total = gold + unl
            committed_se = float(comparisons[arm][key][task]["se_pp"]) / 100.0
            se_diff = abs(math.sqrt(total) - committed_se)
            se_diffs.append(se_diff)
            base_out: dict[str, Any] = {
                "left_corpus": ego,
                "right_corpus": epic,
                "gold_variance_sum": gold,
                "unlabelled_variance_sum": unl,
                "printed_variance": total,
                "printed_se": math.sqrt(total),
                "gold_share_of_printed_variance": gold / total,
                "unlabelled_share_of_printed_variance": unl / total,
                "committed_printed_se": committed_se,
                "abs_diff_from_committed_printed_se": se_diff,
                "cluster_scenarios": {},
            }
            ego_deffs = cluster[arm_key]["egocentric_10k_prevalence"][task]
            prof_rows = profile["gold_clustering"]["arms"][arm][task]["epic_grid"]
            cl_rows = cluster[arm_key]["egocentric_minus_epic_margin"][task]["model1_epic_k37_grid"]
            for prof_point, cl_point in zip(prof_rows, cl_rows, strict=True):
                name = f"epic_k37_{cl_point['scenario']}"
                combined_gold_deff = (
                    float(ego_deffs["model1_ego_deff_gold"]) * float(parts["left"]["gold_variance"])
                    + float(cl_point["epic_deff_gold"]) * float(parts["right"]["gold_variance"])
                ) / gold
                combined_unl_deff = (
                    float(ego_deffs["model1_ego_deff_unl"]) * float(parts["left"]["unlabelled_variance"])
                    + float(cl_point["epic_deff_unl"]) * float(parts["right"]["unlabelled_variance"])
                ) / unl
                row = _inflated_variance_view(gold, unl, combined_gold_deff, combined_unl_deff)
                row["scenario"] = name
                row["rho_epic"] = float(cl_point["rho_epic"])
                row["component_weighted_design_effects"] = {
                    "gold": combined_gold_deff,
                    "unlabelled": combined_unl_deff,
                }
                row["mc_comparison"] = {
                    scenario: _mc_variance_comparison(row, prof_point["margin"][scenario])
                    for scenario in ("plug_in", "lower_bound")
                }
                base_out["cluster_scenarios"][name] = row
                margin_rows_all.append(row)
                scenario_rows.append({"kind": "margin", **row})
            margins[key][arm][task] = base_out

    mc_comparisons = [
        comp
        for row in scenario_rows
        for comp in row["mc_comparison"].values()
    ]
    summary = {
        "n_prevalence_cells": sum(
            1 for arm in prevalence.values() for corpus in arm.values() for _task in corpus.values()
        ),
        "n_prevalence_cluster_scenario_rows": len(prevalence_rows_all),
        "n_margin_cluster_scenario_rows": len(margin_rows_all),
        "max_abs_diff_from_committed_printed_se": max(se_diffs),
        "max_se_inflation_ratio_prevalence": max(r["both"]["se_inflation_ratio"] for r in prevalence_rows_all),
        "max_se_inflation_ratio_margin": max(r["both"]["se_inflation_ratio"] for r in margin_rows_all),
        "min_normal_scale_coverage_prevalence": min(r["both"]["normal_scale_coverage"] for r in prevalence_rows_all),
        "min_normal_scale_coverage_margin": min(r["both"]["normal_scale_coverage"] for r in margin_rows_all),
        "min_monte_carlo_coverage_both_clustered_compared": min(c["coverage_both_clustered_monte_carlo"] for c in mc_comparisons),
        "max_monte_carlo_drop_from_clustering": max(c["monte_carlo_drop_from_clustering"] for c in mc_comparisons),
        "max_variance_only_coverage_minus_monte_carlo_both": max(c["variance_only_coverage_minus_monte_carlo_both"] for c in mc_comparisons),
        "min_variance_only_coverage_minus_monte_carlo_both": min(c["variance_only_coverage_minus_monte_carlo_both"] for c in mc_comparisons),
    }

    dependence = json.loads((_DATA / "judge_error_dependence_posthoc.json").read_text())
    overcalls = {
        task: dependence["error_dependence"][task]["overcall_frames"]
        for task in ("hand_ge1", "manipulation")
    }
    return {
        "what": (
            "PPI++ printed variance split into its gold and unlabelled terms, inflated by the committed "
            "cluster design-effect sensitivity, with a normal-scale coverage benchmark and the committed "
            "Monte Carlo clustered-frame coverage beside it"
        ),
        "level": ppi_cov.LEVEL,
        "z": _Z,
        "inputs_read_not_written": [
            "data/ppi_coverage_posthoc.json",
            "data/ppi_coverage_profile_posthoc.json",
            "data/cluster_posthoc.json",
            "data/margin_exploratory.json",
            "data/judge_error_dependence_posthoc.json",
        ],
        "model": (
            "true variance = gold_deff * gold term + unlabelled_deff * unlabelled term; the interval keeps the "
            "printed independent-frame standard error; normal-scale coverage is 2*Phi(z/se_inflation_ratio)-1 "
            "for a centred normal estimate"
        ),
        "not_a_correction": (
            "The normal-scale figure is exact only inside that narrow variance-only model. It does not include "
            "small-sample discreteness, empty gold cells, estimation of lambda, bias, dependence between gold and "
            "unlabelled frames, or the shape of real clusters. Ego4D is absent because no design effect is "
            "committed for it. No interval is corrected and no registered verdict is re-decided."
        ),
        "summary": summary,
        "prevalence": prevalence,
        "margins": margins,
        "judge_agreement_upper_bound": {
            "what": (
                "The vendor's stored labels and the live open judge are not two independent opinions. Agreement "
                "between them is therefore an upper bound on judge reliability, not a measurement of it. These "
                "counts are copied so the boundary is visible beside the interval audit; they decide nothing."
            ),
            "source": "data/judge_error_dependence_posthoc.json",
            "overcall_frames": overcalls,
            "exact_tests_below_alpha": dependence["summary"]["exact_tests_below_alpha"],
            "exact_tests_not_below_alpha": dependence["summary"]["exact_tests_not_below_alpha"],
        },
        "registered_posthoc_boundary": {
            "registered_records_read_not_written": [
                "data/e2_full_n10000.json",
                "data/e5_full_n2000.json",
                "data/h2_design_effect.S10k-U.json",
                "data/h2_design_effect.S10k-S.json",
                "data/rung1_distillation.json",
                "data/wave4_analysis.json",
            ],
            "boundary_statement": (
                "Registered hypotheses and verdicts stay in their frozen or locked records. This block is a "
                "post-hoc sensitivity audit built from committed artifacts; it is evidence about fragility, "
                "not a replacement estimand, correction, registration or verdict."
            ),
        },
    }


def run(*, B: int = CLUSTER_BOOTSTRAP_B, seed: int = CLUSTER_BOOTSTRAP_SEED) -> dict[str, Any]:
    payload = {
        "decision": "D108",
        "extended_by": "D232",
        "status": "post_hoc_exploratory",
        "B": B,
        "seed": seed,
        "clustering": _clustering(),
        "ppi_cluster_variance": _ppi_cluster_variance(),
        "prompt_variants": _prompt_variants(),
        "abstention_calibration": {
            "judge_non_response": _non_response(),
            "selective_prevalence_raw_corpus": _selective_prevalence(),
            "judge_hand_count_calibration": _judge_calibration(B=B, seed=seed),
            "probe_abstention": _probe_abstention(B=B, seed=seed),
        },
    }
    canonical: dict[str, Any] = canonicalise(payload)
    return canonical


def render(payload: dict[str, Any]) -> str:
    return json.dumps(canonicalise(payload), indent=2, allow_nan=False) + "\n"


# --------------------------------------------------------------------------------------
# Generated report: every number below is formatted from the payload, none is typed.
# --------------------------------------------------------------------------------------


def _pct(x: float | None, digits: int = 2) -> str:
    return "n/a" if x is None else f"{x * 100:.{digits}f}"


def _num(x: float | None, digits: int = 2) -> str:
    return "n/a" if x is None else f"{x:.{digits}f}"


def _ci_pct(ci: dict[str, Any] | None, digits: int = 2) -> str:
    return "n/a" if ci is None else f"{ci['lo'] * 100:.{digits}f} to {ci['hi'] * 100:.{digits}f}"


def _ci_pp(ci: dict[str, Any], digits: int = 2) -> str:
    return f"{ci['lo']:.{digits}f} to {ci['hi']:.{digits}f}"


def _yes(flag: bool) -> str:
    return "yes" if flag else "no"


def render_report(p: dict[str, Any]) -> str:
    out: list[str] = []
    w = out.append
    w("# Uncertainty and sensitivity views")
    w("")
    w(
        "<!-- GENERATED by scripts/uncertainty_sensitivity.py from data/uncertainty_sensitivity.json. "
        "Do not edit: run `make uncertainty`. -->"
    )
    w("")
    w(
        f"Post hoc and exploratory (`docs/DECISIONS.md` D108, extended by {p['extended_by']}). Nothing here re-decides a registered "
        "hypothesis; each table is a sensitivity view of a number that is already committed. "
        "Every figure is formatted from `data/uncertainty_sensitivity.json`, which "
        "`scripts/uncertainty_sensitivity.py` computes from committed artifacts with no judge call."
    )
    w("")
    w("## 1. Clustering: three estimators of the same design effect")
    w("")
    w(
        "Raw-corpus draws only (the evaluation release has no cluster ids). `boot` is the committed "
        "cluster bootstrap (`data/h2_design_effect.*.json`); `lin` is the Taylor-linearised "
        "cluster-robust variance; `jack` is the delete-one-cluster jackknife. `n_eff` is the "
        "sample size an independent draw would need for the same variance (from `lin`)."
    )
    w("")
    thresholds = {t["h2_threshold"] for a in p["clustering"]["arms"].values() for t in a["tasks"].values()}
    if len(thresholds) != 1:
        raise ValueError(f"the draws disagree on the H2 threshold: {sorted(thresholds)}")
    h2_bar = _num(thresholds.pop(), 0)
    # The last column once read "H2 threshold reached by any", beside factory design effects
    # that do exceed the threshold: "any" of what was left to the reader (D120). It is the
    # worker level only, which is the level H2 registers.
    w(
        f"The last column compares the three worker-level estimates with the registered H2 threshold "
        f"(a design effect of at least {h2_bar}, over worker id). The factory columns are post hoc and "
        f"are not part of that comparison, whatever their size."
    )
    w("")
    w(
        "| draw | task | rate % | worker deff boot | lin | jack | worker n_eff | factory deff lin | jack "
        f"| factory n_eff | worker deff ≥ {h2_bar} (H2) on any of boot, lin, jack |"
    )
    w("|---|---|---|---|---|---|---|---|---|---|---|")
    for arm, a in p["clustering"]["arms"].items():
        for task, t in a["tasks"].items():
            w(
                f"| {arm} | {task} | {_pct(t['worker']['point_estimate'])} "
                f"| {_num(t['committed_worker_bootstrap']['design_effect'])} "
                f"| {_num(t['worker']['deff_linearised'])} | {_num(t['worker']['deff_jackknife'])} "
                f"| {t['worker']['n_effective']:.0f} "
                f"| {_num(t['factory']['deff_linearised'])} | {_num(t['factory']['deff_jackknife'])} "
                f"| {t['factory']['n_effective']:.0f} "
                f"| {_yes(t['worker_deff_reaches_h2_threshold_any_estimator'])} |"
            )
    w("")
    w("Intervals (percent) and how far a single cluster moves the estimate (percentage points):")
    w("")
    w("| draw | task | worker jackknife t CI | factory jackknife t CI | max shift, one worker | max shift, one factory (frames) |")
    w("|---|---|---|---|---|---|")
    for arm, a in p["clustering"]["arms"].items():
        for task, t in a["tasks"].items():
            lw, lf = t["worker"]["leave_one_cluster_out"], t["factory"]["leave_one_cluster_out"]
            w(
                f"| {arm} | {task} | {_ci_pct(t['worker']['ci_jackknife_t'])} "
                f"| {_ci_pct(t['factory']['ci_jackknife_t'])} "
                f"| {lw['most_influential_shift_pp']:+.3f} "
                f"| {lf['most_influential_shift_pp']:+.3f} ({lf['most_influential_cluster']}, {lf['most_influential_cluster_size']}) |"
            )
    w("")
    w("Stratified minus uniform draw (percentage points), with 95% intervals at each level:")
    w("")
    w("| task | S10k-S minus S10k-U | iid CI | worker CI | factory CI | excludes zero (iid / worker / factory) |")
    w("|---|---|---|---|---|---|")
    for task, t in p["clustering"]["draw_design_sensitivity"]["tasks"].items():
        w(
            f"| {task} | {t['stratified_minus_uniform_pp']:+.2f} | {_ci_pp(t['iid']['ci_pp'])} "
            f"| {_ci_pp(t['worker']['ci_pp'])} | {_ci_pp(t['factory']['ci_pp'])} "
            f"| {_yes(t['iid']['excludes_zero'])} / {_yes(t['worker']['excludes_zero'])} / {_yes(t['factory']['excludes_zero'])} |"
        )
    w("")
    w(p["clustering"]["draw_design_sensitivity"]["what"])
    w("")

    pv = p["prompt_variants"]
    w("## 2. Prompt variants: bounds, because per-frame sweep answers were not committed")
    w("")
    w(pv["why_bounds_not_estimates"])
    w("")
    deff = pv["cluster_caveat"]["applied_design_effect"]
    w(
        f"{pv['cluster_caveat']['what']} Applied here: {_num(deff['design_effect'])} "
        f"({deff['arm']}, {deff['task']})."
    )
    w("")
    for name in ("hand_count", "manipulation"):
        fam = pv["sweep"][name]
        inst = fam["per_frame_instability"]
        w(f"### Sweep, {name} (n = {fam['n_frames']})")
        w("")
        w("| variant | k | rate % | Wilson 95% |")
        w("|---|---|---|---|")
        for v, b in fam["variants"].items():
            w(f"| {v} | {b['k']} | {_pct(b['rate'])} | {_ci_pct(b['wilson'])} |")
        w("")
        w(
            f"Frames on which the variants did not all agree: {inst['k']} of {inst['n']} "
            f"({_pct(inst['rate'])}%, Wilson {_ci_pct(inst['wilson'])}). "
            f"Observed spread {_num(fam['observed_spread_pp'])} pp; family-wise conservative upper bound "
            f"{_num(fam['spread_upper_bound_familywise_pp'])} pp "
            f"({_num(fam['spread_upper_bound_familywise_deff_inflated_pp'])} pp with the design effect applied), "
            f"over {fam['n_pairwise_contrasts']} pairwise contrasts. "
            f"Any contrast distinguishable from zero family-wise: "
            f"{_yes(fam['any_contrast_distinguishable_from_zero_familywise'])}."
        )
        w("")
        w("| contrast | diff pp | conservative 95% CI | narrowest 95% CI | family-wise conservative CI | excludes zero |")
        w("|---|---|---|---|---|---|")
        for cname, c in fam["pairwise_contrasts"].items():
            w(
                f"| {cname} | {c['diff_pp']:+.2f} | {_ci_pp(c['ci_conservative_pp'])} "
                f"| {_ci_pp(c['ci_narrowest_pp'])} | {_ci_pp(c['ci_conservative_familywise_pp'])} "
                f"| {_yes(c['familywise_conservative_ci_excludes_zero'])} |"
            )
        w("")
    h3 = pv["sweep"]["H3_sensitivity"]
    w("### What this does to H3's committed verdicts")
    w("")
    w("| committed verdict | threshold pp | observed pp | upper bound pp | with design effect pp | bound stays below threshold |")
    w("|---|---|---|---|---|---|")
    w(
        f"| manipulation spread at least threshold: {_yes(h3['committed_manipulation_spread_at_least_5pp'])} "
        f"| {_num(h3['manipulation_spread_threshold_pp'], 0)} | {_num(h3['manipulation_spread_observed_pp'])} "
        f"| {_num(h3['manipulation_spread_upper_bound_pp'])} | {_num(h3['manipulation_spread_upper_bound_deff_inflated_pp'])} "
        f"| {_yes(h3['manipulation_spread_upper_bound_below_threshold'])} |"
    )
    w(
        f"| glove variant moves hand count by at least threshold: {_yes(h3['committed_p3_glove_moves_hand_count_by_at_least_2pp'])} "
        f"| {_num(h3['glove_shift_threshold_pp'], 0)} | {_num(abs(h3['glove_shift_observed_pp']))} "
        f"| {_num(h3['glove_abs_shift_upper_bound_pp'])} | {_num(h3['glove_abs_shift_upper_bound_deff_inflated_pp'])} "
        f"| {_yes(h3['glove_abs_shift_upper_bound_below_threshold'])} |"
    )
    w("")
    so = h3["spread_ordering"]
    w(
        f"Committed: manipulation spread exceeds hand-count spread: "
        f"{_yes(so['committed_manipulation_spread_exceeds_hand_count_spread'])}. "
        f"Manipulation's observed spread exceeds the upper bound on the hand-count spread: "
        f"{_yes(so['manipulation_observed_spread_exceeds_hand_count_upper_bound'])} ({so['note']})."
    )
    w("")
    pair = pv["p0a_vs_p0b"]
    w(f"### P0a against P0b (n = {pair['n_paired_assumed']})")
    w("")
    w(pair["note"])
    w("")
    w("| rate | P0a minus P0b pp | narrowest 95% CI | conservative 95% CI | conservative CI excludes zero |")
    w("|---|---|---|---|---|")
    for key, r in pair["rates"].items():
        b = r["paired_bounds"]
        w(
            f"| {key} | {b['diff_pp']:+.2f} | {_ci_pp(b['ci_narrowest_pp'])} | {_ci_pp(b['ci_conservative_pp'])} "
            f"| {_yes(r['conservative_ci_excludes_zero'])} |"
        )
    w("")

    ac = p["abstention_calibration"]
    w("## 3. Abstention and calibration")
    w("")
    w("### Judge non-response, with worst-case bounds")
    w("")
    w("Rates in percent. `all 0` / `all 1`: the rate if every unanswered frame had been a negative / a positive.")
    w("")
    w("| arm | unanswered | of | task | answered only | all 0 | all 1 | bound width pp |")
    w("|---|---|---|---|---|---|---|---|")
    for arm, a in ac["judge_non_response"].items():
        for task, b in a["bounds"].items():
            w(
                f"| {arm} | {a['n_missing']} | {a['n_total']} | {task} | {_pct(b['answered_only'])} "
                f"| {_pct(b['all_missing_negative'])} | {_pct(b['all_missing_positive'])} | {_num(b['width_pp'], 3)} |"
            )
    w("")
    sp = ac["selective_prevalence_raw_corpus"]
    w("### Raw-corpus hand rates with low-confidence answers withheld")
    w("")
    w(sp["what"])
    w("")
    w("| draw | threshold | withheld | withheld % (worker CI) | hand_ge1 % (shift pp) | hand_eq2 % (shift pp) |")
    w("|---|---|---|---|---|---|")
    for arm, a in sp["arms"].items():
        for g in a["by_threshold"]:
            w(
                f"| {arm} | {g['threshold']} | {g['n_abstained']} "
                f"| {_pct(g['abstention_rate'])} ({_ci_pct(g['abstention_rate_worker_ci'])}) "
                f"| {_pct(g['hand_ge1']['rate_among_answered'])} ({g['hand_ge1']['shift_vs_no_abstention_pp']:+.2f}) "
                f"| {_pct(g['hand_eq2']['rate_among_answered'])} ({g['hand_eq2']['shift_vs_no_abstention_pp']:+.2f}) |"
            )
    w("")
    jc = ac["judge_hand_count_calibration"]
    w("### Judge hand-count confidence against human gold")
    w("")
    ce = jc["committed_ece"]
    w(
        f"Committed ECE ({ce['source']}): {_num(ce['ece'], 4)} at n = {ce['n']}; reproduced here: "
        f"{_yes(ce['reproduced'])}. Manipulation: {jc['manipulation']['why']}. {jc['cluster_caveat'].capitalize()}."
    )
    w("")
    w("| subset | n | accuracy % (Wilson) | mean confidence % | gap pp (bootstrap CI) | ECE 10 bins (bootstrap CI) | Brier | Brier of base rate | AUROC (bootstrap CI) | errors at confidence >= 0.99 |")
    w("|---|---|---|---|---|---|---|---|---|---|")
    for name, v in [("all", jc["overall"]), *jc["per_corpus"].items()]:
        auc = (
            "n/a"
            if v["auroc_confidence_detects_correctness"] is None
            else f"{_num(v['auroc_confidence_detects_correctness'])} ({_num(v['auroc_bootstrap_ci']['lo'])} to {_num(v['auroc_bootstrap_ci']['hi'])})"
        )
        w(
            f"| {name} | {v['n']} | {_pct(v['accuracy'])} ({_ci_pct(v['accuracy_wilson'])}) | {_pct(v['mean_confidence'])} "
            f"| {_pct(v['overconfidence_gap'])} ({_ci_pct(v['overconfidence_gap_bootstrap_ci'])}) "
            f"| {_num(v['ece_10_equal_width_bootstrap_ci']['lo'], 3)} to {_num(v['ece_10_equal_width_bootstrap_ci']['hi'], 3)} "
            f"| {_num(v['brier'], 4)} | {_num(v['brier_of_constant_base_rate'], 4)} | {auc} "
            f"| {v['n_errors_at_confidence_ge_0_99']} of {v['n_errors']} |"
        )
    w("")
    o = jc["overall"]
    w(
        "ECE by binning, all frames: equal-width "
        + ", ".join(f"{b} bins {_num(x, 4)}" for b, x in o["ece_equal_width"].items())
        + "; equal-mass "
        + ", ".join(f"{b} bins {_num(x, 4)}" for b, x in o["ece_equal_mass"].items())
        + ". Equal-mass ECE equals the overconfidence gap whenever every bin is overconfident, "
        "so it cannot fall below the gap by re-binning."
    )
    w("")
    w("Risk-coverage, all frames (answer only at or above the threshold):")
    w("")
    w("| threshold | answered | coverage % | accuracy on answered % (Wilson) |")
    w("|---|---|---|---|")
    for r in o["risk_coverage"]:
        w(
            f"| {r['threshold']} | {r['n_answered']} | {_pct(r['coverage'])} "
            f"| {_pct(r['selective_accuracy'])} ({_ci_pct(r['selective_accuracy_wilson'])}) |"
        )
    w("")
    pa = ac["probe_abstention"]
    w("### Rung-1 probe: abstention against the registered floor")
    w("")
    reg = pa["registered_result"]
    w(
        f"{pa['probe']}. Registered result ({reg['source']}): floor reached {_yes(reg['floor_reached'])}, "
        f"H6 holds {_yes(reg['holds'])}. {pa['note']}"
    )
    w("")
    w("| subset | n | accuracy % (Wilson) | ECE 10 bins | AUROC | best coverage % with lower bound at floor | best coverage % with point accuracy at floor | optimistic search reaches target coverage |")
    w("|---|---|---|---|---|---|---|---|")
    for name in ("human_gold_evaluation_half", "human_gold_calibration_half", "human_gold_both_halves", "teacher_fidelity_holdout"):
        v = pa[name]
        fs = v["floor_search"]
        lb, pt = fs["largest_coverage_with_lower_bound_at_floor"], fs["largest_coverage_with_point_accuracy_at_floor"]
        w(
            f"| {name} | {v['n']} | {_pct(v['accuracy'])} ({_ci_pct(v['accuracy_wilson'])}) "
            f"| {_num(v['ece_equal_width']['10'], 3)} | {_num(v['auroc_confidence_detects_correctness'])} "
            f"| {'none' if lb is None else _pct(lb['coverage'])} | {'none' if pt is None else _pct(pt['coverage'])} "
            f"| {_yes(v['optimistic_search_reaches_target_coverage'])} |"
        )
    w("")
    ev = pa["human_gold_evaluation_half"]
    w(
        f"Floor {_num(ev['floor_search']['floor'])}, target coverage {_pct(ev['target_coverage'], 0)}%. "
        "The teacher-fidelity row scores agreement with a judge's stored labels, not accuracy."
    )
    w("")

    pv2 = p["ppi_cluster_variance"]
    w("## 4. PPI++ intervals: variance-only cluster decomposition")
    w("")
    w(
        f"{pv2['what']}. The model is: {pv2['model']}. "
        f"{pv2['not_a_correction']}"
    )
    w("")
    s = pv2["summary"]
    w(
        f"The largest standard-error inflation is {_num(s['max_se_inflation_ratio_prevalence'])} for a prevalence row "
        f"and {_num(s['max_se_inflation_ratio_margin'])} for the Egocentric-10K-minus-EPIC margin. The lowest "
        f"variance-only coverage is {_pct(s['min_normal_scale_coverage_prevalence'])}% (prevalence) and "
        f"{_pct(s['min_normal_scale_coverage_margin'])}% (margin). Across the plug-in and lower-bound "
        f"population comparisons carried in the artifact, the lowest committed Monte Carlo coverage is "
        f"{_pct(s['min_monte_carlo_coverage_both_clustered_compared'])}%; the largest amount by "
        f"which that Monte Carlo coverage sits below the variance-only benchmark is "
        f"{_pct(s['max_variance_only_coverage_minus_monte_carlo_both'])} pp."
    )
    w("")
    w("`MC` is the committed clustered-frame simulation. The tables show the plug-in population; the JSON also carries the more pessimistic lower-bound population. `benchmark - MC` is positive where the simulation covers less than the narrow variance-only model; it is not a measure of error in either calculation.")
    w("")
    w("| arm | corpus | task | cluster scenario | gold share of printed variance % | unlabelled deff | SE inflation | variance-only coverage % | MC both clustered % | benchmark - MC pp |")
    w("|---|---|---|---|---|---|---|---|---|---|")
    for arm, by_corpus in pv2["prevalence"].items():
        for corpus, by_task in by_corpus.items():
            for task, cell in by_task.items():
                scenarios = cell["cluster_scenarios"]
                if "status" in scenarios:
                    continue
                for scenario, row in scenarios.items():
                    mc = row["mc_comparison"]["plug_in"]
                    w(
                        f"| {arm} | {corpus} | {task} | {scenario} | {_pct(cell['gold_share_of_printed_variance'])} "
                        f"| {_num(row['both']['unlabelled_deff'])} | {_num(row['both']['se_inflation_ratio'], 3)} "
                        f"| {_pct(row['both']['normal_scale_coverage'])} | {_pct(mc['coverage_both_clustered_monte_carlo'])} "
                        f"| {mc['variance_only_coverage_minus_monte_carlo_both'] * 100:+.2f} |"
                    )
    w("")
    w("Egocentric-10K minus EPIC-KITCHENS-100, same columns; the design effects are weighted by each corpus's contribution to the summed gold and unlabelled variance terms:")
    w("")
    w("| arm | task | cluster scenario | gold share % | weighted unlabelled deff | SE inflation | variance-only coverage % | MC both clustered % | benchmark - MC pp |")
    w("|---|---|---|---|---|---|---|---|---|")
    margin_block = pv2["margins"]["egocentric-10k_minus_epic-kitchens-100"]
    for arm, by_task in margin_block.items():
        for task, cell in by_task.items():
            for scenario, row in cell["cluster_scenarios"].items():
                mc = row["mc_comparison"]["plug_in"]
                w(
                    f"| {arm} | {task} | {scenario} | {_pct(cell['gold_share_of_printed_variance'])} "
                    f"| {_num(row['component_weighted_design_effects']['unlabelled'])} | {_num(row['both']['se_inflation_ratio'], 3)} "
                    f"| {_pct(row['both']['normal_scale_coverage'])} | {_pct(mc['coverage_both_clustered_monte_carlo'])} "
                    f"| {mc['variance_only_coverage_minus_monte_carlo_both'] * 100:+.2f} |"
                )
    w("")
    w("Ego4D has no row: no design effect is committed for it, and the evaluation frames carry no cluster id. The variance-only rows are therefore a sensitivity surface, not a measurement of the evaluation release's actual clustering.")
    w("")

    w("## 5. Registered/post-hoc boundary and judge agreement")
    w("")
    boundary = pv2["registered_posthoc_boundary"]
    w(boundary["boundary_statement"])
    w("")
    w("Registered records read, not written:")
    w("")
    for source in boundary["registered_records_read_not_written"]:
        w(f"- `{source}`")
    w("")
    jag = pv2["judge_agreement_upper_bound"]
    w(jag["what"])
    w("")
    w("| task | shared over-calls | vendor over-calls | open-judge over-calls | distinct over-call frames |")
    w("|---|---|---|---|---|")
    for task, row in jag["overcall_frames"].items():
        w(f"| {task} | {row['shared']} | {row['vendor']} | {row['open']} | {row['distinct']} |")
    w("")
    w(
        f"The dependence artifact lists {len(jag['exact_tests_below_alpha'])} exact tests below alpha and "
        f"{len(jag['exact_tests_not_below_alpha'])} not below alpha in its own post-hoc analysis. This report does not "
        "turn that mixture into a verdict about judge independence; it keeps the upper-bound meaning of agreement explicit."
    )
    w("")
    return "\n".join(out)


def main() -> int:
    payload = run()
    _OUT_PATH.write_text(render(payload))
    _REPORT_PATH.write_text(render_report(payload))
    print(f"wrote {_OUT_PATH.relative_to(_ROOT)}")
    print(f"wrote {_REPORT_PATH.relative_to(_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
