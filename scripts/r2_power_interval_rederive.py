"""The registered bootstrap interval of `docs/R2-POWER-DESIGN.json`, derived a second time:
its printed digits by replaying the resampling stream in a generator written here, and its
place in the bootstrap's own law by a computation that uses no stream at all.

    python3 scripts/r2_power_interval_rederive.py [--check]

`scripts/r2_power_rederive.py` (D199) left one thing unchecked by a second route: the digits of
the interval ends in `interval_at_the_bar`. It held each end to a band (exact for manipulation,
a second Monte Carlo for the hand count) and to the registered function itself, which is the
first route again. This script closes what can be closed and says what cannot.

**What identifies the digits.** A printed end is a function of six things: the table, the order
in which its frames are laid out, the seed, the number of resamples, the generator's algorithm
and the percentile rule. None of them is a property of the data. A route that shares none of
the last five gives the bootstrap's law, in which the printed end is one draw: it cannot give
the digits, and no amount of computation changes that. A route that shares their
*specification* and none of their code gives the digits exactly. Both are here.

- **replay**: numpy's `default_rng(777).integers(0, n, size=n)`, called 10000 times, written
  out in Python integers from the published algorithms: SeedSequence's hash of the seed,
  PCG64 (a 128-bit linear congruential step, XSL-RR output), the 32-bit halves of each output
  taken low half first, Lemire's multiply-and-reject for the bound. `numpy.random` is not
  imported. Every table of the block has 153 frames, so one stream of 153 x 10000 indices
  serves all of them. AC1 of each resample is a ratio of two integers; the two order
  statistics at each end are found by exact comparison and interpolated as fractions (the
  rule of `numpy.percentile`: position `level x (B - 1)`). A printed end agrees when it is
  the exact end rounded to four places. The sentence is decided from the exact ends.
- **law**: the exact distribution of a resample's AC1 on each table: the n-fold convolution of
  one draw's contribution to (agreeing frames, pooled category counts), by a Fourier transform
  in floats; for manipulation also as exact fractions over the trinomial, and the two are
  compared. From it, with no stream: how probable each printed end is over seeds (an end in a
  tail of less than one in a thousand million is reported as differing), how wide the central
  band of an end is over seeds, and the probability over seeds of the sentence each table was
  given. The interpolated end lies between two neighbouring order statistics, so each
  probability is printed as a pair of bounds, one from each.

**What this is not.** Design arithmetic on hypothetical second raters, checked. No second-rater
label exists; every table is hypothetical. It reads `docs/R2-POWER-DESIGN.json` and nothing
else: no label, no judge output, no result file. It writes no label, no verdict and no
decision. It imports no module of this repository and nothing of `numpy.random`, `scipy` or
`vernier`.

**Machine independence.** The replay is integer arithmetic throughout. The law's floats are
printed to four or six places and refused within 1e-9 of a rounding boundary or of a threshold.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from fractions import Fraction
from functools import lru_cache
from math import exp, lgamma, log
from pathlib import Path
from typing import Any

import numpy as np

_ROOT = Path(__file__).resolve().parent.parent

SCHEMA = "vernier.r2_power_interval_rederivation/1"
PATH = "docs/R2-POWER-INTERVAL-REDERIVATION.json"
FIRST = "docs/R2-POWER-DESIGN.json"

BAR = Fraction(7, 10)  # docs/PREREG-V2.md, R2-G1: AC1 at or above 0.70
B = 10_000  # src/vernier/estimation/agreement_ci.py AC1_BOOTSTRAP_B; restated, not imported
SEED = 777  # AC1_BOOTSTRAP_SEED, likewise
LEVELS = (Fraction(25, 1000), Fraction(975, 1000))
PLACES = 4
HALF_UNIT = Fraction(1, 2 * 10**PLACES)
TAIL = 1e-9  # a printed end in a tail of the seed law smaller than this differs
SETTLED = 1e-6  # a sentence is settled when another seed prints another with less than this
GUARD = 1e-9
MAX_SHOWN = 40

SENTENCES: tuple[str, ...] = (
    "passes; the interval is above the bar",
    "passes; the interval does not exclude failure",
    "fails; the interval reaches the bar",
    "fails; the interval is below the bar",
)
TASKS: tuple[tuple[str, str, int], ...] = (("active_manipulation", "active_no_yes", 2), ("ternary_hand_count", "hands_0_1_2", 3))

Cell = tuple[int, int]
Table = dict[Cell, int]


class Boundary(ValueError):
    """A float sits where a last digit could decide what is printed."""


def _get(obj: Any, *path: Any) -> Any:
    for key in path:
        if isinstance(obj, dict) and key in obj:
            obj = obj[key]
        elif isinstance(obj, list) and isinstance(key, int) and 0 <= key < len(obj):
            obj = obj[key]
        else:
            return None
    return obj


# --- the generator, in Python integers --------------------------------------------------------------

_M32 = 0xFFFFFFFF
_M64 = 0xFFFFFFFFFFFFFFFF
_M128 = (1 << 128) - 1
_PCG_MULT = (2549297995355413924 << 64) | 4865540595714422341


def seed_words(seed: int, words: int = 8) -> list[int]:
    """numpy's SeedSequence(seed).generate_state(words, uint32) for a seed below 2**32: the
    seed hashed into a pool of four 32-bit words, each word mixed into every other, and the
    pool read out through a second hash."""
    if not 0 <= seed <= _M32:
        raise ValueError("a seed of one 32-bit word")
    const = 0x43B0D7E5

    def hashmix(value: int) -> int:
        nonlocal const
        value = (value ^ const) & _M32
        const = (const * 0x931E8875) & _M32
        value = (value * const) & _M32
        return value ^ (value >> 16)

    def mix(x: int, y: int) -> int:
        r = (0xCA01F9DD * x - 0x4973F715 * y) & _M32
        return r ^ (r >> 16)

    pool = [hashmix(seed if i == 0 else 0) for i in range(4)]
    for src in range(4):
        for dst in range(4):
            if src != dst:
                pool[dst] = mix(pool[dst], hashmix(pool[src]))
    out: list[int] = []
    const = 0x8B51F9DD
    for i in range(words):
        data = pool[i % 4] ^ const
        const = (const * 0x58F38DED) & _M32
        data = (data * const) & _M32
        out.append(data ^ (data >> 16))
    return out


class Pcg64:
    """PCG64 as numpy seeds and reads it: state and increment of 128 bits from eight seed words,
    one step per 64-bit output (XSL-RR), and 32-bit draws served low half first, the high half
    kept for the next call."""

    def __init__(self, seed: int) -> None:
        w = seed_words(seed)
        u = [w[2 * i] | (w[2 * i + 1] << 32) for i in range(4)]
        self.inc = ((((u[2] << 64) | u[3]) << 1) | 1) & _M128
        self.state = 0
        self._step()
        self.state = (self.state + ((u[0] << 64) | u[1])) & _M128
        self._step()
        self._half: int | None = None

    def _step(self) -> None:
        self.state = (self.state * _PCG_MULT + self.inc) & _M128

    def next64(self) -> int:
        self._step()
        x = ((self.state >> 64) ^ self.state) & _M64
        r = self.state >> 122
        return ((x >> r) | (x << (64 - r))) & _M64 if r else x

    def next32(self) -> int:
        if self._half is not None:
            half, self._half = self._half, None
            return half
        x = self.next64()
        self._half = x >> 32
        return x & _M32

    def below(self, n: int) -> int:
        """A draw from 0..n-1 for n below 2**32, by Lemire's method: the high word of a 32-bit
        draw times n, redrawn while the low word is under 2**32 mod n."""
        m = self.next32() * n
        low = m & _M32
        if low < n:
            threshold = (_M32 - (n - 1)) % n
            while low < threshold:
                m = self.next32() * n
                low = m & _M32
        return m >> 32


def draws_below(n: int, count: int, seed: int = SEED) -> list[int]:
    """The first `count` values numpy's default_rng(seed).integers(0, n, size=...) returns, in
    whatever calls they are asked for (the stream does not depend on how it is cut into
    arrays). For n from 2 to 2**32 - 1, where numpy takes the 32-bit path this replays."""
    if not 2 <= n <= _M32:
        raise ValueError("a bound from 2 to 2**32 - 1")
    draw = Pcg64(seed).below
    return [draw(n) for _ in range(count)]


@lru_cache(maxsize=4)
def resample_indices(n: int, resamples: int = B, seed: int = SEED) -> np.ndarray:
    """What `resamples` calls of numpy's default_rng(seed).integers(0, n, size=n) return, one
    row per call. The array has resamples x n entries: for the sizes of a table, not for a
    bound in the thousands of millions (`draws_below` takes those)."""
    indices = np.array(draws_below(n, resamples * n, seed), dtype=np.int64).reshape(resamples, n)
    indices.setflags(write=False)
    return indices


def stream_digest(indices: np.ndarray) -> str:
    return hashlib.sha256(indices.astype("<i8").tobytes()).hexdigest()


def counts_below(indices: np.ndarray, n: int) -> np.ndarray:
    """below[b, i]: how many of resample b's draws are frames 0..i-1."""
    rows = indices.shape[0]
    hist = np.zeros((rows, n + 1), dtype=np.int64)
    np.add.at(hist, (np.repeat(np.arange(rows), indices.shape[1]), indices.ravel() + 1), 1)
    return np.cumsum(hist, axis=1)


# --- the tables, from the wording of the allocations -------------------------------------------------


def largest_remainder(total: int, weights: list[int]) -> list[int]:
    whole = sum(weights)
    shares = [total * w // whole for w in weights]
    left = total - sum(shares)
    for i in sorted(range(len(weights)), key=lambda i: (-((total * weights[i]) % whole), i))[:left]:
        shares[i] += 1
    return shares


def build_table(counts: list[int], model: str, d: int) -> Table | None:
    """The hypothetical table with d disagreeing frames under a named allocation, or None when
    the allocation asks a category for more frames than it has."""
    q = len(counts)
    if q == 2:
        if model == "symmetric":
            leaving = largest_remainder(d, counts)
        elif model == "only_first_rater_yes_differs":
            leaving = [0, d]
        elif model == "only_first_rater_no_differs":
            leaving = [d, 0]
        else:
            raise ValueError(model)
    elif model in ("uniform", "adjacent"):
        leaving = largest_remainder(d, counts)
    else:
        raise ValueError(model)
    if any(x > c for x, c in zip(leaving, counts, strict=True)):
        return None
    table: Table = {}
    for a in range(q):
        table[(a, a)] = counts[a] - leaving[a]
        others = [k for k in range(q) if k != a]
        if q == 2 or (model == "adjacent" and a != 1):
            to = {1 - a if q == 2 else 1: leaving[a]}
        else:
            to = {others[0]: leaving[a] // 2, others[1]: leaving[a] - leaving[a] // 2}
        for k, moved in to.items():
            table[(a, k)] = table.get((a, k), 0) + moved
    return {cell: v for cell, v in sorted(table.items()) if v}


def ac1_parts(agree: Any, pooled: list[Any], n: int) -> tuple[Any, Any]:
    """Gwet's AC1 as numerator and denominator. With pooled_c the two raters' answers in
    category c (2n in all) and S = sum pooled_c (2n - pooled_c), chance agreement is
    S / (4 n^2 (q - 1)) and AC1 = (4 n (q - 1) agree - S) / (4 n^2 (q - 1) - S)."""
    q = len(pooled)
    s = sum(p * (2 * n - p) for p in pooled)
    return 4 * n * (q - 1) * agree - s, 4 * n * n * (q - 1) - s


def table_point(table: Table, q: int) -> Fraction:
    n = sum(table.values())
    num, den = ac1_parts(sum(v for (a, b), v in table.items() if a == b), [sum(v * ((a == c) + (b == c)) for (a, b), v in table.items()) for c in range(q)], n)
    return Fraction(int(num), int(den))


# --- replay: the exact ends ------------------------------------------------------------------------


def exact_ends(table: Table, q: int, below: np.ndarray) -> tuple[Fraction, Fraction]:
    """The percentile interval of the resamples in `below` (see `counts_below`) on the table's
    frames laid out cell by cell in sorted order, as exact fractions."""
    n = sum(table.values())
    resamples = below.shape[0]
    edges = np.cumsum([0, *table.values()])
    per_cell = {cell: below[:, edges[i + 1]] - below[:, edges[i]] for i, cell in enumerate(table)}
    agree = sum(c for (a, b), c in per_cell.items() if a == b)
    pooled = [sum(c * ((a == k) + (b == k)) for (a, b), c in per_cell.items()) for k in range(q)]
    num, den = ac1_parts(agree, pooled, n)
    pairs, multiplicity = np.unique(np.stack([np.broadcast_to(num, (resamples,)), den], axis=1), axis=0, return_counts=True)
    values = sorted((Fraction(int(a), int(b)), int(m)) for (a, b), m in zip(pairs, multiplicity, strict=True))

    def order_statistic(index: int) -> Fraction:
        seen = 0
        for value, m in values:
            seen += m
            if index < seen:
                return value
        raise IndexError(index)

    ends: list[Fraction] = []
    for level in LEVELS:
        position = level * (resamples - 1)
        j = position.numerator // position.denominator
        lower = order_statistic(j)
        upper = order_statistic(min(j + 1, resamples - 1))
        ends.append(lower + (position - j) * (upper - lower))
    return ends[0], ends[1]


def which_sentence(point: Fraction, lo: Fraction, hi: Fraction) -> str:
    if point >= BAR:
        return SENTENCES[1] if lo < BAR else SENTENCES[0]
    return SENTENCES[3] if hi < BAR else SENTENCES[2]


def printed_agrees(printed: Any, exact: Fraction) -> bool:
    """`printed` is `exact` rounded to four places. A tie (the exact value half way between two
    printed values) agrees with neither: the first derivation refuses to print one."""
    if isinstance(printed, bool) or not isinstance(printed, (int, float)):
        return False
    return abs(Fraction(str(printed)) - exact) < HALF_UNIT


# --- law: the distribution of a resample's AC1, with no stream ---------------------------------------


def resample_law(table: Table, q: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """(numerator, denominator, probability) of AC1 over every resample of the table's frames
    with replacement, and a measure of the transform's error. A resample is n independent draws
    of a cell; AC1 depends on the draws through the number that agree and the pooled counts of
    the first q - 1 categories, whose joint law is the n-fold convolution of one draw's."""
    n = sum(table.values())
    shape = (_fast_size(n + 1), *([_fast_size(2 * n + 1)] * (q - 1)))
    one = np.zeros(shape)
    for (a, b), v in table.items():
        one[(int(a == b), *(int(a == k) + int(b == k) for k in range(q - 1)))] += v / n
    mass = np.fft.irfftn(_power(np.fft.rfftn(one), n), s=shape, axes=tuple(range(q)))
    keep = mass > 1e-15
    at = np.nonzero(keep)
    last: np.ndarray = 2 * n - np.add.reduce(at[1:])
    inside = (at[0] <= n) & (last >= 0)
    kept = mass[keep]
    whole = float(mass.sum())
    error = float(np.abs(mass).sum() - kept.sum()) + float(kept[~inside].sum()) + abs(whole - 1.0)
    num, den = ac1_parts(at[0][inside], [*(g[inside] for g in at[1:]), last[inside]], n)
    return num, den, kept[inside], error


def _power(base: np.ndarray, exponent: int) -> np.ndarray:
    """`base` to a whole power, entry by entry, by squaring."""
    result: np.ndarray | None = None
    square = base.copy()
    while exponent:
        if exponent & 1:
            result = square.copy() if result is None else result * square
        exponent >>= 1
        if exponent:
            square *= square
    return np.ones_like(base) if result is None else result


def _fast_size(least: int) -> int:
    """The smallest length of at least `least` whose only prime factors are 2, 3 and 5: the
    convolution needs room for every count and the transform is fastest on such a length."""
    size = least
    while True:
        rest = size
        for prime in (2, 3, 5):
            while rest % prime == 0:
                rest //= prime
        if rest == 1:
            return size
        size += 1


def binary_law_exact(table: Table) -> tuple[dict[tuple[int, int], int], int]:
    """The same law for two categories in whole numbers, from the trinomial of (both no, both
    yes, differing): by (numerator, denominator) of AC1, how many of the n**n equally likely
    resamples have it; and n**n."""
    n = sum(table.values())
    shares = [table.get((0, 0), 0), table.get((1, 1), 0), table.get((0, 1), 0) + table.get((1, 0), 0)]
    factorial = [1]
    for k in range(1, n + 1):
        factorial.append(factorial[-1] * k)
    powers = [[s**k for k in range(n + 1)] for s in shares]
    law: dict[tuple[int, int], int] = {}
    for i in range(n + 1):
        for j in range(n + 1 - i):
            k = n - i - j
            weight = factorial[n] // (factorial[i] * factorial[j] * factorial[k]) * powers[0][i] * powers[1][j] * powers[2][k]
            if weight:
                key = ac1_parts(i + j, [2 * i + k, 2 * j + k], n)
                law[key] = law.get(key, 0) + weight
    return law, n**n


def _log_pmf(k: int, size: int, p: float) -> float:
    return lgamma(size + 1) - lgamma(k + 1) - lgamma(size - k + 1) + k * log(p) + (size - k) * log(1 - p)


def at_least(k: int, size: int, p: float) -> float:
    """P(Binomial(size, p) >= k), summed from the smaller side."""
    if k <= 0:
        return 1.0
    if k > size:
        return 0.0
    p = min(max(p, 0.0), 1.0)
    if p == 0.0:
        return 0.0
    if p == 1.0:
        return 1.0
    if k > size * p:
        return min(1.0, sum(exp(_log_pmf(i, size, p)) for i in range(k, size + 1) if _log_pmf(i, size, p) > -800))
    return max(0.0, 1.0 - sum(exp(_log_pmf(i, size, p)) for i in range(k) if _log_pmf(i, size, p) > -800))


def _share_with_tail(k: int, size: int, target: float) -> float:
    """The p at which P(Binomial(size, p) >= k) is `target`, by bisection."""
    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if at_least(k, size, mid) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _order_indices(level: Fraction, resamples: int) -> int:
    """The 1-based rank of the lower of the two order statistics an end is interpolated between."""
    position = level * (resamples - 1)
    return position.numerator // position.denominator + 1


def _round(value: float, places: int = PLACES) -> float:
    scaled = value * 10**places
    if abs(abs(scaled - np.floor(scaled)) - 0.5) < GUARD * 10**places:
        raise Boundary(f"{value!r} is on a rounding boundary at {places} places")
    return float(round(value, places))


class Law:
    """The law of one table's resampled AC1 and what it says of an end over seeds."""

    def __init__(self, table: Table, q: int, resamples: int = B) -> None:
        self.num, self.den, self.mass, self.error = resample_law(table, q)
        self.resamples = resamples
        order = np.argsort(self.num / self.den, kind="stable")
        self._sorted = (self.num / self.den)[order]
        self._cumulative = np.cumsum(self.mass[order])

    def share_below(self, x: Fraction, *, or_equal: bool = False) -> float:
        left = self.num * x.denominator
        right = self.den * x.numerator
        return float(self.mass[(left <= right) if or_equal else (left < right)].sum())

    def p_end_below(self, end: int, x: Fraction) -> tuple[float, float]:
        """Bounds on the probability over seeds that end `end` (0 lower, 1 upper) is below x:
        from the higher and from the lower of its two order statistics."""
        rank = _order_indices(LEVELS[end], self.resamples)
        p = self.share_below(x)
        return at_least(rank + 1, self.resamples, p), at_least(rank, self.resamples, p)

    def tails_of_printed(self, end: int, printed: Fraction) -> tuple[float, float]:
        """Lower bounds on P(the end rounds to the printed value or lower) and P(... or higher)."""
        rank = _order_indices(LEVELS[end], self.resamples)
        low = at_least(rank + 1, self.resamples, self.share_below(printed + HALF_UNIT, or_equal=True))
        high = 1.0 - at_least(rank, self.resamples, self.share_below(printed - HALF_UNIT))
        return low, high

    def band(self, end: int, shares: tuple[float, float]) -> float:
        """Width of the values between the two quantiles of the resample law at which the end's
        order statistics have a tail of SETTLED on either side."""
        lo = self._sorted[min(int(np.searchsorted(self._cumulative, shares[0])), self._sorted.size - 1)]
        hi = self._sorted[min(int(np.searchsorted(self._cumulative, shares[1])), self._sorted.size - 1)]
        return float(hi - lo)


def band_shares(resamples: int = B) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for level in LEVELS:
        rank = _order_indices(level, resamples)
        out.append((_share_with_tail(rank, resamples, SETTLED), _share_with_tail(rank + 1, resamples, 1 - SETTLED)))
    return out


# --- the record ------------------------------------------------------------------------------------


def _decided(value: float, threshold: float) -> bool:
    if abs(value - threshold) < min(GUARD, threshold / 10):
        raise Boundary(f"{value!r} is within the guard of {threshold}")
    return value >= threshold


def rederive(first: Any, *, law: bool = True) -> dict[str, Any]:
    """Every interval end, point estimate and sentence of `first`'s interval block against the
    replay; with `law`, every end and sentence against the bootstrap's law as well."""
    counts = {key: _get(first, "first_rater_category_counts", key) for _, key, _ in TASKS}
    sizes = {sum(c) for c in counts.values() if isinstance(c, list)}
    if len(sizes) != 1 or not all(isinstance(c, list) and all(isinstance(x, int) and x >= 0 for x in c) for c in counts.values()):
        raise ValueError(f"{FIRST}: first_rater_category_counts is not two lists of counts over one set of frames")
    n = sizes.pop()
    indices = resample_indices(n)
    below = counts_below(indices, n)
    shares = band_shares()
    differing: list[dict[str, str]] = []
    compared = {"interval_ends": 0, "point_estimates": 0, "sentences": 0, "runs_of_sentences": 0}
    outside: list[dict[str, str]] = []
    ties = 0
    by_task: dict[str, Any] = {}
    exact_against_transform = 0.0
    binary_tables = 0
    tables = 0

    def differ(kind: str, where: str, committed: Any, second: Any) -> None:
        compared[kind] += 1
        if committed != second:
            differing.append({"what": kind, "where": where, "committed": repr(committed), "replay": repr(second)})

    for task, key, q in TASKS:
        models = _get(first, "interval_at_the_bar", task)
        smallest_tail = 1.0
        widest = 0.0
        transform_error = 0.0
        settled = 0
        less_likely = 0
        open_rows: list[dict[str, Any]] = []
        task_tables = 0
        ends_in_law = 0
        for model in sorted(models) if isinstance(models, dict) else []:
            rows = _get(models, model, "rows") or []
            second_runs: dict[str, list[list[int]]] = {s: [] for s in SENTENCES}
            for d, row in enumerate(rows):
                where = f"interval_at_the_bar.{task}.{model}.rows[{d}]"
                table = build_table(counts[key], model, d)
                differ("point_estimates", f"{where}.disagreeing_frames", _get(row, "disagreeing_frames"), d if table is not None else "no such table under this allocation")
                if table is None:
                    continue
                tables += 1
                task_tables += 1
                point = table_point(table, q)
                ends = exact_ends(table, q, below)
                compared["point_estimates"] += 1
                if not printed_agrees(_get(row, "ac1"), point):
                    differing.append({"what": "point_estimates", "where": f"{where}.ac1", "committed": repr(_get(row, "ac1")), "replay": str(point)})
                for i, end in enumerate(ends):
                    compared["interval_ends"] += 1
                    scaled = end * 10**PLACES
                    ties += scaled - scaled.numerator // scaled.denominator == Fraction(1, 2)
                    if not printed_agrees(_get(row, "interval", i), end):
                        differing.append({"what": "interval_ends", "where": f"{where}.interval[{i}]", "committed": repr(_get(row, "interval", i)), "replay": f"{float(end):.10f}"})
                said = which_sentence(point, *ends)
                differ("sentences", f"{where}.sentence", _get(row, "sentence"), said)
                runs = second_runs[said]
                if runs and runs[-1][1] == d - 1:
                    runs[-1][1] = d
                else:
                    runs.append([d, d])
                if not law:
                    continue
                the_law = Law(table, q)
                transform_error = max(transform_error, the_law.error)
                if q == 2:
                    binary_tables += 1
                    exact, whole = binary_law_exact(table)
                    exact_below = float(Fraction(sum(v for (a, b), v in exact.items() if a * BAR.denominator < b * BAR.numerator), whole))
                    exact_against_transform = max(exact_against_transform, abs(exact_below - the_law.share_below(BAR)))
                for i in range(2):
                    printed = _get(row, "interval", i)
                    if isinstance(printed, bool) or not isinstance(printed, (int, float)):
                        outside.append({"where": f"{where}.interval[{i}]", "committed": repr(printed), "law": "not a number"})
                        continue
                    ends_in_law += 1
                    tail = min(the_law.tails_of_printed(i, Fraction(str(printed))))
                    smallest_tail = min(smallest_tail, tail)
                    if not _decided(tail, TAIL):
                        outside.append({"where": f"{where}.interval[{i}]", "committed": repr(printed), "law": f"in a tail of the seed law of at most {tail:.1e}"})
                    widest = max(widest, the_law.band(i, shares[i]))
                passing = point >= BAR
                low, high = the_law.p_end_below(0 if passing else 1, BAR)
                first_of_pair = said in (SENTENCES[1], SENTENCES[3])  # the sentence printed when the end is below the bar
                p_printed = (low, high) if first_of_pair else (1 - high, 1 - low)
                if _decided(p_printed[0], 1 - SETTLED):
                    settled += 1
                else:
                    if not _decided(p_printed[1], 0.5):
                        less_likely += 1
                    open_rows.append({"model": model, "disagreeing_frames": d, "sentence_at_the_registered_seed": said, "probability_of_it_over_seeds_between": [_round(p_printed[0], 6), _round(p_printed[1], 6)]})
            for s in SENTENCES:
                differ("runs_of_sentences", f"interval_at_the_bar.{task}.{model}.disagreeing_frames_by_sentence[{s}]", _get(models, model, "disagreeing_frames_by_sentence", s), second_runs[s])
        if law:
            if transform_error > GUARD:
                raise Boundary(f"{task}: the transform's error is {transform_error!r}")
            by_task[task] = {
                "tables": task_tables,
                "interval_ends_compared": ends_in_law,
                "smallest_tail_of_a_printed_end_over_seeds": _round(smallest_tail),
                "widest_band_of_an_end_over_seeds": _round(widest),
                "sentences_another_seed_changes_with_probability_below_one_in_a_million": settled,
                "sentences_that_turn_on_the_seed": len(open_rows),
                "of_those_the_registered_seed_printed_the_less_likely_one": less_likely,
                "rows_that_turn_on_the_seed": open_rows,
            }
    if law and exact_against_transform > GUARD:
        raise Boundary(f"the exact trinomial and the transform differ by {exact_against_transform!r}")
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "written_by": "scripts/r2_power_interval_rederive.py",
        "decides": "nothing",
        "status": "second_derivation_of_the_registered_interval_on_hypothetical_second_raters",
        "not": "a result, an estimate, a verdict or a review by a person: every table is hypothetical and no second-rater label exists; this is the arithmetic of one block of docs/R2-POWER-DESIGN.json worked again",
        "of": f"{FIRST}: interval_at_the_bar",
        "reads": f"{FIRST} and nothing else; the first rater's category counts are taken from it as docs/R2-POWER-REDERIVATION.json checked them, not counted again; no label, no judge output, no result file",
        "imports": "numpy for integer arrays, sorting and one Fourier transform; the Python standard library; nothing of numpy.random, scipy, vernier or this repository's scripts",
        "identifiability": {
            "what_fixes_the_digits": "the table, the order its frames are laid out in, the seed, the number of resamples, the generator's algorithm and the percentile rule",
            "by_a_route_that_shares_the_specification_of_all_six_and_no_code": "identified exactly: the replay block",
            "by_a_route_that_shares_none_of_the_last_five": "not identified, and not identifiable: such a route gives the law of the end over seeds, in which the printed end is one draw. The law block says how wide that law is and where each printed end lies in it",
            "what_the_replay_still_shares": "the published description of numpy's generator (SeedSequence, PCG64, 32-bit halves low first, Lemire's bound), the layout of a table's frames cell by cell in sorted order, and the rule of numpy.percentile. An error in the description itself, as against its code, would be shared; the test compares the replayed stream with numpy's own",
            "the_layout_is_not_registered": "docs/PREREG-V2.md fixes the function and its seed, not the order of frames; the real study's frames come in the labels' order, and a hypothetical table has none. Resamples are exchangeable in the frames, so another order has the law of another seed: the law block's seed probabilities are also the probabilities over orders",
        },
        "replay": {
            "route": "numpy's default_rng(777).integers(0, n, size=n), 10000 times, replayed in Python integers; AC1 of each resample as a ratio of integers; order statistics by exact comparison; the percentile rule in fractions; a printed end agrees when it is the exact end rounded to four places",
            "frames": n,
            "resamples": B,
            "seed": SEED,
            "indices_drawn": int(indices.size),
            "sha256_of_the_indices_as_little_endian_int64": stream_digest(indices),
            "tables": tables,
            "compared": compared,
            "values_compared": sum(compared.values()),
            "values_differing": len(differing),
            "differing": differing[:MAX_SHOWN],
            "exact_ends_half_way_between_two_printed_values": ties,
        },
        "not_checked": [
            "whether the allocations are the right hypothetical second raters; they are the first record's and are rebuilt from its wording",
            "the first rater's category counts, read from the first record (docs/R2-POWER-REDERIVATION.json counts them from the labels)",
            "the other blocks of the first record, which docs/R2-POWER-REDERIVATION.json derives a second time",
            "the probability of each sentence for the hand count over a model of how raters differ, which the first record lists under not_computed: the law here is over seeds on one table, not over tables",
            "numpy's generator against anything but its published description and, in the test, its own output",
        ],
    }
    if law:
        record["law"] = {
            "route": "per table, the exact distribution of a resample's AC1 as the n-fold convolution of one draw (Fourier transform, floats); an end's order statistics are binomial in the share of that distribution below a value. No stream, no seed",
            "pairs_of_bounds": "an interpolated end lies between two neighbouring order statistics; each probability is bounded from each",
            "a_printed_end_differs_when_its_tail_over_seeds_is_below": TAIL,
            "interval_ends_outside": len(outside),
            "outside": outside[:MAX_SHOWN],
            "band": f"between the values at which an end's order statistics have a tail of {SETTLED} on either side",
            "manipulation_tables_also_by_exact_fractions": binary_tables,
            "exact_fractions_and_transform_agree_within": GUARD,
            "transform_error_is_below": GUARD,
            "by_task": by_task,
            "reading": "smallest_tail is how far into a tail the least likely printed end lies: with hundreds of ends a tail of a few in a thousand is expected, and a wrong generator or a wrong percentile rule that still drew from the bootstrap would pass this block and fail the replay. widest_band is how far another seed, or another order of the frames, moves an end; a sentence that turns on the seed is a property of the registered interval at 10000 resamples, not an error in either derivation",
        }
    return record


def render(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=_ROOT, help=argparse.SUPPRESS)
    parser.add_argument("--check", action="store_true", help=f"compare with the committed {PATH} instead of writing it (minutes: the law is computed again)")
    parser.add_argument("--replay-only", action="store_true", help="with --check: compute the replay alone (seconds) and compare everything but the law block")
    args = parser.parse_args(argv)
    if args.replay_only and not args.check:
        parser.error("--replay-only is a way of checking; the record is written whole")
    path = args.root / PATH
    first = json.loads((args.root / FIRST).read_bytes())
    if args.replay_only:
        record = rederive(first, law=False)
        committed = json.loads(path.read_bytes()) if path.is_file() else {}
        replay = record["replay"]
        for d in replay["differing"]:
            print(f"r2-power-interval-rederive: {d['where']}: committed {d['committed']}, replay {d['replay']}", file=sys.stderr)
        if not isinstance(committed, dict) or {k: v for k, v in committed.items() if k != "law"} != record:
            print(f"r2-power-interval-rederive: {PATH}, its law block aside, is not what this command writes now; rerun without --check", file=sys.stderr)
            return 1
        print(f"{PATH}, its law block aside, is what this command writes now: {replay['values_compared']} values of {FIRST} ({replay['compared']['interval_ends']} interval ends) compared with the replay, {replay['values_differing']} differ; the law was not computed again")
        return 1 if replay["values_differing"] else 0
    record = rederive(first)
    text = render(record)
    replay, law = record["replay"], record["law"]
    for d in replay["differing"]:
        print(f"r2-power-interval-rederive: {d['where']}: committed {d['committed']}, replay {d['replay']}", file=sys.stderr)
    for d in law["outside"]:
        print(f"r2-power-interval-rederive: {d['where']}: committed {d['committed']}, {d['law']}", file=sys.stderr)
    status = 1 if replay["values_differing"] or law["interval_ends_outside"] else 0
    summary = (
        f"{replay['values_compared']} values of {FIRST} ({replay['compared']['interval_ends']} interval ends) compared with the replay, "
        f"{replay['values_differing']} differ; {law['interval_ends_outside']} ends outside the bootstrap's law"
    )
    if args.check:
        if not path.is_file() or path.read_text() != text:
            print(f"r2-power-interval-rederive: {PATH} is not what this command writes now; rerun without --check", file=sys.stderr)
            return 1
        print(f"{PATH} is what this command writes now: {summary}")
        return status
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    print(f"wrote {PATH}: {summary}")
    return status


if __name__ == "__main__":
    sys.exit(main())
