"""D151: `data/ppi_coverage_surface_posthoc.json` does not depend on the machine that writes it.

D150 withdrew D143's file after one GitHub runner regenerated it differently. Three kinds of
check here: the arithmetic of the exact block against `scipy` (same numbers, different route);
the tie rule and its refusal band; and the block recomputed in fresh processes under every BLAS
kernel family, numpy dispatch and thread setting this CPU offers, each compared with the
committed file. The last runs on whatever machine runs the tests, so a CI runner with kernels
the committing machine lacks is one more machine the file has been held to.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scipy.stats import betabinom, binom, hypergeom

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import ppi_coverage_surface_posthoc as surf  # noqa: E402
import ppi_surface_kernel_experiment as exp  # noqa: E402

_ARTIFACT = _ROOT / "data" / "ppi_coverage_surface_posthoc.json"
_REPORT = _ROOT / "docs" / "observations" / "ppi-surface" / "kernel-experiment.json"


@pytest.fixture(scope="module")
def artifact() -> dict[str, Any]:
    out: dict[str, Any] = json.loads(_ARTIFACT.read_text())
    return out


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    out: dict[str, Any] = json.loads(_REPORT.read_text())
    return out


# ── the arithmetic: same numbers as scipy, by a route with no library rounding of its own ────


def test_count_pmf_is_scipys_binomial_and_beta_binomial() -> None:
    for n in (30, 60, 63):
        x = np.arange(n + 1)
        for rate in (0.01, 0.37, 0.5, 0.63, 0.99):
            np.testing.assert_allclose(surf.count_pmf(n, rate, 1.0), binom.pmf(x, n, rate), rtol=1e-10, atol=1e-300)
            for deff in (1.1, 2.0, 4.5):
                k = 1.0 / ((deff - 1.0) / (n - 1)) - 1.0
                ref = betabinom.pmf(x, n, rate * k, (1 - rate) * k)
                np.testing.assert_allclose(surf.count_pmf(n, rate, deff), ref, rtol=1e-9, atol=1e-300)


def test_hypergeom_pmf_is_scipys() -> None:
    for n1, n2 in ((9, 6), (63, 30), (63, 60)):
        for s in range(n1 + n2 + 1):
            lo, pmf = surf.hypergeom_pmf(n1, n2, s)
            x1 = np.arange(lo, lo + len(pmf))
            np.testing.assert_allclose(pmf, hypergeom.pmf(x1, n1 + n2, s, n1), rtol=1e-9, atol=1e-300)


def test_tail_probability_is_the_bilinear_form() -> None:
    table = surf.fisher_table(20, 12)
    extreme = table <= 0.05
    for rate, d1, d2 in ((0.2, 1.0, 1.0), (0.5, 1.3, 2.0), (0.8, 1.0, 3.0)):
        ref = float(surf.count_pmf(20, rate, d1) @ extreme @ surf.count_pmf(12, rate, d2))
        assert surf.tail_probability(extreme, 20, 12, d1, d2, rate) == pytest.approx(ref, rel=1e-12)


def test_the_exact_block_uses_no_blas_and_no_transcendental() -> None:
    """The code between the D151 comment and the build section (comments and docstrings aside)
    calls nothing whose rounding or order of operations a library chooses."""
    source = (_ROOT / "scripts" / "ppi_coverage_surface_posthoc.py").read_text()
    block = source[source.index("# How this block is computed (D151)"):source.index("# ── build ─")]
    tree = ast.parse(block)
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.MatMult)]
    called = {ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    numeric = {c for c in called if c.startswith(("np.", "math.", "scipy.", "base.")) or "." in c and c.split(".")[-1] in ("sum", "dot", "mean", "prod")}
    assert numeric <= {
        "math.fsum",  # correctly rounded
        "np.cumsum",  # one term at a time, in order
        "np.array", "np.ones", "np.where", "np.nonzero", "np.zeros",  # no arithmetic
        "base.holm",  # sorts, multiplies by an integer, takes running maxima
    }, numeric
    assert "scipy" not in {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    imports = {n.module for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ImportFrom)}
    assert not any(m and m.startswith("scipy") for m in imports)


# ── the tie rule ─────────────────────────────────────────────────────────────────────────────


def test_a_rate_and_its_mirror_tie_and_the_smallest_is_reported() -> None:
    table = surf.fisher_table(20, 12)
    observed = float(table[17, 5])
    for d1, d2 in ((1.0, 1.0), (1.4, 1.4), (1.0, 2.5)):
        best, at, tied = surf.overdispersed_p(table, observed, 20, 12, d1, d2)
        assert at == min(tied)
        assert sorted(round(1.0 - r, 2) for r in tied) == sorted(tied)  # the tie set is its own mirror image
        for rate in tied:
            assert surf.tail_probability(table / observed - 1.0 <= surf.TIE_REL, 20, 12, d1, d2, rate) == pytest.approx(best, rel=1e-9)


def test_the_choice_does_not_move_with_the_last_digits(monkeypatch: pytest.MonkeyPatch) -> None:
    """Perturb every tail probability by a relative amount far above any library's rounding and
    far below the refusal band: the rate reported and the tie set stay where they were."""
    table = surf.fisher_table(20, 12)
    observed = float(table[17, 5])
    clean = surf.overdispersed_p(table, observed, 20, 12, 1.4, 1.4)
    real = surf.tail_probability
    for seed in range(5):
        rng = np.random.default_rng(seed)
        monkeypatch.setattr(surf, "tail_probability", lambda *a, _rng=rng: real(*a) * (1.0 + _rng.uniform(-1e-13, 1e-13)))
        noisy = surf.overdispersed_p(table, observed, 20, 12, 1.4, 1.4)
        assert noisy[1:] == clean[1:]
        assert noisy[0] == pytest.approx(clean[0], rel=1e-12)


def test_a_gap_that_is_neither_a_tie_nor_clear_of_one_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    table = surf.fisher_table(20, 12)
    observed = float(table[17, 5])
    real = surf.tail_probability
    # push one of the two tied rates down by 1e-8: inside the band
    _, at, tied = surf.overdispersed_p(table, observed, 20, 12, 1.4, 1.4)
    assert len(tied) == 2
    monkeypatch.setattr(surf, "tail_probability", lambda *a: real(*a) * (1.0 - 1e-8 if a[-1] == at else 1.0))
    with pytest.raises(SystemExit, match="refusing to choose"):
        surf.overdispersed_p(table, observed, 20, 12, 1.4, 1.4)
    surf._refuse_if_ambiguous(np.array([0.0, 1e-13, -3.0, 5e-6, 0.4]), "clear")
    for gap in (2e-11, 1e-8, 9e-7):
        with pytest.raises(SystemExit):
            surf._refuse_if_ambiguous(np.array([0.0, gap]), "ambiguous")
    assert surf.TIE_CLEAR_BELOW < surf.TIE_REL < surf.TIE_CLEAR_ABOVE


def test_every_tie_set_in_the_artifact_is_mirror_symmetric_and_led_by_its_smallest_rate(artifact: dict[str, Any]) -> None:
    n = 0
    for variant in artifact["exact_overdispersed"]["variants"].values():
        for row in variant["by_design_effect"]:
            for test in row["tests"].values():
                tied = test["common_rates_attaining_it"]
                assert test["common_rate_attaining_it"] == min(tied)
                assert test["common_rate_attaining_it"] <= 0.5
                assert sorted(round(1.0 - r, 2) for r in tied) == tied
                n += 1
    assert n == 2 * len(surf.DEFF_GRID) * 4


# ── the committed experiment ─────────────────────────────────────────────────────────────────


def test_committed_experiment_shows_d143s_rule_moving_and_d151s_not(report: dict[str, Any]) -> None:
    summary = report["summary"]
    assert summary["n_conditions_failed"] == 0
    assert summary["n_conditions"] >= 6
    # D143's rule: more than one output on one machine, and only in the rate it reports
    assert summary["d143_rule_distinct_outputs"] > 1
    assert summary["d143_rule_keys_differing"] == ["common_rate_attaining_it"]
    assert summary["d143_rule_every_difference_is_a_rate_and_its_mirror"] is True
    assert {report["conditions"][n]["varies"] for n in summary["d143_rule_conditions_differing_from_first"]} <= {
        "blas_kernel", "blas_kernel+numpy_dispatch+threads"
    }
    # D151's rule: one output, the committed one, whole file included
    assert summary["d151_rule_distinct_outputs"] == 1
    assert report["full_artifact_built_per_condition"] is True
    assert summary["full_artifact_distinct_outputs"] == 1
    for name, row in report["conditions"].items():
        assert row["d151_rule"]["equals_committed_artifact_block"] is True, name
        assert row["full_artifact_equals_committed"] is True, name
        assert row["d143_rule"]["margins"]["largest_gap_to_the_mirror_rate"] < surf.TIE_CLEAR_BELOW, name
        assert row["d143_rule"]["margins"]["smallest_gap_to_any_other_rate"] > surf.TIE_CLEAR_ABOVE, name


def test_committed_experiment_first_condition_reproduces_the_file_d143_committed(report: dict[str, Any]) -> None:
    """The reference condition, on the machine that wrote D143's file, gives D143's rows back:
    the experiment is running D143's rule and not something like it."""
    diff = report["conditions"][report["conditions_requested"][0]]["d143_rule"]["difference_from_the_file_d143_committed"]
    assert diff["values_differing"] == 0 and diff["paths_on_one_side_only"] == 0


# ── this machine, now ────────────────────────────────────────────────────────────────────────

_CHILD = """
import json, sys
sys.path.insert(0, "scripts"); sys.path.insert(0, "src")
import ppi_coverage_surface_posthoc as surf
from cluster_posthoc import canonicalise
block = surf._exact_overdispersed(json.loads(surf._D119_PATH.read_text()), json.loads(surf._D133_PATH.read_text()))
print(json.dumps(canonicalise(block)))
"""


def test_exact_block_is_the_committed_one_under_every_kernel_this_cpu_offers(artifact: dict[str, Any]) -> None:
    import os

    table = exp.conditions()
    names = [n for n in table if n not in ("as_is_again", "threads_2")]

    def run(name: str) -> tuple[str, subprocess.CompletedProcess[str]]:
        env = {**os.environ, **table[name][1]}
        return name, subprocess.run([sys.executable, "-c", _CHILD], cwd=_ROOT, env=env, capture_output=True, text=True, check=False)

    with ThreadPoolExecutor(max_workers=min(4, len(names))) as pool:
        results = list(pool.map(run, names))
    committed = artifact["exact_overdispersed"]
    for name, proc in results:
        assert proc.returncode == 0, f"{name}: {proc.stderr[-400:]}"
        assert json.loads(proc.stdout) == committed, f"{name} {table[name][1]}: the exact block differs from the committed file"


def test_conditions_only_name_kernels_the_cpu_can_run() -> None:
    assert "openblas_skylakex" not in exp.conditions({"sse4_2", "avx", "avx2"})
    assert "openblas_skylakex" in exp.conditions({"sse4_2", "avx", "avx2", "avx512f"})
    assert {"as_is", "numpy_dispatch_off"} <= set(exp.conditions(set()))
    assert not any(n.startswith("openblas_") for n in exp.conditions(set()))
