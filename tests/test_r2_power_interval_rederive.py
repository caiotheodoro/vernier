"""The second derivation of the registered bootstrap interval on the hypothetical tables of
`docs/R2-POWER-DESIGN.json` (`scripts/r2_power_interval_rederive.py`,
`docs/R2-POWER-INTERVAL-REDERIVATION.json`): that the script shares no code with the first
derivation or with numpy's generator, that the generator written in it gives numpy's stream,
that its exact ends are the registered function's, that its law of a resample is the one found
by enumerating every resample, and that a value changed in the first record is reported where
it was changed. Every table is hypothetical; nothing here reads judge output or a label, writes
a label, or is a result.
"""

from __future__ import annotations

import ast
import copy
import itertools
import json
import sys
from fractions import Fraction
from math import comb
from pathlib import Path
from typing import Any

import numpy as np
import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import r2_power_interval_rederive as mod  # noqa: E402

from vernier.agreement.core import _gwet_ac1_from_pairs  # noqa: E402
from vernier.estimation import agreement_ci  # noqa: E402

_SCRIPT = _REPO / "scripts" / "r2_power_interval_rederive.py"
_FIRST = json.loads((_REPO / mod.FIRST).read_bytes())
_RECORD = json.loads((_REPO / mod.PATH).read_bytes())
_HANDS = _FIRST["first_rater_category_counts"]["hands_0_1_2"]
_MANIP = _FIRST["first_rater_category_counts"]["active_no_yes"]


def _pairs(table: dict[tuple[int, int], int]) -> list[tuple[object, object]]:
    return [cell for cell in sorted(table) for _ in range(table[cell])]


def _numpy_stream(n: int, resamples: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.stack([rng.integers(0, n, size=n) for _ in range(resamples)])


# --- what the script may share ------------------------------------------------------------------


def test_the_script_imports_no_generator_no_scipy_and_nothing_of_this_repository() -> None:
    tree = ast.parse(_SCRIPT.read_text())
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            modules.add(node.module or "")
    assert modules == {"__future__", "argparse", "hashlib", "json", "sys", "fractions", "functools", "math", "pathlib", "typing", "numpy"}
    attributes = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    assert not attributes & {"random", "default_rng", "percentile", "quantile", "Generator", "PCG64", "SeedSequence", "bincount", "choice"}
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert not names & {"__import__", "importlib", "exec", "eval"}


def test_the_constants_restated_are_the_registered_ones() -> None:
    assert (mod.B, mod.SEED) == (agreement_ci.AC1_BOOTSTRAP_B, agreement_ci.AC1_BOOTSTRAP_SEED)
    assert [float(level) * 100 for level in mod.LEVELS] == [2.5, 97.5]
    assert tuple(_FIRST["interval_at_the_bar"]["active_manipulation"]["symmetric"]["disagreeing_frames_by_sentence"]) == tuple(sorted(mod.SENTENCES))


# --- the generator ------------------------------------------------------------------------------


@pytest.mark.parametrize("seed", [0, 1, 777, 20261204, 2**32 - 1])
def test_seed_words_are_numpys(seed: int) -> None:
    assert mod.seed_words(seed) == [int(w) for w in np.random.SeedSequence(seed).generate_state(8, np.uint32)]


@pytest.mark.parametrize("seed", [0, 777, 987654321])
def test_the_64_bit_outputs_are_numpys(seed: int) -> None:
    gen = mod.Pcg64(seed)
    ours = [gen.next64() for _ in range(200)]
    theirs = np.random.PCG64(seed).random_raw(200)
    assert ours == [int(x) for x in theirs]


@pytest.mark.parametrize(("n", "resamples", "seed"), [(153, 300, 777), (2, 500, 777), (3, 400, 5), (7, 300, 1), (1000, 20, 123456)])
def test_the_replayed_indices_are_numpys(n: int, resamples: int, seed: int) -> None:
    ours = mod.resample_indices(n, resamples, seed)
    assert np.array_equal(ours, _numpy_stream(n, resamples, seed))


@pytest.mark.parametrize(("n", "seed"), [(3_000_000_000, 9), (2**31 + 1, 4), (2**32 - 1, 8), (2**32 - 2, 3), (2**16 + 1, 2), (153, 777)])
def test_the_draws_under_a_large_bound_are_numpys_and_the_rejection_is_taken(n: int, seed: int) -> None:
    """Bounds at which Lemire's method redraws about one time in three and one time in two, so
    the rejection is exercised and not only the multiply; and that it was: the generator has
    served more 32-bit words than values. The stream does not depend on how numpy is asked for
    it: one array, or many of uneven sizes."""
    count = 4000
    ours = mod.draws_below(n, count, seed)
    assert ours == [int(x) for x in np.random.default_rng(seed).integers(0, n, size=count)]
    rng = np.random.default_rng(seed)
    assert ours == [int(x) for size in (1500, 7, 2493) for x in rng.integers(0, n, size=size)]
    gen = mod.Pcg64(seed)
    values = [gen.below(n) for _ in range(count)]
    assert values == ours
    reference = mod.Pcg64(seed)
    words = 0
    while reference.state != gen.state or reference._half != gen._half:
        reference.next32()
        words += 1
    rejection_rate = ((2**32) % n) / 2**32
    if rejection_rate > 0.2:
        assert words > count * (1 + rejection_rate / 2)
    assert words >= count


def test_the_whole_registered_stream_is_numpys_and_is_the_one_the_record_names() -> None:
    n = sum(_MANIP)
    ours = mod.resample_indices(n)
    theirs = _numpy_stream(n, mod.B, mod.SEED)
    assert np.array_equal(ours, theirs)
    assert _RECORD["replay"]["sha256_of_the_indices_as_little_endian_int64"] == mod.stream_digest(theirs)
    assert _RECORD["replay"]["indices_drawn"] == theirs.size


def test_a_stream_from_another_seed_is_another_stream() -> None:
    assert not np.array_equal(mod.resample_indices(153, 50, 777), mod.resample_indices(153, 50, 778))


@pytest.mark.parametrize("n", [0, 1, 2**32])
def test_bounds_outside_the_32_bit_path_are_refused(n: int) -> None:
    with pytest.raises(ValueError, match="bound"):
        mod.draws_below(n, 1, 1)


# --- the exact ends -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("counts", "model", "d"),
    [([33, 120], "symmetric", 20), ([33, 120], "only_first_rater_no_differs", 33), ([24, 35, 94], "uniform", 28), ([24, 35, 94], "adjacent", 44), ([24, 35, 94], "uniform", 0)],
)
def test_exact_ends_are_the_registered_functions(counts: list[int], model: str, d: int) -> None:
    """The registered function called as it is, on full size, against the replay's fractions:
    equal to the last places a float holds, not to four."""
    table = mod.build_table(counts, model, d)
    assert table is not None
    q = len(counts)
    registered = agreement_ci._percentile_ci_from_pairs(_pairs(table), tuple(range(q)), B=mod.B, seed=mod.SEED)
    n = sum(counts)
    lo, hi = mod.exact_ends(table, q, mod.counts_below(mod.resample_indices(n), n))
    assert float(lo) == pytest.approx(registered.lo, abs=1e-12)
    assert float(hi) == pytest.approx(registered.hi, abs=1e-12)
    assert float(mod.table_point(table, q)) == pytest.approx(_gwet_ac1_from_pairs(_pairs(table), tuple(range(q))), abs=1e-12)


def test_exact_ends_on_a_small_table_by_sorting_every_resample() -> None:
    table = {(0, 0): 3, (0, 1): 2, (1, 2): 1, (2, 2): 5}
    n, resamples, seed = 11, 401, 31
    pairs = _pairs(table)
    values = sorted(
        Fraction(_ac1_by_definition([pairs[i] for i in row], 3)) for row in _numpy_stream(n, resamples, seed)
    )
    below = mod.counts_below(mod.resample_indices(n, resamples, seed), n)
    lo, hi = mod.exact_ends(table, 3, below)
    assert lo == values[10]  # 0.025 x 400 = 10 exactly
    assert hi == values[390]


def _ac1_by_definition(pairs: list[tuple[Any, Any]], q: int) -> Fraction:
    n = len(pairs)
    p_a = Fraction(sum(a == b for a, b in pairs), n)
    shares = [Fraction(sum((a == c) + (b == c) for a, b in pairs), 2 * n) for c in range(q)]
    p_e = sum((s * (1 - s) for s in shares), Fraction(0)) / (q - 1)
    return (p_a - p_e) / (1 - p_e)


def test_printed_agrees_is_rounding_and_a_tie_agrees_with_neither() -> None:
    assert mod.printed_agrees(0.7384, Fraction(73844, 100000))
    assert not mod.printed_agrees(0.7385, Fraction(73844, 100000))
    assert not mod.printed_agrees(0.7384, Fraction(73845, 100000))
    assert not mod.printed_agrees(0.7385, Fraction(73845, 100000))
    assert not mod.printed_agrees("0.7384", Fraction(7384, 10000))
    assert not mod.printed_agrees(True, Fraction(1))
    assert not mod.printed_agrees(None, Fraction(1))


def test_tables_are_the_allocations_as_worded() -> None:
    for d in range(61):
        for model in ("uniform", "adjacent"):
            table = mod.build_table(_HANDS, model, d)
            assert table is not None
            assert sum(table.values()) == sum(_HANDS)
            assert sum(v for (a, b), v in table.items() if a != b) == d
            assert [sum(v for (a, _), v in table.items() if a == c) for c in range(3)] == _HANDS
            if model == "adjacent":
                assert all(abs(a - b) <= 1 for a, b in table)
            assert all(v > 0 for v in table.values()) and list(table) == sorted(table)
    assert mod.build_table(_MANIP, "only_first_rater_no_differs", _MANIP[0] + 1) is None
    assert mod.build_table(_MANIP, "only_first_rater_yes_differs", 7) == {(0, 0): _MANIP[0], (1, 0): 7, (1, 1): _MANIP[1] - 7}
    with pytest.raises(ValueError):
        mod.build_table(_MANIP, "uniform", 3)


# --- the law ------------------------------------------------------------------------------------


@pytest.mark.parametrize("table", [{(0, 0): 1, (0, 1): 1, (1, 1): 1, (1, 2): 1, (2, 2): 1, (2, 0): 1}, {(0, 0): 1, (1, 1): 2, (2, 1): 2, (0, 2): 1}])
def test_the_law_is_the_count_of_every_resample(table: dict[tuple[int, int], int]) -> None:
    pairs = _pairs(table)
    n = len(pairs)
    exact: dict[Fraction, Fraction] = {}
    for row in itertools.product(range(n), repeat=n):
        value = _ac1_by_definition([pairs[i] for i in row], 3)
        exact[value] = exact.get(value, Fraction(0)) + Fraction(1, n**n)
    num, den, mass, error = mod.resample_law(dict(sorted(table.items())), 3)
    ours: dict[Fraction, float] = {}
    for a, b, m in zip(num, den, mass, strict=True):
        key = Fraction(int(a), int(b))
        ours[key] = ours.get(key, 0.0) + float(m)
    assert error < 1e-12
    assert set(ours) == set(exact)
    assert all(abs(ours[k] - float(exact[k])) < 1e-12 for k in exact)


def test_the_binary_law_by_fractions_is_the_transforms_and_sums_to_one() -> None:
    table = mod.build_table(_MANIP, "symmetric", 24)
    assert table is not None
    exact, whole = mod.binary_law_exact(table)
    assert sum(exact.values()) == whole == sum(_MANIP) ** sum(_MANIP)
    law = mod.Law(table, 2)
    for x in (Fraction(7, 10), Fraction(6, 10), Fraction(8, 10)):
        assert law.share_below(x) == pytest.approx(float(Fraction(sum(v for (a, b), v in exact.items() if Fraction(a, b) < x), whole)), abs=1e-11)


@pytest.mark.parametrize(
    ("k", "size", "p"),
    [(250, 10000, (1, 40)), (251, 10000, (1, 40)), (251, 10000, (3, 100)), (9750, 10000, (97, 100)), (9751, 10000, (39, 40)), (3, 40, (1, 5)), (0, 5, (3, 10)), (6, 5, (3, 10)), (2, 9, (0, 1)), (2, 9, (1, 1))],
)
def test_the_binomial_tail_is_the_sum_of_exact_terms(k: int, size: int, p: tuple[int, int]) -> None:
    """Against whole numbers: with p = a / b, the tail is the sum over i >= k of
    C(size, i) a^i (b - a)^(size - i), over b^size."""
    a, b = p
    if a in (0, b) or size < 100:
        total = sum(comb(size, i) * a**i * (b - a) ** (size - i) for i in range(max(k, 0), size + 1))
    else:  # the same terms, each from the one before it; the division is exact
        term, total = (b - a) ** size, 0
        for i in range(size + 1):
            if i in (0, k, size):
                assert term == comb(size, i) * a**i * (b - a) ** (size - i)
            if i >= k:
                total += term
            term = term * (size - i) * a // ((i + 1) * (b - a))
    exact = Fraction(total, b**size)
    assert mod.at_least(k, size, a / b) == pytest.approx(float(exact), abs=1e-11)


def test_the_bounds_on_an_end_over_seeds_hold_over_seeds() -> None:
    """Many seeds of the registered function at a small size: the share of seeds at which the
    lower end is below a value lies between the two bounds, give or take its sampling error."""
    table = {(0, 0): 6, (0, 1): 3, (1, 0): 2, (1, 1): 9}
    pairs = _pairs(table)
    resamples, seeds = 201, 1500
    law = mod.Law(table, 2, resamples)
    x = Fraction(float(law._sorted[int(np.searchsorted(law._cumulative, 0.025))])).limit_denominator(10**6) + Fraction(1, 10**5)
    low, high = law.p_end_below(0, x)
    assert 0.02 < low < high < 0.98
    hits = sum(agreement_ci._percentile_ci_from_pairs(pairs, (0, 1), B=resamples, seed=s).lo < float(x) for s in range(seeds))
    slack = 4 * (0.25 / seeds) ** 0.5
    assert low - slack <= hits / seeds <= high + slack


def test_the_law_cannot_see_one_unit_and_the_replay_can() -> None:
    """The limit of the route that shares no stream, shown on one table: an end moved by one
    printed unit is still well inside the law; moved by three hundredths it is not."""
    model, d = "uniform", 28
    row = _FIRST["interval_at_the_bar"]["ternary_hand_count"][model]["rows"][d]
    table = mod.build_table(_HANDS, model, d)
    assert table is not None
    law = mod.Law(table, 3)
    printed = Fraction(str(row["interval"][0]))
    assert min(law.tails_of_printed(0, printed)) > 1e-3
    assert min(law.tails_of_printed(0, printed + Fraction(1, 10000))) > 1e-3
    assert min(law.tails_of_printed(0, printed + Fraction(3, 100))) < mod.TAIL
    assert min(law.tails_of_printed(0, printed - Fraction(3, 100))) < mod.TAIL
    n = sum(_HANDS)
    lo, _ = mod.exact_ends(table, 3, mod.counts_below(mod.resample_indices(n), n))
    assert mod.printed_agrees(row["interval"][0], lo)
    assert not mod.printed_agrees(float(printed + Fraction(1, 10000)), lo)


# --- the committed records ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def replayed() -> dict[str, Any]:
    return mod.rederive(_FIRST, law=False)


def test_no_value_of_the_first_record_differs_and_the_committed_replay_is_this_one(replayed: dict[str, Any]) -> None:
    assert replayed["replay"]["values_differing"] == 0 and replayed["replay"]["differing"] == []
    assert replayed["replay"] == _RECORD["replay"]
    rows = sum(len(m["rows"]) for task, _, _ in mod.TASKS for m in _FIRST["interval_at_the_bar"][task].values())
    assert replayed["replay"]["tables"] == rows
    assert replayed["replay"]["compared"]["interval_ends"] == 2 * rows
    assert {k: v for k, v in replayed.items() if k not in ("replay", "law")} == {k: v for k, v in _RECORD.items() if k not in ("replay", "law")}


def test_the_committed_law_has_no_end_outside_and_counts_every_table() -> None:
    law = _RECORD["law"]
    assert law["interval_ends_outside"] == 0 and law["outside"] == []
    assert sum(t["tables"] for t in law["by_task"].values()) == _RECORD["replay"]["tables"]
    for task in law["by_task"].values():
        assert task["interval_ends_compared"] == 2 * task["tables"]
        assert task["sentences_another_seed_changes_with_probability_below_one_in_a_million"] + task["sentences_that_turn_on_the_seed"] == task["tables"]
        assert len(task["rows_that_turn_on_the_seed"]) == task["sentences_that_turn_on_the_seed"]
        assert task["smallest_tail_of_a_printed_end_over_seeds"] > law["a_printed_end_differs_when_its_tail_over_seeds_is_below"]
        for row in task["rows_that_turn_on_the_seed"]:
            low, high = row["probability_of_it_over_seeds_between"]
            assert 0 <= low <= high <= 1
            assert row["sentence_at_the_registered_seed"] in mod.SENTENCES


def test_the_record_is_no_result() -> None:
    assert _RECORD["decides"] == "nothing"
    text = json.dumps(_RECORD)
    for word in ("replicated", "frame_id", "second_rater_label", "verdict\":"):
        assert word not in text


def test_the_record_holds_no_boolean_and_no_exact_end_on_a_tie() -> None:
    """The registered-boundary gate reads every boolean of a docs/*.json record as a possible
    verdict; this record states counts and probabilities and has none to account for."""

    def booleans(node: Any) -> int:
        if isinstance(node, bool):
            return 1
        if isinstance(node, dict):
            return sum(booleans(v) for v in node.values())
        if isinstance(node, list):
            return sum(booleans(v) for v in node)
        return 0

    assert booleans(_RECORD) == 0
    assert _RECORD["replay"]["exact_ends_half_way_between_two_printed_values"] == 0


def _set(record: Any, path: tuple[Any, ...], value: Any) -> None:
    for key in path[:-1]:
        record = record[key]
    record[path[-1]] = value


def test_each_changed_value_is_reported_where_it_was_changed_and_nowhere_else() -> None:
    """One copy of the first record with a value changed in every kind of place: an end up one
    printed unit, an end down one, a point estimate, a sentence, a run of sentences, a count of
    disagreeing frames, an end that is not a number. One run; the report is those places."""
    first = copy.deepcopy(_FIRST)
    block = ("interval_at_the_bar",)
    tern = (*block, "ternary_hand_count")
    manip = (*block, "active_manipulation")
    changes: list[tuple[tuple[Any, ...], Any]] = []

    def bump(path: tuple[Any, ...], by: float) -> None:
        value = _FIRST
        for key in path:
            value = value[key]
        changes.append((path, round(value + by, 4)))

    bump((*tern, "uniform", "rows", 28, "interval", 0), 0.0001)
    bump((*tern, "adjacent", "rows", 5, "interval", 1), -0.0001)
    bump((*manip, "symmetric", "rows", 20, "interval", 0), -0.0001)
    bump((*manip, "only_first_rater_no_differs", "rows", 33, "interval", 1), 0.0001)
    bump((*manip, "only_first_rater_yes_differs", "rows", 9, "ac1"), 0.0001)
    changes.append(((*tern, "uniform", "rows", 24, "sentence"), mod.SENTENCES[0]))
    changes.append(((*manip, "symmetric", "disagreeing_frames_by_sentence", mod.SENTENCES[1]), [[20, 28]]))
    changes.append(((*tern, "adjacent", "rows", 40, "disagreeing_frames"), 41))
    changes.append(((*manip, "symmetric", "rows", 2, "interval", 0), "0.9"))
    for path, value in changes:
        _set(first, path, value)
    got = mod.rederive(first, law=False)["replay"]

    def where(path: tuple[Any, ...]) -> str:
        out = ""
        for key in path:
            if isinstance(key, int):
                out += f"[{key}]"
            elif key in mod.SENTENCES:
                out += f"[{key}]"
            else:
                out += ("." if out else "") + key
        return out

    assert sorted(d["where"] for d in got["differing"]) == sorted(where(path) for path, _ in changes)
    assert got["values_differing"] == len(changes)
    assert got["values_compared"] == _RECORD["replay"]["values_compared"]


def _kinds(replay: dict[str, Any]) -> dict[str, int]:
    """How many values differ by kind, counted from the places listed when all are listed."""
    assert replay["values_differing"] > 0
    kinds: dict[str, int] = {}
    for d in replay["differing"]:
        kinds[d["what"]] = kinds.get(d["what"], 0) + 1
    return kinds


def test_a_stream_from_the_next_seed_gives_other_digits(monkeypatch: pytest.MonkeyPatch) -> None:
    """The replay is held to the seed: the same generator one seed on is a draw from the same
    law, and the printed ends are not its ends. The point estimates use no stream and agree."""
    indices = mod.resample_indices
    monkeypatch.setattr(mod, "resample_indices", lambda n: indices(n, mod.B, mod.SEED + 1))
    monkeypatch.setattr(mod, "MAX_SHOWN", 10**6)
    got = mod.rederive(_FIRST, law=False)["replay"]
    kinds = _kinds(got)
    assert "point_estimates" not in kinds
    assert got["values_differing"] > got["compared"]["interval_ends"] // 2
    assert got["sha256_of_the_indices_as_little_endian_int64"] != _RECORD["replay"]["sha256_of_the_indices_as_little_endian_int64"]


def test_a_generator_that_serves_the_high_half_first_gives_other_digits(monkeypatch: pytest.MonkeyPatch) -> None:
    """One detail of the generator's description changed, the order of the two 32-bit halves:
    still uniform draws, so the law would pass it; the replay does not."""

    def high_first(self: Any) -> int:
        if self._half is not None:
            half, self._half = self._half, None
            return int(half)
        x = self.next64()
        self._half = x & 0xFFFFFFFF
        return int(x >> 32)

    monkeypatch.setattr(mod.Pcg64, "next32", high_first)
    uncached = mod.resample_indices.__wrapped__
    monkeypatch.setattr(mod, "resample_indices", lambda n: uncached(n))
    monkeypatch.setattr(mod, "MAX_SHOWN", 10**6)
    got = mod.rederive(_FIRST, law=False)["replay"]
    assert "point_estimates" not in _kinds(got)
    assert got["values_differing"] > got["compared"]["interval_ends"] // 2


def test_a_row_past_the_allocation_is_reported() -> None:
    first = copy.deepcopy(_FIRST)
    rows = first["interval_at_the_bar"]["active_manipulation"]["only_first_rater_no_differs"]["rows"]
    rows.append({**rows[-1], "disagreeing_frames": len(rows)})
    got = mod.rederive(first, law=False)["replay"]
    assert [d["where"] for d in got["differing"]] == [f"interval_at_the_bar.active_manipulation.only_first_rater_no_differs.rows[{len(rows) - 1}].disagreeing_frames"]


def test_check_refuses_a_record_that_is_not_the_one_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """`--check` end to end without the minutes of the law: `rederive` is replaced by one that
    returns the committed record, and a first record or a committed record that moved is refused."""
    (tmp_path / "docs").mkdir(parents=True)
    (tmp_path / mod.FIRST).write_bytes((_REPO / mod.FIRST).read_bytes())
    (tmp_path / mod.PATH).write_bytes((_REPO / mod.PATH).read_bytes())
    monkeypatch.setattr(mod, "rederive", lambda first: copy.deepcopy(_RECORD))
    assert mod.main(["--root", str(tmp_path), "--check"]) == 0
    assert (_REPO / mod.PATH).read_text() == mod.render(_RECORD)
    changed = copy.deepcopy(_RECORD)
    changed["replay"]["values_differing"] = 1
    changed["replay"]["differing"] = [{"what": "interval_ends", "where": "x", "committed": "1", "replay": "2"}]
    monkeypatch.setattr(mod, "rederive", lambda first: copy.deepcopy(changed))
    assert mod.main(["--root", str(tmp_path), "--check"]) == 1
    assert "is not what this command writes now" in capsys.readouterr().err
    (tmp_path / mod.PATH).write_text(mod.render(changed))
    assert mod.main(["--root", str(tmp_path), "--check"]) == 1
    assert "committed 1, replay 2" in capsys.readouterr().err


def test_replay_only_checks_everything_but_the_law_in_seconds(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "docs").mkdir(parents=True)
    (tmp_path / mod.FIRST).write_bytes((_REPO / mod.FIRST).read_bytes())
    (tmp_path / mod.PATH).write_bytes((_REPO / mod.PATH).read_bytes())
    assert mod.main(["--root", str(tmp_path), "--check", "--replay-only"]) == 0
    assert "0 differ; the law was not computed again" in capsys.readouterr().out
    first = copy.deepcopy(_FIRST)
    row = first["interval_at_the_bar"]["ternary_hand_count"]["uniform"]["rows"][30]
    row["interval"][1] = round(row["interval"][1] + 0.0001, 4)
    (tmp_path / mod.FIRST).write_text(json.dumps(first))
    assert mod.main(["--root", str(tmp_path), "--check", "--replay-only"]) == 1
    assert "interval_at_the_bar.ternary_hand_count.uniform.rows[30].interval[1]: committed" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        mod.main(["--root", str(tmp_path), "--replay-only"])
