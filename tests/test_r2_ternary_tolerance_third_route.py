"""The ternary tolerance of `docs/R2-POWER-DESIGN.json`, worked a third time.

`docs/DECISIONS.md` D202. The twelfth verifier rederived the R2-G2 block by a route of its own
and left the others on D199's second derivation. This file takes one more block,
`ternary_tolerance_exact`, by a route that imports no script of this repository and no numpy or
scipy: every 3 x 3 table with the first rater's hand counts as its rows and a given count of
off-diagonal frames is enumerated by its six off-diagonal cells, and Gwet's AC1 is held in
integers. With n frames, t of them on the diagonal and S the sum over categories of the squared
sum of the two raters' totals,

    AC1 = (8 n t - 4 n^2 + S) / (4 n^2 + S),

from p_a = t / n and p_e = (1 / (q - 1)) * sum pi_k (1 - pi_k) with q = 3 and pi_k the mean of
the two raters' shares. No second-rater label exists; every table here is hypothetical, and this
decides nothing.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from fractions import Fraction
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
DESIGN = json.loads((_REPO / "docs/R2-POWER-DESIGN.json").read_text())
BLOCK = DESIGN["ternary_tolerance_exact"]
BAR = Fraction(7, 10)  # docs/PREREG-V2.md, R2-G1


def _first_rater_hand_counts() -> list[int]:
    labels = {row["frame_id"]: row for row in json.loads((_REPO / "data/labels/caio/primary.json").read_text())}
    counts = [0, 0, 0]
    for member in json.loads((_REPO / "data/membership/V2-R2-153.json").read_text()):
        counts[labels[member["frame_id"]]["hands_visible"]] += 1
    return counts


A = _first_rater_hand_counts()
N = sum(A)


def _second_rater_totals(d: int) -> Iterator[tuple[int, int, int]]:
    """The second rater's totals in every table with rows `A` and exactly `d` frames off the diagonal."""
    for f01 in range(min(d, A[0]) + 1):
        for f02 in range(min(d - f01, A[0] - f01) + 1):
            for f10 in range(min(d - f01 - f02, A[1]) + 1):
                for f12 in range(min(d - f01 - f02 - f10, A[1] - f10) + 1):
                    rest = d - f01 - f02 - f10 - f12
                    if rest > A[2]:
                        continue
                    for f20 in range(rest + 1):
                        f21 = rest - f20
                        yield (A[0] - f01 - f02 + f10 + f20, A[1] - f10 - f12 + f01 + f21, A[2] - rest + f02 + f12)


def _s(b: tuple[int, int, int]) -> int:
    return sum((a + x) ** 2 for a, x in zip(A, b, strict=True))


def _ac1(d: int, s: int) -> Fraction:
    return Fraction(8 * N * (N - d) - 4 * N * N + s, 4 * N * N + s)


def _range(d: int) -> tuple[Fraction, Fraction]:
    values = {_s(b) for b in _second_rater_totals(d)}
    return _ac1(d, min(values)), _ac1(d, max(values))


def test_the_closed_form_is_ac1_as_defined_on_a_small_table() -> None:
    """The integer form against the definition, written out, on tables small enough to read."""
    global A, N  # noqa: PLW0603
    kept = (A, N)
    try:
        A, N = [2, 1, 3], 6
        for d in range(4):
            for f01 in range(3):
                for f12 in range(2):
                    for f20 in range(4):
                        if f01 + f12 + f20 != d:
                            continue
                        table = [[2 - f01, f01, 0], [0, 1 - f12, f12], [f20, 0, 3 - f20]]
                        b = tuple(sum(row[k] for row in table) for k in range(3))
                        pa = Fraction(sum(table[k][k] for k in range(3)), N)
                        pi = [Fraction(A[k] + b[k], 2 * N) for k in range(3)]
                        pe = sum(p * (1 - p) for p in pi) / 2
                        assert _ac1(d, _s(b)) == (pa - pe) / (1 - pe)  # type: ignore[arg-type]
    finally:
        A, N = kept


def test_the_first_raters_hand_counts_are_the_records() -> None:
    assert DESIGN["first_rater_category_counts"]["hands_0_1_2"] == A
    assert BLOCK["n"] == N


def test_every_answer_vector_meets_the_bar_up_to_the_records_count_and_not_one_frame_further() -> None:
    last_all = BLOCK["bar_met_by_every_answer_vector_up_to_disagreeing_frames"]
    low, high = _range(last_all)
    assert low >= BAR
    assert [round(float(low), 4), round(float(high), 4)] == BLOCK["ac1_range_at_those"][0]
    assert round((N - last_all) / N, 4) == BLOCK["raw_agreement_at_those"][0]
    # Fewer disagreeing frames: for fixed totals AC1 rises with the diagonal, and the totals reachable with
    # fewer changes are among those reachable with `last_all` (move a frame out and back), so the lowest AC1
    # at any smaller count is above the lowest here. One frame further, a table below the bar exists.
    assert any(_ac1(last_all + 1, _s(b)) < BAR for b in _second_rater_totals(last_all + 1))


def test_no_answer_vector_meets_the_bar_from_the_records_count_and_one_does_a_frame_before() -> None:
    first_none = BLOCK["bar_met_by_no_answer_vector_from_disagreeing_frames"]
    low, high = _range(first_none)
    assert high < BAR
    assert [round(float(low), 4), round(float(high), 4)] == BLOCK["ac1_range_at_those"][1]
    assert round((N - first_none) / N, 4) == BLOCK["raw_agreement_at_those"][1]
    assert any(_ac1(first_none - 1, _s(b)) >= BAR for b in _second_rater_totals(first_none - 1))
    # Every larger count, without enumerating its tables. A second rater who differs on d frames has totals
    # that need at most d changed answers, and for those totals AC1 is at most its value with the largest S
    # among them and d frames off the diagonal. Below the bar at that bound is below it for every table.
    most: dict[int, int] = {}
    for b0 in range(N + 1):
        for b1 in range(N - b0 + 1):
            totals = (b0, b1, N - b0 - b1)
            needs = sum(max(0, a - x) for a, x in zip(A, totals, strict=True))
            most[needs] = max(most.get(needs, 0), _s(totals))
    bound = 0
    for d in range(N + 1):
        bound = max(bound, most.get(d, 0))
        if d == first_none:
            assert _ac1(d, bound) == high  # the bound is attained where the tables were enumerated
        if d >= first_none:
            assert _ac1(d, bound) < BAR
