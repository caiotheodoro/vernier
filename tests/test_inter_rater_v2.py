"""`scripts/inter_rater_v2.py` on synthetic raters, before a second rater exists.

The frames are the real, committed manifests and the judge labels are the real, committed
ones; only the human labels are synthetic. The first rater is rebuilt from the published
`r` entries of `space/public/data/frames.json` so that two parity tests can hold the script
against numbers already committed in `data/cluster_posthoc.json`.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import inter_rater_v2 as irv  # noqa: E402
from wave4_analysis import _calibration, _vendor_agreement_and_h5, newcombe_diff_ci_pp  # noqa: E402

from vernier.models import Confidence, FrameRef, HumanLabel, JudgeResponse  # noqa: E402

_T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)


def _label(frame_id: str, hands: int, manip: bool, rater: str = "r", *, pass_: str = "primary", at: datetime = _T0) -> HumanLabel:
    return HumanLabel.model_validate(
        {
            "frame_id": frame_id,
            "rater": rater,
            "pass": pass_,
            "rubric_rev": "1.2.0",
            "hands_visible": hands,
            "manipulation": manip,
            "edge_case": [],
            "difficulty": "easy",
            "note": "",
            "labelled_at": at.isoformat(),
            "seconds_spent": 5,
        }
    )


@pytest.fixture(scope="module")
def world() -> dict[str, Any]:
    frames = {f["id"]: f for f in json.loads(irv._FRAMES_PATH.read_text())}
    m153, m117 = irv.load_manifest(irv.MANIFEST_153), irv.load_manifest(irv.MANIFEST_117)
    # R1 in the committed file order, so Batch 1 is the real first 93.
    order = [r["frame_id"] for r in json.loads((_ROOT / "data/labels/caio/primary.json").read_text())][:153]
    r1 = [_label(fid, frames[fid]["r"]["h"], frames[fid]["r"]["m"], "r1") for fid in order]
    return {
        "frames": frames,
        "m153": m153,
        "m117": m117,
        "r1": r1,
        "posthoc": json.loads(irv._CLUSTER_POSTHOC_PATH.read_text()),
    }


def _run(world: dict[str, Any], r1: list[HumanLabel], r2: list[HumanLabel], adj: list[HumanLabel] | None = None, **kw: Any) -> dict[str, Any]:
    return irv.analyse(
        r1_primary=r1,
        r2_primary=r2,
        adjudication=adj or [],
        manifest_153=world["m153"],
        manifest_117=world["m117"],
        frames=world["frames"],
        posthoc=world["posthoc"],
        **kw,
    )


def _close(ours: Any, ref: Any, path: str = "") -> None:
    """Recursive comparison: exact on structure, ints, bools and strings; approximate on floats."""
    if isinstance(ref, dict):
        assert isinstance(ours, dict) and set(ours) == set(ref), path
        for key in ref:
            _close(ours[key], ref[key], f"{path}.{key}")
    elif isinstance(ref, float) and not isinstance(ref, bool):
        assert ours == pytest.approx(ref, rel=1e-9, abs=1e-9), path
    else:
        assert ours == ref, path


def _copy(labels: list[HumanLabel], rater: str = "r2") -> list[HumanLabel]:
    return [_label(lab.frame_id, lab.hands_visible, lab.manipulation, rater) for lab in labels]


def _flip(labels: list[HumanLabel], frame_ids: set[str]) -> list[HumanLabel]:
    return [
        _label(lab.frame_id, lab.hands_visible, not lab.manipulation, "r2") if lab.frame_id in frame_ids else lab
        for lab in labels
    ]


def _extension(world: dict[str, Any], rater: str) -> list[HumanLabel]:
    """Synthetic extension labels: each rater copies the vendor's stored label."""
    return [
        _label(f.frame_id, world["frames"][f.frame_id]["g"]["h"], world["frames"][f.frame_id]["g"]["m"], rater)
        for f in world["m117"]
    ]


# ── R2-G1 ────────────────────────────────────────────────────────────────────────────────


def test_g1_not_evaluated_until_r2_finishes_the_manifest(world: dict[str, Any]) -> None:
    out = _run(world, world["r1"], _copy(world["r1"])[:100])
    assert out["R2_G1"]["status"] == "not_evaluated"
    assert out["R2_G1"]["n_r2"] == 100
    assert "overall" not in out["R2_G1"]
    assert out["R2_G2"]["status"] == "not_evaluated"
    assert out["M_V2"]["status"] == "not_run"


def test_g1_identical_raters_pass_with_all_tables(world: dict[str, Any]) -> None:
    g1 = _run(world, world["r1"], _copy(world["r1"]))["R2_G1"]
    assert g1["status"] == "evaluated" and g1["decidability_gate_passed"] is True
    assert g1["overall"]["n"] == 153
    for coding in ("hand_count", "hand_ge1", "manipulation"):
        cell = g1["overall"][coding]
        assert cell["ac1"] == cell["kappa"] == cell["raw_agreement"] == 1.0
        assert cell["ac1_ci"]["lo"] == cell["ac1_ci"]["hi"] == 1.0
    assert {s: t["n"] for s, t in g1["per_corpus"].items()} == {"G200-ego": 63, "G200-epic": 60, "G200-ego4d": 30}
    assert g1["batches"]["batch_1"]["n"] == 93 and g1["batches"]["batch_2"]["n"] == 60
    assert "G200-ego4d" in g1["batches"]["note"]
    assert set(g1["gate"]["tasks"]) == {"hand_count", "manipulation"}  # hand_ge1 is not gated


def test_g1_gate_fails_when_one_task_is_below_the_bar(world: dict[str, Any]) -> None:
    ids = [lab.frame_id for lab in world["r1"]]
    g1 = _run(world, world["r1"], _flip(_copy(world["r1"]), set(ids[::2])))["R2_G1"]
    assert g1["gate"]["tasks"]["hand_count"]["passed"] is True
    assert g1["gate"]["tasks"]["manipulation"]["passed"] is False
    assert g1["gate"]["tasks"]["manipulation"]["flagged_rubric_ambiguity"] is True
    assert g1["decidability_gate_passed"] is False


def test_g1_gate_uses_the_point_estimate_and_reports_the_interval(world: dict[str, Any]) -> None:
    ids = [lab.frame_id for lab in world["r1"]]
    g1 = _run(world, world["r1"], _flip(_copy(world["r1"]), set(ids[:25])))["R2_G1"]
    task = g1["gate"]["tasks"]["manipulation"]
    assert task["ac1"] >= irv.GATE_AC1 > task["ac1_ci"]["lo"]
    assert task["passed"] is True and task["interval_excludes_failure"] is False


def test_batch_difference_sees_disagreement_confined_to_batch_2(world: dict[str, Any]) -> None:
    batch_2 = {lab.frame_id for lab in world["r1"][93:]}
    g1 = _run(world, world["r1"], _flip(_copy(world["r1"]), set(sorted(batch_2)[:20])))["R2_G1"]
    assert g1["batches"]["batch_1"]["manipulation"]["ac1"] == 1.0
    assert g1["batches"]["ac1_batch_2_minus_batch_1"]["manipulation"] < 0
    assert g1["batches"]["ac1_batch_2_minus_batch_1"]["hand_count"] == 0


def test_split_batches_rejects_a_first_batch_outside_the_manifest(world: dict[str, Any]) -> None:
    ids = {f.frame_id for f in world["m153"]}
    with pytest.raises(ValueError):
        irv.split_batches([_label("not-a-frame", 1, True)] + world["r1"], ids)


# ── consensus and adjudication ───────────────────────────────────────────────────────────


def test_judge_numbers_are_withheld_until_adjudication(world: dict[str, Any]) -> None:
    flipped = {world["r1"][0].frame_id, world["r1"][1].frame_id}
    out = _run(world, world["r1"], _flip(_copy(world["r1"]), flipped))
    assert out["R2_G1"]["status"] == "evaluated"
    assert sorted(out["disagreements"]["V2-R2-153"]) == sorted(flipped)
    assert out["disagreements"]["n_awaiting_adjudication"] == 2
    assert out["R2_G2"]["status"] == "withheld_pending_adjudication"
    assert "against_r2_alone" not in out["R2_G2"]


def test_skipping_adjudication_reports_consensus_as_not_evaluated(world: dict[str, Any]) -> None:
    flipped = {world["r1"][0].frame_id}
    out = _run(world, world["r1"], _flip(_copy(world["r1"]), flipped), adjudication_skipped=True)
    g2 = out["R2_G2"]
    assert g2["status"] == "evaluated"
    assert g2["against_consensus"]["status"] == "not_evaluated"
    assert g2["against_r2_alone"]["n"] == 153
    assert g2["exact_agreement_subset_descriptive"]["n"] == 152
    assert "verdicts" not in g2["exact_agreement_subset_descriptive"]["judges"]["qwen3-vl"]


def test_adjudicated_record_replaces_both_raters_on_both_tasks() -> None:
    r1 = {"a": _label("a", 2, True), "b": _label("b", 1, True)}
    r2 = {"a": _label("a", 2, True), "b": _label("b", 1, False)}
    adj = {"b": _label("b", 0, False, "adjudication")}
    gold, info = irv.consensus_gold(r1, r2, adj, ["a", "b"])
    assert gold is not None and info["status"] == "evaluated"
    assert (gold["b"].hands_visible, gold["b"].manipulation) == (0, False)  # hand count too
    assert gold["a"] is r1["a"]
    assert (info["n_agree"], info["n_disagree"], info["n_adjudicated"]) == (1, 1, 1)
    none, info = irv.consensus_gold(r1, r2, {}, ["a", "b"])
    assert none is None and info["status"] == "not_evaluated"


def test_disagreement_manifest_carries_frame_identity_only(world: dict[str, Any], tmp_path: Path) -> None:
    flipped = {world["r1"][0].frame_id, world["r1"][5].frame_id}
    out = _run(world, world["r1"], _flip(_copy(world["r1"]), flipped))
    written = irv.write_disagreement_manifests(out, {"V2-R2-153": world["m153"], "V2-EXTRA-117": world["m117"]}, tmp_path)
    assert [Path(p).name for p in written] == ["V2-ADJUDICATE-153.json"]
    records = json.loads(Path(written[0]).read_text())
    assert {r["frame_id"] for r in records} == flipped
    assert all(set(r) == set(FrameRef.model_fields) for r in records)
    by_id = {f.frame_id: f for f in world["m153"]}
    assert all(FrameRef.model_validate(r) == by_id[r["frame_id"]] for r in records)


# ── R2-G2 ────────────────────────────────────────────────────────────────────────────────


def test_error_direction_reproduces_the_committed_table_when_the_reference_is_r1(world: dict[str, Any]) -> None:
    """With R2 == R1 the table against `R2` alone is the committed one against `R1`."""
    g2 = _run(world, world["r1"], _copy(world["r1"]))["R2_G2"]
    committed = world["posthoc"]["error_direction_both_judges"]["judges"]
    for judge in ("gemini-2.5-flash", "qwen3-vl"):
        ours = g2["against_r2_alone"]["judges"][judge]
        _close(ours["overall"], committed[judge]["overall"])
        _close(ours["per_corpus"], committed[judge]["per_corpus"])
        assert g2["against_consensus"]["judges"][judge]["overall"] == ours["overall"]
        for task in irv.VERDICT_TASKS:
            cell = committed[judge]["overall"][task]
            over, under = cell["over"] / cell["at_risk_over"], cell["under"] / cell["at_risk_under"]
            want = "replicated" if over > under and cell["fisher_p"] < 0.05 else "not_replicated"
            assert ours["verdicts"][task]["verdict"] == want
    epic = g2["against_r2_alone"]["judges"]["gemini-2.5-flash"]["epic_kitchens_manipulation_cell"]
    cell = committed["gemini-2.5-flash"]["per_corpus"]["epic-kitchens-100"]["manipulation"]
    assert epic["under_calls_exceed_over_calls"] == (
        cell["under"] / cell["at_risk_under"] > cell["over"] / cell["at_risk_over"]
    )


def test_a_reference_equal_to_the_judge_has_no_errors_and_does_not_replicate(world: dict[str, Any]) -> None:
    frames = world["frames"]
    r2 = [_label(lab.frame_id, frames[lab.frame_id]["q"]["h"], frames[lab.frame_id]["q"]["m"], "r2") for lab in world["r1"]]
    out = _run(world, world["r1"], r2, adjudication_skipped=True)
    qwen = out["R2_G2"]["against_r2_alone"]["judges"]["qwen3-vl"]
    for task in irv.VERDICT_TASKS:
        assert qwen["overall"][task]["over"] == qwen["overall"][task]["under"] == 0
        assert qwen["verdicts"][task]["verdict"] == "not_replicated"
        assert out["R2_G2"]["upper_bound_framing"][task]["permitted"] is False


@pytest.mark.parametrize(
    ("cell", "want"),
    [
        ({"over": 8, "at_risk_over": 20, "under": 2, "at_risk_under": 100, "fisher_p": 0.001}, "replicated"),
        ({"over": 8, "at_risk_over": 20, "under": 2, "at_risk_under": 100, "fisher_p": 0.05}, "not_replicated"),
        ({"over": 2, "at_risk_over": 100, "under": 8, "at_risk_under": 20, "fisher_p": 0.001}, "not_replicated"),
        ({"over": 0, "at_risk_over": 0, "under": 2, "at_risk_under": 100, "fisher_p": 1.0}, "not_replicated"),
    ],
)
def test_replication_rule(cell: dict[str, Any], want: str) -> None:
    assert irv._replicated(cell)["verdict"] == want


def test_upper_bound_framing_needs_the_gate_and_both_judges() -> None:
    def against(g: str, q: str) -> dict[str, Any]:
        return {"judges": {j: {"verdicts": {t: {"verdict": v} for t in irv.VERDICT_TASKS}} for j, v in (("gemini-2.5-flash", g), ("qwen3-vl", q))}}

    assert irv.upper_bound_framing(True, against("replicated", "replicated"))["manipulation"]["permitted"] is True
    assert irv.upper_bound_framing(False, against("replicated", "replicated"))["manipulation"]["permitted"] is False
    assert irv.upper_bound_framing(True, against("replicated", "not_replicated"))["hand_ge1"]["permitted"] is False


# ── M-V2 ─────────────────────────────────────────────────────────────────────────────────


def test_m_v2_not_run_on_a_partial_extension(world: dict[str, Any]) -> None:
    r1 = world["r1"] + _extension(world, "r1")
    r2 = _copy(world["r1"]) + _extension(world, "r2")[:116]
    m = _run(world, r1, r2)["M_V2"]
    assert m["status"] == "not_run" and (m["n_r1"], m["n_r2"]) == (117, 116)
    assert "gold" not in m


def test_m_v2_runs_at_120_per_arm_on_all_three_golds(world: dict[str, Any]) -> None:
    out = _run(world, world["r1"] + _extension(world, "r1"), _copy(world["r1"]) + _extension(world, "r2"))
    m = out["M_V2"]
    assert m["status"] == "evaluated" and m["registered_gold"] == "consensus"
    assert out["R2_G1"]["overall"]["n"] == 153  # the gate stays on the 153
    assert out["R2_G1"]["all_dual_labelled_descriptive"]["n"] == 270
    for gold in ("consensus", "r2_alone", "r1_alone"):
        primary = m["gold"][gold]["delta_manip"]
        assert primary["n_gold"] == {"G200-ego": 120, "G200-epic": 120}
        assert primary["theta_ego"]["n_unlabelled"] == primary["theta_epic"]["n_unlabelled"] == 9800
        assert set(primary["intervals_pp"]) == {
            "iid_ppi", "model1_low_0.02", "model1_matched_ego_anova", "model1_high_0.10", "model2_direct_deff",
        }
        iid = primary["intervals_pp"]["iid_ppi"]
        for name, ci in primary["intervals_pp"].items():
            assert ci["hi"] - ci["lo"] >= iid["hi"] - iid["lo"] - 1e-9, name  # iid is the narrowest
        assert m["gold"][gold]["delta_ge1h"]["verdict"] is None  # secondary carries no verdict
        assert set(primary["verdict"]["per_interval"]) == set(primary["intervals_pp"])
    assert m["gold"]["consensus"]["delta_manip"] == m["gold"]["r1_alone"]["delta_manip"]  # raters identical
    assert m["registered_verdict"] == m["gold"]["consensus"]["delta_manip"]["verdict"]


def test_margin_intervals_reproduce_the_committed_sensitivity_at_the_committed_n(world: dict[str, Any]) -> None:
    """At R1's 153 labels the recomputed intervals are the ones in `data/cluster_posthoc.json`."""
    sample_of = {f.frame_id: f.sample for f in world["m153"]}
    by_arm = {s: [lab for lab in world["r1"] if sample_of[lab.frame_id] == s] for s in irv.M_V2_ARMS}
    committed = world["posthoc"]["evaluation_cluster_sensitivity"]["arms"]["vendor_full_arm"]["egocentric_minus_epic_margin"]
    for task in ("manipulation", "hand_count"):
        ours = irv.margin_intervals(by_arm, task, irv.cluster_parameters(world["posthoc"], task))
        ref = committed[task]
        assert ours["delta_pp"] == pytest.approx(ref["corrected_margin_pp"])
        assert ours["published_margin_pp"] == pytest.approx(ref["published_margin_pp"])
        assert ours["intervals_pp"]["iid_ppi"]["lo"] == pytest.approx(ref["iid_ci_pp"]["lo"], abs=1e-6)
        assert ours["intervals_pp"]["iid_ppi"]["hi"] == pytest.approx(ref["iid_ci_pp"]["hi"], abs=1e-6)
        assert ours["intervals_pp"]["model2_direct_deff"] == pytest.approx(ref["model2_direct_deff"]["ci_pp"])
        grid = {g["scenario"]: g["margin_ci_pp"] for g in ref["model1_epic_k37_grid"]}
        for scenario, ci in grid.items():
            assert ours["intervals_pp"][f"model1_{scenario}"] == pytest.approx(ci)


@pytest.mark.parametrize(
    ("lo", "hi", "want"),
    [
        (-5.0, 3.0, (True, False, False)),
        (1.0, 5.0, (True, True, False)),  # leads, by less than published
        (-2.0, 9.0, (False, False, True)),
        (7.0, 12.0, (False, True, False)),  # wholly above the published margin
        (0.0, 6.62, (False, False, True)),  # both bounds are inclusive in "unresolved"
    ],
)
def test_decision_rule(lo: float, hi: float, want: tuple[bool, bool, bool]) -> None:
    d = irv.decision(lo, hi, 6.62)
    assert (d["published_margin_excluded"], d["lead_confirmed"], d["unresolved"]) == want


def test_verdict_is_robust_only_if_it_holds_under_every_interval() -> None:
    result: dict[str, Any] = {
        "published_margin_pp": 6.62,
        "intervals_pp": {
            "iid_ppi": {"lo": -4.0, "hi": 5.0},
            "model1_low_0.02": {"lo": -5.0, "hi": 6.0},
            "model2_direct_deff": {"lo": -6.0, "hi": 7.0},
        },
    }
    v = irv.manipulation_verdict(result)
    assert v["registered"]["published_margin_excluded"] is True
    assert v["robust_to_clustering"] == {"published_margin_excluded": False}
    result["intervals_pp"]["model2_direct_deff"]["hi"] = 6.5
    assert irv.manipulation_verdict(result)["robust_to_clustering"] == {"published_margin_excluded": True}


# ── CLI and the optional retest ──────────────────────────────────────────────────────────


def _write_store(root: Path, rater: str, labels: list[HumanLabel], pass_: str = "primary") -> None:
    (root / rater).mkdir(parents=True, exist_ok=True)
    (root / rater / f"{pass_}.json").write_text(json.dumps([lab.model_dump(mode="json", by_alias=True) for lab in labels]))


def test_cli_end_to_end_on_a_synthetic_label_root(world: dict[str, Any], tmp_path: Path) -> None:
    flipped = {world["r1"][3].frame_id}
    _write_store(tmp_path, "r1", world["r1"])
    _write_store(tmp_path, "r2", _flip(_copy(world["r1"]), flipped))
    late = [_label(lab.frame_id, lab.hands_visible, lab.manipulation, "r2", pass_="retest", at=_T0 + timedelta(days=8)) for lab in world["r1"][:10]]
    early = [_label(lab.frame_id, lab.hands_visible, lab.manipulation, "r2", pass_="retest", at=_T0 + timedelta(days=1)) for lab in world["r1"][10:20]]
    _write_store(tmp_path, "r2", late + early, "retest")
    out = tmp_path / "out.json"
    argv = ["--r1", "r1", "--r2", "r2", "--out", str(out), "--label-root", str(tmp_path), "--disagreement-manifest-dir", str(tmp_path)]

    assert irv.main(argv) == 0
    report = json.loads(out.read_text())
    assert report["prereg_sha256"] == irv.PREREG_SHA_PATH.read_text().split()[0]
    assert report["R2_G2"]["status"] == "withheld_pending_adjudication"
    assert [Path(p).name for p in report["disagreement_manifests_written"]] == ["V2-ADJUDICATE-153.json"]
    assert report["optional_retest"]["r2"]["n_pairs"] == 10  # the one-day pairs do not count
    assert report["optional_retest"]["r2"]["median_gap_days"] == pytest.approx(8.0)
    assert report["optional_retest"]["r1"]["status"] == "not_run"

    first = world["r1"][3]
    _write_store(tmp_path, "adjudication", [_label(first.frame_id, first.hands_visible, first.manipulation, "adjudication")])
    assert irv.main(argv) == 0
    report = json.loads(out.read_text())
    assert report["R2_G2"]["status"] == "evaluated"
    assert report["R2_G2"]["against_consensus"]["n"] == 153
    assert report["disagreement_manifests_written"] == []
    assert report["M_V2"]["status"] == "not_run"


def test_cli_refuses_one_rater_twice() -> None:
    with pytest.raises(SystemExit):
        irv.main(["--r1", "caio", "--r2", "caio"])


# ── the wave-4 blocks this worker also owns ──────────────────────────────────────────────


def _response(frame_id: str, hands: int, manip: bool, conf: float) -> JudgeResponse:
    return JudgeResponse(
        frame_id=frame_id, judge="qwen3-vl", judge_rev="rev", prompt_variant="P0b",
        hands_visible=hands,  # type: ignore[arg-type]
        manipulation=manip, confidence=Confidence(kind="logprob", value=conf),
        raw="raw", status="ok", latency_ms=1, cost_usd=0.0,
    )


def test_manipulation_ece_is_retracted_when_only_the_shared_slot_exists() -> None:
    primary = [_label(f"f{i}", 1, True) for i in range(4)]
    result = _calibration(primary, {"G200-ego": [_response(f"f{i}", 1, True, 0.95) for i in range(4)]})
    assert result["hand_count"]["n"] == 4 and "ece" in result["hand_count"]
    assert result["manipulation"]["status"] == "retracted_logprob_overwrite"
    assert result["manipulation"]["n"] == 0 and "ece" not in result["manipulation"]
    assert "D097" in result["manipulation"]["why_absent"]


def test_manipulation_ece_is_computed_from_its_own_logprob_when_present() -> None:
    if "task_confidences" not in JudgeResponse.model_fields:
        pytest.skip("JudgeResponse.task_confidences is not on this tree yet")
    primary = [_label(f"f{i}", 1, True) for i in range(4)]
    responses = [
        _response(f"f{i}", 1, True, 0.95).model_copy(
            update={"task_confidences": {"hand_count": Confidence(kind="logprob", value=0.95), "manipulation": Confidence(kind="logprob", value=0.55)}}
        )
        for i in range(4)
    ]
    result = _calibration(primary, {"G200-ego": responses})
    assert result["manipulation"]["n"] == 4
    assert result["manipulation"]["ece"] == pytest.approx(0.45)
    assert result["hand_count"]["ece"] == pytest.approx(0.05)


def test_vendor_h5_counts_errors_per_arm_with_a_newcombe_interval() -> None:
    primary = [_label(f"e{i}", 2, True) for i in range(10)] + [_label(f"k{i}", 2, True) for i in range(10)]
    vendor = [
        JudgeResponse(
            frame_id=lab.frame_id, judge="gemini-2.5-flash", judge_rev="stored", prompt_variant="P0b",
            hands_visible=2, manipulation=lab.frame_id not in {"e0", "e1", "e2", "k0"},
            confidence=Confidence(kind="none", value=None), raw="stored", status="ok", latency_ms=0, cost_usd=0.0,
        )
        for lab in primary
    ]
    ids: dict[Any, set[str]] = {"G200-ego": {f"e{i}" for i in range(10)}, "G200-epic": {f"k{i}" for i in range(10)}}
    block = _vendor_agreement_and_h5(primary, vendor, ids)
    h5 = block["H5"]
    assert (h5["egocentric"]["n_errors"], h5["epic_kitchens"]["n_errors"]) == (3, 1)
    assert h5["diff_pp"] == pytest.approx(-20.0) and h5["holds"] is False
    assert h5["diff_ci_pp"]["lo"] < h5["diff_pp"] < h5["diff_ci_pp"]["hi"]
    assert block["agreement"]["hand_ge1"]["raw_agreement"] == 1.0
    assert block["agreement"]["manipulation"]["raw_agreement"] == pytest.approx(0.8)


def test_newcombe_interval_is_built_from_scipy_wilson_limits() -> None:
    """Checked against an independent Wilson implementation, not against a remembered value."""
    from scipy.stats import binomtest

    k_a, n_a, k_b, n_b = 56, 70, 48, 80
    a = binomtest(k_a, n_a).proportion_ci(confidence_level=0.95, method="wilson")
    b = binomtest(k_b, n_b).proportion_ci(confidence_level=0.95, method="wilson")
    p_a, p_b = k_a / n_a, k_b / n_b
    lo = (p_a - p_b) - ((p_a - a.low) ** 2 + (b.high - p_b) ** 2) ** 0.5
    hi = (p_a - p_b) + ((a.high - p_a) ** 2 + (p_b - b.low) ** 2) ** 0.5
    ci = newcombe_diff_ci_pp(k_a, n_a, k_b, n_b)
    assert ci["lo"] == pytest.approx(lo * 100) and ci["hi"] == pytest.approx(hi * 100)
    # Antisymmetric in the arms, and inside [-100, 100] at the boundary where Wald collapses.
    swapped = newcombe_diff_ci_pp(k_b, n_b, k_a, n_a)
    assert (swapped["lo"], swapped["hi"]) == (pytest.approx(-ci["hi"]), pytest.approx(-ci["lo"]))
    edge = newcombe_diff_ci_pp(0, 10, 10, 10)
    assert -100 <= edge["lo"] < edge["hi"] < 0
