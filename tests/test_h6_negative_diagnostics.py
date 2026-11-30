"""The exploratory H6 failure diagnostics (docs/DECISIONS.md D103)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from h6_negative_diagnostics import (  # noqa: E402
    DOC_PATH,
    OUT_PATH,
    Row,
    bootstrap,
    compute,
    confidence_diagnostics,
    confusion,
    oracle_ordering,
    render_markdown,
    resplit_sensitivity,
    risk_coverage,
    sample_size_boundary,
)

from vernier.distil.cascade import _wilson_lower_bound  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent


def _rows(n_right_first: int, n_wrong: int) -> list[Row]:
    """`n_right_first` correct frames at the highest confidences, then `n_wrong` errors."""
    n = n_right_first + n_wrong
    return [
        (1, 1.0 - i / (2 * n), 1 if i < n_right_first else 0) for i in range(n)
    ]


def test_risk_coverage_matches_the_wilson_bound_at_every_prefix() -> None:
    rc = risk_coverage(_rows(20, 5), floor=0.8, target_coverage=0.7)
    assert rc["n"] == 25 and rc["n_correct"] == 20
    for point in rc["curve"]:
        assert point["wilson_lower_bound"] == _wilson_lower_bound(
            point["n_correct"], point["k"], 0.95
        )
    assert rc["first_error_rank"] == 21
    assert rc["max_wilson_lower_bound"]["k"] == 20
    assert rc["floor_reachable_with_wilson_bound"] is True
    # One error after twenty correct answers still clears the bound; two do not.
    assert _wilson_lower_bound(20, 21, 0.95) >= 0.8 > _wilson_lower_bound(20, 22, 0.95)
    assert rc["largest_coverage_clearing_floor_with_wilson_bound"] == pytest.approx(21 / 25)


def test_risk_coverage_reports_unreachable_as_none_not_zero() -> None:
    # Alternating right and wrong from the top: no prefix can clear 0.8.
    rows: list[Row] = [(1, 1.0 - i / 100, i % 2) for i in range(40)]
    rc = risk_coverage(rows, floor=0.8, target_coverage=0.7)
    assert rc["floor_reachable_with_wilson_bound"] is False
    assert rc["largest_coverage_clearing_floor_with_wilson_bound"] is None
    assert rc["max_wilson_lower_bound"]["floor_minus_best_bound"] > 0


def test_oracle_ordering_ignores_the_confidence_it_is_given() -> None:
    rows: list[Row] = [(1, 0.1, 1)] * 30 + [(1, 0.99, 0)] * 10
    own = risk_coverage(rows, floor=0.8, target_coverage=0.7)
    oracle = oracle_ordering(rows, floor=0.8, target_coverage=0.7)
    assert own["floor_reachable_with_wilson_bound"] is False
    assert oracle["largest_coverage_clearing_floor"] is not None
    assert oracle["largest_coverage_clearing_floor"] >= 30 / 40
    assert oracle["reaches_target_coverage"] is True


def test_oracle_ordering_cannot_rescue_too_few_correct_answers() -> None:
    oracle = oracle_ordering([(1, 0.5, 1)] * 5 + [(1, 0.5, 0)] * 35, floor=0.8, target_coverage=0.7)
    assert oracle["largest_coverage_clearing_floor"] is None
    assert oracle["reaches_target_coverage"] is False


def test_sample_size_boundary_is_tight() -> None:
    table = sample_size_boundary(floor=0.8, target_coverage=0.7)
    for row in table:
        if "n_calibration" not in row:
            k = row["min_k_all_correct_to_clear_floor"]
            assert _wilson_lower_bound(k, k, 0.95) >= 0.8
            assert _wilson_lower_bound(k - 1, k - 1, 0.95) < 0.8
            continue
        k, e = row["k_at_target_coverage"], row["max_errors_allowed"]
        assert _wilson_lower_bound(k - e, k, 0.95) >= 0.8
        assert _wilson_lower_bound(k - e - 1, k, 0.95) < 0.8
        assert row["min_selective_accuracy_required"] > 0.8


def test_confidence_auroc_is_one_when_confidence_separates_and_half_when_constant() -> None:
    separated = confidence_diagnostics(_rows(10, 10))
    assert separated["auroc_confidence_separates_correct_from_wrong"] == 1.0
    flat = confidence_diagnostics([(1, 0.9, 1)] * 5 + [(1, 0.9, 0)] * 5)
    assert flat["auroc_confidence_separates_correct_from_wrong"] == 0.5
    assert flat["overconfidence_gap"] == pytest.approx(0.4)
    assert flat["expected_calibration_error"] == pytest.approx(0.4)


def test_confusion_counts_direction() -> None:
    c = confusion([(2, 0.9, 0), (1, 0.9, 2), (1, 0.9, 1)])
    assert c["n_wrong"] == 2
    assert c["n_probe_counts_more_hands"] == 1
    assert c["n_probe_counts_fewer_hands"] == 1
    assert c["n_wrong_off_by_two"] == 1
    assert c["rows_reference_columns_probe"]["0"]["2"] == 1


def test_bootstrap_interval_brackets_the_point_and_is_seeded() -> None:
    rows = _rows(30, 10)
    a, b = bootstrap(rows, constant=1), bootstrap(rows, constant=1)
    assert a == b
    assert a["accuracy"]["lo"] <= a["accuracy"]["point"] <= a["accuracy"]["hi"]
    assert a["accuracy"]["point"] == pytest.approx(0.75)
    # The reference is class 1 for every correct row, so the constant "1" ties the probe.
    assert a["probe_minus_constant"]["point"] == pytest.approx(0.0)
    assert a["probe_minus_constant"]["interval_excludes_zero"] is False


def test_resplit_never_holds_for_an_uninformative_probe_and_always_for_a_perfect_one() -> None:
    bad: list[Row] = [(1, 1.0 - i / 200, i % 2) for i in range(90)]
    r_bad = resplit_sensitivity(bad, n_calibration=45, floor=0.8, target_coverage=0.7)
    assert r_bad["n_h6_would_hold"] == 0
    good: list[Row] = [(1, 1.0 - i / 200, 1) for i in range(90)]
    r_good = resplit_sensitivity(good, n_calibration=45, floor=0.8, target_coverage=0.7)
    assert r_good["share_floor_reachable_on_calibration"] == 1.0
    # A perfect probe clears the floor on every calibration half; the threshold is the lowest
    # calibration confidence, so evaluation frames below it are abstained on.
    assert r_good["when_reachable"]["share_eval_accuracy_below_floor"] == 0.0


# --- the committed artifact -------------------------------------------------------------


@pytest.fixture(scope="module")
def fresh(monkeypatch_module: pytest.MonkeyPatch) -> dict[str, object]:
    monkeypatch_module.chdir(_ROOT)
    return compute()


@pytest.fixture(scope="module")
def monkeypatch_module() -> object:
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


def test_committed_json_equals_a_fresh_run(fresh: dict[str, object]) -> None:
    committed = (_ROOT / OUT_PATH).read_text()
    assert committed == json.dumps(fresh, indent=2) + "\n"


def test_committed_document_is_the_render_of_the_committed_json() -> None:
    committed = json.loads((_ROOT / OUT_PATH).read_text())
    assert (_ROOT / DOC_PATH).read_text() == render_markdown(committed)


def test_the_diagnostics_do_not_move_the_verdict(fresh: dict[str, object]) -> None:
    rung1 = json.loads((_ROOT / "data/rung1_distillation.json").read_text())
    verdict = fresh["h6_verdict_unchanged"]
    assert isinstance(verdict, dict)
    assert verdict["holds"] is rung1["holds"] is False
    assert verdict["floor_reached"] is rung1["floor_reached"]
    assert fresh["estimand"] == "exploratory"


def test_curves_agree_with_the_a8_block(fresh: dict[str, object]) -> None:
    """The same probe, the same frames: the unabstained agreement must equal what
    `data/wave4_analysis.json#h6_a8_baseline` already reports."""
    a8 = json.loads((_ROOT / "data/wave4_analysis.json").read_text())["h6_a8_baseline"]
    rc = fresh["risk_coverage"]
    assert isinstance(rc, dict)
    assert rc["eval_gold"]["accuracy_answering_everything"] == pytest.approx(
        a8["human_gold_eval_split"]["hand_count_ternary"]["raw_agreement"]
    )
    assert rc["teacher_holdout"]["accuracy_answering_everything"] == pytest.approx(
        a8["teacher_fidelity_holdout"]["hand_count_ternary"]["raw_agreement"]
    )
    assert rc["calibration_gold"]["n"] == a8["human_gold_eval_split"]["n_calibration"]


def test_no_label_or_frame_id_is_stored_in_the_output() -> None:
    text = (_ROOT / OUT_PATH).read_text()
    assert "frame_id" not in text
    predictions = json.loads((_ROOT / "data/h6_a8_predictions.json").read_text())
    assert predictions["gold"][0]["frame_id"] not in text
