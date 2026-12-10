"""What the waiver cleanup left open, observed (`docs/DECISIONS.md` D138).

The three sections of `docs/HISTORY-WAIVER-FOLLOWUP.json` are each exercised both ways against
scratch repositories: the Makefile judgement with a rule `HEAD` kept and one it dropped, the
GitHub reading against a stand-in for the API that is clean and then is not, and the post-delete
rehearsal end to end on a scratch remote. The committed record is held to its rendering and to
the removal edit as it stands. Nothing here reaches the network or deletes a branch of this
repository.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import history_waiver_cleanup as hwc  # noqa: E402
import history_waiver_followup as hwf  # noqa: E402
import owner_decision_dossier as odd  # noqa: E402
import post_delete_cascade as pdc  # noqa: E402
import postdelete_readiness_inputs as readiness_inputs  # noqa: E402
import secret_scan  # noqa: E402

from tests.test_history_waiver_cleanup import (  # noqa: E402, F401
    _blob_id,
    _commit,
    _git,
    _waiver,
    _with_docs,
    copy_readiness_authority_inputs,
    copy_scripts,
    repo,
)

# --- the Makefile, by rule ------------------------------------------------------------------------

_BASE = ".PHONY: validate test\nvalidate: test  ## gates\n\ntest:\n\tpytest\n"
_TIP = ".PHONY: validate test \\\n        release\nvalidate: test release  ## gates\n\ntest:\n\tpytest\n\nrelease:  ## build\n\tpython3 build.py\n"


def test_make_rules_reads_targets_prerequisites_and_continuations_and_not_recipes() -> None:
    rules = hwf.make_rules(_TIP + "X := a:b\n\techo not: a rule\n# comment: no\n")
    assert rules == {".PHONY": {"validate", "test", "release"}, "validate": {"test", "release"}, "test": set(), "release": set()}


def test_a_reworded_rule_is_judged_present_and_a_dropped_one_is_not() -> None:
    kept = _TIP.replace("validate: test release  ## gates", "validate: lint test release  ## all gates").replace("## build", "## build it")
    judged = hwf.makefile_judgement(_BASE, _TIP, kept)
    assert judged["targets_the_branch_defined"] == ["release"] and judged["rules_at_head"]
    assert judged["prerequisites_the_branch_added"] == [[".PHONY", "release"], ["validate", "release"]]
    dropped_prerequisite = hwf.makefile_judgement(_BASE, _TIP, kept.replace("lint test release", "lint test"))
    assert dropped_prerequisite["prerequisites_not_at_head"] == [["validate", "release"]] and not dropped_prerequisite["rules_at_head"]
    dropped_target = hwf.makefile_judgement(_BASE, _TIP, _BASE)
    assert dropped_target["targets_not_defined_at_head"] == ["release"] and not dropped_target["rules_at_head"]


def test_clone_section_judges_the_hand_merged_makefile_of_the_waived_branch(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(secret_scan, "HISTORY_WAIVERS", {_blob_id(repo): _waiver()})
    section = hwf.clone_section(repo)
    assert section["rules_at_head"] and [j["path"] for j in section["makefiles"]] == ["Makefile"]
    assert section["makefiles"][0]["targets_the_branch_defined"] == ["release"]
    # main drops the target the branch added: the judgement must say so.
    (repo / "Makefile").write_text("validate: lint test\n\ntest:\n\tpytest\n")
    _commit(repo, "main: drop release")
    assert not hwf.clone_section(repo)["rules_at_head"]


# --- GitHub, through a stand-in --------------------------------------------------------------------


def _api(repo_root: Path, **override: Any) -> hwf.Fetch:
    """Answers as GitHub would for a repository with no fork, no pull request and one side branch."""
    side, main = _git(repo_root, "rev-parse", "side").strip(), _git(repo_root, "rev-parse", "HEAD").strip()
    local = hwc.integration(repo_root, side)
    answers: dict[str, tuple[int, Any]] = {
        "": (200, {"visibility": "public", "fork": False, "default_branch": "main", "forks_count": 0}),
        "/forks": (200, []),
        "/pulls": (200, []),
        "/branches/side": (200, {"name": "side", "protected": False, "commit": {"sha": side}}),
        f"/commits/{side}/branches-where-head": (200, [{"name": "side"}]),
        f"/commits/{side}/pulls": (200, []),
        f"/git/blobs/{_blob_id(repo_root)}": (200, {"size": len(hwc._blob(repo_root, _blob_id(repo_root)) or b"")}),
        f"/compare/{main}...{side}": (
            200,
            {
                "ahead_by": 2,
                "behind_by": 1,
                "merge_base_commit": {"sha": local["merge_base_with_head"]},
                "commits": [{"sha": c["commit"]} for c in local["commits_not_in_head"]],
                "files": [{"filename": p["path"], "sha": p["blob_at_tip"]} for p in local["paths"]],
            },
        ),
    }
    answers |= override

    def fetch(path: str) -> tuple[int, Any]:
        return answers.get(path.split("?")[0], (404, None))

    return fetch


@pytest.fixture
def with_remote(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:  # noqa: F811
    bare = tmp_path / "remote.git"
    _git(repo, "clone", "-q", "--bare", str(repo), str(bare))
    _git(repo, "remote", "add", "origin", str(bare))
    monkeypatch.setattr(secret_scan, "HISTORY_WAIVERS", {_blob_id(repo): _waiver()})
    return repo


def test_github_section_holds_on_a_clean_repository_and_agrees_with_the_clone(with_remote: Path) -> None:
    section = hwf.github_section(with_remote, "origin", _api(with_remote), authenticated=False)
    assert all(section["verdict"].values()), section["verdict"]
    assert section["branches"][0]["compare_ahead_by"] == 2 and section["pull_refs_in_ls_remote"] == 0
    assert "token" not in json.dumps(section).lower()
    assert "github" in hwf.render({"schema": 1, "clone": None, "github": section, "removal_rehearsal": None}).lower()


@pytest.mark.parametrize(
    ("path", "answer", "failing"),
    [
        ("/forks", (200, [{"full_name": "someone/vernier"}]), "no_fork"),
        ("/pulls", (200, [{"number": 1}]), "no_pull_request"),
        ("/branches/side", (200, {"protected": True, "commit": {"sha": "SIDE"}}), "branch_is_not_protected"),
        ("/branches/side", (200, {"protected": False, "commit": {"sha": "1" * 40}}), "branch_tip_is_the_one_verified"),
        ("/commits/SIDE/branches-where-head", (200, [{"name": "side"}, {"name": "copy"}]), "tip_is_head_of_no_other_branch"),
        ("/compare/MAIN...SIDE", (404, None), "github_compare_agrees_with_clone"),
        ("/forks", (403, None), "api_answered"),
    ],
)
def test_github_section_says_so_when_github_differs(with_remote: Path, path: str, answer: tuple[int, Any], failing: str) -> None:
    side, main = _git(with_remote, "rev-parse", "side").strip(), _git(with_remote, "rev-parse", "HEAD").strip()
    path = path.replace("SIDE", side).replace("MAIN", main)
    answer = json.loads(json.dumps(answer).replace("SIDE", side))
    section = hwf.github_section(with_remote, "origin", _api(with_remote, **{path: tuple(answer)}), authenticated=True)
    assert section["verdict"][failing] is False


def test_a_file_github_holds_under_another_blob_id_breaks_the_agreement(with_remote: Path) -> None:
    side, main = _git(with_remote, "rev-parse", "side").strip(), _git(with_remote, "rev-parse", "HEAD").strip()
    status, body = _api(with_remote)(f"/compare/{main}...{side}")
    body["files"][0]["sha"] = "2" * 40
    section = hwf.github_section(with_remote, "origin", _api(with_remote, **{f"/compare/{main}...{side}": (status, body)}), authenticated=False)
    assert section["verdict"]["github_compare_agrees_with_clone"] is False


# --- the post-delete path, end to end on a scratch remote -------------------------------------------


def _copy_owner_cascade_fixture(root: Path) -> None:
    """The real scripts, evidence and pre-existing outputs the post-delete cascade needs."""
    for rel in (*odd.EVIDENCE_PATHS, odd.PRIVACY_ABSENCE, *pdc.WRITES):
        source = _REPO / rel
        if source.is_file():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(source, root / rel)
    rollback = _REPO / "docs" / "observations" / "hf-rollback"
    for source in rollback.glob("*.json"):
        rollback_rel = source.relative_to(_REPO)
        (root / rollback_rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(source, root / rollback_rel)
    copy_scripts(root, "owner_decision_dossier.py", "post_delete_cascade.py", "validation_log.py")
    copy_readiness_authority_inputs(root)


def test_the_owner_cascade_fixture_copies_the_same_readiness_authority_surface(repo: Path) -> None:  # noqa: F811
    """The owner rehearsal builds on this fixture, so its scratch tree must satisfy the same contract."""
    _copy_owner_cascade_fixture(repo)
    missing = [str(rel) for rel in readiness_inputs.authority_input_paths(_REPO) if not (repo / rel).is_file()]
    assert missing == []
    assert readiness_inputs.script_dependency_closure(repo)
    assert (repo / "scripts" / "waiver_rule_decision.py").is_file()
    for rel in pdc.WRITES:
        assert (repo / rel).is_file(), "the scratch fixture must start with the tracked cascade outputs, as the real clone does"


def _removal_ready(root: Path) -> None:
    """Make the scratch repository one `apply-removal` can run in: the cleanup script, a waiver
    table naming this repository's blob, the docs and report the removal edits, a stats target."""
    _with_docs(root)
    real_sha, real = next(iter(secret_scan.HISTORY_WAIVERS.items()))
    fixture = _waiver()
    scan = (root / hwc.SCAN_PATH).read_text()
    for old, new in (
        (real_sha, _blob_id(root)),
        (f"line={real.line},", f"line={fixture.line},"),
        (real.digest, fixture.digest),
        (real.blob_sha256, fixture.blob_sha256),
    ):
        assert scan.count(old) == 1
        scan = scan.replace(old, new)
    (root / hwc.SCAN_PATH).write_text(scan)
    copy_scripts(root, "history_waiver_cleanup.py")
    (root / hwc.DECISIONS_DOC).write_text("# Decisions\n\n## D001 — first (2026-01-01 UTC)\n\nText.\n")
    (root / "Makefile").write_text((root / "Makefile").read_text() + "\nspace-stats:\n\t@true\n")
    (root / ".gitignore").write_text("__pycache__/\n")
    # Stands for the D125 gate: the removal's decision entry makes the two dated snapshots stale.
    # Keep the real implementation beside it under another module name: the widened post-delete
    # cascade imports snapshot freshness transitively, so a top-level-exit stand-in would kill
    # the cascade before the rehearsal ever reached the gate this stub exists to model.
    freshness = root / "scripts" / "snapshot_freshness.py"
    (root / "scripts" / "snapshot_freshness_real.py").write_text(freshness.read_text())
    freshness.write_text(
        "import sys\n"
        "import snapshot_freshness_real as _real\n\n"
        "def __getattr__(name):\n"
        "    return getattr(_real, name)\n\n"
        "def main():\n"
        "    print('  docs/AVAILABILITY.json compared `space/public/data/stats.json` (Hub space) as it was; changed')\n"
        "    return 1\n\n"
        "if __name__ == '__main__':\n"
        "    sys.exit(main())\n"
    )
    waivers = {_blob_id(root): fixture}
    _copy_owner_cascade_fixture(root)
    remote_observation = {
        "observed_at": "fixture", "repository": "fixture", "refs_listed": 1, "refs_by_kind": {"heads": 1, "tags": 0}, "listing_sha256": "0" * 64,
        "refs_reaching_a_waived_blob": [{"ref": "refs/heads/side", "tip": _git(root, "rev-parse", "side").strip()}],
        "refs_whose_tip_this_clone_lacks": [], "tracking_refs_not_matching_remote": [],
    }
    evidence: dict[str, Any] = {"schema": 1, "generated_by": "test", "head_commit": "0" * 40, "remote_observation": remote_observation, "post_delete": None}
    evidence["clone"] = hwc.clone_evidence(root, waivers, with_rehearsal=False)
    (root / hwc.REPORT_JSON).write_text(json.dumps(evidence))
    (root / hwc.REPORT_MD).write_text(hwc.render(evidence))
    (root / hwc.PATCH_PATH).parent.mkdir(exist_ok=True)
    (root / hwc.PATCH_PATH).write_text(hwc.build_patch(root, waivers))
    # A real clone starts with cascade outputs generated from its own pre-removal inputs, not
    # with the parent repository's bytes. Retaking them here isolates what the removal itself
    # moves: without this, a byte difference caused by the fixture would masquerade as a cascade
    # consequence and the byte-identical-output regression could not be observed.
    cascade = pdc.retake(root)
    assert cascade["ok"], cascade
    _commit(root, "ready for the removal")


def test_removal_file_shape_requires_the_core_edit_but_not_motion_from_a_cascade_fixed_point() -> None:
    core = [str(path) for path in hwf.REMOVAL_EDIT_PATHS]
    declared = list(pdc.WRITES)
    moved = declared[0]
    before: dict[str, str | None] = {rel: f"before-{rel}" for rel in declared}
    after: dict[str, str | None] = dict(before, **{moved: "after-different-bytes"})
    shape = pdc.post_removal_file_shape([*core, moved], core, before, after)
    assert shape["ok"] is True and shape["cascade_ok"] is True
    assert shape["cascade_moved"] == [moved]
    assert shape["cascade_byte_identical"] == declared[1:]
    assert shape["missing_removal_files"] == [] and shape["unrelated_changed_files"] == []

    missing_core = pdc.post_removal_file_shape(core[:-1], core, before, after)
    assert missing_core["ok"] is False and missing_core["missing_removal_files"] == [core[-1]]
    unrelated = pdc.post_removal_file_shape([*core, moved, "docs/unrelated"], core, before, after)
    assert unrelated["ok"] is False and unrelated["unrelated_changed_files"] == ["docs/unrelated"]


def test_the_post_delete_path_runs_end_to_end_on_a_scratch_remote_and_leaves_the_repository_alone(
    repo: Path, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    if not secret_scan.HISTORY_WAIVERS:
        pytest.skip("the waiver is removed: there is no removal left to rehearse")
    _removal_ready(repo)
    monkeypatch.setattr(secret_scan, "HISTORY_WAIVERS", {_blob_id(repo): _waiver()})
    refs_before, status_before = _git(repo, "for-each-ref"), _git(repo, "status", "--porcelain")
    record = hwf.rehearse_removal(repo, validate=False)
    assert [s for s in record["steps"] if not s["ok"]] == []
    assert record["all_ok"] and len(record["steps"]) == 12 and record["validate_ran"] is False
    removal_step = next(s for s in record["steps"] if s["step"] == "apply-removal after the deletion")
    shape = removal_step["observed"]["shape"]
    assert str(readiness_inputs.MD_PATH) in shape["cascade_byte_identical"], shape
    assert str(readiness_inputs.JSON_PATH) in shape["cascade_moved"]
    cascade_step = next(s for s in record["steps"] if s["step"] == "post-delete cascade")
    assert str(readiness_inputs.MD_PATH) in cascade_step["observed"]["byte_identical"]
    assert cascade_step["observed"]["missing_outputs"] == []
    assert record["refs_deleted_on_the_scratch_remote"] == ["side"] and record["worktree_clean"]
    assert _git(repo, "for-each-ref") == refs_before and _git(repo, "status", "--porcelain") == status_before
    assert not hwc.waiver_table_is_empty((repo / hwc.SCAN_PATH).read_text())
    assert "tmp" not in json.dumps(record) and str(repo) not in json.dumps(record)
    rendered = hwf.render({"schema": 1, "clone": None, "github": None, "removal_rehearsal": record})
    assert "`make validate` was not part of this run." in rendered


def test_a_removal_that_leaves_the_tree_wrong_is_reported_not_passed(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    if not secret_scan.HISTORY_WAIVERS:
        pytest.skip("the waiver is removed: there is no removal left to rehearse")
    _removal_ready(repo)
    # A stats target that fails stands for any gate the removal would break.
    (repo / "Makefile").write_text((repo / "Makefile").read_text().replace("\t@true\n", "\t@false\n"))
    _commit(repo, "a gate that fails")
    monkeypatch.setattr(secret_scan, "HISTORY_WAIVERS", {_blob_id(repo): _waiver()})
    record = hwf.rehearse_removal(repo, validate=False)
    assert not record["all_ok"] and [s["step"] for s in record["steps"] if not s["ok"]] == ["make space-stats"]


# --- the committed record ---------------------------------------------------------------------------


def test_the_second_wave21_interrupted_attempt_is_preserved_without_a_completion_reading() -> None:
    evidence = json.loads((_REPO / "docs/observations/waiver-rehearsal/w21-second-interrupted-run.json").read_text())
    stdout_copy = evidence["evidence_files"]["stdout_copy"]
    preserved = _REPO / stdout_copy["path"]
    assert evidence["classification"] == "interrupted_before_completion"
    assert preserved.read_bytes() == b""
    assert stdout_copy["bytes"] == 0
    assert evidence["parse"]["conditions"]["keep_log_was_absent"] is True
    assert evidence["parse"]["conditions"]["no_matching_live_process_at_harvest"] is True
    for key in ("positive_completion", "negative_completion", "completed_record_written", "count_as_a_run_under_d149_or_d211"):
        assert evidence["reading"][key] is False
    assert evidence["reading"]["evidence_kind"] == "interruption"


def test_the_completed_retake_negative_record_and_validation_log_are_preserved_together() -> None:
    base = _REPO / "docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z"
    evidence = json.loads(base.with_suffix(".json").read_text())
    rehearsal = evidence["removal_rehearsal"]
    assert rehearsal["head_commit"].startswith("6af3dc85abfb")
    assert rehearsal["validate_ran"] is True
    assert rehearsal["all_ok"] is False
    assert any(not step["ok"] for step in rehearsal["steps"])
    validate_step = next(step for step in rehearsal["steps"] if step["step"].startswith("make -k validate"))
    preserved_log = base.with_suffix(".validate.log")
    assert hashlib.sha256(preserved_log.read_bytes()).hexdigest() == validate_step["observed"]["log_sha256"]
    assert "validation-log-v2 rc=2 " in preserved_log.read_text()
    assert "Every step as expected: **no**." in base.with_suffix(".md").read_text()


def test_the_wave23_retake_negative_record_and_validation_log_are_preserved_together() -> None:
    base = _REPO / "docs/observations/waiver-rehearsal/postdelete-failed-172c7976e291-20261207T080746Z"
    evidence = json.loads(base.with_suffix(".json").read_text())
    rehearsal = evidence["removal_rehearsal"]
    assert rehearsal["head_commit"].startswith("172c7976e291")
    assert rehearsal["validate_ran"] is True
    assert rehearsal["all_ok"] is False
    assert any(not step["ok"] for step in rehearsal["steps"])
    validate_step = next(step for step in rehearsal["steps"] if step["step"].startswith("make -k validate"))
    preserved_log = base.with_suffix(".validate.log")
    assert hashlib.sha256(preserved_log.read_bytes()).hexdigest() == validate_step["observed"]["log_sha256"]
    assert "validation-log-v2 rc=2 " in preserved_log.read_text()
    assert "Every step as expected: **no**." in base.with_suffix(".md").read_text()
    assert validate_step["observed"]["also_changed"] == []


def test_the_wave26_retake_negative_record_and_validation_log_are_preserved_together() -> None:
    base = _REPO / "docs/observations/waiver-rehearsal/postdelete-failed-b4f11d827b61-20261208T144302Z"
    evidence = json.loads(base.with_suffix(".json").read_text())
    rehearsal = evidence["removal_rehearsal"]
    assert rehearsal["head_commit"].startswith("b4f11d827b61")
    assert rehearsal["python"] == "3.11.18"
    assert rehearsal["validate_ran"] is True
    assert rehearsal["all_ok"] is False
    validate_step = next(step for step in rehearsal["steps"] if step["step"].startswith("make -k validate"))
    preserved_log = base.with_suffix(".validate.log")
    assert hashlib.sha256(preserved_log.read_bytes()).hexdigest() == validate_step["observed"]["log_sha256"]
    assert "validation-log-v2 rc=2 " in preserved_log.read_text()
    assert "Every step as expected: **no**." in base.with_suffix(".md").read_text()
    # Every removal-mechanics step held at this commit; only the validate step did not. The two
    # rows the wave-22 record classified as environment-provisioning defects are absent here:
    # with torch/transformers provisioned at their constraint pins, strict typecheck is not a
    # failed target and the DINOv2 re-extraction test file is not a failed test file. The
    # failures the validate step did show are the expected post-delete snapshot casualties and
    # pre-existing integration-content debt, neither caused by the removal.
    mechanics = [step for step in rehearsal["steps"] if not step["step"].startswith("make -k validate")]
    assert mechanics and all(step["ok"] for step in mechanics)
    assert "typecheck" not in validate_step["observed"]["targets_failed"]
    assert "tests/test_dinov2_reextraction.py" not in validate_step["observed"]["test_files_failed"]
    assert validate_step["observed"]["also_changed"] == ["docs/DINOV2-OWNER-DECISION.json", "docs/DINOV2-OWNER-DECISION.md"]


def test_the_wave27_workerbase_retake_negative_record_and_validation_log_are_preserved_together() -> None:
    base = _REPO / "docs/observations/waiver-rehearsal/postdelete-failed-408fc4f6f831-20261208T201923Z"
    evidence = json.loads(base.with_suffix(".json").read_text())
    rehearsal = evidence["removal_rehearsal"]
    assert rehearsal["head_commit"] == "408fc4f6f8317791549c630a36b35492d2ce1251"
    assert rehearsal["python"] == "3.11.18"
    assert rehearsal["validate_ran"] is True
    assert rehearsal["all_ok"] is False
    validate_step = next(step for step in rehearsal["steps"] if step["step"].startswith("make -k validate"))
    preserved_log = base.with_suffix(".validate.log")
    assert hashlib.sha256(preserved_log.read_bytes()).hexdigest() == validate_step["observed"]["log_sha256"]
    assert "validation-log-v2 rc=2 " in preserved_log.read_text()
    assert "Every step as expected: **no**." in base.with_suffix(".md").read_text()
    # Worker-base evidence at the wave-26 integrated head, not a final-integration close retake:
    # every removal-mechanics step held and only the validate step did not. The target shape was
    # the expected post-delete one, but the test-file shape carried more than D211's expected
    # snapshot files. Typecheck and the DINOv2 re-extraction file are absent from the failure rows.
    mechanics = [step for step in rehearsal["steps"] if not step["step"].startswith("make -k validate")]
    assert mechanics and all(step["ok"] for step in mechanics)
    observed = validate_step["observed"]
    assert sorted(observed["targets_failed"]) == sorted((*hwf.SNAPSHOT_GATES, "test"))
    assert "typecheck" not in observed["targets_failed"]
    assert "tests/test_dinov2_reextraction.py" not in observed["test_files_failed"]
    assert observed["baseline_test_files_failed"] == []
    assert observed["expected_test_files"] == sorted(hwf.REQUIRED_SNAPSHOT_TESTS)
    assert set(hwf.REQUIRED_SNAPSHOT_TESTS) <= set(observed["test_files_failed"])
    assert set(observed["test_files_failed"]) - set(hwf.REQUIRED_SNAPSHOT_TESTS)
    assert observed["also_changed"] == []


def _record() -> dict[str, Any]:
    return hwf.load(_REPO)


def test_the_page_is_the_rendering_of_the_record_and_the_offline_check_passes() -> None:
    assert (_REPO / hwf.REPORT_MD).read_text() == hwf.render(_record())
    assert hwf.check(_REPO) == 0


def test_no_recorded_check_failed_and_the_rehearsal_is_of_the_removal_as_it_stands() -> None:
    record = _record()
    assert record["clone"] and record["clone"]["rules_at_head"]
    if record["github"]:
        assert all(record["github"]["verdict"].values())
    rehearsal = record["removal_rehearsal"]
    if rehearsal:
        assert rehearsal["all_ok"] and all(s["ok"] for s in rehearsal["steps"])
        if secret_scan.HISTORY_WAIVERS:
            assert hwf.removal_inputs_match(_REPO, rehearsal["removal_inputs_sha256"], rehearsal["head_commit"]), "run `make waiver-followup-rehearse`"
        if not rehearsal["validate_ran"]:
            carried = hwf.carried_validation(rehearsal)
            assert carried is not None, "a mechanics-only committed record must carry its validation evidence forward explicitly"
            assert hwf.carried_validation_problems(rehearsal) == []
            assert carried["not_validation_of_head_commit"] == rehearsal["head_commit"]
            assert carried["source_validate_ran"] is True


def test_carried_validation_is_exactly_the_source_rehearsal_and_never_a_new_validation(tmp_path: Path) -> None:
    """A mechanics-only retake may preserve the validation evidence it replaces, but only as a
    byte-exact carry with the source rehearsal embedded. The carry is not a validation of the
    retake's head, and a bit moved in a carried step is refused."""
    _checkout_for_the_check(tmp_path)
    source = _rehearsal_record(tmp_path)
    fresh: dict[str, Any] = {
        "observed_at": "new", "head_commit": "1" * 40, "worktree_clean": True, "python": "3", "generated_by": "t",
        "scratch_remote_refs": 1, "refs_deleted_on_the_scratch_remote": ["side"], "validate_ran": False, "validate_requested": False,
        "steps": [{"step": "mechanics", "expect": "e", "observed": 1, "ok": True}], "all_ok": True,
        "removal_inputs_sha256": hwf.removal_inputs_digest(tmp_path),
    }
    combined = hwf.with_carried_validation(fresh, source)
    carried = hwf.carried_validation(combined)
    assert carried is not None and hwf.carried_validation_problems(combined) == []
    assert combined["validate_ran"] is False and carried["not_validation_of_head_commit"] == fresh["head_commit"]
    for name in hwf.CARRIED_VALIDATION_STEPS:
        copied = next(s for s in combined["steps"] if s["step"] == name)
        original = next(s for s in source["steps"] if s["step"] == name)
        assert copied == original and copied is not original
    rendered = hwf.render({"schema": 1, "clone": None, "github": None, "removal_rehearsal": combined})
    assert "carried forward; not run here" in rendered and "not make that evidence current" in rendered
    broken = json.loads(json.dumps(combined))
    next(s for s in broken["steps"] if s["step"] == hwf.VALIDATE_STEP)["observed"]["exit"] = 99
    assert any("not byte-for-byte" in p for p in hwf.carried_validation_problems(broken))
    unnested = hwf.with_carried_validation(fresh, {**source, "validate_ran": False})
    assert hwf.carried_validation(unnested) is None

    # A second mechanics-only retake carries the same original validation-bearing source forward;
    # it does not nest the first composite inside the second, and it does not propagate a corrupted carry.
    second_fresh = {
        **fresh,
        "observed_at": "newer",
        "head_commit": "2" * 40,
        "steps": [{"step": "mechanics retake", "expect": "e", "observed": 2, "ok": True}],
    }
    second = hwf.with_carried_validation(second_fresh, combined)
    second_carried = hwf.carried_validation(second)
    assert second_carried is not None and hwf.carried_validation_problems(second) == []
    assert second_carried["source_head_commit"] == source["head_commit"]
    assert second_carried["not_validation_of_head_commit"] == second_fresh["head_commit"]
    assert hwf.CARRIED_VALIDATION not in second_carried["source_rehearsal"]
    for name in hwf.CARRIED_VALIDATION_STEPS:
        copied = next(s for s in second["steps"] if s["step"] == name)
        original = next(s for s in source["steps"] if s["step"] == name)
        assert copied == original
    corrupted = json.loads(json.dumps(combined))
    next(s for s in corrupted["steps"] if s["step"] == hwf.VALIDATE_STEP)["observed"]["exit"] = 99
    assert hwf.with_carried_validation(second_fresh, corrupted) == second_fresh


def test_a_stale_or_failed_record_fails_the_offline_check(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for path in (hwc.SCAN_PATH, hwc.PRIVACY_DOC, hwc.HANDOFF_DOC):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_REPO / path, tmp_path / path)
    (tmp_path / hwc.DECISIONS_DOC).write_text(_DECISIONS)
    rehearsal = _rehearsal_record(tmp_path)
    record: dict[str, Any] = {"schema": 1, "clone": None, "github": None, "removal_rehearsal": rehearsal}
    hwf.write(tmp_path, record)
    assert hwf.check(tmp_path) == 0
    if secret_scan.HISTORY_WAIVERS:
        rehearsal["removal_inputs_sha256"] = "0" * 64
        hwf.write(tmp_path, record)
        assert hwf.check(tmp_path) == 1 and "changed since it was rehearsed" in capsys.readouterr().err
        rehearsal["removal_inputs_sha256"] = hwf.removal_inputs_digest(tmp_path)
    rehearsal["steps"][0]["ok"] = False
    hwf.write(tmp_path, record)
    assert hwf.check(tmp_path) == 1
    rehearsal["steps"][0]["ok"] = True
    hwf.write(tmp_path, record)
    (tmp_path / hwf.REPORT_MD).write_text("edited by hand\n")
    assert hwf.check(tmp_path) == 1


# --- the record held to the checkout it is read in (D156) -------------------------------------------

_DECISIONS = "# Decisions\n\n## D001 — first (2026-01-01 UTC)\n\nText.\n\n---\n\n## D002 — second (2026-01-02 UTC)\n\nText.\n"


def _rehearsal_record(root: Path, appended: str = "D003") -> dict[str, Any]:
    """A rehearsal record with one step that holds and the step that names the entry appended."""
    return {
        "observed_at": "x", "head_commit": "0" * 40, "worktree_clean": True, "python": "3", "generated_by": "t",
        "scratch_remote_refs": 1, "refs_deleted_on_the_scratch_remote": ["side"], "validate_ran": True, "all_ok": True,
        "steps": [
            {"step": "s", "expect": "e", "observed": 1, "ok": True},
            {"step": hwf.DECISIONS_STEP, "expect": "one entry appended, numbered next", "observed": {"appended": [appended]}, "ok": True},
            # D211: a record that ran `make validate` carries the baseline its validate step was read by.
            {"step": hwf.BASELINE_STEP, "expect": "e", "observed": {"exit": 0, "pytest": ["1 passed"], "test_files_failed": [], "changed": []}, "ok": True},
            {"step": hwf.COMMIT_STEP, "expect": "e", "observed": {"exit": 0, "clean": True}, "ok": True},
            {
                "step": hwf.VALIDATE_STEP, "expect": "e", "ok": True,
                "observed": {
                    "targets_failed": sorted((*hwf.SNAPSHOT_GATES, "test")), "test_files_failed": list(hwf.REQUIRED_SNAPSHOT_TESTS), "also_changed": [],
                    "baseline_test_files_failed": [], "expected_test_files": list(hwf.REQUIRED_SNAPSHOT_TESTS),
                },
            },
        ],
        "removal_inputs_sha256": hwf.removal_inputs_digest(root),
    }  # fmt: skip


def _checkout_for_the_check(root: Path) -> None:
    for path in (hwc.SCAN_PATH, hwc.PRIVACY_DOC, hwc.HANDOFF_DOC):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_REPO / path, root / path)
    (root / hwc.DECISIONS_DOC).write_text(_DECISIONS)


def test_an_entry_number_taken_since_the_rehearsal_fails_the_offline_check(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The collision D150 names: the rehearsal appended the number a later entry then took."""
    if not secret_scan.HISTORY_WAIVERS:
        pytest.skip("the waiver is removed: the record is what was observed before it")
    _checkout_for_the_check(tmp_path)
    rehearsal = _rehearsal_record(tmp_path)
    record: dict[str, Any] = {"schema": 1, "clone": None, "github": None, "removal_rehearsal": rehearsal}
    hwf.write(tmp_path, record)
    assert hwf.check(tmp_path) == 0
    capsys.readouterr()
    # An entry is appended and takes D003: the record now names a number that is not free.
    (tmp_path / hwc.DECISIONS_DOC).write_text(_DECISIONS + "\n---\n\n## D003 — third (2026-01-03 UTC)\n\nText.\n")
    assert hwf.check(tmp_path) == 1
    err = capsys.readouterr().err
    assert "it appended D003" in err and "is now D004" in err and "waiver-followup-rehearse" in err
    # Equality, both ways: a number ahead of the next free one is refused as well.
    (tmp_path / hwc.DECISIONS_DOC).write_text(_DECISIONS)
    for wrong in ("D004", "D002"):
        rehearsal["steps"][1]["observed"] = {"appended": [wrong]}
        hwf.write(tmp_path, record)
        assert hwf.check(tmp_path) == 1, wrong
    # Two entries, none, or no such step: none of them is "the next free one".
    shapes: list[dict[str, Any]] = [{"appended": ["D003", "D004"]}, {"appended": []}, {}]
    for observed in shapes:
        rehearsal["steps"][1]["observed"] = observed
        hwf.write(tmp_path, record)
        assert hwf.check(tmp_path) == 1, observed
    del rehearsal["steps"][1]
    hwf.write(tmp_path, record)
    capsys.readouterr()
    assert hwf.check(tmp_path) == 1 and "no step" in capsys.readouterr().err
    rehearsal["steps"].append({"step": hwf.DECISIONS_STEP, "expect": "e", "observed": {"appended": ["D003"]}, "ok": True})
    hwf.write(tmp_path, record)
    (tmp_path / hwc.DECISIONS_DOC).unlink()
    assert hwf.check(tmp_path) == 1 and "is missing" in capsys.readouterr().err


def test_the_rehearsal_records_the_entry_under_the_step_name_the_check_reads() -> None:
    source = (_REPO / "scripts" / "history_waiver_followup.py").read_text()
    assert source.count("DECISIONS_STEP,\n") == 1 and '{"appended": entry}' in source
    assert hwf.rehearsed_entry({"steps": [{"step": hwf.DECISIONS_STEP, "observed": {"appended": ["D009"]}}]}) == ["D009"]
    assert hwf.rehearsed_entry({"steps": [{"step": "another", "observed": {"appended": ["D009"]}}]}) is None


def _sections_of(root: Path) -> dict[str, Any]:
    """The clone and github sections as the commands write them, with the record on disk."""
    record: dict[str, Any] = {
        "schema": 1,
        "clone": hwf.clone_section(root),
        "github": hwf.github_section(root, "origin", _api(root), authenticated=False),
        "removal_rehearsal": None,
    }
    hwf.write(root, record)
    return record


def test_sections_taken_in_this_clone_pass_and_stay_passing_on_a_later_commit(with_remote: Path, capsys: pytest.CaptureFixture[str]) -> None:
    record = _sections_of(with_remote)
    assert all(record["github"]["verdict"].values()) and record["clone"]["rules_at_head"]
    assert hwf.check(with_remote) == 0
    # A later commit that leaves the branch and the Makefile alone: the record still describes it.
    (with_remote / "docs" / "note.md").write_text("later\n")
    _commit(with_remote, "a later commit")
    assert hwf.check(with_remote) == 0
    assert "not compared" not in capsys.readouterr().out


def test_a_github_section_whose_clone_half_moved_fails_the_offline_check(with_remote: Path, capsys: pytest.CaptureFixture[str]) -> None:
    record = _sections_of(with_remote)
    branch = record["github"]["branches"][0]
    for key, wrong in (
        ("clone_merge_base", "3" * 40),
        ("clone_commits_not_in_head", branch["clone_commits_not_in_head"][:1]),
        ("clone_paths", branch["clone_paths"] + 1),
    ):
        kept = branch[key]
        branch[key] = wrong
        hwf.write(with_remote, record)
        assert hwf.check(with_remote) == 1, key
        err = capsys.readouterr().err
        assert f"{key} is recorded as" in err and "waiver-followup-github" in err
        branch[key] = kept
    hwf.write(with_remote, record)
    assert hwf.check(with_remote) == 0


def test_the_clone_judgement_is_verified_from_commit_objects_not_ref_enumeration(with_remote: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The wave-18 verifier's N4: in a clone that holds the objects but reaches the waived blob
    through no ref — a partial clone, a mirror — ref enumeration finds nothing to judge, and the
    old full-equality check failed against a sound record. The judgement is of commit contents,
    so it is re-made from the tips the record names."""
    record = _sections_of(with_remote)
    assert hwf.check(with_remote) == 0
    assert hwf.clone_section_problems(with_remote, record["clone"]) == []
    _git(with_remote, "branch", "-D", "side")
    assert hwf.clone_section(with_remote)["makefiles"] == [], "enumeration now finds nothing, and that is not evidence against the record"
    assert hwf.check(with_remote) == 0, capsys.readouterr().err


def test_a_tip_this_clone_reaches_the_blob_with_that_the_record_does_not_judge_fails_the_check(with_remote: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """What enumeration still owes the record: the branch moved after the evidence was taken."""
    _sections_of(with_remote)
    _git(with_remote, "checkout", "-q", "side")
    (with_remote / "docs" / "more.md").write_text("more\n")
    _git(with_remote, "add", "docs/more.md")  # not `_commit`'s `add -A`: the record stays untracked, as the check reads it
    _git(with_remote, "commit", "-q", "-m", "side: moved after the evidence")
    _git(with_remote, "checkout", "-q", "main")
    assert hwf.check(with_remote) == 1
    err = capsys.readouterr().err
    assert "a tip the record does not judge" in err and "waiver-followup-clone" in err


def test_a_recorded_judgement_that_is_not_what_the_objects_show_fails_the_check(with_remote: Path, capsys: pytest.CaptureFixture[str]) -> None:
    record = _sections_of(with_remote)
    entry = record["clone"]["makefiles"][0]
    kept = entry["targets_not_defined_at_head"]
    entry["targets_not_defined_at_head"] = ["release"]
    hwf.write(with_remote, record)
    assert hwf.check(with_remote) == 1
    err = capsys.readouterr().err
    assert "targets_not_defined_at_head is recorded as" in err and "waiver-followup-clone" in err
    entry["targets_not_defined_at_head"] = kept
    hwf.write(with_remote, record)
    assert hwf.check(with_remote) == 0


def test_a_recorded_tip_the_clone_does_not_hold_cannot_be_reverified(with_remote: Path, capsys: pytest.CaptureFixture[str]) -> None:
    record = _sections_of(with_remote)
    entry = record["clone"]["makefiles"][0]
    kept, entry["tip"] = entry["tip"], "5" * 40
    hwf.write(with_remote, record)
    assert hwf.check(with_remote) == 1
    assert "is not an object of this clone" in capsys.readouterr().err


@pytest.mark.parametrize("section", ["clone", "github"])
def test_a_section_observed_on_a_commit_outside_heads_history_fails_the_offline_check(
    with_remote: Path, section: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """The fourth-wave verifier's item 6: sections left describing a commit of another line of work."""
    record = _sections_of(with_remote)
    # A worker's commit that the integration did not take: on a branch HEAD does not descend from.
    _git(with_remote, "checkout", "-q", "-b", "worker")
    (with_remote / "docs" / "worker.md").write_text("not merged\n")
    _commit(with_remote, "worker: not merged")
    stray = _git(with_remote, "rev-parse", "HEAD").strip()
    _git(with_remote, "checkout", "-q", "main")
    record[section]["head_commit"] = stray
    hwf.write(with_remote, record)
    assert hwf.check(with_remote) == 1
    assert f"{section}: it was observed on `{stray[:12]}`, which is not in HEAD's history" in capsys.readouterr().err
    # A commit this clone does not have at all is refused the same way.
    record[section]["head_commit"] = "4" * 40
    hwf.write(with_remote, record)
    assert hwf.check(with_remote) == 1


def test_the_committed_record_names_the_next_free_entry_and_commits_in_this_history() -> None:
    record = _record()
    if not secret_scan.HISTORY_WAIVERS:
        pytest.skip("the waiver is removed: the record is what was observed before it")
    rehearsal = record["removal_rehearsal"]
    if rehearsal:
        expected = f"D{hwc._next_decision((_REPO / hwc.DECISIONS_DOC).read_text()):03d}"
        assert hwf.rehearsed_entry(rehearsal) == [expected], "run `make waiver-followup-rehearse`"
    if not all(hwc._exists(_REPO, sha) for sha in secret_scan.HISTORY_WAIVERS):
        pytest.skip("this clone does not hold the waived branch")
    assert hwf.not_in_history_problems(_REPO, record) == []
    assert hwf.github_clone_half_problems(_REPO, record["github"] or {"branches": []}) == []
    page = (_REPO / hwf.REPORT_MD).read_text()
    for name in hwf.SECTIONS:
        if record[name]:
            assert f"`{record[name]['head_commit']}`" in page


def test_the_script_changes_no_ref_outside_its_scratch_remote_and_clone() -> None:
    source = (_REPO / "scripts" / "history_waiver_followup.py").read_text()
    calls = [ln for ln in source.splitlines() if "_git(" in ln or "_sh(" in ln or "subprocess.run(" in ln]
    assert calls
    for line in calls:
        assert '"push"' not in line and '"filter-branch"' not in line and '"rebase"' not in line, line
        if any(word in line for word in ('"update-ref"', '"gc"', '"reflog"', '"commit"', '"add"', '"symbolic-ref"')):
            assert "_git(bare," in line or "_git(work," in line or "_sh(work," in line, f"outside the scratch: {line}"
    assert "urlopen" in source and source.count("https://") == 2  # the API host and the public repository prefix
    assert "method=" not in source and "data=" not in source  # GET only
