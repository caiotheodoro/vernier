"""Can the difference D150 lost be produced again? D143's exact block under each kernel family
this machine's CPU runs, and on the CPUs a GitHub runner may have if an instruction-set emulator
presents one. (D165; not a gate)

What is known of the run D150 describes is one line of its log, committed under
`docs/observations/ci-logs/46609274616/`: of 14729 values, 14 floats differed from the file
D143 committed, the largest by 2.600e-01, and nothing else. The regenerated file was never
uploaded. D155 found a mechanism on one machine (a tail probability equal on paper at a rate
and at one minus it, computed with a BLAS product, the first strict maximum kept) and said it
was not shown to be the same event, because that machine's CPU cannot run the kernels a runner
with wider vectors selects.

An emulator can present such a CPU. This script computes D143's block, with D143's code as
`scripts/ppi_surface_kernel_experiment.py` keeps it, in fresh processes: as the machine is,
under each OpenBLAS kernel family the machine can run, and under each emulator command given
with `--emulator LABEL=COMMAND` (optionally with a kernel family forced inside the emulator,
`--emulated-kernel`). Each result is compared, leaf by leaf after the file's rounding, with
the block of the file D143 committed, and the count of differing floats and the largest
difference are set beside the two figures of the log line.

What a match shows and does not. The log line is two numbers and three zeros. A condition
whose difference has the same count and the same largest difference, in the key D155 named
and no other, is a condition that produces what the log describes; it is not the run's bytes,
and other sets of 14 rates with a largest difference of 0.26 would fit the line as well. The
report therefore keeps every differing value of every condition, so a reader can see how many
distinct sets were produced and which conditions share one.

Nothing reads the output for a verdict. The emulator is not part of the repository and is not
installed by any target. The committed report (`docs/observations/ppi-surface/
drift-reconstruction.json`) has this machine's CPU only: no emulator was run for it, and
`summary.conditions_on_an_emulated_cpu` says so. The emulator route (`--emulator`) is exercised
by the test with a command that changes nothing, which shows the plumbing and no CPU.
`tests/test_ppi_surface_independence.py` holds the report to itself and to the log line.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

import ppi_surface_independence_audit as ia  # noqa: E402
import ppi_surface_kernel_experiment as ke  # noqa: E402

DEFAULT_OUT = _ROOT / "docs" / "observations" / "ppi-surface" / "drift-reconstruction.json"
SCHEMA = "vernier.ppi_surface_drift_reconstruction/1"
LOG_RUN = "46609274616"
LOG_PATH = _ROOT / "docs" / "observations" / "ci-logs" / LOG_RUN / "validate-check-deterministic.log"
_DRIFT_SIZE = re.compile(
    r"DRIFT-SIZE data/ppi_coverage_surface_posthoc\.json: of (\d+) values on both sides, (\d+) float\(s\) differ "
    r"\(largest difference ([0-9.e+-]+)\), (\d+) non-float value\(s\) differ, (\d+) path\(s\) are on one side only"
)


def logged_difference(text: str | None = None) -> dict[str, Any]:
    """The gate's one line on the size of the difference, parsed from the committed log excerpt."""
    text = LOG_PATH.read_text() if text is None else text
    hits = _DRIFT_SIZE.findall(text)
    if len(hits) != 1:
        raise SystemExit(f"{LOG_PATH.relative_to(_ROOT)}: {len(hits)} DRIFT-SIZE lines for the surface file, expected one")
    values, floats, largest, non_floats, one_sided = hits[0]
    return {
        "source": str(LOG_PATH.relative_to(_ROOT)),
        "values_compared": int(values),
        "floats_differing": int(floats),
        "largest_float_difference_as_printed": largest,
        "non_float_values_differing": int(non_floats),
        "paths_on_one_side_only": int(one_sided),
    }


def fits_the_log(diff: dict[str, Any], logged: dict[str, Any]) -> bool:
    """The condition's difference from D143's file has the log line's count and, printed as the
    gate prints it, the log line's largest difference; no non-float differs, no path is one-sided."""
    if diff["largest_float_difference"] is None:
        return False
    return bool(
        diff["floats_differing"] == logged["floats_differing"]
        and f"{diff['largest_float_difference']:.3e}" == logged["largest_float_difference_as_printed"]
        and diff["values_differing"] == diff["floats_differing"]
        and diff["paths_on_one_side_only"] == 0
    )


def child() -> dict[str, Any]:
    import importlib

    import numpy as np  # noqa: F401  (imported so threadpoolctl sees its BLAS)

    from cluster_posthoc import canonicalise

    blas: list[dict[str, Any]] = []
    try:
        info = importlib.import_module("threadpoolctl").threadpool_info()
        blas = [{k: i.get(k) for k in ("internal_api", "version", "architecture", "num_threads")} for i in info]
    except ImportError:
        pass
    features: list[str] = []
    try:
        table = importlib.import_module("numpy._core._multiarray_umath").__cpu_features__
        features = sorted(k for k, v in table.items() if v and k.startswith(("AVX512", "AVX2", "FMA3")))
    except (ImportError, AttributeError):
        pass
    block, margins = ke._d143_block()
    return {"blas_loaded": blas, "numpy_cpu_features_seen": features, "block": canonicalise(block), "margins": canonicalise(margins)}


def run(env_add: dict[str, str], emulator: list[str] | None) -> dict[str, Any]:
    argv = [*(emulator or []), sys.executable, str(Path(__file__).resolve()), "--child"]
    proc = subprocess.run(argv, cwd=_ROOT, env={**os.environ, **env_add}, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return {"error": (proc.stderr or proc.stdout).strip().splitlines()[-3:], "exit_code": proc.returncode}
    result: dict[str, Any] = json.loads(proc.stdout)
    return result


def _command_for_the_record(argv: list[str]) -> str:
    """The emulator's name and arguments, without the directory it was unpacked in."""
    return " ".join([Path(argv[0]).name, *argv[1:]])


def plan(emulators: list[tuple[str, list[str]]], emulated_kernels: list[str], threads: list[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name, (varies, env) in ke.conditions().items():
        if varies in ("none", "blas_kernel") and name != "as_is_again":
            rows.append({"name": name, "cpu": "this machine's", "environment_added": env, "emulator": None})
    for label, argv in emulators:
        for kernel in [None, *emulated_kernels]:
            for n in threads or [None]:  # type: ignore[list-item]
                added: dict[str, str] = {}
                name = label
                if kernel:
                    added["OPENBLAS_CORETYPE"] = kernel
                    name += f"_openblas_{kernel.lower()}"
                if n:
                    added.update({"OPENBLAS_NUM_THREADS": n, "OMP_NUM_THREADS": n})
                    name += f"_threads_{n}"
                rows.append({"name": name, "cpu": f"emulated: {_command_for_the_record(argv)}", "environment_added": added, "emulator": argv})
    return rows


def reconstruct(rows: list[dict[str, Any]], emulator_versions: dict[str, str]) -> dict[str, Any]:
    committed = ke.d143_committed_block()
    if committed is None:
        raise SystemExit(f"this clone does not hold {ke.D143_COMMIT}, the commit whose file the log line is a difference from")
    reference = ke._d143_rows(committed)
    logged = logged_difference()
    n_rate_keys = sum(1 for k in ke._leaves(reference) if k.endswith(".common_rate_attaining_it"))
    conditions: dict[str, Any] = {}
    for row in rows:
        result = run(row["environment_added"], row["emulator"])
        entry: dict[str, Any] = {"cpu": row["cpu"], "environment_added": row["environment_added"]}
        if "error" in result:
            conditions[row["name"]] = {**entry, **result}
            continue
        diff = ke.difference(reference, result["block"])
        moved = {d["path"]: [d["reference"], d["here"]] for d in diff.pop("differing")}
        conditions[row["name"]] = {
            **entry,
            "blas_loaded": result["blas_loaded"],
            "numpy_cpu_features_seen": result["numpy_cpu_features_seen"],
            "margins": result["margins"],
            "difference_from_the_file_d143_committed": diff,
            "fits_the_log_line": fits_the_log(diff, logged),
            "differing_values": moved,
            "differing_set_sha256": ke._digest(moved),
        }
    ok = {n: c for n, c in conditions.items() if "error" not in c}
    fitting = sorted(n for n, c in ok.items() if c["fits_the_log_line"])
    kernels: dict[str, list[str]] = {}
    for n, c in ok.items():
        for lib in c["blas_loaded"]:
            kernels.setdefault(str(lib.get("architecture")), [])
            if n not in kernels[str(lib.get("architecture"))]:
                kernels[str(lib.get("architecture"))].append(n)
    sets: dict[str, list[str]] = {}
    for n, c in ok.items():
        sets.setdefault(c["differing_set_sha256"], []).append(n)
    return {
        "schema": SCHEMA,
        "what": (
            "D143's exact block, with D143's code, in fresh processes: on this machine's CPU under each OpenBLAS "
            "kernel family it runs, and on any CPU an instruction-set emulator was asked to present (none if "
            "summary.conditions_on_an_emulated_cpu is empty). Each is compared with the block "
            "of the file D143 committed, and the size of the difference with the one line the refusing GitHub run "
            "logged. scripts/ppi_surface_drift_reconstruction.py, D165. Not a gate. A condition that fits the line "
            "produces what the line describes; the run's own values were never kept and are not these."
        ),
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "written_by": {
            "script": str(Path(__file__).resolve().relative_to(_ROOT)),
            "sha256_with_decision_numbers_normalised": ia.script_digest(Path(__file__).resolve()),
        },
        "environment": ke.environment(),
        "emulators": emulator_versions,
        "d143_commit": ke.D143_COMMIT,
        "logged": logged,
        "rate_keys_in_the_block": n_rate_keys,
        "summary": {
            "n_conditions": len(conditions),
            "n_conditions_failed": len(conditions) - len(ok),
            "conditions_on_an_emulated_cpu": sorted(r["name"] for r in rows if r["emulator"]),
            "conditions_by_kernel_family_loaded": {k: sorted(v) for k, v in sorted(kernels.items())},
            "conditions_reproducing_d143s_file": sorted(n for n, c in ok.items() if c["difference_from_the_file_d143_committed"]["values_differing"] == 0),
            "conditions_fitting_the_log_line": fitting,
            "n_distinct_differing_sets_among_those": len({ok[n]["differing_set_sha256"] for n in fitting}),
            "conditions_differing_without_fitting": sorted(
                n for n, c in ok.items() if c["difference_from_the_file_d143_committed"]["values_differing"] and not c["fits_the_log_line"]
            ),
            "keys_differing": sorted({k for c in ok.values() for k in c["difference_from_the_file_d143_committed"]["keys_differing"]}),
            "every_difference_is_a_rate_and_its_mirror": all(
                c["difference_from_the_file_d143_committed"]["every_differing_pair_is_a_rate_and_its_mirror"] is not False for c in ok.values()
            ),
            "conditions_by_differing_set": {k: sorted(v) for k, v in sorted(sets.items())},
        },
        "conditions": conditions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--child", action="store_true", help="internal: compute D143's block and print it")
    parser.add_argument("--emulator", action="append", default=[], metavar="LABEL=COMMAND",
                        help="run under COMMAND (an instruction-set emulator and its arguments, ending where python begins)")
    parser.add_argument("--emulated-kernel", action="append", default=[], metavar="FAMILY",
                        help="inside each emulator, also force this OpenBLAS kernel family")
    parser.add_argument("--emulated-threads", action="append", default=[], metavar="N",
                        help="inside each emulator, run at this thread count (repeatable; default: as the machine is)")
    parser.add_argument("--emulator-version", action="append", default=[], metavar="NAME=VERSION",
                        help="recorded in the report as given")
    parser.add_argument("--out", type=Path, default=None, help=f"write the report here (the committed one is {DEFAULT_OUT.relative_to(_ROOT)})")
    args = parser.parse_args(argv)
    if args.child:
        print(json.dumps(child()))
        return 0
    emulators = []
    for spec in args.emulator:
        label, _, command = spec.partition("=")
        emulators.append((label, shlex.split(command)))
    versions = dict(spec.split("=", 1) for spec in args.emulator_version)
    report = reconstruct(plan(emulators, args.emulated_kernel, args.emulated_threads), versions)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({"logged": report["logged"], "summary": report["summary"]}, indent=1))
    return 1 if report["summary"]["n_conditions_failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
