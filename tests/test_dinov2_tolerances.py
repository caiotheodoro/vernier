"""D130, D141, D151: the re-extraction tolerances are held to the committed observations, in both directions.

`FEATURE_ABS_TOL` and `PROBA_ABS_TOL` were provisional (D127): one runner measurement existed
for the confidences and none for the features. D130 reset them from committed reports. These
tests keep that link, through the one rule in `scripts/dinov2_observations.py` that
`make check-ci-observations` also applies (D141): a tolerance may not sit closer than
`HEADROOM_MIN` to the largest difference any committed observation shows, nor further than
`HEADROOM_MAX` from it. Adding an observation with a larger difference therefore fails here
until the tolerance is reset in a dated entry; so does loosening a tolerance with no
observation behind it. No factor and no list of observation files is written in this file.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import check_dinov2_reextraction as rex  # noqa: E402
import dinov2_observations as obs  # noqa: E402
import distill_rung1  # noqa: E402
import dinov2_kernel_experiment as kexp  # noqa: E402

_OBS = _REPO / obs.DRIFT_DIR
_GREEN_RUN = _REPO / obs.RUNS_DIR / "46551917799"
# Every file here is evidence downloaded from a CI run or written by a script, committed
# unedited. A new observation is a new line; an edited one fails. The green run's two reports
# were committed twice until D141; the copy kept is the one beside the run's provenance record,
# and the digests are the ones D130 pinned for the copy removed.
_PINNED = {
    "docs/observations/ci-runs/46551917799/dinov2-reextraction.json": "40b016fd24530c33c03890a308bf11c2cdaa42b3c6b49860b447b40058ce5eca",
    "docs/observations/ci-runs/46551917799/h6-predictions-replay.json": "c20d3f3e4dab2dfd436fe4f83027d29bed1256d8aa3a4d6e341bfbdcfc067dcf",
    # D151: the two green runs of the fifth integrated branch, as their artifacts were downloaded.
    "docs/observations/ci-runs/46605091535/dinov2-reextraction.json": "87d4448fbd37ee81356d4953d79badd6325cb2edfa1b4fe18802049ebf75dd02",
    "docs/observations/ci-runs/46605091535/h6-predictions-replay.json": "6b17cc9786a35ba7e8564da3965523a18fcd1c7d093d98fd66b29b264eed94b6",
    "docs/observations/ci-runs/46611510692/dinov2-reextraction.json": "d14e68c3b0426c1d3e2ea04be1c1bc73729446ccdcc2d64ceb6656f989ddfe0e",
    "docs/observations/ci-runs/46611510692/h6-predictions-replay.json": "cdaceaf7b6e3b12928972c6e138c1da9b351fa3efdbf8faee3d43f446a1237ad",
    "docs/observations/dinov2-reextraction/ci-run-46539793918-drift.json": "7816cc1b00a14d1e414f639e3a92a1a8d4b65764d3cc73ac2bf8d40903e81ac0",
    "docs/observations/dinov2-reextraction/freeze-machine-reextraction.json": "a55bec7be4aae0cb2eba092d3584a11aa67ebfb0a621e4e74eb70bff36a87e04",
    "docs/observations/dinov2-reextraction/kernel-experiment.json": "a2bde79650d49ff17a1a74ba59e58ef1f5e70b15695c0c8e46f99130f2cad909",
}
_GREEN_REEXTRACTION = "docs/observations/ci-runs/46551917799/dinov2-reextraction.json"
_GREEN_REPLAY = "docs/observations/ci-runs/46551917799/h6-predictions-replay.json"
_FREEZE = "docs/observations/dinov2-reextraction/freeze-machine-reextraction.json"
_DRIFT = "docs/observations/dinov2-reextraction/ci-run-46539793918-drift.json"
_KERNEL = "docs/observations/dinov2-reextraction/kernel-experiment.json"


def _load(rel: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((_REPO / rel).read_text())
    return loaded


def _reextractions() -> dict[str, dict[str, Any]]:
    return {rel: _load(rel) for rel in (_GREEN_REEXTRACTION, _FREEZE)}


def _kernel_conditions() -> dict[str, dict[str, Any]]:
    conditions: dict[str, dict[str, Any]] = _load(_KERNEL)["conditions"]
    return conditions


def _observed(kind: str) -> dict[str, float]:
    return {o.source: o.value for o in obs.of_kind(obs.collect(_REPO), kind)}


def test_the_observations_are_the_committed_bytes_and_none_is_unpinned() -> None:
    """Everything the rule reads that this file knows of is pinned, and nothing under the
    re-extraction directory is unpinned. A later run's directory under ci-runs/ is held by
    `check_ci_observations.py` to its run and commit; it is read by the rule without a line here."""
    on_disk = sorted(p.relative_to(_REPO).as_posix() for p in _OBS.iterdir())
    assert on_disk == sorted(rel for rel in _PINNED if rel.startswith(obs.DRIFT_DIR + "/"))
    read = {p.relative_to(_REPO).as_posix() for p in obs.observation_files(_REPO)}
    assert set(_PINNED) <= read
    for rel, digest in _PINNED.items():
        assert hashlib.sha256((_REPO / rel).read_bytes()).hexdigest() == digest, rel


def test_no_observation_is_committed_twice() -> None:
    """D141: the green run's reports were in two directories, byte for byte. They are in one."""
    assert obs.duplicates(_REPO) == []
    assert obs.misfiled(_REPO) == []
    assert sorted(p.name for p in _GREEN_RUN.iterdir()) == ["dinov2-reextraction.json", "h6-predictions-replay.json", "provenance.json"]


def test_a_second_copy_or_a_misfiled_run_report_is_named(tmp_path: Path) -> None:
    run = tmp_path / obs.RUNS_DIR / "7"
    other = tmp_path / obs.DRIFT_DIR
    run.mkdir(parents=True)
    other.mkdir(parents=True)
    (run / obs.REEXTRACTION).write_text("{}\n")
    assert obs.duplicates(tmp_path) == [] and obs.misfiled(tmp_path) == []
    (other / "ci-run-7-reextraction.json").write_text("{}\n")
    (other / "ci-run-7-drift.json").write_text('{"files": {}}\n')
    (dup,) = obs.duplicates(tmp_path)
    assert "ci-runs/7/dinov2-reextraction.json" in dup and "dinov2-reextraction/ci-run-7-reextraction.json" in dup
    (wrong,) = obs.misfiled(tmp_path)
    assert "ci-run-7-reextraction.json is a run's uploaded report" in wrong


def test_two_runner_cpus_and_the_freezing_machine_are_among_the_observations() -> None:
    """What the reset rests on: two different AVX-512 runner CPUs, and one machine without it."""
    drift = _load(_DRIFT)["environment"]
    green = _load(_GREEN_REEXTRACTION)["environment"]
    frozen = _load(_FREEZE)["environment"]
    assert drift["cpu_model"] != green["cpu"]["model_name"]
    assert "avx512f" in drift["cpu_simd_flags"] and green["cpu"]["flags_of_interest"]["avx512f"]
    assert not frozen["cpu"]["flags_of_interest"]["avx512f"]
    assert green["github_actions"] and not frozen["github_actions"]


def test_no_observation_changed_a_class_or_a_preprocessed_input() -> None:
    for name, report in _reextractions().items():
        assert report["preprocessed_inputs"]["frames_differing"] == [], name
        for block in report["predictions_from_fresh_features"].values():
            assert block["n_class_changed"] == 0, name
    for name, c in _kernel_conditions().items():
        assert c["replay_on_frozen_features"]["n_class_changed"] == 0, name
        if "fresh_extraction" in c:
            assert c["fresh_extraction"]["n_inputs_differing"] == 0, name
            assert c["fresh_extraction"]["n_class_changed"] == 0, name


def test_the_rule_reads_every_kind_of_committed_observation() -> None:
    """The union of what the two former checks read: the runner's reports, the kept drift report,
    the freezing machine's own run and every finished condition of the experiment."""
    features, confidences, replays = _observed("feature"), _observed("confidence"), _observed("replay")
    fresh = [name for name, c in _kernel_conditions().items() if "fresh_extraction" in c]
    assert fresh
    for name in fresh:
        assert f"{_KERNEL}#{name}" in features and f"{_KERNEL}#{name}" in confidences
    assert all(f"{_KERNEL}#{name}" in replays for name in _kernel_conditions())
    assert _GREEN_REEXTRACTION in features and _FREEZE in features
    assert any(source.startswith(f"{_DRIFT}#") for source in confidences)
    assert any(source.startswith(f"{_GREEN_REEXTRACTION}#") for source in confidences)
    assert any(source.startswith(f"{_GREEN_REPLAY}#") for source in replays)
    # The experiment ran on a subset of the frames and says so; it never enters the machine spread.
    assert all(not o.full_set for o in obs.collect(_REPO) if o.source.startswith(_KERNEL))


def test_the_tolerances_satisfy_the_one_rule() -> None:
    assert obs.check_tolerances(_REPO) == []
    assert obs.tolerances(_REPO) == {
        "FEATURE_ABS_TOL": rex.FEATURE_ABS_TOL,
        "PROBA_ABS_TOL": rex.PROBA_ABS_TOL,
        "REPLAY_ABS_TOL": rex.REPLAY_ABS_TOL,
    }


def test_the_one_rule_is_the_intersection_of_the_two_it_replaced() -> None:
    """D130's test asked for 5 to 20 times, D131's gate for 2 to 10; both had to pass."""
    assert obs.HEADROOM_MIN == max(5.0, 2.0)
    assert obs.HEADROOM_MAX == min(20.0, 10.0)
    # D130's test held the replay bound four orders above the replays, D131's gate two.
    assert obs.REPLAY_FLOOR == max(1e4, 1e2)


def _one_two_five_at_or_above(value: float) -> float:
    exponent = math.floor(math.log10(value))
    for candidate in (1.0, 2.0, 5.0, 10.0):
        if candidate * 10.0**exponent >= value * (1 - 1e-12):
            return candidate * 10.0**exponent
    raise AssertionError(value)


@pytest.mark.parametrize(("tolerance", "kind"), [("FEATURE_ABS_TOL", "feature"), ("PROBA_ABS_TOL", "confidence")])
def test_each_tolerance_is_the_tightest_round_value_the_rule_allows(tolerance: str, kind: str) -> None:
    """Neither constant can be lowered to the next value of the 1-2-5 series and still keep
    `HEADROOM_MIN` over the largest committed difference: the ratio sits near the upper factor
    because of the rounding, not because the constant was left loose."""
    top = obs.largest(obs.collect(_REPO), kind)
    assert top is not None and top.value > 0
    value = getattr(rex, tolerance)
    assert math.isclose(value, _one_two_five_at_or_above(top.value * obs.HEADROOM_MIN), rel_tol=1e-9), (tolerance, value, top)


def test_the_headroom_covers_the_step_any_machine_on_file_makes_above_the_others() -> None:
    """D151. With each machine on file left out in turn, none lies further above the largest
    difference the others show than the factor kept for a machine not yet measured. That holds
    for both kinds, on more than two machines each.

    D141 held the largest machine over the smallest to the same factor. For the features that
    ratio is over the factor on the committed reports, because one runner came closer to the
    freezing machine than any before it; the first assertion below is that this is so, and the
    entry that reopened the rule rests on it. Reports can only be added, so it stays so."""
    observed = obs.collect(_REPO)
    feature_spread = obs.machine_spread(observed, "feature")
    assert feature_spread is not None and feature_spread[0] > obs.HEADROOM_MIN
    for kind in ("feature", "confidence"):
        step = obs.record_step(observed, kind)
        spread = obs.machine_spread(observed, kind)
        assert step is not None and spread is not None and step[1] == spread[1] > 2
        assert 1.0 <= step[0] <= spread[0]
        assert step[0] < obs.HEADROOM_MIN, (kind, step)


def test_the_tolerance_set_without_a_machine_would_have_passed_that_machine() -> None:
    """D151, the same evidence read as a held-out check. Leave each machine out, set the
    tolerance from the rest as the rule does (the tightest 1-2-5 value at `HEADROOM_MIN` times
    their largest difference), and the machine left out is inside it."""
    observed = obs.collect(_REPO)
    for kind in ("feature", "confidence"):
        full = [o for o in obs.of_kind(observed, kind) if o.full_set and o.machine and o.value > 0]
        machines = sorted({o.machine for o in full})
        assert len(machines) > 2
        for left_out in machines:
            rest = max(o.value for o in full if o.machine != left_out)
            own = max(o.value for o in full if o.machine == left_out)
            assert own < _one_two_five_at_or_above(rest * obs.HEADROOM_MIN), (kind, left_out)


def _describe(observations: list[obs.Observation]) -> list[str]:
    return obs.describe(_REPO, observations)


def _synthetic(feature: float, confidences: dict[str, float], replay: float = 3e-15) -> list[obs.Observation]:
    out = [obs.Observation("feature", "f", feature, "cpu-a", True), obs.Observation("replay", "r", replay, "cpu-a", True)]
    out += [obs.Observation("confidence", f"c-{m}", v, m, True) for m, v in confidences.items()]
    return out


def test_the_rule_names_each_way_of_breaking_it() -> None:
    ok = _synthetic(5e-5, {"cpu-a": 2e-5, "cpu-b": 1.2e-5})
    assert obs.check_headroom("FEATURE_ABS_TOL", 5e-4, ok, "feature") == []
    assert obs.check_headroom("PROBA_ABS_TOL", 2e-4, ok, "confidence") == []
    assert obs.check_replay(1e-9, ok) == []
    # The bands the two former checks allowed and the one rule does not.
    (under,) = obs.check_headroom("FEATURE_ABS_TOL", 2e-4, ok, "feature")
    assert "is 4.00x" in under and "under 5x" in under
    (over,) = obs.check_headroom("FEATURE_ABS_TOL", 7.5e-4, ok, "feature")
    assert "is 15.00x" in over and "over 10x" in over
    # A machine further above the others than the headroom: the rule is reopened, not the constant moved.
    apart = _synthetic(5e-5, {"cpu-a": 2e-5, "cpu-b": 2e-6})
    (reopened,) = obs.check_headroom("PROBA_ABS_TOL", 2e-4, apart, "confidence")
    assert "of the 2 machines on file, one lies 10.00x above" in reopened and "reopened in a dated entry" in reopened
    # D151: with a third machine it is the step above the rest that refuses, not largest over smallest.
    (still,) = obs.check_headroom("PROBA_ABS_TOL", 2e-4, _synthetic(5e-5, {"cpu-a": 2e-5, "cpu-b": 3e-6, "cpu-c": 2e-6}), "confidence")
    assert "of the 3 machines on file, one lies 6.67x above" in still
    below = _synthetic(5e-5, {"cpu-a": 2e-5, "cpu-b": 1.5e-5, "cpu-c": 2e-6})
    assert obs.check_headroom("PROBA_ABS_TOL", 2e-4, below, "confidence") == []
    spread, step = obs.machine_spread(below, "confidence"), obs.record_step(below, "confidence")
    assert spread is not None and step is not None and spread[1] == step[1] == 3
    assert math.isclose(spread[0], 10.0) and math.isclose(step[0], 4 / 3)
    # ... and what D141 refused is still said, in the line the gate prints.
    (line,) = [text for text in _describe(below) if text.startswith("PROBA_ABS_TOL")]
    assert "largest over smallest 10x, over the 5x D141 held it to, printed and no longer refused" in line
    assert obs.check_headroom("PROBA_ABS_TOL", 2e-4, [], "confidence") == ["PROBA_ABS_TOL = 0.0002 rests on no committed measurement"]
    (zero,) = obs.check_headroom("FEATURE_ABS_TOL", 5e-4, _synthetic(0.0, {}), "feature")
    assert "a tolerance cannot be set from it" in zero
    # The replay bound, from both sides.
    (near,) = obs.check_replay(1e-9, _synthetic(5e-5, {"cpu-a": 2e-5}, replay=2e-13))
    assert "D129 is to be reopened" in near
    (wide,) = obs.check_replay(1e-9, _synthetic(5e-5, {"cpu-a": 5e-8}))
    assert "would pass a re-extraction" in wide


def test_the_confidence_tolerance_is_far_below_the_nearest_class_boundary() -> None:
    gaps = _load(_FREEZE)["smallest_top2_probability_gap_on_frozen_features"]
    assert rex.PROBA_ABS_TOL * 50 < min(gaps.values())


def test_the_replay_bound_is_far_above_every_replay_seen_and_far_below_every_backbone_drift() -> None:
    """D129 set 1e-9 without a recorded maximum. There is one now, and the bound keeps its place."""
    replays = _observed("replay")
    assert max(replays.values()) * obs.REPLAY_FLOOR < rex.REPLAY_ABS_TOL
    backbone = [v for v in _observed("confidence").values() if v > 0]
    assert rex.REPLAY_ABS_TOL * obs.REPLAY_CEILING < min(backbone)


def test_fixed_precision_would_not_have_made_the_files_byte_identical_on_the_runner() -> None:
    """The design not taken, on the runner's own numbers: rounding the stored confidences to
    any number of decimals from four up still changes a value, and so does two."""
    report = _load(_GREEN_REEXTRACTION)
    changed = {
        d: sum(b["n_confidence_changed_if_rounded_to_decimals"][str(d)] for b in report["predictions_from_fresh_features"].values())
        for d in range(1, 16)
    }
    assert all(changed[d] > 0 for d in range(4, 16))
    assert changed[2] > 0


# --- the controlled experiment -----------------------------------------------------------------


def test_the_experiment_holds_inputs_fixed_and_varies_one_factor_per_condition() -> None:
    report = _load(_KERNEL)
    assert report["frozen_features"]["sha256"] == distill_rung1.FROZEN_FEATURES_SHA256
    for name, c in report["conditions"].items():
        factor, env = kexp.CONDITIONS[name]
        assert c["factor"] == factor and c["environment_added"] == env


def test_what_the_experiment_showed() -> None:
    """D130's reading, held to the artifact. The thread count alone left every extracted
    feature bit-identical; lowering torch's instruction sets alone, on identical inputs and
    the freezing machine's thread count, left none, by an amount within one order of the
    runner's; the float64 replay moved in its last digits when numpy's BLAS kernel family was
    changed and in no other condition; an unchanged environment reproduced the frozen
    features exactly."""
    c = _kernel_conditions()
    report = _load(_KERNEL)
    assert set(c) <= set(report["conditions_requested"]) <= set(kexp.CONDITIONS)
    runner = _load(_GREEN_REEXTRACTION)
    frozen_env = _load(_FREEZE)["environment"]
    assert c["threads_2"]["torch_num_threads"] == runner["environment"]["torch_num_threads"]
    lowered = c["all_torch_isa_lowered"]
    assert lowered["torch_num_threads"] == frozen_env["torch_num_threads"]
    assert lowered["fresh_extraction"]["n_frames_bit_identical"] == 0
    for field, runner_field in (("max_abs_feature_diff", "max_abs_diff"), ("mean_abs_feature_diff", "mean_abs_diff")):
        ratio = lowered["fresh_extraction"][field] / runner["features"][runner_field]
        assert 0.1 < ratio < 10, (field, ratio)
    runner_replay = max(v for source, v in _observed("replay").items() if source.startswith(f"{_GREEN_REPLAY}#"))
    blas = c["numpy_openblas_nehalem"]["replay_on_frozen_features"]
    assert blas["n_confidence_bit_identical"] < blas["n_confidences"]
    assert 0.1 < blas["max_abs_confidence_diff"] / runner_replay < 10
    assert c["numpy_no_avx2_fma"]["replay_on_frozen_features"]["max_abs_confidence_diff"] == 0.0
    for name, condition in c.items():
        replay = condition["replay_on_frozen_features"]
        if "OPENBLAS_CORETYPE" not in condition["environment_added"]:
            assert replay["n_confidence_bit_identical"] == replay["n_confidences"], name
        if condition["factor"] in ("threads", "none"):
            fresh = condition["fresh_extraction"]
            assert fresh["n_frames_bit_identical"] == fresh["n_frames"] > 0, name
            assert fresh["max_abs_feature_diff"] == 0.0, name


def test_summarise_restricts_to_the_frames_extracted() -> None:
    frozen = {"a": [1.0, 2.0], "b": [3.0, 4.0]}
    payload = {
        "replay": {"blk": [{"frame_id": "a", "probe_hands_visible": True, "probe_max_proba": 0.9}]},
    }
    committed = {"blk": [{"frame_id": "a", "probe_hands_visible": True, "probe_max_proba": 0.9}]}
    out = kexp.summarise(payload, frozen, {"a": "x", "b": "y"}, {"blk": ["a"]}, committed)
    assert out == {
        "replay_on_frozen_features": {
            "n_class_changed": 0,
            "n_confidences": 1,
            "n_confidence_bit_identical": 1,
            "max_abs_confidence_diff": 0.0,
        }
    }


def test_no_condition_sets_a_variable_another_leaves_in_the_parent_environment() -> None:
    """A child gets the parent's environment minus every varied variable, plus its own."""
    assert set(kexp._VARIED) == {k for _, env in kexp.CONDITIONS.values() for k in env}
    assert kexp.CONDITIONS["as_is"][1] == {} and kexp.CONDITIONS["as_is_again"][1] == {}
