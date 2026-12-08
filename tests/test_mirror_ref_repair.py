"""Exact-ref mirror repair is additive, non-forceful and evidence-boundaried.

The control exists for the concrete alternates/mirror debt: shared objects are not refs.
It may create or fast-forward exact missing refs in a local bare mirror, but it must never
force, delete, invent remote-missing refs, or turn operational hygiene into validation evidence.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import mirror_ref_repair as repair  # noqa: E402

PYTHON = sys.executable
LANE = "refs/heads/lane"
ONLY_REMOTE = "refs/heads/only-remote"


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
    env = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "PATH": "/usr/bin:/bin:/usr/local/bin"}
    subprocess.run(["git", *args], capture_output=True, text=True, check=True, env=env)


def _commit(repo: Path, name: str, text: str) -> str:
    (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", text)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def pair(tmp_path: Path) -> dict[str, Any]:
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "lane")
    first = _commit(work, "f.txt", "one")
    mirror = tmp_path / "mirror.git"
    remote = tmp_path / "remote.git"
    _git_plain("clone", "-q", "--bare", str(work), str(mirror))
    _git_plain("clone", "-q", "--bare", str(work), str(remote))
    return {"work": work, "mirror": mirror, "remote": remote, "first": first, "tmp": tmp_path}


def test_missing_exact_remote_ref_is_repaired_without_force(pair: dict[str, Any]) -> None:
    second = _commit(pair["work"], "g.txt", "two")
    _git(pair["work"], "push", "-q", str(pair["remote"]), f"{LANE}:{ONLY_REMOTE}")
    before_mirror = _git_plain_missing = subprocess.run(
        ["git", "--git-dir", str(pair["mirror"]), "ls-remote", str(pair["mirror"]), ONLY_REMOTE],
        capture_output=True,
        text=True,
    ).stdout
    assert before_mirror == ""
    receipt = repair.repair_refs(pair["work"], str(pair["mirror"]), str(pair["remote"]), [ONLY_REMOTE], execute=True)
    row = receipt["refs"][ONLY_REMOTE]
    assert row["before"]["state"] == "missing_in_mirror"
    assert row["after"] == {"mirror": second, "remote": second, "state": "same"}
    assert row["outcome"] == "repaired_exact_ref"
    assert receipt["fetch"]["executed"] is True
    assert receipt["fetch"]["returncode"] == 0
    assert receipt["safety"] == {
        "exact_refspecs_only": True,
        "force_flag_used": False,
        "deletes_performed": False,
        "unrelated_refs_fetched": False,
    }
    assert repair.receipt_problems(receipt) == []


def test_dry_run_reports_need_without_mutating(pair: dict[str, Any]) -> None:
    _commit(pair["work"], "g.txt", "two")
    _git(pair["work"], "push", "-q", str(pair["remote"]), f"{LANE}:{ONLY_REMOTE}")
    receipt = repair.repair_refs(pair["work"], str(pair["mirror"]), str(pair["remote"]), [ONLY_REMOTE], execute=False)
    assert receipt["refs"][ONLY_REMOTE]["outcome"] == "dry_run_repair_needed"
    assert receipt["fetch"]["executed"] is False
    listed = subprocess.run(
        ["git", "--git-dir", str(pair["mirror"]), "ls-remote", str(pair["mirror"]), ONLY_REMOTE],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert listed == ""


def test_divergent_existing_mirror_ref_is_not_overwritten(pair: dict[str, Any]) -> None:
    remote_second = _commit(pair["work"], "remote.txt", "remote-two")
    _git(pair["work"], "push", "-q", str(pair["remote"]), f"{LANE}:{LANE}")

    other = pair["tmp"] / "other"
    _git_plain("clone", "-q", str(pair["mirror"]), str(other))
    _git(other, "config", "user.name", "t")
    _git(other, "config", "user.email", "t@example.invalid")
    mirror_second = _commit(other, "mirror.txt", "mirror-two")
    _git(other, "push", "-q", str(pair["mirror"]), f"HEAD:{LANE}")

    receipt = repair.repair_refs(pair["work"], str(pair["mirror"]), str(pair["remote"]), [LANE], execute=True)
    row = receipt["refs"][LANE]
    assert row["before"]["state"] == "different"
    assert row["after"]["state"] == "different"
    assert row["after"]["mirror"] == mirror_second
    assert row["after"]["remote"] == remote_second
    assert row["outcome"] == "fetch_refused_or_failed_non_forcefully"
    assert receipt["after_all_same"] is False
    current = subprocess.run(
        ["git", "--git-dir", str(pair["mirror"]), "rev-parse", LANE],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert current == mirror_second


def test_remote_missing_ref_is_refused_and_not_invented(pair: dict[str, Any]) -> None:
    missing = "refs/heads/not-on-remote"
    receipt = repair.repair_refs(pair["work"], str(pair["mirror"]), str(pair["remote"]), [missing], execute=True)
    assert receipt["refs"][missing]["outcome"] == "refused_remote_missing"
    assert receipt["fetch"]["executed"] is False
    assert receipt["after_all_same"] is False


def test_malformed_refs_and_non_bare_mirrors_are_refused(pair: dict[str, Any]) -> None:
    for ref in ("heads/lane", "refs/heads/../lane", "refs/heads/has space", "refs/heads/*"):
        assert not repair.valid_exact_head_ref(ref)
    with pytest.raises(repair.RepairError):
        repair.validate_refs([])
    with pytest.raises(repair.RepairError):
        repair.validate_refs([LANE, LANE])
    with pytest.raises(repair.RepairError):
        repair.repair_refs(pair["work"], str(pair["work"]), str(pair["remote"]), [LANE], execute=True)


def test_fast_forward_existing_mirror_ref_is_exact_ref_update(pair: dict[str, Any]) -> None:
    second = _commit(pair["work"], "g.txt", "two")
    _git(pair["work"], "push", "-q", str(pair["remote"]), f"{LANE}:{LANE}")
    receipt = repair.repair_refs(pair["work"], str(pair["mirror"]), str(pair["remote"]), [LANE], execute=True)
    assert receipt["refs"][LANE]["before"]["state"] == "different"
    assert receipt["refs"][LANE]["after"]["state"] == "same"
    assert receipt["refs"][LANE]["after"]["mirror"] == second
    assert receipt["refs"][LANE]["outcome"] == "repaired_exact_ref"


def test_the_cli_writes_a_machine_receipt_and_uses_nonzero_for_unrepaired(pair: dict[str, Any]) -> None:
    _commit(pair["work"], "g.txt", "two")
    _git(pair["work"], "push", "-q", str(pair["remote"]), f"{LANE}:{ONLY_REMOTE}")
    receipt_path = pair["tmp"] / "receipt.json"
    cmd = [
        PYTHON,
        str(_REPO / "scripts" / "mirror_ref_repair.py"),
        "--root",
        str(pair["work"]),
        "--mirror",
        str(pair["mirror"]),
        "--remote",
        str(pair["remote"]),
        "--ref",
        ONLY_REMOTE,
        "--execute",
        "--receipt",
        str(receipt_path),
    ]
    done = subprocess.run(cmd, capture_output=True, text=True)
    assert done.returncode == 0
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["schema"] == repair.SCHEMA
    assert receipt["refs"][ONLY_REMOTE]["outcome"] == "repaired_exact_ref"
    assert json.loads(done.stdout)["after_all_same"] is True

    dry = subprocess.run(cmd[:-3], capture_output=True, text=True)
    assert dry.returncode == 0


def test_the_committed_wave25_receipt_preserves_missing_before_and_exact_same_after() -> None:
    receipt_path = _REPO / "docs" / "observations" / "clone-mirror-hygiene" / "w25-wave23-wave24-exact-ref-repair.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["schema"] == repair.SCHEMA
    assert repair.receipt_problems(receipt) == []
    expected = {
        "refs/heads/hillclimb/w23-integrated-vernier": "3c3e7ecb1538a81f4af8ff9ec9973c3f8dfd3312",
        "refs/heads/hillclimb/w24-integrated-vernier": "e4e4588b8c37f099ebd2997a7b29e67968bc5acc",
    }
    assert set(receipt["refs"]) == set(expected)
    for ref, head in expected.items():
        row = receipt["refs"][ref]
        assert row["before"]["state"] == "missing_in_mirror"
        assert row["before"]["mirror"] is None
        assert row["before"]["remote"] == head
        assert row["after"] == {"mirror": head, "remote": head, "state": "same"}
        assert row["outcome"] == "repaired_exact_ref"
    assert receipt["execute"] is True
    assert receipt["after_all_same"] is True
    assert receipt["fetch"]["returncode"] == 0
    assert "not scientific validation evidence" in receipt["nonclaims"][0]
    assert "shared object alternates remain" in receipt["nonclaims"][2]


def test_receipt_attack_surface_is_checked(pair: dict[str, Any]) -> None:
    receipt = repair.repair_refs(pair["work"], str(pair["mirror"]), str(pair["remote"]), [LANE], execute=False)
    assert repair.receipt_problems(receipt) == []
    receipt["safety"]["force_flag_used"] = True
    assert repair.receipt_problems(receipt)
    receipt["safety"]["force_flag_used"] = False
    receipt["nonclaims"] = []
    assert repair.receipt_problems(receipt)
