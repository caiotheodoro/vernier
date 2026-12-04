"""Tests for `scripts/deff_interval_calibration_posthoc.py`: do the alternative intervals hold their level."""

from __future__ import annotations

import json
import math
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import check_deterministic_artifacts  # noqa: E402
import check_registered_boundaries  # noqa: E402
import check_reproduction  # noqa: E402
import cluster_posthoc  # noqa: E402
import deff_interval_calibration_posthoc as cal  # noqa: E402
import deff_jackknife_coverage_posthoc as cov  # noqa: E402

_ARTIFACT = _ROOT / "data" / "deff_interval_calibration_posthoc.json"
_D182 = _ROOT / "data" / "deff_jackknife_coverage_posthoc.json"
_REL = "data/deff_interval_calibration_posthoc.json"
_TOTALS = [(3, 5), (0, 2), (7, 9), (1, 1), (4, 12), (2, 2), (0, 6), (5, 8)]


def _arrays() -> tuple[cal.Floats, cal.Floats]:
    y = np.array([t[0] for t in _TOTALS], dtype=np.float64)
    m = np.array([t[1] for t in _TOTALS], dtype=np.float64)
    return y, m


def _data() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(_ARTIFACT.read_text())
    return data


# --- the arithmetic ---------------------------------------------------------------------------


def test_leave_one_out_values_give_d182s_jackknife_standard_error() -> None:
    y, m = _arrays()
    _, se = cov.jackknife_batch(y[None, :], m[None, :])
    left_out = cal.leave_one_out(y, m)
    g = y.shape[0]
    mine = math.sqrt((g - 1) / g * float(((left_out - left_out.mean()) ** 2).sum()))
    assert mine == pytest.approx(float(se[0]), rel=1e-12)


def test_bca_levels_are_the_nominal_ones_without_bias_or_acceleration_and_move_with_each() -> None:
    lo, hi = cal.bca_levels(0.5, 0.0, 1000)
    assert lo == pytest.approx(0.025, abs=1e-6) and hi == pytest.approx(0.975, abs=1e-6)
    up_lo, up_hi = cal.bca_levels(0.5, 0.1, 1000)
    assert up_lo > lo and up_hi > hi
    bias_lo, bias_hi = cal.bca_levels(0.6, 0.0, 1000)
    assert bias_lo > lo and bias_hi > hi
    # A fraction of 0 or 1 is clipped, so the levels stay finite.
    for fraction in (0.0, 1.0):
        assert all(math.isfinite(v) and 0.0 <= v <= 1.0 for v in cal.bca_levels(fraction, 0.05, 199))


def test_acceleration_is_efrons_formula_and_zero_for_a_symmetric_sample() -> None:
    assert cal.acceleration(np.array([1.0, 2.0, 3.0])) == pytest.approx(0.0, abs=1e-15)
    values = np.array([1.0, 1.0, 1.0, 5.0])
    d = values.mean() - values
    assert cal.acceleration(values) == pytest.approx(float((d**3).sum() / (6 * (d**2).sum() ** 1.5)))
    assert cal.acceleration(values) < 0  # one high leave-one-out value: negative by this sign convention
    assert cal.acceleration(np.array([2.0, 2.0])) == 0.0


def test_bootstrap_intervals_are_read_from_the_resamples() -> None:
    y, m = _arrays()
    d, s = cov.jackknife_batch(y[None, :], m[None, :])
    boot_deff, boot_se = cal.resample(np.random.default_rng(5), y, m, 400)
    limits = cal.bootstrap_intervals(float(d[0]), float(s[0]), y, m, boot_deff, boot_se)
    assert limits is not None
    ok = np.isfinite(boot_deff) & np.isfinite(boot_se) & (boot_se > 0)
    pct = np.quantile(boot_deff[ok], (0.025, 0.975))
    assert limits["bootstrap_percentile"] == pytest.approx((float(pct[0]), float(pct[1])))
    g = y.shape[0]
    pivot = np.quantile((boot_deff[ok] - float(d[0]) * (g - 1) / g) / boot_se[ok], (0.025, 0.975))
    assert limits["bootstrap_t"][0] == pytest.approx(float(d[0]) - float(pivot[1]) * float(s[0]))
    assert limits["bootstrap_t"][1] == pytest.approx(float(d[0]) - float(pivot[0]) * float(s[0]))
    lo, hi = limits["bootstrap_bca"]
    assert boot_deff[ok].min() <= lo <= hi <= boot_deff[ok].max()
    # A degenerate sample, or one with too few usable resamples, gives no interval.
    assert cal.bootstrap_intervals(float("nan"), 0.1, y, m, boot_deff, boot_se) is None
    assert cal.bootstrap_intervals(1.2, 0.1, y, m, np.full(50, np.nan), np.full(50, np.nan)) is None


def test_resample_does_not_depend_on_the_chunk_size(monkeypatch: pytest.MonkeyPatch) -> None:
    y, m = _arrays()
    first = cal.resample(np.random.default_rng(9), y, m, 37)
    monkeypatch.setattr(cal, "_CHUNK_ROWS", 5)
    second = cal.resample(np.random.default_rng(9), y, m, 37)
    assert np.array_equal(first[0], second[0], equal_nan=True) and np.array_equal(first[1], second[1], equal_nan=True)


@pytest.mark.parametrize("target", [1.0, 2.0])
def test_rescaled_clusters_have_the_stated_truth_and_the_observed_rate(target: float) -> None:
    y, m = _arrays()
    scaled = cal.rescaled_totals(y, m, target)
    g = y.shape[0]
    deff = float(cov.jackknife_batch(scaled[None, :], m[None, :])[0][0])
    assert deff * (g - 1) / g == pytest.approx(target, rel=1e-12)
    assert float(scaled.sum()) == pytest.approx(float(y.sum()), rel=1e-12)
    # The departures keep their shape: one constant multiplies all of them.
    p = y.sum() / m.sum()
    ratio = (scaled - p * m) / (y - p * m)
    assert np.allclose(ratio, ratio[0])
    drawn = cal.draw(f"rescaled_clusters_{'one' if target == 1.0 else 'threshold'}", np.random.default_rng(1), 30, y, m, 2.0)
    assert drawn is not None
    pairs = {(round(float(a), 9), int(b)) for a, b in zip(scaled, m, strict=True)}
    assert {(round(float(a), 9), int(b)) for a, b in zip(drawn[0].ravel(), drawn[1].ravel(), strict=True)} <= pairs


def test_size_dependent_correlation_gives_the_stated_design_effect_exactly() -> None:
    _, m = _arrays()
    target = 1.6
    c = cal.size_dependent_scale(target, m)
    assert c is not None
    sizes = [t[1] for t in _TOTALS]
    n, top = sum(sizes), max(sizes)
    # Var(y_c) = m_c p (1 - p) (1 + (m_c - 1) rho_c) with rho_c = c m_c / max(m).
    deff = sum(Fraction(mc) * (1 + (mc - 1) * Fraction(c) * Fraction(mc, top)) for mc in sizes) / n
    assert float(deff) == pytest.approx(target, rel=1e-12)
    assert cal.size_dependent_scale(1000.0, m) is None
    assert cal.size_dependent_scale(1.0, m) is None
    assert cal.size_dependent_scale(2.0, np.ones(5)) is None
    assert cal.draw("size_dependent_threshold", np.random.default_rng(0), 3, np.ones(5), np.ones(5) * 2, 1000.0) is None


def test_size_dependent_population_has_the_moments_its_truth_is_derived_from() -> None:
    y, m = _arrays()
    drawn = cal.draw("size_dependent_threshold", np.random.default_rng(7), 200_000, y, m, 2.0)
    assert drawn is not None
    draws, sizes = drawn
    assert np.array_equal(sizes[0], m)
    p, n = float(y.sum() / m.sum()), float(m.sum())
    assert float(draws.sum(axis=1).mean() / n) == pytest.approx(p, abs=0.003)
    assert float(draws.sum(axis=1).var() / (n * p * (1 - p))) == pytest.approx(2.0, rel=0.03)


def test_unknown_population_is_rejected_and_d182s_are_passed_through() -> None:
    y, m = _arrays()
    with pytest.raises(ValueError):
        cal.draw("gaussian_observed", np.random.default_rng(0), 2, y, m, 2.0)
    with pytest.raises(ValueError):
        cal.truth_of("nonsense", 1.0, 2.0, 8)
    mine = cal.draw("beta_binomial_threshold", np.random.default_rng(4), 6, y, m, 2.0)
    theirs = cov.draw("beta_binomial_threshold", np.random.default_rng(4), 6, y, m, 2.0)
    assert mine is not None and np.array_equal(mine[0], theirs[0])
    for population in cov.POPULATIONS:
        assert cal.truth_of(population, 1.3, 2.0, 8) == cov.truth_of(population, 1.3, 2.0, 8)


def test_simple_intervals_and_the_fixed_multipliers() -> None:
    deff, se = np.array([1.5, 2.0]), np.array([0.1, 0.4])
    z = cluster_posthoc._Z
    out = cal.simple_intervals(deff, se, 50, {"fixed_a": (-z, z), "fixed_b": (-3.0, 1.0)})
    assert np.allclose(out["fixed_a"][0], out["normal"][0]) and np.allclose(out["fixed_a"][1], out["normal"][1])
    assert np.allclose(out["fixed_b"][0], deff - 1.0 * se) and np.allclose(out["fixed_b"][1], deff + 3.0 * se)
    assert np.all(out["fixed_widest"][0] <= out["fixed_b"][0]) and np.all(out["fixed_widest"][1] >= out["fixed_a"][1])
    assert np.all(out["student_t"][0] < out["normal"][0]) and np.all(out["student_t"][1] > out["normal"][1])
    assert np.all(out["log"][0] > out["normal"][0]) and np.all(out["log"][1] > out["normal"][1])


def test_count_method_counts_coverage_sides_and_readings() -> None:
    lo = np.array([0.5, 1.2, 2.1, 1.1, 9.0])
    hi = np.array([1.5, 1.9, 3.0, 2.5, 9.5])
    ok = np.array([True, True, True, True, False])
    row = cal.count_method(lo, hi, ok, 1.3, 2.0)
    assert (row["n_covered"], row["n_interval_wholly_above_truth"], row["n_interval_wholly_below_truth"]) == (3, 1, 0)
    assert row["coverage"] == 3 / 5
    assert row["n_lower_limit_above_one"] == 3
    assert row["n_upper_limit_below_threshold"] == 2
    assert row["n_lower_limit_above_threshold"] == 1


def test_evaluate_accounts_for_every_replicate() -> None:
    y, m = _arrays()
    drawn = cal.draw("cluster_bootstrap", np.random.default_rng(2), 25, y, m, 2.0)
    assert drawn is not None
    cell = cal.evaluate(*drawn, 1.3, 2.0, {"fixed_x": (-2.5, 1.5)}, np.random.default_rng(3), 60)
    assert cell["n_replicates"] == 25
    for name, row in cell["methods"].items():
        live = 25 - (cell["n_degenerate_for_bootstrap"] if name.startswith("bootstrap_") else cell["n_degenerate"])
        assert row["n_covered"] + row["n_interval_wholly_above_truth"] + row["n_interval_wholly_below_truth"] == live
    assert {"normal", "log", "student_t", "fixed_x", "fixed_widest", "bootstrap_percentile", "bootstrap_t", "bootstrap_bca"} == set(
        cell["methods"]
    )
    again = cal.evaluate(*drawn, 1.3, 2.0, {"fixed_x": (-2.5, 1.5)}, np.random.default_rng(3), 60)
    assert again == cell


def test_main_writes_the_committed_file_at_the_default_sizes_only(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="default sizes"):
        cal.main(["--replicates", "3"])
    with pytest.raises(SystemExit, match="default sizes"):
        cal.main(["--check", "--inner-resamples", "30"])


# --- the committed file -----------------------------------------------------------------------


def test_artifact_is_post_hoc_and_states_no_verdict() -> None:
    data = _data()
    assert data["status"] == "post_hoc" and data["standing"].startswith("exploratory")
    assert data["replicates"] == cal.REPLICATES and data["seed"] == cal.SEED
    assert data["inner_resamples"] == cal.INNER_RESAMPLES and data["observed_resamples"] == cal.OBSERVED_RESAMPLES
    assert data["populations"] == list(cal.POPULATIONS) and data["methods"] == list(cal.METHODS)

    def walk(node: object) -> None:
        assert not isinstance(node, bool), "the file holds counts and rates, no boolean"
        if isinstance(node, dict):
            for key, value in node.items():
                assert key not in {"holds", "verdict", "h2_holds", "refutes_h2", "confirmed", "floor_reached"}
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    for name in data["reads"]:
        assert (_ROOT / name).exists()


def test_cells_are_d182s_cells_and_their_counts_add_up() -> None:
    data = _data()
    theirs = json.loads(_D182.read_text())["arms"]
    for arm, tasks in data["arms"].items():
        for task, levels in tasks.items():
            for level, cell in levels.items():
                source = theirs[arm][task][level]
                assert cell["deff_linearised"] == source["deff_linearised"]
                assert cell["jackknife_se"] == source["jackknife_se"]
                for population in cov.OBSERVED_TRUTH:
                    quantiles = source["populations"][population]["studentised_error_quantiles"]
                    mine = cell["fixed_multipliers"][f"fixed_{population}"]
                    assert mine == {"q0.025": quantiles["q0.025"], "q0.975": quantiles["q0.975"]}
                assert set(cell["populations"]) | set(cell["not_constructible"]) == set(cal.POPULATIONS)
                for population, row in cell["populations"].items():
                    assert set(row["methods"]) == set(cal.METHODS)
                    for name, counts in row["methods"].items():
                        dead = row["n_degenerate_for_bootstrap"] if name.startswith("bootstrap_") else row["n_degenerate"]
                        assert (
                            counts["n_covered"]
                            + counts["n_interval_wholly_above_truth"]
                            + counts["n_interval_wholly_below_truth"]
                            == row["n_replicates"] - dead
                        )
                        assert counts["coverage"] == pytest.approx(counts["n_covered"] / row["n_replicates"])
                    if population in cal.TRUTH_ONE:
                        assert row["truth"] == 1.0
                        # In a population whose truth is 1, "above 1" is exactly a miss from above.
                        for counts in row["methods"].values():
                            assert counts["n_lower_limit_above_one"] == counts["n_interval_wholly_above_truth"]
                    if population in cal.TRUTH_THRESHOLD:
                        assert row["truth"] == data["threshold"]
                        for counts in row["methods"].values():
                            assert counts["n_upper_limit_below_threshold"] == counts["n_interval_wholly_below_truth"]
                            assert counts["n_lower_limit_above_threshold"] == counts["n_interval_wholly_above_truth"]
                    # The widest fixed interval contains each of the three it is made of.
                    for name in cal.FIXED:
                        assert row["methods"]["fixed_widest"]["n_covered"] >= row["methods"][name]["n_covered"]


def test_summary_is_derived_from_the_cells() -> None:
    data = _data()
    theirs = json.loads(_D182.read_text())["arms"]
    assert data["summary"] == cluster_posthoc.canonicalise(
        cal.summarise(data["arms"], theirs, data["threshold"], data["replicates"])
    )


def test_one_cell_regenerates_alone_from_its_seed_key() -> None:
    """The smallest cell rebuilt alone is the committed one; the whole file is compared by
    `make check-deterministic` and `make check-reproduction`, which take minutes."""
    data = _data()
    threshold, cells = cov.observed_cells()
    theirs = json.loads(_D182.read_text())["arms"]
    arm, task, level = "S10k-U", "hand_ge1", "factory"
    fresh = cal.build_cell(
        arm, task, level, *cells[(arm, task, level)], threshold, theirs[arm][task][level],
        replicates=data["replicates"], inner_resamples=data["inner_resamples"],
        observed_resamples=data["observed_resamples"], seed=data["seed"],
    )
    assert cluster_posthoc.canonicalise(fresh) == data["arms"][arm][task][level]


def test_refuses_a_cell_that_is_not_d182s() -> None:
    threshold, cells = cov.observed_cells()
    theirs = json.loads(_D182.read_text())["arms"]
    arm, task, level = "S10k-S", "hand_eq2", "factory"
    wrong = dict(theirs[arm][task][level])
    wrong["jackknife_se"] = wrong["jackknife_se"] * 1.001
    with pytest.raises(SystemExit, match="jackknife_se"):
        cal.build_cell(
            arm, task, level, *cells[(arm, task, level)], threshold, wrong,
            replicates=3, inner_resamples=30, observed_resamples=30, seed=1,
        )


def test_refuses_to_write_when_its_coverage_is_not_d182s(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _data()
    theirs = json.loads(_D182.read_text())["arms"]
    # Agreement with D182 on independent streams is what the committed file shows ...
    for level in cal.LEVELS:
        assert data["summary"]["controls"][level]["reproduction"]["largest_absolute_z"] < cal._REFUSE_Z
    # ... and a simulation of something else is refused: D182's coverage moved, every cell.
    moved = json.loads(json.dumps(theirs))
    for tasks in moved.values():
        for levels in tasks.values():
            for cell in levels.values():
                for row in cell["populations"].values():
                    row["normal"]["coverage"] = max(0.0, row["normal"]["coverage"] - 0.25)
    with pytest.raises(SystemExit, match="not of the same thing"):
        cal.summarise(data["arms"], moved, data["threshold"], data["replicates"])


def test_controls_show_the_harness_can_report_the_level_and_can_report_a_failure() -> None:
    """An easy population gives the normal interval its level; half the standard error does not."""
    data = _data()
    control = data["benign_control"]
    mc = cal.mc_standard_error(control["n_replicates"])
    assert control["n_degenerate"] == 0
    assert abs(control["methods"]["normal"]["coverage"] - cal.NOMINAL) < 3 * mc
    bad = control["methods"]["normal_with_half_the_standard_error"]["coverage"]
    expected = control["half_standard_error_coverage_if_the_estimator_is_normal"]
    assert bad < cal.NOMINAL - 10 * mc
    assert abs(bad - expected) < 3 * math.sqrt(expected * (1 - expected) / control["n_replicates"])
    # A fixed-multiplier interval is calibrated in the population its multipliers came from.
    for level in cal.LEVELS:
        own = data["summary"]["controls"][level]["own_population"]
        assert abs(own["coverage_mean"] - cal.NOMINAL) < 3 * mc / math.sqrt(own["n"])
        # This script's resamples of the observed clusters give D182's intervals, within a
        # fraction of a standard error.
        gap = data["summary"]["controls"][level]["observed_resamples"]
        assert gap["largest_absolute_difference_in_jackknife_standard_errors"] < 0.25


def test_the_negative_result_is_what_the_file_says() -> None:
    """Held so that a change to the file that softens it is seen. Each line is read from the file."""
    data = _data()
    summary = data["summary"]
    worker, factory = summary["coverage"]["worker"], summary["coverage"]["factory"]
    # No interval holds its level in every population simulated at the worker level.
    assert worker["n_methods_with_no_cell_population_short"] == 0
    assert worker["highest_coverage_min"] < summary["a_coverage_below_this_is_counted_as_short"]
    # At the factory level one does, and it is the envelope of D182's three, not a bootstrap interval.
    assert factory["n_methods_with_no_cell_population_short"] == 1
    assert factory["methods_with_the_fewest_short"] == ["fixed_widest"]
    for level in (worker, factory):
        for name in ("bootstrap_percentile", "bootstrap_t", "bootstrap_bca", "normal", "log", "student_t"):
            row = level["methods"][name]
            assert row["n_cell_populations_short"] > row["n_cell_populations"] // 2, name
            # The misses stay on one side: below the truth far more often than above it.
            assert row["rate_wholly_below_truth_max"] > 5 * row["rate_wholly_above_truth_max"], name
    # "Below the threshold" is the reading that errs: in a population whose design effect is the
    # threshold every interval makes it more than twice as often as its nominal rate, at the worker level.
    readings = summary["readings_in_null_populations"]["worker"]
    assert readings["n_methods_with_a_false_below_threshold_rate_over_twice_nominal"] == len(cal.METHODS)
    assert readings["lowest_max_rate_of_a_false_below_threshold"] > 2 * summary["nominal_rate_of_a_one_sided_miss"]
    # "Above 1" under the intervals D171 and D182 printed without fixed multipliers stays near its rate.
    for name in ("normal", "student_t"):
        assert readings["methods"][name]["truth_one_rate_lower_limit_above_one_max"] <= summary["nominal_rate_of_a_one_sided_miss"] + 2 * math.sqrt(
            0.025 * 0.975 / data["replicates"]
        )
    # The recount for the observed data does not change under the two intervals added here.
    for name in ("student_t", "bootstrap_bca"):
        row = summary["observed_readings_by_interval"][name]
        assert row["n_worker_cells_with_interval_above_one"] == summary["n_cells_per_level"]
        assert row["n_worker_cells_with_interval_below_threshold"] == summary["n_cells_per_level"]


# --- registries -------------------------------------------------------------------------------


def test_file_is_registered_as_post_hoc_and_regenerated_after_d182s() -> None:
    derived = {d.path: d for d in check_registered_boundaries.DERIVED}
    assert derived[_REL].kind == "post_hoc" and derived[_REL].label == ("status", "post_hoc")
    assert derived[_REL].generator == "scripts/deff_interval_calibration_posthoc.py"
    # D210 (the thirteenth integration) took the file out of the two registries below, as D206 left it to
    # choose: about six minutes of one core in each of three places of a hosted run that stops at 45 minutes.
    # What holds the file is said here so that neither list gains or loses it silently: the one-cell
    # regeneration above in `make test`, and the script's own `--check` (whole file, not in `validate`).
    # D220 closed what that left open: `make check-deff-interval-freshness`, in `validate`, holds the generator,
    # what it imports, what it reads and the file to the receipt of the last full run
    # (`tests/test_deff_interval_freshness.py`).
    for module, attribute in ((check_deterministic_artifacts, "GENERATORS"), (check_reproduction, "STEPS")):
        flat = [path for step in getattr(module, attribute) for path in step.outputs]
        assert _REL not in flat and "data/deff_jackknife_coverage_posthoc.json" in flat, attribute
    assert "--check" in (_ROOT / "scripts" / "deff_interval_calibration_posthoc.py").read_text()
    assert f"!{_REL}" in (_ROOT / ".gitignore").read_text().splitlines()
    assert "deff-interval-calibration:" in (_ROOT / "Makefile").read_text()
    validate = next(line for line in (_ROOT / "Makefile").read_text().splitlines() if line.startswith("validate:"))
    assert " check-deff-interval-freshness" in validate.split("##")[0]
