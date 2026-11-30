"""The audit trail of a blind manifest pass, and the auditor that reads it back
(`scripts/r2_audit.py`, `vernier.labels.audit`, `docs/R2-TOOLING.md`).

Every label written here is a fixed test answer typed by a stub into a `tmp_path` store under
a made-up rater id. Nothing in this file reads judge output, and nothing here is, or is ever
written to, `data/labels/`. Persistence is the real `HumanLabelStore` and the real audit log;
only the image viewer, the image fetch, the prompts and the clock are replaced.
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import human_labels_cli as cli_mod  # noqa: E402
import r2_audit as audit_mod  # noqa: E402

from vernier.labels.audit import ANSWER_FIELDS, AuditLog, AuditLogError, chain_problems, sha256_file  # noqa: E402
from vernier.labels.store import HumanLabelStore  # noqa: E402
from vernier.models import HumanLabel  # noqa: E402

_RATER = "sim-r2"
_START = datetime(2030, 1, 20, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of the repository's frozen inputs with an empty label store, a ticking clock, and
    the viewer and image fetch stubbed."""
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    for name in ("PREREG-V2.md", "PREREG-V2.md.sha256"):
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
    return root


def _answers(monkeypatch: pytest.MonkeyPatch, interrupt_at: int | None = None) -> None:
    """Fixed answers for every frame; `interrupt_at` raises Ctrl-C at that prompt instead."""
    answers = ["1", "y", "", "easy", ""]
    state = {"i": 0}

    def _input(*_args: object) -> str:
        if interrupt_at is not None and state["i"] == interrupt_at:
            raise KeyboardInterrupt
        value = answers[state["i"] % len(answers)]
        state["i"] += 1
        return value

    monkeypatch.setattr("builtins.input", _input)


def _manifest(root: Path, stem: str = "V2-R2-153") -> Path:
    return root / "data" / "membership" / f"{stem}.json"


def _run(root: Path, *extra: str, rater: str = _RATER, stem: str = "V2-R2-153") -> int:
    return cli_mod.main(["--rater", rater, "--pass", "primary", "--frame-manifest", str(_manifest(root, stem)), *extra])


def _status(export: dict[str, Any]) -> dict[str, str]:
    return {check["check"]: check["status"] for check in export["checks"]}


def _store_dir(root: Path, rater: str = _RATER) -> Path:
    return root / "data" / "labels" / rater


# --- frozen inputs and blinding, on the real repository ----------------------------------------


def test_frozen_inputs_and_blinding_pass_on_the_repository() -> None:
    export = audit_mod.audit(_REPO)
    assert set(_status(export).values()) == {"pass"}
    assert export["summary"]["pass"] == len(export["checks"]) >= 5


def test_cli_pins_the_hashes_the_registration_records_and_the_files_have() -> None:
    registered = audit_mod.registered_manifest_hashes((_REPO / "docs" / "PREREG-V2.md").read_text())
    on_disk = {stem: sha256_file(_REPO / "data" / "membership" / f"{stem}.json") for stem in audit_mod.MANIFESTS}
    assert registered == cli_mod._REGISTERED_MANIFEST_SHA256 == on_disk


def test_a_changed_manifest_fails_the_frozen_input_checks(root: Path) -> None:
    path = _manifest(root)
    records = json.loads(path.read_text())
    path.write_text(json.dumps(records[1:]))
    status = _status(audit_mod.audit(root))
    assert status["manifest_hashes"] == "fail"
    assert status["prereg_v2_hash"] == "pass"


def test_a_manifest_carrying_an_answer_fails_the_blind_check(root: Path) -> None:
    path = _manifest(root)
    records = json.loads(path.read_text())
    records[0]["manipulation"] = True
    path.write_text(json.dumps(records))
    assert _status(audit_mod.audit(root))["manifests_blind"] == "fail"


def test_blinding_scan_flags_a_judges_import_and_a_judge_artifact_path() -> None:
    clean = '"""Mentions data/gold_judged/ in prose only."""\nfrom vernier.labels.store import HumanLabelStore\n'
    assert audit_mod.blinding_problems(clean, "x.py") == []
    assert audit_mod.blinding_problems("from vernier.judges import qwen3vl\n", "x.py")
    assert audit_mod.blinding_problems("import vernier.judges.base\n", "x.py")
    assert audit_mod.blinding_problems("from vernier import judges\n", "x.py")
    assert audit_mod.blinding_problems('P = "data/gold_judged/G200-ego.P0b.json"\n', "x.py")
    assert audit_mod.blinding_problems('P = "space/public/data/frames.json"\n', "x.py")


@pytest.mark.parametrize("source", [*audit_mod.BLIND_SOURCES, "scripts/r2_audit.py"])
def test_labelling_path_and_auditor_never_import_judges(source: str) -> None:
    tree = ast.parse((_REPO / source).read_text())
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            imported += [node.module or ""] + [alias.name for alias in node.names]
    assert not [name for name in imported if "judges" in name]


def test_auditor_opens_no_judge_artifact(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run a full audit of a labelled store with every open of a judge artifact turned into an error."""
    _answers(monkeypatch)
    assert _run(root, "--stop-after", "3") == 0
    real_read_bytes, real_read_text = Path.read_bytes, Path.read_text

    def _guard(path: Path) -> None:
        if any(fragment in str(path) for fragment in audit_mod.JUDGE_ARTIFACT_FRAGMENTS):
            raise AssertionError(f"the auditor opened {path}")

    def _read_bytes(self: Path) -> bytes:
        _guard(self)
        return real_read_bytes(self)

    def _read_text(self: Path, *args: Any, **kwargs: Any) -> str:
        _guard(self)
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_bytes", _read_bytes)
    monkeypatch.setattr(Path, "read_text", _read_text)
    assert audit_mod.audit(root, _RATER)["summary"]["fail"] == 0


# --- a rater is a person -------------------------------------------------------------------------


@pytest.mark.parametrize("rater", ["gemini-2.5-flash", "qwen3-vl", "Qwen", "judge", "gpt4", "claude", "model-a", "rung1-probe"])
def test_rater_id_naming_a_model_is_refused_and_writes_nothing(rater: str, root: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        _run(root, rater=rater)
    assert exc.value.code == 2
    assert not list((root / "data" / "labels").iterdir())
    with pytest.raises(SystemExit):
        cli_mod.main(["--rater", rater, "--pass", "primary"])


@pytest.mark.parametrize("rater", ["caio", "r2", "adjudication", "R1", "sim-r2"])
def test_human_rater_ids_are_accepted(rater: str) -> None:
    cli_mod._validate_rater_id(rater)


def test_auditor_fails_a_store_named_after_a_model(root: Path) -> None:
    (root / "data" / "labels" / "qwen3-vl").mkdir()
    assert _status(audit_mod.audit(root, "qwen3-vl"))["rater_is_a_person"] == "fail"


# --- the audit log itself ----------------------------------------------------------------------


def test_log_refuses_an_event_carrying_an_answer(tmp_path: Path) -> None:
    log = AuditLog(tmp_path)
    for field in sorted(ANSWER_FIELDS):
        with pytest.raises(AuditLogError):
            log.append("label_recorded", "t", **{field: 1})
    assert not log.path.exists()


def test_chain_detects_a_removed_an_edited_and_a_reordered_event(tmp_path: Path) -> None:
    log = AuditLog(tmp_path)
    for i in range(4):
        log.append("frame_presented", f"t{i}", frame_id=f"f{i}")
    events = log.read()
    assert chain_problems(events) == []
    assert chain_problems(events[:1] + events[2:])
    assert chain_problems([events[1], events[0], *events[2:]])
    edited = [dict(e) for e in events]
    edited[2]["frame_id"] = "other"
    assert chain_problems(edited)


def test_log_is_not_extended_once_its_chain_is_broken(tmp_path: Path) -> None:
    log = AuditLog(tmp_path)
    for i in range(3):
        log.append("frame_presented", f"t{i}", frame_id=f"f{i}")
    lines = log.path.read_text().splitlines()
    log.path.write_text("\n".join([lines[0], lines[2]]) + "\n")
    with pytest.raises(AuditLogError):
        log.append("frame_presented", "t3", frame_id="f3")
    assert len(log.path.read_text().splitlines()) == 2


def test_a_truncated_final_line_is_reported_not_skipped(tmp_path: Path) -> None:
    log = AuditLog(tmp_path)
    log.append("frame_presented", "t0", frame_id="f0")
    with log.path.open("a") as handle:
        handle.write('{"seq": 1, "prev"')
    with pytest.raises(AuditLogError):
        log.read()


# --- an interrupted, resumed, complete pass over the real 153-frame manifest -------------------


def test_interrupted_and_resumed_pass_audits_clean_end_to_end(root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _answers(monkeypatch)
    assert _run(root, "--stop-after", "40") == 0
    _answers(monkeypatch, interrupt_at=7)  # one more label, then Ctrl-C part-way into the next frame
    assert _run(root) == 0
    partial = audit_mod.audit(root, _RATER)
    assert partial["summary"]["fail"] == partial["summary"]["warn"] == 0
    assert partial["store"]["manifests"]["V2-R2-153"]["primary"] == {"labelled": 41, "complete": False}

    capsys.readouterr()
    _answers(monkeypatch)
    assert _run(root) == 0
    assert "41 of 153 labelled, 112 pending -- resuming" in capsys.readouterr().out

    labels = HumanLabelStore(_store_dir(root)).read_pass("primary")
    order = cli_mod._manifest_order(cli_mod._load_frame_manifest(_manifest(root)), _manifest(root), "primary", _RATER)
    assert [label.frame_id for label in labels] == [frame.frame_id for frame in order]

    export = audit_mod.audit(root, _RATER)
    assert set(_status(export).values()) == {"pass"}
    assert export["store"]["manifests"]["V2-R2-153"]["primary"] == {"labelled": 153, "complete": True}
    assert export["store"]["manifests"]["V2-EXTRA-117"]["primary"] == {"labelled": 0, "complete": False}
    log = export["audit_log"]
    assert [end["reason"] for end in log["session_ends"]] == ["stop_after", "interrupted", "complete"]
    assert [(s["n_done"], s["n_pending"]) for s in log["sessions"]] == [(0, 153), (40, 113), (41, 112)]
    assert log["presented_more_than_once"] == [f"primary:{order[41].frame_id}"]
    assert log["presented_never_labelled"] == []
    assert audit_mod.main(["--rater", _RATER, "--strict"]) == 0


def test_export_is_deterministic_and_carries_no_answer(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _answers(monkeypatch)
    assert _run(root, "--stop-after", "5") == 0
    out = root / "export.json"
    assert audit_mod.main(["--rater", _RATER, "--strict", "--out", str(out)]) == 0
    first = out.read_text()
    assert audit_mod.main(["--rater", _RATER, "--out", str(out)]) == 0
    assert out.read_text() == first == audit_mod.render(audit_mod.audit(root, _RATER))
    export = json.loads(first)
    assert export["schema"] == audit_mod.EXPORT_SCHEMA
    assert audit_mod._answer_keys(export) == set()
    assert not any(f'"{field}"' in first for field in ANSWER_FIELDS)
    assert set(export["store"]["files"]) == {"audit.jsonl", "primary.json"}
    assert not any(field in line for line in (_store_dir(root) / "audit.jsonl").read_text().splitlines() for field in ANSWER_FIELDS)


def test_both_manifests_share_one_log_and_one_pass_file(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _answers(monkeypatch)
    assert _run(root, "--stop-after", "4") == 0
    assert _run(root, "--stop-after", "3", stem="V2-EXTRA-117") == 0
    assert _run(root, "--stop-after", "2") == 0
    export = audit_mod.audit(root, _RATER)
    assert export["summary"]["fail"] == export["summary"]["warn"] == 0
    assert export["store"]["manifests"]["V2-R2-153"]["primary"]["labelled"] == 6
    assert export["store"]["manifests"]["V2-EXTRA-117"]["primary"]["labelled"] == 3


def test_runs_without_a_manifest_write_no_audit_log(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli_mod, "_label_one_frame", lambda rater, pass_, sample, retest_from_primary: False)
    assert cli_mod.main(["--rater", _RATER, "--pass", "primary"]) == 0
    assert not (_store_dir(root) / "audit.jsonl").exists()


# --- what the trail catches --------------------------------------------------------------------


def _rewrite_first_label(root: Path) -> None:
    path = _store_dir(root) / "primary.json"
    records = json.loads(path.read_text())
    records[0]["manipulation"] = not records[0]["manipulation"]
    path.write_text(json.dumps(records))


def test_a_label_edited_outside_the_cli_stops_resume_and_fails_the_audit(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _answers(monkeypatch)
    assert _run(root, "--stop-after", "5") == 0
    _rewrite_first_label(root)
    events_before = len(AuditLog(_store_dir(root)).read())

    with pytest.raises(SystemExit) as exc:
        _run(root, "--stop-after", "1")
    assert exc.value.code == 2
    assert len(AuditLog(_store_dir(root)).read()) == events_before
    assert len(HumanLabelStore(_store_dir(root)).read_pass("primary")) == 5
    assert _status(audit_mod.audit(root, _RATER))["log_matches_store"] == "fail"


def test_accepting_store_drift_continues_and_leaves_the_edit_on_record(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _answers(monkeypatch)
    assert _run(root, "--stop-after", "5") == 0
    _rewrite_first_label(root)
    assert _run(root, "--stop-after", "1", "--accept-store-drift") == 0
    export = audit_mod.audit(root, _RATER)
    assert len(export["audit_log"]["store_drift_accepted"]) == 1
    assert export["store"]["manifests"]["V2-R2-153"]["primary"]["labelled"] == 6
    assert _status(export)["audit_chain"] == "pass"


def test_accept_store_drift_needs_a_manifest(root: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        cli_mod.main(["--rater", _RATER, "--pass", "primary", "--accept-store-drift"])
    assert exc.value.code == 2


def test_labels_imported_without_the_cli_are_reported_unattested(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The shape a pasted-in or model-generated label file has: valid records, no trail."""
    _answers(monkeypatch)
    assert _run(root, "--stop-after", "3") == 0
    order = cli_mod._manifest_order(cli_mod._load_frame_manifest(_manifest(root)), _manifest(root), "primary", _RATER)
    payload: dict[str, object] = dict(
        frame_id=order[3].frame_id, rater=_RATER, pass_="primary", rubric_rev="1.2.0", hands_visible=2,
        manipulation=True, edge_case=(), difficulty="easy", note="", labelled_at=_START + timedelta(days=1), seconds_spent=0,
    )
    HumanLabelStore(_store_dir(root)).write(HumanLabel.model_validate(payload))

    status = _status(audit_mod.audit(root, _RATER))
    assert status["labels_attested"] == "warn"
    assert status["log_matches_store"] == "fail"
    assert audit_mod.main(["--rater", _RATER, "--strict"]) == 1


def test_a_store_with_labels_and_no_log_is_unattested(root: Path) -> None:
    frames = cli_mod._load_frame_manifest(_manifest(root))
    payload: dict[str, object] = dict(
        frame_id=frames[0].frame_id, rater=_RATER, pass_="primary", rubric_rev="1.2.0", hands_visible=1,
        manipulation=False, edge_case=(), difficulty="easy", note="", labelled_at=_START, seconds_spent=4,
    )
    HumanLabelStore(_store_dir(root)).write(HumanLabel.model_validate(payload))
    status = _status(audit_mod.audit(root, _RATER))
    assert status["labels_attested"] == "warn"
    assert status["audit_chain"] == "not_applicable"
    assert audit_mod.main(["--rater", _RATER]) == 0
    assert audit_mod.main(["--rater", _RATER, "--strict"]) == 1


def test_a_removed_log_line_fails_the_chain_and_stops_resume(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _answers(monkeypatch)
    assert _run(root, "--stop-after", "4") == 0
    path = _store_dir(root) / "audit.jsonl"
    lines = path.read_text().splitlines()
    path.write_text("\n".join(lines[:3] + lines[4:]) + "\n")
    assert _status(audit_mod.audit(root, _RATER))["audit_chain"] == "fail"
    with pytest.raises(SystemExit) as exc:
        _run(root, "--stop-after", "1")
    assert exc.value.code == 2
    assert len(HumanLabelStore(_store_dir(root)).read_pass("primary")) == 4


def test_a_label_under_another_raters_name_fails_the_store_check(root: Path) -> None:
    frames = cli_mod._load_frame_manifest(_manifest(root))
    payload: dict[str, object] = dict(
        frame_id=frames[0].frame_id, rater="caio", pass_="primary", rubric_rev="1.2.0", hands_visible=1,
        manipulation=False, edge_case=(), difficulty="easy", note="", labelled_at=_START, seconds_spent=4,
    )
    HumanLabelStore(_store_dir(root)).write(HumanLabel.model_validate(payload))
    assert _status(audit_mod.audit(root, _RATER))["store_records"] == "fail"


def test_a_registered_manifest_name_with_other_bytes_is_refused(root: Path) -> None:
    path = _manifest(root)
    path.write_text(json.dumps(json.loads(path.read_text())[:10]))
    with pytest.raises(SystemExit) as exc:
        _run(root)
    assert exc.value.code == 2
    assert not _store_dir(root).exists()


def test_a_manifest_that_changed_between_sessions_is_refused(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = json.loads(_manifest(root).read_text())
    path = _manifest(root, "V2-TEST")
    path.write_text(json.dumps(source[:8]))
    _answers(monkeypatch)
    assert _run(root, "--stop-after", "2", stem="V2-TEST") == 0
    path.write_text(json.dumps(source[:9]))
    with pytest.raises(SystemExit) as exc:
        _run(root, "--stop-after", "1", stem="V2-TEST")
    assert exc.value.code == 2
    assert len(HumanLabelStore(_store_dir(root)).read_pass("primary")) == 2


def test_an_error_mid_session_is_logged_before_it_propagates(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(frame: object) -> bytes:
        raise OSError("frame fetch failed")

    monkeypatch.setattr(cli_mod, "image_bytes_for", _boom)
    with pytest.raises(OSError):
        _run(root)
    events = AuditLog(_store_dir(root)).read_verified()
    assert [e["event"] for e in events] == ["session_start", "session_end"]
    assert events[-1]["reason"] == "error:OSError"


# --- the store's write is atomic -----------------------------------------------------------------


def test_a_failed_write_leaves_the_labels_already_collected(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _answers(monkeypatch)
    assert _run(root, "--stop-after", "3") == 0
    path = _store_dir(root) / "primary.json"
    before = path.read_bytes()

    def _fail(src: object, dst: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", _fail)
    with pytest.raises(OSError):
        _run(root, "--stop-after", "1")
    assert path.read_bytes() == before
    assert len(HumanLabelStore(_store_dir(root)).read_pass("primary")) == 3
