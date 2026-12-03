"""The second derivation of the second-rater design arithmetic (`scripts/r2_power_rederive.py`,
`docs/R2-POWER-REDERIVATION.json`): that it shares no code with the first, that each of its
routes is right on a case small enough to enumerate outright, that the committed record of the
first derivation has no value that differs, and that a value changed in that record is reported
at the place it was changed and nowhere else. Every table is hypothetical; nothing here reads
judge output, writes a label or is a result.
"""

from __future__ import annotations

import ast
import copy
import itertools
import json
import re
import shutil
import sys
from collections import Counter
from fractions import Fraction
from math import factorial
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scipy.stats import fisher_exact

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import r2_power_rederive as mod  # noqa: E402

from vernier.agreement.core import _gwet_ac1_from_pairs  # noqa: E402
from vernier.labels.audit import ANSWER_FIELDS  # noqa: E402

_SOURCE = (_REPO / "scripts" / "r2_power_rederive.py").read_text()
_BAR = Fraction(7, 10)


def _ac1_by_definition(pairs: list[tuple[int, int]], q: int) -> Fraction:
    """Gwet's AC1 written out from its definition, sharing nothing with `mod.ac1_parts`."""
    n = len(pairs)
    p_a = Fraction(sum(a == b for a, b in pairs), n)
    shares = [Fraction(sum((a == c) + (b == c) for a, b in pairs), 2 * n) for c in range(q)]
    p_e = sum((s * (1 - s) for s in shares), Fraction(0)) / (q - 1)
    return (p_a - p_e) / (1 - p_e)


def _pairs(table: dict[tuple[int, int], int]) -> list[tuple[int, int]]:
    return [cell for cell in sorted(table) for _ in range(table[cell])]


def _walk(value: Any) -> list[tuple[str, Any]]:
    if isinstance(value, dict):
        return [pair for k, v in value.items() for pair in [(str(k), v), *_walk(v)]]
    if isinstance(value, list):
        return [pair for v in value for pair in _walk(v)]
    return []


@pytest.fixture(scope="module")
def first() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((_REPO / mod.FIRST).read_bytes())
    return loaded


@pytest.fixture(scope="module")
def counts() -> dict[str, list[int]]:
    return mod.first_rater_counts(_REPO)


# --- it is a second derivation -------------------------------------------------------------------


def test_the_script_shares_no_code_with_the_first_derivation() -> None:
    tree = ast.parse(_SOURCE)
    imported: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported += [(alias.name, node.col_offset) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            imported.append((node.module or "", node.col_offset))
    names = {name.split(".")[0] for name, _ in imported}
    assert not names & {"r2_power", "r2_adjudication", "r2_conflicts", "inter_rater_v2"}
    # one import of the package, inside the one function that applies the registered interval
    assert [(name, col > 0) for name, col in imported if name.startswith("vernier")] == [("vernier.estimation", True)]
    assert _SOURCE.count("agreement_ci._percentile_ci_from_pairs(") == 1
    code = _SOURCE.split('"""', 2)[2]
    assert not re.search(r"gold_judged|frames\.json|cluster_posthoc|vernier\.judges", code)
    # the labels are read in one place and leave it as counts
    assert code.count('r["hands_visible"]') == 1 and code.count('r["manipulation"]') == 2
    assert code.count("LABELS).read_bytes()") == 1 and "write_text" not in code.replace("path.write_text(text)", "")


def test_counts_are_counted_here_and_are_the_first_records(first: dict[str, Any], counts: dict[str, list[int]]) -> None:
    assert counts == first["first_rater_category_counts"]
    assert sum(counts["hands_0_1_2"]) == sum(counts["active_no_yes"]) == 153


# --- each route against an enumeration -------------------------------------------------------------


def test_closed_form_ac1_is_the_definition_and_the_packages() -> None:
    rng = np.random.default_rng(5)
    for q in (2, 3):
        for _ in range(60):
            n = int(rng.integers(2, 30))
            pairs = [(int(a), int(b)) for a, b in rng.integers(0, q, size=(n, 2))]
            table = dict(Counter(pairs))
            want = _ac1_by_definition(pairs, q)
            assert mod.table_ac1(table, q) == want
            typed: list[tuple[object, object]] = list(pairs)
            assert float(want) == pytest.approx(_gwet_ac1_from_pairs(typed, tuple(range(q))), abs=1e-12)


@pytest.mark.parametrize("first_rater", [(0, 0, 1, 1, 1, 2, 2, 2, 2, 2), (0, 1, 1, 2, 2, 2, 2, 2, 2), (0, 0, 0, 0, 1, 2, 2, 2)])
def test_ternary_bounds_are_the_brute_force_ones_for_every_count_of_disagreeing_frames(first_rater: tuple[int, ...]) -> None:
    n = len(first_rater)
    lo: dict[int, Fraction] = {}
    hi: dict[int, Fraction] = {}
    for second in itertools.product(range(3), repeat=n):
        pairs = list(zip(first_rater, second, strict=True))
        d = sum(a != b for a, b in pairs)
        value = _ac1_by_definition(pairs, 3)
        lo[d], hi[d] = min(lo.get(d, value), value), max(hi.get(d, value), value)
    hands = (first_rater.count(0), first_rater.count(1), first_rater.count(2))
    bounds = mod.ternary_bounds(hands)
    assert bounds["out_of_reach"] == max(d for d in hi if hi[d] >= _BAR) + 1 or bounds["out_of_reach"] > max(d for d in hi if hi[d] >= _BAR)
    for d, (low, high) in enumerate(bounds["exact"]):
        assert (low, high) == (lo[d], hi[d])
    for d, (low, high) in enumerate(bounds["relaxed"]):
        assert low <= lo[d] and hi[d] <= high  # valid for every d, tight or not
    every, none = mod._tolerance(bounds["exact"])
    assert every == max(d for d in lo if all(lo[e] >= _BAR for e in range(d + 1)))
    assert none == max(d for d in hi if hi[d] >= _BAR) + 1


def test_tables_follow_the_wording_of_the_allocations() -> None:
    assert mod.split_in_proportion(7, [1, 1, 1]) == [3, 2, 2]  # a tie goes to the lower index
    assert mod.split_in_proportion(5, [33, 120]) == [1, 4]
    for d in range(61):
        for weights in ([33, 120], [24, 35, 94]):
            shares = mod.split_in_proportion(d, weights)
            assert sum(shares) == d
            assert all(abs(Fraction(d * w, sum(weights)) - s) < 1 for w, s in zip(weights, shares, strict=True))
        for model in ("uniform", "adjacent"):
            table = mod.ternary_table([24, 35, 94], model, d)
            assert table is not None and min(table.values()) >= 0
            assert [sum(v for (a, _), v in table.items() if a == c) for c in range(3)] == [24, 35, 94]
            assert sum(v for (a, b), v in table.items() if a != b) == d
            assert all(abs(table[(a, low)] - table[(a, high)]) <= 1 and table[(a, low)] <= table[(a, high)] for a, low, high in ((1, 0, 2),))
            if model == "adjacent":
                assert table[(0, 2)] == table[(2, 0)] == 0
            else:
                assert 0 <= table[(0, 2)] - table[(0, 1)] <= 1 and 0 <= table[(2, 1)] - table[(2, 0)] <= 1
    assert mod.binary_table([33, 120], "only_first_rater_no_differs", 33) == {(0, 0): 0, (0, 1): 33, (1, 0): 0, (1, 1): 120}
    assert mod.binary_table([33, 120], "only_first_rater_no_differs", 34) is None
    assert mod.binary_table([33, 120], "only_first_rater_yes_differs", 40) == {(0, 0): 33, (0, 1): 0, (1, 0): 40, (1, 1): 80}


def _resample_distribution(table: dict[tuple[int, int], int], q: int) -> list[tuple[Fraction, Fraction]]:
    """(AC1, probability) over every resample of the table's frames, by composition of how
    many times each cell is drawn. Exact; for small tables."""
    cells = [cell for cell in sorted(table) if table[cell]]
    n = sum(table.values())
    out: list[tuple[Fraction, Fraction]] = []

    def compositions(left: int, parts: int) -> Any:
        if parts == 1:
            yield (left,)
            return
        for k in range(left + 1):
            for rest in compositions(left - k, parts - 1):
                yield (k, *rest)

    for drawn in compositions(n, len(cells)):
        ways = factorial(n)
        weight = Fraction(1)
        for k, cell in zip(drawn, cells, strict=True):
            ways //= factorial(k)
            weight *= Fraction(table[cell], n) ** k
        pairs = [cell for k, cell in zip(drawn, cells, strict=True) for _ in range(k)]
        out.append((_ac1_by_definition(pairs, q), ways * weight))
    assert sum(p for _, p in out) == 1
    return out


def _quantile(distribution: list[tuple[Fraction, Fraction]], level: float) -> float:
    running = Fraction(0)
    for value, p in sorted(distribution):
        running += p
        if running >= Fraction(level):
            return float(value)
    raise AssertionError


def test_exact_binary_bands_are_the_enumerated_distributions_quantiles() -> None:
    for table in ({(0, 0): 3, (0, 1): 1, (1, 0): 2, (1, 1): 8}, {(0, 0): 5, (0, 1): 0, (1, 0): 3, (1, 1): 6}, {(0, 0): 4, (0, 1): 0, (1, 0): 0, (1, 1): 9}):
        distribution = _resample_distribution(table, 2)
        band = mod._level_band(None)
        for level, (low, middle, high) in zip(mod.LEVELS, mod.binary_exact_bands(table), strict=True):
            assert middle == pytest.approx(_quantile(distribution, level), abs=1e-12)
            assert low == pytest.approx(_quantile(distribution, level - band), abs=1e-12)
            assert high == pytest.approx(_quantile(distribution, level + band), abs=1e-12)
            assert low <= middle <= high


def test_second_monte_carlo_band_holds_the_enumerated_quantile() -> None:
    table = {(0, 0): 2, (0, 1): 1, (1, 1): 3, (1, 2): 1, (2, 1): 1, (2, 2): 6, (0, 2): 0, (1, 0): 0, (2, 0): 0}
    distribution = _resample_distribution(table, 3)
    rng = np.random.Generator(np.random.Philox(mod.SECOND_SEED))
    for level, (low, middle, high) in zip(mod.LEVELS, mod.ternary_second_bands(table, rng), strict=True):
        assert low <= _quantile(distribution, level) <= high
        assert low <= middle <= high


def test_binary_kinds_are_the_enumerated_ones() -> None:
    n0, n1 = 3, 9
    kinds = mod.binary_kinds((n0, n1))
    for d0 in range(n0 + 1):
        for d1 in range(n1 + 1):
            table = {(0, 0): n0 - d0, (0, 1): d0, (1, 0): d1, (1, 1): n1 - d1}
            if _ac1_by_definition(_pairs(table), 2) < _BAR:
                want = 2
            else:
                below = sum((p for value, p in _resample_distribution(table, 2) if value < _BAR), Fraction(0))
                assert abs(float(below) - 0.025) > 1e-6
                want = 1 if below > Fraction(1, 40) else 0
            assert int(kinds[d0, d1]) == want, (d0, d1)
    assert {0, 1, 2} == {int(k) for k in kinds.ravel()}


def test_exact_binomial_recurrence_and_model_rates() -> None:
    for n, p in ((7, Fraction(3, 10)), (5, Fraction(0)), (4, Fraction(1)), (33, Fraction(153 * 4, 3300))):
        got = mod.binomial_pmf_exact(n, p)
        assert sum(got) == 1
        assert got == [Fraction(factorial(n), factorial(k) * factorial(n - k)) * p**k * (1 - p) ** (n - k) for k in range(n + 1)]
    for model in ("symmetric", "only_first_rater_yes_differs", "only_first_rater_no_differs"):
        rates = mod._model_rates(model, 10, 33, 120)
        assert rates is not None and 33 * rates[0] + 120 * rates[1] == Fraction(153, 10)  # the same expected count of differing frames
    assert mod._model_rates("only_first_rater_no_differs", 22, 33, 120) is None


def test_region_is_scipys_fisher_and_the_power_is_the_enumerated_probability() -> None:
    region = mod.replicated_region(6, 17)
    for x in range(7):
        for y in range(18):
            p = float(fisher_exact([[x, 6 - x], [y, 17 - y]])[1])
            assert abs(p - 0.05) > 1e-6
            assert bool(region[x, y]) == (x * 17 > y * 6 and p < 0.05)
    small = mod.replicated_region(4, 8)
    o, u = Fraction(1, 2), Fraction(1, 10)
    want = Fraction(0)
    for xs in itertools.product((0, 1), repeat=4):
        for ys in itertools.product((0, 1), repeat=8):
            if small[sum(xs), sum(ys)]:
                want += o ** sum(xs) * (1 - o) ** (4 - sum(xs)) * u ** sum(ys) * (1 - u) ** (8 - sum(ys))
    assert float(mod._power(small, [50], [10])[0, 0]) == pytest.approx(float(want), abs=1e-12)
    curve = mod._power(small, np.arange(101), [10])[:, 0]
    assert mod._first_reaching(curve, 0.5) == next(o for o in range(101) if curve[o] > 0.5)
    assert mod._first_reaching(np.zeros(101), 0.5) is None


def test_region_agrees_with_the_first_derivations_exact_integers_at_the_first_raters_margins() -> None:
    import r2_power as first_derivation

    for n_neg in (24, 33):
        exact = first_derivation.replicated_region(n_neg, 153 - n_neg)
        assert mod.replicated_region(n_neg, 153 - n_neg).tolist() == exact


# --- the committed records ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def committed() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((_REPO / mod.PATH).read_bytes())
    return loaded


@pytest.fixture(scope="module")
def record(first: dict[str, Any]) -> dict[str, Any]:
    return mod.rederive(first, _REPO, mod.carried_forward(_REPO))


def test_committed_record_is_what_the_command_writes_and_nothing_differs(record: dict[str, Any], committed: dict[str, Any]) -> None:
    assert (_REPO / mod.PATH).read_text() == mod.render(record)
    assert record["values_differing"] == 0 and record["differing"] == []
    assert record["values_compared"] == sum(b["values_compared"] for b in record["blocks"].values()) > 2000
    assert all(b["values_differing"] == 0 and b["values_compared"] > 0 for b in record["blocks"].values())
    assert set(record["blocks"]) == {"first_rater_category_counts", "ternary_tolerance_exact", "interval_at_the_bar", "binary_interval_probability", "r2_g2_power"}
    interval = record["blocks"]["interval_at_the_bar"]
    assert interval["sentences_confirmed_with_the_whole_band_on_one_side_of_the_bar"] + interval["sentences_that_turn_on_the_resampling"] == interval["rows"]
    assert all(interval["furthest_interval_end_from_the_second_routes_quantile"][t] < interval["widest_band"][t] for t in interval["widest_band"])
    registered = committed["registered_function_on_every_table"]
    assert registered["sha256_when_run"] == mod._digests(_REPO)
    assert registered["tables"] == interval["rows"] and registered["interval_ends_compared"] == 2 * interval["rows"]
    assert registered["interval_ends_differing"] == 0 and registered["differing"] == []


def test_every_number_of_the_first_record_is_reached(first: dict[str, Any], record: dict[str, Any]) -> None:
    """The comparisons are counted by the second derivation; here the first record's numbers
    are counted on their own. A number the second derivation did not look at would make the
    first count larger than the second can account for."""

    def numbers(value: Any) -> int:
        if isinstance(value, dict):
            return sum(numbers(v) for v in value.values())
        if isinstance(value, list):
            return sum(numbers(v) for v in value)
        return int(isinstance(value, (int, float)) and not isinstance(value, bool))

    blocks = record["blocks"]
    tolerance = first["ternary_tolerance_exact"]
    assert numbers(tolerance) == 11 and blocks["ternary_tolerance_exact"]["values_compared"] == 10  # outer_bounds_were is one comparison of two numbers
    interval = first["interval_at_the_bar"]
    rows = sum(len(sweep["rows"]) for task in ("active_manipulation", "ternary_hand_count") for sweep in interval[task].values())
    assert rows == blocks["interval_at_the_bar"]["rows"]
    # a row carries four numbers and a sentence; each sweep four lists of runs
    assert numbers([[sweep["rows"] for sweep in interval[task].values()] for task in ("active_manipulation", "ternary_hand_count")]) == 4 * rows
    assert blocks["interval_at_the_bar"]["values_compared"] >= 5 * rows + 4 * 5
    curves = first["binary_interval_probability"]["curves"]
    present = [row for rows_ in curves.values() for row in rows_ if "why_absent" not in row]
    assert blocks["binary_interval_probability"]["values_compared"] >= 3 * len(present)
    power = first["r2_g2_power"]["by_reference_no_frames"]
    cells = sum(len(b["p_replicated_when_the_two_rates_are_equal_percent"]) + sum(len(r["p_replicated_by_overcall_rate_percent"]) for r in b["by_undercall_rate"]) for b in power)
    assert cells == blocks["r2_g2_power"]["probabilities_compared"]
    # per margin: two counts, two extremes; per under-call row: its rate and two smallest rates
    others = sum(4 + 3 * len(b["by_undercall_rate"]) for b in power)
    assert numbers(power) == cells + others
    assert blocks["r2_g2_power"]["values_compared"] >= cells + others - sum(len(b["by_undercall_rate"]) + 1 for b in power)


def test_record_states_no_result_and_holds_no_answer(record: dict[str, Any]) -> None:
    text = (_REPO / mod.PATH).read_text()
    assert record["decides"] == "nothing" and record["of"] == mod.FIRST
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", text)
    assert not (ANSWER_FIELDS & {k for k, _ in _walk(record)})
    assert not [k for k, v in _walk(json.loads(text)) if isinstance(v, bool)]  # scripts/check_registered_boundaries.py rule 19
    assert not re.search(r"gemini|qwen|replicated\b(?! )|not_evaluated", text, re.I)
    assert "/home/" not in text


# --- a changed value is reported, where it was changed ----------------------------------------------


def _set(record: Any, path: tuple[Any, ...], change: Any) -> None:
    for key in path[:-1]:
        record = record[key]
    record[path[-1]] = change(record[path[-1]]) if callable(change) else change


_SYM = ("interval_at_the_bar", "active_manipulation", "symmetric")
_ADJ = ("interval_at_the_bar", "ternary_hand_count", "adjacent")
_G2 = ("r2_g2_power", "by_reference_no_frames")

# (place in the first record, the change, the block that must report it, a piece of the reported place)
MUTATIONS: list[tuple[tuple[Any, ...], Any, str, str]] = [
    (("first_rater_category_counts", "hands_0_1_2"), [25, 35, 93], "first_rater_category_counts", "hands_0_1_2"),
    (("ternary_tolerance_exact", "bar_met_by_every_answer_vector_up_to_disagreeing_frames"), lambda v: v + 1, "ternary_tolerance_exact", "bar_met_by_every"),
    (("ternary_tolerance_exact", "bar_met_by_no_answer_vector_from_disagreeing_frames"), lambda v: v - 1, "ternary_tolerance_exact", "bar_met_by_no"),
    (("ternary_tolerance_exact", "ac1_range_at_those", 0, 0), lambda v: round(v + 0.0001, 4), "ternary_tolerance_exact", "ac1_range_at_those[0][0]"),
    (("ternary_tolerance_exact", "ac1_range_at_those", 1, 1), lambda v: round(v - 0.0001, 4), "ternary_tolerance_exact", "ac1_range_at_those[1][1]"),
    (("ternary_tolerance_exact", "raw_agreement_at_those", 1), lambda v: round(v + 0.0001, 4), "ternary_tolerance_exact", "raw_agreement_at_those[1]"),
    (("ternary_tolerance_exact", "outer_bounds_were"), [30, 37], "ternary_tolerance_exact", "outer_bounds_were"),
    ((*_SYM, "rows", 12, "ac1"), lambda v: round(v + 0.0001, 4), "interval_at_the_bar", "symmetric.rows[12].ac1"),
    ((*_SYM, "rows", 30, "interval", 0), lambda v: round(v - 0.03, 4), "interval_at_the_bar", "symmetric.rows[30].interval[0]"),
    ((*_SYM, "rows", 45, "interval", 1), lambda v: round(v + 0.03, 4), "interval_at_the_bar", "symmetric.rows[45].interval[1]"),
    ((*_SYM, "rows", 5, "sentence"), "passes; the interval does not exclude failure", "interval_at_the_bar", "symmetric.rows[5].sentence"),
    ((*_ADJ, "rows", 20, "ac1"), lambda v: round(v - 0.0001, 4), "interval_at_the_bar", "adjacent.rows[20].ac1"),
    ((*_ADJ, "rows", 50, "interval", 0), lambda v: round(v + 0.03, 4), "interval_at_the_bar", "adjacent.rows[50].interval[0]"),
    ((*_ADJ, "disagreeing_frames_by_sentence", "fails; the interval reaches the bar"), [[33, 44]], "interval_at_the_bar", "adjacent.disagreeing_frames_by_sentence[fails; the interval reaches the bar]"),
    (("binary_interval_probability", "curves", "symmetric", 7, "p_fails"), lambda v: round(v + 0.000001, 6), "binary_interval_probability", "symmetric[7].p_fails"),
    (("binary_interval_probability", "curves", "only_first_rater_yes_differs", 9, "p_passes_interval_does_not_exclude_failure"), lambda v: round(v - 0.000001, 6), "binary_interval_probability", "only_first_rater_yes_differs[9].p_passes_interval_does_not_exclude_failure"),
    (("binary_interval_probability", "curves", "only_first_rater_no_differs", 4, "p_passes_interval_above_the_bar"), lambda v: round(v + 0.000001, 6), "binary_interval_probability", "only_first_rater_no_differs[4].p_passes_interval_above_the_bar"),
    (("r2_g2_power", "first_rater_reference_no_frames", "at_least_one_hand"), 25, "r2_g2_power", "first_rater_reference_no_frames"),
    ((*_G2, 0, "by_undercall_rate", 0, "p_replicated_by_overcall_rate_percent", "20"), lambda v: round(v + 0.0001, 4), "r2_g2_power", "by_reference_no_frames[0].by_undercall_rate[0].p_replicated_by_overcall_rate_percent[20]"),
    ((*_G2, 5, "by_undercall_rate", 3, "p_replicated_by_overcall_rate_percent", "40"), lambda v: round(v - 0.0001, 4), "r2_g2_power", "by_reference_no_frames[5].by_undercall_rate[3].p_replicated_by_overcall_rate_percent[40]"),
    ((*_G2, 3, "p_replicated_when_the_two_rates_are_equal_percent", "10"), lambda v: round(v + 0.000001, 6), "r2_g2_power", "by_reference_no_frames[3].p_replicated_when_the_two_rates_are_equal_percent[10]"),
    ((*_G2, 2, "by_undercall_rate", 1, "smallest_overcall_rate_percent_with_p_replicated_at_least_0.8"), lambda v: v - 1, "r2_g2_power", "by_reference_no_frames[2].by_undercall_rate[1].smallest_overcall_rate_percent_with_p_replicated_at_least_0.8"),
    ((*_G2, 4, "by_undercall_rate", 2, "smallest_overcall_rate_percent_with_p_replicated_at_least_0.5"), lambda v: v + 1, "r2_g2_power", "by_reference_no_frames[4].by_undercall_rate[2].smallest_overcall_rate_percent_with_p_replicated_at_least_0.5"),
    ((*_G2, 6, "fewest_overcalls_replicated_with_no_undercall"), lambda v: v + 1, "r2_g2_power", "by_reference_no_frames[6].fewest_overcalls_replicated_with_no_undercall"),
    ((*_G2, 7, "most_undercalls_still_replicated_when_every_reference_no_frame_is_overcalled"), lambda v: v + 1, "r2_g2_power", "by_reference_no_frames[7].most_undercalls_still_replicated"),
    ((*_G2, 8, "reference_yes_frames"), lambda v: v + 1, "r2_g2_power", "by_reference_no_frames[8].reference_yes_frames"),
]


def test_each_changed_value_is_reported_at_its_place_and_nothing_else_is(first: dict[str, Any]) -> None:
    assert len(MUTATIONS) < mod.MAX_SHOWN
    changed = copy.deepcopy(first)
    for path, change, _, _ in MUTATIONS:
        before = copy.deepcopy(_get_path(changed, path))
        _set(changed, path, change)
        assert _get_path(changed, path) != before, path
    got = mod.rederive(changed, _REPO)
    reported = [(d["block"], d["where"]) for d in got["differing"]]
    assert got["values_differing"] == len(reported) == len(set(reported))
    for _, _, block, piece in MUTATIONS:
        hits = [where for got_block, where in reported if got_block == block and piece in where]
        assert hits, piece
    # one change has consequences that are reported too: a sentence that its row's interval does
    # not give is also not the one the second route's band gives, and it moves two lists of runs
    consequences = {
        ("interval_at_the_bar", "active_manipulation.symmetric.rows[5].sentence, by the second route's own band"),
        ("interval_at_the_bar", "active_manipulation.symmetric.disagreeing_frames_by_sentence[passes; the interval is above the bar]"),
        ("interval_at_the_bar", "active_manipulation.symmetric.disagreeing_frames_by_sentence[passes; the interval does not exclude failure]"),
    }
    assert consequences <= set(reported)
    assert len(reported) == len(MUTATIONS) + len(consequences)
    by_block = Counter(block for _, _, block, _ in MUTATIONS) + Counter(block for block, _ in consequences)
    assert {name: b["values_differing"] for name, b in got["blocks"].items()} == {name: by_block[name] for name in got["blocks"]}
    # the first record itself was not touched
    assert json.loads((_REPO / mod.FIRST).read_bytes()) == first


def _get_path(record: Any, path: tuple[Any, ...]) -> Any:
    for key in path:
        record = record[key]
    return record


def test_structural_changes_are_reported(first: dict[str, Any], counts: dict[str, list[int]]) -> None:
    """A row removed, a row past what the allocation can place, a missing place, a sentence
    that follows from a changed interval: each is a difference, not a crash and not silence."""
    changed = copy.deepcopy(first)
    sweeps = changed["interval_at_the_bar"]["active_manipulation"]
    sweeps["symmetric"]["rows"].pop()  # this sweep now stops a frame before the others
    sweeps["only_first_rater_no_differs"]["rows"].append(dict(sweeps["only_first_rater_no_differs"]["rows"][-1], disagreeing_frames=34))
    del sweeps["only_first_rater_yes_differs"]["rows"][3]["interval"]
    changed["interval_at_the_bar"]["ternary_hand_count"] = {}
    ledger = mod.Ledger()
    mod.check_interval_block(ledger, changed["interval_at_the_bar"], counts)
    places = " | ".join(d["where"] for d in ledger.differing)
    assert "sweeps that stop before the allocation does stop at one count" in places
    assert "only_first_rater_no_differs: no row past the last count the allocation can place" in places
    assert "only_first_rater_yes_differs.rows[3].interval[0]" in places and "only_first_rater_yes_differs.rows[3].sentence" in places
    assert "ternary_hand_count: allocations named" in places
    assert "symmetric.disagreeing_frames_by_sentence[fails; the interval is below the bar]" in places

    ledger = mod.Ledger()
    g2 = copy.deepcopy(first["r2_g2_power"])
    del g2["by_reference_no_frames"][1]  # the first rater's hand margin is one of the first three; dropping one margin is seen if it is a marked one
    marked = {b["reference_no_frames"] for b in g2["by_reference_no_frames"]}
    g2["by_reference_no_frames"][0]["by_undercall_rate"][0]["p_replicated_by_overcall_rate_percent"] = {}
    mod.check_g2(ledger, g2, counts)
    places = " | ".join(d["where"] for d in ledger.differing)
    assert "keys are whole percentages" in places
    assert ("margins in rising order" in places) == (not {24, 33} <= marked)

    ledger = mod.Ledger()
    mod.check_ternary_tolerance(ledger, None, counts["hands_0_1_2"])
    assert len(ledger.differing) == ledger.compared["ternary_tolerance_exact"] == 10
    ledger = mod.Ledger()
    probability = copy.deepcopy(first["binary_interval_probability"])
    probability["curves"]["only_first_rater_no_differs"][-1] = {"expected_share_differing_percent": 40, "p_fails": 1.0, "p_passes_interval_above_the_bar": 0.0, "p_passes_interval_does_not_exclude_failure": 0.0}
    mod.check_binary_probability(ledger, probability, counts["active_no_yes"])
    assert [d["where"] for d in ledger.differing] == ["curves.only_first_rater_no_differs[20]: keys of a row whose rate exceeds one"]


def test_band_is_coarse_and_the_registered_function_is_not(first: dict[str, Any], counts: dict[str, list[int]]) -> None:
    """What each of the two interval checks can see. An interval end moved by a thousandth is
    inside its band; the registered function, run on that table, reports it."""
    rows = copy.deepcopy(first["interval_at_the_bar"]["active_manipulation"]["only_first_rater_no_differs"]["rows"][:3])
    rows[2]["interval"][0] = round(rows[2]["interval"][0] + 0.001, 4)
    block = {"active_manipulation": {"only_first_rater_no_differs": {"rows": rows}}}
    ledger = mod.Ledger()
    for d, row in enumerate(rows):
        table = mod.binary_table(counts["active_no_yes"], "only_first_rater_no_differs", d)
        assert table is not None
        for i, (low, _, high) in enumerate(mod.binary_exact_bands(table)):
            ledger.within("band", f"rows[{d}].interval[{i}]", row["interval"][i], low, high, 4)
    assert not ledger.differing
    got = mod.registered_on_every_table({"interval_at_the_bar": block}, _REPO, counts)
    assert (got["tables"], got["interval_ends_compared"], got["interval_ends_differing"]) == (3, 6, 1)
    assert got["differing"][0]["where"].endswith("only_first_rater_no_differs.rows[2].interval[0]")


def test_check_refuses_a_registered_block_run_on_other_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for rel in (*mod.REGISTERED_SOURCES, mod.PATH):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_REPO / rel, tmp_path / rel)
    assert mod.carried_forward(tmp_path) == json.loads((_REPO / mod.PATH).read_bytes())["registered_function_on_every_table"]
    source = tmp_path / mod.REGISTERED_SOURCES[1]
    source.write_text(source.read_text() + "\n# changed\n")
    assert mod.carried_forward(tmp_path) is None
    assert mod.main(["--root", str(tmp_path), "--check"]) == 1
    assert "holds no run of the registered function" in capsys.readouterr().err
    (tmp_path / mod.PATH).unlink()
    assert mod.carried_forward(tmp_path) is None
