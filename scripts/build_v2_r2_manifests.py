"""Build the two blind frame manifests the v2 follow-up labels from (`docs/PREREG-V2.md`).

Two outputs, both plain `FrameRef` arrays in the same on-disk shape as every other file under
`data/membership/` (`vernier.sampling.membership.write_membership`'s layout), so the labelling
CLI reads them with the adapter it already uses:

- `data/membership/V2-R2-153.json` -- every frame the first rater (`R1`) has already
  primary-labelled, for the second rater (`R2`) to label blind.
- `data/membership/V2-EXTRA-117.json` -- the next frames of the frozen `G200-ego` and
  `G200-epic` pools, in their frozen seed-777 order, that take each arm to the registered
  per-arm gold target. Both raters label these.

**What is read from R1's label file, and what is not.** `frame_id`, and nothing else. The
labels are parsed as raw JSON and one key is taken from each record; the file is never
validated into `HumanLabel`, so no answer field is ever bound to a name in this module. Every
other field of an output record comes from the frozen `G200-*` membership files. The output is
then checked, key by key, against `FrameRef`'s own field set, and against an explicit list of
answer fields that must not appear -- a manifest that carried R1's answers would unblind R2.

**Order.** `V2-R2-153` is sorted by `(sample, frame_id)`, which deliberately discards R1's
labelling order (R1's order separates the two batches the pre-registration compares, and that
is R1 metadata R2's manifest has no business carrying). `V2-EXTRA-117` keeps the frozen pool
order, `G200-ego` first, because "the next frames in frozen order" is its definition. Neither
order is the order a rater sees: `scripts/human_labels_cli.py --frame-manifest` reshuffles per
`(seed, rater, pass, manifest stem)`.

**Coverage check.** Every manifest frame must already have a live `Qwen3-VL` response in
`data/gold_judged/<sample>.P0b.json` and both a stored `gemini-2.5-flash` label and a
`Qwen3-VL` label in `space/public/data/frames.json`. If that holds the v2 analysis needs no
new judge call. `data/rung1_stored_labels.json` is *not* where a gold frame's vendor label
lives -- it holds the `E10k-*` arms, disjoint from the gold pools by construction
(`scripts/margin_analysis.py`, D089) -- so the check asserts that disjointness instead.

Usage:

    python3 scripts/build_v2_r2_manifests.py           # write both manifests (first build only)
    python3 scripts/build_v2_r2_manifests.py --check   # verify the committed files, write nothing

Deterministic: no clock, no RNG, no network. Same inputs, byte-identical outputs.

**The manifests are frozen once written.** `docs/PREREG-V2.md` records their hashes. R1's
label file grows when R1 labels the extension, and a rebuild from the grown file would fold
the extension into the first manifest; so a plain run refuses to replace an existing manifest
with different bytes, and `--check` takes the already-labelled set from the committed
`V2-R2-153.json` itself -- then confirms R1's label file still covers every one of those
frames and holds nothing outside the two manifests.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from vernier.models import FrameRef

_MEMBERSHIP_ROOT = Path("data/membership")
_R1_PRIMARY_LABELS = Path("data/labels/caio/primary.json")
_GOLD_JUDGED_ROOT = Path("data/gold_judged")
_FRAMES_PATH = Path("space/public/data/frames.json")
_STORED_LABELS_PATH = Path("data/rung1_stored_labels.json")

R2_MANIFEST = "V2-R2-153"
EXTRA_MANIFEST = "V2-EXTRA-117"

# The three frozen gold pools, in the order the outputs list them.
GOLD_SAMPLES: tuple[str, ...] = ("G200-ego", "G200-ego4d", "G200-epic")

# docs/PREREG-V2.md, M-V2: the fixed per-arm gold target on the two arms the registered margin
# compares. `G200-ego4d` is not extended.
PER_ARM_TARGET: dict[str, int] = {"G200-ego": 120, "G200-epic": 120}

# Fields of a `HumanLabel` that are an answer, or metadata about how an answer was given. None
# may appear in a manifest. `frame_id` is the one `HumanLabel` field a manifest shares.
FORBIDDEN_FIELDS: frozenset[str] = frozenset(
    {
        "hands_visible",
        "manipulation",
        "note",
        "notes",
        "edge_case",
        "difficulty",
        "rater",
        "pass",
        "pass_",
        "rubric_rev",
        "labelled_at",
        "seconds_spent",
    }
)

_FRAME_LIST_ADAPTER = TypeAdapter(list[FrameRef])


class ManifestError(RuntimeError):
    """A manifest could not be built, or a built manifest failed one of its checks."""


def r1_primary_frame_ids(labels_path: Path = _R1_PRIMARY_LABELS) -> list[str]:
    """The `frame_id` of every R1 primary label, in file order. Reads no other key."""
    records = json.loads(labels_path.read_text())
    frame_ids = [record["frame_id"] for record in records]
    if len(set(frame_ids)) != len(frame_ids):
        raise ManifestError(f"{labels_path} labels a frame_id more than once")
    return frame_ids


def _load_pool(sample: str, membership_root: Path) -> list[FrameRef]:
    return _FRAME_LIST_ADAPTER.validate_json((membership_root / f"{sample}.json").read_bytes())


def build_manifests(
    labelled_ids: list[str], membership_root: Path = _MEMBERSHIP_ROOT
) -> tuple[list[FrameRef], list[FrameRef]]:
    """`(already-labelled frames, extension frames)` from the frozen pools.

    The first list is every pool frame whose id is in `labelled_ids`, sorted by
    `(sample, frame_id)`. The second is, per arm in `PER_ARM_TARGET`, the first frames of that
    pool in frozen order that are not already labelled, as many as take the arm to its target.
    """
    labelled = set(labelled_ids)
    pools = {sample: _load_pool(sample, membership_root) for sample in GOLD_SAMPLES}

    already = [frame for sample in GOLD_SAMPLES for frame in pools[sample] if frame.frame_id in labelled]
    unresolved = labelled - {frame.frame_id for frame in already}
    if unresolved:
        raise ManifestError(
            f"{len(unresolved)} labelled frame_id(s) are in no frozen G200-* pool: {sorted(unresolved)[:3]}"
        )
    already.sort(key=lambda frame: (frame.sample, frame.frame_id))

    extra: list[FrameRef] = []
    for sample, target in PER_ARM_TARGET.items():
        have = sum(1 for frame in already if frame.sample == sample)
        need = target - have
        if need < 0:
            raise ManifestError(f"{sample} already has {have} labelled frames, above its target {target}")
        remainder = [frame for frame in pools[sample] if frame.frame_id not in labelled]
        if len(remainder) < need:
            raise ManifestError(f"{sample} has {len(remainder)} unlabelled frames left, {need} needed")
        extra.extend(remainder[:need])
    return already, extra


def render(frames: list[FrameRef]) -> bytes:
    """The exact bytes of a manifest file -- `write_membership`'s serialisation."""
    return _FRAME_LIST_ADAPTER.dump_json(frames)


def assert_blind(payload: bytes) -> None:
    """Every record carries exactly `FrameRef`'s fields and none of a label's."""
    allowed = set(FrameRef.model_fields)
    overlap = allowed & FORBIDDEN_FIELDS
    if overlap:
        raise ManifestError(f"FrameRef itself now carries label fields: {sorted(overlap)}")
    records: list[dict[str, Any]] = json.loads(payload)
    for record in records:
        keys = set(record)
        leaked = keys & FORBIDDEN_FIELDS
        if leaked:
            raise ManifestError(f"manifest record {record.get('frame_id')!r} carries label fields: {sorted(leaked)}")
        if keys != allowed:
            raise ManifestError(
                f"manifest record {record.get('frame_id')!r} is not a bare FrameRef: "
                f"unexpected {sorted(keys - allowed)}, missing {sorted(allowed - keys)}"
            )


def coverage_gaps(
    frames: list[FrameRef],
    gold_judged_root: Path = _GOLD_JUDGED_ROOT,
    frames_path: Path = _FRAMES_PATH,
    stored_labels_path: Path = _STORED_LABELS_PATH,
) -> list[str]:
    """One line per frame the committed judge artifacts do not already cover. Empty means the
    v2 analysis needs no new judge call for these frames."""
    gaps: list[str] = []
    qwen_ok: dict[str, set[str]] = {}
    for sample in sorted({frame.sample for frame in frames}):
        responses = json.loads((gold_judged_root / f"{sample}.P0b.json").read_text())
        qwen_ok[sample] = {r["frame_id"] for r in responses if r["status"] == "ok"}
    space = {f["id"]: f for f in json.loads(frames_path.read_text())}
    stored_ids = {r["frame_id"] for r in json.loads(stored_labels_path.read_text())}

    for frame in frames:
        fid = frame.frame_id
        if fid not in qwen_ok[frame.sample]:
            gaps.append(f"{fid}: no ok Qwen3-VL response in {gold_judged_root}/{frame.sample}.P0b.json")
        entry = space.get(fid)
        if entry is None:
            gaps.append(f"{fid}: absent from {frames_path}")
        else:
            if not entry.get("g"):
                gaps.append(f"{fid}: no stored gemini-2.5-flash label in {frames_path}")
            if (entry.get("q") or {}).get("s") != "ok":
                gaps.append(f"{fid}: no ok Qwen3-VL label in {frames_path}")
        if fid in stored_ids:
            gaps.append(f"{fid}: also in {stored_labels_path}, so not disjoint from the unlabelled E10k arm")
    return gaps


def _counts(frames: list[FrameRef]) -> dict[str, int]:
    return {sample: sum(1 for f in frames if f.sample == sample) for sample in sorted({f.sample for f in frames})}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--check",
        action="store_true",
        help="rebuild in memory and compare byte-for-byte against the committed manifests; write nothing",
    )
    args = parser.parse_args(argv)

    r1_ids = r1_primary_frame_ids(_R1_PRIMARY_LABELS)
    if args.check:
        frozen_path = _MEMBERSHIP_ROOT / f"{R2_MANIFEST}.json"
        if not frozen_path.is_file():
            raise ManifestError(f"{frozen_path} does not exist; nothing to check")
        seed_ids = [f.frame_id for f in _FRAME_LIST_ADAPTER.validate_json(frozen_path.read_bytes())]
    else:
        seed_ids = r1_ids
    already, extra = build_manifests(seed_ids)
    outputs = {R2_MANIFEST: already, EXTRA_MANIFEST: extra}

    if {f.frame_id for f in already} & {f.frame_id for f in extra}:
        raise ManifestError("the two manifests share a frame")
    gaps = coverage_gaps(already + extra)
    if gaps:
        raise ManifestError("manifest frames the committed judge artifacts do not cover:\n  " + "\n  ".join(gaps))

    status = 0
    if args.check:
        missing = {f.frame_id for f in already} - set(r1_ids)
        outside = set(r1_ids) - {f.frame_id for f in already + extra}
        if missing:
            print(f"{_R1_PRIMARY_LABELS}: no longer labels {len(missing)} frame(s) of {R2_MANIFEST}")
            status = 1
        if outside:
            print(f"{_R1_PRIMARY_LABELS}: labels {len(outside)} frame(s) outside both manifests")
            status = 1
    for name, frames in outputs.items():
        payload = render(frames)
        assert_blind(payload)
        path = _MEMBERSHIP_ROOT / f"{name}.json"
        if args.check:
            same = path.is_file() and path.read_bytes() == payload
            print(f"{path}: {'matches' if same else 'DIFFERS FROM'} a fresh build  ({len(frames)} frames, {_counts(frames)})")
            status |= 0 if same else 1
        elif path.is_file() and path.read_bytes() != payload:
            raise ManifestError(
                f"{path} exists and differs from this build. It is frozen by docs/PREREG-V2.md; "
                "run with --check, do not rebuild it."
            )
        else:
            path.write_bytes(payload)
            print(f"wrote {path}  ({len(frames)} frames, {_counts(frames)})")
    print(f"coverage: all {len(already) + len(extra)} frames have committed gemini-2.5-flash and Qwen3-VL labels")
    return status


if __name__ == "__main__":
    sys.exit(main())
