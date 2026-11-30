"""Tests for `scripts/cluster_posthoc.py` (D091/D092 post-hoc cluster and error-direction analyses)."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import cluster_posthoc  # noqa: E402
from cluster_posthoc import (  # noqa: E402
    _SIG_DIGITS,
    _error_direction_both_judges,
    anova_icc,
    canonicalise,
    expected_m_tilde,
    render,
    run_posthoc,
    wilson_ci,
)

_ARTIFACT = _ROOT / "data" / "cluster_posthoc.json"
# What rounding to `_SIG_DIGITS` significant digits can move a value by, relative.
_ROUNDING_REL = 10.0 ** (1 - _SIG_DIGITS)


def test_anova_icc_is_one_when_clusters_are_constant_and_differ() -> None:
    values = [0.0] * 10 + [1.0] * 5 + [0.0] * 3 + [1.0] * 12
    clusters = ["a"] * 10 + ["b"] * 5 + ["c"] * 3 + ["d"] * 12
    res = anova_icc(values, clusters)
    assert res["icc"] == pytest.approx(1.0)
    assert res["m_tilde"] == pytest.approx((100 + 25 + 9 + 144) / 30)
    assert res["deff_analytic"] == pytest.approx(res["m_tilde"])


def test_anova_icc_is_near_zero_when_cluster_means_equal_grand_mean() -> None:
    values = [0.0, 1.0] * 20
    clusters = [f"w{i // 4}" for i in range(40)]
    res = anova_icc(values, clusters)
    # Identical cluster means give MSB = 0 and slightly negative finite-sample ANOVA ICC.
    assert res["icc"] <= 0.0
    assert res["m_bar"] == pytest.approx(4.0)
    assert res["m_tilde"] == pytest.approx(4.0)
    assert res["deff_analytic"] == pytest.approx(1.0)


def test_expected_m_tilde_matches_uniform_multinomial_identity() -> None:
    assert expected_m_tilde(1, 1 / 37) == 1.0
    assert expected_m_tilde(38, 1 / 37) == pytest.approx(2.0)
    assert expected_m_tilde(9800, 1 / 37) == pytest.approx(1.0 + 9799 / 37)


def test_wilson_ci_zero_over_n_has_zero_lower_and_positive_upper() -> None:
    ci = wilson_ci(0, 129)
    assert ci["rate_pct"] == 0.0
    assert ci["lo_pct"] == 0.0
    assert ci["hi_pct"] == pytest.approx(2.89, abs=0.05)


def test_committed_posthoc_artifact_matches_committed_inputs() -> None:
    path = _ARTIFACT
    assert path.is_file(), "run scripts/cluster_posthoc.py first"
    committed = json.loads(path.read_text())

    # Deterministic error-direction block must equal a fresh recomputation bit-for-bit, at the
    # precision the artifact is written at.
    assert committed["error_direction_both_judges"] == canonicalise(_error_direction_both_judges())

    # Worker-level deffs must match the frozen H2 artifacts.
    for arm in ("S10k-U", "S10k-S"):
        h2 = json.loads((_ROOT / "data" / f"h2_design_effect.{arm}.json").read_text())
        for task in ("hand_ge1", "hand_eq2", "active_manipulation"):
            block = committed["raw_corpus_clustering"][arm]["tasks"][task]
            assert block["worker_deff"] == pytest.approx(
                h2["tasks"][task]["design_effect"], rel=_ROUNDING_REL
            )
            assert block["worker_anova"]["m_tilde"] > block["worker_anova"]["m_bar"]
            assert 0.0 < block["worker_anova"]["icc"] < 0.25

    # Vendor full-arm iid margin must match margin_exploratory.json.
    margin = json.loads((_ROOT / "data" / "margin_exploratory.json").read_text())
    v_manip = committed["evaluation_cluster_sensitivity"]["arms"]["vendor_full_arm"][
        "egocentric_minus_epic_margin"
    ]["manipulation"]
    src_manip = margin["vendor_full_arm"]["comparisons"]["egocentric-10k_minus_epic-kitchens-100"][
        "manipulation"
    ]
    assert v_manip["corrected_margin_pp"] == pytest.approx(src_manip["corrected_margin_pp"])
    assert v_manip["iid_ci_pp"]["lo"] == pytest.approx(src_manip["ci_pp"]["lo"])
    assert v_manip["iid_ci_pp"]["hi"] == pytest.approx(src_manip["ci_pp"]["hi"])
    assert v_manip["iid_gold_per_arm"]["gold_per_arm"] == 89
    assert v_manip["model2_direct_deff"]["gold_per_arm_to_exclude_published"]["gold_per_arm"] > 89


# --- regeneration is deterministic -----------------------------------------------------------


@pytest.fixture(scope="module")
def fresh_payload() -> dict[str, object]:
    payload: dict[str, object] = run_posthoc()
    return payload


def test_committed_artifact_is_byte_identical_to_a_fresh_run(fresh_payload: dict[str, object]) -> None:
    """`make cluster-posthoc` on an unchanged tree is a no-op diff, on any supported Python.

    The committed file used to differ from a regeneration in the last one or two printed digits
    (D100's regeneration note): float `sum()` is compensated from Python 3.12 on and was not
    before. CI runs 3.11; the file had been written on a newer interpreter.
    """
    assert _ARTIFACT.read_text() == render(fresh_payload), (
        "data/cluster_posthoc.json is not what scripts/cluster_posthoc.py writes from the "
        "committed inputs; rerun `make cluster-posthoc`"
    )


def test_a_second_interpreter_writes_the_same_bytes(fresh_payload: dict[str, object]) -> None:
    """A separate process, with its own hash seed, renders the identical file."""
    code = (
        "import sys; sys.path.insert(0, 'scripts'); import cluster_posthoc as c; "
        "sys.stdout.write(c.render(c.run_posthoc()))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=True,
        env={"PYTHONHASHSEED": "12345", "PATH": ""},
    ).stdout
    assert out == render(fresh_payload)


def _floats(value: object) -> list[float]:
    if isinstance(value, bool):
        return []
    if isinstance(value, float):
        return [value]
    if isinstance(value, dict):
        return [x for v in value.values() for x in _floats(v)]
    if isinstance(value, list):
        return [x for v in value for x in _floats(v)]
    return []


def test_every_committed_float_is_at_canonical_precision() -> None:
    committed = json.loads(_ARTIFACT.read_text())
    floats = _floats(committed)
    assert len(floats) > 500
    for x in floats:
        assert math.isfinite(x)
        assert float(f"{x:.{_SIG_DIGITS}g}") == x, f"{x!r} carries more than {_SIG_DIGITS} significant digits"
    assert canonicalise(committed) == committed


def test_canonicalise_rounds_floats_only_and_is_idempotent() -> None:
    raw = {
        "f": 84.43237634036666,
        "ulp_neighbour": 84.43237634036664,
        "small": 1.2345678901234567e-07,
        "neg_zero": -0.0,
        "int": 9800,
        "bool": True,
        "none": None,
        "text": "D091",
        "nested": [0.1 + 0.2, {"k": 2}],
    }
    out = canonicalise(raw)
    assert out["f"] == out["ulp_neighbour"] == 84.43237634
    assert out["small"] == 1.23456789e-07
    assert math.copysign(1.0, out["neg_zero"]) == 1.0
    assert out["int"] == 9800 and type(out["int"]) is int
    assert out["bool"] is True and out["none"] is None and out["text"] == "D091"
    assert out["nested"] == [0.3, {"k": 2}] and type(out["nested"][1]["k"]) is int
    assert list(out) == list(raw)
    assert canonicalise(out) == out
    with pytest.raises(ValueError):
        canonicalise({"x": float("nan")})


def test_anova_icc_does_not_depend_on_observation_order() -> None:
    """`math.fsum` is exactly rounded, so within-cluster order cannot move the result; the
    builtin `sum()` made no such promise before Python 3.12."""
    values = [float((i * 7 + i // 5) % 3 == 0) for i in range(400)]
    clusters = [f"w{(i * 13) % 23}" for i in range(400)]
    base = anova_icc(values, clusters)
    # Reverse within each cluster while keeping clusters in first-seen order.
    by: dict[str, list[float]] = {}
    for v, c in zip(values, clusters, strict=True):
        by.setdefault(c, []).append(v)
    rev_values = [v for grp in by.values() for v in reversed(grp)]
    rev_clusters = [c for c, grp in by.items() for _ in grp]
    assert anova_icc(rev_values, rev_clusters) == base


def test_rounding_did_not_move_any_value_a_document_could_quote(fresh_payload: dict[str, object]) -> None:
    """Canonical precision is a formatting choice: against the unrounded computation every
    float agrees to within the rounding itself."""
    unrounded = {
        "raw": cluster_posthoc._raw_corpus_clustering(),
    }
    committed_raw = json.loads(_ARTIFACT.read_text())["raw_corpus_clustering"]
    a, b = _floats(json.loads(json.dumps(unrounded["raw"]))), _floats(committed_raw)
    assert len(a) == len(b) > 0
    for x, y in zip(a, b, strict=True):
        assert y == pytest.approx(x, rel=_ROUNDING_REL, abs=1e-300)
