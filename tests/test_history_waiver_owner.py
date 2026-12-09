"""The owner's side of the waiver removal, checked by a program (`docs/DECISIONS.md` D168).

The preflight is seen answering GO on a scratch repository and NO-GO for each reason it has.
The bundle check is seen passing on a bundle that holds the branch and failing on one that does
not. The runbook's command lines are pasted, as the page prints them, into a scratch remote and
clone, to the end and back. The committed record is held to its rendering, to the runbook as it
prints now and to the removal edit as it stands. Nothing here reaches the network or changes a
ref of this repository.
"""

from __future__ import annotations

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
import history_waiver_owner as hwo  # noqa: E402
import postdelete_readiness_inputs as readiness_inputs  # noqa: E402
import secret_scan  # noqa: E402

from tests.test_history_waiver_cleanup import _blob_id, _commit, _git, _waiver, copy_scripts, repo  # noqa: E402, F401
from tests.test_history_waiver_followup import _api, _removal_ready  # noqa: E402

_needs_waiver = pytest.mark.skipif(not secret_scan.HISTORY_WAIVERS, reason="the waiver is removed: there is no deletion left to prepare")

_PAGE = """# t

## Before

1. not the runbook

   ```
   rm -rf /
   ```

## Owner runbook

Order matters.

1. Refresh.

   ```
   git fetch origin --prune
   git rev-parse origin/side   # expect abc123
   ```

2. Delete.

   ```
   git push origin --delete side
   ```

Without `make`: text.

### Putting the branch back

```
git push origin refs/heads/side
```

## After

```
not this
```
"""


def test_the_runbook_is_read_as_printed_and_nothing_outside_it_is() -> None:
    commands = hwo.runbook_commands(_PAGE)
    assert commands == {
        "1": ["git fetch origin --prune", "git rev-parse origin/side   # expect abc123"],
        "2": ["git push origin --delete side"],
        hwo.RESTORE: ["git push origin refs/heads/side"],
    }
    assert hwo.expected_in(commands["1"][1]) == "abc123" and hwo.expected_in(commands["1"][0]) is None
    assert hwo.runbook_digest(commands) != hwo.runbook_digest({**commands, "2": ["git push origin --delete other"]})


@_needs_waiver
def test_line_number_drift_is_not_a_removal_edit_change_but_changed_removed_lines_are(tmp_path: Path) -> None:
    """The exact patch digest is provenance, not the equality relation. A hunk header moves when
    unrelated lines are added above the waiver; the removal operation does not. The comparison
    authenticates the recorded exact digest at its own commit before asking whether the removed
    and added lines are the same now."""
    for path in (hwc.SCAN_PATH, hwc.PRIVACY_DOC, hwc.HANDOFF_DOC):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_REPO / path, tmp_path / path)
    _git(tmp_path, "init", "-q")
    rehearsed_head = _commit(tmp_path, "the removal inputs as rehearsed")
    recorded = hwf.removal_inputs_digest(tmp_path)

    scan = tmp_path / hwc.SCAN_PATH
    shifted = scan.read_text().replace("from __future__ import annotations\n", "from __future__ import annotations\n\n" + "# line-number drift\n" * 10, 1)
    assert shifted != scan.read_text()
    scan.write_text(shifted)
    _commit(tmp_path, "unrelated lines above the waiver")
    assert hwf.removal_inputs_digest(tmp_path) != recorded  # the hunk headers moved
    assert hwf.removal_inputs_match(tmp_path, recorded, rehearsed_head)  # the removal edit did not
    assert not hwf.removal_inputs_match(tmp_path, "0" * 64, rehearsed_head)  # a forged exact digest is not authenticated

    scan.write_text(scan.read_text().replace("line=219,", "line=220,", 1))
    _commit(tmp_path, "a real change inside the waiver table")
    assert not hwf.removal_inputs_match(tmp_path, recorded, rehearsed_head)


@_needs_waiver
def test_the_committed_runbook_sends_the_owner_through_the_preflight_and_names_only_real_targets() -> None:
    commands = hwo.current_runbook(_REPO)
    assert sorted(commands) == ["1", "2", "3", "4", "5", "6", hwo.RESTORE]
    assert "make waiver-owner-preflight" in commands["1"] and "make waiver-owner-postdelete" in commands["4"]
    assert any("--force-with-lease=" in line and "--delete" in line for line in commands["3"])
    targets = hwf.make_rules((_REPO / "Makefile").read_text())
    for lines in commands.values():
        for line in lines:
            if line.startswith("make "):
                assert line.split()[1] in targets, line
            if line.startswith("python3 scripts/"):
                assert (_REPO / line.split()[1]).is_file(), line


# --- a scratch repository the whole path can run in -------------------------------------------------

_TARGETS = (
    "\nwaiver-owner-preflight:\n\tpython3 scripts/history_waiver_owner.py preflight\n"
    "\nwaiver-owner-postdelete:\n\tpython3 scripts/history_waiver_owner.py postdelete\n"
    "\nwaiver-removal:\n\tpython3 scripts/history_waiver_cleanup.py apply-removal\n"
)


@pytest.fixture
def ready(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:  # noqa: F811
    """`repo`, able to run the removal, with a remote that has every branch, the two scripts
    the runbook calls, and a follow-up record of its own taken on a commit `HEAD` descends from."""
    _removal_ready(repo)
    copy_scripts(repo, "history_waiver_followup.py", "history_waiver_owner.py")
    (repo / "Makefile").write_text((repo / "Makefile").read_text() + _TARGETS)
    evidence = json.loads((repo / hwc.REPORT_JSON).read_text())
    evidence["head_commit"] = _git(repo, "rev-parse", "HEAD").strip()  # the fixture's placeholder is no commit
    (repo / hwc.REPORT_JSON).write_text(json.dumps(evidence))
    (repo / hwc.REPORT_MD).write_text(hwc.render(evidence))
    _commit(repo, "the owner's commands")
    monkeypatch.setattr(secret_scan, "HISTORY_WAIVERS", {_blob_id(repo): _waiver()})
    bare = tmp_path / "remote.git"
    _git(repo, "clone", "-q", "--bare", str(repo), str(bare))
    _git(repo, "remote", "add", "origin", str(bare))
    rehearsal = hwf.rehearse_removal(repo, validate=False)
    assert rehearsal["all_ok"]
    rehearsal["validate_ran"] = True  # stands for the full run: this scratch repository has no gates to run
    # D211: `check` reads a record that says validate ran by the rule, so the stand-in carries the two steps a full run writes.
    rehearsal["steps"] += [
        {"step": hwf.BASELINE_STEP, "expect": "e", "observed": {"exit": 0, "pytest": ["1 passed"], "test_files_failed": [], "changed": []}, "ok": True},
        {
            "step": hwf.VALIDATE_STEP, "expect": "e", "ok": True,
            "observed": {
                "targets_failed": sorted((*hwf.SNAPSHOT_GATES, "test")), "test_files_failed": list(hwf.REQUIRED_SNAPSHOT_TESTS), "also_changed": [],
                "baseline_test_files_failed": [], "expected_test_files": list(hwf.REQUIRED_SNAPSHOT_TESTS),
            },
        },
    ]  # fmt: skip
    record = {"schema": 1, "clone": hwf.clone_section(repo), "github": hwf.github_section(repo, "origin", _api(repo), authenticated=False), "removal_rehearsal": rehearsal}
    hwf.write(repo, record)
    _commit(repo, "the follow-up record")
    _git(repo, "push", "-q", "origin", "main")
    return repo


def _failed(result: dict[str, Any]) -> list[str]:
    return [c["check"] for c in result["checks"] if c["required"] and c["ok"] is not True]


@_needs_waiver
def test_preflight_says_go_when_everything_holds_and_no_go_for_each_reason(ready: Path, tmp_path: Path) -> None:
    refs_before = _git(ready, "for-each-ref")
    result = hwo.preflight(ready, "origin", fetch=_api(ready))
    assert result["go"] and _failed(result) == [], _failed(result)
    assert result["branches"] == ["side"] and result["checks_not_required"] == [c["check"] for c in result["checks"] if not c["required"]]
    assert str(tmp_path) not in json.dumps(result) and _git(ready, "for-each-ref") == refs_before and _git(ready, "status", "--porcelain") == ""

    offline = hwo.preflight(ready, None, rerun_evidence=False)
    assert not offline["go"] and "the remote was read" in _failed(offline)
    skipped = hwo.preflight(ready, "origin", fetch=_api(ready), rerun_evidence=False)
    assert not skipped["go"] and len(_failed(skipped)) == 1  # evidence that was not recomputed is not a GO

    forked = hwo.preflight(ready, "origin", fetch=_api(ready, **{"/forks": (200, [{"full_name": "someone/vernier"}])}), rerun_evidence=False)
    assert "GitHub's API: no fork" in _failed(forked)

    (ready / "untracked.txt").write_text("x\n")
    dirty = hwo.preflight(ready, "origin", fetch=_api(ready), rerun_evidence=False)
    assert any("work tree is clean" in name for name in _failed(dirty))
    (ready / "untracked.txt").unlink()

    # The branch moves on the remote after the evidence was computed.
    bare = Path(_git(ready, "remote", "get-url", "origin").strip())
    side = _git(ready, "rev-parse", "side").strip()
    _git(bare, "update-ref", "refs/heads/side", f"{side}~1")
    moved = hwo.preflight(ready, "origin", fetch=_api(ready), rerun_evidence=False)
    assert any("at the tip the evidence was computed for" in name for name in _failed(moved))
    _git(bare, "update-ref", "refs/heads/side", side)

    # A gate is added to `make validate` after the post-delete path was rehearsed.
    (ready / "Makefile").write_text((ready / "Makefile").read_text().replace("validate: lint test release", "validate: lint test release new-gate"))
    _commit(ready, "a new gate")
    gated = hwo.preflight(ready, "origin", fetch=_api(ready), rerun_evidence=False)
    assert any("runs the gates it ran" in name for name in _failed(gated))
    assert gated["since_the_post_delete_rehearsal"]["of_which_code_or_gates"] == ["Makefile"]


@_needs_waiver
def test_a_remote_that_is_not_github_is_said_not_to_have_been_asked(ready: Path) -> None:
    result = hwo.preflight(ready, "origin", rerun_evidence=False)
    row = next(c for c in result["checks"] if c["check"].startswith("GitHub's API"))
    assert row["ok"] is None and not row["required"] and result["github_authenticated"] is None


@_needs_waiver
def test_the_bundle_check_passes_on_the_branch_and_fails_on_a_bundle_without_it(ready: Path, tmp_path: Path) -> None:
    waivers = {_blob_id(ready): _waiver()}
    base = _git(ready, "merge-base", "main", "side").strip()
    good, wrong = tmp_path / "side.bundle", tmp_path / "main.bundle"
    _git(ready, "bundle", "create", "-q", str(good), "side", f"^{base}")
    _git(ready, "bundle", "create", "-q", str(wrong), "main", f"^{base}")
    seen = hwo.verify_bundle(ready, good, waivers)
    assert seen["ok"] and seen["blob_absent_before_the_fetch"] and seen["blobs"][0]["sha256_as_pinned"]
    assert not hwo.verify_bundle(ready, wrong, waivers)["ok"]
    assert not hwo.verify_bundle(ready, tmp_path / "absent.bundle", waivers)["ok"]


@_needs_waiver
def test_postdelete_says_the_removal_is_not_whole_while_the_waiver_is_in_place(ready: Path) -> None:
    result = hwo.postdelete(ready, None)
    assert not result["removal_whole"] and "`HISTORY_WAIVERS` in scripts/secret_scan.py is empty" in result["checks_failed"]


def test_the_scratch_shell_is_not_a_recursive_make_and_ephemeral_paths_are_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in hwo._MAKE_INHERITED:
        monkeypatch.setenv(name, "1")
    env = hwo._scratch_env()
    for name in hwo._MAKE_INHERITED:
        assert name not in env
    scratch = Path("/tmp/vernier-waiver-runbook-xqz15550")
    said = (
        "make[1]: Leaving directory '/tmp/vernier-waiver-runbook-xqz15550/work'\n"
        "From file:///tmp/vernier-waiver-runbook-xqz15550/remote.git\n"
        "abc123\n"
    )
    assert hwo._portable_output(said, scratch) == (
        "make[1]: Leaving directory '<scratch>/work'\n"
        "From file://<scratch>/remote.git\n"
        "abc123\n"
    )
    assert hwo._portable_output("/tmp/not-the-scratch\n", scratch) == "/tmp/not-the-scratch\n"


@_needs_waiver
def test_the_runbook_pasted_as_printed_runs_to_the_end_and_back_and_leaves_the_repository_alone(ready: Path, tmp_path: Path) -> None:
    refs_before, remote_before = _git(ready, "for-each-ref"), _git(Path(_git(ready, "remote", "get-url", "origin").strip()), "for-each-ref")
    record = hwo.rehearse_runbook(ready)
    assert [s for s in record["steps"] if not s["ok"]] == []
    assert record["all_ok"] and len(record["steps"]) == 12
    step4 = next(s for s in record["steps"] if s["step"] == "step 4 as printed")
    shape = step4["observed"]["shape"]
    assert str(readiness_inputs.MD_PATH) in shape["cascade_byte_identical"], shape
    assert str(readiness_inputs.JSON_PATH) in shape["cascade_moved"], shape
    assert record["refs_reaching_the_blob_on_the_scratch_remote"] == ["side"] and record["worktree_clean"]
    # Neither the repository it ran from nor that repository's remote was touched.
    assert _git(ready, "for-each-ref") == refs_before and _git(ready, "status", "--porcelain") == ""
    assert _git(Path(_git(ready, "remote", "get-url", "origin").strip()), "for-each-ref") == remote_before
    assert not hwc.waiver_table_is_empty((ready / hwc.SCAN_PATH).read_text())
    assert str(tmp_path) not in json.dumps(record) and "/tmp" not in json.dumps(record)
    report = {"schema": 1, "preflight": None, "runbook_rehearsal": record}
    hwo.write(ready, report)
    assert hwo.check(ready) == 0
    assert "pasted as printed" in hwo.render(report)


@_needs_waiver
def test_a_runbook_line_that_fails_is_reported_not_passed(ready: Path) -> None:
    page = (ready / hwc.REPORT_MD).read_text()
    assert page.count("make waiver-removal\n") == 1
    (ready / hwc.REPORT_MD).write_text(page.replace("make waiver-removal\n", "make no-such-target\n"))
    record = hwo.rehearse_runbook(ready)
    failing = [s["step"] for s in record["steps"] if not s["ok"]]
    assert not record["all_ok"] and "step 4 as printed" in failing


def test_pasted_lines_run_only_where_the_one_remote_is_the_scratch_repository(tmp_path: Path) -> None:
    bare, work, other = tmp_path / "remote.git", tmp_path / "work", tmp_path / "other.git"
    for path in (bare, other):
        _git(tmp_path, "init", "-q", "--bare", str(path))
    _git(tmp_path, "clone", "-q", str(bare), str(work))
    assert hwo._only_remote_is(work, bare) and not hwo._only_remote_is(work, other)
    _git(work, "remote", "set-url", "--push", "origin", str(other))
    assert not hwo._only_remote_is(work, bare)
    _git(work, "remote", "set-url", "--push", "origin", str(bare))
    _git(work, "remote", "add", "second", str(other))
    assert not hwo._only_remote_is(work, bare)


def test_the_script_runs_no_ref_changing_git_command_of_its_own_outside_the_scratch() -> None:
    source = (_REPO / "scripts" / "history_waiver_owner.py").read_text()
    calls = [ln for ln in source.splitlines() if "hwc._git(" in ln or "hwc._run(" in ln or "subprocess.run(" in ln]
    assert calls
    for line in calls:
        assert '"push"' not in line and '"filter-branch"' not in line and '"rebase"' not in line and '"reset"' not in line, line
        if any(word in line for word in ('"update-ref"', '"gc"', '"reflog"', '"commit"', '"checkout"', '"symbolic-ref"', '"clone"')):
            assert any(target in line for target in ("_git(bare,", "_git(work,", "str(work)")), f"outside the scratch: {line}"
        if '"fetch"' in line:
            assert "_git(bare," in line or "(scratch," in line, f"a fetch into something that is not scratch: {line}"
    # The runbook's lines go through one function, behind the guard, with git held to the file transport.
    assert source.count('["bash", "-c"') == 2 and source.count("_only_remote_is(work, bare)") == 2
    assert '"GIT_ALLOW_PROTOCOL": "file"' in source
    assert "urlopen" not in source and "https://api" not in source  # the API is read through history_waiver_followup, GET only


# --- the committed record ---------------------------------------------------------------------------


def test_the_page_is_the_rendering_of_the_record_and_the_offline_check_passes() -> None:
    assert (_REPO / hwo.REPORT_MD).read_text() == hwo.render(hwo.load(_REPO))
    assert hwo.check(_REPO) == 0


def test_no_recorded_step_failed_and_the_rehearsal_is_of_the_runbook_as_it_prints_now() -> None:
    record = hwo.load(_REPO)
    rehearsal = record["runbook_rehearsal"]
    assert rehearsal and rehearsal["all_ok"] and all(s["ok"] for s in rehearsal["steps"])
    assert rehearsal["worktree_clean"]
    if secret_scan.HISTORY_WAIVERS:
        assert rehearsal["runbook_sha256"] == hwo.runbook_digest(hwo.current_runbook(_REPO)), "run `make waiver-runbook-rehearse`"
        assert hwf.removal_inputs_match(_REPO, rehearsal["removal_inputs_sha256"], rehearsal["head_commit"]), "run `make waiver-runbook-rehearse`"
    preflight = record["preflight"]
    if preflight:
        assert preflight["go"] and preflight["remote_read"] and not preflight["checks_failed"]


# --- the order the two rehearsals can be retaken in (D168) -------------------------------------------

_STALE_RUNBOOK = ["the runbook prints other command lines than the ones rehearsed", "the removal edit changed since it was rehearsed"]
_STALE_POST_DELETE = ["the removal edit changed since it was rehearsed"]


def test_the_post_delete_rehearsal_goes_first_whenever_it_is_stale_and_a_runbook_record_exists() -> None:
    assert hwo.retake_order([], [])["order"] == []
    # The preflight that step 1 pastes needs the post-delete record current: with it current, the runbook goes alone.
    assert hwo.retake_order([], ["not recorded"])["order"] == [hwo.RUNBOOK]
    assert hwo.retake_order([], _STALE_RUNBOOK)["order"] == [hwo.RUNBOOK]
    # A stale runbook record does not block the post-delete rehearsal; a current one is not rerun.
    assert hwo.retake_order(_STALE_POST_DELETE, [])["order"] == [hwo.POST_DELETE]
    assert hwo.retake_order(_STALE_POST_DELETE, _STALE_RUNBOOK)["order"] == [hwo.POST_DELETE, hwo.RUNBOOK]
    assert not any(hwo.retake_order(a, b)["blocked"] for a in ([], _STALE_POST_DELETE) for b in ([], _STALE_RUNBOOK))


def test_a_stale_post_delete_record_with_no_usable_runbook_record_is_said_to_have_no_order(capsys: pytest.CaptureFixture[str]) -> None:
    for runbook in (["not recorded"], ["step 'step 4 as printed' was not as expected"], ["step 's' was not as expected", *_STALE_RUNBOOK]):
        result = hwo.retake_order(_STALE_POST_DELETE, runbook)
        assert result["blocked"] and result["order"] == [] and "no order" in result["why"]
    hwo.print_order(hwo.retake_order(_STALE_POST_DELETE, ["not recorded"]))
    assert "no order" in capsys.readouterr().err


def test_the_suite_asks_less_of_the_runbook_record_once_the_table_is_empty_which_is_what_breaks_the_circle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """The order above rests on one fact: on the tree the removal leaves, a runbook record whose
    digests are stale still passes `check`, and one with a failed step still does not."""
    for path in (hwc.SCAN_PATH, hwc.PRIVACY_DOC, hwc.HANDOFF_DOC, hwc.REPORT_MD):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_REPO / path, tmp_path / path)
    rehearsal: dict[str, Any] = {
        "observed_at": "x", "head_commit": "0" * 40, "worktree_clean": True, "python": "3", "git": "2", "generated_by": "t",
        "scratch_remote_refs": 1, "refs_reaching_the_blob_on_the_scratch_remote": ["side"], "all_ok": True,
        "steps": [{"step": "s", "expect": "e", "observed": 1, "ok": True}],
        "commands": {}, "runbook_sha256": "0" * 64, "removal_inputs_sha256": "0" * 64,
    }  # fmt: skip
    hwo.write(tmp_path, {"schema": 1, "preflight": None, "runbook_rehearsal": rehearsal})
    if secret_scan.HISTORY_WAIVERS:
        assert hwo.check(tmp_path) == 1  # with the waiver in place, stale digests are refused
        assert hwo.runbook_rehearsal_problems(tmp_path)[:2] == _STALE_RUNBOOK
    # On the tree the removal leaves there is no edit left to make: the scan is already the emptied one.
    edits = hwc.removal_edits(lambda p: (tmp_path / p).read_text())
    emptied = edits[hwc.SCAN_PATH][1] if hwc.SCAN_PATH in edits else (tmp_path / hwc.SCAN_PATH).read_text()
    (tmp_path / hwc.SCAN_PATH).write_text(emptied)
    assert hwc.waiver_table_is_empty(emptied)
    monkeypatch.setattr(secret_scan, "HISTORY_WAIVERS", {})
    assert hwo.check(tmp_path) == 0  # the tree the removal leaves: the same record passes
    assert hwo.runbook_rehearsal_problems(tmp_path) == []
    rehearsal["steps"][0]["ok"] = False
    hwo.write(tmp_path, {"schema": 1, "preflight": None, "runbook_rehearsal": rehearsal})
    assert hwo.check(tmp_path) == 1
    capsys.readouterr()


@_needs_waiver
def test_the_committed_records_have_an_order_or_need_none() -> None:
    result = hwo.retake_order(hwo.post_delete_rehearsal_problems(_REPO), hwo.runbook_rehearsal_problems(_REPO))
    assert not result["blocked"], result["why"]


def test_a_stale_or_failed_record_fails_the_offline_check(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for path in (hwc.SCAN_PATH, hwc.PRIVACY_DOC, hwc.HANDOFF_DOC, hwc.REPORT_MD):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_REPO / path, tmp_path / path)
    rehearsal: dict[str, Any] = {
        "observed_at": "x", "head_commit": "0" * 40, "worktree_clean": True, "python": "3", "git": "2", "generated_by": "t",
        "scratch_remote_refs": 1, "refs_reaching_the_blob_on_the_scratch_remote": ["side"], "all_ok": True,
        "steps": [{"step": "s", "expect": "e", "observed": 1, "ok": True}],
        "commands": hwo.current_runbook(tmp_path), "runbook_sha256": hwo.runbook_digest(hwo.current_runbook(tmp_path)),
        "removal_inputs_sha256": hwf.removal_inputs_digest(tmp_path),
    }  # fmt: skip
    record: dict[str, Any] = {"schema": 1, "preflight": None, "runbook_rehearsal": rehearsal}
    hwo.write(tmp_path, record)
    assert hwo.check(tmp_path) == 0
    if secret_scan.HISTORY_WAIVERS:
        rehearsal["runbook_sha256"] = "0" * 64
        hwo.write(tmp_path, record)
        assert hwo.check(tmp_path) == 1 and "other command lines" in capsys.readouterr().err
        rehearsal["runbook_sha256"] = hwo.runbook_digest(hwo.current_runbook(tmp_path))
        rehearsal["removal_inputs_sha256"] = "0" * 64
        hwo.write(tmp_path, record)
        assert hwo.check(tmp_path) == 1 and "changed since it was rehearsed" in capsys.readouterr().err
        rehearsal["removal_inputs_sha256"] = hwf.removal_inputs_digest(tmp_path)
    rehearsal["steps"][0]["ok"] = False
    hwo.write(tmp_path, record)
    assert hwo.check(tmp_path) == 1
    rehearsal["steps"][0]["ok"] = True
    record["preflight"] = {
        "generated_by": "t", "observed_at": "x", "head_commit": "0" * 40, "remote_read": False, "branches": [], "tips": [],
        "since_the_post_delete_rehearsal": {}, "checks": [{"check": "c", "ok": False, "required": True, "observed": None}],
        "checks_failed": [], "go": True,
    }  # fmt: skip
    hwo.write(tmp_path, record)
    assert hwo.check(tmp_path) == 1 and "does not follow" in capsys.readouterr().err
    record["preflight"] = None
    hwo.write(tmp_path, record)
    (tmp_path / hwo.REPORT_MD).write_text("edited by hand\n")
    assert hwo.check(tmp_path) == 1
