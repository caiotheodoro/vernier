"""The safe restart of an interrupted close (`scripts/close_restart.py`, `docs/CLOSE-RESTART.md`).

The tests are about control flow. They do not say that the w15 defects are repaired, and the
scratch rehearsal does not run one command of the real close.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import close_chain as cc  # noqa: E402
import close_restart as cr  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent


def _status() -> str:
    return subprocess.run(["git", "status", "--porcelain"], cwd=_ROOT, capture_output=True, text=True, check=True).stdout


def test_completion_is_not_permission_and_only_expected_push_1_redness_continues() -> None:
    unfinished = cr.restart_plan(cr.RunObservation("push-1", "in_progress", None), immutable=())
    assert unfinished["action"] == "wait" and unfinished["correct_phase_now"] is None

    expected = cr.restart_plan(
        cr.RunObservation("push-1", "completed", "failure", (cr.EXPECTED_SNAPSHOT_STALENESS,)),
        immutable=(),
    )
    assert expected["action"] == "continue-close-order" and expected["correct_phase_now"] == "ci-runs-record"

    for classes in ((), (cr.UNKNOWN_DEFECT,), (cr.EXPECTED_SNAPSHOT_STALENESS, cr.CONTENT_DEFECT)):
        plan = cr.restart_plan(cr.RunObservation("push-1", "completed", "failure", classes), immutable=())
        assert plan["action"] == "return-to-content" and plan["correct_phase_now"] == "content", classes


def test_a_red_candidate_is_never_closed_even_when_the_failure_class_is_otherwise_benign() -> None:
    plan = cr.restart_plan(
        cr.RunObservation("push-2", "completed", "failure", (cr.EXPECTED_SNAPSHOT_STALENESS,)),
        immutable=(),
    )
    assert plan["action"] == "return-to-content"
    assert any("red candidate" in line or "candidate is red" in line for line in plan["refusals"])


def test_the_w15_shaped_restart_goes_to_content_then_reenters_before_push_1() -> None:
    plan = cr.restart_plan(
        cr.W15_SHAPED_OBSERVATION,
        repair_paths=cr.W15_SHAPED_REPAIR_PATHS,
        already_stale=cr.W15_SHAPED_STALE,
        immutable=(),
    )
    assert plan["action"] == "return-to-content"
    assert plan["correct_phase_now"] == "content"
    assert plan["resume_after_content_at"] == "space-stats"
    assert plan["restart_kind_after_content"] == "wide" and plan["new_snapshot_push_required"] is True
    phases = plan["phases_from_resume"]
    assert phases.index("waiver-owner-package") < phases.index("push-1")
    assert "waiver-owner-package" in plan["records_in_the_retake_closure"]
    assert plan["pushes_after_repair"] == ["push-1", "push-2", "push-3"]


def test_a_narrow_repair_resumes_at_the_run_record_and_terminal_close_records_do_not_make_it_wide() -> None:
    plan = cr.restart_plan(
        cr.RunObservation("push-2", "completed", "failure", (cr.CONTENT_DEFECT,)),
        repair_paths=("scripts/anything.py",),
        immutable=(),
    )
    assert plan["resume_after_content_at"] == "ci-runs-record"
    assert plan["restart_kind_after_content"] == "narrow"
    assert plan["new_snapshot_push_required"] is False
    assert {"privacy-absence", "paper-stamp", "ci-run-record"} <= set(plan["terminal_close_records_not_counted"])


def test_a_repair_touching_frozen_or_archived_evidence_is_refused() -> None:
    for path in ("docs/RUBRIC.md", "data/membership/G200-ego.json", "docs/archive/objects/" + "a" * 64 + ".md"):
        plan = cr.restart_plan(
            cr.RunObservation("push-1", "completed", "failure", (cr.CONTENT_DEFECT,)),
            repair_paths=(path,),
            immutable=cr.frozen_input_patterns(_ROOT),
        )
        assert plan["action"] == "refuse-immutable-repair", path
        assert plan["immutable_repair_paths"] == [path]
    assert "docs/PRE-REGISTRATION.md" in cr.frozen_input_patterns(_ROOT)
    assert "docs/PREREG-V2.md" in cr.frozen_input_patterns(_ROOT)


def test_the_waiver_owner_package_is_a_close_record_retaken_before_push_1() -> None:
    record = cc.BY_RECORD["waiver-owner-package"]
    phase = next(p for p in cc.ORDER if p.key == "waiver-owner-package")
    keys = [p.key for p in cc.ORDER]
    assert record.files == cc.WAIVER_OWNER_PACKAGE
    assert "docs/HISTORY-WAIVER-FOLLOWUP.json" in record.reads
    assert phase.retakes == ("waiver-owner-package",)
    assert keys.index("runbook-rehearsal") < keys.index("waiver-owner-package") < keys.index("held-run-history-rehearsal") < keys.index("push-1")
    assert "waiver-owner-package" in cc.VALIDATE_HELD
    push = next(p for p in cc.ORDER if p.key == "push-1")
    assert "waiver-owner-package" in push.requires and "hf-plan" not in push.requires and "availability" not in push.requires


def test_the_scratch_end_to_end_rehearsal_refuses_the_continuation_and_restarts_wide() -> None:
    before = _status()
    found = cr.rehearse_wide_restart()
    assert found["refusal_left_head_and_remote_unmoved"] is True
    assert found["resume_after_content_at"] == "space-stats"
    assert found["pushes_after_repair"] == 3
    assert found["waiver_owner_package_before_new_push_1"] is True
    assert found["ended_clean_on_scratch_remote"] is True
    walked = found["walked_after_repair"]
    assert walked[:8] == ["space-stats", "removal-patch", "post-delete-rehearsal", "runbook-rehearsal", "waiver-owner-package", "held-run-history-rehearsal", "close-verifier-adversarial-audit", "push-1"]
    assert walked[-1] == "closed"
    assert _status() == before


def test_the_plan_cli_is_shell_safe_by_default() -> None:
    base = ["plan", "--push", "push-1", "--status", "completed", "--conclusion", "failure"]
    assert cr.main([*base, "--failure-class", cr.EXPECTED_SNAPSHOT_STALENESS]) == 0
    assert cr.main(base) == 1  # no classification is not permission
    waiting = ["plan", "--push", "push-1", "--status", "in_progress"]
    assert cr.main(waiting) == 1


def test_the_page_is_the_rendering_and_the_controls_pass() -> None:
    assert (_ROOT / cr.DOC).read_text() == cr.render()
    assert cr.control_failures() == []
    assert cr.main(["check"]) == 0


def test_the_module_never_represents_the_scratch_rehearsal_as_a_real_close() -> None:
    text = (_ROOT / "scripts" / "close_restart.py").read_text()
    assert "SYNTHETIC" in cr.SYNTHETIC and "No command of the real order" in text
    assert "urllib" not in text and "api.github.com" not in text
