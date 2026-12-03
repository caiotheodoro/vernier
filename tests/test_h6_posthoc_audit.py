"""The audit of the H6 diagnostics (docs/DECISIONS.md D202): its arithmetic, derived a second
way, and the wording it holds the two generated documents to."""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import pytest
from scipy.stats import beta, binom

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import h6_posthoc_audit as audit  # noqa: E402

from vernier.distil.cascade import _wilson_lower_bound  # noqa: E402

_NEG = json.loads((_ROOT / "data/h6_negative_diagnostics.json").read_text())
_ALL = json.loads((_ROOT / "data/h6_all_labels_posthoc.json").read_text())
_NEG_DOC = (_ROOT / "docs/H6-NEGATIVE-DIAGNOSTICS.md").read_text()
_ALL_DOC = (_ROOT / "docs/H6-ALL-LABELS-POSTHOC.md").read_text()
_REGISTERED = json.loads((_ROOT / "data/rung1_distillation.json").read_text())


def test_exact_lower_bound_is_clopper_pearson() -> None:
    for c, k in ((11, 11), (13, 13), (14, 14), (23, 33), (50, 66), (1, 7)):
        assert audit.exact_lower_bound(c, k, 0.95) == pytest.approx(beta.ppf(0.05, c, k - c + 1), abs=1e-9)
    assert audit.exact_lower_bound(0, 5, 0.95) == 0.0


def test_binomial_tail_equals_scipy() -> None:
    for c, k, p in ((11, 11, 0.8), (31, 33, 0.8), (0, 4, 0.3), (5, 20, 0.75)):
        assert audit.binomial_upper_tail(c, k, p) == pytest.approx(binom.sf(c - 1, k, p), abs=1e-12)


def test_min_correct_tables_are_tight() -> None:
    for bound in ("wilson", "exact", "exact_bonferroni"):
        table = audit.min_correct_to_clear(46, floor=0.8, confidence_level=0.95, bound=bound)
        for k, need in enumerate(table, start=1):
            level = 1 - 0.05 / 46 if bound == "exact_bonferroni" else 0.95

            def lb(c: int, k: int = k, level: float = level, bound: str = bound) -> float:
                if bound == "wilson":
                    return _wilson_lower_bound(c, k, 0.95)
                return float(beta.ppf(1 - level, c, k - c + 1)) if c else 0.0

            if need <= k:
                assert lb(need) >= 0.8 - 1e-12
            if need - 1 >= 1:
                assert lb(need - 1) < 0.8


def test_scan_probability_agrees_with_simulation() -> None:
    table = audit.min_correct_to_clear(46, floor=0.8, confidence_level=0.95, bound="wilson")
    exact = audit.scan_clear_probability(table, 0.8)
    rng = random.Random(1)
    n_sim, hits = 20_000, 0
    for _ in range(n_sim):
        count = 0
        for need in table:
            count += rng.random() < 0.8
            if count >= need:
                hits += 1
                break
    assert abs(hits / n_sim - exact) < 4 * (exact * (1 - exact) / n_sim) ** 0.5


def test_the_rule_is_above_its_level_and_one_look_is_not() -> None:
    for artifact in (_NEG, _ALL):
        for block in artifact["audit"]["selection"]["rule_false_clear"]:
            at_floor = block["by_true_accuracy"][0]
            assert at_floor["true_accuracy"] == _REGISTERED["target_floor"]
            assert at_floor["p_reachable_any_prefix_wilson"] > at_floor["p_reachable_any_prefix_exact"] > block["nominal_level"]
            assert at_floor["p_reachable_any_prefix_exact_bonferroni"] <= block["nominal_level"]
            assert at_floor["p_clears_at_target_coverage_only_wilson"] <= block["nominal_level"]
            short = block["shortest_error_free_prefix_that_clears"]
            assert short["wilson"] < short["exact"] < short["exact_bonferroni"]
            # Section 4 of the negative diagnostics publishes the Wilson figure.
            assert {"min_k_all_correct_to_clear_floor": short["wilson"]} in _NEG["sample_size_boundary"]


def test_reread_curves_agree_with_the_published_ones() -> None:
    for artifact in (_NEG, _ALL):
        for name, curve in artifact["audit"]["selection"]["curves"].items():
            published = artifact["risk_coverage"][name]
            best = curve["published_best_prefix"]
            assert best["k"] == published["max_wilson_lower_bound"]["k"]
            assert best["wilson_lower_bound"] == published["max_wilson_lower_bound"]["value"]
            clear = curve["prefixes_clearing_floor"]
            assert clear["wilson"]["largest_coverage"] == published["largest_coverage_clearing_floor_with_wilson_bound"]
            # A stricter bound never clears more.
            assert clear["wilson"]["n_prefixes"] >= clear["exact"]["n_prefixes"] >= clear["exact_counting_n_looks"]["n_prefixes"]
            assert best["wilson_lower_bound"] >= best["exact_lower_bound"] >= best["exact_lower_bound_counting_n_looks"]
            assert curve["at_target_coverage"]["n_correct"] == published["at_target_coverage"]["n_correct"]


def test_reread_curve_on_a_known_curve() -> None:
    rows: list[audit.Row] = [(1, 1 - i / 100, 1) for i in range(14)] + [(1, 0.5 - i / 100, 0) for i in range(6)]
    out = audit.reread_curve(rows, floor=0.8, target_coverage=0.7, confidence_level=0.95)
    assert out["published_best_prefix"]["k"] == 14 and out["published_best_prefix"]["n_correct"] == 14
    assert out["published_best_prefix"]["exact_lower_bound"] == pytest.approx(0.05 ** (1 / 14))
    assert out["prefixes_clearing_floor"]["exact"]["n_prefixes"] >= 1
    assert out["prefixes_clearing_floor"]["exact_counting_n_looks"]["n_prefixes"] == 0


def test_the_redraws_are_the_published_redraws() -> None:
    for artifact in (_NEG, _ALL):
        opt = artifact["audit"]["selection"]["resplit_optimism"]
        published = artifact["resplit_sensitivity"]
        assert opt["n_floor_reachable_on_calibration"] == published["n_floor_reachable_on_calibration"]
        assert opt["n_reachable_with_no_evaluation_frame_answered"] + opt["n_reachable_with_an_evaluation_frame_answered"] == opt["n_floor_reachable_on_calibration"]
        below = opt["n_evaluation_agreement_below_floor_given_an_answer"] + opt["n_reachable_with_no_evaluation_frame_answered"]
        assert below / opt["n_floor_reachable_on_calibration"] == pytest.approx(
            published["when_reachable"]["share_eval_accuracy_below_floor"]
        )
        # Selecting the prefix on the calibration half flatters it.
        assert opt["mean_agreement_on_selected_calibration_prefix"] > opt["mean_agreement_on_answered_evaluation_frames"]


def test_calibration_block_agrees_with_the_published_auroc_and_is_order_invariant() -> None:
    for artifact, name in ((_NEG, "all_gold_at_run_time"), (_NEG, "teacher_holdout"), (_ALL, "all_labels")):
        block = artifact["audit"]["calibration"][name]
        published = artifact["confidence"][name]
        interval = block["auroc_interval"]
        assert interval["point"] == published["auroc_confidence_separates_correct_from_wrong"]
        assert interval["lo"] < interval["point"] < interval["hi"]
        assert block["confidence_saturation"]["n_above_0_99"] >= published["n_wrong_with_confidence_above_0_99"]
    rows: list[audit.Row] = [(i % 3, 0.5 + i / 200, (i // 2) % 3) for i in range(60)]
    squashed: list[audit.Row] = [(p, c**3, r) for p, c, r in rows]  # monotone: same order
    kwargs = {"floor": 0.8, "target_coverage": 0.7, "confidence_level": 0.95}
    assert audit.reread_curve(rows, **kwargs) == audit.reread_curve(squashed, **kwargs)
    assert audit.calibration(rows)["auroc_interval"] == audit.calibration(squashed)["auroc_interval"]


def test_leakage_block_finds_no_shared_frame_and_says_what_it_did_not_check() -> None:
    leak = _ALL["audit"]["leakage"]
    assert set(leak["frame_ids"]["n_shared"].values()) == {0}
    assert set(leak["frame_ids"]["n_repeated_within"].values()) == {0}
    assert leak["frame_ids"]["n"]["probe training frames"] == _REGISTERED["n_train"]
    assert leak["frame_ids"]["n"]["fidelity holdout"] == _REGISTERED["n_fidelity_holdout"]
    assert leak["gold_membership"]["n_with_a_stored_vendor_label"] == 0
    sim = leak["feature_similarity"]
    assert sim["groups_without_committed_features"] == ["probe training frames"]
    assert sim["n_frames_sharing_a_preprocessed_input_digest"] == 0
    assert all(row["n_pairs_at_or_above_0_99"] == 0 for row in sim["pairs"].values())
    assert any("training features are not committed" in item for item in leak["not_checked"])
    assert list(leak["probe_settings"]["differs_from_library_default"]) == ["max_iter"]


def test_id_overlaps_and_near_duplicates_see_a_planted_leak() -> None:
    out = audit.id_overlaps({"a": ["x", "y"], "b": ["y", "z", "z"]})
    assert out["n_shared"] == {"a & b": 1} and out["n_repeated_within"] == {"a": 0, "b": 1}
    feats = {"x": [1.0, 0.0], "y": [0.0, 1.0], "z": [1.0, 1e-4]}
    pairs = audit.near_duplicates(feats, {"a": ["x", "y"], "b": ["z"]})
    assert pairs["a & b"]["n_pairs_at_or_above_0_99"] == 1
    assert pairs["a"]["n_pairs_at_or_above_0_9"] == 0


def _walk(value: object) -> list[object]:
    if isinstance(value, dict):
        return [x for k, v in value.items() for x in (k, *_walk(v))]
    if isinstance(value, list):
        return [x for v in value for x in _walk(v)]
    return [value]


def test_the_audit_writes_no_boolean_no_verdict_key_and_no_frame_id() -> None:
    for artifact in (_NEG, _ALL):
        block = artifact["audit"]
        assert block["status"] == "post_hoc"
        leaves = _walk(block)
        assert not any(isinstance(leaf, bool) for leaf in leaves)
        assert not {"holds", "floor_reached", "h2_holds"} & {leaf for leaf in leaves if isinstance(leaf, str)}
        assert not any(isinstance(leaf, str) and len(leaf) == 36 and leaf.count("-") == 4 for leaf in leaves)


def test_the_registered_verdict_is_where_it_was() -> None:
    assert _REGISTERED["holds"] is False and _REGISTERED["floor_reached"] is False
    assert _NEG["h6_verdict_unchanged"]["holds"] is False
    assert _ALL["registered_record"]["holds"] is False and _ALL["all_labels_run"]["holds"] is False
    assert "data/rung1_distillation.json" not in (_ROOT / "scripts/h6_posthoc_audit.py").read_text().split('"""', 2)[2]


@pytest.mark.parametrize("entry", audit.WORDING, ids=lambda e: e["id"])
def test_each_corrected_sentence_is_in_its_document(entry: dict[str, str]) -> None:
    text = (_ROOT / entry["document"]).read_text()
    assert entry["now"] in text
    # The finding itself is printed, so a reader of the document sees what changed and why.
    assert f"| {entry['id']} | {entry['section']} |" in text
    line = next(ln for ln in text.splitlines() if entry["now"] in ln)
    assert "ection" in line  # the corrected sentence points at the audit section


def test_reachable_is_never_stated_without_the_bound_it_rests_on() -> None:
    """Wording gate. A paragraph of prose (not a table row) that says the floor is reachable, is
    cleared or was reached names the Wilson bound, the rule or the audit in the same paragraph."""
    qualifiers = ("Wilson", "rule", "upper bound", "oracle", "exact bound", "ection 8", "ection 6", "reassignments", "redraws")
    for text in (_NEG_DOC, _ALL_DOC):
        for paragraph in text.split("\n\n"):
            if paragraph.lstrip().startswith(("|", "#", "-")):
                continue
            if any(p in paragraph for p in ("floor is reachable", "floor was reachable", "clear the floor", "clears the floor", "clearing the floor")):
                assert any(q in paragraph for q in qualifiers), paragraph[:200]
        # Neither document says the probe meets, holds or guarantees the floor.
        lowered = text.lower()
        for phrase in ("guarantee", "meets the floor", "holds the floor", "passes h6", "h6 holds"):
            assert phrase not in lowered, phrase
    assert "easier to pass than its level says, and it was not passed" in _NEG_DOC
    assert "easier to pass than its level says, and it was not passed" in _ALL_DOC
