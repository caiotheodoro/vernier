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

Since `docs/DECISIONS.md` D158 three things are different, and the reason is a measurement.
Every report GitHub still had was read (`scripts/observe_dinov2_runs.py`, the survey file
beside the other observations). Runs on one environment returned the same differences bit for
bit, and CPU models with different names returned the same differences as each other: what a
report measures is a property of the arithmetic a machine selects, not a draw around a centre.

- `numeric_classes` groups the full-set observations by the value they report. The unit of the
  comparison between machines is that class. D141 counted CPU model strings, which counts one
  arithmetic twice when two models share it.
- `record_step` is what the lower factor is compared with: over the classes on file, the
  largest lies this many times above the next. D141 compared the factor with `machine_spread`,
  the largest over the smallest. That ratio has the class nearest the freezing machine in its
  denominator, so it grows without bound as a class approaches the frozen values (the freezing
  machine itself is out of it only because its difference is exactly zero), and it refused when
  a runner without AVX-512 reported, closer to the freezing machine than any before it.
  `machine_spread` is still computed and printed with what it would imply; it no longer
  refuses. On its own this is a weaker comparison than D141's, and D158 says so.
- `check_known_environments` is new and is an equality: two reports of one environment (CPU
  model, the instruction-set flags a report keeps, thread count, library versions) that differ
  in any measured figure are refused. A tolerance is headroom for a machine nobody measured; a
  machine somebody measured is held to its own earlier result. `check_survey` holds the survey
  to the committed run directories. The equality reaches a later run when its report is
  committed or the survey is retaken (`make dinov2-survey`); it does not change what a
  running CI job passes or fails.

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
SURVEY = "runner-survey.json"
SURVEY_SCHEMA = "vernier.dinov2_runner_survey.v1"
# What `scripts/observe_dinov2_runs.py` copies from a run's report into the survey.
SURVEY_ENVIRONMENT_FIELDS = (
    "cpu",
    "torch",
    "torch_num_threads",
    "torch_mkldnn_available",
    "numpy",
    "scikit_learn",
    "transformers",
    "pillow",
    "python",
    "platform",
    "runner_image",
    "runner_image_version",
)
SURVEY_FEATURE_FIELDS = ("n_frames", "n_frames_bit_identical", "n_values", "n_values_differing", "max_abs_diff", "mean_abs_diff")
# What names an environment for the equality rule (D158): the CPU model and the flags a report
# keeps, and what selects or implements the arithmetic. The operating system's version, the
# runner image's and Python's are left out on purpose: leaving a field out makes two reports
# the same environment more often, so the equality applies to more pairs, not fewer.
ENVIRONMENT_KEY_FIELDS = ("torch", "torch_num_threads", "torch_mkldnn_available", "numpy", "scikit_learn", "transformers", "pillow")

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


@dataclass(frozen=True)
class Measurement:
    """Everything one full-set re-extraction measured, as a committed file states it (D158)."""

    source: str  # repository-relative path, with `#<run id>` for a record of the survey
    environment: str  # `environment_key` of the machine and libraries that produced it
    machine: str
    figures: tuple[tuple[str, float | None], ...]  # name -> value, in a fixed order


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


def environment_key(env: dict[str, Any]) -> str:
    """One string per environment: the CPU model, the flags a report keeps and `ENVIRONMENT_KEY_FIELDS`."""
    cpu = env.get("cpu") or {}
    named = {
        "cpu_model": cpu.get("model_name"),
        "cpu_flags": cpu.get("flags_of_interest"),
        **{name: env.get(name) for name in ENVIRONMENT_KEY_FIELDS},
    }
    return json.dumps(named, sort_keys=True, separators=(",", ":"))


def _block_max(report: dict[str, Any], key: str) -> float | None:
    values = [float(block["max_abs_confidence_diff"]) for _, block in _blocks(report, key)]
    return max(values) if values else None


def _figures(features: dict[str, Any], confidence: float | None, replay: float | None) -> tuple[tuple[str, float | None], ...]:
    def number(value: Any) -> float | None:
        return None if value is None else float(value)

    return (
        ("features.max_abs_diff", number(features.get("max_abs_diff"))),
        ("features.mean_abs_diff", number(features.get("mean_abs_diff"))),
        ("features.n_values_differing", number(features.get("n_values_differing"))),
        ("max_abs_confidence_diff", confidence),
        ("max_abs_replay_confidence_diff", replay),
    )


def _committed_run_ids(root: Path) -> set[str]:
    runs = root / RUNS_DIR
    return {p.name for p in runs.iterdir() if p.is_dir() and (p / REEXTRACTION).is_file()} if runs.is_dir() else set()


def _survey(root: Path) -> tuple[str, dict[str, Any]] | None:
    path = root / DRIFT_DIR / SURVEY
    if not path.is_file():
        return None
    loaded: dict[str, Any] = json.loads(path.read_text())
    return path.relative_to(root).as_posix(), loaded


def _from_survey(rel: str, survey: dict[str, Any], committed: set[str]) -> list[Observation]:
    """The survey's records of runs whose directory is not committed. A committed run is read
    from its own reports, so no run is counted twice."""
    out: list[Observation] = []
    for record in survey.get("runs") or []:
        if str(record.get("run_id")) in committed:
            continue
        source = f"{rel}#{record.get('run_id')}"
        machine = str(((record.get("environment") or {}).get("cpu") or {}).get("model_name") or "")
        largest_feature = (record.get("features") or {}).get("max_abs_diff")
        if largest_feature is not None:
            out.append(Observation("feature", source, float(largest_feature), machine, True))
        if record.get("max_abs_confidence_diff") is not None:
            out.append(Observation("confidence", source, float(record["max_abs_confidence_diff"]), machine, True))
        if record.get("max_abs_replay_confidence_diff") is not None:
            out.append(Observation("replay", source, float(record["max_abs_replay_confidence_diff"]), machine, True))
    return out


def measurements(root: Path) -> list[Measurement]:
    """Every full-set re-extraction on file, once each: the committed run directories, the
    freezing machine's report, and the survey's records of the runs that are not committed."""
    out: list[Measurement] = []
    for path in observation_files(root):
        if path.name in (KERNEL_EXPERIMENT, SURVEY) or path.name.endswith("-drift.json"):
            continue
        report = json.loads(path.read_text())
        if "features" not in report:
            continue
        env = report.get("environment") or {}
        out.append(
            Measurement(
                path.relative_to(root).as_posix(),
                environment_key(env),
                _machine(report),
                _figures(report["features"], _block_max(report, "predictions_from_fresh_features"), _block_max(report, "predictions_from_frozen_features")),
            )
        )
    found = _survey(root)
    if found is not None:
        rel, survey = found
        committed = _committed_run_ids(root)
        for record in survey.get("runs") or []:
            if str(record.get("run_id")) in committed:
                continue
            env = record.get("environment") or {}
            out.append(
                Measurement(
                    f"{rel}#{record.get('run_id')}",
                    environment_key(env),
                    str((env.get("cpu") or {}).get("model_name") or ""),
                    _figures(record.get("features") or {}, record.get("max_abs_confidence_diff"), record.get("max_abs_replay_confidence_diff")),
                )
            )
    return out


def check_known_environments(measured: list[Measurement]) -> list[str]:
    """The equality D158 adds: an environment on file more than once reported the same figures
    every time. Empty when it holds."""
    by_environment: dict[str, list[Measurement]] = {}
    for m in measured:
        by_environment.setdefault(m.environment, []).append(m)
    findings: list[str] = []
    for group in by_environment.values():
        first = group[0]
        for other in group[1:]:
            differing = [name for (name, a), (_, b) in zip(first.figures, other.figures, strict=True) if a != b]
            if differing:
                findings.append(
                    f"{other.source} and {first.source} are of one environment ({first.machine or 'no CPU model named'}, the same "
                    f"flags, threads and library versions) and differ in {', '.join(differing)}: a machine already measured is "
                    "held to its own earlier result bit for bit, and the tolerance is not headroom for it. Something other than "
                    "the CPU changed; find it, and reopen the rule in a dated entry if it is the environment key that is too coarse"
                )
    return findings


def check_survey(root: Path) -> list[str]:
    """The survey against the committed run directories and against itself. Empty when it holds,
    and when there is no survey."""
    found = _survey(root)
    if found is None:
        return []
    rel, survey = found
    findings: list[str] = []
    if survey.get("schema") != SURVEY_SCHEMA:
        findings.append(f"{rel}: schema is {survey.get('schema')!r}, not {SURVEY_SCHEMA!r}")
    seen: set[str] = set()
    for record in survey.get("runs") or []:
        run_id = str(record.get("run_id"))
        if run_id in seen:
            findings.append(f"{rel}: run {run_id} is recorded twice")
        seen.add(run_id)
        if record.get("report_names_this_run") is not True:
            findings.append(f"{rel}#{run_id}: the downloaded report did not name this run and its commit")
        if record.get("n_class_changed"):
            findings.append(f"{rel}#{run_id}: {record['n_class_changed']} predicted class(es) changed on that runner")
        if record.get("n_preprocessed_inputs_differing"):
            findings.append(f"{rel}#{run_id}: {record['n_preprocessed_inputs_differing']} frame(s) were preprocessed to a different tensor on that runner")
        directory = root / RUNS_DIR / run_id
        if not directory.is_dir():
            continue
        for name, digest in sorted((record.get("files_sha256") or {}).items()):
            path = directory / name
            if not path.is_file():
                findings.append(f"{rel}#{run_id}: the run uploaded {name}, which is not in {RUNS_DIR}/{run_id}/")
            elif hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                findings.append(f"{RUNS_DIR}/{run_id}/{name} is not the bytes {rel} recorded for that run's upload")
    return findings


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
        elif path.name == SURVEY:
            out += _from_survey(rel, report, _committed_run_ids(root))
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
    other by this factor, one nobody measured may differ by as much again. Since D158 it is
    printed, with the difference that reading would put an unmeasured machine at, and does not
    refuse; `record_step` does. The smallest machine is in the denominator, so the ratio is
    unbounded as a machine approaches the frozen values, and the freezing machine is out of it
    only because its difference is exactly zero."""
    per_machine: dict[str, float] = {}
    for o in of_kind(observations, kind):
        if o.full_set and o.machine and o.value > 0:
            per_machine[o.machine] = max(per_machine.get(o.machine, 0.0), o.value)
    if len(per_machine) < 2:
        return None
    return max(per_machine.values()) / min(per_machine.values()), len(per_machine)


def _report_of(o: Observation) -> str:
    """The report an observation was read from: a file, or one record of the survey. A report
    states one confidence difference per prediction block; they are one machine's one run."""
    path, _, fragment = o.source.partition("#")
    return o.source if path.endswith("/" + SURVEY) and fragment else path


def numeric_classes(observations: list[Observation], kind: str) -> dict[float, list[str]]:
    """value -> the CPU models that reported exactly it as the largest difference of a report,
    over full-set reports that differ from the frozen values (D158). Largest first.

    Reports with the same largest difference to the last bit are one arithmetic: every run of
    one environment on file returned the same figures, and so did CPU models that differ only
    in name. Two arithmetics that happened to share a largest difference would be merged here;
    `check_known_environments` compares every measured figure and would still tell them apart
    within one environment."""
    per_report: dict[str, tuple[float, str]] = {}
    for o in of_kind(observations, kind):
        if o.full_set and o.value > 0:
            report = _report_of(o)
            if report not in per_report or o.value > per_report[report][0]:
                per_report[report] = (o.value, o.machine or "(no CPU model named)")
    classes: dict[float, set[str]] = {}
    for value, machine in per_report.values():
        classes.setdefault(value, set()).add(machine)
    return {value: sorted(classes[value]) for value in sorted(classes, reverse=True)}


def reports_per_class(observations: list[Observation], kind: str) -> dict[float, int]:
    """value -> how many full-set reports on file state it as their largest difference."""
    per_report: dict[str, float] = {}
    for o in of_kind(observations, kind):
        if o.full_set and o.value > 0:
            per_report[_report_of(o)] = max(per_report.get(_report_of(o), 0.0), o.value)
    counts: dict[float, int] = {}
    for value in per_report.values():
        counts[value] = counts.get(value, 0) + 1
    return {value: counts[value] for value in sorted(counts, reverse=True)}


def leave_one_class_out(observations: list[Observation], kind: str) -> list[tuple[float, float, float]]:
    """For each class on file: (its value, the largest of the other classes, the first over the
    second). The backtest `record_step` summarises: a class under `HEADROOM_MIN` times the
    largest of the rest is inside a tolerance the rule would have set from the rest alone.
    Only the largest class can exceed 1; every other class lies below the largest of the rest."""
    values = list(numeric_classes(observations, kind))
    out: list[tuple[float, float, float]] = []
    for value in values:
        rest = max((v for v in values if v != value), default=0.0)
        if rest > 0:
            out.append((value, rest, value / rest))
    return out


def record_step(observations: list[Observation], kind: str) -> tuple[float, int] | None:
    """How many times the largest class lies above the next, and how many classes there are.
    None with fewer than two.

    The tolerance is one-sided: what the headroom is kept for is an arithmetic nobody measured
    landing *above* the largest on file. Each class on file was once unmeasured, and this is
    the furthest any of them lies above every other, which is what it would have needed of a
    tolerance set from the rest. It is never under the same ratio taken over CPU model strings
    (two strings with one value are one class here and a ratio of 1 there), and never over
    `machine_spread`."""
    values = list(numeric_classes(observations, kind))
    if len(values) < 2:
        return None
    return values[0] / values[1], len(values)


def other_reference(observations: list[Observation], kind: str) -> tuple[float, float] | None:
    """Had the arithmetic with the largest difference been the one that froze the features, the
    arithmetic now nearest the freezing machine would lie between these two differences from
    the frozen values (the triangle inequality on the largest absolute difference, both ways).
    None with fewer than two classes.

    This is why `machine_spread` is not a property of the machines: its denominator is a
    distance from whichever machine happened to freeze. The reports keep a largest difference
    and not the features, so the distance between two runners is bounded here, not measured."""
    values = list(numeric_classes(observations, kind))
    if len(values) < 2:
        return None
    return values[0] - values[-1], values[0] + values[-1]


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
            f"{name}: of the {step[1]} arithmetics on file, the largest difference is {step[0]:.2f}x the next, more than the "
            f"{HEADROOM_MIN:g}x kept for the machines that are not on file: the rule itself is to be reopened in a dated entry"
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
    findings += check_known_environments(measurements(root))
    findings += check_survey(root)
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
                implied = top.value * spread[0]
                line += (
                    f"; {step[1]} arithmetics on file ({spread[1]} CPU models), the largest {step[0]:.3g}x the next, held to at most "
                    f"{HEADROOM_MIN:g}x (D158); largest over smallest {spread[0]:.3g}x, "
                    + ("OVER" if spread[0] > HEADROOM_MIN else "within")
                    + f" the {HEADROOM_MIN:g}x D141 refused at and no longer refused: read as D141 read it, a machine as far "
                    f"above the largest as the largest is above the smallest would differ by {implied:.3e}, "
                    + ("OVER" if implied > tol[name] else "under")
                    + " the tolerance"
                )
        else:
            line += f", held above {REPLAY_FLOOR:g}x"
        lines.append(line)
    measured = measurements(root)
    environments: dict[str, set[tuple[tuple[str, float | None], ...]]] = {}
    for m in measured:
        environments.setdefault(m.environment, set()).add(m.figures)
    repeated = [key for key in environments if sum(1 for m in measured if m.environment == key) > 1]
    lines.append(
        f"{len(measured)} full-set re-extraction(s) on file from {len(environments)} environment(s); {len(repeated)} environment(s) "
        f"measured more than once, {sum(1 for key in repeated if len(environments[key]) == 1)} of them with the same figures every time "
        "(held to equality, D158)"
    )
    for kind in ("feature", "confidence"):
        classes = numeric_classes(observed, kind)
        counts = reports_per_class(observed, kind)
        lines.append(
            f"the largest {kind} difference of a full-set report takes {len(classes)} value(s) over {sum(counts.values())} report(s): "
            + "; ".join(f"{value:.3e} in {counts[value]} ({', '.join(models)})" for value, models in classes.items())
        )
        bounds = other_reference(observed, kind)
        if bounds is not None:
            lines.append(
                f"had the arithmetic with the largest {kind} difference frozen the values, the one now nearest the freezing machine "
                f"would lie between {bounds[0]:.3e} and {bounds[1]:.3e} from them (triangle inequality; bounded, not measured)"
            )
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
