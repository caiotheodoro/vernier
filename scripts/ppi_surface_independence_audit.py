"""Are the two simulated blocks of `data/ppi_coverage_surface_posthoc.json` the same on every
machine by construction, or only wherever they have been observed? (D162; not a gate)

D155 rebuilt the file's exact block from operations IEEE 754 fixes and said of the other two
blocks (`two_row_surface`, `rater_error`) that their machine independence was "observation and
not construction". This script takes that sentence apart into the stages a value passes through
on its way into those blocks and says, for each stage, which of the two it is and why:

1. `library_inputs`: the numbers that come out of a compiled numeric library and not out of
   `+ - * /` or `sqrt`: every Clopper-Pearson bound (`scipy.stats.beta.ppf`) and the normal
   critical value (`scipy.stats.norm.ppf`). Recorded bit for bit.
2. `draws`: the counts numpy's generator returns (`multinomial`, `binomial`). PCG64's stream is
   integer arithmetic; the samplers that turn it into counts call the C library's `log`, `exp`
   and `pow`.
3. `estimates`: the PPI++ estimate and standard error of every replicate, elementwise IEEE
   arithmetic on the draws. Recorded bit for bit. `targets`: the value each interval is asked
   to cover, IEEE arithmetic on stage 1's numbers, and the critical value. Recorded bit for bit.
4. `comparisons`: `|estimate - truth| <= critical * se`, counted. How near the nearest replicate
   is to the other side of its comparison is recorded: the size of error in stage 1 or 3 that
   it would take to move a count.
5. `rounding`: the file writes ten significant digits. How near the nearest written float is to
   a rounding boundary is recorded, in units of its last binary digit.

One child process computes all five. The parent runs children under conditions that change what
the machine offers the libraries (the BLAS kernel family, numpy's instruction-set dispatch, the
C library's choice of `exp`/`log`/`pow` variant, the thread count), optionally under an
instruction-set emulator that presents another CPU, and, separately, with the stage-1 numbers
moved by whole units in the last place, which is what a C library that rounds the last digit
differently would do. It compares every stage with the first condition's.

`static` in the report is what can be read without running anything: the libm symbols the
extension modules on the simulated path import, and whether this machine's libm dispatches
them on the CPU. That half is the answer to "by construction": it is not, and the report says
which calls are the reason.

Nothing reads the output for a verdict. `--out` writes the report (the committed one is
`docs/observations/ppi-surface/independence-audit.json`); `--observe` writes one machine's
stage record with no child processes beyond its own, for a CI runner to upload.
`tests/test_ppi_surface_independence.py` holds the committed report to itself and reruns a small
replicate count on whatever machine runs the tests.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib
import importlib.metadata
import json
import math
import os
import re
import shlex
import struct
import subprocess
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

DEFAULT_OUT = _ROOT / "docs" / "observations" / "ppi-surface" / "independence-audit.json"
ARTIFACT = "data/ppi_coverage_surface_posthoc.json"
SIMULATED_BLOCKS = ("two_row_surface", "rater_error")
SCHEMA = "vernier.ppi_surface_independence/1"
# the replicate counts the test reruns on every machine: small enough for a test, large enough
# that the samplers take every branch the full build takes (the unlabelled binomial's n is the
# same; only the number of draws changes)
SMALL_REPLICATES = (2_000, 2_000)

_NPY_OFF = "X86_V3 X86_V4 AVX512_ICL AVX512_SPR"
# glibc's tunable for masking CPU features from its own function dispatch (`ld.so --list-tunables`).
# Masked: the features its libm variants are selected on.
_GLIBC_NO_FMA = "glibc.cpu.hwcaps=-FMA,-FMA4,-AVX2,-AVX2_Usable,-FMA_Usable"

# name -> (what it varies, environment added, units in the last place added to stage 1:
# (to every Clopper-Pearson bound, to the normal critical value))
CONDITIONS: dict[str, tuple[str, dict[str, str], tuple[int, int]]] = {
    "as_is": ("none", {}, (0, 0)),
    "as_is_again": ("none", {}, (0, 0)),
    "threads_1": ("threads", {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}, (0, 0)),
    "openblas_nehalem": ("blas_kernel", {"OPENBLAS_CORETYPE": "Nehalem"}, (0, 0)),
    "numpy_dispatch_off": ("numpy_dispatch", {"NPY_DISABLE_CPU_FEATURES": _NPY_OFF}, (0, 0)),
    "glibc_no_fma": ("libm_variant", {"GLIBC_TUNABLES": _GLIBC_NO_FMA}, (0, 0)),
    "all_lowered": (
        "blas_kernel+numpy_dispatch+libm_variant+threads",
        {"OPENBLAS_CORETYPE": "Nehalem", "NPY_DISABLE_CPU_FEATURES": _NPY_OFF, "GLIBC_TUNABLES": _GLIBC_NO_FMA,
         "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"},
        (0, 0),
    ),
    "bounds_plus_1_ulp": ("stage_1_perturbed", {}, (1, 0)),
    "bounds_minus_1_ulp": ("stage_1_perturbed", {}, (-1, 0)),
    "bounds_plus_4_ulp": ("stage_1_perturbed", {}, (4, 0)),
    "bounds_minus_4_ulp": ("stage_1_perturbed", {}, (-4, 0)),
    "critical_value_plus_1_ulp": ("stage_1_perturbed", {}, (0, 1)),
    "critical_value_minus_1_ulp": ("stage_1_perturbed", {}, (0, -1)),
    "all_plus_1_ulp": ("stage_1_perturbed", {}, (1, 1)),
    "all_minus_1_ulp": ("stage_1_perturbed", {}, (-1, -1)),
}
MACHINE_CONDITIONS = tuple(n for n, c in CONDITIONS.items() if c[2] == (0, 0))
PERTURBED_CONDITIONS = tuple(n for n, c in CONDITIONS.items() if c[2] != (0, 0))
# The conditions that build the whole file when none are named. Every machine condition runs at
# the small replicate counts whatever is named here; at the full counts the one that lowers
# everything at once stands for the four that lower one thing each, and the widest perturbation
# of each sign stands for the narrower ones. `--conditions` takes any subset of `CONDITIONS`.
FULL_BY_DEFAULT = ("as_is", "all_lowered", "bounds_plus_4_ulp", "bounds_minus_4_ulp", "all_plus_1_ulp", "all_minus_1_ulp")

# ── what can be read without running anything ────────────────────────────────────────────────

# The functions a value passes through on its way into a simulated block: everything reachable
# from the two functions that build them. For each, every call it makes that is not in
# `STRUCTURAL`, with a class. The test recomputes the calls and the reachable set from the source
# and fails if they are not exactly these, so a new call cannot join the path unclassified.
#   path       another function in this table
#   ieee       one IEEE 754 operation per element, correctly rounded: the same bits everywhere
#   counted    a mean of booleans: a sum of zeros and ones, exact in any order, divided once
#   input      reads committed files into integers and strings
#   libm       a compiled library whose result passes through the C library's exp/log/pow
#              family, whose last digit the C library chooses (and may choose per CPU)
#   stream     numpy's bit generator: integer arithmetic, fixed for a numpy version
#   guard      a library value used only to decide whether to refuse to write; it reaches no
#              written number
#   reduction  a floating-point reduction whose order the library chooses
CLASSES = ("ieee", "counted", "input", "libm", "stream", "guard", "reduction")
# Calls that round nothing: containers, integers, comparisons, selection, copies, exceptions.
STRUCTURAL = frozenset({
    "float", "int", "bool", "len", "range", "enumerate", "zip", "list", "tuple", "sorted", "any", "all", "abs",
    "min", "max",  # selection: one of the values given
    "sum",  # on this path only ever of integers (`test_sum_on_the_path_is_of_integers`)
    "items", "values", "match.items", "need.values", "key.split", "rows.append", "rates.append",
    "flat_prev.append", "flat_marg.append", "ValueError", "SystemExit", "json.loads", "_WAVE4_PATH.read_text",
    "astype", "np.zeros", "np.where", "np.clip", "np.maximum", "np.abs", "np.errstate",
})
PATH_ROOTS = ("ppi_coverage_surface_posthoc.py:_two_row_surface", "ppi_coverage_surface_posthoc.py:_rater_error")
PATH_CALLS: dict[str, dict[str, str]] = {
    "ppi_coverage_surface_posthoc.py:_two_row_surface": {
        "population_two_rows": "path", "base.simulate_arm": "path", "base.coverage_at": "path",
        "_check_against_d133": "path", "_surface_summary": "path", "_matrix": "path", "_point": "path",
        "np.sqrt": "ieee",
    },
    "ppi_coverage_surface_posthoc.py:_rater_error": {
        "retest_anchor": "path", "base.population": "path", "base.simulate_arm": "path", "_rates_for": "path",
        "error_rates": "path", "_shifted_row": "path", "true_rate": "path", "base.coverage_at": "path",
        "gap_explained_by_differential_error": "path", "worst": "path", "np.sqrt": "ieee",
    },
    "ppi_coverage_surface_posthoc.py:population_two_rows": {"prof.population_at": "path"},
    "ppi_coverage_surface_posthoc.py:_surface_summary": {
        "_in_band": "path", "_point": "path", "at": "path", "mc_se": "path", "math.sqrt": "ieee",
    },
    # the diagonal against D133's committed path: a tolerance, and a refusal outside it
    "ppi_coverage_surface_posthoc.py:_check_against_d133": {"math.sqrt": "ieee", "math.hypot": "guard"},
    "ppi_coverage_surface_posthoc.py:_matrix": {},
    "ppi_coverage_surface_posthoc.py:_point": {},
    "ppi_coverage_surface_posthoc.py:_in_band": {},
    "ppi_coverage_surface_posthoc.py:retest_anchor": {
        "HumanLabelStore": "input", "store.read_pass": "input", "value": "input",
        "base._cp_upper": "path", "flip_rate_from_discordance": "path",
    },
    "ppi_coverage_surface_posthoc.py:_rates_for": {},
    "ppi_coverage_surface_posthoc.py:error_rates": {},
    "ppi_coverage_surface_posthoc.py:gap_explained_by_differential_error": {},
    # the median of an even number of values is two of them added and halved
    "ppi_coverage_surface_posthoc.py:_shifted_row": {"prof._coverage_row": "path", "np.median": "ieee"},
    "ppi_coverage_surface_posthoc.py:flip_rate_from_discordance": {"math.sqrt": "ieee"},
    "ppi_coverage_surface_posthoc.py:true_rate": {},
    "ppi_coverage_profile_posthoc.py:population_at": {"bound": "path"},  # a local name for one of the two bounds
    "ppi_coverage_profile_posthoc.py:_coverage_row": {"np.mean": "counted", "math.sqrt": "ieee"},
    "ppi_coverage_posthoc.py:population": {"_cp_upper": "path", "_cp_lower": "path"},
    "ppi_coverage_posthoc.py:_cp_upper": {"beta.ppf": "libm"},
    "ppi_coverage_posthoc.py:_cp_lower": {"beta.ppf": "libm"},
    "ppi_coverage_posthoc.py:simulate_arm": {
        "rng.multinomial": "libm", "rng.binomial": "libm", "rng.beta": "libm", "ppi_from_counts": "path",
    },
    "ppi_coverage_posthoc.py:ppi_from_counts": {"np.sqrt": "ieee"},
    "ppi_coverage_posthoc.py:coverage_at": {"np.mean": "counted"},
}
# what the path reads that is not a call inside one of its functions
PATH_CONSTANTS = {
    "ppi_coverage_posthoc.py:_Z": ("norm.ppf", "libm"),
    "ppi_coverage_surface_posthoc.py:build": ("np.random.default_rng", "stream"),
}
# `x ** 2` on the path is on arrays only, where numpy squares (one multiplication per element);
# on a Python float it would be the C library's `pow`. The functions that have one:
PATH_POWERS = (
    "ppi_coverage_posthoc.py:ppi_from_counts",
    "ppi_coverage_surface_posthoc.py:_two_row_surface",
    "ppi_coverage_surface_posthoc.py:_rater_error",
)
_ALIASES = {"base": "ppi_coverage_posthoc.py", "prof": "ppi_coverage_profile_posthoc.py"}


def _call_name(node: ast.Call) -> str:
    f = node.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        if isinstance(f.value, ast.Name):
            return f"{f.value.id}.{f.attr}"
        return f.attr  # a method on an expression, e.g. `(...).astype`
    return ast.dump(f)


def _top_level_functions(file: str) -> dict[str, ast.FunctionDef]:
    tree = ast.parse((_ROOT / "scripts" / file).read_text())
    return {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}


def _function(key: str) -> ast.FunctionDef:
    file, _, name = key.partition(":")
    found = _top_level_functions(file).get(name)
    if found is None:
        raise SystemExit(f"{key}: no such top-level function")
    return found


def path_calls_in_source(keys: Any = None) -> dict[str, list[str]]:
    """The calls each function of `PATH_CALLS` makes that are not in `STRUCTURAL`, read from the
    committed source (functions defined inside it included)."""
    return {
        key: sorted({_call_name(c) for c in ast.walk(_function(key)) if isinstance(c, ast.Call)} - STRUCTURAL)
        for key in (PATH_CALLS if keys is None else keys)
    }


def path_reachable_in_source() -> list[str]:
    """Every top-level function of the three scripts reachable from `PATH_ROOTS` by a call to a
    bare name in the same file or to `base.name` / `prof.name`."""
    seen: list[str] = []
    todo = list(PATH_ROOTS)
    while todo:
        key = todo.pop()
        if key in seen:
            continue
        seen.append(key)
        file = key.partition(":")[0]
        for call in ast.walk(_function(key)):
            if not isinstance(call, ast.Call):
                continue
            f = call.func
            target: str | None = None
            if isinstance(f, ast.Name) and f.id in _top_level_functions(file):
                target = f"{file}:{f.id}"
            elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in _ALIASES:
                target = f"{_ALIASES[f.value.id]}:{f.attr}"
            if target is not None:
                todo.append(target)
    return sorted(seen)


def path_powers_in_source() -> dict[str, list[str]]:
    """Every `**` in a function of the path: the function and the exponent as written."""
    out: dict[str, list[str]] = {}
    for key in PATH_CALLS:
        powers = sorted({ast.unparse(n.right) for n in ast.walk(_function(key)) if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Pow)})
        if powers:
            out[key] = powers
    return out


def _elf_imports(path: Path) -> dict[str, Any] | None:
    """Libraries an extension module needs and the libm-family symbols it leaves undefined."""
    family = {"exp", "log", "pow", "log1p", "expm1", "lgamma", "tgamma", "exp2", "log2", "log10", "cbrt", "sin", "cos",
              "tan", "acos", "asin", "atan", "atan2", "sinh", "cosh", "tanh", "erf", "erfc", "hypot", "fmod"}
    try:
        needed = subprocess.run(["readelf", "-d", str(path)], capture_output=True, text=True, check=True).stdout
        undefined = subprocess.run(["nm", "-D", "--undefined-only", str(path)], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    libs = sorted({line.split("[")[1].split("]")[0] for line in needed.splitlines() if "(NEEDED)" in line})
    symbols = sorted({s.split("@")[0] for line in undefined.splitlines() for s in line.split()[-1:]} & family)
    return {"needs": libs, "libm_family_symbols_imported": symbols}


def _libm_dispatch() -> dict[str, Any] | None:
    """Which of this machine's libm functions are resolved per CPU at load time (ELF IFUNC)."""
    import ctypes.util

    name = ctypes.util.find_library("m")
    if not name:
        return None
    candidates = [Path(d) / name for d in ("/lib/x86_64-linux-gnu", "/lib64", "/usr/lib64", "/usr/lib", "/lib")]
    path = next((p for p in candidates if p.exists()), None)
    if path is None:
        return None
    try:
        table = subprocess.run(["readelf", "-sW", str(path)], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    ifunc = sorted({line.split()[-1].split("@")[0] for line in table.splitlines() if " IFUNC " in line})
    double_precision = [s for s in ifunc if s.strip("_").removesuffix("_finite") in {"exp", "log", "pow", "sin", "cos", "tan", "atan", "atan2", "asin", "acos"}]
    return {
        "library": name,
        "n_cpu_dispatched_symbols": len(ifunc),
        "cpu_dispatched_double_precision_kernels": double_precision,
    }


def static_facts() -> dict[str, Any]:
    import numpy.random
    import scipy.special
    import scipy.stats

    modules: dict[str, Any] = {}
    for label, pkg, stem in (
        ("numpy.random._generator", Path(numpy.random.__file__).parent, "_generator"),
        ("scipy.special._ufuncs", Path(scipy.special.__file__).parent, "_ufuncs."),
        ("scipy.special._ufuncs_cxx", Path(scipy.special.__file__).parent, "_ufuncs_cxx"),
        ("scipy.special._special_ufuncs", Path(scipy.special.__file__).parent, "_special_ufuncs"),
    ):
        hits = sorted(pkg.glob(f"{stem}*.so")) if pkg.is_dir() else []
        modules[label] = _elf_imports(hits[0]) if hits else None
    in_source = path_calls_in_source()
    by_class: dict[str, list[str]] = {c: [] for c in CLASSES}
    for key, calls in PATH_CALLS.items():
        for call, cls in calls.items():
            if cls != "path":
                by_class[cls].append(f"{key}:{call}")
    for key, (call, cls) in PATH_CONSTANTS.items():
        by_class[cls].append(f"{key}={call}")
    return {
        "calls_on_the_simulated_path_by_class": {c: sorted(v) for c, v in by_class.items()},
        "classes": {
            "ieee": "one IEEE 754 operation per element, correctly rounded: the same bits on every conforming machine",
            "counted": "a mean of booleans: a sum of zeros and ones, exact in any order, divided once",
            "input": "reads committed files into integers and strings",
            "libm": "compiled code whose result passes through the C library's exp/log/pow family; the C library chooses the last digit",
            "stream": "numpy's bit generator: integer arithmetic, fixed for a numpy version",
            "guard": "a library value used only to decide whether to refuse to write; it reaches no written number",
            "reduction": "a floating-point reduction whose order the library chooses",
        },
        "functions_on_the_simulated_path": sorted(PATH_CALLS),
        "table_is_the_source": in_source == {k: sorted(v) for k, v in PATH_CALLS.items()} and path_reachable_in_source() == sorted(PATH_CALLS),
        "powers_on_the_path": path_powers_in_source(),
        "extension_modules": modules,
        "libm_on_this_machine": _libm_dispatch(),
        "by_construction": (
            not by_class["libm"] and not by_class["reduction"]
        ),
        "why_not": sorted(by_class["libm"] + by_class["reduction"]),
    }


# ── one process: the five stages ─────────────────────────────────────────────────────────────


def _hex(x: float) -> str:
    return struct.pack(">d", x).hex()


def _nudge(x: float, ulps: int) -> float:
    """`x` moved by `ulps` representable doubles. A probability that is exactly 0 or 1 stays: the
    library returns those from a branch (the quantile at 0 or at 1), not from arithmetic, and
    moving one would turn a cell that cannot occur into one that can."""
    if x in (0.0, 1.0):
        return x
    y = x
    for _ in range(abs(ulps)):
        y = math.nextafter(y, math.inf if ulps > 0 else -math.inf)
    return y if 0.0 < y < 1.0 or not 0.0 < x < 1.0 else x


def _rounding_margin(value: Any, sig: int, path: str = "$") -> tuple[float, str] | None:
    """Smallest distance, over the float leaves, from a value to the nearest point where its
    `sig`-digit rounding changes, in units of the value's last binary digit."""
    best: tuple[float, str] | None = None
    if isinstance(value, dict):
        items: Any = ((f"{path}.{k}", v) for k, v in value.items())
    elif isinstance(value, list):
        items = ((f"{path}[{i}]", v) for i, v in enumerate(value))
    elif isinstance(value, float) and value != 0.0 and math.isfinite(value):
        exact = Decimal(value)
        step = Decimal(10) ** (exact.copy_abs().adjusted() - sig + 1)
        offset = (exact / step) % 1  # position inside the rounding cell; the boundary is at one half
        distance = abs(offset - Decimal("0.5")) * step
        return float(distance / Decimal(math.ulp(value))), path
    else:
        return None
    for p, v in items:
        got = _rounding_margin(v, sig, p)
        if got is not None and (best is None or got[0] < best[0]):
            best = got
    return best


def _libm_probe() -> dict[str, Any]:
    """The C library's exp, log, pow, log1p and expm1 at fixed arguments, bit for bit. Two
    processes with different digests are using libm kernels that round differently."""
    n = 20_000
    xs = [((i * 2654435761) % 1_000_003 + 1) / 1_000_003 for i in range(n)]  # in (0, 1], fixed by integers
    out: dict[str, str] = {}
    functions: tuple[tuple[str, Callable[[float], float]], ...] = (
        ("exp", lambda x: math.exp(40.0 * x - 20.0)),
        ("log", lambda x: math.log(x)),
        ("pow", lambda x: math.pow(x, 0.5 + 30.0 * x)),
        ("log1p", lambda x: math.log1p(-0.999 * x)),
        ("expm1", lambda x: math.expm1(x - 0.5)),
    )
    for name, fn in functions:
        h = hashlib.sha256()
        for x in xs:
            h.update(struct.pack(">d", fn(x)))
        out[name] = h.hexdigest()
    return {"arguments_per_function": n, "sha256": out}


def child(surface_replicates: int | None, rater_replicates: int | None, bound_ulps: int, z_ulps: int) -> dict[str, Any]:
    import numpy as np

    import cluster_posthoc
    import ppi_coverage_posthoc as base
    import ppi_coverage_profile_posthoc as prof
    import ppi_coverage_surface_posthoc as surf

    blas: list[dict[str, Any]] = []
    try:
        info = importlib.import_module("threadpoolctl").threadpool_info()
        blas = [{k: i.get(k) for k in ("internal_api", "version", "architecture", "num_threads")} for i in info]
    except ImportError:
        pass

    bounds: dict[str, str] = {}
    exact_limits: list[str] = []  # bounds the library returned as exactly 0 or 1
    z_library = base._Z
    if z_ulps:
        base._Z = _nudge(base._Z, z_ulps)

    def wrap_bound(name: str) -> None:
        original = getattr(base, name)

        def bound(k: int, n: int, level: float = base.LEVEL) -> float:
            v = float(original(k, n, level))
            bounds[f"{name}({k},{n},{level!r})"] = _hex(v)  # the library's value, before any nudge
            degenerate = n == 0 or (name == "_cp_upper" and k >= n) or (name == "_cp_lower" and k <= 0)
            if not degenerate and v in (0.0, 1.0):
                exact_limits.append(f"{name}({k},{n},{level!r})")
            return v if degenerate or not bound_ulps else _nudge(v, bound_ulps)

        setattr(base, name, bound)

    wrap_bound("_cp_upper")
    wrap_bound("_cp_lower")

    draws, estimates = hashlib.sha256(), hashlib.sha256()
    per_call: list[str] = []
    n_draws = 0
    original_ppi = base.ppi_from_counts
    in_arm = False

    def ppi_from_counts(n00: Any, n01: Any, n10: Any, n11: Any, unl: Any, big_n: int) -> Any:
        nonlocal n_draws
        theta, se = original_ppi(n00, n01, n10, n11, unl, big_n)
        if in_arm:
            h = hashlib.sha256()
            for a in (n00, n01, n10, n11, unl):
                b = np.ascontiguousarray(a).astype("<i8").tobytes()
                draws.update(b)
                h.update(b)
                n_draws += len(a)
            per_call.append(h.hexdigest()[:16])
            for a in (theta, se):
                estimates.update(np.ascontiguousarray(a).astype("<f8").tobytes())
        return theta, se

    original_arm = base.simulate_arm

    def simulate_arm(*args: Any, **kwargs: Any) -> Any:
        nonlocal in_arm
        in_arm = True
        try:
            return original_arm(*args, **kwargs)
        finally:
            in_arm = False

    base.ppi_from_counts = ppi_from_counts  # type: ignore[assignment]
    base.simulate_arm = simulate_arm

    margin = {"n": 0, "n_at_equality": 0, "smallest_relative": math.inf, "n_within_1e-12": 0, "n_within_1e-9": 0}

    def note(err: Any, half: Any) -> None:
        a, b = np.abs(err), np.abs(half)
        scale = np.maximum(a, b)
        gap = np.abs(a - b)
        margin["n"] += int(a.size)
        margin["n_at_equality"] += int(np.count_nonzero(gap == 0.0))
        live = (scale > 0) & (gap > 0)
        if bool(live.any()):
            rel = gap[live] / scale[live]
            margin["smallest_relative"] = min(margin["smallest_relative"], float(rel.min()))
            margin["n_within_1e-12"] += int(np.count_nonzero(rel < 1e-12))
            margin["n_within_1e-9"] += int(np.count_nonzero(rel < 1e-9))

    original_at, original_row = base.coverage_at, prof._coverage_row
    targets = hashlib.sha256()  # every value an interval is asked to cover, and the critical value used
    n_targets = 0

    def target(truth: float, crit: float) -> None:
        nonlocal n_targets
        targets.update(struct.pack(">dd", float(truth), float(crit)))
        n_targets += 1

    def coverage_at(theta: Any, se: Any, truth: float, crit: float) -> float:
        target(truth, crit)
        note(theta - truth, crit * se)
        return float(original_at(theta, se, truth, crit))

    def coverage_row(theta: Any, se: Any, truth: float) -> Any:
        target(truth, base._Z)
        note(theta - truth, base._Z * se)
        return original_row(theta, se, truth)

    base.coverage_at = coverage_at
    prof._coverage_row = coverage_row

    kwargs: dict[str, int] = {}
    if surface_replicates is not None:
        kwargs["surface_replicates"] = surface_replicates
    if rater_replicates is not None:
        kwargs["rater_replicates"] = rater_replicates
    refused: str | None = None
    payload: dict[str, Any] | None = None
    try:
        payload = surf.build(**kwargs)
    except SystemExit as exc:  # the generator's own refusal: a result, not an error
        refused = str(exc)

    out: dict[str, Any] = {
        "blas_loaded": blas,
        "libm_probe": _libm_probe(),
        "replicates": {"two_row_surface": surface_replicates or surf.SURFACE_REPLICATES,
                       "rater_error": rater_replicates or surf.RATER_REPLICATES},
        "perturbation_ulps": {"clopper_pearson_bounds": bound_ulps, "normal_critical_value": z_ulps},
        "generator_refused": refused,
        "library_inputs": {
            "n_bounds": len(bounds),
            "n_bounds_exactly_0_or_1_from_the_library": len(set(exact_limits)),
            "sha256": hashlib.sha256(json.dumps({"z": _hex(z_library), "bounds": bounds}, sort_keys=True).encode()).hexdigest(),
            "normal_critical_value": _hex(z_library),
            "bounds": bounds,
        },
        "draws": {"n_simulate_arm_calls": len(per_call), "n_counts": n_draws, "sha256": draws.hexdigest(), "per_call": per_call},
        "estimates": {"sha256": estimates.hexdigest()},
        "targets": {"n": n_targets, "sha256": targets.hexdigest()},
        "comparisons": {**margin, "smallest_relative": margin["smallest_relative"] if math.isfinite(margin["smallest_relative"]) else None},
    }
    if payload is not None:
        canon = cluster_posthoc.canonicalise(payload)
        simulated = {k: canon[k] for k in SIMULATED_BLOCKS}
        rounding = _rounding_margin({k: payload[k] for k in SIMULATED_BLOCKS}, cluster_posthoc._SIG_DIGITS)
        out["blocks"] = {
            k: hashlib.sha256(json.dumps(canon[k], indent=2, allow_nan=False).encode()).hexdigest()
            for k in (*SIMULATED_BLOCKS, "exact_overdispersed", "summary")
        }
        out["simulated_blocks_sha256"] = hashlib.sha256(json.dumps(simulated, indent=2, allow_nan=False).encode()).hexdigest()
        out["artifact_sha256"] = hashlib.sha256(surf.render(payload).encode()).hexdigest()
        out["rounding"] = {
            "significant_digits": cluster_posthoc._SIG_DIGITS,
            "smallest_distance_to_a_rounding_boundary_in_ulps": rounding[0] if rounding else None,
            "at": rounding[1] if rounding else None,
        }
    return out


# ── the parent ───────────────────────────────────────────────────────────────────────────────


def environment() -> dict[str, Any]:
    import ppi_surface_kernel_experiment as ke

    return ke.environment()


def run_child(env_add: dict[str, str], replicates: tuple[int, int] | None, ulps: tuple[int, int],
              emulator: list[str] | None = None) -> dict[str, Any]:
    argv = [*(emulator or []), sys.executable, str(Path(__file__).resolve()), "--child",
            "--bound-ulps", str(ulps[0]), "--z-ulps", str(ulps[1])]
    if replicates is not None:
        argv += ["--replicates", str(replicates[0]), str(replicates[1])]
    proc = subprocess.run(argv, cwd=_ROOT, env={**os.environ, **env_add}, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return {"error": (proc.stderr or proc.stdout).strip().splitlines()[-3:], "exit_code": proc.returncode}
    result: dict[str, Any] = json.loads(proc.stdout)
    return result


def _ulps_apart(a: str, b: str) -> int:
    """Representable doubles between two same-signed values given as big-endian hex."""
    return abs(int(a, 16) - int(b, 16))


def compare(reference: dict[str, Any], other: dict[str, Any]) -> dict[str, Any]:
    """One condition against the first, stage by stage."""
    ra, rb = reference["library_inputs"], other["library_inputs"]
    keys = sorted(ra["bounds"].keys() & rb["bounds"].keys())
    moved = [k for k in keys if ra["bounds"][k] != rb["bounds"][k]]
    calls_a, calls_b = reference["draws"]["per_call"], other["draws"]["per_call"]
    changed = [i for i, (x, y) in enumerate(zip(calls_a, calls_b, strict=False)) if x != y]
    row: dict[str, Any] = {
        "libm_probe_functions_differing": sorted(
            f for f, d in reference["libm_probe"]["sha256"].items() if other["libm_probe"]["sha256"][f] != d
        ),
        "library_inputs_identical": ra["sha256"] == rb["sha256"],
        "library_inputs_bounds_differing": len(moved) + len(ra["bounds"].keys() ^ rb["bounds"].keys()),
        "library_inputs_largest_difference_in_ulps": max(
            [_ulps_apart(ra["bounds"][k], rb["bounds"][k]) for k in moved]
            + [_ulps_apart(ra["normal_critical_value"], rb["normal_critical_value"])]
        ),
        "draws_identical": reference["draws"]["sha256"] == other["draws"]["sha256"],
        "simulate_arm_calls_with_different_draws": len(changed) + abs(len(calls_a) - len(calls_b)),
        "first_call_with_different_draws": changed[0] if changed else None,
        "estimates_identical": reference["estimates"]["sha256"] == other["estimates"]["sha256"],
        "targets_identical": reference["targets"]["sha256"] == other["targets"]["sha256"],
    }
    if "blocks" in reference and "blocks" in other:
        row["blocks_differing"] = sorted(k for k, d in reference["blocks"].items() if other["blocks"][k] != d)
        row["simulated_blocks_identical"] = reference["simulated_blocks_sha256"] == other["simulated_blocks_sha256"]
        row["artifact_identical"] = reference["artifact_sha256"] == other["artifact_sha256"]
    return row


def library_inputs_apart(reference: dict[str, Any] | None, here: dict[str, Any]) -> dict[str, Any] | None:
    """How far this machine's library numbers are from a committed report's, in units of the last place."""
    if not reference or not reference.get("bounds"):
        return None
    ref, got = reference["bounds"], here["bounds"]
    shared = sorted(ref.keys() & got.keys())
    apart = {k: _ulps_apart(ref[k], got[k]) for k in shared if ref[k] != got[k]}
    z = _ulps_apart(reference["normal_critical_value"], here["normal_critical_value"])
    return {
        "bounds_compared": len(shared),
        "bounds_on_one_side_only": len(ref.keys() ^ got.keys()),
        "bounds_differing": len(apart),
        "largest_bound_difference_in_ulps": max(apart.values(), default=0),
        "normal_critical_value_difference_in_ulps": z,
        "differing": apart,
    }


def _slim(result: dict[str, Any]) -> dict[str, Any]:
    """A child's record without the per-bound and per-call lists (their digests stay)."""
    out: dict[str, Any] = json.loads(json.dumps(result))
    out["library_inputs"].pop("bounds")
    out["draws"].pop("per_call")
    return out


def script_digest(path: Path) -> str:
    """SHA-256 of a script's text with decision numbers (`D` and three digits) replaced by one
    token. A report carries the digest of the script that wrote it, and the test holds the two
    together: a report written by an earlier edit of the script fails. The numbers are left out
    because an integration renumbers entries, which changes no computation."""
    return hashlib.sha256(re.sub(r"\bD\d{3}\b", "D###", path.read_text()).encode()).hexdigest()


def _written_by() -> dict[str, str]:
    here = Path(__file__).resolve()
    return {"script": str(here.relative_to(_ROOT)), "sha256_with_decision_numbers_normalised": script_digest(here)}


def _committed_sha() -> str | None:
    path = _ROOT / ARTIFACT
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def run_set(names: list[str], replicates: tuple[int, int] | None, jobs: int) -> dict[str, Any]:
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        results = dict(zip(names, pool.map(lambda n: run_child(CONDITIONS[n][1], replicates, CONDITIONS[n][2]), names), strict=True))
    return results


def tabulate(names: list[str], results: dict[str, Any], labels: dict[str, tuple[str, dict[str, str]]] | None = None) -> dict[str, Any]:
    reference = results[names[0]]
    out: dict[str, Any] = {}
    for name in names:
        varies, env_add = (labels or {}).get(name) or CONDITIONS[name][:2]
        row: dict[str, Any] = {"varies": varies, "environment_added": env_add}
        r = results[name]
        if "error" in r or "error" in reference:
            out[name] = {**row, "error": r.get("error", "the reference condition failed")}
            continue
        out[name] = {**row, **_slim(r), "against_first_condition": compare(reference, r)}
    return out


def summarise(conditions: dict[str, Any], full: bool) -> dict[str, Any]:
    ok = {n: r for n, r in conditions.items() if "error" not in r}
    machine = {n: r for n, r in ok.items() if r["varies"] != "stage_1_perturbed"}
    perturbed = {n: r for n, r in ok.items() if r["varies"] == "stage_1_perturbed"}
    committed = _committed_sha()

    def distinct(rows: dict[str, Any], *key: str) -> int:
        values = set()
        for r in rows.values():
            v: Any = r
            for k in key:
                v = v.get(k) if isinstance(v, dict) else None
            values.add(v)
        return len(values)

    margins = [r["comparisons"]["smallest_relative"] for r in machine.values() if r["comparisons"]["smallest_relative"] is not None]
    roundings = [r["rounding"]["smallest_distance_to_a_rounding_boundary_in_ulps"] for r in machine.values() if "rounding" in r]
    return {
        "n_conditions": len(conditions),
        "n_conditions_failed": len(conditions) - len(ok),
        "machine_conditions": sorted(machine),
        "machine_conditions_in_which_libm_rounds_differently_from_the_first": sorted(
            n for n, r in machine.items() if r["against_first_condition"]["libm_probe_functions_differing"]
        ),
        "machine_library_inputs_distinct": distinct(machine, "library_inputs", "sha256"),
        "machine_draws_distinct": distinct(machine, "draws", "sha256"),
        "machine_estimates_distinct": distinct(machine, "estimates", "sha256"),
        "machine_targets_distinct": distinct(machine, "targets", "sha256"),
        "machine_simulated_blocks_distinct": distinct(machine, "simulated_blocks_sha256"),
        "machine_artifact_distinct": distinct(machine, "artifact_sha256"),
        "machine_artifact_equals_committed": (
            all(r.get("artifact_sha256") == committed for r in machine.values()) if full and committed else None
        ),
        "comparisons_per_build": max((r["comparisons"]["n"] for r in machine.values()), default=None),
        "comparisons_at_exact_equality": max((r["comparisons"]["n_at_equality"] for r in machine.values()), default=None),
        "smallest_relative_margin_of_a_comparison": min(margins) if margins else None,
        "smallest_distance_to_a_rounding_boundary_in_ulps": min(roundings) if roundings else None,
        "perturbed_conditions": sorted(perturbed),
        "perturbed_conditions_refused_by_the_generator": sorted(n for n, r in perturbed.items() if r["generator_refused"]),
        "perturbed_conditions_with_draws_changed": sorted(n for n, r in perturbed.items() if not r["against_first_condition"]["draws_identical"]),
        "perturbed_conditions_with_estimates_changed": sorted(n for n, r in perturbed.items() if not r["against_first_condition"]["estimates_identical"]),
        "perturbed_conditions_with_targets_changed": sorted(n for n, r in perturbed.items() if not r["against_first_condition"]["targets_identical"]),
        "perturbed_conditions_with_simulated_blocks_changed": sorted(
            n for n, r in perturbed.items() if r["against_first_condition"].get("simulated_blocks_identical") is False
        ),
        "perturbed_conditions_with_artifact_changed": sorted(
            n for n, r in perturbed.items() if r["against_first_condition"].get("artifact_identical") is False
        ),
    }


def _emulated(emulators: list[tuple[str, list[str]]], replicates: tuple[int, int] | None,
              results: dict[str, Any], labels: dict[str, tuple[str, dict[str, str]]], names: list[str]) -> None:
    for label, argv in emulators:
        results[label] = run_child({}, replicates, (0, 0), argv)
        # the emulator's own arguments, without the path it was installed at
        labels[label] = ("emulated_cpu", {"emulator": " ".join([Path(argv[0]).name, *argv[1:]])})
        names.append(label)


def audit(names: list[str], jobs: int, emulators: list[tuple[str, list[str]]], small_too: bool,
          emulate_full: bool = False, emulator_versions: dict[str, str] | None = None) -> dict[str, Any]:
    """Emulated CPUs run the small replicate counts unless `emulate_full`: an emulator is one to
    two orders of magnitude slower, and the samplers take the same branches at either count."""
    results = run_set(names, None, jobs)
    labels: dict[str, tuple[str, dict[str, str]]] = {}
    all_names = list(names)
    if emulate_full:
        _emulated(emulators, None, results, labels, all_names)
    conditions = tabulate(all_names, results, labels)
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "what": (
            "The two simulated blocks of data/ppi_coverage_surface_posthoc.json, stage by stage, in fresh processes "
            "on one machine: the library's numbers (Clopper-Pearson bounds, the normal critical value), the generator's "
            "draws, the estimates, the comparisons that are counted and the rounding the file gets. Machine conditions "
            "change what the CPU offers the libraries; perturbed conditions move the library's numbers by whole units "
            "in the last place. scripts/ppi_surface_independence_audit.py, D162. Not a gate."
        ),
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "written_by": _written_by(),
        "environment": environment(),
        "static": static_facts(),
        "emulators": emulator_versions or {},
        "committed_artifact_sha256": _committed_sha(),
        # the library's numbers on this machine, bit for bit (big-endian hex of the double): what
        # another machine's are compared with, in units of the last place
        "reference_library_inputs": {
            "normal_critical_value": results[names[0]].get("library_inputs", {}).get("normal_critical_value"),
            "bounds": results[names[0]].get("library_inputs", {}).get("bounds"),
        },
        "conditions_requested": all_names,
        "summary": summarise(conditions, full=True),
        "conditions": conditions,
    }
    if small_too:
        small_names = list(MACHINE_CONDITIONS)
        small_results = run_set(small_names, SMALL_REPLICATES, jobs)
        small_labels: dict[str, tuple[str, dict[str, str]]] = {}
        _emulated(emulators, SMALL_REPLICATES, small_results, small_labels, small_names)
        small = tabulate(small_names, small_results, small_labels)
        report["small_replicates"] = {
            "what": (
                "the machine conditions again at the replicate counts tests/test_ppi_surface_independence.py reruns on "
                "every machine, and the same build on each CPU an instruction-set emulator presented; the digests of "
                "the first condition are what a test run elsewhere is compared with"
            ),
            "replicates": {"two_row_surface": SMALL_REPLICATES[0], "rater_error": SMALL_REPLICATES[1]},
            "summary": summarise(small, full=False),
            "conditions": small,
        }
    return report


def observe(replicates: tuple[int, int] | None) -> dict[str, Any]:
    """One machine's stage record, as it is: one child, no conditions. For a CI runner to upload."""
    result = run_child({}, replicates, (0, 0))
    committed = None
    report: dict[str, Any] = {}
    if DEFAULT_OUT.exists():
        report = json.loads(DEFAULT_OUT.read_text())
        block = report if replicates is None else report.get("small_replicates", {})
        committed = block.get("conditions", {}).get("as_is")
    out: dict[str, Any] = {
        "schema": SCHEMA + "/observation",
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "written_by": _written_by(),
        "committed_report_written_by": report.get("written_by"),
        "environment": environment(),
        "static": static_facts(),
        "replicates": "as committed" if replicates is None else {"two_row_surface": replicates[0], "rater_error": replicates[1]},
        "committed_artifact_sha256": _committed_sha(),
    }
    if "error" in result:
        return {**out, "error": result["error"]}
    out["here"] = _slim(result)
    out["library_inputs_against_the_committed_report"] = library_inputs_apart(report.get("reference_library_inputs"), result["library_inputs"])
    if committed is not None:
        # the committed report keeps digests, not the lists: compare what both sides have
        stages = {
            "libm_probe": ("libm_probe", "sha256"), "library_inputs": ("library_inputs", "sha256"),
            "draws": ("draws", "sha256"), "estimates": ("estimates", "sha256"), "targets": ("targets", "sha256"),
            "simulated_blocks": ("simulated_blocks_sha256",), "artifact": ("artifact_sha256",),
        }

        def get(d: Any, key: tuple[str, ...]) -> Any:
            for k in key:
                d = d.get(k) if isinstance(d, dict) else None
            return d

        out["against_the_committed_report"] = {
            f"{stage}_identical": get(result, key) == get(committed, key) for stage, key in stages.items()
        }
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--child", action="store_true", help="internal: compute one condition and print it")
    parser.add_argument("--bound-ulps", type=int, default=0)
    parser.add_argument("--z-ulps", type=int, default=0)
    parser.add_argument("--replicates", type=int, nargs=2, metavar=("SURFACE", "RATER"), default=None)
    parser.add_argument("--conditions", nargs="*", help="a subset, by name; the first is the reference")
    parser.add_argument("--jobs", type=int, default=2, help="conditions run at once")
    parser.add_argument("--emulator", action="append", default=[], metavar="LABEL=COMMAND",
                        help="also run the unperturbed build under COMMAND (an instruction-set emulator and its arguments)")
    parser.add_argument("--emulate-full", action="store_true", help="emulated CPUs also build the whole file (hours)")
    parser.add_argument("--emulator-version", action="append", default=[], metavar="NAME=VERSION", help="recorded as given")
    parser.add_argument("--no-small", action="store_true", help="skip the small-replicate reference block")
    parser.add_argument("--observe", type=Path, default=None, help="write this machine's stage record here and exit 0")
    parser.add_argument("--observe-small", action="store_true", help="with --observe: the small replicate counts")
    parser.add_argument("--static", action="store_true", help="print the static half and exit")
    parser.add_argument("--out", type=Path, default=None, help=f"write the report here (the committed one is {DEFAULT_OUT.relative_to(_ROOT)})")
    args = parser.parse_args(argv)
    if args.child:
        reps = tuple(args.replicates) if args.replicates else (None, None)
        print(json.dumps(child(reps[0], reps[1], args.bound_ulps, args.z_ulps)))
        return 0
    if args.static:
        print(json.dumps(static_facts(), indent=1))
        return 0
    if args.observe:
        try:
            record = observe(SMALL_REPLICATES if args.observe_small else None)
        except (Exception, SystemExit) as exc:  # a record of what happened, whatever it was
            record = {"schema": SCHEMA + "/observation", "error": [f"{type(exc).__name__}: {exc}"]}
        args.observe.parent.mkdir(parents=True, exist_ok=True)
        args.observe.write_text(json.dumps(record, indent=1) + "\n")
        print(json.dumps(record.get("against_the_committed_report", record.get("error")), indent=1))
        return 0  # an observation, never a verdict
    names = args.conditions or list(FULL_BY_DEFAULT)
    unknown = [n for n in names if n not in CONDITIONS]
    if unknown:
        parser.error(f"unknown: {unknown}; available: {list(CONDITIONS)}")
    emulators = []
    for spec in args.emulator:
        label, _, command = spec.partition("=")
        emulators.append((label, shlex.split(command)))
    report = audit(names, args.jobs, emulators, small_too=not args.no_small, emulate_full=args.emulate_full,
                   emulator_versions=dict(spec.split("=", 1) for spec in args.emulator_version))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report["summary"], indent=1))
    return 1 if report["summary"]["n_conditions_failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
