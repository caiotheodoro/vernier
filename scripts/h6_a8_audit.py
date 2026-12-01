"""`docs/RED-TEAM.md` A8 for H6: the distillate against the trivial constant answer.

A8's attack is that an agreement number looks good for the wrong reason when one class
dominates. Its answer names three things every H6 figure owes: the constant-answer baseline,
agreement per class rather than pooled, and a chance-corrected statistic, with AC1 and kappa
both reported. `data/rung1_distillation.json` carries a raw fidelity and nothing else, so none
of the three could be read off a committed file. This module supplies them without retraining.

Two halves, kept apart on purpose:

- `main()` loads the committed probe (`data/rung1_probe.joblib`) and the committed DINOv2
  features of the exact held-out frames `scripts/distill_rung1.py` scored (same seed, same
  selection function; `data/dinov2_features_frozen.json`, pinned by digest), and writes the
  probe's per-frame predictions to `data/h6_a8_predictions.json`. It refuses to write unless
  the fidelity it reproduces equals the committed one, so the predictions file cannot
  silently describe a different probe or a different split. It is offline since
  `docs/DECISIONS.md` D118: a float32 forward pass is not bit-identical across CPUs, so the
  features are a committed input, and `scripts/check_dinov2_reextraction.py` is the part that
  touches the network, re-extracting them and comparing numerically.
- `baseline_report()` is pure and offline. `scripts/wave4_analysis.py` calls it to build the
  `h6_a8_baseline` block from committed files. The constant baseline needs no features at
  all; the probe's per-class and chance-corrected figures need the predictions file, and are
  reported as absent with a reason when it is missing.

The human-gold split is reproduced from the first `n_calibration_gold + n_eval_gold` records
of the rater's primary pass in file order, because `scripts/distill_rung1.py` ran when the
pass held only those (`docs/DECISIONS.md` D085 added the rest afterwards).
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from vernier.agreement.core import _cohens_kappa_from_pairs, _gwet_ac1_from_pairs  # noqa: E402
from vernier.models import FrameRef, HumanLabel  # noqa: E402
from vernier.sampling.membership import load_membership  # noqa: E402

PREDICTIONS_PATH = Path("data/h6_a8_predictions.json")
_RUNG1_PATH = Path("data/rung1_distillation.json")
_STORED_LABELS_PATH = Path("data/rung1_stored_labels.json")
_MEMBERSHIP_ROOT = Path("data/membership")
_E10K_SAMPLES = ("E10k-ego", "E10k-ego4d", "E10k-epic")
_GOLD_SAMPLES = ("G200-ego", "G200-ego4d", "G200-epic")
_TERNARY: tuple[object, ...] = (0, 1, 2)
_BINARY: tuple[object, ...] = (False, True)
_WHY_PREDICTIONS_ABSENT = (
    "data/h6_a8_predictions.json is not on disk. It is written by scripts/h6_a8_audit.py "
    "from the committed probe and the committed DINOv2 features; the constant baseline "
    "above needs neither and is reported regardless."
)


def _membership_by_id(samples: tuple[str, ...]) -> dict[str, FrameRef]:
    return {
        frame.frame_id: frame
        for sample in samples
        for frame in load_membership(sample, _MEMBERSHIP_ROOT)  # type: ignore[arg-type]
    }


def agreement_block(
    reference: list[int], predicted: list[int], *, constant: int
) -> dict[str, Any]:
    """Everything A8 asks for, for one predictor against one reference, on two codings.

    `constant` is the class the trivial predictor always answers. Per-class accuracy is
    recall: of the frames the reference puts in a class, the share the predictor also puts
    there. A class the reference never uses reports `accuracy: None`, never 0.
    """
    if len(reference) != len(predicted):
        raise ValueError("reference and predicted must have the same length")
    if not reference:
        raise ValueError("no frames to score")

    def _one(ref: list[Any], pred: list[Any], const: Any, cats: tuple[object, ...]) -> dict[str, Any]:
        n = len(ref)
        pairs: list[tuple[object, object]] = list(zip(ref, pred, strict=True))
        const_pairs: list[tuple[object, object]] = [(r, const) for r in ref]
        raw = sum(1 for r, p in pairs if r == p) / n
        const_raw = sum(1 for r in ref if r == const) / n
        per_class: dict[str, Any] = {}
        for cat in cats:
            n_cat = sum(1 for r in ref if r == cat)
            hit = sum(1 for r, p in pairs if r == cat and p == cat)
            per_class[str(cat)] = {
                "n_reference": n_cat,
                "n_predicted": sum(1 for p in pred if p == cat),
                "n_correct": hit,
                "accuracy": hit / n_cat if n_cat else None,
            }
        return {
            "n": n,
            "raw_agreement": raw,
            "ac1": _gwet_ac1_from_pairs(pairs, cats),
            "kappa": _cohens_kappa_from_pairs(pairs, cats),
            "per_class": per_class,
            "constant_baseline": {
                "always_answers": str(const),
                "raw_agreement": const_raw,
                "ac1": _gwet_ac1_from_pairs(const_pairs, cats),
                "kappa": _cohens_kappa_from_pairs(const_pairs, cats),
            },
            "raw_agreement_minus_constant_baseline": raw - const_raw,
            "beats_constant_baseline": raw > const_raw,
        }

    return {
        "hand_count_ternary": _one(reference, predicted, constant, _TERNARY),
        "hand_ge1": _one(
            [r >= 1 for r in reference], [p >= 1 for p in predicted], constant >= 1, _BINARY
        ),
    }


def constant_only_block(reference: list[int], *, constant: int) -> dict[str, Any]:
    """The constant baseline alone, for when no probe prediction is available."""
    full = agreement_block(reference, [constant] * len(reference), constant=constant)
    return {
        coding: {
            "n": block["n"],
            "reference_class_counts": {
                cls: cell["n_reference"] for cls, cell in block["per_class"].items()
            },
            "constant_baseline": block["constant_baseline"],
        }
        for coding, block in full.items()
    }


def reproduce_stored_split(
    stored_labels: list[dict[str, Any]], *, n_train: int, n_holdout: int
) -> tuple[list[str], list[str]]:
    """The exact train/holdout frame ids `scripts/distill_rung1.py` used, from committed files.

    That script resolves candidates through `draw_sample`, which needs the parquets; the
    persisted `E10k-*` membership files hold the same frames, and the selection only asks
    whether an id resolves, so this is the same list without a download.
    """
    from distill_rung1 import select_training_and_holdout_frame_ids

    return select_training_and_holdout_frame_ids(
        stored_labels, _membership_by_id(_E10K_SAMPLES), n_train=n_train, n_holdout=n_holdout
    )


def reproduce_gold_split(
    primary: list[HumanLabel], *, n_calibration: int, n_eval: int
) -> tuple[list[HumanLabel], list[HumanLabel]]:
    """The calibration/evaluation split of human gold that the committed run used."""
    from distill_rung1 import split_gold_for_calibration_and_eval

    gold_ids = set(_membership_by_id(_GOLD_SAMPLES))
    at_run_time = [lab for lab in primary[: n_calibration + n_eval] if lab.frame_id in gold_ids]
    calibration, evaluation = split_gold_for_calibration_and_eval(at_run_time)
    if (len(calibration), len(evaluation)) != (n_calibration, n_eval):
        raise ValueError(
            f"reproduced gold split is {len(calibration)}+{len(evaluation)}, but "
            f"{_RUNG1_PATH} records {n_calibration}+{n_eval}"
        )
    return calibration, evaluation


def _majority(values: list[int]) -> int:
    counts = Counter(values)
    top = max(counts.values())
    # Ties broken towards the smaller class id so the choice is deterministic.
    return min(cls for cls, c in counts.items() if c == top)


def baseline_report(
    rung1: dict[str, Any],
    stored_labels: list[dict[str, Any]],
    primary: list[HumanLabel],
    predictions: dict[str, Any] | None,
) -> dict[str, Any]:
    """The `h6_a8_baseline` block of `data/wave4_analysis.json`."""
    by_id = {rec["frame_id"]: rec for rec in stored_labels}
    train_ids, holdout_ids = reproduce_stored_split(
        stored_labels, n_train=rung1["n_train"], n_holdout=rung1["n_fidelity_holdout"]
    )
    train_teacher = [int(by_id[fid]["hands_visible"]) for fid in train_ids]
    holdout_teacher = [int(by_id[fid]["hands_visible"]) for fid in holdout_ids]
    constant = _majority(train_teacher)
    calibration, evaluation = reproduce_gold_split(
        primary, n_calibration=rung1["n_calibration_gold"], n_eval=rung1["n_eval_gold"]
    )
    eval_human = [int(lab.hands_visible) for lab in evaluation]

    fidelity: dict[str, Any] = {
        "reference": "gemini-2.5-flash P0b, stored labels (data/rung1_stored_labels.json)",
        "n_stored_label_pool": len(stored_labels),
        "n_train": len(train_ids),
        "n_holdout": len(holdout_ids),
        "train_class_counts": {str(k): v for k, v in sorted(Counter(train_teacher).items())},
        "constant_predictor_class": constant,
        "constant_predictor_rule": "majority class of the training labels",
        "committed_raw_fidelity": rung1["fidelity_vs_gemini_2_5_flash"],
    }
    human: dict[str, Any] = {
        "reference": "human gold, evaluation half of the split the cascade was scored on",
        "n_gold_at_run_time": len(calibration) + len(evaluation),
        "n_calibration": len(calibration),
        "n_eval": len(evaluation),
        "split_note": (
            "The committed run used the first n_calibration + n_eval primary labels; labels "
            "added afterwards (docs/DECISIONS.md D085) are not part of it."
        ),
    }

    if predictions is None:
        fidelity.update(constant_only_block(holdout_teacher, constant=constant))
        fidelity["probe"] = {"status": "absent", "why_absent": _WHY_PREDICTIONS_ABSENT}
        human.update(constant_only_block(eval_human, constant=constant))
        human["probe"] = {"status": "absent", "why_absent": _WHY_PREDICTIONS_ABSENT}
    else:
        holdout_pred = {r["frame_id"]: int(r["probe_hands_visible"]) for r in predictions["holdout"]}
        if set(holdout_pred) != set(holdout_ids):
            raise ValueError(f"{PREDICTIONS_PATH} does not cover the reproduced holdout split")
        fidelity.update(
            agreement_block(
                holdout_teacher, [holdout_pred[fid] for fid in holdout_ids], constant=constant
            )
        )
        reproduced = fidelity["hand_count_ternary"]["raw_agreement"]
        if abs(reproduced - rung1["fidelity_vs_gemini_2_5_flash"]) > 1e-12:
            raise ValueError(
                f"predictions reproduce fidelity {reproduced}, but {_RUNG1_PATH} records "
                f"{rung1['fidelity_vs_gemini_2_5_flash']}: not the committed probe or split"
            )
        fidelity["probe"] = {
            "status": "reproduced",
            "predictions_ref": str(PREDICTIONS_PATH),
            "probe_sha256": predictions["probe_sha256"],
        }
        gold_pred = {r["frame_id"]: int(r["probe_hands_visible"]) for r in predictions["gold"]}
        missing = [lab.frame_id for lab in evaluation if lab.frame_id not in gold_pred]
        if missing:
            raise ValueError(f"{PREDICTIONS_PATH} lacks {len(missing)} gold evaluation frames")
        human.update(
            agreement_block(
                eval_human, [gold_pred[lab.frame_id] for lab in evaluation], constant=constant
            )
        )
        human["probe"] = {
            "status": "reproduced",
            "note": (
                "The probe answering every frame, with no abstention. H6's claim is the "
                "cascade's floor at coverage, which the committed run found unreachable; "
                "this is the unabstained agreement that floor was searched over."
            ),
        }

    return {
        "red_team_entry": "docs/RED-TEAM.md A8",
        "source": str(_RUNG1_PATH),
        "backbone": rung1["backbone"],
        "retrained": False,
        "teacher_fidelity_holdout": fidelity,
        "human_gold_eval_split": human,
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scored_frame_ids() -> tuple[list[str], list[str]]:
    """`(holdout_ids, gold_ids)`: the frames `data/h6_a8_predictions.json` covers, in its order."""
    from vernier.labels.store import HumanLabelStore

    rung1 = json.loads(_RUNG1_PATH.read_text())
    _, holdout_ids = reproduce_stored_split(
        json.loads(_STORED_LABELS_PATH.read_text()),
        n_train=rung1["n_train"],
        n_holdout=rung1["n_fidelity_holdout"],
    )
    primary = HumanLabelStore(Path("data/labels") / "caio").read_pass("primary")
    calibration, evaluation = reproduce_gold_split(
        primary, n_calibration=rung1["n_calibration_gold"], n_eval=rung1["n_eval_gold"]
    )
    return holdout_ids, sorted(lab.frame_id for lab in calibration + evaluation)


def prediction_rows(ids: list[str], features: dict[str, list[float]]) -> list[dict[str, Any]]:
    """The committed probe's class and confidence for `ids`, from already-extracted features."""
    from distill_rung1 import _PROBE_PATH

    from vernier.distil.linear_probe import LinearProbe

    probe = LinearProbe.load(_PROBE_PATH)
    matrix = [features[fid] for fid in ids]
    return [
        {"frame_id": fid, "probe_hands_visible": pred, "probe_max_proba": proba}
        for fid, pred, proba in zip(
            ids, probe.predict(matrix), probe.predict_proba(matrix), strict=True
        )
    ]


def main() -> int:
    from distill_rung1 import _BACKBONE, _PROBE_PATH, load_frozen_features

    rung1 = json.loads(_RUNG1_PATH.read_text())
    by_id = {rec["frame_id"]: rec for rec in json.loads(_STORED_LABELS_PATH.read_text())}
    holdout_ids, gold_ids = scored_frame_ids()
    features = load_frozen_features(holdout_ids + gold_ids)

    holdout_rows = prediction_rows(holdout_ids, features)
    matches = sum(
        1 for row in holdout_rows if row["probe_hands_visible"] == by_id[row["frame_id"]]["hands_visible"]
    )
    reproduced = matches / len(holdout_rows)
    committed = rung1["fidelity_vs_gemini_2_5_flash"]
    if abs(reproduced - committed) > 1e-12:
        print(
            f"REFUSING to write {PREDICTIONS_PATH}: reproduced fidelity {reproduced} "
            f"({matches}/{len(holdout_rows)}) != committed {committed}",
            file=sys.stderr,
        )
        return 1

    payload = {
        "what": (
            "Per-frame predictions of the committed rung-1 probe, re-derived without "
            "retraining, for docs/RED-TEAM.md A8. No teacher label and no human label is "
            "stored here; both are joined from their own committed files."
        ),
        "backbone": _BACKBONE,
        "probe_path": str(_PROBE_PATH),
        "probe_sha256": _sha256(_PROBE_PATH),
        "reproduced_fidelity": reproduced,
        "holdout": holdout_rows,
        "gold": prediction_rows(gold_ids, features),
    }
    PREDICTIONS_PATH.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"reproduced fidelity {reproduced} ({matches}/{len(holdout_rows)}), matches {_RUNG1_PATH}")
    print(f"wrote {PREDICTIONS_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
