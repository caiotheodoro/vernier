"""Is `data/deff_interval_calibration_posthoc.json` still what its generator writes from its inputs?

D206's file is a simulation that takes minutes of one core, and D210 took it out of the two lists
`make validate` regenerates. Since then nothing in `validate` held more than one of its cells: the
generator, a module it imports, a file it reads, or the file itself could change and the tree would
still be green with statistical evidence nobody had rerun.

This script puts the boundary where the cost is. A full run is made once, by `--regenerate`, and
leaves a receipt, `docs/observations/deff-interval-calibration/receipt.json`, holding

- the SHA-256 of every file the run depended on: the generator, every module of this repository
  it imports (found by reading the import statements, transitively, and checked against what the
  interpreter in fact loaded during the run), and every file the artifact's `reads` names;
- the SHA-256 of the artifact the run wrote, and of each of its cells, its control and its summary;
- what the run cost: wall and processor seconds for the whole and for each cell, on which
  interpreter and libraries, under what load.

`--check`, the default, is the gate `make validate` runs. It recomputes the hashes, simulates
nothing, imports nothing outside the standard library, and fails when any of them is not the
receipt's: the evidence is then stale, or was edited, and the only way back to green is the full
run. A receipt is written by no other path than a full run in the same process, so it cannot be
refreshed without paying for the run it describes.

`--full-check` makes the full run and writes nothing. `--replay-cell ARM/TASK/LEVEL` rebuilds the
named cells alone and compares each with the committed one.

What the gate does not show. That the committed file equals a fresh run on this machine: only a
full run shows that, and the receipt says when one last did and on what. A person who edits the
artifact and the receipt together by hand passes `--check`; the cell that `make test` regenerates,
`--replay-cell` and `--full-check` are what would see it. A change of interpreter or library
moves no hash; the receipt names the versions of its run and `--check` prints a difference without
failing on it, since the random streams and the arithmetic may or may not move with a version.
The timings are one run on a shared machine and are not a benchmark.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import platform
import resource
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent

ARTIFACT = "data/deff_interval_calibration_posthoc.json"
GENERATOR = "scripts/deff_interval_calibration_posthoc.py"
RECEIPT = "docs/observations/deff-interval-calibration/receipt.json"
# Where a module of this repository can live, in the order the generator puts them on `sys.path`.
MODULE_ROOTS: tuple[str, ...] = ("scripts", "src")
SCHEMA = 1
THREAD_VARIABLES: tuple[str, ...] = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def digest(node: Any) -> str:
    """SHA-256 of a JSON value, independent of key order and of the file's indentation."""
    text = json.dumps(node, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(text.encode()).hexdigest()


# --- what the generator imports ---------------------------------------------------------------


def _module_files(root: Path, dotted: str) -> list[str]:
    """Files of this repository that importing `dotted` executes: the module and its packages."""
    parts = dotted.split(".")
    for base in MODULE_ROOTS:
        found: list[str] = []
        for depth in range(1, len(parts) + 1):
            stem = Path(base, *parts[:depth])
            package, module = stem / "__init__.py", stem.with_suffix(".py")
            if (root / package).is_file():
                found.append(package.as_posix())
            elif (root / module).is_file():
                found.append(module.as_posix())
                break
            else:
                break
        if found:
            return found
    return []


def _package_of(rel: str) -> list[str]:
    """Dotted package a file belongs to, for its relative imports."""
    parts = list(Path(rel).with_suffix("").parts[1:])
    return parts[:-1]


def _imported_names(rel: str, tree: ast.AST) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                package = _package_of(rel)
                if Path(rel).name == "__init__.py":
                    package = list(Path(rel).parent.parts[1:])
                base = package[: len(package) - (node.level - 1)]
                module = ".".join([*base, *(node.module.split(".") if node.module else [])])
            else:
                module = node.module or ""
            if module:
                names.append(module)
            # `from package import name` may import a submodule.
            names.extend(f"{module}.{alias.name}" if module else alias.name for alias in node.names)
    return names


def import_closure(root: Path, start: str = GENERATOR) -> list[str]:
    """`start` and every file of this repository an import statement reachable from it names.

    Every import statement counts, wherever it stands in the file, so the list can only be longer
    than what one run loads. `--regenerate` refuses to write a receipt when the interpreter loaded
    a file of the repository that is not in it.
    """
    seen: dict[str, None] = {}
    queue = [start]
    while queue:
        rel = queue.pop()
        if rel in seen:
            continue
        seen[rel] = None
        tree = ast.parse((root / rel).read_text(), filename=rel)
        for name in _imported_names(rel, tree):
            queue.extend(f for f in _module_files(root, name) if f not in seen)
    return sorted(seen)


# --- the fingerprint --------------------------------------------------------------------------


def artifact_parts(payload: dict[str, Any]) -> dict[str, str]:
    """A digest for every part of the artifact that is simulated or derived on its own."""
    parts: dict[str, str] = {}
    for arm, tasks in payload["arms"].items():
        for task, levels in tasks.items():
            for level, cell in levels.items():
                parts[f"{arm}/{task}/{level}"] = digest(cell)
    parts["benign_control"] = digest(payload["benign_control"])
    parts["summary"] = digest(payload["summary"])
    parts["header"] = digest({k: v for k, v in payload.items() if k not in ("arms", "benign_control", "summary")})
    return parts


def fingerprint(root: Path) -> dict[str, Any]:
    """Everything `--check` compares, computed from the work tree with the standard library."""
    payload = json.loads((root / ARTIFACT).read_text())
    reads = list(payload["reads"])
    return {
        "generator": GENERATOR,
        "code": {rel: sha256_file(root / rel) for rel in import_closure(root)},
        "inputs": {rel: (sha256_file(root / rel) if (root / rel).is_file() else "missing") for rel in reads},
        "artifact": {"path": ARTIFACT, "sha256": sha256_file(root / ARTIFACT), "parts": artifact_parts(payload)},
        "sizes": {key: payload[key] for key in ("replicates", "inner_resamples", "observed_resamples", "seed")},
    }


def environment() -> dict[str, str]:
    versions = {"python": platform.python_version(), "machine": platform.machine(), "system": platform.system()}
    for name in ("numpy", "scipy"):
        try:
            versions[name] = str(__import__(name).__version__)
        except ImportError:
            versions[name] = "not installed"
    return versions


def compare(receipt: dict[str, Any], now: dict[str, Any]) -> list[str]:
    """What differs between the receipt's fingerprint and the tree's, in words; empty when fresh."""
    then = receipt.get("fingerprint")
    if receipt.get("schema") != SCHEMA or not isinstance(then, dict):
        return [f"{RECEIPT}: not a receipt this script wrote (schema {receipt.get('schema')!r}, wanted {SCHEMA})"]
    findings: list[str] = []
    if then.get("generator") != now["generator"]:
        findings.append(f"the receipt is for {then.get('generator')!r}, not for {now['generator']}")
    for group, what in (("code", "imported by the generator"), ("inputs", "read by the generator")):
        before, after = dict(then.get(group, {})), now[group]
        for rel in sorted(set(before) | set(after)):
            if rel not in before:
                findings.append(f"{rel}: {what} now, and not when the artifact was last regenerated")
            elif rel not in after:
                findings.append(f"{rel}: {what} when the artifact was last regenerated, and not now")
            elif before[rel] != after[rel]:
                findings.append(f"{rel}: changed since the artifact was last regenerated ({what})")
    if then.get("sizes") != now["sizes"]:
        findings.append(f"the artifact's sizes or seed are {now['sizes']}, the receipt's {then.get('sizes')}")
    before_artifact = dict(then.get("artifact", {}))
    if before_artifact.get("sha256") != now["artifact"]["sha256"]:
        before_parts, after_parts = dict(before_artifact.get("parts", {})), now["artifact"]["parts"]
        moved = sorted(k for k in set(before_parts) | set(after_parts) if before_parts.get(k) != after_parts.get(k))
        where = ", ".join(moved) if moved else "its bytes only: the values are the receipt's"
        findings.append(f"{ARTIFACT}: is not the file the receipt's run wrote (differs in: {where})")
    return findings


def read_receipt(root: Path) -> dict[str, Any] | None:
    path = root / RECEIPT
    if not path.is_file():
        return None
    loaded: dict[str, Any] = json.loads(path.read_text())
    return loaded


def check(root: Path) -> int:
    receipt = read_receipt(root)
    if receipt is None:
        print(f"check-deff-interval-freshness: {RECEIPT} is missing; no full run of {GENERATOR} is on record. Run `make deff-interval-calibration`.")
        return 1
    now = fingerprint(root)
    findings = compare(receipt, now)
    if findings:
        print(f"check-deff-interval-freshness: {ARTIFACT} is not backed by a run of the tree as it stands.")
        for finding in findings:
            print(f"  - {finding}")
        cost = receipt.get("cost", {})
        print(
            "  Rerun `make deff-interval-calibration` (the last full run took "
            f"{cost.get('wall_seconds', '?')} s of wall clock and {cost.get('processor_seconds', '?')} s of processor) "
            "and commit the artifact with its receipt. Do not edit the receipt."
        )
        return 1
    then_env, now_env = receipt.get("environment", {}), environment()
    moved = sorted(k for k in ("python", "numpy", "scipy", "machine") if then_env.get(k) != now_env.get(k))
    note = ""
    if moved:
        note = " Not compared: this interpreter differs from the run's in " + ", ".join(
            f"{k} ({then_env.get(k)} then, {now_env[k]} here)" for k in moved
        ) + "; only a full run says whether the bytes move with it."
    print(
        f"check-deff-interval-freshness: {len(now['code'])} source files, {len(now['inputs'])} inputs and "
        f"{len(now['artifact']['parts'])} parts of {ARTIFACT} are those of the full run of "
        f"{receipt.get('run', {}).get('finished_utc', '?')}; nothing was simulated here.{note}"
    )
    return 0


# --- the full run -----------------------------------------------------------------------------


def _generator() -> Any:
    sys.path.insert(0, str(_ROOT / "scripts"))
    import deff_interval_calibration_posthoc as cal

    return cal


def _loaded_repository_files(root: Path) -> list[str]:
    here = Path(__file__).resolve()
    files = set()
    for module in list(sys.modules.values()):
        name = getattr(module, "__file__", None)
        if not name:
            continue
        path = Path(name).resolve()
        if path != here and path.is_relative_to(root):
            files.add(path.relative_to(root).as_posix())
    return sorted(files)


def _clock() -> tuple[float, float]:
    return time.perf_counter(), time.process_time()


def _head(root: Path) -> dict[str, Any]:
    def git(*args: str) -> str:
        done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
        return done.stdout if done.returncode == 0 else ""

    # The two files this script writes are left out: the receipt is of the run that writes them.
    dirty = [line[3:] for line in git("status", "--porcelain").splitlines() if line[3:] and line[3:] not in (ARTIFACT, RECEIPT)]
    return {"commit": git("rev-parse", "HEAD").strip() or "unknown", "paths_differing_from_that_commit": sorted(dirty)}


def full_run(root: Path) -> tuple[str, dict[str, Any]]:
    """One full run of the generator, timed part by part. Returns the artifact's text and the cost."""
    cal = _generator()
    parts: dict[str, dict[str, float]] = {}
    build_cell, benign_control, summarise = cal.build_cell, cal.benign_control, cal.summarise

    def timed(name_of: Any, function: Any) -> Any:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            wall, cpu = _clock()
            try:
                return function(*args, **kwargs)
            finally:
                done_wall, done_cpu = _clock()
                parts[name_of(args)] = {
                    "wall_seconds": round(done_wall - wall, 2),
                    "processor_seconds": round(done_cpu - cpu, 2),
                }

        return wrapper

    # The generator is not edited to be timed: `build` looks these three up by name when it calls them.
    cal.build_cell = timed(lambda args: "/".join(args[:3]), build_cell)
    cal.benign_control = timed(lambda args: "benign_control", benign_control)
    cal.summarise = timed(lambda args: "summary", summarise)
    load_before = os.getloadavg()
    started = datetime.now(UTC)
    wall, cpu = _clock()
    try:
        text: str = cal.render(cal.build())
    finally:
        cal.build_cell, cal.benign_control, cal.summarise = build_cell, benign_control, summarise
    done_wall, done_cpu = _clock()
    loaded = _loaded_repository_files(root)
    closure = import_closure(root)
    outside = sorted(set(loaded) - set(closure))
    if outside:
        raise SystemExit(
            "the run loaded files of this repository that its import statements do not name, so the receipt "
            f"would not cover them: {', '.join(outside)}"
        )
    cells = {k: v for k, v in parts.items() if k.count("/") == 2}
    cheapest = min(cells, key=lambda k: cells[k]["processor_seconds"])
    dearest = max(cells, key=lambda k: cells[k]["processor_seconds"])
    cost = {
        "what": (
            "one full run in one process, timed around the generator's own functions; processor seconds are "
            "the process's user and system time over all its threads. One run on a shared machine, not a benchmark"
        ),
        "wall_seconds": round(done_wall - wall, 2),
        "processor_seconds": round(done_cpu - cpu, 2),
        "peak_resident_megabytes": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
        "logical_processors": os.cpu_count(),
        "thread_limit_variables": {name: os.environ.get(name, "unset") for name in THREAD_VARIABLES},
        "load_average_one_minute_before": round(load_before[0], 2),
        "load_average_one_minute_after": round(os.getloadavg()[0], 2),
        "n_cells": len(cells),
        "processor_seconds_by_level": {
            level: round(sum(v["processor_seconds"] for k, v in cells.items() if k.rsplit("/", 1)[1] == level), 2)
            for level in sorted({k.rsplit("/", 1)[1] for k in cells})
        },
        "parts": parts,
        "cheapest_cell": cheapest,
        "dearest_cell": dearest,
        "n_repository_files_loaded": len(loaded),
        "n_repository_files_named_by_imports": len(closure),
    }
    run = {
        "started_utc": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "finished_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        **_head(root),
    }
    return text, {"cost": cost, "run": run}


def render_receipt(root: Path, measured: dict[str, Any]) -> str:
    receipt = {
        "schema": SCHEMA,
        "what": (
            f"what the last full run of {GENERATOR} depended on, wrote and cost. Written by "
            "`scripts/deff_interval_freshness.py --regenerate` after the run, in the same process, and by "
            "nothing else; `--check` compares the fingerprint with the work tree and simulates nothing"
        ),
        "standing": "an observation of one run; it states no result of the simulation and no verdict",
        "fingerprint": fingerprint(root),
        "environment": environment(),
        **measured,
    }
    return json.dumps(receipt, indent=2, allow_nan=False) + "\n"


def regenerate(root: Path) -> int:
    text, measured = full_run(root)
    path = root / ARTIFACT
    same = path.is_file() and path.read_text() == text
    path.write_text(text)
    measured["run"]["artifact_bytes_equal_the_committed_file_before_the_run"] = "yes" if same else "no"
    receipt = root / RECEIPT
    receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt.write_text(render_receipt(root, measured))
    print(
        f"wrote {ARTIFACT} ({'unchanged' if same else 'CHANGED'}) and {RECEIPT}: "
        f"{measured['cost']['wall_seconds']} s of wall clock, {measured['cost']['processor_seconds']} s of processor"
    )
    return 0


def full_check(root: Path) -> int:
    text, measured = full_run(root)
    status = check(root)
    if (root / ARTIFACT).read_text() != text:
        print(f"{ARTIFACT} is not what a full run writes here; rerun `make deff-interval-calibration`")
        return 1
    print(
        f"{ARTIFACT} matches a full run ({measured['cost']['wall_seconds']} s of wall clock, "
        f"{measured['cost']['processor_seconds']} s of processor); nothing written"
    )
    return status


def replay_cells(root: Path, names: list[str]) -> int:
    cal = _generator()
    import deff_jackknife_coverage_posthoc as d182
    from cluster_posthoc import canonicalise

    payload = json.loads((root / ARTIFACT).read_text())
    committed = json.loads((root / "data" / "deff_jackknife_coverage_posthoc.json").read_text())["arms"]
    threshold, cells = d182.observed_cells()
    failed = 0
    for name in names:
        try:
            arm, task, level = name.split("/")
            want = payload["arms"][arm][task][level]
        except (ValueError, KeyError):
            known = ", ".join(k for k in artifact_parts(payload) if k.count("/") == 2)
            raise SystemExit(f"{name!r} is not a cell of {ARTIFACT}; the cells are {known}") from None
        wall, cpu = _clock()
        fresh = canonicalise(
            cal.build_cell(
                arm, task, level, *cells[(arm, task, level)], threshold, committed[arm][task][level],
                replicates=payload["replicates"], inner_resamples=payload["inner_resamples"],
                observed_resamples=payload["observed_resamples"], seed=payload["seed"],
            )
        )
        done_wall, done_cpu = _clock()
        same = fresh == want
        failed += not same
        print(
            f"{name}: {'equals the committed cell' if same else 'DIFFERS from the committed cell'} "
            f"({done_wall - wall:.1f} s of wall clock, {done_cpu - cpu:.1f} s of processor)"
        )
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="compare the receipt with the work tree; simulate nothing (the default)")
    mode.add_argument("--regenerate", action="store_true", help="make the full run, write the artifact and its receipt")
    mode.add_argument("--full-check", action="store_true", help="make the full run and compare; write nothing")
    mode.add_argument("--replay-cell", action="append", metavar="ARM/TASK/LEVEL", help="rebuild one cell and compare; may repeat")
    args = parser.parse_args(argv)
    if args.regenerate:
        return regenerate(_ROOT)
    if args.full_check:
        return full_check(_ROOT)
    if args.replay_cell:
        return replay_cells(_ROOT, args.replay_cell)
    return check(_ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
