"""The rule the waiver rehearsal applies to `make -k validate` (`docs/DECISIONS.md` D151).

D149 added a fourth name to a typed list of test files that were allowed to fail. D151 replaced
the list's role: the names say what must fail, and whether a failure is the snapshots' is
decided by rerunning it with the snapshots' record of the stale file rewritten to the tree.
These tests hold the three properties that decision rests on:

1. a failure the rewrite does not cure fails the rehearsal, in a named file or not;
2. a further file that does hold a snapshot needs no edit to any list;
3. a named file or gate that stops failing fails the rehearsal.

The counterfactual is run for real against a scratch repository with two snapshots, a check
that reads them, a test that holds them and a test that does not.
"""

from __future__ import annotations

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

import history_waiver_followup as hwf  # noqa: E402
import snapshot_freshness  # noqa: E402

_GATES = sorted((*hwf.SNAPSHOT_GATES, "test"))
_FILES = list(hwf.SNAPSHOT_TESTS)
_CURED: dict[str, Any] = {"holds": True}
_NOT_CURED: dict[str, Any] = {"holds": False}


# --- the verdict ------------------------------------------------------------------------------------


def test_the_failures_the_committed_record_observed_pass_the_rule_when_the_rewrite_cures_them() -> None:
    assert all(hwf.validate_verdict(_GATES, _FILES, [], _CURED).values())


def test_a_failure_the_rewrite_does_not_cure_fails_the_rehearsal_even_inside_a_named_file() -> None:
    # Until D151 a second, unrelated failure inside one of the named files was invisible:
    # the comparison was of file names.
    verdict = hwf.validate_verdict(_GATES, _FILES, [], _NOT_CURED)
    assert not verdict["every_failure_passes_once_the_snapshots_describe_the_tree"]
    assert [k for k, ok in verdict.items() if not ok] == ["every_failure_passes_once_the_snapshots_describe_the_tree"]


def test_a_further_failing_file_or_target_is_decided_by_the_rewrite_and_not_by_a_name() -> None:
    more_files, more_targets = sorted([*_FILES, "tests/test_a_fifth_holder.py"]), sorted([*_GATES, "check-a-third-gate"])
    assert all(hwf.validate_verdict(more_targets, more_files, [], _CURED).values())
    assert not all(hwf.validate_verdict(more_targets, more_files, [], _NOT_CURED).values())


@pytest.mark.parametrize("missing", hwf.SNAPSHOT_TESTS)
def test_a_named_test_file_that_passes_fails_the_rehearsal(missing: str) -> None:
    verdict = hwf.validate_verdict(_GATES, [f for f in _FILES if f != missing], [], _CURED)
    assert [k for k, ok in verdict.items() if not ok] == ["every_named_snapshot_test_file_failed"]


@pytest.mark.parametrize("missing", _GATES)
def test_a_snapshot_gate_or_the_test_target_that_passes_fails_the_rehearsal(missing: str) -> None:
    verdict = hwf.validate_verdict([t for t in _GATES if t != missing], _FILES, [], _CURED)
    assert [k for k, ok in verdict.items() if not ok] == ["every_snapshot_gate_failed"]


def test_a_written_tracked_file_or_a_counterfactual_that_did_not_run_fails_the_rehearsal() -> None:
    assert not hwf.validate_verdict(_GATES, _FILES, ["docs/x.md"], _CURED)["no_tracked_file_written"]
    assert not hwf.validate_verdict(_GATES, _FILES, [], None)["every_failure_passes_once_the_snapshots_describe_the_tree"]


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


# --- the rewrite --------------------------------------------------------------------------------------


def test_restate_rewrites_the_objects_that_record_the_file_and_no_other() -> None:
    old = {"sha256": "a" * 64, "git_oid": "b" * 40, "size": 10}
    new = {"sha256": "c" * 64, "git_oid": "d" * 40, "size": 11}
    hub = {"git_oid": "b" * 40, "sha256": None, "size": 10}  # the far side: same blob id and size, no digest of ours
    document: dict[str, Any] = {
        "availability": {"files": [{"repo_path": "p", "repo_sha256": "a" * 64, "hub_sha256": "e" * 64, "identical": False}]},
        "plan": {"staged": {"p": {"git_oid": "b" * 40, "sha256": "a" * 64, "size": 10}}, "hub": {"p": dict(hub)}},
        "other": {"sha256": "f" * 64, "size": 10},
    }
    assert hwf._restate(document, old, new) == 2
    assert document["availability"]["files"][0] == {"repo_path": "p", "repo_sha256": "c" * 64, "hub_sha256": "e" * 64, "identical": False}
    assert document["plan"]["staged"]["p"] == new
    assert document["plan"]["hub"]["p"] == hub and document["other"] == {"sha256": "f" * 64, "size": 10}


_STATS = "space/public/data/stats.json"
_CHECK = """import hashlib, json, subprocess, sys
body = open("space/public/data/stats.json", "rb").read()
sha = hashlib.sha256(body).hexdigest()
oid = subprocess.run(["git", "hash-object", "space/public/data/stats.json"], capture_output=True, text=True).stdout.strip()
a = json.load(open("docs/AVAILABILITY.json"))["files"]["data/stats.json"]
p = json.load(open("docs/HF-PUBLISH-PLAN.json"))["staged"]["data/stats.json"]
ok = a["repo_sha256"] == sha and p == {"git_oid": oid, "sha256": sha, "size": len(body)}
ok = ok and sha in open("docs/AVAILABILITY.md").read() and sha in open("docs/HF-PUBLISH-PLAN.md").read()
if not ok:
    print("  docs/AVAILABILITY.json compared `space/public/data/stats.json` as it was; the file has changed since")
sys.exit(0 if ok else 1)
"""
_HOLDER = "import subprocess, sys\n\n\ndef test_snapshots_describe_the_tree():\n    assert subprocess.run([sys.executable, 'scripts/snapshot_freshness.py']).returncode == 0\n"
_OTHER = "def test_flag():\n    assert open('flag.txt').read() == 'ok'\n"
_MAKEFILE = "check-snap:\n\tpython3 scripts/snapshot_freshness.py\n\ncheck-flag:\n\tgrep -qx ok flag.txt\n"


def _run(root: Path, *argv: str) -> str:
    return subprocess.run(list(argv), cwd=root, capture_output=True, text=True, check=True).stdout.strip()


def _put(root: Path, name: str, text: str) -> None:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text)


def _dump(value: Any) -> str:
    return json.dumps(value, indent=1, sort_keys=True) + "\n"


@pytest.fixture
def scratch(tmp_path: Path) -> Path:
    """A repository whose first commit has snapshots that describe it and whose second commit
    changes the one file they hash: the state the rehearsal's scratch clone is in after the
    removal is committed."""
    root = tmp_path / "work"
    root.mkdir()
    _run(root, "git", "init", "-q", "-b", "main")
    for key, value in (("user.name", "t"), ("user.email", "t@example.invalid"), ("commit.gpgsign", "false")):
        _run(root, "git", "config", key, value)
    _put(root, _STATS, '{"n_decisions": 9}\n')
    body = (root / _STATS).read_bytes()
    sha, oid = hashlib.sha256(body).hexdigest(), _run(root, "git", "hash-object", _STATS)
    _put(root, "docs/AVAILABILITY.json", _dump({"files": {"data/stats.json": {"hub_sha256": "0" * 64, "repo_path": _STATS, "repo_sha256": sha}}}))
    _put(root, "docs/AVAILABILITY.md", f"| `data/stats.json` | `{sha}` | no |\n")
    plan = {"hub": {"data/stats.json": {"git_oid": "1" * 40, "sha256": None, "size": 3}}, "staged": {"data/stats.json": {"git_oid": oid, "sha256": sha, "size": len(body)}}}
    _put(root, "docs/HF-PUBLISH-PLAN.json", _dump(plan))
    _put(root, "docs/HF-PUBLISH-PLAN.md", f"| `data/stats.json` | {len(body)} | `{sha}` | update |\n")
    _put(root, "scripts/snapshot_freshness.py", _CHECK)
    _put(root, "tests/test_holder.py", _HOLDER)
    _put(root, "tests/test_other.py", _OTHER)
    _put(root, "Makefile", _MAKEFILE)
    _put(root, "flag.txt", "ok")
    _put(root, ".gitignore", "__pycache__/\n")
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


def test_the_rewrite_cures_a_failure_that_is_the_snapshots_and_restores_the_tree(scratch: Path) -> None:
    _second_commit(scratch)
    assert subprocess.run([sys.executable, "scripts/snapshot_freshness.py"], cwd=scratch, capture_output=True, check=False).returncode == 1
    before = {name: (scratch / name).read_text() for name in snapshot_freshness.SNAPSHOT_FILES}
    observed = hwf.snapshot_counterfactual(scratch, [_STATS], ["tests/test_holder.py"], ["check-snap"], _env())
    assert observed["holds"], observed
    assert observed["records_rewritten"] == dict.fromkeys(snapshot_freshness.SNAPSHOT_FILES, 1)
    assert observed["files_touched"] == sorted(snapshot_freshness.SNAPSHOT_FILES)
    assert observed["test_files_still_failing"] == [] and observed["targets_still_failing"] == []
    assert observed["restored"] and _run(scratch, "git", "status", "--porcelain") == ""
    assert {name: (scratch / name).read_text() for name in snapshot_freshness.SNAPSHOT_FILES} == before


def test_the_rewrite_does_not_cure_a_failure_with_another_cause(scratch: Path) -> None:
    _second_commit(scratch, break_flag=True)
    observed = hwf.snapshot_counterfactual(scratch, [_STATS], ["tests/test_holder.py", "tests/test_other.py"], ["check-snap", "check-flag"], _env())
    assert not observed["holds"]
    assert observed["snapshot_freshness_exit"] == 0  # the snapshots were cured; the other failure was not
    assert observed["test_files_still_failing"] == ["tests/test_other.py"]
    assert observed["targets_still_failing"] == ["check-flag"]
    assert observed["restored"] and _run(scratch, "git", "status", "--porcelain") == ""


def test_the_rewrite_holds_nothing_when_no_file_was_named_or_nothing_was_rerun(scratch: Path) -> None:
    _second_commit(scratch)
    assert not hwf.snapshot_counterfactual(scratch, [], ["tests/test_holder.py"], ["check-snap"], _env())["holds"]
    assert not hwf.snapshot_counterfactual(scratch, [_STATS], [], ["check-snap"], _env())["holds"]
    assert not hwf.snapshot_counterfactual(scratch, [_STATS], ["tests/test_holder.py"], [], _env())["holds"]
    assert _run(scratch, "git", "status", "--porcelain") == ""


def test_a_snapshot_the_rehearsal_cannot_write_back_byte_for_byte_stops_it(scratch: Path) -> None:
    _put(scratch, "docs/AVAILABILITY.json", json.dumps(json.loads((scratch / "docs/AVAILABILITY.json").read_text()), indent=4))
    _run(scratch, "git", "commit", "-q", "-am", "another serialisation")
    _second_commit(scratch)
    with pytest.raises(RuntimeError, match="not serialised"):
        hwf.snapshot_counterfactual(scratch, [_STATS], ["tests/test_holder.py"], ["check-snap"], _env())


def test_the_committed_snapshots_are_in_a_serialisation_the_rewrite_writes_back() -> None:
    for name in snapshot_freshness.SNAPSHOT_FILES:
        if name.endswith(".json"):
            text = (_REPO / name).read_text()
            assert any(json.dumps(json.loads(text), **style) + "\n" == text for style in hwf._JSON_STYLES), name
