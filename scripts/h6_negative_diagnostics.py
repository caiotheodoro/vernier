"""Why H6 failed, and where the failure's boundaries are. Exploratory; not pre-registered.

H6 (`docs/PRE-REGISTRATION.md`) asked for an agreement floor of 0.80 against human gold at
coverage 0.70. The committed run (`data/rung1_distillation.json`) found the floor unreachable
at any coverage. That file records the verdict and one fidelity figure. It does not say which
of three things failed: the probe's accuracy, the ordering its confidence gives, or the size
of the gold set. This script separates them, from committed files only:

- `data/h6_a8_predictions.json`: the committed probe's per-frame prediction and confidence
  (`scripts/h6_a8_audit.py`; no retraining),
- `data/rung1_stored_labels.json`: the teacher labels,
- `data/labels/caio/primary.json`: human gold,
- `data/rung1_distillation.json`: the committed verdict, which this script must reproduce
  through the real `AbstentionCascade` before it writes anything.

Nothing here touches the network, a model or an image. No label is stored in the output; the
output holds aggregates only. H6's verdict is an input here and is not changed by anything
this script computes.

Writes `data/h6_negative_diagnostics.json` and renders `docs/H6-NEGATIVE-DIAGNOSTICS.md`
from it, so the document carries no typed number.
"""

from __future__ import annotations

import json
import math
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from h6_a8_audit import (  # noqa: E402
    _E10K_SAMPLES,
    _GOLD_SAMPLES,
    _majority,
    _membership_by_id,
    reproduce_gold_split,
    reproduce_stored_split,
)

import h6_posthoc_audit as audit  # noqa: E402

from vernier.distil.cascade import AbstentionCascade, _wilson_lower_bound  # noqa: E402
from vernier.labels.store import HumanLabelStore  # noqa: E402
from vernier.models import HumanLabel  # noqa: E402

OUT_PATH = Path("data/h6_negative_diagnostics.json")
DOC_PATH = Path("docs/H6-NEGATIVE-DIAGNOSTICS.md")
_PREDICTIONS_PATH = Path("data/h6_a8_predictions.json")
_RUNG1_PATH = Path("data/rung1_distillation.json")
_STORED_LABELS_PATH = Path("data/rung1_stored_labels.json")
_LABELS_DIR = Path("data/labels") / "caio"

_CONFIDENCE_LEVEL = 0.95  # the level `AbstentionCascade.calibrate_threshold` defaults to
_SEED = 777
_BOOTSTRAP_B = 10_000
_N_RESPLITS = 2_000
_SIG_DIGITS = 10
_CLASSES = (0, 1, 2)
_BOUNDARY_N = (46, 93, 153, 200, 600)

# (prediction, confidence, reference) for one frame.
Row = tuple[int, float, int]


def _round(value: Any) -> Any:
    """Round every float once, at the end, so the file is byte-stable across interpreters."""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        if value == 0 or not math.isfinite(value):
            return value
        return round(value, _SIG_DIGITS - 1 - math.floor(math.log10(abs(value))))
    if isinstance(value, dict):
        return {k: _round(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_round(v) for v in value]
    return value


def risk_coverage(rows: list[Row], *, floor: float, target_coverage: float) -> dict[str, Any]:
    """The selective-prediction curve the cascade's calibration walks, and what it could reach.

    Rows are sorted by confidence, highest first (stable, as `calibrate_threshold` sorts).
    Prefix k answers the k most confident frames. For each prefix: coverage, accuracy, and the
    one-sided Wilson lower bound the cascade compares to the floor.
    """
    n = len(rows)
    ordered = sorted(rows, key=lambda r: r[1], reverse=True)
    curve: list[dict[str, Any]] = []
    correct = 0
    for k, (pred, conf, ref) in enumerate(ordered, start=1):
        correct += int(pred == ref)
        curve.append(
            {
                "k": k,
                "coverage": k / n,
                "n_correct": correct,
                "accuracy": correct / k,
                "wilson_lower_bound": _wilson_lower_bound(correct, k, _CONFIDENCE_LEVEL),
                "confidence_threshold": conf,
            }
        )
    best = max(curve, key=lambda p: (p["wilson_lower_bound"], p["k"]))
    clearing = [p for p in curve if p["wilson_lower_bound"] >= floor]
    point_clearing = [p for p in curve if p["accuracy"] >= floor]
    k_target = math.ceil(target_coverage * n)
    at_target = curve[k_target - 1]
    return {
        "n": n,
        "n_correct": correct,
        "accuracy_answering_everything": correct / n,
        "max_wilson_lower_bound": {
            "value": best["wilson_lower_bound"],
            "k": best["k"],
            "coverage": best["coverage"],
            "n_correct": best["n_correct"],
            "floor_minus_best_bound": floor - best["wilson_lower_bound"],
        },
        "floor_reachable_with_wilson_bound": bool(clearing),
        "largest_coverage_clearing_floor_with_wilson_bound": (
            max(p["coverage"] for p in clearing) if clearing else None
        ),
        "largest_coverage_with_point_accuracy_at_floor": (
            max(p["coverage"] for p in point_clearing) if point_clearing else None
        ),
        "at_target_coverage": {
            "k": k_target,
            "coverage": at_target["coverage"],
            "n_correct": at_target["n_correct"],
            "accuracy": at_target["accuracy"],
            "wilson_lower_bound": at_target["wilson_lower_bound"],
        },
        "first_error_rank": next(
            (i for i, (p, _, r) in enumerate(ordered, start=1) if p != r), None
        ),
        "curve": curve,
    }


def oracle_ordering(rows: list[Row], *, floor: float, target_coverage: float) -> dict[str, Any]:
    """The same predictions under the best ordering any confidence signal could give.

    Every correct frame is ranked above every wrong one. No confidence function applied to
    these predictions can do better, so this bounds what a better-calibrated confidence alone
    (same probe, same answers) could have bought.
    """
    n = len(rows)
    n_correct = sum(1 for p, _, r in rows if p == r)
    best_k: int | None = None
    for k in range(1, n + 1):
        correct = min(k, n_correct)
        if _wilson_lower_bound(correct, k, _CONFIDENCE_LEVEL) >= floor:
            best_k = k
    best_coverage = best_k / n if best_k is not None else None
    return {
        "n": n,
        "n_correct": n_correct,
        "largest_coverage_clearing_floor": best_coverage,
        "reaches_target_coverage": best_coverage is not None and best_coverage >= target_coverage,
        "reading": (
            "An upper bound for this probe's answers, not an achievable design: it ranks "
            "frames by whether they turned out correct."
        ),
    }


def sample_size_boundary(*, floor: float, target_coverage: float) -> list[dict[str, Any]]:
    """What a calibration set of size n would demand of any predictor. No data enters.

    At coverage c of n frames the cascade answers k = ceil(c*n). This reports the largest
    number of errors among those k that still leaves the Wilson lower bound at or above the
    floor, and the accuracy that implies.
    """
    out: list[dict[str, Any]] = []
    for n in _BOUNDARY_N:
        k = math.ceil(target_coverage * n)
        max_errors: int | None = None
        for errors in range(k + 1):
            if _wilson_lower_bound(k - errors, k, _CONFIDENCE_LEVEL) >= floor:
                max_errors = errors
            else:
                break
        out.append(
            {
                "n_calibration": n,
                "k_at_target_coverage": k,
                "max_errors_allowed": max_errors,
                "min_selective_accuracy_required": (
                    (k - max_errors) / k if max_errors is not None else None
                ),
            }
        )
    min_perfect_k = next(
        k for k in range(1, 10_000) if _wilson_lower_bound(k, k, _CONFIDENCE_LEVEL) >= floor
    )
    out.append({"min_k_all_correct_to_clear_floor": min_perfect_k})
    return out


def _auroc(scores_pos: list[float], scores_neg: list[float]) -> float | None:
    if not scores_pos or not scores_neg:
        return None
    wins = math.fsum(
        1.0 if p > q else 0.5 if p == q else 0.0 for p in scores_pos for q in scores_neg
    )
    return wins / (len(scores_pos) * len(scores_neg))


def confidence_diagnostics(rows: list[Row]) -> dict[str, Any]:
    """Does the probe's confidence say anything about whether it is right?"""
    n = len(rows)
    conf_correct = [c for p, c, r in rows if p == r]
    conf_wrong = [c for p, c, r in rows if p != r]
    edges = (0.0, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99, 1.0)
    bins: list[dict[str, Any]] = []
    ece_terms: list[float] = []
    for lo, hi in zip(edges, edges[1:], strict=False):
        members = [(p, c, r) for p, c, r in rows if (lo < c <= hi) or (lo == 0.0 and c == 0.0)]
        if not members:
            bins.append({"lo": lo, "hi": hi, "n": 0, "mean_confidence": None, "accuracy": None})
            continue
        mean_conf = math.fsum(c for _, c, _ in members) / len(members)
        acc = sum(1 for p, _, r in members if p == r) / len(members)
        ece_terms.append(len(members) / n * abs(mean_conf - acc))
        bins.append(
            {"lo": lo, "hi": hi, "n": len(members), "mean_confidence": mean_conf, "accuracy": acc}
        )
    mean_conf_all = math.fsum(c for _, c, _ in rows) / n
    accuracy = len(conf_correct) / n
    return {
        "n": n,
        "accuracy": accuracy,
        "mean_confidence": mean_conf_all,
        "overconfidence_gap": mean_conf_all - accuracy,
        "expected_calibration_error": math.fsum(ece_terms),
        "auroc_confidence_separates_correct_from_wrong": _auroc(conf_correct, conf_wrong),
        "auroc_reading": "0.5 is no information; 1.0 is every correct frame ranked above every wrong one",
        "median_confidence_when_correct": float(np.median(conf_correct)) if conf_correct else None,
        "median_confidence_when_wrong": float(np.median(conf_wrong)) if conf_wrong else None,
        "n_wrong_with_confidence_above_0_99": sum(1 for c in conf_wrong if c > 0.99),
        "n_wrong": len(conf_wrong),
        "bins": bins,
    }


def confusion(rows: list[Row]) -> dict[str, Any]:
    matrix = {str(ref): {str(pred): 0 for pred in _CLASSES} for ref in _CLASSES}
    for pred, _, ref in rows:
        matrix[str(ref)][str(pred)] += 1
    wrong = [(p, r) for p, _, r in rows if p != r]
    return {
        "rows_reference_columns_probe": matrix,
        "n_wrong": len(wrong),
        "n_probe_counts_more_hands": sum(1 for p, r in wrong if p > r),
        "n_probe_counts_fewer_hands": sum(1 for p, r in wrong if p < r),
        "n_wrong_off_by_two": sum(1 for p, r in wrong if abs(p - r) == 2),
    }


def bootstrap(rows: list[Row], *, constant: int) -> dict[str, Any]:
    """iid percentile bootstrap over frames. iid is a lower bound on width: the evaluation
    parquets carry no participant id for these frames, so no cluster interval is possible."""
    hit = np.array([float(p == r) for p, _, r in rows])
    const_hit = np.array([float(constant == r) for _, _, r in rows])
    rng = np.random.default_rng(_SEED)
    n = hit.shape[0]
    idx = rng.integers(0, n, size=(_BOOTSTRAP_B, n))
    acc = hit[idx].mean(axis=1)
    diff = (hit - const_hit)[idx].mean(axis=1)
    acc_lo, acc_hi = np.percentile(acc, [2.5, 97.5])
    diff_lo, diff_hi = np.percentile(diff, [2.5, 97.5])
    return {
        "method": "iid percentile bootstrap over frames (a lower bound on width)",
        "B": _BOOTSTRAP_B,
        "seed": _SEED,
        "n": int(n),
        "accuracy": {"point": float(hit.mean()), "lo": float(acc_lo), "hi": float(acc_hi)},
        "probe_minus_constant": {
            "constant_class": constant,
            "point": float((hit - const_hit).mean()),
            "lo": float(diff_lo),
            "hi": float(diff_hi),
            "interval_excludes_zero": bool(diff_lo > 0 or diff_hi < 0),
        },
    }


def resplit_sensitivity(
    rows: list[Row], *, n_calibration: int, floor: float, target_coverage: float
) -> dict[str, Any]:
    """Was the verdict an accident of the one seeded 46/47 split?

    Predictions are fixed. Only the assignment of gold frames to calibration and evaluation is
    redrawn. Each redraw runs the cascade's rule: the lowest threshold whose prefix clears the
    Wilson bound on the calibration half, then coverage and accuracy on the other half.
    """
    rng = random.Random(_SEED)
    n_reachable = 0
    n_holds = 0
    eval_coverages: list[float] = []
    eval_accuracies: list[float] = []
    for _ in range(_N_RESPLITS):
        shuffled = list(rows)
        rng.shuffle(shuffled)
        cal, ev = shuffled[:n_calibration], shuffled[n_calibration:]
        threshold: float | None = None
        correct = 0
        for k, (pred, conf, ref) in enumerate(
            sorted(cal, key=lambda r: r[1], reverse=True), start=1
        ):
            correct += int(pred == ref)
            if _wilson_lower_bound(correct, k, _CONFIDENCE_LEVEL) >= floor:
                threshold = conf
        if threshold is None:
            continue
        n_reachable += 1
        answered = [(p, r) for p, c, r in ev if c >= threshold]
        coverage = len(answered) / len(ev)
        accuracy = sum(1 for p, r in answered if p == r) / len(answered) if answered else 0.0
        eval_coverages.append(coverage)
        eval_accuracies.append(accuracy)
        if accuracy >= floor and coverage >= target_coverage:
            n_holds += 1
    return {
        "n_resplits": _N_RESPLITS,
        "seed": _SEED,
        "n_calibration": n_calibration,
        "n_eval": len(rows) - n_calibration,
        "n_floor_reachable_on_calibration": n_reachable,
        "share_floor_reachable_on_calibration": n_reachable / _N_RESPLITS,
        "n_h6_would_hold": n_holds,
        "share_h6_would_hold": n_holds / _N_RESPLITS,
        "when_reachable": (
            {
                "median_eval_coverage": float(np.median(eval_coverages)),
                "max_eval_coverage": max(eval_coverages),
                "median_eval_accuracy_on_answered": float(np.median(eval_accuracies)),
                "share_eval_accuracy_below_floor": sum(1 for a in eval_accuracies if a < floor)
                / len(eval_accuracies),
            }
            if eval_coverages
            else None
        ),
        "caveat": (
            "The redraws reuse the same 93 frames, so they are not independent replications; "
            "they say how much the verdict depended on the split, not how a new gold set "
            "would behave."
        ),
    }


class _FixedDistillate:
    """Replays committed per-frame predictions through the real `AbstentionCascade`."""

    def predict(self, features: Any) -> list[int]:
        return [int(f[0]) for f in features]


def reproduce_committed_verdict(
    calibration: list[HumanLabel], by_frame: dict[str, tuple[int, float]], *, floor: float
) -> bool:
    """`floor_reached`, recomputed by the same class the committed run used."""
    cascade = AbstentionCascade(
        _FixedDistillate(), lambda feats: [float(f[1]) for f in feats], target_floor=floor
    )
    cascade._features_for = lambda frame_id: by_frame[frame_id]  # type: ignore[method-assign]
    try:
        cascade.calibrate_threshold(calibration)
    except ValueError:
        return False
    return True


def build(
    rung1: dict[str, Any],
    stored_labels: list[dict[str, Any]],
    primary: list[HumanLabel],
    predictions: dict[str, Any],
) -> dict[str, Any]:
    floor = float(rung1["target_floor"])
    target_coverage = float(rung1["target_coverage"])
    teacher_by_id = {rec["frame_id"]: int(rec["hands_visible"]) for rec in stored_labels}
    train_ids, holdout_ids = reproduce_stored_split(
        stored_labels, n_train=rung1["n_train"], n_holdout=rung1["n_fidelity_holdout"]
    )
    constant = _majority([teacher_by_id[fid] for fid in train_ids])
    calibration, evaluation = reproduce_gold_split(
        primary, n_calibration=rung1["n_calibration_gold"], n_eval=rung1["n_eval_gold"]
    )

    holdout_pred = {
        r["frame_id"]: (int(r["probe_hands_visible"]), float(r["probe_max_proba"]))
        for r in predictions["holdout"]
    }
    gold_pred = {
        r["frame_id"]: (int(r["probe_hands_visible"]), float(r["probe_max_proba"]))
        for r in predictions["gold"]
    }
    if set(holdout_pred) != set(holdout_ids):
        raise ValueError(f"{_PREDICTIONS_PATH} does not cover the reproduced holdout split")

    def _gold_rows(labels: list[HumanLabel]) -> list[Row]:
        return [(*gold_pred[lab.frame_id], int(lab.hands_visible)) for lab in labels]

    holdout_rows: list[Row] = [(*holdout_pred[fid], teacher_by_id[fid]) for fid in holdout_ids]
    cal_rows, eval_rows = _gold_rows(calibration), _gold_rows(evaluation)
    all_gold_rows = cal_rows + eval_rows

    fidelity = sum(1 for p, _, r in holdout_rows if p == r) / len(holdout_rows)
    if abs(fidelity - rung1["fidelity_vs_gemini_2_5_flash"]) > 1e-12:
        raise ValueError(
            f"predictions reproduce fidelity {fidelity}, {_RUNG1_PATH} records "
            f"{rung1['fidelity_vs_gemini_2_5_flash']}: not the committed probe or split"
        )
    floor_reached = reproduce_committed_verdict(calibration, gold_pred, floor=floor)
    if floor_reached != rung1["floor_reached"]:
        raise ValueError(
            f"the cascade replayed on committed predictions gives floor_reached={floor_reached}, "
            f"{_RUNG1_PATH} records {rung1['floor_reached']}"
        )

    curves = {
        "calibration_gold": risk_coverage(cal_rows, floor=floor, target_coverage=target_coverage),
        "eval_gold": risk_coverage(eval_rows, floor=floor, target_coverage=target_coverage),
        "all_gold_at_run_time": risk_coverage(
            all_gold_rows, floor=floor, target_coverage=target_coverage
        ),
        "teacher_holdout": risk_coverage(
            holdout_rows, floor=floor, target_coverage=target_coverage
        ),
    }
    if curves["calibration_gold"]["floor_reachable_with_wilson_bound"] != floor_reached:
        raise ValueError("risk_coverage disagrees with AbstentionCascade on the calibration half")

    def _by_corpus(ids: list[str], rows: list[Row], samples: tuple[str, ...]) -> dict[str, Any]:
        # `FrameRef.corpus` names the release (the same for every arm); the arm is `sample`.
        corpus_of = {fid: str(frame.sample) for fid, frame in _membership_by_id(samples).items()}
        out: dict[str, Any] = {}
        for corpus in sorted({corpus_of[fid] for fid in ids}):
            sub = [row for fid, row in zip(ids, rows, strict=True) if corpus_of[fid] == corpus]
            n_correct = sum(1 for p, _, r in sub if p == r)
            out[corpus] = {
                "n": len(sub),
                "n_correct": n_correct,
                "accuracy": n_correct / len(sub),
                "wilson_lower_bound": _wilson_lower_bound(n_correct, len(sub), _CONFIDENCE_LEVEL),
                "reference_class_counts": {
                    str(k): v for k, v in sorted(Counter(r for _, _, r in sub).items())
                },
            }
        return out

    gold_ids = [lab.frame_id for lab in calibration + evaluation]
    by_corpus_gold = _by_corpus(gold_ids, all_gold_rows, _GOLD_SAMPLES)
    by_corpus_holdout = _by_corpus(holdout_ids, holdout_rows, _E10K_SAMPLES)

    return {
        "estimand": "exploratory",
        "why_exploratory": (
            "Not in docs/PRE-REGISTRATION.md, whose rule is that anything not listed there is "
            "reported as exploratory. Computed after H6's verdict was known. It explains that "
            "verdict and bounds it; it does not replace or soften it."
        ),
        "h6_verdict_unchanged": {
            "source": str(_RUNG1_PATH),
            "holds": rung1["holds"],
            "floor_reached": rung1["floor_reached"],
            "reproduced_through_abstention_cascade": True,
        },
        "inputs": {
            "predictions": str(_PREDICTIONS_PATH),
            "probe_sha256": predictions["probe_sha256"],
            "backbone": rung1["backbone"],
            "retrained": False,
            "target_floor": floor,
            "target_coverage": target_coverage,
            "wilson_confidence_level": _CONFIDENCE_LEVEL,
            "task": "hand count, ternary (0, 1, 2 hands visible)",
        },
        "risk_coverage": curves,
        "oracle_ordering": {
            "calibration_gold": oracle_ordering(
                cal_rows, floor=floor, target_coverage=target_coverage
            ),
            "all_gold_at_run_time": oracle_ordering(
                all_gold_rows, floor=floor, target_coverage=target_coverage
            ),
        },
        "sample_size_boundary": sample_size_boundary(
            floor=floor, target_coverage=target_coverage
        ),
        "confidence": {
            "all_gold_at_run_time": confidence_diagnostics(all_gold_rows),
            "teacher_holdout": confidence_diagnostics(holdout_rows),
        },
        "confusion": {
            "all_gold_at_run_time_vs_human": confusion(all_gold_rows),
            "teacher_holdout_vs_teacher": confusion(holdout_rows),
        },
        "bootstrap": {
            "all_gold_at_run_time_vs_human": bootstrap(all_gold_rows, constant=constant),
            "teacher_holdout_vs_teacher": bootstrap(holdout_rows, constant=constant),
        },
        "by_sample_arm": {
            "all_gold_at_run_time_vs_human": by_corpus_gold,
            "teacher_holdout_vs_teacher": by_corpus_holdout,
        },
        "resplit_sensitivity": resplit_sensitivity(
            all_gold_rows,
            n_calibration=len(cal_rows),
            floor=floor,
            target_coverage=target_coverage,
        ),
        # docs/DECISIONS.md D207: the figures above, audited. Counts and probabilities only.
        "audit": {
            "decision": audit.DECISION,
            "status": "post_hoc",
            "what": (
                "An audit of the sections above for selection, calibration and wording. It "
                "adds no test of the hypothesis and changes no figure above. The leakage "
                "audit covers all 153 labels and is in data/h6_all_labels_posthoc.json."
            ),
            "selection": audit.selection(
                {
                    "calibration_gold": cal_rows,
                    "eval_gold": eval_rows,
                    "all_gold_at_run_time": all_gold_rows,
                    "teacher_holdout": holdout_rows,
                },
                calibration_sizes=(len(cal_rows),),
                resplit_rows=all_gold_rows,
                resplit_n_calibration=len(cal_rows),
                n_resplits=_N_RESPLITS,
                floor=floor,
                target_coverage=target_coverage,
                confidence_level=_CONFIDENCE_LEVEL,
            ),
            "calibration": {
                "all_gold_at_run_time": audit.calibration(all_gold_rows),
                "teacher_holdout": audit.calibration(holdout_rows),
            },
            "wording": audit.wording(str(DOC_PATH)),
        },
        "not_measured": [
            "Whether the pinned DINOv3 backbone, a larger backbone, more than 600 training "
            "labels or a non-linear head would do better: none was run.",
            "The manipulation task: the committed probe predicts hand count only.",
            "The 60 gold labels added under docs/DECISIONS.md D085: they are not part of "
            "the registered run and are not used here. The post-hoc all-label diagnostic "
            "is a separate file, data/h6_all_labels_posthoc.json.",
            "The teacher's own agreement with human gold on these frames: no stored vendor "
            "label exists for a gold frame in data/rung1_stored_labels.json.",
            "Cluster-robust intervals: the frames carry no participant id.",
            "Any difference between sample arms: the per-arm counts are reported, and are "
            "too small to compare (gold arms at run time: "
            + ", ".join(f"{k} n={v['n']}" for k, v in by_corpus_gold.items())
            + ").",
        ],
    }


def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def _f(x: float) -> str:
    return f"{x:.3f}"


def _opt_pct(x: float | None) -> str:
    return "none" if x is None else _pct(x)


def render_markdown(d: dict[str, Any]) -> str:
    """The document, from the payload. Every number below is formatted from `d`."""
    rc = d["risk_coverage"]
    orc = d["oracle_ordering"]
    conf_g = d["confidence"]["all_gold_at_run_time"]
    conf_t = d["confidence"]["teacher_holdout"]
    cm_g = d["confusion"]["all_gold_at_run_time_vs_human"]
    bs_g = d["bootstrap"]["all_gold_at_run_time_vs_human"]
    bs_t = d["bootstrap"]["teacher_holdout_vs_teacher"]
    rs = d["resplit_sensitivity"]
    sel = d["audit"]["selection"]
    inp = d["inputs"]
    boundary = [b for b in d["sample_size_boundary"] if "n_calibration" in b]
    min_k = next(
        b["min_k_all_correct_to_clear_floor"]
        for b in d["sample_size_boundary"]
        if "min_k_all_correct_to_clear_floor" in b
    )
    lines: list[str] = []
    add = lines.append
    add("# H6 negative result: what failed, and where the result stops")
    add("")
    add(
        "Generated by `scripts/h6_negative_diagnostics.py` (`make h6-diagnostics`) from "
        f"`{OUT_PATH}`. Do not edit by hand; `tests/test_h6_negative_diagnostics.py` fails "
        "if this file differs from a fresh render."
    )
    add("")
    add(
        "**Status: exploratory.** None of this is in `docs/PRE-REGISTRATION.md`, and all of it "
        "was computed after H6's verdict was known. H6 does not hold "
        f"(`{d['h6_verdict_unchanged']['source']}`), and nothing here changes that. The "
        "committed probe was not retrained; its per-frame predictions come from "
        f"`{inp['predictions']}`. Before writing, the script replays those predictions through "
        "the real `AbstentionCascade` and refuses to continue unless it reproduces the "
        "committed verdict and the committed fidelity."
    )
    add("")
    add(
        f"Task: {inp['task']}. Target: Wilson lower bound ({_pct(inp['wilson_confidence_level'])}"
        f", one-sided) on agreement with human gold of at least {inp['target_floor']} at "
        f"coverage of at least {inp['target_coverage']}."
    )
    add("")
    add("## 1. The risk-coverage curve")
    add("")
    add(
        "Frames sorted by the probe's confidence, most confident first. Each row is the best "
        "point on that curve: the prefix with the highest Wilson lower bound. The cascade "
        "calibrates on the calibration half only; the other rows were not available to it and "
        "are shown to say how far the calibration half is from typical. A positive value in "
        "the floor-minus-bound column means no prefix's Wilson bound reached the floor. A "
        "negative value does not mean the reverse: it is the largest of as many bounds as the "
        "row has frames, picked after the labels were read, on rows the cascade never "
        "calibrated on. Section 8 gives each row under an exact bound and with the looks counted."
    )
    add("")
    add(
        "| frames | reference | n | accuracy, all answered | best Wilson bound | at coverage "
        "| floor minus best bound | accuracy at target coverage | first error at rank |"
    )
    add("|---|---|---|---|---|---|---|---|---|")
    for key, name, ref in (
        ("calibration_gold", "calibration half", "human"),
        ("eval_gold", "evaluation half", "human"),
        ("all_gold_at_run_time", "both halves", "human"),
        ("teacher_holdout", "fidelity holdout", "teacher"),
    ):
        c = rc[key]
        b = c["max_wilson_lower_bound"]
        add(
            f"| {name} | {ref} | {c['n']} | {_pct(c['accuracy_answering_everything'])} "
            f"({c['n_correct']}/{c['n']}) | {_f(b['value'])} ({b['n_correct']}/{b['k']}) "
            f"| {_pct(b['coverage'])} | {b['floor_minus_best_bound']:+.3f} "
            f"| {_pct(c['at_target_coverage']['accuracy'])} "
            f"({c['at_target_coverage']['n_correct']}/{c['at_target_coverage']['k']}) "
            f"| {c['first_error_rank']} |"
        )
    add("")
    add(
        "Without the Wilson bound, asking only that point accuracy be at or above the floor, "
        "the largest coverage is "
        f"{_opt_pct(rc['calibration_gold']['largest_coverage_with_point_accuracy_at_floor'])} "
        "on the calibration half and "
        f"{_opt_pct(rc['eval_gold']['largest_coverage_with_point_accuracy_at_floor'])} on the "
        "evaluation half. A point estimate on a prefix this short is the thing "
        "`docs/DECISIONS.md` D063 stopped reporting as a floor. With the Wilson bound, the "
        "largest coverage clearing the floor is "
        f"{_opt_pct(rc['calibration_gold']['largest_coverage_clearing_floor_with_wilson_bound'])} "
        "on the calibration half, "
        f"{_opt_pct(rc['eval_gold']['largest_coverage_clearing_floor_with_wilson_bound'])} on "
        "the evaluation half and "
        f"{_opt_pct(rc['all_gold_at_run_time']['largest_coverage_clearing_floor_with_wilson_bound'])} "
        f"on both together, against a target of {_pct(inp['target_coverage'])}."
    )
    add("")
    add("## 2. What the probe's confidence says about correctness")
    add("")
    add("| frames | n | accuracy | mean confidence | gap | ECE | AUROC | wrong | wrong with confidence > 0.99 |")
    add("|---|---|---|---|---|---|---|---|---|")
    for name, c in (("human gold, both halves", conf_g), ("fidelity holdout", conf_t)):
        auroc = c["auroc_confidence_separates_correct_from_wrong"]
        add(
            f"| {name} | {c['n']} | {_pct(c['accuracy'])} | {_f(c['mean_confidence'])} "
            f"| {_f(c['overconfidence_gap'])} | {_f(c['expected_calibration_error'])} "
            f"| {'n/a' if auroc is None else _f(auroc)} | {c['n_wrong']} "
            f"| {c['n_wrong_with_confidence_above_0_99']} |"
        )
    add("")
    add(
        "AUROC is the probability that a correct frame has higher confidence than a wrong one "
        "(0.5: no information). The gap is mean confidence minus accuracy. The confidence is "
        "the maximum class probability of the logistic regression on "
        f"{d['inputs']['backbone']} features, with no calibration step applied to it."
    )
    add("")
    add("## 3. Upper bound under a perfect confidence ordering")
    add("")
    o_c, o_a = orc["calibration_gold"], orc["all_gold_at_run_time"]
    add(
        "Keep the probe's answers and replace its confidence with an oracle that ranks every "
        "correct frame above every wrong one. The largest coverage that clears the floor is "
        f"{_opt_pct(o_c['largest_coverage_clearing_floor'])} on the calibration half "
        f"({o_c['n_correct']} of {o_c['n']} correct) and "
        f"{_opt_pct(o_a['largest_coverage_clearing_floor'])} on both halves "
        f"({o_a['n_correct']} of {o_a['n']}). Target coverage "
        f"{'is' if o_c['reaches_target_coverage'] else 'is not'} reached on the calibration "
        f"half and {'is' if o_a['reaches_target_coverage'] else 'is not'} reached on both. "
        "This is an upper bound, not a design: no real confidence function knows which answers "
        "are right. Section 1 gives what the probe's own ordering reached; the distance "
        "between the two is the part of the failure that belongs to the ordering and not to "
        "the answers."
    )
    add("")
    add("## 4. What the size of the calibration set demands")
    add("")
    add(
        "What the cascade's rule demands of any predictor at target coverage, as a function of "
        "calibration-set size. No data enters this table."
    )
    add("")
    add("| calibration frames | answered at target coverage | errors allowed | selective accuracy required |")
    add("|---|---|---|---|")
    for b in boundary:
        add(
            f"| {b['n_calibration']} | {b['k_at_target_coverage']} | {b['max_errors_allowed']} "
            f"| {_pct(b['min_selective_accuracy_required'])} |"
        )
    add("")
    cal_t = rc["calibration_gold"]["at_target_coverage"]
    add(
        f"With no error at all, {min_k} answered frames are enough to clear the floor under the "
        f"Wilson bound the rule uses; the exact binomial bound needs "
        f"{sel['rule_false_clear'][0]['shortest_error_free_prefix_that_clears']['exact']} "
        f"(section 8). On the "
        f"calibration half the probe had {cal_t['k'] - cal_t['n_correct']} errors in its "
        f"{cal_t['k']} most confident frames. A larger gold set lowers the required accuracy "
        "towards the floor; it does not lower it below the floor."
    )
    add("")
    add("## 5. Sensitivity to the calibration and evaluation split")
    add("")
    wr = rs["when_reachable"]
    add(
        f"{rs['n_resplits']} random reassignments of the same {rs['n_calibration'] + rs['n_eval']} "
        f"gold frames to calibration ({rs['n_calibration']}) and evaluation ({rs['n_eval']}), "
        "predictions fixed. The floor was reachable on the calibration half in "
        f"{rs['n_floor_reachable_on_calibration']} ({_pct(rs['share_floor_reachable_on_calibration'])}). "
        f"H6 would have held in {rs['n_h6_would_hold']} ({_pct(rs['share_h6_would_hold'])})."
    )
    if wr is not None:
        add("")
        add(
            f"Where the floor was reachable, median evaluation coverage was "
            f"{_pct(wr['median_eval_coverage'])} (maximum {_pct(wr['max_eval_coverage'])}), and "
            f"accuracy on the answered evaluation frames fell below the floor in "
            f"{_pct(wr['share_eval_accuracy_below_floor'])} of those redraws."
        )
    add("")
    add(rs["caveat"])
    add("")
    add("## 6. How the probe is wrong")
    add("")
    add("Human gold, both halves. Rows: human label. Columns: probe answer.")
    add("")
    add("| human \\ probe | 0 | 1 | 2 |")
    add("|---|---|---|---|")
    for ref in ("0", "1", "2"):
        row = cm_g["rows_reference_columns_probe"][ref]
        add(f"| {ref} | {row['0']} | {row['1']} | {row['2']} |")
    add("")
    add(
        f"Of {cm_g['n_wrong']} errors, {cm_g['n_probe_counts_more_hands']} count more hands "
        f"than the rater and {cm_g['n_probe_counts_fewer_hands']} count fewer. Errors off by "
        f"two: {cm_g['n_wrong_off_by_two']}."
    )
    add("")
    add("| frames | reference | sample arm | n | accuracy | Wilson lower bound |")
    add("|---|---|---|---|---|---|")
    for key, name, ref in (
        ("all_gold_at_run_time_vs_human", "gold, both halves", "human"),
        ("teacher_holdout_vs_teacher", "fidelity holdout", "teacher"),
    ):
        for corpus, c in d["by_sample_arm"][key].items():
            add(
                f"| {name} | {ref} | {corpus} | {c['n']} "
                f"| {_pct(c['accuracy'])} ({c['n_correct']}/{c['n']}) "
                f"| {_f(c['wilson_lower_bound'])} |"
            )
    add("")
    gold_corpora = list(d["by_sample_arm"]["all_gold_at_run_time_vs_human"])
    add(
        f"The gold frames the run used come from {len(gold_corpora)} sample arm(s) "
        f"({', '.join(gold_corpora)}). The holdout rows are agreement with the teacher, not "
        "with a person. Arms this small do not support a claim that the arms differ."
    )
    add("")
    add("## 7. Intervals")
    add("")
    add(f"{bs_g['method']}, B = {bs_g['B']}, seed {bs_g['seed']}.")
    add("")
    add("| frames | n | accuracy | 95% interval | probe minus constant answer | 95% interval | excludes zero |")
    add("|---|---|---|---|---|---|---|")
    for name, b in (("human gold, both halves", bs_g), ("fidelity holdout (teacher)", bs_t)):
        a, dd = b["accuracy"], b["probe_minus_constant"]
        add(
            f"| {name} | {b['n']} | {_pct(a['point'])} | {_pct(a['lo'])} to {_pct(a['hi'])} "
            f"| {100 * dd['point']:+.1f} pp | {100 * dd['lo']:+.1f} to {100 * dd['hi']:+.1f} pp "
            f"| {'yes' if dd['interval_excludes_zero'] else 'no'} |"
        )
    add("")
    add(
        "The constant answer is the majority class of the 600 training labels "
        f"(class {bs_g['probe_minus_constant']['constant_class']}), as in `docs/RED-TEAM.md` A8."
    )
    add("")
    add("## 8. Audit: what scanning every prefix does to the bound")
    add("")
    add(
        f"Added by `docs/DECISIONS.md` {d['audit']['decision']}, after sections 1 to 7 were "
        "published. Post hoc, like the rest; it re-reads those sections and tests nothing new."
    )
    add("")
    lines.extend(
        audit.render_selection(
            sel,
            {
                "calibration_gold": "calibration half (human)",
                "eval_gold": "evaluation half (human)",
                "all_gold_at_run_time": "both halves (human)",
                "teacher_holdout": "fidelity holdout (teacher)",
            },
            floor=d["inputs"]["target_floor"],
        )
    )
    add("## 9. Audit: the calibration figures")
    add("")
    lines.extend(
        audit.render_calibration(
            d["audit"]["calibration"],
            {"all_gold_at_run_time": "human gold, both halves", "teacher_holdout": "fidelity holdout"},
            {k: v["expected_calibration_error"] for k, v in d["confidence"].items()},
        )
    )
    add("## 10. Audit: wording")
    add("")
    lines.extend(audit.render_wording(d["audit"]["wording"]))
    add("## What this does and does not support")
    add("")
    add(
        "Supported, for this probe on these frames: the committed verdict is reproduced from "
        "per-frame predictions; section 1 locates where the calibration curve stopped; "
        "sections 2 and 3 separate the probe's answers from the ordering its confidence gives; "
        "section 4 states what the rule demands at each gold-set size; section 5 says how "
        "often a different split of the same frames would have changed the outcome."
    )
    add("")
    add("Not measured, and not claimed:")
    add("")
    for item in d["not_measured"]:
        add(f"- {item}")
    add("")
    add(
        "The result is about one linear probe on one substituted backbone. It is not evidence "
        "that the judge cannot be distilled."
    )
    add("")
    return "\n".join(lines)


def compute() -> dict[str, Any]:
    payload = build(
        json.loads(_RUNG1_PATH.read_text()),
        json.loads(_STORED_LABELS_PATH.read_text()),
        HumanLabelStore(_LABELS_DIR).read_pass("primary"),
        json.loads(_PREDICTIONS_PATH.read_text()),
    )
    rounded: dict[str, Any] = _round(payload)
    return rounded


def main() -> int:
    payload = compute()
    OUT_PATH.write_text(json.dumps(payload, indent=2) + "\n")
    DOC_PATH.write_text(render_markdown(payload))
    print(f"wrote {OUT_PATH}")
    print(f"wrote {DOC_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
