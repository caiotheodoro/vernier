"""Wave 4: real analysis off Wave 3's human gold (primary + retest, D057/D058) and the real
`G200-*` live-judge run (`scripts/judge_gold_sets.py`).

Computes, all off real data, nothing synthetic:

- **Intra-rater AC1/kappa** (`R100` falsification gate, `PRE-REGISTRATION.md`'s first-listed
  one): primary vs. retest, matched by `frame_id`. AC1 has no dedicated entry point in
  `agreement.core` by design (see that module's `intra_rater_kappa` docstring) -- built here the
  same way that function builds Cohen's kappa, via the module's own pair/category machinery.
- **H4**: AC1(judge, human) higher for `hand_count` than `manipulation`, for the one judge in
  the panel (`qwen3-vl`).
- **H5**: judge error rate against human gold on `manipulation`, Egocentric (`G200-ego`) vs.
  EPIC-KITCHENS-100 (`G200-epic`) arms of the *primary*-labelled subset, checked against the
  pre-registered >=5pp threshold with EPIC-KITCHENS-100 expected higher.
- **PPI-corrected prevalence**, per domain and task, gold = the primary-labelled subset of that
  arm, unlabelled = the rest of that arm's real 200-frame judged pool (`scripts/judge_gold_sets.py`
  judges all 200, not just the labelled subset, precisely so this has a real unlabelled pool to
  draw power from). `cluster_by=None`: `HumanLabel` carries no shared participant/cluster id
  (D039's disclosed, unfixed gap) -- honestly `why_not_clustered`, not silently unclustered.

Real published figures used as `PrevalenceEstimate.published` (`PRE-REGISTRATION.md`'s frozen
table, `>=1 hand` / active manipulation columns; `hand_count` in this codebase's own PPI
vocabulary means the `>=1 hand` indicator, not "both hands" -- see `estimation/ppi.py`'s
docstring): Egocentric-10K 96.42%/91.66%, Ego4D 67.33%/50.07%, EPIC-KITCHENS-100 90.37%/85.04%.

- **H7 (calibration), a real, disclosed deviation from "P7 only" (D060)**: `PRE-REGISTRATION.md`
  scopes calibration to `P7` because the *retired* closed judges (Gemini/Claude) only ever
  exposed confidence when a prompt explicitly asked for one. The self-hosted `qwen3-vl` judge
  is different -- it derives logprob confidence from its own output distribution on *every*
  call, `P7` or not (`judges/qwen3vl.py`'s own docstring; D052/D053 pinned this). The 600 real
  `G200-*` `P0b` responses already carry real logprob confidence, so `_calibration()` computes
  ECE from that already-collected data against the 93 primary human-gold labels -- no new judge
  calls needed. Flagged in the report's own `note` field, not silently substituted for P7.
  **Manipulation is retracted on the committed runs**: `Qwen3VLJudge` made one call per task
  but stored only the hand-count call's logprob in the single `confidence` slot, so scoring
  that slot against the manipulation answer measured nothing about manipulation. A
  manipulation ECE is computed only from responses carrying a per-task
  `task_confidences["manipulation"]`; without one the block says why it is absent.
- **Vendor agreement and vendor H5** (`vendor_agreement_and_h5`): the same agreement
  statistics and the same H5 contrast for the stored `gemini-2.5-flash` labels, which are the
  labels the published figures come from. Loaded exactly as `scripts/margin_analysis.py`
  loads them.
- **H6 against the constant answer** (`h6_a8_baseline`, `docs/RED-TEAM.md` A8): built by
  `scripts/h6_a8_audit.py` from committed files, no retraining.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from statistics import median
from typing import Any

from scipy.stats import norm

sys.path.insert(0, str(Path(__file__).resolve().parent))

from h6_a8_audit import PREDICTIONS_PATH as _H6_PREDICTIONS_PATH  # noqa: E402
from h6_a8_audit import baseline_report as _h6_baseline_report  # noqa: E402
from margin_analysis import _FRAMES_PATH, _vendor_response  # noqa: E402

from vernier.agreement.core import (  # noqa: E402
    _LABEL_FIELD,
    _RESPONSE_FIELD,
    _categories,
    _cohens_kappa_from_pairs,
    _comparable_pairs,
    _gwet_ac1_from_pairs,
    _raw_agreement_from_pairs,
    cohens_kappa,
    gwet_ac1,
    intra_rater_kappa,
    raw_agreement,
)
from vernier.calibration import build_calibration_report, reliability_bins  # noqa: E402
from vernier.estimation.agreement_ci import (  # noqa: E402
    AC1_BOOTSTRAP_B,
    AC1_BOOTSTRAP_SEED,
    _percentile_ci_from_pairs,
    ac1_bootstrap_ci,
    intra_rater_ac1_bootstrap_ci,
)
from vernier.estimation.ppi import estimate_prevalence  # noqa: E402
from vernier.judges.prompts import PromptVariant  # noqa: E402
from vernier.labels.store import HumanLabelStore  # noqa: E402
from vernier.models import HumanLabel, JudgeResponse, PassType  # noqa: E402
from vernier.sampling.draw import SampleName  # noqa: E402
from vernier.sampling.membership import load_membership  # noqa: E402

_LABEL_STORE_ROOT = Path("data/labels")
_MEMBERSHIP_ROOT = Path("data/membership")
_GOLD_JUDGED_ROOT = Path("data/gold_judged")
_RUNG1_PATH = Path("data/rung1_distillation.json")
_STORED_LABELS_PATH = Path("data/rung1_stored_labels.json")
_RATER = "caio"
_JUDGE = "qwen3-vl"
_VENDOR_JUDGE = "gemini-2.5-flash"
_Z = float(norm.ppf(0.975))
_RETRACTED_STATUS = "retracted_logprob_overwrite"
_WHY_MANIPULATION_ECE_ABSENT = (
    "Qwen3VLJudge stored hc_logprob in the shared confidence slot on all ok frames (D097); "
    "manipulation ECE cannot be computed from committed P0b responses."
)
_VARIANT: PromptVariant = "P0b"
_H5_TOLERANCE_PP = 5.0
# `PRE-REGISTRATION.md`'s samples table: the blind re-label is specified ">=7 days later".
# Kept here as the requirement so the measured separation is reported against it rather than
# compared by eye (`docs/DECISIONS.md` D076).
_RETEST_SEPARATION_REQUIRED_DAYS = 7.0

_SAMPLES: tuple[SampleName, ...] = ("G200-ego", "G200-ego4d", "G200-epic")

# PRE-REGISTRATION.md's frozen headline table -- >=1 hand / active manipulation columns only
# (PPI's own "hand_count" vocabulary is the >=1-hand indicator, not "2 hands"; see ppi.py).
_PUBLISHED: dict[str, dict[str, float]] = {
    "G200-ego": {"hand_count": 0.9642, "manipulation": 0.9166},
    "G200-ego4d": {"hand_count": 0.6733, "manipulation": 0.5007},
    "G200-epic": {"hand_count": 0.9037, "manipulation": 0.8504},
}
# Real domain identifiers (D024's own corpus keys), not the raw FrameRef.corpus field -- that
# field is uniformly "egocentric-10k" across all three G200-* arms (it names the released
# evaluation dataset, not the domain), verified live against real membership data.
_CORPUS_NAME: dict[str, str] = {
    "G200-ego": "egocentric-10k",
    "G200-ego4d": "ego4d",
    "G200-epic": "epic-kitchens-100",
}
_WHY_NOT_CLUSTERED = (
    "HumanLabel carries no shared participant/cluster id with FrameRef (docs/DECISIONS.md D039)"
)


def _load_human_labels(pass_: PassType) -> list[HumanLabel]:
    return HumanLabelStore(_LABEL_STORE_ROOT / _RATER).read_pass(pass_)


def _load_judged(sample: SampleName) -> list[JudgeResponse]:
    path = _GOLD_JUDGED_ROOT / f"{sample}.P0b.json"
    return [JudgeResponse.model_validate(r) for r in json.loads(path.read_text())]


def _frame_ids_by_sample() -> dict[SampleName, set[str]]:
    return {s: {f.frame_id for f in load_membership(s, _MEMBERSHIP_ROOT)} for s in _SAMPLES}


def _intra_rater_ac1(
    primary: list[HumanLabel], retest: list[HumanLabel], task: str
) -> tuple[float, int]:
    """AC1 has no dedicated entry point in `agreement.core` (see `intra_rater_kappa`'s own
    docstring) -- built the same way that function builds Cohen's kappa, using the module's own
    (technically private, but explicitly documented as the intended reuse pattern) pair-building
    machinery."""
    categories = _categories(task)
    label_value = _LABEL_FIELD[task]
    retest_by_frame = {label.frame_id: label for label in retest}
    pairs: list[tuple[object, object]] = []
    for label in primary:
        match = retest_by_frame.get(label.frame_id)
        # D085: a "retest" written before its primary is not a re-read of an earlier answer,
        # it is the first answer arriving second. Adding primary labels late created one such
        # pair; it is excluded here and counted by `_retest_separation` rather than dropped
        # silently.
        if match is not None and match.labelled_at >= label.labelled_at:
            pairs.append((label_value(label), label_value(match)))
    return _gwet_ac1_from_pairs(pairs, categories), len(pairs)


def _retest_separation(primary: list[HumanLabel], retest: list[HumanLabel]) -> dict[str, Any]:
    """How long the rater actually waited between labelling a frame and re-labelling it.

    `PRE-REGISTRATION.md`'s samples table requires ">=7 days later" for the blind re-label,
    because the gate is supposed to measure whether the rubric is decidable and not whether the
    rater remembers the frame. Nothing measured the gap until `docs/DECISIONS.md` D076, so this
    reports it from the labels themselves rather than restating the protocol. It is a property
    of the collected data, not a parameter -- if a future retest is collected at a real
    separation these numbers move on their own.
    """
    retest_by_frame = {label.frame_id: label for label in retest}
    all_gaps = [
        (retest_by_frame[label.frame_id].labelled_at - label.labelled_at).total_seconds() / 86_400.0
        for label in primary
        if label.frame_id in retest_by_frame
    ]
    # Pairs where the retest predates the primary are not re-reads at all (D085).
    inverted = [g for g in all_gaps if g < 0]
    gaps_days = sorted(g for g in all_gaps if g >= 0)
    if not gaps_days:
        return {"n_pairs": 0, "why_absent": "no frame_id appears in both passes"}
    return {
        "n_pairs": len(gaps_days),
        "min_days": gaps_days[0],
        "median_days": median(gaps_days),
        "max_days": gaps_days[-1],
        "required_days": _RETEST_SEPARATION_REQUIRED_DAYS,
        "n_pairs_meeting_requirement": sum(g >= _RETEST_SEPARATION_REQUIRED_DAYS for g in gaps_days),
        "n_pairs_excluded_retest_before_primary": len(inverted),
    }


def _intra_rater(primary: list[HumanLabel], retest: list[HumanLabel]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for task in ("hand_count", "manipulation"):
        ac1, n = _intra_rater_ac1(primary, retest, task)
        result[task] = {
            "ac1": ac1,
            "ac1_ci": intra_rater_ac1_bootstrap_ci(primary, retest, task).model_dump(mode="json"),
            "kappa": intra_rater_kappa(primary, retest, task),
            "n_pairs": n,
        }
    return result


def _h4(primary: list[HumanLabel], judged_by_sample: dict[SampleName, list[JudgeResponse]]) -> dict[str, Any]:
    all_judged = [j for responses in judged_by_sample.values() for j in responses]
    result: dict[str, Any] = {}
    for task in ("hand_count", "manipulation"):
        result[task] = {
            "ac1": gwet_ac1(primary, all_judged, task),
            "ac1_ci": ac1_bootstrap_ci(primary, all_judged, task).model_dump(mode="json"),
            "kappa": cohens_kappa(primary, all_judged, task),
            "raw_agreement": raw_agreement(primary, all_judged, task),
        }
    result["holds"] = result["hand_count"]["ac1"] > result["manipulation"]["ac1"]
    return result


def _task_confidence(response: JudgeResponse, task: str) -> float | None:
    """The logprob confidence that belongs to `task`'s own judge call, or None.

    `Qwen3VLJudge` makes one call per task. Until the per-task `task_confidences` field
    existed, it kept a single `confidence`, taken from the hand-count call whenever that call
    exposed a logprob. That slot is therefore a hand-count confidence and is read as one; it
    is never read as a manipulation confidence, which is what the retracted figure did.
    """
    per_task = getattr(response, "task_confidences", None)
    if per_task is not None:
        confidence = per_task.get(task)
        if confidence is None or confidence.kind != "logprob" or confidence.value is None:
            return None
        return float(confidence.value)
    if task != "hand_count":
        return None
    if response.confidence.kind != "logprob" or response.confidence.value is None:
        return None
    return float(response.confidence.value)


def _calibration(
    primary: list[HumanLabel], judged_by_sample: dict[SampleName, list[JudgeResponse]]
) -> dict[str, Any]:
    """H7, a real, disclosed deviation from `PRE-REGISTRATION.md`'s "P7 only" scoping (D060) --
    see module docstring for why: the self-hosted judge exposes real logprob confidence on
    every call, not just P7, so this reads it straight off the already-collected `P0b`
    responses against the primary human-gold labels. No new judge calls.

    Each task is scored against its own call's confidence (`_task_confidence`). Where no
    matched response carries one for a task, that task's block is a retraction with its
    reason and `n: 0`, never an ECE computed from another task's confidence."""
    all_judged_by_frame = {j.frame_id: j for responses in judged_by_sample.values() for j in responses}
    result: dict[str, Any] = {}
    for task in ("hand_count", "manipulation"):
        label_value = _LABEL_FIELD[task]
        response_value = _RESPONSE_FIELD[task]
        confidences: list[float] = []
        correct: list[bool] = []
        for label in primary:
            response = all_judged_by_frame.get(label.frame_id)
            if response is None or response.status != "ok":
                continue
            confidence = _task_confidence(response, task)
            if confidence is None:
                continue
            confidences.append(confidence)
            correct.append(label_value(label) == response_value(response))
        if not confidences and task == "manipulation":
            result[task] = {
                "status": _RETRACTED_STATUS,
                "why_absent": _WHY_MANIPULATION_ECE_ABSENT,
                "n": 0,
                "judge": _JUDGE,
                "task": task,
                "subset": "G200-primary-labelled",
            }
            continue
        bins = reliability_bins(confidences, correct)
        report = build_calibration_report(
            judge=_JUDGE,
            task=task,
            subset="G200-primary-labelled",
            confidence_kind="logprob",
            bins=bins,
        )
        result[task] = {**report.model_dump(mode="json"), "n": len(confidences)}
    return result


def _h5(
    primary: list[HumanLabel],
    judged_by_sample: dict[SampleName, list[JudgeResponse]],
    frame_ids_by_sample: dict[SampleName, set[str]],
) -> dict[str, Any]:
    error_rates: dict[str, dict[str, Any]] = {}
    for sample in ("G200-ego", "G200-epic"):
        arm_ids = frame_ids_by_sample[sample]
        arm_labels = [label for label in primary if label.frame_id in arm_ids]
        agreement = raw_agreement(arm_labels, judged_by_sample[sample], "manipulation")
        error_rates[sample] = {"n": len(arm_labels), "error_rate": 1 - agreement}

    diff_pp = (error_rates["G200-epic"]["error_rate"] - error_rates["G200-ego"]["error_rate"]) * 100
    return {
        "egocentric": error_rates["G200-ego"],
        "epic_kitchens": error_rates["G200-epic"],
        "diff_pp": diff_pp,
        "epic_kitchens_higher": error_rates["G200-epic"]["error_rate"] > error_rates["G200-ego"]["error_rate"],
        "holds": diff_pp >= _H5_TOLERANCE_PP,
    }


def _wilson(k: int, n: int) -> tuple[float, float]:
    """95% Wilson score interval for k successes in n, as proportions."""
    p = k / n
    z2 = _Z * _Z
    denom = 1.0 + z2 / n
    centre = (p + z2 / (2.0 * n)) / denom
    half = _Z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def newcombe_diff_ci_pp(k_a: int, n_a: int, k_b: int, n_b: int) -> dict[str, Any]:
    """95% interval for the difference of two independent proportions, a minus b, in pp.

    Newcombe's hybrid score interval (1998, method 10): each arm's Wilson limits combined in
    quadrature. It stays inside [-100, 100] and behaves at small counts, where the Wald
    interval does not.
    """
    p_a, p_b = k_a / n_a, k_b / n_b
    lo_a, hi_a = _wilson(k_a, n_a)
    lo_b, hi_b = _wilson(k_b, n_b)
    diff = p_a - p_b
    lo = diff - math.sqrt((p_a - lo_a) ** 2 + (hi_b - p_b) ** 2)
    hi = diff + math.sqrt((hi_a - p_a) ** 2 + (p_b - lo_b) ** 2)
    return {"lo": lo * 100, "hi": hi * 100, "level": 0.95, "method": "newcombe-hybrid-score"}


def at_least_one_hand(hands_visible: object) -> bool:
    """The at-least-one-hand coding of a ternary hand count."""
    if isinstance(hands_visible, bool) or not isinstance(hands_visible, int):
        raise TypeError(f"hand count must be an int, got {hands_visible!r}")
    return hands_visible >= 1


def agreement_from_pairs(
    pairs: list[tuple[object, object]], categories: tuple[object, ...]
) -> dict[str, Any]:
    """AC1 with its bootstrap interval, kappa and raw agreement for already-matched pairs.

    The entry points in `agreement.core` are keyed by task and know two codings. The
    at-least-one-hand coding is a third, so it is built from pairs with the same private
    machinery those entry points use.
    """
    return {
        "n": len(pairs),
        "ac1": _gwet_ac1_from_pairs(pairs, categories),
        "ac1_ci": _percentile_ci_from_pairs(
            pairs, categories, B=AC1_BOOTSTRAP_B, seed=AC1_BOOTSTRAP_SEED
        ).model_dump(mode="json"),
        "kappa": _cohens_kappa_from_pairs(pairs, categories),
        "raw_agreement": _raw_agreement_from_pairs(pairs),
    }


def _load_vendor_gold_responses(primary: list[HumanLabel]) -> list[JudgeResponse]:
    """The vendor's stored `gemini-2.5-flash` label for each primary-labelled frame.

    The same source and the same constructor as `scripts/margin_analysis.py`'s
    `_vendor_full_arm`: the `g` entry of `space/public/data/frames.json`. A labelled frame
    with no stored vendor label is left out here and counted by the caller.
    """
    frames = {f["id"]: f for f in json.loads(_FRAMES_PATH.read_text())}
    return [
        _vendor_response(lab.frame_id, frames[lab.frame_id]["g"]["h"], frames[lab.frame_id]["g"]["m"])
        for lab in primary
        if frames.get(lab.frame_id, {}).get("g")
    ]


def _vendor_agreement_and_h5(
    primary: list[HumanLabel],
    vendor: list[JudgeResponse],
    frame_ids_by_sample: dict[SampleName, set[str]],
) -> dict[str, Any]:
    """Agreement with human gold, and the H5 contrast, for the vendor's own stored labels.

    H4 and H5 are registered on the live open judge and stay as they are above. This block is
    the same arithmetic on the judge whose labels the published figures are made of. It was
    not registered for this judge and is reported as post hoc.
    """
    agreement: dict[str, Any] = {}
    for task in ("hand_count", "manipulation"):
        agreement[task] = agreement_from_pairs(_comparable_pairs(primary, vendor, task), _categories(task))
    ge1_pairs: list[tuple[object, object]] = [
        (at_least_one_hand(h), at_least_one_hand(v))
        for h, v in _comparable_pairs(primary, vendor, "hand_count")
    ]
    agreement["hand_ge1"] = agreement_from_pairs(ge1_pairs, (False, True))

    arms: dict[str, dict[str, Any]] = {}
    for sample in ("G200-ego", "G200-epic"):
        arm_ids = frame_ids_by_sample[sample]
        pairs = _comparable_pairs(
            [label for label in primary if label.frame_id in arm_ids], vendor, "manipulation"
        )
        errors = sum(1 for a, b in pairs if a != b)
        lo, hi = _wilson(errors, len(pairs))
        arms[sample] = {
            "n": len(pairs),
            "n_errors": errors,
            "error_rate": errors / len(pairs),
            "error_rate_wilson_ci": {"lo": lo, "hi": hi, "level": 0.95},
        }
    ego, epic = arms["G200-ego"], arms["G200-epic"]
    diff_pp = (epic["error_rate"] - ego["error_rate"]) * 100
    return {
        "judge": _VENDOR_JUDGE,
        "status": "post_hoc",
        "source": f"{_FRAMES_PATH}#g, loaded as scripts/margin_analysis.py loads it",
        "n_primary": len(primary),
        "n_with_vendor_label": len(vendor),
        "agreement": agreement,
        "H5": {
            "task": "manipulation",
            "egocentric": ego,
            "epic_kitchens": epic,
            "diff_pp": diff_pp,
            "diff_ci_pp": newcombe_diff_ci_pp(epic["n_errors"], epic["n"], ego["n_errors"], ego["n"]),
            "diff_is": "epic_kitchens minus egocentric, the sign convention of H5 above",
            "epic_kitchens_higher": epic["error_rate"] > ego["error_rate"],
            "holds": diff_pp >= _H5_TOLERANCE_PP,
        },
    }


def _h6_a8_baseline(primary: list[HumanLabel]) -> dict[str, Any]:
    predictions = (
        json.loads(_H6_PREDICTIONS_PATH.read_text()) if _H6_PREDICTIONS_PATH.is_file() else None
    )
    return _h6_baseline_report(
        json.loads(_RUNG1_PATH.read_text()),
        json.loads(_STORED_LABELS_PATH.read_text()),
        primary,
        predictions,
    )


def _ppi_per_domain(
    primary: list[HumanLabel],
    judged_by_sample: dict[SampleName, list[JudgeResponse]],
    frame_ids_by_sample: dict[SampleName, set[str]],
) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for sample in judged_by_sample:
        arm_ids = frame_ids_by_sample[sample]
        gold = [label for label in primary if label.frame_id in arm_ids]
        judged = judged_by_sample[sample]
        results[sample] = {}
        for task in ("hand_count", "manipulation"):
            estimate = estimate_prevalence(
                corpus=_CORPUS_NAME[sample],
                task=task,
                prompt_variant=_VARIANT,
                judge=_JUDGE,
                gold=gold,
                judged=judged,
                published=_PUBLISHED[sample][task],
                cluster_by=None,
                why_not_clustered=_WHY_NOT_CLUSTERED,
            )
            results[sample][task] = estimate.model_dump(mode="json")
    return results


def main() -> int:
    primary = _load_human_labels("primary")
    retest = _load_human_labels("retest")
    judged_by_sample = {sample: _load_judged(sample) for sample in _SAMPLES}
    frame_ids_by_sample = _frame_ids_by_sample()

    output = {
        "n_primary": len(primary),
        "n_retest": len(retest),
        "intra_rater": _intra_rater(primary, retest),
        "retest_separation": _retest_separation(primary, retest),
        "H4": _h4(primary, judged_by_sample),
        "H5": _h5(primary, judged_by_sample, frame_ids_by_sample),
        "ppi": _ppi_per_domain(primary, judged_by_sample, frame_ids_by_sample),
        "H7_calibration": _calibration(primary, judged_by_sample),
        "vendor_agreement_and_h5": _vendor_agreement_and_h5(
            primary, _load_vendor_gold_responses(primary), frame_ids_by_sample
        ),
        "h6_a8_baseline": _h6_a8_baseline(primary),
    }
    out_path = Path("data/wave4_analysis.json")
    out_path.write_text(json.dumps(output, indent=2))
    print(json.dumps(output, indent=2))
    print(f"\nwrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
