"""H6 on all 153 primary labels. Post hoc; not pre-registered; not the H6 record.

The registered H6 record is `data/rung1_distillation.json`: the run on the 93 primary labels
the pass held when it ran (`docs/DECISIONS.md` D061). D085 added 60 labels afterwards. D105
left "should H6 be re-run on all labels" as an open owner decision. This script answers the
factual half of that question (what the same probe and the same cascade rule give on all 153)
and leaves the registered record alone.

What keeps the two apart:

- This script never writes `data/rung1_distillation.json`. It reads it, checks its SHA-256
  against `REGISTERED_RECORD_SHA256`, and refuses to continue on a mismatch.
- Before computing anything on 153 labels it replays the registered run (first 93 labels,
  same seeded split) through the real `AbstentionCascade` and refuses to continue unless the
  outcome equals the registered record.
- The 93 frames the registered run scored must carry, in the new predictions file, exactly
  the prediction and confidence `data/h6_a8_predictions.json` holds for them.
- The output carries `estimand: "post_hoc_diagnostic"`, `registered: false` and a copy of the
  registered verdict.

The committed probe is used; nothing is retrained. Its training set is a seeded draw from
the stored vendor labels and never reads human gold, so `scripts/distill_rung1.py` run on all
labels refits on the same frames and only the gold handed to the cascade differs. A refit
does not return the committed coefficients byte for byte (`docs/REPRODUCTION.md`), so
`data/h6_all_labels_refit_check.json` holds what one full refit run of that script wrote on
all labels, and `build` refuses to continue unless its cascade fields equal the replay's.
Two halves, as in `scripts/h6_a8_audit.py`:

- `--extract` loads the committed probe and the committed DINOv2 features
  (`data/dinov2_features_frozen.json`) of every primary-labelled gold frame and writes
  `data/h6_all_labels_predictions.json`. Offline since `docs/DECISIONS.md` D127; the
  re-extraction over the network is `scripts/check_dinov2_reextraction.py`.
- The default run is offline: committed files in, `data/h6_all_labels_posthoc.json` and the
  rendered `docs/H6-ALL-LABELS-POSTHOC.md` out. The document carries no typed number.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from distill_rung1 import split_gold_for_calibration_and_eval  # noqa: E402
import h6_posthoc_audit as audit  # noqa: E402
from h6_a8_audit import (  # noqa: E402
    _E10K_SAMPLES,
    _GOLD_SAMPLES,
    _membership_by_id,
    reproduce_gold_split,
    reproduce_stored_split,
)
from h6_negative_diagnostics import (  # noqa: E402
    _CONFIDENCE_LEVEL,
    Row,
    _FixedDistillate,
    _round,
    confidence_diagnostics,
    confusion,
    oracle_ordering,
    _N_RESPLITS,
    resplit_sensitivity,
    risk_coverage,
)

from vernier.distil.cascade import AbstentionCascade, _wilson_lower_bound  # noqa: E402
from vernier.labels.store import HumanLabelStore  # noqa: E402
from vernier.models import HumanLabel  # noqa: E402

OUT_PATH = Path("data/h6_all_labels_posthoc.json")
DOC_PATH = Path("docs/H6-ALL-LABELS-POSTHOC.md")
PREDICTIONS_PATH = Path("data/h6_all_labels_predictions.json")
REGISTERED_RECORD_PATH = Path("data/rung1_distillation.json")
# The bytes of the registered H6 record as committed under D061/D063. A change to that file
# is a change to the registered result and is not something this script may cause or accept.
REGISTERED_RECORD_SHA256 = "5f810d83d940fb8dc05d61a4f1a1916f00ac559fe09d041c2adbf909607f1702"
_REGISTERED_PREDICTIONS_PATH = Path("data/h6_a8_predictions.json")
_LABELS_DIR = Path("data/labels") / "caio"
_STORED_LABELS_PATH = Path("data/rung1_stored_labels.json")
# What `scripts/distill_rung1.py` (no --first-n-gold) wrote in a separate checkout: a full
# refit and feature extraction, network required. Kept as that script wrote it, under a name
# that is not the registered record's.
REFIT_CHECK_PATH = Path("data/h6_all_labels_refit_check.json")
_REFIT_SHARED_FIELDS = (
    "n_calibration_gold",
    "n_eval_gold",
    "target_floor",
    "target_coverage",
    "floor_reached",
    "holds",
    "coverage",
    "agreement_floor",
    "error",
)

Pred = dict[str, tuple[int, float]]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replay_cascade(
    calibration: list[HumanLabel],
    evaluation: list[HumanLabel],
    by_frame: Pred,
    *,
    floor: float,
    target_coverage: float,
) -> dict[str, Any]:
    """The cascade block of `scripts/distill_rung1.py`, on fixed per-frame predictions.

    Same class, same calls, same `holds` rule and same field names as the registered record,
    so the two can be laid side by side. `eval_*` fields are additions: the counts behind the
    two ratios, and the Wilson lower bound on the evaluation half, which the registered rule
    does not apply there (it compares the point agreement to the floor).
    """
    cascade = AbstentionCascade(
        _FixedDistillate(), lambda feats: [float(f[1]) for f in feats], target_floor=floor
    )
    cascade._features_for = lambda frame_id: by_frame[frame_id]  # type: ignore[method-assign]
    out: dict[str, Any] = {
        "n_calibration_gold": len(calibration),
        "n_eval_gold": len(evaluation),
        "target_floor": floor,
        "target_coverage": target_coverage,
    }
    try:
        cascade.calibrate_threshold(calibration)
    except ValueError as exc:
        out.update({"floor_reached": False, "holds": False, "error": str(exc)})
        return out
    coverage, agreement_floor = cascade.coverage_and_floor(evaluation)
    threshold = cascade._threshold
    assert threshold is not None
    answered = [lab for lab in evaluation if by_frame[lab.frame_id][1] >= threshold]
    n_correct = sum(1 for lab in answered if by_frame[lab.frame_id][0] == lab.hands_visible)
    cal_answered = [lab for lab in calibration if by_frame[lab.frame_id][1] >= threshold]
    cal_correct = sum(
        1 for lab in cal_answered if by_frame[lab.frame_id][0] == lab.hands_visible
    )
    out.update(
        {
            "coverage": coverage,
            "agreement_floor": agreement_floor,
            "floor_reached": True,
            "holds": agreement_floor >= floor and coverage >= target_coverage,
            "meets_floor_on_eval": agreement_floor >= floor,
            "meets_target_coverage_on_eval": coverage >= target_coverage,
            "confidence_threshold": threshold,
            "calibration_answered": len(cal_answered),
            "calibration_answered_correct": cal_correct,
            "calibration_coverage": len(cal_answered) / len(calibration),
            "calibration_wilson_lower_bound": _wilson_lower_bound(
                cal_correct, len(cal_answered), _CONFIDENCE_LEVEL
            ),
            "eval_answered": len(answered),
            "eval_answered_correct": n_correct,
            "eval_wilson_lower_bound": _wilson_lower_bound(
                n_correct, len(answered), _CONFIDENCE_LEVEL
            ),
        }
    )
    return out


def _strip_curve(block: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in block.items() if k != "curve"}


def _accuracy_block(rows: list[Row]) -> dict[str, Any]:
    n_correct = sum(1 for p, _, r in rows if p == r)
    return {
        "n": len(rows),
        "n_correct": n_correct,
        "accuracy": n_correct / len(rows),
        "wilson_lower_bound": _wilson_lower_bound(n_correct, len(rows), _CONFIDENCE_LEVEL),
        "reference_class_counts": {
            str(k): v for k, v in sorted(Counter(r for _, _, r in rows).items())
        },
    }


def build(
    registered: dict[str, Any],
    registered_sha256: str,
    primary: list[HumanLabel],
    predictions: dict[str, Any],
    registered_predictions: dict[str, Any],
    refit_check: dict[str, Any],
) -> dict[str, Any]:
    if registered_sha256 != REGISTERED_RECORD_SHA256:
        raise ValueError(
            f"{REGISTERED_RECORD_PATH} has SHA-256 {registered_sha256}, not the registered "
            f"{REGISTERED_RECORD_SHA256}: the registered H6 record was changed"
        )
    floor = float(registered["target_floor"])
    target_coverage = float(registered["target_coverage"])
    n_registered = registered["n_calibration_gold"] + registered["n_eval_gold"]

    by_frame: Pred = {
        r["frame_id"]: (int(r["probe_hands_visible"]), float(r["probe_max_proba"]))
        for r in predictions["gold"]
    }
    if predictions["probe_sha256"] != registered_predictions["probe_sha256"]:
        raise ValueError(f"{PREDICTIONS_PATH} was produced by a different probe")
    gold_ids = set(_membership_by_id(_GOLD_SAMPLES))
    gold = [lab for lab in primary if lab.frame_id in gold_ids]
    missing = [lab.frame_id for lab in gold if lab.frame_id not in by_frame]
    if missing:
        raise ValueError(f"{PREDICTIONS_PATH} lacks {len(missing)} primary-labelled frames")

    # 1. The registered run, replayed. Nothing below is computed unless this is the record.
    reg_cal, reg_eval = reproduce_gold_split(
        primary,
        n_calibration=registered["n_calibration_gold"],
        n_eval=registered["n_eval_gold"],
    )
    registered_ids = [lab.frame_id for lab in reg_cal + reg_eval]
    committed: Pred = {
        r["frame_id"]: (int(r["probe_hands_visible"]), float(r["probe_max_proba"]))
        for r in registered_predictions["gold"]
    }
    differing = [fid for fid in registered_ids if by_frame[fid] != committed[fid]]
    if differing:
        raise ValueError(
            f"{len(differing)} of the registered run's frames carry a different prediction in "
            f"{PREDICTIONS_PATH} than in {_REGISTERED_PREDICTIONS_PATH}"
        )
    replayed = replay_cascade(
        reg_cal, reg_eval, by_frame, floor=floor, target_coverage=target_coverage
    )
    for key in ("n_calibration_gold", "n_eval_gold", "floor_reached", "holds"):
        if replayed[key] != registered[key]:
            raise ValueError(
                f"replaying the registered run gives {key}={replayed[key]!r}, "
                f"{REGISTERED_RECORD_PATH} records {registered[key]!r}"
            )
    if replayed.get("error") != registered.get("error"):
        raise ValueError("replaying the registered run gives a different error message")

    # 2. The same script's rule on every label: one seeded shuffle of all gold, cut in half.
    all_cal, all_eval = split_gold_for_calibration_and_eval(gold)
    all_run = replay_cascade(
        all_cal, all_eval, by_frame, floor=floor, target_coverage=target_coverage
    )

    differing_fields = [
        key for key in _REFIT_SHARED_FIELDS if all_run.get(key) != refit_check.get(key)
    ]
    if differing_fields:
        raise ValueError(
            f"{REFIT_CHECK_PATH} (a full refit run on all labels) differs from the replay "
            f"on {differing_fields}"
        )

    # 3. A split the data suggests and nobody registered: calibrate on the first batch,
    #    evaluate on the batch added later. The two batches differ in arm mix (see below).
    first_batch = gold[:n_registered]
    added_batch = gold[n_registered:]
    batch_run = replay_cascade(
        first_batch, added_batch, by_frame, floor=floor, target_coverage=target_coverage
    )

    def rows(labels: list[HumanLabel]) -> list[Row]:
        return [(*by_frame[lab.frame_id], int(lab.hands_visible)) for lab in labels]

    arm_of = {fid: str(frame.sample) for fid, frame in _membership_by_id(_GOLD_SAMPLES).items()}

    def by_arm(labels: list[HumanLabel]) -> dict[str, Any]:
        return {
            arm: _accuracy_block(rows([lab for lab in labels if arm_of[lab.frame_id] == arm]))
            for arm in sorted({arm_of[lab.frame_id] for lab in labels})
        }

    all_rows = rows(gold)
    resplit = resplit_sensitivity(
        all_rows, n_calibration=len(all_cal), floor=floor, target_coverage=target_coverage
    )
    resplit["caveat"] = (
        f"The redraws reuse the same {len(all_rows)} frames, so they are not independent "
        "replications; they say how much the outcome depends on the split, not how a new "
        "gold set would behave."
    )
    curve_kwargs = {"floor": floor, "target_coverage": target_coverage}

    # docs/DECISIONS.md D202: the audit. The probe's own training and holdout frames are the
    # registered run's seeded draw from the stored vendor labels, reproduced from committed files.
    stored = json.loads(_STORED_LABELS_PATH.read_text())
    train_ids, holdout_ids = reproduce_stored_split(
        stored, n_train=registered["n_train"], n_holdout=registered["n_fidelity_holdout"]
    )
    stored_ids = {rec["frame_id"] for rec in stored}
    e10k_ids = set(_membership_by_id(_E10K_SAMPLES))
    leakage = audit.leakage(
        {
            "probe training frames": train_ids,
            "fidelity holdout": holdout_ids,
            "gold, calibration half": [lab.frame_id for lab in all_cal],
            "gold, evaluation half": [lab.frame_id for lab in all_eval],
        },
        n_stored_labels=len(stored),
        n_gold_membership=len(gold_ids),
        n_gold_membership_in_e10k=len(gold_ids & e10k_ids),
        n_gold_membership_with_stored_label=len(gold_ids & stored_ids),
    )
    cl = {"confidence_level": _CONFIDENCE_LEVEL}
    audit_block = {
        "decision": audit.DECISION,
        "status": "post_hoc",
        "what": (
            "An audit of the figures in this file for leakage, selection, calibration and "
            "wording. It adds no test of the hypothesis and changes no figure outside this key."
        ),
        "leakage": leakage,
        "selection": {
            **audit.selection(
                {
                    "all_labels_calibration_half": rows(all_cal),
                    "all_labels_evaluation_half": rows(all_eval),
                    "all_labels": all_rows,
                    "first_batch": rows(first_batch),
                    "added_batch": rows(added_batch),
                },
                calibration_sizes=(len(all_cal), len(first_batch)),
                resplit_rows=all_rows,
                resplit_n_calibration=len(all_cal),
                n_resplits=_N_RESPLITS,
                **curve_kwargs,
                **cl,
            ),
            "answered_sets": {
                name: {
                    "calibration": audit.answered_set(
                        run["calibration_answered_correct"], run["calibration_answered"], **cl
                    ),
                    "evaluation": audit.answered_set(
                        run["eval_answered_correct"], run["eval_answered"], **cl
                    ),
                }
                for name, run in (
                    ("all_labels_run", all_run),
                    ("first_batch_calibration_added_batch_evaluation", batch_run),
                )
                if "calibration_answered" in run
            },
        },
        "calibration": {"all_labels": audit.calibration(all_rows)},
        "wording": audit.wording(str(DOC_PATH)),
    }
    if (
        audit_block["selection"]["resplit_optimism"]["n_floor_reachable_on_calibration"]
        != resplit["n_floor_reachable_on_calibration"]
    ):
        raise ValueError("the audit's redraws are not the redraws of resplit_sensitivity")

    return {
        "estimand": "post_hoc_diagnostic",
        "registered": False,
        "why_post_hoc": (
            "docs/PRE-REGISTRATION.md registers H6 once, and the run that answered it used "
            "the 93 primary labels held at the time (docs/DECISIONS.md D061). The 60 labels "
            "D085 added were collected after that verdict was known, and this computation "
            "was specified after both. It is reported beside the registered record and does "
            "not replace, amend or re-test it."
        ),
        "registered_record": {
            "path": str(REGISTERED_RECORD_PATH),
            "sha256": registered_sha256,
            "sha256_equals_pinned": True,
            "n_gold": n_registered,
            "n_calibration_gold": registered["n_calibration_gold"],
            "n_eval_gold": registered["n_eval_gold"],
            "floor_reached": registered["floor_reached"],
            "holds": registered["holds"],
            "replayed_through_abstention_cascade": True,
            "n_registered_frames_with_identical_prediction_and_confidence": len(registered_ids),
        },
        "inputs": {
            "predictions": str(PREDICTIONS_PATH),
            "probe_path": predictions["probe_path"],
            "probe_sha256": predictions["probe_sha256"],
            "backbone": predictions["backbone"],
            "retrained": False,
            "why_no_retraining_is_needed": (
                "The probe's training frames are a seeded draw from the stored vendor labels "
                "and never read human gold, so an all-label run refits on the same frames; "
                "only the gold handed to the cascade differs."
            ),
            "target_floor": floor,
            "target_coverage": target_coverage,
            "wilson_confidence_level": _CONFIDENCE_LEVEL,
            "task": "hand count, ternary (0, 1, 2 hands visible)",
            "n_primary_labels": len(primary),
            "n_gold_used": len(gold),
        },
        "all_labels_run": {
            "what": (
                "scripts/distill_rung1.py's cascade step on every primary label: the same "
                "seeded shuffle and half split, the same AbstentionCascade, the same holds "
                "rule. What `make distil DISTIL_ARGS=` computes."
            ),
            **all_run,
            "refit_check": {
                "path": str(REFIT_CHECK_PATH),
                "what": (
                    "The output of one full run of scripts/distill_rung1.py on all labels "
                    "(probe refitted, features re-extracted), written in a separate "
                    "checkout so the registered record was not touched."
                ),
                "fields_compared": [k for k in _REFIT_SHARED_FIELDS if k in refit_check],
                "all_equal_to_replay": True,
                "fidelity_vs_gemini_2_5_flash_equals_registered": (
                    refit_check["fidelity_vs_gemini_2_5_flash"]
                    == registered["fidelity_vs_gemini_2_5_flash"]
                ),
            },
        },
        "first_batch_calibration_added_batch_evaluation": {
            "what": (
                "Threshold calibrated on the registered run's 93 labels, scored on the 60 "
                "added under D085. Not the registered split and not a random one."
            ),
            **batch_run,
        },
        "accuracy_answering_everything": {
            "first_batch": _accuracy_block(rows(first_batch)),
            "added_batch": _accuracy_block(rows(added_batch)),
            "all_labels": _accuracy_block(all_rows),
        },
        "by_sample_arm": {
            "first_batch": by_arm(first_batch),
            "added_batch": by_arm(added_batch),
            "all_labels": by_arm(gold),
        },
        "risk_coverage": {
            "all_labels_calibration_half": _strip_curve(
                risk_coverage(rows(all_cal), **curve_kwargs)
            ),
            "all_labels_evaluation_half": _strip_curve(
                risk_coverage(rows(all_eval), **curve_kwargs)
            ),
            "all_labels": _strip_curve(risk_coverage(all_rows, **curve_kwargs)),
            "first_batch": _strip_curve(risk_coverage(rows(first_batch), **curve_kwargs)),
            "added_batch": _strip_curve(risk_coverage(rows(added_batch), **curve_kwargs)),
        },
        "oracle_ordering": {
            "all_labels_calibration_half": oracle_ordering(rows(all_cal), **curve_kwargs),
            "all_labels": oracle_ordering(all_rows, **curve_kwargs),
        },
        "confidence": {"all_labels": confidence_diagnostics(all_rows)},
        "confusion": {"all_labels_vs_human": confusion(all_rows)},
        "resplit_sensitivity": resplit,
        "audit": audit_block,
        "limits": [
            "Post hoc. The gold set grew after the registered verdict was known, so a "
            "different outcome here is not a registered test passing or failing.",
            "One rater labelled every frame; the added batch was labelled about three times "
            "faster than the first (docs/DECISIONS.md D085).",
            "The added batch has no Ego4D frame, so the 153 labels are not balanced across "
            "the three arms the way the first 93 were.",
            "The evaluation half is scored by point agreement, as the registered rule does; "
            "the Wilson bound on that half is reported beside it and is the smaller number.",
            "The frames carry no participant id, so no interval here is cluster-robust.",
            "Hand count only. The committed probe does not predict manipulation.",
        ],
    }


def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def _f(x: float) -> str:
    return f"{x:.3f}"


def _run_row(name: str, run: dict[str, Any]) -> str:
    split = f"{run['n_calibration_gold']} / {run['n_eval_gold']}"
    if not run["floor_reached"]:
        return f"| {name} | {split} | no | n/a | n/a | n/a | n/a | no |"
    return (
        f"| {name} | {split} | yes, at {_pct(run['calibration_coverage'])} of the calibration "
        f"half ({run['calibration_answered_correct']}/{run['calibration_answered']}) "
        f"| {_pct(run['coverage'])} ({run['eval_answered']}/{run['n_eval_gold']}) "
        f"| {_pct(run['agreement_floor'])} ({run['eval_answered_correct']}/{run['eval_answered']}) "
        f"| {_f(run['eval_wilson_lower_bound'])} "
        f"| {'yes' if run['meets_target_coverage_on_eval'] else 'no'} "
        f"| {'yes' if run['holds'] else 'no'} |"
    )


def render_markdown(d: dict[str, Any]) -> str:
    reg = d["registered_record"]
    inp = d["inputs"]
    run = d["all_labels_run"]
    batch = d["first_batch_calibration_added_batch_evaluation"]
    acc = d["accuracy_answering_everything"]
    rc = d["risk_coverage"]
    rs = d["resplit_sensitivity"]
    au = d["audit"]
    lines: list[str] = []
    add = lines.append

    add("# H6 on all 153 primary labels: a post-hoc diagnostic")
    add("")
    add(
        "Generated by `scripts/h6_all_labels_posthoc.py` (`make h6-all-labels`) from "
        f"`{OUT_PATH}`. Do not edit by hand; `tests/test_h6_all_labels_posthoc.py` fails if "
        "this file differs from a fresh render."
    )
    add("")
    add(
        "**Status: post hoc, not registered.** The registered H6 record is "
        f"`{reg['path']}`, computed on the {reg['n_gold']} primary labels held when it ran. "
        f"That file is unchanged (SHA-256 `{reg['sha256']}`), and H6 "
        f"{'holds' if reg['holds'] else 'does not hold'} on it. Everything below was computed "
        f"after that verdict was known, on a gold set that grew to {inp['n_gold_used']} labels "
        "afterwards. It answers what the same probe and the same rule give on every label. It "
        "does not replace, amend or re-test the registered result."
    )
    add("")
    add(
        f"The committed probe ({inp['backbone']}, `{inp['probe_path']}`) is used and was "
        "not retrained: its training frames never read human gold, so only the gold handed "
        "to the cascade differs. "
        f"For the {reg['n_registered_frames_with_identical_prediction_and_confidence']} "
        "frames of the registered run, the predictions used here equal the committed ones "
        "exactly, and the script replays the registered run through the real "
        "`AbstentionCascade` and refuses to continue unless it reproduces the record. "
        f"One full refit run of `scripts/distill_rung1.py` on all labels, made in a separate "
        f"checkout, is kept as `{run['refit_check']['path']}`; its "
        f"{len(run['refit_check']['fields_compared'])} cascade fields equal the replay's, "
        "and the script refuses to continue if they do not."
    )
    add("")
    add(
        f"Task: {inp['task']}. Target: agreement with human gold of at least "
        f"{inp['target_floor']} at coverage of at least {inp['target_coverage']}; the "
        f"threshold is the lowest whose calibration prefix has a one-sided "
        f"{_pct(inp['wilson_confidence_level'])} Wilson lower bound at or above the floor."
    )
    add("")
    add("## 1. The cascade on the registered labels and on all labels")
    add("")
    add(
        "| run | calibration / evaluation frames | floor reachable on calibration "
        "| evaluation coverage | evaluation agreement | Wilson bound on that agreement "
        "| coverage target met | H6 rule satisfied |"
    )
    add("|---|---|---|---|---|---|---|---|")
    add(
        f"| registered record ({reg['n_gold']} labels) "
        f"| {reg['n_calibration_gold']} / {reg['n_eval_gold']} "
        f"| {'yes' if reg['floor_reached'] else 'no'} | n/a | n/a | n/a | n/a "
        f"| {'yes' if reg['holds'] else 'no'} |"
    )
    add(_run_row(f"post hoc: all {inp['n_gold_used']} labels, seeded half split", run))
    add(_run_row("post hoc: calibrate on first batch, evaluate on added batch", batch))
    add("")
    verdict = "is satisfied" if run["holds"] else "is not satisfied"
    add(
        f"On all {inp['n_gold_used']} labels the H6 rule {verdict}. "
        + (
            "The floor is reachable on the calibration half, at a coverage far below the "
            f"target of {_pct(inp['target_coverage'])}. Reachable is the registered rule's word: "
            "some prefix, out of every prefix scanned, has a Wilson bound at or above the floor. "
            "Section 6 gives that prefix under an exact bound, and how often the scan clears the "
            "floor when the accuracy is at the floor."
            if run["floor_reached"] and not run["meets_target_coverage_on_eval"]
            else "The floor is unreachable on the calibration half at any coverage."
            if not run["floor_reached"]
            else "This is a post-hoc outcome and is not a registered pass."
        )
    )
    add("")
    add("## 2. Accuracy with no abstention")
    add("")
    add("| labels | n | correct | accuracy | Wilson lower bound |")
    add("|---|---|---|---|---|")
    for name, key in (
        ("first batch (registered run)", "first_batch"),
        ("added batch (D085)", "added_batch"),
        ("all labels", "all_labels"),
    ):
        a = acc[key]
        add(
            f"| {name} | {a['n']} | {a['n_correct']} | {_pct(a['accuracy'])} "
            f"| {_f(a['wilson_lower_bound'])} |"
        )
    add("")
    add("By sample arm, all labels:")
    add("")
    add("| arm | n | correct | accuracy | n in first batch | n in added batch |")
    add("|---|---|---|---|---|---|")
    arms = d["by_sample_arm"]
    for arm, a in arms["all_labels"].items():
        add(
            f"| {arm} | {a['n']} | {a['n_correct']} | {_pct(a['accuracy'])} "
            f"| {arms['first_batch'].get(arm, {'n': 0})['n']} "
            f"| {arms['added_batch'].get(arm, {'n': 0})['n']} |"
        )
    add("")
    add("## 3. The risk-coverage curve")
    add("")
    add(
        "Frames sorted by the probe's confidence, most confident first. Each row gives the "
        "prefix with the highest Wilson lower bound and the largest coverage whose bound "
        "still clears the floor."
    )
    add("")
    add(
        "| frames | n | best Wilson bound | at coverage | largest coverage clearing the floor "
        "| accuracy at target coverage |"
    )
    add("|---|---|---|---|---|---|")
    for name, key in (
        ("all labels, calibration half", "all_labels_calibration_half"),
        ("all labels, evaluation half", "all_labels_evaluation_half"),
        ("all labels", "all_labels"),
        ("first batch", "first_batch"),
        ("added batch", "added_batch"),
    ):
        c = rc[key]
        best = c["max_wilson_lower_bound"]
        largest = c["largest_coverage_clearing_floor_with_wilson_bound"]
        at = c["at_target_coverage"]
        add(
            f"| {name} | {c['n']} | {_f(best['value'])} ({best['n_correct']}/{best['k']}) "
            f"| {_pct(best['coverage'])} | {_pct(largest) if largest is not None else 'none'} "
            f"| {_pct(at['n_correct'] / at['k'])} ({at['n_correct']}/{at['k']}) |"
        )
    add("")
    conf = d["confidence"]["all_labels"]
    orc = d["oracle_ordering"]["all_labels"]
    add(
        f"On all labels the probe's confidence separates correct from wrong answers with "
        f"AUROC {_f(conf['auroc_confidence_separates_correct_from_wrong'])} (0.5 is no "
        f"information); {conf['n_wrong_with_confidence_above_0_99']} of its {conf['n_wrong']} "
        "wrong answers carry confidence above 0.99. If every correct answer were ranked above "
        "every wrong one, the largest coverage clearing the floor would be "
        + (
            _pct(orc["largest_coverage_clearing_floor"])
            if orc["largest_coverage_clearing_floor"] is not None
            else "none"
        )
        + ". That is an upper bound from an ordering no real system has."
    )
    add("")
    add("## 4. Sensitivity to the split")
    add("")
    add(
        f"{rs['n_resplits']} random reassignments of the same {inp['n_gold_used']} frames to "
        f"calibration ({rs['n_calibration']}) and evaluation ({rs['n_eval']}), predictions "
        f"fixed. The floor was reachable on the calibration half in "
        f"{rs['n_floor_reachable_on_calibration']} "
        f"({_pct(rs['share_floor_reachable_on_calibration'])}). The H6 rule was satisfied in "
        f"{rs['n_h6_would_hold']} ({_pct(rs['share_h6_would_hold'])})."
    )
    wr = rs["when_reachable"]
    if wr is not None:
        add("")
        add(
            f"Where the floor was reachable, median evaluation coverage was "
            f"{_pct(wr['median_eval_coverage'])} (maximum {_pct(wr['max_eval_coverage'])}), "
            f"and agreement on the answered evaluation frames fell below the floor in "
            f"{_pct(wr['share_eval_accuracy_below_floor'])} of those redraws."
        )
    add("")
    add(rs["caveat"])
    add("")
    add("## 5. Limits")
    add("")
    for item in d["limits"]:
        add(f"- {item}")
    add("")
    add("## 6. Audit: leakage, selection, calibration, wording")
    add("")
    add(
        f"Added by `docs/DECISIONS.md` {au['decision']}, after sections 1 to 5 were published. "
        "Post hoc, like the rest; it re-reads those sections and tests nothing new."
    )
    add("")
    add("### 6.1 Leakage")
    add("")
    lines.extend(audit.render_leakage(au["leakage"]))
    add("### 6.2 What scanning every prefix does to the bound")
    add("")
    lines.extend(
        audit.render_selection(
            au["selection"],
            {
                "all_labels_calibration_half": "all labels, calibration half",
                "all_labels_evaluation_half": "all labels, evaluation half",
                "all_labels": "all labels",
                "first_batch": "first batch",
                "added_batch": "added batch",
            },
            floor=d["inputs"]["target_floor"],
        )
    )
    add(
        "The frames the two post-hoc runs of section 1 answered, under both bounds. The exact "
        "bound is the one that keeps its level when every answer is right."
    )
    add("")
    add("| run | frames | answered, correct | Wilson bound | exact bound |")
    add("|---|---|---|---|---|")
    run_names = {
        "all_labels_run": "all labels, seeded half split",
        "first_batch_calibration_added_batch_evaluation": "first batch calibrates, added batch evaluates",
    }
    for name, halves in au["selection"]["answered_sets"].items():
        for half, s in halves.items():
            add(
                f"| {run_names[name]} | {half} | {s['n_correct']}/{s['n_answered']} "
                f"| {_f(s['wilson_lower_bound'])} | {_f(s['exact_lower_bound'])} |"
            )
    add("")
    add("### 6.3 The calibration figures")
    add("")
    lines.extend(
        audit.render_calibration(
            au["calibration"],
            {"all_labels": "all labels"},
            {"all_labels": d["confidence"]["all_labels"]["expected_calibration_error"]},
        )
    )
    add("### 6.4 Wording")
    add("")
    lines.extend(audit.render_wording(au["wording"]))
    return "\n".join(lines)


def compute() -> dict[str, Any]:
    payload = build(
        json.loads(REGISTERED_RECORD_PATH.read_text()),
        sha256(REGISTERED_RECORD_PATH),
        HumanLabelStore(_LABELS_DIR).read_pass("primary"),
        json.loads(PREDICTIONS_PATH.read_text()),
        json.loads(_REGISTERED_PREDICTIONS_PATH.read_text()),
        json.loads(REFIT_CHECK_PATH.read_text()),
    )
    rounded: dict[str, Any] = _round(payload)
    return rounded


def extract_frame_ids() -> list[str]:
    """Every primary-labelled gold frame, in the order `data/h6_all_labels_predictions.json` uses."""
    gold_frames = _membership_by_id(_GOLD_SAMPLES)
    primary = HumanLabelStore(_LABELS_DIR).read_pass("primary")
    return sorted(lab.frame_id for lab in primary if lab.frame_id in gold_frames)


def extract() -> int:
    """The committed probe's prediction for every primary-labelled gold frame, from the
    committed features (offline since D127; `scripts/check_dinov2_reextraction.py` re-extracts)."""
    from distill_rung1 import _BACKBONE, _PROBE_PATH, load_frozen_features
    from h6_a8_audit import prediction_rows

    committed = json.loads(_REGISTERED_PREDICTIONS_PATH.read_text())
    probe_sha = sha256(_PROBE_PATH)
    if probe_sha != committed["probe_sha256"]:
        print(f"REFUSING: {_PROBE_PATH} is not the probe {_REGISTERED_PREDICTIONS_PATH} scored", file=sys.stderr)
        return 1
    ids = extract_frame_ids()
    rows = prediction_rows(ids, load_frozen_features(ids))
    by_id = {r["frame_id"]: r for r in rows}
    differing = [r["frame_id"] for r in committed["gold"] if by_id.get(r["frame_id"]) != r]
    if differing:
        print(
            f"REFUSING to write {PREDICTIONS_PATH}: {len(differing)} of the "
            f"{len(committed['gold'])} frames in {_REGISTERED_PREDICTIONS_PATH} did not "
            "reproduce exactly",
            file=sys.stderr,
        )
        return 1
    payload = {
        "what": (
            "Per-frame predictions of the committed rung-1 probe for every primary-labelled "
            "gold frame, re-derived without retraining, for the post-hoc all-label H6 "
            "diagnostic. No human label is stored here. The rows shared with "
            f"{_REGISTERED_PREDICTIONS_PATH} are identical to it."
        ),
        "backbone": _BACKBONE,
        "probe_path": str(_PROBE_PATH),
        "probe_sha256": probe_sha,
        "n_rows_identical_to_registered_predictions": len(committed["gold"]),
        "gold": rows,
    }
    PREDICTIONS_PATH.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"wrote {PREDICTIONS_PATH} ({len(rows)} frames)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--extract",
        action="store_true",
        help="re-derive the per-frame predictions from the committed features before the analysis",
    )
    args = parser.parse_args(argv)
    if args.extract:
        code = extract()
        if code:
            return code
    payload = compute()
    OUT_PATH.write_text(json.dumps(payload, indent=2) + "\n")
    DOC_PATH.write_text(render_markdown(payload))
    print(f"wrote {OUT_PATH}")
    print(f"wrote {DOC_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
