"""Before a manifest is finished, `scripts/inter_rater_v2.py` compares nothing on it (D140).

`docs/PREREG-V2.md` computes R2-G1 first, over the whole manifest, says that is what identifies
the disagreeing frames, and puts adjudication of a manifest after both raters have finished it.
The rehearsal (D135) found the script naming the frames two stores already differ on while the
second rater was still labelling: conflict C3 of `docs/R2-RUNBOOK.md`.

The property held here is stronger than "no frame id is printed". A run in the middle of a pass
is a function of *which* frames each rater has labelled and of nothing either of them answered:
two stores with the same frames and different answers give the same report, byte for byte. A
report that leaked a count, a rate or a list would differ between them.

Every label below is synthetic and lives in memory or under pytest's temporary directory. The
first rater's committed store is read only for its frame order, as in
`tests/test_inter_rater_v2.py`, whose helpers are repeated here; no answer of a real rater is compared with anything.
"""

from __future__ import annotations

import inspect
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import inter_rater_v2 as irv  # noqa: E402

from vernier.models import HumanLabel  # noqa: E402

STEMS = ("V2-R2-153", "V2-EXTRA-117")
_ANSWERS = [(0, False), (1, False), (1, True), (2, False), (2, True)]
_T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)


def _label(frame_id: str, hands: int, manip: bool, rater: str = "r") -> HumanLabel:
    return HumanLabel.model_validate(
        {
            "frame_id": frame_id,
            "rater": rater,
            "pass": "primary",
            "rubric_rev": "1.2.0",
            "hands_visible": hands,
            "manipulation": manip,
            "edge_case": [],
            "difficulty": "easy",
            "note": "",
            "labelled_at": _T0.isoformat(),
            "seconds_spent": 5,
        }
    )


def _run(world: dict[str, Any], r1: list[HumanLabel], r2: list[HumanLabel]) -> dict[str, Any]:
    return irv.analyse(
        r1_primary=r1,
        r2_primary=r2,
        adjudication=[],
        manifest_153=world["m153"],
        manifest_117=world["m117"],
        frames=world["frames"],
        posthoc=world["posthoc"],
    )


def _write_store(root: Path, rater: str, labels: list[HumanLabel]) -> None:
    (root / rater).mkdir(parents=True, exist_ok=True)
    (root / rater / "primary.json").write_text(json.dumps([lab.model_dump(mode="json", by_alias=True) for lab in labels]))


@pytest.fixture(scope="module")
def world() -> dict[str, Any]:
    frames = {f["id"]: f for f in json.loads(irv._FRAMES_PATH.read_text())}
    m153, m117 = irv.load_manifest(irv.MANIFEST_153), irv.load_manifest(irv.MANIFEST_117)
    order = [r["frame_id"] for r in json.loads((_ROOT / "data/labels/caio/primary.json").read_text())][:153]
    return {
        "frames": frames,
        "m153": m153,
        "m117": m117,
        "order_153": order,
        "order_117": sorted(f.frame_id for f in m117),
        "posthoc": json.loads(irv._CLUSTER_POSTHOC_PATH.read_text()),
    }


def _answers(frame_ids: list[str], rater: str, seed: int) -> list[HumanLabel]:
    """Arbitrary answers, a function of the seed: nothing here is anyone's opinion of a frame."""
    rng = random.Random(seed)
    return [_label(fid, *rng.choice(_ANSWERS), rater) for fid in frame_ids]


def _all_ids(world: dict[str, Any]) -> set[str]:
    return set(world["order_153"]) | set(world["order_117"])


def _strings(node: Any) -> list[str]:
    if isinstance(node, dict):
        return [s for k, v in node.items() for s in [str(k), *_strings(v)]]
    if isinstance(node, list):
        return [s for v in node for s in _strings(v)]
    return [node] if isinstance(node, str) else []


def _names_a_frame(report: dict[str, Any], frame_ids: set[str]) -> bool:
    return any(fid in text for text in _strings(report) for fid in frame_ids)


# ── the first stage ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("n_done", [0, 1, 40, 152])
def test_mid_pass_report_does_not_depend_on_any_answer(world: dict[str, Any], n_done: int) -> None:
    """Same frames labelled, different answers by both raters: the same bytes."""
    done = world["order_153"][:n_done]
    reports = [
        _run(world, _answers(world["order_153"], "r1", seed), _answers(done, "r2", seed + 100))
        for seed in (1, 2, 3)
    ]
    assert len({json.dumps(r, sort_keys=True) for r in reports}) == 1
    report = reports[0]
    assert report["R2_G1"]["status"] == "not_evaluated" and report["R2_G1"]["n_r2"] == n_done
    assert report["R2_G2"]["status"] == "not_evaluated" and report["M_V2"]["status"] == "not_run"


@pytest.mark.parametrize("n_done", [1, 40, 152])
def test_mid_pass_report_names_no_frame_and_counts_no_difference(world: dict[str, Any], n_done: int) -> None:
    r1 = _answers(world["order_153"], "r1", 7)
    # The second rater differs from the first on every frame typed so far.
    r2 = [_label(lab.frame_id, lab.hands_visible, not lab.manipulation, "r2") for lab in r1[:n_done]]
    report = _run(world, r1, r2)
    block = report["disagreements"]
    assert block["V2-R2-153"] == [] and block["V2-EXTRA-117"] == []
    assert block["n_awaiting_adjudication"] == 0
    assert {stem: block["identification"][stem]["status"] for stem in STEMS} == {
        "V2-R2-153": irv.WITHHELD_UNTIL_G1,
        "V2-EXTRA-117": irv.WITHHELD_UNTIL_G1,
    }
    assert not _names_a_frame(report, _all_ids(world))
    # What is left is how far each rater has got, and it is the only place n_done shows.
    assert block["identification"]["V2-R2-153"] == {
        "status": irv.WITHHELD_UNTIL_G1, "n_manifest": 153, "n_r1": 153, "n_r2": n_done,
    }


def test_mid_pass_report_is_the_same_whichever_rater_is_behind(world: dict[str, Any]) -> None:
    """The first rater finishing late is the same situation: nothing is compared."""
    r2 = _answers(world["order_153"], "r2", 5)
    reports = [_run(world, _answers(world["order_153"][:93], "r1", seed), r2) for seed in (1, 2)]
    assert reports[0] == reports[1]
    assert reports[0]["disagreements"]["identification"]["V2-R2-153"]["status"] == irv.WITHHELD_UNTIL_G1
    assert not _names_a_frame(reports[0], _all_ids(world))


def test_the_answers_are_not_compared_before_R2_G1_is_evaluated(world: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Not computed and then hidden: the comparing functions are not reached at all."""

    def _never(*_: Any, **__: Any) -> Any:
        raise AssertionError("two raters' answers were compared before the manifest was finished")

    for name in ("disagreeing_frames", "agreement_table", "consensus_gold", "exact_agreement_subset", "error_direction", "_coding_value"):
        monkeypatch.setattr(irv, name, _never)
    r1 = _answers(world["order_153"], "r1", 1)
    report = _run(world, r1, _answers(world["order_153"][:152], "r2", 2))
    assert report["R2_G1"]["status"] == "not_evaluated"


def test_R2_G1_is_computed_before_any_frame_is_identified(world: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    for name in ("r2_g1", "disagreeing_frames", "consensus_gold", "error_direction"):
        original = getattr(irv, name)

        def _spy(*args: Any, _name: str = name, _original: Any = original, **kwargs: Any) -> Any:
            calls.append(_name)
            return _original(*args, **kwargs)

        monkeypatch.setattr(irv, name, _spy)
    r1 = _answers(world["order_153"], "r1", 1)
    r2 = [_label(lab.frame_id, lab.hands_visible, lab.manipulation, "r2") for lab in r1]
    r2[0] = _label(r1[0].frame_id, r1[0].hands_visible, not r1[0].manipulation, "r2")
    report = _run(world, r1, r2)
    assert calls[0] == "r2_g1" and "disagreeing_frames" in calls
    assert report["R2_G2"]["status"] == "withheld_pending_adjudication"
    assert "error_direction" not in calls  # no judge-against-human number before adjudication


def test_the_boundary_is_the_last_frame(world: dict[str, Any]) -> None:
    """152 of 153: nothing. 153 of 153: R2-G1 evaluated and exactly the differing frames named."""
    r1 = _answers(world["order_153"], "r1", 3)
    differing = {r1[0].frame_id, r1[77].frame_id, r1[152].frame_id}
    r2 = [
        _label(lab.frame_id, lab.hands_visible, (not lab.manipulation) if lab.frame_id in differing else lab.manipulation, "r2")
        for lab in r1
    ]
    short = _run(world, r1, r2[:152])
    assert short["disagreements"]["V2-R2-153"] == [] and short["R2_G1"]["status"] == "not_evaluated"
    full = _run(world, r1, r2)
    assert full["R2_G1"]["status"] == "evaluated"
    assert full["disagreements"]["identification"]["V2-R2-153"]["status"] == irv.IDENTIFIED
    assert set(full["disagreements"]["V2-R2-153"]) == differing
    assert full["disagreements"]["n_awaiting_adjudication"] == 3
    # The order of the store's records is not what decides it.
    assert _run(world, r1, list(reversed(r2)))["disagreements"] == full["disagreements"]


def test_a_label_outside_the_manifests_does_not_finish_a_pass(world: dict[str, Any]) -> None:
    r1 = _answers(world["order_153"], "r1", 3)
    r2 = _answers(world["order_153"][:152], "r2", 4) + [_label("not-a-frame", 1, True, "r2")]
    report = _run(world, r1, r2)
    assert report["R2_G1"]["status"] == "not_evaluated"
    assert report["n_labels_outside_manifests"]["r2"] == 1
    assert report["disagreements"]["V2-R2-153"] == []


# ── the extension: adjudication is per manifest ──────────────────────────────────────────


def _stage_1(world: dict[str, Any]) -> tuple[list[HumanLabel], list[HumanLabel], set[str]]:
    r1 = _answers(world["order_153"], "r1", 11)
    differing = {r1[4].frame_id}
    r2 = [
        _label(lab.frame_id, lab.hands_visible, (not lab.manipulation) if lab.frame_id in differing else lab.manipulation, "r2")
        for lab in r1
    ]
    return r1, r2, differing


@pytest.mark.parametrize(("n_r1", "n_r2"), [(117, 1), (117, 116), (60, 117), (30, 30), (0, 117)])
def test_partial_extension_report_does_not_depend_on_any_extension_answer(world: dict[str, Any], n_r1: int, n_r2: int) -> None:
    r1, r2, differing = _stage_1(world)
    ext = world["order_117"]
    reports = [
        _run(world, r1 + _answers(ext[:n_r1], "r1", seed), r2 + _answers(ext[:n_r2], "r2", seed + 100))
        for seed in (1, 2, 3)
    ]
    assert len({json.dumps(r, sort_keys=True) for r in reports}) == 1
    report = reports[0]
    block = report["disagreements"]
    assert block["identification"]["V2-R2-153"]["status"] == irv.IDENTIFIED
    assert block["identification"]["V2-EXTRA-117"] == {
        "status": irv.WITHHELD_UNTIL_COMPLETE, "n_manifest": 117, "n_r1": n_r1, "n_r2": n_r2,
    }
    assert set(block["V2-R2-153"]) == differing and block["V2-EXTRA-117"] == []
    assert block["n_awaiting_adjudication"] == len(differing)
    assert not _names_a_frame(report, set(ext))
    assert "all_dual_labelled_descriptive" not in report["R2_G1"]
    assert report["M_V2"]["status"] == "not_run"


def test_extension_frames_are_identified_once_both_raters_finish_it(world: dict[str, Any]) -> None:
    r1, r2, differing = _stage_1(world)
    ext = world["order_117"]
    e1 = _answers(ext, "r1", 21)
    flipped = {ext[0], ext[50]}
    e2 = [
        _label(lab.frame_id, lab.hands_visible, (not lab.manipulation) if lab.frame_id in flipped else lab.manipulation, "r2")
        for lab in e1
    ]
    report = _run(world, r1 + e1, r2 + e2)
    block = report["disagreements"]
    assert block["identification"]["V2-EXTRA-117"]["status"] == irv.IDENTIFIED
    assert set(block["V2-EXTRA-117"]) == flipped and set(block["V2-R2-153"]) == differing
    assert block["n_awaiting_adjudication"] == 3
    assert report["R2_G1"]["all_dual_labelled_descriptive"]["n"] == 270
    assert report["M_V2"]["status"] == "withheld_pending_adjudication"


def test_a_finished_extension_is_not_identified_before_the_first_stage(world: dict[str, Any]) -> None:
    """R2-G1 comes first: both raters done with the extension, the first stage one frame short."""
    r1, r2, _ = _stage_1(world)
    ext = world["order_117"]
    reports = [
        _run(world, r1 + _answers(ext, "r1", seed), r2[:152] + _answers(ext, "r2", seed + 100)) for seed in (1, 2)
    ]
    assert reports[0] == reports[1]
    block = reports[0]["disagreements"]
    assert block["identification"]["V2-EXTRA-117"]["status"] == irv.WITHHELD_UNTIL_G1
    assert block["V2-EXTRA-117"] == [] and block["n_awaiting_adjudication"] == 0
    assert not _names_a_frame(reports[0], _all_ids(world))


# ── what reaches the disk and the terminal ───────────────────────────────────────────────


def _argv(tmp_path: Path) -> list[str]:
    return ["--r1", "r1", "--r2", "r2", "--out", str(tmp_path / "out.json"), "--label-root", str(tmp_path), "--disagreement-manifest-dir", str(tmp_path)]


def _tree(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_cli_mid_pass_writes_no_manifest_and_prints_no_frame(world: dict[str, Any], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    r1 = _answers(world["order_153"], "r1", 1)
    outputs = []
    for seed in (1, 2):
        _write_store(tmp_path, "r1", r1)
        # Every frame typed so far differs from the first rater's answer in one run, none in the other.
        partial = [_label(lab.frame_id, lab.hands_visible, lab.manipulation if seed == 1 else not lab.manipulation, "r2") for lab in r1[:60]]
        _write_store(tmp_path, "r2", partial)
        before = _tree(tmp_path)
        assert irv.main(_argv(tmp_path)) == 0
        after = _tree(tmp_path)
        assert {k: v for k, v in after.items() if k != "out.json"} == {k: v for k, v in before.items() if k != "out.json"}
        assert not list(tmp_path.glob("V2-ADJUDICATE-*"))
        captured = capsys.readouterr()
        outputs.append((after["out.json"], captured.out, captured.err))
        report = json.loads(after["out.json"])
        assert report["disagreement_manifests_written"] == [] and report["premature_adjudication_manifests"] == []
        assert not _names_a_frame(report, _all_ids(world))
        assert not any(fid in captured.out + captured.err for fid in _all_ids(world))
        assert f"disagreeing frames of V2-R2-153: {irv.WITHHELD_UNTIL_G1}" in captured.out
    assert outputs[0] == outputs[1]  # report, stdout and stderr: the same bytes for either store


def test_cli_fails_on_an_adjudication_manifest_left_from_a_mid_pass_run(world: dict[str, Any], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """What the script wrote before D140 when run early. It is reported, the run fails, and the
    file is neither read, rewritten nor removed."""
    r1 = _answers(world["order_153"], "r1", 1)
    _write_store(tmp_path, "r1", r1)
    _write_store(tmp_path, "r2", _answers(world["order_153"][:60], "r2", 2))
    leftover = tmp_path / "V2-ADJUDICATE-153.json"
    leftover.write_text("left by an earlier run\n")
    assert irv.main(_argv(tmp_path)) == 2
    captured = capsys.readouterr()
    assert str(leftover) in captured.err and "not the adjudication manifest" in captured.err
    assert leftover.read_text() == "left by an earlier run\n"
    report = json.loads((tmp_path / "out.json").read_text())
    assert report["premature_adjudication_manifests"] == [str(leftover)]
    assert report["disagreement_manifests_written"] == []

    # Once the pass is complete the run writes the adjudication manifest over it and exits 0.
    r2 = [_label(lab.frame_id, lab.hands_visible, lab.manipulation, "r2") for lab in r1]
    r2[9] = _label(r1[9].frame_id, r1[9].hands_visible, not r1[9].manipulation, "r2")
    _write_store(tmp_path, "r2", r2)
    assert irv.main(_argv(tmp_path)) == 0
    assert [r["frame_id"] for r in json.loads(leftover.read_text())] == [r1[9].frame_id]
    assert json.loads((tmp_path / "out.json").read_text())["premature_adjudication_manifests"] == []


def test_cli_partial_extension_writes_only_the_first_stage_manifest(world: dict[str, Any], tmp_path: Path) -> None:
    r1, r2, differing = _stage_1(world)
    ext = world["order_117"]
    e1 = _answers(ext, "r1", 31)
    e2 = [_label(lab.frame_id, lab.hands_visible, not lab.manipulation, "r2") for lab in e1[:116]]  # all differ
    _write_store(tmp_path, "r1", r1 + e1)
    _write_store(tmp_path, "r2", r2 + e2)
    assert irv.main(_argv(tmp_path)) == 0
    assert sorted(p.name for p in tmp_path.glob("V2-ADJUDICATE-*")) == ["V2-ADJUDICATE-153.json"]
    assert {r["frame_id"] for r in json.loads((tmp_path / "V2-ADJUDICATE-153.json").read_text())} == differing
    report = json.loads((tmp_path / "out.json").read_text())
    assert not _names_a_frame(report, set(ext))


def test_the_writer_refuses_a_manifest_that_is_not_identified(world: dict[str, Any], tmp_path: Path) -> None:
    """The writer reads the status itself, so a list put in the report by hand is not written."""
    r1 = _answers(world["order_153"], "r1", 1)
    report = _run(world, r1, _answers(world["order_153"][:10], "r2", 2))
    report["disagreements"]["V2-R2-153"] = [r1[0].frame_id]
    written = irv.write_disagreement_manifests(report, {"V2-R2-153": world["m153"], "V2-EXTRA-117": world["m117"]}, tmp_path)
    assert written == [] and not list(tmp_path.iterdir())


# ── the rule is in one place ─────────────────────────────────────────────────────────────


def test_analyse_compares_answers_only_through_the_gated_functions() -> None:
    """`analyse` itself never reads an answer field and never calls `disagreeing_frames`
    directly: the only route to the differing frames is `identification`, which checks the
    status first."""
    body = inspect.getsource(irv.analyse)
    assert "disagreeing_frames(" not in body
    assert "hands_visible" not in body and ".manipulation" not in body
    assert body.index("r2_g1(") < body.index("identification(")
    gate = inspect.getsource(irv.identification)
    assert gate.index("g1_evaluated") < gate.index("disagreeing_frames(")
    assert "if status == IDENTIFIED else []" in gate
