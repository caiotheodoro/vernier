"""Tests for `scripts/net_overcall_posthoc.py` (D103: paired test of net over-calling)."""

from __future__ import annotations

import json
import sys
from math import comb
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

from net_overcall_posthoc import ALPHA, paired_cell, render, run  # noqa: E402

_ARTIFACT = _ROOT / "data" / "net_overcall_posthoc.json"
_POSTHOC = _ROOT / "data" / "cluster_posthoc.json"


def _exact_two_sided(over: int, under: int) -> float:
    """Two-sided exact binomial p at one half, written out: the distribution is symmetric."""
    m = over + under
    tail = sum(comb(m, k) for k in range(max(over, under), m + 1)) / 2**m
    return float(min(1.0, 2 * tail))


@pytest.mark.parametrize(("over", "under"), [(9, 0), (10, 4), (6, 1), (2, 3), (2, 2), (1, 0), (8, 1)])
def test_p_value_is_the_exact_binomial_on_discordant_pairs(over: int, under: int) -> None:
    assert paired_cell(over, under, 153)["mcnemar_exact_p"] == pytest.approx(_exact_two_sided(over, under))


def test_net_bias_is_the_difference_of_the_two_prevalences() -> None:
    cell = paired_cell(10, 4, 153)
    assert cell["net_bias_pp"] == pytest.approx(100 * 6 / 153)
    assert cell["over_share_of_discordant"] == pytest.approx(10 / 14)
    assert cell["over_share_ci95"]["lo"] < 0.5 < cell["over_share_ci95"]["hi"]
    assert cell["net_overcall_significant"] is False


def test_a_net_under_call_is_never_reported_as_significant_over_calling() -> None:
    cell = paired_cell(0, 9, 153)
    assert cell["mcnemar_exact_p"] < ALPHA
    assert cell["net_overcall_significant"] is False


def test_no_discordant_frame_gives_no_test() -> None:
    cell = paired_cell(0, 0, 30)
    assert cell["mcnemar_exact_p"] == 1.0
    assert cell["over_share_ci95"] is None
    assert cell["net_overcall_significant"] is False


def test_impossible_counts_are_rejected() -> None:
    with pytest.raises(ValueError):
        paired_cell(5, 5, 9)


def test_committed_artifact_is_byte_identical_to_a_fresh_run() -> None:
    assert _ARTIFACT.read_text() == render(run()), "rerun `make net-overcall`"


def test_counts_are_the_ones_the_error_direction_block_already_prints() -> None:
    """The paired test adds a p-value; it must not move a count the paper already reports."""
    net = json.loads(_ARTIFACT.read_text())["judges"]
    edj = json.loads(_POSTHOC.read_text())["error_direction_both_judges"]["judges"]
    for judge, block in net.items():
        pairs = [(block["overall"], edj[judge]["overall"])]
        pairs += [(block["per_corpus"][c], edj[judge]["per_corpus"][c]) for c in block["per_corpus"]]
        pairs += [
            (block["sensitivity"][s], edj[judge]["sensitivity"][s])
            for s in ("first_batch_93", "excluding_le_2s")
        ]
        for mine, theirs in pairs:
            for task in ("hand_ge1", "manipulation"):
                assert mine[task]["over"] == theirs[task]["over"]
                assert mine[task]["under"] == theirs[task]["under"]
                assert mine[task]["n"] == theirs["n"]


def test_the_two_batches_partition_the_primary_labels() -> None:
    net = json.loads(_ARTIFACT.read_text())
    for block in net["judges"].values():
        for task in ("hand_ge1", "manipulation"):
            first = block["sensitivity"]["first_batch_93"][task]
            second = block["sensitivity"]["second_batch_60"][task]
            whole = block["overall"][task]
            assert first["n"] + second["n"] == whole["n"] == net["n_primary"]
            assert first["over"] + second["over"] == whole["over"]
            assert first["under"] + second["under"] == whole["under"]


def test_the_headline_reading_is_what_the_paper_says() -> None:
    """The vendor's pooled manipulation net bias is not significant; no single-corpus cell is."""
    net = json.loads(_ARTIFACT.read_text())
    vendor = net["judges"]["gemini-2.5-flash"]
    assert vendor["overall"]["hand_ge1"]["net_overcall_significant"] is True
    assert vendor["overall"]["manipulation"]["net_overcall_significant"] is False
    for block in net["judges"].values():
        for scope in block["per_corpus"].values():
            for cell in scope.values():
                assert cell["net_overcall_significant"] is False
