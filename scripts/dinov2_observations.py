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
- `HELD_DIR` (D164) holds a run's uploaded reports that the rule above refuses to have beside
  the others for one reason only: with them, the machines on file differ by more than
  `HEADROOM_MIN`, which the rule answers with "the rule itself is to be reopened in a dated
  entry". That entry is the owner's. Until it exists the reports are committed there, unedited,
  and `check_held` holds them to everything else the rule asks (`collect` does not read them,
  so no function above changed what it reads or refuses). `held_record` is the generated
  record of what the rule says with them admitted.

It reads files. It imports neither torch nor the re-extraction check.
"""

from __future__ import annotations

import ast
import hashlib
import json
import math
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
PROVENANCE = "provenance.json"
# D164: reports the rule refuses to have beside the others, committed and not admitted.
HELD_DIR = "docs/observations/ci-runs-held"
HELD_RECORD = "held.json"
HELD_SCHEMA = "vernier.dinov2-held-evidence.v1"

# The one headroom rule (D141): tolerance / largest committed difference, both ends inclusive.
HEADROOM_MIN = 5.0
HEADROOM_MAX = 10.0
# D129's bound sits at least this many times above the largest replay difference on file ...
REPLAY_FLOOR = 1e4
# ... and at least this many times below the smallest non-zero backbone drift on file.
REPLAY_CEILING = 1e2
# A run's uploaded reports are filed under ci-runs/<run id>/ and nowhere else.
_RUN_REPORT_IN_DRIFT_DIR = re.compile(r"^ci-run-\d+-(reextraction|replay)\.json$")

# The one finding a held report may raise (the text `check_headroom` ends its third finding with).
REOPEN = "the rule itself is to be reopened in a dated entry"
ONE_TWO_FIVE = (1.0, 2.0, 5.0)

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

    It is what the headroom has to cover at the least: if two measured machines differ from
    each other by this factor, one nobody measured may differ by as much again."""
    per_machine: dict[str, float] = {}
    for o in of_kind(observations, kind):
        if o.full_set and o.machine and o.value > 0:
            per_machine[o.machine] = max(per_machine.get(o.machine, 0.0), o.value)
    if len(per_machine) < 2:
        return None
    return max(per_machine.values()) / min(per_machine.values()), len(per_machine)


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
    spread = machine_spread(observations, kind)
    if spread is not None and spread[0] > HEADROOM_MIN:
        findings.append(
            f"{name}: the {spread[1]} machines on file differ from each other by {spread[0]:.2f}x, more than the "
            f"{HEADROOM_MIN:g}x kept for the machines that are not: {REOPEN}"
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
            line += (
                f"; {spread[1]} machines on file differ by {spread[0]:.3g}x"
                if spread is not None
                else "; fewer than two machines on file show a difference of this kind over the full frame set"
            )
        else:
            line += f", held above {REPLAY_FLOOR:g}x"
        lines.append(line)
    return lines


def duplicates(root: Path) -> list[str]:
    """Files under docs/observations/ with the same bytes as another: evidence is committed once.

    Zero-byte files carry no bytes to duplicate (D324): two empty captures are two events that
    produced no output, not one observation filed twice — what they evidence is the fact of
    emptiness, which the record beside each pins by path, length and digest. Every empty file
    has the empty file's digest, so reading them as duplicates refused every pair of unrelated
    empty captures and nothing else. Files with content are byte-compared exactly as before."""
    base = root / OBSERVATIONS_DIR
    by_digest: dict[str, list[str]] = {}
    if base.is_dir():
        for path in sorted(p for p in base.rglob("*") if p.is_file()):
            data = path.read_bytes()
            if not data:
                continue
            by_digest.setdefault(hashlib.sha256(data).hexdigest(), []).append(path.relative_to(root).as_posix())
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


# --- held reports (D164) --------------------------------------------------------------------------


def _run_directories(root: Path, base: str) -> list[Path]:
    directory = root / base
    return sorted(p for p in directory.iterdir() if p.is_dir()) if directory.is_dir() else []


def held_runs(root: Path) -> list[str]:
    """The run ids filed under `HELD_DIR`, in order."""
    return [p.name for p in _run_directories(root, HELD_DIR)]


def _collect_runs(root: Path, base: str, only: set[str] | None = None) -> list[Observation]:
    out: list[Observation] = []
    for directory in _run_directories(root, base):
        if only is not None and directory.name not in only:
            continue
        for name in (REEXTRACTION, REPLAY):
            path = directory / name
            if path.is_file():
                out += _from_report(path.relative_to(root).as_posix(), json.loads(path.read_text()))
    return out


def collect_held(root: Path) -> list[Observation]:
    """What the held reports state, read as `collect` reads an admitted run's."""
    return _collect_runs(root, HELD_DIR)


def _is_reopen(finding: str) -> bool:
    return finding.endswith(REOPEN)


def check_held(root: Path, observations: list[Observation] | None = None) -> tuple[list[str], list[str]]:
    """(findings, lines to print) for the reports under `HELD_DIR`.

    A held report is evidence the rule has seen and refused, not evidence kept from it. So:

    - Admitted beside everything else, the held reports may raise the reopening finding and no
      other. A tolerance under or over its band with them counted, or a replay near D129's
      bound, is refused here exactly as it would be under `RUNS_DIR`: holding a report does not
      shelter a constant from its measurement.
    - If the rule no longer refuses them, they are filed where it reads them. A held directory
      that outlives its reason is refused.
    - The committed record is what `held_record` computes now.
    """
    held = collect_held(root)
    runs = held_runs(root)
    record_path = root / HELD_DIR / HELD_RECORD
    if not runs:
        stray = [f"{HELD_DIR}/{HELD_RECORD} records held reports and none is committed"] if record_path.is_file() else []
        return stray, []
    admitted = collect(root) if observations is None else observations
    findings: list[str] = []
    notes: list[str] = []
    both = sorted(set(runs) & {p.name for p in _run_directories(root, RUNS_DIR)})
    if both:
        findings.append(f"run(s) {', '.join(both)} are filed under both {RUNS_DIR}/ and {HELD_DIR}/")
    with_held = check_tolerances(root, admitted + held)
    reopen = [f for f in with_held if _is_reopen(f)]
    for finding in with_held:
        if not _is_reopen(finding):
            findings.append(f"with the held reports counted: {finding}")
    if not reopen:
        findings.append(
            f"the rule does not refuse the reports under {HELD_DIR}/ ({', '.join(runs)}): file them under {RUNS_DIR}/, "
            f"where it reads them, and remove {HELD_DIR}/{HELD_RECORD}"
        )
    for finding in reopen:
        notes.append(f"HELD, not admitted (run {', '.join(runs)}; D164): with it the rule refuses. {finding}")
    if not record_path.is_file():
        findings.append(f"{HELD_DIR}/{HELD_RECORD} is missing: write it with `python3 scripts/check_ci_observations.py --write-held-record`")
    elif record_path.read_text() != render_held_record(held_record(root)):
        findings.append(
            f"{HELD_DIR}/{HELD_RECORD} is not what the committed reports and the rule give now: "
            "regenerate it with `python3 scripts/check_ci_observations.py --write-held-record`"
        )
    return findings, notes


def _per_machine(observations: list[Observation], kind: str) -> dict[str, float]:
    """What `machine_spread` compares: each machine's largest non-zero full-set difference."""
    per_machine: dict[str, float] = {}
    for o in of_kind(observations, kind):
        if o.full_set and o.machine and o.value > 0:
            per_machine[o.machine] = max(per_machine.get(o.machine, 0.0), o.value)
    return dict(sorted(per_machine.items()))


def _one_two_five_between(low: float, high: float) -> list[float]:
    """Values of the 1-2-5 series in [low, high], ascending."""
    if not 0 < low <= high:
        return []
    out: list[float] = []
    exponent = math.floor(math.log10(low)) - 1
    while 10.0**exponent <= high:
        for mantissa in ONE_TWO_FIVE:
            value = float(f"{mantissa:g}e{exponent}")
            if low * (1 - 1e-12) <= value <= high * (1 + 1e-12):
                out.append(value)
        exponent += 1
    return out


def _state(root: Path, observations: list[Observation]) -> dict[str, Any]:
    """What the rule reads and says for one set of observations."""
    tol = tolerances(root)
    kinds: dict[str, Any] = {}
    for kind in ("feature", "confidence"):
        name = TOLERANCE_OF[kind]
        top = largest(observations, kind)
        spread = machine_spread(observations, kind)
        entry: dict[str, Any] = {
            "tolerance": name,
            "tolerance_value": tol[name],
            "largest": None if top is None else {"value": top.value, "source": top.source, "machine": top.machine},
            "tolerance_over_largest": None if top is None or top.value <= 0 else tol[name] / top.value,
            "per_machine_largest": _per_machine(observations, kind),
            "machine_spread": None if spread is None else {"factor": spread[0], "machines": spread[1]},
        }
        if top is not None and top.value > 0 and spread is not None:
            # Arithmetic, not a proposal: were the lower factor raised to the spread measured and
            # the upper factor kept, which round values could the constant take.
            low, high = max(HEADROOM_MIN, spread[0]) * top.value, HEADROOM_MAX * top.value
            entry["if_lower_factor_were_the_spread"] = {
                "band": [low, high] if low <= high else None,
                "one_two_five_values_in_band": _one_two_five_between(low, high),
            }
        kinds[kind] = entry
    return {"findings": check_tolerances(root, observations), "kinds": kinds}


def _run_facts(root: Path, base: str, run: str) -> dict[str, Any]:
    directory = root / base / run
    facts: dict[str, Any] = {"directory": f"{base}/{run}", "files": {}}
    for path in sorted(p for p in directory.iterdir() if p.is_file()):
        facts["files"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    provenance = directory / PROVENANCE
    if provenance.is_file():
        facts["commit"] = (json.loads(provenance.read_text()).get("git") or {}).get("commit")
    report = directory / REEXTRACTION
    if report.is_file():
        loaded = json.loads(report.read_text())
        facts["machine"] = _machine(loaded)
        facts["verdict"] = loaded.get("verdict")
    return facts


def held_record(root: Path) -> dict[str, Any]:
    """What the rule says of the held reports, computed from the committed files and nothing else.

    `leave_one_run_out` is the rule applied to every run's reports, admitted and held, less one
    run at a time: it shows which single run's absence clears the finding, so that which report
    is held and which admitted is a stated choice and not a silent one."""
    admitted = collect(root)
    held = collect_held(root)
    everything = admitted + held
    run_of = {
        **{run: RUNS_DIR for run in (p.name for p in _run_directories(root, RUNS_DIR))},
        **{run: HELD_DIR for run in held_runs(root)},
    }
    leave_one_out: dict[str, Any] = {}
    for run, base in sorted(run_of.items()):
        prefix = f"{base}/{run}/"
        rest = [o for o in everything if not o.source.startswith(prefix)]
        found = check_tolerances(root, rest)
        leave_one_out[run] = {"filed_under": base, "rule_refuses": bool(found), "findings": found}
    return {
        "schema": HELD_SCHEMA,
        "decision": "D164",
        "generated_by": "scripts/check_ci_observations.py --write-held-record",
        "what_this_is": (
            "The reports under this directory are a CI run's uploaded reports, unedited. The headroom rule "
            "(scripts/dinov2_observations.py, D141) is unchanged and does not read them. This record is what that "
            "rule says when they are counted beside the admitted observations."
        ),
        "rule": {
            "headroom_min": HEADROOM_MIN,
            "headroom_max": HEADROOM_MAX,
            "replay_floor": REPLAY_FLOOR,
            "replay_ceiling": REPLAY_CEILING,
        },
        "held_runs": {run: _run_facts(root, HELD_DIR, run) for run in held_runs(root)},
        "admitted_runs": {p.name: _run_facts(root, RUNS_DIR, p.name) for p in _run_directories(root, RUNS_DIR)},
        "admitted_only": _state(root, admitted),
        "with_held_admitted": _state(root, everything),
        "leave_one_run_out": leave_one_out,
    }


def render_held_record(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=1, sort_keys=True) + "\n"
