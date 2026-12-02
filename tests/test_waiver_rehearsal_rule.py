"""The rule the waiver rehearsal applies to `make -k validate` (`docs/DECISIONS.md` D171).

D149 added a fourth name to a typed list of test files that were allowed to fail, and the list
was compared for equality. D171 replaced the list's role: the names say what must fail, and
whether a failure is the snapshots' is decided by running it again with the snapshots' record
of the stale file restated to the tree. These tests hold what that decision rests on:

1. a failure the restatement does not cure fails the rehearsal, in a named file or not;
2. a further file that does hold a snapshot needs no edit to any list;
3. a named file or gate that stops failing fails the rehearsal;
4. a failure that does not happen when its file is run alone is not counted as the snapshots';
5. the restatement moves the plan's `package_digest` with the staged entry. The sixth wave's
   attempt restated the entry alone, and `check-hf-publish` stayed red on the real tree;
6. `check` refuses a committed record decided by the old rule, or one whose verdict is not what
   its own observations give.

The counterfactual is run for real against a scratch repository that holds this repository's
two committed snapshots, a check that reads them without this repository's code, a test that
holds them and a test that does not.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import hf_publish  # noqa: E402
import history_waiver_followup as hwf  # noqa: E402
import secret_scan  # noqa: E402
import snapshot_freshness as sf  # noqa: E402

from tests.test_history_waiver_followup import _checkout_for_the_check, _counterfactual, _rehearsal_record, _validate_step  # noqa: E402

_GATES = sorted((*hwf.SNAPSHOT_GATES, "test"))
_FILES = sorted(hwf.SNAPSHOT_TESTS)
_HOLDS = "every_failure_passes_once_the_snapshots_describe_the_tree"


def _cured(files: list[str] = _FILES, targets: list[str] = _GATES) -> dict[str, Any]:
    return _counterfactual(files, [t for t in targets if t != "test"])


def _not_cured(files: list[str] = _FILES, targets: list[str] = _GATES) -> dict[str, Any]:
    observed = _cured(files, targets)
    observed["after_the_restatement"] |= {"pytest_exit": 1, "test_files_failing": [files[0]]}
    observed["holds"] = hwf.counterfactual_holds(observed)
    return observed


def _failing(verdict: dict[str, bool]) -> list[str]:
    return [key for key, ok in verdict.items() if not ok]


# --- the verdict ------------------------------------------------------------------------------------


def test_the_failures_the_d149_record_observed_pass_the_rule_when_the_restatement_cures_them() -> None:
    verdict = hwf.validate_verdict(_GATES, _FILES, [], _cured())
    assert tuple(verdict) == hwf.VERDICT_KEYS and all(verdict.values())


def test_a_failure_the_restatement_does_not_cure_fails_the_rehearsal_even_inside_a_named_file() -> None:
    # Under D149's equality a second, unrelated failure inside one of the four named files was
    # invisible: the comparison was of file names.
    assert not _not_cured()["holds"]
    assert _failing(hwf.validate_verdict(_GATES, _FILES, [], _not_cured())) == [_HOLDS]


def test_a_further_failing_file_or_target_is_decided_by_the_restatement_and_not_by_a_name() -> None:
    more_files, more_targets = sorted([*_FILES, "tests/test_a_fifth_holder.py"]), sorted([*_GATES, "check-a-third-gate"])
    assert all(hwf.validate_verdict(more_targets, more_files, [], _cured(more_files, more_targets)).values())
    assert _failing(hwf.validate_verdict(more_targets, more_files, [], _not_cured(more_files, more_targets))) == [_HOLDS]


def test_a_counterfactual_of_other_failures_than_the_ones_observed_decides_nothing() -> None:
    more_files, more_targets = sorted([*_FILES, "tests/test_a_fifth_holder.py"]), sorted([*_GATES, "check-a-third-gate"])
    assert _failing(hwf.validate_verdict(_GATES, more_files, [], _cured())) == [_HOLDS]
    assert _failing(hwf.validate_verdict(more_targets, _FILES, [], _cured())) == [_HOLDS]


@pytest.mark.parametrize("missing", hwf.SNAPSHOT_TESTS)
def test_a_named_test_file_that_passes_fails_the_rehearsal(missing: str) -> None:
    files = [f for f in _FILES if f != missing]
    assert _failing(hwf.validate_verdict(_GATES, files, [], _cured(files))) == ["every_named_snapshot_test_file_failed"]


@pytest.mark.parametrize("missing", _GATES)
def test_a_snapshot_gate_or_the_test_target_that_passes_fails_the_rehearsal(missing: str) -> None:
    targets = [t for t in _GATES if t != missing]
    assert _failing(hwf.validate_verdict(targets, _FILES, [], _cured(_FILES, targets))) == ["every_snapshot_gate_failed"]


def test_a_written_tracked_file_or_a_counterfactual_that_did_not_run_fails_the_rehearsal() -> None:
    assert _failing(hwf.validate_verdict(_GATES, _FILES, ["docs/x.md"], _cured())) == ["no_tracked_file_written"]
    assert _failing(hwf.validate_verdict(_GATES, _FILES, [], None)) == [_HOLDS]


@pytest.mark.parametrize(
    "spoil",
    [
        lambda o: o.update(stale_files=[]),
        lambda o: o.update(restored=False),
        lambda o: o.update(files_touched=[*o["files_touched"], "scripts/hf_publish.py"]),
        lambda o: o.update(files_touched=[]),
        lambda o: o["records_restated"].update({sf.PLAN: []}),
        lambda o: o["records_restated"].update({sf.AVAILABILITY: []}),
        lambda o: o["alone_before_the_restatement"].update(test_files_failing=o["test_files_rerun"][1:]),
        lambda o: o["after_the_restatement"].update(snapshot_freshness_exit=1),
        lambda o: o["after_the_restatement"].update(pytest_exit=1),
        lambda o: o["after_the_restatement"].update(make_exit=2),
        lambda o: o["after_the_restatement"].update(targets_failing=["check-hf-publish"]),
        lambda o: o.update(test_files_rerun=[]),
        lambda o: o.update(targets_rerun=[]),
    ],
)
def test_each_observation_the_counterfactual_rests_on_is_needed(spoil: Any) -> None:
    observed = _cured()
    assert hwf.counterfactual_holds(observed)
    spoil(observed)
    assert not hwf.counterfactual_holds(observed)


def test_the_named_files_exist_and_the_names_are_a_floor_in_the_source() -> None:
    for name in hwf.SNAPSHOT_TESTS:
        assert (_REPO / name).is_file(), name
    source = (_REPO / "scripts" / "history_waiver_followup.py").read_text()
    # No comparison for equality with either tuple: each is used as a subset.
    assert "== list(SNAPSHOT_TESTS)" not in source and "== sorted((*SNAPSHOT_GATES" not in source
    assert "set(SNAPSHOT_TESTS) <= set(test_files_failed)" in source
    assert "set(SNAPSHOT_GATES) <= set(targets_failed)" in source


# --- reading pytest's summary -------------------------------------------------------------------------


def test_failed_and_errored_tests_are_read_from_the_short_summary_and_nothing_else() -> None:
    log = "\n".join(
        [
            "tests/test_a.py::test_one PASSED",
            "FAILED tests/test_a.py::test_two - AssertionError: no",
            "FAILED tests/test_b.py::test_p[<lambda>-plan `x` is not what this checkout derives]",
            "ERROR tests/test_c.py - ImportError: no module",
            "ERROR tests/sub/test_d.py::test_fixture - RuntimeError",
            "  FAILED tests/test_indented.py::test_not_a_summary_line",
        ]
    )
    files, ids = hwf.failed_tests(log)
    assert files == ["tests/sub/test_d.py", "tests/test_a.py", "tests/test_b.py", "tests/test_c.py"]
    assert ids == ["tests/sub/test_d.py::test_fixture", "tests/test_a.py::test_two", "tests/test_b.py::test_p[<lambda>-plan", "tests/test_c.py"]
    assert hwf.failed_tests("9 passed in 1.00s") == ([], [])
    # The rule before D171 read `FAILED` lines only: a file that could not be collected was not a failure.
    assert hwf.failed_tests("ERROR tests/test_c.py - ImportError: no module") == (["tests/test_c.py"], ["tests/test_c.py"])


def test_pytest_counts_are_read_from_the_long_and_the_quiet_summary_line() -> None:
    assert hwf._pytest_counts("===== 10 failed, 1889 passed, 12 skipped in 1500.11s (0:25:00) =====\n") == ["10 failed, 1889 passed, 12 skipped"]
    assert hwf._pytest_counts("....\n32 passed, 1 skipped in 40.61s\n") == ["32 passed, 1 skipped"]
    assert hwf._pytest_counts("1 failed, 2 passed in 220.99s (0:03:40)\n") == ["1 failed, 2 passed"]


# --- the restatement, on this repository's committed snapshots -----------------------------------------

_STATS = hwf.SPACE_STATS
_STAGED = "data/stats.json"
# Reads the two snapshots without this repository's code: the availability entry, the plan's
# staged entry, the digest over every staged file's checksum line, and the rendered page.
_CHECK = """import hashlib, json, subprocess, sys
body = open("space/public/data/stats.json", "rb").read()
sha = hashlib.sha256(body).hexdigest()
oid = subprocess.run(["git", "hash-object", "space/public/data/stats.json"], capture_output=True, text=True).stdout.strip()
a = json.load(open("docs/AVAILABILITY.json"))["hub"]["space"]["files"]["data/stats.json"]
plan = json.load(open("docs/HF-PUBLISH-PLAN.json"))
p = plan["targets"]["space"]["staged"]["data/stats.json"]
lines = "".join(f"{m['sha256']}  {n}/{k}\\n" for n in sorted(plan["targets"]) for k, m in sorted(plan["targets"][n]["staged"].items()))
package = "sha256:" + hashlib.sha256(lines.encode()).hexdigest()
page = open("docs/HF-PUBLISH-PLAN.md").read()
problems = []
if a["repo_sha256"] != sha:
    problems.append("docs/AVAILABILITY.json compared `space/public/data/stats.json` (Hub space `data/stats.json`) as it was; the file has changed since")
if p != {"git_oid": oid, "sha256": sha, "size": len(body)}:
    problems.append("docs/HF-PUBLISH-PLAN.json staged Space `data/stats.json`; `space/public/data/stats.json` has changed since")
if plan["package_digest"] != package:
    problems.append("docs/HF-PUBLISH-PLAN.json: package_digest is not the digest of its staged files")
if sha not in page or package not in page:
    problems.append("docs/HF-PUBLISH-PLAN.md is not the rendering of the .json")
for problem in problems:
    print("  " + problem, file=sys.stderr)
sys.exit(1 if problems else 0)
"""
_HOLDER = "import subprocess, sys\n\n\ndef test_snapshots_describe_the_tree():\n    assert subprocess.run([sys.executable, 'scripts/snapshot_freshness.py']).returncode == 0\n"
_OTHER = "def test_flag():\n    assert open('flag.txt').read() == 'ok'\n"
_PASSES = "def test_passes():\n    assert True\n"
_MAKEFILE = "check-snap:\n\tpython3 scripts/snapshot_freshness.py\n\ncheck-flag:\n\tgrep -qx ok flag.txt\n"


def _run(root: Path, *argv: str) -> str:
    return subprocess.run(list(argv), cwd=root, capture_output=True, text=True, check=True).stdout.strip()


def _put(root: Path, name: str, text: str) -> None:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text)


def _fresh(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "scripts/snapshot_freshness.py"], cwd=root, capture_output=True, text=True, check=False)


def _snapshots(root: Path) -> dict[str, str]:
    return {name: (root / name).read_text() for name in sf.SNAPSHOT_FILES}


@pytest.fixture
def scratch(tmp_path: Path) -> Path:
    """A repository whose first commit holds this repository's two snapshots, restated to its
    own `stats.json`, and whose second commit changes that file: the state the rehearsal's
    scratch clone is in after the removal is committed."""
    root = tmp_path / "work"
    root.mkdir()
    _run(root, "git", "init", "-q", "-b", "main")
    for key, value in (("user.name", "t"), ("user.email", "t@example.invalid"), ("commit.gpgsign", "false")):
        _run(root, "git", "config", key, value)
    for name in sf.SNAPSHOT_FILES:
        _put(root, name, (_REPO / name).read_text())
    _put(root, _STATS, '{"n_decisions": 9}\n')
    _put(root, "scripts/snapshot_freshness.py", _CHECK)
    _put(root, "tests/test_holder.py", _HOLDER)
    _put(root, "tests/test_other.py", _OTHER)
    _put(root, "tests/test_passes.py", _PASSES)
    _put(root, "Makefile", _MAKEFILE)
    _put(root, "flag.txt", "ok")
    _put(root, ".gitignore", "__pycache__/\n")
    hwf.restate_snapshots(root, [_STATS])
    assert _fresh(root).returncode == 0, "the stand-in check does not accept the restatement"
    _run(root, "git", "add", "-A")
    _run(root, "git", "commit", "-q", "-m", "snapshots describe the tree")
    return root


def _second_commit(root: Path, *, break_flag: bool = False) -> None:
    _put(root, _STATS, '{"n_decisions": 10}\n')  # one byte longer: the size moves with the digest
    if break_flag:
        _put(root, "flag.txt", "broken")
    _run(root, "git", "add", "-A")
    _run(root, "git", "commit", "-q", "-m", "the removal")


def _env() -> dict[str, str]:
    return {**os.environ, "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}"}


def test_the_restatement_moves_the_record_of_the_stale_file_and_what_is_derived_from_it_and_nothing_else(scratch: Path) -> None:
    before = {name: json.loads((scratch / name).read_text()) for name in (sf.AVAILABILITY, sf.PLAN)}
    _second_commit(scratch)
    assert _fresh(scratch).returncode == 1
    assert hwf.restate_snapshots(scratch, [_STATS]) == {sf.AVAILABILITY: [_STATS], sf.PLAN: [_STATS]}
    body = (scratch / _STATS).read_bytes()
    sha = hashlib.sha256(body).hexdigest()
    snap, plan = (json.loads((scratch / name).read_text()) for name in (sf.AVAILABILITY, sf.PLAN))
    assert snap["hub"]["space"]["files"][_STAGED]["repo_sha256"] == sha
    assert plan["targets"]["space"]["staged"][_STAGED] == {"git_oid": _run(scratch, "git", "hash-object", _STATS), "sha256": sha, "size": len(body)}
    assert plan["package_digest"] == hf_publish.package_digest(plan) != before[sf.PLAN]["package_digest"]
    assert (scratch / sf.PLAN).read_text() == hf_publish.plan_text(plan)
    assert (scratch / "docs/HF-PUBLISH-PLAN.md").read_text() == hf_publish.render(plan)
    # Nothing else: put the three restated values back and the documents are the ones before.
    snap["hub"]["space"]["files"][_STAGED]["repo_sha256"] = before[sf.AVAILABILITY]["hub"]["space"]["files"][_STAGED]["repo_sha256"]
    plan["targets"]["space"]["staged"][_STAGED] = before[sf.PLAN]["targets"]["space"]["staged"][_STAGED]
    plan["package_digest"] = before[sf.PLAN]["package_digest"]
    assert snap == before[sf.AVAILABILITY] and plan == before[sf.PLAN]
    # The far side is as observed: the commit, the time and the Hub's file listing.
    for key in ("observed_at", "built_from_commit", "commits"):
        assert json.loads((scratch / sf.PLAN).read_text())[key] == before[sf.PLAN][key]
    assert _fresh(scratch).returncode == 0
    # A second restatement finds nothing to do and writes nothing.
    text = _snapshots(scratch)
    assert hwf.restate_snapshots(scratch, [_STATS]) == {sf.AVAILABILITY: [], sf.PLAN: []} and _snapshots(scratch) == text


def test_restating_the_staged_entry_without_the_digest_over_it_leaves_the_plan_refused(scratch: Path) -> None:
    """What the sixth wave's attempt did (digest, blob id and size of the file, wherever the old
    digest stood), and why `check-hf-publish` stayed red: `package_digest` is derived."""
    was = hashlib.sha256((scratch / _STATS).read_bytes()).hexdigest()
    was_oid = _run(scratch, "git", "hash-object", _STATS)
    _second_commit(scratch)
    body = (scratch / _STATS).read_bytes()
    now, now_oid = hashlib.sha256(body).hexdigest(), _run(scratch, "git", "hash-object", _STATS)
    for name in sf.SNAPSHOT_FILES:
        text = (scratch / name).read_text()
        (scratch / name).write_text(text.replace(was, now).replace(was_oid, now_oid).replace('"size": 19', f'"size": {len(body)}'))
    plan = json.loads((scratch / sf.PLAN).read_text())
    assert plan["targets"]["space"]["staged"][_STAGED] == {"git_oid": now_oid, "sha256": now, "size": len(body)}
    # hf_publish.check()'s own condition, and the stand-in check, both refuse the plan.
    assert plan["package_digest"] != hf_publish.package_digest(plan)
    fresh = _fresh(scratch)
    assert fresh.returncode == 1 and fresh.stderr.count("\n") == 2 and "package_digest is not the digest of its staged files" in fresh.stderr
    _run(scratch, "git", "checkout", "--", *sf.SNAPSHOT_FILES)
    hwf.restate_snapshots(scratch, [_STATS])
    assert _fresh(scratch).returncode == 0


def test_a_restatement_that_would_change_a_reading_of_the_hub_is_refused(scratch: Path) -> None:
    snap = json.loads((scratch / sf.AVAILABILITY).read_text())
    entry = snap["hub"]["space"]["files"][_STAGED]
    assert entry["identical"] is False
    _second_commit(scratch)
    # The Hub is recorded as serving exactly the bytes the tree now has, and as not identical.
    entry["hub_sha256"] = hashlib.sha256((scratch / _STATS).read_bytes()).hexdigest()
    (scratch / sf.AVAILABILITY).write_text(json.dumps(snap, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    with pytest.raises(RuntimeError, match="needs a retake"):
        hwf.restate_snapshots(scratch, [_STATS])


@pytest.mark.parametrize("name", [sf.AVAILABILITY, sf.PLAN])
def test_a_snapshot_that_cannot_be_written_back_byte_for_byte_stops_the_restatement(scratch: Path, name: str) -> None:
    (scratch / name).write_text(json.dumps(json.loads((scratch / name).read_text()), indent=4))
    _second_commit(scratch)
    with pytest.raises(RuntimeError, match="not serialised"):
        hwf.restate_snapshots(scratch, [_STATS])


def test_the_committed_snapshots_are_written_the_way_the_restatement_writes_them_back() -> None:
    plan = json.loads((_REPO / sf.PLAN).read_text())
    assert hf_publish.plan_text(plan) == (_REPO / sf.PLAN).read_text()
    assert hf_publish.render(plan) == (_REPO / "docs/HF-PUBLISH-PLAN.md").read_text()
    text = (_REPO / sf.AVAILABILITY).read_text()
    assert json.dumps(json.loads(text), indent=1, sort_keys=True, ensure_ascii=False) + "\n" == text
    # The file the rehearsal's snapshot step names is one both snapshots record, where the restatement looks.
    assert json.loads(text)["hub"]["space"]["files"][_STAGED]["repo_path"] == _STATS
    assert sf._space_source(_REPO, _STAGED) == _REPO / _STATS and _STAGED in plan["targets"]["space"]["staged"]


# --- the counterfactual, run ------------------------------------------------------------------------------


def test_the_counterfactual_cures_a_failure_that_is_the_snapshots_and_restores_the_tree(scratch: Path) -> None:
    _second_commit(scratch)
    before = _snapshots(scratch)
    observed = hwf.snapshot_counterfactual(scratch, [_STATS], ["tests/test_holder.py"], ["check-snap"], _env())
    assert observed["holds"], observed
    assert observed["alone_before_the_restatement"] == {"pytest_exit": 1, "pytest": ["1 failed"], "test_files_failing": ["tests/test_holder.py"]}
    assert observed["records_restated"] == {sf.AVAILABILITY: [_STATS], sf.PLAN: [_STATS]}
    assert observed["files_touched"] == sorted([sf.AVAILABILITY, sf.PLAN, "docs/HF-PUBLISH-PLAN.md"])
    assert observed["after_the_restatement"] == {
        "snapshot_freshness_exit": 0, "pytest_exit": 0, "pytest": ["1 passed"], "test_files_failing": [], "make_exit": 0, "targets_failing": [],
    }  # fmt: skip
    assert observed["restored"] and _run(scratch, "git", "status", "--porcelain") == "" and _snapshots(scratch) == before
    # The stand-in gate and file are not the named ones, so only the two floors are unmet.
    assert _failing(hwf.validate_verdict(["check-snap", "test"], ["tests/test_holder.py"], [], observed)) == list(hwf.VERDICT_KEYS[:2])


@pytest.mark.parametrize("addopts", ["tests/test_passes.py", "tests/test_not_in_this_tree.py", "-k nothing_has_this_name"])
def test_the_counterfactuals_reruns_are_of_the_files_given_whatever_pytest_addopts_says(scratch: Path, addopts: str) -> None:
    """A narrowed rehearsal passes its file list to `make test` as `PYTEST_ADDOPTS`, and the
    counterfactual is handed the same environment. Inherited, the variable adds a file to each
    rerun, names one the tree does not have (pytest exits 4 and reports no failing file, so the
    control fails), or deselects the file asked for. The first narrowed run of the real removal
    failed on the second of these, in this test file's own nested runs."""
    _second_commit(scratch)
    observed = hwf.snapshot_counterfactual(scratch, [_STATS], ["tests/test_holder.py"], ["check-snap"], {**_env(), "PYTEST_ADDOPTS": addopts})
    assert observed["holds"], observed
    assert observed["alone_before_the_restatement"] == {"pytest_exit": 1, "pytest": ["1 failed"], "test_files_failing": ["tests/test_holder.py"]}
    assert observed["after_the_restatement"]["pytest"] == ["1 passed"] and observed["after_the_restatement"]["pytest_exit"] == 0
    assert observed["restored"]


def test_a_narrowed_run_narrows_make_test_through_the_environment_and_the_counterfactual_drops_it() -> None:
    source = (_REPO / "scripts" / "history_waiver_followup.py").read_text()
    # The only place the variable is set is the narrowed `make`; the only place it is read is where it is dropped.
    assert source.count('"PYTEST_ADDOPTS"') == 2
    assert 'run = _sh(work, "make", "-k", *SNAPSHOT_GATES, "test", env={**env, "PYTEST_ADDOPTS": " ".join(sorted(narrow))})' in source
    assert 'alone = {k: v for k, v in env.items() if k != "PYTEST_ADDOPTS"}' in source
    assert source.count("*test_files, env=alone)") == 1 and "*test_files, env=env)" not in source
    # `make test` is `python3 -m pytest` with no path of its own, so files given this way replace `testpaths`.
    assert "\ntest:" in (_REPO / "Makefile").read_text() and "\n\tpython3 -m pytest\n" in (_REPO / "Makefile").read_text()


def test_the_counterfactual_does_not_cure_a_failure_with_another_cause(scratch: Path) -> None:
    _second_commit(scratch, break_flag=True)
    observed = hwf.snapshot_counterfactual(scratch, [_STATS], ["tests/test_holder.py", "tests/test_other.py"], ["check-flag", "check-snap"], _env())
    assert not observed["holds"]
    after = observed["after_the_restatement"]
    assert after["snapshot_freshness_exit"] == 0  # the snapshots were cured; the other failure was not
    assert after["test_files_failing"] == ["tests/test_other.py"] and after["pytest"] == ["1 failed, 1 passed"]
    assert after["targets_failing"] == ["check-flag"]
    assert observed["restored"] and _run(scratch, "git", "status", "--porcelain") == ""


def test_a_failure_that_does_not_happen_when_the_file_is_run_alone_is_not_the_snapshots(scratch: Path) -> None:
    """The control. `tests/test_passes.py` stands for a file that failed inside the whole suite
    and passes alone: after the restatement everything passes, and that shows nothing about it."""
    _second_commit(scratch)
    observed = hwf.snapshot_counterfactual(scratch, [_STATS], ["tests/test_holder.py", "tests/test_passes.py"], ["check-snap"], _env())
    assert observed["after_the_restatement"]["pytest_exit"] == 0 and observed["after_the_restatement"]["test_files_failing"] == []
    assert observed["alone_before_the_restatement"]["test_files_failing"] == ["tests/test_holder.py"]
    assert not observed["holds"]


def test_the_counterfactual_holds_nothing_when_no_file_was_named_or_nothing_was_rerun(scratch: Path) -> None:
    _second_commit(scratch)
    assert not hwf.snapshot_counterfactual(scratch, [], ["tests/test_holder.py"], ["check-snap"], _env())["holds"]
    assert not hwf.snapshot_counterfactual(scratch, [_STATS], [], ["check-snap"], _env())["holds"]
    assert not hwf.snapshot_counterfactual(scratch, [_STATS], ["tests/test_holder.py"], [], _env())["holds"]
    assert _run(scratch, "git", "status", "--porcelain") == ""


def test_a_restatement_that_stops_leaves_the_scratch_tree_as_committed(scratch: Path) -> None:
    (scratch / sf.PLAN).write_text(json.dumps(json.loads((scratch / sf.PLAN).read_text()), indent=4))
    _run(scratch, "git", "commit", "-q", "-am", "another serialisation")
    _second_commit(scratch)
    with pytest.raises(RuntimeError, match="not serialised"):  # after the availability snapshot was written
        hwf.snapshot_counterfactual(scratch, [_STATS], ["tests/test_holder.py"], ["check-snap"], _env())
    assert _run(scratch, "git", "status", "--porcelain") == ""


# --- the committed record is held to the rule ----------------------------------------------------------


def _checked(tmp_path: Path, rehearsal: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    hwf.write(tmp_path, {"schema": 1, "clone": None, "github": None, "removal_rehearsal": rehearsal})
    capsys.readouterr()
    code = hwf.check(tmp_path)
    return code, capsys.readouterr().err


def test_a_record_decided_by_the_rule_before_d162_is_refused_and_its_page_says_which_rule(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    if not secret_scan.HISTORY_WAIVERS:
        pytest.skip("the waiver is removed: the record is what was observed before it")
    _checkout_for_the_check(tmp_path)
    rehearsal = _rehearsal_record(tmp_path)
    assert _checked(tmp_path, rehearsal, capsys)[0] == 0
    page = (tmp_path / hwf.REPORT_MD).read_text()
    assert "passes once the snapshots' record of that file is restated" in page and "rule before D171" not in page
    # The step as D149's rule recorded it: equal to the four named files, no counterfactual.
    old_rule = copy.deepcopy(rehearsal)
    old_rule["steps"][-1] = {
        "step": hwf.VALIDATE_STEP, "expect": "the only test files with a failure are the four that hold the snapshots", "ok": True,
        "observed": {"exit": 2, "targets_failed": _GATES, "test_files_failed": _FILES, "also_changed": []},
    }  # fmt: skip
    code, err = _checked(tmp_path, old_rule, capsys)
    assert code == 1 and "rule before D171" in err and "waiver-followup-rehearse" in err
    page = (tmp_path / hwf.REPORT_MD).read_text()
    assert "This run is of the rule before D171" in page and "are all that fails" in page
    # `make validate` said to have run, with no such step.
    no_step = copy.deepcopy(rehearsal)
    del no_step["steps"][-1]
    code, err = _checked(tmp_path, no_step, capsys)
    assert code == 1 and "there is no step" in err
    # A rehearsal that did not run it is not asked.
    no_step["validate_ran"] = False
    assert _checked(tmp_path, no_step, capsys)[0] == 0


def test_once_the_waiver_is_removed_a_record_of_the_earlier_rule_is_what_was_observed_and_the_rest_is_still_refused() -> None:
    """The first narrowed run of the real removal showed this: in the scratch clone the waiver is
    gone, the committed record was of D149's rule, and the check refused it there, which no
    restatement cures; so the rehearsal that would replace the record could not hold."""
    earlier = {"validate_ran": True, "steps": [{"step": hwf.VALIDATE_STEP, "ok": True, "observed": {"targets_failed": _GATES, "test_files_failed": _FILES}}]}
    assert len(hwf.validate_step_problems(earlier)) == 1 and "rule before D171" in hwf.validate_step_problems(earlier)[0]
    assert hwf.validate_step_problems(earlier, can_be_retaken=False) == []
    # What does not depend on a retake is refused either way.
    narrowed = {**earlier, "validate_narrowed_to": {"targets": _GATES, "test_files": _FILES}}
    assert "a narrowed run" in hwf.validate_step_problems(narrowed, can_be_retaken=False)[0]
    step = _validate_step()
    step["observed"]["counterfactual"]["after_the_restatement"]["pytest_exit"] = 1
    wrong = {"validate_ran": True, "steps": [step]}
    assert hwf.validate_step_problems(wrong, can_be_retaken=False) == hwf.validate_step_problems(wrong) != []
    source = (_REPO / "scripts" / "history_waiver_followup.py").read_text()
    assert source.count("validate_step_problems(reh, can_be_retaken=bool(waivers))") == 1


def test_a_record_whose_verdict_is_not_what_its_observations_give_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    if not secret_scan.HISTORY_WAIVERS:
        pytest.skip("the waiver is removed: the record is what was observed before it")
    _checkout_for_the_check(tmp_path)
    good = _rehearsal_record(tmp_path)
    assert _checked(tmp_path, good, capsys)[0] == 0

    def spoiled(change: Any) -> tuple[int, str]:
        rehearsal = copy.deepcopy(good)
        change(rehearsal["steps"][-1]["observed"])
        return _checked(tmp_path, rehearsal, capsys)

    # A fifth file with a failure, and a counterfactual that was of four: says "ok", is not.
    code, err = spoiled(lambda o: o["test_files_failed"].append("tests/test_zz_fifth.py"))
    assert code == 1 and f"`{_HOLDS}` does not hold" in err and "not what its recorded observations give" in err
    # A named file that passed.
    code, err = spoiled(lambda o: o.update(test_files_failed=o["test_files_failed"][1:]))
    assert code == 1 and "`every_named_snapshot_test_file_failed` does not hold" in err
    # A failure the restatement left, with `holds` typed over it.
    code, err = spoiled(lambda o: o["counterfactual"]["after_the_restatement"].update(pytest_exit=1, test_files_failing=[_FILES[0]]))
    assert code == 1 and f"`{_HOLDS}` does not hold" in err and "recorded `holds` is not what" in err
    # A file that passed alone before the restatement.
    code, err = spoiled(lambda o: o["counterfactual"]["alone_before_the_restatement"].update(test_files_failing=_FILES[1:]))
    assert code == 1 and f"`{_HOLDS}` does not hold" in err
    # A tracked file written by the run.
    code, err = spoiled(lambda o: o.update(also_changed=["docs/x.md"]))
    assert code == 1 and "`no_tracked_file_written` does not hold" in err
    # A further holder, with a counterfactual of the five that holds: accepted with no list edited.
    five = copy.deepcopy(good)
    five["steps"][-1] = _validate_step(sorted([*_FILES, "tests/test_zz_fifth.py"]))
    assert _checked(tmp_path, five, capsys)[0] == 0


def test_the_rehearsal_asks_the_counterfactual_of_what_failed_and_records_it_under_the_step_the_check_reads() -> None:
    source = (_REPO / "scripts" / "history_waiver_followup.py").read_text()
    assert source.count("snapshot_counterfactual(work, named, tests_failed, other_targets, env)") == 1
    assert source.count("                VALIDATE_STEP,\n") == 1 and '"counterfactual": counterfactual, "verdict": verdict' in source


def test_a_narrowed_run_is_marked_and_is_never_a_record(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    if not secret_scan.HISTORY_WAIVERS:
        pytest.skip("the waiver is removed: the record is what was observed before it")
    _checkout_for_the_check(tmp_path)
    rehearsal = _rehearsal_record(tmp_path)
    rehearsal["validate_narrowed_to"] = {"targets": _GATES, "test_files": _FILES}
    code, err = _checked(tmp_path, rehearsal, capsys)
    assert code == 1 and "a narrowed run" in err
    source = (_REPO / "scripts" / "history_waiver_followup.py").read_text()
    assert 'record["validate_narrowed_to"] = ' in source and source.count("narrow=args.narrow_to") == 1
    # The narrowed branch returns before the committed record is written.
    narrowed = source.split("elif args.narrow_to is not None:")[1].split("        else:\n")[0]
    assert "write(root, report)" not in narrowed and "return 0 if narrowed" in narrowed
    with pytest.raises(SystemExit):
        hwf.main(["rehearse-removal", "--narrow-to"])
    assert hwf.main(["--root", str(tmp_path), "rehearse-removal", "--narrow-to", "tests/x.py"]) == 2  # no --validate, no --out
