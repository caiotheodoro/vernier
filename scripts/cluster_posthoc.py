"""Post-hoc cluster and error-direction analyses for paper v2 (`docs/DECISIONS.md` D091).

Reads only committed artifacts under `data/` and `space/public/data/frames.json`; makes zero
network or API calls and modifies no registered artifact (`data/wave4_analysis.json`,
`data/h2_design_effect.*.json`, `data/margin_exploratory.json`, `MEASUREMENT_CARD.json`).

Computes three blocks specified in D091 before this script was run:
- `raw_corpus_clustering`: exact unequal-cluster one-way ANOVA ICC (`worker_id`), Kish's
  unequal-cluster factor `m_tilde`, and factory-level cluster-bootstrap CIs / design effects
  (`factory_id`, B=10,000, seed 777) on `S10k-U` and `S10k-S`.
- `evaluation_cluster_sensitivity`: post-hoc cluster-sensitivity bounds for the evaluation-arm
  PPI++ intervals, comparative margins, and gold-set sizing (both vendor 9,800-frame stored arm
  and open-judge 200-frame arm), because Build AI's evaluation parquets ship bare UUID4
  `frame_id`s with no cluster identifier (F9), preventing direct Cluster-Robust PPI++
  (Broska & Howes, 2026, arXiv:2610.09601).
- `error_direction_both_judges`: exact counts, Wilson 95% CIs, two-sided Fisher's exact
  p-values, batch/pace sensitivity subsets, per-corpus cells, and rubric edge-case tag counts
  for both `gemini-2.5-flash` (vendor, stored) and `Qwen3-VL` (open, live).

Regeneration is byte-stable across the Python versions the project runs on. Two things make it
so. `anova_icc` accumulates with `math.fsum`, which is exactly rounded, where the builtin
`sum()` on floats changed to compensated summation in Python 3.12 and gave a different last
digit either side of that release. And every float is written at `_SIG_DIGITS` significant
digits (`canonicalise`), because the variance components this script imports from
`scripts/margin_analysis.py` still carry that last-digit drift (about 1e-16 to 1e-13 relative,
measured between 3.11 and 3.13) and it must not reach the file. Rounding is applied once, to
the finished payload; no intermediate value is rounded, and integers, booleans and strings are
left alone. `tests/test_cluster_posthoc.py` asserts the committed file equals a fresh run
byte for byte.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import Any

from scipy.stats import fisher_exact, norm

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

from h2_design_effect import HEADLINE_TASKS, cluster_size_summary, outcomes_from_responses  # noqa: E402
from margin_analysis import (  # noqa: E402
    _COMPARISONS,
    _CORPUS_NAME,
    _PUBLISHED,
    _SAMPLES,
    _gold_needed_to_exclude,
    _load_judged,
    _load_labels,
    _variance_components,
    _vendor_full_arm,
)

from vernier.estimation.bootstrap import (  # noqa: E402
    CLUSTER_BOOTSTRAP_B,
    CLUSTER_BOOTSTRAP_SEED,
    cluster_bootstrap_ci,
    design_effect,
)
from vernier.models import FrameRef, JudgeResponse  # noqa: E402
from vernier.sampling.membership import load_membership  # noqa: E402

_DATA = _ROOT / "data"
_FRAMES_PATH = _ROOT / "space" / "public" / "data" / "frames.json"
_OUT_PATH = _DATA / "cluster_posthoc.json"
_Z = float(norm.ppf(0.975))
_EPIC_PARTICIPANTS = 37
_EPIC_ICC_GRID = (0.02, 0.10)
_TASK_TO_H2 = {"hand_count": "hand_ge1", "manipulation": "active_manipulation"}
# Significant digits every float is written at. Ten is five or more digits past anything a
# document quotes from this file, and three past the largest cross-interpreter drift measured
# (6.6e-14 relative), so the written value does not depend on the interpreter.
_SIG_DIGITS = 10


def canonicalise(value: Any) -> Any:
    """`value` with every float rounded to `_SIG_DIGITS` significant digits, recursively.

    Idempotent. Integers, booleans, strings and `None` pass through unchanged, as do key order
    and list order. Non-finite floats are rejected: the artifact is strict JSON.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"non-finite float in the post-hoc payload: {value!r}")
        # `+ 0.0` turns a rounded -0.0 into 0.0, so the sign of a zero cannot differ between runs.
        return float(f"{value:.{_SIG_DIGITS}g}") + 0.0
    if isinstance(value, dict):
        return {k: canonicalise(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [canonicalise(v) for v in value]
    return value


def render(payload: dict[str, Any]) -> str:
    """The exact text of `data/cluster_posthoc.json` for `payload`."""
    return json.dumps(canonicalise(payload), indent=2, allow_nan=False) + "\n"


def anova_icc(values: list[float], cluster_ids: list[str]) -> dict[str, float]:
    """Exact one-way random-effects ANOVA intra-cluster correlation for unequal cluster sizes.

    Uses the standard unequal-cluster effective size:
        m0 = (1 / (K - 1)) * (N - sum(m_i^2) / N)
        rho = (MSB - MSW) / (MSB + (m0 - 1) * MSW)
    and also reports Kish's unequal-cluster factor m_tilde = sum(m_i^2) / N and the analytic
    design effect 1 + (m_tilde - 1) * rho.
    """
    if len(values) != len(cluster_ids):
        raise ValueError("values and cluster_ids must have the same length")
    n_total = len(values)
    if n_total < 2:
        raise ValueError("need at least two observations")

    groups: dict[str, list[float]] = {}
    for v, cid in zip(values, cluster_ids, strict=True):
        groups.setdefault(cid, []).append(float(v))

    k = len(groups)
    if k < 2:
        return {
            "icc": 0.0,
            "m_bar": float(n_total),
            "m0": float(n_total),
            "m_tilde": float(n_total),
            "cv_cluster_size": 0.0,
            "sum_p_sq": 1.0,
            "deff_analytic": 1.0,
        }

    # math.fsum, not sum() or `+=`: fsum is exactly rounded on every interpreter, while float
    # sum() became compensated in Python 3.12 and moved the last digit of the ICC across versions.
    grand_mean = math.fsum(values) / n_total
    ssb_terms: list[float] = []
    ssw_terms: list[float] = []
    sum_m_sq = 0
    for grp in groups.values():
        m_i = len(grp)
        sum_m_sq += m_i * m_i
        mean_i = math.fsum(grp) / m_i
        ssb_terms.append(m_i * (mean_i - grand_mean) ** 2)
        ssw_terms.extend((x - mean_i) ** 2 for x in grp)
    ssb = math.fsum(ssb_terms)
    ssw = math.fsum(ssw_terms)

    m_bar = n_total / k
    m_tilde = sum_m_sq / n_total
    m0 = (n_total - m_tilde) / (k - 1)
    cv_sq = max(0.0, m_tilde / m_bar - 1.0)
    sum_p_sq = sum_m_sq / (n_total * n_total)

    if n_total == k:
        # All clusters are singletons: within-cluster variance is unidentifiable (0 df).
        icc = 0.0
    else:
        msb = ssb / (k - 1)
        msw = ssw / (n_total - k)
        denom = msb + (m0 - 1.0) * msw
        icc = 0.0 if denom == 0.0 else (msb - msw) / denom

    deff_analytic = 1.0 + (m_tilde - 1.0) * max(0.0, icc)
    return {
        "icc": float(icc),
        "m_bar": float(m_bar),
        "m0": float(m0),
        "m_tilde": float(m_tilde),
        "cv_cluster_size": float(math.sqrt(cv_sq)),
        "sum_p_sq": float(sum_p_sq),
        "deff_analytic": float(deff_analytic),
    }


def wilson_ci(k: int, n: int) -> dict[str, float]:
    """95% Wilson score interval for a binomial proportion, reported in percent."""
    if n <= 0:
        return {"rate_pct": 0.0, "lo_pct": 0.0, "hi_pct": 0.0}
    p = k / n
    z2 = _Z * _Z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = _Z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n) / denom
    return {
        "rate_pct": p * 100.0,
        "lo_pct": max(0.0, center - half) * 100.0,
        "hi_pct": min(1.0, center + half) * 100.0,
    }


def expected_m_tilde(n: int, sum_p_sq: float) -> float:
    """Expected Kish cluster factor E[sum m_i^2] / n under multinomial sampling of n units."""
    if n <= 1:
        return 1.0
    return 1.0 + (n - 1) * sum_p_sq


def gold_cluster_factor(n: int, sum_p_sq: float, rho: float) -> float:
    """Model 1 design effect on a gold sample of `n` frames: `1 + (m_tilde(n) - 1) * rho`.

    `expected_m_tilde(n, sum_p_sq) - 1` is `(n - 1) * sum_p_sq`, so the factor grows linearly
    in `n`: more frames over the same population of workers means more frames per worker.
    """
    return 1.0 + (expected_m_tilde(n, sum_p_sq) - 1.0) * max(0.0, rho)


def model1_margin_variance(
    n: int,
    *,
    ego_resid_var: float,
    rho_ego: float,
    ego_sum_p_sq: float,
    epic_resid_var: float,
    rho_epic: float,
    epic_sum_p_sq: float,
    unl_floor: float,
) -> float:
    """Model 1 variance of the margin with `n` gold frames per arm.

        Var(n) = deff_ego_gold(n) * ego_resid_var / n
                 + deff_epic_gold(n) * epic_resid_var / n
                 + unl_floor

    with `deff_arm_gold(n) = gold_cluster_factor(n, arm_sum_p_sq, rho_arm)`, the same factor the
    Model 1 interval applies at the current gold size. `unl_floor` is the sum of both arms'
    cluster-inflated unlabelled terms and does not depend on `n`.
    """
    if n < 1:
        raise ValueError("n must be at least 1")
    return (
        gold_cluster_factor(n, ego_sum_p_sq, rho_ego) * ego_resid_var / n
        + gold_cluster_factor(n, epic_sum_p_sq, rho_epic) * epic_resid_var / n
        + unl_floor
    )


def _gold_needed_to_exclude_dynamic(
    point: float,
    published: float,
    *,
    ego_resid_var: float,
    rho_ego: float,
    ego_sum_p_sq: float,
    epic_resid_var: float,
    rho_epic: float,
    epic_sum_p_sq: float,
    unl_floor: float,
) -> dict[str, Any]:
    """Gold frames per arm that put `published` outside the Model 1 interval, with each arm's
    gold cluster factor recomputed at the `n` being solved for.

    `margin_analysis._gold_needed_to_exclude` takes one fixed shrinking variance, so calling it
    with the cluster factors evaluated at the current gold size understates the answer: as `n`
    grows the factors grow with it. Writing `c_arm = arm_sum_p_sq * max(0, rho_arm)` and
    expanding `model1_margin_variance`,

        Var(n) = [(1 - c_ego) * ego_resid_var + (1 - c_epic) * epic_resid_var] / n
                 + c_ego * ego_resid_var + c_epic * epic_resid_var
                 + unl_floor

    so part of the gold term never shrinks. That part is a second floor on top of the
    unlabelled one. With 37 EPIC-KITCHENS-100 participants `c_epic = rho_epic / 37` and the
    term is material; `c_ego` is small because Egocentric-10K frames are spread over far more
    workers, but it is the same model and is not dropped. Both floors are reported:
    `floor_half_width_pp` keeps the meaning it has everywhere else (unlabelled pool only),
    `unlabelled_plus_gold_cluster_floor_half_width_pp` is the half-width no amount of
    labelling gets under.

    Passing `rho_ego=0` with `ego_resid_var` pre-multiplied by a fixed factor holds the
    Egocentric-10K arm at that factor and makes only the EPIC-KITCHENS-100 one dynamic.
    """
    gap = abs(published - point)
    target_var = (gap / _Z) ** 2
    c_ego = ego_sum_p_sq * max(0.0, rho_ego)
    c_epic = epic_sum_p_sq * max(0.0, rho_epic)
    cluster_floor = c_ego * ego_resid_var + c_epic * epic_resid_var
    total_floor = unl_floor + cluster_floor
    floors = {
        "floor_half_width_pp": _Z * math.sqrt(unl_floor) * 100,
        "unlabelled_plus_gold_cluster_floor_half_width_pp": _Z * math.sqrt(total_floor) * 100,
    }
    if target_var <= total_floor:
        return {
            "achievable_by_labelling_alone": False,
            "reason": (
                "the unlabelled pool and the non-shrinking gold cluster term together "
                "contribute more variance than the target allows; no number of gold labels "
                "reaches it"
            ),
            **floors,
        }

    def variance_at(n: int) -> float:
        return model1_margin_variance(
            n,
            ego_resid_var=ego_resid_var,
            rho_ego=rho_ego,
            ego_sum_p_sq=ego_sum_p_sq,
            epic_resid_var=epic_resid_var,
            rho_epic=rho_epic,
            epic_sum_p_sq=epic_sum_p_sq,
            unl_floor=unl_floor,
        )

    shrinking = (1.0 - c_ego) * ego_resid_var + (1.0 - c_epic) * epic_resid_var
    needed = max(1, math.ceil(shrinking / (target_var - total_floor)))
    # The closed form and the variance function are the same algebra; these two loops only
    # absorb floating-point rounding at an integer boundary, so the answer is the smallest n
    # whose variance, computed the way the interval computes it, meets the target.
    while variance_at(needed) > target_var:
        needed += 1
    while needed > 1 and variance_at(needed - 1) <= target_var:
        needed -= 1
    return {
        "achievable_by_labelling_alone": True,
        "gold_per_arm": int(needed),
        "ego_deff_gold_at_gold_per_arm": gold_cluster_factor(needed, ego_sum_p_sq, rho_ego),
        "epic_deff_gold_at_gold_per_arm": gold_cluster_factor(needed, epic_sum_p_sq, rho_epic),
        **floors,
    }


def _load_jsonl_responses(path: Path) -> list[JudgeResponse]:
    out: list[JudgeResponse] = []
    for line in path.read_text().splitlines():
        if line.strip():
            out.append(JudgeResponse.model_validate(json.loads(line)))
    return out


def _raw_corpus_clustering(
    *, B: int = CLUSTER_BOOTSTRAP_B, seed: int = CLUSTER_BOOTSTRAP_SEED
) -> dict[str, Any]:
    arms: dict[str, Any] = {}
    for arm in ("S10k-U", "S10k-S"):
        h2 = json.loads((_DATA / f"h2_design_effect.{arm}.json").read_text())
        membership = [
            FrameRef.model_validate(r)
            for r in json.loads((_DATA / "membership" / f"{arm}.json").read_text())
        ]
        by_id = {f.frame_id: f for f in membership}
        responses = _load_jsonl_responses(_DATA / f"h2_design_effect.{arm}.{arm}.responses.jsonl")
        outcomes, kept = outcomes_from_responses(responses)
        worker_ids = [str(by_id[fid].worker_id) for fid in kept]
        factory_ids = [str(by_id[fid].factory_id) for fid in kept]

        tasks_out: dict[str, Any] = {}
        for task in HEADLINE_TASKS:
            vals = outcomes[task]
            worker_anova = anova_icc(vals, worker_ids)
            factory_anova = anova_icc(vals, factory_ids)
            iid_ci = h2["tasks"][task]["iid"]
            worker_ci = h2["tasks"][task]["cluster"]
            factory_boot = cluster_bootstrap_ci(vals, factory_ids, B=B, seed=seed)
            iid_obj = cluster_bootstrap_ci(vals, None, B=B, seed=seed)
            # Use the committed iid width for the factory deff ratio so both ratios share one denominator.
            iid_width = float(iid_ci["hi"] - iid_ci["lo"])
            fac_width = factory_boot.hi - factory_boot.lo
            factory_deff = (fac_width / iid_width) ** 2
            tasks_out[task] = {
                "point_estimate": float(h2["tasks"][task]["point_estimate"]),
                "iid_ci": iid_ci,
                "worker_ci": worker_ci,
                "worker_deff": float(h2["tasks"][task]["design_effect"]),
                "worker_width_excess_pct": (float(h2["tasks"][task]["design_effect"]) ** 0.5 - 1.0) * 100.0,
                "worker_anova": worker_anova,
                "factory_ci": factory_boot.model_dump(mode="json"),
                "factory_deff": float(factory_deff),
                "factory_deff_fresh_iid": float(design_effect(factory_boot, iid_obj)),
                "factory_width_excess_pct": (factory_deff**0.5 - 1.0) * 100.0,
                "factory_anova": factory_anova,
            }

        arms[arm] = {
            "n_ok": len(kept),
            "worker_clusters": cluster_size_summary(worker_ids),
            "factory_clusters": cluster_size_summary(factory_ids),
            "tasks": tasks_out,
        }
    return arms


def _evaluation_cluster_sensitivity(raw_clustering: dict[str, Any]) -> dict[str, Any]:
    margin_data = json.loads((_DATA / "margin_exploratory.json").read_text())
    wave4 = json.loads((_DATA / "wave4_analysis.json").read_text())

    primary = _load_labels()
    judged_open = {s: _load_judged(s) for s in _SAMPLES}
    ids = {s: {f.frame_id for f in load_membership(s, _DATA / "membership")} for s in _SAMPLES}

    # Empirical worker sampling structure from S10k-U (uniform draw) and max measured H2 deff.
    u_tasks = raw_clustering["S10k-U"]["tasks"]
    s_tasks = raw_clustering["S10k-S"]["tasks"]

    ego_sum_p_sq = float(u_tasks["active_manipulation"]["worker_anova"]["sum_p_sq"])
    epic_sum_p_sq = 1.0 / _EPIC_PARTICIPANTS

    def _ci_from_se(point: float, se: float) -> dict[str, float]:
        return {"lo": (point - _Z * se) * 100.0, "hi": (point + _Z * se) * 100.0, "se_pp": se * 100.0}

    arm_outputs: dict[str, Any] = {}
    for arm_name, use_vendor in (("vendor_full_arm", True), ("open_judge_arm", False)):
        comps: dict[str, dict[str, tuple[float, float, int, int]]] = {}
        points: dict[str, dict[str, float]] = {}
        for sample in _SAMPLES:
            gold = [lab for lab in primary if lab.frame_id in ids[sample]]
            pool = _vendor_full_arm(sample, gold) if use_vendor else judged_open[sample]
            corpus = _CORPUS_NAME[sample]
            comps[sample] = {
                task: _variance_components(gold, pool, task) for task in ("hand_count", "manipulation")
            }
            if use_vendor:
                points[sample] = {
                    task: float(margin_data["vendor_full_arm"]["prevalence"][corpus][task]["value"])
                    for task in ("hand_count", "manipulation")
                }
            else:
                points[sample] = {
                    task: float(wave4["ppi"][sample][task]["ppi"]["value"])
                    for task in ("hand_count", "manipulation")
                }

        ego_prev_sens: dict[str, Any] = {}
        margin_sens: dict[str, Any] = {}
        for task in ("hand_count", "manipulation"):
            h2_key = _TASK_TO_H2[task]
            rho_ego = float(u_tasks[h2_key]["worker_anova"]["icc"])
            deff_max = max(float(u_tasks[h2_key]["worker_deff"]), float(s_tasks[h2_key]["worker_deff"]))

            v_res_ego, v_unl_ego, n_ego, big_n_ego = comps["G200-ego"][task]
            v_res_epic, v_unl_epic, n_epic, big_n_epic = comps["G200-epic"][task]

            # Model 1: empirical worker-share scaling on Egocentric-10K
            m_ego_gold = expected_m_tilde(n_ego, ego_sum_p_sq)
            m_ego_unl = expected_m_tilde(big_n_ego, ego_sum_p_sq)
            deff_ego_gold = 1.0 + (m_ego_gold - 1.0) * max(0.0, rho_ego)
            deff_ego_unl = 1.0 + (m_ego_unl - 1.0) * max(0.0, rho_ego)

            var_ego_iid = v_res_ego / n_ego + v_unl_ego
            var_ego_m1 = deff_ego_gold * (v_res_ego / n_ego) + deff_ego_unl * v_unl_ego
            var_ego_m2 = deff_max * var_ego_iid

            ego_pt = points["G200-ego"][task]
            ego_prev_sens[task] = {
                "point_pct": ego_pt * 100.0,
                "rho_ego_anova": rho_ego,
                "deff_max_measured": deff_max,
                "model1_ego_deff_gold": deff_ego_gold,
                "model1_ego_deff_unl": deff_ego_unl,
                "iid_ci_pct": _ci_from_se(ego_pt, math.sqrt(var_ego_iid)),
                "model1_worker_scaled_ci_pct": _ci_from_se(ego_pt, math.sqrt(var_ego_m1)),
                "model2_direct_deff_ci_pct": _ci_from_se(ego_pt, math.sqrt(var_ego_m2)),
            }

            # Egocentric-10K minus EPIC-KITCHENS-100 margin sensitivity
            epic_pt = points["G200-epic"][task]
            margin_pt = ego_pt - epic_pt
            pub_margin = _PUBLISHED["G200-ego"][task] - _PUBLISHED["G200-epic"][task]

            var_epic_iid = v_res_epic / n_epic + v_unl_epic
            var_margin_iid = var_ego_iid + var_epic_iid

            # Model 2: conservative direct sqrt(deff_max) scaling on both arms
            var_margin_m2 = deff_max * var_margin_iid
            m2_sizing = _gold_needed_to_exclude(
                margin_pt,
                pub_margin,
                deff_max * (v_res_ego + v_res_epic),
                deff_max * (v_unl_ego + v_unl_epic),
            )

            # Model 1 grid over assumed EPIC-KITCHENS-100 participant ICC (K=37)
            m_epic_gold = expected_m_tilde(n_epic, epic_sum_p_sq)
            m_epic_unl = expected_m_tilde(big_n_epic, epic_sum_p_sq)
            epic_grid: list[dict[str, Any]] = []
            for label, rho_epic in (
                ("low_0.02", _EPIC_ICC_GRID[0]),
                ("matched_ego_anova", max(0.0, rho_ego)),
                ("high_0.10", _EPIC_ICC_GRID[1]),
            ):
                deff_epic_gold = 1.0 + (m_epic_gold - 1.0) * rho_epic
                deff_epic_unl = 1.0 + (m_epic_unl - 1.0) * rho_epic
                var_epic_m1 = deff_epic_gold * (v_res_epic / n_epic) + deff_epic_unl * v_unl_epic
                var_m1 = var_ego_m1 + var_epic_m1
                ci_m1 = _ci_from_se(margin_pt, math.sqrt(var_m1))
                # Sizing under Model 1. Both unlabelled factors are held at their current values
                # (the judged pools do not grow with labelling); the gold factors are not,
                # because each grows with the number of gold frames drawn
                # (`_gold_needed_to_exclude_dynamic`). `epic_deff_gold` and
                # `model1_ego_deff_gold` are those factors at the current n, which is what the
                # interval `ci_m1` uses.
                m1_sizing = _gold_needed_to_exclude_dynamic(
                    margin_pt,
                    pub_margin,
                    ego_resid_var=v_res_ego,
                    rho_ego=rho_ego,
                    ego_sum_p_sq=ego_sum_p_sq,
                    epic_resid_var=v_res_epic,
                    rho_epic=rho_epic,
                    epic_sum_p_sq=epic_sum_p_sq,
                    unl_floor=deff_ego_unl * v_unl_ego + deff_epic_unl * v_unl_epic,
                )
                epic_grid.append(
                    {
                        "scenario": label,
                        "rho_epic": rho_epic,
                        "epic_deff_gold": deff_epic_gold,
                        "epic_deff_unl": deff_epic_unl,
                        "margin_ci_pp": ci_m1,
                        "published_inside_ci": bool(ci_m1["lo"] <= pub_margin * 100.0 <= ci_m1["hi"]),
                        "unlabelled_plus_gold_cluster_floor_half_width_pp": m1_sizing[
                            "unlabelled_plus_gold_cluster_floor_half_width_pp"
                        ],
                        "gold_per_arm_to_exclude_published": m1_sizing,
                    }
                )

            ci_m2 = _ci_from_se(margin_pt, math.sqrt(var_margin_m2))
            margin_sens[task] = {
                "published_margin_pp": pub_margin * 100.0,
                "corrected_margin_pp": margin_pt * 100.0,
                "iid_ci_pp": _ci_from_se(margin_pt, math.sqrt(var_margin_iid)),
                "iid_gold_per_arm": _gold_needed_to_exclude(
                    margin_pt, pub_margin, v_res_ego + v_res_epic, v_unl_ego + v_unl_epic
                ),
                "model2_direct_deff": {
                    "deff_multiplier": deff_max,
                    "ci_pp": ci_m2,
                    "published_inside_ci": bool(ci_m2["lo"] <= pub_margin * 100.0 <= ci_m2["hi"]),
                    "gold_per_arm_to_exclude_published": m2_sizing,
                },
                "model1_epic_k37_grid": epic_grid,
            }

        arm_outputs[arm_name] = {
            "egocentric_10k_prevalence": ego_prev_sens,
            "egocentric_minus_epic_margin": margin_sens,
        }

    # Check exact comparison list parity with margin_analysis
    assert _COMPARISONS[0] == ("G200-ego", "G200-epic")
    return {
        "why_sensitivity_not_direct": (
            "Build AI's evaluation parquets ship frame_id as a bare UUID4 with worker_id=null, "
            "factory_id=null, clip_id=null across all 30,000 evaluation frames (F9), so direct "
            "Cluster-Robust PPI++ (Broska & Howes, 2026, arXiv:2610.09601) cannot be computed on "
            "the evaluation arms."
        ),
        "ego_s10ku_sum_p_sq": ego_sum_p_sq,
        "epic_participants_K": _EPIC_PARTICIPANTS,
        "arms": arm_outputs,
    }


def _judge_error_block(frames: list[dict[str, Any]], jkey: str) -> dict[str, Any]:
    h_o = sum(1 for f in frames if f["r"]["h"] == 0 and f[jkey]["h"] >= 1)
    h_ao = sum(1 for f in frames if f["r"]["h"] == 0)
    h_u = sum(1 for f in frames if f["r"]["h"] >= 1 and f[jkey]["h"] == 0)
    h_au = sum(1 for f in frames if f["r"]["h"] >= 1)
    _, p_h = fisher_exact([[h_o, h_ao - h_o], [h_u, h_au - h_u]])

    m_o = sum(1 for f in frames if (not f["r"]["m"]) and f[jkey]["m"])
    m_ao = sum(1 for f in frames if not f["r"]["m"])
    m_u = sum(1 for f in frames if f["r"]["m"] and (not f[jkey]["m"]))
    m_au = sum(1 for f in frames if f["r"]["m"])
    _, p_m = fisher_exact([[m_o, m_ao - m_o], [m_u, m_au - m_u]])

    ht_o = sum(1 for f in frames if f[jkey]["h"] > f["r"]["h"])
    ht_ao = sum(1 for f in frames if f["r"]["h"] < 2)
    ht_u = sum(1 for f in frames if f[jkey]["h"] < f["r"]["h"])
    ht_au = sum(1 for f in frames if f["r"]["h"] > 0)
    one_to_two = sum(1 for f in frames if f["r"]["h"] == 1 and f[jkey]["h"] == 2)
    two_to_one = sum(1 for f in frames if f["r"]["h"] == 2 and f[jkey]["h"] == 1)

    return {
        "n": len(frames),
        "hand_ge1": {
            "over": h_o,
            "at_risk_over": h_ao,
            "over_wilson": wilson_ci(h_o, h_ao),
            "under": h_u,
            "at_risk_under": h_au,
            "under_wilson": wilson_ci(h_u, h_au),
            "fisher_p": float(p_h),
        },
        "manipulation": {
            "over": m_o,
            "at_risk_over": m_ao,
            "over_wilson": wilson_ci(m_o, m_ao),
            "under": m_u,
            "at_risk_under": m_au,
            "under_wilson": wilson_ci(m_u, m_au),
            "fisher_p": float(p_m),
        },
        "hand_count_ternary": {
            "over": ht_o,
            "at_risk_over": ht_ao,
            "under": ht_u,
            "at_risk_under": ht_au,
            "one_to_two": one_to_two,
            "two_to_one": two_to_one,
        },
    }


def _error_direction_both_judges() -> dict[str, Any]:
    frames = [f for f in json.loads(_FRAMES_PATH.read_text()) if f.get("r")]
    cut = "2026-09-04"
    subsets = {
        "first_batch_93": [f for f in frames if f["r"]["at"] < cut],
        "all_153": frames,
        "excluding_le_2s": [f for f in frames if f["r"]["s"] > 2],
    }

    judges_out: dict[str, Any] = {}
    for jname, jkey in (("gemini-2.5-flash", "g"), ("qwen3-vl", "q")):
        per_corpus: dict[str, Any] = {}
        for corpus in ("egocentric-10k", "epic-kitchens-100", "ego4d"):
            arm = [f for f in frames if f["corpus"] == corpus]
            per_corpus[corpus] = _judge_error_block(arm, jkey)

        tag_breakdown: dict[str, Any] = {}
        for task_name, pred_j, pred_r in (
            ("hand_ge1", lambda f, k=jkey: f[k]["h"] >= 1, lambda f: f["r"]["h"] >= 1),
            ("manipulation", lambda f, k=jkey: bool(f[k]["m"]), lambda f: bool(f["r"]["m"])),
        ):
            over_fs = [f for f in frames if pred_j(f) and not pred_r(f)]
            under_fs = [f for f in frames if not pred_j(f) and pred_r(f)]

            def _tag_counts(fs: list[dict[str, Any]]) -> dict[str, int]:
                c: Counter[str] = Counter()
                for f in fs:
                    tags = f["r"]["e"]
                    if not tags:
                        c["untagged"] += 1
                    else:
                        for t in tags:
                            c[t] += 1
                # Explicitly pin idle-grip so zero is never ambiguous.
                c.setdefault("idle-grip", 0)
                return dict(sorted(c.items()))

            tag_breakdown[task_name] = {
                "over_n": len(over_fs),
                "over_in_atlas": sum(1 for f in over_fs if f["t"] is not None),
                "over_tags": _tag_counts(over_fs),
                "under_n": len(under_fs),
                "under_in_atlas": sum(1 for f in under_fs if f["t"] is not None),
                "under_tags": _tag_counts(under_fs),
            }

        judges_out[jname] = {
            "overall": _judge_error_block(frames, jkey),
            "per_corpus": per_corpus,
            "sensitivity": {sub: _judge_error_block(fs, jkey) for sub, fs in subsets.items()},
            "disagreement_tags": tag_breakdown,
        }

    return {
        "n_primary": len(frames),
        "judges": judges_out,
    }


def linearised_deff(totals: list[tuple[int, int]]) -> Fraction:
    """The design effect of a proportion over clusters, by linearisation, exact.

    `totals` holds one `(positives, frames)` pair per cluster. With `p` the pooled proportion
    and `n` the frames, the ratio estimator's cluster variance is
    `G/(G-1) * sum((y_c - p*m_c)**2) / n**2` and the variance under independent frames is
    `p*(1-p)/n`; the design effect is the first over the second. It is the quantity the
    registered statistic (the squared ratio of two bootstrap percentile widths) estimates, with
    no resampling in it.
    """
    g = len(totals)
    n = sum(m for _, m in totals)
    p = Fraction(sum(y for y, _ in totals), n)
    ss = sum(((y - p * m) ** 2 for y, m in totals), Fraction(0))
    return (Fraction(g, g - 1) * ss / n**2) / (p * (1 - p) / n)


def jackknife_deff(totals: list[tuple[int, int]]) -> tuple[Fraction, Fraction]:
    """`linearised_deff` and its delete-one-cluster jackknife variance, both exact.

    Each leave-one-out value is `linearised_deff` of the other clusters, computed from the
    running sums instead of a second pass; `tests/test_cluster_posthoc.py` holds the two to
    each other. The variance is `(G-1)/G * sum((d_c - mean(d))**2)`.
    """
    g = len(totals)
    n = sum(m for _, m in totals)
    y_sum = sum(y for y, _ in totals)
    s_yy = sum(y * y for y, _ in totals)
    s_ym = sum(y * m for y, m in totals)
    s_mm = sum(m * m for _, m in totals)
    left_out: list[Fraction] = []
    for y, m in totals:
        n1 = n - m
        p = Fraction(y_sum - y, n1)
        ss = (s_yy - y * y) - 2 * p * (s_ym - y * m) + p * p * (s_mm - m * m)
        left_out.append((Fraction(g - 1, g - 2) * ss / n1**2) / (p * (1 - p) / n1))
    mean = sum(left_out, Fraction(0)) / g
    variance = Fraction(g - 1, g) * sum(((d - mean) ** 2 for d in left_out), Fraction(0))
    return linearised_deff(totals), variance


def _design_effect_interval() -> dict[str, Any]:
    """D171: an interval on each design effect, which the paper printed as a bare point.

    The registered H2 statistic is one cluster bootstrap's width over one iid bootstrap's, squared
    (`data/h2_design_effect.*.json`); no file said how far a design effect of that size could
    be from the threshold it is compared with by sampling alone. This block gives the
    linearised design effect of every cell at both cluster levels, its delete-one-cluster
    jackknife standard error and a normal 95% interval, and counts the cells whose interval
    lies on one side of one and of the registered threshold. It reads the committed responses
    and the frozen membership files, draws no random number and writes no verdict: the
    registered records are not read for anything but the point value and the threshold they
    hold, and are not changed.
    """
    arms: dict[str, Any] = {}
    threshold: float | None = None
    for arm in ("S10k-U", "S10k-S"):
        h2 = json.loads((_DATA / f"h2_design_effect.{arm}.json").read_text())
        if threshold is None:
            threshold = float(h2["h2_threshold"])
        elif threshold != float(h2["h2_threshold"]):
            raise SystemExit("the two registered records disagree on the threshold")
        by_id = {
            r["frame_id"]: r for r in json.loads((_DATA / "membership" / f"{arm}.json").read_text())
        }
        responses = _load_jsonl_responses(_DATA / f"h2_design_effect.{arm}.{arm}.responses.jsonl")
        outcomes, kept = outcomes_from_responses(responses)
        tasks_out: dict[str, Any] = {}
        for task in HEADLINE_TASKS:
            cell: dict[str, Any] = {}
            for level, field in (("worker", "worker_id"), ("factory", "factory_id")):
                totals: dict[str, list[int]] = {}
                for value, fid in zip(outcomes[task], kept, strict=True):
                    pair = totals.setdefault(str(by_id[fid][field]), [0, 0])
                    pair[0] += int(value)
                    pair[1] += 1
                deff, variance = jackknife_deff([(y, m) for y, m in totals.values()])
                se = math.sqrt(float(variance))
                cell[level] = {
                    "n_clusters": len(totals),
                    "deff_linearised": float(deff),
                    "jackknife_se": se,
                    "ci95": {"lo": float(deff) - _Z * se, "hi": float(deff) + _Z * se},
                }
            registered = float(h2["tasks"][task]["design_effect"])
            cell["worker"]["deff_registered_statistic"] = registered
            cell["worker"]["linearised_minus_registered"] = cell["worker"]["deff_linearised"] - registered
            cell["worker"]["linearised_minus_registered_in_se"] = (
                cell["worker"]["deff_linearised"] - registered
            ) / cell["worker"]["jackknife_se"]
            tasks_out[task] = cell
        arms[arm] = tasks_out

    assert threshold is not None
    cells = [arms[a][t] for a in arms for t in HEADLINE_TASKS]
    workers = [c["worker"] for c in cells]
    factories = [c["factory"] for c in cells]
    return {
        "decision": "D171",
        "status": "post_hoc",
        "what": (
            "linearised design effect of each cell with a delete-one-cluster jackknife standard error "
            "and a normal 95% interval; the registered statistic is a ratio of bootstrap percentile "
            "widths and is given beside it at the worker level"
        ),
        "assumes": (
            "clusters an independent sample of clusters; the judge's answers as given; a normal "
            "interval on a variance ratio, which at 85 factories is rough"
        ),
        "threshold": threshold,
        "arms": arms,
        "summary": {
            "n_cells": len(cells),
            "worker_ci95_lo_min": min(w["ci95"]["lo"] for w in workers),
            "worker_ci95_hi_max": max(w["ci95"]["hi"] for w in workers),
            "n_worker_cells_with_interval_above_one": sum(1 for w in workers if w["ci95"]["lo"] > 1.0),
            "n_worker_cells_with_interval_below_threshold": sum(1 for w in workers if w["ci95"]["hi"] < threshold),
            "worker_max_abs_linearised_minus_registered": max(
                abs(w["linearised_minus_registered"]) for w in workers
            ),
            "worker_max_abs_linearised_minus_registered_in_se": max(
                abs(w["linearised_minus_registered_in_se"]) for w in workers
            ),
            "factory_ci95_lo_min": min(f["ci95"]["lo"] for f in factories),
            "factory_ci95_hi_max": max(f["ci95"]["hi"] for f in factories),
            "n_factory_cells_with_interval_above_one": sum(1 for f in factories if f["ci95"]["lo"] > 1.0),
            "n_factory_cells_with_interval_above_threshold": sum(1 for f in factories if f["ci95"]["lo"] > threshold),
            "n_cells_with_factory_interval_above_worker_interval": sum(
                1 for c in cells if c["factory"]["ci95"]["lo"] > c["worker"]["ci95"]["hi"]
            ),
        },
    }


def run_posthoc(*, B: int = CLUSTER_BOOTSTRAP_B, seed: int = CLUSTER_BOOTSTRAP_SEED) -> dict[str, Any]:
    # The evaluation block reads the unrounded clustering block; only the result is rounded.
    raw_clustering = _raw_corpus_clustering(B=B, seed=seed)
    payload = {
        "decision": "D091",
        "status": "post_hoc",
        "B": B,
        "seed": seed,
        "raw_corpus_clustering": raw_clustering,
        "evaluation_cluster_sensitivity": _evaluation_cluster_sensitivity(raw_clustering),
        "error_direction_both_judges": _error_direction_both_judges(),
        "design_effect_interval": _design_effect_interval(),
    }
    canonical: dict[str, Any] = canonicalise(payload)
    return canonical


def main() -> int:
    payload = run_posthoc()
    _OUT_PATH.write_text(render(payload))
    print(f"wrote {_OUT_PATH.relative_to(_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
