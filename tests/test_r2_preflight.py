"""The dry run of the blind second-rater workflow and the operator package around it
(`scripts/r2_preflight.py`, `docs/R2-RUNBOOK.md`, `docs/R2-RATER-SHEET.md`).

Where a test needs an existing store it types fixed answers through a stub into a `tmp_path`
store under a made-up rater id, exactly as `tests/test_r2_audit.py` does. Those are test
fixtures, not labels; nothing here reads judge output or writes under `data/labels/`.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import check_frozen  # noqa: E402
import human_labels_cli as cli_mod  # noqa: E402
import r2_audit as audit_mod  # noqa: E402
import r2_preflight as pre_mod  # noqa: E402

from vernier.labels.audit import ANSWER_FIELDS, AuditLog  # noqa: E402

_RATER = "sim-r2"
_START = datetime(2030, 1, 20, 12, 0, tzinfo=timezone.utc)
_FRAME_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The frozen inputs copied beside an empty label store; viewer, image fetch and clock stubbed."""
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    for name in ("PREREG-V2.md", "PREREG-V2.md.sha256", "RUBRIC.md"):
        shutil.copy(_REPO / "docs" / name, root / "docs" / name)
    shutil.copytree(_REPO / "data" / "membership", root / "data" / "membership")
    for name in ("scripts", "src"):
        (root / name).symlink_to(_REPO / name)
    (root / "data" / "labels").mkdir()

    ticks = {"n": 0}

    def _tick() -> datetime:
        ticks["n"] += 1
        return _START + timedelta(seconds=ticks["n"])

    monkeypatch.setattr(cli_mod, "_LABEL_STORE_ROOT", root / "data" / "labels")
    monkeypatch.setattr(cli_mod, "image_bytes_for", lambda f: b"\xff\xd8\xff fake jpeg")
    monkeypatch.setattr(cli_mod, "_show_frame", lambda image_bytes: None)
    monkeypatch.setattr(cli_mod, "_now", _tick)
    monkeypatch.setattr(audit_mod, "_ROOT", root)
    # The scratch root is not a git checkout: the two lock checks and the commit check report
    # themselves as not applicable there. They are exercised on the real repository below.
    return root


def _fixture_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    answers = ["1", "y", "", "easy", ""]
    state = {"i": 0}

    def _input(*_args: object) -> str:
        value = answers[state["i"] % len(answers)]
        state["i"] += 1
        return value

    monkeypatch.setattr("builtins.input", _input)


def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    def _input(*_args: object) -> str:
        raise AssertionError("the dry run asked a question")

    def _shown(*_args: object) -> None:
        raise AssertionError("the dry run showed a frame")

    monkeypatch.setattr("builtins.input", _input)
    monkeypatch.setattr(cli_mod, "_show_frame", _shown)


def _status(export: dict[str, Any]) -> dict[str, str]:
    return {check["check"]: check["status"] for check in export["checks"]}


def _tree(directory: Path) -> dict[str, bytes]:
    return {str(p.relative_to(directory)): p.read_bytes() for p in sorted(directory.rglob("*")) if p.is_file()}


# --- the dry run ---------------------------------------------------------------------------------


def test_fresh_rater_passes_and_nothing_is_shown_asked_or_written(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_prompt(monkeypatch)
    monkeypatch.setattr(cli_mod, "image_bytes_for", lambda f: (_ for _ in ()).throw(AssertionError("fetched an image")))
    export = pre_mod.preflight(root, _RATER)
    status = _status(export)
    assert export["summary"]["fail"] == 0
    assert status["cli_rehearsal"] == status["real_store_untouched"] == status["rater_id"] == "pass"
    assert status["frame_images"] == "not_applicable"
    assert export["store"] == {"state": "fresh", "files": {}}
    assert export["rehearsal"]["events_written"] == ["session_start", "session_end"]
    assert export["rehearsal"]["n_done"] == 0
    assert export["rehearsal"]["n_pending"] == export["order"]["frames"]
    assert export["rehearsal"]["manifest_sha256"] == cli_mod._REGISTERED_MANIFEST_SHA256["V2-R2-153"]
    assert not list((root / "data" / "labels").iterdir())
    assert cli_mod._LABEL_STORE_ROOT == root / "data" / "labels"


def test_export_holds_no_answer_and_no_frame_id(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_prompt(monkeypatch)
    text = json.dumps(pre_mod.preflight(root, _RATER))
    assert not _FRAME_ID.search(text)
    assert not audit_mod._answer_keys(json.loads(text))
    for field in ANSWER_FIELDS:
        assert f'"{field}"' not in text


def test_order_digest_is_per_rater_and_stable(root: Path) -> None:
    first = pre_mod.order_record(root, _RATER, "V2-R2-153", "primary")
    assert first == pre_mod.order_record(root, _RATER, "V2-R2-153", "primary")
    assert first["order_sha256"] != pre_mod.order_record(root, "other-person", "V2-R2-153", "primary")["order_sha256"]


def test_resume_is_rehearsed_on_a_copy_and_the_store_is_untouched(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fixture_answers(monkeypatch)
    manifest = root / "data" / "membership" / "V2-R2-153.json"
    assert cli_mod.main(["--rater", _RATER, "--pass", "primary", "--frame-manifest", str(manifest), "--stop-after", "4"]) == 0
    store = root / "data" / "labels" / _RATER
    before = _tree(store)
    _no_prompt(monkeypatch)
    export = pre_mod.preflight(root, _RATER)
    assert export["summary"]["fail"] == export["summary"]["warn"] == 0
    assert export["store"]["state"] == "resume" and export["store"]["labelled"] == 4
    assert export["rehearsal"]["n_done"] == 4
    assert _tree(store) == before
    assert len(AuditLog(store).read_verified()) == len(before["audit.jsonl"].splitlines())


def test_a_store_edited_outside_the_cli_fails_the_rehearsal(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fixture_answers(monkeypatch)
    manifest = root / "data" / "membership" / "V2-R2-153.json"
    assert cli_mod.main(["--rater", _RATER, "--pass", "primary", "--frame-manifest", str(manifest), "--stop-after", "3"]) == 0
    pass_file = root / "data" / "labels" / _RATER / "primary.json"
    records = json.loads(pass_file.read_text())
    pass_file.write_text(json.dumps(records[:-1], indent=2))
    edited = pass_file.read_bytes()
    status = _status(pre_mod.preflight(root, _RATER))
    assert status["cli_rehearsal"] == "fail"
    assert status["real_store_untouched"] == "pass"
    assert pass_file.read_bytes() == edited


@pytest.mark.parametrize("rater", ["qwen3-vl", "gemini", "judge", "../caio", ""])
def test_a_rater_id_that_is_a_model_or_a_path_fails_before_any_rehearsal(rater: str, root: Path) -> None:
    status = _status(pre_mod.preflight(root, rater))
    assert status["rater_id"] == "fail"
    assert status["cli_rehearsal"] == "not_applicable"
    assert not list((root / "data" / "labels").iterdir())


def test_first_rater_is_refused_on_the_frames_already_labelled_and_allowed_on_the_extension(root: Path) -> None:
    assert _status(pre_mod.preflight(root, pre_mod.R1_RATER))["rater_id"] == "fail"
    assert _status(pre_mod.preflight(root, pre_mod.R1_RATER, "V2-EXTRA-117"))["rater_id"] == "pass"
    assert _status(pre_mod.preflight(root, pre_mod.R1_RATER, "V2-R2-153", "retest"))["rater_id"] == "pass"


def test_adjudication_id_is_refused_on_a_registered_manifest(root: Path) -> None:
    for manifest in pre_mod.MANIFESTS:
        assert _status(pre_mod.preflight(root, pre_mod.ADJUDICATION_RATER, manifest))["rater_id"] == "fail"


def test_a_changed_manifest_fails_and_skips_the_rehearsal(root: Path) -> None:
    path = root / "data" / "membership" / "V2-R2-153.json"
    path.write_text(json.dumps(json.loads(path.read_text())[1:]))
    status = _status(pre_mod.preflight(root, _RATER))
    assert status["manifest_hashes"] == "fail"
    assert status["cli_rehearsal"] == "not_applicable"


def test_a_changed_rubric_revision_fails(root: Path) -> None:
    rubric = root / "docs" / "RUBRIC.md"
    rubric.write_text(rubric.read_text().replace(cli_mod._RUBRIC_REV, "9.9.9"))
    assert _status(pre_mod.preflight(root, _RATER))["rubric_revision"] == "fail"


def test_images_check_counts_missing_and_non_jpeg_frames(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _status(pre_mod.preflight(root, _RATER, images=True))["frame_images"] == "pass"
    monkeypatch.setattr(cli_mod, "image_bytes_for", lambda f: b"not an image")
    assert _status(pre_mod.preflight(root, _RATER, images=True))["frame_images"] == "fail"

    def _missing(frame: object) -> bytes:
        raise KeyError("no such frame")

    monkeypatch.setattr(cli_mod, "image_bytes_for", _missing)
    check = next(c for c in pre_mod.preflight(root, _RATER, images=True)["checks"] if c["check"] == "frame_images")
    assert check["status"] == "fail" and not _FRAME_ID.search(json.dumps(check))


def test_unregistered_manifest_name_is_refused(root: Path) -> None:
    with pytest.raises(ValueError):
        pre_mod.preflight(root, _RATER, "G200-ego")


def test_out_under_the_label_store_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    target = _REPO / "data" / "labels" / "sim-r2" / "preflight.json"
    with pytest.raises(SystemExit) as exc:
        pre_mod.main(["--rater", "sim-r2", "--out", str(target)])
    assert exc.value.code == 2
    assert not target.parent.exists()


def test_dry_run_on_the_repository_passes_and_leaves_the_label_store_as_it_was() -> None:
    labels = _REPO / "data" / "labels"
    before = _tree(labels)
    export = pre_mod.preflight(_REPO, _RATER)
    status = _status(export)
    assert export["summary"]["fail"] == 0
    assert status["frozen_lock"] == status["release_frozen_lock"] == status["cli_rehearsal"] == "pass"
    assert _tree(labels) == before
    assert not (labels / _RATER).exists()


def test_preflight_and_its_imports_never_import_judges() -> None:
    assert audit_mod.blinding_problems((_REPO / "scripts" / "r2_preflight.py").read_text(), "r2_preflight.py") == []


# --- the audit export across stages --------------------------------------------------------------


def test_a_later_audit_confirms_the_log_still_begins_with_what_an_earlier_export_saw(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture_answers(monkeypatch)
    manifest = root / "data" / "membership" / "V2-R2-153.json"
    argv = ["--rater", _RATER, "--pass", "primary", "--frame-manifest", str(manifest), "--stop-after", "2"]
    assert cli_mod.main(argv) == 0
    prior = audit_mod.audit(root, _RATER)
    assert cli_mod.main(argv) == 0
    assert audit_mod.prior_export_check(root, _RATER, prior)["status"] == "pass"

    assert audit_mod.prior_export_check(root, _RATER, dict(prior, rater="someone-else"))["status"] == "fail"
    forged = json.loads(json.dumps(prior))
    forged["audit_log"]["head"] = "0" * 64
    assert audit_mod.prior_export_check(root, _RATER, forged)["status"] == "fail"
    longer = json.loads(json.dumps(prior))
    longer["audit_log"]["events"] = 10_000
    assert audit_mod.prior_export_check(root, _RATER, longer)["status"] == "fail"


def test_a_deleted_audit_log_restarts_and_leaves_earlier_labels_unattested(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The runbook's failure-mode row: the CLI does not refuse, the auditor reports it."""
    _fixture_answers(monkeypatch)
    manifest = root / "data" / "membership" / "V2-R2-153.json"
    argv = ["--rater", _RATER, "--pass", "primary", "--frame-manifest", str(manifest), "--stop-after", "2"]
    assert cli_mod.main(argv) == 0
    (root / "data" / "labels" / _RATER / "audit.jsonl").unlink()
    assert cli_mod.main(argv) == 0
    export = audit_mod.audit(root, _RATER)
    assert {c["check"]: c["status"] for c in export["checks"]}["labels_attested"] == "warn"


# --- the documents -------------------------------------------------------------------------------


def test_r2_inputs_digest_file_equals_the_registration_the_lock_and_the_files() -> None:
    lines: dict[str, str] = {}
    for line in (_REPO / "docs" / "R2-INPUTS.sha256").read_text().splitlines():
        digest, name = line.split("  ", 1)
        lines[name] = digest
    assert set(lines) == {
        "docs/RUBRIC.md",
        "docs/PREREG-V2.md",
        "data/membership/V2-R2-153.json",
        "data/membership/V2-EXTRA-117.json",
    }
    lock = check_frozen.read_manifest(_REPO / check_frozen.MANIFEST)
    for name, digest in lines.items():
        assert digest == lock[name] == check_frozen.sha256(_REPO / name)
    registered = audit_mod.registered_manifest_hashes((_REPO / "docs" / "PREREG-V2.md").read_text())
    assert {stem: lines[f"data/membership/{stem}.json"] for stem in registered} == registered
    assert lines["docs/PREREG-V2.md"] == (_REPO / "docs" / "PREREG-V2.md.sha256").read_text().split()[0]


def _make_targets() -> set[str]:
    return set(re.findall(r"^([a-z0-9-]+):", (_REPO / "Makefile").read_text(), flags=re.M))


def test_every_command_in_the_runbook_exists() -> None:
    text = (_REPO / "docs" / "R2-RUNBOOK.md").read_text()
    targets = _make_targets()
    used = set(re.findall(r"\bmake ([a-z0-9-]+)", text))
    assert {"r2-verify-inputs", "r2-preflight", "r2-audit", "r2-audit-export", "inter-rater-v2", "check-frozen"} <= used
    assert not used - targets
    for script in set(re.findall(r"scripts/[\w]+\.py", text)):
        assert (_REPO / script).is_file(), script
    for flag in set(re.findall(r"(--[a-z][a-z-]+)", text)):
        sources = "".join((_REPO / "scripts" / n).read_text() for n in ("human_labels_cli.py", "r2_preflight.py", "r2_audit.py", "check_frozen.py", "inter_rater_v2.py"))
        assert f'"{flag}"' in sources, flag


def test_runbook_names_every_preflight_check_and_every_cli_refusal() -> None:
    text = (_REPO / "docs" / "R2-RUNBOOK.md").read_text()
    export = pre_mod.preflight(_REPO, _RATER)
    for name in _status(export):
        assert f"`{name}`" in text, name
    for reason in ("interrupted", "none_eligible", "error:<type>"):
        assert reason in text
    assert "--accept-store-drift" in text


def test_rater_sheet_is_mechanics_only() -> None:
    """Nothing a blind rater must not read: no model, no result, no figure, no other document."""
    text = (_REPO / "docs" / "R2-RATER-SHEET.md").read_text()
    lowered = text.lower()
    for fragment in (*cli_mod._MODEL_NAME_FRAGMENTS, "build ai", "vendor", "ac1", "kappa", "agreement", "prevalence", "over-call", "first rater"):
        assert fragment not in lowered, fragment
    assert not re.search(r"\d+(\.\d+)?\s*%", text)
    assert not re.search(r"\d{2,}", text), "a count or a figure"
    assert not re.search(r"docs/|data/|scripts/|\.md\b|\.json\b", text), "a path into the repository"
    assert not re.search(r"\bD\d{3}\b|\bH\d\b|R2-G\d|M-V2", text)


def test_rater_sheet_prompts_are_the_cli_prompts() -> None:
    sheet = (_REPO / "docs" / "R2-RATER-SHEET.md").read_text()
    source = (_REPO / "scripts" / "human_labels_cli.py").read_text()
    for prompt in ("hands_visible (0/1/2):", "active manipulation (y/n):", "tags>", "difficulty (easy/medium/hard):", "note (optional):"):
        assert prompt in sheet and prompt in source, prompt
    assert 'return "medium"' in source  # the sheet says a blank difficulty records `medium`
