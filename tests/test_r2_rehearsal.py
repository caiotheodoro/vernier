"""The committed rehearsal record (`docs/R2-REHEARSAL.{json,md}`, `scripts/r2_rehearsal.py`).

The full rehearsal is `make check-r2-rehearsal`, part of `make validate`; it takes a scratch
checkout and a few dozen processes, so it is not repeated here. These tests hold the committed
record to what it claims and the driver to its refusals. Nothing here writes a label.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import r2_audit as audit_mod  # noqa: E402
import r2_rehearsal as mod  # noqa: E402

_RECORD = json.loads((_REPO / mod.RECORD_JSON).read_text())
_OPEN = {"first_rater_extension_meets_the_freeze", "second_stage_same_rater", "consensus_pass_mechanics"}


def test_reading_copy_is_the_rendering_of_the_record() -> None:
    assert (_REPO / mod.RECORD_MD).read_text() == mod.render_md(_RECORD)
    assert (_REPO / mod.RECORD_JSON).read_text() == mod.render_json(_RECORD)


def test_record_describes_the_tooling_bytes_in_this_tree() -> None:
    assert _RECORD["tooling_sha256"] == {name: mod._sha256(_REPO / name) for name in mod.TOOLING}


def test_record_holds_no_answer_no_frame_id_and_no_placeholder_record() -> None:
    text = (_REPO / mod.RECORD_JSON).read_text() + (_REPO / mod.RECORD_MD).read_text()
    assert not mod._answer_keys(_RECORD)
    assert not mod._UUID.search(text)
    assert mod.PLACEHOLDER_NOTE not in text


def test_no_step_differs_and_the_open_conflicts_stay_reported() -> None:
    summary = _RECORD["summary"]
    assert summary["differs"] == []
    assert set(summary["open_conflict"]) == _OPEN
    assert summary["as_documented"] + len(_OPEN) == summary["steps"] == len(_RECORD["steps"])
    runbook = (_REPO / "docs" / "R2-RUNBOOK.md").read_text()
    for step in _RECORD["steps"]:
        assert step["expectations"]
        if step["status"] == "open_conflict":
            assert f"**{step['conflict'][:2]}." in runbook


def test_blinding_was_measured_and_held() -> None:
    place = _RECORD["placeholder"]
    assert place["sessions_run"] > place["sessions_in_which_the_driver_typed"] > 0
    assert place["images_fetched_or_decoded"] == 0
    assert place["sessions_touching_a_path_outside_their_manifest_and_own_store"] == 0
    assert place["sessions_importing_a_judges_module"] == 0
    for path in place["paths_touched_inside_the_checkout"]:
        assert path.startswith(("data/labels/<rater>/", "data/membership/V2-"))


def test_the_repository_holds_no_rehearsal_store_and_no_placeholder_record() -> None:
    assert _RECORD["repository_label_store"] == {
        "byte_identical_before_and_after": True,
        "rater_directories": sorted(p.name for p in (_REPO / "data" / "labels").iterdir() if p.is_dir()),
        "scratch_directory_removed": True,
    }
    assert not any(p.name.startswith("rehearsal") for p in (_REPO / "data" / "labels").iterdir())
    for path in (_REPO / "data").rglob("*.json"):
        if path.stat().st_size < 5_000_000:
            assert mod.PLACEHOLDER_NOTE not in path.read_text(errors="ignore"), path
    assert not (_REPO / mod.MARKER).exists()


def test_the_driver_refuses_to_type_outside_a_scratch_checkout() -> None:
    labels = _REPO / "data" / "labels"
    before = mod._tree(labels)
    spec = {"argv": ["--rater", mod.RATER, "--pass", "primary", "--frame-manifest", "data/membership/V2-R2-153.json"], "clock": "2031-01-01T00:00:00+00:00", "report": "/dev/null"}
    proc = subprocess.run([sys.executable, str(_REPO / "scripts" / "r2_rehearsal.py"), "--drive", json.dumps(spec)], capture_output=True, text=True, check=False)
    assert proc.returncode == 3 and "not a rehearsal scratch checkout" in proc.stderr
    assert mod._tree(labels) == before


def test_rehearsal_rater_ids_are_plain_names_and_the_script_imports_no_judges() -> None:
    source = (_REPO / "scripts" / "r2_rehearsal.py").read_text()
    assert audit_mod.blinding_problems(source, "r2_rehearsal.py") == []
    for rater in (mod.RATER, mod.OTHER_RATER):
        getattr(audit_mod, "cli_mod")._validate_rater_id(rater)  # noqa: B009


def test_an_open_conflict_that_starts_to_hold_is_reported_as_differing() -> None:
    run = mod.Rehearsal.__new__(mod.Rehearsal)
    run.steps = []
    run.step("a", "r", "s", {}, ("x", False), conflict="C9: x")
    run.step("b", "r", "s", {}, ("x", True), conflict="C9: x")
    run.step("c", "r", "s", {}, ("x", False))
    assert [s["status"] for s in run.steps] == ["open_conflict", "DIFFERS", "DIFFERS"]
