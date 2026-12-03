"""The second-rater design arithmetic beyond R2-G1's point estimate (`scripts/r2_power.py`,
`docs/R2-POWER-DESIGN.json`): each block against an independent enumeration on small cases, the
vectorised interval against the registered function, and the committed record against the
command. Every table is hypothetical; nothing here reads judge output or is a result.
"""

from __future__ import annotations

import itertools
import random
import re
import sys
from fractions import Fraction
from math import factorial
from pathlib import Path
from typing import Any

import pytest
from scipy.stats import fisher_exact

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import r2_adjudication as adj  # noqa: E402
import r2_conflicts as conflicts  # noqa: E402
import r2_power as mod  # noqa: E402

from vernier.estimation.agreement_ci import _percentile_ci_from_pairs  # noqa: E402
from vernier.labels.audit import ANSWER_FIELDS  # noqa: E402

_SOURCE = (_REPO / "scripts" / "r2_power.py").read_text()


def _walk(value: Any) -> list[tuple[str, Any]]:
    if isinstance(value, dict):
        return [pair for k, v in value.items() for pair in [(str(k), v), *_walk(v)]]
    if isinstance(value, list):
        return [pair for v in value for pair in _walk(v)]
    return []


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    return mod.record(_REPO)


def _counts(values: tuple[int, ...], q: int) -> list[int]:
    return [values.count(c) for c in range(q)]


@pytest.mark.parametrize(("counts", "q", "model", "d"), [([33, 120], 2, "symmetric", 21), ([24, 35, 94], 3, "adjacent", 29)])
def test_vectorised_interval_is_the_registered_function_on_the_same_pairs(counts: list[int], q: int, model: str, d: int) -> None:
    table = (mod.binary_table if q == 2 else mod.ternary_table)(counts, model, d)
    assert table is not None and sum(table.values()) == sum(counts)
    assert sum(v for (a, b), v in table.items() if a != b) == d
    assert [sum(v for (a, _), v in table.items() if a == c) for c in range(q)] == counts
    pairs: list[tuple[object, object]] = [cell for cell in sorted(table) for _ in range(table[cell])]
    registered = _percentile_ci_from_pairs(pairs, tuple(range(q)), B=10_000, seed=777)
    assert mod.registered_interval(table, q) == pytest.approx((registered.lo, registered.hi), abs=1e-12)


def test_tables_allocate_every_count_and_stop_when_a_category_runs_out() -> None:
    assert mod.binary_table([33, 120], "only_first_rater_no_differs", 34) is None
    for d in range(61):
        for model in mod.TERNARY_ALLOCATION:
            table = mod.ternary_table([24, 35, 94], model, d)
            assert table is not None and all(v >= 0 for v in table.values()) and sum(v for (a, b), v in table.items() if a != b) == d
            if model == "adjacent":
                assert not table.get((0, 2)) and not table.get((2, 0))


def test_exact_ternary_tolerance_is_the_brute_force_one() -> None:
    first = (0, 0, 1, 1, 1, 2, 2, 2, 2, 2)
    every: dict[int, bool] = {}
    some: dict[int, bool] = {}
    for second in itertools.product(range(3), repeat=len(first)):
        d = sum(a != b for a, b in zip(first, second, strict=True))
        pooled = [a + b for a, b in zip(_counts(first, 3), _counts(second, 3), strict=True)]
        meets = adj.ac1(len(first) - d, len(first), pooled) >= adj.BAR
        every[d], some[d] = every.get(d, True) and meets, some.get(d, False) or meets
    got = mod.ternary_tolerance_exact(_counts(first, 3))
    assert got["bar_met_by_every_answer_vector_up_to_disagreeing_frames"] == max(d for d in every if all(every[e] for e in range(d + 1)))
    assert got["bar_met_by_no_answer_vector_from_disagreeing_frames"] == max(d for d in some if some[d]) + 1


def test_limit_bootstrap_probability_is_the_enumerated_one() -> None:
    counts = [3, 5]
    n = sum(counts)
    below = mod.binary_limit_p_below(counts)
    for (d0, d1), got in below.items():
        shares = [Fraction(counts[0] - d0, n), Fraction(counts[1] - d1, n), Fraction(d0 + d1, n)]
        want = Fraction(0)
        for a in range(n + 1):
            for b in range(n + 1 - a):
                m = n - a - b
                if adj.ac1(a + b, n, [2 * a + m, 2 * b + m]) < adj.BAR:
                    want += Fraction(factorial(n), factorial(a) * factorial(b) * factorial(m)) * shares[0] ** a * shares[1] ** b * shares[2] ** m
        assert got == pytest.approx(float(want), abs=1e-12)
    rows = mod.binary_interval_probability(counts, below, "symmetric")
    for row in rows:
        total = row["p_passes_interval_above_the_bar"] + row["p_passes_interval_does_not_exclude_failure"] + row["p_fails"]
        assert total == pytest.approx(1.0, abs=2e-6)
    design = {r["expected_share_differing_percent"]: r["p_bar_met"] for r in adj.binary_curve(counts, "symmetric")}
    for row in rows:
        assert 1 - row["p_fails"] == pytest.approx(design[row["expected_share_differing_percent"]], abs=2e-6)


def test_fisher_is_scipys_and_the_region_is_the_registered_verdict() -> None:
    rng = random.Random(7)
    for _ in range(200):
        n_neg, n_pos = rng.randint(1, 40), rng.randint(1, 120)
        x, y = rng.randint(0, n_neg), rng.randint(0, n_pos)
        assert float(mod.fisher_two_sided(x, n_neg, y, n_pos)) == pytest.approx(float(fisher_exact([[x, n_neg - x], [y, n_pos - y]])[1]), abs=1e-9)
    region = mod.replicated_region(6, 17)
    for x in range(7):
        for y in range(18):
            p = float(fisher_exact([[x, 6 - x], [y, 17 - y]])[1])
            assert abs(p - 0.05) > 1e-6
            assert region[x][y] == (x / 6 > y / 17 and p < 0.05)


def test_power_is_the_enumerated_probability_and_rises_with_the_overcall_rate() -> None:
    got = mod.g2_power(12, 4)
    region = mod.replicated_region(4, 8)
    o, u = Fraction(1, 2), Fraction(1, 10)
    want = Fraction(0)
    for xs in itertools.product((0, 1), repeat=4):
        for ys in itertools.product((0, 1), repeat=8):
            if region[sum(xs)][sum(ys)]:
                want += o ** sum(xs) * (1 - o) ** (4 - sum(xs)) * u ** sum(ys) * (1 - u) ** (8 - sum(ys))
    row = next(r for r in got["by_undercall_rate"] if r["undercall_rate_percent"] == 10)
    assert row["p_replicated_by_overcall_rate_percent"]["50"] == float(round(want, 4))


def test_committed_record_is_what_the_command_writes_and_states_no_result(record: dict[str, Any]) -> None:
    committed = (_REPO / mod.PATH).read_text()
    assert committed == conflicts.render(record)
    assert record["decides"] == "nothing" and record["status"] == "design_arithmetic_on_hypothetical_second_raters"
    design = adj.design(_REPO)["r2_g1_design"]
    assert record["first_rater_category_counts"] == design["first_rater_category_counts"]
    # the exact hand-count tolerance lies inside the outer bounds the earlier record printed
    exact, outer = record["ternary_tolerance_exact"], design["tolerance"]["ternary_hand_count"]
    assert exact["bar_met_by_every_answer_vector_up_to_disagreeing_frames"] >= outer["bar_met_by_every_answer_vector_up_to_disagreeing_frames"]
    assert exact["bar_met_by_no_answer_vector_from_disagreeing_frames"] <= outer["bar_met_by_no_answer_vector_from_disagreeing_frames"]
    for task in ("active_manipulation", "ternary_hand_count"):
        tolerance = design["tolerance"][task] if task == "active_manipulation" else exact
        for sweep in record["interval_at_the_bar"][task].values():
            for row in sweep["rows"]:
                lo, hi = row["interval"]
                assert lo <= row["ac1"] <= hi or row["disagreeing_frames"] == 0
                assert row["sentence"].startswith("passes") == (row["ac1"] >= 0.70) or abs(row["ac1"] - 0.70) < 1e-4
                assert (row["sentence"] == mod.SENTENCES[1]) == (row["ac1"] >= 0.70 > lo) or abs(row["ac1"] - 0.70) < 1e-4
                if row["disagreeing_frames"] <= tolerance["bar_met_by_every_answer_vector_up_to_disagreeing_frames"]:
                    assert row["sentence"].startswith("passes")
                if row["disagreeing_frames"] >= tolerance["bar_met_by_no_answer_vector_from_disagreeing_frames"]:
                    assert row["sentence"].startswith("fails")
            # the sentence that needs a caveat begins before the bar is lost
            bands = sweep["disagreeing_frames_by_sentence"]
            assert bands[mod.SENTENCES[0]][0][0] == 0 and bands[mod.SENTENCES[1]]
    for block in record["r2_g2_power"]["by_reference_no_frames"]:
        assert block["reference_no_frames"] + block["reference_yes_frames"] == 153
        assert all(p < 0.05 for p in block["p_replicated_when_the_two_rates_are_equal_percent"].values())
        for row in block["by_undercall_rate"]:
            curve = list(row["p_replicated_by_overcall_rate_percent"].values())
            assert curve == sorted(curve)
    assert {33, 24} <= {b["reference_no_frames"] for b in record["r2_g2_power"]["by_reference_no_frames"]}
    # no frame, no answer field, no boolean (scripts/check_registered_boundaries.py rule 19), no model named
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", committed)
    assert not conflicts._answer_keys(record) and not (ANSWER_FIELDS & {k for k, _ in _walk(record)})
    assert not [k for k, v in _walk(record) if isinstance(v, bool)]
    assert not re.search(r"gemini|qwen", committed, re.I)


def test_the_script_opens_no_judge_artifact_no_result_file_and_no_answer() -> None:
    code = _SOURCE.split('"""', 2)[2]
    assert not re.search(r"vernier\.judges|gold_judged|frames\.json|inter_rater_v2|cluster_posthoc import|json\.load|read_text\(\)(?!\s*!=)|open\(", code)
    assert not re.search(r'\["(?:hands_visible|manipulation)"\]', code)
    assert code.count("adj.r1_counts(") == 1
