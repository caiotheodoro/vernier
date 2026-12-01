"""H6, rung 1: real distillation, real cascade, real result (D061).

**Backbone substitution, disclosed, not silent**: `docs/DECISIONS.md` D034 pins the official
`facebook/dinov3-vits16-pretrain-lvd1689m`; D051 confirmed this account has no access (real
403 `GatedRepoError`, not a metadata artifact) and explicitly declined third-party re-uploads of
those same weights as an unverified substitution risk. This script uses
`facebook/dinov2-small` instead -- a *different*, official Meta checkpoint, verified live as
genuinely ungated (`gated=False` in its own Hub metadata AND a real successful download,
avoiding the exact metadata-vs-real-access gap D044/D051 both found for gated repos). This is a
real deviation from D034's pin, reported as one, not smuggled in as if DINOv2 had always been
the plan.

**Two real, separate datasets, per H6's own pre-registered split**:
- The probe trains on `gemini-2.5-flash` P0b labels (`data/rung1_stored_labels.json`, D047's
  real fix -- Build AI's own historical stored labels, not a live call), because H6's own
  fidelity diagnostic target is specifically "agreement with gemini-2.5-flash P0a" -- frozen
  pre-registered text, unrelated to which judge is in the current live panel (D042).
- The cascade's threshold is calibrated on, and its floor/coverage evaluated against, Wave 3's
  real human gold (D057/D058) -- H6's actual claim, never the judge's own labels.

Real, bounded run (laptop-runnable, per `linear_probe.py`'s own stated design goal): a real,
seeded sample of `_N_TRAIN` + `_N_FIDELITY_HOLDOUT` frames from the 29,400 stored labels (real
DINOv2 features extracted for each -- real network + compute time, not free, but small: a ViT-S
forward pass per frame), plus real DINOv2 features for all of Wave 3's 93 primary-labelled
frames, split in half for calibration vs. evaluation (`WAVES.md`'s own Wave 4 acceptance
criterion: the floor must be calibrated on data disjoint from what evaluates it).

**The fitted probe is a real, loadable artifact (`docs/DECISIONS.md` D064)**, not just the
metrics it produced: `probe.save(_PROBE_PATH)` persists it via `LinearProbe.save`/`.load`
(joblib). Loading it back is not the whole instrument by itself -- a caller also needs this
file's own `_BACKBONE` name, `_preprocess`'s exact steps, and the mean-pooling-over-patch-tokens
choice in `_extract_features`, none of which travel with the weights.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from PIL import Image

from vernier.distil.cascade import AbstentionCascade
from vernier.distil.linear_probe import LinearProbe, fidelity
from vernier.labels.store import HumanLabelStore
from vernier.models import FrameRef, HumanLabel, JudgeResponse
from vernier.sampling.draw import SampleName, draw_sample, image_bytes_for
from vernier.sampling.membership import load_membership

_SEED = 777
_N_TRAIN = 600
_N_FIDELITY_HOLDOUT = 150
_TARGET_FLOOR = 0.80
_TARGET_COVERAGE = 0.70
_BACKBONE = "facebook/dinov2-small"
_PROBE_PATH = Path("data/rung1_probe.joblib")

_STORED_LABELS_PATH = Path("data/rung1_stored_labels.json")
_FEATURES_CACHE_PATH = Path("data/dinov2_features.json")
# docs/DECISIONS.md D127: the committed features of the frames the gated prediction files
# cover, and the digest that pins them. Written only by
# `scripts/check_dinov2_reextraction.py --freeze`.
FROZEN_FEATURES_PATH = Path("data/dinov2_features_frozen.json")
FROZEN_FEATURES_SHA256 = "45d01aea7f4db7494504bbb07fa587ba8dbb2b29f2f41c35c643474c26e94b2b"
_LABEL_STORE_ROOT = Path("data/labels")
_MEMBERSHIP_ROOT = Path("data/membership")
_RATER = "caio"

_E10K_SAMPLES: tuple[SampleName, ...] = ("E10k-ego", "E10k-ego4d", "E10k-epic")
_GOLD_SAMPLES: tuple[SampleName, ...] = ("G200-ego", "G200-ego4d", "G200-epic")


def _frame_by_id_from_e10k() -> dict[str, FrameRef]:
    by_id: dict[str, FrameRef] = {}
    for sample in _E10K_SAMPLES:
        for frame in draw_sample(sample):
            by_id[frame.frame_id] = frame
    return by_id


def _frame_by_id_from_gold() -> dict[str, FrameRef]:
    by_id: dict[str, FrameRef] = {}
    for sample in _GOLD_SAMPLES:
        for frame in load_membership(sample, _MEMBERSHIP_ROOT):
            by_id[frame.frame_id] = frame
    return by_id


def select_training_and_holdout_frame_ids(
    stored_labels: list[dict[str, Any]],
    frame_by_id: dict[str, FrameRef],
    *,
    n_train: int,
    n_holdout: int,
    seed: int = _SEED,
) -> tuple[list[str], list[str]]:
    """Real, seeded, deterministic sample of stored-label frame_ids that actually resolve to a
    real `FrameRef` (some stored labels may predate a membership redraw; skipped, not padded).
    Returns `(train_ids, holdout_ids)`, disjoint by construction (one shuffle, sliced once)."""
    candidates = [rec["frame_id"] for rec in stored_labels if rec["frame_id"] in frame_by_id]
    rng = random.Random(seed)
    rng.shuffle(candidates)
    total = n_train + n_holdout
    if len(candidates) < total:
        raise ValueError(f"only {len(candidates)} resolvable stored-label frames, need {total}")
    return candidates[:n_train], candidates[n_train : n_train + n_holdout]


def split_gold_for_calibration_and_eval(
    gold: list[HumanLabel], *, seed: int = _SEED
) -> tuple[list[HumanLabel], list[HumanLabel]]:
    """Real, seeded, disjoint 50/50 split -- `WAVES.md`'s Wave 4 acceptance criterion: the
    cascade's threshold must be calibrated on data disjoint from what evaluates it."""
    shuffled = list(gold)
    random.Random(seed).shuffle(shuffled)
    midpoint = len(shuffled) // 2
    return shuffled[:midpoint], shuffled[midpoint:]


# Real values read from facebook/dinov2-small's own preprocessor_config.json (live-fetched,
# not guessed) -- reproduced manually rather than via `transformers.AutoImageProcessor`, whose
# import chain pulls in `torchvision`, which this environment's Python cannot import
# (`ModuleNotFoundError: No module named '_lzma'` -- a real, environment-level build gap, not a
# missing pip package; rebuilding Python to fix it is out of scope for a feature-extraction
# script). `AutoModel` alone imports cleanly (verified live) since it never touches torchvision.
_RESIZE_SHORTEST_EDGE = 256
_CROP_SIZE = 224
_IMAGE_MEAN = (0.485, 0.456, 0.406)
_IMAGE_STD = (0.229, 0.224, 0.225)


def _preprocess(image: "Image.Image", torch_module: Any) -> Any:
    """Manual reproduction of `BitImageProcessor`'s real pipeline for this checkpoint: resize
    shortest edge to 256 (bicubic), center-crop to 224x224, rescale to [0,1], normalize by
    ImageNet mean/std. Returns a `(1, 3, 224, 224)` tensor, the same shape `AutoImageProcessor`
    would have produced."""
    w, h = image.size
    scale = _RESIZE_SHORTEST_EDGE / min(w, h)
    image = image.resize((round(w * scale), round(h * scale)), resample=3)  # 3 == PIL.Image.BICUBIC
    w, h = image.size
    left = (w - _CROP_SIZE) // 2
    top = (h - _CROP_SIZE) // 2
    image = image.crop((left, top, left + _CROP_SIZE, top + _CROP_SIZE))

    import numpy as np

    array = np.asarray(image, dtype=np.float32) / 255.0
    array = (array - np.array(_IMAGE_MEAN)) / np.array(_IMAGE_STD)
    tensor = torch_module.from_numpy(array).permute(2, 0, 1).unsqueeze(0).float()
    return tensor


def _embed_frames(
    frame_ids: list[str],
    frame_by_id: dict[str, FrameRef],
    *,
    on_frame: Callable[[int, str, list[float], str], None] | None = None,
) -> dict[str, list[float]]:
    """Real DINOv2-small embeddings (mean-pooled patch tokens), one per `frame_id`, computed
    now: no cache is read or written. `on_frame(i, frame_id, embedding, input_sha256)` is called
    after each frame; `input_sha256` is the digest of the preprocessed float32 tensor the model
    was given, which lets a caller tell a difference in decoding or resizing from a difference
    in the forward pass (`scripts/check_dinov2_reextraction.py`, `docs/DECISIONS.md` D127).

    Imports are local to this function -- real, already-declared `probes` extra dependencies
    (D051), but no reason to pay their import cost for callers that only use this module's pure
    sampling/splitting functions (tested without either)."""
    import hashlib
    import io

    import torch
    from PIL import Image
    from transformers import AutoModel

    embeddings: dict[str, list[float]] = {}
    if not frame_ids:
        return embeddings
    model = AutoModel.from_pretrained(_BACKBONE)
    model.eval()
    for i, frame_id in enumerate(frame_ids, start=1):
        frame = frame_by_id[frame_id]
        image = Image.open(io.BytesIO(image_bytes_for(frame))).convert("RGB")
        inputs = _preprocess(image, torch)
        with torch.no_grad():
            output = model(pixel_values=inputs)
        embedding: list[float] = output.last_hidden_state.mean(dim=1).squeeze(0).tolist()
        embeddings[frame_id] = embedding
        if on_frame is not None:
            on_frame(i, frame_id, embedding, hashlib.sha256(inputs.numpy().tobytes()).hexdigest())
    return embeddings


def _extract_features(frame_ids: list[str], frame_by_id: dict[str, FrameRef]) -> dict[str, list[float]]:
    """`_embed_frames`, cached to `_FEATURES_CACHE_PATH` so a re-run resumes rather than
    re-extracting. The cache is a gitignored working file of whichever machine ran this; the
    committed, pinned features the gated artifacts are derived from are
    `FROZEN_FEATURES_PATH` (`load_frozen_features`, D127)."""
    cache: dict[str, list[float]] = {}
    if _FEATURES_CACHE_PATH.is_file():
        cache = json.loads(_FEATURES_CACHE_PATH.read_text())

    pending = [fid for fid in frame_ids if fid not in cache]

    def _checkpoint(i: int, frame_id: str, embedding: list[float], _input_sha256: str) -> None:
        cache[frame_id] = embedding
        if i % 50 == 0 or i == len(pending):
            _FEATURES_CACHE_PATH.write_text(json.dumps(cache))
            print(f"[dinov2] {i}/{len(pending)} extracted", flush=True)

    _embed_frames(pending, frame_by_id, on_frame=_checkpoint)
    return {fid: cache[fid] for fid in frame_ids}


def load_frozen_features(frame_ids: list[str], *, path: Path | None = None) -> dict[str, list[float]]:
    """The committed DINOv2 features for `frame_ids`, offline (`docs/DECISIONS.md` D127).

    `FROZEN_FEATURES_PATH` holds the embeddings the committed per-frame prediction files were
    derived from. A float32 forward pass is not bit-identical across CPUs, so those files can
    be regenerated byte for byte only from features that are themselves committed. The file is
    pinned by `FROZEN_FEATURES_SHA256`: an edited or regenerated file is refused here, and
    replacing it means changing the constant in the same commit, on purpose. Whether a fresh
    extraction still agrees with the frozen one, and how closely, is a separate check that
    needs the network: `scripts/check_dinov2_reextraction.py`.
    """
    import hashlib

    frozen_path = FROZEN_FEATURES_PATH if path is None else path
    if not frozen_path.is_file():
        raise FileNotFoundError(f"{frozen_path} is not on disk; it is a committed input (D127)")
    raw = frozen_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if path is None and digest != FROZEN_FEATURES_SHA256:
        raise ValueError(
            f"{frozen_path} has sha256 {digest}, not the pinned {FROZEN_FEATURES_SHA256}: "
            "the frozen features were edited or regenerated without re-pinning them"
        )
    payload = json.loads(raw)
    if payload["backbone"] != _BACKBONE:
        raise ValueError(f"{frozen_path} holds {payload['backbone']} features, not {_BACKBONE}")
    features: dict[str, list[float]] = payload["features"]
    missing = [fid for fid in frame_ids if fid not in features]
    if missing:
        raise KeyError(f"{frozen_path} lacks {len(missing)} of the {len(frame_ids)} frames asked for")
    return {fid: features[fid] for fid in frame_ids}


def gold_as_of(primary: list[HumanLabel], first_n: int | None) -> list[HumanLabel]:
    """The primary pass as it stood after its first `first_n` records, in file order.

    The committed `data/rung1_distillation.json` was produced when the pass held 93 labels
    (D061); D085 added 60 afterwards and the result was not re-run. `first_n=93` therefore
    reproduces the committed file; `None` uses every label the pass holds today, which is a
    different run on different gold and not the one the card cites.
    """
    if first_n is None:
        return list(primary)
    if not 0 < first_n <= len(primary):
        raise ValueError(f"--first-n-gold must be between 1 and {len(primary)}, got {first_n}")
    return list(primary[:first_n])


REGISTERED_RECORD_PATH = Path("data/rung1_distillation.json")


def refusal_to_replace_registered_record(
    out_path: Path, n_calibration_gold: int, n_eval_gold: int, registered_path: Path = REGISTERED_RECORD_PATH
) -> str | None:
    """Why this run may not write `out_path`, or `None` if it may.

    `data/rung1_distillation.json` is the registered H6 record (D061, D114). A run on gold other
    than the gold that record was computed on is a different, post-hoc run, and until D121 it
    overwrote the record and the committed probe by default. It now has to name another file.
    The registered split sizes are read from the record itself, so nothing is typed here.
    """
    if out_path.resolve() != registered_path.resolve() or not registered_path.is_file():
        return None
    record = json.loads(registered_path.read_text())
    registered = (record["n_calibration_gold"], record["n_eval_gold"])
    if (n_calibration_gold, n_eval_gold) == registered:
        return None
    return (
        f"refusing to write {out_path}: it is the registered H6 record, computed on a "
        f"{registered[0]}/{registered[1]} calibration/evaluation split, and this run's split is "
        f"{n_calibration_gold}/{n_eval_gold}. Pass --first-n-gold {sum(registered)} to reproduce "
        "the registered run, or --out <another file> for a post-hoc run (docs/DECISIONS.md D114, D121)."
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="H6 rung 1: train the probe and calibrate its cascade.")
    parser.add_argument(
        "--out",
        type=Path,
        default=REGISTERED_RECORD_PATH,
        help="where the result is written. The default is the registered H6 record, which only a "
        "run on the registered gold may write; any other run must name another file, and its "
        "probe is then saved beside that file, not over the committed one",
    )
    parser.add_argument(
        "--first-n-gold",
        type=int,
        default=None,
        help="use only the first N primary labels as human gold; 93 reproduces the committed run (D061)",
    )
    args = parser.parse_args(argv)

    stored_labels = json.loads(_STORED_LABELS_PATH.read_text())
    e10k_frames = _frame_by_id_from_e10k()
    gold_frames = _frame_by_id_from_gold()

    train_ids, holdout_ids = select_training_and_holdout_frame_ids(
        stored_labels, e10k_frames, n_train=_N_TRAIN, n_holdout=_N_FIDELITY_HOLDOUT
    )
    labels_by_id = {rec["frame_id"]: rec for rec in stored_labels}

    # Decided from the labels alone, before anything is downloaded, fitted or saved: a run on
    # other gold must not replace the registered record or the committed probe (D121).
    primary_labels = gold_as_of(
        HumanLabelStore(_LABEL_STORE_ROOT / _RATER).read_pass("primary"), args.first_n_gold
    )
    planned_calibration, planned_eval = split_gold_for_calibration_and_eval(
        [label for label in primary_labels if label.frame_id in gold_frames]
    )
    refusal = refusal_to_replace_registered_record(args.out, len(planned_calibration), len(planned_eval))
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return 2
    post_hoc_run = args.out.resolve() != REGISTERED_RECORD_PATH.resolve()
    probe_path = args.out.with_suffix(".probe.joblib") if post_hoc_run else _PROBE_PATH

    all_ids = train_ids + holdout_ids
    features_by_id = _extract_features(all_ids, e10k_frames)

    train_features = [features_by_id[fid] for fid in train_ids]
    train_labels = [JudgeResponse.model_validate(labels_by_id[fid]) for fid in train_ids]
    probe = LinearProbe()
    probe.fit(train_features, train_labels)
    probe.save(probe_path)

    holdout_features = [features_by_id[fid] for fid in holdout_ids]
    holdout_labels = [JudgeResponse.model_validate(labels_by_id[fid]) for fid in holdout_ids]
    fidelity_score = fidelity(probe, holdout_features, holdout_labels)

    gold_ids = [label.frame_id for label in primary_labels if label.frame_id in gold_frames]
    gold_features_by_id = _extract_features(gold_ids, gold_frames)

    calibration_gold, eval_gold = split_gold_for_calibration_and_eval(
        [label for label in primary_labels if label.frame_id in gold_features_by_id]
    )

    cascade = AbstentionCascade(probe, lambda feats: probe.predict_proba(feats), target_floor=_TARGET_FLOOR)
    cascade._features_for = lambda frame_id: gold_features_by_id[frame_id]  # type: ignore[method-assign]

    output: dict[str, Any] = {
        "backbone": _BACKBONE,
        "probe_path": str(probe_path),
        "n_train": len(train_ids),
        "n_fidelity_holdout": len(holdout_ids),
        "fidelity_vs_gemini_2_5_flash": fidelity_score,
        "n_calibration_gold": len(calibration_gold),
        "n_eval_gold": len(eval_gold),
        "target_floor": _TARGET_FLOOR,
        "target_coverage": _TARGET_COVERAGE,
    }
    try:
        cascade.calibrate_threshold(calibration_gold)
        coverage, agreement_floor = cascade.coverage_and_floor(eval_gold)
        output["coverage"] = coverage
        output["agreement_floor"] = agreement_floor
        output["floor_reached"] = True
        output["holds"] = agreement_floor >= _TARGET_FLOOR and coverage >= _TARGET_COVERAGE
    except ValueError as exc:
        output["floor_reached"] = False
        output["holds"] = False
        output["error"] = str(exc)

    out_path = args.out
    refusal = refusal_to_replace_registered_record(out_path, len(calibration_gold), len(eval_gold))
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return 2
    out_path.write_text(json.dumps(output, indent=2))
    print(json.dumps(output, indent=2))
    print(f"\nwrote {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
