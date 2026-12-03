"""Design arithmetic for the second-rater study beyond the point estimate of R2-G1: what
`docs/R2-ADJUDICATION-DESIGN.json` lists under `not_computed` and can be worked out with no
second-rater label and no judge output. `docs/R2-ADJUDICATION.md` is the reading.

    python3 scripts/r2_power.py [--check]

It writes `docs/R2-POWER-DESIGN.json`, four blocks:

- **ternary_tolerance_exact**: the hand-count tolerance of R2-G1 as tight bounds, by
  enumeration of every second-rater answer vector with a given number of disagreeing frames.
- **interval_at_the_bar**: the registered 95% percentile bootstrap interval of AC1
  (`src/vernier/estimation/agreement_ci.py`: B = 10000, seed 777) on hypothetical tables with a
  given number of disagreeing frames, and which of the registration's sentences each would get:
  passing, or passing "with an interval that does not exclude failure".
- **binary_interval_probability**: for manipulation, the probability of each of those outcomes
  when frames differ at a given rate, with the bootstrap taken in its limit of infinitely many
  resamples. Exact integer arithmetic outside the limit's own floating point, which is guarded.
- **r2_g2_power**: for the registered verdict of R2-G2 (over-call rate above under-call rate and
  a two-sided Fisher exact p below 0.05), the probability of *replicated* on a grid of
  hypothetical over-call and under-call rates and of reference margins. Exact integers.

**What this is not.** No second-rater label exists; every table here is hypothetical. It reads
the first rater's committed labels as category counts through one function of
`scripts/r2_adjudication.py`, and no judge output, no stored label and no result file: the
rates of R2-G2's grid are a grid, and the rates measured against the first rater are
deliberately not on it. `docs/PREREG-V2.md` registers no directional prediction and this adds
none. It changes no threshold, statistic or sample size.

**Machine independence.** Resampling indices come from numpy's bounded integers, which are
integer arithmetic. Every comparison with the bar is made in exact arithmetic or, where a
float is compared, refused if it lies within 1e-9 of the boundary; every printed float is
refused if it lies that close to a rounding boundary. The command fails rather than write a
digit that could differ on another machine.
"""

from __future__ import annotations

import argparse
import sys
from fractions import Fraction
from math import comb, lgamma
from pathlib import Path
from typing import Any

import numpy as np

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

import r2_adjudication as adj  # noqa: E402
import r2_conflicts as conflicts  # noqa: E402

from vernier.estimation.agreement_ci import AC1_BOOTSTRAP_B, AC1_BOOTSTRAP_SEED  # noqa: E402

SCHEMA = "vernier.r2_power_design/1"
PATH = "docs/R2-POWER-DESIGN.json"
BAR = adj.BAR
BAR_F = float(BAR)
GUARD = 1e-9
MAX_DISAGREEING = 60
ALPHA = Fraction(1, 20)  # docs/PREREG-V2.md, R2-G2: Fisher exact p below 0.05

Cell = tuple[int, int]
Table = dict[Cell, int]


class Boundary(ValueError):
    """A float sits on a boundary a last digit could move it across."""


def _r(value: float, places: int = 4) -> float:
    scaled = value * 10**places
    if abs(abs(scaled - np.floor(scaled)) - 0.5) < 1e-6:
        raise Boundary(f"{value!r} is on a rounding boundary at {places} places")
    return float(round(value, places))


def _below(value: float, bound: float) -> bool:
    if abs(value - bound) < GUARD:
        raise Boundary(f"{value!r} is within {GUARD} of {bound}")
    return value < bound


# --- tables --------------------------------------------------------------------------------------


def table_ac1(table: Table, q: int) -> Fraction:
    n = sum(table.values())
    agree = sum(count for (a, b), count in table.items() if a == b)
    pooled = [sum(count for (a, b), count in table.items() if a == c) + sum(count for (a, b), count in table.items() if b == c) for c in range(q)]
    return adj.ac1(agree, n, pooled)


def _apportion(total: int, weights: list[int]) -> list[int]:
    """`total` split in proportion to `weights` by largest remainder, ties to the lower index."""
    whole = sum(weights)
    base = [total * w // whole for w in weights]
    order = sorted(range(len(weights)), key=lambda i: (-(total * weights[i] % whole), i))
    for i in order[: total - sum(base)]:
        base[i] += 1
    return base


BINARY_ALLOCATION: dict[str, str] = {
    "symmetric": "the disagreeing frames are split between the first rater's no and yes frames in proportion to their counts (largest remainder)",
    "only_first_rater_yes_differs": "every disagreeing frame is one the first rater answered yes",
    "only_first_rater_no_differs": "every disagreeing frame is one the first rater answered no",
}
TERNARY_ALLOCATION: dict[str, str] = {
    "uniform": "the disagreeing frames are split between the first rater's three hand counts in proportion (largest remainder); each count's share goes half to each other count, the odd frame to the higher",
    "adjacent": "the same split; a frame moves one hand count up or down, from one hand half each way, the odd frame to two hands",
}


def binary_table(counts: list[int], model: str, d: int) -> Table | None:
    n0, n1 = counts
    if model == "symmetric":
        d0, d1 = _apportion(d, [n0, n1])
    elif model == "only_first_rater_yes_differs":
        d0, d1 = 0, d
    else:
        d0, d1 = d, 0
    if d0 > n0 or d1 > n1:
        return None
    return {(0, 0): n0 - d0, (0, 1): d0, (1, 0): d1, (1, 1): n1 - d1}


def ternary_table(counts: list[int], model: str, d: int) -> Table | None:
    out = _apportion(d, counts)
    if any(o > c for o, c in zip(out, counts, strict=True)):
        return None
    table: Table = {(c, c): counts[c] - out[c] for c in range(3)}
    for c in range(3):
        low, high = [k for k in range(3) if k != c]
        if model == "adjacent" and c != 1:
            split = {1: out[c]}
        else:
            split = {low: out[c] // 2, high: out[c] - out[c] // 2}
        for k, moved in split.items():
            table[(c, k)] = table.get((c, k), 0) + moved
    return table


# --- the registered interval, vectorised ----------------------------------------------------------


def registered_interval(table: Table, q: int, *, B: int = AC1_BOOTSTRAP_B, seed: int = AC1_BOOTSTRAP_SEED) -> tuple[float, float]:
    """`vernier.estimation.agreement_ci._percentile_ci_from_pairs` on the pairs of `table` laid
    out cell by cell in sorted order: the same generator, the same draws (numpy's bounded
    integers consume the stream alike in one call of B rows and in B calls), AC1 by row."""
    cells = sorted(cell for cell, count in table.items() if count)
    code = np.repeat(np.arange(len(cells)), [table[cell] for cell in cells])
    n = int(code.size)
    rng = np.random.default_rng(seed)
    drawn = code[rng.integers(0, n, size=(B, n))]
    counts = np.stack([(drawn == k).sum(axis=1) for k in range(len(cells))], axis=1).astype(float)
    agree = counts[:, [i for i, (a, b) in enumerate(cells) if a == b]].sum(axis=1) / n
    p_e = np.zeros(B)
    for c in range(q):
        pooled = sum(counts[:, i] * ((a == c) + (b == c)) for i, (a, b) in enumerate(cells)) / (2 * n)
        p_e = p_e + pooled * (1 - pooled)
    p_e = p_e / (q - 1)
    values = np.where(p_e >= 1.0, 1.0, (agree - p_e) / np.where(p_e >= 1.0, 1.0, 1 - p_e))
    lo, hi = np.percentile(values, [2.5, 97.5])
    return float(lo), float(hi)


SENTENCES: tuple[str, ...] = (
    "passes; the interval is above the bar",
    "passes; the interval does not exclude failure",
    "fails; the interval reaches the bar",
    "fails; the interval is below the bar",
)


def sentence(point: Fraction, lo: float, hi: float) -> str:
    if point >= BAR:
        return SENTENCES[1] if _below(lo, BAR_F) else SENTENCES[0]
    return SENTENCES[3] if _below(hi, BAR_F) else SENTENCES[2]


def _runs(values: list[int]) -> list[list[int]]:
    runs: list[list[int]] = []
    for v in values:
        if runs and v == runs[-1][1] + 1:
            runs[-1][1] = v
        else:
            runs.append([v, v])
    return runs


def interval_sweep(counts: list[int], q: int, model: str) -> dict[str, Any]:
    build = binary_table if q == 2 else ternary_table
    rows: list[dict[str, Any]] = []
    for d in range(MAX_DISAGREEING + 1):
        table = build(counts, model, d)
        if table is None:
            break
        point = table_ac1(table, q)
        lo, hi = registered_interval(table, q)
        rows.append({"disagreeing_frames": d, "ac1": adj._f(point), "interval": [_r(lo), _r(hi)], "sentence": sentence(point, lo, hi)})
    return {
        "disagreeing_frames_by_sentence": {s: _runs([r["disagreeing_frames"] for r in rows if r["sentence"] == s]) for s in SENTENCES},
        "rows": rows,
    }


# --- manipulation: the bootstrap in its limit, and the probability of each sentence ----------------


def _trinomial_log_coefficients(n: int) -> np.ndarray:
    """log n!/(i! j! (n-i-j)!) for i + j <= n; -inf elsewhere."""
    lg = np.array([lgamma(k + 1) for k in range(n + 1)])
    i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
    rest = n - i - j
    return np.where(rest >= 0, lg[n] - lg[i] - lg[j] - lg[np.clip(rest, 0, n)], -np.inf)


def binary_limit_p_below(counts: list[int]) -> dict[tuple[int, int], float]:
    """For every table (d0 of the first rater's no frames and d1 of the yes frames differ): the
    probability, over resamples of the 153 frames with replacement, that the resample's AC1 is
    below the bar. A resample is a trinomial draw of (both no, both yes, differ); AC1 depends on
    nothing else. Which resamples meet the bar is decided in exact arithmetic."""
    n0, n1 = counts
    n = n0 + n1
    meets = np.zeros((n + 1, n + 1), dtype=bool)
    for a in range(n + 1):
        for b in range(n + 1 - a):
            m = n - a - b
            meets[a, b] = adj.ac1(a + b, n, [2 * a + m, 2 * b + m]) >= BAR
    log_coefficient = _trinomial_log_coefficients(n)
    i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
    rest = np.clip(n - i - j, 0, n)
    result: dict[tuple[int, int], float] = {}
    with np.errstate(divide="ignore", invalid="ignore"):
        for d0 in range(n0 + 1):
            for d1 in range(n1 + 1):
                shares = [(n0 - d0) / n, (n1 - d1) / n, (d0 + d1) / n]
                log_p = log_coefficient.copy()
                for power, share in zip((i, j, rest), shares, strict=True):
                    log_p = log_p + np.where(power == 0, 0.0, power * np.log(share) if share > 0 else -np.inf)
                mass = np.exp(log_p)
                total = float(mass.sum())
                if abs(total - 1.0) > 1e-9:
                    raise Boundary(f"trinomial mass sums to {total!r}")
                result[(d0, d1)] = float(mass[~meets].sum())
    return result


def binary_interval_probability(counts: list[int], below: dict[tuple[int, int], float], model: str) -> list[dict[str, Any]]:
    """By expected share of differing frames: the probability that the point estimate meets the
    bar and the limit interval's lower end is above it, meets it with the lower end below, or
    does not meet it. The sum over tables is exact integer arithmetic, as `binary_curve`'s is."""
    n0, n1 = counts
    n = n0 + n1
    kind: dict[tuple[int, int], int] = {}
    for (d0, d1), p in below.items():
        if adj.ac1(n - d0 - d1, n, [2 * n0 - d0 + d1, 2 * n1 - d1 + d0]) < BAR:
            kind[(d0, d1)] = 2
        else:
            kind[(d0, d1)] = 1 if not _below(p, 0.025) else 0
    rows: list[dict[str, Any]] = []
    for percent in adj.RATES_PERCENT:
        if model == "symmetric":
            (p0, q0), (p1, q1) = (percent, 100), (percent, 100)
        elif model == "only_first_rater_yes_differs":
            (p0, q0), (p1, q1) = (0, 1), (percent * n, 100 * n1)
        else:
            (p0, q0), (p1, q1) = (percent * n, 100 * n0), (0, 1)
        if p0 > q0 or p1 > q1:
            rows.append({"expected_share_differing_percent": percent, "why_absent": "the rate exceeds one on the frames that can differ"})
            continue
        w0, w1 = adj._binomial_weights(n0, p0, q0), adj._binomial_weights(n1, p1, q1)
        mass = [0, 0, 0]
        for (d0, d1), k in kind.items():
            mass[k] += w0[d0] * w1[d1]
        whole = q0**n0 * q1**n1
        rows.append(
            {
                "expected_share_differing_percent": percent,
                "p_passes_interval_above_the_bar": adj._f(Fraction(mass[0], whole), 6),
                "p_passes_interval_does_not_exclude_failure": adj._f(Fraction(mass[1], whole), 6),
                "p_fails": adj._f(Fraction(mass[2], whole), 6),
            }
        )
    return rows


# --- hand count: tight tolerance -------------------------------------------------------------------


def ternary_tolerance_exact(counts: list[int]) -> dict[str, Any]:
    """Tight bounds on AC1 for exactly d disagreeing frames, over every second-rater answer
    vector, for every d the outer bounds leave open. For d fixed, raw agreement is fixed and AC1
    falls as chance agreement rises, so the bounds are at the extreme pooled counts; those are
    enumerated over how many frames leave each of the first rater's hand counts and where they go."""
    n = sum(counts)
    outer = adj.ternary_tolerance(counts)
    last = outer["bar_met_by_no_answer_vector_from_disagreeing_frames"]
    lo: dict[int, Fraction] = {}
    hi: dict[int, Fraction] = {}
    c0, c1, _c2 = counts
    for d in range(last + 1):
        t_min: int | None = None
        t_max: int | None = None
        for o0 in range(min(d, counts[0]) + 1):
            for o1 in range(min(d - o0, counts[1]) + 1):
                o2 = d - o0 - o1
                if o2 > counts[2]:
                    continue
                # into category 0 come t frames (from 1 and 2); category 1 gains x0 from 0 and o2 - x2 from 2
                for t in range(o1 + o2 + 1):
                    s0 = c0 - o0 + t
                    s1_values = np.arange(c1 - o1 + o2 - min(o2, t), c1 - o1 + o2 + o0 - max(0, t - o1) + 1)
                    p0 = counts[0] + s0
                    p1 = counts[1] + s1_values
                    p2 = counts[2] + (n - s0 - s1_values)
                    total = p0 * (2 * n - p0) + p1 * (2 * n - p1) + p2 * (2 * n - p2)
                    low, high = int(total.min()), int(total.max())
                    t_min = low if t_min is None else min(t_min, low)
                    t_max = high if t_max is None else max(t_max, high)
        assert t_min is not None and t_max is not None
        p_a = Fraction(n - d, n)
        pe_min, pe_max = Fraction(t_min, 8 * n * n), Fraction(t_max, 8 * n * n)
        lo[d], hi[d] = (p_a - pe_max) / (1 - pe_max), (p_a - pe_min) / (1 - pe_min)
    certain = max(d for d in range(last + 1) if all(lo[e] >= BAR for e in range(d + 1)))
    possible = max(d for d in range(last + 1) if hi[d] >= BAR)
    return {
        "method": "exact over every answer vector, for every count of disagreeing frames up to the outer bound's",
        "n": n,
        "bar_met_by_every_answer_vector_up_to_disagreeing_frames": certain,
        "bar_met_by_no_answer_vector_from_disagreeing_frames": possible + 1,
        "raw_agreement_at_those": [adj._f(Fraction(n - certain, n)), adj._f(Fraction(n - possible - 1, n))],
        "ac1_range_at_those": [[adj._f(lo[certain]), adj._f(hi[certain])], [adj._f(lo[possible + 1]), adj._f(hi[possible + 1])]],
        "outer_bounds_were": [outer["bar_met_by_every_answer_vector_up_to_disagreeing_frames"], last],
    }


# --- R2-G2: the probability of the verdict "replicated" --------------------------------------------


def fisher_two_sided(x: int, n_neg: int, y: int, n_pos: int) -> Fraction:
    """Two-sided Fisher exact p of [[x, n_neg - x], [y, n_pos - y]]: the mass of every table
    with the same margins that is no more likely than the one observed. Exact."""
    t = x + y
    weights = {k: comb(n_neg, k) * comb(n_pos, t - k) for k in range(max(0, t - n_pos), min(n_neg, t) + 1)}
    return Fraction(sum(w for w in weights.values() if w <= weights[x]), sum(weights.values()))


def replicated_region(n_neg: int, n_pos: int) -> list[list[bool]]:
    """region[x][y]: x over-calls of n_neg and y under-calls of n_pos get *replicated*: the
    over-call rate is above the under-call rate and the Fisher p is below 0.05."""
    region = [[False] * (n_pos + 1) for _ in range(n_neg + 1)]
    for t in range(n_neg + n_pos + 1):
        support = range(max(0, t - n_pos), min(n_neg, t) + 1)
        weights = {k: comb(n_neg, k) * comb(n_pos, t - k) for k in support}
        whole = sum(weights.values())
        ordered = sorted(weights.values())
        cumulative: dict[int, int] = {}
        running = 0
        for w in ordered:
            running += w
            cumulative[w] = running  # the last write for a tied weight is the sum through all ties
        for x in support:
            y = t - x
            if x * n_pos > y * n_neg and cumulative[weights[x]] * ALPHA.denominator < whole * ALPHA.numerator:
                region[x][y] = True
    return region


OVERCALL_PERCENT: tuple[int, ...] = (5, 10, 15, 20, 25, 30, 40, 50, 60)
UNDERCALL_PERCENT: tuple[int, ...] = (0, 2, 5, 10, 20)
EQUAL_PERCENT: tuple[int, ...] = (2, 5, 10, 20, 50)
NEGATIVES: tuple[int, ...] = (5, 10, 15, 20, 30, 40, 50, 60)


def g2_power(n: int, n_neg: int) -> dict[str, Any]:
    n_pos = n - n_neg
    region = replicated_region(n_neg, n_pos)
    over = {o: adj._binomial_weights(n_neg, o, 100) for o in range(101)}
    whole = 100**n

    def by_x(u: int) -> list[int]:
        w = adj._binomial_weights(n_pos, u, 100)
        return [sum(w[y] for y in range(n_pos + 1) if region[x][y]) for x in range(n_neg + 1)]

    def power(o: int, inner: list[int]) -> Fraction:
        return Fraction(sum(over[o][x] * inner[x] for x in range(n_neg + 1)), whole)

    rows: list[dict[str, Any]] = []
    for u in UNDERCALL_PERCENT:
        inner = by_x(u)
        curve = {o: power(o, inner) for o in range(101)}
        rows.append(
            {
                "undercall_rate_percent": u,
                "p_replicated_by_overcall_rate_percent": {str(o): adj._f(curve[o]) for o in OVERCALL_PERCENT},
                "smallest_overcall_rate_percent_with_p_replicated_at_least_0.5": next((o for o in range(101) if curve[o] >= Fraction(1, 2)), None),
                "smallest_overcall_rate_percent_with_p_replicated_at_least_0.8": next((o for o in range(101) if curve[o] >= Fraction(4, 5)), None),
            }
        )
    return {
        "reference_no_frames": n_neg,
        "reference_yes_frames": n_pos,
        "fewest_overcalls_replicated_with_no_undercall": next((x for x in range(n_neg + 1) if region[x][0]), None),
        "most_undercalls_still_replicated_when_every_reference_no_frame_is_overcalled": max((y for y in range(n_pos + 1) if region[n_neg][y]), default=None),
        "p_replicated_when_the_two_rates_are_equal_percent": {str(r): adj._f(power(r, by_x(r)), 6) for r in EQUAL_PERCENT},
        "by_undercall_rate": rows,
    }


# --- the record ------------------------------------------------------------------------------------


def record(root: Path) -> dict[str, Any]:
    counts = adj.r1_counts(root)
    hands, manip = counts["ternary_hand_count"], counts["active_manipulation"]
    n = sum(manip)
    below = binary_limit_p_below(manip)
    margins = {"active_manipulation": manip[0], "at_least_one_hand": hands[0]}
    negatives = sorted({*NEGATIVES, *margins.values()})
    return {
        "schema": SCHEMA,
        "written_by": "scripts/r2_power.py",
        "decides": "nothing",
        "status": "design_arithmetic_on_hypothetical_second_raters",
        "not": "an estimate, a prediction or a result: no second-rater label exists, every table is hypothetical, and docs/PREREG-V2.md registers no directional prediction",
        "reads": "category counts of data/labels/caio/primary.json on V2-R2-153 (scripts/r2_adjudication.py r1_counts); no stored label of any model, no result file, no frame-level record",
        "first_rater_category_counts": {"hands_0_1_2": hands, "active_no_yes": manip},
        "ternary_tolerance_exact": ternary_tolerance_exact(hands),
        "interval_at_the_bar": {
            "what": "the registered 95% percentile bootstrap interval of AC1 on one hypothetical table per count of disagreeing frames, and the sentence docs/PREREG-V2.md gives the pair of point estimate and interval",
            "interval": f"vernier.estimation.agreement_ci: B = {AC1_BOOTSTRAP_B}, seed {AC1_BOOTSTRAP_SEED}, percentile; frames laid out cell by cell",
            "limits": "one table per count under each allocation, not a distribution over tables; the interval's ends move with the order of the frames by the Monte Carlo error of the resampling, so an edge of a band is good to about a frame; the real pair of raters gives one table and it need not be any of these",
            "allocations": {"active_manipulation": BINARY_ALLOCATION, "ternary_hand_count": TERNARY_ALLOCATION},
            "active_manipulation": {model: interval_sweep(manip, 2, model) for model in BINARY_ALLOCATION},
            "ternary_hand_count": {model: interval_sweep(hands, 3, model) for model in TERNARY_ALLOCATION},
        },
        "binary_interval_probability": {
            "what": "active manipulation: by expected share of differing frames under the models of docs/R2-ADJUDICATION-DESIGN.json, the probability of each outcome of point estimate and interval",
            "interval": "the percentile bootstrap in its limit: the interval's lower end is below the bar when more than 2.5% of all resamples of the 153 frames have AC1 below 0.70. The registered interval is 10000 resamples of that distribution and can differ at the edge",
            "models": adj.BINARY_MODELS,
            "curves": {model: binary_interval_probability(manip, below, model) for model in adj.BINARY_MODELS},
        },
        "r2_g2_power": {
            "what": "the probability of the verdict replicated (over-call rate above under-call rate, two-sided Fisher exact p below 0.05) when each reference-no frame is over-called and each reference-yes frame under-called independently at the given rates",
            "n": n,
            "rates": "a grid. No rate here was measured; the rates against the first rater are in data/cluster_posthoc.json and are not read",
            "reference_margin": "how many of the 153 frames the reference answers no (manipulation) or zero hands (at least one hand). Against the second rater alone it is the second rater's count and is unknown; the first rater's counts are marked",
            "first_rater_reference_no_frames": margins,
            "limits": "frames are taken as independent, which the registration's Fisher test also assumes and the clustering of frames within workers does not grant; the per-corpus tables carry no verdict and are not sized here; the verdict against consensus gold has the same arithmetic at the consensus margin",
            "by_reference_no_frames": [g2_power(n, k) for k in negatives],
        },
        "not_computed": [
            "the probability of each sentence for the ternary hand count: the limit of the bootstrap is not a small enumeration there, and a nested simulation of the registered interval was not run",
            "M-V2's interval width at 120 gold frames per arm: it needs stored labels paired with gold, which this script does not read; docs/DESIGN-V2.md holds the sizing the registration was written from",
            "any model of why two raters differ: frame difficulty, a rubric rule read two ways, rule 12 linking the two answers",
            "R2-G1's per-corpus and per-batch intervals, which carry no threshold",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=_ROOT, help=argparse.SUPPRESS)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    text = conflicts.render(record(args.root))
    path = args.root / PATH
    if args.check:
        if not path.is_file() or path.read_text() != text:
            print(f"r2-power: {PATH} is not what this command writes now; rerun without --check", file=sys.stderr)
            return 1
        print(f"{PATH} is what this command writes now")
        return 0
    path.write_text(text)
    print(f"wrote {PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
