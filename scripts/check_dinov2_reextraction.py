"""Re-extract the DINOv2 features behind the committed probe predictions and compare them,
numerically, with the committed ones (`docs/DECISIONS.md` D127).

Two claims were folded into one byte comparison before D127, and only one of them can hold on
every machine:

1. *The prediction files are what the committed probe gives on the committed features.* That
   is arithmetic on committed inputs, offline: `--replay`, which
   `scripts/check_deterministic_artifacts.py` and `scripts/check_reproduction.py` run on every
   validate. Every predicted class must be identical and every confidence within
   `REPLAY_ABS_TOL` of the committed one. It is not a byte comparison: on the machine that
   froze the features the bytes are identical, and on GitHub's runner the confidences differed
   in the last digits (`docs/DECISIONS.md` D129), because a float64 matrix product and an
   exponential are not bit-identical across CPUs either. The features are
   `data/dinov2_features_frozen.json`, pinned by digest in `scripts/distill_rung1.py`.
2. *Anyone who re-runs the backbone on the same frames gets the same predictions.* A float32
   forward pass is not bit-identical across CPUs, so this cannot be a byte comparison. This
   script is that check, at the strength the arithmetic allows: every frame is re-extracted
   with no cache, the preprocessed input must be bit-identical, every predicted class must be
   identical, and every feature value and every confidence must be within a stated absolute
   tolerance of the committed one.

Needs the network (the evaluation parquets and the backbone weights). Writes nothing in the
tree unless asked: `--report PATH` saves what was measured, including what a fixed-precision
artifact would have needed (how many confidences change when rounded to each number of
decimals), which is the evidence D127 chose between the two designs on and D130 read on the
runner's own report.

`--freeze` rewrites the frozen file. It refuses unless the features it is about to commit
reproduce both committed prediction files byte for byte on the machine running it, so the
frozen features are by construction the ones the committed predictions came from. It prints
the digest to pin; nothing re-pins itself.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import h6_a8_audit  # noqa: E402
import h6_all_labels_posthoc  # noqa: E402
from distill_rung1 import (  # noqa: E402
    _BACKBONE,
    _PROBE_PATH,
    FROZEN_FEATURES_PATH,
    FROZEN_FEATURES_SHA256,
    load_frozen_features,
)

# Absolute tolerances for a re-extraction against the frozen features. Classes are compared
# exactly and have no tolerance. D127 set both to 1e-3 provisionally, before any runner had
# measured a feature difference. Two wave-4 lanes reset them independently, from the same green
# run's reports, to the same values (D130, D131). One rule holds them (D141), written once in
# scripts/dinov2_observations.py and applied by both tests/test_dinov2_tolerances.py and
# scripts/check_ci_observations.py (`make validate`): each is between 5 and 10 times the
# largest difference of its kind in any committed observation, under
# docs/observations/ci-runs/ or docs/observations/dinov2-reextraction/. A larger difference on
# a new machine is a new committed observation and a dated entry, not a new number typed here.
# D158 committed two further runs' reports and a survey of every report GitHub still served;
# both values stayed and the feature ratio fell. A machine already on file is held to its own
# earlier figures by equality there, not by these tolerances.
FEATURE_ABS_TOL = 5e-4
PROBA_ABS_TOL = 2e-4
# D129: the committed probe on the committed features, on another CPU than the one that froze
# them. Classes have no tolerance. D130: the largest such difference a runner has reported is
# now on file, and the same test holds this bound four orders above it.
REPLAY_ABS_TOL = 1e-9
_ROUNDING_DECIMALS = tuple(range(1, 16))
_CPU_FLAGS_OF_INTEREST = ("sse4_2", "avx", "avx2", "fma", "avx512f", "avx512bw", "avx512vl", "avx512_vnni", "amx_tile")
_FORMAT = 1


def needed_frames() -> dict[str, list[str]]:
    """The frame ids each committed prediction block covers, in that block's own order."""
    holdout_ids, gold_ids = h6_a8_audit.scored_frame_ids()
    return {
        "h6_a8_predictions.holdout": holdout_ids,
        "h6_a8_predictions.gold": gold_ids,
        "h6_all_labels_predictions.gold": h6_all_labels_posthoc.extract_frame_ids(),
    }


def committed_rows() -> dict[str, list[dict[str, Any]]]:
    a8 = json.loads(h6_a8_audit.PREDICTIONS_PATH.read_text())
    all_labels = json.loads(h6_all_labels_posthoc.PREDICTIONS_PATH.read_text())
    return {
        "h6_a8_predictions.holdout": a8["holdout"],
        "h6_a8_predictions.gold": a8["gold"],
        "h6_all_labels_predictions.gold": all_labels["gold"],
    }


def all_frame_ids(blocks: dict[str, list[str]]) -> list[str]:
    return sorted({fid for ids in blocks.values() for fid in ids})


def frame_refs() -> dict[str, Any]:
    by_id = dict(h6_a8_audit._membership_by_id(h6_a8_audit._E10K_SAMPLES))
    by_id.update(h6_a8_audit._membership_by_id(h6_a8_audit._GOLD_SAMPLES))
    return by_id


def render_frozen(features: dict[str, list[float]], input_sha256: dict[str, str]) -> str:
    """The frozen file's exact text: one frame per line, sorted by frame id, so a diff is readable."""
    ids = sorted(features)
    if sorted(input_sha256) != ids:
        raise ValueError("features and input digests do not cover the same frames")
    dims = {len(features[fid]) for fid in ids}
    if len(dims) != 1:
        raise ValueError(f"features have inconsistent dimensions: {sorted(dims)}")
    head = {
        "format": _FORMAT,
        "what": (
            "DINOv2 features of the frames data/h6_a8_predictions.json and "
            "data/h6_all_labels_predictions.json cover: the mean over the last hidden state's "
            "tokens, as scripts/distill_rung1.py extracts them. Committed input since "
            "docs/DECISIONS.md D127; written only by scripts/check_dinov2_reextraction.py "
            "--freeze. input_sha256 is the digest of the preprocessed float32 tensor per frame. "
            "No label is stored here."
        ),
        "backbone": _BACKBONE,
        "dim": dims.pop(),
        "n_frames": len(ids),
    }
    lines = ["{"]
    lines += [f"  {json.dumps(k)}: {json.dumps(v)}," for k, v in head.items()]
    lines.append('  "input_sha256": {')
    lines += [
        f"    {json.dumps(fid)}: {json.dumps(input_sha256[fid])}{',' if i < len(ids) - 1 else ''}"
        for i, fid in enumerate(ids)
    ]
    lines.append("  },")
    lines.append('  "features": {')
    lines += [
        f"    {json.dumps(fid)}: {json.dumps(features[fid])}{',' if i < len(ids) - 1 else ''}"
        for i, fid in enumerate(ids)
    ]
    lines.append("  }")
    lines.append("}")
    return "\n".join(lines) + "\n"


def predictions_from(features: dict[str, list[float]], blocks: dict[str, list[str]]) -> dict[str, list[dict[str, Any]]]:
    return {name: h6_a8_audit.prediction_rows(ids, features) for name, ids in blocks.items()}


def _top2_gap(features: dict[str, list[float]], ids: list[str]) -> float:
    """Smallest gap between the two largest class probabilities over `ids`: how close the
    nearest frame is to changing class."""
    import joblib
    import numpy as np

    proba = joblib.load(_PROBE_PATH).predict_proba(np.asarray([features[fid] for fid in ids]))
    ordered = np.sort(proba, axis=1)
    return float((ordered[:, -1] - ordered[:, -2]).min())


def compare_features(frozen: dict[str, list[float]], fresh: dict[str, list[float]]) -> dict[str, Any]:
    if sorted(frozen) != sorted(fresh):
        raise ValueError("frozen and fresh features do not cover the same frames")
    n_values = n_differing = n_identical_frames = 0
    max_abs = 0.0
    worst: str | None = None
    total_abs = 0.0
    for fid in sorted(frozen):
        a, b = frozen[fid], fresh[fid]
        if len(a) != len(b):
            raise ValueError(f"{fid}: frozen has {len(a)} values, fresh has {len(b)}")
        diffs = [abs(x - y) for x, y in zip(a, b, strict=True)]
        n_values += len(diffs)
        differing = sum(1 for d in diffs if d != 0.0)
        n_differing += differing
        n_identical_frames += differing == 0
        total_abs += sum(diffs)
        if max(diffs) > max_abs:
            max_abs, worst = max(diffs), fid
    return {
        "n_frames": len(frozen),
        "n_frames_bit_identical": n_identical_frames,
        "n_values": n_values,
        "n_values_differing": n_differing,
        "max_abs_diff": max_abs,
        "mean_abs_diff": total_abs / n_values,
        "frame_with_max_abs_diff": worst,
    }


def compare_predictions(
    committed: list[dict[str, Any]], fresh: list[dict[str, Any]]
) -> dict[str, Any]:
    if [r["frame_id"] for r in committed] != [r["frame_id"] for r in fresh]:
        raise ValueError("committed and fresh predictions do not cover the same frames in the same order")
    pairs = list(zip(committed, fresh, strict=True))
    diffs = [abs(float(c["probe_max_proba"]) - float(f["probe_max_proba"])) for c, f in pairs]
    return {
        "n": len(pairs),
        "n_class_changed": sum(1 for c, f in pairs if c["probe_hands_visible"] != f["probe_hands_visible"]),
        "frames_with_class_changed": [c["frame_id"] for c, f in pairs if c["probe_hands_visible"] != f["probe_hands_visible"]],
        "n_confidence_bit_identical": sum(1 for d in diffs if d == 0.0),
        "max_abs_confidence_diff": max(diffs),
        # The fixed-precision alternative, measured: had the artifact stored the confidence
        # rounded to d decimals, how many of its values would this re-extraction have changed.
        "n_confidence_changed_if_rounded_to_decimals": {
            str(d): sum(
                1
                for c, f in pairs
                if round(float(c["probe_max_proba"]), d) != round(float(f["probe_max_proba"]), d)
            )
            for d in _ROUNDING_DECIMALS
        },
    }


def _cpu() -> dict[str, Any]:
    model = None
    flags: set[str] = set()
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text().splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "model name" and model is None:
                model = value.strip()
            elif key.strip() == "flags" and not flags:
                flags = set(value.split())
    return {
        "model_name": model,
        "machine": platform.machine(),
        "logical_cpus": os.cpu_count(),
        "flags_of_interest": {flag: flag in flags for flag in _CPU_FLAGS_OF_INTEREST} if flags else None,
    }


def environment() -> dict[str, Any]:
    import numpy
    import PIL
    import sklearn
    import torch
    import transformers

    return {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu": _cpu(),
        "torch": torch.__version__,
        "torch_num_threads": torch.get_num_threads(),
        "torch_mkldnn_available": bool(torch.backends.mkldnn.is_available()),  # type: ignore[no-untyped-call]
        "numpy": numpy.__version__,
        "scikit_learn": sklearn.__version__,
        "transformers": transformers.__version__,
        "pillow": PIL.__version__,
        "github_actions": os.environ.get("GITHUB_ACTIONS") == "true",
        "github_run_id": os.environ.get("GITHUB_RUN_ID"),
        "github_sha": os.environ.get("GITHUB_SHA"),
        "runner_image": os.environ.get("ImageOS"),
        "runner_image_version": os.environ.get("ImageVersion"),
    }


def build_report(
    frozen: dict[str, list[float]],
    frozen_input_sha256: dict[str, str],
    fresh: dict[str, list[float]],
    fresh_input_sha256: dict[str, str],
    blocks: dict[str, list[str]],
    committed: dict[str, list[dict[str, Any]]],
    *,
    feature_abs_tol: float = FEATURE_ABS_TOL,
    proba_abs_tol: float = PROBA_ABS_TOL,
) -> dict[str, Any]:
    """Everything measured, and the verdict. Pure: features and committed rows in, report out."""
    features = compare_features(frozen, fresh)
    inputs_differing = sorted(fid for fid in frozen if frozen_input_sha256[fid] != fresh_input_sha256[fid])
    replay = predictions_from(frozen, blocks)
    fresh_predictions = predictions_from(fresh, blocks)
    prediction_blocks = {name: compare_predictions(committed[name], fresh_predictions[name]) for name in blocks}
    replay_blocks = {name: compare_predictions(committed[name], replay[name]) for name in blocks}
    failures: list[str] = replay_failures(replay_blocks)
    if inputs_differing:
        failures.append(
            f"{len(inputs_differing)} frame(s) were preprocessed to a different tensor than the frozen run's"
        )
    if features["max_abs_diff"] > feature_abs_tol:
        failures.append(f"a feature differs by {features['max_abs_diff']}, more than {feature_abs_tol}")
    for name, block in prediction_blocks.items():
        if block["n_class_changed"]:
            failures.append(f"{name}: {block['n_class_changed']} predicted class(es) changed")
        if block["max_abs_confidence_diff"] > proba_abs_tol:
            failures.append(
                f"{name}: a confidence differs by {block['max_abs_confidence_diff']}, more than {proba_abs_tol}"
            )
    return {
        "what": (
            "A fresh DINOv2 extraction (no cache) of every frame in the frozen feature file, "
            "compared with the frozen features and, through the committed probe, with the "
            "committed per-frame predictions. scripts/check_dinov2_reextraction.py, D127."
        ),
        "backbone": _BACKBONE,
        "frozen_features": {"path": str(FROZEN_FEATURES_PATH), "sha256": FROZEN_FEATURES_SHA256},
        "tolerances": {
            "feature_abs": feature_abs_tol,
            "confidence_abs": proba_abs_tol,
            "replay_abs": REPLAY_ABS_TOL,
            "predicted_class": "exact",
            "preprocessed_input": "exact (sha256 of the float32 tensor)",
        },
        "preprocessed_inputs": {
            "n_frames": len(frozen),
            "n_frames_bit_identical": len(frozen) - len(inputs_differing),
            "frames_differing": inputs_differing,
        },
        "features": features,
        # Whether this machine's arithmetic, given the frozen features, returns the committed
        # predictions exactly, and how far off it is when it does not (D129: a runner's was
        # off in the last digits). `--replay` holds these files to `replay_abs`.
        "frozen_features_reproduce_committed_predictions_exactly": {
            name: replay[name] == committed[name] for name in blocks
        },
        "predictions_from_frozen_features": replay_blocks,
        "predictions_from_fresh_features": prediction_blocks,
        "smallest_top2_probability_gap_on_frozen_features": {
            name: _top2_gap(frozen, ids) for name, ids in blocks.items()
        },
        "failures": failures,
        "verdict": "pass" if not failures else "fail",
    }


def _extract_fresh(ids: list[str]) -> tuple[dict[str, list[float]], dict[str, str]]:
    from distill_rung1 import _embed_frames

    input_sha256: dict[str, str] = {}

    def _note(i: int, frame_id: str, _embedding: list[float], digest: str) -> None:
        input_sha256[frame_id] = digest
        if i % 50 == 0 or i == len(ids):
            print(f"[dinov2] {i}/{len(ids)} extracted", flush=True)

    return _embed_frames(ids, frame_refs(), on_frame=_note), input_sha256


def freeze() -> int:
    blocks = needed_frames()
    committed = committed_rows()
    fresh, input_sha256 = _extract_fresh(all_frame_ids(blocks))
    replay = predictions_from(fresh, blocks)
    wrong = [name for name in blocks if replay[name] != committed[name]]
    if wrong:
        print(
            f"REFUSING to write {FROZEN_FEATURES_PATH}: the features extracted on this machine do "
            f"not reproduce the committed predictions exactly in {wrong}. The frozen features "
            "must be the ones the committed predictions came from.",
            file=sys.stderr,
        )
        return 1
    text = render_frozen(fresh, input_sha256)
    FROZEN_FEATURES_PATH.write_text(text)
    digest = hashlib.sha256(text.encode()).hexdigest()
    print(f"wrote {FROZEN_FEATURES_PATH} ({len(fresh)} frames)")
    print(f"pin it: FROZEN_FEATURES_SHA256 = \"{digest}\" in scripts/distill_rung1.py")
    return 0


def check(report_path: Path | None) -> int:
    blocks = needed_frames()
    ids = all_frame_ids(blocks)
    frozen = load_frozen_features(ids)
    stored = json.loads(FROZEN_FEATURES_PATH.read_text())
    if sorted(stored["features"]) != ids:
        print(
            f"dinov2-reextraction: REFUSING, {FROZEN_FEATURES_PATH} does not hold exactly the "
            "frames the committed predictions cover.",
            file=sys.stderr,
        )
        return 1
    fresh, fresh_input_sha256 = _extract_fresh(ids)
    report = build_report(frozen, stored["input_sha256"], fresh, fresh_input_sha256, blocks, committed_rows())
    report = {
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "environment": environment(),
        **report,
    }
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + "\n")
        print(f"dinov2-reextraction: report written to {report_path}")
    features = report["features"]
    print(
        f"dinov2-reextraction: {features['n_frames']} frames re-extracted; preprocessed inputs "
        f"bit-identical for {report['preprocessed_inputs']['n_frames_bit_identical']}; features "
        f"bit-identical for {features['n_frames_bit_identical']}, max abs diff {features['max_abs_diff']:.3e} "
        f"(tolerance {FEATURE_ABS_TOL:.0e})"
    )
    for name, block in report["predictions_from_fresh_features"].items():
        print(
            f"dinov2-reextraction: {name}: {block['n']} frames, {block['n_class_changed']} class change(s), "
            f"max abs confidence diff {block['max_abs_confidence_diff']:.3e} (tolerance {PROBA_ABS_TOL:.0e})"
        )
    if report["failures"]:
        for failure in report["failures"]:
            print(f"dinov2-reextraction: FAIL {failure}", file=sys.stderr)
        print("dinov2-reextraction: REFUSING, the re-extraction does not agree with the committed features.", file=sys.stderr)
        return 1
    print("dinov2-reextraction: the re-extraction agrees with the committed features and predictions.")
    return 0


def replay_failures(blocks: dict[str, dict[str, Any]]) -> list[str]:
    failures = []
    for name, block in blocks.items():
        if block["n_class_changed"]:
            failures.append(f"{name}: on the frozen features, {block['n_class_changed']} predicted class(es) changed")
        if block["max_abs_confidence_diff"] > REPLAY_ABS_TOL:
            failures.append(
                f"{name}: on the frozen features, a confidence differs by "
                f"{block['max_abs_confidence_diff']}, more than {REPLAY_ABS_TOL}"
            )
    return failures


def replay(report_path: Path | None) -> int:
    """Offline: the committed probe on the committed features against the committed
    prediction files. Classes exactly, confidences within `REPLAY_ABS_TOL`. Writes nothing in
    the tree."""
    blocks = needed_frames()
    frozen = load_frozen_features(all_frame_ids(blocks))
    committed = committed_rows()
    fresh = predictions_from(frozen, blocks)
    measured = {name: compare_predictions(committed[name], fresh[name]) for name in blocks}
    failures = replay_failures(measured)
    if report_path is not None:
        report = {
            "what": (
                "The committed probe applied to the committed DINOv2 features, compared with the "
                "committed per-frame predictions. Offline. scripts/check_dinov2_reextraction.py "
                "--replay, D129."
            ),
            "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "environment": environment(),
            "frozen_features": {"path": str(FROZEN_FEATURES_PATH), "sha256": FROZEN_FEATURES_SHA256},
            "tolerances": {"replay_abs": REPLAY_ABS_TOL, "predicted_class": "exact"},
            "predictions_from_frozen_features": measured,
            "failures": failures,
            "verdict": "pass" if not failures else "fail",
        }
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + "\n")
        print(f"h6-predictions-replay: report written to {report_path}")
    for name, block in measured.items():
        print(
            f"h6-predictions-replay: {name}: {block['n']} frames, {block['n_class_changed']} class change(s), "
            f"{block['n_confidence_bit_identical']} confidence(s) bit-identical, max abs confidence diff "
            f"{block['max_abs_confidence_diff']:.3e} (tolerance {REPLAY_ABS_TOL:.0e})"
        )
    if failures:
        for failure in failures:
            print(f"h6-predictions-replay: FAIL {failure}", file=sys.stderr)
        print("h6-predictions-replay: REFUSING, the committed predictions are not the probe's on the committed features.", file=sys.stderr)
        return 1
    print("h6-predictions-replay: the committed predictions are the committed probe's on the committed features.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", type=Path, default=None, help="write what was measured to this JSON file")
    parser.add_argument(
        "--freeze",
        action="store_true",
        help="rewrite the frozen feature file from a fresh extraction (refused unless it reproduces the committed predictions)",
    )
    parser.add_argument(
        "--replay",
        action="store_true",
        help="offline: the committed probe on the committed features against the committed predictions (D129)",
    )
    args = parser.parse_args(argv)
    if args.replay:
        return replay(args.report)
    if args.freeze:
        return freeze()
    return check(args.report)


if __name__ == "__main__":
    sys.exit(main())
