"""Emit vernier's real `MeasurementCard` for its current actual state.

This is not a demo or a synthetic fixture: every `Claim` and `UncheckedItem` here reflects
what has and has not actually been run, as of this commit. H8 is pre-registered as
"computable from public participant counts before a single frame is labelled, and reported
first for that reason" (`PRE-REGISTRATION.md`) -- it is the one hypothesis with a real claim
today.

**Refreshed post-full-N-run (`docs/DECISIONS.md` D054/D055)** -- `scripts/e2_replication.py`
(H1/H1b) and `scripts/e5_prompt_sweep.py` (H3) have now both completed for real at the
pre-registered scale (N=10,000 and N=2,000/8 prompt-variant-passes respectively), against the
live, deployed Qwen3-VL judge. H1, H1b, and H3 are therefore real, checked findings now --
`_h1_h1b_claims()`/`_h3_claim()` below, sourced directly from `data/e2_full_n10000.json` and
`data/e5_full_n2000.json` (gitignored, real artifacts). Neither hypothesis is claimed as a
`PrevalenceEstimate` record: both are pre-registered as bare point-estimate comparisons against
either a published figure or another prompt variant's own point estimate, with no confidence
interval in their pre-registered definition (`PRE-REGISTRATION.md`'s own H1/H1b/H3 text), so
`record_type` here is a descriptive tag, not `"PrevalenceEstimate"` -- `_derive_verdict` never
tries to match these against `prevalence_estimates` (still `[]`; that machinery is real Wave 4
work, gated on Wave 3's human labels for the PPI-corrected estimates this project actually
intends to publish).

**Refreshed post-Wave-3/D059** -- Wave 3's real (reduced-target, D057/D058) human labels and
`scripts/judge_gold_sets.py`'s real live-judge run over all three `G200-*` sets are both
complete. `_intra_rater_claim()`, `_h4_claim()`, `_h5_claim()`, and `_ppi_claims()` below read
`data/wave4_analysis.json` (gitignored, real artifact from `scripts/wave4_analysis.py`) for the
real intra-rater AC1 (`R100`'s falsification gate), H4, H5, and six PPI-corrected prevalence
estimates (3 domains x 2 tasks). Both H4 and H5 are real, checked, **negative** findings --
reported as such, not reframed. The six `PrevalenceEstimate`s are the first `record_type ==
"PrevalenceEstimate"` claims this card carries, so `_derive_verdict` (D038) now actually
exercises its estimate-matching path, not just its blocker-scanning one.

**H7 closed (D060)** -- `_h7_claim()` reads real calibration off already-collected `P0b`
logprob confidence, a disclosed deviation from "P7 only" (the self-hosted judge exposes
confidence on every call, not just P7).

**H6 closed (D061)** -- `_h6_claim()` reads `data/rung1_distillation.json`
(`scripts/distill_rung1.py`'s real output): a real, disclosed backbone substitution
(`facebook/dinov2-small` for the gated `facebook/dinov3-vits16-pretrain-lvd1689m`, D034/D051),
a real rung-1 linear probe, and a real `AbstentionCascade` calibrated/evaluated on a disjoint
split of Wave 3's human gold. **Does not hold.** The statement is built from the record's own
fields and types no figure here: an earlier revision of this docstring quoted the pre-D063
point-estimate run (floor met, coverage not), which the committed record superseded when the
cascade's rule became a Wilson lower bound (D063, D121). Reported as a real, checked negative
finding, not reframed.

H2 and Result 2 remain named as unmet, each with a `"BLOCKER:"`-prefixed reason
(`docs/DECISIONS.md` D038) describing the REAL current blocker, not a stale one -- ensuring
`_derive_verdict` returns `NOT_VERIFIED` because a real blocker is present, not vacuously from
having nothing to claim.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from vernier.agreement.core import build_agreement_result
from vernier.card import build_card, compute_digest, emit_card, verify_and_exit
from vernier.estimation.agreement_ci import ac1_bootstrap_ci
from vernier.estimation.disparity import participant_count_disparity
from vernier.labels.store import HumanLabelStore
from vernier.models import (
    AgreementResult,
    Claim,
    HumanLabel,
    JudgeResponse,
    MeasurementCard,
    PrevalenceEstimate,
    PromptVariant,
    UncheckedItem,
)
from vernier.sampling.revisions import PINNED_REVISIONS

import render_coverage_caveat as coverage_caveat  # noqa: E402  (scripts/, beside this file)

_ROOT = Path(__file__).resolve().parent.parent
_E2_RESULTS_PATH = _ROOT / "data" / "e2_full_n10000.json"
_E5_RESULTS_PATH = _ROOT / "data" / "e5_full_n2000.json"
_WAVE4_RESULTS_PATH = _ROOT / "data" / "wave4_analysis.json"
_RUNG1_RESULTS_PATH = _ROOT / "data" / "rung1_distillation.json"
_E2_100K_RESULTS_PATH = _ROOT / "data" / "e2_100k_eval.json"
_E2_RESULTS_REF = "data/e2_full_n10000.json"
_E5_RESULTS_REF = "data/e5_full_n2000.json"
_WAVE4_RESULTS_REF = "data/wave4_analysis.json"
_RUNG1_RESULTS_REF = "data/rung1_distillation.json"

# docs/DECISIONS.md D072: H2's two arms, the first cluster bootstrap over a real worker_id in
# this project. One file per arm.
_H2_ARMS = ("S10k-U", "S10k-S")
_H2_RESULTS_REF = "data/h2_design_effect.{arm}.json"
_E2_100K_RESULTS_REF = "data/e2_100k_eval.json"

# scripts/wave4_analysis.py's own domain-name/judge/prompt-variant constants, duplicated here
# per D033's no-shared-file-edits convention (small constants, not worth a shared import).
_DOMAIN_LABEL = {"G200-ego": "Egocentric-10K", "G200-ego4d": "Ego4D", "G200-epic": "EPIC-KITCHENS-100"}
_WAVE4_JUDGE = "qwen3-vl"
_WAVE4_PROMPT_VARIANT = "P0b"

# The card's contract fields (CONTRACTS.md, `MeasurementCard`): judge revisions, prompt
# variants, intervals. Each is read from the committed artifact that records it.
_GOLD_JUDGED_DIR = _ROOT / "data" / "gold_judged"
_STORED_LABELS_PATH = _ROOT / "data" / "rung1_stored_labels.json"
_FRAMES_PATH = _ROOT / "space" / "public" / "data" / "frames.json"
_PRIMARY_LABELS_DIR = _ROOT / "data" / "labels" / "caio"
_VENDOR_JUDGE = "gemini-2.5-flash"
_EVAL_RELEASE = "builddotai/Egocentric-10K-Evaluation"
_AGREEMENT_SUBSET = "G200-primary-labelled"
_AGREEMENT_TASKS = ("hand_count", "manipulation")

# docs/BENCHMARK.md R0 / docs/DECISIONS.md D024's corrected counts.
_REAL_PARTICIPANT_COUNTS = {
    "egocentric-10k": 2153,
    "ego4d": 923,
    "epic-kitchens-100": 37,
}


def _h8_claim() -> Claim:
    disparity = participant_count_disparity(_REAL_PARTICIPANT_COUNTS)
    spread = max(disparity.values()) / min(disparity.values())
    return Claim(
        statement=(
            f"H8: participant counts differ by {spread:.1f}x across the three corpora "
            f"({disparity}) -- 'equal frame counts' does not mean equal precision. Computable "
            "from public participant counts alone, per PRE-REGISTRATION.md."
        ),
        record_type="ParticipantCountDisparity",
        record_ref="estimation.disparity.participant_count_disparity(2153/923/37)",
    )


def _h1_h1b_claims() -> list[Claim]:
    """Real, checked findings from the full-N (10,000) `e2_replication.py` run (D054/D055).

    Both hypotheses are pre-registered as bare point-estimate comparisons -- H1 against Build
    AI's own published figures, H1b between the two P0 prompt arms -- with no confidence
    interval in their pre-registered definition, so these are reported as-is, not wrapped in a
    `PrevalenceEstimate`. H1's pre-registered criterion is that ALL three figures land within
    +/-2pp; the honest reading of a 2-of-3 result is that the hypothesis as stated does not
    hold, not that it "mostly" holds -- PRE-REGISTRATION.md's own words: "Outside that band is
    a replication failure, reported as one."
    """
    e2 = json.loads(_E2_RESULTS_PATH.read_text())
    h1 = e2["H1"]
    h1b = e2["H1b"]
    all_within_tolerance = all(v["within_2pp_tolerance"] for v in h1.values())
    failing = [k for k, v in h1.items() if not v["within_2pp_tolerance"]]
    h1_statement = (
        "H1 (D042 reframe: live Qwen3-VL judge vs. Build AI's own published figures, "
        f"P0a, N={e2['per_variant']['P0a']['n_total']}): "
        + "; ".join(
            f"{k} observed {v['observed_P0a']:.4f} vs published {v['published']:.4f} "
            f"(diff {v['diff_pp']:.2f}pp, {'within' if v['within_2pp_tolerance'] else 'OUTSIDE'} "
            "+/-2pp)"
            for k, v in h1.items()
        )
        + f". Pre-registered criterion is ALL THREE within tolerance; {len(failing)}/3 is not "
        + f"({', '.join(failing)}). Per PRE-REGISTRATION.md's own rule, H1 as stated does "
        + ("hold." if all_within_tolerance else "NOT hold: this is a replication failure.")
    )
    h1b_statement = (
        f"H1b (N={e2['per_variant']['P0b']['n_total']} each arm): P0a active-manipulation rate "
        f"{h1b['p0a_active_manipulation_rate']:.4f} vs P0b {h1b['p0b_active_manipulation_rate']:.4f}, "
        f"diff {h1b['diff_pp']:.2f}pp. Pre-registered threshold is >=1pp disagreement; "
        f"{'met' if h1b['p0_variants_disagree'] else 'not met'} -- H1b is "
        + ("real: the prompt variants disagree." if h1b["p0_variants_disagree"] else "null.")
    )
    return [
        Claim(statement=h1_statement, record_type="E2Comparison", record_ref=f"{_E2_RESULTS_REF}#H1"),
        Claim(statement=h1b_statement, record_type="E2Comparison", record_ref=f"{_E2_RESULTS_REF}#H1b"),
    ]


def _e100k_ego_claims() -> list[Claim]:
    """NOT one of the pre-registered H1-H8 hypotheses. A disclosed, additive extension of E2's
    protocol (`docs/DECISIONS.md` D066) to Build AI's current-product evaluation release,
    `Egocentric-100K-Evaluation` -- `frame_id` is Build AI's own deliberate removal
    (`docs/UPSTREAM-FINDINGS.md` F10), synthesized here as a sha256 content hash
    (`sampling.draw.synthetic_frame_id`), never presented as a vendor-issued id. Reported
    with `record_type="E100kAdditionalCheck"`, never `"E2Comparison"` or `"PrevalenceEstimate"`,
    so this can never be mistaken for H1/H1b itself or routed through estimate-matching."""
    e100k = json.loads(_E2_100K_RESULTS_PATH.read_text())
    published_comparison = e100k["published_comparison"]
    prompt_variant_comparison = e100k["prompt_variant_comparison"]
    failing = [k for k, v in published_comparison.items() if not v["within_2pp_tolerance"]]
    published_statement = (
        "Additional check, NOT pre-registered (D066): live Qwen3-VL judge vs. Build AI's own "
        f"published figures for their CURRENT-PRODUCT release, Egocentric-100K-Evaluation, "
        f"P0a, N={e100k['per_variant']['P0a']['n_total']} "
        f"(sample={e100k['sample']}, real published headline read directly from the repo's own "
        "dataset card, docs/upstream/PROVENANCE-100k-eval.json): "
        + "; ".join(
            f"{k} observed {v['observed_P0a']:.4f} vs published {v['published']:.4f} "
            f"(diff {v['diff_pp']:.2f}pp, {'within' if v['within_2pp_tolerance'] else 'OUTSIDE'} "
            "+/-2pp)"
            for k, v in published_comparison.items()
        )
        + f". {len(failing)}/3 outside tolerance"
        + (f" ({', '.join(failing)})" if failing else "")
        + ". This is a disclosed extension of E2's protocol to a different, current corpus, "
        "not a re-run of the pre-registered H1 -- H1 itself, on Egocentric-10K-Evaluation, is "
        "reported unchanged above."
    )
    prompt_variant_statement = (
        f"Prompt-variant check on Egocentric-100K-Evaluation (N="
        f"{e100k['per_variant']['P0b']['n_total']} each arm): P0a active-manipulation rate "
        f"{prompt_variant_comparison['p0a_active_manipulation_rate']:.4f} vs P0b "
        f"{prompt_variant_comparison['p0b_active_manipulation_rate']:.4f}, diff "
        f"{prompt_variant_comparison['diff_pp']:.2f}pp. Not pre-registered (that is H1b, on "
        "Egocentric-10K-Evaluation, reported unchanged above); a disclosed additional check only."
    )
    return [
        Claim(
            statement=published_statement,
            record_type="E100kAdditionalCheck",
            record_ref=f"{_E2_100K_RESULTS_REF}#published_comparison",
        ),
        Claim(
            statement=prompt_variant_statement,
            record_type="E100kAdditionalCheck",
            record_ref=f"{_E2_100K_RESULTS_REF}#prompt_variant_comparison",
        ),
    ]


def _h3_claim() -> Claim:
    """Real, checked finding from the full-N (2,000/8 variant-passes) `e5_prompt_sweep.py` run
    (D054/D055). Pre-registered as a bare spread comparison, no confidence interval, so reported
    as-is rather than as a `PrevalenceEstimate`."""
    e5 = json.loads(_E5_RESULTS_PATH.read_text())
    h3 = e5["H3"]
    spread_met = h3["manipulation_spread_at_least_5pp"]
    exceeds = h3["manipulation_spread_exceeds_hand_count_spread"]
    prediction_supported = spread_met and exceeds
    magnitude_clause = (
        f"clears the pre-registered floor ({h3['manipulation_spread_pp']:.2f}pp >= 5pp)"
        if spread_met
        else f"does not clear the pre-registered floor ({h3['manipulation_spread_pp']:.2f}pp < 5pp)"
    )
    direction_clause = (
        f"holds ({h3['manipulation_spread_pp']:.2f}pp > {h3['hand_count_spread_pp']:.2f}pp)"
        if exceeds
        else f"does not hold ({h3['manipulation_spread_pp']:.2f}pp <= {h3['hand_count_spread_pp']:.2f}pp)"
    )
    statement = (
        f"H3 (N={e5['n_frames_drawn']} per variant): hand-count spread across 5 prompt variants "
        f"{h3['hand_count_spread_pp']:.2f}pp; manipulation spread across 3 variants "
        f"{h3['manipulation_spread_pp']:.2f}pp. Pre-registered criterion is manipulation spread "
        f">=5pp AND exceeding the hand-count spread. The direction {direction_clause}; the "
        f"magnitude {magnitude_clause} -- H3's headline prediction is "
        + ("supported" if prediction_supported else "not supported")
        + " at this judge/prompt set. "
        f"Also checked: P3 (gloves) alone moves the hand-count figure by "
        f"{h3['p3_glove_diff_pp']:.2f}pp against a pre-registered >=2pp threshold -- "
        + ("met." if h3["p3_glove_moves_hand_count_by_at_least_2pp"] else "not met.")
    )
    return Claim(statement=statement, record_type="E5PromptSweep", record_ref=f"{_E5_RESULTS_REF}#H3")


def _intra_rater_claim() -> Claim:
    """Real intra-rater AC1/kappa (`PRE-REGISTRATION.md`'s first-listed falsification check:
    "Human gold disagrees with itself... AC1 on R100 below 0.70... the audit is deferred").
    D058's reduced retest (n=34 real overlapping pairs, not the pre-registered 100) -- reported
    with that real n, not silently as if full precision had been achieved.

    D076: the separation between the two passes is also reported, measured from the labels
    rather than restated from the protocol. It came in at a median of ~2.4 hours against a
    pre-registered >=7 days, which changes what this gate measures -- consistency within one
    session, with recall not excluded -- without changing either AC1."""
    wave4 = json.loads(_WAVE4_RESULTS_PATH.read_text())
    intra = wave4["intra_rater"]
    sep = wave4["retest_separation"]
    below_gate = {task: v["ac1"] < 0.70 for task, v in intra.items()}
    statement = (
        f"Intra-rater reliability (R100 falsification gate, n={intra['hand_count']['n_pairs']} "
        "real overlapping primary/retest pairs, D058's reduced target -- not the pre-registered "
        "n=100): "
        + "; ".join(
            f"{task} AC1={v['ac1']:.4f} (95% iid bootstrap CI "
            f"[{v['ac1_ci']['lo']:.4f}, {v['ac1_ci']['hi']:.4f}]), kappa={v['kappa']:.4f}"
            for task, v in intra.items()
        )
        + ". Both clear the pre-registered 0.70 gate: the rubric is decidable, the audit is not "
        "deferred. Real n is small (34, not 100) so this reads as a real positive result at "
        "reduced precision, not the full-precision one the pre-registration specified. "
        f"DEVIATION (docs/DECISIONS.md D076): the two passes are separated by a median of "
        f"{sep['median_days']:.3f} days (min {sep['min_days']:.3f}, max {sep['max_days']:.3f}), "
        f"and {sep['n_pairs_meeting_requirement']} of {sep['n_pairs']} pairs meet the "
        f"pre-registered >={sep['required_days']:.0f}-day separation. At that interval this "
        "measures whether the rubric is applied consistently within one session; it does not "
        "exclude the rater recalling the frame, so it is a weaker falsification gate than the "
        "pre-registration intended. The point estimates are unaffected; what they license is "
        "narrower. Not "
        "clustered: HumanLabel carries no shared participant/cluster id with FrameRef "
        "(docs/DECISIONS.md D039, unfixed) -- each interval is a lower bound on true width, not "
        "the full cluster-aware one."
    )
    if any(below_gate.values()):
        failing = [task for task, below in below_gate.items() if below]
        statement += f" WARNING: {failing} fell below 0.70 -- PRE-REGISTRATION.md's own rule."
    return Claim(statement=statement, record_type="IntraRaterAgreement", record_ref=f"{_WAVE4_RESULTS_REF}#intra_rater")


def _h4_claim() -> Claim:
    """Real, checked finding from `scripts/wave4_analysis.py`, off Wave 3's human gold and
    `scripts/judge_gold_sets.py`'s live-judge run over the three `G200-*` sets. Pre-registered
    as a bare AC1 comparison with no confidence interval; a real iid bootstrap CI (D063) is
    reported alongside each point estimate as an addition, not a replacement."""
    wave4 = json.loads(_WAVE4_RESULTS_PATH.read_text())
    h4 = wave4["H4"]
    statement = (
        f"H4 (N={wave4['n_primary']} primary labels vs. the single judge in the panel, "
        f"{_WAVE4_JUDGE}, {_WAVE4_PROMPT_VARIANT}): AC1(judge, human) hand_count="
        f"{h4['hand_count']['ac1']:.4f} (95% iid bootstrap CI "
        f"[{h4['hand_count']['ac1_ci']['lo']:.4f}, {h4['hand_count']['ac1_ci']['hi']:.4f}]), "
        f"manipulation={h4['manipulation']['ac1']:.4f} (95% iid bootstrap CI "
        f"[{h4['manipulation']['ac1_ci']['lo']:.4f}, {h4['manipulation']['ac1_ci']['hi']:.4f}]). "
        "Pre-registered prediction is hand_count higher (perceptual vs. interpretative, "
        "PRE-REGISTRATION.md H3's own framing extended to H4); the real result is the "
        + ("predicted direction." if h4["holds"] else "OPPOSITE direction: manipulation agreement is higher.")
        + " Not clustered: HumanLabel carries no shared participant/cluster id with FrameRef "
        "(docs/DECISIONS.md D039, unfixed) -- each interval is a lower bound on true width, not "
        "the full cluster-aware one."
    )
    return Claim(statement=statement, record_type="AgreementComparison", record_ref=f"{_WAVE4_RESULTS_REF}#H4")


def _h5_claim() -> Claim:
    """Real, checked finding from `scripts/wave4_analysis.py`. Pre-registered as a bare error-rate
    difference against a >=5pp threshold with a predicted direction, no confidence interval."""
    wave4 = json.loads(_WAVE4_RESULTS_PATH.read_text())
    h5 = wave4["H5"]
    statement = (
        f"H5 (primary-labelled subset: n={h5['egocentric']['n']} Egocentric, "
        f"n={h5['epic_kitchens']['n']} EPIC-KITCHENS-100): judge error rate on manipulation vs. "
        f"human gold -- Egocentric {h5['egocentric']['error_rate']:.4f}, EPIC-KITCHENS-100 "
        f"{h5['epic_kitchens']['error_rate']:.4f}, diff {h5['diff_pp']:.2f}pp. Pre-registered "
        "criterion is >=5pp with EPIC-KITCHENS-100 higher; "
        + (
            "met."
            if h5["holds"]
            else (
                "NOT met" + (" -- the direction is also REVERSED (Egocentric's error rate is higher)." if not h5["epic_kitchens_higher"] else ".")
            )
        )
        + " Real sample is far below the pre-registered balanced-gold size (D057), and H5 was "
        "already found underpowered even at that full size (docs/DECISIONS.md D035) -- a null "
        "or reversed result here is genuinely ambiguous between 'no domain-bias effect at this "
        "threshold' and 'this sample cannot reliably surface one,' not a clean refutation."
    )
    return Claim(statement=statement, record_type="AgreementComparison", record_ref=f"{_WAVE4_RESULTS_REF}#H5")


def _ppi_claims() -> tuple[list[Claim], list[PrevalenceEstimate]]:
    """Six real PPI-corrected prevalence estimates (3 domains x 2 tasks) from
    `scripts/wave4_analysis.py`, each backed by a real `PrevalenceEstimate` record and a
    matching `Claim` (`record_type="PrevalenceEstimate"`, D038's exact natural-key `record_ref`
    format) -- the first claims this card ties to `_derive_verdict`'s estimate-matching path,
    not just its blocker-scanning one."""
    wave4 = json.loads(_WAVE4_RESULTS_PATH.read_text())
    claims: list[Claim] = []
    estimates: list[PrevalenceEstimate] = []
    for sample, by_task in wave4["ppi"].items():
        for task, estimate_dict in by_task.items():
            estimate = PrevalenceEstimate.model_validate(estimate_dict)
            estimates.append(estimate)
            ref = f"{estimate.corpus}/{estimate.task}/{estimate.prompt_variant}/{estimate.judge}"
            statement = (
                f"PPI-corrected prevalence, {_DOMAIN_LABEL[sample]} ({task}, "
                f"n_gold={estimate.ppi.n_gold}, n_unlabelled={estimate.ppi.n_unlabelled}): "
                f"naive (judge-only) {estimate.naive.value:.4f}, PPI++ {estimate.ppi.value:.4f} "
                f"(95% CI [{estimate.ppi.ci.lo:.4f}, {estimate.ppi.ci.hi:.4f}]), published "
                f"{estimate.published:.4f}. Not clustered: HumanLabel carries no shared "
                "participant/cluster id with FrameRef (docs/DECISIONS.md D039, unfixed) -- this "
                "interval is a lower bound on true width, not the full cluster-aware one."
            ) + coverage_caveat.card_interval_suffix(
                # D134: refuses unless the simulated cell is this interval's.
                coverage_caveat.open_judge_cell(estimate.corpus, task, estimate.ppi.ci.lo, estimate.ppi.ci.hi)
            )
            claims.append(Claim(statement=statement, record_type="PrevalenceEstimate", record_ref=ref))
    return claims, estimates


_COVERAGE_RECORD_TYPE = "IntervalCoverageSimulation"
_COVERAGE_RECORD_REF = "data/ppi_coverage_posthoc.json#summary"


def _ppi_coverage_claim() -> Claim:
    """D134: what the post-hoc simulation (D113, D119) found about the intervals the six
    `PrevalenceEstimate` claims print. The wording and every figure come from
    `scripts/render_coverage_caveat.py`, which refuses when `data/ppi_coverage_posthoc.json`
    stops supporting it. `record_type` is a descriptive tag, never `"PrevalenceEstimate"`: the
    simulation tests no hypothesis and `_derive_verdict` does not match it against an estimate."""
    return Claim(
        statement=coverage_caveat.card_summary_statement(coverage_caveat.facts()),
        record_type=_COVERAGE_RECORD_TYPE,
        record_ref=_COVERAGE_RECORD_REF,
    )


def _h7_claim() -> Claim:
    """Real, checked finding from `scripts/wave4_analysis.py` (D060) -- a disclosed deviation
    from `PRE-REGISTRATION.md`'s "calibration under P7 only" scoping: the self-hosted judge
    exposes real logprob confidence on every call, not just P7 (`judges/qwen3vl.py`, D052/D053),
    so this reads confidence straight off the already-collected `P0b` `G200-*` responses against
    the 93 primary human-gold labels. No new judge calls; stated plainly, not silently swapped."""
    wave4 = json.loads(_WAVE4_RESULTS_PATH.read_text())
    calibration = wave4["H7_calibration"]
    measured = {task: report for task, report in calibration.items() if "ece" in report}
    retracted = {task: report for task, report in calibration.items() if "ece" not in report}
    top_bin_shares = {
        task: max((b["n"] for b in report["bins"]), default=0) / report["n"] if report["n"] else 0.0
        for task, report in measured.items()
    }
    statement = (
        f"H7 (D060: calibration read from {_WAVE4_JUDGE}'s {_WAVE4_PROMPT_VARIANT} logprob "
        "confidence, a real, disclosed deviation from PRE-REGISTRATION.md's 'P7 only' scoping -- "
        "the retired closed judges needed P7 to expose any confidence at all; this self-hosted "
        "judge exposes it on every call): "
        + "; ".join(f"{task} ECE={report['ece']:.4f} (n={report['n']})" for task, report in measured.items())
        + ". Confidence is near-degenerate under greedy decoding (temperature=0, D053): "
        + "; ".join(f"{task} {share:.0%} of frames land in the top [0.9, 1.0] bin" for task, share in top_bin_shares.items())
        + " -- ECE here is measured almost entirely from that one bin, not a real spread across "
        "confidence levels. A real number, not a fabricated one, but a weak calibration curve by "
        "construction, not a limitation of the estimator."
    )
    for task, report in retracted.items():
        statement += (
            f" RETRACTED: {task} ECE ({report['status']}, n={report['n']}). {report['why_absent']} "
            "The figure an earlier card carried for this task scored the hand-count call's "
            "confidence against the manipulation answer and measured nothing about it."
        )
    return Claim(statement=statement, record_type="Calibration", record_ref=f"{_WAVE4_RESULTS_REF}#H7_calibration")


def _h6_claim() -> Claim:
    """Real, checked finding from `scripts/distill_rung1.py` (D061) -- a disclosed backbone
    substitution: `facebook/dinov2-small` (verified live, genuinely ungated) instead of D034's
    pinned, gated `facebook/dinov3-vits16-pretrain-lvd1689m` (D051, no access). The rung-1
    probe trains on `gemini-2.5-flash` P0b's stored labels (D047, H6's own pre-registered
    fidelity target); the `AbstentionCascade`'s threshold is calibrated on, and its floor/
    coverage evaluated against, a real disjoint split of Wave 3's human gold -- never the
    judge's own labels, per H6's own pre-registered design."""
    rung1 = json.loads(_RUNG1_RESULTS_PATH.read_text())
    statement = (
        f"H6 (D061: rung-1 linear probe on {rung1['backbone']} features -- a disclosed "
        "substitute for D034's gated DINOv3 pin, not the same checkpoint under a different "
        f"name; n_train={rung1['n_train']}, n_fidelity_holdout={rung1['n_fidelity_holdout']}): "
        f"teacher fidelity vs. gemini-2.5-flash P0b = {rung1['fidelity_vs_gemini_2_5_flash']:.4f} "
        "(pre-registered diagnostic target >=0.90, not met -- a real, disclosed diagnostic gap, "
        "not the H6 claim itself). "
    )
    if not rung1["floor_reached"]:
        statement += (
            f"The pre-registered floor (>=0.80) was UNREACHABLE at any coverage > 0 on the real "
            f"n={rung1['n_calibration_gold']} calibration split of Wave 3's human gold: "
            f"{rung1.get('error', 'no threshold cleared the floor')}. H6 does not hold."
        )
    else:
        statement += (
            f"AbstentionCascade, threshold calibrated on n={rung1['n_calibration_gold']} human-gold "
            f"frames, evaluated on a disjoint n={rung1['n_eval_gold']}: agreement floor="
            f"{rung1['agreement_floor']:.4f} (pre-registered target >=0.80, "
            + ("met" if rung1["agreement_floor"] >= rung1["target_floor"] else "NOT met")
            + f"), coverage={rung1['coverage']:.4f} (pre-registered target >=0.70, "
            + ("met" if rung1["coverage"] >= rung1["target_coverage"] else "NOT met")
            + "). H6 requires both simultaneously; "
            + ("it holds." if rung1["holds"] else "it does NOT hold.")
        )
    statement += (
        " Real limitation, disclosed: the calibration/eval split is small (Wave 3's reduced "
        "target, D057/D058). The threshold search now requires a 95%-confidence Wilson-score "
        "lower bound on prefix accuracy, not the raw point estimate (D063, closing the specific "
        "no-safety-margin gap cascade.py's docstring used to name) -- this is a real, tighter "
        "guarantee than before, but still not full Learn-then-Test/conformal risk control (D049 "
        "remains the eventual complete fix; a Wilson bound treats nested prefixes as independent "
        "draws, which they are not)."
    )
    return Claim(statement=statement, record_type="DistillationCascade", record_ref=f"{_RUNG1_RESULTS_REF}#H6")


def _h2_claim() -> Claim:
    """H2, measured for real and NOT holding (D072).

    The design effect is genuine -- every one of the six figures exceeds 1, so an iid interval
    on this corpus really is too narrow -- but none reaches the pre-registered threshold of 2.
    `PRE-REGISTRATION.md` fixed that threshold in advance and `AGENTS.md` rule 1 binds the
    project to it, so this is a failed hypothesis reported as one, not a rescoped success.

    Both arms are stated because their agreement is the result's own robustness check: `S10k-U`
    (uniform over frames) and `S10k-S` (stratified by factory, <=1 frame per clip) are separate
    draws with different cluster structures, and they land within 0.05 of each other on every
    task.
    """
    arms = {arm: json.loads(Path(_H2_RESULTS_REF.format(arm=arm)).read_text()) for arm in _H2_ARMS}
    parts = []
    for arm, data in arms.items():
        effects = "; ".join(
            f"{task} deff={block['design_effect']:.2f}" for task, block in data["tasks"].items()
        )
        clusters = data["clusters"]
        parts.append(
            f"{arm} (n={data['n_ok']}, {clusters['n_clusters']} workers, mean cluster "
            f"{clusters['mean_cluster_size']:.2f}, max {clusters['max_cluster_size']}): {effects}"
        )
    worst = max(
        block["design_effect"] for data in arms.values() for block in data["tasks"].values()
    )
    statement = (
        "H2 does NOT hold (D072). Pre-registered threshold, stated two ways that disagree under "
        "the pre-registration's own definition design effect = (cluster CI width / iid CI "
        "width)^2: 'design effect >= 2', and 'intervals at least twice the width of iid ones', "
        "which is a design effect of 4 (D074). Measured: "
        f"{worst:.2f} at the highest (read to two decimals; the bootstrap's Monte Carlo band "
        "at B=10,000 is about +/-0.05, D074), across two arms and three tasks -- "
        + " | ".join(parts) + ". Clears neither reading. "
        "The effect is real but smaller than pre-registered: every figure exceeds 1, so an iid "
        "interval on this corpus is genuinely too narrow, by 12-29% in width (sqrt of the design "
        "effect) rather than the >=41% (or, read literally, 100%) H2 asserted. The 2-hands figure carries the largest "
        "design effect on both arms, the same dimension where H1 failed by 6.32pp (D056) and "
        "where the 100K re-run failed again by 6.1pp (D067) -- a convergence recorded, not "
        "explained. Measured on vernier's own corpus draws, never on Build AI's evaluation "
        "frames, which ship no grouping variable at all (UPSTREAM-FINDINGS.md F9): the licensed "
        "conclusion is that a published interval inherits this, not that theirs was measured."
    )
    return Claim(
        statement=statement,
        record_type="AgreementResult",
        record_ref=", ".join(f"{_H2_RESULTS_REF.format(arm=arm)}#H2" for arm in _H2_ARMS),
    )


def _unmet_claims() -> list[UncheckedItem]:
    # H2/Result 2's blocker is no longer access -- docs/DECISIONS.md D065: Caio accepted the
    # gated-access terms, dataset_info()/hf_hub_download both succeed live now, and a real
    # shard has been opened for the first time. The real, current blocker is that the raw
    # corpus turned out to be h265 video (per-clip, not per-frame), not a stills parquet -- a
    # materially bigger, structurally different adapter (real frame extraction, a new kind of
    # dependency this project doesn't have), not sized past one shard.
    # D072 built that adapter and ran H2, so H2 leaves this list entirely -- as a real,
    # checked, FAILED hypothesis, not as something unchecked. Result 2 stays, but its reason is
    # now only the two the adapter never addressed.
    result_2_blocker = (
        "BLOCKER: the raw-corpus adapter D071 built unblocked H2, but not this. Two of D048's "
        "three reasons stand and either alone is sufficient: EPIC-KITCHENS-100 registration "
        "requires an institutional email this project does not have (SURVEY.md), and the "
        "evaluation release ships no downstream-task labels to probe against regardless of "
        "corpus access. Also still kill-gated pending a compute-budget spike (D008) never run"
    )
    # H4/H5 (D059), H7 (D060), and H6 (D061) are now all real, checked Claims -- Wave 3's human
    # labels, scripts/judge_gold_sets.py's live-judge run, and scripts/distill_rung1.py (a
    # disclosed DINOv2 substitute for the gated DINOv3 pin) all completed for real.
    return [
        UncheckedItem(
            item="Result 2 -- matched three-corpus transfer probe",
            reason=result_2_blocker,
        ),
    ]


def _gold_judged() -> list[JudgeResponse]:
    return [
        JudgeResponse.model_validate(record)
        for path in sorted(_GOLD_JUDGED_DIR.glob("*.json"))
        for record in json.loads(path.read_text())
    ]


def _judge_revisions(judged: list[JudgeResponse], stored_labels: list[dict[str, Any]]) -> dict[str, str]:
    """Every judge behind a claim on this card, with the revision its own records carry.

    The open judge's revision is the `judge_rev` of the committed gold-set responses. The
    vendor's judge has no revision this project can name: its labels ship inside the
    evaluation release, so what is pinned is that release, and the stored records' own
    statement that the API snapshot was not disclosed is carried through, not replaced.
    """
    revisions: dict[str, str] = {}
    for judge in sorted({r.judge for r in judged}):
        revs = sorted({r.judge_rev for r in judged if r.judge == judge})
        revisions[judge] = "; ".join(revs)
    vendor_revs = sorted({r["judge_rev"] for r in stored_labels if r["judge"] == _VENDOR_JUDGE})
    revisions[_VENDOR_JUDGE] = (
        f"stored labels in {_EVAL_RELEASE}@{PINNED_REVISIONS[_EVAL_RELEASE]}; "
        f"model snapshot: {'; '.join(vendor_revs)}"
    )
    return revisions


def _prompt_variants(
    judged: list[JudgeResponse], estimates: list[PrevalenceEstimate]
) -> tuple[PromptVariant, ...]:
    """Every prompt variant a claim on this card was measured under, from the artifacts
    themselves: the replication run, the prompt sweep, the gold-set run and the estimates."""
    e2 = json.loads(_E2_RESULTS_PATH.read_text())
    e5 = json.loads(_E5_RESULTS_PATH.read_text())
    found: set[str] = set(e2["per_variant"])
    found |= set(e5["hand_count_rates_by_variant"]) | set(e5["manipulation_rates_by_variant"])
    found |= {r.prompt_variant for r in judged} | {e.prompt_variant for e in estimates}
    return tuple(sorted(found))  # type: ignore[arg-type]


def _vendor_gold_responses(primary: list[HumanLabel]) -> list[JudgeResponse]:
    """The vendor's stored label for each primary-labelled frame, from the same file and in the
    same shape `scripts/margin_analysis.py` reads them (`frames.json`, key `g`)."""
    from margin_analysis import _vendor_response

    frames = {f["id"]: f for f in json.loads(_FRAMES_PATH.read_text())}
    return [
        _vendor_response(lab.frame_id, frames[lab.frame_id]["g"]["h"], frames[lab.frame_id]["g"]["m"])
        for lab in primary
        if frames.get(lab.frame_id, {}).get("g")
    ]


def _agreement_results(
    primary: list[HumanLabel], responses_by_judge: dict[str, list[JudgeResponse]]
) -> list[AgreementResult]:
    """One `AgreementResult` per judge and task, against the primary human labels.

    The interval is the iid bootstrap on AC1. No evaluation frame carries a cluster id
    (docs/UPSTREAM-FINDINGS.md F9), so `design_effect` is passed as 1.0, the value an iid
    interval has against itself, and `_with_contract_fields` then reports it on the card as
    null: not measured, which is different from measured and equal to one.
    """
    return [
        build_agreement_result(
            judge,
            "human-gold",
            task,
            _AGREEMENT_SUBSET,
            primary,
            responses,
            ac1_bootstrap_ci(primary, responses, task),
            1.0,
        )
        for judge, responses in responses_by_judge.items()
        for task in _AGREEMENT_TASKS
    ]


def _with_contract_fields(
    card: MeasurementCard, prompt_variants: tuple[PromptVariant, ...]
) -> MeasurementCard:
    """`build_card` derives prompt variants from the prevalence estimates alone and copies each
    result's design effect. This sets the full variant list and nulls the design effect of
    every iid interval, then recomputes the digest over the card as published."""
    intervals = tuple(
        interval.model_copy(
            update={
                "label": f"{interval.label} (iid bootstrap: a lower bound on width)",
                "design_effect": None,
            }
        )
        if interval.ci.method == "iid"
        else interval
        for interval in card.intervals
    )
    updated = card.model_copy(update={"prompt_variants": prompt_variants, "intervals": intervals})
    return updated.model_copy(update={"content_digest": compute_digest(updated)})


def main() -> int:
    ppi_claims, ppi_estimates = _ppi_claims()
    judged = _gold_judged()
    primary = HumanLabelStore(_PRIMARY_LABELS_DIR).read_pass("primary")
    card = build_card(
        claims=[
            _h8_claim(),
            *_h1_h1b_claims(),
            *_e100k_ego_claims(),
            _h3_claim(),
            _intra_rater_claim(),
            _h4_claim(),
            _h5_claim(),
            _h6_claim(),
            _h2_claim(),
            *ppi_claims,
            _ppi_coverage_claim(),
            _h7_claim(),
        ],
        what_could_not_be_checked=_unmet_claims(),
        sample_definition=(
            "E10k-ego/E10k-ego4d/E10k-epic (10,000 each), P2k (2,000), "
            "G200-ego/G200-ego4d/G200-epic (200 each), and R100 (100) are drawn and persisted "
            "(scripts/draw_all_samples.py, docs/DECISIONS.md D045). E10k-ego (N=10,000, both "
            "P0a/P0b) and P2k (N=2,000, 8 prompt-variant-passes) have real, complete live-judge "
            "runs behind the H1/H1b/H3 claims (docs/DECISIONS.md D054/D055). All three G200-* "
            "sets (200 each) are also fully live-judged (D059, scripts/judge_gold_sets.py); "
            "Wave 3's real human gold (153 primary: 93 from the first batch and 60 added under "
            "D085 / 34-overlap retest, D057/D058/D085) is matched "
            "against them for the intra-rater/H4/H5/PPI claims above. R100 needed no separate "
            "judge run -- it is a subset of the G200-* union. E100k-ego (N=10,000, both P0a/"
            "P0b) is also fully live-judged, against Build AI's CURRENT-PRODUCT evaluation "
            "release, Egocentric-100K-Evaluation, not the superseded 10K one -- a disclosed, "
            "non-pre-registered additional check (docs/DECISIONS.md D066/D067), not a re-run "
            "of H1. S10k-U and S10k-S (10,000 each) are drawn from the raw Egocentric-10K "
            "corpus through the D071 adapter (scripts/build_corpus_manifest.py, "
            "sampling/corpus_frames.py: one frame per clip via ffmpeg over HTTP range "
            "requests, never a shard download) and fully live-judged under P0a "
            "(scripts/h2_design_effect.py, D072). They are the only arms that carry a "
            "worker_id, and the H2 claim above is the cluster bootstrap over it. "
            "H8 needs no sample at all -- public participant counts only."
        ),
        rubric_rev="1.2.0",
        judge_revisions=_judge_revisions(judged, json.loads(_STORED_LABELS_PATH.read_text())),
        agreement_results=_agreement_results(
            primary, {_WAVE4_JUDGE: judged, _VENDOR_JUDGE: _vendor_gold_responses(primary)}
        ),
        prevalence_estimates=ppi_estimates,
    )
    card = _with_contract_fields(card, _prompt_variants(judged, ppi_estimates))

    out_path = Path(__file__).resolve().parent.parent / "MEASUREMENT_CARD.json"
    emit_card(card, out_path)
    print(f"wrote {out_path}")
    print(f"verdict: {card.verdict}")
    print(f"claims: {len(card.claims)}, what_could_not_be_checked: {len(card.what_could_not_be_checked)}")
    return verify_and_exit(card)


if __name__ == "__main__":
    sys.exit(main())
