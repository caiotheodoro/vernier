"""Tests for `scripts/ppi_coverage_posthoc.py` (D108: simulated coverage of the PPI++ intervals)."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import ppi_coverage_posthoc as cov  # noqa: E402

_ARTIFACT = _ROOT / "data" / "ppi_coverage_posthoc.json"


def _reference(table: list[list[int]], unl_pos: int, big_n: int) -> tuple[float, float]:
    """The iid branch of `vernier.estimation.ppi.ppi_estimate`, on per-frame arrays."""
    f = np.array([j for j in (0, 1) for r in (0, 1) for _ in range(table[j][r])], dtype=np.float64)
    y = np.array([r for j in (0, 1) for r in (0, 1) for _ in range(table[j][r])], dtype=np.float64)
    unl = np.array([1.0] * unl_pos + [0.0] * (big_n - unl_pos))
    var_f = float(f.var(ddof=1))
    lam = min(1.0, max(0.0, float(np.cov(f, y, ddof=1)[0, 1]) / var_f)) if var_f > 0 else 0.0
    theta = lam * float(unl.mean()) + float(y.mean()) - lam * float(f.mean())
    variance = float((y - lam * f).var(ddof=1)) / len(y) + lam**2 * float(unl.var(ddof=1)) / big_n
    return theta, math.sqrt(max(variance, 0.0))


@pytest.mark.parametrize(
    ("table", "unl_pos", "big_n"),
    [
        ([[3, 0], [2, 58]], 130, 137),
        ([[2, 0], [3, 58]], 9453, 9800),
        ([[10, 1], [3, 16]], 4000, 9800),
        ([[0, 0], [5, 25]], 100, 170),  # judge constant: lambda falls back to 0
        ([[5, 5], [10, 2]], 80, 170),  # negative covariance: lambda clipped to 0
        ([[12, 0], [0, 18]], 90, 170),  # perfect agreement: lambda 1, zero gold residual
    ],
)
def test_count_arithmetic_is_the_estimators(table: list[list[int]], unl_pos: int, big_n: int) -> None:
    a, b, c, d = (np.array([float(v)]) for row in table for v in row)
    theta, se = cov.ppi_from_counts(a, b, c, d, np.array([float(unl_pos)]), big_n)
    ref_theta, ref_se = _reference(table, unl_pos, big_n)
    assert float(theta[0]) == pytest.approx(ref_theta, abs=1e-12)
    assert float(se[0]) == pytest.approx(ref_se, abs=1e-9)


@pytest.mark.parametrize("scenario", cov.SCENARIOS)
def test_population_is_a_distribution_with_the_stated_truth(scenario: str) -> None:
    pop = cov.population([[2, 0], [3, 58]], 9453, 9800, scenario)
    p_f, q0, q1 = pop["p_judge_positive"], pop["q_given_judge_no"], pop["q_given_judge_yes"]
    assert all(0.0 <= p <= 1.0 for p in (p_f, q0, q1))
    assert pop["true_prevalence"] == pytest.approx(p_f * q1 + (1 - p_f) * q0)


def test_unknown_scenario_is_rejected() -> None:
    with pytest.raises(ValueError):
        cov.population([[2, 0], [3, 58]], 9453, 9800, "optimistic")


def test_large_gold_sample_reaches_nominal_coverage() -> None:
    """The simulator itself is not what produces undercoverage: with ample gold it reports 95%."""
    rng = np.random.default_rng(7)
    pop = cov.population([[200, 40], [60, 700]], 7000, 9800, "plug_in")
    theta, se = cov.simulate_arm(pop, 1000, 9800, 40_000, rng)
    cell = cov.coverage_cell(theta, se, pop["true_prevalence"], 1.96)
    assert abs(cell["coverage"] - cov.LEVEL) < 0.01


def test_committed_artifact_is_byte_identical_to_a_fresh_run() -> None:
    assert _ARTIFACT.read_text() == cov.render(cov.build()), "rerun `make ppi-coverage`"


def test_summary_is_derived_from_the_cells() -> None:
    data = json.loads(_ARTIFACT.read_text())
    prev = [
        s["coverage"]
        for arm in data["prevalence"].values() for corpus in arm.values()
        for cell in corpus.values() for s in cell["scenarios"].values()
    ]
    marg = [
        s["coverage"]
        for arm in data["margins"].values() for comp in arm.values()
        for cell in comp.values() for s in cell["scenarios"].values()
    ]
    summary = data["summary"]
    assert summary["prevalence_min_coverage"] == min(prev)
    assert summary["margin_min_coverage"] == min(marg)
    assert summary["n_scenario_cells"] == len(prev) + len(marg)
    assert data["status"] == "post_hoc"


def test_refuses_an_interval_it_cannot_reproduce(monkeypatch: pytest.MonkeyPatch) -> None:
    committed = cov._committed_margins()
    arm = cov.JUDGE_ARMS[0]
    key = next(iter(committed[arm]))
    committed[arm][key]["hand_count"]["se_pp"] += 0.01
    monkeypatch.setattr(cov, "_committed_margins", lambda: committed)
    with pytest.raises(SystemExit, match="does not match"):
        cov.build(replicates=200)
