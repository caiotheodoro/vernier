"""Negative controls for the archive's completeness, and the two rules the wave-14 archive lane added.

`scripts/evidence_archive.py`, rules 12 and 13 (w13 verifier N5). The first half builds a
small repository whose archive is complete and takes one thing away at a time: a gate that
passes on an archive with a hole in it is not a completeness gate. The second half runs on
this repository: wave 13's two reports, the three red runs of its branch, the hosted log held
to the digest GitHub served, and the verifier's logs said to be gone and not papered over.
No network.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import evidence_archive as ea  # noqa: E402
import validation_log as vlog  # noqa: E402

RUN = 46000000007
LOG = b"collected 3 items\nFAILED tests/test_x.py::test_y - assert 1 == 2\n=== 1 failed, 2 passed in 0.10s ===\nmake: *** [Makefile:1: test] Error 1\n"
NOW = "2026-01-01T00:00:00Z"


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    }  # fmt: skip
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=env).stdout.strip()


def _commit_all(root: Path, message: str) -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD")


@pytest.fixture(autouse=True)
def _no_branch_from_the_workflow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_HEAD_REF", raising=False)
    monkeypatch.delenv("GITHUB_REF_NAME", raising=False)
    monkeypatch.delenv("GITHUB_WORKSPACE", raising=False)


def _observation(sha: str) -> dict[str, Any]:
    run = {"id": RUN, "head_sha": sha, "head_branch": "integrated", "status": "completed", "conclusion": "failure", "actor": {"login": "someone"}}
    jobs = [{"id": 1, "name": "validate", "status": "completed", "conclusion": "failure", "runner_name": "r", "steps": [{"name": "Run make validate", "conclusion": "failure", "number": 3}]}]
    body = {"schema": ea.RUN_SCHEMA, "repository": ea.REPO, "retrieved_utc": NOW, **ea.trim_run(run, jobs, []), "log_excerpts": []}
    body["log_excerpts"].append({"job": "validate", "job_id": 1, **ea.excerpt(LOG, ea.DEFAULT_LOG_LINES)})
    return body


@pytest.fixture
def whole(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """A closed wave: two reports about one commit, the run they name observed with its log's digest, the hosted log and a scratch log cited."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "a").write_text("a")
    sha = _commit_all(root, "a")
    names: dict[str, str] = {"sha": sha}
    integration = tmp_path / "integration.md"
    integration.write_text(f"# integration\nHead {sha}. Run {RUN} failed in validate; `hosted-{RUN}-validate.log` is the log.\nLocal: `validate-final.log`. Scratch: `.git/scratch/`.\n")
    verifier = tmp_path / "verifier.md"
    verifier.write_text(f"# verifier\nHead {sha}. Run {RUN} failed, as reported. My rerun: `rerun.log`.\n")
    names["integration"] = ea.add_report(root, integration, role=ea.ROLES[0], wave=1, branch="integrated", commit=sha, title=None, now=NOW)
    names["verifier"] = ea.add_report(root, verifier, role=ea.ROLES[1], wave=1, branch="integrated", commit=sha, title=None, now=NOW)
    names["run"] = ea.file_observation(root, _observation(sha), for_object=None)
    hosted = tmp_path / f"hosted-{RUN}-validate.log"
    hosted.write_bytes(LOG)
    names["hosted"] = ea.add_cited(root, hosted, cited_by=names["integration"], cited_as=None, now=NOW)
    local = tmp_path / "validate-final.log"
    local.write_text(
        f"{vlog.FORMAT} start=2026-01-01T00:00:00Z head={'0' * 40} python=Python 3.11.18 "
        "python_executable=/usr/bin/python3 cwd=/tmp/repo worktree=clean command=make validate\n"
        "rc 2\n"
        f"{vlog.FORMAT} rc=2 end=2026-01-01T00:00:01Z\n"
    )
    names["local"] = ea.add_cited(root, local, cited_by=names["integration"], cited_as=None, now=NOW)
    _commit_all(root, "archive")
    return root, names


def _manifest(root: Path) -> dict[str, Any]:
    manifest: dict[str, Any] = json.loads((root / ea.MANIFEST).read_text())
    return manifest


def _rewrite(root: Path, manifest: dict[str, Any]) -> None:
    """Write a manifest as an attacker would: with the index rendered from it, so rule 5 is not what catches the change."""
    (root / ea.MANIFEST).write_text(ea._dump(manifest))
    (root / ea.INDEX).write_text(ea.render(root, manifest))


def _findings(root: Path) -> list[str]:
    return ea.check(root)[0]


def _closure(root: Path) -> dict[str, Any]:
    return next(c for c in ea.wave_closure(root, _manifest(root)) if c["wave"] == 1)


def test_the_complete_archive_passes_and_its_wave_is_closed(whole: tuple[Path, dict[str, str]]) -> None:
    root, names = whole
    assert _findings(root) == []
    assert _closure(root)["state"] == ea.CLOSED
    _, hosted = ea.hosted_log_errors(root, _manifest(root))
    assert [h["object"] for h in hosted] == [names["hosted"]] and hosted[0]["kept_lines"] == 3
    assert f"is the whole log of job `validate` of run {RUN}" in (root / ea.INDEX).read_text()


def test_byte_identical_logs_can_be_cited_under_different_spellings_and_reports(tmp_path: Path) -> None:
    """Repeated attempts can leave byte-identical logs; the object is stored once, the citations are not collapsed."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "a").write_text("a")
    sha = _commit_all(root, "a")
    integration = tmp_path / "integration.md"
    integration.write_text(f"# integration\nHead {sha}. The first attempt is `first.log`.\n")
    verifier = tmp_path / "verifier.md"
    verifier.write_text(f"# verifier\nHead {sha}. The retry is `second.log`.\n")
    integration_obj = ea.add_report(root, integration, role=ea.ROLES[0], wave=1, branch="integrated", commit=sha, title=None, now=NOW)
    verifier_obj = ea.add_report(root, verifier, role=ea.ROLES[1], wave=1, branch="integrated", commit=sha, title=None, now=NOW)
    first = tmp_path / "first.log"
    second = tmp_path / "second.log"
    first.write_bytes(b"same output\n")
    second.write_bytes(b"same output\n")

    first_obj = ea.add_cited(root, first, cited_by=integration_obj, cited_as="first.log", now=NOW)
    second_obj = ea.add_cited(root, second, cited_by=verifier_obj, cited_as="second.log", now=NOW)

    assert second_obj == first_obj
    manifest = _manifest(root)
    entry = next(e for e in manifest["objects"] if e.get("object") == first_obj)
    assert entry["citations"] == [
        {"report": integration_obj, "cited_as": "first.log", "file_name": "first.log"},
        {"report": verifier_obj, "cited_as": "second.log", "file_name": "second.log"},
    ]
    assert "also_cited_by" not in entry
    assert ea.cited_errors(root, manifest, head=sha) == []
    states = {row["cited_as"]: row["state"] for row in ea.citation_coverage(root, manifest, wave=1)}
    assert states["first.log"] == states["second.log"] == "held"


# --- negative controls: one thing taken away, the index re-rendered so only the rule in question can object ---


def _drop(root: Path, rel: str, *, keep_file: bool = False) -> None:
    manifest = _manifest(root)
    manifest["objects"] = [e for e in manifest["objects"] if e["object"] != rel]
    if not keep_file:
        (root / rel).unlink()
    _rewrite(root, manifest)


def test_control_a_report_taken_out_leaves_the_wave_open(whole: tuple[Path, dict[str, str]]) -> None:
    root, names = whole
    _drop(root, names["verifier"])
    assert _closure(root)["state"] != ea.CLOSED
    assert ("wave 1 has no independent verifier report in the archive") in ea.pending(root)


def test_control_an_observation_taken_out_is_refused_and_the_wave_is_open(whole: tuple[Path, dict[str, str]]) -> None:
    root, names = whole
    _drop(root, names["run"])
    findings = _findings(root)
    assert any(f"names run(s) {RUN}" in f and "holds no observation" in f for f in findings)
    assert _closure(root)["state"] != ea.CLOSED and _closure(root)["runs_lacking"] == [str(RUN)]
    # and the hosted log now claims a run nothing was observed of
    assert any("nothing holds these bytes to what GitHub served" in f for f in findings)


def test_control_an_object_deleted_or_left_unlisted_is_refused(whole: tuple[Path, dict[str, str]]) -> None:
    root, names = whole
    (root / names["local"]).unlink()
    assert any(names["local"] in f and "not in" in f for f in _findings(root))
    _git(root, "checkout", "--", names["local"])
    _drop(root, names["local"], keep_file=True)
    assert any(names["local"] in f and "not in the manifest" in f for f in _findings(root))


def test_control_one_byte_of_any_object_is_refused(whole: tuple[Path, dict[str, str]]) -> None:
    root, names = whole
    for key in ("integration", "verifier", "run", "hosted", "local"):
        path = root / names[key]
        original = path.read_bytes()
        path.write_bytes(original + b" ")
        assert any(names[key] in f for f in _findings(root)), key
        path.write_bytes(original)
    assert _findings(root) == []


def test_control_a_hosted_log_that_is_not_the_served_log_is_refused(whole: tuple[Path, dict[str, str]], tmp_path: Path) -> None:
    """Rule 12 against a consistent forgery: the object, its name and the manifest all agree; only GitHub's digest does not."""
    root, names = whole
    forged = LOG.replace(b"1 failed, 2 passed", b"0 failed, 3 passed")
    manifest = _manifest(root)
    entry = next(e for e in manifest["objects"] if e["object"] == names["hosted"])
    (root / names["hosted"]).unlink()
    entry["sha256"], entry["bytes"] = ea.sha256(forged), len(forged)
    entry["object"] = f"{ea.OBJECTS}/{entry['sha256']}.log"
    (root / entry["object"]).write_bytes(forged)
    _rewrite(root, manifest)
    findings = _findings(root)
    assert len(findings) == 1 and "is not the one the observation recorded when GitHub served that log" in findings[0]


def test_control_a_hosted_log_named_for_a_job_the_archive_kept_no_digest_of_is_refused(whole: tuple[Path, dict[str, str]], tmp_path: Path) -> None:
    root, names = whole
    other = tmp_path / f"hosted-{RUN}-space.log"
    other.write_text("space\n")
    report = tmp_path / "third.md"
    report.write_text(f"# verifier 2\nHead {names['sha']}. `hosted-{RUN}-space.log`.\n")
    rel = ea.add_report(root, report, role=ea.ROLES[1], wave=2, branch="integrated", commit=names["sha"], title=None, now=NOW)
    ea.add_cited(root, other, cited_by=rel, cited_as=None, now=NOW)
    _commit_all(root, "space")
    assert any("has no digest of that log" in f for f in _findings(root))


def test_control_a_kept_line_moved_in_the_observation_is_refused(whole: tuple[Path, dict[str, str]]) -> None:
    """The observation is rewritten consistently (new digest, new name); the hosted log still says where the line is."""
    root, names = whole
    manifest = _manifest(root)
    entry = next(e for e in manifest["objects"] if e["object"] == names["run"])
    body = json.loads((root / names["run"]).read_text())
    body["log_excerpts"][0]["matched"][0]["line"] += 1
    data = ea._dump(body).encode()
    (root / names["run"]).unlink()
    entry["sha256"], entry["bytes"] = ea.sha256(data), len(data)
    entry["object"] = f"{ea.OBJECTS}/{entry['sha256']}.json"
    (root / entry["object"]).write_bytes(data)
    _rewrite(root, manifest)
    findings = _findings(root)
    assert len(findings) == 1 and "are not at those numbers in it" in findings[0]


# --- rule 13 and the derived coverage ---


def test_spelling_coverage_distinguishes_evidence_from_absence_and_inventory_mentions() -> None:
    text = (
        "The clone has no `.git/objects/info/alternates`; its absence is the observation.\n"
        "A later clone reports that no `.git/objects/info/alternates` exists.\n"
        "The report says `.git/objects/info/alternates` is absent.\n"
        "- `.git/objects/info/alternates` and `validate.log` citation inventory remains neither held nor declared not held.\n"
        "7. Evidence-citation inventory remains unresolved for cited paths such as `.git/objects/info/alternates` and `validate.log`; no semantic guess was made.\n"
        "The interrupted retake wrote `/tmp/boundary-adoption-w23.log`.\n"
    )
    assert ea.scratch_citation_lines(text) == {"/tmp/boundary-adoption-w23.log": ["The interrupted retake wrote `/tmp/boundary-adoption-w23.log`."]}


def test_hosted_validation_log_member_backing_requires_an_unambiguous_artifact_identifier() -> None:
    zip_one = "1" * 64
    zip_two = "2" * 64
    object_one = f"{ea.OBJECTS}/{zip_one}.zip"
    object_two = f"{ea.OBJECTS}/{zip_two}.zip"
    manifest = {
        "objects": [
            {"kind": ea.HOSTED_VALIDATION_LOG, "object": object_one, "sha256": zip_one, "artifact": {"id": 16000000001}, "validation_log": {"sha256": "a" * 64}},
            {"kind": ea.HOSTED_VALIDATION_LOG, "object": object_two, "sha256": zip_two, "artifact": {"id": 16000000002}, "validation_log": {"sha256": "b" * 64}},
        ]
    }
    assert ea.hosted_validation_log_backing("The validation-log artifact is `16000000001`; the extracted `validate.log` is canonical.", manifest) == [object_one]
    assert ea.hosted_validation_log_backing(f"GitHub reports artifact digest `sha256:{zip_two}`. The extracted `validate.log` is canonical.", manifest) == [object_two]
    assert ea.hosted_validation_log_backing(f"The zip (`{zip_one[:8]}...`) contains only a `validate.log`.", manifest) == [object_one]
    assert ea.hosted_validation_log_backing(f"Its inner `validate.log` has sha256 `{'a' * 64}` and the expected envelope.", manifest) == [object_one]
    assert ea.hosted_validation_log_backing("The extracted `validate.log` is canonical.", manifest) == []
    assert ea.hosted_validation_log_backing(f"Artifact `16000000001` is not digest `sha256:{zip_two}`; the extracted `validate.log` is ambiguous.", manifest) == []


def _states(root: Path) -> dict[str, str]:
    return {c["cited_as"]: c["state"] for c in ea.citation_coverage(root, _manifest(root), 1)}


def test_coverage_says_held_declared_or_neither_and_the_command_exits_one_on_neither(whole: tuple[Path, dict[str, str]], capsys: pytest.CaptureFixture[str]) -> None:
    root, names = whole
    assert _states(root) == {f"hosted-{RUN}-validate.log": "held", "validate-final.log": "held", ".git/scratch/": "neither", "rerun.log": "neither"}
    assert ea.main(["--root", str(root), "citations", "--wave", "1"]) == 1
    ea.declare_not_held(root, cited_by=names["verifier"], cited_as="rerun.log", reason="removed", now=NOW)
    ea.declare_not_held(root, cited_by=names["integration"], cited_as=".git/scratch/", reason="removed", now=NOW)
    _commit_all(root, "declared")
    assert _states(root)["rerun.log"] == _states(root)[".git/scratch/"] == "declared not held"
    assert ea.main(["--root", str(root), "citations", "--wave", "1"]) == 0
    assert _findings(root) == []
    index = (root / ea.INDEX).read_text()
    assert "## Cited and not held" in index and ea.NOT_HELD_REASONS["removed"] in index
    # a declaration does not close anything by itself and is not an object
    assert all(e["kind"] != "not-held" for e in _manifest(root)["objects"])
    capsys.readouterr()


def test_a_declaration_is_refused_for_words_the_report_lacks_a_held_file_an_unknown_reason_and_a_repeat(whole: tuple[Path, dict[str, str]]) -> None:
    root, names = whole
    for words, reason, why in (
        ("no-such.log", "removed", "does not have those words on one line"),
        ("validate-final.log", "removed", "cannot also be declared not held"),
        ("rerun.log", "lost in the post", "is not one of"),
    ):
        report = names["verifier"] if words == "rerun.log" else names["integration"]
        with pytest.raises(SystemExit, match=why):
            ea.declare_not_held(root, cited_by=report, cited_as=words, reason=reason, now=NOW)
    assert "not_held" not in _manifest(root)
    ea.declare_not_held(root, cited_by=names["verifier"], cited_as="rerun.log", reason="removed", now=NOW)
    with pytest.raises(SystemExit, match="declared twice"):
        ea.declare_not_held(root, cited_by=names["verifier"], cited_as="rerun.log", reason="removed", now=NOW)


def test_the_gate_refuses_a_declaration_edited_refiled_or_given_free_text(whole: tuple[Path, dict[str, str]]) -> None:
    root, names = whole
    ea.declare_not_held(root, cited_by=names["verifier"], cited_as="rerun.log", reason="removed", now=NOW)
    _commit_all(root, "declared")
    assert _findings(root) == []
    base = _manifest(root)

    def with_declaration(**changes: Any) -> list[str]:
        manifest = copy.deepcopy(base)
        manifest["not_held"][0].update(changes)
        _rewrite(root, manifest)
        found = _findings(root)
        _rewrite(root, base)
        return found

    assert any("does not have those words" in f for f in with_declaration(cited_as="another.log"))
    assert any("is not an archived report" in f for f in with_declaration(cited_by=names["run"]))
    assert any("is not one of" in f for f in with_declaration(reason="it did not matter"))
    assert any("no other" in f for f in with_declaration(note="the log said rc 0"))
    assert any("no full commit id" in f for f in with_declaration(recorded={"at_commit": "abc", "utc": NOW}))
    # declared for a file that is later archived under the same words: one of the two is false
    late = root.parent / "rerun.log"
    late.write_text("rc 0\n")
    ea.add_cited(root, late, cited_by=names["verifier"], cited_as=None, now=NOW)
    _commit_all(root, "late")
    assert any("cannot also be declared not held" in f for f in _findings(root))


# --- this repository ---


def _wave13() -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    manifest = ea.load_manifest(_REPO)
    reports = {str(e["role"]): e for e in manifest["objects"] if e["kind"] == ea.REPORT and int(e["wave"]) == 13}
    return manifest, reports


def test_this_repository_holds_the_thirteenth_wave_closed_with_its_three_red_runs() -> None:
    manifest, reports = _wave13()
    assert sorted(reports) == sorted(ea.ROLES)
    closure = next(c for c in ea.wave_closure(_REPO, manifest) if c["wave"] == 13)
    assert closure["state"] == ea.CLOSED and closure["runs_lacking"] == []
    commit = reports[ea.ROLES[0]]["describes"]["commit"]
    assert reports[ea.ROLES[1]]["describes"]["commit"] == commit
    assert reports[ea.ROLES[0]]["describes"]["branch"] == "hillclimb/w13-integrated-vernier"
    observations = ea._observations(_REPO, manifest)
    named = set(ea._run_ids((_REPO / reports[ea.ROLES[0]]["object"]).read_text())) | set(ea._run_ids((_REPO / reports[ea.ROLES[1]]["object"]).read_text()))
    assert named <= set(observations)
    on_branch = {run_id: body["run"] for run_id, (_, body) in observations.items() if body["run"]["head_branch"] == "hillclimb/w13-integrated-vernier"}
    # closed is a complete record, not a green one: every run observed on that branch failed, and the archive says so
    assert len(on_branch) == 3 and {r["conclusion"] for r in on_branch.values()} == {"failure"}
    assert [r["conclusion"] for r in closure["runs_on_commit"]] == ["failure"]
    assert sum(1 for r in on_branch.values() if r["head_sha"] == commit) == 1
    assert ea.check(_REPO)[0] == []


def test_this_repository_s_copy_of_the_hosted_log_is_the_log_github_served() -> None:
    manifest, reports = _wave13()
    findings, hosted = ea.hosted_log_errors(_REPO, manifest)
    assert findings == []
    mine = [h for h in hosted if next(e for e in manifest["objects"] if e["object"] == h["object"])["cited_by"] == reports[ea.ROLES[0]]["object"]]
    assert len(mine) == 1 and mine[0]["kept_lines"] > 0
    body = ea._observations(_REPO, manifest)[mine[0]["run"]][1]
    # the run is the one on the commit the wave's reports are about
    assert body["run"]["head_sha"] == reports[ea.ROLES[0]]["describes"]["commit"]
    # the kept lines include the pytest summary the reports quote the counts of
    kept = [m["text"] for b in body["log_excerpts"] if b["job"] == mine[0]["job"] for m in b["matched"]]
    assert any(" failed, " in line and " passed" in line for line in kept)


def test_this_repository_says_which_of_wave_thirteen_s_cited_files_it_does_not_hold() -> None:
    manifest, reports = _wave13()
    coverage = ea.citation_coverage(_REPO, manifest, 13)
    assert coverage and all(c["state"] != "neither" for c in coverage)
    verifier = [c for c in coverage if c["role"] == ea.ROLES[1]]
    # the verifier's work directory was gone before a byte of it was copied: nothing of its is held, and each name is declared
    assert verifier and all(c["state"] == "declared not held" and c["reason"] == "removed" for c in verifier)
    assert not [e for e in manifest["objects"] if e["kind"] == ea.CITED and e["cited_by"] == reports[ea.ROLES[1]]["object"]]
    held = [c for c in coverage if c["role"] == ea.ROLES[0] and c["state"] == "held"]
    assert held and ea.not_held_errors(_REPO, manifest, head=None) == []


def test_wave_sixteen_scratch_logs_are_one_object_filed_under_both_reports() -> None:
    manifest = ea.load_manifest(_REPO)
    reports = {str(e["role"]): e for e in manifest["objects"] if e["kind"] == ea.REPORT and int(e["wave"]) == 16}
    assert sorted(reports) == sorted(ea.ROLES)
    both = {reports[role]["object"] for role in ea.ROLES}
    coverage = ea.citation_coverage(_REPO, manifest, 16)
    assert coverage and all(c["state"] == "held" for c in coverage)
    for name in ("w16-postdelete-rehearsal.log", "w16-waiver-validate.log"):
        entry = next(e for e in manifest["objects"] if e.get("kind") == ea.CITED and e.get("source", {}).get("file_name") == name)
        rows = ea._citation_rows(entry)
        assert both <= {report for report, _words, _file_name in rows}
    wave18_integration = next(e for e in manifest["objects"] if e["kind"] == ea.REPORT and int(e["wave"]) == 18 and e["role"] == ea.ROLES[0])
    rehearsed = next(e for e in manifest["objects"] if e.get("kind") == ea.CITED and e.get("source", {}).get("file_name") == "w16-postdelete-rehearsal.log")
    assert (
        wave18_integration["object"],
        ".git/postdelete-execution/9b0ee8195d09-20261206T071259Z/",
        "postdelete-wrapper.log",
    ) in ea._citation_rows(rehearsed)


def test_wave_twenty_three_citation_inventory_is_evidence_not_recursive_mentions() -> None:
    """The w24 red-run residue was a classification defect plus one unarchived zero-byte log, not invented absence reasons."""
    manifest = ea.load_manifest(_REPO)
    coverage = ea.citation_coverage(_REPO, manifest, 23)
    by_name = {c["cited_as"]: c for c in coverage}
    assert ".git/objects/info/alternates" not in by_name
    boundary = by_name["/tmp/boundary-adoption-w23.log"]
    assert boundary["state"] == "held" and len(boundary["objects"]) == 1
    archived = _REPO / boundary["objects"][0]
    assert archived.is_file() and archived.read_bytes() == b""
    validation = by_name["validate.log"]
    assert validation["state"] == "held" and validation["objects"] == []
    assert validation["artifact_objects"] == [
        "docs/archive/objects/48f6644e560f5c2330375dc26f1e66400f7dae6a57b8e2ed18e34b62c6d035e0.zip",
        "docs/archive/objects/99dcc2275642b6c9b4fba63140662b9be87c5877b5db174019b0c0911c182519.zip",
    ]
    assert all(c["state"] != "neither" for c in coverage)


def test_removing_a_wave_thirteen_object_from_a_copy_of_this_archive_is_refused(tmp_path: Path) -> None:
    """The controls above, on the real manifest: without history, so only rules 1, 3, 5, 12 and 13 speak."""
    import shutil

    root = tmp_path / "copy"
    shutil.copytree(_REPO / ea.ARCHIVE, root / ea.ARCHIVE)
    baseline = ea.check(root)[0]
    manifest, reports = _wave13()
    observations = ea._observations(_REPO, manifest)
    run_on_commit = next(entry for run_id, (entry, body) in observations.items() if body["run"]["head_sha"] == reports[ea.ROLES[0]]["describes"]["commit"])
    for rel, wanted in (
        (run_on_commit["object"], "holds no observation"),
        (reports[ea.ROLES[1]]["object"], "is not an archived report"),  # its declarations are orphaned
    ):
        altered = copy.deepcopy(manifest)
        altered["objects"] = [e for e in altered["objects"] if e["object"] != rel]
        (root / rel).rename(root / "aside")
        _rewrite(root, altered)
        new = [f for f in ea.check(root)[0] if f not in baseline]
        assert any(wanted in f for f in new), (rel, new)
        (root / "aside").rename(root / rel)
        _rewrite(root, manifest)
    assert ea.check(root)[0] == baseline


def test_an_ellipsis_is_an_elision_not_a_scratch_file_citation() -> None:
    """`/tmp/...log` is prose shorthand; absolute logs beside it remain citations."""
    text = "absolute `/tmp/w17-validate-job.log`; shorthand `/tmp/...log`; range `/tmp/w17-space-job.log:224-229`."
    assert ea.SCRATCH_CITATION.findall(text) == ["/tmp/w17-validate-job.log", "/tmp/w17-space-job.log"]
    assert "unprovenanced" in ea.NOT_HELD_REASONS and "validation-log-v2" in ea.NOT_HELD_REASONS["unprovenanced"]


def test_makefile_wires_the_two_commands_and_validate_is_unchanged() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "\nevidence-archive-not-held:" in makefile and "declare-not-held" in makefile
    assert "\nevidence-archive-citations:" in makefile and "evidence_archive.py citations" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "check-evidence-archive" in validate and "evidence-archive-citations" not in validate
