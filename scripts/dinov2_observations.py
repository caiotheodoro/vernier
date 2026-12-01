"""One reading of the committed DINOv2 observations, and the one rule the tolerances are held to.

Before `docs/DECISIONS.md` D141 two checks held `FEATURE_ABS_TOL` and `PROBA_ABS_TOL` in
`scripts/check_dinov2_reextraction.py` to the committed measurements, each with its own list of
files and its own factors: `tests/test_dinov2_tolerances.py` (D130) asked for 5 to 20 times the
largest difference under `docs/observations/dinov2-reextraction/`, and
`scripts/check_ci_observations.py` (D131) for 2 to 10 times the largest under
`docs/observations/ci-runs/`. Both had to pass, so what was in force was their intersection,
on whichever directory showed the larger difference. The green run's two reports were committed
in both directories so that each check could read them.

This module is the only place either is now written down:

- `collect` reads every committed observation once, from wherever it is filed: a run's uploaded
  reports under `docs/observations/ci-runs/<run id>/`, and what did not come out of a run's
  provenance artifact (the kept drift report, the freezing machine's own re-extraction, the
  kernel experiment) under `docs/observations/dinov2-reextraction/`.
- `HEADROOM_MIN` and `HEADROOM_MAX` are the intersection of the two former bands. A tolerance is
  at least `HEADROOM_MIN` and at most `HEADROOM_MAX` times the largest committed difference of
  its kind. The largest difference can only grow as observations are added, so the ratio can
  only fall: the upper factor is reached by editing the constant, never by committing a report,
  and the lower one is reached by a machine nobody had measured.
- `REPLAY_FLOOR` and `REPLAY_CEILING` hold D129's `REPLAY_ABS_TOL` between the replay
  differences and the backbone drifts, as D130's test did. The gate's own, weaker, reading of
  "near the bound" (two orders) is gone.
- `duplicates` and `misfiled` refuse the same report committed twice.
- `record_step` is what the lower factor is compared with since D151: with each machine on file
  left out in turn, how far it lies above the largest difference the others show. D141 compared
  the factor with `machine_spread`, the largest machine over the smallest. That ratio grows
  when a machine reports a *smaller* difference than any before it, which says nothing about
  how far above the tolerance an unmeasured machine may land, and it refused on exactly that.
  `machine_spread` is still computed and printed; it no longer refuses.

It reads files. It imports neither torch nor the re-extraction check.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

OBSERVATIONS_DIR = "docs/observations"
RUNS_DIR = "docs/observations/ci-runs"
DRIFT_DIR = "docs/observations/dinov2-reextraction"
TOLERANCE_SOURCE = "scripts/check_dinov2_reextraction.py"
REEXTRACTION = "dinov2-reextraction.json"
REPLAY = "h6-predictions-replay.json"
KERNEL_EXPERIMENT = "kernel-experiment.json"

# The one headroom rule (D141): tolerance / largest committed difference, both ends inclusive.
HEADROOM_MIN = 5.0
HEADROOM_MAX = 10.0
# D129's bound sits at least this many times above the largest replay difference on file ...
REPLAY_FLOOR = 1e4
# ... and at least this many times below the smallest non-zero backbone drift on file.
REPLAY_CEILING = 1e2
# A run's uploaded reports are filed under ci-runs/<run id>/ and nowhere else.
_RUN_REPORT_IN_DRIFT_DIR = re.compile(r"^ci-run-\d+-(reextraction|replay)\.json$")

KINDS = ("feature", "confidence", "replay")
TOLERANCE_OF = {"feature": "FEATURE_ABS_TOL", "confidence": "PROBA_ABS_TOL", "replay": "REPLAY_ABS_TOL"}


@dataclass(frozen=True)
class Observation:
    """One largest absolute difference, as a committed file states it."""

    kind: str  # one of KINDS
    source: str  # repository-relative path, with `#block` or `#condition` where a file holds several
    value: float
    machine: str  # the CPU model the file names, or "" when it names none
    full_set: bool  # False for the kernel experiment, which may have run on a subset of the frames


def tolerances(root: Path) -> dict[str, float]:
    """The three module-level constants, read from the source without importing torch."""
    wanted = set(TOLERANCE_OF.values())
    found: dict[str, float] = {}
    for node in ast.parse((root / TOLERANCE_SOURCE).read_text()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in wanted:
                found[name] = float(ast.literal_eval(node.value))
    missing = sorted(wanted - set(found))
    if missing:
        raise ValueError(f"{TOLERANCE_SOURCE} no longer defines {', '.join(missing)} as a literal")
    return found


def _blocks(report: dict[str, Any], key: str) -> list[tuple[str, dict[str, Any]]]:
    return sorted((report.get(key) or {}).items())


def _machine(report: dict[str, Any]) -> str:
    env = report.get("environment") or {}
    return str((env.get("cpu") or {}).get("model_name") or env.get("cpu_model") or "")


def _from_report(rel: str, report: dict[str, Any]) -> list[Observation]:
    """A re-extraction or replay report written by `scripts/check_dinov2_reextraction.py`."""
    machine = _machine(report)
    out: list[Observation] = []
    if "features" in report:
        out.append(Observation("feature", rel, float(report["features"]["max_abs_diff"]), machine, True))
    for label, block in _blocks(report, "predictions_from_fresh_features"):
        out.append(Observation("confidence", f"{rel}#{label}", float(block["max_abs_confidence_diff"]), machine, True))
    for label, block in _blocks(report, "predictions_from_frozen_features"):
        out.append(Observation("replay", f"{rel}#{label}", float(block["max_abs_confidence_diff"]), machine, True))
    return out


def _from_drift(rel: str, report: dict[str, Any]) -> list[Observation]:
    """D126's kept drift report: a runner's regenerated prediction file against the committed one."""
    out: list[Observation] = []
    for name, entry in sorted((report.get("files") or {}).items()):
        largest = (entry.get("size") or {}).get("largest_float_difference")
        if largest is not None:
            out.append(Observation("confidence", f"{rel}#{name}", float(largest), _machine(report), True))
    return out


def _from_kernel_experiment(rel: str, report: dict[str, Any]) -> list[Observation]:
    """D130's controlled experiment: one machine, one varied factor per condition."""
    out: list[Observation] = []
    full = str(report.get("frames_extracted_per_condition", "")).startswith("all ")
    machine = _machine(report)
    for name, condition in sorted((report.get("conditions") or {}).items()):
        source = f"{rel}#{name}"
        fresh = condition.get("fresh_extraction")
        if fresh is not None:
            out.append(Observation("feature", source, float(fresh["max_abs_feature_diff"]), machine, full))
            out.append(Observation("confidence", source, float(fresh["max_abs_confidence_diff"]), machine, full))
        replay = condition.get("replay_on_frozen_features")
        if replay is not None:
            out.append(Observation("replay", source, float(replay["max_abs_confidence_diff"]), machine, full))
    return out


def observation_files(root: Path) -> list[Path]:
    """Every committed observation this module reads, in a fixed order."""
    files: list[Path] = []
    runs = root / RUNS_DIR
    if runs.is_dir():
        for directory in sorted(p for p in runs.iterdir() if p.is_dir()):
            files += [directory / name for name in (REEXTRACTION, REPLAY) if (directory / name).is_file()]
    drift = root / DRIFT_DIR
    if drift.is_dir():
        files += sorted(p for p in drift.iterdir() if p.is_file() and p.suffix == ".json")
    return files


def collect(root: Path) -> list[Observation]:
    """Every largest difference any committed observation states, each read from one file."""
    out: list[Observation] = []
    for path in observation_files(root):
        rel = path.relative_to(root).as_posix()
        report = json.loads(path.read_text())
        if path.name == KERNEL_EXPERIMENT:
            out += _from_kernel_experiment(rel, report)
        elif path.name.endswith("-drift.json"):
            out += _from_drift(rel, report)
        else:
            out += _from_report(rel, report)
    return out


def of_kind(observations: list[Observation], kind: str) -> list[Observation]:
    return [o for o in observations if o.kind == kind]


def largest(observations: list[Observation], kind: str) -> Observation | None:
    """The observation the tolerance of that kind is measured against (first in file order on a tie)."""
    kept = of_kind(observations, kind)
    return max(kept, key=lambda o: o.value) if kept else None


def machine_spread(observations: list[Observation], kind: str) -> tuple[float, int] | None:
    """Largest over smallest of the per-machine maxima, over full-set observations that differ
    from the frozen values, and how many machines that is. None with fewer than two machines.

    D141 refused when this exceeded `HEADROOM_MIN`: if two measured machines differ from each
    other by this factor, one nobody measured may differ by as much again. Since D151 it is
    printed and does not refuse; `record_step` is what refuses. The ratio has the smallest
    machine in its denominator, so a runner closer to the freezing machine than any before it
    raises it, and the freezing machine itself is out of it only because its difference is
    exactly zero."""
    per_machine: dict[str, float] = {}
    for o in of_kind(observations, kind):
        if o.full_set and o.machine and o.value > 0:
            per_machine[o.machine] = max(per_machine.get(o.machine, 0.0), o.value)
    if len(per_machine) < 2:
        return None
    return max(per_machine.values()) / min(per_machine.values()), len(per_machine)


def record_step(observations: list[Observation], kind: str) -> tuple[float, int] | None:
    """Leave one machine out: the largest factor by which any machine on file exceeds the largest
    difference the other machines show, and how many machines that is. None with fewer than two.

    It is the largest per-machine maximum over the second largest, and never under 1. The
    tolerance is one-sided, so what the headroom has to cover is a machine landing *above* the
    record. Each machine on file was once the unmeasured one; this is the worst any of them
    would have done against a record set by the rest (D151)."""
    per_machine: dict[str, float] = {}
    for o in of_kind(observations, kind):
        if o.full_set and o.machine and o.value > 0:
            per_machine[o.machine] = max(per_machine.get(o.machine, 0.0), o.value)
    if len(per_machine) < 2:
        return None
    ranked = sorted(per_machine.values(), reverse=True)
    return ranked[0] / ranked[1], len(per_machine)


def check_headroom(name: str, tolerance: float, observations: list[Observation], kind: str) -> list[str]:
    """The headroom rule for one tolerance. Empty when it holds."""
    top = largest(observations, kind)
    if top is None:
        return [f"{name} = {tolerance:g} rests on no committed measurement"]
    if top.value <= 0:
        return [f"{name}: the largest committed measurement is {top.value:g}; a tolerance cannot be set from it"]
    ratio = tolerance / top.value
    findings: list[str] = []
    if ratio < HEADROOM_MIN:
        findings.append(
            f"{name} = {tolerance:g} is {ratio:.2f}x the largest committed measurement {top.value:.3e} ({top.source}), "
            f"under {HEADROOM_MIN:g}x: reset it in a dated entry"
        )
    if ratio > HEADROOM_MAX:
        findings.append(
            f"{name} = {tolerance:g} is {ratio:.2f}x the largest committed measurement {top.value:.3e} ({top.source}), "
            f"over {HEADROOM_MAX:g}x: it is looser than the measurements support"
        )
    step = record_step(observations, kind)
    if step is not None and step[0] > HEADROOM_MIN:
        findings.append(
            f"{name}: of the {step[1]} machines on file, one lies {step[0]:.2f}x above the largest difference the others "
            f"show, more than the {HEADROOM_MIN:g}x kept for the machines that are not on file: the rule itself is to be "
            "reopened in a dated entry"
        )
    return findings


def check_replay(tolerance: float, observations: list[Observation]) -> list[str]:
    """D129's bound against both sides of it. Empty when it holds."""
    findings: list[str] = []
    top = largest(observations, "replay")
    if top is not None and top.value * REPLAY_FLOOR >= tolerance:
        findings.append(
            f"a committed replay report shows {top.value:.3e} ({top.source}), within {1 / REPLAY_FLOOR:g} of "
            f"REPLAY_ABS_TOL = {tolerance:g}: D129 is to be reopened, not the bound raised"
        )
    drifts = [o for o in of_kind(observations, "confidence") if o.value > 0]
    if drifts:
        low = min(drifts, key=lambda o: o.value)
        if tolerance * REPLAY_CEILING >= low.value:
            findings.append(
                f"REPLAY_ABS_TOL = {tolerance:g} is within {1 / REPLAY_CEILING:g} of the smallest backbone drift on file, "
                f"{low.value:.3e} ({low.source}): a replay bound that wide would pass a re-extraction"
            )
    return findings


def check_tolerances(root: Path, observations: list[Observation] | None = None) -> list[str]:
    """Every rule that ties a constant in the re-extraction check to the committed observations."""
    observed = collect(root) if observations is None else observations
    tol = tolerances(root)
    findings = check_headroom("FEATURE_ABS_TOL", tol["FEATURE_ABS_TOL"], observed, "feature")
    findings += check_headroom("PROBA_ABS_TOL", tol["PROBA_ABS_TOL"], observed, "confidence")
    findings += check_replay(tol["REPLAY_ABS_TOL"], observed)
    return findings


def describe(root: Path, observations: list[Observation] | None = None) -> list[str]:
    """What the rule read, one line per tolerance."""
    observed = collect(root) if observations is None else observations
    tol = tolerances(root)
    lines: list[str] = []
    for kind in KINDS:
        name = TOLERANCE_OF[kind]
        top = largest(observed, kind)
        if top is None or top.value <= 0:
            continue
        line = (
            f"{name} = {tol[name]:g}; largest committed measurement {top.value:.3e} "
            f"({len(of_kind(observed, kind))} value(s), largest in {top.source}); ratio {tol[name] / top.value:.3g}"
        )
        if kind != "replay":
            line += f", held to {HEADROOM_MIN:g}-{HEADROOM_MAX:g}x"
            spread = machine_spread(observed, kind)
            step = record_step(observed, kind)
            if spread is None or step is None:
                line += "; fewer than two machines on file show a difference of this kind over the full frame set"
            else:
                line += (
                    f"; of {step[1]} machines on file, the largest lies {step[0]:.3g}x above the rest, held to at most "
                    f"{HEADROOM_MIN:g}x (D151); largest over smallest {spread[0]:.3g}x, "
                    + ("over" if spread[0] > HEADROOM_MIN else "within")
                    + f" the {HEADROOM_MIN:g}x D141 held it to, printed and no longer refused"
                )
        else:
            line += f", held above {REPLAY_FLOOR:g}x"
        lines.append(line)
    return lines


def duplicates(root: Path) -> list[str]:
    """Files under docs/observations/ with the same bytes as another: evidence is committed once."""
    base = root / OBSERVATIONS_DIR
    by_digest: dict[str, list[str]] = {}
    if base.is_dir():
        for path in sorted(p for p in base.rglob("*") if p.is_file()):
            by_digest.setdefault(hashlib.sha256(path.read_bytes()).hexdigest(), []).append(path.relative_to(root).as_posix())
    return [
        f"{', '.join(paths)} are the same bytes: an observation is committed once, where its kind is filed"
        for paths in by_digest.values()
        if len(paths) > 1
    ]


def misfiled(root: Path) -> list[str]:
    """A run's uploaded report under the other directory, where no provenance record ties it to a commit."""
    drift = root / DRIFT_DIR
    if not drift.is_dir():
        return []
    return [
        f"{DRIFT_DIR}/{path.name} is a run's uploaded report: it is filed under {RUNS_DIR}/<run id>/ with the run's provenance record"
        for path in sorted(drift.iterdir())
        if _RUN_REPORT_IN_DRIFT_DIR.match(path.name)
    ]
