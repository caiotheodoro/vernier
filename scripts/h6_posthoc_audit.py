"""An audit of the H6 negative diagnostics and of the all-label post-hoc run. Post hoc.

`scripts/h6_negative_diagnostics.py` (D104) and `scripts/h6_all_labels_posthoc.py` (D114) say
why H6 failed and what the same rule gives on every label. This module asks four things of
those two artifacts and writes the answers into them, under the key `audit`
(`docs/DECISIONS.md` D202):

- **Leakage.** Do the probe's training frames, the fidelity holdout and the human gold share
  a frame, or a near copy of one?
- **Selection.** The cascade's rule reads a Wilson bound at every prefix of the confidence
  ordering and keeps the longest prefix that clears the floor. A bound read at many prefixes
  is not a bound at the stated level. How often does the scan clear the floor when the true
  accuracy is exactly the floor, and what do the published prefixes give under an exact
  binomial bound, and with the looks counted?
- **Calibration.** How much of the published calibration error is the binning, how wide is
  the interval on the AUROC, and can recalibrating the confidence change the outcome?
- **Wording.** Which generated sentences read as more than the numbers under them carry.

Every answer here leaves the registered record alone. `data/rung1_distillation.json` is an
input to the two generators and is not read here at all. Nothing in this module can make H6
hold: the selection figures say the registered rule is easier to pass than its stated level,
and the rule was not passed. No boolean is written (the registered-boundary gate holds
booleans in derived artifacts to a list); counts and probabilities only.

Pure functions, committed inputs, no network, no model. `leakage()` reads the committed
DINOv2 features (`data/dinov2_features_frozen.json`) and the committed probe's settings.
"""

from __future__ import annotations

import functools
import json
import math
import random
import sys
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import rankdata

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from vernier.distil.cascade import _wilson_lower_bound  # noqa: E402

DECISION = "D202"
_SEED = 777
_AUROC_BOOTSTRAP_B = 2_000
_NEAR_DUPLICATE_COSINES = (0.9, 0.95, 0.99)
_FEATURES_PATH = Path("data/dinov2_features_frozen.json")
_PROBE_PATH = Path("data/rung1_probe.joblib")

# (prediction, confidence, reference) for one frame, as in scripts/h6_negative_diagnostics.py.
Row = tuple[int, float, int]


# --- exact binomial arithmetic ------------------------------------------------------------------


@functools.lru_cache(maxsize=None)
def binomial_upper_tail(c: int, k: int, p: float) -> float:
    """P(X >= c) for X ~ Binomial(k, p)."""
    if c <= 0:
        return 1.0
    return math.fsum(math.comb(k, j) * p**j * (1 - p) ** (k - j) for j in range(c, k + 1))


def exact_lower_bound(c: int, k: int, confidence_level: float) -> float:
    """One-sided Clopper-Pearson lower bound on a proportion: the p at which seeing `c` or
    more correct in `k` has probability `1 - confidence_level`. Never above its level, which
    the Wilson bound is when the proportion is near one."""
    if k == 0 or c == 0:
        return 0.0
    alpha = 1 - confidence_level
    if c == k:
        return float(alpha ** (1 / k))
    lo, hi = 0.0, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if binomial_upper_tail(c, k, mid) > alpha:
            hi = mid
        else:
            lo = mid
    return lo


def exact_clears(c: int, k: int, floor: float, alpha: float) -> bool:
    """Whether the exact lower bound at level `1 - alpha` is at or above `floor`."""
    return c > 0 and binomial_upper_tail(c, k, floor) <= alpha


@functools.lru_cache(maxsize=None)
def min_correct_to_clear(
    n: int, *, floor: float, confidence_level: float, bound: str
) -> tuple[int, ...]:
    """For each prefix length k = 1..n, the fewest correct answers that clear the floor
    (k + 1 when no count does). `bound` is `wilson`, `exact`, or `exact_bonferroni` (the exact
    bound at level 1 - alpha / n, which holds at every prefix at once)."""
    alpha = 1 - confidence_level
    out: list[int] = []
    for k in range(1, n + 1):
        need = k + 1
        while need - 1 >= 1:
            c = need - 1
            if bound == "wilson":
                ok = _wilson_lower_bound(c, k, confidence_level) >= floor
            elif bound == "exact":
                ok = exact_clears(c, k, floor, alpha)
            elif bound == "exact_bonferroni":
                ok = exact_clears(c, k, floor, alpha / n)
            else:
                raise ValueError(bound)
            if not ok:
                break
            need = c
        out.append(need)
    return tuple(out)


def scan_clear_probability(min_correct: tuple[int, ...], p: float) -> float:
    """P(some prefix clears) when each answer is right with probability `p`, independently.

    Exact, by carrying the distribution of the running count over the paths that have not
    cleared yet. `min_correct[k - 1]` is the count needed at prefix k.
    """
    alive = {0: 1.0}
    cleared: list[float] = []
    for need in min_correct:
        nxt: dict[int, float] = {}
        for count, mass in alive.items():
            for new, q in ((count + 1, p), (count, 1 - p)):
                if new >= need:
                    cleared.append(mass * q)
                else:
                    nxt[new] = nxt.get(new, 0.0) + mass * q
        alive = nxt
    return math.fsum(cleared)


def rule_false_clear(
    n_calibration: int, *, floor: float, target_coverage: float, confidence_level: float
) -> dict[str, Any]:
    """How often the cascade's scan finds the floor reachable on `n_calibration` frames when
    it should not: every answer right with the same probability, at or below the floor."""
    tables = {
        b: min_correct_to_clear(n_calibration, floor=floor, confidence_level=confidence_level, bound=b)
        for b in ("wilson", "exact", "exact_bonferroni")
    }
    k_target = math.ceil(target_coverage * n_calibration)
    rows = []
    for accuracy in (floor, round(floor - 0.05, 10), round(floor - 0.10, 10)):
        rows.append(
            {
                "true_accuracy": accuracy,
                "p_reachable_any_prefix_wilson": scan_clear_probability(tables["wilson"], accuracy),
                "p_reachable_any_prefix_exact": scan_clear_probability(tables["exact"], accuracy),
                "p_reachable_any_prefix_exact_bonferroni": scan_clear_probability(
                    tables["exact_bonferroni"], accuracy
                ),
                "p_clears_at_target_coverage_only_wilson": binomial_upper_tail(
                    tables["wilson"][k_target - 1], k_target, accuracy
                ),
            }
        )

    def first(table: tuple[int, ...]) -> int | None:
        return next((k for k, need in enumerate(table, start=1) if need <= k), None)

    return {
        "n_calibration": n_calibration,
        "nominal_level": 1 - confidence_level,
        "k_at_target_coverage": k_target,
        "shortest_error_free_prefix_that_clears": {b: first(t) for b, t in tables.items()},
        "errors_allowed_at_target_coverage": {
            b: (k_target - t[k_target - 1] if t[k_target - 1] <= k_target else None)
            for b, t in tables.items()
        },
        "by_true_accuracy": rows,
    }


# --- the published curves, read again -----------------------------------------------------------


def reread_curve(rows: list[Row], *, floor: float, target_coverage: float, confidence_level: float) -> dict[str, Any]:
    """One confidence-ordered curve under three bounds: Wilson at each prefix (as published),
    exact at each prefix, and exact with the n prefixes counted."""
    n = len(rows)
    alpha = 1 - confidence_level
    ordered = sorted(rows, key=lambda r: r[1], reverse=True)
    counts: list[int] = []
    correct = 0
    for pred, _, ref in ordered:
        correct += int(pred == ref)
        counts.append(correct)
    wilson = [_wilson_lower_bound(c, k, confidence_level) for k, c in enumerate(counts, start=1)]
    best_k = max(range(1, n + 1), key=lambda k: (wilson[k - 1], k))
    k_target = math.ceil(target_coverage * n)

    def clearing(ok: list[bool]) -> dict[str, Any]:
        ks = [k for k, flag in enumerate(ok, start=1) if flag]
        return {"n_prefixes": len(ks), "largest_coverage": (max(ks) / n if ks else None)}

    return {
        "n": n,
        "published_best_prefix": {
            "k": best_k,
            "n_correct": counts[best_k - 1],
            "wilson_lower_bound": wilson[best_k - 1],
            "exact_lower_bound": exact_lower_bound(counts[best_k - 1], best_k, confidence_level),
            "exact_lower_bound_counting_n_looks": exact_lower_bound(
                counts[best_k - 1], best_k, 1 - alpha / n
            ),
        },
        "prefixes_clearing_floor": {
            "wilson": clearing([w >= floor for w in wilson]),
            "exact": clearing([exact_clears(c, k, floor, alpha) for k, c in enumerate(counts, start=1)]),
            "exact_counting_n_looks": clearing(
                [exact_clears(c, k, floor, alpha / n) for k, c in enumerate(counts, start=1)]
            ),
        },
        "at_target_coverage": {
            "k": k_target,
            "n_correct": counts[k_target - 1],
            "wilson_lower_bound": wilson[k_target - 1],
            "exact_lower_bound": exact_lower_bound(counts[k_target - 1], k_target, confidence_level),
        },
    }


def answered_set(n_correct: int, n_answered: int, *, confidence_level: float) -> dict[str, Any]:
    return {
        "n_answered": n_answered,
        "n_correct": n_correct,
        "wilson_lower_bound": _wilson_lower_bound(n_correct, n_answered, confidence_level),
        "exact_lower_bound": exact_lower_bound(n_correct, n_answered, confidence_level),
    }


def resplit_optimism(
    rows: list[Row], *, n_calibration: int, n_resplits: int, floor: float, confidence_level: float
) -> dict[str, Any]:
    """The redraws of `resplit_sensitivity`, drawn again from the same seed in the same order,
    keeping what that function drops: how many redraws answered no evaluation frame (it scores
    those as agreement zero), and the agreement of the calibration prefix beside that of the
    evaluation frames the threshold let through."""
    rng = random.Random(_SEED)
    n_reachable = 0
    n_none_answered = 0
    n_below_floor_with_an_answer = 0
    n_eval_wilson_clears = 0
    cal_acc: list[float] = []
    eval_acc: list[float] = []
    for _ in range(n_resplits):
        shuffled = list(rows)
        rng.shuffle(shuffled)
        cal, ev = shuffled[:n_calibration], shuffled[n_calibration:]
        threshold: float | None = None
        kept = (0, 0)
        correct = 0
        for k, (pred, conf, ref) in enumerate(sorted(cal, key=lambda r: r[1], reverse=True), start=1):
            correct += int(pred == ref)
            if _wilson_lower_bound(correct, k, confidence_level) >= floor:
                threshold, kept = conf, (correct, k)
        if threshold is None:
            continue
        n_reachable += 1
        answered = [(p, r) for p, c, r in ev if c >= threshold]
        if not answered:
            n_none_answered += 1
            continue
        hits = sum(1 for p, r in answered if p == r)
        cal_acc.append(kept[0] / kept[1])
        eval_acc.append(hits / len(answered))
        n_below_floor_with_an_answer += int(hits / len(answered) < floor)
        n_eval_wilson_clears += int(_wilson_lower_bound(hits, len(answered), confidence_level) >= floor)
    n_scored = len(eval_acc)
    return {
        "n_resplits": n_resplits,
        "seed": _SEED,
        "n_floor_reachable_on_calibration": n_reachable,
        "n_reachable_with_no_evaluation_frame_answered": n_none_answered,
        "n_reachable_with_an_evaluation_frame_answered": n_scored,
        "n_evaluation_agreement_below_floor_given_an_answer": n_below_floor_with_an_answer,
        "share_evaluation_agreement_below_floor_given_an_answer": (
            n_below_floor_with_an_answer / n_scored if n_scored else None
        ),
        "n_evaluation_wilson_bound_clears_floor": n_eval_wilson_clears,
        "mean_agreement_on_selected_calibration_prefix": (math.fsum(cal_acc) / n_scored if n_scored else None),
        "mean_agreement_on_answered_evaluation_frames": (math.fsum(eval_acc) / n_scored if n_scored else None),
    }


# --- calibration --------------------------------------------------------------------------------


def _ece(rows: list[Row], groups: list[list[Row]]) -> float:
    n = len(rows)
    terms = []
    for members in groups:
        if not members:
            continue
        mean_conf = math.fsum(c for _, c, _ in members) / len(members)
        acc = sum(1 for p, _, r in members if p == r) / len(members)
        terms.append(len(members) / n * abs(mean_conf - acc))
    return math.fsum(terms)


def _equal_width(rows: list[Row], n_bins: int) -> list[list[Row]]:
    groups: list[list[Row]] = [[] for _ in range(n_bins)]
    for row in rows:
        groups[min(n_bins - 1, int(row[1] * n_bins))].append(row)
    return groups


def _equal_mass(rows: list[Row], n_bins: int) -> list[list[Row]]:
    ordered = sorted(rows, key=lambda r: r[1])
    n = len(ordered)
    return [ordered[i * n // n_bins : (i + 1) * n // n_bins] for i in range(n_bins)]


def _auroc(correct: list[float], wrong: list[float]) -> float | None:
    if not correct or not wrong:
        return None
    wins = math.fsum(1.0 if p > q else 0.5 if p == q else 0.0 for p in correct for q in wrong)
    return wins / (len(correct) * len(wrong))


def calibration(rows: list[Row]) -> dict[str, Any]:
    """What the published calibration figures depend on besides the probe."""
    n = len(rows)
    conf = [c for _, c, _ in rows]
    rng = np.random.default_rng(_SEED)
    idx = rng.integers(0, n, size=(_AUROC_BOOTSTRAP_B, n))
    hit = np.array([p == r for p, _, r in rows])
    conf_arr = np.array(conf)
    draws: list[float] = []
    for row_idx in idx:
        h = hit[row_idx]
        n_right = int(h.sum())
        if n_right in (0, n):
            continue
        # Mann-Whitney from average ranks: sums of halves, exact in floating point.
        ranks = rankdata(conf_arr[row_idx])
        u = float(ranks[h].sum()) - n_right * (n_right + 1) / 2
        draws.append(u / (n_right * (n - n_right)))
    lo, hi = (float(x) for x in np.percentile(draws, [2.5, 97.5]))
    return {
        "n": n,
        "expected_calibration_error_by_binning": {
            "equal_width_10": _ece(rows, _equal_width(rows, 10)),
            "equal_width_20": _ece(rows, _equal_width(rows, 20)),
            "equal_mass_5": _ece(rows, _equal_mass(rows, 5)),
            "equal_mass_10": _ece(rows, _equal_mass(rows, 10)),
        },
        "confidence_saturation": {
            "n_above_0_9": sum(1 for c in conf if c > 0.9),
            "n_above_0_99": sum(1 for c in conf if c > 0.99),
            "n_above_0_999": sum(1 for c in conf if c > 0.999),
            "n_frames_sharing_a_confidence_value": n - len(set(conf)),
        },
        "auroc_interval": {
            "method": "iid percentile bootstrap over frames (a lower bound on width)",
            "B": _AUROC_BOOTSTRAP_B,
            "n_draws_with_both_outcomes": len(draws),
            "seed": _SEED,
            "point": _auroc([c for p, c, r in rows if p == r], [c for p, c, r in rows if p != r]),
            "lo": lo,
            "hi": hi,
            "n_draws_at_or_below_one_half": sum(1 for d in draws if d <= 0.5),
        },
        "recalibration": (
            "The cascade's rule and every curve here read the confidence only through the order "
            "it puts the frames in. A recalibration that keeps that order (Platt or isotonic "
            "scaling of the maximum probability) changes the calibration error and changes no "
            "threshold prefix, coverage or agreement. Temperature scaling of three-class "
            "probabilities can reorder frames and was not run."
        ),
    }


# --- leakage ------------------------------------------------------------------------------------


def id_overlaps(groups: dict[str, list[str]]) -> dict[str, Any]:
    names = sorted(groups)
    return {
        "n": {name: len(groups[name]) for name in names},
        "n_repeated_within": {name: len(groups[name]) - len(set(groups[name])) for name in names},
        "n_shared": {
            f"{a} & {b}": len(set(groups[a]) & set(groups[b]))
            for i, a in enumerate(names)
            for b in names[i + 1 :]
        },
    }


def near_duplicates(features: dict[str, list[float]], groups: dict[str, list[str]]) -> dict[str, Any]:
    """Cosine similarity of the committed DINOv2 features, within and between groups of frames.
    A copy of a frame, or its neighbour in a video, sits near one; the evaluation parquets give
    no clip or timestamp to ask directly (`docs/UPSTREAM-FINDINGS.md` F9)."""
    unit: dict[str, Any] = {}
    for name, ids in groups.items():
        x = np.asarray([features[fid] for fid in ids], dtype=np.float64)
        unit[name] = x / np.linalg.norm(x, axis=1, keepdims=True)
    out: dict[str, Any] = {}
    names = sorted(groups)
    for i, a in enumerate(names):
        for b in names[i:]:
            sim = unit[a] @ unit[b].T
            values = sim[np.triu_indices(sim.shape[0], k=1)] if a == b else sim.ravel()
            out[a if a == b else f"{a} & {b}"] = {
                "n_pairs": int(values.size),
                "max_cosine": (round(float(values.max()), 6) if values.size else None),
                **{
                    f"n_pairs_at_or_above_{str(t).replace('.', '_')}": int((values >= t).sum())
                    for t in _NEAR_DUPLICATE_COSINES
                },
            }
    return out


def probe_settings() -> dict[str, Any]:
    """The committed probe's fit settings beside scikit-learn's defaults: a setting tuned on
    held-out frames would show here as a difference nobody declared."""
    import joblib
    from sklearn.linear_model import LogisticRegression

    model = joblib.load(_PROBE_PATH)
    fitted, default = model.get_params(), LogisticRegression().get_params()
    return {
        "differs_from_library_default": {
            key: fitted[key] for key in sorted(fitted) if key in default and fitted[key] != default[key]
        },
        "inverse_regularisation_C": float(fitted["C"]),
        "n_classes": int(len(model.classes_)),
        "n_features": int(model.coef_.shape[1]),
        "n_iterations_used": int(max(model.n_iter_)),
    }


def leakage(groups: dict[str, list[str]], *, n_stored_labels: int, n_gold_membership: int,
            n_gold_membership_in_e10k: int, n_gold_membership_with_stored_label: int) -> dict[str, Any]:
    """`groups` maps a name to frame ids: the probe's training frames, the fidelity holdout,
    and the human gold by half. Training features are not committed, so the similarity check
    covers every group but that one."""
    frozen = json.loads(_FEATURES_PATH.read_text())
    features: dict[str, list[float]] = frozen["features"]
    digests: dict[str, str] = frozen["input_sha256"]
    with_features = {name: ids for name, ids in groups.items() if all(fid in features for fid in ids)}
    covered = sorted({fid for ids in with_features.values() for fid in ids})
    return {
        "frame_ids": id_overlaps(groups),
        "gold_membership": {
            "n_frames": n_gold_membership,
            "n_also_in_the_e10k_membership": n_gold_membership_in_e10k,
            "n_with_a_stored_vendor_label": n_gold_membership_with_stored_label,
            "n_stored_vendor_labels": n_stored_labels,
            "reading": (
                "The gold membership is drawn from the same frames as the E10k membership. The "
                "probe trains on frames that have a stored vendor label, and no gold frame has "
                "one, so a gold frame cannot be drawn as a training frame."
            ),
        },
        "feature_similarity": {
            "groups_without_committed_features": sorted(set(groups) - set(with_features)),
            "n_frames_compared": len(covered),
            "n_frames_sharing_a_preprocessed_input_digest": len(covered) - len({digests[f] for f in covered}),
            "pairs": near_duplicates(features, with_features),
        },
        "probe_settings": probe_settings(),
        "not_checked": [
            "Near copies between the 600 training frames and the gold or holdout frames: the "
            "training features are not committed (data/dinov2_features_frozen.json holds the "
            "scored frames only), and the frames carry no clip, worker or timestamp.",
            "Whether two frames come from one video or one person: the evaluation parquets "
            "ship no such field (docs/UPSTREAM-FINDINGS.md F9). Feature similarity below a "
            "threshold does not rule it out.",
            "The backbone's own pretraining data: whether facebook/dinov2-small saw these "
            "frames or their sources is not knowable from this repository.",
            "The rater's exposure: one person wrote the rubric and labelled every frame "
            "(AGENTS.md, published weaknesses). That is not leakage into the probe, which "
            "never read a human label.",
        ],
    }


# --- wording ------------------------------------------------------------------------------------

# Each entry: where a generated sentence said more than its number carries, and what the
# generator now writes there. `was` and `now` are fragments of generated text with no figure in
# them; tests/test_h6_posthoc_audit.py holds both documents to `now`.
WORDING: tuple[dict[str, str], ...] = (
    {
        "id": "W1",
        "document": "docs/H6-NEGATIVE-DIAGNOSTICS.md",
        "section": "1",
        "was": "A positive value in the floor-minus-bound column means the floor was not reached at any coverage.",
        "issue": (
            "The column is the largest Wilson bound over every prefix of a curve, on rows the "
            "cascade never calibrated on, chosen after the labels were read. A negative value "
            "read as the floor being reached is a selected maximum taken for a bound."
        ),
        "now": "A negative value does not mean the reverse",
    },
    {
        "id": "W2",
        "document": "docs/H6-NEGATIVE-DIAGNOSTICS.md",
        "section": "4",
        "was": "answered frames are enough to clear the floor.",
        "issue": (
            "True of the Wilson bound only, which is above its level when every answer is "
            "right. The exact binomial bound needs a longer error-free prefix."
        ),
        "now": "answered frames are enough to clear the floor under the Wilson bound the rule uses",
    },
    {
        "id": "W3",
        "document": "docs/H6-ALL-LABELS-POSTHOC.md",
        "section": "1",
        "was": "The floor is reachable on the calibration half, at a coverage far below the target",
        "issue": (
            "Reachable is the registered rule's word for a Wilson bound that clears at some "
            "prefix out of every prefix scanned. Stated without that, it reads as a floor "
            "the probe holds at low coverage."
        ),
        "now": "Reachable is the registered rule's word",
    },
)


def wording(document: str) -> list[dict[str, str]]:
    return [dict(entry) for entry in WORDING if entry["document"] == document]


def selection(
    curves: dict[str, list[Row]],
    *,
    calibration_sizes: tuple[int, ...],
    resplit_rows: list[Row],
    resplit_n_calibration: int,
    n_resplits: int,
    floor: float,
    target_coverage: float,
    confidence_level: float,
) -> dict[str, Any]:
    kwargs = {"floor": floor, "target_coverage": target_coverage, "confidence_level": confidence_level}
    return {
        "model": (
            "Every answer right with one probability, independently of its rank. A real "
            "confidence ordering is not that; the table says what the rule's scan does to its "
            "stated level in the simplest case, not what it did to this probe."
        ),
        "rule_false_clear": [rule_false_clear(n, **kwargs) for n in calibration_sizes],
        "curves": {
            name: reread_curve(rows, **kwargs) for name, rows in curves.items()
        },
        "resplit_optimism": resplit_optimism(
            resplit_rows,
            n_calibration=resplit_n_calibration,
            n_resplits=n_resplits,
            floor=floor,
            confidence_level=confidence_level,
        ),
    }


# --- rendering ----------------------------------------------------------------------------------


def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def _f(x: float) -> str:
    return f"{x:.3f}"


def _cov(x: float | None) -> str:
    return "none" if x is None else _pct(x)


def render_selection(sel: dict[str, Any], labels: dict[str, str], *, floor: float) -> list[str]:
    """Markdown lines for a selection block; `labels` names the curves in the document's words."""
    lines: list[str] = []
    add = lines.append
    first = sel["rule_false_clear"][0]
    add(
        "The cascade's rule keeps the longest prefix whose Wilson bound clears the floor, so it "
        "reads a bound once per frame. The table gives the probability that it finds the floor "
        "reachable when it should not: every answer right with the same probability, at or "
        f"below the floor, on a calibration set of the size shown. The stated level is "
        f"{_pct(first['nominal_level'])}. No data enters this table."
    )
    add("")
    add(
        "| calibration frames | true accuracy | any prefix, Wilson (the rule) | any prefix, exact bound "
        "| any prefix, exact bound with the looks counted | one look at target coverage, Wilson |"
    )
    add("|---|---|---|---|---|---|")
    for block in sel["rule_false_clear"]:
        for row in block["by_true_accuracy"]:
            add(
                f"| {block['n_calibration']} | {_f(row['true_accuracy'])} "
                f"| {_pct(row['p_reachable_any_prefix_wilson'])} "
                f"| {_pct(row['p_reachable_any_prefix_exact'])} "
                f"| {_pct(row['p_reachable_any_prefix_exact_bonferroni'])} "
                f"| {_pct(row['p_clears_at_target_coverage_only_wilson'])} |"
            )
    add("")
    short = first["shortest_error_free_prefix_that_clears"]
    add(
        f"The shortest error-free prefix that clears the floor is {short['wilson']} frames under "
        f"the Wilson bound and {short['exact']} under the exact binomial bound; a predictor whose "
        f"accuracy is exactly the floor gets its first {short['wilson']} answers right with "
        f"probability {_pct(floor ** short['wilson'])}, which is above the stated level before "
        "any second look. Scanning every prefix adds to that. The direction matters for reading "
        "H6: the registered rule is easier to pass than its level says, and it was not passed. "
        "A single look at target coverage, which is what the hypothesis asks about, stays "
        "within the level."
    )
    add("")
    add(
        "The published curves, read again. \"Looks counted\" is the exact bound at the level "
        "divided by the number of prefixes, which holds at all of them at once."
    )
    add("")
    add(
        "| frames | n | best prefix | Wilson bound (published) | exact bound | exact bound, looks counted "
        "| largest coverage clearing the floor: Wilson | exact | exact, looks counted |"
    )
    add("|---|---|---|---|---|---|---|---|---|")
    for name, label in labels.items():
        c = sel["curves"][name]
        best, clear = c["published_best_prefix"], c["prefixes_clearing_floor"]
        add(
            f"| {label} | {c['n']} | {best['n_correct']}/{best['k']} | {_f(best['wilson_lower_bound'])} "
            f"| {_f(best['exact_lower_bound'])} | {_f(best['exact_lower_bound_counting_n_looks'])} "
            f"| {_cov(clear['wilson']['largest_coverage'])} | {_cov(clear['exact']['largest_coverage'])} "
            f"| {_cov(clear['exact_counting_n_looks']['largest_coverage'])} |"
        )
    add("")
    n_counted = sum(
        1 for name in labels if sel["curves"][name]["prefixes_clearing_floor"]["exact_counting_n_looks"]["n_prefixes"]
    )
    n_exact = sum(1 for name in labels if sel["curves"][name]["prefixes_clearing_floor"]["exact"]["n_prefixes"])
    n_wilson = sum(1 for name in labels if sel["curves"][name]["prefixes_clearing_floor"]["wilson"]["n_prefixes"])
    add(
        f"Of {len(labels)} curves, {n_wilson} have a prefix that clears the floor under the Wilson "
        f"bound, {n_exact} under the exact bound, and {n_counted} once the looks are counted. "
        "Where a row clears under one bound and not under a stricter one, the published "
        "\"reachable\" rests on the bound and on the scan, not on the probe."
    )
    add("")
    opt = sel["resplit_optimism"]
    add(
        f"The split redraws, drawn again from the same seed: of {opt['n_floor_reachable_on_calibration']} "
        f"redraws where the floor was reachable, {opt['n_reachable_with_no_evaluation_frame_answered']} "
        "answered no evaluation frame at all. The published share below the floor scores such a "
        "redraw as below, so this count is how much of that share is empty redraws."
    )
    if opt["n_reachable_with_an_evaluation_frame_answered"]:
        add(
            f"Among the {opt['n_reachable_with_an_evaluation_frame_answered']} that answered at "
            f"least one, agreement was below the floor in "
            f"{opt['n_evaluation_agreement_below_floor_given_an_answer']} "
            f"({_pct(opt['share_evaluation_agreement_below_floor_given_an_answer'])}); mean agreement "
            f"was {_pct(opt['mean_agreement_on_selected_calibration_prefix'])} on the calibration "
            f"prefix the rule selected and {_pct(opt['mean_agreement_on_answered_evaluation_frames'])} "
            "on the evaluation frames it then answered, and the evaluation frames' own Wilson bound "
            f"cleared the floor in {opt['n_evaluation_wilson_bound_clears_floor']}. The difference "
            "between the two means is what selecting the prefix on the calibration half costs."
        )
    add("")
    return lines


def render_calibration(cal: dict[str, dict[str, Any]], labels: dict[str, str], published_ece: dict[str, float]) -> list[str]:
    lines: list[str] = []
    add = lines.append
    add(
        "| frames | n | ECE as published | 10 equal-width bins | 20 equal-width bins | 5 equal-mass bins "
        "| 10 equal-mass bins | confidence above 0.99 | above 0.999 | AUROC | 95% interval |"
    )
    add("|---|---|---|---|---|---|---|---|---|---|---|")
    for name, label in labels.items():
        c = cal[name]
        e, s, a = c["expected_calibration_error_by_binning"], c["confidence_saturation"], c["auroc_interval"]
        add(
            f"| {label} | {c['n']} | {_f(published_ece[name])} | {_f(e['equal_width_10'])} "
            f"| {_f(e['equal_width_20'])} | {_f(e['equal_mass_5'])} | {_f(e['equal_mass_10'])} "
            f"| {s['n_above_0_99']} | {s['n_above_0_999']} | {_f(a['point'])} "
            f"| {_f(a['lo'])} to {_f(a['hi'])} |"
        )
    add("")
    first = next(iter(cal.values()))
    a = first["auroc_interval"]
    add(
        f"The AUROC interval is an {a['method']}, B = {a['B']}, seed {a['seed']}. "
        "One half is no information; the nearer an interval's lower end is to it, the less this "
        "many frames can say about whether the confidence orders the answers at all. The "
        "calibration error barely moves with the binning because "
        "most frames sit in the top bin whatever the bins are: the probe is overconfident, and "
        "that is a statement about its probabilities, not about its ordering."
    )
    add("")
    add(first["recalibration"])
    add("")
    return lines


def render_leakage(leak: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    add = lines.append
    ids = leak["frame_ids"]
    add("Frame ids shared between the groups the run kept apart:")
    add("")
    add("| groups | frames shared |")
    add("|---|---|")
    for pair, count in ids["n_shared"].items():
        add(f"| {pair} | {count} |")
    add("")
    sizes = ", ".join(f"{name} {n}" for name, n in ids["n"].items())
    add(f"Group sizes: {sizes}. Ids repeated inside a group: {sum(ids['n_repeated_within'].values())}.")
    add("")
    g = leak["gold_membership"]
    add(
        f"Of the {g['n_frames']} frames in the gold membership, {g['n_also_in_the_e10k_membership']} "
        f"are also in the E10k membership and {g['n_with_a_stored_vendor_label']} have a stored "
        f"vendor label (of {g['n_stored_vendor_labels']} stored). {g['reading']}"
    )
    add("")
    sim = leak["feature_similarity"]
    add(
        f"Cosine similarity of the committed DINOv2 features, {sim['n_frames_compared']} frames "
        f"({sim['n_frames_sharing_a_preprocessed_input_digest']} share a preprocessed-input digest). "
        "Not compared, because their features are not committed: "
        + (", ".join(sim["groups_without_committed_features"]) or "none")
        + "."
    )
    add("")
    thresholds = [k for k in next(iter(sim["pairs"].values())) if k.startswith("n_pairs_at_or_above_")]
    add("| frames | pairs | largest cosine | " + " | ".join(
        "pairs at or above " + t.removeprefix("n_pairs_at_or_above_").replace("_", ".") for t in thresholds
    ) + " |")
    add("|---|---|---|" + "---|" * len(thresholds))
    for name, row in sim["pairs"].items():
        add(
            f"| {name} | {row['n_pairs']} | "
            + ("n/a" if row["max_cosine"] is None else f"{row['max_cosine']:.3f}")
            + " | "
            + " | ".join(str(row[t]) for t in thresholds)
            + " |"
        )
    add("")
    p = leak["probe_settings"]
    differs = ", ".join(f"`{k}` = {v}" for k, v in p["differs_from_library_default"].items()) or "nothing"
    add(
        f"The committed probe differs from the library's default logistic regression in {differs}; "
        f"its regularisation is the default (C = {p['inverse_regularisation_C']:g}). No setting was "
        "searched, so there is no selection of a setting on held-out frames to audit."
    )
    add("")
    add("Not checked:")
    add("")
    for item in leak["not_checked"]:
        add(f"- {item}")
    add("")
    return lines


def render_wording(entries: list[dict[str, str]]) -> list[str]:
    lines = [
        "Sentences this document's generator used to write, and why each was changed "
        f"(`docs/DECISIONS.md` {DECISION}). The figures under them did not change.",
        "",
        "| | section | was | why it was changed |",
        "|---|---|---|---|",
    ]
    for e in entries:
        lines.append(f"| {e['id']} | {e['section']} | \"{e['was']}\" | {e['issue']} |")
    lines.append("")
    return lines
