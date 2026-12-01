"""D130: the re-extraction tolerances are held to the committed observations, in both directions.

`FEATURE_ABS_TOL` and `PROBA_ABS_TOL` were provisional (D127): one runner measurement existed
for the confidences and none for the features. D130 resets them from the reports committed
under `docs/observations/dinov2-reextraction/`. These tests keep that link: a tolerance may
not sit closer than `_MIN_HEADROOM` to the largest difference any committed observation
shows, nor further than `_MAX_HEADROOM` from it. Adding an observation with a larger
difference therefore fails here until the tolerance is reset in a dated entry; so does
loosening a tolerance with no observation behind it.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import check_dinov2_reextraction as rex  # noqa: E402
import distill_rung1  # noqa: E402
import dinov2_kernel_experiment as kexp  # noqa: E402

_OBS = _REPO / "docs/observations/dinov2-reextraction"
# Every file here is evidence downloaded from a CI run or written by a script, committed
# unedited. A new observation is a new line; an edited one fails.
_PINNED = {
    "ci-run-46539793918-drift.json": "7816cc1b00a14d1e414f639e3a92a1a8d4b65764d3cc73ac2bf8d40903e81ac0",
    "ci-run-46551917799-reextraction.json": "40b016fd24530c33c03890a308bf11c2cdaa42b3c6b49860b447b40058ce5eca",
    "ci-run-46551917799-replay.json": "c20d3f3e4dab2dfd436fe4f83027d29bed1256d8aa3a4d6e341bfbdcfc067dcf",
    "freeze-machine-reextraction.json": "a55bec7be4aae0cb2eba092d3584a11aa67ebfb0a621e4e74eb70bff36a87e04",
    "kernel-experiment.json": "a2bde79650d49ff17a1a74ba59e58ef1f5e70b15695c0c8e46f99130f2cad909",
}
_MIN_HEADROOM = 5.0
_MAX_HEADROOM = 20.0


def _load(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((_OBS / name).read_text())
    return loaded


def _reextractions() -> dict[str, dict[str, Any]]:
    return {name: _load(name) for name in _PINNED if name.endswith("-reextraction.json")}


def _kernel_conditions() -> dict[str, dict[str, Any]]:
    conditions: dict[str, dict[str, Any]] = _load("kernel-experiment.json")["conditions"]
    return conditions


def observed_feature_diffs() -> dict[str, float]:
    out = {name: float(r["features"]["max_abs_diff"]) for name, r in _reextractions().items()}
    for name, c in _kernel_conditions().items():
        if "fresh_extraction" in c:
            out[f"kernel-experiment:{name}"] = float(c["fresh_extraction"]["max_abs_feature_diff"])
    return out


def observed_confidence_diffs() -> dict[str, float]:
    out = {
        name: max(float(b["max_abs_confidence_diff"]) for b in r["predictions_from_fresh_features"].values())
        for name, r in _reextractions().items()
    }
    (size,) = [f["size"] for f in _load("ci-run-46539793918-drift.json")["files"].values()]
    out["ci-run-46539793918-drift.json"] = float(size["largest_float_difference"])
    for name, c in _kernel_conditions().items():
        if "fresh_extraction" in c:
            out[f"kernel-experiment:{name}"] = float(c["fresh_extraction"]["max_abs_confidence_diff"])
    return out


def observed_replay_diffs() -> dict[str, float]:
    # The freeze-machine report predates D129 and has no replay block; there it was exact.
    out = {
        name: max(float(b["max_abs_confidence_diff"]) for b in r["predictions_from_frozen_features"].values())
        for name, r in _reextractions().items()
        if "predictions_from_frozen_features" in r
    }
    replay = _load("ci-run-46551917799-replay.json")
    out["ci-run-46551917799-replay.json"] = max(
        float(b["max_abs_confidence_diff"]) for b in replay["predictions_from_frozen_features"].values()
    )
    for name, c in _kernel_conditions().items():
        out[f"kernel-experiment:{name}"] = float(c["replay_on_frozen_features"]["max_abs_confidence_diff"])
    return out


def test_the_observations_are_the_committed_bytes_and_none_is_unpinned() -> None:
    on_disk = sorted(p.name for p in _OBS.iterdir())
    assert on_disk == sorted(_PINNED)
    for name, digest in _PINNED.items():
        assert hashlib.sha256((_OBS / name).read_bytes()).hexdigest() == digest, name


def test_two_runner_cpus_and_the_freezing_machine_are_among_the_observations() -> None:
    """What the reset rests on: two different AVX-512 runner CPUs, and one machine without it."""
    drift = _load("ci-run-46539793918-drift.json")["environment"]
    green = _load("ci-run-46551917799-reextraction.json")["environment"]
    frozen = _load("freeze-machine-reextraction.json")["environment"]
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


@pytest.mark.parametrize(
    ("tolerance", "observed"),
    [("FEATURE_ABS_TOL", observed_feature_diffs), ("PROBA_ABS_TOL", observed_confidence_diffs)],
)
def test_each_tolerance_is_within_a_stated_factor_of_the_largest_committed_observation(
    tolerance: str, observed: Any
) -> None:
    largest = max(observed().values())
    value = getattr(rex, tolerance)
    assert largest > 0
    assert largest * _MIN_HEADROOM <= value <= largest * _MAX_HEADROOM, (tolerance, value, largest)


def test_the_confidence_tolerance_is_far_below_the_nearest_class_boundary() -> None:
    gaps = _load("freeze-machine-reextraction.json")["smallest_top2_probability_gap_on_frozen_features"]
    assert rex.PROBA_ABS_TOL * 50 < min(gaps.values())


def test_the_replay_bound_is_far_above_every_replay_seen_and_far_below_every_backbone_drift() -> None:
    """D129 set 1e-9 without a recorded maximum. There is one now, and the bound keeps its place."""
    replays = observed_replay_diffs()
    assert max(replays.values()) * 1e4 < rex.REPLAY_ABS_TOL
    backbone = [v for v in observed_confidence_diffs().values() if v > 0]
    assert rex.REPLAY_ABS_TOL * 1e2 < min(backbone)


def test_fixed_precision_would_not_have_made_the_files_byte_identical_on_the_runner() -> None:
    """The design not taken, on the runner's own numbers: rounding the stored confidences to
    any number of decimals from four up still changes a value, and so does two."""
    report = _load("ci-run-46551917799-reextraction.json")
    changed = {
        d: sum(b["n_confidence_changed_if_rounded_to_decimals"][str(d)] for b in report["predictions_from_fresh_features"].values())
        for d in range(1, 16)
    }
    assert all(changed[d] > 0 for d in range(4, 16))
    assert changed[2] > 0


# --- the controlled experiment -----------------------------------------------------------------


def test_the_experiment_holds_inputs_fixed_and_varies_one_factor_per_condition() -> None:
    report = _load("kernel-experiment.json")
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
    report = _load("kernel-experiment.json")
    assert set(c) <= set(report["conditions_requested"]) <= set(kexp.CONDITIONS)
    runner = _load("ci-run-46551917799-reextraction.json")
    frozen_env = _load("freeze-machine-reextraction.json")["environment"]
    assert c["threads_2"]["torch_num_threads"] == runner["environment"]["torch_num_threads"]
    lowered = c["all_torch_isa_lowered"]
    assert lowered["torch_num_threads"] == frozen_env["torch_num_threads"]
    assert lowered["fresh_extraction"]["n_frames_bit_identical"] == 0
    for field, runner_field in (("max_abs_feature_diff", "max_abs_diff"), ("mean_abs_feature_diff", "mean_abs_diff")):
        ratio = lowered["fresh_extraction"][field] / runner["features"][runner_field]
        assert 0.1 < ratio < 10, (field, ratio)
    runner_replay = max(observed_replay_diffs()[n] for n in ("ci-run-46551917799-replay.json",))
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
