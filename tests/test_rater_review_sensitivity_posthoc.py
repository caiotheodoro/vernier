"""Tests for `scripts/rater_review_sensitivity_posthoc.py` (D142: the review pass as a sensitivity)."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import rater_review_sensitivity_posthoc as rrs  # noqa: E402
from net_overcall_posthoc import ALPHA  # noqa: E402

_ARTIFACT = _ROOT / "data" / "rater_review_sensitivity_posthoc.json"
_NET = _ROOT / "data" / "net_overcall_posthoc.json"
_POSTHOC = _ROOT / "data" / "cluster_posthoc.json"
_LABELS = _ROOT / "data" / "labels" / "caio"
_TASKS = ("hand_ge1", "manipulation")
_JUDGES = ("gemini-2.5-flash", "qwen3-vl")
_SCOPES = ("overall", "egocentric-10k", "epic-kitchens-100", "ego4d")


@pytest.fixture(scope="module")
def payload() -> dict[str, Any]:
    return rrs.run()


def test_committed_artifact_is_what_the_script_writes(payload: dict[str, Any]) -> None:
    assert _ARTIFACT.read_text() == rrs.render(payload)
    assert payload["status"] == "post_hoc"
    assert payload["decision"] == "D142"


def test_primary_side_equals_the_committed_direction_figures(payload: dict[str, Any]) -> None:
    """The `primary` cell is D103's paired cell and D091's Fisher p, not a recount of its own."""
    net = json.loads(_NET.read_text())["judges"]
    posthoc = json.loads(_POSTHOC.read_text())["error_direction_both_judges"]["judges"]
    for judge in _JUDGES:
        for scope in _SCOPES:
            overall = scope == "overall"
            committed_net = net[judge]["overall"] if overall else net[judge]["per_corpus"][scope]
            committed_fisher = posthoc[judge]["overall"] if overall else posthoc[judge]["per_corpus"][scope]
            for task in _TASKS:
                cell = payload["judges"][judge]["review_substituted"][scope][task]["primary"]
                for key, value in committed_net[task].items():
                    assert cell[key] == value, (judge, scope, task, key)
                assert cell["fisher_p"] == committed_fisher[task]["fisher_p"]
                assert cell["at_risk_over"] == committed_fisher[task]["at_risk_over"]
        first = net[judge]["sensitivity"]["first_batch_93"]
        for task in _TASKS:
            cell = payload["judges"][judge]["review_substituted"]["first_batch_93"][task]["primary"]
            assert (cell["over"], cell["under"]) == (first[task]["over"], first[task]["under"])


def test_substitution_touches_only_reviewed_frames_and_no_input() -> None:
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(_LABELS.iterdir())}
    frames, review, arms = rrs.load()
    snapshot = json.dumps(frames, sort_keys=True)
    subbed = rrs.substitute(frames, review)
    assert json.dumps(frames, sort_keys=True) == snapshot  # the primary frames are not mutated
    for f, s in zip(frames, subbed, strict=True):
        assert f["id"] == s["id"]
        if f["id"] in review:
            r = review[f["id"]]
            assert (s["r"]["h"], s["r"]["m"]) == (r["hands_visible"], bool(r["manipulation"]))
        else:
            assert s == f
    rrs.run()
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(_LABELS.iterdir())}
    assert after == before
    assert set(arms.values()) == {"disagreement", "control"}


def test_no_label_change_means_no_change(payload: dict[str, Any]) -> None:
    """Substituting nothing reproduces the primary side exactly."""
    frames, _, _ = rrs.load()
    assert rrs.substitute(frames, {}) == frames
    # Every reviewed frame is in the first batch, so the second batch cannot move: the pooled
    # change in each count equals the first batch's change.
    for judge in _JUDGES:
        cells = payload["judges"][judge]["review_substituted"]
        for task in _TASKS:
            for key in ("over", "under"):
                pooled = cells["overall"][task]["review_substituted"][key] - cells["overall"][task]["primary"][key]
                first = (
                    cells["first_batch_93"][task]["review_substituted"][key]
                    - cells["first_batch_93"][task]["primary"][key]
                )
                assert pooled == first


def test_substituted_counts_follow_from_the_review_reach(payload: dict[str, Any]) -> None:
    for judge in _JUDGES:
        for task in _TASKS:
            cell = payload["judges"][judge]["review_substituted"]["overall"][task]
            reach = payload["judges"][judge]["tipping"][task]["review_reach"]
            assert reach["overcall_frames"] == cell["primary"]["over"]
            assert reach["undercall_frames"] == cell["primary"]["under"]
            assert reach["overcall_frames_reviewed"] + reach["overcall_frames_not_reviewed"] == reach["overcall_frames"]
            assert cell["review_substituted"]["over"] == (
                cell["primary"]["over"]
                - reach["overcall_frames_reversed_by_review"]
                + reach["new_overcalls_from_review"]
            )
            assert cell["review_substituted"]["n"] == cell["primary"]["n"] == payload["n_primary"]


def test_review_pass_counts_are_the_ones_d078_and_d080_report(payload: dict[str, Any]) -> None:
    """D078/D080: 5 of 18 disagreement frames revised, 0 of 18 controls; three hand-count, two manipulation."""
    rp = payload["review_pass"]
    assert rp["n_by_arm"] == {"disagreement": 18, "control": 18}
    assert rp["n_frames_revised_any_field_by_arm"] == {"disagreement": 5, "control": 0}
    assert rp["by_view"]["hand_count_ternary"]["n_revised"] == 3
    assert rp["by_view"]["manipulation"]["n_revised"] == 2
    for view in rp["by_view"].values():
        assert view["n_revised_by_arm"]["control"] == 0
        for counts in view["direction_by_judge"].values():
            assert sum(counts.values()) == view["n_revised"]


@pytest.mark.parametrize(
    ("over", "at_risk_over", "under", "at_risk_under"),
    [(9, 24, 0, 129), (10, 33, 4, 120), (6, 24, 0, 129), (10, 33, 2, 120), (0, 10, 0, 10), (3, 5, 3, 5)],
)
def test_tipping_is_the_first_reversal_count_that_loses_alpha(
    over: int, at_risk_over: int, under: int, at_risk_under: int
) -> None:
    tip = rrs.tipping(over, at_risk_over, under, at_risk_under)

    def mcnemar(k: int) -> float:
        return rrs.mcnemar_p(over - k, under)

    def fisher(k: int) -> float:
        return rrs.fisher_p(over - k, at_risk_over - k, under, at_risk_under + k)

    for name, pvalue in (("mcnemar", mcnemar), ("fisher", fisher)):
        k = tip[f"{name}_min_overcall_reversals_to_lose_alpha"]
        if k is None:
            assert all(pvalue(j) < ALPHA for j in range(over + 1))
            continue
        assert pvalue(k) >= ALPHA
        assert all(pvalue(j) < ALPHA for j in range(k))
        share = tip[f"{name}_reversals_share_of_overcalls"]
        if over == 0:
            assert share is None
        else:
            assert share == pytest.approx(k / over)


def test_mcnemar_tipping_by_hand() -> None:
    # 9 over, 0 under: p = 2 * 0.5**m with m discordant, so m = 6 clears 0.05 and m = 5 does not.
    assert rrs.tipping(9, 24, 0, 129)["mcnemar_min_overcall_reversals_to_lose_alpha"] == 4
    assert rrs.tipping(6, 24, 0, 129)["mcnemar_min_overcall_reversals_to_lose_alpha"] == 1
    # A test that does not clear alpha as it stands tolerates no reversal.
    assert rrs.tipping(10, 33, 4, 120)["mcnemar_min_overcall_reversals_to_lose_alpha"] == 0


def test_direction_is_toward_or_away_by_distance_to_the_judge() -> None:
    assert rrs._direction(1, 2, 2) == "toward"
    assert rrs._direction(1, 0, 2) == "away"
    assert rrs._direction(0, 1, 0.5) == "neither"


def test_summary_is_derived_from_the_cells(payload: dict[str, Any]) -> None:
    s = payload["summary"]
    cells = [
        (f"{j}.{scope}.{t}", payload["judges"][j]["review_substituted"][scope][t])
        for j in _JUDGES
        for scope in _SCOPES
        for t in _TASKS
    ]
    assert s["n_cells_overall_and_per_corpus"] == len(cells) == 16
    assert s["n_cells_net_overcall_significant_primary"] == sum(
        c["primary"]["net_overcall_significant"] for _, c in cells
    )
    committed = json.loads(_NET.read_text())["n_cells_net_overcall_significant"]
    assert s["n_cells_net_overcall_significant_primary"] == committed
    assert s["n_cells_net_overcall_significant_review_substituted"] == sum(
        c["review_substituted"]["net_overcall_significant"] for _, c in cells
    )
    assert s["cells_where_net_overcall_reading_changes"] == [
        name
        for name, c in cells
        if c["primary"]["net_overcall_significant"] != c["review_substituted"]["net_overcall_significant"]
    ]
    assert s["cells_where_fisher_p_crosses_alpha"] == [
        name for name, c in cells if (c["primary"]["fisher_p"] < ALPHA) != (c["review_substituted"]["fisher_p"] < ALPHA)
    ]
    tips = [payload["judges"][j]["tipping"][t] for j in _JUDGES for t in _TASKS]
    assert s["min_mcnemar_reversals_to_lose_alpha_among_significant_pooled_cells"] == min(
        t["primary"]["mcnemar_min_overcall_reversals_to_lose_alpha"]
        for t in tips
        if t["primary"]["mcnemar_min_overcall_reversals_to_lose_alpha"]
    )
    assert s["min_fisher_reversals_to_lose_alpha_pooled"] == min(
        t["primary"]["fisher_min_overcall_reversals_to_lose_alpha"] for t in tips
    )
    views = payload["review_pass"]["by_view"]
    assert s["n_binary_revisions_away_from_a_judge"] == sum(
        views[v]["direction_by_judge"][j]["away"] for v in _TASKS for j in _JUDGES
    )
    ternary = views["hand_count_ternary"]["direction_by_judge"]
    assert s["n_ternary_hand_revisions_away_from_open_judge"] == ternary["qwen3-vl"]["away"]
    assert s["n_ternary_hand_revisions_away_from_vendor_labels"] == ternary["gemini-2.5-flash"]["away"]


def test_refuses_when_frames_are_not_the_primary_pass(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    primary = json.loads((_LABELS / "primary.json").read_text())
    primary[0]["manipulation"] = not primary[0]["manipulation"]
    other = tmp_path / "primary.json"
    other.write_text(json.dumps(primary))
    monkeypatch.setattr(rrs, "_PRIMARY_PATH", other)
    with pytest.raises(SystemExit, match="differ from primary.json"):
        rrs.load()
