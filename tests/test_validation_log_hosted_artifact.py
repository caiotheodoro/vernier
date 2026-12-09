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
import subprocess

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
    # The original wave-sixteen artifacts and later accretions remain pinned below. D339's
    # cascade added every artifact already listed by committed run observations, plus the six
    # wave-27 hosted artifacts observed explicitly before their run observations are archived.
    # Accretion rewrites no earlier object. All of these artifacts remain red evidence, not validation.
    expected_heads = {'47569991540': '724980b4f708adb4871bfb40861de0d93c1d53af',
 '47571117296': 'a88a8b6eeee6230c1fb38cc8cce66f4e9afda2b9',
 '47571313754': 'e2aeade1dd323d93c058d0de84d11a562cf87cc1',
 '47604959066': 'a3fe20ab6b7ad74ecb112788992641ba19a420bf',
 '47625766055': 'c932987be92983fd6e97a6c478de4420a66d5bed',
 '47630389814': 'c498f335552b943fe97b364b6dc02b2142a90cbd',
 '47638411524': '3e107a9ac51c0b92692a74701fcb961eab9001a1',
 '47641499017': 'f69872cd00a6bcde8112f7e7ff07412201ab267c',
 '47645210443': 'aabe389e4964d91ab38764eb3cf306085f792b4f',
 '47658619664': '7f300c3aa5ced6d8d917c6a1b2703bdc34909585',
 '47676804292': '7f300c3aa5ced6d8d917c6a1b2703bdc34909585',
 '47678871858': 'd162c1b2dcfba6b007a3752c2c84c87c7bf20bcd',
 '47685294283': '8104946be5b91b0400ca157ff956a7d3e8ae935b',
 '47710021766': '6469fa7840d6bdb78c087f94a07c99e7e6a60634',
 '47716097675': '57f460fb3a802855eb807810be62fdbbe6125ee1',
 '47742503708': '186e405d145f3f3b142ad2335094414f607b0d23',
 '47786159957': '3c3e7ecb1538a81f4af8ff9ec9973c3f8dfd3312',
 '47998147248': '75390920f216ac822690d7f4a9a3133166616bf1',
 '47998399789': '8125d58ebb869bb35af5230a350b518f95529a67',
 '47998486827': '274c1de5424bdf209168c3d712ba61f039836384',
 '47999168547': 'a24787f460af0340ce3971d81b88b389fb43c195',
 '48000225734': '1c0bcc8430ca5cc874e62eb260955eb6a4c95491',
 '48001500699': '34f034c4f329aa912fcf20057046cda048fb6b44',
 '48001894233': 'add3d51128ef73c78b2ccc921837ebf45b2d3217',
 '48016553768': 'ea24883a2c5fe17b4dea75d368e1c04d4a1830b3',
 '48029939878': 'e3e5208ea2fe79ae72e479df11ffa128ced922a7',
 '48032109432': '20ec376972bcc84fa7bdb5a83a9f1ff847f21e88',
 '48033828604': '61991278a2383cff1cf3d6da0c9f460b9593c962',
 '48033924029': '92fecd7e9fa0bb78ec2ff220124dabfe87054e49',
 '48034662097': '6c674290a6cb04ef2e648abfc667c1bb8544b875',
 '48035060925': 'a6cf8803c6a9da504cdd21dfd5940e441fe3202e',
 '48050750295': 'b4f11d827b61c192adc3b5fddb030d969a6268ed',
 '48100204170': '408fc4f6f8317791549c630a36b35492d2ce1251',
 '48166029270': '3dbcba380d114e1abd463970c05f122b9a7001e3',
 '48188522675': '60caae8f179aa71fe7b87f53f52f4ee747b6d982',
 '48188625459': 'aec8ca363e6b6ecbcef914af7fce4cc50acef2a5',
 '48188663523': '10ed6f42efca8f0bc637b05de0257965c26369d5',
 '48188719762': 'c955a9b5d93b038e21776888b61550bd916a0470',
 '48188975746': '54411056f3d97a80a4700c48d12c40d547fd1dc1',
 '48238001698': '2139a3147b24294040e3354341a797115f600aa9',
 '48259610491': 'd105626a51b5a1dc33ca5c33560c6d620aa5866b',
 '48275853240': 'eef0033492e33e79c6281b45766bf20d90d93b48'}
    expected_zip_digests = {'47569991540': '78283fd8cc9ab62d731cccd73ad28c5031a484cce933ff817049ff09a54c63bf',
 '47571117296': 'ec1998f5b97b1650830cb685d2c4f9b8e6e8fcd252a80ed336484557f55833ee',
 '47571313754': '2f7c98b49566ccd26aa1c67e76d0d36c62dc3cf26d82bed6cc491d1fcfb41935',
 '47604959066': 'e48f953f4565bba0c5c9a6a6e0aaec72d77aaca11723e236e8730cffd85cde07',
 '47625766055': '2db1be1e8116149afab182f95854b2f27f13776ea4434adc05455d9bce639953',
 '47630389814': '1ce344ad79c7c63af065b799b9150a4b877323881f24835363539a1d694dff5e',
 '47638411524': '34cee1a3336069d3d39fcae3e241a1428fb384794fd868457e6f5676128975b5',
 '47641499017': 'faf537493c14e1d965044538bb8fe9f7283caaa17aef266eeb454d6dd144c501',
 '47645210443': '394ea144578fd9b4d333c01700e1e3dd493f8f89fbda851cf51e799880030cbd',
 '47658619664': '1dc7868f9143a7591a1e025b067e1883c28560a84b7f9ac4978d7a2f7219de67',
 '47676804292': '91da3633dd21872b41bd19c12419342405da9427404adcbcb8df68fb2951d5d6',
 '47678871858': '41e5098342c505b0c8cf2c285de50e55e7b49f64555233d6f90b7b8ddd4f823e',
 '47685294283': '79a6c860500f903fa910abd12327091e2642fe7ef75e882cfd43f91b844b2e71',
 '47710021766': '41f9a34a681320ec6659819e84276ae60769ee3f811918c63e62628bbdc6b95b',
 '47716097675': '23258519e71f1f2734bbc2d759a9473933d5876a6d031878f487aea10cbf7898',
 '47742503708': '99dcc2275642b6c9b4fba63140662b9be87c5877b5db174019b0c0911c182519',
 '47786159957': '48f6644e560f5c2330375dc26f1e66400f7dae6a57b8e2ed18e34b62c6d035e0',
 '47998147248': '688e1a24aa50add7cf5f6dfb01a119eb03071049717039ddf2a93dcf12628616',
 '47998399789': '7547e206fb1284d9143fe1ae5145a6cbf0212ff06a583aaae09123c09dfd60c0',
 '47998486827': 'a3bdd12434229166fb67534642bcab83b4ca89fe0c760490e4669eaf40f0653d',
 '47999168547': '66bf4927cbacd674133bd74048cd9943b1e83f47f60f562d32be994464593325',
 '48000225734': '1f1249501e43a53ca0200addaa05f22034fd52cc39f1bd3ec070c42264310ee5',
 '48001500699': '0156328384a5a706d06134e3c16fecff4438c8c31b6f32e6c6219586a0623294',
 '48001894233': 'cb9e6e9aed5afec7d37a4edddf6253dec994449ea76e79de35e7b58fa2d9e8f4',
 '48016553768': 'f3ee70ce0c1d49cbae8e1fc2e10fee825e408fcc7a3170765e68d4268bfb2436',
 '48029939878': 'b4c91a700fcc63d7c5bbba8a46751b52c56136572815fd9db04c0c68a6998dbc',
 '48032109432': '0463ab743e39f5ab8dd3328dc3c8d0fa96e941d67422f68ef3203b7f5be0093a',
 '48033828604': '27577c2fede340b987618b8fe3ec36cf7b16756b01ca448d11e02769f2508dc9',
 '48033924029': 'e60b5b87393905598bf78b05f26070a758070244f53bd546cad7d06c53636ecc',
 '48034662097': '33e9ecf59a8817430276d44f0c33b192e44755a33593c830e51ccbe79d969ebf',
 '48035060925': '9a4b0385d363d50e10be2b89b3175359bc9388b5395fdd52529143cbd8c4f3e7',
 '48050750295': '4b5c3992ba1b066c3ba56e7c28305fdc94b338a1562f7651c9e2c14942adf30f',
 '48100204170': '31c1d4149dedc62b477aa680c0586350a27c5eb0ab0c503438adaa684fb6aaf8',
 '48166029270': 'ad7d3d6a88c5ded1c3af67639f98948ae47aa2823f8804c9f22ddd135300515e',
 '48188522675': '38295d252f6cc9032fe70cc063c8fe7f2eeb9d296baabac3b1b95c8517c265a7',
 '48188625459': '56266519a62fb130229045a17f836fc408f398f8ae7dd845d4b784a25cad2192',
 '48188663523': '2473fe38f4f2152a1555e634e34af726e109c502f492a80d6543cac3915e6e3e',
 '48188719762': 'fd619718bdcf91eab326f28ed32848764cfae88545980d7a8ed4892b15364777',
 '48188975746': '0b08971996bb725a6be6cb8364bcc73c0d0045d492ab394832eaeab771b966ed',
 '48238001698': '5ab63f3fd4c0a56b0875aab24807ef1d86ff3d9814c6f64620708f6edb8e8b8b',
 '48259610491': '800eaa38a2474934b34f0f7e6423ee5f0f7c11df7a1cc87aec116b8880028182',
 '48275853240': 'f6866e192db02e83748fec7b409bfea2d6898b344ed74a4867ae5bb41650f309'}
    assert sorted(by_run) == sorted(expected_heads)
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
    assert findings == [] and len(held) == len(expected_heads) == 42
    index = (_REPO / ea.INDEX).read_text()
    assert "| 47571313754 | `e2aeade1dd32` |" in index and "| 2 | failure |" in index

    rejected = {str((row.get("run") or {}).get("id")): row for row in manifest.get(ea.CASCADE_REJECTIONS) or []}
    assert sorted(rejected) == ["48005127732", "48022881658", "48032364451", "48034135756", "48035780718", "48038376107"]
    for row in rejected.values():
        assert "last line is not `validation-log-v2 rc=... end=...`" in row["first_failure"]
        assert row["meaning"].endswith("not validation evidence")
    assert ea.validation_log_cascade_rejection_errors(_REPO, manifest, head=subprocess.check_output(["git", "-C", str(_REPO), "rev-parse", "HEAD"], text=True).strip()) == []


def test_the_makefile_exposes_the_observation_command_outside_validate() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "evidence-archive-observe-validation-log:" in makefile
    assert "observe-validation-log $(RUN)" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "observe-validation-log" not in validate
