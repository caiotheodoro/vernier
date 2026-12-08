"""The root cause of the machine spread D141's rule refuses on, computed from the committed reports (D324).

D141's comparison between machines reads one ratio: the largest per-machine difference over the
smallest. With run 46605091535 counted it exceeds `HEADROOM_MIN` and the rule asks for a dated
entry. What the ratio does not say is *which* machines sit at its ends and why. This script
computes that from the committed re-extraction reports and nothing else:

- each run's CPU model, its SIMD flags of interest, and whether those flags equal the freezing
  machine's (read the same way `scripts/dinov2_owner_decision.py` reads them);
- the per-machine largest feature and confidence differences `scripts/dinov2_observations.py`
  measures the tolerances against;
- the partition of the machines by whether their flags of interest equal the freezing machine's,
  and the largest-over-smallest ratio *within* each class and *across* the classes.

The record is `docs/DINOV2-SPREAD-ROOTCAUSE.json`; `--write` regenerates it, `--check` refuses
if it is not what this script computes now. The script decides nothing: the rule, the
tolerances and which run is held are unchanged by it. D324 is the entry that decides.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import dinov2_observations as obs  # noqa: E402
import dinov2_owner_decision as owner  # noqa: E402

RECORD = "docs/DINOV2-SPREADROOTCAUSE.json"
SCHEMA = "vernier.dinov2-spread-rootcause.v1"
KINDS = ("feature", "confidence")


def _spread(values: list[float]) -> float | None:
    """Largest over smallest of positive values; None when fewer than two differ from zero."""
    positive = [v for v in values if v > 0]
    return max(positive) / min(positive) if len(positive) >= 2 else None


def rootcause(root: Path) -> dict[str, Any]:
    """The partition and the ratios, computed from the committed reports."""
    evidence = owner._evidence(root)
    freeze_flags = evidence["freezing_machine"]["flags_of_interest"]
    machines: dict[str, Any] = {}
    for run, entry in sorted(evidence["runs"].items()):
        machine = entry["machine"]
        machines.setdefault(machine, {
            "runs": [],
            "filed_under": [],
            "flags_of_interest": entry["flags_of_interest"],
            "flags_equal_the_freezing_machines": entry["flags_equal_the_freezing_machines"],
        })
        machines[machine]["runs"].append(run)
        machines[machine]["filed_under"].append(entry["filed_under"])
    per_machine = evidence["per_machine_largest"]
    classes: dict[str, list[str]] = {"equal_to_the_freezing_machines": [], "different_from_the_freezing_machines": []}
    for machine, entry in sorted(machines.items()):
        key = "equal_to_the_freezing_machines" if entry["flags_equal_the_freezing_machines"] else "different_from_the_freezing_machines"
        classes[key].append(machine)
    kinds: dict[str, Any] = {}
    for kind in KINDS:
        largest_by_machine = per_machine.get(kind) or {}
        in_class: dict[str, Any] = {}
        for class_name, members in sorted(classes.items()):
            values = {m: largest_by_machine[m] for m in members if m in largest_by_machine and largest_by_machine[m] > 0}
            in_class[class_name] = {
                "machines_with_a_difference": sorted(values),
                "largest_over_smallest_within_the_class": _spread(list(values.values())),
                "per_machine_largest": dict(sorted(values.items())),
            }
        equal_values = [largest_by_machine[m] for m in classes["equal_to_the_freezing_machines"] if largest_by_machine.get(m, 0) > 0]
        different_values = [largest_by_machine[m] for m in classes["different_from_the_freezing_machines"] if largest_by_machine.get(m, 0) > 0]
        cross = None
        if equal_values and different_values:
            cross = {
                "smallest_in_the_different_class_over_largest_in_the_equal_class": min(different_values) / max(equal_values),
                "largest_in_the_different_class_over_largest_in_the_equal_class": max(different_values) / max(equal_values),
            }
        all_values = [v for v in largest_by_machine.values() if v > 0]
        kinds[kind] = {
            "largest_over_smallest_all_machines": _spread(all_values),
            "by_flag_class": in_class,
            "across_the_classes": cross,
        }
    return {
        "schema": SCHEMA,
        "decision": "D324",
        "generated_by": "scripts/dinov2_spread_rootcause.py --write",
        "what_this_is": (
            "Why the machines on file differ by more than HEADROOM_MIN when the held run is counted, computed from the "
            "committed re-extraction reports: each machine's SIMD flags of interest against the freezing machine's, the "
            "largest-over-smallest ratio within each flag class, and the ratio across the classes. It decides nothing; "
            "D324 is the entry."
        ),
        "rule": {"headroom_min": obs.HEADROOM_MIN, "headroom_max": obs.HEADROOM_MAX},
        "freezing_machine": evidence["freezing_machine"],
        "machines": machines,
        "kinds": kinds,
    }


def render(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=1, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--write", action="store_true", help=f"write {RECORD}")
    parser.add_argument("--check", action="store_true", help=f"refuse if {RECORD} is not what this script computes now")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    record = rootcause(root)
    if args.write:
        (root / RECORD).write_text(render(record))
        print(f"dinov2-spread-rootcause: wrote {RECORD}")
        return 0
    if args.check:
        path = root / RECORD
        if not path.is_file():
            print(f"dinov2-spread-rootcause: {RECORD} is missing: write it with `python3 scripts/dinov2_spread_rootcause.py --write`", file=sys.stderr)
            return 1
        if path.read_text() != render(record):
            print(
                f"dinov2-spread-rootcause: {RECORD} is not what the committed reports give now: "
                "regenerate it with `python3 scripts/dinov2_spread_rootcause.py --write`",
                file=sys.stderr,
            )
            return 1
        print(f"dinov2-spread-rootcause: {RECORD} is what the committed reports give.")
        return 0
    print(render(record), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
