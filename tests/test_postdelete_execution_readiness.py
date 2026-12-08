"""The post-delete execution-readiness package: executable instructions, exact cascades,
resource provenance and the guarantee that building the package runs no heavyweight command.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import close_chain as cc  # noqa: E402
import history_waiver_followup as hwf  # noqa: E402
import postdelete_execution_readiness as mod  # noqa: E402
import postdelete_readiness_inputs as inputs  # noqa: E402
import waiver_interruption_evidence as wie  # noqa: E402
import waiver_second_interruption_evidence as wsie  # noqa: E402
import w24_postdelete_interruption_evidence as w24ie  # noqa: E402


def test_committed_generated_files_are_current() -> None:
    record = mod.record(_REPO)
    assert (_REPO / mod.JSON_PATH).read_text() == mod.render_json(record)
    assert (_REPO / mod.MD_PATH).read_text() == mod.render_md(record)
    assert mod.check(_REPO) == []


def _copy_authority_inputs(root: Path) -> None:
    """A scratch tree holding exactly the current dependency-closed input files."""
    for rel in mod.authority_input_paths(_REPO):
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_REPO / rel, target)


def test_dependency_closure_follows_transitive_sibling_imports(tmp_path: Path) -> None:
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "alpha.py").write_text("import os\nimport beta\n")
    (scripts / "beta.py").write_text("import sys\nimport gamma\n")
    (scripts / "gamma.py").write_text("VALUE = 1\n")
    closure = inputs.script_dependency_closure(tmp_path, (Path("scripts/alpha.py"),))
    assert closure == (Path("scripts/alpha.py"), Path("scripts/beta.py"), Path("scripts/gamma.py"))


def test_dependency_surface_mutation_controls() -> None:
    surface = mod.authority_input_paths(_REPO)
    assert inputs.dependency_surface_problems(surface) == []
    for removed in inputs.REQUIRED_INPUTS:
        mutated = tuple(path for path in surface if path != removed)
        problems = inputs.dependency_surface_problems(mutated)
        assert problems and str(removed) in problems[0], removed
    duplicated = inputs.dependency_surface_problems((*surface, surface[0]))
    assert any("listed more than once" in problem for problem in duplicated)
    self_referential = inputs.dependency_surface_problems((*surface, mod.JSON_PATH))
    assert any("output(s) are also inputs" in problem for problem in self_referential)


@pytest.mark.parametrize(
    "rel",
    [
        "Makefile",
        "scripts/close_chain.py",
        "scripts/history_waiver_followup.py",
        "scripts/validation_log_zip.py",
        "scripts/evidence_archive.py",
    ],
)
def test_a_mutated_direct_or_transitive_authority_input_is_named_by_pin_drift(tmp_path: Path, rel: str) -> None:
    _copy_authority_inputs(tmp_path)
    (tmp_path / mod.JSON_PATH).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_REPO / mod.JSON_PATH, tmp_path / mod.JSON_PATH)
    target = tmp_path / rel
    target.write_text(target.read_text() + "\n# dependency mutation control\n")
    drift = mod.authority_pin_drift(tmp_path)
    assert any(problem.startswith(f"authority input pin is stale: {rel} ") for problem in drift), drift


def test_a_new_sibling_import_joins_the_surface_and_is_reported_as_a_missing_pin(tmp_path: Path) -> None:
    _copy_authority_inputs(tmp_path)
    (tmp_path / mod.JSON_PATH).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_REPO / mod.JSON_PATH, tmp_path / mod.JSON_PATH)
    close_chain = tmp_path / "scripts/close_chain.py"
    close_chain.write_text(close_chain.read_text() + "\nimport zz_new_dependency\n")
    (tmp_path / "scripts/zz_new_dependency.py").write_text("VALUE = 1\n")
    drift = mod.authority_pin_drift(tmp_path)
    assert any("authority input is missing from the committed pin table: scripts/zz_new_dependency.py" in problem for problem in drift), drift


def test_removing_a_transitive_import_is_reported_as_an_extra_committed_pin(tmp_path: Path) -> None:
    _copy_authority_inputs(tmp_path)
    (tmp_path / mod.JSON_PATH).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_REPO / mod.JSON_PATH, tmp_path / mod.JSON_PATH)
    close_chain = tmp_path / "scripts/close_chain.py"
    close_chain.write_text(close_chain.read_text().replace("import close_verifier_audit_inputs as cva", "# mutation: removed cva import", 1))
    drift = mod.authority_pin_drift(tmp_path)
    assert any("committed pin table names a path outside the current dependency surface: scripts/close_verifier_audit_inputs.py" in problem for problem in drift), drift


def test_fixed_point_write_in_scratch_is_current_and_byte_identical(tmp_path: Path) -> None:
    _copy_authority_inputs(tmp_path)
    mod.write_fixed_point(tmp_path)
    assert mod.check(tmp_path) == []
    assert (tmp_path / mod.JSON_PATH).read_bytes() == (_REPO / mod.JSON_PATH).read_bytes()
    assert (tmp_path / mod.MD_PATH).read_bytes() == (_REPO / mod.MD_PATH).read_bytes()


def test_the_fixed_point_writer_refuses_an_oscillating_regeneration(tmp_path: Path) -> None:
    _copy_authority_inputs(tmp_path)
    calls = 0

    def oscillate(root: Path) -> None:
        nonlocal calls
        calls += 1
        marker = str(calls % 2)
        (root / mod.JSON_PATH).parent.mkdir(parents=True, exist_ok=True)
        (root / mod.JSON_PATH).write_text(marker)
        (root / mod.MD_PATH).write_text(marker)

    with pytest.raises(mod.ReadinessError, match="not a byte fixed point"):
        mod.write_fixed_point(tmp_path, oscillate)
    assert calls == 2


def test_the_fixed_point_writer_refuses_an_authority_input_mutation_during_write(tmp_path: Path) -> None:
    _copy_authority_inputs(tmp_path)
    calls = 0

    def racing_write(root: Path) -> None:
        nonlocal calls
        calls += 1
        makefile = root / "Makefile"
        makefile.write_text(makefile.read_text() + "# racing composition edit\n")
        mod.write(root)

    with pytest.raises(mod.ReadinessError, match="authority input moved"):
        mod.write_fixed_point(tmp_path, racing_write)
    assert calls == 1


def test_building_the_record_invokes_no_subprocess(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise AssertionError(f"record construction invoked a subprocess: {args!r} {kwargs!r}")

    monkeypatch.setattr(subprocess, "run", forbidden)
    assert mod.record(_REPO)["schema"] == mod.SCHEMA


def test_close_order_excerpt_is_the_real_close_order_prefix() -> None:
    rows = mod.record(_REPO)["close_order_excerpt"]
    assert [row["phase"] for row in rows] == [
        "content", "paper-read-accounts", "space-stats", "removal-patch",
        "post-delete-rehearsal", "runbook-rehearsal", "waiver-owner-package",
        "held-run-history-rehearsal", "close-verifier-adversarial-audit", "push-1",
    ]
    positions = {phase.key: index for index, phase in enumerate(cc.ORDER, 1)}
    assert all(row["position"] == positions[row["phase"]] for row in rows)
    assert rows[4]["command"] == "make waiver-followup-rehearse"


def test_every_command_block_is_valid_bash_syntax() -> None:
    for name, block in mod.record(_REPO)["execution_commands"].items():
        script = "\n".join(block) + "\n"
        done = subprocess.run(["bash", "-n"], input=script, capture_output=True, text=True, check=False)
        assert done.returncode == 0, f"{name}: {done.stderr}"


def test_exact_rehearsal_command_is_logged_full_validation_not_the_make_alias() -> None:
    commands = mod.record(_REPO)["execution_commands"]
    rehearsal = commands["the_one_full_rehearsal"]
    assert rehearsal[0] == 'python3 scripts/history_waiver_followup.py rehearse-removal --validate --keep-log "$LOGDIR/postdelete-validate.log" > "$LOGDIR/postdelete-wrapper.log" 2>&1'
    assert "--validate" in rehearsal[0] and "--keep-log" in rehearsal[0]
    assert not any("timeout" in command or "make -k validate" in command for command in rehearsal)
    flat = [command for block in commands.values() for command in block]
    assert not any(command.startswith("git push") for command in flat)
    assert not any(command.startswith("make waiver-followup-rehearse") for command in flat)


def test_generated_pre_rehearsal_commit_uses_real_git_paths() -> None:
    commands = mod.record(_REPO)["execution_commands"]["pre_rehearsal_record_retakes"]
    commit = next(command for command in commands if command.startswith("if ! git diff --quiet"))
    assert "#" not in commit
    assert "docs/HANDOFF.md " in commit
    inputs = {row["path"] for row in mod.record(_REPO)["authority_inputs"]}
    assert "Makefile" in inputs
    assert "scripts/heavyweight_environment_contract.py" in inputs
    assert "scripts/heavyweight_environment_contract.py" in {str(path) for path in mod.inputs.SCRIPT_ENTRYPOINTS}


def test_makefile_exposes_generation_and_check_without_running_the_rehearsal() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "postdelete-execution-readiness:" in makefile
    assert "check-postdelete-execution-readiness:" in makefile
    section = makefile[makefile.index("postdelete-execution-readiness:"):makefile.index("# Every record a waiver change or a decision entry makes stale")]
    assert "rehearse-removal" not in section
    assert "--validate" not in section


def test_ordering_and_durable_log_contract() -> None:
    commands = mod.record(_REPO)["execution_commands"]
    assert list(commands) == [
        "setup_lock_logs_and_resources", "pre_rehearsal_record_retakes", "cheap_gates_before_the_long_run",
        "preflight_and_narrowed_probe", "the_one_full_rehearsal", "success_branch",
        "failure_or_interruption_branch", "ordered_cascade_after_success",
    ]
    setup = commands["setup_lock_logs_and_resources"]
    assert any(command == 'LOGDIR="$ROOT/.git/postdelete-execution/$START_HEAD12-$SESSION"' for command in setup)
    assert any(command == "flock -n 9" for command in setup)
    assert any("resource-preflight.txt" in command and "2 * OBJECT_BYTES + TREE_BYTES" in command for command in setup)
    assert "python3 scripts/heavyweight_environment_contract.py --probe" in setup
    assert any(command.startswith("make check-heavyweight-environment-contract ") for command in commands["cheap_gates_before_the_long_run"])
    preflight = commands["preflight_and_narrowed_probe"]
    assert preflight[0].startswith("make waiver-rehearsal-preflight RULE=equality-with-baseline ")
    assert 'LOG="$LOGDIR/postdelete-validate.log"' in preflight[0]
    assert preflight[-1] == 'make waiver-chain-narrow > "$LOGDIR/narrow-probe.log" 2>&1'


def test_expected_stale_cascades_are_close_chain_impacts_not_transcribed() -> None:
    cascades = mod.record(_REPO)["expected_stale_cascades"]
    followup = cc.impact(list(cc.FOLLOWUP))
    assert cascades["postdelete_record_written"]["stale"] == followup["stale"]
    assert cascades["postdelete_record_written"]["redo"] == followup["redo"]
    assert cascades["postdelete_record_written"]["stale_directly"] == followup["stale_directly"]
    assert "runbook-rehearsal" in followup["stale"]
    assert "waiver-owner-package" in followup["stale"]
    assert "owner-decision-dossier" in followup["stale"]
    runbook = cc.impact(list(cc.OWNER))
    assert cascades["runbook_record_written"]["stale"] == runbook["stale"]
    assert cascades["waiver_owner_package_written"]["redo"] == cc.impact(list(cc.WAIVER_OWNER_PACKAGE))["redo"]


def test_expected_validation_shape_comes_from_the_rehearsal_rule_constants() -> None:
    exp = mod.record(_REPO)["expected_rehearsal_observation"]
    assert exp["validate_targets_failed_exactly"] == [*hwf.SNAPSHOT_GATES, "test"]
    assert exp["required_test_files_failed"] == list(hwf.REQUIRED_SNAPSHOT_TESTS)
    assert exp["conditional_test_files"] == list(hwf.CONDITIONAL_SNAPSHOT_TESTS)
    assert exp["conditional_rule"] == hwf.RULE
    assert exp["tracked_files_written_by_validate"] == []
    assert exp["snapshot_stale_file_named_exactly"] == [hwf.SPACE_STATS]


def test_resource_budget_is_derived_from_committed_full_run_evidence() -> None:
    record = mod.record(_REPO)["resource_budget"]
    full = json.loads((_REPO / mod.FULL_RUN).read_text())
    start = datetime.fromisoformat(full["started_utc"].replace("Z", "+00:00"))
    end = datetime.fromisoformat(full["ended_utc"].replace("Z", "+00:00"))
    elapsed = int((end - start).total_seconds())
    assert record["historical_evidence"]["elapsed_seconds"] == elapsed
    assert record["wall_clock"]["scheduling_reservation_seconds"] == elapsed * 2
    assert record["wall_clock"]["hard_timeout"].startswith("none")
    assert record["processes"]["operator_shells"] == 1
    assert record["processes"]["concurrent_rehearsals_or_validations"] == 0
    assert "no committed memory measurement" in record["memory"]


def test_rollback_branch_preserves_failure_before_controlled_restore() -> None:
    commands = mod.record(_REPO)["execution_commands"]["failure_or_interruption_branch"]
    fragment = next(command for command in commands if "git restore --source=HEAD" in command)
    assert fragment.index("cp docs/HISTORY-WAIVER-FOLLOWUP.json") < fragment.index("git restore --source=HEAD")
    assert "docs/observations/waiver-rehearsal/$FAILID.json" in fragment
    controls = mod.record(_REPO)["rollback_controls"]
    assert any("never use reset, rebase or a pushed-history rewrite" in item for item in controls)
    assert any("return to content" in item for item in controls)


def test_preflight_runs_only_cheap_local_fact_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        stdout = ""
        if cmd[:3] == ["git", "rev-parse", "--show-toplevel"]:
            stdout = str(_REPO) + "\n"
        elif cmd[:2] == ["git", "status"]:
            stdout = ""
        elif cmd[0] == "du":
            stdout = "100\t" + cmd[-1] + "\n"
        elif cmd[0] == "df":
            stdout = "Avail\n1000000\n"
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("PYTHONPATH", "src")
    found = mod.preflight(_REPO)
    forbidden = ("make", "pytest", "rehearse-removal", "waiver-chain-narrow")
    assert not any(any(word in part for part in cmd for word in forbidden) for cmd in calls)
    assert [row["answer"] for row in found["checks"]].count("FAILS") <= 1  # Python may not be 3.11 in a lightweight worker venv.
    assert found["runs_no_heavy_command"] is True


def test_wave20_interruption_evidence_is_byte_exact_and_not_a_completion() -> None:
    data = (_REPO / wie.LOG_PATH).read_bytes()
    artifact = json.loads((_REPO / wie.OUT_PATH).read_text())
    assert wie.check(_REPO) == []
    assert artifact["evidence_file"]["sha256"] == hashlib.sha256(data).hexdigest()
    assert artifact["evidence_file"]["bytes"] == len(data)
    assert artifact["parse"]["command_lines"] == 1
    assert artifact["parse"]["make_terminated_lines"] == 1
    assert artifact["parse"]["completion_marker_lines"] == 0
    assert artifact["parse"]["record_write_marker_lines"] == 0
    assert artifact["parse"]["unrecognized_lines"] == 0
    assert artifact["classification"] == "interrupted_before_completion"
    assert artifact["reading"] == {
        "completed_record_written": False,
        "count_as_a_run_under_d149_or_d211": False,
        "evidence_kind": "interruption",
        "negative_completion": False,
        "positive_completion": False,
    }
    assert b"Terminated" in data
    assert b"DOES NOT HOLD" not in data


def test_wave21_second_interruption_evidence_is_byte_exact_and_not_a_completion() -> None:
    harvest = json.loads((_REPO / wsie.HARVEST_PATH).read_text())
    artifact = json.loads((_REPO / wsie.OUT_PATH).read_text())
    stdout = (_REPO / wsie.STDOUT_COPY).read_bytes()
    preflight = (_REPO / wsie.PREFLIGHT_COPY).read_bytes()
    assert wsie.check(_REPO) == []
    assert artifact["evidence_files"]["stdout_copy"]["sha256"] == hashlib.sha256(stdout).hexdigest()
    assert artifact["evidence_files"]["preflight_copy"]["sha256"] == hashlib.sha256(preflight).hexdigest()
    assert stdout == b""
    assert len(preflight) == harvest["external_paths"]["preflight"]["bytes"]
    assert harvest["external_paths"]["keep_log"]["exists"] is False
    assert harvest["processes"]["matching_rows"] == []
    assert all(row["proc_exists"] is False for row in harvest["processes"]["reported_pids"])
    assert harvest["scratch"]["work"]["git_head"] == wsie.POST_REMOVAL_COMMIT
    assert harvest["scratch"]["work"]["git_head_parent"] == wsie.FINAL_INTEGRATION_HEAD
    assert harvest["scratch"]["work"]["worktree_clean"] is True
    assert all(row["worktree_matches_head"] is True for row in harvest["integration_tree"]["followup_records"].values())
    assert artifact["classification"] == "interrupted_before_completion"
    assert all(artifact["parse"]["conditions"].values())
    assert artifact["reading"] == {
        "completed_record_written": False,
        "count_as_a_run_under_d149_or_d211": False,
        "evidence_kind": "interruption",
        "negative_completion": False,
        "positive_completion": False,
    }


def test_wave24_interruption_evidence_is_byte_exact_and_not_a_completion() -> None:
    harvest = json.loads((_REPO / w24ie.HARVEST_PATH).read_text())
    artifact = json.loads((_REPO / w24ie.OUT_PATH).read_text())
    status_before = (_REPO / w24ie.STATUS_COPY).read_bytes()
    assert w24ie.check(_REPO) == []
    assert artifact["evidence_files"]["status_before_copy"]["sha256"] == hashlib.sha256(status_before).hexdigest()
    assert artifact["evidence_files"]["status_before_copy"]["bytes"] == len(status_before)
    assert status_before == b""
    assert harvest["scratch"]["work"]["git_head"] == w24ie.ATTEMPT_HEAD
    assert harvest["scratch"]["remote"]["under_test"] == w24ie.ATTEMPT_HEAD
    assert harvest["scratch"]["remote"]["worker_branch_ref"] == w24ie.ATTEMPT_HEAD
    assert harvest["scratch"]["remote"]["waived_blob_reachable_from_any_ref"] is False
    assert harvest["scratch"]["work"]["waived_blob_reachable_from_any_ref"] is False
    assert harvest["scratch"]["work"]["worktree_clean"] is True
    assert all(row["worktree_matches_head"] is True for row in harvest["integration_tree"]["followup_records"].values())
    assert artifact["classification"] == "interrupted_before_completion"
    assert artifact["parse"]["conditions"]["no_active_rehearsal_process_at_harvest"] is True
    assert all(artifact["parse"]["conditions"].values())
    assert artifact["reading"] == {
        "completed_record_written": False,
        "count_as_a_run_under_d149_or_d211": False,
        "current_content_rehearsal": False,
        "evidence_kind": "interruption",
        "negative_completion": False,
        "positive_completion": False,
    }


def test_second_interruption_classification_is_exactly_conditioned(tmp_path: Path) -> None:
    for rel in (wsie.HARVEST_PATH, wsie.STDOUT_COPY, wsie.PREFLIGHT_COPY):
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_REPO / rel, target)
    harvest_path = tmp_path / wsie.HARVEST_PATH
    harvest = json.loads(harvest_path.read_text())
    harvest["external_paths"]["keep_log"]["exists"] = True
    harvest_path.write_text(json.dumps(harvest, indent=2, sort_keys=True) + "\n")
    mutated = wsie.build(tmp_path)
    assert mutated["classification"] == "unclassified_preserved_bytes"
    assert mutated["parse"]["conditions"]["keep_log_was_absent"] is False
    assert mutated["reading"]["positive_completion"] is False
    assert mutated["reading"]["negative_completion"] is False


def test_second_interruption_harvest_refuses_to_overwrite_preserved_evidence(tmp_path: Path) -> None:
    target = tmp_path / wsie.HARVEST_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("already preserved\n")
    with pytest.raises(wsie.HarvestError, match="refusing to overwrite an existing harvest"):
        wsie.harvest(tmp_path)
    assert target.read_text() == "already preserved\n"
    assert not (tmp_path / wsie.STDOUT_COPY).exists()
    assert not (tmp_path / wsie.PREFLIGHT_COPY).exists()


def test_wave24_interruption_harvest_refuses_to_overwrite_preserved_evidence(tmp_path: Path) -> None:
    target = tmp_path / w24ie.HARVEST_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("already preserved\n")
    with pytest.raises(w24ie.HarvestError, match="refusing to overwrite an existing harvest"):
        w24ie.harvest(tmp_path)
    assert target.read_text() == "already preserved\n"
    assert not (tmp_path / w24ie.STATUS_COPY).exists()


def test_interruption_evidence_generation_invokes_no_rehearsal_or_subprocess(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise AssertionError(f"interruption evidence construction invoked a subprocess: {args!r} {kwargs!r}")

    monkeypatch.setattr(subprocess, "run", forbidden)
    artifact = wie.build(_REPO)
    second = wsie.build(_REPO)
    w24 = w24ie.build(_REPO)
    assert artifact["classification"] == "interrupted_before_completion"
    assert second["classification"] == "interrupted_before_completion"
    assert w24["classification"] == "interrupted_before_completion"
    makefile = (_REPO / "Makefile").read_text()
    section = makefile[makefile.index("waiver-interruption-evidence:"):makefile.index("# The integration execution package")]
    assert "rehearse-removal" not in section
    assert "--validate" not in section
    assert "make waiver-followup-rehearse" not in section
    assert "--harvest" not in section


def test_the_package_binds_the_interruption_as_interruption_not_negative_completion() -> None:
    record = mod.record(_REPO)
    prior = record["prior_interrupted_attempt"]
    artifact = json.loads((_REPO / wie.OUT_PATH).read_text())
    assert prior["artifact"] == str(wie.OUT_PATH)
    assert prior["artifact_sha256"] == hashlib.sha256((_REPO / wie.OUT_PATH).read_bytes()).hexdigest()
    assert prior["classification"] == "interrupted_before_completion"
    assert prior["evidence_kind"] == "interruption"
    assert "Neither a positive nor a negative completion" in prior["completion_reading"]
    assert "never count them as a completed DOES-NOT-HOLD run" in prior["preservation_rule"]
    assert artifact["reading"]["negative_completion"] is False
    assert any("never folded into the run ledger as a completed negative rehearsal" in item for item in record["rollback_controls"])
    assert any("worker-only lane" in item for item in record["refusal_controls"])
    cheap = record["execution_commands"]["cheap_gates_before_the_long_run"]
    assert cheap[0] == 'make check-waiver-interruption-evidence > "$LOGDIR/gates/check-waiver-interruption-evidence.log" 2>&1'


def test_the_package_binds_the_second_interruption_as_interruption_not_negative_completion() -> None:
    record = mod.record(_REPO)
    second = record["second_prior_interrupted_attempt"]
    artifact = json.loads((_REPO / wsie.OUT_PATH).read_text())
    assert second["artifact"] == str(wsie.OUT_PATH)
    assert second["artifact_sha256"] == hashlib.sha256((_REPO / wsie.OUT_PATH).read_bytes()).hexdigest()
    assert second["harvest"] == str(wsie.HARVEST_PATH)
    assert second["stdout_bytes"] == 0
    assert second["stdout_sha256"] == hashlib.sha256(b"").hexdigest()
    assert second["classification"] == "interrupted_before_completion"
    assert second["evidence_kind"] == "interruption"
    assert "Neither a positive nor a negative completion" in second["completion_reading"]
    assert "never count this attempt as a completed DOES-NOT-HOLD run" in second["preservation_rule"]
    assert artifact["reading"]["negative_completion"] is False
    assert any("second wave-21 attempt" in item and "interruption evidence only" in item for item in record["refusal_controls"])
    assert any("second wave-21 interruption bytes" in item for item in record["rollback_controls"])


def test_the_package_binds_the_wave24_interruption_as_interruption_not_current_content_evidence() -> None:
    record = mod.record(_REPO)
    w24 = record["wave24_interrupted_attempt"]
    artifact = json.loads((_REPO / w24ie.OUT_PATH).read_text())
    assert w24["artifact"] == str(w24ie.OUT_PATH)
    assert w24["artifact_sha256"] == hashlib.sha256((_REPO / w24ie.OUT_PATH).read_bytes()).hexdigest()
    assert w24["harvest"] == str(w24ie.HARVEST_PATH)
    assert w24["status_before_bytes"] == 0
    assert w24["status_before_sha256"] == hashlib.sha256(b"").hexdigest()
    assert w24["attempt_head"] == w24ie.ATTEMPT_HEAD
    assert w24["classification"] == "interrupted_before_completion"
    assert w24["evidence_kind"] == "interruption"
    assert "Neither a positive nor a negative completion" in w24["completion_reading"]
    assert "not a rehearsal of the current integration content" in w24["contrast"]
    assert artifact["reading"]["negative_completion"] is False
    assert artifact["reading"]["current_content_rehearsal"] is False
    assert any("wave-24 worker attempt" in item and "interruption evidence only" in item for item in record["refusal_controls"])
    assert any("wave-24 interruption bytes" in item for item in record["rollback_controls"])


def test_close_order_retake_contract_has_exact_commit_boundaries() -> None:
    record = mod.record(_REPO)
    contract = record["close_order_retake_contract"]
    units = contract["ordered_units"]
    assert [unit["unit"] for unit in units] == [
        "pre-rehearsal records",
        "post-delete rehearsal",
        "runbook rehearsal",
        "waiver owner package",
    ]
    postdelete = units[1]
    runbook = units[2]
    owner_package = units[3]
    assert postdelete["close_phase_position"] < runbook["close_phase_position"] < owner_package["close_phase_position"]
    assert "before starting the runbook rehearsal" in postdelete["commit_boundary"]
    assert "docs/HISTORY-WAIVER-FOLLOWUP.json" in postdelete["commit_boundary"]
    assert "docs/HISTORY-WAIVER-OWNER-CHECK.json" in runbook["commit_boundary"]
    assert "before regenerating the waiver owner package" in runbook["commit_boundary"]
    assert "docs/WAIVER-OWNER-D149-D211.json" in owner_package["commit_boundary"]
    assert "final integration content" in contract["scope_gate"]
    assert "deliberately outside the pre-push heavyweight retake" in contract["owner_dossier_boundary"]


def test_ordered_cascade_commits_runbook_before_owner_package_and_never_executes_here() -> None:
    commands = mod.record(_REPO)["execution_commands"]["ordered_cascade_after_success"]
    runbook = next(i for i, command in enumerate(commands) if command.startswith("make waiver-runbook-rehearse"))
    runbook_commit = next(i for i, command in enumerate(commands) if "runbook-rehearsal: retaken" in command)
    owner_package = next(i for i, command in enumerate(commands) if command.startswith("make waiver-owner-d149-d211"))
    owner_commit = next(i for i, command in enumerate(commands) if "waiver-owner-package: retaken" in command)
    assert runbook < runbook_commit < owner_package < owner_commit
    assert not any(command.startswith("git push") for command in commands)
    assert mod.record(_REPO)["close_order_retake_contract"]["scope_gate"].startswith("Execute the heavyweight units only in the integration checkout")


def test_interruption_inputs_join_the_dependency_closed_surface() -> None:
    surface = set(mod.authority_input_paths(_REPO))
    assert inputs.W20_INTERRUPTED_RUN in surface
    assert inputs.W20_INTERRUPTED_LOG in surface
    assert set(inputs.W21_SECOND_INTERRUPTED_INPUTS) <= surface
    assert set(inputs.W24_INTERRUPTED_INPUTS) <= surface
    assert Path("scripts/waiver_interruption_evidence.py") in surface
    assert Path("scripts/waiver_second_interruption_evidence.py") in surface
    assert Path("scripts/w24_postdelete_interruption_evidence.py") in surface
    record = mod.record(_REPO)
    paths = {row["path"] for row in record["authority_inputs"]}
    assert str(inputs.W20_INTERRUPTED_RUN) in paths
    assert str(inputs.W20_INTERRUPTED_LOG) in paths
    assert all(str(path) in paths for path in inputs.W21_SECOND_INTERRUPTED_INPUTS)
    assert all(str(path) in paths for path in inputs.W24_INTERRUPTED_INPUTS)
    assert "scripts/waiver_interruption_evidence.py" in paths
    assert "scripts/waiver_second_interruption_evidence.py" in paths
    assert "scripts/w24_postdelete_interruption_evidence.py" in paths
