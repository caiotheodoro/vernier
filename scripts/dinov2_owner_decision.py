"""The owner's decision on D141's comparison between machines, as a package that can be run.

`scripts/dinov2_observations.py` (D141) refuses when the machines on file differ from each other
by more than `HEADROOM_MIN`, and answers that case with "the rule itself is to be reopened in a
dated entry". The reports of run 46605091535 raise exactly that and are held, committed and not
admitted (D164). Two branches changed the comparison so that it passed on the evidence that had
made it refuse, and neither was merged (D157, D161): which comparison the rule makes is the
owner's decision.

This module makes no part of that decision and changes no part of the rule. It imports the rule
and reads the committed reports, and it writes what a decision needs, computed:

- **evidence**: each run, admitted or held, with its machine, its instruction-set flags, its
  largest differences and how far under the tolerance it sits.
- **direction**: the spread between machines as it grew, run by run in the order the reports were
  observed, split into the part that raised the largest machine and the part that lowered the
  smallest. The tolerance is one-sided; the two parts are not the same kind of news.
- **reference**: the spread is a ratio of distances from whichever machine froze the features.
  The reports keep a largest absolute difference, which is a distance, so the triangle
  inequality bounds what the same ratio would have been had another machine on file frozen
  them. Bounds, not measurements: the reports do not keep the features.
- **options**: D141's comparison and each alternative on record, every one applied to the same
  sets of observations: what is admitted, everything committed, everything less one run, the
  arrival order, and a machine nobody has measured reporting each value on a grid. For each
  option the record says whether it passes where D141 refuses (that is: whether it is weaker on
  this evidence), and whether it ever refused where D141 passed.
- **after_the_owner_step**: the held run moved beside the others in a scratch copy of the
  observations, the unchanged gate run on that copy, and each option's verdict there.

`docs/DINOV2-OWNER-DECISION.json` is that record and `docs/DINOV2-OWNER-DECISION.md` its
rendering; `--check` (and `tests/test_dinov2_owner_decision.py`) refuse when either is not what
this module computes now. `--template OPTION` prints the skeleton of the entry the owner writes.

An option is a comparison between machines. Every option keeps D141's two band checks
(`HEADROOM_MIN` and `HEADROOM_MAX` times the largest committed difference) as they are, by
calling `dinov2_observations.check_headroom` and replacing only its third finding.

It reads files. It imports neither torch nor the re-extraction check, and contacts nothing.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_ci_observations as gate  # noqa: E402
import dinov2_observations as obs  # noqa: E402

RECORD = "docs/DINOV2-OWNER-DECISION.json"
RENDERING = "docs/DINOV2-OWNER-DECISION.md"
SCHEMA = "vernier.dinov2-owner-decision-package.v1"
GENERATED_BY = "python3 scripts/dinov2_owner_decision.py --write"
FREEZE_REPORT = f"{obs.DRIFT_DIR}/freeze-machine-reextraction.json"
COMPARED_KINDS = ("feature", "confidence")
HYPOTHETICAL = "a machine not on file"
# The grid a hypothetical machine's difference is drawn from: decades, and points per decade.
GRID_DECADES = (-9, -2)
GRID_PER_DECADE = 100

Observations = list[obs.Observation]
# A comparison between machines: (the statistic, what it is refused above) or None when there
# are too few machines for it. `tolerance` is the constant of that kind.
Comparison = Callable[[Observations, str, float], "tuple[float, float] | None"]


# --- the comparisons ------------------------------------------------------------------------------


def _ranked(observations: Observations, kind: str) -> list[float]:
    """Per-machine largest differences as `machine_spread` reads them, largest first."""
    return sorted(obs._per_machine(observations, kind).values(), reverse=True)


def _d141(observations: Observations, kind: str, tolerance: float) -> tuple[float, float] | None:
    spread = obs.machine_spread(observations, kind)
    return None if spread is None else (spread[0], obs.HEADROOM_MIN)


def _step_models(observations: Observations, kind: str, tolerance: float) -> tuple[float, float] | None:
    ranked = _ranked(observations, kind)
    return None if len(ranked) < 2 else (ranked[0] / ranked[1], obs.HEADROOM_MIN)


def _step_values(observations: Observations, kind: str, tolerance: float) -> tuple[float, float] | None:
    ranked = sorted(set(_ranked(observations, kind)), reverse=True)
    return None if len(ranked) < 2 else (ranked[0] / ranked[1], obs.HEADROOM_MIN)


def _implied(observations: Observations, kind: str, tolerance: float) -> tuple[float, float] | None:
    spread = obs.machine_spread(observations, kind)
    top = obs.largest(observations, kind)
    if spread is None or top is None or top.value <= 0:
        return None
    return spread[0], tolerance / top.value


def _none(observations: Observations, kind: str, tolerance: float) -> tuple[float, float] | None:
    return None


# id -> (comparison, what it compares, where it comes from, whether adopting it edits the rule)
OPTIONS: dict[str, tuple[Comparison, str, str, bool]] = {
    "affirm-d141": (
        _d141,
        "largest per-machine difference over the smallest, refused above HEADROOM_MIN",
        "D141, as committed; the finding is evaluated by dinov2_observations.check_headroom itself",
        False,
    ),
    "implied-machine-within-tolerance": (
        _implied,
        "the same largest-over-smallest ratio, refused above tolerance over largest: a machine as far above the "
        "largest on file as the largest is above the smallest would exceed the tolerance",
        "this package: D141's stated reason ('one nobody measured may differ by as much again') in the tolerance's units",
        True,
    ),
    "record-step-cpu-models": (
        _step_models,
        "largest per-machine difference over the second largest, by CPU model string, refused above HEADROOM_MIN",
        "branch hillclimb/w6/vernier-dinov2-green-run-reports, commit d6cf82d; not merged (D157)",
        True,
    ),
    "record-step-distinct-values": (
        _step_values,
        "largest per-machine difference over the next distinct value, refused above HEADROOM_MIN",
        "branch hillclimb/w7/vernier-dinov2-reports-owner-decision, commit d6179b8; not merged (D161). That branch "
        "also adds an equality between reports of one environment and a survey of uncommitted runs; neither is "
        "in this tree and neither is evaluated here",
        True,
    ),
    "no-comparison": (
        _none,
        "no comparison between machines; the two band checks alone",
        "this package: the floor every other option is at least as strict as, listed so that the weakest choice is named",
        True,
    ),
}
D141_OPTION = "affirm-d141"


def rule_findings(root: Path, observations: Observations, tol: dict[str, float] | None = None) -> list[str]:
    """`dinov2_observations.check_tolerances` on these observations, with the constants read once.

    The same three calls in the same order; `tests/test_dinov2_owner_decision.py` holds the two
    equal on every set of observations the record uses."""
    tol = obs.tolerances(root) if tol is None else tol
    findings = obs.check_headroom("FEATURE_ABS_TOL", tol["FEATURE_ABS_TOL"], observations, "feature")
    findings += obs.check_headroom("PROBA_ABS_TOL", tol["PROBA_ABS_TOL"], observations, "confidence")
    findings += obs.check_replay(tol["REPLAY_ABS_TOL"], observations)
    return findings


def findings_under(
    option: str, root: Path, observations: Observations, tol: dict[str, float] | None = None, d141: list[str] | None = None
) -> list[str]:
    """Every finding the rule raises, with its between-machines finding replaced by the option's."""
    tol = obs.tolerances(root) if tol is None else tol
    d141 = rule_findings(root, observations, tol) if d141 is None else d141
    if option == D141_OPTION:
        return list(d141)
    comparison = OPTIONS[option][0]
    out = [f for f in d141 if not f.endswith(obs.REOPEN)]
    for kind in COMPARED_KINDS:
        name = obs.TOLERANCE_OF[kind]
        result = comparison(observations, kind, tol[name])
        if result is not None and result[0] > result[1]:
            out.append(f"{name}: {option}: {result[0]:.2f} is over {result[1]:.2f}: {obs.REOPEN}")
    return out


def _statistics(option: str, root: Path, observations: Observations) -> dict[str, Any]:
    tol = obs.tolerances(root)
    out: dict[str, Any] = {}
    for kind in COMPARED_KINDS:
        result = OPTIONS[option][0](observations, kind, tol[obs.TOLERANCE_OF[kind]])
        out[kind] = None if result is None else {"statistic": result[0], "refused_above": result[1], "refuses": result[0] > result[1]}
    return out


def _verdict(option: str, root: Path, observations: Observations) -> dict[str, Any]:
    found = findings_under(option, root, observations)
    return {"refuses": bool(found), "findings": found, "comparison": _statistics(option, root, observations)}


# --- the sets of observations ---------------------------------------------------------------------


def _runs(root: Path) -> dict[str, str]:
    """run id -> the directory it is filed under."""
    return {
        **{p.name: obs.RUNS_DIR for p in obs._run_directories(root, obs.RUNS_DIR)},
        **{run: obs.HELD_DIR for run in obs.held_runs(root)},
    }


def _of_run(observations: Observations, base: str, run: str) -> Observations:
    prefix = f"{base}/{run}/"
    return [o for o in observations if o.source.startswith(prefix)]


def _observed_at(root: Path, base: str, run: str) -> str:
    return str(json.loads((root / base / run / obs.REEXTRACTION).read_text()).get("observed_at") or "")


def _arrival_order(root: Path) -> list[str]:
    runs = _runs(root)
    return sorted(runs, key=lambda run: (_observed_at(root, runs[run], run), run))


def _everything(root: Path) -> Observations:
    return obs.collect(root) + obs.collect_held(root)


# --- evidence -------------------------------------------------------------------------------------


def _flags(report: dict[str, Any]) -> dict[str, bool]:
    cpu = (report.get("environment") or {}).get("cpu") or {}
    return {str(k): bool(v) for k, v in sorted((cpu.get("flags_of_interest") or {}).items())}


def _evidence(root: Path) -> dict[str, Any]:
    tol = obs.tolerances(root)
    everything = _everything(root)
    freeze = json.loads((root / FREEZE_REPORT).read_text())
    freeze_flags = _flags(freeze)
    runs: dict[str, Any] = {}
    for run in _arrival_order(root):
        base = _runs(root)[run]
        report = json.loads((root / base / run / obs.REEXTRACTION).read_text())
        mine = _of_run(everything, base, run)
        entry: dict[str, Any] = {
            "filed_under": base,
            "observed_at": report.get("observed_at"),
            "machine": obs._machine(report),
            "reextraction_check": report.get("verdict"),
            "flags_of_interest": _flags(report),
            "flags_equal_the_freezing_machines": _flags(report) == freeze_flags,
            "torch_num_threads": (report.get("environment") or {}).get("torch_num_threads"),
        }
        for kind in COMPARED_KINDS:
            top = obs.largest(mine, kind)
            name = obs.TOLERANCE_OF[kind]
            entry[kind] = None if top is None else {"largest": top.value, "tolerance_over_it": tol[name] / top.value if top.value > 0 else None}
        runs[run] = entry
    return {
        "tolerances": {obs.TOLERANCE_OF[kind]: tol[obs.TOLERANCE_OF[kind]] for kind in COMPARED_KINDS},
        "freezing_machine": {
            "source": FREEZE_REPORT,
            "machine": obs._machine(freeze),
            "flags_of_interest": freeze_flags,
            "feature_largest": float(freeze["features"]["max_abs_diff"]),
            "in_the_comparison": float(freeze["features"]["max_abs_diff"]) > 0,
            "why": "machine_spread reads differences above zero; the freezing machine reproduces its own features exactly",
        },
        "runs": runs,
        "per_machine_largest": {kind: obs._per_machine(everything, kind) for kind in COMPARED_KINDS},
    }


# --- direction ------------------------------------------------------------------------------------


def _direction(root: Path) -> dict[str, Any]:
    """The spread as each run arrived: what raised the largest machine and what lowered the smallest."""
    runs = _runs(root)
    everything = _everything(root)
    in_runs = [o for run, base in runs.items() for o in _of_run(everything, base, run)]
    seen: Observations = [o for o in everything if o not in in_runs]
    out: dict[str, Any] = {}
    for kind in COMPARED_KINDS:
        steps: list[dict[str, Any]] = []
        current = list(seen)
        raised = lowered = 1.0
        for run in _arrival_order(root):
            before = _ranked(current, kind)
            current = current + _of_run(everything, runs[run], run)
            after = _ranked(current, kind)
            step: dict[str, Any] = {"run": run, "filed_under": runs[run], "machines_after": len(after)}
            if before and after:
                up, down = after[0] / before[0], before[-1] / after[-1]
                raised, lowered = raised * up, lowered * down
                step.update({"largest_raised_by": up, "smallest_lowered_by": down})
            spread = obs.machine_spread(current, kind)
            step["spread_after"] = None if spread is None else spread[0]
            steps.append(step)
        total = obs.machine_spread(current, kind)
        entry: dict[str, Any] = {"steps": steps, "spread": None if total is None else total[0]}
        if total is not None and total[0] > 1:
            entry.update(
                {
                    "from_raising_the_largest": raised,
                    "from_lowering_the_smallest": lowered,
                    "share_of_log_spread_from_lowering_the_smallest": math.log(lowered) / math.log(total[0]),
                    "refuses_from_raising_alone": raised > obs.HEADROOM_MIN,
                    "refuses_from_lowering_alone": lowered > obs.HEADROOM_MIN,
                }
            )
        out[kind] = entry
    return out


# --- reference ------------------------------------------------------------------------------------


def _reference(root: Path) -> dict[str, Any]:
    """D141's ratio for the feature difference, had each machine on file frozen the features.

    The largest absolute feature difference is a distance (the maximum norm over one array of
    values), so for machines a and b at distances d_a and d_b from the freezing machine, their
    distance from each other lies in [|d_a - d_b|, d_a + d_b]. With machine r as the reference,
    the freezing machine lies at exactly d_r and every other machine in that interval. The ratio
    largest over smallest then lies between max(1, largest lower bound / smallest upper bound)
    and the largest upper bound over the smallest lower bound of another machine; a lower bound
    of zero leaves it unbounded above."""
    per_machine = obs._per_machine(_everything(root), "feature")
    freeze_name = obs._machine(json.loads((root / FREEZE_REPORT).read_text())) or "the freezing machine"
    out: dict[str, Any] = {}
    for reference, d_r in per_machine.items():
        bounds: dict[str, tuple[float, float]] = {f"{freeze_name} (froze the features)": (d_r, d_r)}
        for machine, d in per_machine.items():
            if machine != reference:
                bounds[machine] = (abs(d - d_r), d + d_r)
        lows = [low for low, _ in bounds.values()]
        highs = [high for _, high in bounds.values()]
        least = max(1.0, max(lows) / min(highs))
        names = list(bounds)
        pairs = [(bounds[a][1], bounds[b][0]) for a in names for b in names if a != b]
        most = None if any(low <= 0 for _, low in pairs) else max(high / low for high, low in pairs)
        out[reference] = {
            "distance_bounds": {name: list(pair) for name, pair in bounds.items()},
            "spread_at_least": least,
            "spread_at_most": most,
            "d141_would": "refuse" if least > obs.HEADROOM_MIN else "pass" if most is not None and most <= obs.HEADROOM_MIN else "not determined by the reports",
        }
    actual = obs.machine_spread(_everything(root), "feature")
    return {
        "what": "bounds from the triangle inequality on the largest absolute feature difference; the reports do not keep the features",
        "as_frozen": None if actual is None else {"spread": actual[0], "d141_would": "refuse" if actual[0] > obs.HEADROOM_MIN else "pass"},
        "had_this_machine_frozen_the_features": out,
    }


# --- a machine nobody has measured ----------------------------------------------------------------


def _grid() -> list[float]:
    low, high = GRID_DECADES
    return [10.0 ** (low + i / GRID_PER_DECADE) for i in range((high - low) * GRID_PER_DECADE + 1)]


def _hypothetical(kind: str, value: float) -> obs.Observation:
    return obs.Observation(kind, HYPOTHETICAL, value, HYPOTHETICAL, True)


def _next_machine(root: Path, sets: dict[str, Observations]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "what": (
            f"one more machine reporting a largest difference of one kind, on a grid of {GRID_PER_DECADE} values per decade "
            f"from 1e{GRID_DECADES[0]} to 1e{GRID_DECADES[1]}; each interval is the grid values at which the rule with that "
            "option raises nothing. An empty list means the rule already refuses, or refuses whatever the machine reports"
        ),
    }
    tol = obs.tolerances(root)
    never_stricter = {option: True for option in OPTIONS}
    for label, base in sets.items():
        out[label] = {}
        for kind in COMPARED_KINDS:
            intervals: dict[str, list[list[float]]] = {option: [] for option in OPTIONS}
            previous = {option: False for option in OPTIONS}
            for value in _grid():
                with_it = [*base, _hypothetical(kind, value)]
                d141 = rule_findings(root, with_it, tol)
                for option in OPTIONS:
                    ok = not findings_under(option, root, with_it, tol, d141)
                    if not ok and not d141:
                        never_stricter[option] = False
                    if ok and not previous[option]:
                        intervals[option].append([value, value])
                    elif ok:
                        intervals[option][-1][1] = value
                    previous[option] = ok
            out[label][kind] = intervals
    out["refused_nothing_d141_passes"] = never_stricter
    return out


# --- affirm and refit -----------------------------------------------------------------------------


def _refit(root: Path, observations: Observations) -> dict[str, Any]:
    """Were D141's comparison kept and the lower factor raised to the spread it measured.

    Arithmetic for the option of affirming the comparison and resetting the constants so that
    the rule holds on everything committed. It follows `test_each_tolerance_is_the_tightest_
    round_value_the_rule_allows`: each tolerance is the smallest value of the 1-2-5 series at
    least the lower factor times the largest committed difference."""
    tol = obs.tolerances(root)
    spreads = [s[0] for kind in COMPARED_KINDS if (s := obs.machine_spread(observations, kind)) is not None]
    lower = max([obs.HEADROOM_MIN, *spreads])
    kinds: dict[str, Any] = {}
    needed_upper = obs.HEADROOM_MAX
    for kind in COMPARED_KINDS:
        top = obs.largest(observations, kind)
        if top is None or top.value <= 0:
            continue
        name = obs.TOLERANCE_OF[kind]
        tightest = obs._one_two_five_between(lower * top.value, lower * top.value * 10)[0]
        needed_upper = max(needed_upper, tightest / top.value)
        kinds[kind] = {
            "tolerance": name,
            "now": tol[name],
            "tightest_round_value": tightest,
            "over_largest": tightest / top.value,
            "times_the_present_tolerance": tightest / tol[name],
        }
    return {
        "lower_factor_needed": lower,
        "upper_factor_needed": needed_upper,
        "upper_factor_now": obs.HEADROOM_MAX,
        "fits_under_the_present_upper_factor": needed_upper <= obs.HEADROOM_MAX,
        "kinds": kinds,
    }


# --- the owner's step, rehearsed ------------------------------------------------------------------


def _rehearse(root: Path) -> dict[str, Any]:
    """Move every held run beside the admitted ones in a scratch copy and apply the gate and each option there."""
    with tempfile.TemporaryDirectory(prefix="dinov2-owner-step-") as scratch:
        copy = Path(scratch)
        shutil.copytree(root / obs.OBSERVATIONS_DIR, copy / obs.OBSERVATIONS_DIR)
        for rel in (gate.SNAPSHOT, obs.TOLERANCE_SOURCE):
            (copy / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / rel, copy / rel)
        moved = obs.held_runs(copy)
        for run in moved:
            shutil.move(str(copy / obs.HELD_DIR / run), str(copy / obs.RUNS_DIR / run))
        held_dir = copy / obs.HELD_DIR
        if held_dir.exists():
            shutil.rmtree(held_dir)
        gate_findings, _ = gate.check(copy)
        admitted = obs.collect(copy)
        what = (
            f"a scratch copy of {obs.OBSERVATIONS_DIR}/, {gate.SNAPSHOT} and {obs.TOLERANCE_SOURCE}; the held run(s) moved to "
            f"{obs.RUNS_DIR}/ and {obs.HELD_DIR}/ removed, which is the step D164 leaves to the owner. The copy has no git "
            "history, so the gate does not check artifact digests against their commits there; the committed tree's gate does"
        )
        if not moved:
            what = (
                f"a scratch copy of {obs.OBSERVATIONS_DIR}/, {gate.SNAPSHOT} and {obs.TOLERANCE_SOURCE}; no run is filed under "
                f"{obs.HELD_DIR}/, so nothing moves. The copy has no git history, so the gate does not check artifact digests "
                "against their commits there; the committed tree's gate does"
            )
        return {
            "what": what,
            "runs_moved": moved,
            "unchanged_gate": {"refuses": bool(gate_findings), "findings": gate_findings},
            "options": {option: _verdict(option, copy, admitted) for option in OPTIONS},
        }


# --- the record -----------------------------------------------------------------------------------


def _steps(option: str, held: list[str]) -> list[str]:
    if not held:
        return []
    move = [f"git mv {obs.HELD_DIR}/{run} {obs.RUNS_DIR}/{run}" for run in held] + [
        f"git rm {obs.HELD_DIR}/{obs.HELD_RECORD}",
        "tests/test_dinov2_tolerances.py: move the held run's pins from _HELD_PINNED to _PINNED under their new paths, and "
        "remove the tests that name a held run",
    ]
    entry = f"write the dated entry in docs/DECISIONS.md (`python3 scripts/dinov2_owner_decision.py --template {option}` prints its skeleton)"
    close = [f"{GENERATED_BY}", "make check-ci-observations", "python3 -m pytest tests/test_dinov2_tolerances.py tests/test_ci_observations.py tests/test_dinov2_owner_decision.py"]
    if option == D141_OPTION:
        return [
            entry + ", saying which of the two follows from the refusal:",
            "(a) the run stays held: no file moves, `make check-ci-observations` keeps ending with NOT CLOSED, and the entry says that is the accepted state; or",
            "(b) the constants are reset so the unchanged comparison holds: HEADROOM_MIN, HEADROOM_MAX and the tolerances in "
            f"{obs.TOLERANCE_SOURCE} to the values under `affirm_and_refit`, then:",
            *move,
            *close,
        ]
    return [
        entry,
        f"scripts/dinov2_observations.py::check_headroom: replace the comparison of machine_spread with HEADROOM_MIN by this option's "
        f"(scripts/dinov2_owner_decision.py::OPTIONS['{option}'] is the same arithmetic), keeping machine_spread printed by describe()",
        "tests/test_dinov2_tolerances.py::test_the_headroom_covers_the_spread_between_the_machines_on_file: assert the new comparison",
        *move,
        *close,
    ]


def build(root: Path) -> dict[str, Any]:
    admitted = obs.collect(root)
    everything = _everything(root)
    runs = _runs(root)
    sets: dict[str, Observations] = {"admitted_only": admitted, "everything_committed": everything}
    for run, base in sorted(runs.items()):
        gone = _of_run(everything, base, run)
        sets[f"everything_less_run_{run}"] = [o for o in everything if o not in gone]
    in_runs = [o for run, base in runs.items() for o in _of_run(everything, base, run)]
    current: Observations = [o for o in everything if o not in in_runs]
    arrival: dict[str, Observations] = {}
    for run in _arrival_order(root):
        current = current + _of_run(everything, runs[run], run)
        arrival[f"through_run_{run}"] = list(current)
    d141 = {label: bool(rule_findings(root, observed)) for label, observed in {**sets, **arrival}.items()}
    next_machine = _next_machine(root, {"admitted_only": admitted, "everything_committed": everything})
    held = obs.held_runs(root)
    options: dict[str, Any] = {}
    for option, (_, compares, origin, edits_rule) in OPTIONS.items():
        verdicts = {label: _verdict(option, root, observed) for label, observed in sets.items()}
        order = {label: _verdict(option, root, observed)["refuses"] for label, observed in arrival.items()}
        refuses = {**{label: v["refuses"] for label, v in verdicts.items()}, **order}
        options[option] = {
            "compares": compares,
            "origin": origin,
            "edits_the_rule": edits_rule,
            "applied_to": verdicts,
            "refuses_in_arrival_order": order,
            "passes_where_d141_refuses": sorted(label for label, r in refuses.items() if d141[label] and not r),
            "refuses_where_d141_passes": sorted(label for label, r in refuses.items() if not d141[label] and r),
            "weaker_than_d141_on_the_committed_evidence": d141["everything_committed"] and not refuses["everything_committed"],
            "refused_no_hypothetical_machine_d141_accepts": next_machine["refused_nothing_d141_passes"][option],
            "closes_the_held_run": not refuses["everything_committed"],
            "owner_steps": _steps(option, held),
        }
    del next_machine["refused_nothing_d141_passes"]
    what_this_is = (
        "What the owner's decision on D141's comparison between machines can be read from, computed from the committed "
        "reports and the committed rule. It decides nothing: the rule, its factors and the tolerances are as committed, "
        "the held run is held, and `make check-ci-observations` ends with NOT CLOSED until a dated entry of the owner's "
        "says which option holds. No option is recommended here."
        if held
        else "What the owner's decision on D141's comparison between machines can be read from, computed from the committed "
        f"reports and the committed rule. No run is held under {obs.HELD_DIR}/ in this tree. The record is arithmetic on "
        "the reports that remain; it decides nothing and recommends nothing."
    )
    return {
        "schema": SCHEMA,
        "generated_by": GENERATED_BY,
        "what_this_is": what_this_is,
        "rule": {"headroom_min": obs.HEADROOM_MIN, "headroom_max": obs.HEADROOM_MAX, "source": "scripts/dinov2_observations.py"},
        "held_runs": held,
        "evidence": _evidence(root),
        "direction": _direction(root),
        "reference": _reference(root),
        "d141_refuses": d141,
        "options": options,
        "affirm_and_refit": _refit(root, everything),
        "next_machine": next_machine,
        "after_the_owner_step": _rehearse(root),
    }


def render_record(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=1, sort_keys=True) + "\n"


# --- the rendering --------------------------------------------------------------------------------


def _g(value: Any) -> str:
    return "none" if value is None else f"{value:.3g}" if isinstance(value, float) else str(value)


def _intervals(intervals: list[list[float]]) -> str:
    return "none" if not intervals else "; ".join(f"{low:.3g} to {high:.3g}" for low, high in intervals)


def render_markdown(record: dict[str, Any]) -> str:
    ev, held = record["evidence"], record["held_runs"]
    lines = [
        "# The DINOv2 headroom rule: what the owner's decision can be read from",
        "",
        f"Generated by `{GENERATED_BY}` from the committed reports and `scripts/dinov2_observations.py`; every figure is in "
        f"`{RECORD}` and none is typed here. `make check-dinov2-owner-decision` refuses if either file is not what that command writes.",
        "",
        record["what_this_is"],
        "",
        f"Held run(s): {', '.join(held) or 'none'}. Rule: a tolerance is {_g(record['rule']['headroom_min'])} to "
        f"{_g(record['rule']['headroom_max'])} times the largest committed difference of its kind, and the machines on file may "
        f"not differ from each other by more than {_g(record['rule']['headroom_min'])} times (D141).",
        "",
        "## Evidence",
        "",
        "| run | filed under | machine | flags equal the freezing machine's | AVX-512F | largest feature difference | tolerance over it | largest confidence difference | tolerance over it |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for run, e in ev["runs"].items():
        feature, confidence = e["feature"] or {}, e["confidence"] or {}
        lines.append(
            f"| {run} | `{e['filed_under']}` | {e['machine']} | {'yes' if e['flags_equal_the_freezing_machines'] else 'no'} | "
            f"{'yes' if e['flags_of_interest'].get('avx512f') else 'no'} | {_g(feature.get('largest'))} | {_g(feature.get('tolerance_over_it'))} | "
            f"{_g(confidence.get('largest'))} | {_g(confidence.get('tolerance_over_it'))} |"
        )
    fm = ev["freezing_machine"]
    lines += [
        "",
        f"The freezing machine ({fm['machine']}, `{fm['source']}`) reports a largest feature difference of {_g(fm['feature_largest'])} "
        f"and is {'in' if fm['in_the_comparison'] else 'not in'} the comparison: {fm['why']}. AVX-512F on it: "
        f"{'yes' if fm['flags_of_interest'].get('avx512f') else 'no'}.",
        "",
        "## Direction: what moved the spread",
        "",
        "Runs in the order their reports were observed. The tolerance bounds a difference from above, so a machine that raises "
        "the largest difference and a machine that lowers the smallest are different news; D141's ratio counts both.",
        "",
    ]
    for kind in COMPARED_KINDS:
        d = record["direction"][kind]
        lines += [f"**{kind}** (spread {_g(d['spread'])}):", "", "| run | filed under | largest raised by | smallest lowered by | spread after |", "|---|---|---|---|---|"]
        for step in d["steps"]:
            lines.append(
                f"| {step['run']} | `{step['filed_under']}` | {_g(step.get('largest_raised_by'))} | {_g(step.get('smallest_lowered_by'))} | {_g(step['spread_after'])} |"
            )
        if "from_raising_the_largest" in d:
            lines += [
                "",
                f"Of the spread, {_g(d['from_raising_the_largest'])} came from raising the largest and {_g(d['from_lowering_the_smallest'])} "
                f"from lowering the smallest ({_g(100 * d['share_of_log_spread_from_lowering_the_smallest'])}% of its logarithm). Over "
                f"{_g(record['rule']['headroom_min'])} from raising alone: {'yes' if d['refuses_from_raising_alone'] else 'no'}; from lowering "
                f"alone: {'yes' if d['refuses_from_lowering_alone'] else 'no'}.",
            ]
        lines.append("")
    ref = record["reference"]
    lines += [
        "## Reference: the ratio depends on which machine froze the features",
        "",
        f"These are {ref['what']}. As frozen, the feature spread is {_g((ref['as_frozen'] or {}).get('spread'))} and D141 would "
        f"{(ref['as_frozen'] or {}).get('d141_would')}.",
        "",
        "| had this machine frozen the features | spread at least | spread at most | D141 would |",
        "|---|---|---|---|",
    ]
    for machine, r in ref["had_this_machine_frozen_the_features"].items():
        lines.append(f"| {machine} | {_g(r['spread_at_least'])} | {'unbounded' if r['spread_at_most'] is None else _g(r['spread_at_most'])} | {r['d141_would']} |")
    lines += [
        "",
        "## Options",
        "",
        "Each keeps D141's two band checks and differs in the comparison between machines. \"Weaker\" means: passes on everything "
        "committed, where D141 refuses.",
        "",
        "| option | edits the rule | refuses on what is admitted | refuses on everything committed | weaker than D141 on this evidence | ever refuses where D141 passes | "
        + ("closes the held run" if held else "passes on everything committed")
        + " |",
        "|---|---|---|---|---|---|---|",
    ]
    for option, o in record["options"].items():
        stricter = bool(o["refuses_where_d141_passes"]) or not o["refused_no_hypothetical_machine_d141_accepts"]
        lines.append(
            f"| `{option}` | {'yes' if o['edits_the_rule'] else 'no'} | {'yes' if o['applied_to']['admitted_only']['refuses'] else 'no'} | "
            f"{'yes' if o['applied_to']['everything_committed']['refuses'] else 'no'} | {'yes' if o['weaker_than_d141_on_the_committed_evidence'] else 'no'} | "
            f"{'yes' if stricter else 'no'} | {'yes' if o['closes_the_held_run'] else 'no'} |"
        )
    lines.append("")
    for option, o in record["options"].items():
        lines += [f"### `{option}`", "", f"Compares: {o['compares']}.", "", f"Origin: {o['origin']}.", ""]
        for kind in COMPARED_KINDS:
            c = o["applied_to"]["everything_committed"]["comparison"][kind]
            if c is not None:
                lines.append(f"- {kind}, everything committed: {_g(c['statistic'])} against {_g(c['refused_above'])}: {'refuses' if c['refuses'] else 'passes'}.")
        order = ", ".join(f"{label.removeprefix('through_run_')} {'refuses' if r else 'passes'}" for label, r in o["refuses_in_arrival_order"].items())
        lines += [f"- In arrival order: {order}.", "- A machine not on file, feature difference accepted:"]
        for label in ("admitted_only", "everything_committed"):
            lines.append(f"  - on {label.replace('_', ' ')}: {_intervals(record['next_machine'][label]['feature'][option])}")
        step_lines = [f"{i}. {step}" for i, step in enumerate(o["owner_steps"], 1)]
        if not step_lines:
            step_lines = ["- None: no run is held; the package records the tree and chooses nothing."]
        lines += ["", "The owner's steps:", ""] + step_lines + [""]
    refit = record["affirm_and_refit"]
    lines += [
        "## Affirming D141 and resetting the constants",
        "",
        f"Were the comparison kept and the lower factor raised to the spread measured, the lower factor would be {_g(refit['lower_factor_needed'])} "
        f"and the upper factor at least {_g(refit['upper_factor_needed'])} (now {_g(refit['upper_factor_now'])}); it "
        f"{'fits' if refit['fits_under_the_present_upper_factor'] else 'does not fit'} under the present upper factor.",
        "",
        "| tolerance | now | tightest round value | over the largest difference | times the present value |",
        "|---|---|---|---|---|",
    ]
    for k in refit["kinds"].values():
        lines.append(f"| `{k['tolerance']}` | {_g(k['now'])} | {_g(k['tightest_round_value'])} | {_g(k['over_largest'])} | {_g(k['times_the_present_tolerance'])} |")
    after = record["after_the_owner_step"]
    lines += [
        "",
        "## The owner's step, rehearsed",
        "",
        f"On {after['what']}. Runs moved: {', '.join(after['runs_moved']) or 'none'}.",
        "",
        f"The unchanged gate {'refuses' if after['unchanged_gate']['refuses'] else 'passes'} there, with {len(after['unchanged_gate']['findings'])} finding(s):",
        "",
        *[f"- {finding}" for finding in after["unchanged_gate"]["findings"]],
        "",
        "| option | refuses after the step |",
        "|---|---|",
        *[f"| `{option}` | {'yes' if v['refuses'] else 'no'} |" for option, v in after["options"].items()],
        "",
        "## What this does not show",
        "",
        "- Every runner on file is an x86-64 Linux runner of one image; no other architecture is measured.",
        "- The reference bounds are bounds. The reports keep the largest difference and not the features, so the distance between two runners is not measured.",
        "- The flags a report keeps are the ones listed; a machine's arithmetic is not only its flags (thread count and library builds are in the reports and not compared here).",
        "- The grid for a machine not on file is a grid: an interval's ends are grid values, not the rule's exact thresholds.",
        "- The equality between reports of one environment and the survey of uncommitted runs that the seventh wave's branch adds are not in this tree and are not evaluated.",
        "- Nothing here was observed on GitHub or measured on a machine; it is arithmetic on committed files.",
        "",
    ]
    return "\n".join(lines)


def template(option: str, record: dict[str, Any]) -> str:
    o = record["options"][option]
    steps = "\n".join(f"{i}. {step}" for i, step in enumerate(o["owner_steps"], 1))
    if not steps:
        steps = "No steps: no run is held; the package records the tree and chooses nothing."
    return (
        f"## D<next> — The owner's decision on D141's comparison between machines: `{option}` (<date> UTC)\n\n"
        f"Decided by the repository's owner. Option `{option}` of `{RECORD}`: {o['compares']}.\n\n"
        "**Why this comparison.** <the owner's reason; the record's direction and reference sections are evidence for it, not the reason>\n\n"
        f"**What it does on the evidence.** Read from `{RECORD}`, not typed: it "
        f"{'passes' if o['closes_the_held_run'] else 'refuses'} on everything committed, and is "
        f"{'weaker than' if o['weaker_than_d141_on_the_committed_evidence'] else 'not weaker than'} D141's comparison there.\n\n"
        "**What follows.** <the held run is admitted, or stays held, and why>\n\n"
        "**Limits.** <what the comparison chosen does not catch>\n\n"
        "**Reversal.** <what would reopen it>\n\n"
        f"Steps:\n\n{steps}\n"
    )


def check(root: Path) -> list[str]:
    record = build(root)
    findings: list[str] = []
    for rel, wanted in ((RECORD, render_record(record)), (RENDERING, render_markdown(record))):
        path = root / rel
        if not path.is_file():
            findings.append(f"{rel} is missing: write it with `{GENERATED_BY}`")
        elif path.read_text() != wanted:
            findings.append(f"{rel} is not what the committed reports and the rule give now: regenerate it with `{GENERATED_BY}`")
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true", help=f"write {RECORD} and {RENDERING}")
    group.add_argument("--check", action="store_true", help="refuse if either file is not what is computed now")
    group.add_argument("--template", choices=sorted(OPTIONS), help="print the skeleton of the owner's entry for one option")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.template:
        print(template(args.template, build(root)))
        return 0
    if args.write:
        record = build(root)
        (root / RECORD).write_text(render_record(record))
        (root / RENDERING).write_text(render_markdown(record))
        print(f"dinov2-owner-decision: wrote {RECORD} and {RENDERING}")
    findings = check(root)
    for finding in findings:
        print(f"dinov2-owner-decision: {finding}", file=sys.stderr)
    if findings:
        print(f"dinov2-owner-decision: REFUSING, {len(findings)} finding(s).", file=sys.stderr)
        return 1
    record = json.loads((root / RECORD).read_text())
    held = record["held_runs"]
    print(f"dinov2-owner-decision: {RECORD} and {RENDERING} are what the committed reports and the rule give.")
    if held:
        print(
            f"dinov2-owner-decision: NOT DECIDED: run(s) {', '.join(held)} are held and no option is chosen here; "
            "the dated entry that chooses one is the owner's (D141, D164)."
        )
    else:
        print("dinov2-owner-decision: nothing is held; the package records the committed reports as they stand and chooses nothing.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
