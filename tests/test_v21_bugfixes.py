"""Regression tests for the three v2.1 fixes.

1. Intra-rater pairs: a retest written before its primary (`docs/DECISIONS.md` D085) is excluded
   by `intra_rater_kappa` and `intra_rater_ac1_bootstrap_ci` exactly as
   `scripts/wave4_analysis.py`'s `_intra_rater_ac1` already excluded it, so the three statistics
   reported side by side are computed on the same pairs.
2. `Qwen3VLJudge.judge_frame` keeps each task's own logprob in `JudgeResponse.task_confidences`
   instead of letting the hand-count value overwrite the manipulation one, and the new field
   is optional, so records written before it existed still load.
3. `scripts/cluster_posthoc.py`'s Model 1 gold sizing recomputes the gold cluster factor at the
   `n` it solves for, instead of freezing it at the current gold size.

No expected value here is transcribed from an artifact: every comparison is against a quantity
recomputed in the test.
"""

from __future__ import annotations

import json
import math
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

import pytest
from pydantic import ValidationError

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

from cluster_posthoc import (  # noqa: E402
    _Z,
    _gold_needed_to_exclude_dynamic,
    expected_m_tilde,
    gold_cluster_factor,
    model1_margin_variance,
)
from margin_analysis import _gold_needed_to_exclude  # noqa: E402
from wave4_analysis import _intra_rater_ac1, _load_human_labels, _retest_separation  # noqa: E402

from vernier.agreement.core import _categories, _gwet_ac1_from_pairs, intra_rater_kappa  # noqa: E402
from vernier.estimation.agreement_ci import intra_rater_ac1_bootstrap_ci  # noqa: E402
from vernier.judges.qwen3vl import Qwen3VLJudge  # noqa: E402
from vernier.models import Confidence, FrameRef, HumanLabel, JudgeResponse  # noqa: E402

_TASKS = ("hand_count", "manipulation")
_T0 = datetime(2026, 9, 1, 12, 0, tzinfo=UTC)


# --- 1. intra-rater timestamp filter ----------------------------------------------------------


def _label(
    frame: str,
    pass_: Literal["primary", "retest"],
    hands: Literal[0, 1, 2],
    manipulation: bool,
    at: datetime,
) -> HumanLabel:
    return HumanLabel.model_validate(
        {
            "frame_id": frame,
            "rater": "tester",
            "pass": pass_,
            "rubric_rev": "test",
            "hands_visible": hands,
            "manipulation": manipulation,
            "edge_case": (),
            "difficulty": "easy",
            "note": "",
            "labelled_at": at,
            "seconds_spent": 5,
        }
    )


def _synthetic_passes() -> tuple[list[HumanLabel], list[HumanLabel], str]:
    """Twelve ordinary pairs (retest an hour after primary, two of them disagreeing on each
    task) plus one inverted pair whose "retest" predates its primary and disagrees on both
    tasks -- so including it would move every statistic."""
    answers: list[tuple[Literal[0, 1, 2], bool]] = [
        (0, False), (1, True), (2, True), (0, False), (1, False), (2, True),
        (0, False), (1, True), (2, False), (0, True), (1, True), (2, True),
    ]  # fmt: skip
    primary: list[HumanLabel] = []
    retest: list[HumanLabel] = []
    for i, (hands, manip) in enumerate(answers):
        at = _T0 + timedelta(minutes=i)
        primary.append(_label(f"f{i:02d}", "primary", hands, manip, at))
        re_hands: Literal[0, 1, 2] = hands
        re_manip = manip
        if i in (3, 7):  # genuine disagreements, so agreement is not trivially perfect
            re_hands = 1 if hands != 1 else 2
            re_manip = not manip
        retest.append(_label(f"f{i:02d}", "retest", re_hands, re_manip, at + timedelta(hours=1)))

    inverted = "f-inverted"
    primary.append(_label(inverted, "primary", 2, True, _T0 + timedelta(days=3)))
    retest.append(_label(inverted, "retest", 0, False, _T0 + timedelta(days=2)))
    return primary, retest, inverted


@pytest.mark.parametrize("task", _TASKS)
def test_inverted_retest_pair_is_excluded_identically_by_all_three(task: str) -> None:
    primary, retest, inverted = _synthetic_passes()
    retest_without = [lab for lab in retest if lab.frame_id != inverted]
    n_valid = len(retest_without)

    # Each statistic must equal what it gives once the inverted retest is physically removed.
    assert intra_rater_kappa(primary, retest, task) == intra_rater_kappa(primary, retest_without, task)
    assert intra_rater_ac1_bootstrap_ci(primary, retest, task, B=300) == intra_rater_ac1_bootstrap_ci(
        primary, retest_without, task, B=300
    )
    ac1, n = _intra_rater_ac1(primary, retest, task)
    assert (ac1, n) == _intra_rater_ac1(primary, retest_without, task)
    assert n == n_valid

    # And the exclusion is not vacuous: the pair, placed the right way round in time, counts.
    fixed = [
        lab.model_copy(update={"labelled_at": _T0 + timedelta(days=4)}) if lab.frame_id == inverted else lab
        for lab in retest
    ]
    assert intra_rater_kappa(primary, fixed, task) < intra_rater_kappa(primary, retest, task)
    assert _intra_rater_ac1(primary, fixed, task)[1] == n_valid + 1
    assert (
        intra_rater_ac1_bootstrap_ci(primary, fixed, task, B=300).lo
        < intra_rater_ac1_bootstrap_ci(primary, retest, task, B=300).lo
    )


@pytest.mark.parametrize("task", _TASKS)
def test_retest_at_the_same_instant_as_primary_is_kept_by_all_three(task: str) -> None:
    """The filter is strict (`<`), matching `_intra_rater_ac1`'s `>=` keep rule."""
    primary = [_label("a", "primary", 1, True, _T0), _label("b", "primary", 0, False, _T0)]
    retest = [_label("a", "retest", 1, True, _T0), _label("b", "retest", 0, False, _T0)]
    assert _intra_rater_ac1(primary, retest, task)[1] == 2
    assert intra_rater_kappa(primary, retest, task) == pytest.approx(1.0)
    ci = intra_rater_ac1_bootstrap_ci(primary, retest, task, B=50)
    assert ci.hi == pytest.approx(1.0)


@pytest.mark.parametrize("task", _TASKS)
def test_committed_labels_use_one_pair_set_for_kappa_ac1_and_ci(task: str) -> None:
    primary = _load_human_labels("primary")
    retest = _load_human_labels("retest")
    primary_at = {lab.frame_id: lab.labelled_at for lab in primary}
    inverted_ids = {
        lab.frame_id
        for lab in retest
        if lab.frame_id in primary_at and lab.labelled_at < primary_at[lab.frame_id]
    }
    separation = _retest_separation(primary, retest)
    assert len(inverted_ids) == separation["n_pairs_excluded_retest_before_primary"]
    assert inverted_ids, "the committed labels are expected to contain an inverted pair (D085)"

    clean = [lab for lab in retest if lab.frame_id not in inverted_ids]
    ac1, n = _intra_rater_ac1(primary, retest, task)
    assert n == separation["n_pairs"]
    assert intra_rater_kappa(primary, retest, task) == intra_rater_kappa(primary, clean, task)
    ci = intra_rater_ac1_bootstrap_ci(primary, retest, task, B=500)
    assert ci == intra_rater_ac1_bootstrap_ci(primary, clean, task, B=500)
    assert ci.lo <= ac1 <= ci.hi

    # AC1 recomputed here from the surviving pairs agrees with the script's.
    def value(lab: HumanLabel) -> object:
        return lab.hands_visible if task == "hand_count" else lab.manipulation

    clean_by_frame = {lab.frame_id: lab for lab in clean}
    pairs: list[tuple[object, object]] = [
        (value(lab), value(clean_by_frame[lab.frame_id])) for lab in primary if lab.frame_id in clean_by_frame
    ]
    assert len(pairs) == n
    assert _gwet_ac1_from_pairs(pairs, _categories(task)) == pytest.approx(ac1)


# --- 2. per-task Qwen3-VL logprobs ------------------------------------------------------------


def _frame() -> FrameRef:
    return FrameRef(
        frame_id="ego10k/f0051/w00243/v0007/000418",
        corpus="egocentric-10k",
        corpus_rev="deadbeef",
        factory_id="0051",
        worker_id="00243",
        clip_id="0007",
        frame_index=1,
        timestamp_s=1.0,
        width=1920,
        height=1080,
        fps=30.0,
        codec="hevc",
        sample="S10k-U",
        stratum="unstratified",
        why_no_provenance=None,
    )


def _patch_calls(
    monkeypatch: pytest.MonkeyPatch, responses: list[tuple[str, int, float, float | None]]
) -> None:
    calls = iter(responses)

    def fake_call(
        self: Qwen3VLJudge, frame: FrameRef, prompt_text: str
    ) -> tuple[str, int, float, float | None]:
        return next(calls)

    monkeypatch.setattr(Qwen3VLJudge, "_call_qwen3vl", fake_call)


def test_qwen3vl_preserves_distinct_per_task_logprobs(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_calls(monkeypatch, [("2", 100, 0.0, 0.83), ("yes", 150, 0.0, 0.91)])
    result = Qwen3VLJudge().judge_frame(_frame(), "P0b")

    assert result.status == "ok"
    assert result.task_confidences == {
        "hand_count": Confidence(kind="logprob", value=0.83),
        "manipulation": Confidence(kind="logprob", value=0.91),
    }
    assert result.task_confidences["hand_count"] != result.task_confidences["manipulation"]
    # Legacy slot is unchanged: hand-count first.
    assert result.confidence == Confidence(kind="logprob", value=0.83)

    # Survives the JSON round trip the judging scripts persist through.
    dumped = result.model_dump(mode="json")
    assert dumped["task_confidences"]["manipulation"] == {"kind": "logprob", "value": 0.91}
    assert JudgeResponse.model_validate(json.loads(json.dumps(dumped))) == result


def test_qwen3vl_task_confidences_do_not_borrow_across_tasks(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_calls(monkeypatch, [("1", 100, 0.0, None), ("no", 150, 0.0, 0.77)])
    result = Qwen3VLJudge().judge_frame(_frame(), "P0b")

    # The legacy slot still falls back to the manipulation call's value...
    assert result.confidence == Confidence(kind="logprob", value=0.77)
    # ...but the per-task record says the hand-count call exposed nothing.
    assert result.task_confidences == {
        "hand_count": Confidence(kind="none", value=None),
        "manipulation": Confidence(kind="logprob", value=0.77),
    }


def test_qwen3vl_task_confidences_present_on_non_ok_frames(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_calls(monkeypatch, [("banana", 100, 0.0, 0.4), ("yes", 150, 0.0, 1.7)])
    result = Qwen3VLJudge().judge_frame(_frame(), "P0b")

    assert result.status != "ok"
    assert result.task_confidences == {
        "hand_count": Confidence(kind="logprob", value=0.4),
        "manipulation": Confidence(kind="none", value=None),  # out of [0, 1]: no usable signal
    }


def _legacy_record() -> dict[str, object]:
    return {
        "frame_id": "ego10k/f0051/w00243/v0007/000418",
        "judge": "qwen3-vl",
        "judge_rev": "rev",
        "prompt_variant": "P0b",
        "hands_visible": 2,
        "manipulation": True,
        "confidence": {"kind": "logprob", "value": 0.83},
        "raw": "2\n---\nyes",
        "status": "ok",
        "latency_ms": 250,
        "cost_usd": 0.0,
    }


def test_task_confidences_is_optional_and_legacy_records_load_unchanged() -> None:
    record = _legacy_record()
    response = JudgeResponse.model_validate(record)
    assert response.task_confidences is None
    # Every pre-existing field re-dumps as it was; the new one is appended as an explicit null.
    dumped = response.model_dump(mode="json")
    assert dumped == {**record, "task_confidences": None}
    assert list(dumped) == [*record, "task_confidences"]
    assert JudgeResponse.model_validate(dumped) == response


def test_task_confidences_rejects_unknown_task_key() -> None:
    record = {**_legacy_record(), "task_confidences": {"hand_eq2": {"kind": "none", "value": None}}}
    with pytest.raises(ValidationError, match="task_confidences"):
        JudgeResponse.model_validate(record)


@pytest.mark.parametrize("sample", ["G200-ego", "G200-epic", "G200-ego4d"])
def test_committed_gold_judged_records_still_load_without_the_new_field(sample: str) -> None:
    path = _ROOT / "data" / "gold_judged" / f"{sample}.P0b.json"
    records = json.loads(path.read_text())
    assert records
    for record in records:
        response = JudgeResponse.model_validate(record)
        # Committed runs predate the field: nothing per-task to recover from them.
        assert response.task_confidences is None
        assert response.model_dump(mode="json") == {**record, "task_confidences": None}


# --- 3. Model 1 dynamic gold cluster factor ---------------------------------------------------

_K_EPIC = 37
_N_FROZEN = 60
# Synthetic variance components, chosen only so the target is reachable; not measured values.
_EGO_RESID, _EPIC_RESID = 0.12, 0.15
_UNL_FLOOR = 4.0e-5
_POINT, _PUBLISHED = -0.02, 0.07
_EGO_SUM_P_SQ = 1.0e-3


def _dynamic(rho_epic: float, rho_ego: float = 0.0) -> dict[str, object]:
    return _gold_needed_to_exclude_dynamic(
        _POINT,
        _PUBLISHED,
        ego_resid_var=_EGO_RESID,
        rho_ego=rho_ego,
        ego_sum_p_sq=_EGO_SUM_P_SQ,
        epic_resid_var=_EPIC_RESID,
        rho_epic=rho_epic,
        epic_sum_p_sq=1.0 / _K_EPIC,
        unl_floor=_UNL_FLOOR,
    )


def _frozen(rho_epic: float) -> dict[str, object]:
    """The pre-fix call: EPIC gold factor evaluated once, at the current gold size."""
    deff_epic_frozen = 1.0 + (expected_m_tilde(_N_FROZEN, 1.0 / _K_EPIC) - 1.0) * rho_epic
    return _gold_needed_to_exclude(
        _POINT, _PUBLISHED, _EGO_RESID + deff_epic_frozen * _EPIC_RESID, _UNL_FLOOR
    )


def _variance(n: int, rho_epic: float, rho_ego: float = 0.0) -> float:
    return model1_margin_variance(
        n,
        ego_resid_var=_EGO_RESID,
        rho_ego=rho_ego,
        ego_sum_p_sq=_EGO_SUM_P_SQ,
        epic_resid_var=_EPIC_RESID,
        rho_epic=rho_epic,
        epic_sum_p_sq=1.0 / _K_EPIC,
        unl_floor=_UNL_FLOOR,
    )


@pytest.mark.parametrize("rho_epic", [0.02, 0.07, 0.10])
def test_dynamic_model1_floor_strictly_exceeds_frozen_floor_when_rho_epic_positive(
    rho_epic: float,
) -> None:
    dynamic, frozen = _dynamic(rho_epic), _frozen(rho_epic)
    frozen_floor = frozen["floor_half_width_pp"]
    dynamic_floor = dynamic["unlabelled_plus_gold_cluster_floor_half_width_pp"]
    assert isinstance(frozen_floor, float) and isinstance(dynamic_floor, float)

    assert dynamic_floor > frozen_floor
    # The unlabelled-only floor keeps its old meaning and value under the new solver.
    assert dynamic["floor_half_width_pp"] == pytest.approx(frozen_floor)
    # The extra floor is exactly the non-shrinking term rho/K * v_res_epic.
    expected = _Z * math.sqrt(_UNL_FLOOR + rho_epic / _K_EPIC * _EPIC_RESID) * 100
    assert dynamic_floor == pytest.approx(expected)
    # And the variance really does converge to it rather than to the unlabelled floor.
    assert _Z * math.sqrt(_variance(10**12, rho_epic)) * 100 == pytest.approx(dynamic_floor, rel=1e-6)


@pytest.mark.parametrize("rho_epic", [0.02, 0.07, 0.10])
def test_dynamic_model1_gold_per_arm_is_the_smallest_n_meeting_the_target(rho_epic: float) -> None:
    dynamic, frozen = _dynamic(rho_epic), _frozen(rho_epic)
    assert dynamic["achievable_by_labelling_alone"] is True
    n = dynamic["gold_per_arm"]
    n_frozen = frozen["gold_per_arm"]
    assert isinstance(n, int) and isinstance(n_frozen, int)

    target_var = (abs(_PUBLISHED - _POINT) / _Z) ** 2
    assert _variance(n, rho_epic) <= target_var
    assert _variance(n - 1, rho_epic) > target_var
    # Solving past the frozen size can only ask for more, never fewer.
    assert n_frozen > _N_FROZEN
    assert dynamic["epic_deff_gold_at_gold_per_arm"] == pytest.approx(1.0 + (n - 1) / _K_EPIC * rho_epic)
    # Solving past the frozen size asks for more: the frozen answer, checked against the variance it claimed to solve, falls short of the
    # target at its own n: that is the bug.
    assert n > n_frozen
    assert _variance(n_frozen, rho_epic) > target_var


def test_dynamic_model1_reduces_to_the_fixed_solver_when_there_is_no_clustering() -> None:
    dynamic = _dynamic(0.0)
    fixed = _gold_needed_to_exclude(_POINT, _PUBLISHED, _EGO_RESID + _EPIC_RESID, _UNL_FLOOR)
    assert dynamic["gold_per_arm"] == fixed["gold_per_arm"]
    assert dynamic["unlabelled_plus_gold_cluster_floor_half_width_pp"] == pytest.approx(
        fixed["floor_half_width_pp"]
    )
    assert dynamic["epic_deff_gold_at_gold_per_arm"] == 1.0


def test_dynamic_model1_ego_arm_uses_the_same_factor() -> None:
    rho = 0.07
    without_ego, with_ego = _dynamic(rho), _dynamic(rho, rho_ego=rho)
    floor_without = without_ego["unlabelled_plus_gold_cluster_floor_half_width_pp"]
    floor_with = with_ego["unlabelled_plus_gold_cluster_floor_half_width_pp"]
    assert isinstance(floor_without, float) and isinstance(floor_with, float)
    assert floor_with > floor_without
    expected = _Z * math.sqrt(
        _UNL_FLOOR + rho / _K_EPIC * _EPIC_RESID + _EGO_SUM_P_SQ * rho * _EGO_RESID
    ) * 100
    assert floor_with == pytest.approx(expected)
    n = with_ego["gold_per_arm"]
    assert isinstance(n, int)
    assert with_ego["ego_deff_gold_at_gold_per_arm"] == pytest.approx(gold_cluster_factor(n, _EGO_SUM_P_SQ, rho))
    # A negative ANOVA ICC is clamped to zero, as everywhere else in Model 1.
    assert _dynamic(rho, rho_ego=-0.5) == without_ego


def test_dynamic_model1_reports_unreachable_when_gold_cluster_floor_exceeds_target() -> None:
    """A target the unlabelled floor alone allows can still be out of reach once the gold
    cluster term is counted -- the frozen solver would have returned a finite n here."""
    target_var = (abs(_PUBLISHED - _POINT) / _Z) ** 2
    rho_blocking = (target_var - _UNL_FLOOR) * _K_EPIC / _EPIC_RESID * 1.01
    assert 0.0 < rho_blocking < 1.0
    assert _frozen(rho_blocking)["achievable_by_labelling_alone"] is True
    out = _dynamic(rho_blocking)
    assert out["achievable_by_labelling_alone"] is False
    assert "gold_per_arm" not in out
    blocked_floor = out["unlabelled_plus_gold_cluster_floor_half_width_pp"]
    assert isinstance(blocked_floor, float)
    assert blocked_floor > abs(_PUBLISHED - _POINT) * 100
    assert out["floor_half_width_pp"] == pytest.approx(_Z * math.sqrt(_UNL_FLOOR) * 100)


def test_model1_margin_variance_matches_the_interval_formula_at_the_current_gold_size() -> None:
    rho = 0.07
    deff = 1.0 + (expected_m_tilde(_N_FROZEN, 1.0 / _K_EPIC) - 1.0) * rho
    assert gold_cluster_factor(_N_FROZEN, 1.0 / _K_EPIC, rho) == pytest.approx(deff)
    by_hand = _EGO_RESID / _N_FROZEN + deff * _EPIC_RESID / _N_FROZEN + _UNL_FLOOR
    assert _variance(_N_FROZEN, rho) == pytest.approx(by_hand)
    with pytest.raises(ValueError):
        _variance(0, rho)
