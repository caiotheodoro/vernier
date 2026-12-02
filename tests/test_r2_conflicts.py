"""Stage packets and import validation for R2 conflicts C1 and C2 (`scripts/r2_conflicts.py`,
`docs/R2-CONFLICTS.md`).

Every label written here is a fixed test answer typed by a stub into a `tmp_path` store under a
made-up rater id, as in `tests/test_r2_audit.py`. Nothing here reads judge output, and nothing
is written to `data/labels/`. Persistence is the real `HumanLabelStore` and the real audit log;
only the image viewer, the image fetch, the prompts and the clock are replaced. A placeholder
record is not a label and nothing below is a result.
"""

from __future__ import annotations

import ast
import hashlib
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

import human_labels_cli as cli_mod  # noqa: E402
import r2_audit as audit_mod  # noqa: E402
import r2_conflicts as mod  # noqa: E402

from vernier.labels.audit import ANSWER_FIELDS  # noqa: E402
from vernier.labels.store import HumanLabelStore  # noqa: E402
from vernier.models import HumanLabel  # noqa: E402

_RATER = "sim-r2"
_START = datetime(2030, 1, 20, 12, 0, tzinfo=timezone.utc)
_NOTE = "placeholder-note-not-a-label"
_ADJ = "V2-ADJUDICATE-153"


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of the frozen inputs with an empty label store, a ticking clock, and the viewer,
    the image fetch and the keyboard stubbed."""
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

    answers = ["1", "y", "", "medium", _NOTE]
    state = {"i": 0}

    def _input(*_args: object) -> str:
        value = answers[state["i"] % len(answers)]
        state["i"] += 1
        return value

    monkeypatch.setattr(cli_mod, "_LABEL_STORE_ROOT", root / "data" / "labels")
    monkeypatch.setattr(cli_mod, "image_bytes_for", lambda f: b"\xff\xd8\xff fake jpeg")
    monkeypatch.setattr(cli_mod, "_show_frame", lambda image_bytes: None)
    monkeypatch.setattr(cli_mod, "_now", _tick)
    monkeypatch.setattr("builtins.input", _input)
    monkeypatch.setattr(audit_mod, "_ROOT", root)
    return root


def _label(root: Path, n: int, stem: str = "V2-R2-153", rater: str = _RATER) -> None:
    manifest = root / "data" / "membership" / f"{stem}.json"
    assert cli_mod.main(["--rater", rater, "--pass", "primary", "--frame-manifest", str(manifest), "--stop-after", str(n)]) == 0


def _pass_file(root: Path, rater: str = _RATER) -> Path:
    return root / "data" / "labels" / rater / "primary.json"


def _status(report: dict[str, Any]) -> dict[str, str]:
    return {check["check"]: check["status"] for check in report["checks"]}


def _seal(root: Path, rater: str = _RATER) -> None:
    """A lock line for the rater's pass file, as `check_frozen.py --write` would add."""
    digest = hashlib.sha256(_pass_file(root, rater).read_bytes()).hexdigest()
    (root / "docs" / "FROZEN.sha256").write_text(f"{digest}  data/labels/{rater}/primary.json\n")


def _extension_stage(root: Path) -> dict[str, Any]:
    """A first stage begun and sealed, a packet for the extension, then extension labels."""
    _label(root, 4)
    _seal(root)
    packet = mod.build_packet(root, _RATER, "primary", "V2-EXTRA-117")
    _label(root, 3, stem="V2-EXTRA-117")
    return packet


def _adjudication_manifest(root: Path, n: int = 6) -> None:
    """A stand-in adjudication manifest: bare records of the registered manifest. Which frames
    is arbitrary; no pair of raters disagreed on anything to produce it."""
    records = json.loads((root / "data" / "membership" / "V2-R2-153.json").read_text())
    (root / "data" / "membership" / f"{_ADJ}.json").write_text(json.dumps(records[:n]))


# --- C1 ------------------------------------------------------------------------------------------


def test_c1_a_sealed_file_that_only_grew_passes_and_the_reseal_digests_are_reported(root: Path) -> None:
    packet = _extension_stage(root)
    assert packet["conflicts"]["C1"] == {**packet["conflicts"]["C1"], "applies": True, "sealed_in": ["docs/FROZEN.sha256"]}
    assert packet["conflicts"]["C2"]["applies"] is False
    lock_before = (root / "docs" / "FROZEN.sha256").read_bytes()

    report = mod.import_check(root, packet)
    assert report["ok"], report["checks"]
    assert set(_status(report).values()) == {"pass"}
    reseal = report["C1_reseal"]
    assert reseal["applies"] is True
    assert reseal["sha256_sealed"] == lock_before.split()[0].decode()
    assert reseal["sha256_now"] == hashlib.sha256(_pass_file(root).read_bytes()).hexdigest() != reseal["sha256_sealed"]
    assert (reseal["records_sealed"], reseal["records_now"]) == (4, 7)
    # It reports; it does not seal.
    assert (root / "docs" / "FROZEN.sha256").read_bytes() == lock_before


def test_c1_a_sealed_record_changed_is_refused(root: Path) -> None:
    packet = _extension_stage(root)
    records = json.loads(_pass_file(root).read_text())
    records[1]["seconds_spent"] += 1
    _pass_file(root).write_bytes(json.dumps(records, separators=(",", ":")).encode())
    report = mod.import_check(root, packet)
    assert _status(report)["grew_only"] == "fail"
    assert not report["ok"] and "C1_reseal" not in report


def test_c1_sealed_records_reordered_or_removed_are_refused(root: Path) -> None:
    packet = _extension_stage(root)
    original = json.loads(_pass_file(root).read_text())
    for edited in ([original[1], original[0], *original[2:]], original[1:]):
        _pass_file(root).write_bytes(json.dumps(edited, separators=(",", ":")).encode())
        assert _status(mod.import_check(root, packet))["grew_only"] == "fail"


def test_c1_another_pass_file_changing_during_the_stage_is_refused(root: Path) -> None:
    packet = _extension_stage(root)
    (root / "data" / "labels" / _RATER / "retest.json").write_text("[]")
    assert _status(mod.import_check(root, packet))["grew_only"] == "fail"


def test_nothing_added_since_the_packet_passes_and_asks_for_no_reseal(root: Path) -> None:
    _label(root, 4)
    _seal(root)
    packet = mod.build_packet(root, _RATER, "primary", "V2-EXTRA-117")
    report = mod.import_check(root, packet)
    assert report["ok"] and report["C1_reseal"]["applies"] is False
    assert _status(mod.import_check(root, packet, require_complete=True))["complete"] == "fail"


# --- nothing reaches the store except through the CLI -------------------------------------------


def test_a_record_written_past_the_cli_is_refused(root: Path) -> None:
    """The route a model's output, or anyone's, would have to take to become a label: a record
    appended to the pass file by something other than the labelling session."""
    packet = _extension_stage(root)
    order = mod.seeded_order(root, _RATER, "primary", "V2-EXTRA-117")
    template = HumanLabelStore(root / "data" / "labels" / _RATER).read_pass("primary")[-1]
    forged = HumanLabel.model_validate({**template.model_dump(by_alias=True), "frame_id": order[3].frame_id})
    HumanLabelStore(root / "data" / "labels" / _RATER).write(forged)

    status = _status(mod.import_check(root, packet))
    # In the seeded place, well formed, on the manifest: only the audit log tells it apart.
    assert status["grew_only"] == status["added_records"] == status["seeded_order"] == "pass"
    assert status["added_records_attested"] == "fail"


def test_added_records_with_no_audit_log_are_refused(root: Path) -> None:
    packet = _extension_stage(root)
    (root / "data" / "labels" / _RATER / "audit.jsonl").unlink()
    status = _status(mod.import_check(root, packet))
    assert status["log_extends_packet"] == status["added_records_attested"] == "fail"


def test_a_log_cut_back_past_the_packet_is_refused(root: Path) -> None:
    _label(root, 4)
    packet = mod.build_packet(root, _RATER, "primary", "V2-R2-153")
    log = root / "data" / "labels" / _RATER / "audit.jsonl"
    lines = log.read_text().splitlines(keepends=True)
    log.write_text("".join(lines[:-2]))
    assert _status(mod.import_check(root, packet))["log_extends_packet"] == "fail"


def test_a_session_on_another_manifest_after_the_packet_is_refused(root: Path) -> None:
    _label(root, 4)
    packet = mod.build_packet(root, _RATER, "primary", "V2-R2-153")
    _label(root, 2)
    _label(root, 1, stem="V2-EXTRA-117")
    status = _status(mod.import_check(root, packet))
    assert status["added_records"] == "fail"
    assert status["sessions_on_packet_stage"] == "fail"


def test_an_edited_packet_and_a_changed_input_are_refused(root: Path) -> None:
    packet = _extension_stage(root)
    edited = json.loads(json.dumps(packet))
    edited["baseline"]["passes"]["primary"]["records"] = 0
    assert _status(mod.import_check(root, edited)) == {"packet_intact": "fail"}

    rubric = root / "docs" / "RUBRIC.md"
    rubric.write_text(rubric.read_text() + "\n")
    assert _status(mod.import_check(root, packet))["inputs_unchanged"] == "fail"


# --- C2 ------------------------------------------------------------------------------------------


def test_c2_the_consensus_store_is_held_to_its_own_manifests_order(root: Path) -> None:
    _adjudication_manifest(root)
    packet = mod.build_packet(root, mod.ADJUDICATION_RATER, "primary", _ADJ)
    assert packet["conflicts"]["C2"]["applies"] is True and packet["stage"]["adjudicates"] == "V2-R2-153"
    _label(root, 6, stem=_ADJ, rater=mod.ADJUDICATION_RATER)

    report = mod.import_check(root, packet, require_complete=True)
    assert report["ok"], report["checks"]
    assert report["C2_order"] == {"applies": True, "held_to": f"777:adjudication:primary:{_ADJ}"}
    # The conflict as the runbook records it: the strict auditor's order check does not pass.
    strict = {c["check"]: c["status"] for c in audit_mod.audit(root, mod.ADJUDICATION_RATER)["checks"]}
    assert strict["presentation_order"] == "warn"


def test_c2_a_consensus_store_out_of_its_seeded_order_is_refused(root: Path) -> None:
    _adjudication_manifest(root)
    packet = mod.build_packet(root, mod.ADJUDICATION_RATER, "primary", _ADJ)
    _label(root, 3, stem=_ADJ, rater=mod.ADJUDICATION_RATER)
    path = _pass_file(root, mod.ADJUDICATION_RATER)
    records = json.loads(path.read_text())
    path.write_bytes(json.dumps([records[1], records[0], records[2]], separators=(",", ":")).encode())
    status = _status(mod.import_check(root, packet))
    assert status["seeded_order"] == "fail" and status["added_records_attested"] == "fail"


def test_packets_are_refused_for_stages_the_registration_does_not_have(root: Path) -> None:
    _adjudication_manifest(root)
    refused = [
        (_RATER, "primary", _ADJ),  # a consensus manifest under a rater's own id
        (mod.ADJUDICATION_RATER, "primary", "V2-R2-153"),  # the consensus id on a registered manifest
        ("qwen-relabel", "primary", "V2-R2-153"),  # a model is not a rater
        (_RATER, "primary", "G200-ego"),  # not a manifest of the second registration
        (_RATER, "primary", "V2-ADJUDICATE-999"),
    ]
    for rater, pass_, stem in refused:
        with pytest.raises(mod.PacketError):
            mod.build_packet(root, rater, pass_, stem)  # type: ignore[arg-type]

    path = root / "data" / "membership" / f"{_ADJ}.json"
    records = json.loads(path.read_text())
    path.write_text(json.dumps([{**records[0], "manipulation": True}, *records[1:]]))
    with pytest.raises(mod.PacketError, match="label fields"):
        mod.build_packet(root, mod.ADJUDICATION_RATER, "primary", _ADJ)
    foreign = json.loads((root / "data" / "membership" / "V2-EXTRA-117.json").read_text())[:2]
    path.write_text(json.dumps(foreign))
    with pytest.raises(mod.PacketError, match="not records of V2-R2-153"):
        mod.build_packet(root, mod.ADJUDICATION_RATER, "primary", _ADJ)


# --- blinding of what the tooling writes ---------------------------------------------------------


def _strings(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in (str(k), *_strings(v))]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return [str(value)]


def test_packet_sheet_and_reports_hold_no_answer_and_no_frame_id(root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _label(root, 4)
    capsys.readouterr()  # the labelling CLI prints each frame id to the rater; that is not this tooling's output
    out = tmp_path / "packet"
    assert mod.main(["--root", str(root), "packet", "--rater", _RATER, "--manifest", "V2-R2-153", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    _label(root, 3)
    capsys.readouterr()
    report_path = tmp_path / "import.json"
    assert mod.main(["--root", str(root), "import-check", "--packet", str(out / mod.PACKET_NAME), "--out", str(report_path)]) == 0
    consistency_path = tmp_path / "consistency.json"
    assert mod.main(["--root", str(root), "consistency", "--rater", _RATER, "--out", str(consistency_path)]) == 0
    assert mod.main(["--root", str(root), "status"]) == 0

    frame_ids = {r["frame_id"] for r in json.loads(_pass_file(root).read_text())}
    manifest_ids = {f.frame_id for f in mod.seeded_order(root, _RATER, "primary", "V2-R2-153")}
    texts = [p.read_text() for p in (out / mod.PACKET_NAME, out / mod.SHEET_NAME, report_path, consistency_path)] + [printed + capsys.readouterr().out]
    for text in texts:
        assert _NOTE not in text
        assert not any(frame_id in text for frame_id in frame_ids | manifest_ids)
    for path in (out / mod.PACKET_NAME, report_path, consistency_path):
        record = json.loads(path.read_text())
        assert not mod._answer_keys(record)
        assert not ANSWER_FIELDS & set(_strings(record))
    sheet = (out / mod.SHEET_NAME).read_text()
    header = next(line for line in sheet.splitlines() if line.startswith("| row"))
    assert not any(field in header for field in (*ANSWER_FIELDS, "answer", "hands"))
    assert len(re.findall(r"^\| \d+ \| `[0-9a-f]{10}` \| \| \| \| \|$", sheet, flags=re.M)) == 153
    assert json.loads((out / mod.PACKET_NAME).read_text())["order"]["order_sha256"] == hashlib.sha256(
        "\n".join(f.frame_id for f in mod.seeded_order(root, _RATER, "primary", "V2-R2-153")).encode()
    ).hexdigest()


def test_nothing_is_written_under_the_label_store(root: Path, tmp_path: Path) -> None:
    _label(root, 2)
    inside = root / "data" / "labels" / _RATER
    before = {p.name: p.read_bytes() for p in inside.iterdir()}
    assert mod.main(["--root", str(root), "packet", "--rater", _RATER, "--manifest", "V2-R2-153", "--out", str(inside / "packet")]) == 2
    assert mod.main(["--root", str(root), "consistency", "--rater", _RATER, "--out", str(inside / "c.json")]) == 2
    out = tmp_path / "p"
    assert mod.main(["--root", str(root), "packet", "--rater", _RATER, "--manifest", "V2-R2-153", "--out", str(out)]) == 0
    # Once per stage: a second packet would move the line the stage is held to.
    assert mod.main(["--root", str(root), "packet", "--rater", _RATER, "--manifest", "V2-R2-153", "--out", str(out)]) == 2
    assert {p.name: p.read_bytes() for p in inside.iterdir()} == before


def test_the_tooling_never_imports_judges_or_names_a_judge_artifact() -> None:
    source = (_REPO / "scripts" / "r2_conflicts.py").read_text()
    assert audit_mod.blinding_problems(source, "scripts/r2_conflicts.py") == []
    imported = [
        name
        for node in ast.walk(ast.parse(source))
        for name in (
            [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
        )
    ]
    assert "inter_rater_v2" not in imported and not any("judges" in name for name in imported)


def test_restated_names_equal_the_analysis_scripts() -> None:
    tree = ast.parse((_REPO / "scripts" / "inter_rater_v2.py").read_text())
    constants = {
        target.id: ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    assert constants["ADJUDICATION_RATER"] == mod.ADJUDICATION_RATER
    assert f'f"{mod.ADJUDICATION_PREFIX}{{' in (_REPO / "scripts" / "inter_rater_v2.py").read_text()
    assert mod.parent_manifest("V2-ADJUDICATE-153") == "V2-R2-153" and mod.parent_manifest("V2-ADJUDICATE-117") == "V2-EXTRA-117"


# --- one rater's files against each other ----------------------------------------------------------


def test_consistency_passes_a_clean_store_and_names_what_is_wrong_with_a_broken_one(root: Path) -> None:
    _label(root, 3)
    _label(root, 2, stem="V2-EXTRA-117")
    clean = mod.consistency(root, _RATER, min_separation_days=7)
    assert clean["ok"] and clean["compares_answers"] is False
    assert clean["counts"]["primary_blocks"] == [{"manifest": "V2-R2-153", "records": 3}, {"manifest": "V2-EXTRA-117", "records": 2}]

    _label(root, 1)  # back to the first manifest: the stages are interleaved
    assert _status(mod.consistency(root, _RATER))["manifests_not_interleaved"] == "fail"

    primary = json.loads(_pass_file(root).read_text())
    retest = [{**primary[0], "pass": "retest"}, {**primary[1], "pass": "retest", "rubric_rev": "0.0.0"}]
    retest[0]["labelled_at"] = (datetime.fromisoformat(primary[0]["labelled_at"]) + timedelta(days=8)).isoformat()
    retest[1]["labelled_at"] = (datetime.fromisoformat(primary[1]["labelled_at"]) + timedelta(days=9, hours=-72)).isoformat()
    (root / "data" / "labels" / _RATER / "retest.json").write_text(json.dumps(retest))
    status = _status(mod.consistency(root, _RATER, min_separation_days=7))
    assert status["retest_gap"] == "fail" and status["one_rubric_revision"] == "fail"
    assert status["retest_after_primary"] == status["retest_has_primary"] == "pass"


def test_consistency_reports_the_same_bytes_for_stores_that_differ_only_in_answers(root: Path) -> None:
    _label(root, 5)
    first = mod.render(mod.consistency(root, _RATER, min_separation_days=7))
    records = json.loads(_pass_file(root).read_text())
    for record in records:
        record.update(hands_visible=2, manipulation=False, difficulty="hard", note="another placeholder")
    _pass_file(root).write_text(json.dumps(records))
    assert mod.render(mod.consistency(root, _RATER, min_separation_days=7)) == first


def test_on_the_repository_the_first_raters_store_is_read_and_left_alone() -> None:
    store = _REPO / "data" / "labels" / "caio"
    before = {p.name: p.read_bytes() for p in store.iterdir()}
    status = mod.status(_REPO)
    # C1 as the runbook states it: the first rater's pass file is sealed and has no extension label.
    assert status["C1_reaches"] == ["caio"] and status["C2_reached"] is False
    assert status["raters"]["caio"]["passes"]["primary"]["on"]["V2-EXTRA-117"] == 0
    packet = mod.build_packet(_REPO, "caio", "primary", "V2-EXTRA-117")
    assert packet["conflicts"]["C1"]["applies"] is True
    assert mod.import_check(_REPO, packet)["ok"]
    described = mod.consistency(_REPO, "caio", min_separation_days=7)
    assert described["compares_answers"] is False
    # What docs/R2-CONFLICTS.md says of the committed store: the retest checks fail (D076), nothing else.
    assert {name for name, state in _status(described).items() if state == "fail"} == {"retest_has_primary", "retest_after_primary", "retest_gap"}
    assert {p.name: p.read_bytes() for p in store.iterdir()} == before


# --- the owner's runbook ---------------------------------------------------------------------------


def test_the_runbook_names_only_commands_that_exist_and_is_not_a_gate() -> None:
    text = (_REPO / "docs" / "R2-CONFLICTS.md").read_text()
    makefile = (_REPO / "Makefile").read_text()
    targets = set(re.findall(r"make (r2-[a-z0-9-]+)", text))
    assert {"r2-stage-packet", "r2-import-check", "r2-consistency", "r2-conflicts-status"} <= targets
    for target in targets:
        assert re.search(rf"^{re.escape(target)}:", makefile, flags=re.M), target
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert not any(t in validate.split("##")[0].split() for t in ("r2-stage-packet", "r2-import-check", "r2-consistency", "r2-conflicts-status"))
    for needle in ("No second-rater label exists", "decide neither", "docs/PREREG-V2.md"):
        assert needle in text
