"""A second derivation of the R2 design arithmetic (`docs/R2-POWER-DESIGN.json`), D195.

The eleventh verifier's N6: the record had no derivation but its own script's; `make
check-r2-power` reruns that script, and `tests/test_r2_power.py` compares the script's
functions with brute force on small cases. This file imports nothing from `scripts/` or
`src/`. It reads the committed record, takes the first rater's category counts from it, and
works three of its four blocks out again by other routes:

- the hand-count tolerance: every table of flows between the three hand counts is listed (six
  flows, grouped by how many frames leave each count), and AC1 is compared with the bar as an inequality of integers;
- R2-G2's probability of *replicated*: scipy's hypergeometric and binomial distributions in
  floating point, where the script uses exact integer weights and a sorted cumulative sum;
- the manipulation curves: the resample's law is factored as a binomial count of differing
  frames and, given it, a binomial split of the agreeing ones, where the script lays out a
  trinomial in logarithms.

Not derived again here: `interval_at_the_bar`, which is the registered bootstrap on single
tables and has no second route short of another implementation of the same resampling; for
those rows only the point estimate and the side of the bar it implies are checked. No
second-rater label exists and nothing here is a result.
"""

from __future__ import annotations

import json
from fractions import Fraction
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scipy import stats

_ROOT = Path(__file__).resolve().parent.parent
BAR = Fraction(7, 10)


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((_ROOT / "docs" / "R2-POWER-DESIGN.json").read_text())
    return loaded


def _ac1(agree: int, n: int, a_counts: list[int], b_counts: list[int]) -> Fraction:
    """Gwet's AC1 from its definition: observed agreement against (1/(q-1)) sum pi_k (1 - pi_k),
    pi_k the mean of the two raters' shares of category k."""
    q = len(a_counts)
    pi = [Fraction(a + b, 2 * n) for a, b in zip(a_counts, b_counts, strict=True)]
    chance = sum((p * (1 - p) for p in pi), Fraction(0)) / (q - 1)
    return (Fraction(agree, n) - chance) / (1 - chance)


def test_the_first_raters_counts_are_the_committed_labels(record: dict[str, Any]) -> None:
    labels = json.loads((_ROOT / "data" / "labels" / "caio" / "primary.json").read_text())
    rows = labels["labels"] if isinstance(labels, dict) else labels
    counts = record["first_rater_category_counts"]
    n = sum(counts["hands_0_1_2"])
    assert n == sum(counts["active_no_yes"]) == record["r2_g2_power"]["n"] == len(rows)


def test_hand_count_tolerance_by_listing_every_table_of_flows(record: dict[str, Any]) -> None:
    block = record["ternary_tolerance_exact"]
    c = record["first_rater_category_counts"]["hands_0_1_2"]
    n = sum(c)
    c0, c1, c2 = c
    certain, none_from = block["bar_met_by_every_answer_vector_up_to_disagreeing_frames"], block["bar_met_by_no_answer_vector_from_disagreeing_frames"]
    lowest: dict[int, int] = {}
    highest: dict[int, int] = {}
    tables = 0
    for d in range(none_from + 2):
        low, high = None, None
        # Every table: o_k frames leave category k (o0 + o1 + o2 = d), and each o_k splits in two.
        for o0 in range(min(d, c0) + 1):
            for o1 in range(min(d - o0, c1) + 1):
                o2 = d - o0 - o1
                if o2 > c2:
                    continue
                f01, f10, f20 = np.meshgrid(np.arange(o0 + 1), np.arange(o1 + 1), np.arange(o2 + 1), indexing="ij", sparse=True)
                b0 = c0 - o0 + f10 + f20
                b1 = c1 - o1 + f01 + (o2 - f20)
                b2 = n - b0 - b1
                # AC1 >= 7/10  <=>  80 n (n - d) - 56 n^2 - 3 S >= 0,  S = sum_k t_k (2n - t_k),  t_k = a_k + b_k
                s = (c0 + b0) * (2 * n - c0 - b0) + (c1 + b1) * (2 * n - c1 - b1) + (c2 + b2) * (2 * n - c2 - b2)
                margin = 80 * n * (n - d) - 56 * n * n - 3 * s
                tables += margin.size
                low = int(margin.min()) if low is None else min(low, int(margin.min()))
                high = int(margin.max()) if high is None else max(high, int(margin.max()))
        assert low is not None and high is not None
        lowest[d], highest[d] = low, high
    assert tables > 10**6
    # the integer inequality is AC1 against the bar: checked on one table by the definition
    s_same = sum(2 * k * (2 * n - 2 * k) for k in c)
    assert (80 * n * n - 56 * n * n - 3 * s_same >= 0) == (_ac1(n, n, c, c) >= BAR)
    assert all(lowest[d] >= 0 for d in range(certain + 1)) and lowest[certain + 1] < 0
    assert highest[none_from - 1] >= 0 and all(highest[d] < 0 for d in (none_from, none_from + 1))
    assert block["n"] == n
    # the printed AC1 ranges at the two counts, from the same listing by the definition
    for d, printed in zip((certain, none_from), block["ac1_range_at_those"], strict=True):
        second = {
            (c0 - o0 + f10 + f20, c1 - o1 + f01 + o2 - f20, c2 - o2 + (o0 - f01) + (o1 - f10))
            for o0 in range(min(d, c0) + 1)
            for o1 in range(min(d - o0, c1) + 1)
            for o2 in [d - o0 - o1]
            if o2 <= c2
            for f01 in range(o0 + 1)
            for f10 in range(o1 + 1)
            for f20 in range(o2 + 1)
        }  # the second rater's counts over every table; AC1 at a fixed d depends on nothing else
        values = [_ac1(n - d, n, c, list(b)) for b in second]
        assert printed == [round(float(min(values)), 4), round(float(max(values)), 4)], (d, printed)
    assert block["raw_agreement_at_those"] == [round((n - certain) / n, 4), round((n - none_from) / n, 4)]


def _replicated(n_neg: int, n_pos: int) -> np.ndarray:
    """region[x, y]: over-call rate above under-call rate and two-sided Fisher p below 0.05,
    the p as the mass of the tables no more likely than the observed one."""
    region = np.zeros((n_neg + 1, n_pos + 1), dtype=bool)
    for t in range(n_neg + n_pos + 1):
        lo, hi = max(0, t - n_pos), min(n_neg, t)
        k = np.arange(lo, hi + 1)
        pmf = stats.hypergeom.pmf(k, n_neg + n_pos, n_neg, t)
        for x, mine in zip(k, pmf, strict=True):
            y = t - x
            p = pmf[pmf <= mine * (1 + 1e-9)].sum()
            assert abs(p - 0.05) > 1e-7, "a Fisher p on the level: floats cannot decide it"
            region[x, y] = (x * n_pos > y * n_neg) and p < 0.05
    return region


def test_r2_g2_probabilities_by_scipys_distributions(record: dict[str, Any]) -> None:
    block = record["r2_g2_power"]
    n = block["n"]
    assert {block["first_rater_reference_no_frames"][k] for k in ("active_manipulation", "at_least_one_hand")} <= {
        row["reference_no_frames"] for row in block["by_reference_no_frames"]
    }
    for row in block["by_reference_no_frames"]:
        n_neg, n_pos = row["reference_no_frames"], row["reference_yes_frames"]
        assert n_neg + n_pos == n
        region = _replicated(n_neg, n_pos)
        with_none = [x for x in range(n_neg + 1) if region[x, 0]]
        assert row["fewest_overcalls_replicated_with_no_undercall"] == (with_none[0] if with_none else None)
        all_over = [y for y in range(n_pos + 1) if region[n_neg, y]]
        assert row["most_undercalls_still_replicated_when_every_reference_no_frame_is_overcalled"] == (max(all_over) if all_over else None)

        def power(over: float, under: float, region: np.ndarray = region, n_neg: int = n_neg, n_pos: int = n_pos) -> float:
            px = stats.binom.pmf(np.arange(n_neg + 1), n_neg, over)
            py = stats.binom.pmf(np.arange(n_pos + 1), n_pos, under)
            return float(px @ region.astype(float) @ py)

        for rate, printed in row["p_replicated_when_the_two_rates_are_equal_percent"].items():
            assert abs(power(int(rate) / 100, int(rate) / 100) - printed) < 6e-7, (n_neg, rate)
        for by_under in row["by_undercall_rate"]:
            under = by_under["undercall_rate_percent"] / 100
            for rate, printed in by_under["p_replicated_by_overcall_rate_percent"].items():
                assert abs(power(int(rate) / 100, under) - printed) < 6e-5, (n_neg, under, rate)
            curve = [power(o / 100, under) for o in range(101)]
            for level in ("0.5", "0.8"):
                first = next((o for o, p in enumerate(curve) if p >= float(level)), None)
                if first is not None:
                    assert abs(curve[first] - float(level)) > 1e-7 and (first == 0 or abs(curve[first - 1] - float(level)) > 1e-7)
                assert by_under[f"smallest_overcall_rate_percent_with_p_replicated_at_least_{level}"] == first, (n_neg, under, level)


def test_manipulation_curves_by_a_binomial_factoring_of_the_resample(record: dict[str, Any]) -> None:
    block = record["binary_interval_probability"]
    n0, n1 = record["first_rater_category_counts"]["active_no_yes"]
    n = n0 + n1
    # which resamples (a both-no, b both-yes, m differing) fall below the bar, in integers:
    # AC1 < 7/10 with q = 2, t = (2a + m, 2b + m).
    a, m = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
    b = n - a - m
    s = (2 * a + m) * (2 * n - 2 * a - m) + (2 * b + m) * (2 * n - 2 * b - m)
    # q = 2: chance = S / (4 n^2); AC1 >= 7/10  <=>  40 n (n - m) - 28 n^2 - 3 S >= 0
    below = (40 * n * (n - m) - 28 * n * n - 3 * s < 0) & (b >= 0)
    assert bool(below[0, n]) and not bool(below[n, 0])
    assert (_ac1(n - 30, n, [n0, n1], [n0 - 10 + 20, n1 - 20 + 10]) >= BAR) == (not bool(below[n0 - 10, 30]))
    kind = np.zeros((n0 + 1, n1 + 1), dtype=int)
    counts_a, counts_m = np.arange(n + 1), np.arange(n + 1)
    for d0, d1 in product(range(n0 + 1), range(n1 + 1)):
        d = d0 + d1
        if _ac1(n - d, n, [n0, n1], [n0 - d0 + d1, n1 - d1 + d0]) < BAR:
            kind[d0, d1] = 2
            continue
        p_m = stats.binom.pmf(counts_m, n, d / n)
        share = (n0 - d0) / (n - d) if d < n else 0.0
        p_a_given_m = stats.binom.pmf(counts_a[:, None], n - counts_m[None, :], share)
        p_below = float(((p_a_given_m * below).sum(axis=0) * p_m).sum())
        assert abs(p_below - 0.025) > 1e-7, "a resample probability on the level"
        kind[d0, d1] = 1 if p_below > 0.025 else 0
    names = ("p_passes_interval_above_the_bar", "p_passes_interval_does_not_exclude_failure", "p_fails")
    checked = 0
    for model, rows in block["curves"].items():
        for row in rows:
            if "why_absent" in row:
                continue
            share = row["expected_share_differing_percent"] / 100
            r0, r1 = {
                "symmetric": (share, share),
                "only_first_rater_yes_differs": (0.0, share * n / n1),
                "only_first_rater_no_differs": (share * n / n0, 0.0),
            }[model]
            assert 0 <= r0 <= 1 and 0 <= r1 <= 1
            w = np.outer(stats.binom.pmf(np.arange(n0 + 1), n0, r0), stats.binom.pmf(np.arange(n1 + 1), n1, r1))
            for k, name in enumerate(names):
                assert abs(float(w[kind == k].sum()) - row[name]) < 6e-7, (model, share, name)
            checked += 1
    assert checked >= 3 * 5 and set(block["curves"]) == {"symmetric", "only_first_rater_yes_differs", "only_first_rater_no_differs"}


def test_interval_rows_put_each_point_estimate_on_the_side_its_sentence_says(record: dict[str, Any]) -> None:
    """Not a second derivation of the bootstrap. Each row's sentence begins `passes` exactly when
    its printed point estimate is at or above the bar, and the bands partition the counts."""
    block = record["interval_at_the_bar"]
    for task in ("active_manipulation", "ternary_hand_count"):
        for model, sweep in block[task].items():
            seen: list[int] = []
            for sentence, runs in sweep["disagreeing_frames_by_sentence"].items():
                for lo, hi in runs:
                    seen += list(range(lo, hi + 1))
            assert sorted(seen) == list(range(len(seen))), (task, model)
            passes = [d for s, runs in sweep["disagreeing_frames_by_sentence"].items() if s.startswith("passes") for lo, hi in runs for d in range(lo, hi + 1)]
            fails = [d for s, runs in sweep["disagreeing_frames_by_sentence"].items() if s.startswith("fails") for lo, hi in runs for d in range(lo, hi + 1)]
            # agreement falls as frames differ: every passing count is below every failing one
            assert not passes or not fails or max(passes) < min(fails), (task, model)
            for row in sweep["rows"]:
                if "ac1" in row and "sentence" in row:
                    assert row["sentence"].startswith("passes") == (row["ac1"] >= 0.7 - 5e-5), (task, model, row)
