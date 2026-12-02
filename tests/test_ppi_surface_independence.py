"""D165: what the two simulated blocks of `data/ppi_coverage_surface_posthoc.json` owe to the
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
import ppi_surface_kernel_experiment as ke  # noqa: E402

_REPORT = _ROOT / "docs" / "observations" / "ppi-surface" / "independence-audit.json"
_DRIFT_REPORT = _ROOT / "docs" / "observations" / "ppi-surface" / "drift-reconstruction.json"


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    out: dict[str, Any] = json.loads(_REPORT.read_text())
    return out


@pytest.fixture(scope="module")
def drift_report() -> dict[str, Any]:
    out: dict[str, Any] = json.loads(_DRIFT_REPORT.read_text())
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
    for block, full in ((report, True), (small, False)):
        assert block["summary"] == audit.summarise(block["conditions"], full=full)
        for name, row in block["conditions"].items():
            # every stage is in every row: a report from before a stage existed does not pass
            for stage in ("libm_probe", "library_inputs", "draws", "estimates", "targets", "comparisons", "rounding"):
                assert stage in row, (name, stage)
            assert row["targets"]["n"] > 0 and len(row["targets"]["sha256"]) == 64
    assert small["replicates"] == {"two_row_surface": audit.SMALL_REPLICATES[0], "rater_error": audit.SMALL_REPLICATES[1]}
    assert sorted(small["conditions"]) == sorted(audit.MACHINE_CONDITIONS)
    assert report["conditions_requested"] == list(audit.FULL_BY_DEFAULT)
    for name, row in {**report["conditions"], **small["conditions"]}.items():
        assert row["varies"] == audit.CONDITIONS[name][0] and row["environment_added"] == audit.CONDITIONS[name][1]


def test_the_reports_were_written_by_the_committed_scripts(report: dict[str, Any], drift_report: dict[str, Any]) -> None:
    """The first committed report of this audit was written one edit before the script that was
    committed with it and lacked a stage (D161). Each report now carries the digest of the script
    that wrote it; an edit to a script without a rerun fails here. Decision numbers are
    normalised out of the digest (an integration renumbers them; nothing computed changes)."""
    for rep, module in ((report, audit), (drift_report, drift)):
        path = Path(str(module.__file__)).resolve()
        assert rep["written_by"] == {
            "script": str(path.relative_to(_ROOT)),
            "sha256_with_decision_numbers_normalised": audit.script_digest(path),
        }


def test_the_script_digest_ignores_decision_numbers_and_nothing_else(tmp_path: Path) -> None:
    a, b, c = tmp_path / "a.py", tmp_path / "b.py", tmp_path / "c.py"
    a.write_text("x = 1  # D165\n")
    b.write_text("x = 1  # D166\n")
    c.write_text("x = 2  # D165\n")
    assert audit.script_digest(a) == audit.script_digest(b) != audit.script_digest(c)


def test_the_report_is_of_the_committed_artifact(report: dict[str, Any]) -> None:
    """A report taken on another generator or other inputs says nothing about this file."""
    committed = hashlib.sha256((_ROOT / audit.ARTIFACT).read_bytes()).hexdigest()
    assert report["committed_artifact_sha256"] == committed
    assert report["conditions"]["as_is"]["artifact_sha256"] == committed
    assert report["summary"]["machine_artifact_equals_committed"] is True


def test_what_the_report_found(report: dict[str, Any]) -> None:
    """The statements D165 makes from the report, each held to it."""
    for block in (report["summary"], report["small_replicates"]["summary"]):
        assert block["n_conditions_failed"] == 0
        # the C library was really made to round differently in some condition ...
        assert block["machine_conditions_in_which_libm_rounds_differently_from_the_first"]
        # ... and no stage moved in any machine condition
        for stage in ("library_inputs", "draws", "estimates", "targets", "simulated_blocks", "artifact"):
            assert block[f"machine_{stage}_distinct"] == 1, stage
        assert block["comparisons_at_exact_equality"] == 0
    full = report["summary"]
    assert set(full["machine_conditions"]) == {"as_is", "all_lowered"}
    assert set(full["perturbed_conditions"]) == set(audit.FULL_BY_DEFAULT) - {"as_is", "all_lowered"}
    assert full["perturbed_conditions_refused_by_the_generator"] == []
    # the perturbation reached the comparisons in every perturbed build: the value each interval
    # is asked to cover, or the critical value, is a different double ...
    assert full["perturbed_conditions_with_targets_changed"] == full["perturbed_conditions"]
    for name in full["perturbed_conditions"]:
        against = report["conditions"][name]["against_first_condition"]
        assert against["library_inputs_identical"] is True  # the library's own values are recorded before the nudge
        assert against["targets_identical"] is False, name
        assert report["conditions"][name]["targets"]["n"] == report["conditions"]["as_is"]["targets"]["n"]
    # ... and nothing moved: not a draw, not an estimate, not a written digit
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
        assert here["targets"] == committed["targets"], "same library inputs, different values to cover"
    assert here["targets"]["n"] == committed["targets"]["n"]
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


def test_the_drift_report_is_its_conditions_and_the_log(drift_report: dict[str, Any]) -> None:
    """The report is held to itself, to the committed log excerpt and to the rule; the machine
    that runs this test computes nothing here (the kernel families a CPU runs differ)."""
    assert drift_report["schema"] == drift.SCHEMA
    logged = drift.logged_difference()
    assert drift_report["logged"] == logged
    conditions, summary = drift_report["conditions"], drift_report["summary"]
    assert summary["n_conditions"] == len(conditions) and summary["n_conditions_failed"] == 0
    assert "as_is" in conditions
    for name, c in conditions.items():
        diff = c["difference_from_the_file_d143_committed"]
        assert c["fits_the_log_line"] == drift.fits_the_log(diff, logged), name
        assert len(c["differing_values"]) == diff["values_differing"], name
    fitting = sorted(n for n, c in conditions.items() if c["fits_the_log_line"])
    assert summary["conditions_fitting_the_log_line"] == fitting
    assert summary["conditions_reproducing_d143s_file"] == sorted(
        n for n, c in conditions.items() if c["difference_from_the_file_d143_committed"]["values_differing"] == 0
    )
    assert summary["conditions_differing_without_fitting"] == sorted(
        n for n, c in conditions.items()
        if c["difference_from_the_file_d143_committed"]["values_differing"] and not c["fits_the_log_line"]
    )
    by_set = {n for names in summary["conditions_by_differing_set"].values() for n in names}
    assert by_set == set(conditions)


def test_what_the_drift_report_found(drift_report: dict[str, Any]) -> None:
    """The statements D165 makes from the report. A negative result, held as one: a rerun that
    finds a fitting condition, or is given an emulator, fails here and the entry is rewritten."""
    summary = drift_report["summary"]
    # no emulated CPU: every condition is this machine's own, which has no AVX-512
    assert summary["conditions_on_an_emulated_cpu"] == [] and drift_report["emulators"] == {}
    assert all(c["cpu"] == "this machine's" for c in drift_report["conditions"].values())
    assert drift_report["environment"]["flags_of_interest"]["avx512f"] is False
    assert "SkylakeX" not in summary["conditions_by_kernel_family_loaded"]
    # D143's file is reproduced as the machine is; some kernel family moves it; none fits the line
    assert "as_is" in summary["conditions_reproducing_d143s_file"]
    assert summary["conditions_differing_without_fitting"] != []
    assert summary["conditions_fitting_the_log_line"] == []
    assert summary["keys_differing"] == ["common_rate_attaining_it"]
    assert summary["every_difference_is_a_rate_and_its_mirror"] is True


def test_the_emulator_route_runs_a_prefixed_command() -> None:
    """`env` as the "emulator": a prefix that presents the same CPU. This shows that the plan
    names the conditions and that a prefixed child runs and returns a block. It is no evidence
    about any other CPU; no instruction-set emulator has been run by this repository."""
    rows = drift.plan([("same_cpu", ["/usr/bin/env"])], ["Haswell"], ["1"])
    emulated = [r for r in rows if r["emulator"]]
    assert [r["name"] for r in emulated] == ["same_cpu_threads_1", "same_cpu_openblas_haswell_threads_1"]
    assert emulated[1]["environment_added"] == {"OPENBLAS_CORETYPE": "Haswell", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
    assert emulated[0]["cpu"] == "emulated: env" and all(r["emulator"] is None for r in rows if r not in emulated)
    result = drift.run(emulated[0]["environment_added"], ["env"])
    assert "error" not in result, result
    rates = [k for k in ke._leaves(result["block"]) if k.endswith(".common_rate_attaining_it")]
    assert len(rates) == json.loads(_DRIFT_REPORT.read_text())["rate_keys_in_the_block"]


# ── a GitHub runner's records (D166) ─────────────────────────────────────────────────────────

_RUNNER_DRIFT = _ROOT / "docs" / "observations" / "ppi-surface" / "ci-run-46835168854-drift-reconstruction.json"
_RUNNER_STAGES = sorted((_ROOT / "docs" / "observations" / "ppi-surface").glob("ci-run-*-stages.json"))


def test_the_runner_drift_record_is_the_committed_scripts_and_fits_the_logged_line(drift_report: dict[str, Any]) -> None:
    """The statements D166 makes from the record one GitHub runner uploaded, each held to it.
    The record is as uploaded; it was written on the runner by the script whose digest it carries."""
    rec: dict[str, Any] = json.loads(_RUNNER_DRIFT.read_text())
    assert rec["written_by"] == drift_report["written_by"] and rec["schema"] == drift.SCHEMA
    env = rec["environment"]
    assert env["github_actions"] is True and env["github_run_id"] == "46835168854"
    assert env["flags_of_interest"]["avx512f"] is True
    assert rec["logged"] == drift.logged_difference() and rec["d143_commit"] == ke.D143_COMMIT
    summary = rec["summary"]
    assert summary["n_conditions_failed"] == 0 and summary["conditions_on_an_emulated_cpu"] == []
    # the runner as it was loads the kernel family the committed machine cannot, and fits the line
    assert summary["conditions_by_kernel_family_loaded"]["SkylakeX"] == ["as_is", "openblas_skylakex"]
    assert summary["conditions_fitting_the_log_line"] == ["as_is", "openblas_nehalem", "openblas_skylakex"]
    assert summary["n_distinct_differing_sets_among_those"] == 2
    assert summary["conditions_reproducing_d143s_file"] == []
    assert summary["keys_differing"] == ["common_rate_attaining_it"]
    assert summary["every_difference_is_a_rate_and_its_mirror"] is True
    # the summary is its conditions: the fit is recomputed from each condition's own difference
    for name, c in rec["conditions"].items():
        assert c["cpu"] == "this machine's"
        assert c["fits_the_log_line"] == drift.fits_the_log(c["difference_from_the_file_d143_committed"], rec["logged"]), name
        assert (name in summary["conditions_fitting_the_log_line"]) == c["fits_the_log_line"]
        assert c["differing_set_sha256"] == ke._digest(c["differing_values"])
    assert rec["conditions"]["as_is"]["differing_set_sha256"] == rec["conditions"]["openblas_skylakex"]["differing_set_sha256"]


def test_the_runner_stage_records_agree_with_the_committed_report_at_every_stage_but_the_probe(report: dict[str, Any]) -> None:
    """Two runners, two CPUs with wider vectors: the C library's probe differs from the committed
    machine's, and no stage of the small build does. Observation on two machines, nothing more."""
    assert [p.name for p in _RUNNER_STAGES] == ["ci-run-46833007091-stages.json", "ci-run-46835168854-stages.json"]
    cpus = set()
    for path in _RUNNER_STAGES:
        rec: dict[str, Any] = json.loads(path.read_text())
        assert rec["written_by"] == report["written_by"] == rec["committed_report_written_by"]
        assert rec["environment"]["github_run_id"] in path.name and rec["environment"]["flags_of_interest"]["avx512f"] is True
        assert rec["committed_artifact_sha256"] == report["committed_artifact_sha256"]
        against = rec["against_the_committed_report"]
        assert against.pop("libm_probe_identical") is False
        assert against and all(against.values()), against
        assert rec["library_inputs_against_the_committed_report"]["bounds_differing"] == 0
        cpus.add(rec["environment"]["cpu_model"])
    assert len(cpus) == 2
