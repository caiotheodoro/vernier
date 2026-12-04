"""Re-run every offline analysis step and check it rewrites the committed files byte for byte.

`docs/REPRODUCTION.md` says a reproduction succeeds "when the cited records regenerate and the
figures in prose match them". `scripts/check_prose_figures.py` checks the second half. This
checks the first, for the steps that need nothing but a clone: no key, no GPU, no network.

Each step is a script that rewrites tracked files in place. The files are hashed, the step is
run, and the files are hashed again. A step passes when its exit code is the expected one and
every byte is unchanged. Nothing here knows what any number should be: the committed file is
the only reference, so a drift is reported, never repaired. The original bytes are put back
afterwards (unless `--keep`), so the check leaves the tree as it found it.

Two expected departures, both by design and both checked rather than waved through:

- `scripts/emit_card.py` exits nonzero while the card's verdict is not VERIFIED
  (`vernier.card.verify_and_exit`). The expected code is derived from the committed card's own
  verdict, so the step passes only if the regenerated verdict still says what the file says.
- `paper/generated/provenance.tex` names the content commit and so changes with every
  commit that is not a stamp commit (`scripts/export_paper_tables.py`, D111). Its `\\vernierGitRev` line is excluded from the
  comparison; every other line of it must match.

Steps that need the network (`make distil`, `make sample`) or a live judge
(`make prompt-sweep`, `scripts/e2_replication.py`, `scripts/h2_design_effect.py`) are out of
scope here and listed in `docs/REPRODUCTION.md`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_VOLATILE_PREFIXES = {"paper/generated/provenance.tex": ("\\newcommand{\\vernierGitRev}",)}


@dataclass(frozen=True)
class Step:
    name: str
    argv: tuple[str, ...]
    outputs: tuple[str, ...]
    """Tracked files or directories (relative to the root) the step rewrites."""
    expected_rc: Callable[[Path], int] = field(default=lambda root: 0)


@dataclass(frozen=True)
class StepResult:
    name: str
    returncode: int
    expected_returncode: int
    drifted: tuple[str, ...]
    output_tail: str

    @property
    def ok(self) -> bool:
        return self.returncode == self.expected_returncode and not self.drifted


def _card_expected_rc(root: Path) -> int:
    verdict = json.loads((root / "MEASUREMENT_CARD.json").read_text())["verdict"]
    return 0 if verdict == "VERIFIED" else 1


STEPS: tuple[Step, ...] = (
    Step("fixtures", ("scripts/generate_fixtures.py",), ("tests/fixtures/valid", "tests/fixtures/malformed")),
    Step("agreement", ("scripts/wave4_analysis.py",), ("data/wave4_analysis.json",)),
    Step("cluster-posthoc", ("scripts/cluster_posthoc.py",), ("data/cluster_posthoc.json",)),
    Step("margin", ("scripts/margin_analysis.py",), ("data/margin_exploratory.json",)),
    Step("net-overcall", ("scripts/net_overcall_posthoc.py",), ("data/net_overcall_posthoc.json",)),
    Step(
        "rater-review-sensitivity",
        ("scripts/rater_review_sensitivity_posthoc.py",),
        ("data/rater_review_sensitivity_posthoc.json",),
    ),
    Step(
        "judge-error-dependence",
        ("scripts/judge_error_dependence_posthoc.py",),
        ("data/judge_error_dependence_posthoc.json",),
    ),
    Step(
        "deff-jackknife-coverage",
        ("scripts/deff_jackknife_coverage_posthoc.py",),
        ("data/deff_jackknife_coverage_posthoc.json",),
    ),
    # D210: data/deff_interval_calibration_posthoc.json (D206) is not a step here; see the same note in
    # scripts/check_deterministic_artifacts.py. Its own `--check` is the whole-file comparison.
    # D220: `make check-deff-interval-freshness` holds it to the receipt of its last full run.
    Step("ppi-coverage", ("scripts/ppi_coverage_posthoc.py",), ("data/ppi_coverage_posthoc.json",)),
    Step("ppi-coverage-profile", ("scripts/ppi_coverage_profile_posthoc.py",), ("data/ppi_coverage_profile_posthoc.json",)),
    Step("ppi-coverage-surface", ("scripts/ppi_coverage_surface_posthoc.py",), ("data/ppi_coverage_surface_posthoc.json",)),
    Step(
        "h6-diagnostics",
        ("scripts/h6_negative_diagnostics.py",),
        ("data/h6_negative_diagnostics.json", "docs/H6-NEGATIVE-DIAGNOSTICS.md"),
    ),
    Step(
        "uncertainty",
        ("scripts/uncertainty_sensitivity.py",),
        ("data/uncertainty_sensitivity.json", "docs/UNCERTAINTY-SENSITIVITY.md"),
    ),
    Step(
        "h6-all-labels",
        ("scripts/h6_all_labels_posthoc.py",),
        ("data/h6_all_labels_posthoc.json", "docs/H6-ALL-LABELS-POSTHOC.md"),
    ),
    # D127, D129: the committed probe on the committed, pinned DINOv2 features, against the two
    # committed prediction files. Offline. Numeric (classes exactly, confidences within 1e-9),
    # not bytes: it writes nothing, and exits nonzero on disagreement.
    Step("h6-predictions-replay", ("scripts/check_dinov2_reextraction.py", "--replay"), ()),
    Step("card", ("scripts/emit_card.py",), ("MEASUREMENT_CARD.json",), _card_expected_rc),
    # D147: the post-hoc companions, written from the card above and the coverage simulation.
    # The card and the Space's stats are listed as outputs so that a companion run that touched
    # either would fail here: this step must leave both as committed.
    Step(
        "posthoc-companion",
        ("scripts/emit_posthoc_companion.py",),
        (
            "MEASUREMENT_CARD.POSTHOC.json", "space/public/data/posthoc_caveats.json",
            "MEASUREMENT_CARD.json", "space/public/data/stats.json",
        ),
    ),
    Step("paper-tables", ("scripts/export_paper_tables.py",), ("paper/generated",)),
    Step("space-stats", ("scripts/export_space_data.py", "--stats-only"), ("space/public/data/stats.json",)),
    Step(
        "registered-boundaries",
        ("scripts/check_registered_boundaries.py", "--write"),
        (
            "docs/REGISTERED-BOUNDARIES.json", "docs/REGISTERED-BOUNDARIES.md", "docs/REGISTERED-RECORDS.sha256",
            "docs/REGISTERED-SECTIONS.sha256",
        ),
    ),
)

# Registered records and their evidence (docs/REGISTERED-RECORDS.sha256, D121). No offline step
# may rewrite one, whether or not it lists the file among its outputs: a post-hoc generator
# that did would change a registered verdict and every later step would agree with it.
PROTECTED: tuple[str, ...] = (
    "data/e2_full_n10000.json",
    "data/e5_full_n2000.json",
    "data/h2_design_effect.S10k-S.S10k-S.responses.jsonl",
    "data/h2_design_effect.S10k-S.json",
    "data/h2_design_effect.S10k-U.S10k-U.responses.jsonl",
    "data/h2_design_effect.S10k-U.json",
    "data/rung1_distillation.json",
    "data/rung1_probe.joblib",
)


def _files(root: Path, outputs: Sequence[str]) -> list[Path]:
    found: list[Path] = []
    for rel in outputs:
        path = root / rel
        if path.is_dir():
            found.extend(sorted(p for p in path.rglob("*") if p.is_file()))
        elif path.is_file():
            found.append(path)
    return found


def _comparable(rel: str, content: bytes) -> bytes:
    prefixes = _VOLATILE_PREFIXES.get(rel)
    if prefixes is None:
        return content
    kept = [line for line in content.decode().splitlines() if not line.startswith(prefixes)]
    return "\n".join(kept).encode()


def _digest(rel: str, content: bytes) -> str:
    return hashlib.sha256(_comparable(rel, content)).hexdigest()


def snapshot(root: Path, outputs: Sequence[str]) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in _files(root, outputs)}


def drifted_paths(before: dict[str, bytes], after: dict[str, bytes]) -> tuple[str, ...]:
    """Paths added, removed or changed between two snapshots, volatile lines aside."""
    changed = [
        rel
        for rel in sorted(before.keys() | after.keys())
        if rel not in before or rel not in after or _digest(rel, before[rel]) != _digest(rel, after[rel])
    ]
    return tuple(changed)


def restore(root: Path, before: dict[str, bytes], after: dict[str, bytes]) -> None:
    for rel, content in before.items():
        if after.get(rel) != content:
            (root / rel).write_bytes(content)
    for rel in after.keys() - before.keys():
        (root / rel).unlink()


def run_step(
    step: Step, root: Path, *, keep: bool = False, protected: Sequence[str] = PROTECTED
) -> StepResult:
    missing = [rel for rel in step.outputs if not (root / rel).exists()]
    if missing:
        return StepResult(step.name, -1, 0, tuple(missing), "committed output missing before the run")
    expected = step.expected_rc(root)
    before = snapshot(root, step.outputs)
    guarded = snapshot(root, protected)
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
    proc = subprocess.run(
        [sys.executable, *step.argv], cwd=root, env=env, capture_output=True, text=True, check=False
    )
    after = snapshot(root, step.outputs)
    drifted = drifted_paths(before, after)
    if not keep:
        restore(root, before, after)
    # Always put back, `--keep` or not: a rewritten registered record is never left for a diff.
    guarded_after = snapshot(root, protected)
    rewritten = tuple(
        f"{rel} (a registered record or its evidence, which no offline step may rewrite)"
        for rel in drifted_paths(guarded, guarded_after)
        if rel not in drifted
    )
    restore(root, guarded, guarded_after)
    drifted = drifted + rewritten
    tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-15:])
    return StepResult(step.name, proc.returncode, expected, drifted, tail)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--only", nargs="+", choices=[s.name for s in STEPS], help="run a subset of steps")
    parser.add_argument("--keep", action="store_true", help="leave regenerated files in place, to diff a drift")
    args = parser.parse_args(argv)

    failed = 0
    steps = [s for s in STEPS if args.only is None or s.name in args.only]
    for step in steps:
        result = run_step(step, _ROOT, keep=args.keep)
        n_files = len(_files(_ROOT, step.outputs))
        if result.ok:
            how = f"{n_files} file(s) byte-identical" if step.outputs else "a check that writes nothing"
            print(f"ok     {step.name}: exit {result.returncode} as expected, {how}")
            continue
        failed += 1
        print(f"FAILED {step.name}: exit {result.returncode} (expected {result.expected_returncode})")
        for rel in result.drifted:
            print(f"         differs from the committed file: {rel}")
        print("         " + result.output_tail.replace("\n", "\n         "))
    if failed:
        print(f"check-reproduction: {failed} of {len(steps)} offline step(s) did not reproduce", file=sys.stderr)
        return 1
    print(f"check-reproduction: {len(steps)} offline step(s) regenerate the committed files byte for byte")
    return 0


if __name__ == "__main__":
    sys.exit(main())
