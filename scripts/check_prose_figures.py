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

For `paper/vernier.tex` a pin on a bare string is not enough: "9" or "89" occurs all over a
53 KB file, so such a pin passes whatever the sentence says. The paper's small counts and its
headline figures are therefore held by `_ANCHORS` (the figure inside the words that say what it
is, checked wherever those words occur) and by a census that walks every number typed into the
paper and fails on any that nothing vouches for. `tests/test_prose_gate_mutations.py` changes
the paper one figure at a time and requires this script to fail each time.

Shaped like `scripts/check_corpus_manifest.py`: it states what the prose says, states what the
artifact says, and exits nonzero on a mismatch rather than editing either.
"""

from __future__ import annotations

import json
import math
import re
import sys
from dataclasses import dataclass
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
    # A signed figure as the paper types it by hand inside math: `$+6.62$`, `$-1.32$`.
    "signed2": lambda v: f"{float(v):+.2f}",
    # A p-value as the paper types it: `1.3\times 10^{-8}`.
    "sci1_tex": lambda v: _sci_tex(float(v), 1),
    "sci2_tex": lambda v: _sci_tex(float(v), 2),
    "days_to_hours1": lambda v: f"{float(v) * 24:.1f}",
    "round_int": lambda v: str(int(round(float(v)))),
    # A bound printed with its sign in front, pinned on its digits: `-12.10`, `+10.07`.
    "abs2": lambda v: f"{abs(float(v)):.2f}",
}


def _sci_tex(value: float, digits: int) -> str:
    mantissa, exponent = f"{value:.{digits}e}".split("e")
    return f"{mantissa}\\times 10^{{{int(exponent)}}}"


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
_NET = "data/net_overcall_posthoc.json"
_NG = "judges.gemini-2.5-flash"
_REV = "data/rater_review_sensitivity_posthoc.json"
_RQ = "judges.qwen3-vl"
_RQ_SUB = f"{_RQ}.review_substituted.overall.manipulation.review_substituted"
_TIP = "primary.mcnemar_min_overcall_reversals_to_lose_alpha"
_DEP = "data/judge_error_dependence_posthoc.json"
_DEP_H, _DEP_M = "error_dependence.hand_ge1", "error_dependence.manipulation"
_DEP_TEST = "stratified_by_corpus.overcalls_given_rater_negative_and_corpus"
_DEP_TEST_NAME = "overcalls_given_rater_negative_and_corpus"
_DEP_OR = "audit.overcall_odds_ratio"
_DEP_ARMS = "audit.ppi_arm_dependence.summary"
_DEP_FAM = "holm_family_sensitivity"
_DEP_SIDE = "sidedness_sensitivity.summary"
_DEP_GOLD = "gold_selection_check.summary"
_DEP_POWER = "gold_selection_power.summary"
_DEFF_INT = "design_effect_interval.summary"
_DJC = "data/deff_jackknife_coverage_posthoc.json"
_DJC_W, _DJC_F = "summary.coverage.worker.normal", "summary.coverage.factory.normal"
_DJC_ALT = "summary.alternatives"
_COV = "data/ppi_coverage_posthoc.json"
_CV_THREE = "summary.d113_three_populations"
_CV_EXACT = "gold_only_exact.comparisons.egocentric-10k_minus_ego4d"
_CV_EGO4D = "margins.vendor_full_arm.egocentric-10k_minus_ego4d"
_CV_EGO = "prevalence.vendor_full_arm.egocentric-10k"
_CV_OPEN_EPIC = "margins.open_judge_gold_pool.egocentric-10k_minus_epic-kitchens-100"
_NQ = "judges.qwen3-vl"
_NG_EGO = f"{_NG}.per_corpus.egocentric-10k"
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
    (_P, "37.5", _POSTHOC, "error_direction_both_judges.judges.gemini-2.5-flash.overall.hand_ge1.over_wilson.rate_pct", "pp1"),
    (_P, "21.2", _POSTHOC, "error_direction_both_judges.judges.gemini-2.5-flash.overall.hand_ge1.over_wilson.lo_pct", "pp1"),
    (_P, "57.3", _POSTHOC, "error_direction_both_judges.judges.gemini-2.5-flash.overall.hand_ge1.over_wilson.hi_pct", "pp1"),
    (_P, "-1.02", _MARGIN, f"{_EPIC_MANIP}.corrected_margin_pp", "pp2"),
    (_P, "-11.68", _MARGIN, f"{_EPIC_MANIP}.ci_pp.lo", "pp2"),
    (_P, "9.65", _MARGIN, f"{_EPIC_MANIP}.ci_pp.hi", "pp2"),
    (_P, "6.62", _MARGIN, f"{_EPIC_MANIP}.published_margin_pp", "pp2"),
    (_P, "6.05", _MARGIN, f"{_EPIC_HAND}.published_margin_pp", "pp2"),
    (_P, "-1.32", _MARGIN, "vendor_full_arm.comparisons.egocentric-10k_minus_epic-kitchens-100.manipulation.corrected_margin_pp", "pp2"),
    (_P, "-10.78", _MARGIN, "vendor_full_arm.comparisons.egocentric-10k_minus_epic-kitchens-100.manipulation.ci_pp.lo", "pp2"),
    (_P, "8.14", _MARGIN, "vendor_full_arm.comparisons.egocentric-10k_minus_epic-kitchens-100.manipulation.ci_pp.hi", "pp2"),
    (_P, "84.43", _MARGIN, "vendor_full_arm.prevalence.egocentric-10k.manipulation.value", "pct2"),
    (_P, "91.72", _MARGIN, "vendor_full_arm.prevalence.egocentric-10k.hand_count.value", "pct2"),
    (_P, "-11.28", _POSTHOC, f"{_PH_VEND_MANIP}.model1_epic_k37_grid.1.margin_ci_pp.lo", "pp2"),
    (_P, "8.64", _POSTHOC, f"{_PH_VEND_MANIP}.model1_epic_k37_grid.1.margin_ci_pp.hi", "pp2"),
    (_P, "-12.07", _POSTHOC, f"{_PH_VEND_MANIP}.model2_direct_deff.ci_pp.lo", "pp2"),
    (_P, "9.43", _POSTHOC, f"{_PH_VEND_MANIP}.model2_direct_deff.ci_pp.hi", "pp2"),
    (_P, "2.18", _POSTHOC, "raw_corpus_clustering.S10k-S.tasks.hand_ge1.factory_deff", "ratio2"),
    (_P, "5.65", _POSTHOC, "raw_corpus_clustering.S10k-U.tasks.hand_eq2.factory_deff", "ratio2"),
    (_P, "0.039", _POSTHOC, "raw_corpus_clustering.S10k-U.tasks.hand_ge1.worker_anova.icc", "ratio3"),
    (_P, "0.106", _POSTHOC, "raw_corpus_clustering.S10k-U.tasks.hand_eq2.worker_anova.icc", "ratio3"),
    (_P, "4.76", _W4, "H5.egocentric.error_rate", "pct2"),
    (_P, "8.33", _W4, "H5.epic_kitchens.error_rate", "pct2"),
    # H6 against a constant answer (D099): the stored-label pool the probe was trained from.
    # Its per-class record ("73 of 90 ...") was six bare integers here until the v2.1 review
    # showed they constrained nothing; it is `probe per-class record` in _ANCHORS now, as is
    # every other small count the paper types. The fidelity, the ECE and the rest of that
    # paragraph are macros, pinned in _MACRO_PINS below.
    (_P, "29{,}400", _W4, "h6_a8_baseline.teacher_fidelity_holdout.n_stored_label_pool", "int_tex"),
    (_P, "3.57", _W4, "H5.diff_pp", "pp2"),
    (_P, "0.67", _POSTHOC, f"{_PH_VEND_MANIP}.iid_gold_per_arm.floor_half_width_pp", "pp2"),
    (_P, "0.32", _E2, "H1b.diff_pp", "pp2"),
    (_P, "1.25", _E5, "H3.manipulation_spread_pp", "pp2"),
    (_P, "0.25", _E5, "H3.hand_count_spread_pp", "pp2"),
    # D147: the writeup's gold-set size. It said the first batch's count in two places after
    # D085 had added the second; tests/test_posthoc_companion.py holds the per-corpus counts.
    (_W, "153", _W4, "n_primary", "raw_int"),
    (_W, "34", _W4, "intra_rater.manipulation.n_pairs", "raw_int"),
    # D120: the coverage caveat in the writeup and the blog draft. The block is rendered by
    # scripts/render_coverage_caveat.py and compared whole by `make check-coverage-caveat`; these
    # pins hold its headline figures a second way, from the artifact, without that script.
    (_W, "52.4", _COV, "summary.prevalence_min_coverage", "pct1"),
    (_W, "94.1", _COV, "summary.prevalence_max_coverage", "pct1"),
    (_W, "73.7", _COV, "summary.margin_min_coverage", "pct1"),
    (_W, "94.6", _COV, "summary.margin_max_coverage", "pct1"),
    (_W, "47.5", _COV, "summary.prevalence_max_one_sided_miss_above_truth", "pct1"),
    (_W, "11.9", _COV, "summary.prevalence_max_one_sided_miss_below_truth", "pct1"),
    (_W, "92.9", _COV, "prevalence.open_judge_gold_pool.egocentric-10k.manipulation.min_coverage", "pct1"),
    # D119's figures in the same block: the three-population floor it supersedes, the factor
    # that does not carry over to the fourth population, and the overdispersed worst case.
    (_W, "84.2", _COV, "summary.d113_three_populations.prevalence_min_coverage", "pct1"),
    (_W, "91.7", _COV, "summary.d113_three_populations.margin_min_coverage", "pct1"),
    (_W, "75.4", _COV, "summary.d113_three_populations.calibrated_min_coverage_in_lower_bound", "pct1"),
    (_W, "44.2", _COV, "summary.dependence_min_coverage", "pct1"),
    (_B, "84.2", _COV, "summary.d113_three_populations.prevalence_min_coverage", "pct1"),
    (_B, "75.4", _COV, "summary.d113_three_populations.calibrated_min_coverage_in_lower_bound", "pct1"),
    (_B, "44.2", _COV, "summary.dependence_min_coverage", "pct1"),
    (_W, "12.18", _COV, f"{_CV_OPEN_EPIC}.manipulation.calibrated.ci_pp.lo", "abs2"),
    (_W, "10.15", _COV, f"{_CV_OPEN_EPIC}.manipulation.calibrated.ci_pp.hi", "abs2"),
    (_B, "52.4", _COV, "summary.prevalence_min_coverage", "pct1"),
    (_B, "94.1", _COV, "summary.prevalence_max_coverage", "pct1"),
    (_B, "94.6", _COV, "summary.margin_max_coverage", "pct1"),
    (_B, "47.5", _COV, "summary.prevalence_max_one_sided_miss_above_truth", "pct1"),
    (_B, "92.9", _COV, "prevalence.open_judge_gold_pool.egocentric-10k.manipulation.min_coverage", "pct1"),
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
    # D103: the paired test of net over-calling, from its own artifact.
    ("NetAlpha", _NET, "alpha", "ratio2"),
    ("NetGemHandP", _NET, f"{_NG}.overall.hand_ge1.mcnemar_exact_p", "ratio4"),
    ("NetGemHandPp", _NET, f"{_NG}.overall.hand_ge1.net_bias_pp", "signed_pp2"),
    ("NetGemManipOver", _NET, f"{_NG}.overall.manipulation.over", "raw_int"),
    ("NetGemManipUnder", _NET, f"{_NG}.overall.manipulation.under", "raw_int"),
    ("NetGemManipN", _NET, f"{_NG}.overall.manipulation.n", "raw_int"),
    ("NetGemManipPp", _NET, f"{_NG}.overall.manipulation.net_bias_pp", "signed_pp2"),
    ("NetGemManipP", _NET, f"{_NG}.overall.manipulation.mcnemar_exact_p", "ratio2"),
    ("NetQwenHandP", _NET, f"{_NQ}.overall.hand_ge1.mcnemar_exact_p", "ratio3"),
    ("NetQwenManipP", _NET, f"{_NQ}.overall.manipulation.mcnemar_exact_p", "ratio3"),
    ("NetGemEgoHandOver", _NET, f"{_NG_EGO}.hand_ge1.over", "raw_int"),
    ("NetGemEgoHandUnder", _NET, f"{_NG_EGO}.hand_ge1.under", "raw_int"),
    ("NetGemEgoHandP", _NET, f"{_NG_EGO}.hand_ge1.mcnemar_exact_p", "ratio2"),
    ("NetGemEgoManipOver", _NET, f"{_NG_EGO}.manipulation.over", "raw_int"),
    ("NetGemEgoManipUnder", _NET, f"{_NG_EGO}.manipulation.under", "raw_int"),
    ("NetGemEgoManipP", _NET, f"{_NG_EGO}.manipulation.mcnemar_exact_p", "ratio3"),
    ("NetGemFirstManipP", _NET, f"{_NG}.sensitivity.first_batch_93.manipulation.mcnemar_exact_p", "ratio3"),
    ("NetGemSecondManipOver", _NET, f"{_NG}.sensitivity.second_batch_60.manipulation.over", "raw_int"),
    ("NetGemSecondManipUnder", _NET, f"{_NG}.sensitivity.second_batch_60.manipulation.under", "raw_int"),
    ("NetQwenSecondManipOver", _NET, f"{_NQ}.sensitivity.second_batch_60.manipulation.over", "raw_int"),
    ("NetQwenSecondManipUnder", _NET, f"{_NQ}.sensitivity.second_batch_60.manipulation.under", "raw_int"),
    # D142: the same paired readings with the rater's review labels substituted, and the
    # number of reversed over-call frames at which each stops clearing the level.
    ("RevNReviewed", _REV, "review_pass.n_reviewed", "raw_int"),
    ("RevNDisagreement", _REV, "review_pass.n_by_arm.disagreement", "raw_int"),
    ("RevQwenManipReversed", _REV, f"{_RQ}.tipping.manipulation.review_reach.overcall_frames_reversed_by_review", "raw_int"),
    ("RevQwenManipOver", _REV, f"{_RQ_SUB}.over", "raw_int"),
    ("RevQwenManipUnder", _REV, f"{_RQ_SUB}.under", "raw_int"),
    ("RevQwenManipP", _REV, f"{_RQ_SUB}.mcnemar_exact_p", "ratio3"),
    ("RevQwenHandTip", _REV, f"{_RQ}.tipping.hand_ge1.{_TIP}", "raw_int"),
    ("RevQwenManipTip", _REV, f"{_RQ}.tipping.manipulation.{_TIP}", "raw_int"),
    ("RevGemHandTip", _REV, f"judges.gemini-2.5-flash.tipping.hand_ge1.{_TIP}", "raw_int"),
    # D158: the two judges' shared over-call frames, the exact test of independence given the
    # rater's label and the corpus, the registered unit's statistic, and judge-judge agreement.
    ("DepHandVendor", _DEP, f"{_DEP_H}.overcall_frames.vendor", "raw_int"),
    ("DepHandOpen", _DEP, f"{_DEP_H}.overcall_frames.open", "raw_int"),
    ("DepHandShared", _DEP, f"{_DEP_H}.overcall_frames.shared", "raw_int"),
    ("DepHandDistinct", _DEP, f"{_DEP_H}.overcall_frames.distinct", "raw_int"),
    ("DepHandExpected", _DEP, f"{_DEP_H}.{_DEP_TEST}.shared_expected_if_independent", "ratio2"),
    ("DepHandP", _DEP, f"{_DEP_H}.{_DEP_TEST}.p_one_sided_at_least_observed", "ratio3"),
    ("DepManipVendor", _DEP, f"{_DEP_M}.overcall_frames.vendor", "raw_int"),
    ("DepManipOpen", _DEP, f"{_DEP_M}.overcall_frames.open", "raw_int"),
    ("DepManipShared", _DEP, f"{_DEP_M}.overcall_frames.shared", "raw_int"),
    ("DepManipDistinct", _DEP, f"{_DEP_M}.overcall_frames.distinct", "raw_int"),
    ("DepManipExpected", _DEP, f"{_DEP_M}.{_DEP_TEST}.shared_expected_if_independent", "ratio2"),
    ("DepManipP", _DEP, f"{_DEP_M}.{_DEP_TEST}.p_one_sided_at_least_observed", "ratio3"),
    ("DepManipUnderShared", _DEP, f"{_DEP_M}.undercalls_given_rater_positive.both_judges_wrong", "raw_int"),
    ("DepManipPhi", _DEP, f"{_DEP_M}.all_errors.phi", "ratio3"),
    ("DepManipSharedReviewed", _DEP, f"{_DEP_M}.review_by_overcall_cell.both_judges.reviewed", "raw_int"),
    ("DepManipSharedReversed", _DEP, f"{_DEP_M}.review_by_overcall_cell.both_judges.reversed_by_review", "raw_int"),
    ("DepPoolN", _DEP, "n_gold_pool", "raw_int"),
    ("DepAcOneHand", _DEP, "judge_judge_agreement.gold_pools.hand_ge1.ac1", "ratio3"),
    ("DepAcOneManip", _DEP, "judge_judge_agreement.gold_pools.manipulation.ac1", "ratio3"),
    # D162: the hostile reading of D158's file, in its `audit` block.
    ("DepNTests", _DEP, "summary.n_exact_tests", "raw_int"),
    ("DepManipHolmP", _DEP, "audit.summary.quoted_manipulation_test_holm_p", "ratio3"),
    ("DepHolmSurvivors", _DEP, "audit.summary.n_tests_below_alpha_after_holm", "raw_int"),
    ("DepHandShort", _DEP, "audit.summary.quoted_hand_test_shared_frames_short_of_rejecting", "raw_int"),
    ("DepManipSlack", _DEP, "audit.summary.quoted_manipulation_test_shared_frames_above_not_rejecting", "raw_int"),
    ("DepHandOrLo", _DEP, f"{_DEP_OR}.hand_ge1.{_DEP_TEST_NAME}.ci95.lo", "ratio2"),
    ("DepHandOrHi", _DEP, f"{_DEP_OR}.hand_ge1.{_DEP_TEST_NAME}.ci95.hi", "pp1"),
    ("DepManipOrLo", _DEP, f"{_DEP_OR}.manipulation.{_DEP_TEST_NAME}.ci95.lo", "ratio2"),
    ("DepManipOrHi", _DEP, f"{_DEP_OR}.manipulation.{_DEP_TEST_NAME}.ci95.hi", "pp1"),
    ("DepManipReviewP", _DEP, "audit.summary.quoted_manipulation_test_p_under_review_labels", "ratio3"),
    ("DepPpiPrevCorrMin", _DEP, f"{_DEP_ARMS}.prevalence_correlation_min", "ratio2"),
    ("DepPpiPrevCorrMax", _DEP, f"{_DEP_ARMS}.prevalence_correlation_max", "ratio2"),
    ("DepPpiMarginCorrMin", _DEP, f"{_DEP_ARMS}.margin_correlation_min", "ratio2"),
    ("DepPpiMarginCorrMax", _DEP, f"{_DEP_ARMS}.margin_correlation_max", "ratio2"),
    ("DepPpiNPrev", _DEP, f"{_DEP_ARMS}.n_prevalence_cells", "raw_int"),
    ("DepPpiNMargins", _DEP, f"{_DEP_ARMS}.n_margins", "raw_int"),
    # D171: Holm's verdict on the quoted test under every family the tests' names define, and
    # jackknife intervals on the linearised design effects.
    ("DepNDistinct", _DEP, f"{_DEP_FAM}.n_distinct_tests", "raw_int"),
    ("DepFamN", _DEP, f"{_DEP_FAM}.summary.n_families_with_a_correction", "raw_int"),
    ("DepFamRejects", _DEP, f"{_DEP_FAM}.summary.n_families_in_which_the_quoted_manipulation_test_is_below_alpha", "raw_int"),
    ("DepFamPMin", _DEP, f"{_DEP_FAM}.summary.quoted_manipulation_test_holm_p_min", "ratio3"),
    ("DepFamPMax", _DEP, f"{_DEP_FAM}.summary.quoted_manipulation_test_holm_p_max", "ratio3"),
    # D181: the same families with the tests read two-sided, and the gold-selection check.
    ("DepTwoSidedRawMin", _DEP, f"{_DEP_SIDE}.quoted_manipulation_test_two_sided_raw_p_min", "ratio3"),
    ("DepTwoSidedRawMax", _DEP, f"{_DEP_SIDE}.quoted_manipulation_test_two_sided_raw_p_max", "ratio3"),
    (
        "DepPointFamRejects",
        _DEP,
        f"{_DEP_SIDE}.by_side.point_probability.n_families_with_a_correction_in_which_it_is_below_alpha",
        "raw_int",
    ),
    (
        "DepDoubledFamRejects",
        _DEP,
        f"{_DEP_SIDE}.by_side.doubled.n_families_with_a_correction_in_which_it_is_below_alpha",
        "raw_int",
    ),
    ("GoldSelN", _DEP, f"{_DEP_GOLD}.n_tests", "raw_int"),
    ("GoldSelMinP", _DEP, f"{_DEP_GOLD}.min_raw_p", "ratio2"),
    ("GoldSelNMin", _DEP, f"{_DEP_GOLD}.n_gold_min", "raw_int"),
    ("GoldSelNMax", _DEP, f"{_DEP_GOLD}.n_gold_max", "raw_int"),
    ("GoldSelMaxDiff", _DEP, f"{_DEP_GOLD}.max_abs_gold_minus_unlabelled_pp", "pp1"),
    # D192: what the gold-selection check could have seen, and the corpora taken together.
    ("GoldPowDetectMin", _DEP, f"{_DEP_POWER}.smallest_detectable_abs_difference_pp_min", "pp1"),
    ("GoldPowDetectMax", _DEP, f"{_DEP_POWER}.smallest_detectable_abs_difference_pp_max", "pp1"),
    ("GoldPowNoHigher", _DEP, f"{_DEP_POWER}.n_cells_in_which_no_higher_gold_rate_is_below_alpha", "raw_int"),
    ("GoldPowPooledN", _DEP, f"{_DEP_POWER}.n_pooled_tests", "raw_int"),
    ("GoldPowPooledNGold", _DEP, f"{_DEP_POWER}.pooled_n_gold_min", "raw_int"),
    ("GoldPowPooledMinP", _DEP, f"{_DEP_POWER}.pooled_min_p_point_probability", "ratio2"),
    ("DeffNCells", _POSTHOC, f"{_DEFF_INT}.n_cells", "raw_int"),
    ("DeffWorkerAboveOne", _POSTHOC, f"{_DEFF_INT}.n_worker_cells_with_interval_above_one", "raw_int"),
    ("DeffWorkerBelow", _POSTHOC, f"{_DEFF_INT}.n_worker_cells_with_interval_below_threshold", "raw_int"),
    ("DeffWorkerLoMin", _POSTHOC, f"{_DEFF_INT}.worker_ci95_lo_min", "ratio2"),
    ("DeffWorkerHiMax", _POSTHOC, f"{_DEFF_INT}.worker_ci95_hi_max", "ratio2"),
    ("DeffLinMaxDiff", _POSTHOC, f"{_DEFF_INT}.worker_max_abs_linearised_minus_registered", "ratio2"),
    ("DeffFactoryAboveOne", _POSTHOC, f"{_DEFF_INT}.n_factory_cells_with_interval_above_one", "raw_int"),
    ("DeffFactoryAboveThreshold", _POSTHOC, f"{_DEFF_INT}.n_factory_cells_with_interval_above_threshold", "raw_int"),
    ("DeffFactoryAboveWorker", _POSTHOC, f"{_DEFF_INT}.n_cells_with_factory_interval_above_worker_interval", "raw_int"),
    ("DeffFactoryLoMin", _POSTHOC, f"{_DEFF_INT}.factory_ci95_lo_min", "ratio2"),
    # D182: simulated coverage of D171's jackknife intervals, and the counts under other intervals.
    ("DjcReplicates", _DJC, "replicates", "int_tex"),
    ("DjcNPopulations", _DJC, "summary.n_populations", "raw_int"),
    ("DjcWorkerHeavyObsCovMin", _DJC, f"{_DJC_W}.by_population.all_or_nothing_observed.coverage_min", "pct1"),
    ("DjcWorkerHeavyThrCovMin", _DJC, f"{_DJC_W}.by_population.all_or_nothing_threshold.coverage_min", "pct1"),
    ("DjcWorkerBootCovMin", _DJC, f"{_DJC_W}.by_population.cluster_bootstrap.coverage_min", "pct1"),
    ("DjcWorkerBootCovMax", _DJC, f"{_DJC_W}.by_population.cluster_bootstrap.coverage_max", "pct1"),
    ("DjcWorkerAboveMax", _DJC, f"{_DJC_W}.rate_wholly_above_truth_max", "pct1"),
    ("DjcFactoryHeavyObsCovMin", _DJC, f"{_DJC_F}.by_population.all_or_nothing_observed.coverage_min", "pct1"),
    ("DjcFactoryHeavyThrCovMin", _DJC, f"{_DJC_F}.by_population.all_or_nothing_threshold.coverage_min", "pct1"),
    ("DjcFactoryBootCovMin", _DJC, f"{_DJC_F}.by_population.cluster_bootstrap.coverage_min", "pct1"),
    ("DjcFactoryBootCovMax", _DJC, f"{_DJC_F}.by_population.cluster_bootstrap.coverage_max", "pct1"),
    ("DjcFactoryAboveMax", _DJC, f"{_DJC_F}.rate_wholly_above_truth_max", "pct1"),
    ("DjcNAlt", _DJC, "summary.n_alternative_intervals", "raw_int"),
    ("DjcAltWorkerAboveOneMin", _DJC, f"{_DJC_ALT}.fewest_worker_cells_with_interval_above_one", "raw_int"),
    ("DjcAltAllBelow", _DJC, f"{_DJC_ALT}.n_alternatives_with_every_worker_cell_below_threshold", "raw_int"),
    ("DjcAltWorkerBelowMin", _DJC, f"{_DJC_ALT}.fewest_worker_cells_with_interval_below_threshold", "raw_int"),
    ("DjcAltWorkerHiMax", _DJC, f"{_DJC_ALT}.worker_hi_max", "ratio2"),
    ("DjcAltFactoryAboveThresholdMin", _DJC, f"{_DJC_ALT}.fewest_factory_cells_with_interval_above_threshold", "raw_int"),
    ("DjcAltFactoryAboveThresholdMax", _DJC, f"{_DJC_ALT}.most_factory_cells_with_interval_above_threshold", "raw_int"),
    # D113: simulated coverage of the nominal 95% PPI++ intervals, from its own artifact. Since
    # D119 the unqualified figures are over four populations; `...Three` are D113's three.
    ("CovReplicates", _COV, "replicates", "int_tex"),
    ("CovPrevMin", _COV, "summary.prevalence_min_coverage", "pct1"),
    ("CovPrevMax", _COV, "summary.prevalence_max_coverage", "pct1"),
    ("CovPrevMinT", _COV, "summary.prevalence_min_coverage_student_t", "pct1"),
    ("CovMarginMin", _COV, "summary.margin_min_coverage", "pct1"),
    ("CovMarginMax", _COV, "summary.margin_max_coverage", "pct1"),
    ("CovMarginMinT", _COV, "summary.margin_min_coverage_student_t", "pct1"),
    ("CovMissAbove", _COV, "summary.prevalence_max_one_sided_miss_above_truth", "pct1"),
    ("CovMissBelow", _COV, "summary.prevalence_max_one_sided_miss_below_truth", "pct1"),
    ("CovEgoHandMin", _COV, f"{_CV_EGO}.hand_count.min_coverage", "pct1"),
    ("CovEgoManipMin", _COV, f"{_CV_EGO}.manipulation.min_coverage", "pct1"),
    ("CovWiden", _COV, "summary.margin_max_widening_factor", "ratio2"),
    ("CovMarginCells", _COV, "summary.n_margin_cells", "raw_int"),
    # D119: the fourth population, the tuned multiplier's instability, the judge-free exact
    # test and the overdispersed unlabelled count.
    ("CovPrevMinThree", _COV, f"{_CV_THREE}.prevalence_min_coverage", "pct1"),
    ("CovMarginMinThree", _COV, f"{_CV_THREE}.margin_min_coverage", "pct1"),
    ("CovWidenThree", _COV, f"{_CV_THREE}.margin_max_widening_factor", "ratio2"),
    ("CovThreeCalLower", _COV, f"{_CV_THREE}.calibrated_min_coverage_in_lower_bound", "pct1"),
    ("CovReadingsChanged", _COV, "summary.n_margin_readings_changed_calibrated", "raw_int"),
    ("CovEgoFourDHandDist", _COV, f"{_CV_EGO4D}.hand_count.distance_from_zero_in_se", "ratio2"),
    ("CovEgoFourDHandCrit", _COV, f"{_CV_EGO4D}.hand_count.calibrated.critical_value", "ratio2"),
    ("CovExactHandP", _COV, f"{_CV_EXACT}.hand_count.holm_adjusted_p", "ratio3"),
    ("CovExactManipP", _COV, f"{_CV_EXACT}.manipulation.holm_adjusted_p", "ratio3"),
    ("CovExactTests", _COV, "summary.gold_only_exact_n_tests", "raw_int"),
    ("CovDepMarginDrop", _COV, "dependence.by_scenario.plug_in.margin_max_coverage_drop", "pct1"),
    ("CovDepPrevDrop", _COV, "dependence.by_scenario.plug_in.prevalence_max_coverage_drop", "pct1"),
    ("CovDepMin", _COV, "summary.dependence_min_coverage", "pct1"),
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
    "NetMinCorpusP": "derived below: the smallest single-corpus McNemar p over both judges and tasks",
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
    net = _resolve(_NET, "judges", root)
    corpus_p = [
        float(cell["mcnemar_exact_p"])
        for judge in net.values()
        for scope in judge["per_corpus"].values()
        for cell in scope.values()
    ]
    return {
        "NetMinCorpusP": f"{min(corpus_p):.3f}",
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


def _appears_as_figure(literal: str, text: str) -> bool:
    """The literal occurs as a whole number, not as digits inside a longer one: "9" is not
    found in "96.42", nor "0.69" in "0.6933", nor "144" in "2,144"."""
    pattern = rf"(?<![\d.])(?<!\d,)(?<!\{{,\}}){re.escape(literal)}(?!\d)(?![.,]\d)(?!\{{,\}}\d)"
    return re.search(pattern, text) is not None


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
        if not _appears_as_figure(literal, (root / doc).read_text()):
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

# ── anchored pins ───────────────────────────────────────────────────────────────────────────
# A `_PINS` entry asks only that a string occur somewhere in a file. For "37.5" that is a real
# constraint; for "9", "73" or "89" in a 53 KB paper it is none, and a review of paper v2.1
# changed "9 of 24" to "8 of 24", "73 of 90" to "74 of 90", "89 gold frames" to 88 and
# "(55 more than exist)" to 56 with this check still exiting 0 (D102, finding F2).
#
# An anchor closes that. It is a regular expression over the document's prose with one capture
# group per figure, written around the *words* that say what the figure is, never around the
# digits. Wherever the words occur, the captured figures must be exactly what the artifacts
# print -- so a typed literal can no longer drift while its sentence stays put -- and the
# sentence must still occur, so a dropped claim is not silently passing.
#
# `allowed` holds one or more tuples of sources. One tuple is the plain case. Several is for a
# shape the paper uses for a family of figures ("x of y", "[lo, hi]"): every occurrence must be
# one member of the family, and every member not listed in `optional` must occur.

_Source = tuple[str, str, str]  # (file or `_DERIVED`, pointer or derived name, transform)
_DERIVED = "derived"
_NUM = r"\d+(?:\{,\}\d{3})*(?:\.\d+)?"
_SNUM = rf"[+-]?{_NUM}"
_SCI = r"\d\.\d+\\times 10\^\{-?\d+\}"


@dataclass(frozen=True)
class _Anchor:
    doc: str
    name: str
    pattern: str
    allowed: tuple[tuple[_Source, ...], ...]
    optional: frozenset[int] = frozenset()
    min_matches: int = 1


_TEX_UNWRAP = ("\\textbf{", "\\emph{")
_TEX_COMMENT = re.compile(r"(?<!\\)%.*")


def _unwrap_tex(text: str) -> str:
    """`\\textbf{9 of 24}` -> `9 of 24`: emphasis is typography, and must not hide a figure."""
    for command in _TEX_UNWRAP:
        while (start := text.find(command)) != -1:
            depth, i = 1, start + len(command)
            while i < len(text) and depth:
                depth += {"{": 1, "}": -1}.get(text[i], 0)
                i += 1
            text = text[:start] + text[start + len(command) : i - 1] + text[i:]
    return text


def _prose(doc: str, root: Path = _ROOT) -> str:
    """The document as a reader meets it: no comments, no emphasis markup, one space between
    words. A LaTeX file starts at `\\begin{document}`; its preamble holds no claim."""
    text = (root / doc).read_text()
    if doc.endswith(".tex"):
        text = "\n".join(_TEX_COMMENT.sub("", line) for line in text.splitlines())
        begin = text.find("\\begin{document}")
        text = _unwrap_tex(text[max(begin, 0) :])
    else:
        text = text.replace("**", "")
    return " ".join(text.split())


def _derived_values(root: Path = _ROOT) -> dict[str, Any]:
    """Figures the paper states that are arithmetic on artifact fields rather than one field.
    Each is recomputed here, from the artifacts, so the prose is held to the arithmetic."""
    manip = _resolve(_POSTHOC, _PH_VEND_MANIP, root)
    iid_gold = int(manip["iid_gold_per_arm"]["gold_per_arm"])
    held = (
        int(_resolve(_W4, f"{_VENDOR}.H5.egocentric.n", root)),
        int(_resolve(_W4, f"{_VENDOR}.H5.epic_kitchens.n", root)),
    )
    cells = [
        task
        for draw in _resolve(_POSTHOC, "raw_corpus_clustering", root).values()
        for task in draw["tasks"].values()
    ]
    worker_excess = [float(cell["worker_width_excess_pct"]) for cell in cells]
    factory_excess = [float(cell["factory_width_excess_pct"]) for cell in cells]
    worker_deff = [float(cell["worker_deff"]) for cell in cells]
    factory_deff = [float(cell["factory_deff"]) for cell in cells]
    icc = [float(cell["worker_anova"]["icc"]) for cell in cells]
    prevalence = _resolve(_MARGIN, "vendor_full_arm.prevalence.egocentric-10k.manipulation.ci", root)
    replication = [
        float(_resolve(source, f"{block}.{rate}.diff_pp", root))
        for source, block in ((_E2, "H1"), (_E100K, "published_comparison"))
        for rate in ("hand_ge1_rate", "active_manipulation_rate")
    ]
    two_hands = [
        float(_resolve(source, f"{block}.hand_eq2_rate.diff_pp", root))
        for source, block in ((_E2, "H1"), (_E100K, "published_comparison"))
    ]
    n_unlabelled = int(_resolve(_MARGIN, "vendor_full_arm.prevalence.epic-kitchens-100.manipulation.n_unlabelled", root))
    k_epic = int(_resolve(_POSTHOC, "evaluation_cluster_sensitivity.epic_participants_K", root))
    cost = sum(float(v["total_cost_usd"]) for v in _resolve(_E2, "per_variant", root).values())
    return {
        # iid sizing minus the gold held in each arm, summed over the two arms: a TOTAL. The
        # abstract of paper v2.1 printed it after "per arm" (D102, finding F1), which is why the per-arm
        # figures are derived beside it and the anchors below say which is which.
        "extra_gold_total_iid": sum(max(0, iid_gold - h) for h in held),
        "extra_gold_per_arm_iid_lo": min(max(0, iid_gold - h) for h in held),
        "extra_gold_per_arm_iid_hi": max(max(0, iid_gold - h) for h in held),
        "worker_excess_lo": min(worker_excess),
        "worker_excess_hi": max(worker_excess),
        "factory_excess_lo": min(factory_excess),
        "factory_excess_hi": max(factory_excess),
        # iid understates a worker-aware width w by 1 - 1/(1 + excess).
        "iid_understates_lo": (1 - 1 / (1 + min(worker_excess) / 100)) * 100,
        "iid_understates_hi": (1 - 1 / (1 + max(worker_excess) / 100)) * 100,
        "worker_deff_lo": min(worker_deff),
        "worker_deff_hi": max(worker_deff),
        "factory_deff_lo": min(factory_deff),
        "factory_deff_hi": max(factory_deff),
        "worker_icc_lo": min(icc),
        "worker_icc_hi": max(icc),
        "vendor_ego_manip_ci_width_pp": (float(prevalence["hi"]) - float(prevalence["lo"])) * 100,
        # "within 1 percentage point" / "by over 6 points": the bound the sentence leans on.
        "replication_within_pp": math.ceil(max(abs(d) for d in replication)),
        "two_hands_over_pp": math.floor(min(abs(d) for d in two_hands)),
        "open_judge_cost_usd": cost,
        "sqrt_model2_deff": math.sqrt(float(manip["model2_direct_deff"]["deff_multiplier"])),
        # Kish's factor for N frames spread evenly over K participants, 1 + (N - 1) / K: what
        # `scripts/cluster_posthoc.py::expected_m_tilde` returns at sum_p_sq = 1 / K.
        "epic_m_tilde_equal_weights": 1.0 + (n_unlabelled - 1) / k_epic,
    }


def _expected(source: _Source, root: Path, derived: dict[str, Any]) -> str:
    path, pointer, transform = source
    value = derived[pointer] if path == _DERIVED else _resolve(path, pointer, root)
    return _TRANSFORMS[transform](value)


def _snippet(text: str, start: int, end: int, pad: int = 40) -> str:
    return text[max(0, start - pad) : end + pad]


def _check_anchors(
    errors: list[str],
    anchors: tuple[_Anchor, ...] | None = None,
    root: Path = _ROOT,
    covered: dict[str, list[tuple[int, int]]] | None = None,
) -> int:
    """Every occurrence of every anchor's wording carries the artifacts' figures, and every
    anchored claim is still made. Records the character spans it vouched for in `covered`."""
    anchors = _ANCHORS if anchors is None else anchors
    derived: dict[str, Any] | None = None
    texts: dict[str, str] = {}
    for anchor in anchors:
        if anchor.doc not in texts:
            texts[anchor.doc] = _prose(anchor.doc, root)
        text = texts[anchor.doc]
        if derived is None and any(src[0] == _DERIVED for tup in anchor.allowed for src in tup):
            derived = _derived_values(root)
        allowed = [tuple(_expected(src, root, derived or {}) for src in tup) for tup in anchor.allowed]
        seen: set[int] = set()
        matches = 0
        for match in re.finditer(anchor.pattern, text):
            matches += 1
            got = match.groups()
            if got in allowed:
                seen.update(i for i, tup in enumerate(allowed) if tup == got)
                if covered is not None:
                    covered.setdefault(anchor.doc, []).extend(
                        match.span(g) for g in range(1, len(got) + 1)
                    )
                continue
            want = " or ".join(repr(tup) for tup in dict.fromkeys(allowed))
            errors.append(
                f"{anchor.doc}: [{anchor.name}] prose reads {got!r} at "
                f"\u2026{_snippet(text, *match.span())}\u2026 but the artifacts give {want} "
                f"-- the artifact wins; fix the prose"
            )
        if matches < anchor.min_matches:
            errors.append(
                f"{anchor.doc}: [{anchor.name}] wording matched {matches} time(s), expected at "
                f"least {anchor.min_matches} -- the claim was dropped or reworded; update the "
                f"anchor so the figure stays pinned"
            )
            continue
        for i, tup in enumerate(allowed):
            if i not in seen and i not in anchor.optional and matches:
                errors.append(
                    f"{anchor.doc}: [{anchor.name}] {tup!r} is pinned to "
                    f"{', '.join(f'{s[0]}#{s[1]}' for s in anchor.allowed[i])} but no longer "
                    f"appears in that wording"
                )
    return len(anchors)


# ── census: no unaccounted figure in the paper ──────────────────────────────────────────────
# The anchors say "this sentence, these figures". The census is the converse and is what makes
# the list of anchors complete rather than a sample: it walks every number typed into the
# paper's prose and asks who vouches for it.
#
# - In the headline sections (abstract, introduction, conclusion) every single occurrence must
#   sit inside an anchor's capture, or inside a `_CONTEXT_ALLOW` phrase that says why it is not
#   a measured figure. A new or changed number there fails until someone pins it.
# - Elsewhere the check is on the value: it must be a figure some pin or anchor resolves from
#   an artifact, or be listed in `_PAPER_VALUE_ALLOWLIST` with the reason no artifact holds it.

_CENSUS_DOC = _P
_TOKEN = re.compile(rf"(?<![A-Za-z\d\\^_.]){_NUM}(?![A-Za-z\d])")
# Arguments that are keys, paths or names, never figures.
_TEX_OPAQUE = re.compile(
    r"\\(?:citep?|citet|ref|eqref|label|input|texttt|url|bibliographystyle|bibliography|date)"
    r"\*?(?:\[[^\]]*\])?\{[^{}]*\}"
    # layout, not content: column widths, penalties, spacing
    r"|\d*\.?\d+\\(?:linewidth|textwidth|columnwidth)|\\[A-Za-z@]+=-?\d+"
    r"|\\(?:vspace|hspace|setlength|addtolength)\*?\{[^{}]*\}(?:\{[^{}]*\})?"
)
_ZONE_END = re.compile(r"\\section\{|\\appendix|\\end\{abstract\}|\\clearpage|\\end\{document\}")
_STRICT_ZONES: tuple[tuple[str, str], ...] = (
    ("abstract", "\\begin{abstract}"),
    ("introduction", "\\section{Introduction}"),
    ("conclusion", "\\section{Conclusion}"),
)


def _zones(text: str) -> list[tuple[str, int, int]]:
    zones: list[tuple[str, int, int]] = []
    for name, marker in _STRICT_ZONES:
        start = text.find(marker)
        if start == -1:
            continue
        end = _ZONE_END.search(text, start + len(marker))
        zones.append((name, start, end.start() if end else len(text)))
    return zones


def _inside(span: tuple[int, int], spans: list[tuple[int, int]]) -> bool:
    return any(lo <= span[0] and span[1] <= hi for lo, hi in spans)


def _known_values(root: Path, pins: tuple[tuple[str, str, str, str, str], ...], anchors: tuple[_Anchor, ...]) -> set[str]:
    """Every figure some pin or anchor on the census document resolves from an artifact,
    unsigned, as the census tokenises it."""
    derived = _derived_values(root) if any(
        src[0] == _DERIVED for a in anchors for tup in a.allowed for src in tup
    ) else {}
    values = {literal for doc, literal, _, _, _ in pins if doc == _CENSUS_DOC}
    for anchor in anchors:
        if anchor.doc == _CENSUS_DOC:
            values.update(_expected(src, root, derived) for tup in anchor.allowed for src in tup)
    return {v.lstrip("+-") for v in values}


def _check_census(
    errors: list[str],
    covered: dict[str, list[tuple[int, int]]],
    root: Path = _ROOT,
    pins: tuple[tuple[str, str, str, str, str], ...] | None = None,
    anchors: tuple[_Anchor, ...] | None = None,
) -> int:
    """Every number typed into the paper's prose is vouched for. Returns how many it walked."""
    pins = _PINS if pins is None else pins
    anchors = _ANCHORS if anchors is None else anchors
    text = _prose(_CENSUS_DOC, root)
    zones = _zones(text)
    for name, marker in _STRICT_ZONES:
        if name not in {zone[0] for zone in zones}:
            errors.append(
                f"{_CENSUS_DOC}: the {name} ({marker}) was not found, so its figures are not "
                f"being checked occurrence by occurrence -- update _STRICT_ZONES"
            )
    opaque = [m.span() for m in _TEX_OPAQUE.finditer(text)]
    vouched = covered.get(_CENSUS_DOC, [])
    context = [m.span() for pattern, _ in _CONTEXT_ALLOW for m in re.finditer(pattern, text)]
    known = _known_values(root, pins, anchors)
    walked = 0
    for match in _TOKEN.finditer(text):
        span = match.span()
        if _inside(span, opaque):
            continue
        walked += 1
        if _inside(span, vouched) or _inside(span, context):
            continue
        token = match.group(0)
        zone = next((name for name, lo, hi in zones if lo <= span[0] < hi), None)
        if zone is not None:
            errors.append(
                f"{_CENSUS_DOC}: {token!r} in the {zone} at \u2026{_snippet(text, *span)}\u2026 is "
                f"not pinned. Headline figures are pinned one occurrence at a time: add an "
                f"_Anchor around its wording, or a _CONTEXT_ALLOW phrase saying why it is not "
                f"a measured figure."
            )
        elif token not in known and token not in _PAPER_VALUE_ALLOWLIST:
            errors.append(
                f"{_CENSUS_DOC}: {token!r} at \u2026{_snippet(text, *span)}\u2026 is not a figure "
                f"any pin or anchor resolves from an artifact. Add an _Anchor, or list it in "
                f"_PAPER_VALUE_ALLOWLIST with the reason no artifact holds it."
            )
    return walked


# ── vacuous pins ────────────────────────────────────────────────────────────────────────────
# What made F2 possible, forbidden by construction: a `_PINS` literal on the paper that is a
# bare integer of at most three digits matches too many places in the file to mean anything.
# Such a figure belongs in `_ANCHORS`, with its wording.

_BARE_SMALL_INT = re.compile(r"^-?\d{1,3}$")


def _check_no_vacuous_pins(
    errors: list[str],
    pins: tuple[tuple[str, str, str, str, str], ...] | None = None,
    docs: tuple[str, ...] = (_P,),
) -> None:
    for doc, literal, source, pointer, _ in _PINS if pins is None else pins:
        if doc in docs and _BARE_SMALL_INT.match(literal):
            errors.append(
                f"{doc}: pin {literal!r} ({source}#{pointer}) is a bare small integer, which "
                f"occurs all over the file and so constrains nothing. Pin it with an _Anchor "
                f"around the words that say what it counts."
            )


# ── the paper's anchors ─────────────────────────────────────────────────────────────────────

_EDJ = "error_direction_both_judges.judges"
_GEM = f"{_EDJ}.gemini-2.5-flash"
_QWEN = f"{_EDJ}.qwen3-vl"
_VFA = "vendor_full_arm.comparisons.egocentric-10k_minus_epic-kitchens-100"
_VFA_EGO4D = "vendor_full_arm.comparisons.egocentric-10k_minus_ego4d"
_VFA_PREV = "vendor_full_arm.prevalence.egocentric-10k"
_RAW = "raw_corpus_clustering"
_EGO_PREV = "evaluation_cluster_sensitivity.arms.vendor_full_arm.egocentric_10k_prevalence.manipulation"
_M2 = f"{_PH_VEND_MANIP}.model2_direct_deff"


def _ph(pointer: str, transform: str = "raw_int") -> _Source:
    return (_POSTHOC, pointer, transform)


def _w4(pointer: str, transform: str = "raw_int") -> _Source:
    return (_W4, pointer, transform)


def _mg(pointer: str, transform: str = "signed2") -> _Source:
    return (_MARGIN, pointer, transform)


def _dv(name: str, transform: str = "raw_int") -> _Source:
    return (_DERIVED, name, transform)


def _count(judge: str, task: str, side: str, scope: str = "overall") -> tuple[_Source, _Source]:
    """(errors, frames at risk) for one judge, task and direction."""
    return (_ph(f"{judge}.{scope}.{task}.{side}"), _ph(f"{judge}.{scope}.{task}.at_risk_{side}"))


def _wilson(judge: str, task: str, side: str, *fields: str) -> tuple[_Source, ...]:
    return tuple(_ph(f"{judge}.overall.{task}.{side}_wilson.{field}_pct", "pp1") for field in fields)


def _fisher(judge: str, task: str) -> _Source:
    return _ph(f"{judge}.overall.{task}.fisher_p", "sci1_tex")


_PER_CLASS = tuple(
    _w4(f"{_A8_HOLDOUT}.per_class.{cls}.{field}")
    for cls in ("2", "1", "0")
    for field in ("n_correct", "n_reference")
)
_GEM_GE1_OVER = _count(_GEM, "hand_ge1", "over")
_GEM_GE1_UNDER = _count(_GEM, "hand_ge1", "under")
_GEM_MANIP_OVER = _count(_GEM, "manipulation", "over")
_GEM_MANIP_UNDER = _count(_GEM, "manipulation", "under")
_QWEN_GE1_OVER = _count(_QWEN, "hand_ge1", "over")
_QWEN_GE1_UNDER = _count(_QWEN, "hand_ge1", "under")
_QWEN_MANIP_OVER = _count(_QWEN, "manipulation", "over")
_QWEN_MANIP_UNDER = _count(_QWEN, "manipulation", "under")
_MANIP_MARGIN = (
    _mg(f"{_VFA}.manipulation.published_margin_pp"),
    _mg(f"{_VFA}.manipulation.corrected_margin_pp"),
    _mg(f"{_VFA}.manipulation.ci_pp.lo"),
    _mg(f"{_VFA}.manipulation.ci_pp.hi"),
)
_HAND_MARGIN = (
    _mg(f"{_VFA}.hand_count.published_margin_pp"),
    _mg(f"{_VFA}.hand_count.corrected_margin_pp"),
    _mg(f"{_VFA}.hand_count.ci_pp.lo"),
    _mg(f"{_VFA}.hand_count.ci_pp.hi"),
)
_M1_MATCHED_CI = (_ph(f"{_M1}.1.margin_ci_pp.lo", "signed2"), _ph(f"{_M1}.1.margin_ci_pp.hi", "signed2"))
_M2_CI = (_ph(f"{_M2}.ci_pp.lo", "signed2"), _ph(f"{_M2}.ci_pp.hi", "signed2"))
_IID_GOLD = _ph(f"{_PH_VEND_MANIP}.iid_gold_per_arm.gold_per_arm")
_CLUSTER_GOLD = (_ph(f"{_M1}.0.{_M1_SIZING}.gold_per_arm"), _ph(f"{_M2}.{_M1_SIZING}.gold_per_arm"))
_HELD_GOLD = (_w4(f"{_VENDOR}.H5.egocentric.n"), _w4(f"{_VENDOR}.H5.epic_kitchens.n"))
_WORKER_DEFF = (_dv("worker_deff_lo", "ratio2"), _dv("worker_deff_hi", "ratio2"))
_FACTORY_DEFF = (_dv("factory_deff_lo", "ratio2"), _dv("factory_deff_hi", "ratio2"))
_WORKER_EXCESS = (_dv("worker_excess_lo", "round_int"), _dv("worker_excess_hi", "round_int"))
_FACTORY_EXCESS = (_dv("factory_excess_lo", "round_int"), _dv("factory_excess_hi", "round_int"))
_UNDERSTATES = (_dv("iid_understates_lo", "round_int"), _dv("iid_understates_hi", "round_int"))
_PUBLISHED = {
    rate: (_E2, f"H1.{rate}.published", "pct2")
    for rate in ("hand_ge1_rate", "hand_eq2_rate", "active_manipulation_rate")
}
_N_UNLABELLED = _mg(f"{_VFA}.manipulation.left.n_unlabelled", "int_tex")
_N_POOL = _w4("ppi.G200-ego.manipulation.naive.n")
_K_EPIC = _ph("evaluation_cluster_sensitivity.epic_participants_K")
_N_FACTORIES = _ph(f"{_RAW}.S10k-U.factory_clusters.n_clusters")
_RETEST_HOURS = _w4("retest_separation.median_days", "days_to_hours1")
_RETEST_PAIRS = _w4("retest_separation.n_pairs")
_RETEST_MET = _w4("retest_separation.n_pairs_meeting_requirement")


def _a(name: str, pattern: str, *allowed: tuple[_Source, ...], optional: tuple[int, ...] = (), min_matches: int = 1) -> _Anchor:
    return _Anchor(_P, name, pattern, tuple(allowed), frozenset(optional), min_matches)


_INT = r"(\d+)"
_N = rf"({_NUM})"
_S = rf"({_SNUM})"
_P_SCI = rf"({_SCI})"
_CI = rf"\$\[{_S}, {_S}\]\$"

_ANCHORS: tuple[_Anchor, ...] = (
    # ── error direction: the paper's lead finding ──
    # Every "x of y" in the paper is one of these counts. The family is closed: a count that is
    # none of them fails wherever it is typed.
    _a(
        "x of y counts",
        rf"(?<![\d.,}}]){_INT} of {_INT}(?![\d.]|\{{,\}}|,\d)",
        _GEM_GE1_OVER,
        _GEM_GE1_UNDER,
        _GEM_MANIP_OVER,
        _GEM_MANIP_UNDER,
        _QWEN_GE1_OVER,
        _QWEN_GE1_UNDER,
        _QWEN_MANIP_OVER,
        _QWEN_MANIP_UNDER,
        _count(_GEM, "manipulation", "over", "per_corpus.egocentric-10k"),
        _count(_GEM, "manipulation", "under", "per_corpus.egocentric-10k"),
        (_ph(f"{_GEM}.disagreement_tags.hand_ge1.over_tags.other-person"), _ph(f"{_GEM}.disagreement_tags.hand_ge1.over_n")),
        (_ph(f"{_GEM}.disagreement_tags.manipulation.over_tags.other-person"), _ph(f"{_GEM}.disagreement_tags.manipulation.over_n")),
        (_ph(f"{_QWEN}.disagreement_tags.manipulation.over_tags.blur"), _ph(f"{_QWEN}.disagreement_tags.manipulation.over_n")),
        (_RETEST_MET, _RETEST_PAIRS),
        _PER_CLASS[0:2],
        _PER_CLASS[2:4],
        _PER_CLASS[4:6],
    ),
    # The vendor's headline pair, in the three wordings the paper uses for it. "x of y" above
    # cannot tell the vendor's 9 of 24 from the open judge's 6 of 24; these can.
    _a(
        "vendor >=1-hand over- and under-calls",
        rf"(?<!vendor's labels )over-call (?:\$\\geq\$1 hand on )?{_INT} of {_INT} at-risk frames"
        rf"(?: \([^()]*\))? (?:and under-call|while under-calling) {_INT} of {_INT}",
        _GEM_GE1_OVER + _GEM_GE1_UNDER,
        min_matches=4,
    ),
    _a(
        "vendor manipulation over- and under-calls",
        rf"(?:over-call active manipulation on|on active manipulation,) {_INT} of {_INT}"
        rf"(?: \([^()]*\))? against {_INT} of {_INT}",
        _GEM_MANIP_OVER + _GEM_MANIP_UNDER,
        min_matches=3,
    ),
    _a(
        "vendor manipulation over- and under-calls, body",
        rf"the vendor's labels over-call {_INT} of {_INT} at-risk frames \([^()]*\) and under-call {_INT} of {_INT}",
        _GEM_MANIP_OVER + _GEM_MANIP_UNDER,
    ),
    _a(
        "open judge, the four fractions",
        rf"\({_INT}/{_INT} vs\.\\ {_INT}/{_INT}; {_INT}/{_INT} vs\.\\ {_INT}/{_INT}\)",
        _QWEN_GE1_OVER + _QWEN_GE1_UNDER + _QWEN_MANIP_OVER + _QWEN_MANIP_UNDER,
        min_matches=2,
    ),
    _a(
        "open judge, body",
        rf"at {_INT} of {_INT} \([^()]*\) vs\.\\ {_INT} of {_INT} \([^()]*\), and {_INT} of {_INT} \([^()]*\) vs\.\\ {_INT} of {_INT}",
        _QWEN_GE1_OVER + _QWEN_GE1_UNDER + _QWEN_MANIP_OVER + _QWEN_MANIP_UNDER,
    ),
    # A count with the rate printed beside it: the rate is tied to its own numerator.
    _a(
        "count with its rate",
        rf"{_INT} of {_INT}(?: at-risk frames)? \({_N}\\%",
        _GEM_GE1_OVER + _wilson(_GEM, "hand_ge1", "over", "rate"),
        _GEM_GE1_UNDER + _wilson(_GEM, "hand_ge1", "under", "rate"),
        _GEM_MANIP_OVER + _wilson(_GEM, "manipulation", "over", "rate"),
        _GEM_MANIP_UNDER + _wilson(_GEM, "manipulation", "under", "rate"),
        _QWEN_GE1_OVER + _wilson(_QWEN, "hand_ge1", "over", "rate"),
        _QWEN_MANIP_OVER + _wilson(_QWEN, "manipulation", "over", "rate"),
        _QWEN_MANIP_UNDER + _wilson(_QWEN, "manipulation", "under", "rate"),
    ),
    _a(
        "rate with its Wilson interval",
        rf"\({_N}\\%, (?:95\\% Wilson (?:CI )?)?{_CI}",
        _wilson(_GEM, "hand_ge1", "over", "rate", "lo", "hi"),
        _wilson(_GEM, "hand_ge1", "under", "rate", "lo", "hi"),
        _wilson(_GEM, "manipulation", "over", "rate", "lo", "hi"),
        _wilson(_GEM, "manipulation", "under", "rate", "lo", "hi"),
        _wilson(_QWEN, "hand_ge1", "over", "rate", "lo", "hi"),
        _wilson(_QWEN, "manipulation", "under", "rate", "lo", "hi"),
    ),
    _a(
        "abstract: under-call interval and p-value",
        rf"under-call {_INT} of {_INT} \({_CI}, \$p = {_P_SCI}\$\)",
        _GEM_GE1_UNDER + _wilson(_GEM, "hand_ge1", "under", "lo", "hi") + (_fisher(_GEM, "hand_ge1"),),
    ),
    # Every p-value is one of the four Fisher tests, and each is tied to the count it tests.
    _a(
        "Fisher p-values",
        rf"p = {_P_SCI}",
        (_fisher(_GEM, "hand_ge1"),),
        (_fisher(_GEM, "manipulation"),),
        (_fisher(_QWEN, "hand_ge1"),),
        (_fisher(_QWEN, "manipulation"),),
    ),
    _a(
        "p-value beside its under-call count",
        rf"{_INT} of {_INT} \((?:[^()]*?[;,] )?(?:Fisher's exact )?\$p = {_P_SCI}\$\)",
        _GEM_GE1_UNDER + (_fisher(_GEM, "hand_ge1"),),
        _GEM_MANIP_UNDER + (_fisher(_GEM, "manipulation"),),
        _QWEN_GE1_UNDER + (_fisher(_QWEN, "hand_ge1"),),
        _QWEN_MANIP_UNDER + (_fisher(_QWEN, "manipulation"),),
    ),
    _a(
        "one-against-two confusions",
        rf"A further {_INT} \\texttt\{{Qwen3-VL\}} disagreements \(and {_INT} vendor over-calls vs\.\\ {_INT} under-calls\)",
        (
            _ph(f"{_QWEN}.overall.hand_count_ternary.one_to_two"),
            _ph(f"{_GEM}.overall.hand_count_ternary.one_to_two"),
            _ph(f"{_GEM}.overall.hand_count_ternary.two_to_one"),
        ),
    ),
    _a(
        "open judge one-against-two, secondary checks",
        rf"\({_INT} one-against-two errors vs\.\\ {_INT} in reverse\)",
        (_ph(f"{_QWEN}.overall.hand_count_ternary.one_to_two"), _ph(f"{_QWEN}.overall.hand_count_ternary.two_to_one")),
    ),
    _a(
        "EPIC manipulation cell reverses",
        rf"\({_INT} over-call vs\.\\ {_INT} under-calls\)",
        (
            _ph(f"{_GEM}.per_corpus.epic-kitchens-100.manipulation.over"),
            _ph(f"{_GEM}.per_corpus.epic-kitchens-100.manipulation.under"),
        ),
        min_matches=2,
    ),
    _a(
        "EPIC manipulation cell, appendix caption",
        rf"records {_INT} over-call \(TF\) against {_INT} under-calls \(FT\)",
        (
            _ph(f"{_GEM}.per_corpus.epic-kitchens-100.manipulation.over"),
            _ph(f"{_GEM}.per_corpus.epic-kitchens-100.manipulation.under"),
        ),
    ),
    _a(
        "sensitivity ranges across label subsets",
        rf"\({_N}--{_N}\\% for the vendor; {_N}--{_N}\\% for \\texttt\{{Qwen3-VL\}}",
        (
            _ph(f"{_GEM}.sensitivity.first_batch_93.hand_ge1.over_wilson.rate_pct", "pp1"),
            _ph(f"{_GEM}.sensitivity.all_153.hand_ge1.over_wilson.rate_pct", "pp1"),
            _ph(f"{_QWEN}.sensitivity.first_batch_93.hand_ge1.over_wilson.rate_pct", "pp1"),
            _ph(f"{_QWEN}.sensitivity.all_153.hand_ge1.over_wilson.rate_pct", "pp1"),
        ),
    ),
    # ── the published figures ──
    _a(
        "published rates, abstract",
        rf"\$\\geq\$1 hand in {_N}\\% of frames and active manipulation in {_N}\\%",
        (_PUBLISHED["hand_ge1_rate"], _PUBLISHED["active_manipulation_rate"]),
    ),
    _a(
        "published rates, introduction",
        rf"reports that {_N}\\% of frames contain at least one hand, {_N}\\% contain two hands, and {_N}\\% show active manipulation",
        (_PUBLISHED["hand_ge1_rate"], _PUBLISHED["hand_eq2_rate"], _PUBLISHED["active_manipulation_rate"]),
    ),
    _a(
        "published margins, introduction",
        rf"margins of {_N} percentage points on \$\\geq\$1 hand and {_N} percentage points on active manipulation",
        (
            (_MARGIN, f"{_VFA}.hand_count.published_margin_pp", "pp2"),
            (_MARGIN, f"{_VFA}.manipulation.published_margin_pp", "pp2"),
        ),
    ),
    # Every two-decimal percentage is a published rate, a corrected prevalence or an H5 error.
    _a(
        "two-decimal percentages",
        r"(?<![\d.\-])(\d+\.\d\d)\\%",
        (_PUBLISHED["hand_ge1_rate"],),
        (_PUBLISHED["hand_eq2_rate"],),
        (_PUBLISHED["active_manipulation_rate"],),
        ((_MARGIN, f"{_VFA_PREV}.manipulation.value", "pct2"),),
        ((_MARGIN, f"{_VFA_PREV}.hand_count.value", "pct2"),),
        (_w4("H5.egocentric.error_rate", "pct2"),),
        (_w4("H5.epic_kitchens.error_rate", "pct2"),),
    ),
    # ── the margin and its sizing ──
    _a(
        "margin moves from published to corrected, with its iid interval",
        rf"from \${_S}\$(?:\\,pp)? to \${_S}\$(?:\\,pp| percentage points)? "
        rf"(?:\((?:iid 95\\% CI )?|with a 95\\% iid interval of ){_CI}",
        _MANIP_MARGIN,
        _HAND_MARGIN,
        min_matches=5,
    ),
    _a(
        "cluster-sensitivity intervals, abstract",
        rf"post-hoc cluster sensitivity {_CI} to {_CI}",
        _M1_MATCHED_CI + _M2_CI,
    ),
    _a(
        "Model 1 interval at matched rho",
        rf"margin CI widens to {_CI} at matched",
        _M1_MATCHED_CI,
    ),
    _a(
        "Model 2 interval and sizing",
        rf"manipulation margin CI to {_CI} and raises the required gold count from {_INT} to {_INT} frames per arm",
        _M2_CI + (_IID_GOLD, _CLUSTER_GOLD[1]),
    ),
    _a(
        "open-judge margin",
        rf"\(open judge: \${_S}\$\\,pp, {_CI}\)",
        (
            _mg(f"{_EPIC_MANIP}.corrected_margin_pp"),
            _mg(f"{_EPIC_MANIP}.ci_pp.lo"),
            _mg(f"{_EPIC_MANIP}.ci_pp.hi"),
        ),
    ),
    _a(
        "published margin restated",
        rf"(?:the published|excluding the published|to exclude|published) \${_S}\$\\,pp",
        (_MANIP_MARGIN[0],),
        min_matches=3,
    ),
    _a(
        "cluster-sensitivity caption",
        rf"\(point \${_S}\$\\,pp vs\.\\ published \${_S}\$\\,pp\)",
        (_MANIP_MARGIN[1], _MANIP_MARGIN[0]),
    ),
    _a(
        "Ego4D margins",
        rf"\({_S} and {_S}\\,pp published; {_S} and {_S}\\,pp corrected\)",
        (
            _mg(f"{_VFA_EGO4D}.hand_count.published_margin_pp"),
            _mg(f"{_VFA_EGO4D}.manipulation.published_margin_pp"),
            _mg(f"{_VFA_EGO4D}.hand_count.corrected_margin_pp"),
            _mg(f"{_VFA_EGO4D}.manipulation.corrected_margin_pp"),
        ),
    ),
    _a(
        "iid gold per arm",
        rf"(?:roughly|about) {_INT} gold frames per arm under iid",
        (_IID_GOLD,),
        min_matches=3,
    ),
    _a(
        "gold per arm under clustering",
        rf"and {_INT} to {_INT} (?:per arm )?under (?:clustering|post-hoc cluster sensitivity)",
        _CLUSTER_GOLD,
        min_matches=2,
    ),
    # F1 of the v2.1 review: this figure is a TOTAL over both arms, and the abstract printed it
    # as "(55 more than exist)" straight after "per arm". The anchor is on the wording that
    # says total; the bare wording matches nothing, so in the abstract and the introduction the
    # census below reports its figure as unpinned.
    _a(
        "additional iid gold, total over both arms",
        rf"\((?:about |roughly )?{_INT} more in total(?: across (?:the two|both) arms)? than (?:exist|are held)\)",
        (_dv("extra_gold_total_iid"),),
        min_matches=2,
    ),
    _a(
        "additional iid gold, per arm",
        rf"{_INT} (?:and|to|or|--) {_INT} more per arm",
        (_dv("extra_gold_per_arm_iid_lo"), _dv("extra_gold_per_arm_iid_hi")),
        min_matches=0,
    ),
    _a(
        "additional iid gold against the gold held",
        rf"roughly {_INT} more labelled frames in total across the two arms than the {_INT} and {_INT} currently collected "
        rf"\(compared with {_INT} per arm when using only the {_INT}-frame open-judge pool\)",
        (
            _dv("extra_gold_total_iid"),
            *_HELD_GOLD,
            _mg(f"{_EPIC_MANIP}.gold_per_arm_to_exclude_published.gold_per_arm", "raw_int"),
            _N_POOL,
        ),
    ),
    _a(
        "unlabelled-pool floor under iid",
        rf"rises from {_N}\\,pp \(iid\)",
        (_ph(f"{_PH_VEND_MANIP}.iid_gold_per_arm.floor_half_width_pp", "pp2"),),
    ),
    # ── corrected prevalence ──
    _a(
        "corrected Egocentric-10K prevalences",
        rf"from a published {_N}\\% to {_N}\\% \(95\\% iid CI \$\[{_N}, {_N}\]\$\) and "
        rf"\$\\geq\$1 hand from {_N}\\% to {_N}\\% \(\$\[{_N}, {_N}\]\$\)",
        (
            _PUBLISHED["active_manipulation_rate"],
            (_MARGIN, f"{_VFA_PREV}.manipulation.value", "pct2"),
            (_MARGIN, f"{_VFA_PREV}.manipulation.ci.lo", "pct2"),
            (_MARGIN, f"{_VFA_PREV}.manipulation.ci.hi", "pct2"),
            _PUBLISHED["hand_ge1_rate"],
            (_MARGIN, f"{_VFA_PREV}.hand_count.value", "pct2"),
            (_MARGIN, f"{_VFA_PREV}.hand_count.ci.lo", "pct2"),
            (_MARGIN, f"{_VFA_PREV}.hand_count.ci.hi", "pct2"),
        ),
    ),
    _a(
        "vendor-arm interval width, forest caption",
        rf"spans roughly {_N} percentage points",
        (_dv("vendor_ego_manip_ci_width_pp", "pp1"),),
    ),
    _a(
        "vendor unlabelled arm size, in words",
        rf"{_N}(?:-frame (?:stored|unlabelled|PPI\+\+)? ?arms?| non-gold frames)",
        (_N_UNLABELLED,),
        min_matches=6,
    ),
    _a(
        "vendor unlabelled arm size, as N",
        rf"N ?= ?{_N}\$?\)?(?: unlabelled| frames yield| active-manipulation| and the open-judge| collapses|\) PPI| estimates)",
        (_N_UNLABELLED,),
        min_matches=6,
    ),
    _a(
        "open-judge unlabelled pool size",
        rf"N ?\\approx ?{_INT}",
        (_w4("ppi.G200-epic.manipulation.ppi.n_unlabelled"),),
        min_matches=4,
    ),
    _a(
        "gold pool size",
        rf"{_INT}-frame (?:unlabelled|open-judge|gold) pools?",
        (_N_POOL,),
        min_matches=3,
    ),
    # ── clustering ──
    _a(
        "worker design-effect range",
        rf"(?:design effects of |exceed 1 \(){_N} to {_N}",
        _WORKER_DEFF,
        _FACTORY_DEFF,
        min_matches=4,
    ),
    _a(
        "factory design-effect range",
        rf"factory clustering reaches {_N} to {_N}",
        _FACTORY_DEFF,
        min_matches=2,
    ),
    _a(
        "interval widening ranges",
        rf"{_INT} to {_INT}\\%",
        _WORKER_EXCESS,
        _FACTORY_EXCESS,
        _UNDERSTATES,
    ),
    _a(
        "worker widening",
        rf"(?:worker clustering widens intervals by|\(widening intervals by|, widening intervals by|worker-aware intervals are) {_INT} to {_INT}\\%"
        rf"(?: over iid \(post-hoc| wider|, exact| \(factory)",
        _WORKER_EXCESS,
        min_matches=4,
    ),
    _a(
        "factory widening",
        rf"(?:factory clustering by|\(widening intervals by|cells, widening intervals by) {_INT} to {_INT}\\%(?:\)| over iid \(e\.g\.)",
        _FACTORY_EXCESS,
        min_matches=3,
    ),
    _a(
        "iid understatement",
        rf"iid intervals understate width by {_INT} to {_INT}\\%",
        _UNDERSTATES,
    ),
    _a(
        "worker ANOVA ICC range",
        rf"\\hat\{{\\rho\}}_w = {_N}\$ to \${_N}\$",
        (_dv("worker_icc_lo", "ratio3"), _dv("worker_icc_hi", "ratio3")),
        min_matches=2,
    ),
    _a(
        "Kish factor on both draws",
        rf"N = {_N}\$ on \\texttt\{{S10k-U\}} and \${_N}\$ on \\texttt\{{S10k-S\}}",
        (
            _ph(f"{_RAW}.S10k-U.tasks.hand_ge1.worker_anova.m_tilde", "ratio2"),
            _ph(f"{_RAW}.S10k-S.tasks.hand_ge1.worker_anova.m_tilde", "ratio2"),
        ),
    ),
    _a(
        "factory example cell",
        rf"iid \$\[{_N}, {_N}\]\$ widens to \$\[{_N}, {_N}\]\$ at \$\\text\{{deff\}}_f = {_N}\$, and 2 hands reaches \$\\text\{{deff\}}_f = {_N}\$",
        (
            _ph(f"{_RAW}.S10k-U.tasks.active_manipulation.iid_ci.lo", "pct2"),
            _ph(f"{_RAW}.S10k-U.tasks.active_manipulation.iid_ci.hi", "pct2"),
            _ph(f"{_RAW}.S10k-U.tasks.active_manipulation.factory_ci.lo", "pct2"),
            _ph(f"{_RAW}.S10k-U.tasks.active_manipulation.factory_ci.hi", "pct2"),
            _ph(f"{_RAW}.S10k-U.tasks.active_manipulation.factory_deff", "ratio2"),
            _ph(f"{_RAW}.S10k-U.tasks.hand_eq2.factory_deff", "ratio2"),
        ),
    ),
    _a(
        "raw-corpus draws",
        rf"{_N} valid frames across {_N} workers and {_INT} factories",
        (
            _ph(f"{_RAW}.S10k-U.n_ok", "int_tex"),
            _ph(f"{_RAW}.S10k-U.worker_clusters.n_clusters", "int_tex"),
            _ph(f"{_RAW}.S10k-U.factory_clusters.n_clusters"),
        ),
        (
            _ph(f"{_RAW}.S10k-S.n_ok", "int_tex"),
            _ph(f"{_RAW}.S10k-S.worker_clusters.n_clusters", "int_tex"),
            _ph(f"{_RAW}.S10k-S.factory_clusters.n_clusters"),
        ),
    ),
    _a(
        "raw-corpus draws, design-effect caption",
        rf"\\texttt\{{S10k-U\}} \({_N} workers, {_INT} factories\) and \\texttt\{{S10k-S\}} \({_N} workers, {_INT} factories\)",
        (
            _ph(f"{_RAW}.S10k-U.worker_clusters.n_clusters", "int_tex"),
            _ph(f"{_RAW}.S10k-U.factory_clusters.n_clusters"),
            _ph(f"{_RAW}.S10k-S.worker_clusters.n_clusters", "int_tex"),
            _ph(f"{_RAW}.S10k-S.factory_clusters.n_clusters"),
        ),
    ),
    _a(
        "raw-corpus draws, cluster-detail caption",
        rf"\\texttt\{{S10k-U\}} \(\$n = {_N}\$\) and \\texttt\{{S10k-S\}} \(\$n = {_N}\$\)",
        (_ph(f"{_RAW}.S10k-U.n_ok", "int_tex"), _ph(f"{_RAW}.S10k-S.n_ok", "int_tex")),
    ),
    _a(
        "factories",
        rf"{_INT} factories",
        (_N_FACTORIES,),
        min_matches=6,
    ),
    _a(
        "factory clusters, design-effect caption",
        rf"\(\$\\text\{{deff\}}_f\$, {_INT} clusters\)",
        (_N_FACTORIES,),
    ),
    _a(
        "largest worker cluster",
        rf"cluster sizes range from {_INT} to {_INT} frames",
        (_ph(f"{_RAW}.S10k-S.worker_clusters.min_cluster_size"), _ph(f"{_RAW}.S10k-S.worker_clusters.max_cluster_size")),
    ),
    _a(
        "EPIC participants",
        rf"{_INT}[- ]participants?(?! ICC)",
        (_K_EPIC,),
        min_matches=2,
    ),
    _a(
        "Model 1 inputs",
        rf"\\sum p_w\^2 = ({_SCI})\$\) barely clusters \(\$\\text\{{deff\}}_\{{\\text\{{gold\}}\}} = {_N}\$\), "
        rf"whereas the \$N={_N}\$ unlabelled arm scales by \$\\text\{{deff\}}_\{{\\text\{{unl\}}\}} = {_N}\$",
        (
            _ph("evaluation_cluster_sensitivity.ego_s10ku_sum_p_sq", "sci2_tex"),
            _ph(f"{_EGO_PREV}.model1_ego_deff_gold", "ratio3"),
            _N_UNLABELLED,
            _ph(f"{_EGO_PREV}.model1_ego_deff_unl", "ratio2"),
        ),
    ),
    _a(
        "Model 2 multiplier",
        rf"by \$\\sqrt\{{{_N}\}} = {_N}\$",
        (_ph(f"{_M2}.deff_multiplier", "ratio3"), _dv("sqrt_model2_deff", "ratio3")),
    ),
    _a(
        "Kish factor on the EPIC unlabelled arm under equal participant weights",
        rf"\\tilde\{{m\}} = {_N}\$ frames per participant",
        (_dv("epic_m_tilde_equal_weights", "pp1"),),
    ),
    _a(
        "gold frames in the Model 1 draw",
        rf"n_\{{\\text\{{gold\}}\}}={_INT}\$ frames",
        (_HELD_GOLD[0],),
    ),
    # ── secondary checks ──
    _a(
        "two-hands replication gap",
        rf"{_N}\\,pp \(10K\) and {_N}\\,pp \(100K\)",
        ((_E2, "H1.hand_eq2_rate.diff_pp", "pp2"), (_E100K, "published_comparison.hand_eq2_rate.diff_pp", "pp2")),
    ),
    _a(
        "replication within a point",
        rf"within {_INT} percentage point",
        (_dv("replication_within_pp"),),
        min_matches=2,
    ),
    _a(
        "two hands missed by over six points",
        rf"missing 2 hands by over {_INT} points",
        (_dv("two_hands_over_pp"),),
    ),
    _a(
        "open-judge cost",
        rf"roughly \\\${_INT} per {_N} frames",
        (_dv("open_judge_cost_usd", "round_int"), (_E2, "n_frames_requested", "int_tex")),
        min_matches=2,
    ),
    _a(
        "prompt wording difference",
        rf"differ by only {_N}\\,pp on Egocentric-10K active manipulation \({_N}\\,pp on 100K\)",
        ((_E2, "H1b.diff_pp", "pp2"), (_E100K, "prompt_variant_comparison.diff_pp", "pp2")),
    ),
    _a(
        "prompt sweep",
        rf"over {_N} frames \(H3; .*?\), manipulation rates spread {_N}\\,pp and hand-count rates {_N}\\,pp",
        (
            (_E5, "n_frames_drawn", "int_tex"),
            (_E5, "H3.manipulation_spread_pp", "pp2"),
            (_E5, "H3.hand_count_spread_pp", "pp2"),
        ),
    ),
    _a(
        "glove wording",
        rf"moves the \$\\geq\$1-hand figure by {_N}\\,pp",
        ((_E5, "H3.p3_glove_diff_pp", "pp2"),),
    ),
    _a(
        "open-judge agreement with the rater",
        rf"AC1 \$= {_N}\$ \(95\\% iid CI \$\[{_N}, {_N}\]\$, \$\\kappa = {_N}\$\) on ternary hand count and "
        rf"\${_N}\$ \(\$\[{_N}, {_N}\]\$, \$\\kappa = {_N}\$\) on active manipulation",
        (
            _w4("H4.hand_count.ac1", "ratio3"),
            _w4("H4.hand_count.ac1_ci.lo", "ratio3"),
            _w4("H4.hand_count.ac1_ci.hi", "ratio3"),
            _w4("H4.hand_count.kappa", "ratio3"),
            _w4("H4.manipulation.ac1", "ratio3"),
            _w4("H4.manipulation.ac1_ci.lo", "ratio3"),
            _w4("H4.manipulation.ac1_ci.hi", "ratio3"),
            _w4("H4.manipulation.kappa", "ratio3"),
        ),
    ),
    _a(
        "open-judge H5",
        rf"error is {_N}\\% on Egocentric-10K \(\$n={_INT}\$\) vs\.\\ {_N}\\% on EPIC-KITCHENS-100 \(\$n={_INT}\$\), a \${_S}\$\\,pp gap",
        (
            _w4("H5.egocentric.error_rate", "pct2"),
            _w4("H5.egocentric.n"),
            _w4("H5.epic_kitchens.error_rate", "pct2"),
            _w4("H5.epic_kitchens.n"),
            _w4("H5.diff_pp", "signed2"),
        ),
    ),
    _a(
        "probe training pool",
        rf"sampled from the {_N}-label pool",
        (_w4("h6_a8_baseline.teacher_fidelity_holdout.n_stored_label_pool", "int_tex"),),
    ),
    # D099's per-class record. Until D102 these were six bare `_PINS` ("73", "90", ...).
    _a(
        "probe per-class record",
        rf"right on {_INT} of {_INT} two-hand frames but only {_INT} of {_INT} one-hand and {_INT} of {_INT} no-hand frames",
        _PER_CLASS,
    ),
    # ── the rater ──
    _a(
        "intra-rater AC1",
        rf"hand count AC1 \$= {_N}\$, manipulation AC1 \$= {_N}\$",
        (_w4("intra_rater.hand_count.ac1", "ratio3"), _w4("intra_rater.manipulation.ac1", "ratio3")),
    ),
    _a(
        "retest separation",
        rf"median (?:separation )?(?:was|of) {_N} hours",
        (_RETEST_HOURS,),
        min_matches=3,
    ),
    _a(
        "retest pairs",
        rf"{_INT}-pair blind",
        (_RETEST_PAIRS,),
        min_matches=2,
    ),
    _a(
        "gold per corpus",
        rf"\(\$n ?= ?{_INT}\$\)",
        (_HELD_GOLD[0],),
        (_HELD_GOLD[1],),
        (_ph(f"{_QWEN}.sensitivity.excluding_le_2s.n"),),
        min_matches=2,
    ),
)


# Phrases in which a number is a name, a design constant or a registered threshold rather than
# a measured figure. Each is matched with its words, so the same digits elsewhere are not let
# through. (pattern, why it is not pinned to an artifact)
_CONTEXT_ALLOW: tuple[tuple[str, str], ...] = (
    (r"\$\\geq\$ ?1[ -]hand", "name of the audited indicator"),
    (r"\$<2\$ on ternary|\$\\geq 2\$|\$\\leq 2\$\\,s|\$\\leq 1\$ frame per clip|\$\\geq 7\$ days", "definition or registered rule"),
    (r"2 hands", "name of the two-hands statistic"),
    (r"EPIC-KITCHENS-100", "corpus name"),
    (r"95\\% (?:Wilson|iid|CI|Newcombe|confidence|intervals?|half-width)", "the confidence level, not a result"),
    (r"10\{,\}000(?:-frame| frames| hours)|N = 10\{,\}000|B = 10\{,\}000", "design constant: sample size, bootstrap replicates, or the vendor card's corpus size"),
    (r"2\{,\}153 workers", "the vendor's dataset card, quoted; no committed artifact holds it"),
    (r"22-rule|22 numbered rules|rule 12|Rule 12", "docs/RUBRIC.md, frozen"),
    (r"seed 777|temperature 0", "registered run setting"),
    (r"Model~?[12]|\(\d\)|rung-1", "label"),
    (r"H1b's 1\\,pp threshold|\\pm 2\\,pp|5\\,pp bar|threshold of 2|0\.90 diagnostic target|0\.80 human-agreement floor"
     r"|0\.70 AC1 decidability gate|600 to 93 frames|21-test|100-frame retest|design effect of 4|above 90\\% prevalence",
     "registered threshold or design, docs/PRE-REGISTRATION.md (frozen)"),
    (r"HTTP 404|16\\,TB|150\\,MB|5 September 2026|\$\[0,1\]\$|\$n=1\$|= 1\$\)|exceed 1 |1 \+ \(n-1\)", "not a measurement"),
)

# Outside the headline sections: values no pin or anchor resolves, with the reason. A value
# listed here is frozen rather than sourced: changing it in the prose to any figure not listed
# fails, but nothing recomputes it. Each entry is a debt, named.
_PAPER_VALUE_ALLOWLIST: dict[str, str] = {
    "5": "five wordings / five rubric rules; counts of design items",
    "7": "seven labels corrected under rule 12 (docs/DECISIONS.md D078); no result file holds the count",
    "16": "tar shards read: about 16 TB",
    "30": "gold per corpus in the first batch and Ego4D arm, and the 30 frames pending review (ETHICS.md)",
    "33": "first-batch Egocentric-10K gold (33/30/30)",
    "24": "frames in the Space thumbnail atlas; frames labelled in <= 2 s",
    "3": "median seconds per frame, second batch; data/labels timing, no result file holds it",
    "10": "median seconds per frame, first batch; data/labels timing, no result file holds it",
    "4": "four differences between the two shipped prompts; retest overlap of 4 frames",
    "45": "PPI++ unlabelled variance share, upper end; printed by the generated ppi_variance table",
    "20": "PPI++ unlabelled variance share, lower end; printed by the generated ppi_variance table",
    "99": "share of frames in the top calibration bin; no result field holds the rounded share",
    "0.9": "calibration bin edge",
    "1.0": "calibration bin edge",
    "150": "megabytes read while indexing",
    "153": "n_primary, spelled out once in the deviations table (elsewhere \\vernierNPrimary)",
    "2.0": "licence name (Apache-2.0)",
    "4.0": "licence name (CC BY 4.0)",
    "5.0": "mean worker cluster size, approximate; both draws round to it",
    "0.42": "2,144 indexed workers against the card's 2,153; the card figure is in no artifact",
    "0.91": "coefficient of variation of worker cluster size, S10k-U",
    "0.97": "coefficient of variation of worker cluster size, S10k-S",
    "58.2": "2,153 card workers over 37 EPIC participants; the card figure is in no artifact",
    "2{,}144": "distinct workers found when indexing the raw corpus; no result file holds it",
    "19{,}495": "raw tar shards indexed; no result file holds it",
    "192{,}903": "raw clips indexed; no result file holds it",
    "30{,}000": "evaluation frames across the three corpora (3 x 10,000)",
    "60": "frames added in the second batch (D085)",
    "93": "first-batch gold labels",
    "1": "small count in running prose",
    "2": "small count in running prose",
    "0": "small count in running prose",
    "100": "release name (100K) or percentage base",
}

# ── artifacts that must agree with each other ───────────────────────────────────────────────
# The Space's `stats.json` restates the open judge's error-direction counts. They were bare
# paper pins until the paper's counts moved to anchors on `cluster_posthoc.json`; this keeps
# the Space's copy held to the same figures.

_AGREEMENTS: tuple[tuple[str, str, str, str], ...] = (
    (_STATS, f"{_ERRDIR}.hand_ge1.over", _POSTHOC, f"{_QWEN}.overall.hand_ge1.over"),
    (_STATS, f"{_ERRDIR}.hand_ge1.at_risk_over", _POSTHOC, f"{_QWEN}.overall.hand_ge1.at_risk_over"),
    (_STATS, f"{_ERRDIR}.hand_one_to_two", _POSTHOC, f"{_QWEN}.overall.hand_count_ternary.one_to_two"),
    (_STATS, f"{_ERRDIR}.hand_count.at_risk_under", _POSTHOC, f"{_QWEN}.overall.hand_count_ternary.at_risk_under"),
    (_STATS, f"{_ERRDIR}.manipulation.over", _POSTHOC, f"{_QWEN}.overall.manipulation.over"),
)


def _check_agreements(errors: list[str], root: Path = _ROOT) -> None:
    for left, left_pointer, right, right_pointer in _AGREEMENTS:
        a, b = _resolve(left, left_pointer, root), _resolve(right, right_pointer, root)
        if a != b:
            errors.append(
                f"{left}#{left_pointer} reads {a!r} but {right}#{right_pointer} reads {b!r} "
                f"-- two artifacts state one figure and disagree; regenerate the stale one"
            )


def check_all(root: Path = _ROOT) -> tuple[list[str], dict[str, int]]:
    """Every check, against the tree at `root`. Returns the problems and what was counted."""
    errors: list[str] = []
    counts = {"pins": _check_pins(errors, root=root)}
    _check_no_vacuous_pins(errors)
    counts["cells"] = _check_table_coverage(errors, root=root)
    counts["macros"] = _check_macros(errors, root)
    covered: dict[str, list[tuple[int, int]]] = {}
    counts["anchors"] = _check_anchors(errors, root=root, covered=covered)
    counts["tokens"] = _check_census(errors, covered, root)
    _check_agreements(errors, root)
    return errors, counts


def main() -> int:
    errors, n = check_all()
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        print(
            f"\ncheck-prose-figures: {len(errors)} problem(s) across {n['pins']} pins, "
            f"{n['cells']} table cells, {n['macros']} paper macros, {n['anchors']} anchored "
            f"phrases and {n['tokens']} numbers typed into the paper",
            file=sys.stderr,
        )
        return 1
    print(
        f"check-prose-figures: {n['pins']} pins, {n['cells']} table cells, {n['macros']} paper "
        f"macros and {n['anchors']} anchored phrases agree with their sources; all "
        f"{n['tokens']} numbers typed into the paper are accounted for"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
