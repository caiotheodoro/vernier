"""A second derivation of the second-rater design arithmetic in `docs/R2-POWER-DESIGN.json`.

    python3 scripts/r2_power_rederive.py [--check]

`scripts/r2_power.py` writes that record and `make check-r2-power` reproduces it with the same
code, which shows the file is what the code writes and not that the code is right. This script
imports none of `scripts/r2_power.py`, `scripts/r2_adjudication.py` or
`scripts/r2_conflicts.py`, and of the `vernier` package one function, in one place, named
below. It reads the committed record, works every number in it out again by
another route, and writes `docs/R2-POWER-REDERIVATION.json`: per block, how many values were
compared, by which route, and every value that differs. It exits 1 if one does.

The routes, block by block (the first derivation's in brackets):

- **category counts**: counted here from the first rater's primary file on the frames of
  `V2-R2-153`, as counts only [through `r2_adjudication.r1_counts`].
- **ternary_tolerance_exact**: every way d frames can leave the first rater's three hand counts
  and where each goes, six flows enumerated outright, for every d up to the first at which a
  relaxation over second-rater totals shows the bar out of reach for good [a derived range of
  the second rater's totals, up to the outer bound]. AC1 from integer counts by a closed form
  written here [exact fractions through `r2_adjudication.ac1`].
- **interval_at_the_bar**: the tables are built again from the wording of the allocations and
  the point estimates recomputed exactly. The registered interval is a Monte Carlo quantile, so
  no second route gives its digits; each end is held to a band it must lie in. For manipulation
  the band is from the exact bootstrap distribution (a resample is a count of differing frames
  and, given it, a binomial split of the rest), at the quantile level give or take five
  standard errors of 10000 resamples. For the hand count it is from a second Monte Carlo with
  another generator, another seed and a sample twice the registered one. A sentence is
  *confirmed* when the whole band is on one side of the bar and otherwise counted as turning
  on the resampling. A band has a width (the record prints the widest per task), so, beside it,
  the registered function itself (`vernier.estimation.agreement_ci._percentile_ci_from_pairs`,
  a Python loop over resamples) is run on every table and its ends compared to the printed
  digits [numpy over all resamples at once, held to that function on two tables by its test].
  That is the definition applied again, not a second route, and it takes minutes: the command
  runs it, and `--check` carries its count forward only while the three files it depends on
  have the digests recorded with it.
- **binary_interval_probability**: the probability that a resample falls below the bar from
  nested binomials in scipy, with the failing resamples found by an integer inequality [one
  trinomial in log-gamma floats, the bar by exact fractions]; the sum over tables in exact
  fractions from a recurrence [integer binomial weights].
- **r2_g2_power**: Fisher's two-sided p from scipy's hypergeometric distribution and the
  probability of the verdict from scipy's binomial, in floats [exact integers throughout]. A
  float within 1e-9 of 0.05, of a rounding boundary or of a threshold is refused, not rounded.

**What this is not.** It is the same arithmetic problem solved twice, by one program each
time; it is not a review by a person, and it does not show that the problem posed (the models
of how a second rater differs, the grid of rates) is the right one. The grid, the allocations
and the list of what is not computed are the record's own and are checked as given. No
second-rater label exists and every table is hypothetical. It reads no judge output and no
result file, writes no label and no verdict, and decides nothing.

**Machine independence.** Resampling draws are numpy's bounded integers. Comparisons with the
bar are integer arithmetic; a float is never compared within 1e-9 of a boundary.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from fractions import Fraction
from functools import lru_cache
from itertools import pairwise
from math import ceil, sqrt
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import binom, hypergeom

_ROOT = Path(__file__).resolve().parent.parent

SCHEMA = "vernier.r2_power_rederivation/1"
PATH = "docs/R2-POWER-REDERIVATION.json"
FIRST = "docs/R2-POWER-DESIGN.json"
LABELS = "data/labels/caio/primary.json"
MANIFEST = "data/membership/V2-R2-153.json"

BAR_NUM, BAR_DEN = 7, 10  # docs/PREREG-V2.md, R2-G1: AC1 at or above 0.70
BAR = BAR_NUM / BAR_DEN
ALPHA = 0.05  # docs/PREREG-V2.md, R2-G2: Fisher exact p below 0.05
GUARD = 1e-9
REGISTERED_B = 10_000  # src/vernier/estimation/agreement_ci.py; restated, not imported
LEVELS = (0.025, 0.975)
SIGMAS = 5.0
SECOND_B = 20_000
SECOND_SEED = 20261204
MAX_SHOWN = 40

Cell = tuple[int, int]
Table = dict[Cell, int]


class Boundary(ValueError):
    """A float sits where a last digit could decide a comparison."""


# --- the ledger of comparisons -------------------------------------------------------------------


class Ledger:
    """Every comparison of a committed value with the second derivation's, by block."""

    def __init__(self) -> None:
        self.compared: dict[str, int] = {}
        self.differing: list[dict[str, str]] = []

    def _note(self, block: str, path: str, committed: Any, second: Any, same: bool) -> None:
        self.compared[block] = self.compared.get(block, 0) + 1
        if not same:
            self.differing.append({"block": block, "where": path, "committed": repr(committed), "second_derivation": repr(second)})

    def same(self, block: str, path: str, committed: Any, second: Any) -> None:
        """Integers, strings and lists of them: equal or not."""
        self._note(block, path, committed, second, type(committed) is type(second) and committed == second)

    def rounded(self, block: str, path: str, committed: Any, second: Fraction, places: int) -> None:
        """A printed decimal against an exact value: within half a unit of the last place."""
        ok = _is_number(committed) and abs(Fraction(repr(float(committed))) - second) <= Fraction(1, 2 * 10**places)
        self._note(block, path, committed, float(second), ok)

    def near(self, block: str, path: str, committed: Any, second: float, places: int) -> None:
        """A printed decimal against a float: within half a unit of the last place and the guard."""
        ok = _is_number(committed) and abs(float(committed) - second) <= 0.5 * 10**-places + GUARD
        self._note(block, path, committed, second, ok)

    def within(self, block: str, path: str, committed: Any, low: float, high: float, places: int) -> None:
        """A Monte Carlo quantile against the band it must lie in."""
        slack = 0.5 * 10**-places + GUARD
        ok = _is_number(committed) and low - slack <= float(committed) <= high + slack
        self._note(block, path, committed, [low, high], ok)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _get(record: Any, *keys: Any) -> Any:
    """`record[k0][k1]...`, or None where the committed record has no such place."""
    for key in keys:
        if isinstance(record, dict) and key in record:
            record = record[key]
        elif isinstance(record, list) and isinstance(key, int) and 0 <= key < len(record):
            record = record[key]
        else:
            return None
    return record


# --- AC1, from integer counts ----------------------------------------------------------------------


def ac1_parts(agree: Any, n: int, pooled: list[Any]) -> tuple[Any, Any]:
    """Numerator and denominator of Gwet's AC1 for `agree` agreeing pairs of `n` and pooled
    category counts (both raters' answers together, 2n in all). With pi_c = pooled_c / 2n,
    chance agreement is p_e = sum pi_c (1 - pi_c) / (q - 1) = S / (4 n^2 (q - 1)) for
    S = sum pooled_c (2n - pooled_c), so AC1 = (agree/n - p_e) / (1 - p_e)
    = (4 n (q-1) agree - S) / (4 n^2 (q-1) - S). The denominator is positive for q >= 2."""
    q = len(pooled)
    s = sum(p * (2 * n - p) for p in pooled)
    return 4 * n * (q - 1) * agree - s, 4 * n * n * (q - 1) - s


def table_ac1(table: Table, q: int) -> Fraction:
    n = sum(table.values())
    agree = sum(v for (a, b), v in table.items() if a == b)
    pooled = [sum(v * ((a == c) + (b == c)) for (a, b), v in table.items()) for c in range(q)]
    num, den = ac1_parts(agree, n, pooled)
    return Fraction(num, den)


def _meets(num: Any, den: Any) -> Any:
    """AC1 >= 0.70 as an integer comparison (den > 0)."""
    return BAR_DEN * num >= BAR_NUM * den


# --- category counts -------------------------------------------------------------------------------


def first_rater_counts(root: Path) -> dict[str, list[int]]:
    """How many of the frames of V2-R2-153 the first rater gave each hand count and each
    manipulation answer. Counts only; no frame-level value leaves this function."""
    frames = [f["frame_id"] for f in json.loads((root / MANIFEST).read_bytes())]
    records = [r for r in json.loads((root / LABELS).read_bytes()) if r["frame_id"] in set(frames)]
    if len(set(frames)) != len(frames) or sorted(r["frame_id"] for r in records) != sorted(frames):
        raise ValueError("the first rater's primary file does not hold each frame of V2-R2-153 once")
    hands, manip = [0, 0, 0], [0, 0]
    for r in records:
        hands[int(r["hands_visible"])] += 1
        manip[1 if r["manipulation"] is True else 0] += r["manipulation"] in (True, False)
    if sum(hands) != len(frames) or sum(manip) != len(frames):
        raise ValueError("an answer of the first rater's is outside its categories")
    return {"hands_0_1_2": hands, "active_no_yes": manip}


# --- hand count: the tolerance ---------------------------------------------------------------------


@lru_cache(maxsize=4)
def ternary_bounds(counts: tuple[int, int, int]) -> dict[str, Any]:
    """For each number d of disagreeing frames, the least and greatest AC1 over every second
    rater. `relaxed`: over every second-rater total reachable by changing at most d answers
    (valid, not tight; all d). `exact`: over every set of six flows between hand counts that
    sums to d (tight; d up to the first at which the relaxation puts the bar out of reach)."""
    n = sum(counts)
    r = np.array(counts)
    s0, s1 = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
    keep = s0 + s1 <= n
    s = np.stack([s0[keep], s1[keep], n - s0[keep] - s1[keep]], axis=1)
    changed = n - np.minimum(s, r).sum(axis=1)  # fewest disagreeing frames that reach these totals
    spread = ((s + r) * (2 * n - s - r)).sum(axis=1)  # S of ac1_parts; AC1 falls as it rises
    relaxed: list[tuple[Fraction, Fraction]] = []
    for d in range(n + 1):
        reach = spread[changed <= d]
        relaxed.append((_ac1_from_spread(n - d, n, 3, int(reach.max())), _ac1_from_spread(n - d, n, 3, int(reach.min()))))
    out_of_reach = next(d for d in range(n + 1) if all(hi < Fraction(BAR_NUM, BAR_DEN) for _, hi in relaxed[d:]))
    exact: list[tuple[Fraction, Fraction]] = []
    for d in range(out_of_reach + 1):
        low: int | None = None
        high: int | None = None
        for o0 in range(min(d, counts[0]) + 1):
            for o1 in range(min(d - o0, counts[1]) + 1):
                o2 = d - o0 - o1
                if o2 > counts[2]:
                    continue
                a = np.arange(o0 + 1).reshape(-1, 1, 1)  # of the o0 leaving zero hands, those that go to one
                b = np.arange(o1 + 1).reshape(1, -1, 1)  # of the o1 leaving one hand, those that go to zero
                c = np.arange(o2 + 1).reshape(1, 1, -1)  # of the o2 leaving two hands, those that go to zero
                t0 = counts[0] - o0 + b + c
                t1 = counts[1] - o1 + a + (o2 - c)
                t2 = counts[2] - o2 + (o0 - a) + (o1 - b)
                value: np.ndarray = np.add.reduce([np.broadcast_to((counts[k] + t) * (2 * n - counts[k] - t), (o0 + 1, o1 + 1, o2 + 1)) for k, t in enumerate((t0, t1, t2))])
                low = int(value.min()) if low is None else min(low, int(value.min()))
                high = int(value.max()) if high is None else max(high, int(value.max()))
        assert low is not None and high is not None
        exact.append((_ac1_from_spread(n - d, n, 3, high), _ac1_from_spread(n - d, n, 3, low)))
    return {"relaxed": relaxed, "exact": exact, "out_of_reach": out_of_reach}


def _ac1_from_spread(agree: int, n: int, q: int, spread: int) -> Fraction:
    """`ac1_parts` with S = sum pooled_c (2n - pooled_c) already in hand. AC1 falls as S rises:
    d/dS of (K - S)/(M - S) is (K - M)/(M - S)^2 and K = 4n(q-1) agree is at most M."""
    return Fraction(4 * n * (q - 1) * agree - spread, 4 * n * n * (q - 1) - spread)


def _tolerance(bounds: list[tuple[Fraction, Fraction]]) -> tuple[int, int]:
    """(the most disagreeing frames at which, and at every fewer, every second rater meets the
    bar; the fewest from which none does). `bounds` must reach past the last d that can meet it."""
    bar = Fraction(BAR_NUM, BAR_DEN)
    every = next(d for d, (lo, _) in enumerate(bounds) if lo < bar) - 1
    none = max(d for d, (_, hi) in enumerate(bounds) if hi >= bar) + 1
    return every, none


def check_ternary_tolerance(ledger: Ledger, block: Any, counts: list[int]) -> dict[str, Any]:
    name = "ternary_tolerance_exact"
    n = sum(counts)
    bounds = ternary_bounds((counts[0], counts[1], counts[2]))
    every, none = _tolerance(bounds["exact"])
    outer = list(_tolerance(bounds["relaxed"]))
    ledger.same(name, "n", _get(block, "n"), n)
    ledger.same(name, "bar_met_by_every_answer_vector_up_to_disagreeing_frames", _get(block, "bar_met_by_every_answer_vector_up_to_disagreeing_frames"), every)
    ledger.same(name, "bar_met_by_no_answer_vector_from_disagreeing_frames", _get(block, "bar_met_by_no_answer_vector_from_disagreeing_frames"), none)
    ledger.same(name, "outer_bounds_were", _get(block, "outer_bounds_were"), outer)
    for i, d in enumerate((every, none)):
        ledger.rounded(name, f"raw_agreement_at_those[{i}]", _get(block, "raw_agreement_at_those", i), Fraction(n - d, n), 4)
        for j in range(2):
            ledger.rounded(name, f"ac1_range_at_those[{i}][{j}]", _get(block, "ac1_range_at_those", i, j), bounds["exact"][d][j], 4)
    return {
        "route": "six flows between the three hand counts enumerated for each count of disagreeing frames; AC1 from integer counts by a closed form",
        "flows_enumerated_up_to_disagreeing_frames": bounds["out_of_reach"],
        "beyond_that": f"a relaxation over the second rater's totals (those reachable by changing at most d answers) puts AC1 below the bar for every d from {bounds['out_of_reach']} to {n}",
    }


# --- the tables of the interval block, from the wording of the allocations --------------------------


def split_in_proportion(total: int, weights: list[int]) -> list[int]:
    """Largest remainder: each weight gets the whole part of its quota, and the frames left
    over go one each to the largest fractional parts, the lower index first on a tie."""
    quotas = [Fraction(total * w, sum(weights)) for w in weights]
    shares = [q.numerator // q.denominator for q in quotas]
    by_remainder = sorted(range(len(weights)), key=lambda i: (shares[i] - quotas[i], i))
    for i in by_remainder[: total - sum(shares)]:
        shares[i] += 1
    return shares


def binary_table(counts: list[int], model: str, d: int) -> Table | None:
    if model == "symmetric":
        from_no, from_yes = split_in_proportion(d, counts)
    elif model == "only_first_rater_yes_differs":
        from_no, from_yes = 0, d
    elif model == "only_first_rater_no_differs":
        from_no, from_yes = d, 0
    else:
        raise ValueError(model)
    if from_no > counts[0] or from_yes > counts[1]:
        return None
    return {(0, 0): counts[0] - from_no, (0, 1): from_no, (1, 0): from_yes, (1, 1): counts[1] - from_yes}


def ternary_table(counts: list[int], model: str, d: int) -> Table | None:
    if model not in ("uniform", "adjacent"):
        raise ValueError(model)
    leaving = split_in_proportion(d, counts)
    if any(x > c for x, c in zip(leaving, counts, strict=True)):
        return None
    table: Table = {(a, b): 0 for a in range(3) for b in range(3)}
    for a in range(3):
        table[(a, a)] = counts[a] - leaving[a]
        if model == "adjacent" and a in (0, 2):
            table[(a, 1)] += leaving[a]  # zero hands and two hands have one neighbour
        else:
            lower, higher = sorted(set(range(3)) - {a})
            table[(a, lower)] += leaving[a] // 2
            table[(a, higher)] += leaving[a] - leaving[a] // 2  # the odd frame to the higher count
    return table


# --- the bootstrap distribution of AC1 on a table ---------------------------------------------------


def _level_band(b_other: int | None) -> float:
    """Five standard errors of the share of resamples below a quantile, for the registered
    10000 resamples and, where the band is itself a Monte Carlo, for that sample too."""
    variance = LEVELS[0] * (1 - LEVELS[0]) * (1 / REGISTERED_B + (1 / b_other if b_other else 0))
    return SIGMAS * sqrt(variance)


def binary_exact_bands(table: Table) -> list[tuple[float, float, float]]:
    """For the 2.5% and 97.5% levels: (quantile at the level less the band, at the level, at the
    level plus the band) of the exact distribution of AC1 over resamples of the table's frames.
    A resample has m differing frames, Binomial(n, share differing), and of the n - m agreeing
    ones a are both-no, Binomial(n - m, share of the agreeing that are both-no). AC1 depends on
    (a, m) alone."""
    n = sum(table.values())
    differ = table[(0, 1)] + table[(1, 0)]
    m = np.arange(n + 1).reshape(-1, 1)
    a = np.arange(n + 1).reshape(1, -1)
    p_m = binom.pmf(m, n, differ / n)
    share_no = table[(0, 0)] / (n - differ) if differ < n else 0.5
    mass = np.where(a <= n - m, p_m * binom.pmf(a, np.maximum(n - m, 0), share_no), 0.0)
    num, den = ac1_parts(n - m, n, [2 * a + m, 2 * (n - m - a) + m])
    keep = (a <= n - m) & (mass > 0)
    values, weights = (num / den)[keep], mass[keep]
    if abs(float(weights.sum()) - 1.0) > GUARD:
        raise Boundary(f"the bootstrap mass sums to {float(weights.sum())!r}")
    order = np.argsort(values, kind="stable")
    values, cumulative = values[order], np.cumsum(weights[order])
    band = _level_band(None)

    def quantile(level: float) -> float:
        # the smallest value with at least `level` of the mass at or below it; a level that
        # the float sum cannot tell from a step of the distribution is moved off the step
        index = int(np.searchsorted(cumulative, min(max(level, 0.0), 1.0) - 1e-12, side="left"))
        return float(values[min(index, len(values) - 1)])

    return [(quantile(level - band), quantile(level), quantile(level + band)) for level in LEVELS]


def ternary_second_bands(table: Table, rng: np.random.Generator) -> list[tuple[float, float, float]]:
    """The same three quantiles from a second Monte Carlo: `SECOND_B` resamples of the frames
    by position, drawn as bounded integers from the generator passed in."""
    cells = [cell for cell in sorted(table) if table[cell]]
    code = np.repeat(np.arange(len(cells)), [table[cell] for cell in cells])
    n = int(code.size)
    drawn = code[rng.integers(0, n, size=(SECOND_B, n))]
    flat = (drawn + np.arange(SECOND_B).reshape(-1, 1) * len(cells)).ravel()
    per_cell = np.bincount(flat, minlength=SECOND_B * len(cells)).reshape(SECOND_B, len(cells))
    agree = per_cell[:, [i for i, (x, y) in enumerate(cells) if x == y]].sum(axis=1)
    pooled = [sum(per_cell[:, i] * ((x == c) + (y == c)) for i, (x, y) in enumerate(cells)) for c in range(3)]
    num, den = ac1_parts(agree, n, pooled)
    values = np.sort(num / den)
    band = _level_band(SECOND_B)

    def quantile(level: float) -> float:
        return float(values[min(max(ceil(level * SECOND_B) - 1, 0), SECOND_B - 1)])

    return [(quantile(level - band), quantile(level), quantile(level + band)) for level in LEVELS]


SENTENCES: tuple[str, ...] = (
    "passes; the interval is above the bar",
    "passes; the interval does not exclude failure",
    "fails; the interval reaches the bar",
    "fails; the interval is below the bar",
)


def sentence_of(point: Fraction, lo: float, hi: float) -> str:
    """The sentence docs/PREREG-V2.md gives a point estimate and an interval."""
    if abs(lo - BAR) < GUARD or abs(hi - BAR) < GUARD:
        raise Boundary("an interval end is on the bar")
    if point >= Fraction(BAR_NUM, BAR_DEN):
        return SENTENCES[1] if lo < BAR else SENTENCES[0]
    return SENTENCES[3] if hi < BAR else SENTENCES[2]


def _runs(values: list[int]) -> list[list[int]]:
    """Consecutive integers as [first, last] pairs."""
    runs: list[list[int]] = []
    for v in sorted(values):
        if runs and v == runs[-1][1] + 1:
            runs[-1][1] = v
        else:
            runs.append([v, v])
    return runs


def check_interval_block(ledger: Ledger, block: Any, counts: dict[str, list[int]]) -> dict[str, Any]:
    name = "interval_at_the_bar"
    rng = np.random.Generator(np.random.Philox(SECOND_SEED))
    confirmed = turning = rows_seen = 0
    stopped_by_choice: set[int] = set()
    furthest = {"active_manipulation": 0.0, "ternary_hand_count": 0.0}
    widest = {"active_manipulation": 0.0, "ternary_hand_count": 0.0}
    for task, key, q in (("active_manipulation", "active_no_yes", 2), ("ternary_hand_count", "hands_0_1_2", 3)):
        models = _get(block, task)
        ledger.same(name, f"{task}: allocations named", sorted(models) if isinstance(models, dict) else None, sorted(_get(block, "allocations", task) or []))
        for model in sorted(models) if isinstance(models, dict) else []:
            rows = _get(models, model, "rows") or []
            tables: list[Table] = []
            for d in range(len(rows) + 1):
                table = (binary_table if q == 2 else ternary_table)(counts[key], model, d)
                if table is None:
                    break
                tables.append(table)
            # a sweep ends where the allocation can place no more frames, or where the record chose to stop
            where = f"{task}.{model}"
            ledger.same(name, f"{where}: no row past the last count the allocation can place", len(rows), min(len(tables), len(rows)))
            if len(tables) > len(rows):
                stopped_by_choice.add(len(rows) - 1)
            by_sentence: dict[str, list[int]] = {s: [] for s in SENTENCES}
            for d, (row, table) in enumerate(zip(rows, tables, strict=False)):
                rows_seen += 1
                at = f"{where}.rows[{d}]"
                point = table_ac1(table, q)
                ledger.same(name, f"{at}.disagreeing_frames", _get(row, "disagreeing_frames"), d)
                ledger.rounded(name, f"{at}.ac1", _get(row, "ac1"), point, 4)
                bands = binary_exact_bands(table) if q == 2 else ternary_second_bands(table, rng)
                ends = [_get(row, "interval", 0), _get(row, "interval", 1)]
                for i, (low, middle, high) in enumerate(bands):
                    ledger.within(name, f"{at}.interval[{i}]", ends[i], low, high, 4)
                    widest[task] = max(widest[task], high - low)
                    if _is_number(ends[i]):
                        furthest[task] = max(furthest[task], abs(float(ends[i]) - middle))
                said = _get(row, "sentence")
                if all(_is_number(e) for e in ends):
                    ledger.same(name, f"{at}.sentence", said, sentence_of(point, float(ends[0]), float(ends[1])))
                else:
                    ledger.same(name, f"{at}.sentence", said, None)
                if said in by_sentence:
                    by_sentence[said].append(d)
                low, _, high = bands[0] if point >= Fraction(BAR_NUM, BAR_DEN) else bands[1]
                if high < BAR - GUARD or low > BAR + GUARD:
                    confirmed += 1
                    ledger.same(name, f"{at}.sentence, by the second route's own band", said, sentence_of(point, *([low, 1.0] if point >= Fraction(BAR_NUM, BAR_DEN) else [0.0, high])))
                else:
                    turning += 1
            for s in SENTENCES:
                ledger.same(name, f"{where}.disagreeing_frames_by_sentence[{s}]", _get(models, model, "disagreeing_frames_by_sentence", s), _runs(by_sentence[s]))
    ledger.same(name, "sweeps that stop before the allocation does stop at one count", len(stopped_by_choice), 1)
    return {
        "route": "tables rebuilt from the wording of the allocations; AC1 exact; each interval end held to a band around the same quantile of another computation of the bootstrap distribution",
        "band": f"the quantile level give or take {SIGMAS:g} standard errors of the share of {REGISTERED_B} resamples below a quantile (and of the second sample's, where there is one)",
        "active_manipulation": "the band is from the exact distribution: a binomial count of differing frames and a binomial split of the rest",
        "ternary_hand_count": f"the band is from a second Monte Carlo: {SECOND_B} resamples, numpy Philox, seed {SECOND_SEED}; not exact",
        "rows": rows_seen,
        "sweeps_not_ended_by_the_allocation_stop_at_disagreeing_frames": sorted(stopped_by_choice),
        "sentences_confirmed_with_the_whole_band_on_one_side_of_the_bar": confirmed,
        "sentences_that_turn_on_the_resampling": turning,
        "furthest_interval_end_from_the_second_routes_quantile": {task: _printed(value, 3) for task, value in furthest.items()},
        "widest_band": {task: _printed(value, 3) for task, value in widest.items()},
        "reading": "an interval end inside its band is what a correct interval looks like, and also what an interval wrong by less than the band's width looks like: this block's check is as fine as widest_band and no finer. A sentence counted as turning on the resampling has the bar inside the band, so another seed could give the other sentence",
    }


def _printed(value: float, places: int) -> float:
    scaled = value * 10**places
    if abs(abs(scaled - np.floor(scaled)) - 0.5) < 1e-6:
        raise Boundary(f"{value!r} is on a rounding boundary at {places} places")
    return float(round(value, places))


# --- manipulation: the probability of each sentence ------------------------------------------------


@lru_cache(maxsize=4)
def binary_kinds(counts: tuple[int, int]) -> np.ndarray:
    """kinds[d0, d1] for the table in which d0 of the first rater's no frames and d1 of the yes
    frames differ: 2 if its AC1 is below the bar; else 1 if more than 2.5% of all resamples of
    it are below the bar (the limit interval's lower end is below); else 0."""
    n0, n1 = counts
    n = n0 + n1
    # a resample with m differing frames and a both-no frames is below the bar when
    # 2n(3n - 10m) < 3(2a + m)(2n - 2a - m): AC1 < 7/10 with p_a = (n - m)/n and
    # p_e = (2a + m)(2n - 2a - m) / (2 n^2), cleared of denominators
    m = np.arange(n + 1).reshape(-1, 1)
    a = np.arange(n + 1).reshape(1, -1)
    below = (a <= n - m) & (2 * n * (3 * n - 10 * m) < 3 * (2 * a + m) * (2 * n - 2 * a - m))
    first, last = np.full(n + 1, 1), np.full(n + 1, 0)  # an empty run of a, where none is below
    for k in range(n + 1):
        hits = np.flatnonzero(below[k])
        if hits.size:
            if hits[-1] - hits[0] + 1 != hits.size:
                raise ValueError("the resamples below the bar are not one run of a")
            first[k], last[k] = hits[0], hits[-1]
    d0 = np.arange(n0 + 1).reshape(-1, 1, 1)
    d1 = np.arange(n1 + 1).reshape(1, -1, 1)
    differ = d0 + d1
    ms = np.arange(n + 1).reshape(1, 1, -1)
    rest = n - ms
    share_no = np.where(differ < n, (n0 - d0) / np.maximum(n - differ, 1), 0.5)
    inside = binom.cdf(last.reshape(1, 1, -1), rest, share_no) - binom.cdf(first.reshape(1, 1, -1) - 1, rest, share_no)
    p_below = (binom.pmf(ms, n, differ / n) * np.where(last >= first, inside, 0.0)).sum(axis=2)
    if np.any(np.abs(p_below - LEVELS[0]) < GUARD):
        raise Boundary("a table has 2.5% of its resamples below the bar to within the guard")
    num, den = ac1_parts(n - differ[..., 0], n, [2 * n0 - d0[..., 0] + d1[..., 0], 2 * n1 - d1[..., 0] + d0[..., 0]])
    return np.where(~_meets(num, den), 2, np.where(p_below > LEVELS[0], 1, 0))


def binomial_pmf_exact(n: int, p: Fraction) -> list[Fraction]:
    """Binomial(n, p) by the recurrence f(k+1) = f(k) (n-k)/(k+1) p/(1-p), exact."""
    if p == 1:
        return [Fraction(0)] * n + [Fraction(1)]
    out = [(1 - p) ** n]
    for k in range(n):
        out.append(out[-1] * Fraction(n - k, k + 1) * p / (1 - p))
    return out


def _model_rates(model: str, percent: int, n0: int, n1: int) -> tuple[Fraction, Fraction] | None:
    """(rate at which a first-rater-no frame differs, a first-rater-yes frame differs) giving an
    expected `percent` of all frames differing; None if a rate would exceed one."""
    n = n0 + n1
    if model == "symmetric":
        rates = Fraction(percent, 100), Fraction(percent, 100)
    elif model == "only_first_rater_yes_differs":
        rates = Fraction(0), Fraction(percent * n, 100 * n1)
    elif model == "only_first_rater_no_differs":
        rates = Fraction(percent * n, 100 * n0), Fraction(0)
    else:
        raise ValueError(model)
    return None if max(rates) > 1 else rates


PROBABILITY_KEYS: tuple[str, ...] = ("p_passes_interval_above_the_bar", "p_passes_interval_does_not_exclude_failure", "p_fails")


def check_binary_probability(ledger: Ledger, block: Any, counts: list[int]) -> dict[str, Any]:
    name = "binary_interval_probability"
    n0, n1 = counts
    kinds = binary_kinds((n0, n1))
    curves = _get(block, "curves")
    ledger.same(name, "models named", sorted(curves) if isinstance(curves, dict) else None, sorted(_get(block, "models") or []))
    for model in sorted(curves) if isinstance(curves, dict) else []:
        for i, row in enumerate(curves[model]):
            at = f"curves.{model}[{i}]"
            percent = _get(row, "expected_share_differing_percent")
            if not isinstance(percent, int) or isinstance(percent, bool) or not 0 <= percent <= 100:
                ledger.same(name, f"{at}.expected_share_differing_percent", percent, "a whole percentage")
                continue
            rates = _model_rates(model, percent, n0, n1)
            if rates is None:
                ledger.same(name, f"{at}: keys of a row whose rate exceeds one", sorted(row), ["expected_share_differing_percent", "why_absent"])
                continue
            ledger.same(name, f"{at}: keys", sorted(row), sorted(["expected_share_differing_percent", *PROBABILITY_KEYS]))
            w0, w1 = binomial_pmf_exact(n0, rates[0]), binomial_pmf_exact(n1, rates[1])
            mass = [Fraction(0)] * 3
            for d0 in range(n0 + 1):
                if w0[d0]:
                    inner = [Fraction(0)] * 3
                    for d1 in range(n1 + 1):
                        inner[int(kinds[d0, d1])] += w1[d1]
                    mass = [total + w0[d0] * part for total, part in zip(mass, inner, strict=True)]
            if sum(mass) != 1:
                raise ValueError("the probabilities of the three outcomes do not sum to one")
            for k, key in enumerate(PROBABILITY_KEYS):
                ledger.rounded(name, f"{at}.{key}", _get(row, key), mass[k], 6)
    return {
        "route": "per table, the share of resamples below the bar from nested binomials in scipy with the failing resamples found by an integer inequality; the sum over tables in exact fractions from a recurrence",
        "tables": int(kinds.size),
        "tables_by_outcome_above_caveat_fails": [int((kinds == k).sum()) for k in range(3)],
    }


# --- R2-G2: the probability of the verdict ---------------------------------------------------------


@lru_cache(maxsize=32)
def replicated_region(n_neg: int, n_pos: int) -> np.ndarray:
    """region[x, y]: x over-calls among n_neg reference-no frames and y under-calls among n_pos
    reference-yes frames have the over-call rate above the under-call rate and a two-sided
    Fisher p below 0.05. p is the hypergeometric mass of every x' with the same x + y that is
    no more likely than x, by scipy's pmf."""
    region = np.zeros((n_neg + 1, n_pos + 1), dtype=bool)
    for total in range(n_neg + n_pos + 1):
        xs = np.arange(max(0, total - n_pos), min(n_neg, total) + 1)
        pmf = hypergeom.pmf(xs, n_neg + n_pos, n_neg, total)
        ordered = np.sort(pmf)
        gaps = np.abs(np.diff(ordered)) / ordered[1:]
        if np.any((gaps > 1e-11) & (gaps < 1e-7)):
            raise Boundary("two tables are neither as likely as each other nor clearly not")
        p = np.array([pmf[pmf <= value * (1 + 1e-9)].sum() for value in pmf])
        if np.any(np.abs(p - ALPHA) < GUARD):
            raise Boundary("a Fisher p is within the guard of 0.05")
        ys = total - xs
        region[xs, ys] = (xs * n_pos > ys * n_neg) & (p < ALPHA)
    return region


def _power(region: np.ndarray, over_percent: Any, under_percent: Any) -> Any:
    """P(replicated) when each reference-no frame is over-called and each reference-yes frame
    under-called independently at the given rates: the binomial mass of the region."""
    n_neg, n_pos = region.shape[0] - 1, region.shape[1] - 1
    over = binom.pmf(np.arange(n_neg + 1), n_neg, np.asarray(over_percent).reshape(-1, 1) / 100)
    under = binom.pmf(np.arange(n_pos + 1), n_pos, np.asarray(under_percent).reshape(-1, 1) / 100)
    return over @ region.astype(float) @ under.T


def _first_reaching(curve: np.ndarray, level: float) -> int | None:
    if np.any(np.abs(curve - level) < GUARD):
        raise Boundary(f"a probability is within the guard of {level}")
    hits = np.flatnonzero(curve > level)
    return int(hits[0]) if hits.size else None


def _percent_keys(mapping: Any) -> list[int] | None:
    if not isinstance(mapping, dict) or not all(k.isdigit() and int(k) <= 100 for k in mapping):
        return None
    return [int(k) for k in mapping]


def check_g2(ledger: Ledger, block: Any, counts: dict[str, list[int]]) -> dict[str, Any]:
    name = "r2_g2_power"
    n = sum(counts["active_no_yes"])
    marked = {"active_manipulation": counts["active_no_yes"][0], "at_least_one_hand": counts["hands_0_1_2"][0]}
    ledger.same(name, "n", _get(block, "n"), n)
    ledger.same(name, "first_rater_reference_no_frames", _get(block, "first_rater_reference_no_frames"), marked)
    margins = _get(block, "by_reference_no_frames") or []
    listed = [_get(b, "reference_no_frames") for b in margins]
    ledger.same(name, "by_reference_no_frames: margins in rising order, the first rater's two among them", listed, sorted({*(x for x in listed if isinstance(x, int)), *marked.values()}))
    cells = 0
    for i, b in enumerate(margins):
        n_neg = _get(b, "reference_no_frames")
        at = f"by_reference_no_frames[{i}]"
        if not isinstance(n_neg, int) or isinstance(n_neg, bool) or not 0 < n_neg < n:
            ledger.same(name, f"{at}.reference_no_frames", n_neg, f"a count between 1 and {n - 1}")
            continue
        n_pos = n - n_neg
        ledger.same(name, f"{at}.reference_yes_frames", _get(b, "reference_yes_frames"), n_pos)
        region = replicated_region(n_neg, n_pos)
        alone = np.flatnonzero(region[:, 0])
        ledger.same(name, f"{at}.fewest_overcalls_replicated_with_no_undercall", _get(b, "fewest_overcalls_replicated_with_no_undercall"), int(alone[0]) if alone.size else None)
        every = np.flatnonzero(region[n_neg])
        ledger.same(name, f"{at}.most_undercalls_still_replicated_when_every_reference_no_frame_is_overcalled", _get(b, "most_undercalls_still_replicated_when_every_reference_no_frame_is_overcalled"), int(every[-1]) if every.size else None)
        equal = _get(b, "p_replicated_when_the_two_rates_are_equal_percent")
        rates = _percent_keys(equal)
        ledger.same(name, f"{at}.p_replicated_when_the_two_rates_are_equal_percent: keys are whole percentages", rates is not None and len(rates) > 0, True)
        for r in rates or []:
            cells += 1
            ledger.near(name, f"{at}.p_replicated_when_the_two_rates_are_equal_percent[{r}]", equal[str(r)], float(_power(region, [r], [r])[0, 0]), 6)
        for j, row in enumerate(_get(b, "by_undercall_rate") or []):
            under = _get(row, "undercall_rate_percent")
            there = f"{at}.by_undercall_rate[{j}]"
            if not isinstance(under, int) or isinstance(under, bool) or not 0 <= under <= 100:
                ledger.same(name, f"{there}.undercall_rate_percent", under, "a whole percentage")
                continue
            curve = _power(region, np.arange(101), [under])[:, 0]
            printed = _get(row, "p_replicated_by_overcall_rate_percent")
            overs = _percent_keys(printed)
            ledger.same(name, f"{there}.p_replicated_by_overcall_rate_percent: keys are whole percentages", overs is not None and len(overs) > 0, True)
            for o in overs or []:
                cells += 1
                ledger.near(name, f"{there}.p_replicated_by_overcall_rate_percent[{o}]", printed[str(o)], float(curve[o]), 4)
            for level in ("0.5", "0.8"):
                key = f"smallest_overcall_rate_percent_with_p_replicated_at_least_{level}"
                ledger.same(name, f"{there}.{key}", _get(row, key), _first_reaching(curve, float(level)))
    return {
        "route": "Fisher's two-sided p from scipy's hypergeometric pmf and the probability of the verdict from scipy's binomial pmf, in floats",
        "reference_margins": len(margins),
        "probabilities_compared": cells,
        "grid": "the margins and the rates are the record's; every probability on them is recomputed, and what the grid should be is not this script's to say",
    }


# --- the registered function on every table --------------------------------------------------------

REGISTERED_SOURCES: tuple[str, ...] = (FIRST, "src/vernier/estimation/agreement_ci.py", "src/vernier/agreement/core.py")
REGISTERED_SEED = 777  # src/vernier/estimation/agreement_ci.py AC1_BOOTSTRAP_SEED; checked against it when run


def _digests(root: Path) -> dict[str, str]:
    return {rel: hashlib.sha256((root / rel).read_bytes()).hexdigest() for rel in REGISTERED_SOURCES}


def registered_ends(table: Table, q: int) -> tuple[float, float]:
    """The registered interval of the table's frames laid out cell by cell: the function the
    registration names, called as it is. The one import from the `vernier` package."""
    sys.path.insert(0, str(_ROOT / "src"))
    from vernier.estimation import agreement_ci

    if (agreement_ci.AC1_BOOTSTRAP_B, agreement_ci.AC1_BOOTSTRAP_SEED) != (REGISTERED_B, REGISTERED_SEED):
        raise ValueError("the registered interval's resamples or seed are not the ones restated here")
    pairs: list[tuple[object, object]] = [cell for cell in sorted(table) for _ in range(table[cell])]
    got = agreement_ci._percentile_ci_from_pairs(pairs, tuple(range(q)), B=REGISTERED_B, seed=REGISTERED_SEED)
    return got.lo, got.hi


def registered_on_every_table(first: Any, root: Path, counts: dict[str, list[int]]) -> dict[str, Any]:
    """Every printed interval end against the registered function on the rebuilt table."""
    ledger = Ledger()
    tables = 0
    for task, key, q in (("active_manipulation", "active_no_yes", 2), ("ternary_hand_count", "hands_0_1_2", 3)):
        models = _get(first, "interval_at_the_bar", task)
        for model in sorted(models) if isinstance(models, dict) else []:
            for d, row in enumerate(_get(models, model, "rows") or []):
                table = (binary_table if q == 2 else ternary_table)(counts[key], model, d)
                if table is None:
                    break
                tables += 1
                for i, end in enumerate(registered_ends(table, q)):
                    ledger.near("registered", f"interval_at_the_bar.{task}.{model}.rows[{d}].interval[{i}]", _get(row, "interval", i), end, 4)
    return {
        "what": "vernier.estimation.agreement_ci._percentile_ci_from_pairs called on every table of interval_at_the_bar, and each of its ends compared with the printed one to four places",
        "standing": "the definition applied again by the registration's own code path, not a second route: it shows the first derivation's vectorised interval prints that function's digits on every table, and shares the function's errors if it has any",
        "tables": tables,
        "interval_ends_compared": ledger.compared.get("registered", 0),
        "interval_ends_differing": len(ledger.differing),
        "differing": ledger.differing[:MAX_SHOWN],
        "sha256_when_run": _digests(root),
    }


def carried_forward(root: Path) -> dict[str, Any] | None:
    """The committed record's registered-function block, if the files it depends on are the
    ones it was run on; None otherwise."""
    path = root / PATH
    if not path.is_file():
        return None
    block = _get(json.loads(path.read_bytes()), "registered_function_on_every_table")
    if not isinstance(block, dict) or block.get("sha256_when_run") != _digests(root):
        return None
    return block


# --- the record ------------------------------------------------------------------------------------


def rederive(first: Any, root: Path, registered: dict[str, Any] | None = None) -> dict[str, Any]:
    """Every number of the committed record `first` against the second derivation. `registered`
    is the block of `registered_on_every_table`, run or carried forward by the caller."""
    ledger = Ledger()
    counts = first_rater_counts(root)
    for key, value in counts.items():
        ledger.same("first_rater_category_counts", key, _get(first, "first_rater_category_counts", key), value)
    blocks = {
        "first_rater_category_counts": {"route": f"counted from {LABELS} on the frames of {MANIFEST}, as counts"},
        "ternary_tolerance_exact": check_ternary_tolerance(ledger, _get(first, "ternary_tolerance_exact"), counts["hands_0_1_2"]),
        "interval_at_the_bar": check_interval_block(ledger, _get(first, "interval_at_the_bar"), counts),
        "binary_interval_probability": check_binary_probability(ledger, _get(first, "binary_interval_probability"), counts["active_no_yes"]),
        "r2_g2_power": check_g2(ledger, _get(first, "r2_g2_power"), counts),
    }
    for name, block in blocks.items():
        block["values_compared"] = ledger.compared.get(name, 0)
        block["values_differing"] = sum(1 for d in ledger.differing if d["block"] == name)
    return {
        "schema": SCHEMA,
        "written_by": "scripts/r2_power_rederive.py",
        "decides": "nothing",
        "status": "second_derivation_of_design_arithmetic_on_hypothetical_second_raters",
        "not": "a result, an estimate or a review by a person: it is the arithmetic of docs/R2-POWER-DESIGN.json worked a second time by a program that shares no code with the first; no second-rater label exists and every table is hypothetical",
        "of": FIRST,
        "shares_with_the_first_derivation": "numpy and the Python standard library; the bar 0.70, alpha 0.05 and the interval's 10000 resamples, restated here from docs/PREREG-V2.md and src/vernier/estimation/agreement_ci.py; no function, no module of this repository",
        "reads": f"{FIRST}; {LABELS} and {MANIFEST} as category counts; no stored label of any model, no result file",
        "values_compared": sum(ledger.compared.values()),
        "values_differing": len(ledger.differing),
        "differing": ledger.differing[:MAX_SHOWN],
        "blocks": blocks,
        "registered_function_on_every_table": registered if registered is not None else {"standing": "not run"},
        "not_checked": [
            "the digits of the registered interval's ends by a second route: a second route gives a band, not the Monte Carlo draw. The digits are held to the registered function itself, which is the same route",
            "whether the models of how a second rater differs, the allocations and the grid are the right ones to have asked about",
            "the entries the first record lists under not_computed, which neither derivation computes",
            "the wording of the first record, beyond the four sentences and the names of its models",
        ],
    }


def render(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=_ROOT, help=argparse.SUPPRESS)
    parser.add_argument("--check", action="store_true", help=f"compare with the committed {PATH} instead of writing it")
    args = parser.parse_args(argv)
    first = json.loads((args.root / FIRST).read_bytes())
    path = args.root / PATH
    if args.check:
        registered = carried_forward(args.root)
        if registered is None:
            print(f"r2-power-rederive: {PATH} holds no run of the registered function on the present {', '.join(REGISTERED_SOURCES)}; rerun without --check (minutes)", file=sys.stderr)
            return 1
    else:
        registered = registered_on_every_table(first, args.root, first_rater_counts(args.root))
    record = rederive(first, args.root, registered)
    text = render(record)
    for d in [*record["differing"], *registered["differing"]]:
        print(f"r2-power-rederive: {d['block']}: {d['where']}: committed {d['committed']}, second derivation {d['second_derivation']}", file=sys.stderr)
    status = 1 if record["values_differing"] or registered["interval_ends_differing"] else 0
    summary = (
        f"{record['values_compared']} values of {FIRST} compared with a second derivation, {record['values_differing']} differ; "
        f"{registered['interval_ends_compared']} interval ends compared with the registered function, {registered['interval_ends_differing']} differ"
    )
    if args.check:
        if not path.is_file() or path.read_text() != text:
            print(f"r2-power-rederive: {PATH} is not what this command writes now; rerun without --check", file=sys.stderr)
            return 1
        print(f"{PATH} is what this command writes now: {summary}")
        return status
    path.write_text(text)
    print(f"wrote {PATH}: {summary}")
    return status


if __name__ == "__main__":
    sys.exit(main())
