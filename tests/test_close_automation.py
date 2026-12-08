"""Negative controls and recovery semantics for `scripts/close_automation.py`.

The API stands in these tests are deliberately hostile or ambiguous: a run is green only when
GitHub says both `completed` and `success`. Nothing here contacts GitHub.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "scripts"))

import close_automation as ca  # noqa: E402
import close_runs as cr  # noqa: E402
import close_chain as cc  # noqa: E402


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class FakeAPI:
    """A scripted API endpoint. It counts calls so a terminal red answer cannot be passed off as green later."""

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = list(responses)
        self.calls = 0

    def __call__(self) -> Mapping[str, Any]:
        self.calls += 1
        if len(self.responses) > 1:
            return self.responses.pop(0)
        return self.responses[0]


def _response(status: str, conclusion: str | None, run_id: int = 77) -> dict[str, Any]:
    return {"http_status": 200, "head_sha": "a" * 40, "runs": [{"id": run_id, "status": status, "conclusion": conclusion}]}


def _wait(api: FakeAPI) -> ca.WaitReport:
    clock = Clock()
    return ca.wait_for_hosted_run(api, timeout_minutes=10, poll_seconds=1, sleep=clock.sleep, monotonic=clock.monotonic)


@pytest.mark.parametrize(
    ("status", "conclusion", "want"),
    [
        ("completed", "success", ca.GREEN),
        ("completed", "failure", ca.RED),
        ("completed", "cancelled", ca.RED),
        ("completed", None, ca.RED),
        ("in_progress", "success", ca.UNFINISHED),
        ("queued", "success", ca.UNFINISHED),
    ],
)
def test_only_completed_success_is_green(status: str, conclusion: str | None, want: str) -> None:
    assert ca.classify_run(ca.HostedRun(1, status, conclusion)) == want


def test_fake_api_control_a_completed_failure_is_terminal_and_never_becomes_success() -> None:
    api = FakeAPI([
        _response("in_progress", None),
        _response("completed", "failure"),
        _response("completed", "success"),  # a lying later answer the waiter must never ask for
    ])
    report = _wait(api)
    assert report.outcome == ca.RED and report.run.conclusion == "failure"
    assert api.calls == 2


@pytest.mark.parametrize("conclusion", [None, "cancelled", "timed_out", "action_required"])
def test_fake_api_negative_controls_a_completed_non_success_or_missing_conclusion_is_not_green(conclusion: str | None) -> None:
    api = FakeAPI([_response("completed", conclusion), _response("completed", "success")])
    assert _wait(api).outcome == ca.RED
    assert api.calls == 1


def test_fake_api_control_success_written_on_an_unfinished_run_is_not_accepted_until_completion() -> None:
    api = FakeAPI([_response("in_progress", "success"), _response("completed", "success")])
    report = _wait(api)
    assert report.outcome == ca.GREEN and api.calls == 2


def test_malformed_api_answers_are_refusals_not_success() -> None:
    for bad in (
        {"runs": None},
        {"runs": "completed"},
        {"runs": [{"id": "not-an-int", "status": "completed", "conclusion": "success"}]},
        {"runs": [{"id": 7, "status": "completed", "conclusion": 1}]},
    ):
        with pytest.raises(ca.Refusal, match="not evidence of success|did not read"):
            ca.newest_run(bad)


def _base_key(key: str) -> str:
    return key.split("/", 1)[0]


def _phases_after_first_red_candidate(events: tuple[cr.Event, ...]) -> tuple[str, ...]:
    at = next(
        i
        for i, event in enumerate(events)
        if isinstance(event, cr.RunEnds) and event.push.endswith("push-2") and event.conclusion != cr.SUCCESS
    )
    return tuple(
        _base_key(event.key)
        for event in events[at + 1 :]
        if not isinstance(event, cr.RunEnds)
    )


def test_narrow_red_candidate_recovery_is_the_close_runs_model_plus_explicit_no_write_operational_gates() -> None:
    operational = {"push-2-freshness-gate", "push-3-freshness-gate"}
    assert tuple(key for key in ca.recovery_order() if key not in operational) == _phases_after_first_red_candidate(cr.executed(1))
    assert ca.recovery_order()[:10] == (
        "fix",
        "ci-runs-record",
        "ci-red-ledger",
        "close-verifier-adversarial-audit-after-ledger",
        "close-runs-settled",
        "close-integration-checklist",
        "privacy-absence",
        "paper-stamp",
        "push-2-freshness-gate",
        "push-2",
    )
    assert ca.recovery_order().index("fix") < ca.recovery_order().index("ci-runs-record") < ca.recovery_order().index("ci-red-ledger") < ca.recovery_order().index("privacy-absence") < ca.recovery_order().index("push-2")
    assert ca.recovery_order().index("ci-red-ledger") < ca.recovery_order().index("close-verifier-adversarial-audit-after-ledger") < ca.recovery_order().index("close-integration-checklist") < ca.recovery_order().index("privacy-absence")
    assert ca.recovery_order().index("paper-stamp") < ca.recovery_order().index("push-2-freshness-gate") < ca.recovery_order().index("push-2")
    assert ca.recovery_order().index("ci-record-close-stamp") < ca.recovery_order().index("push-3-freshness-gate") < ca.recovery_order().index("push-3")


def test_wide_red_candidate_recovery_restarts_the_whole_close_order_with_the_same_operational_gates() -> None:
    operational = {"push-2-freshness-gate", "push-3-freshness-gate"}
    assert tuple(key for key in ca.recovery_order(wide_fix=True) if key not in operational) == tuple(p.key for p in cc.ORDER)
    assert ca.recovery_order(wide_fix=True)[0] == "content"
    assert ca.recovery_order(wide_fix=True).index("ci-red-ledger") < ca.recovery_order(wide_fix=True).index("close-verifier-adversarial-audit-after-ledger") < ca.recovery_order(wide_fix=True).index("close-integration-checklist") < ca.recovery_order(wide_fix=True).index("privacy-absence")
    assert ca.recovery_order(wide_fix=True).index("paper-stamp") < ca.recovery_order(wide_fix=True).index("push-2-freshness-gate") < ca.recovery_order(wide_fix=True).index("push-2")


def test_operational_steps_are_in_the_close_order_and_close_writes_are_declared_for_resume() -> None:
    before = ca.phase10_steps("integration/test", remote="origin", also=[], head_shas=[], runs=10)
    assert [step.key for step in before] == [
        "held-run-history-rehearsal-current",
        "hf-plan-continuity",
        "owner-decision-dossier",
        "ci-runs-record",
        "ci-red-ledger",
        "close-verifier-adversarial-audit-after-ledger",
        "close-runs-settled",
        "close-integration-checklist",
        "privacy-absence",
        "paper-stamp",
        "push-2-freshness-gate",
        "push-2",
    ]
    after = ca.candidate_steps("integration/test", remote="origin", wait_minutes=1)
    assert [step.key for step in after] == ["ci-record-close", "push-3-freshness-gate", "push-3", "closed"]
    assert after[0].writes == (cc.RUN_RECORD[0], cc.RUN_RECORD[1], cc.HANDOFF, cc.STAMP)
    assert after[0].kind == "close-command"
    canonical = [phase.key for phase in cc.ORDER]
    operational_positions = [canonical.index(step.key) for step in (*before, *after) if step.key in canonical]
    assert operational_positions == sorted(operational_positions)
    assert canonical.index("hf-plan-continuity") < canonical.index("owner-decision-dossier") < canonical.index("privacy-absence")


def test_the_automation_never_pushes_a_candidate_or_closed_head_with_stale_close_records() -> None:
    """The executable repair for the snapshot/dossier close-order hole: generation and admission
    are separate steps, and the push step is physically after the admission gate in the controller."""
    before = ca.phase10_steps("integration/test", remote="origin", also=[], head_shas=[], runs=10)
    keys = [step.key for step in before]
    assert keys.index("held-run-history-rehearsal-current") < keys.index("hf-plan-continuity") < keys.index("owner-decision-dossier") < keys.index("privacy-absence") < keys.index("paper-stamp") < keys.index("push-2-freshness-gate") < keys.index("push-2")
    heldrun = before[keys.index("held-run-history-rehearsal-current")]
    assert heldrun.commands == (("make", "check-ci-held-owner-packet"),) and heldrun.kind == "commands" and heldrun.writes == ()
    continuity = before[keys.index("hf-plan-continuity")]
    assert continuity.commands == (
        ("make", "hf-plan-continuity"),
        ("make", "check-hf-plan-continuity", "FRESH=1"),
    )
    assert continuity.writes == cc.CONTINUITY
    assert continuity.commit_message == "integration: retake publish-plan continuity after snapshots"
    assert keys.index("ci-red-ledger") < keys.index("close-verifier-adversarial-audit-after-ledger") < keys.index("close-runs-settled") < keys.index("privacy-absence")
    ledger = before[keys.index("ci-red-ledger")]
    assert ledger.commands == (
        ("make", "ci-red-history-observe"),
        ("make", "ci-red-history"),
        ("make", "check-ci-red-history", "STRICT=1"),
    )
    assert ledger.writes == (cc.LEDGER[0], cc.LEDGER[1])
    assert ledger.commit_message == "integration: observe and ledger pushed red runs"
    artifacts = before[keys.index("close-verifier-adversarial-audit-after-ledger")]
    assert artifacts.commands == (("make", "close-verifier-adversarial-audit"),)
    assert artifacts.commit_message == "integration: retake adversarial close audit after red ledger"
    checklist_step = before[keys.index("close-integration-checklist")]
    assert checklist_step.commands == (("make", "close-integration-checklist"),)
    assert keys.index("close-runs-settled") < keys.index("close-integration-checklist") < keys.index("privacy-absence")
    gate = before[keys.index("push-2-freshness-gate")]
    assert gate.commands == (("make", "close-push-check", "PUSH=push-2"),)
    assert gate.writes == ()
    after = ca.candidate_steps("integration/test", remote="origin", wait_minutes=1)
    keys = [step.key for step in after]
    assert keys.index("ci-record-close") < keys.index("push-3-freshness-gate") < keys.index("push-3")
    assert after[keys.index("push-3-freshness-gate")].commands == (("make", "close-push-check", "PUSH=push-3"),)
    assert ("make", "check-ci-held-owner-packet") in after[keys.index("closed")].commands
    assert " && ".join(shlex.join(command) for command in after[keys.index("closed")].commands) == cc.CLOSED.command


def _git(repo: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
    }
    return subprocess.run(["git", "-C", str(repo), *args], env=env, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "integration/test")
    _git(tmp_path, "config", "user.name", "test")
    _git(tmp_path, "config", "user.email", "test@example.invalid")
    (tmp_path / "generated.txt").write_text("old\n")
    _git(tmp_path, "add", "generated.txt")
    _git(tmp_path, "commit", "-q", "-m", "initial")
    return tmp_path


def _ok_runner(repo: Path, argv: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    (repo / "generated.txt").write_text("final\n")
    return subprocess.CompletedProcess(argv, 0, "", "")


def test_a_red_candidate_is_recorded_and_the_close_command_is_never_called(repo: Path) -> None:
    head = _git(repo, "rev-parse", "HEAD")
    probe = lambda _branch: {"http_status": 200, "head_sha": head, "runs": [{"id": 900, "status": "completed", "conclusion": "failure"}]}

    def forbidden_runner(_repo: Path, argv: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
        raise AssertionError(f"the close must not run after a red candidate: {argv}")

    automation = ca.CloseAutomation(repo, "integration/test", runner=forbidden_runner, prober=probe, sleep=lambda _s: None)
    with pytest.raises(ca.RedCandidate, match="red candidate is not closed") as raised:
        automation.close_candidate(wait_minutes=1)
    assert raised.value.recovery == ca.recovery_order()
    state = ca.load_state(repo, "integration/test")
    assert state["red_candidates"] == [
        {
            "head": head,
            "run_id": 900,
            "conclusion": "failure",
            "narrow_recovery_order": list(ca.recovery_order()),
            "wide_recovery_order": list(ca.recovery_order(wide_fix=True)),
        }
    ]
    assert "candidate-probe" not in state["steps"]


def test_a_red_candidate_archives_the_finished_cycle_so_recovery_retakes_are_not_skipped(repo: Path) -> None:
    head = _git(repo, "rev-parse", "HEAD")
    probe = lambda _branch: {"http_status": 200, "head_sha": head, "runs": [{"id": 901, "status": "completed", "conclusion": "failure"}]}
    automation = ca.CloseAutomation(repo, "integration/test", prober=probe, sleep=lambda _s: None)
    with pytest.raises(ca.RedCandidate):
        automation.close_candidate(wait_minutes=1)
    state = ca.load_state(repo, "integration/test")
    assert state["cycle"] == 2
    assert state["steps"] == {}
    assert state["completed_cycles"][0]["cycle"] == 1
    assert state["completed_cycles"][0]["red_candidate"]["run_id"] == 901
    assert not ca._step_done(state, "ci-runs-record")


def test_recovery_cannot_restart_without_a_forward_fix_commit(repo: Path) -> None:
    head = _git(repo, "rev-parse", "HEAD")
    probe = lambda _branch: {"http_status": 200, "head_sha": head, "runs": [{"id": 902, "status": "completed", "conclusion": "failure"}]}
    calls: list[tuple[str, ...]] = []

    def recording_runner(_repo: Path, argv: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    automation = ca.CloseAutomation(repo, "integration/test", runner=recording_runner, prober=probe, sleep=lambda _s: None)
    with pytest.raises(ca.RedCandidate):
        automation.close_candidate(wait_minutes=1)
    with pytest.raises(ca.Refusal, match="starts with a fix commit"):
        automation.run_phase10(timeout_minutes=1)
    assert calls == []

    (repo / "fix.txt").write_text("the repair\n")
    _git(repo, "add", "fix.txt")
    _git(repo, "commit", "-q", "-m", "fix the red candidate")
    automation.run_phase10(timeout_minutes=1)
    assert calls[0][:2] == ("make", "check-ci-held-owner-packet")
    assert calls[1] == ("make", "check-hf-plan-continuity", "FRESH=1")
    assert calls[2][:2] == ("make", "check-owner-decision-dossier")
    assert [argv[:2] for argv in calls[3:8]] == [
        ("make", "ci-runs-all"),
        ("make", "ci-runs-status"),
        ("make", "ci-red-history-observe"),
        ("make", "ci-red-history"),
        ("make", "check-ci-red-history"),
    ]
    assert calls[7][2:] == ("STRICT=1",)
    assert calls[-1][:2] == ("git", "push")


def test_a_wide_recovery_regenerates_the_post_snapshot_owner_dossier(repo: Path) -> None:
    head = _git(repo, "rev-parse", "HEAD")
    probe = lambda _branch: {"http_status": 200, "head_sha": head, "runs": [{"id": 903, "status": "completed", "conclusion": "failure"}]}
    calls: list[tuple[str, ...]] = []

    def recording_runner(_repo: Path, argv: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    automation = ca.CloseAutomation(repo, "integration/test", runner=recording_runner, prober=probe, sleep=lambda _s: None)
    with pytest.raises(ca.RedCandidate):
        automation.close_candidate(wait_minutes=1)
    (repo / "fix.txt").write_text("the wide repair is already behind this synthetic head\n")
    _git(repo, "add", "fix.txt")
    _git(repo, "commit", "-q", "-m", "repair through the wide order")
    automation.run_phase10(timeout_minutes=1, wide_restart=True)
    assert calls[0][:2] == ("make", "check-ci-held-owner-packet")
    assert calls[1][:2] == ("make", "hf-plan-continuity")
    assert calls[2] == ("make", "check-hf-plan-continuity", "FRESH=1")
    assert calls[3][:2] == ("make", "owner-decision-dossier")
    assert calls[4][:2] == ("make", "ci-runs-all")


def test_interrupted_generation_resumes_by_restoring_only_declared_files(repo: Path) -> None:
    step = ca.Step("generate", (("fake-generator",),), ("generated.txt",), "automation: regenerate generated.txt")

    def crashing_runner(repo: Path, argv: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
        (repo / "generated.txt").write_text("partial\n")
        raise KeyboardInterrupt

    stateless = ca.CloseAutomation(repo, "integration/test", runner=crashing_runner)
    with pytest.raises(KeyboardInterrupt):
        stateless._run_steps((step,), resume=False)
    assert (repo / "generated.txt").read_text() == "partial\n"
    assert ca.load_state(repo, "integration/test")["in_progress"]["step"] == "generate"

    refused = ca.CloseAutomation(repo, "integration/test", runner=_ok_runner)
    with pytest.raises(ca.Refusal, match="rerun with `--resume`"):
        refused._run_steps((step,), resume=False)
    assert (repo / "generated.txt").read_text() == "partial\n"

    resumed = ca.CloseAutomation(repo, "integration/test", runner=_ok_runner)
    state = resumed._run_steps((step,), resume=True)
    assert state["steps"]["generate"]["done"] is True
    assert "in_progress" not in state
    assert (repo / "generated.txt").read_text() == "final\n"
    assert _git(repo, "log", "-1", "--format=%B").strip() == "automation: regenerate generated.txt"
    assert _git(repo, "diff", "--name-only", "HEAD^", "HEAD", "--") == "generated.txt"
    assert state["interruption_recoveries"] == [
        {"step": "generate", "restored": ["generated.txt"], "head": _git(repo, "rev-parse", "HEAD^")}
    ]


def test_interruption_after_the_automations_exact_commit_is_accepted_without_rerunning(repo: Path) -> None:
    step = ca.Step("generate", (("fake-generator",),), ("generated.txt",), "automation: regenerate generated.txt")
    start = _git(repo, "rev-parse", "HEAD")
    state = ca.load_state(repo, "integration/test")
    state["in_progress"] = {"step": "generate", "head": start, "writes": ["generated.txt"]}
    ca.write_state(ca.state_path(repo), state)
    (repo / "generated.txt").write_text("committed before the crash\n")
    _git(repo, "add", "generated.txt")
    _git(repo, "commit", "-q", "-m", "automation: regenerate generated.txt", "--", "generated.txt")

    def forbidden_runner(_repo: Path, argv: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
        raise AssertionError(f"an already-made exact commit must not be regenerated: {argv}")

    done = ca.CloseAutomation(repo, "integration/test", runner=forbidden_runner)._run_steps((step,), resume=False)
    assert done["steps"]["generate"]["done"] is True
    assert "in_progress" not in done
    assert (repo / "generated.txt").read_text() == "committed before the crash\n"


def test_an_interrupted_step_refuses_unrelated_work_instead_of_deleting_it(repo: Path) -> None:
    step = ca.Step("generate", (("fake-generator",),), ("generated.txt",), "automation: regenerate generated.txt")

    def messy_runner(repo: Path, argv: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
        (repo / "generated.txt").write_text("partial\n")
        (repo / "unrelated.txt").write_text("someone else's work\n")
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        ca.CloseAutomation(repo, "integration/test", runner=messy_runner)._run_steps((step,), resume=False)
    with pytest.raises(ca.Refusal, match="unrelated changes"):
        ca.CloseAutomation(repo, "integration/test", runner=_ok_runner)._run_steps((step,), resume=True)
    assert (repo / "unrelated.txt").read_text() == "someone else's work\n"


def _push_fixture_remote(repo: Path) -> Path:
    bare = repo.parent / f"{repo.name}-fixture-remote.git"
    _git(repo.parent, "init", "-q", "--bare", str(bare))
    _git(repo, "remote", "add", "origin", str(bare))
    _git(repo, "push", "-q", "-u", "origin", "integration/test")
    return bare


def _write_close_snapshot_files(repo: Path, which: str = "both") -> None:
    files = {
        cc.PLAN[0]: '{"synthetic": "plan"}\n',
        cc.PLAN[1]: "synthetic plan page\n",
        cc.AVAILABILITY[0]: '{"synthetic": "availability"}\n',
        cc.AVAILABILITY[1]: "synthetic availability page\n",
    }
    if which == "plan":
        files = {key: value for key, value in files.items() if key in cc.PLAN}
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def test_snapshot_steps_run_both_probes_before_one_exact_four_file_commit(repo: Path) -> None:
    bare = _push_fixture_remote(repo)
    pushed = _git(repo, "rev-parse", "HEAD")
    calls: list[tuple[str, ...]] = []

    def runner(repo: Path, argv: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        if argv[:2] == ("make", "hf-plan"):
            _write_close_snapshot_files(repo, "plan")
        if argv[:2] == ("make", "availability"):
            _write_close_snapshot_files(repo, "both")
        return subprocess.CompletedProcess(argv, 0, "", "")

    state = ca.CloseAutomation(repo, "integration/test", runner=runner).run_snapshots()

    fixed = (
        "python3",
        "scripts/snapshot_fixed_point.py",
        "--branch",
        "integration/test",
        "--remote",
        "origin",
    )
    assert calls == [
        ("make", "space"),
        ("make", "hf-plan"),
        ("make", "availability"),
        (*fixed, "--check-precommit"),
        (*fixed, "--check-postcommit"),
    ]
    assert _git(repo, "rev-parse", "HEAD^") == pushed
    changed = set(_git(repo, "diff", "--name-only", pushed, "HEAD", "--").splitlines())
    assert changed == set((*cc.PLAN, *cc.AVAILABILITY))
    assert _git(repo, "log", "-1", "--format=%B").strip() == ca.SNAPSHOT_COMMIT_MESSAGE
    assert state["steps"]["snapshots"]["done"] is True
    assert state["steps"]["snapshot-byte-fixed-point"]["done"] is True
    assert _git(bare, "rev-parse", "refs/heads/integration/test") == pushed  # no publication and no push


def test_snapshot_phase_refuses_a_head_the_remote_does_not_serve(repo: Path) -> None:
    _push_fixture_remote(repo)
    (repo / "ahead.txt").write_text("not pushed\n")
    _git(repo, "add", "ahead.txt")
    _git(repo, "commit", "-q", "-m", "unpushed repair")
    calls: list[tuple[str, ...]] = []

    def runner(_repo: Path, argv: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    with pytest.raises(ca.Refusal, match="local HEAD"):
        ca.CloseAutomation(repo, "integration/test", runner=runner).run_snapshots()
    assert calls == []


def test_an_availability_failure_leaves_no_half_snapshot_commit_and_resume_repairs_it(repo: Path) -> None:
    _push_fixture_remote(repo)
    pushed = _git(repo, "rev-parse", "HEAD")

    def failing_runner(repo: Path, argv: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
        if argv[:2] == ("make", "hf-plan"):
            _write_close_snapshot_files(repo, "plan")
        if argv[:2] == ("make", "availability"):
            return subprocess.CompletedProcess(argv, 1, "", "zenodo timed out")
        return subprocess.CompletedProcess(argv, 0, "", "")

    with pytest.raises(ca.Refusal, match="availability"):
        ca.CloseAutomation(repo, "integration/test", runner=failing_runner).run_snapshots()
    assert _git(repo, "rev-parse", "HEAD") == pushed
    assert ca.load_state(repo, "integration/test")["in_progress"]["step"] == "snapshots"
    assert set(ca._changed(repo)) == set(cc.PLAN)

    def succeeding_runner(repo: Path, argv: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
        if argv[:2] == ("make", "hf-plan"):
            _write_close_snapshot_files(repo, "plan")
        if argv[:2] == ("make", "availability"):
            _write_close_snapshot_files(repo, "both")
        return subprocess.CompletedProcess(argv, 0, "", "")

    state = ca.CloseAutomation(repo, "integration/test", runner=succeeding_runner).run_snapshots(resume=True)
    assert state["steps"]["snapshots"]["done"] is True
    assert "in_progress" not in state
    assert _git(repo, "rev-list", "--count", f"{pushed}..HEAD") == "1"
    changed = set(_git(repo, "diff", "--name-only", pushed, "HEAD", "--").splitlines())
    assert changed == set((*cc.PLAN, *cc.AVAILABILITY))
