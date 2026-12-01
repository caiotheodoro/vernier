"""A controlled experiment on one machine: which library settings move the DINOv2 features
and the probe's confidences, and by how much (`docs/DECISIONS.md` D130).

D126 saw the probabilities differ on GitHub's runner and said the runner's AVX-512 was
"consistent with" the cause and "not a controlled demonstration". Two things differed between
that runner and the machine that froze the features: the instruction sets the CPU offers and
the number of threads torch used. This script varies each on one machine, with everything
else held: the same frames, the same preprocessed tensors (checked by digest), the same
weights, the same library versions.

Each condition is a fresh Python process with environment variables set before any numeric
library is imported. It extracts every frozen frame with no cache, and applies the committed
probe to the *frozen* features (the offline replay, D129). The parent compares each
condition with the committed features and predictions through the same pure functions the
gate uses (`check_dinov2_reextraction.compare_features`, `compare_predictions`).

A machine can only switch off instruction sets it has, so this cannot reproduce the runner's
AVX-512 kernels on a CPU without them. What it can show is whether choosing a different
kernel family, or a different thread count, on otherwise identical inputs produces a
difference of the size the runner showed.

Needs the network or a warm Hugging Face cache. Not a gate: nothing reads its output for a
verdict. `--out` writes the report; `tests/test_dinov2_tolerances.py` reads the committed one.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from distill_rung1 import FROZEN_FEATURES_PATH, FROZEN_FEATURES_SHA256, load_frozen_features  # noqa: E402

# name -> (which factor it varies, environment added to the child process).
# `ATEN_CPU_CAPABILITY` is torch's own dispatch for its vectorised kernels;
# `ONEDNN_MAX_CPU_ISA` caps oneDNN (convolution); `MKL_ENABLE_INSTRUCTIONS` caps the MKL that
# torch's matrix products go through; `OPENBLAS_CORETYPE` and `NPY_DISABLE_CPU_FEATURES` are
# numpy's, which the float64 probe runs on. Thread variables set torch's intra-op pool.
CONDITIONS: dict[str, tuple[str, dict[str, str]]] = {
    "as_is": ("none", {}),
    "as_is_again": ("none", {}),
    "threads_1": ("threads", {"OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}),
    "threads_2": ("threads", {"OMP_NUM_THREADS": "2", "MKL_NUM_THREADS": "2"}),
    "threads_4": ("threads", {"OMP_NUM_THREADS": "4", "MKL_NUM_THREADS": "4"}),
    "aten_default": ("instruction_set", {"ATEN_CPU_CAPABILITY": "default"}),
    "onednn_sse41": ("instruction_set", {"ONEDNN_MAX_CPU_ISA": "SSE41"}),
    "mkl_sse42": ("instruction_set", {"MKL_ENABLE_INSTRUCTIONS": "SSE4_2"}),
    "mkl_avx": ("instruction_set", {"MKL_ENABLE_INSTRUCTIONS": "AVX"}),
    "all_torch_isa_lowered": (
        "instruction_set",
        {"ATEN_CPU_CAPABILITY": "default", "ONEDNN_MAX_CPU_ISA": "SSE41", "MKL_ENABLE_INSTRUCTIONS": "SSE4_2"},
    ),
    "numpy_openblas_nehalem": ("instruction_set_numpy", {"OPENBLAS_CORETYPE": "NEHALEM"}),
    "numpy_no_avx2_fma": ("instruction_set_numpy", {"NPY_DISABLE_CPU_FEATURES": "AVX2 FMA3"}),
    "numpy_both_lowered": (
        "instruction_set_numpy",
        {"OPENBLAS_CORETYPE": "NEHALEM", "NPY_DISABLE_CPU_FEATURES": "AVX2 FMA3"},
    ),
}
# Conditions that only touch numpy cannot change torch's forward pass; they skip extraction.
_REPLAY_ONLY = {name for name, (factor, _) in CONDITIONS.items() if factor == "instruction_set_numpy"}
_VARIED = sorted({key for _, env in CONDITIONS.values() for key in env})


def _worker(out: Path, replay_only: bool, limit: int | None) -> int:
    import check_dinov2_reextraction as chk

    blocks = chk.needed_frames()
    ids = chk.all_frame_ids(blocks)
    frozen = load_frozen_features(ids)
    payload: dict[str, Any] = {"replay": chk.predictions_from(frozen, blocks)}
    if not replay_only:
        import torch

        fresh, input_sha256 = chk._extract_fresh(ids[:limit] if limit else ids)
        payload.update(
            features=fresh,
            input_sha256=input_sha256,
            torch_num_threads=torch.get_num_threads(),
            torch_cpu_capability=torch.backends.cpu.get_cpu_capability(),
        )
    out.write_text(json.dumps(payload))
    return 0


def summarise(
    payload: dict[str, Any],
    frozen: dict[str, list[float]],
    frozen_input_sha256: dict[str, str],
    blocks: dict[str, list[str]],
    committed: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """One condition against the committed features and predictions. Pure."""
    import check_dinov2_reextraction as chk

    replay = {name: chk.compare_predictions(committed[name], payload["replay"][name]) for name in blocks}
    summary: dict[str, Any] = {
        "replay_on_frozen_features": {
            "n_class_changed": sum(b["n_class_changed"] for b in replay.values()),
            "n_confidences": sum(b["n"] for b in replay.values()),
            "n_confidence_bit_identical": sum(b["n_confidence_bit_identical"] for b in replay.values()),
            "max_abs_confidence_diff": max(b["max_abs_confidence_diff"] for b in replay.values()),
        }
    }
    if "features" in payload:
        fresh = payload["features"]
        # With `--limit` only some frames were extracted: compare those, in each block's order.
        frozen = {fid: frozen[fid] for fid in fresh}
        blocks = {name: [fid for fid in ids if fid in fresh] for name, ids in blocks.items()}
        committed = {name: [r for r in rows if r["frame_id"] in fresh] for name, rows in committed.items()}
        features = chk.compare_features(frozen, fresh)
        predictions = {
            name: chk.compare_predictions(committed[name], rows)
            for name, rows in chk.predictions_from(fresh, blocks).items()
            if rows
        }
        summary["torch_num_threads"] = payload["torch_num_threads"]
        summary["torch_cpu_capability"] = payload["torch_cpu_capability"]
        summary["fresh_extraction"] = {
            "n_inputs_differing": sum(1 for fid in frozen if frozen_input_sha256[fid] != payload["input_sha256"][fid]),
            "n_frames": features["n_frames"],
            "n_frames_bit_identical": features["n_frames_bit_identical"],
            "max_abs_feature_diff": features["max_abs_diff"],
            "mean_abs_feature_diff": features["mean_abs_diff"],
            "n_confidences": sum(b["n"] for b in predictions.values()),
            "n_class_changed": sum(b["n_class_changed"] for b in predictions.values()),
            "max_abs_confidence_diff": max(b["max_abs_confidence_diff"] for b in predictions.values()),
        }
    return summary


def run(out: Path, names: list[str], limit: int | None) -> int:
    import check_dinov2_reextraction as chk

    blocks = chk.needed_frames()
    ids = chk.all_frame_ids(blocks)
    frozen = load_frozen_features(ids)
    stored = json.loads(FROZEN_FEATURES_PATH.read_text())
    committed = chk.committed_rows()
    # The child's environment is the parent's with every varied variable removed, then the
    # condition's own added: a condition is exactly its stated difference from "as_is".
    base_env = {k: v for k, v in os.environ.items() if k not in _VARIED}
    conditions: dict[str, Any] = {}
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for name in names:
            factor, env = CONDITIONS[name]
            path = Path(tmp) / f"{name}.json"
            argv = [sys.executable, __file__, "--worker", str(path)]
            if name in _REPLAY_ONLY:
                argv.append("--replay-only")
            if limit:
                argv += ["--limit", str(limit)]
            print(f"[kernel-experiment] {name}: {env or 'no change'}", flush=True)
            done = subprocess.run(argv, env={**base_env, **env}, check=False)
            if done.returncode != 0:
                print(f"[kernel-experiment] {name} exited {done.returncode}", file=sys.stderr)
                return 1
            conditions[name] = {
                "factor": factor,
                "environment_added": env,
                **summarise(json.loads(path.read_text()), frozen, stored["input_sha256"], blocks, committed),
            }
            # Written after every condition, so a run that is stopped leaves a true report of
            # the conditions that finished; `conditions_requested` says what was asked for.
            report = {
                "what": (
                    "One machine, the same frames, weights and library versions; each condition is a "
                    "fresh process with the named environment variables added. Fresh DINOv2 features "
                    "and the committed probe's confidences are compared with the committed ones. "
                    "scripts/dinov2_kernel_experiment.py, D130. Not a gate."
                ),
                "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "environment": chk.environment(),
                "frozen_features": {"path": str(FROZEN_FEATURES_PATH), "sha256": FROZEN_FEATURES_SHA256},
                "frames_extracted_per_condition": (
                    f"the first {limit} of the {len(ids)} frozen frame ids in sorted order" if limit else f"all {len(ids)}"
                ),
                "conditions_requested": names,
                "conditions": conditions,
            }
            out.write_text(json.dumps(report, indent=2) + "\n")
            print(f"[kernel-experiment] {name} done; report at {out} has {len(conditions)} of {len(names)}", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, help="write the report to this JSON file")
    parser.add_argument("--only", nargs="*", choices=sorted(CONDITIONS), help="run these conditions only")
    parser.add_argument(
        "--limit", type=int, default=None, help="extract only the first N frozen frame ids (sorted); the replay always covers all"
    )
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--replay-only", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.worker is not None:
        return _worker(args.worker, args.replay_only, args.limit)
    if args.out is None:
        parser.error("--out is required")
    return run(args.out, args.only or list(CONDITIONS), args.limit)


if __name__ == "__main__":
    sys.exit(main())
