"""Every figure in prose must still equal the file that produces it.

`AGENTS.md` rule 2 says so, and says `make validate` should catch it. Until now nothing did:
`scripts/check_stale_prose.py` forbids stale *design* phrases, and the numbers were hand-checked
(`docs/HANDOFF.md` said "by hand" in as many words). Two defects this session came from exactly
that gap -- D076, where the writeup claimed a seven-day retest separation the labels contradict,
and D078, where corrected labels moved figures the prose still quoted.

`MEASUREMENT_CARD.json` cannot serve as the source. A `Claim` carries `statement`,
`record_type`, `record_ref` and nothing else (`src/vernier/models.py`), so every figure lives
inside an English sentence and the card's own `intervals` array is empty. Pins therefore resolve
to the `data/*.json` files the card's `record_ref` points at, which is where the numbers are
actually produced.

Two directions, both load-bearing:

- **the literal must equal the source**, or the prose has gone stale;
- **the literal must still appear in the document**, or a figure was dropped and the pin is
  silently passing on a claim nobody makes any more.

Plus a coverage check over markdown tables, because a table is where numbers are densest and an
unregistered cell is exactly where the next drift will hide.

Shaped like `scripts/check_corpus_manifest.py`: it states what the prose says, states what the
artifact says, and exits nonzero on a mismatch rather than editing either.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

_ROOT = Path(__file__).resolve().parent.parent

# ── transforms ──────────────────────────────────────────────────────────────────────────────
# How a stored value is written when a human writes it down.

_Transform = Callable[[Any], str]

_TRANSFORMS: dict[str, _Transform] = {
    "pct1": lambda v: f"{float(v) * 100:.1f}",
    "pct2": lambda v: f"{float(v) * 100:.2f}",
    "ratio2": lambda v: f"{float(v):.2f}",
    "ratio3": lambda v: f"{float(v):.3f}",
    "pp2": lambda v: f"{float(v):.2f}",
    "pp1": lambda v: f"{float(v):.1f}",
    "int_comma": lambda v: f"{int(v):,}",
    "usd2": lambda v: f"{float(v):.2f}",
    "raw_int": lambda v: str(int(v)),
    "ratio4": lambda v: f"{float(v):.4f}",
    "int_tex": lambda v: f"{int(v):,}".replace(",", "{,}"),
    # A signed figure as the paper's generated macros print it: usable in text and in math.
    "signed_pp2": lambda v: (r"\ensuremath{-}" if float(v) < 0 else "+") + f"{abs(float(v)):.2f}",
    "raw": lambda v: str(v),
}


def _resolve(path: str, pointer: str, root: Path = _ROOT) -> Any:
    """`data/x.json` + `a.b.0.c` -> the value. Dotted, with integer segments indexing lists.
    Supports keys containing literal dots (e.g. `gemini-2.5-flash`) by joining segments.
    """
    node: Any = json.loads((root / path).read_text())
    parts = pointer.split(".")
    i = 0
    while i < len(parts):
        if isinstance(node, list):
            node = node[int(parts[i])]
            i += 1
        elif parts[i] in node:
            node = node[parts[i]]
            i += 1
        else:
            matched = False
            for j in range(i + 2, len(parts) + 1):
                candidate = ".".join(parts[i:j])
                if candidate in node:
                    node = node[candidate]
                    i = j
                    matched = True
                    break
            if not matched:
                raise KeyError(parts[i])
    return node


# ── pins ────────────────────────────────────────────────────────────────────────────────────
# (document, literal as written, source file, pointer, transform)
# The literal is what a reader sees. If the two ever disagree, the artifact wins and the prose
# has a bug -- which is the rule `docs/WRITEUP.md` states about itself.

_W = "docs/WRITEUP.md"
_B = "docs/blog-vernier.md"
_P = "paper/vernier.tex"
_E2 = "data/e2_full_n10000.json"
_E100K = "data/e2_100k_eval.json"
_E5 = "data/e5_full_n2000.json"
_W4 = "data/wave4_analysis.json"
_H2U = "data/h2_design_effect.S10k-U.json"
_H2S = "data/h2_design_effect.S10k-S.json"
_RUNG1 = "data/rung1_distillation.json"
_MARGIN = "data/margin_exploratory.json"
_POSTHOC = "data/cluster_posthoc.json"
_STATS = "space/public/data/stats.json"
_ERRDIR = "confusion.error_direction"
_EPIC_MANIP = "comparisons.egocentric-10k_minus_epic-kitchens-100.manipulation"
_EPIC_HAND = "comparisons.egocentric-10k_minus_epic-kitchens-100.hand_count"
_PH_VEND_MANIP = "evaluation_cluster_sensitivity.arms.vendor_full_arm.egocentric_minus_epic_margin.manipulation"
_A8_HOLDOUT = "h6_a8_baseline.teacher_fidelity_holdout.hand_count_ternary"
_A8_GOLD = "h6_a8_baseline.human_gold_eval_split.hand_count_ternary"
_VENDOR = "vendor_agreement_and_h5"
_M1 = f"{_PH_VEND_MANIP}.model1_epic_k37_grid"
_M1_FLOOR = "unlabelled_plus_gold_cluster_floor_half_width_pp"
_M1_SIZING = "gold_per_arm_to_exclude_published"
_MACROS = "paper/generated/macros.tex"
_PROVENANCE = "paper/generated/provenance.tex"

_PINS: tuple[tuple[str, str, str, str, str], ...] = (
    # H1, both releases
    (_W, "95.4", _E2, "H1.hand_ge1_rate.observed_P0a", "pct1"),
    (_W, "96.4", _E2, "H1.hand_ge1_rate.published", "pct1"),
    (_W, "0.97", _E2, "H1.hand_ge1_rate.diff_pp", "pp2"),
    (_W, "82.7", _E2, "H1.hand_eq2_rate.observed_P0a", "pct1"),
    (_W, "76.3", _E2, "H1.hand_eq2_rate.published", "pct1"),
    (_W, "6.32", _E2, "H1.hand_eq2_rate.diff_pp", "pp2"),
    (_W, "91.3", _E2, "H1.active_manipulation_rate.observed_P0a", "pct1"),
    (_W, "91.7", _E2, "H1.active_manipulation_rate.published", "pct1"),
    (_W, "0.38", _E2, "H1.active_manipulation_rate.diff_pp", "pp2"),
    (_W, "96.1", _E100K, "published_comparison.hand_ge1_rate.observed_P0a", "pct1"),
    (_W, "97.0", _E100K, "published_comparison.hand_ge1_rate.published", "pct1"),
    (_W, "0.86", _E100K, "published_comparison.hand_ge1_rate.diff_pp", "pp2"),
    (_W, "85.2", _E100K, "published_comparison.hand_eq2_rate.observed_P0a", "pct1"),
    (_W, "79.0", _E100K, "published_comparison.hand_eq2_rate.published", "pct1"),
    (_W, "6.14", _E100K, "published_comparison.hand_eq2_rate.diff_pp", "pp2"),
    (_W, "92.1", _E100K, "published_comparison.active_manipulation_rate.observed_P0a", "pct1"),
    (_W, "92.8", _E100K, "published_comparison.active_manipulation_rate.published", "pct1"),
    (_W, "0.62", _E100K, "published_comparison.active_manipulation_rate.diff_pp", "pp2"),
    # PPI, the headline correction
    (_W, "85.1", _W4, "ppi.G200-ego.manipulation.ppi.value", "pct1"),
    (_W, "77.9", _W4, "ppi.G200-ego.manipulation.ppi.ci.lo", "pct1"),
    (_W, "92.2", _W4, "ppi.G200-ego.manipulation.ppi.ci.hi", "pct1"),
    (_W, "90.0", _W4, "ppi.G200-ego.manipulation.naive.value", "pct1"),
    # H2 design effect, both arms
    (_W, "1.25", _H2U, "tasks.hand_ge1.design_effect", "ratio2"),
    (_W, "1.62", _H2U, "tasks.hand_eq2.design_effect", "ratio2"),
    (_W, "1.27", _H2U, "tasks.active_manipulation.design_effect", "ratio2"),
    (_W, "1.31", _H2S, "tasks.hand_ge1.design_effect", "ratio2"),
    (_W, "1.66", _H2S, "tasks.hand_eq2.design_effect", "ratio2"),
    (_W, "1.29", _H2S, "tasks.active_manipulation.design_effect", "ratio2"),
    # agreement, the figures D078 moved
    (_W, "0.876", _W4, "intra_rater.hand_count.ac1", "ratio3"),
    (_W, "0.899", _W4, "intra_rater.manipulation.ac1", "ratio3"),
    (_W, "0.860", _W4, "H4.hand_count.ac1", "ratio3"),
    (_W, "0.791", _W4, "H4.hand_count.ac1_ci.lo", "ratio3"),
    (_W, "0.921", _W4, "H4.hand_count.ac1_ci.hi", "ratio3"),
    (_W, "0.887", _W4, "H4.manipulation.ac1", "ratio3"),
    (_W, "0.815", _W4, "H4.manipulation.ac1_ci.lo", "ratio3"),
    (_W, "0.945", _W4, "H4.manipulation.ac1_ci.hi", "ratio3"),
    # H5, H3, H6
    (_W, "4.8", _W4, "H5.egocentric.error_rate", "pct1"),
    (_W, "8.3", _W4, "H5.epic_kitchens.error_rate", "pct1"),
    (_W, "1.25", _E5, "H3.manipulation_spread_pp", "pp2"),
    (_W, "0.25", _E5, "H3.hand_count_spread_pp", "pp2"),
    (_W, "0.69", _RUNG1, "fidelity_vs_gemini_2_5_flash", "ratio2"),
    (_W, "0.10", _W4, "H7_calibration.hand_count.ece", "ratio2"),
    # the exploratory margin (D079)
    (_W, "6.62", _MARGIN, f"{_EPIC_MANIP}.published_margin_pp", "pp2"),
    (_W, "-1.02", _MARGIN, f"{_EPIC_MANIP}.corrected_margin_pp", "pp2"),
    (_W, "-11.68", _MARGIN, f"{_EPIC_MANIP}.ci_pp.lo", "pp2"),
    (_W, "9.65", _MARGIN, f"{_EPIC_MANIP}.ci_pp.hi", "pp2"),
    (_W, "6.05", _MARGIN, f"{_EPIC_HAND}.published_margin_pp", "pp2"),
    (_W, "3.02", _MARGIN, f"{_EPIC_HAND}.corrected_margin_pp", "pp2"),
    (_W, "226", _MARGIN, f"{_EPIC_MANIP}.gold_per_arm_to_exclude_published.gold_per_arm", "raw_int"),
    # docs/blog-vernier.md -- the long-form. Prose figures; its cv-chart blocks are covered by
    # the chart check below rather than pinned one value at a time.
    (_B, "96.42", _E2, "H1.hand_ge1_rate.published", "pct2"),
    (_B, "76.34", _E2, "H1.hand_eq2_rate.published", "pct2"),
    (_B, "91.66", _E2, "H1.active_manipulation_rate.published", "pct2"),
    (_B, "6.32", _E2, "H1.hand_eq2_rate.diff_pp", "pp2"),
    (_B, "6.14", _E100K, "published_comparison.hand_eq2_rate.diff_pp", "pp2"),
    (_B, "85.06", _W4, "ppi.G200-ego.manipulation.ppi.value", "pct2"),
    (_B, "77.90", _W4, "ppi.G200-ego.manipulation.ppi.ci.lo", "pct2"),
    (_B, "92.21", _W4, "ppi.G200-ego.manipulation.ppi.ci.hi", "pct2"),
    (_B, "4.76", _W4, "H5.egocentric.error_rate", "pct2"),
    (_B, "8.33", _W4, "H5.epic_kitchens.error_rate", "pct2"),
    (_B, "1.25", _E5, "H3.manipulation_spread_pp", "pp2"),
    (_B, "0.25", _E5, "H3.hand_count_spread_pp", "pp2"),
    (_B, "0.6933", _RUNG1, "fidelity_vs_gemini_2_5_flash", "ratio4"),
    (_B, "0.1043", _W4, "H7_calibration.hand_count.ece", "ratio4"),
    (_B, "-1.02", _MARGIN, f"{_EPIC_MANIP}.corrected_margin_pp", "pp2"),
    (_B, "6.62", _MARGIN, f"{_EPIC_MANIP}.published_margin_pp", "pp2"),
    (_B, "6.05", _MARGIN, f"{_EPIC_HAND}.published_margin_pp", "pp2"),
    (_B, "3.02", _MARGIN, f"{_EPIC_HAND}.corrected_margin_pp", "pp2"),
    # the error-direction table, produced by export_space_data rather than counted in prose
    (_B, "16", _STATS, f"{_ERRDIR}.hand_count.over", "raw_int"),
    (_B, "10", _STATS, f"{_ERRDIR}.manipulation.over", "raw_int"),
    (_B, "0", _STATS, f"{_ERRDIR}.hand_count.under", "raw_int"),
    (_B, "2", _STATS, f"{_ERRDIR}.manipulation.under", "raw_int"),
    (_B, "28", _STATS, f"{_ERRDIR}.total_errors", "raw_int"),
    (_B, "59", _STATS, f"{_ERRDIR}.hand_count.at_risk_over", "raw_int"),
    (_B, "129", _STATS, f"{_ERRDIR}.hand_count.at_risk_under", "raw_int"),
    (_B, "33", _STATS, f"{_ERRDIR}.manipulation.at_risk_over", "raw_int"),
    (_B, "120", _STATS, f"{_ERRDIR}.manipulation.at_risk_under", "raw_int"),
    # paper/vernier.tex -- prose figures only; its tables are generated (D086, D093) and cannot drift.
    (_P, "96.42", _E2, "H1.hand_ge1_rate.published", "pct2"),
    (_P, "91.66", _E2, "H1.active_manipulation_rate.published", "pct2"),
    (_P, "76.34", _E2, "H1.hand_eq2_rate.published", "pct2"),
    (_P, "6.32", _E2, "H1.hand_eq2_rate.diff_pp", "pp2"),
    (_P, "6.14", _E100K, "published_comparison.hand_eq2_rate.diff_pp", "pp2"),
    (_P, "9", _POSTHOC, "error_direction_both_judges.judges.gemini-2.5-flash.overall.hand_ge1.over", "raw_int"),
    (_P, "37.5", _POSTHOC, "error_direction_both_judges.judges.gemini-2.5-flash.overall.hand_ge1.over_wilson.rate_pct", "pp1"),
    (_P, "21.2", _POSTHOC, "error_direction_both_judges.judges.gemini-2.5-flash.overall.hand_ge1.over_wilson.lo_pct", "pp1"),
    (_P, "57.3", _POSTHOC, "error_direction_both_judges.judges.gemini-2.5-flash.overall.hand_ge1.over_wilson.hi_pct", "pp1"),
    (_P, "6", _STATS, f"{_ERRDIR}.hand_ge1.over", "raw_int"),
    (_P, "24", _STATS, f"{_ERRDIR}.hand_ge1.at_risk_over", "raw_int"),
    (_P, "10", _STATS, f"{_ERRDIR}.hand_one_to_two", "raw_int"),
    (_P, "129", _STATS, f"{_ERRDIR}.hand_count.at_risk_under", "raw_int"),
    (_P, "10", _STATS, f"{_ERRDIR}.manipulation.over", "raw_int"),
    (_P, "-1.02", _MARGIN, f"{_EPIC_MANIP}.corrected_margin_pp", "pp2"),
    (_P, "-11.68", _MARGIN, f"{_EPIC_MANIP}.ci_pp.lo", "pp2"),
    (_P, "9.65", _MARGIN, f"{_EPIC_MANIP}.ci_pp.hi", "pp2"),
    (_P, "6.62", _MARGIN, f"{_EPIC_MANIP}.published_margin_pp", "pp2"),
    (_P, "6.05", _MARGIN, f"{_EPIC_HAND}.published_margin_pp", "pp2"),
    (_P, "226", _MARGIN, f"{_EPIC_MANIP}.gold_per_arm_to_exclude_published.gold_per_arm", "raw_int"),
    (_P, "89", _MARGIN, "vendor_full_arm.comparisons.egocentric-10k_minus_epic-kitchens-100.manipulation.gold_per_arm_to_exclude_published.gold_per_arm", "raw_int"),
    (_P, "-1.32", _MARGIN, "vendor_full_arm.comparisons.egocentric-10k_minus_epic-kitchens-100.manipulation.corrected_margin_pp", "pp2"),
    (_P, "-10.78", _MARGIN, "vendor_full_arm.comparisons.egocentric-10k_minus_epic-kitchens-100.manipulation.ci_pp.lo", "pp2"),
    (_P, "8.14", _MARGIN, "vendor_full_arm.comparisons.egocentric-10k_minus_epic-kitchens-100.manipulation.ci_pp.hi", "pp2"),
    (_P, "84.43", _MARGIN, "vendor_full_arm.prevalence.egocentric-10k.manipulation.value", "pct2"),
    (_P, "91.72", _MARGIN, "vendor_full_arm.prevalence.egocentric-10k.hand_count.value", "pct2"),
    (_P, "-11.28", _POSTHOC, f"{_PH_VEND_MANIP}.model1_epic_k37_grid.1.margin_ci_pp.lo", "pp2"),
    (_P, "8.64", _POSTHOC, f"{_PH_VEND_MANIP}.model1_epic_k37_grid.1.margin_ci_pp.hi", "pp2"),
    (_P, "-12.07", _POSTHOC, f"{_PH_VEND_MANIP}.model2_direct_deff.ci_pp.lo", "pp2"),
    (_P, "9.43", _POSTHOC, f"{_PH_VEND_MANIP}.model2_direct_deff.ci_pp.hi", "pp2"),
    (_P, "115", _POSTHOC, f"{_PH_VEND_MANIP}.model2_direct_deff.gold_per_arm_to_exclude_published.gold_per_arm", "raw_int"),
    (_P, "2.18", _POSTHOC, "raw_corpus_clustering.S10k-S.tasks.hand_ge1.factory_deff", "ratio2"),
    (_P, "5.65", _POSTHOC, "raw_corpus_clustering.S10k-U.tasks.hand_eq2.factory_deff", "ratio2"),
    (_P, "0.039", _POSTHOC, "raw_corpus_clustering.S10k-U.tasks.hand_ge1.worker_anova.icc", "ratio3"),
    (_P, "0.106", _POSTHOC, "raw_corpus_clustering.S10k-U.tasks.hand_eq2.worker_anova.icc", "ratio3"),
    (_P, "4.76", _W4, "H5.egocentric.error_rate", "pct2"),
    (_P, "8.33", _W4, "H5.epic_kitchens.error_rate", "pct2"),
    # H6 against a constant answer (D099): the probe's per-class record on the fidelity holdout,
    # and the stored-label pool it was trained from. The fidelity, the ECE and the rest of this
    # paragraph are macros, pinned in _MACRO_PINS below.
    (_P, "73", _W4, f"{_A8_HOLDOUT}.per_class.2.n_correct", "raw_int"),
    (_P, "90", _W4, f"{_A8_HOLDOUT}.per_class.2.n_reference", "raw_int"),
    (_P, "20", _W4, f"{_A8_HOLDOUT}.per_class.1.n_correct", "raw_int"),
    (_P, "39", _W4, f"{_A8_HOLDOUT}.per_class.1.n_reference", "raw_int"),
    (_P, "11", _W4, f"{_A8_HOLDOUT}.per_class.0.n_correct", "raw_int"),
    (_P, "21", _W4, f"{_A8_HOLDOUT}.per_class.0.n_reference", "raw_int"),
    (_P, "29{,}400", _W4, "h6_a8_baseline.teacher_fidelity_holdout.n_stored_label_pool", "int_tex"),
    (_P, "3.57", _W4, "H5.diff_pp", "pp2"),
    (_P, "0.67", _POSTHOC, f"{_PH_VEND_MANIP}.iid_gold_per_arm.floor_half_width_pp", "pp2"),
    (_P, "0.32", _E2, "H1b.diff_pp", "pp2"),
    (_P, "1.25", _E5, "H3.manipulation_spread_pp", "pp2"),
    (_P, "0.25", _E5, "H3.hand_count_spread_pp", "pp2"),
)


# ── macro pins ──────────────────────────────────────────────────────────────────────────────
# (macro name without the `\vernier` prefix, source file, pointer, transform)
# Since D100 the paper takes its newer prose figures from `paper/generated/macros.tex`, which
# `scripts/export_paper_tables.py` writes. A macro cannot be mistyped in the prose, but it can
# be defined from the wrong field, or stop being used. So each macro the paper uses is pinned
# here to the artifact field it must print, independently of the exporter.

_MACRO_PINS: tuple[tuple[str, str, str, str], ...] = (
    ("EpicParticipants", _POSTHOC, "evaluation_cluster_sensitivity.epic_participants_K", "raw_int"),
    ("MOneRhoLow", _POSTHOC, f"{_M1}.0.rho_epic", "ratio2"),
    ("MOneRhoMatched", _POSTHOC, f"{_M1}.1.rho_epic", "ratio3"),
    ("MOneRhoHigh", _POSTHOC, f"{_M1}.2.rho_epic", "ratio2"),
    ("MOneUnlFloorLow", _POSTHOC, f"{_M1}.0.{_M1_SIZING}.floor_half_width_pp", "pp2"),
    ("MOneUnlFloorHigh", _POSTHOC, f"{_M1}.2.{_M1_SIZING}.floor_half_width_pp", "pp2"),
    ("MOneFloorLow", _POSTHOC, f"{_M1}.0.{_M1_FLOOR}", "pp2"),
    ("MOneFloorHigh", _POSTHOC, f"{_M1}.2.{_M1_FLOOR}", "pp2"),
    ("MOneGoldLow", _POSTHOC, f"{_M1}.0.{_M1_SIZING}.gold_per_arm", "raw_int"),
    ("MOneGoldHigh", _POSTHOC, f"{_M1}.2.{_M1_SIZING}.gold_per_arm", "raw_int"),
    ("HsixFidelity", _RUNG1, "fidelity_vs_gemini_2_5_flash", "ratio4"),
    ("HsixNTrain", _RUNG1, "n_train", "raw_int"),
    ("HsixNCal", _RUNG1, "n_calibration_gold", "raw_int"),
    ("HsixNEval", _RUNG1, "n_eval_gold", "raw_int"),
    ("HsixNGold", _W4, "h6_a8_baseline.human_gold_eval_split.n_gold_at_run_time", "raw_int"),
    ("HsixN", _W4, f"{_A8_HOLDOUT}.n", "raw_int"),
    ("HsixMajority", _W4, f"{_A8_HOLDOUT}.constant_baseline.raw_agreement", "ratio4"),
    ("HsixAcOne", _W4, f"{_A8_HOLDOUT}.ac1", "ratio3"),
    ("HsixKappa", _W4, f"{_A8_HOLDOUT}.kappa", "ratio3"),
    ("HsixGoldRaw", _W4, f"{_A8_GOLD}.raw_agreement", "ratio4"),
    ("HsixGoldMajority", _W4, f"{_A8_GOLD}.constant_baseline.raw_agreement", "ratio4"),
    ("HsixGoldAcOne", _W4, f"{_A8_GOLD}.ac1", "ratio3"),
    ("HsixGoldKappa", _W4, f"{_A8_GOLD}.kappa", "ratio3"),
    ("HsevenHandEce", _W4, "H7_calibration.hand_count.ece", "ratio4"),
    ("VendorHandAcOne", _W4, f"{_VENDOR}.agreement.hand_count.ac1", "ratio3"),
    ("VendorHandAcOneLo", _W4, f"{_VENDOR}.agreement.hand_count.ac1_ci.lo", "ratio3"),
    ("VendorHandAcOneHi", _W4, f"{_VENDOR}.agreement.hand_count.ac1_ci.hi", "ratio3"),
    ("VendorHandKappa", _W4, f"{_VENDOR}.agreement.hand_count.kappa", "ratio3"),
    ("VendorManipAcOne", _W4, f"{_VENDOR}.agreement.manipulation.ac1", "ratio3"),
    ("VendorManipAcOneLo", _W4, f"{_VENDOR}.agreement.manipulation.ac1_ci.lo", "ratio3"),
    ("VendorManipAcOneHi", _W4, f"{_VENDOR}.agreement.manipulation.ac1_ci.hi", "ratio3"),
    ("VendorManipKappa", _W4, f"{_VENDOR}.agreement.manipulation.kappa", "ratio3"),
    ("VendorEgoErr", _W4, f"{_VENDOR}.H5.egocentric.error_rate", "pct2"),
    ("VendorEgoErrCount", _W4, f"{_VENDOR}.H5.egocentric.n_errors", "raw_int"),
    ("VendorEgoN", _W4, f"{_VENDOR}.H5.egocentric.n", "raw_int"),
    ("VendorEpicErr", _W4, f"{_VENDOR}.H5.epic_kitchens.error_rate", "pct2"),
    ("VendorEpicErrCount", _W4, f"{_VENDOR}.H5.epic_kitchens.n_errors", "raw_int"),
    ("VendorEpicN", _W4, f"{_VENDOR}.H5.epic_kitchens.n", "raw_int"),
    ("VendorHfiveGap", _W4, f"{_VENDOR}.H5.diff_pp", "signed_pp2"),
    ("VendorHfiveGapLo", _W4, f"{_VENDOR}.H5.diff_ci_pp.lo", "signed_pp2"),
    ("VendorHfiveGapHi", _W4, f"{_VENDOR}.H5.diff_ci_pp.hi", "signed_pp2"),
    ("NPrimary", _W4, "n_primary", "raw_int"),
)

# Macros the paper uses that are not one artifact field. Each names what does check it.
_UNPINNED_MACROS: dict[str, str] = {
    "GitRev": "provenance: the commit the tables were built from; tests/test_export_paper_tables.py "
    "checks it is an ancestor of HEAD",
    "CardDigest": "provenance: MEASUREMENT_CARD.json content_digest, stamped at build time",
    "NClaims": "provenance: number of claims on the card, stamped at build time",
    "Verdict": "provenance: the card verdict, stamped at build time",
    "ExtraGoldPerArmLo": "derived below from the sizing fields and the gold held per arm",
    "ExtraGoldPerArmHi": "derived below from the sizing fields and the gold held per arm",
    "ExtraGoldTotalLo": "derived below from the sizing fields and the gold held per arm",
    "ExtraGoldTotalHi": "derived below from the sizing fields and the gold held per arm",
    "HsixOverMajority": "derived below: probe raw agreement minus the constant answer's, in points",
}

_MACRO_DEF = re.compile(r"\\newcommand\{\\vernier([A-Za-z]+)\}\{(.*)\}\s*$")
_MACRO_USE = re.compile(r"\\vernier([A-Za-z]+)")


def _macro_definitions(root: Path = _ROOT) -> dict[str, str]:
    defined: dict[str, str] = {}
    for path in (_MACROS, _PROVENANCE):
        for line in (root / path).read_text().splitlines():
            match = _MACRO_DEF.match(line.strip())
            if match:
                defined[match.group(1)] = match.group(2)
    return defined


def _derived_macros(root: Path = _ROOT) -> dict[str, str]:
    """The macros that are arithmetic on artifact fields, recomputed here from the artifacts.

    Additional gold = the per-arm sizing under each variance assumption (iid, every Model 1
    scenario that is reachable, Model 2) minus the gold already held in that arm. The paper's
    conclusion once gave the total as if it were per arm (D100), which is why this is checked.
    """
    manip = _resolve(_POSTHOC, _PH_VEND_MANIP, root)
    sizing = [int(manip["iid_gold_per_arm"]["gold_per_arm"])]
    sizing += [
        int(entry[_M1_SIZING]["gold_per_arm"])
        for entry in manip["model1_epic_k37_grid"]
        if entry[_M1_SIZING].get("gold_per_arm") is not None
    ]
    sizing.append(int(manip["model2_direct_deff"][_M1_SIZING]["gold_per_arm"]))
    held = (
        int(_resolve(_W4, f"{_VENDOR}.H5.egocentric.n", root)),
        int(_resolve(_W4, f"{_VENDOR}.H5.epic_kitchens.n", root)),
    )
    lo, hi = min(sizing), max(sizing)
    per_arm = [max(0, n - h) for n in (lo, hi) for h in held]
    holdout = _resolve(_W4, _A8_HOLDOUT, root)
    over = (float(holdout["raw_agreement"]) - float(holdout["constant_baseline"]["raw_agreement"])) * 100
    return {
        "ExtraGoldPerArmLo": str(min(per_arm)),
        "ExtraGoldPerArmHi": str(max(per_arm)),
        "ExtraGoldTotalLo": str(sum(max(0, lo - h) for h in held)),
        "ExtraGoldTotalHi": str(sum(max(0, hi - h) for h in held)),
        "HsixOverMajority": _TRANSFORMS["signed_pp2"](over),
    }


def _check_macros(errors: list[str], root: Path = _ROOT) -> int:
    """Every `\\vernier...` macro the paper uses is defined, is pinned (or exempt with a reason),
    and prints the artifact's value; every pin is still used by the paper."""
    defined = _macro_definitions(root)
    used = set(_MACRO_USE.findall((root / _P).read_text()))
    pinned = {name for name, _, _, _ in _MACRO_PINS}
    for name in sorted(used - set(defined)):
        errors.append(f"{_P}: uses \\vernier{name}, which no generated file defines")
    for name in sorted(used - pinned - set(_UNPINNED_MACROS)):
        errors.append(
            f"{_P}: uses \\vernier{name}, which is neither in _MACRO_PINS nor in "
            f"_UNPINNED_MACROS with a reason"
        )
    for name, source, pointer, transform in _MACRO_PINS:
        expected = _TRANSFORMS[transform](_resolve(source, pointer, root))
        if name not in defined:
            errors.append(f"{_MACROS}: \\vernier{name} is pinned but not defined; rerun `make paper-tables`")
        elif defined[name] != expected:
            errors.append(
                f"{_MACROS}: \\vernier{name} prints {defined[name]!r} but {source}#{pointer} "
                f"reads {expected!r} -- rerun `make paper-tables`, or the exporter reads the wrong field"
            )
        if name not in used:
            errors.append(f"{_P}: \\vernier{name} is pinned but the paper no longer uses it")
    for name, expected in _derived_macros(root).items():
        if name in defined and defined[name] != expected:
            errors.append(
                f"{_MACROS}: \\vernier{name} prints {defined[name]!r} but the artifacts give {expected!r}"
            )
    return len(_MACRO_PINS)


def _check_pins(
    errors: list[str],
    pins: tuple[tuple[str, str, str, str, str], ...] = _PINS,
    root: Path = _ROOT,
) -> int:
    for doc, literal, source, pointer, transform in pins:
        expected = _TRANSFORMS[transform](_resolve(source, pointer, root))
        if expected != literal:
            errors.append(
                f"{doc}: pinned {literal!r} but {source}#{pointer} now reads {expected!r} "
                f"-- the artifact wins; fix the prose"
            )
            continue
        if literal not in (root / doc).read_text():
            errors.append(
                f"{doc}: pin {literal!r} ({source}#{pointer}) no longer appears in the document "
                f"-- either the figure was dropped or the pin is stale"
            )
    return len(pins)


# ── table coverage ──────────────────────────────────────────────────────────────────────────

_NUMERIC_CELL = re.compile(r"^\*{0,2}-?\d+(?:[.,]\d+)*\*{0,2}$")
# Cells that are labels or counts rather than measured figures, with the reason each is exempt.
_COVERAGE_ALLOWLIST: dict[str, str] = {
    "10": "table label: the 10K release",
    "100": "table label: the 100K release",
}


def _numeric_cells(doc: str, root: Path = _ROOT) -> list[tuple[int, str]]:
    cells: list[tuple[int, str]] = []
    for lineno, line in enumerate((root / doc).read_text().splitlines(), start=1):
        stripped = line.strip()
        if not stripped.startswith("|") or set(stripped) <= set("|-: "):
            continue
        for cell in (c.strip() for c in stripped.strip("|").split("|")):
            if _NUMERIC_CELL.match(cell):
                cells.append((lineno, cell.strip("*")))
    return cells


def _check_table_coverage(
    errors: list[str],
    pins: tuple[tuple[str, str, str, str, str], ...] = _PINS,
    root: Path = _ROOT,
) -> int:
    pinned = {literal for _, literal, _, _, _ in pins}
    checked = 0
    for doc in sorted({pin[0] for pin in pins}):
        for lineno, cell in _numeric_cells(doc, root):
            checked += 1
            bare = cell.rstrip("%")
            if bare in pinned or bare in _COVERAGE_ALLOWLIST:
                continue
            errors.append(
                f"{doc}:{lineno}: table cell {cell!r} is not pinned to a source file. "
                f"Add it to _PINS, or to _COVERAGE_ALLOWLIST with a reason."
            )
    return checked


def main() -> int:
    errors: list[str] = []
    n_pins = _check_pins(errors)
    n_cells = _check_table_coverage(errors)
    n_macros = _check_macros(errors)
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        print(
            f"\ncheck-prose-figures: {len(errors)} problem(s) across {n_pins} pins, "
            f"{n_cells} table cells and {n_macros} paper macros",
            file=sys.stderr,
        )
        return 1
    print(
        f"check-prose-figures: {n_pins} pins, {n_cells} table cells and {n_macros} paper macros "
        f"agree with their sources"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
