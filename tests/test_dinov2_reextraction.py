"""D127: the prediction files are derived from committed, pinned DINOv2 features, and the
re-extraction check compares numerically, with classes and preprocessed inputs exact.

Nothing here touches the network: the backbone is never loaded. The pure halves are tested on
the committed files, perturbed the way a different CPU perturbs them and then further.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import check_deterministic_artifacts as det  # noqa: E402
import check_dinov2_reextraction as rex  # noqa: E402
import distill_rung1  # noqa: E402
import h6_a8_audit  # noqa: E402


@pytest.fixture(autouse=True)
def _in_repo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(_REPO)


@pytest.fixture(scope="module")
def frozen_file() -> dict[str, Any]:
    payload: dict[str, Any] = json.loads((_REPO / distill_rung1.FROZEN_FEATURES_PATH).read_text())
    return payload


@pytest.fixture(scope="module")
def blocks() -> dict[str, list[str]]:
    import os

    here = os.getcwd()
    os.chdir(_REPO)
    try:
        return rex.needed_frames()
    finally:
        os.chdir(here)


@pytest.fixture(scope="module")
def committed() -> dict[str, list[dict[str, Any]]]:
    import os

    here = os.getcwd()
    os.chdir(_REPO)
    try:
        return rex.committed_rows()
    finally:
        os.chdir(here)


def _perturbed(features: dict[str, list[float]], scale: float, seed: int = 7) -> dict[str, list[float]]:
    rng = random.Random(seed)
    return {fid: [v + rng.uniform(-scale, scale) for v in values] for fid, values in features.items()}


def _report(frozen_file: dict[str, Any], blocks: dict[str, list[str]], committed: dict[str, list[dict[str, Any]]],
            fresh: dict[str, list[float]], inputs: dict[str, str] | None = None) -> dict[str, Any]:
    return rex.build_report(
        frozen_file["features"], frozen_file["input_sha256"], fresh,
        frozen_file["input_sha256"] if inputs is None else inputs, blocks, committed,
    )


# --- the committed frozen file -------------------------------------------------------------------


def test_frozen_features_are_the_pinned_bytes() -> None:
    digest = hashlib.sha256((_REPO / distill_rung1.FROZEN_FEATURES_PATH).read_bytes()).hexdigest()
    assert digest == distill_rung1.FROZEN_FEATURES_SHA256


def test_frozen_features_cover_exactly_the_frames_the_predictions_cover(
    frozen_file: dict[str, Any], blocks: dict[str, list[str]]
) -> None:
    ids = rex.all_frame_ids(blocks)
    assert sorted(frozen_file["features"]) == ids
    assert sorted(frozen_file["input_sha256"]) == ids
    assert frozen_file["n_frames"] == len(ids)
    assert {len(v) for v in frozen_file["features"].values()} == {frozen_file["dim"]}
    assert frozen_file["backbone"] == distill_rung1._BACKBONE


def test_frozen_file_is_exactly_what_the_freeze_would_render(frozen_file: dict[str, Any]) -> None:
    text = rex.render_frozen(frozen_file["features"], frozen_file["input_sha256"])
    assert text == (_REPO / distill_rung1.FROZEN_FEATURES_PATH).read_text()


def test_frozen_file_stores_no_label(frozen_file: dict[str, Any]) -> None:
    assert set(frozen_file) == {"format", "what", "backbone", "dim", "n_frames", "input_sha256", "features"}
    text = (_REPO / distill_rung1.FROZEN_FEATURES_PATH).read_text()
    for field in ("hands_visible", "manipulation", "rater"):
        assert field not in text


def test_frozen_features_reproduce_both_committed_prediction_files(
    frozen_file: dict[str, Any], blocks: dict[str, list[str]], committed: dict[str, list[dict[str, Any]]]
) -> None:
    """The reason these features, and no others, are the frozen ones. Classes exactly; the
    confidences exactly on the machine that froze them and within D129's bound on any other
    (GitHub's runner differed in the last digits, run 46548351427)."""
    replay = rex.predictions_from(frozen_file["features"], blocks)
    for name in blocks:
        out = rex.compare_predictions(committed[name], replay[name])
        assert out["n_class_changed"] == 0
        assert out["max_abs_confidence_diff"] <= rex.REPLAY_ABS_TOL


def test_the_replay_bound_is_far_below_the_drift_a_fresh_extraction_showed() -> None:
    """D129: 1e-9 sits between last-digit arithmetic and the runner's backbone drift (D126)."""
    drift = json.loads((_REPO / "docs/observations/dinov2-reextraction/ci-run-46539793918-drift.json").read_text())
    (size,) = [f["size"] for f in drift["files"].values()]
    assert rex.REPLAY_ABS_TOL == 1e-9
    assert rex.REPLAY_ABS_TOL * 1e4 < size["largest_float_difference"] < rex.PROBA_ABS_TOL


def test_a_replay_that_moves_a_confidence_past_the_bound_or_flips_a_class_fails(
    frozen_file: dict[str, Any], blocks: dict[str, list[str]], committed: dict[str, list[dict[str, Any]]]
) -> None:
    name = sorted(blocks)[0]
    first = committed[name][0]
    for change in (
        {"probe_max_proba": first["probe_max_proba"] - 1e-8},
        {"probe_hands_visible": (first["probe_hands_visible"] + 1) % 3},
    ):
        moved = {k: [dict(r) for r in rows] for k, rows in committed.items()}
        moved[name][0].update(change)
        report = _report(frozen_file, blocks, moved, frozen_file["features"])
        assert report["verdict"] == "fail"
        assert any("on the frozen features" in f for f in report["failures"])


def test_generators_read_the_frozen_features_and_never_the_backbone() -> None:
    for script in ("h6_a8_audit.py", "h6_all_labels_posthoc.py"):
        source = (_REPO / "scripts" / script).read_text()
        assert "load_frozen_features" in source, script
        assert "_extract_features" not in source and "_embed_frames" not in source, script


# --- loading refuses what it should --------------------------------------------------------------


def test_an_edited_frozen_file_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(distill_rung1, "FROZEN_FEATURES_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="edited or regenerated without re-pinning"):
        distill_rung1.load_frozen_features([])


def test_a_missing_frozen_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="committed input"):
        distill_rung1.load_frozen_features([], path=tmp_path / "absent.json")


def test_a_frame_the_frozen_file_lacks_is_refused() -> None:
    with pytest.raises(KeyError, match="lacks 1 of the 1 frames"):
        distill_rung1.load_frozen_features(["not-a-frame"])


def test_features_of_another_backbone_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "other.json"
    path.write_text(json.dumps({"backbone": "facebook/dinov2-base", "features": {}}))
    with pytest.raises(ValueError, match="not facebook/dinov2-small"):
        distill_rung1.load_frozen_features([], path=path)


# --- rendering -----------------------------------------------------------------------------------


def test_render_is_sorted_one_frame_per_line_and_round_trips() -> None:
    features = {"b": [0.1, -2.5], "a": [1e-7, 3.0]}
    digests = {"b": "bb", "a": "aa"}
    text = rex.render_frozen(features, digests)
    assert text == rex.render_frozen(dict(sorted(features.items())), digests)
    parsed = json.loads(text)
    assert parsed["features"] == features and parsed["input_sha256"] == digests
    assert parsed["n_frames"] == 2 and parsed["dim"] == 2
    assert text.index('"a": [') < text.index('"b": [')
    assert sum(1 for line in text.splitlines() if line.startswith('    "a": ')) == 2


def test_render_refuses_inconsistent_inputs() -> None:
    with pytest.raises(ValueError, match="same frames"):
        rex.render_frozen({"a": [1.0]}, {"b": "bb"})
    with pytest.raises(ValueError, match="inconsistent dimensions"):
        rex.render_frozen({"a": [1.0], "b": [1.0, 2.0]}, {"a": "aa", "b": "bb"})


# --- comparison ----------------------------------------------------------------------------------


def test_compare_features_counts_what_differs() -> None:
    frozen = {"a": [1.0, 2.0], "b": [3.0, 4.0]}
    assert rex.compare_features(frozen, frozen)["n_frames_bit_identical"] == 2
    out = rex.compare_features(frozen, {"a": [1.0, 2.0], "b": [3.0, 4.5]})
    assert out["n_frames_bit_identical"] == 1 and out["n_values_differing"] == 1
    assert out["max_abs_diff"] == 0.5 and out["frame_with_max_abs_diff"] == "b"
    assert out["mean_abs_diff"] == 0.125
    with pytest.raises(ValueError, match="same frames"):
        rex.compare_features(frozen, {"a": [1.0, 2.0]})


def test_compare_predictions_sees_a_class_change_and_what_rounding_would_have_changed() -> None:
    committed = [
        {"frame_id": "a", "probe_hands_visible": 1, "probe_max_proba": 0.75},
        {"frame_id": "b", "probe_hands_visible": 2, "probe_max_proba": 0.1249996},
    ]
    fresh = [
        {"frame_id": "a", "probe_hands_visible": 0, "probe_max_proba": 0.75},
        {"frame_id": "b", "probe_hands_visible": 2, "probe_max_proba": 0.1250004},
    ]
    out = rex.compare_predictions(committed, fresh)
    assert out["n_class_changed"] == 1 and out["frames_with_class_changed"] == ["a"]
    assert out["n_confidence_bit_identical"] == 1
    assert out["max_abs_confidence_diff"] == pytest.approx(8e-7)
    rounded = out["n_confidence_changed_if_rounded_to_decimals"]
    # A difference far below the last kept digit still changes it when it straddles a boundary.
    assert rounded["2"] == 1 and rounded["3"] == 0 and rounded["4"] == 0 and rounded["7"] == 1
    with pytest.raises(ValueError, match="same frames"):
        rex.compare_predictions(committed, list(reversed(fresh)))


# --- the verdict, on the committed files ---------------------------------------------------------


def test_identical_reextraction_passes(
    frozen_file: dict[str, Any], blocks: dict[str, list[str]], committed: dict[str, list[dict[str, Any]]]
) -> None:
    report = _report(frozen_file, blocks, committed, frozen_file["features"])
    assert report["verdict"] == "pass" and report["failures"] == []
    assert report["features"]["n_frames_bit_identical"] == frozen_file["n_frames"]
    assert set(report["frozen_features_reproduce_committed_predictions_exactly"]) == set(blocks)
    for key in ("predictions_from_fresh_features", "predictions_from_frozen_features"):
        for block in report[key].values():
            assert block["n_class_changed"] == 0
            assert block["max_abs_confidence_diff"] <= rex.REPLAY_ABS_TOL


def test_reextraction_within_tolerance_passes_and_is_not_bit_identical(
    frozen_file: dict[str, Any], blocks: dict[str, list[str]], committed: dict[str, list[dict[str, Any]]]
) -> None:
    fresh = _perturbed(frozen_file["features"], rex.FEATURE_ABS_TOL / 100)
    report = _report(frozen_file, blocks, committed, fresh)
    assert report["verdict"] == "pass", report["failures"]
    assert report["features"]["n_frames_bit_identical"] == 0
    assert 0 < report["features"]["max_abs_diff"] <= rex.FEATURE_ABS_TOL


def test_reextraction_beyond_the_feature_tolerance_fails(
    frozen_file: dict[str, Any], blocks: dict[str, list[str]], committed: dict[str, list[dict[str, Any]]]
) -> None:
    fresh = {fid: list(values) for fid, values in frozen_file["features"].items()}
    first = sorted(fresh)[0]
    fresh[first][0] += rex.FEATURE_ABS_TOL * 2
    report = _report(frozen_file, blocks, committed, fresh)
    assert report["verdict"] == "fail"
    assert any("a feature differs by" in failure for failure in report["failures"])


def test_a_changed_class_fails_whatever_the_tolerances(
    frozen_file: dict[str, Any], blocks: dict[str, list[str]], committed: dict[str, list[dict[str, Any]]]
) -> None:
    """Swap two frames' features: every value is a legitimate feature, the classes are not."""
    rows = committed["h6_a8_predictions.holdout"]
    a = rows[0]
    b = next(r for r in rows if r["probe_hands_visible"] != a["probe_hands_visible"])
    fresh = dict(frozen_file["features"])
    fresh[a["frame_id"]], fresh[b["frame_id"]] = fresh[b["frame_id"]], fresh[a["frame_id"]]
    report = rex.build_report(
        frozen_file["features"], frozen_file["input_sha256"], fresh, frozen_file["input_sha256"],
        blocks, committed, feature_abs_tol=float("inf"), proba_abs_tol=float("inf"),
    )
    assert report["verdict"] == "fail"
    assert any("predicted class(es) changed" in failure for failure in report["failures"])


def test_a_differently_preprocessed_input_fails_even_with_identical_features(
    frozen_file: dict[str, Any], blocks: dict[str, list[str]], committed: dict[str, list[dict[str, Any]]]
) -> None:
    inputs = dict(frozen_file["input_sha256"])
    first = sorted(inputs)[0]
    inputs[first] = "0" * 64
    report = _report(frozen_file, blocks, committed, frozen_file["features"], inputs)
    assert report["verdict"] == "fail"
    assert report["preprocessed_inputs"]["frames_differing"] == [first]


def test_tolerances_are_far_below_the_nearest_class_boundary_is_reported(
    frozen_file: dict[str, Any], blocks: dict[str, list[str]], committed: dict[str, list[dict[str, Any]]]
) -> None:
    report = _report(frozen_file, blocks, committed, frozen_file["features"])
    gaps = report["smallest_top2_probability_gap_on_frozen_features"]
    assert set(gaps) == set(blocks) and all(gap > 0 for gap in gaps.values())


# --- the gate ------------------------------------------------------------------------------------


def test_prediction_files_are_replayed_offline_on_every_run_and_reextracted_on_the_slow_one() -> None:
    """D129: neither file is a generator output any more; both numeric checks cover them."""
    written = {out for g in det.GENERATORS for out in g.outputs}
    assert str(h6_a8_audit.PREDICTIONS_PATH) not in written
    assert "data/h6_all_labels_predictions.json" not in written
    replay, fresh = det.NUMERIC_CHECKS
    assert replay.name == "h6-predictions-replay" and not replay.slow and replay.argv[-1] == "--replay"
    assert fresh.name == "dinov2-reextraction" and fresh.slow
    assert (_REPO / replay.argv[0]).is_file() and replay.argv[0] == fresh.argv[0]
    report = Path("ci-provenance/dinov2-reextraction.json")
    assert det.numeric_report_path(fresh, report) == report
    assert det.numeric_report_path(replay, report) == Path("ci-provenance/h6-predictions-replay.json")
    assert det.numeric_report_path(replay, None) is None


def test_the_reproduction_gate_replays_the_predictions_too() -> None:
    import check_reproduction as repro

    (step,) = [s for s in repro.STEPS if s.name == "h6-predictions-replay"]
    assert step.argv == ("scripts/check_dinov2_reextraction.py", "--replay") and step.outputs == ()


def test_the_replay_passes_on_the_committed_files_and_writes_only_its_report(tmp_path: Path) -> None:
    report = tmp_path / "replay.json"
    assert rex.main(["--replay", "--report", str(report)]) == 0
    measured = json.loads(report.read_text())
    assert measured["verdict"] == "pass" and measured["tolerances"] == {"replay_abs": 1e-9, "predicted_class": "exact"}
    assert set(measured["predictions_from_frozen_features"]) == {
        "h6_a8_predictions.holdout", "h6_a8_predictions.gold", "h6_all_labels_predictions.gold"
    }


def test_replay_failures_name_a_class_change_and_a_confidence_past_the_bound() -> None:
    fine = {"n_class_changed": 0, "max_abs_confidence_diff": 4e-16}
    assert rex.replay_failures({"a": fine}) == []
    assert len(rex.replay_failures({"a": {**fine, "n_class_changed": 1}})) == 1
    assert len(rex.replay_failures({"a": {**fine, "max_abs_confidence_diff": 2e-9}})) == 1


def test_the_byte_gate_was_not_given_a_tolerance() -> None:
    """The numeric comparison lives in its own check; `compare` is still bytes and nothing else."""
    source = (_REPO / "scripts" / "check_deterministic_artifacts.py").read_text()
    compare = source[source.index("def compare(") : source.index("def check(")]
    assert "_comparable(root, path, before[path]) != _comparable(root, path, after[path])" in compare
    assert set(det._VOLATILE) == {"paper/generated/provenance.tex"}
    for word in ("tolerance", "isclose", "approx", "round("):
        assert word not in compare


def test_a_numeric_check_that_exits_nonzero_fails_the_gate(tmp_path: Path) -> None:
    (tmp_path / "bad.py").write_text("raise SystemExit(1)\n")
    (tmp_path / "good.py").write_text("import sys\nopen(sys.argv[2], 'w').write('{}')\n")
    assert det.run_numeric_check(tmp_path, det.NumericCheck("toy", ("bad.py",), "--report"), None) == ["toy: exited 1"]
    report = tmp_path / "r.json"
    assert det.run_numeric_check(tmp_path, det.NumericCheck("toy", ("good.py",), "--report"), report) == []
    assert report.read_text() == "{}"


def test_ci_runs_the_reextraction_and_uploads_what_it_measured() -> None:
    workflow = (_REPO / ".github" / "workflows" / "ci.yml").read_text()
    assert (
        "python scripts/check_deterministic_artifacts.py --slow --require-claimed-python "
        "--keep-drift ci-provenance/drift --numeric-report ci-provenance/dinov2-reextraction.json"
    ) in workflow
    # The whole directory is uploaded (D126), so the report goes with the drift evidence.
    assert "          path: ci-provenance/\n" in workflow


def test_the_working_cache_stays_ignored_and_the_frozen_file_is_tracked() -> None:
    import subprocess

    tracked = subprocess.run(
        ["git", "-C", str(_REPO), "ls-files", "data/dinov2_features_frozen.json", "data/dinov2_features.json"],
        capture_output=True, text=True, check=True,
    ).stdout.split()
    assert tracked == ["data/dinov2_features_frozen.json"]
