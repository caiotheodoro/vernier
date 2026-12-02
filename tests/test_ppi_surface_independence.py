"""D158: what the two simulated blocks of `data/ppi_coverage_surface_posthoc.json` owe to the
machine, stage by stage, and what the one logged line of D150's refusal is consistent with.

D155 said of those blocks that their machine independence was "observation and not
construction". `scripts/ppi_surface_independence_audit.py` says which calls are the reason and
measures what a difference in each would do. Four kinds of check here: the table of calls is
the source; the properties the table's classes lean on hold on this machine; the committed
reports are consistent with themselves, the artifact and the log; and the build at a small
replicate count, rerun in a fresh process on whatever machine runs the tests, is held stage by
stage to the committed one. The last makes a CI runner one more machine, with the stage named
if it ever disagrees.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import ppi_surface_drift_reconstruction as drift  # noqa: E402
import ppi_surface_independence_audit as audit  # noqa: E402

_REPORT = _ROOT / "docs" / "observations" / "ppi-surface" / "independence-audit.json"


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    out: dict[str, Any] = json.loads(_REPORT.read_text())
    return out


# ── the table of calls is the source ─────────────────────────────────────────────────────────


def test_every_call_on_the_simulated_path_is_classified() -> None:
    assert audit.path_calls_in_source() == {k: sorted(v) for k, v in audit.PATH_CALLS.items()}
    classes = {c for calls in audit.PATH_CALLS.values() for c in calls.values()}
    assert classes <= {"path", *audit.CLASSES}


def test_the_table_holds_every_function_reachable_from_the_two_blocks() -> None:
    assert audit.path_reachable_in_source() == sorted(audit.PATH_CALLS)


def test_an_unclassified_call_is_seen(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove one entry and the comparison above fails: the check is not vacuous."""
    key = "ppi_coverage_posthoc.py:simulate_arm"
    trimmed = {**audit.PATH_CALLS, key: {k: v for k, v in audit.PATH_CALLS[key].items() if k != "rng.binomial"}}
    monkeypatch.setattr(audit, "PATH_CALLS", trimmed)
    assert audit.path_calls_in_source() != {k: sorted(v) for k, v in audit.PATH_CALLS.items()}


def test_sum_on_the_path_is_of_integers() -> None:
    """`sum` is in `STRUCTURAL`. Python's `sum` of floats is a reduction in a fixed order, and of
    integers it rounds nothing; the path has it in one function, which counts label pairs."""
    import ast

    with_sum = [
        key for key in audit.PATH_CALLS
        if any(audit._call_name(c) == "sum" for c in ast.walk(audit._function(key)) if isinstance(c, ast.Call))
    ]
    assert with_sum == ["ppi_coverage_surface_posthoc.py:retest_anchor"]


def test_powers_on_the_path_are_squares_of_arrays() -> None:
    powers = audit.path_powers_in_source()
    assert sorted(powers) == sorted(audit.PATH_POWERS)
    assert all(p == ["2"] for p in powers.values())
    # numpy squares an array raised to 2: one multiplication per element, not the C library's pow
    x = np.random.default_rng(0).uniform(0.0, 1.0, 100_000)
    assert np.array_equal(x**2, x * x)


def test_no_reduction_and_the_library_calls_are_named(report: dict[str, Any]) -> None:
    static = audit.static_facts()
    by_class = static["calls_on_the_simulated_path_by_class"]
    assert by_class["reduction"] == []
    assert by_class["libm"] == [
        "ppi_coverage_posthoc.py:_Z=norm.ppf",
        "ppi_coverage_posthoc.py:_cp_lower:beta.ppf",
        "ppi_coverage_posthoc.py:_cp_upper:beta.ppf",
        "ppi_coverage_posthoc.py:simulate_arm:rng.beta",
        "ppi_coverage_posthoc.py:simulate_arm:rng.binomial",
        "ppi_coverage_posthoc.py:simulate_arm:rng.multinomial",
    ]
    assert by_class["guard"] == ["ppi_coverage_surface_posthoc.py:_check_against_d133:math.hypot"]
    assert static["by_construction"] is False and static["why_not"] == by_class["libm"]
    assert static["table_is_the_source"] is True
    # the committed report was written from this table
    committed = report["static"]
    assert committed["calls_on_the_simulated_path_by_class"] == by_class
    assert committed["by_construction"] is False and committed["table_is_the_source"] is True


# ── what the classes lean on ─────────────────────────────────────────────────────────────────


def test_a_mean_of_booleans_is_a_count_divided_once() -> None:
    rng = np.random.default_rng(1)
    for n in (7, 4_097, 50_000, 150_001):
        flags = rng.uniform(size=n) < 0.93
        for order in (flags, flags[::-1], np.sort(flags), rng.permutation(flags)):
            assert float(np.mean(order)) == int(np.count_nonzero(flags)) / n


def test_the_median_of_an_even_count_is_two_values_added_and_halved() -> None:
    x = np.random.default_rng(2).uniform(0.0, 0.1, 50_000)
    s = np.sort(x)
    assert float(np.median(x)) == (s[24_999] + s[25_000]) / 2.0


def test_nudge_moves_by_units_in_the_last_place_and_leaves_exact_limits() -> None:
    x = 0.3
    assert audit._ulps_apart(audit._hex(x), audit._hex(audit._nudge(x, 4))) == 4
    assert audit._nudge(x, -1) == math.nextafter(x, -math.inf)
    assert audit._nudge(0.0, 1) == 0.0 and audit._nudge(1.0, -3) == 1.0 and audit._nudge(0.0, -1) == 0.0
    assert audit._nudge(math.nextafter(1.0, 0.0), 1) == math.nextafter(1.0, 0.0)  # never onto a limit
    assert audit._nudge(1.959963984540054, 1) == math.nextafter(1.959963984540054, math.inf)


def test_rounding_margin_is_the_distance_to_where_the_written_digits_change() -> None:
    sig = 10
    on_boundary = 0.12345678905  # the decimal boundary; the double nearest it is within one unit of it
    got = audit._rounding_margin({"a": [0.5, on_boundary], "b": 0.25}, sig)
    assert got is not None and got[1] == "$.a[1]" and got[0] <= 1.0
    far = audit._rounding_margin(0.25, sig)
    assert far is not None and far[0] > 1e5
    assert audit._rounding_margin({"n": 3, "s": "x", "z": 0.0}, sig) is None


def test_library_inputs_apart_counts_units_in_the_last_place() -> None:
    ref = {"normal_critical_value": audit._hex(1.5), "bounds": {"a": audit._hex(0.25), "b": audit._hex(0.5)}}
    here = {"normal_critical_value": audit._hex(math.nextafter(1.5, 2.0)),
            "bounds": {"a": audit._hex(audit._nudge(0.25, 3)), "b": audit._hex(0.5), "c": audit._hex(0.1)}}
    got = audit.library_inputs_apart(ref, here)
    assert got is not None
    assert (got["bounds_compared"], got["bounds_on_one_side_only"], got["bounds_differing"]) == (2, 1, 1)
    assert got["largest_bound_difference_in_ulps"] == 3 and got["normal_critical_value_difference_in_ulps"] == 1
    assert audit.library_inputs_apart(None, here) is None


# ── the committed audit report ───────────────────────────────────────────────────────────────


def test_the_report_summaries_are_their_conditions(report: dict[str, Any]) -> None:
    assert report["schema"] == audit.SCHEMA
    small = report["small_replicates"]
    # the committed report was taken before the script recorded the `targets` stage (D158 says so):
    # every key the report has is held; the stage it lacks is not claimed
    for block, full in ((report, True), (small, False)):
        conditions = {
            n: {**c, "targets": {"sha256": None}, "against_first_condition": {**c["against_first_condition"], "targets_identical": True}}
            for n, c in block["conditions"].items()
        }
        again = audit.summarise(conditions, full=full)
        assert set(block["summary"]) == set(again) - {"machine_targets_distinct", "perturbed_conditions_with_targets_changed"}
        assert block["summary"] == {k: again[k] for k in block["summary"]}
    assert small["replicates"] == {"two_row_surface": audit.SMALL_REPLICATES[0], "rater_error": audit.SMALL_REPLICATES[1]}
    assert sorted(small["conditions"]) == sorted(audit.MACHINE_CONDITIONS)
    assert report["conditions_requested"] == list(audit.FULL_BY_DEFAULT)
    for name, row in {**report["conditions"], **small["conditions"]}.items():
        assert row["varies"] == audit.CONDITIONS[name][0] and row["environment_added"] == audit.CONDITIONS[name][1]


def test_the_report_is_of_the_committed_artifact(report: dict[str, Any]) -> None:
    """A report taken on another generator or other inputs says nothing about this file."""
    committed = hashlib.sha256((_ROOT / audit.ARTIFACT).read_bytes()).hexdigest()
    assert report["committed_artifact_sha256"] == committed
    assert report["conditions"]["as_is"]["artifact_sha256"] == committed
    assert report["summary"]["machine_artifact_equals_committed"] is True


def test_what_the_report_found(report: dict[str, Any]) -> None:
    """The statements D158 makes from the report, each held to it."""
    for block in (report["summary"], report["small_replicates"]["summary"]):
        assert block["n_conditions_failed"] == 0
        # the C library was really made to round differently in some condition ...
        assert block["machine_conditions_in_which_libm_rounds_differently_from_the_first"]
        # ... and no stage moved in any machine condition
        for stage in ("library_inputs", "draws", "estimates", "simulated_blocks", "artifact"):
            assert block[f"machine_{stage}_distinct"] == 1, stage
        assert block["comparisons_at_exact_equality"] == 0
    full = report["summary"]
    assert set(full["machine_conditions"]) == {"as_is", "all_lowered"}
    assert set(full["perturbed_conditions"]) == set(audit.FULL_BY_DEFAULT) - {"as_is", "all_lowered"}
    assert full["perturbed_conditions_refused_by_the_generator"] == []
    # nothing moved in a perturbed build: not a draw, not an estimate, not a written digit. That
    # the perturbation reached the comparisons is NOT shown by this report (it has no `targets`
    # stage); the smallest comparison margin differs between conditions, which is all it shows.
    for stage in ("draws", "estimates", "simulated_blocks", "artifact"):
        assert full[f"perturbed_conditions_with_{stage}_changed"] == [], stage
    # the rounding the file gets is further from a boundary than the widest perturbation tried
    assert full["smallest_distance_to_a_rounding_boundary_in_ulps"] > 4


def test_the_reference_library_inputs_are_the_ones_digested(report: dict[str, Any]) -> None:
    ref = report["reference_library_inputs"]
    digest = hashlib.sha256(json.dumps({"z": ref["normal_critical_value"], "bounds": ref["bounds"]}, sort_keys=True).encode()).hexdigest()
    assert digest == report["conditions"]["as_is"]["library_inputs"]["sha256"]
    assert digest == report["small_replicates"]["conditions"]["as_is"]["library_inputs"]["sha256"]
    assert len(ref["bounds"]) == report["conditions"]["as_is"]["library_inputs"]["n_bounds"]


# ── this machine against the committed report ────────────────────────────────────────────────


def test_this_machine_reproduces_the_committed_stages(report: dict[str, Any]) -> None:
    """One fresh process at the small replicate counts. The draws, the estimates and the two
    blocks must be the committed ones: those are what the file is made of. The library's numbers
    are reported in units of the last place if they differ and must then be within what the
    audit perturbed; a machine further away than that is outside what the report covers."""
    here = audit.run_child({}, audit.SMALL_REPLICATES, (0, 0))
    assert "error" not in here, here
    committed = report["small_replicates"]["conditions"]["as_is"]
    apart = audit.library_inputs_apart(report["reference_library_inputs"], here["library_inputs"])
    assert apart is not None and apart["bounds_on_one_side_only"] == 0
    widest = max(abs(u) for name in audit.PERTURBED_CONDITIONS for u in audit.CONDITIONS[name][2])
    assert apart["largest_bound_difference_in_ulps"] <= widest, apart
    assert apart["normal_critical_value_difference_in_ulps"] <= 1, apart
    where = f"library inputs apart: {dict(apart, differing=len(apart['differing']))}; libm probe here {here['libm_probe']['sha256']}"
    assert here["draws"]["sha256"] == committed["draws"]["sha256"], f"the generator's draws differ on this machine; {where}"
    assert here["draws"]["n_counts"] == committed["draws"]["n_counts"]
    if apart["bounds_differing"] == 0 and apart["normal_critical_value_difference_in_ulps"] == 0:
        assert here["estimates"]["sha256"] == committed["estimates"]["sha256"], "same inputs and draws, different estimates"
    assert here["simulated_blocks_sha256"] == committed["simulated_blocks_sha256"], f"the simulated blocks differ on this machine; {where}"
    assert here["comparisons"]["n_at_equality"] == 0


# ── the drift reconstruction ─────────────────────────────────────────────────────────────────


def test_the_logged_line_is_parsed_from_the_committed_excerpt() -> None:
    logged = drift.logged_difference()
    assert logged["floats_differing"] == 14 and logged["largest_float_difference_as_printed"] == "2.600e-01"
    assert logged["non_float_values_differing"] == 0 and logged["paths_on_one_side_only"] == 0
    with pytest.raises(SystemExit):
        drift.logged_difference("no such line")


def test_fitting_the_log_needs_the_count_the_size_and_nothing_else() -> None:
    logged = drift.logged_difference()
    fit = {"floats_differing": 14, "largest_float_difference": 0.26, "values_differing": 14, "paths_on_one_side_only": 0}
    assert drift.fits_the_log(fit, logged)
    for change in ({"floats_differing": 13, "values_differing": 13}, {"largest_float_difference": 0.24},
                   {"values_differing": 15}, {"paths_on_one_side_only": 1}, {"largest_float_difference": None}):
        assert not drift.fits_the_log({**fit, **change}, logged), change
