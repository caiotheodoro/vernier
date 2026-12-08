"""Hosted validation-log artifacts are observed as served zips, never repaired or invented.

Rule 15 of `scripts/evidence_archive.py`: the archived object is the zip GitHub served, the
canonical v2 log inside it is parsed in memory, and every cross-check that fails refuses the
observation before anything is written. These tests use synthetic zips and a fake API; the one
network observation committed in this repository is checked against the same offline rule.
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import evidence_archive as ea  # noqa: E402

# Rule 11 intentionally reads the branch a hosted workflow is for. These repositories are synthetic
# fixtures of the artifact rule, not that workflow's tree, so the archive tests' isolation fixture
# keeps the hosted variables out of them (the same failure shape as run 46926212125).
from tests.test_evidence_archive import _no_branch_from_the_workflow  # noqa: E402, F401

RUN = 46000000001
HEAD = "a" * 40
ARTIFACT_ID = 99123
NOW = "2026-01-01T00:00:00Z"


def canonical_log(head: str = HEAD, *, rc: int = 2, worktree: str = "clean", command: str = "make validate") -> bytes:
    return (
        f"validation-log-v2 start=2026-01-01T00:00:00Z head={head} python=Python 3.11.18 "
        f"python_executable=/opt/hostedtoolcache/Python/3.11.18/x64/bin/python cwd=/home/runner/work/vernier/vernier "
        f"worktree={worktree} command={command}\n"
        "pytest output\n"
        f"validation-log-v2 rc={rc} end=2026-01-01T00:00:01Z\n"
    ).encode()


def zip_bytes(payload: bytes | None = None, *, extra: bool = False, member: str = "validate.log") -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member, canonical_log() if payload is None else payload)
        if extra:
            archive.writestr("smuggled.txt", b"not part of the artifact\n")
    return out.getvalue()


def artifact_meta(data: bytes) -> dict[str, Any]:
    return {
        "id": ARTIFACT_ID,
        "name": f"validation-log-{HEAD}",
        "size_in_bytes": len(data),
        "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
        "expired": False,
        "created_at": NOW,
        "expires_at": "2026-02-01T00:00:00Z",
    }


def fake_get_for(data: bytes) -> Any:
    meta = artifact_meta(data)
    run = {"id": RUN, "head_sha": HEAD, "head_branch": "integrated", "status": "completed", "conclusion": "failure"}
    jobs = {"jobs": [{"id": 1, "name": "validate", "conclusion": "failure", "steps": [{"name": ea.VALIDATE_STEP_NAME, "conclusion": "failure"}]}]}

    def get(url: str, *, raw: bool = False) -> tuple[int, Any]:
        if url.endswith(f"/actions/runs/{RUN}"):
            return 200, run
        if url.endswith(f"/actions/runs/{RUN}/artifacts?per_page=100"):
            return 200, {"artifacts": [meta]}
        if url.endswith(f"/actions/runs/{RUN}/jobs?per_page=100"):
            return 200, jobs
        if url.endswith(f"/actions/artifacts/{ARTIFACT_ID}/zip"):
            return 200, data
        if url.endswith(f"/actions/artifacts/{ARTIFACT_ID}"):
            return 200, meta
        raise AssertionError(url)

    return get


def observed(tmp_path: Path, data: bytes | None = None) -> tuple[Path, dict[str, Any], bytes]:
    root = tmp_path / "repo"
    root.mkdir()
    data = zip_bytes() if data is None else data
    rel = ea.observe_validation_log_artifact(root, RUN, now=NOW, get=fake_get_for(data))
    manifest = ea.load_manifest(root)
    entry = next(e for e in manifest["objects"] if e["kind"] == ea.HOSTED_VALIDATION_LOG)
    assert entry["object"] == rel
    return root, entry, data


def test_the_observer_stores_the_served_zip_byte_for_byte_and_parses_only_in_memory(tmp_path: Path) -> None:
    root, entry, data = observed(tmp_path)
    assert (root / entry["object"]).read_bytes() == data
    assert entry["artifact"] == artifact_meta(data)
    provenance = entry["validation_log"]["provenance"]
    assert provenance["head"] == HEAD and provenance["worktree"] == "clean" and provenance["command"] == "make validate" and provenance["rc"] == "2"
    assert not (root / "validate.log").exists()
    findings, held = ea.hosted_validation_log_errors(root, ea.load_manifest(root))
    assert findings == [] and len(held) == 1
    assert ea.check(root)[0] == []
    assert "## Hosted validation-log artifacts" in (root / ea.INDEX).read_text()


def errors_for(entry: dict[str, Any], data: bytes) -> list[str]:
    return ea.hosted_validation_log_fields_errors(entry, data, {})


def test_negative_controls_catch_tampering_and_inconsistent_provenance(tmp_path: Path) -> None:
    _, entry, data = observed(tmp_path)
    good = copy.deepcopy(entry)

    assert any("exactly one member" in f for f in errors_for(good, zip_bytes(extra=True)))
    assert any("not canonical validation-log-v2" in f for f in errors_for(good, zip_bytes(b"pytest only\n")))
    assert any("validate.log is of head" in f for f in errors_for(good, zip_bytes(canonical_log("b" * 40))))
    assert any("not clean" in f for f in errors_for(good, zip_bytes(canonical_log(worktree="dirty"))))
    assert any("command is" in f for f in errors_for(good, zip_bytes(canonical_log(command="make test"))))

    forged = copy.deepcopy(good)
    forged["artifact"]["digest"] = "sha256:" + "0" * 64
    assert any("API digest is not the SHA-256" in f for f in errors_for(forged, data))
    forged = copy.deepcopy(good)
    forged["validation_log"]["sha256"] = "0" * 64
    assert any("member digest, size or line count" in f for f in errors_for(forged, data))
    forged = copy.deepcopy(good)
    forged["run"]["validate_job"]["step_conclusion"] = "success"
    assert any("validate step is success" in f for f in errors_for(forged, data))
    forged = copy.deepcopy(good)
    forged["run"]["id"] = str(RUN)
    assert any("eleven-digit integer" in f for f in errors_for(forged, data))
    forged = copy.deepcopy(good)
    forged["object"] = forged["object"].removesuffix(".zip") + ".log"
    assert any("ends in .zip" in f for f in errors_for(forged, data))
    forged = copy.deepcopy(good)
    forged["source"]["retrieved_utc"] = "yesterday"
    assert any("retrieval time is not UTC" in f for f in errors_for(forged, data))
    forged = copy.deepcopy(good)
    forged["run"]["head_branch"] = "another-branch"
    assert errors_for(forged, data) == []  # the branch is observation metadata, not derivable from the zip
    forged["unexpected"] = "free text"
    assert any("exactly the fields" in f for f in errors_for(forged, data))


def test_a_served_artifact_that_fails_rule_15_writes_nothing(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    bad = zip_bytes(canonical_log("b" * 40))
    with pytest.raises(SystemExit, match="nothing written"):
        ea.observe_validation_log_artifact(root, RUN, now=NOW, get=fake_get_for(bad))
    assert not (root / ea.MANIFEST).exists()
    assert not (root / ea.OBJECTS).exists()


def test_an_unfinished_run_is_never_an_artifact_observation(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    data = zip_bytes()
    get = fake_get_for(data)

    def unfinished(url: str, *, raw: bool = False) -> tuple[int, Any]:
        if url.endswith(f"/actions/runs/{RUN}"):
            return 200, {"id": RUN, "head_sha": HEAD, "head_branch": "integrated", "status": "in_progress", "conclusion": None}
        raise AssertionError("the artifact listing was read before the run was known finished")

    with pytest.raises(SystemExit, match="not completed"):
        ea.observe_validation_log_artifact(root, RUN, now=NOW, get=unfinished)
    assert not (root / ea.MANIFEST).exists()
    # silence the unused-fixture mistake if this test is edited: the good path still exists
    assert get(f"https://api.github.com/repos/{ea.REPO}/actions/runs/{RUN}")[0] == 200


def test_a_later_run_observation_must_agree_on_stable_fields(tmp_path: Path) -> None:
    root, entry, data = observed(tmp_path)
    run_observation: dict[str, Any] = {
        "run": {"id": RUN, "head_branch": "integrated", "head_sha": HEAD, "status": "completed", "conclusion": "failure"},
        "artifacts": [artifact_meta(data)],
    }
    assert errors_for(entry, data) == []
    observations: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {str(RUN): ({}, run_observation)}
    assert ea.hosted_validation_log_fields_errors(entry, data, observations) == []
    run_observation["artifacts"][0]["digest"] = "sha256:" + "0" * 64
    assert any("artifact digest" in f for f in ea.hosted_validation_log_fields_errors(entry, data, observations))


def test_this_repository_holds_the_real_hosted_validation_log_artifacts_red_not_rewritten() -> None:
    manifest = ea.load_manifest(_REPO)
    entries = [e for e in manifest["objects"] if e.get("kind") == ea.HOSTED_VALIDATION_LOG]
    by_run = {str((e.get("run") or {}).get("id")): e for e in entries}
    # The three wave-sixteen artifacts the test was written against, plus later red-run
    # artifacts accreted under D265/D267, D284, D294, D308 and D314, the completed
    # wave-24 pre-ledger red artifact, and the final wave-25 red artifact harvested
    # byte-for-byte in wave 26 (run 48050750295, the exact wave-25 integrated head):
    # the archive grows by accretion and no entry is
    # rewritten. These artifacts remain red evidence, not validation.
    assert sorted(by_run) == [
        "47569991540",
        "47571117296",
        "47571313754",
        "47645210443",
        "47685294283",
        "47710021766",
        "47716097675",
        "47742503708",
        "47786159957",
        "48016553768",
        "48050750295",
    ]
    expected_heads = {
        "47569991540": "724980b4f708adb4871bfb40861de0d93c1d53af",
        "47571117296": "a88a8b6eeee6230c1fb38cc8cce66f4e9afda2b9",
        "47571313754": "e2aeade1dd323d93c058d0de84d11a562cf87cc1",
        "47645210443": "aabe389e4964d91ab38764eb3cf306085f792b4f",
        "47685294283": "8104946be5b91b0400ca157ff956a7d3e8ae935b",
        "47710021766": "6469fa7840d6bdb78c087f94a07c99e7e6a60634",
        "47716097675": "57f460fb3a802855eb807810be62fdbbe6125ee1",
        "47742503708": "186e405d145f3f3b142ad2335094414f607b0d23",
        "47786159957": "3c3e7ecb1538a81f4af8ff9ec9973c3f8dfd3312",
        "48016553768": "ea24883a2c5fe17b4dea75d368e1c04d4a1830b3",
        "48050750295": "b4f11d827b61c192adc3b5fddb030d969a6268ed",
    }
    expected_zip_digests = {
        "47569991540": "78283fd8cc9ab62d731cccd73ad28c5031a484cce933ff817049ff09a54c63bf",
        "47571117296": "ec1998f5b97b1650830cb685d2c4f9b8e6e8fcd252a80ed336484557f55833ee",
        "47571313754": "2f7c98b49566ccd26aa1c67e76d0d36c62dc3cf26d82bed6cc491d1fcfb41935",
        "47645210443": "394ea144578fd9b4d333c01700e1e3dd493f8f89fbda851cf51e799880030cbd",
        "47685294283": "79a6c860500f903fa910abd12327091e2642fe7ef75e882cfd43f91b844b2e71",
        "47710021766": "41f9a34a681320ec6659819e84276ae60769ee3f811918c63e62628bbdc6b95b",
        "47716097675": "23258519e71f1f2734bbc2d759a9473933d5876a6d031878f487aea10cbf7898",
        "47742503708": "99dcc2275642b6c9b4fba63140662b9be87c5877b5db174019b0c0911c182519",
        "47786159957": "48f6644e560f5c2330375dc26f1e66400f7dae6a57b8e2ed18e34b62c6d035e0",
        "48016553768": "f3ee70ce0c1d49cbae8e1fc2e10fee825e408fcc7a3170765e68d4268bfb2436",
        "48050750295": "4b5c3992ba1b066c3ba56e7c28305fdc94b338a1562f7651c9e2c14942adf30f",
    }
    for run_id, head in expected_heads.items():
        entry = by_run[run_id]
        assert entry["artifact"]["name"] == f"validation-log-{head}"
        assert entry["run"]["conclusion"] == "failure"
        assert entry["validation_log"]["provenance"]["head"] == head
        assert entry["validation_log"]["provenance"]["rc"] == "2"
        assert entry["artifact"]["digest"] == "sha256:" + entry["sha256"]
        assert entry["sha256"] == expected_zip_digests[run_id]
        assert hashlib.sha256((_REPO / entry["object"]).read_bytes()).hexdigest() == expected_zip_digests[run_id]
    findings, held = ea.hosted_validation_log_errors(_REPO, manifest)
    assert findings == [] and len(held) == 11
    index = (_REPO / ea.INDEX).read_text()
    assert "| 47571313754 | `e2aeade1dd32` |" in index and "| 2 | failure |" in index


def test_the_makefile_exposes_the_observation_command_outside_validate() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "evidence-archive-observe-validation-log:" in makefile
    assert "observe-validation-log $(RUN)" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "observe-validation-log" not in validate
