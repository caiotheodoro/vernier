"""The held-run rehearsal execution-readiness package is exact, current and non-executing."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import check_ci_observations as ci_gate  # noqa: E402
import ci_held_owner_packet as packet  # noqa: E402
import close_chain as cc  # noqa: E402
import heldrun_rehearsal_execution_readiness as mod  # noqa: E402
import owner_decision_dossier as dossier  # noqa: E402


def test_committed_generated_files_are_current() -> None:
    value = mod.record(_REPO)
    assert (_REPO / mod.JSON_PATH).read_text() == mod.render_json(value)
    assert (_REPO / mod.MD_PATH).read_text() == mod.render_md(value)
    assert mod.check(_REPO) == []


def test_building_the_record_invokes_no_subprocess(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise AssertionError(f"record construction invoked a subprocess: {args!r} {kwargs!r}")

    monkeypatch.setattr(subprocess, "run", forbidden)
    assert mod.record(_REPO)["schema"] == mod.SCHEMA


def test_every_command_block_is_valid_bash_syntax() -> None:
    for name, block in mod.record(_REPO)["execution_commands"].items():
        script = "\n".join(block) + "\n"
        done = subprocess.run(["bash", "-n"], input=script, capture_output=True, text=True, check=False)
        assert done.returncode == 0, f"{name}: {done.stderr}"


def test_the_heavy_command_is_exactly_scoped_and_never_in_the_lightweight_entry_points() -> None:
    commands = mod.record(_REPO)["execution_commands"]
    flat = [command for block in commands.values() for command in block]
    assert sum(mod.HEAVY_COMMAND in command for command in flat) == 1
    assert commands["the_one_in_history_rehearsal"][0].startswith(mod.HEAVY_COMMAND + " ")
    assert not any("timeout" in command or "curl " in command or "wget " in command for command in flat)
    assert not any(command.startswith("git push") or command.startswith("git reset") or command.startswith("git rebase") for command in flat)
    makefile = (_REPO / "Makefile").read_text()
    section = makefile[makefile.index("heldrun-rehearsal-readiness:"):makefile.index("# Every record a waiver change or a decision entry makes stale")]
    assert "--rehearse-in-history" not in section
    assert mod.HEAVY_COMMAND not in section


def test_pipefail_is_part_of_setup_so_preflight_and_stage_refusals_cannot_hide_behind_tee() -> None:
    setup = mod.SETUP_COMMANDS
    pipefail = setup.index("set -o pipefail")
    assert pipefail < next(i for i, command in enumerate(setup) if "--preflight" in command and "tee" in command)


def test_bootstrap_add_command_does_not_name_the_deleted_rehearsal_path() -> None:
    adds = [command for command in mod.BOOTSTRAP_COMMANDS if command.startswith("git add ")]
    assert len(adds) == 1
    assert packet.REHEARSAL not in adds[0]
    assert packet.RECORD in adds[0] and packet.RENDERING in adds[0]
    assert dossier.RECORD not in adds[0] and dossier.RENDERED not in adds[0]
    assert not any("owner_decision_dossier" in command for command in mod.BOOTSTRAP_COMMANDS)


def test_exact_path_contract_is_derived_from_the_real_packet_and_dossier_constants() -> None:
    contract = mod.path_contract()
    expected = [
        packet.REHEARSAL,
        packet.RECORD,
        packet.RENDERING,
        dossier.RECORD,
        dossier.RENDERED,
    ]
    assert contract["files_written_by_the_bootstrap_commit"] == expected[:3]
    assert contract["files_written_by_the_retake_commit"] == expected
    assert contract["bootstrap_stage_exactly"] == {
        "D": [packet.REHEARSAL],
        "M": [packet.RECORD, packet.RENDERING],
    }
    assert contract["retake_stage_exactly"] == {
        "A": [packet.REHEARSAL],
        "M": [packet.RECORD, packet.RENDERING, dossier.RECORD, dossier.RENDERED],
    }
    assert packet.RECEIPT not in contract["files_written_by_the_retake_commit"]


def test_close_order_insertion_is_before_the_first_artifact_that_reads_the_rehearsal() -> None:
    position = mod.close_order_position(_REPO)
    keys = [phase.key for phase in cc.ORDER]
    assert position["existing_phase_for_this_retake"] == "no"
    assert position["integration_safe_insertion"] == "immediately before close-verifier-adversarial-audit, after final content"
    assert keys.index("close-verifier-adversarial-audit") < keys.index("owner-decision-dossier")
    assert position["close_verifier_adversarial_audit_position"] == keys.index("close-verifier-adversarial-audit") + 1
    assert "owner dossier byte-pins" in position["why"]


def test_stage_verification_accepts_only_the_exact_staged_statuses(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [f"D\t{packet.REHEARSAL}", *[f"M\t{path}" for path in (packet.RECORD, packet.RENDERING)]]

    def fake_git(root: Path, *args: str) -> Any:
        assert args[:3] == ("diff", "--cached", "--name-status")
        return SimpleNamespace(returncode=0, stdout="\n".join(rows) + "\n", stderr="")

    monkeypatch.setattr(mod, "_git", fake_git)
    assert mod.verify_stage(_REPO, kind="bootstrap") == []
    rows.append("M\tdocs/DECISIONS.md")
    assert any("outside the exact evidence contract" in finding and "docs/DECISIONS.md" in finding for finding in mod.verify_stage(_REPO, kind="bootstrap"))


def test_preflight_reports_input_drift_without_running_the_rehearsal(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden_rehearsal(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("preflight ran the heavyweight rehearsal")

    def fake_git(root: Path, *args: str) -> Any:
        if args[0] == "status":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise AssertionError(args)

    monkeypatch.setattr(packet, "rehearse_in_history", forbidden_rehearsal)
    monkeypatch.setattr(mod, "_git", fake_git)
    monkeypatch.setattr(ci_gate, "history_available", lambda root: None)
    monkeypatch.setattr(
        packet,
        "rehearsal_input_drift",
        lambda root: {
            "programs": {"changed": ["scripts/evidence_archive.py"], "added": [], "removed": []},
            "report_files": {"changed": [], "added": [], "removed": []},
            "report_fingerprint_recorded": True,
            "stale": True,
        },
    )
    findings, notes = mod.preflight(_REPO)
    assert findings == []
    assert any("changed program input(s): scripts/evidence_archive.py" in note for note in notes)
    assert any("retake is needed" in note for note in notes)
    assert notes[-1].startswith(f"decision state: {packet.NOT_DECIDED}")


def test_the_package_stores_no_live_rehearsal_state_that_success_would_falsify() -> None:
    value = json.loads((_REPO / mod.JSON_PATH).read_text())
    forbidden = {"inputs_sha256", "taken_utc", "report_files", "input_dependency_detection", "at_commit", "dispositions"}
    assert forbidden.isdisjoint(value)
    assert value["fingerprint_contract"]["live_drift_is_not_stored"].startswith("a successful retake must not")
    text = (_REPO / mod.MD_PATH).read_text()
    assert "is not evidence that the rehearsal has been retaken on this tree" in text


def test_failure_controls_are_forward_only_and_do_not_forge_an_owner_decision() -> None:
    value = mod.record(_REPO)
    assert value["decision"]["status"] == packet.NOT_DECIDED and value["decision"]["written_here"] == "none"
    rollback = "\n".join(value["rollback_controls"])
    assert "never reset or rewrite" in rollback and "new commits" in rollback
    flat = "\n".join(command for block in value["execution_commands"].values() for command in block)
    assert "git push" not in flat and "git reset" not in flat and "git rebase" not in flat
    assert mod.FAILURE_COMMANDS[0] == 'test -n "${BOOTSTRAP_HEAD:-}"'
    assert "release it" not in flat.lower() and "withdraw it" not in flat.lower()


def test_focused_packet_tests_are_named_as_packet_freshness_not_broad_validation() -> None:
    value = mod.record(_REPO)
    focused = next(command for command in mod.SUCCESS_COMMANDS if command.startswith("python3 -m pytest"))
    for name in (
        "test_the_committed_packet_is_what_the_script_computes_and_the_evidence_is_whole",
        "test_the_stored_rehearsal_is_of_the_bytes_here_and_decides_nothing",
        "test_the_rehearsal_shows_the_stale_packet_and_the_completed_post_decision_state",
    ):
        assert name in focused
    assert "test_the_archive_is_at_most_one_wave_behind" not in focused
    assert any("not broad validation" in claim and "archive-citation defect" in claim for claim in value["non_claims"])
