"""The post-hoc all-label H6 diagnostic (docs/DECISIONS.md D114).

The first group of tests is about what must not move: the registered H6 record and the
predictions it was scored on. The second is about the diagnostic itself.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from typing import Any
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from h6_all_labels_posthoc import (  # noqa: E402
    _LABELS_DIR,
    _REGISTERED_PREDICTIONS_PATH,
    DOC_PATH,
    OUT_PATH,
    PREDICTIONS_PATH,
    REFIT_CHECK_PATH,
    REGISTERED_RECORD_PATH,
    REGISTERED_RECORD_SHA256,
    build,
    compute,
    render_markdown,
    replay_cascade,
    sha256,
)

from vernier.labels.store import HumanLabelStore  # noqa: E402
from vernier.models import HumanLabel  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
# The commit this diagnostic was branched from.
_BASE_REF = "2c3876da0fa0a411f424a942e7ab5382942d85e0"


def _inputs() -> tuple[
    dict[str, Any], str, list[HumanLabel], dict[str, Any], dict[str, Any], dict[str, Any]
]:
    return (
        json.loads((_ROOT / REGISTERED_RECORD_PATH).read_text()),
        sha256(_ROOT / REGISTERED_RECORD_PATH),
        HumanLabelStore(_ROOT / _LABELS_DIR).read_pass("primary"),
        json.loads((_ROOT / PREDICTIONS_PATH).read_text()),
        json.loads((_ROOT / _REGISTERED_PREDICTIONS_PATH).read_text()),
        json.loads((_ROOT / REFIT_CHECK_PATH).read_text()),
    )


def test_registered_record_bytes_are_the_pinned_ones() -> None:
    assert sha256(_ROOT / REGISTERED_RECORD_PATH) == REGISTERED_RECORD_SHA256


def test_registered_record_equals_the_blob_at_the_base_commit() -> None:
    blob = subprocess.run(
        ["git", "show", f"{_BASE_REF}:{REGISTERED_RECORD_PATH}"],
        cwd=_ROOT,
        capture_output=True,
        check=False,
    )
    if blob.returncode != 0:
        pytest.skip(f"{_BASE_REF} is not in this clone's history")
    assert blob.stdout == (_ROOT / REGISTERED_RECORD_PATH).read_bytes()


def test_registered_record_still_says_what_it_said() -> None:
    record = json.loads((_ROOT / REGISTERED_RECORD_PATH).read_text())
    assert record["n_calibration_gold"] + record["n_eval_gold"] == 93
    assert record["holds"] is False and record["floor_reached"] is False


def test_script_never_opens_the_registered_record_for_writing() -> None:
    source = (_ROOT / "scripts" / "h6_all_labels_posthoc.py").read_text()
    assert "REGISTERED_RECORD_PATH.write" not in source
    assert source.count(".write_text(") == 3  # the predictions, the payload, the document


def test_a_changed_registered_record_is_refused() -> None:
    registered, _, primary, predictions, committed, refit = _inputs()
    with pytest.raises(ValueError, match="registered H6 record was changed"):
        build(registered, "0" * 64, primary, predictions, committed, refit)


def test_a_registered_record_with_another_verdict_is_refused() -> None:
    registered, digest, primary, predictions, committed, refit = _inputs()
    with pytest.raises(ValueError, match="replaying the registered run"):
        build({**registered, "floor_reached": True}, digest, primary, predictions, committed, refit)


def test_a_prediction_differing_from_the_registered_one_is_refused() -> None:
    registered, digest, primary, predictions, committed, refit = _inputs()
    tampered = copy.deepcopy(predictions)
    registered_ids = {row["frame_id"] for row in committed["gold"]}
    row = next(r for r in tampered["gold"] if r["frame_id"] in registered_ids)
    row["probe_max_proba"] = row["probe_max_proba"] / 2
    with pytest.raises(ValueError, match="carry a different prediction"):
        build(registered, digest, primary, tampered, committed, refit)


def test_predictions_from_another_probe_are_refused() -> None:
    registered, digest, primary, predictions, committed, refit = _inputs()
    with pytest.raises(ValueError, match="different probe"):
        build(registered, digest, primary, {**predictions, "probe_sha256": "x"}, committed, refit)


def test_a_refit_run_that_disagrees_with_the_replay_is_refused() -> None:
    registered, digest, primary, predictions, committed, refit = _inputs()
    with pytest.raises(ValueError, match="differs from the replay"):
        build(registered, digest, primary, predictions, committed, {**refit, "holds": True})


def test_refit_check_is_an_all_label_run_and_not_the_registered_record() -> None:
    refit = json.loads((_ROOT / REFIT_CHECK_PATH).read_text())
    registered = json.loads((_ROOT / REGISTERED_RECORD_PATH).read_text())
    assert refit["n_calibration_gold"] + refit["n_eval_gold"] == 153
    assert refit["fidelity_vs_gemini_2_5_flash"] == registered["fidelity_vs_gemini_2_5_flash"]
    assert sha256(_ROOT / REFIT_CHECK_PATH) != REGISTERED_RECORD_SHA256


def test_predictions_file_extends_the_registered_one_and_stores_no_label() -> None:
    _, _, primary, predictions, committed, _ = _inputs()
    by_id = {row["frame_id"]: row for row in predictions["gold"]}
    assert len(by_id) == len(predictions["gold"]) == len(primary) == 153
    assert set(by_id) == {lab.frame_id for lab in primary}
    for row in committed["gold"]:
        assert by_id[row["frame_id"]] == row
    assert len(committed["gold"]) == 93
    for row in predictions["gold"]:
        assert set(row) == {"frame_id", "probe_hands_visible", "probe_max_proba"}


def test_payload_is_labelled_post_hoc_and_carries_the_registered_verdict() -> None:
    payload = compute()
    registered = json.loads((_ROOT / REGISTERED_RECORD_PATH).read_text())
    assert payload["estimand"] == "post_hoc_diagnostic"
    assert payload["registered"] is False
    reg = payload["registered_record"]
    assert reg["sha256"] == REGISTERED_RECORD_SHA256
    assert reg["holds"] == registered["holds"]
    assert reg["floor_reached"] == registered["floor_reached"]
    assert reg["n_gold"] == 93
    assert payload["inputs"]["n_gold_used"] == 153
    assert payload["inputs"]["retrained"] is False


def test_all_labels_run_is_internally_consistent() -> None:
    payload = compute()
    run = payload["all_labels_run"]
    assert run["n_calibration_gold"] + run["n_eval_gold"] == 153
    assert run["holds"] == (
        run["floor_reached"]
        and run["agreement_floor"] >= run["target_floor"]
        and run["coverage"] >= run["target_coverage"]
    )
    if run["floor_reached"]:
        assert run["coverage"] == pytest.approx(run["eval_answered"] / run["n_eval_gold"])
        assert run["agreement_floor"] == pytest.approx(
            run["eval_answered_correct"] / run["eval_answered"]
        )
        assert run["calibration_wilson_lower_bound"] >= run["target_floor"]
        # The cascade and the independent curve walk must agree on the calibration half.
        curve = payload["risk_coverage"]["all_labels_calibration_half"]
        assert curve["floor_reachable_with_wilson_bound"] is True
        assert run["calibration_coverage"] == pytest.approx(
            curve["largest_coverage_clearing_floor_with_wilson_bound"]
        )
    acc = payload["accuracy_answering_everything"]
    assert acc["first_batch"]["n"] == 93 and acc["added_batch"]["n"] == 60
    assert acc["all_labels"]["n_correct"] == (
        acc["first_batch"]["n_correct"] + acc["added_batch"]["n_correct"]
    )


def _label(frame_id: str, hands: int) -> HumanLabel:
    template = HumanLabelStore(_ROOT / _LABELS_DIR).read_pass("primary")[0]
    return template.model_copy(update={"frame_id": frame_id, "hands_visible": hands})


def test_replay_cascade_reports_unreachable_like_the_registered_record() -> None:
    labels = [_label(f"f{i}", i % 2) for i in range(20)]
    by_frame = {f"f{i}": (1, 1.0 - i / 100) for i in range(20)}
    out = replay_cascade(labels[:10], labels[10:], by_frame, floor=0.8, target_coverage=0.7)
    assert out["floor_reached"] is False and out["holds"] is False
    assert "unreachable" in out["error"]
    assert "coverage" not in out


def test_replay_cascade_holds_on_a_perfect_predictor() -> None:
    labels = [_label(f"f{i}", 1) for i in range(60)]
    by_frame = {f"f{i}": (1, 0.9) for i in range(60)}
    out = replay_cascade(labels[:30], labels[30:], by_frame, floor=0.8, target_coverage=0.7)
    assert out["floor_reached"] is True and out["holds"] is True
    assert out["coverage"] == 1.0 and out["agreement_floor"] == 1.0


def test_committed_artifacts_equal_a_fresh_run() -> None:
    payload = compute()
    assert json.loads((_ROOT / OUT_PATH).read_text()) == payload
    assert (_ROOT / OUT_PATH).read_text() == json.dumps(payload, indent=2) + "\n"
    assert (_ROOT / DOC_PATH).read_text() == render_markdown(payload)


def test_document_says_post_hoc_before_any_figure() -> None:
    text = (_ROOT / DOC_PATH).read_text()
    assert text.index("post hoc, not registered") < text.index("## 1.")
    assert "does not replace, amend or re-test the registered result" in text
