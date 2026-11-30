"""Interactive CLI for Wave 3's 600 primary + 100 retest human labels (`docs/RUBRIC.md` v1.2.0).

Never automated, by design (`AGENTS.md`) -- this is the actual driver a human rater runs, one
frame at a time: shows the real frame image (opened in the OS's default viewer), prompts for
both tasks plus edge-case tags, difficulty, and a note, times the frame automatically (wall
clock between the image being shown and the label being submitted -- more honest than a
self-reported guess, per RUBRIC.md's "the honest input to any cost claim"), and writes the
result via the real `HumanLabelStore`.

Never displays judge output -- there is no code path here that could (this module never
imports `vernier.judges`, same guarantee as `labels/tool.py` itself).

Usage: `python3 scripts/human_labels_cli.py --rater caio --pass primary`
Ctrl-C at any prompt exits cleanly; whatever was already labelled stays labelled, and running
the command again resumes at the next pending frame (`next_frame`'s own pool-shrinking
behaviour -- nothing here tracks progress itself).

**Reduced target, real deviation (`docs/DECISIONS.md` D057)**: Caio declined the pre-registered
600 primary + 100 retest as too much labelling time. Agreed real target: 90 primary (30 each,
balanced across `G200-ego`/`G200-ego4d`/`G200-epic` -- D023's own design already calls this a
*balanced* gold set, so a reduced set stays balanced too rather than falling out of a random
600-frame draw) + 30 retest. `next_frame` pools all three `G200-*` samples together with no
per-sample stop point, so hitting an even 30/30/30 split off the merged pool needs its own
scoping -- `--sample` runs one `G200-*` set in isolation (its own local pending-pool/RNG,
mirroring `labels/tool.py`'s own pattern rather than editing its frozen functions, D033's
established convention); `--stop-after N` stops cleanly after N real labels this run,
regardless of what remains in the pool. Recommended real usage for the reduced target:

    python3 scripts/human_labels_cli.py --rater caio --pass primary --sample G200-ego --stop-after 30
    python3 scripts/human_labels_cli.py --rater caio --pass primary --sample G200-ego4d --stop-after 30
    python3 scripts/human_labels_cli.py --rater caio --pass primary --sample G200-epic --stop-after 30
    python3 scripts/human_labels_cli.py --rater caio --pass retest --stop-after 30

Omitting `--sample` keeps the original merged-pool behaviour (still real, still useful for the
full pre-registered run if that ever changes back).

**Real correctness gap found and fixed (`docs/DECISIONS.md` D058)**: the reduced target above
broke intra-rater reliability. `R100`'s fixed 100-frame membership was drawn assuming the *full*
600-frame primary pass (under which `R100` -- itself a subset of the 600 -- is always fully
overlapped by whatever's already primary-labelled). At 93/600 primary, a `--pass retest` run
against `R100`'s real fixed pool landed on only ~4 frames also present in the primary labels
(matching the ~93/600 * 30 expected-by-chance overlap) -- nowhere near enough to say anything
about "does human gold disagree with itself," the pre-registration's own *first* falsification
check. Fixed with `--retest-from-primary`: draws its pool from whatever this rater has *already
primary-labelled* (real, on-disk, via `HumanLabelStore`), not `R100`'s fixed membership --
guaranteeing every retest label overlaps a real primary one. Real usage:

    python3 scripts/human_labels_cli.py --rater caio --pass retest --retest-from-primary --stop-after 30

**v2 follow-up: a fixed frame manifest and an enforced retest gap (`docs/PREREG-V2.md`)**:
`--frame-manifest PATH` labels exactly the frames in one manifest file -- a JSON array of
`FrameRef` records, the same shape as every file under `data/membership/` -- and nothing else.
That is how a second rater labels the frames the first rater already did
(`data/membership/V2-R2-153.json`) and how both raters label the registered extension
(`data/membership/V2-EXTRA-117.json`), without either one walking the whole 200-frame pools.
A manifest carries frame identity only (`scripts/build_v2_r2_manifests.py` checks that), so
this path opens two things: the manifest, and `data/labels/<rater>/` for the `--rater` given.
It has no read path to any other rater's directory, and a rater id that could name one
(`..`, a path separator) is refused. The order is a fresh shuffle seeded on
`(777, rater, pass, manifest stem)`: fixed for one rater across interrupted runs, different
between raters, and independent of the order the manifest file lists its frames in. With
`--pass retest` the pool narrows to the manifest frames this rater has already
primary-labelled, D058's rule.

`--min-separation-days FLOAT` (retest only, with `--retest-from-primary` or `--frame-manifest`)
withholds a frame until this rater's own primary label for it is at least that many days old,
by the `labelled_at` the primary pass recorded. D076's protocol asked for seven days and got
a median of 2.4 hours because nothing enforced it; this is the enforcement. Real usage:

    python3 scripts/human_labels_cli.py --rater r2 --pass primary --frame-manifest data/membership/V2-R2-153.json
    python3 scripts/human_labels_cli.py --rater r2 --pass retest --frame-manifest data/membership/V2-R2-153.json --min-separation-days 7 --stop-after 50

**Manifest runs are audited and resume-checked (`docs/R2-TOOLING.md`)**: every
`--frame-manifest` run appends to `data/labels/<rater>/audit.jsonl`, a hash-chained log
(`vernier.labels.audit`) of session starts and ends, each frame shown, and each label written
with the SHA-256 of the pass file after the write. It never holds an answer. Before the first
frame of a run the CLI refuses to continue if the log's chain does not verify, if a registered
manifest's bytes are not the ones `docs/PREREG-V2.md` records, if the manifest changed since an
earlier session of the same pass, or if the pass file is not byte-for-byte what the log last
saw -- a label file edited outside this CLI. `--accept-store-drift` continues past the last of
those and writes the before and after hashes into the log; it does not hide the edit. A rater
id that names a model is refused in every mode: a judge's output is never a human label.
`scripts/r2_audit.py` reads the log back against the label files.
"""

from __future__ import annotations

import argparse
import math
import random
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from vernier.labels.audit import AuditLog, AuditLogError, sha256_bytes, sha256_file
from vernier.labels.rules import ZERO_HANDS_RULE, violates_zero_hands_rule
from vernier.labels.store import HumanLabelStore
from vernier.labels.tool import next_frame, record_label
from vernier.sampling.membership import load_membership
from vernier.models import EdgeCaseTag, FrameRef, PassType
from vernier.sampling.draw import SampleName, image_bytes_for

# Re-declared, not imported, matching `labels/tool.py`'s own `_LABEL_STORE_ROOT`/
# `_MEMBERSHIP_ROOT`/`_SEED` -- D033's no-shared-file-edits convention already established
# across this codebase for small constants like these.
_LABEL_STORE_ROOT = Path("data/labels")
_MEMBERSHIP_ROOT = Path("data/membership")
_SEED = 777

# D057's reduced-target samples -- the same three sets `labels/tool.py`'s merged "primary" pool
# draws from, exposed here individually so `--sample` can scope one at a time.
_PRIMARY_SAMPLES: tuple[SampleName, ...] = ("G200-ego", "G200-ego4d", "G200-epic")


def _scoped_pending_frames(sample: SampleName, pass_: PassType, rater: str) -> list[FrameRef]:
    """Real pending pool for one specific `G200-*` sample, mirroring `labels.tool._pending_frames`
    but scoped instead of merged -- needed for D057's balanced reduced target (30/arm), since
    the merged pool has no per-sample stop point."""
    store = HumanLabelStore(_LABEL_STORE_ROOT / rater)
    pool = load_membership(sample, _MEMBERSHIP_ROOT)
    return [f for f in pool if not store.has_label(f.frame_id, pass_)]


def _scoped_next_frame(sample: SampleName, pass_: PassType, rater: str) -> FrameRef | None:
    """Same contract as `labels.tool.next_frame`, scoped to one sample: deterministic per
    (rater, pass_, sample), returns the same frame on repeated calls until a label is recorded
    for it, `None` once that sample's pool is exhausted."""
    pending = _scoped_pending_frames(sample, pass_, rater)
    if not pending:
        return None
    return random.Random(f"{_SEED}:{rater}:{pass_}:{sample}").choice(pending)


def _primary_labelled_frame_ids(rater: str) -> set[str]:
    return {label.frame_id for label in HumanLabelStore(_LABEL_STORE_ROOT / rater).read_pass("primary")}


def _frames_by_id(frame_ids: set[str]) -> dict[str, FrameRef]:
    """Resolve `frame_ids` to their real `FrameRef`s by scanning the three `G200-*` membership
    pools -- the only place a primary-labelled frame's full record lives; `HumanLabel` itself
    stores only `frame_id` (D058)."""
    found: dict[str, FrameRef] = {}
    for sample in _PRIMARY_SAMPLES:
        for frame in load_membership(sample, _MEMBERSHIP_ROOT):
            if frame.frame_id in frame_ids:
                found[frame.frame_id] = frame
    return found


def _retest_from_primary_pending_frames(rater: str) -> list[FrameRef]:
    """D058: the real fix for broken intra-rater overlap at a reduced primary target -- this
    pool is whatever the rater has *already primary-labelled* (real, on-disk), not `R100`'s
    fixed membership, guaranteeing every retest label overlaps a real primary one."""
    store = HumanLabelStore(_LABEL_STORE_ROOT / rater)
    resolved = _frames_by_id(_primary_labelled_frame_ids(rater))
    return [f for fid, f in resolved.items() if not store.has_label(fid, "retest")]


def _retest_from_primary_next_frame(rater: str) -> FrameRef | None:
    pending = _retest_from_primary_pending_frames(rater)
    if not pending:
        return None
    return random.Random(f"{_SEED}:{rater}:retest-from-primary").choice(pending)


# --- v2: a fixed frame manifest, and an enforced primary-to-retest gap (docs/PREREG-V2.md) ---

_FRAME_LIST_ADAPTER = TypeAdapter(list[FrameRef])


def _validate_rater_id(rater: str) -> None:
    """`rater` becomes a directory name under `_LABEL_STORE_ROOT`. Refuse one that could resolve
    to a different rater's directory -- the per-rater store is the only thing standing between
    one rater and another's answers, so the id is not allowed to be a path."""
    if not rater or rater in (".", "..") or "/" in rater or "\\" in rater or rater != rater.strip():
        raise ValueError(f"rater id {rater!r} must be a plain name, not a path")
    named = [fragment for fragment in _MODEL_NAME_FRAGMENTS if fragment in rater.lower()]
    if named:
        raise ValueError(
            f"rater id {rater!r} names a model ({', '.join(named)}). A rater is a person: a judge's "
            "or any model's output is never recorded as a human label (AGENTS.md rule 3)"
        )


# Substrings that mark a rater id as a model rather than a person. `adjudication`
# (docs/PREREG-V2.md's consensus rater id) contains none of them.
_MODEL_NAME_FRAGMENTS: tuple[str, ...] = (
    "gemini",
    "qwen",
    "gpt",
    "claude",
    "llm",
    "vlm",
    "judge",
    "model",
    "dinov2",
    "probe",
)

# docs/PREREG-V2.md's "Frozen inputs" table. Pinned here so a run on a registered manifest name
# whose bytes have changed stops before a frame is shown; tests/test_r2_audit.py holds these
# against both that table and the committed files.
_REGISTERED_MANIFEST_SHA256: dict[str, str] = {
    "V2-R2-153": "616b2a94ef0c1235eedb1cfd6458a44e06e64595192585691e568f787941616e",
    "V2-EXTRA-117": "103b350d2a12f9b224d72b8c6c965c9261182e637b62a8ae2fe608a973bf23f1",
}


def _check_registered_manifest(manifest: Path) -> None:
    expected = _REGISTERED_MANIFEST_SHA256.get(manifest.stem)
    actual = sha256_bytes(manifest.read_bytes())
    if expected is not None and actual != expected:
        raise ValueError(
            f"{manifest} is not the manifest docs/PREREG-V2.md registers under that name "
            f"(sha256 {actual}, registered {expected})"
        )


def _pass_file(rater: str, pass_: PassType) -> Path:
    return _LABEL_STORE_ROOT / rater / f"{pass_}.json"


def _resume_problems(
    events: list[dict[str, Any]], manifest: Path, pass_: PassType, rater: str
) -> tuple[list[str], list[str]]:
    """`(problems that always stop the run, store-drift problems --accept-store-drift waives)`,
    from what earlier sessions wrote to the audit log against what is on disk now."""
    fatal: list[str] = []
    drift: list[str] = []
    current_manifest = sha256_bytes(manifest.read_bytes())
    for event in events:
        if (
            event.get("event") == "session_start"
            and event.get("manifest") == manifest.stem
            and event.get("pass") == pass_
            and event.get("manifest_sha256") != current_manifest
        ):
            fatal.append(
                f"{manifest} changed since the session at {event.get('at')}: an earlier part of this "
                "pass was labelled from different bytes, so its order and frame set are not this one's"
            )
            break
    seen = [e for e in events if e.get("pass") == pass_ and "store_sha256" in e]
    if seen:
        recorded, current = seen[-1]["store_sha256"], sha256_file(_pass_file(rater, pass_))
        if recorded != current:
            drift.append(
                f"{_pass_file(rater, pass_)} is not the file the audit log last saw "
                f"(sha256 {current}, logged {recorded} at {seen[-1].get('at')}): it was changed "
                "outside a --frame-manifest run"
            )
    return fatal, drift


def _manifest_progress(manifest: Path, pass_: PassType, rater: str) -> tuple[int, int, int]:
    """`(frames in the manifest, labelled by this rater in this pass, still pending)`."""
    frames = _load_frame_manifest(manifest)
    done = {label.frame_id for label in HumanLabelStore(_LABEL_STORE_ROOT / rater).read_pass(pass_)}
    n_done = sum(1 for frame in frames if frame.frame_id in done)
    return len(frames), n_done, len(_manifest_pending_frames(manifest, pass_, rater))


def _manifest_position(manifest: Path, pass_: PassType, rater: str, frame_id: str) -> int:
    """Where `frame_id` sits in this rater's order for the manifest, counting from zero."""
    order = _manifest_order(_load_frame_manifest(manifest), manifest, pass_, rater)
    return [frame.frame_id for frame in order].index(frame_id)


def _load_frame_manifest(manifest: Path) -> list[FrameRef]:
    """The frames of one manifest file: a JSON array of `FrameRef` records, as written by
    `sampling.membership.write_membership` or `scripts/build_v2_r2_manifests.py`. `FrameRef`
    forbids extra fields, so a file carrying anything beyond frame identity fails to load."""
    frames = _FRAME_LIST_ADAPTER.validate_json(manifest.read_bytes())
    if not frames:
        raise ValueError(f"frame manifest {manifest} is empty")
    frame_ids = [f.frame_id for f in frames]
    if len(set(frame_ids)) != len(frame_ids):
        raise ValueError(f"frame manifest {manifest} lists a frame_id more than once")
    return frames


def _manifest_order(frames: list[FrameRef], manifest: Path, pass_: PassType, rater: str) -> list[FrameRef]:
    """The whole manifest in the order this `(rater, pass_, manifest)` sees it. Sorted by
    `frame_id` first so the result does not depend on the order the file happens to list its
    frames in, then shuffled on `(_SEED, rater, pass_, manifest stem)`. Shuffling the full
    manifest once -- not choosing from whatever is still pending -- is what keeps the order
    fixed across interrupted runs."""
    ordered = sorted(frames, key=lambda f: f.frame_id)
    random.Random(f"{_SEED}:{rater}:{pass_}:{manifest.stem}").shuffle(ordered)
    return ordered


def _manifest_pending_frames(manifest: Path, pass_: PassType, rater: str) -> list[FrameRef]:
    """Manifest frames this rater has not labelled in `pass_` yet, in `_manifest_order`. Reads
    `_LABEL_STORE_ROOT / rater` and nothing else under `_LABEL_STORE_ROOT`. For `retest`, only
    frames this rater has already primary-labelled are eligible (D058: a retest label with no
    primary label to compare against measures nothing)."""
    store = HumanLabelStore(_LABEL_STORE_ROOT / rater)
    done = {label.frame_id for label in store.read_pass(pass_)}
    pending = [f for f in _manifest_order(_load_frame_manifest(manifest), manifest, pass_, rater) if f.frame_id not in done]
    if pass_ == "retest":
        primary = _primary_labelled_frame_ids(rater)
        pending = [f for f in pending if f.frame_id in primary]
    return pending


def _primary_labelled_at(rater: str) -> dict[str, datetime]:
    """When this rater primary-labelled each frame. Timestamps only -- no answer is read out."""
    return {
        label.frame_id: label.labelled_at
        for label in HumanLabelStore(_LABEL_STORE_ROOT / rater).read_pass("primary")
    }


def _separated_frames(
    pending: list[FrameRef], rater: str, min_separation_days: float, now: datetime
) -> tuple[list[FrameRef], datetime | None]:
    """Split `pending` on the retest gap: `(frames old enough to retest now, the earliest moment
    a withheld frame becomes eligible)`. The second is `None` when nothing is withheld. A frame
    with no primary label of this rater's is never eligible -- there is no gap to measure."""
    labelled_at = _primary_labelled_at(rater)
    gap = timedelta(days=min_separation_days)
    eligible: list[FrameRef] = []
    next_eligible: datetime | None = None
    for frame in pending:
        primary_at = labelled_at.get(frame.frame_id)
        if primary_at is None:
            continue
        eligible_at = primary_at + gap
        if eligible_at <= now:
            eligible.append(frame)
        elif next_eligible is None or eligible_at < next_eligible:
            next_eligible = eligible_at
    return eligible, next_eligible


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _select_frame(
    rater: str,
    pass_: PassType,
    sample: SampleName | None,
    retest_from_primary: bool,
    frame_manifest: Path | None,
    min_separation_days: float | None,
) -> FrameRef | None:
    """The next frame for whichever pool is in play, or `None` when it has nothing to offer
    right now -- exhausted, or (under `min_separation_days`) every remaining frame withheld."""
    if frame_manifest is None and min_separation_days is None:
        if sample is not None:
            return _scoped_next_frame(sample, pass_, rater)
        if retest_from_primary:
            return _retest_from_primary_next_frame(rater)
        return next_frame(pass_=pass_, rater=rater)

    if frame_manifest is not None:
        pending = _manifest_pending_frames(frame_manifest, pass_, rater)
    else:
        pending = _retest_from_primary_pending_frames(rater)

    if min_separation_days is not None:
        eligible, next_eligible = _separated_frames(pending, rater, min_separation_days, _now())
        if not eligible and next_eligible is not None:
            print(
                f"\nno frame is retestable yet: {len(pending)} pending, every one primary-labelled "
                f"less than {min_separation_days:g} day(s) ago. The first becomes eligible at "
                f"{next_eligible.isoformat(timespec='seconds')}."
            )
        pending = eligible

    if not pending:
        return None
    if frame_manifest is not None:
        return pending[0]
    return random.Random(f"{_SEED}:{rater}:retest-from-primary").choice(pending)


_EDGE_CASE_TAGS: tuple[EdgeCaseTag, ...] = (
    "partial",
    "glove",
    "tool-occlusion",
    "reflection",
    "blur",
    "edge",
    "undecidable",
    "idle-grip",
    "gesture",
    "self-contact",
    "between-actions",
    "dark",
    "other-person",
)

_RUBRIC_REV = "1.2.0"  # docs/RUBRIC.md, frozen alongside PRE-REGISTRATION.md.


def _show_frame(image_bytes: bytes) -> None:
    """Write the real frame image to a fixed scratch path and open it in the OS's default
    viewer. Falls back to just printing the path if no opener is found (`open` on macOS;
    `xdg-open` on Linux) -- the rater can open it manually either way."""
    path = Path(tempfile.gettempdir()) / "vernier_label_frame.jpg"
    path.write_bytes(image_bytes)
    opener = "open" if shutil.which("open") else "xdg-open" if shutil.which("xdg-open") else None
    if opener is None:
        print(f"(no OS image opener found -- open this file manually: {path})")
        return
    subprocess.run([opener, str(path)], check=False)


def _prompt_int_choice(prompt: str, choices: tuple[int, ...]) -> int:
    while True:
        raw = input(prompt).strip()
        try:
            value = int(raw)
        except ValueError:
            print(f"  not a number, try one of {choices}")
            continue
        if value not in choices:
            print(f"  must be one of {choices}")
            continue
        return value


def _prompt_yes_no(prompt: str) -> bool:
    while True:
        raw = input(prompt).strip().lower()
        if raw in ("y", "yes", "true"):
            return True
        if raw in ("n", "no", "false"):
            return False
        print("  answer y/n")


_DIFFICULTY_CHOICES = ("easy", "medium", "hard")


def _prompt_difficulty(prompt: str) -> str:
    """Closed-set input (`CONTRACTS.md`: `difficulty` in {`easy`,`medium`,`hard`}) -- a blank
    default silently swallowed a stray keystroke into a real committed typo (`"emedium"`,
    `docs/DECISIONS.md` D064) when this was a bare free-text `input()`. Re-prompts instead of
    guessing, the same discipline `_prompt_int_choice`/`_prompt_edge_case_tags` already use."""
    while True:
        raw = input(prompt).strip().lower()
        if not raw:
            return "medium"
        if raw in _DIFFICULTY_CHOICES:
            return raw
        print(f"  must be one of {_DIFFICULTY_CHOICES}")


def _prompt_edge_case_tags() -> list[EdgeCaseTag]:
    print(f"  edge-case tags (comma-separated, blank for none): {', '.join(_EDGE_CASE_TAGS)}")
    while True:
        raw = input("  tags> ").strip()
        if not raw:
            return []
        tags = [t.strip() for t in raw.split(",") if t.strip()]
        bad = [t for t in tags if t not in _EDGE_CASE_TAGS]
        if bad:
            print(f"  not in the closed tag list: {bad} -- RUBRIC.md's list is closed, see above")
            continue
        return tags  # type: ignore[return-value]  # validated against _EDGE_CASE_TAGS above


def _label_one_frame(
    rater: str,
    pass_: PassType,
    sample: SampleName | None = None,
    retest_from_primary: bool = False,
    frame_manifest: Path | None = None,
    min_separation_days: float | None = None,
) -> bool:
    """Returns False when the pool in play is complete, True otherwise. `sample` is `None` by
    default -- the original merged-pool behaviour, unchanged -- and only meaningful for
    `pass_="primary"` (D057's per-arm scoping). `retest_from_primary` (D058) only meaningful for
    `pass_="retest"`: draws from this rater's own already-primary-labelled frames instead of
    `R100`'s fixed membership, so intra-rater agreement has real overlap to measure at a reduced
    primary target. `sample` and `retest_from_primary` are mutually exclusive with each other by
    construction (one only applies to primary, the other only to retest). `frame_manifest`
    (`docs/PREREG-V2.md`) replaces the pool with exactly one manifest file's frames, either
    pass. `min_separation_days` withholds a retest frame until this rater's own primary label
    for it is that old; with it set, False can also mean "nothing is eligible yet"."""
    frame = _select_frame(rater, pass_, sample, retest_from_primary, frame_manifest, min_separation_days)
    if frame is None:
        return False

    image_bytes = image_bytes_for(frame)
    audit: AuditLog | None = None
    audit_fields: dict[str, Any] = {}
    if frame_manifest is not None:
        # Logged before the image is opened: a frame shown and then abandoned is an exposure
        # the audit trail has to hold, even though no label follows it.
        audit = AuditLog(_LABEL_STORE_ROOT / rater)
        audit_fields = {
            "frame_id": frame.frame_id,
            "pass": pass_,
            "manifest": frame_manifest.stem,
            "position": _manifest_position(frame_manifest, pass_, rater, frame.frame_id),
        }
        audit.append("frame_presented", _now().isoformat(), **audit_fields)
    _show_frame(image_bytes)
    start = time.monotonic()

    print(f"\nframe_id: {frame.frame_id}  (sample={frame.sample}, pass={pass_})")
    hands_visible = _prompt_int_choice("hands_visible (0/1/2): ", (0, 1, 2))
    manipulation = _prompt_yes_no("active manipulation (y/n): ")
    while violates_zero_hands_rule(hands_visible, manipulation):
        # docs/DECISIONS.md D078: this pair went unenforced through seven records, two of
        # them in the primary pass. Re-asked rather than silently corrected -- which of the
        # two answers is wrong is the rater's call, not this script's.
        print(f"  {ZERO_HANDS_RULE}. Both answers stand as given; re-enter them.")
        hands_visible = _prompt_int_choice("hands_visible (0/1/2): ", (0, 1, 2))
        manipulation = _prompt_yes_no("active manipulation (y/n): ")
    edge_case = _prompt_edge_case_tags()
    difficulty = _prompt_difficulty("difficulty (easy/medium/hard): ")
    note = input("note (optional): ").strip()

    seconds_spent = int(time.monotonic() - start)
    label = record_label(
        frame=frame,
        rater=rater,
        pass_=pass_,
        rubric_rev=_RUBRIC_REV,
        hands_visible=hands_visible,
        manipulation=manipulation,
        edge_case=edge_case,
        difficulty=difficulty,
        note=note,
        seconds_spent=seconds_spent,
    )
    HumanLabelStore(_LABEL_STORE_ROOT / rater).write(label)
    if audit is not None:
        audit.append(
            "label_recorded",
            _now().isoformat(),
            **audit_fields,
            labelled_at=label.labelled_at.isoformat(),
            seconds_spent=seconds_spent,
            store_sha256=sha256_file(_pass_file(rater, pass_)),
        )
    print(f"  recorded ({seconds_spent}s)")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rater", required=True, help="your name/id, consistent across a pass")
    parser.add_argument("--pass", dest="pass_", required=True, choices=["primary", "retest"])
    parser.add_argument(
        "--sample",
        choices=list(_PRIMARY_SAMPLES),
        default=None,
        help="scope to one G200-* sample only, for a balanced reduced target (D057); "
        "primary only, invalid with --pass retest (R100 is already a single sample)",
    )
    parser.add_argument(
        "--stop-after",
        type=int,
        default=None,
        help="stop cleanly after N real labels this run, regardless of what remains pending",
    )
    parser.add_argument(
        "--retest-from-primary",
        action="store_true",
        help="D058: draw retest frames from this rater's own already-primary-labelled frames "
        "instead of R100's fixed membership -- fixes broken intra-rater overlap at a reduced "
        "primary target; retest only, invalid with --pass primary or with --sample",
    )
    parser.add_argument(
        "--frame-manifest",
        type=Path,
        default=None,
        metavar="PATH",
        help="label exactly the frames in this manifest (a JSON array of FrameRef records, e.g. "
        "data/membership/V2-R2-153.json), in an order shuffled per (rater, pass, manifest); "
        "skips frames this rater has already labelled in this pass. Reads no other rater's "
        "labels. Invalid with --sample or --retest-from-primary (docs/PREREG-V2.md)",
    )
    parser.add_argument(
        "--min-separation-days",
        type=float,
        default=None,
        metavar="FLOAT",
        help="retest only, with --retest-from-primary or --frame-manifest: withhold a frame "
        "until this rater's own primary label for it is at least this many days old (D076)",
    )
    parser.add_argument(
        "--accept-store-drift",
        action="store_true",
        help="with --frame-manifest: continue although this rater's pass file is not what the "
        "audit log last saw, and record both hashes in the log (docs/R2-TOOLING.md)",
    )
    args = parser.parse_args(argv)

    if args.sample is not None and args.pass_ != "primary":
        parser.error("--sample is only valid with --pass primary")
    if args.retest_from_primary and args.pass_ != "retest":
        parser.error("--retest-from-primary is only valid with --pass retest")
    if args.retest_from_primary and args.sample is not None:
        parser.error("--retest-from-primary and --sample are mutually exclusive")
    if args.frame_manifest is not None and args.sample is not None:
        parser.error("--frame-manifest and --sample are mutually exclusive")
    if args.frame_manifest is not None and args.retest_from_primary:
        parser.error("--frame-manifest and --retest-from-primary are mutually exclusive")
    if args.min_separation_days is not None:
        if args.pass_ != "retest":
            parser.error("--min-separation-days is only valid with --pass retest")
        if args.frame_manifest is None and not args.retest_from_primary:
            parser.error("--min-separation-days needs --retest-from-primary or --frame-manifest")
        if not math.isfinite(args.min_separation_days) or args.min_separation_days < 0:
            parser.error("--min-separation-days must be a finite number of days, zero or more")
    if args.accept_store_drift and args.frame_manifest is None:
        parser.error("--accept-store-drift is only valid with --frame-manifest")
    audit: AuditLog | None = None
    drift: list[str] = []
    try:
        _validate_rater_id(args.rater)
        if args.frame_manifest is not None:
            _load_frame_manifest(args.frame_manifest)
            _check_registered_manifest(args.frame_manifest)
            audit = AuditLog(_LABEL_STORE_ROOT / args.rater)
            fatal, drift = _resume_problems(audit.read_verified(), args.frame_manifest, args.pass_, args.rater)
            if fatal:
                raise ValueError("; ".join(fatal))
            if drift and not args.accept_store_drift:
                raise ValueError(
                    "; ".join(drift) + ". Run scripts/r2_audit.py to see what changed; "
                    "--accept-store-drift continues and records the change in the audit log"
                )
    except (OSError, ValueError, AuditLogError) as exc:
        parser.error(str(exc))

    v2_options: dict[str, Any] = {}
    if args.frame_manifest is not None:
        v2_options["frame_manifest"] = args.frame_manifest
    if args.min_separation_days is not None:
        v2_options["min_separation_days"] = args.min_separation_days

    if audit is not None:
        store_sha256 = sha256_file(_pass_file(args.rater, args.pass_))
        if drift:
            audit.append(
                "store_drift_accepted", _now().isoformat(), **{"pass": args.pass_}, detail=drift, store_sha256=store_sha256
            )
        n_frames, n_done, n_pending = _manifest_progress(args.frame_manifest, args.pass_, args.rater)
        audit.append(
            "session_start",
            _now().isoformat(),
            rater=args.rater,
            manifest=args.frame_manifest.stem,
            manifest_sha256=sha256_bytes(args.frame_manifest.read_bytes()),
            manifest_n=n_frames,
            n_done=n_done,
            n_pending=n_pending,
            store_sha256=store_sha256,
            rubric_rev=_RUBRIC_REV,
            cli_sha256=sha256_file(Path(__file__)),
            min_separation_days=args.min_separation_days,
            stop_after=args.stop_after,
            **{"pass": args.pass_},
        )
        print(
            f"{args.frame_manifest.stem} ({args.pass_}): {n_done} of {n_frames} labelled, {n_pending} pending"
            + (" -- resuming" if n_done else "")
        )

    def _end(reason: str) -> None:
        if audit is not None:
            audit.append(
                "session_end",
                _now().isoformat(),
                reason=reason,
                n_labelled=n_labelled,
                manifest=args.frame_manifest.stem,
                store_sha256=sha256_file(_pass_file(args.rater, args.pass_)),
                **{"pass": args.pass_},
            )

    n_labelled = 0
    try:
        while args.stop_after is None or n_labelled < args.stop_after:
            if v2_options:
                more = _label_one_frame(args.rater, args.pass_, args.sample, args.retest_from_primary, **v2_options)
            else:
                # The pre-v2 call, positional and four-argument, exactly as it was.
                more = _label_one_frame(args.rater, args.pass_, args.sample, args.retest_from_primary)
            if not more:
                break
            n_labelled += 1
    except KeyboardInterrupt:
        _end("interrupted")
        print(f"\nstopped -- {n_labelled} frame(s) labelled this run, resume any time")
        return 0
    except BaseException as exc:
        _end(f"error:{type(exc).__name__}")
        raise

    if audit is not None:
        remaining = _manifest_progress(args.frame_manifest, args.pass_, args.rater)[2]
        _end("stop_after" if args.stop_after is not None and n_labelled >= args.stop_after and remaining else
             "none_eligible" if remaining else "complete")
    print(f"\n{n_labelled} frame(s) labelled this run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
