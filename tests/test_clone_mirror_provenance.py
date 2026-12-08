"""Clone/mirror provenance hygiene is exact about objects, refs, clones and mirrors.

Wave-18 verifier N2: the shared local bare mirror did not hold the wave-18 integrated branch
while GitHub did. These tests keep the repair operational: inspect a clone without mutating it,
compare exact refs weakly and honestly, and refuse report wording that hides which object the
evidence is about. Nothing here fetches, pushes or rewrites a mirror.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import clone_mirror_provenance as provenance  # noqa: E402

PYTHON = sys.executable
REF = "refs/heads/lane"


def _git(repo: Path, *args: str) -> str:
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
        "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "PATH": "/usr/bin:/bin:/usr/local/bin",
        "HOME": str(repo),
    }
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True, env=env).stdout.strip()


def _git_plain(*args: str) -> None:
    env = {
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "PATH": "/usr/bin:/bin:/usr/local/bin",
    }
    subprocess.run(["git", *args], capture_output=True, text=True, check=True, env=env)


def _commit(repo: Path, text: str) -> str:
    (repo / "f.txt").write_text(text, encoding="utf-8")
    _git(repo, "add", "f.txt")
    _git(repo, "commit", "-q", "-m", text)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def ref_pair(tmp_path: Path) -> dict[str, Any]:
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "lane")
    first = _commit(work, "one")
    mirror = tmp_path / "mirror.git"
    remote = tmp_path / "remote.git"
    _git_plain("clone", "-q", "--bare", str(work), str(mirror))
    _git_plain("clone", "-q", "--bare", str(work), str(remote))
    return {"work": work, "mirror": mirror, "remote": remote, "first": first}


def _inspection(uses_alternates: bool = True) -> dict[str, Any]:
    return {
        "schema": provenance.SCHEMA,
        "git": {"branch": "lane", "upstream": {"merge_ref": "refs/heads/lane"}},
        "object_store": {
            "alternates": [{"path": "/mirror/objects"}] if uses_alternates else [],
            "uses_shared_alternates": uses_alternates,
        },
    }


def test_identical_refs_compare_same(ref_pair: dict[str, Any]) -> None:
    record = provenance.compare_refs(ref_pair["work"], str(ref_pair["mirror"]), str(ref_pair["remote"]), [REF])
    assert record["all_same"] is True
    assert record["refs"][REF]["state"] == "same"
    assert record["refs"][REF]["mirror"] == ref_pair["first"]
    assert record["refs"][REF]["remote"] == ref_pair["first"]
    assert "stale" not in record["evidence_boundary"]


def test_different_refs_are_different_not_stale_or_ahead(ref_pair: dict[str, Any]) -> None:
    second = _commit(ref_pair["work"], "two")
    _git(ref_pair["work"], "push", "-q", str(ref_pair["remote"]), f"refs/heads/lane:refs/heads/lane")
    record = provenance.compare_refs(ref_pair["work"], str(ref_pair["mirror"]), str(ref_pair["remote"]), [REF])
    row = record["refs"][REF]
    assert record["all_same"] is False
    assert row == {"mirror": ref_pair["first"], "remote": second, "state": "different"}
    assert "ahead" not in row["state"] and "stale" not in row["state"]


def test_missing_refs_are_exact_states(ref_pair: dict[str, Any]) -> None:
    record = provenance.compare_refs(ref_pair["work"], str(ref_pair["mirror"]), str(ref_pair["remote"]), ["refs/heads/absent"])
    assert record["refs"]["refs/heads/absent"]["state"] == "missing_in_both"
    _git(ref_pair["work"], "push", "-q", str(ref_pair["remote"]), "refs/heads/lane:refs/heads/only-remote")
    record = provenance.compare_refs(ref_pair["work"], str(ref_pair["mirror"]), str(ref_pair["remote"]), ["refs/heads/only-remote"])
    assert record["refs"]["refs/heads/only-remote"]["state"] == "missing_in_mirror"


def test_compare_requires_at_least_one_ref(ref_pair: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        provenance.compare_refs(ref_pair["work"], str(ref_pair["mirror"]), str(ref_pair["remote"]), [])


def test_remote_names_are_resolved_and_url_userinfo_is_redacted(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "lane")
    _commit(work, "one")
    _git(work, "config", "remote.origin.url", "https://user@example.invalid/repo.git")
    assert provenance._resolved_target(work, "origin") == "https://example.invalid/repo.git"


def test_inspect_reports_shared_object_alternates_as_a_boundary(tmp_path: Path) -> None:
    base = tmp_path / "base.git"
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "lane")
    _commit(work, "one")
    _git_plain("clone", "-q", "--bare", str(work), str(base))
    clone = tmp_path / "clone"
    _git_plain("clone", "-q", "--shared", str(base), str(clone))
    record = provenance.inspect_clone(clone)
    assert record["object_store"]["uses_shared_alternates"] is True
    assert record["object_store"]["alternates"][0]["exists"] is True
    codes = {row["code"]: row for row in record["hygiene_findings"]}
    assert codes["shared_object_alternates"]["severity"] == "boundary"
    assert codes["remote_is_local_path"]["severity"] == "error"


def test_malformed_or_duplicated_alternates_are_errors_not_environmental_excuses(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "lane")
    _commit(work, "one")
    _git(work, "config", "remote.origin.url", "https://example.invalid/repo.git")
    info = work / ".git" / "objects" / "info"
    info.mkdir(parents=True, exist_ok=True)
    not_directory = tmp_path / "not-directory"
    not_directory.write_text("not an object store", encoding="utf-8")
    alternates = info / "alternates"
    alternates.write_text(f"{not_directory}\n{not_directory}\n", encoding="utf-8")
    record = provenance.inspect_clone(work)
    errors = {row["code"] for row in record["hygiene_findings"] if row["severity"] == "error"}
    assert "object_alternate_not_directory" in errors
    assert "object_alternate_duplicate" in errors


def test_require_self_contained_turns_shared_alternates_into_an_explicit_error(tmp_path: Path) -> None:
    base = tmp_path / "base.git"
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "lane")
    _commit(work, "one")
    _git_plain("clone", "-q", "--bare", str(work), str(base))
    clone = tmp_path / "clone"
    _git_plain("clone", "-q", "--shared", str(base), str(clone))
    _git(clone, "remote", "set-url", "origin", "https://example.invalid/repo.git")

    ordinary = provenance.inspect_clone(clone)
    assert "shared_object_alternates_refused" not in {row["code"] for row in ordinary["hygiene_findings"]}
    strict = provenance.inspect_clone(clone, require_self_contained=True)
    strict_errors = {row["code"]: row for row in strict["hygiene_findings"] if row["severity"] == "error"}
    assert strict_errors["shared_object_alternates_refused"]["severity"] == "error"
    assert "alternates-free verifier clone" in strict_errors["shared_object_alternates_refused"]["message"]

    cli = subprocess.run(
        [PYTHON, str(_REPO / "scripts" / "clone_mirror_provenance.py"), "--root", str(clone), "--check", "--require-self-contained"],
        capture_output=True,
        text=True,
    )
    assert cli.returncode == 1
    assert "shared_object_alternates_refused" in cli.stdout


def test_inspect_refuses_an_upstream_that_names_another_branch(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "lane")
    _commit(work, "one")
    _git(work, "config", "branch.lane.remote", "origin")
    _git(work, "config", "branch.lane.merge", "refs/heads/base")
    _git(work, "config", "remote.origin.url", "https://example.invalid/repo.git")
    record = provenance.inspect_clone(work)
    errors = {row["code"] for row in record["hygiene_findings"] if row["severity"] == "error"}
    assert "upstream_names_another_branch" in errors


def test_inspect_has_no_error_when_upstream_and_remote_are_explicitly_nonlocal(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "lane")
    _commit(work, "one")
    _git(work, "config", "branch.lane.remote", "origin")
    _git(work, "config", "branch.lane.merge", "refs/heads/lane")
    _git(work, "config", "remote.origin.url", "https://example.invalid/repo.git")
    record = provenance.inspect_clone(work)
    assert [row for row in record["hygiene_findings"] if row["severity"] == "error"] == []


def test_the_wave18_ambiguous_local_remote_sentence_is_refused() -> None:
    problems = provenance.mirror_wording_problems(provenance.WAVE18_AMBIGUOUS_LOCAL_REMOTE, _inspection())
    assert any("ambiguous provenance" in problem for problem in problems)


def test_exact_per_ref_comparison_wording_passes() -> None:
    text = (
        "In this worktree clone, branch `lane` resolved to `abcdef1`; `git ls-remote` compared `refs/heads/lane` "
        "at the same object `abcdef1` in the bare mirror and the GitHub remote."
    )
    assert provenance.mirror_wording_problems(text, _inspection()) == []


def test_vague_mirror_currency_and_authority_are_refused() -> None:
    for text in ("The local mirror is current.", "The bare mirror is the source of truth."):
        assert provenance.mirror_wording_problems(text, _inspection()), text


def test_exact_mirror_currency_evidence_can_pass() -> None:
    text = (
        "The mirror was current for `refs/heads/lane` only in this narrow per-ref sense: `git ls-remote` compared "
        "`refs/heads/lane`, the mirror and GitHub remote both returned `abcdef1234567`, so those exact refs were the same at that observation."
    )
    assert not any("mirror currency" in p for p in provenance.mirror_wording_problems(text, _inspection()))


def test_exact_missing_mirror_evidence_can_pass() -> None:
    text = (
        "`git ls-remote` compared `refs/heads/lane`: the mirror was missing that ref while the GitHub remote "
        "returned `abcdef1234567`, so the mirror state was missing_in_mirror at that observation."
    )
    assert not any("mirror currency" in p for p in provenance.mirror_wording_problems(text, _inspection()))


def test_objects_do_not_imply_refs() -> None:
    text = "The shared objects therefore mean the mirror has the branch."
    assert any("objects do not imply" in p for p in provenance.mirror_wording_problems(text, _inspection()))


def test_a_self_contained_claim_is_contradicted_by_alternates() -> None:
    text = "This clone is independent and self-contained."
    assert any("alternates" in p for p in provenance.mirror_wording_problems(text, _inspection(True)))
    assert provenance.mirror_wording_problems(text, _inspection(False)) == []


def test_negated_or_critical_mirror_words_are_not_assertions() -> None:
    text = "The verifier criticised the phrase `local and remote`; the mirror is not the source of truth."
    assert provenance.mirror_wording_problems(text, _inspection()) == []


def test_the_control_does_not_mutate_the_inspection() -> None:
    inspection = _inspection()
    before = copy.deepcopy(inspection)
    provenance.mirror_wording_problems(provenance.WAVE18_AMBIGUOUS_LOCAL_REMOTE, inspection)
    assert inspection == before


def test_the_self_test_passes() -> None:
    assert provenance.self_test() == []


def test_the_cli_inspect_and_check_are_read_only(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "lane")
    _commit(work, "one")
    result = subprocess.run(
        [PYTHON, str(_REPO / "scripts" / "clone_mirror_provenance.py"), "--root", str(work), "--inspect"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    record = json.loads(result.stdout)
    assert record["schema"] == provenance.SCHEMA
    before = _git(work, "rev-parse", "HEAD")
    result = subprocess.run(
        [PYTHON, str(_REPO / "scripts" / "clone_mirror_provenance.py"), "--root", str(work), "--check"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert _git(work, "rev-parse", "HEAD") == before


def test_the_cli_compare_exit_distinguishes_same_and_different(ref_pair: dict[str, Any]) -> None:
    cmd = [
        PYTHON,
        str(_REPO / "scripts" / "clone_mirror_provenance.py"),
        "--root",
        str(ref_pair["work"]),
        "--compare",
        "--mirror",
        str(ref_pair["mirror"]),
        "--remote",
        str(ref_pair["remote"]),
        "--ref",
        REF,
    ]
    same = subprocess.run(cmd, capture_output=True, text=True)
    assert same.returncode == 0
    _commit(ref_pair["work"], "two")
    _git(ref_pair["work"], "push", "-q", str(ref_pair["remote"]), "refs/heads/lane:refs/heads/lane")
    different = subprocess.run(cmd, capture_output=True, text=True)
    assert different.returncode == 1
    assert json.loads(different.stdout)["refs"][REF]["state"] == "different"


def test_the_make_target_is_discoverable_but_not_part_of_validate() -> None:
    makefile = (_REPO / "Makefile").read_text(encoding="utf-8")
    assert "clone-mirror-provenance:" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate: "))
    assert "clone-mirror-provenance" not in validate


def test_the_cli_lint_exit_codes(tmp_path: Path) -> None:
    bad = tmp_path / "bad.md"
    bad.write_text(provenance.WAVE18_AMBIGUOUS_LOCAL_REMOTE, encoding="utf-8")
    result = subprocess.run(
        [PYTHON, str(_REPO / "scripts" / "clone_mirror_provenance.py"), "--root", str(_REPO), "--lint-report", str(bad)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    good = tmp_path / "good.md"
    good.write_text("This report makes no clone or mirror provenance claim.\n", encoding="utf-8")
    result = subprocess.run(
        [PYTHON, str(_REPO / "scripts" / "clone_mirror_provenance.py"), "--root", str(_REPO), "--lint-report", str(good)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
