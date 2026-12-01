"""The evidence archive holds reports written outside the tree, unedited, and says of each which commit it is about.

`scripts/evidence_archive.py`, `docs/DECISIONS.md` D151. Each test builds the smallest
repository that has one property and says the gate fails for that reason and passes without
it; the last ones run the gate on this repository. No network: `observe_run` is not called,
its pure halves (`trim_run`, `excerpt`, `file_observation`) are.
"""

from __future__ import annotations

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
import snapshot_claims as sc  # noqa: E402

RUN_A = 46000000001
RUN_B = 46000000002


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    }  # fmt: skip
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=env).stdout.strip()


def _commit(root: Path, name: str) -> str:
    (root / name).write_text(name)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", name)
    return _git(root, "rev-parse", "HEAD")


def _api_run(run_id: int, sha: str, *, status: str = "completed", conclusion: str | None = "success") -> dict[str, Any]:
    run = {"id": run_id, "head_sha": sha, "head_branch": "integrated", "status": status, "conclusion": conclusion, "actor": {"login": "someone"}}
    jobs = [{"id": 1, "name": "validate", "status": status, "conclusion": conclusion, "runner_name": "r", "steps": [{"name": "Run make validate", "conclusion": conclusion, "number": 3}]}]
    artifacts = [{"id": 9, "name": f"ci-provenance-{sha}", "size_in_bytes": 10, "digest": "sha256:" + "0" * 64, "expired": False, "url": "u"}]
    return {"schema": ea.RUN_SCHEMA, "repository": ea.REPO, "retrieved_utc": "2026-01-01T00:00:00Z", **ea.trim_run(run, jobs, artifacts), "log_excerpts": []}


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, str, str]:
    """A repository with one archived report about its first commit, naming two runs, both observed."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    sha = _commit(root, "a")
    report = tmp_path / "report.md"
    report.write_text(f"# report\nHead {sha[:12]}. Run {RUN_A} succeeded; run {RUN_B} was in progress when written.\nSee docs/AVAILABILITY.md.\n")
    rel = ea.add_report(root, report, role="integration-report", wave=1, branch="integrated", commit=sha, title=None, now="2026-01-01T00:00:00Z")
    ea.file_observation(root, _api_run(RUN_A, sha), for_object=None)
    ea.file_observation(root, _api_run(RUN_B, sha, conclusion="failure"), for_object=None)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "archive")
    return root, sha, rel


def _manifest(root: Path) -> dict[str, Any]:
    manifest: dict[str, Any] = json.loads((root / ea.MANIFEST).read_text())
    return manifest


def _rewrite(root: Path, manifest: dict[str, Any], *, index: bool = True) -> None:
    (root / ea.MANIFEST).write_text(json.dumps(manifest))
    if index:
        (root / ea.INDEX).write_text(ea.render(root, manifest))


def _findings(root: Path) -> list[str]:
    return ea.check(root)[0]


def test_an_archive_as_written_passes(repo: tuple[Path, str, str]) -> None:
    root, sha, rel = repo
    assert _findings(root) == []
    assert rel == f"{ea.OBJECTS}/{ea.sha256((root / rel).read_bytes())}.md"
    entry = next(e for e in _manifest(root)["objects"] if e["kind"] == ea.REPORT)
    assert entry["describes"] == {"branch": "integrated", "commit": sha} and entry["archived"]["at_commit"] == sha


def test_an_edited_object_fails_under_its_own_name(repo: tuple[Path, str, str]) -> None:
    root, _, rel = repo
    path = root / rel
    path.write_text(path.read_text().replace("was in progress when written", "succeeded"))
    findings = _findings(root)
    assert any("is not named by the SHA-256 of its bytes" in f for f in findings)
    assert any("the manifest's digest, size or path is not the file's" in f for f in findings)
    assert not ea.is_object(root, rel)


def test_a_file_the_manifest_does_not_list_fails_and_so_does_a_listed_file_that_is_gone(repo: tuple[Path, str, str]) -> None:
    root, _, rel = repo
    data = b"a note nobody described\n"
    (root / ea.OBJECTS / f"{ea.sha256(data)}.md").write_bytes(data)
    assert any("not in the manifest: nothing says what it is" in f for f in _findings(root))
    (root / ea.OBJECTS / f"{ea.sha256(data)}.md").unlink()
    (root / ea.ARCHIVE / "NOTES.md").write_text("loose\n")
    assert any("neither the manifest, the index nor an object" in f for f in _findings(root))
    (root / ea.ARCHIVE / "NOTES.md").unlink()
    assert _findings(root) == []
    (root / rel).unlink()
    assert any("is in the manifest and not in" in f for f in _findings(root))


def test_a_report_must_be_about_a_commit_of_this_history_that_it_names(repo: tuple[Path, str, str]) -> None:
    root, sha, _ = repo
    manifest = _manifest(root)
    entry = next(e for e in manifest["objects"] if e["kind"] == ea.REPORT)
    entry["describes"]["commit"] = "9" * 40
    _rewrite(root, manifest)
    findings = _findings(root)
    assert any("its text does not name that commit" in f for f in findings)
    assert any("is not in this clone" in f for f in findings)
    entry["describes"]["commit"] = sha[:12]
    _rewrite(root, manifest)
    assert any("as full ids" in f for f in _findings(root))


def test_a_report_about_another_line_of_history_is_refused(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, _ = repo
    _git(root, "checkout", "-q", "--orphan", "other")
    other = _commit(root, "elsewhere")
    report = tmp_path / "other.md"
    report.write_text(f"about {sha[:12]}\n")
    with pytest.raises(SystemExit, match="another line of history"):
        ea.add_report(root, report, role="integration-report", wave=2, branch="main", commit=sha, title=None)
    assert other != sha
    # and the gate says the same of an archive carried onto such a line
    assert any("HEAD does not descend from the commit it is about" in f for f in _findings(root))


def test_add_refuses_a_file_that_does_not_name_its_commit_and_the_same_bytes_twice(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, rel = repo
    silent = tmp_path / "silent.md"
    silent.write_text("a report about nothing in particular\n")
    with pytest.raises(SystemExit, match="does not name"):
        ea.add_report(root, silent, role="independent-verifier-report", wave=1, branch="integrated", commit=sha, title=None)
    with pytest.raises(SystemExit, match="already archived"):
        ea.add_report(root, root / rel, role="independent-verifier-report", wave=1, branch="integrated", commit=sha, title=None)
    with pytest.raises(SystemExit, match="full 40-character"):
        ea.add_report(root, silent, role="independent-verifier-report", wave=1, branch="integrated", commit=sha[:12], title=None)


def test_every_run_a_report_names_needs_an_observation_in_the_archive(repo: tuple[Path, str, str]) -> None:
    root, sha, _ = repo
    manifest = _manifest(root)
    dropped = next(e for e in manifest["objects"] if e["kind"] == ea.RUN and e["title"] == f"run {RUN_B}")
    manifest["objects"].remove(dropped)
    (root / dropped["object"]).unlink()
    _rewrite(root, manifest)
    findings = _findings(root)
    assert len(findings) == 1 and f"names run(s) {RUN_B}" in findings[0]
    # the run record is not accepted in its place: it drops old runs at the next retake
    (root / "docs").mkdir(exist_ok=True)
    (root / ea.CI_RUNS).write_text(json.dumps({"branches": {"integrated": {"runs": [{"id": RUN_B, "head_sha": sha, "conclusion": "failure"}]}}}))
    assert len(_findings(root)) == 1
    assert "none is held for" in ea.render(root, manifest)


def test_an_observation_must_agree_with_the_run_record_where_both_have_the_run(repo: tuple[Path, str, str]) -> None:
    root, sha, _ = repo
    (root / "docs").mkdir(exist_ok=True)
    def record(conclusion: str) -> str:
        return json.dumps({"branches": {"integrated": {"runs": [{"id": RUN_A, "head_sha": sha, "conclusion": conclusion}]}}, "remote_heads": {"heads": []}})

    (root / ea.CI_RUNS).write_text(record("success"))
    assert _findings(root) == []
    (root / ea.CI_RUNS).write_text(record("failure"))
    findings = _findings(root)
    assert len(findings) == 1 and f"run {RUN_A} is success" in findings[0] and "failure" in findings[0]


def test_an_unfinished_run_is_not_archived(repo: tuple[Path, str, str]) -> None:
    root, sha, _ = repo
    manifest = _manifest(root)
    entry = next(e for e in manifest["objects"] if e["kind"] == ea.RUN and e["title"] == f"run {RUN_B}")
    (root / entry["object"]).unlink()
    data = ea._dump(_api_run(RUN_B, sha, status="in_progress", conclusion=None)).encode()
    entry.update(object=f"{ea.OBJECTS}/{ea.sha256(data)}.json", sha256=ea.sha256(data), bytes=len(data))
    (root / entry["object"]).write_bytes(data)
    _rewrite(root, manifest)
    findings = _findings(root)
    assert len(findings) == 1 and "was in_progress when observed" in findings[0]


def test_an_observation_is_filed_under_a_report_that_names_its_run_and_only_once(repo: tuple[Path, str, str]) -> None:
    root, sha, _ = repo
    with pytest.raises(SystemExit, match="no archived report names run"):
        ea.file_observation(root, _api_run(46000000009, sha), for_object=None)
    with pytest.raises(SystemExit, match="already has an observation"):
        ea.file_observation(root, {**_api_run(RUN_A, sha), "retrieved_utc": "2026-02-02T00:00:00Z"}, for_object=None)
    manifest = _manifest(root)
    next(e for e in manifest["objects"] if e["kind"] == ea.RUN)["backs"] = []
    _rewrite(root, manifest)
    assert any("is not named by the report(s) the manifest files it under" in f for f in _findings(root))


def test_a_run_on_a_commit_the_clone_lacks_is_a_note_not_a_finding(repo: tuple[Path, str, str]) -> None:
    root, _, _ = repo
    manifest = _manifest(root)
    entry = next(e for e in manifest["objects"] if e["kind"] == ea.RUN and e["title"] == f"run {RUN_A}")
    (root / entry["object"]).unlink()
    data = ea._dump(_api_run(RUN_A, "1" * 40)).encode()
    entry.update(object=f"{ea.OBJECTS}/{ea.sha256(data)}.json", sha256=ea.sha256(data), bytes=len(data))
    (root / entry["object"]).write_bytes(data)
    _rewrite(root, manifest)
    findings, notes = ea.check(root)
    assert findings == []
    assert any(f"run(s) {RUN_A} ran on commits this clone does not have" in n for n in notes)


def test_the_index_is_the_rendering_and_nothing_else(repo: tuple[Path, str, str]) -> None:
    root, sha, rel = repo
    index = root / ea.INDEX
    text = index.read_text()
    assert f"`{sha}`" in text and f"| {RUN_B} |" in text and "completed / failure" in text and "validate: Run make validate" in text
    assert "None of these files describes the tree it sits in" in text
    index.write_text(text.replace("completed / failure", "completed / success"))
    findings = _findings(root)
    assert len(findings) == 1 and "is not the rendering" in findings[0]
    assert ea.main(["--root", str(root), "--render"]) == 0
    assert index.read_text() == text and ea.main(["--root", str(root), "--check"]) == 0


def test_a_citation_of_an_object_that_is_not_there_fails(repo: tuple[Path, str, str]) -> None:
    root, _, rel = repo
    (root / "NOTE.md").write_text(f"See {rel} and {ea.OBJECTS}/{'f' * 64}.md.\n")
    _git(root, "add", "NOTE.md")
    findings = _findings(root)
    assert len(findings) == 1 and findings[0].startswith(f"NOTE.md cites {ea.OBJECTS}/{'f' * 64}.md")


def test_what_is_kept_of_a_run_names_no_person_and_no_runner() -> None:
    body = _api_run(RUN_A, "2" * 40)
    flat = json.dumps(body)
    assert "someone" not in flat and "runner_name" not in flat and "actor" not in flat
    assert body["jobs"][0]["steps"] == [{"name": "Run make validate", "conclusion": "success"}]
    assert body["artifacts"][0]["digest"] == "sha256:" + "0" * 64


def test_a_log_excerpt_is_the_matching_lines_and_the_digest_of_the_whole_log() -> None:
    log = b"one\ngate: DRIFT data/x.json\nthree\ngate: REFUSING\n"
    block = ea.excerpt(log, r"gate: (DRIFT|REFUSING)")
    assert block["matched"] == [{"line": 2, "text": "gate: DRIFT data/x.json"}, {"line": 4, "text": "gate: REFUSING"}]
    assert block["log_sha256"] == ea.sha256(log) and block["log_bytes"] == len(log) and block["log_lines"] == 4


def test_a_kept_log_line_that_does_not_match_its_pattern_fails(repo: tuple[Path, str, str]) -> None:
    root, sha, _ = repo
    manifest = _manifest(root)
    entry = next(e for e in manifest["objects"] if e["kind"] == ea.RUN and e["title"] == f"run {RUN_B}")
    (root / entry["object"]).unlink()
    body = _api_run(RUN_B, sha, conclusion="failure")
    body["log_excerpts"] = [{"job": "validate", "job_id": 1, **ea.excerpt(b"gate: DRIFT x\n", "DRIFT")}]
    body["log_excerpts"][0]["matched"][0]["text"] = "gate: fine"
    data = ea._dump(body).encode()
    entry.update(object=f"{ea.OBJECTS}/{ea.sha256(data)}.json", sha256=ea.sha256(data), bytes=len(data))
    (root / entry["object"]).write_bytes(data)
    _rewrite(root, manifest)
    assert any("a kept log line does not match the pattern" in f for f in _findings(root))


# --- the snapshot gate's rule C (scripts/snapshot_claims.py) --------------------------------


def test_an_archived_report_that_names_a_snapshot_is_classified_by_its_digest_alone(repo: tuple[Path, str, str]) -> None:
    root, _, rel = repo
    assert "AVAILABILITY" in (root / rel).read_text() and rel in sc.named_in(root)
    assert sc.classification_errors(root) == []
    # the exemption is the digest, not the directory
    current = root / ea.OBJECTS / "CURRENT-STATE.md"
    current.write_text("The Hub is fresh; see docs/AVAILABILITY.md.\n")
    _git(root, "add", "-A")
    errors = sc.classification_errors(root)
    assert len(errors) == 1 and errors[0].startswith(f"{ea.OBJECTS}/CURRENT-STATE.md names a dated snapshot")
    current.unlink()
    path = root / rel
    path.write_text(path.read_text() + "edited\n")
    assert any(e.startswith(f"{rel} names a dated snapshot") for e in sc.classification_errors(root))
    assert "SHA-256" in sc.ARCHIVED_OBJECT


# --- this repository ------------------------------------------------------------------------


def test_this_repository_s_archive_passes_and_holds_the_fifth_integration_report() -> None:
    findings, _ = ea.check(_REPO)
    assert findings == []
    manifest = _manifest(_REPO)
    roles = {(e["wave"], e["role"]) for e in manifest["objects"] if e["kind"] == ea.REPORT}
    assert {(5, "integration-report"), (5, "independent-verifier-report")} <= roles
    for entry in manifest["objects"]:
        assert ea.is_object(_REPO, entry["object"])


def test_the_run_the_fifth_integration_report_left_open_is_concluded_by_an_observation() -> None:
    manifest = _manifest(_REPO)
    report = next(e for e in manifest["objects"] if e["kind"] == ea.REPORT and e["role"] == "integration-report" and e["wave"] == 5)
    text = (_REPO / report["object"]).read_text()
    open_line = next(line for line in text.splitlines() if "in progress when written" in line)
    run_id = ea._run_ids(open_line)[0]
    entry, body = ea._observations(_REPO, manifest)[run_id]
    assert report["object"] in entry["backs"]
    assert body["run"]["head_sha"] == report["describes"]["commit"]
    assert body["run"]["status"] == "completed" and body["run"]["conclusion"] in ("success", "failure")
    assert f"| {run_id} |" in (_REPO / ea.INDEX).read_text()


def test_makefile_wires_the_gate_into_validate() -> None:
    makefile = (_REPO / "Makefile").read_text()
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert " check-evidence-archive " in validate
    assert "\tpython3 scripts/evidence_archive.py --check\n" in makefile
    assert "\tpython3 scripts/evidence_archive.py --render\n" in makefile
