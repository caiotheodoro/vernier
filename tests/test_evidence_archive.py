"""The evidence archive holds reports written outside the tree, unedited, and says of each which commit it is about.

`scripts/evidence_archive.py`, `docs/DECISIONS.md` D151. Each test builds the smallest
repository that has one property and says the gate fails for that reason and passes without
it; the last ones run the gate on this repository. No network: `observe_run` is not called,
its pure halves (`trim_run`, `excerpt`, `file_observation`) are.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import evidence_archive as ea  # noqa: E402
import snapshot_claims as sc  # noqa: E402
import validation_log as vlog  # noqa: E402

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


@pytest.fixture(autouse=True)
def _no_branch_from_the_workflow(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rule 11 reads the branch a workflow run is for. The small repositories below are of no integration; the tests of rule 11 pass `env`."""
    monkeypatch.delenv("GITHUB_HEAD_REF", raising=False)
    monkeypatch.delenv("GITHUB_REF_NAME", raising=False)
    monkeypatch.delenv("GITHUB_WORKSPACE", raising=False)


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


# --- D159: what later evidence says of a report, and archiving a whole wave -----------------


def _second_report(root: Path, tmp_path: Path, sha: str, text: str, *, role: str = "independent-verifier-report", wave: int = 1) -> str:
    source = tmp_path / f"second-{len(_manifest(root)['objects'])}.md"
    source.write_text(text)
    return ea.add_report(root, source, role=role, wave=wave, branch="integrated", commit=sha, title=None, now="2026-01-02T00:00:00Z")


def test_a_line_that_calls_a_run_unfinished_is_printed_with_how_the_run_ended(repo: tuple[Path, str, str]) -> None:
    root, sha, rel = repo
    manifest = _manifest(root)
    found = ea.unfinished_lines(root, manifest)
    assert [(entry["object"], number, named) for entry, number, _, named in found] == [(rel, 2, [str(RUN_A), str(RUN_B)])]
    text = ea.render(root, manifest)
    section = text.split("## Lines of a report that call a run unfinished")[1].split("\n## ")[0]
    assert f"Head {sha[:12]}. Run {RUN_A} succeeded; run {RUN_B} was in progress when written." in section
    assert f"- Run {RUN_B} on `{sha[:12]}` (`integrated`): completed / failure; failed steps: validate: Run make validate." in section
    assert f"- Run {RUN_A} on `{sha[:12]}` (`integrated`): completed / success; failed steps: none." in section


def test_a_run_on_the_report_s_commit_that_it_does_not_name_is_listed_under_it(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, rel = repo
    assert ea.unnamed_runs_on_commit(root, _manifest(root)) == []
    assert "## Runs on the commit a report is about that the report does not name" not in ea.render(root, _manifest(root))
    run_c = 46000000003
    _second_report(root, tmp_path, sha, f"verifier, head {sha[:7]}: run {run_c} failed on the head.\n")
    ea.file_observation(root, _api_run(run_c, sha, conclusion="failure"), for_object=None)
    manifest = _manifest(root)
    found = ea.unnamed_runs_on_commit(root, manifest)
    # The first report does not name run C; the second names neither A nor B. Each is told of the runs it missed.
    assert {(entry["object"], tuple(runs)) for entry, runs in found} >= {(rel, (str(run_c),))}
    section = ea.render(root, manifest).split("## Runs on the commit a report is about that the report does not name")[1].split("\n## ")[0]
    assert "**wave 1 integration report**" in section and f"Run {run_c} on `{sha[:12]}` (`integrated`): completed / failure" in section
    assert _findings(root) == []


def test_a_settlement_by_a_run_prints_the_object_s_fields_and_must_be_about_the_same_thing(repo: tuple[Path, str, str]) -> None:
    root, sha, rel = repo
    other = _commit(root, "later")
    run_d = 46000000004
    report_text = (root / rel).read_text()
    manifest = _manifest(root)
    # A run on another commit that the report does not name cannot be filed at all; put one in by hand.
    body = _api_run(run_d, other)
    data = ea._dump(body).encode()
    stray = ea._store(root, data, ".json")
    manifest["objects"].append({"object": stray, "sha256": ea.sha256(data), "bytes": len(data), "kind": ea.RUN, "title": f"run {run_d}", "backs": [rel], "source": {"retrieved_utc": body["retrieved_utc"]}})
    _rewrite(root, manifest)

    quote = f"run {RUN_B} was in progress when written."
    assert quote in report_text
    settlement = ea.settle(root, report=rel, quote=quote, by=str(RUN_B), log_line=None, job=None, by_quote=None, now="2026-01-03T00:00:00Z")
    assert settlement["kind"] == ea.SETTLED_BY_RUN and set(settlement) == {"report", "quote", "by", "kind", "recorded"}
    section = ea.render(root, _manifest(root)).split("## Sentences of a report that a later archived object settles")[1].split("\n## ")[0]
    assert quote in section and f"- Run {RUN_B} on `{sha[:12]}` (`integrated`): completed / failure" in section
    assert ea.settlement_errors(root, _manifest(root)) == []

    # Words the report does not have, in one line, character for character: refused, nothing written.
    before = (root / ea.MANIFEST).read_text()
    for bad in (f"run {RUN_B} was still running", f"Run {RUN_A} succeeded;  run", f"# report\nHead {sha[:12]}.", " run "):
        with pytest.raises(SystemExit, match="not, character for character, part of one line"):
            ea.settle(root, report=rel, quote=bad, by=str(RUN_B), log_line=None, job=None, by_quote=None)
    # A run that the quoted words do not name and that ran on another commit says nothing about them.
    with pytest.raises(SystemExit, match="is not named in the quoted words and did not run on the commit the report is about"):
        ea.settle(root, report=rel, quote="See docs/AVAILABILITY.md.", by=str(run_d), log_line=None, job=None, by_quote=None)
    assert (root / ea.MANIFEST).read_text() == before
    # A run on the report's own commit settles a sentence that does not name it.
    ea.settle(root, report=rel, quote="See docs/AVAILABILITY.md.", by=str(RUN_A), log_line=None, job=None, by_quote=None, now="2026-01-03T00:00:00Z")
    assert ea.settlement_errors(root, _manifest(root)) == []


def test_the_gate_refuses_a_settlement_edited_into_a_paraphrase_or_given_free_text(repo: tuple[Path, str, str]) -> None:
    root, _, rel = repo
    ea.settle(root, report=rel, quote=f"run {RUN_B} was in progress when written.", by=str(RUN_B), log_line=None, job=None, by_quote=None, now="2026-01-03T00:00:00Z")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "settled")
    assert _findings(root) == []
    good = _manifest(root)

    manifest = json.loads(json.dumps(good))
    manifest["settlements"][0]["quote"] = f"run {RUN_B} had not finished"
    _rewrite(root, manifest)
    assert any("its quote is not, character for character, part of one line of the report" in f for f in _findings(root))

    manifest = json.loads(json.dumps(good))
    manifest["settlements"][0]["note"] = "the run failed for an unrelated reason"
    _rewrite(root, manifest)
    assert any("field(s) note are not part of a settlement" in f for f in _findings(root))

    manifest = json.loads(json.dumps(good))
    manifest["settlements"][0]["by"] = f"{ea.OBJECTS}/{'0' * 64}.json"
    _rewrite(root, manifest)
    assert any("is not an object of this archive" in f for f in _findings(root))

    manifest = json.loads(json.dumps(good))
    manifest["settlements"].append(dict(manifest["settlements"][0]))
    _rewrite(root, manifest)
    assert any("recorded twice" in f for f in _findings(root))

    manifest = json.loads(json.dumps(good))
    manifest["settlements"][0]["kind"] = "opinion"
    _rewrite(root, manifest)
    assert any("kind 'opinion' is not one of" in f for f in _findings(root))

    _rewrite(root, good)
    assert _findings(root) == []


def test_a_settlement_by_a_log_line_prints_the_kept_line_and_needs_it_to_be_kept(repo: tuple[Path, str, str]) -> None:
    root, sha, rel = repo
    manifest = _manifest(root)
    entry = next(e for e in manifest["objects"] if e["title"] == f"run {RUN_B}")
    body = json.loads((root / entry["object"]).read_text())
    log = b"collected\n==== 3 failed, 10 passed in 2.00s ====\n"
    body["log_excerpts"] = [{"job": "validate", "job_id": 1, **ea.excerpt(log, r"\d+ failed")}]
    data = ea._dump(body).encode()
    (root / entry["object"]).unlink()
    entry.update(object=ea._store(root, data, ".json"), sha256=ea.sha256(data), bytes=len(data))
    _rewrite(root, manifest)

    quote = f"run {RUN_B} was in progress when written."
    settlement = ea.settle(root, report=rel, quote=quote, by=str(RUN_B), log_line=2, job=None, by_quote=None, now="2026-01-03T00:00:00Z")
    assert settlement["kind"] == ea.SETTLED_BY_LOG_LINE and settlement["job"] == "validate" and settlement["log_line"] == 2
    section = ea.render(root, _manifest(root)).split("## Sentences of a report that a later archived object settles")[1].split("\n## ")[0]
    assert f"Run {RUN_B} on `{sha[:12]}`, job `validate`, log line 2" in section and "  ==== 3 failed, 10 passed in 2.00s ====" in section
    with pytest.raises(SystemExit, match="line 1 is a kept line of 0 job log"):
        ea.settle(root, report=rel, quote=quote, by=str(RUN_B), log_line=1, job=None, by_quote=None)
    with pytest.raises(SystemExit, match="is not a kept log line of run"):
        ea.settle(root, report=rel, quote=quote, by=str(RUN_B), log_line=1, job="validate", by_quote=None)
    manifest = _manifest(root)
    manifest["settlements"][0]["log_line"] = 1
    _rewrite(root, manifest)
    assert any("line 1 of job 'validate' is not a kept log line" in f for f in ea.settlement_errors(root, manifest))


def test_a_settlement_by_another_report_quotes_it_and_needs_the_same_commit(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, rel = repo
    verifier = _second_report(root, tmp_path, sha, f"verifier, head {sha[:7]}.\n- check-x: ok; the integrator had not rerun it.\n")
    quote = "See docs/AVAILABILITY.md."
    settlement = ea.settle(root, report=rel, quote=quote, by=verifier, log_line=None, job=None, by_quote="check-x: ok; the integrator had not rerun it.", now="2026-01-03T00:00:00Z")
    assert settlement["kind"] == ea.SETTLED_BY_REPORT
    section = ea.render(root, _manifest(root)).split("## Sentences of a report that a later archived object settles")[1].split("\n## ")[0]
    assert "The wave 1 independent verifier report" in section and "about the same commit, line 2, says:" in section
    assert "  check-x: ok; the integrator had not rerun it." in section
    with pytest.raises(SystemExit, match="its evidence quote is not, character for character"):
        ea.settle(root, report=rel, quote=quote, by=verifier, log_line=None, job=None, by_quote="check-x passes")
    with pytest.raises(SystemExit, match="not by itself or by a run observation"):
        ea.settle(root, report=rel, quote=quote, by=rel, log_line=None, job=None, by_quote=quote)
    with pytest.raises(SystemExit, match="not by itself or by a run observation"):
        ea.settle(root, report=rel, quote=quote, by=str(RUN_A), log_line=None, job=None, by_quote="x")

    later = _commit(root, "later")
    about_later = _second_report(root, tmp_path, later, f"verifier, head {later[:7]}.\n- check-x: ok.\n", wave=2)
    with pytest.raises(SystemExit, match="is about another commit"):
        ea.settle(root, report=rel, quote=quote, by=about_later, log_line=None, job=None, by_quote="check-x: ok.")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "settled")
    assert _findings(root) == []


def test_archive_wave_adds_the_reports_observes_the_runs_and_can_be_run_again(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, _ = repo
    run_c, run_d = 46000000003, 46000000004
    integration = tmp_path / "next-integration.md"
    integration.write_text(f"integration of wave 2, head {sha[:7]}. Run {run_c} succeeded; run {run_d} was in progress.\n")
    verifier = tmp_path / "next-verifier.md"
    verifier.write_text(f"verifier of wave 2, head {sha[:7]}. Run {run_d} failed; run {RUN_A} is in the record.\n")
    files = [(integration, ea.ROLES[0]), (verifier, ea.ROLES[1])]
    asked: list[int] = []

    def observe(run_id: int, *, finished: bool) -> str:
        asked.append(run_id)
        if run_id == run_d and not finished:
            raise SystemExit(f"evidence-archive: run {run_id} is in_progress, not completed")
        return ea.file_observation(root, _api_run(run_id, sha, conclusion="failure" if run_id == run_d else "success"), for_object=None)

    done, missing = ea.archive_wave(root, wave=2, branch="integrated", commit=sha, files=files, log_lines=None, observe=lambda r: observe(r, finished=False), now="2026-01-02T00:00:00Z")
    # Only the runs the archive lacked were asked for; the unfinished one is named and nothing is stored for it.
    assert asked == [run_c, run_d] and len(missing) == 1 and missing[0].startswith(f"run {run_d}: ") and "in_progress" in missing[0]
    assert sum(line.startswith("archived ") for line in done) == 2
    assert ea.missing_observations(root, _manifest(root)) == [str(run_d)]
    assert any(f"run {run_d} is named by an archived report and has no observation" in line for line in ea.pending(root))
    assert any(f"names run(s) {run_d}" in f for f in _findings(root))
    assert (root / ea.INDEX).read_text() == ea.render(root, _manifest(root))

    asked.clear()
    done, missing = ea.archive_wave(root, wave=2, branch="integrated", commit=sha, files=files, log_lines=None, observe=lambda r: observe(r, finished=True), now="2026-01-02T00:00:00Z")
    assert asked == [run_d] and missing == []
    assert sum("is already archived" in line for line in done) == 2
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "wave 2")
    assert _findings(root) == [] and ea.pending(root) == ["wave 1 has no independent verifier report in the archive"]
    roles = {(e["wave"], e["role"]) for e in _manifest(root)["objects"] if e["kind"] == ea.REPORT}
    assert {(2, "integration-report"), (2, "independent-verifier-report")} <= roles

    before = (root / ea.MANIFEST).read_text()
    done, missing = ea.archive_wave(root, wave=2, branch="integrated", commit=sha, files=files, log_lines=None, observe=lambda r: observe(r, finished=True))
    assert missing == [] and (root / ea.MANIFEST).read_text() == before and asked == [run_d]


def test_pending_names_a_wave_that_has_one_report_only(repo: tuple[Path, str, str]) -> None:
    root, _, _ = repo
    assert ea.waves_without_a_role(_manifest(root)) == [(1, "independent-verifier-report")]
    assert ea.pending(root) == ["wave 1 has no independent verifier report in the archive"]
    assert ea.main(["--root", str(root), "pending"]) == 0
    _, notes = ea.check(root)
    assert "wave 1 has no independent verifier report in the archive" in notes


def test_a_commit_id_that_is_eleven_digits_and_a_letter_is_not_read_as_a_run() -> None:
    assert ea._run_ids("head 53058120030f, run 46000000001 and (46000000002).") == ["46000000001", "46000000002"]
    assert ea._run_ids("a53058120030 53058120030a 1.53058120030 530581200301") == []


def test_only_the_identifier_explicitly_called_a_hypothetical_run_is_not_an_evidence_reference() -> None:
    text = (
        "Run 46000000001 is evidence. The wording control was replaced with hypothetical run\n"
        "  99999999999 plus a negative pin; run 46000000002 remains a real reference.\n"
    )
    assert ea._run_ids(text) == ["46000000001", "46000000002"]
    assert ea._run_ids("Run 99999999999 completed failure.") == ["99999999999"]


def test_an_identifier_explicitly_called_an_artifact_is_not_a_run_reference() -> None:
    text = "Run 46000000001 is evidence; artifact `16025959894` is its validation-log zip, and artifact 16025959895 is named too."
    assert ea._run_ids(text) == ["46000000001"]
    assert ea._run_ids("The validation-log artifact is `16048120143`, while run 46000000001 is evidence.") == ["46000000001"]


# --- closing a wave: the derived record, the handoff block, and one command -------------------


def _handoff(root: Path) -> Path:
    path = root / ea.HANDOFF
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# handoff\n\n{ea.STATUS_BEGIN}\n{ea.STATUS_END}\n\nmore\n")
    return path


def test_a_wave_is_closed_only_with_both_reports_every_run_observed_and_a_finished_run_on_its_commit(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, _ = repo
    (only,) = ea.wave_closure(root, _manifest(root))
    assert only["wave"] == 1 and only["open"] == ["no independent verifier report"] and only["state"] == "open: no independent verifier report"
    assert [r["conclusion"] for r in only["runs_on_commit"]] == ["success", "failure"]
    _second_report(root, tmp_path, sha, f"verifier, head {sha[:7]}; run {RUN_A} is in the record.\n")
    (both,) = ea.wave_closure(root, _manifest(root))
    # closed with a failed run on the commit: closed is about the record, and the conclusion is printed beside it
    assert both["state"] == ea.CLOSED and both["runs_named"] == 2 and both["runs_lacking"] == []
    row = next(line for line in ea.render(root, _manifest(root)).splitlines() if line.startswith("| 1 | `"))
    assert row.endswith(f"| 2 / 2 | {RUN_A} completed / success, {RUN_B} completed / failure | closed |")

    later = _commit(root, "later")
    _second_report(root, tmp_path, later, f"integration of wave 2, head {later[:7]}; run 46000000009 was queued.\n", role="integration-report", wave=2)
    _second_report(root, tmp_path, later, f"verifier of wave 2, head {later[:7]}.\n", wave=2)
    second = ea.wave_closure(root, _manifest(root))[1]
    assert second["open"] == ["run(s) 46000000009 named and not observed", "no finished run on the commit it is about is observed"]
    ea.file_observation(root, _api_run(46000000009, later), for_object=None)
    assert ea.wave_closure(root, _manifest(root))[1]["state"] == ea.CLOSED
    # two reports of one wave about different commits are not one record
    _second_report(root, tmp_path, sha, f"a second verifier of wave 2, about {sha[:7]}.\n", wave=2)
    assert "its reports are about different commits" in ea.wave_closure(root, _manifest(root))[1]["open"]


def test_the_handoff_block_is_held_to_the_archive_and_to_a_merge_made_since(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, _ = repo
    # no handoff in the checkout: said, not compared
    findings, notes = ea.check(root)
    assert findings == [] and any("status block was NOT compared" in n for n in notes)
    path = root / ea.HANDOFF
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# handoff with no block\n")
    assert any("does not hold exactly one evidence-archive-status block" in f for f in _findings(root))
    with pytest.raises(SystemExit, match="exactly one evidence-archive-status block"):
        ea.write_status(root)
    _handoff(root)
    assert any("does not say what the archive holds at this commit" in f for f in _findings(root))
    block = ea.write_status(root)
    assert "wave 1: its integration report is about" in block and f"`{sha[:12]}`" in block and "**open: no independent verifier report**" in block
    assert f"{RUN_A} completed / success, {RUN_B} completed / failure" in block and ea.CURRENT in block
    assert path.read_text().startswith("# handoff\n\n") and path.read_text().endswith("\n\nmore\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "handoff")
    assert _findings(root) == []
    # a commit that is not a merge changes nothing: the block holds no count
    _commit(root, "plain")
    assert _findings(root) == []

    # an edit by hand that calls the open wave closed is refused
    path.write_text(path.read_text().replace("**open: no independent verifier report**", "**closed**"))
    assert any("does not say what the archive holds" in f for f in _findings(root))
    ea.write_status(root)

    # a merge since the commit the newest wave is about: the handoff has to say the archive predates it
    _git(root, "checkout", "-q", "-b", "worker")
    _commit(root, "work")
    _git(root, "checkout", "-q", "main")
    _commit(root, "elsewhere")
    _git(root, "merge", "-q", "--no-ff", "-m", "merge worker", "worker")
    findings = _findings(root)
    assert len(findings) == 1 and "**The archive predates an integration:**" in findings[0]
    assert ea.BEHIND in ea.write_status(root) and _findings(root) == []

    # a new report moves the newest wave, and the block with it
    head = _git(root, "rev-parse", "HEAD")
    _second_report(root, tmp_path, head, f"integration of wave 2, head {head[:7]}.\n", role="integration-report", wave=2)
    assert any("does not say what the archive holds" in f for f in _findings(root))
    assert "wave 2" in ea.write_status(root) and ea.CURRENT in ea.status_block(root, _manifest(root))[0]  # type: ignore[operator]


def test_the_block_of_another_history_says_so(repo: tuple[Path, str, str]) -> None:
    root, _, _ = repo
    _handoff(root)
    _git(root, "checkout", "-q", "--orphan", "other")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "unrelated root")
    block, word = ea.status_block(root, _manifest(root))
    assert word == ea.FOREIGN and block is not None and "this commit does not descend from that one" in block


def test_close_wave_derives_the_commit_or_refuses_and_reports_what_keeps_the_wave_open(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, _ = repo
    path = _handoff(root)
    later = _commit(root, "later")
    run_c = 46000000005
    reports = tmp_path / "w2-reports"
    reports.mkdir()
    integration = reports / f"{ea.PROJECT}-integration.md"
    verifier = reports / f"{ea.PROJECT}-verifier.md"
    integration.write_text(f"integration of wave 2, base {sha}, head {later}. Run {run_c} was in_progress; unobserved.\n")
    verifier.write_text(f"verifier of wave 2: fresh clone at {later}. Run {run_c} is success.\n")
    files = [(integration, ea.ROLES[0]), (verifier, ea.ROLES[1])]
    # the base is named by one report only; the head by both
    assert ea.derive_commit(root, [integration, verifier]) == later

    def observe(run_id: int, *, finished: bool) -> str:
        if not finished:
            raise SystemExit(f"evidence-archive: run {run_id} is in_progress, not completed")
        return ea.file_observation(root, _api_run(run_id, later), for_object=None)

    done, still_open = ea.close_wave(root, wave=2, files=files, branch=None, commit=None, log_lines=None, observe=lambda r: observe(r, finished=False), now="2026-01-03T00:00:00Z")
    assert f"wave 2 is about {later[:12]} of hillclimb/w2-integrated-{ea.PROJECT}" in done
    assert still_open[0].startswith(f"run {run_c}: ") and f"run(s) {run_c} named and not observed" in still_open and "no finished run on the commit it is about is observed" in still_open
    assert "**open: " in path.read_text() and "none observed" in path.read_text()
    # the same command again, once the run has finished
    done, still_open = ea.close_wave(root, wave=2, files=files, branch=None, commit=None, log_lines=None, observe=lambda r: observe(r, finished=True), now="2026-01-03T00:00:00Z")
    assert still_open == [] and sum("is already archived" in line for line in done) == 2
    assert "wave 2" in path.read_text() and "**closed**" in path.read_text() and f"{run_c} completed / success" in path.read_text()
    entry = next(e for e in _manifest(root)["objects"] if e["kind"] == ea.REPORT and e["wave"] == 2 and e["role"] == ea.ROLES[0])
    assert entry["describes"] == {"branch": f"hillclimb/w2-integrated-{ea.PROJECT}", "commit": later}
    # the line the old pattern missed is derived now
    assert any(entry_["object"] == entry["object"] and named == [str(run_c)] for entry_, _, _, named in ea.unfinished_lines(root, _manifest(root)))
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "closed")
    assert _findings(root) == []

    # it refuses rather than pick: two ids named by every report, then none
    both = tmp_path / "both.md"
    both.write_text(f"about {sha} and {later}\n")
    with pytest.raises(SystemExit, match=r"2 full commit id\(s\).*--describes-commit"):
        ea.derive_commit(root, [both])
    short = tmp_path / "short.md"
    short.write_text(f"about {later[:12]} only\n")
    with pytest.raises(SystemExit, match=r"0 full commit id\(s\)"):
        ea.derive_commit(root, [both, short])
    unknown = tmp_path / "unknown.md"
    unknown.write_text("about " + "0123456789" * 4 + "\n")
    with pytest.raises(SystemExit, match=r"0 full commit id\(s\)"):
        ea.derive_commit(root, [unknown])
    with pytest.raises(SystemExit, match="not a file"):
        ea.close_wave(root, wave=3, files=[(tmp_path / "absent.md", ea.ROLES[0])], branch=None, commit=None, log_lines=None)


def test_the_words_for_an_unfinished_run_include_github_s_own_spelling() -> None:
    for phrase in ("were all in_progress at 06:20", "expected green but unobserved", "none read to completion", "was in progress", "in-progress"):
        assert ea._UNFINISHED.search(phrase), phrase
    for phrase in ("completed / success", "observed and archived", "progress was made"):
        assert not ea._UNFINISHED.search(phrase), phrase


def test_a_wave_completion_observation_is_explicit_exact_and_not_report_backing(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, integration = repo
    run_c = 46000000009
    # One role alone is not a wave-completion filing, and neither is a run of another commit.
    with pytest.raises(SystemExit, match="one report of each role"):
        ea.file_observation(root, _api_run(run_c, sha), for_object=None, closes_wave=1)
    verifier = _second_report(root, tmp_path, sha, f"verifier, head {sha[:7]}; run {RUN_A} is in the record.\n")
    wrong_commit = _api_run(run_c, "1" * 40)
    with pytest.raises(SystemExit, match="head commit"):
        ea.file_observation(root, wrong_commit, for_object=None, closes_wave=1)

    rel = ea.file_observation(root, _api_run(run_c, sha, conclusion="failure"), for_object=None, closes_wave=1)
    entry = next(e for e in _manifest(root)["objects"] if e["object"] == rel)
    assert entry["backs"] == [] and entry["closes_wave"] == 1
    assert set(entry["closure_for"]) == {integration, verifier}
    body = json.loads((root / rel).read_text())
    assert ea.closure_filing_errors(_manifest(root), entry, body) == []
    (root / ea.INDEX).write_text(ea.render(root, _manifest(root)))
    assert _findings(root) == []
    assert "## Wave-completion observations" in (root / ea.INDEX).read_text()
    # It closes the record without pretending either report named the run.
    closure = next(c for c in ea.wave_closure(root, _manifest(root)) if c["wave"] == 1)
    assert closure["state"] == ea.CLOSED and str(run_c) in {r["id"] for r in closure["runs_on_commit"]}
    assert any(str(run_c) in runs for _report, runs in ea.unnamed_runs_on_commit(root, _manifest(root)))
    # Removing one side of the explicit filing is a gate failure, not silent backing.
    manifest = _manifest(root)
    entry = next(e for e in manifest["objects"] if e["object"] == rel)
    entry["closure_for"] = [integration]
    _rewrite(root, manifest)
    assert any("wave-completion filing is invalid" in finding and "one report of each role" in finding for finding in _findings(root))


def test_completion_listing_observes_finished_exact_head_runs_and_skips_unfinished_or_known(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, _ = repo
    _second_report(root, tmp_path, sha, f"verifier, head {sha[:7]}; run {RUN_A} is in the record.\n")
    run_c, run_d, run_e = 46000000010, 46000000011, 46000000012
    asked: list[int] = []

    def listed(branch: str, commit: str) -> list[dict[str, Any]]:
        assert branch == "integrated" and commit == sha
        return [
            {"id": run_c, "status": "completed", "conclusion": "failure"},
            {"id": run_d, "status": "in_progress", "conclusion": None},
            {"id": run_e, "status": "completed", "conclusion": None},
        ]

    def observe(run_id: int) -> str:
        asked.append(run_id)
        return ea.file_observation(root, _api_run(run_id, sha, conclusion="failure"), for_object=None, closes_wave=1)

    done, missing = ea.observe_completion_runs(root, wave=1, branch="integrated", commit=sha, log_lines=None, list_runs=listed, observe=observe)
    assert asked == [run_c] and missing == [] and any(f"run {run_c} observed for wave-1 completion" in line for line in done)
    assert str(run_c) in ea._observations(root, _manifest(root))
    # A second pass writes nothing and asks nothing for the observation already held.
    done, missing = ea.observe_completion_runs(root, wave=1, branch="integrated", commit=sha, log_lines=None, list_runs=listed, observe=observe)
    assert asked == [run_c] and done == [] and missing == []


def test_close_wave_completion_listing_closes_a_run_the_reports_could_not_name(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, _ = repo
    _handoff(root)
    later = _commit(root, "wave-two-head")
    run_c = 46000000013
    branch = f"hillclimb/w2-integrated-{ea.PROJECT}"
    reports = tmp_path / "completion-reports"
    reports.mkdir()
    integration = reports / f"{ea.PROJECT}-integration.md"
    verifier = reports / f"{ea.PROJECT}-verifier.md"
    integration.write_text(f"integration of wave 2 at {later}; the hosted run had not finished when written.\n")
    verifier.write_text(f"verifier of wave 2 at {later}; no finished hosted run is named here.\n")
    files = [(integration, ea.ROLES[0]), (verifier, ea.ROLES[1])]

    def listed(given_branch: str, commit: str) -> list[dict[str, Any]]:
        assert given_branch == branch and commit == later
        return [{"id": run_c, "status": "completed", "conclusion": "failure"}]

    def observe_completion(run_id: int) -> str:
        body = _api_run(run_id, later, conclusion="failure")
        body["run"]["head_branch"] = branch
        return ea.file_observation(root, body, for_object=None, closes_wave=2)

    done, still_open = ea.close_wave(
        root,
        wave=2,
        files=files,
        branch=None,
        commit=None,
        log_lines=None,
        completion_runs=listed,
        observe_completion=observe_completion,
        now="2026-01-03T00:00:00Z",
    )
    assert still_open == [] and any(f"run {run_c} observed for wave-2 completion" in line for line in done)
    closure = next(c for c in ea.wave_closure(root, _manifest(root)) if c["wave"] == 2)
    assert closure["state"] == ea.CLOSED and closure["runs_on_commit"] == [{"id": str(run_c), "status": "completed", "conclusion": "failure"}]
    assert (root / ea.INDEX).read_text() == ea.render(root, _manifest(root))
    assert "## Wave-completion observations" in (root / ea.INDEX).read_text()
    entry = next(e for e in _manifest(root)["objects"] if e["kind"] == ea.RUN and e["title"] == f"run {run_c}")
    assert entry["backs"] == [] and len(entry["closure_for"]) == 2


def test_listing_runs_on_a_commit_reads_pages_until_githubs_count() -> None:
    asked: list[str] = []

    def get(url: str) -> tuple[int, Any]:
        asked.append(url)
        page = int(url.rsplit("page=", 1)[1])
        batch = [{"id": 46000000020 + page}] if page == 1 else []
        return 200, {"total_count": 1, "workflow_runs": batch}

    assert len(ea.list_runs_on_commit("integrated", "a" * 40, get=get)) == 1
    assert len(asked) == 1 and "branch=integrated" in asked[0] and f"head_sha={'a' * 40}" in asked[0]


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


def test_the_narrowed_run_id_pattern_reads_every_archived_report_run_reference_except_marked_synthetic_controls() -> None:
    former = re.compile(r"(?<![\d.])\d{11}(?![\d.])")  # D151's pattern, before D159

    def former_run_reference_ids(text: str) -> list[str]:
        """The old digit-only matches, apart from digit runs embedded in a hexadecimal digest."""
        ids = []
        for match in former.finditer(text):
            before = text[match.start() - 1] if match.start() else ""
            after = text[match.end()] if match.end() < len(text) else ""
            if before.lower() in "abcdef" or after.lower() in "abcdef":
                continue  # e.g. a digit run inside the wave-24 publish-plan sha256 pin is not a run reference
            ids.append(match.group())
        return sorted(set(ids))

    reports = [e for e in _manifest(_REPO)["objects"] if e["kind"] == ea.REPORT]
    assert reports
    for report in reports:
        text = (_REPO / report["object"]).read_text()
        hypothetical = set(ea._HYPOTHETICAL_RUN_ID.findall(text))
        artifacts = set(ea._ARTIFACT_ID.findall(text))
        assert ea._run_ids(text) == sorted(set(former_run_reference_ids(text)) - hypothetical - artifacts), report["title"]


def test_the_sixth_wave_s_reports_are_held_and_the_integration_report_s_status_is_answered_from_objects() -> None:
    manifest = _manifest(_REPO)
    by_role = {e["role"]: e for e in manifest["objects"] if e["kind"] == ea.REPORT and e["wave"] == 6}
    assert set(by_role) == {"integration-report", "independent-verifier-report"}
    integration, verifier = by_role["integration-report"], by_role["independent-verifier-report"]
    assert integration["describes"]["commit"] == verifier["describes"]["commit"]
    observations = ea._observations(_REPO, manifest)
    # the run it called in progress is concluded, by derivation
    unfinished = [(line, named) for entry, _, line, named in ea.unfinished_lines(_REPO, manifest) if entry["object"] == integration["object"]]
    assert unfinished
    for _, named in unfinished:
        for run_id in named:
            assert observations[run_id][1]["run"]["status"] == "completed"
    # the run on its head, which it does not name, is listed under it, by derivation
    unnamed = [runs for entry, runs in ea.unnamed_runs_on_commit(_REPO, manifest) if entry["object"] == integration["object"]]
    assert unnamed and all(observations[run_id][1]["run"]["head_sha"] == integration["describes"]["commit"] for runs in unnamed for run_id in runs)
    # and the pairings a person recorded quote both objects and nothing else
    settlements = [s for s in manifest["settlements"] if s["report"] == integration["object"]]
    assert settlements and ea.settlement_errors(_REPO, manifest) == []
    assert {s["kind"] for s in settlements} == set(ea.SETTLEMENT_KINDS)
    assert any(s["by"] == verifier["object"] for s in settlements)
    index = (_REPO / ea.INDEX).read_text()
    for settlement in settlements:
        assert settlement["quote"] in index
        assert settlement.get("by_quote", "") in index
    assert ea.missing_observations(_REPO, manifest) == []


def test_makefile_wires_the_gate_into_validate() -> None:
    makefile = (_REPO / "Makefile").read_text()
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert " check-evidence-archive " in validate
    assert "\tpython3 scripts/evidence_archive.py --check\n" in makefile
    assert "\tpython3 scripts/evidence_archive.py --render\n" in makefile
    assert "\tpython3 scripts/evidence_archive.py archive-wave --wave $(WAVE) " in makefile
    assert "\tpython3 scripts/evidence_archive.py pending\n" in makefile


def test_the_seventh_wave_is_closed_and_its_integration_report_s_stale_status_is_answered() -> None:
    manifest = _manifest(_REPO)
    by_role = {e["role"]: e for e in manifest["objects"] if e["kind"] == ea.REPORT and e["wave"] == 7}
    assert set(by_role) == set(ea.ROLES)
    integration, verifier = by_role["integration-report"], by_role["independent-verifier-report"]
    commit = integration["describes"]["commit"]
    closure = next(c for c in ea.wave_closure(_REPO, manifest) if c["wave"] == 7)
    assert closure["state"] == ea.CLOSED and closure["commits"] == [commit] and closure["runs_lacking"] == []
    observations = ea._observations(_REPO, manifest)
    # the head's run: the report called it in_progress and unobserved; it is on record, read from the object
    text = (_REPO / integration["object"]).read_text()
    stale = next(line for line in text.splitlines() if "expected green but unobserved" in line)
    on_head = [run_id for run_id in ea._run_ids(stale) if observations[run_id][1]["run"]["head_sha"] == commit]
    assert len(on_head) == 1
    assert closure["runs_on_commit"] == [{"id": on_head[0], "status": "completed", "conclusion": observations[on_head[0]][1]["run"]["conclusion"]}]
    assert any(entry["object"] == integration["object"] and line == stale for entry, _, line, _ in ea.unfinished_lines(_REPO, manifest))
    # the pairings: the run, and the verifier's words about the same commit
    settlements = [s for s in manifest["settlements"] if s["report"] == integration["object"]]
    assert {s["kind"] for s in settlements} == {ea.SETTLED_BY_RUN, ea.SETTLED_BY_REPORT}
    assert any(s["by"] == observations[on_head[0]][0]["object"] and s["quote"] in stale for s in settlements)
    assert any(s["by"] == verifier["object"] and "NOT done" in s["quote"] for s in settlements)
    assert ea.settlement_errors(_REPO, manifest) == []
    # the handoff's block is the derived one, and names that run with the conclusion the object holds
    findings, notes = ea.status_errors(_REPO, manifest)
    assert findings == []
    # (it named wave 7's run while wave 7 was the newest wave held; it names the newest wave's, whichever that is)
    newest = ea.wave_closure(_REPO, manifest)[-1]
    assert newest["wave"] >= 8
    if any("the handoff says where the archive stands" in n for n in notes):
        block = ea._split_handoff((_REPO / ea.HANDOFF).read_text())
        assert block is not None and f"wave {newest['wave']}:" in block[1] and ea._runs_phrase(newest["runs_on_commit"]) in block[1]
    # and wave 7's run, with the conclusion the object holds, is still in the index's row for the wave
    row = next(line for line in (_REPO / ea.INDEX).read_text().splitlines() if line.startswith(f"| 7 | `{commit[:12]}` |"))
    assert f"{on_head[0]} completed / {observations[on_head[0]][1]['run']['conclusion']}" in row and row.endswith("| closed |")


def test_makefile_wires_the_closure_commands() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "\tpython3 scripts/evidence_archive.py close-wave --wave $(WAVE) $(if $(REPORTS),--reports-dir $(REPORTS)) " in makefile
    assert "\tpython3 scripts/evidence_archive.py status --write\n" in makefile
    # BRANCH has a default in this Makefile (the checked-out branch): the closing command must not take it for the wave's
    close = next(line for line in makefile.splitlines() if "evidence_archive.py close-wave" in line)
    assert "$(BRANCH)" not in close and "--describes-branch $(ABOUT_BRANCH)" in close and "--describes-commit $(ABOUT_COMMIT)" in close
    phony = next(line for line in makefile.splitlines() if "check-evidence-archive evidence-archive-index" in line)
    assert " evidence-archive-close evidence-archive-status " in phony


# --- rule 10: a file a report cites ----------------------------------------------------------


def _log(tmp_path: Path, name: str = "validate.log", text: str = "pytest: 3 passed\nRC=0\n") -> Path:
    path = tmp_path / "scratch" / name
    path.parent.mkdir(exist_ok=True)
    if vlog.is_validation_log_name(name) and not text.startswith(vlog.FORMAT):
        text = (
            f"{vlog.FORMAT} start=2026-01-01T00:00:00Z head={'0' * 40} python=Python 3.11.18 "
            f"python_executable=/usr/bin/python3 cwd=/tmp/repo worktree=clean command=make validate\n{text}"
            f"{vlog.FORMAT} rc=0 end=2026-01-01T00:00:01Z\n"
        )
    path.write_text(text)
    return path


def _citing_report(root: Path, tmp_path: Path, sha: str) -> str:
    return _second_report(root, tmp_path, sha, f"about {sha[:12]}\nFull run: rc 0 (`.git/scratch/validate.log`). The failed record is kept at `.git/scratch/failed/`.\n")


def test_a_cited_file_is_archived_under_the_words_the_report_gives_it(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, _ = repo
    report = _citing_report(root, tmp_path, sha)
    log = _log(tmp_path)
    rel = ea.add_cited(root, log, cited_by=report, cited_as=".git/scratch/validate.log", now="2026-01-02T00:00:00Z")
    assert rel == f"{ea.OBJECTS}/{ea.sha256(log.read_bytes())}.log" and (root / rel).read_bytes() == log.read_bytes()
    entry = next(e for e in _manifest(root)["objects"] if e["kind"] == ea.CITED)
    assert entry["cited_by"] == report and entry["cited_as"] == ".git/scratch/validate.log" and entry["source"]["file_name"] == "validate.log"
    assert _findings(root) == []
    index = (root / ea.INDEX).read_text()
    assert "## Files a report cites, as found on the machine that wrote it" in index
    assert "| `.git/scratch/validate.log` | 2 | `validate.log` |" in index
    assert "That the author read these bytes is not shown" in index
    # a directory the report names holds a file under its own name
    inside = _log(tmp_path, "journal.json", "{}\n")
    ea.add_cited(root, inside, cited_by=report, cited_as=".git/scratch/failed/", now="2026-01-02T00:00:00Z")
    assert _findings(root) == []
    assert any("2 cited file(s)" in note for note in ea.check(root)[1])


def test_add_cited_refuses_a_file_the_report_does_not_name_and_one_that_is_not_small_text(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, rel = repo
    report = _citing_report(root, tmp_path, sha)
    before = (root / ea.MANIFEST).read_text()
    with pytest.raises(SystemExit, match="does not cite this file under that name"):
        ea.add_cited(root, _log(tmp_path, "other.log"), cited_by=report, cited_as=None)
    with pytest.raises(SystemExit, match="neither end with the file's name"):
        ea.add_cited(root, _log(tmp_path, "other.log"), cited_by=report, cited_as=".git/scratch/validate.log")
    with pytest.raises(SystemExit, match="does not cite this file under that name"):  # the fixture's report does not name it
        ea.add_cited(root, _log(tmp_path), cited_by=rel, cited_as=None)
    with pytest.raises(SystemExit, match="a cited file is at most"):
        ea.add_cited(root, _log(tmp_path, text="x" * (ea.CITED_MAX_BYTES + 1)), cited_by=report, cited_as=None)
    with pytest.raises(SystemExit, match="ends in one of"):
        ea.add_cited(root, _log(tmp_path, "validate.bin"), cited_by=report, cited_as=None)
    binary = tmp_path / "scratch" / "validate.log"
    binary.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(UnicodeDecodeError):
        ea.add_cited(root, binary, cited_by=report, cited_as=None)
    run = next(e for e in _manifest(root)["objects"] if e["kind"] == ea.RUN)
    with pytest.raises(SystemExit, match="names 0 object"):
        ea.add_cited(root, _log(tmp_path), cited_by=run["object"], cited_as=None)
    assert (root / ea.MANIFEST).read_text() == before
    assert _findings(root) == []  # nothing was stored on any refusal


def test_the_gate_refuses_a_cited_file_refiled_reworded_or_edited(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, sha, first = repo
    report = _citing_report(root, tmp_path, sha)
    rel = ea.add_cited(root, _log(tmp_path), cited_by=report, cited_as=None, now="2026-01-02T00:00:00Z")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "cited")
    assert _findings(root) == []

    def with_entry(**changes: Any) -> list[str]:
        manifest = _manifest(root)
        entry = next(e for e in manifest["objects"] if e["kind"] == ea.CITED)
        entry.update(changes)
        _rewrite(root, manifest)
        return _findings(root)

    original = _manifest(root)
    assert any("does not cite this file under that name" in f for f in with_entry(cited_by=first))  # a report that does not name it
    assert any("is not one" in f for f in with_entry(cited_by=rel))  # not a report
    assert any("does not cite this file under that name" in f for f in with_entry(cited_by=report, cited_as="the full run's log"))
    assert any("neither end with the file's name" in f for f in with_entry(cited_as="Full run: rc 0"))  # words of the report, not a name
    assert any("not a cited file as `add-cited` writes one" in f for f in with_entry(cited_as="validate.log", source={"file_name": "validate.log", "written": "by the verifier, who read it"}))
    assert any("archived at as a full id" in f for f in with_entry(source=dict(next(e for e in original["objects"] if e["kind"] == ea.CITED)["source"]), archived={"at_commit": sha[:12], "utc": "x"}))
    _rewrite(root, original)
    assert _findings(root) == []
    (root / rel).write_text("pytest: 3 passed\nRC=0\nand a line added later\n")
    assert any("is not named by the SHA-256 of its bytes" in f for f in _findings(root))


# --- rule 11: an integration does not close on an unarchived predecessor ---------------------


def _closed_wave(root: Path, tmp_path: Path, wave: int, run_id: int) -> str:
    """Commit, then archive both reports of `wave` about that commit, naming one finished run on it."""
    sha = _commit(root, f"w{wave}")
    for role in ea.ROLES:
        _second_report(root, tmp_path, sha, f"{role} of wave {wave} about {sha[:12]}; run {run_id} succeeded\n", role=role, wave=wave)
    ea.file_observation(root, _api_run(run_id, sha), for_object=None)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", f"archive w{wave}")
    return sha


def _record_runs_of(root: Path, *branches: str) -> None:
    (root / "docs").mkdir(exist_ok=True)
    (root / ea.CI_RUNS).write_text(json.dumps({"branches": {branch: {"runs": []} for branch in branches}, "remote_heads": {"heads": []}}))


def test_which_integration_a_tree_is_of_is_read_from_the_run_record_the_workflow_and_the_checkout(repo: tuple[Path, str, str]) -> None:
    root, _, _ = repo
    assert ea.integration_wave(root, env={})[0] is None
    assert ea.lag_errors(root, _manifest(root), env={})[0] == []
    _record_runs_of(root, "main", "hillclimb/w6-integrated-vernier", "hillclimb/w7/vernier-some-lane", "hillclimb/w5-integrated-vernier")
    wave, where = ea.integration_wave(root, env={})
    assert wave == 6 and ea.CI_RUNS in where  # a worker branch of wave 7 is not an integration of it
    assert ea.integration_wave(root, env={"GITHUB_REF_NAME": "hillclimb/w9-integrated-vernier"}) == (9, "$GITHUB_REF_NAME")
    assert ea.integration_wave(root, env={"GITHUB_HEAD_REF": "hillclimb/w8-integrated-vernier", "GITHUB_REF_NAME": "12/merge"})[0] == 8
    assert ea.integration_wave(root, env={"GITHUB_REF_NAME": "hillclimb/w9-integrated-lacuna"})[0] == 6  # another project's branch
    assert ea.integration_wave(root, env={"GITHUB_REF_NAME": "x/hillclimb/w9-integrated-vernier-2"})[0] == 6  # the whole name, not part of one
    _git(root, "checkout", "-q", "-b", "hillclimb/w10-integrated-vernier")
    wave, where = ea.integration_wave(root, env={})
    assert wave == 10 and where == "the branch checked out"


def test_an_integration_cannot_close_on_an_unarchived_predecessor(repo: tuple[Path, str, str], tmp_path: Path) -> None:
    root, _, _ = repo
    _closed_wave(root, tmp_path, 5, 46000000005)
    assert _findings(root) == []
    # the tree records the closing of wave 6: wave 5 is held and closed, nothing more is asked
    _record_runs_of(root, "hillclimb/w5-integrated-vernier", "hillclimb/w6-integrated-vernier")
    findings, notes = ea.check(root)
    assert findings == []
    assert any("the newest integration this tree is of is wave 6" in n and "waves 5 to 5 are closed" in n for n in notes)
    # the tree records the closing of wave 7 and nobody archived wave 6: the gate fails and names the command
    _record_runs_of(root, "hillclimb/w6-integrated-vernier", "hillclimb/w7-integrated-vernier")
    findings = _findings(root)
    assert len(findings) == 1
    assert "the record of wave 6 is not closed" in findings[0] and "no report of it is in the archive" in findings[0]
    assert "make evidence-archive-close WAVE=6 REPORTS=" in findings[0]
    assert ea.main(["--root", str(root), "--check"]) == 1
    # one report of the two is not the record
    sha = _commit(root, "w6")
    _second_report(root, tmp_path, sha, f"integration of wave 6 about {sha[:12]}; run 46000000006 succeeded\n", role="integration-report", wave=6)
    ea.file_observation(root, _api_run(46000000006, sha), for_object=None)
    findings = _findings(root)
    assert len(findings) == 1 and "the record of wave 6 is not closed" in findings[0] and "open: no independent verifier report" in findings[0]
    # both reports and a finished run on the commit: closed, and the gate passes again
    _second_report(root, tmp_path, sha, f"verification of wave 6 about {sha[:12]}; run 46000000006 succeeded\n", role="independent-verifier-report", wave=6)
    assert _findings(root) == []
    # and it is every wave from the first complete one, not only the last: wave 5's record cannot be dropped later
    manifest = _manifest(root)
    dropped = next(e for e in manifest["objects"] if e["kind"] == ea.REPORT and e["wave"] == 5 and e["role"] == "independent-verifier-report")
    manifest["objects"].remove(dropped)
    (root / dropped["object"]).unlink()
    _rewrite(root, manifest)
    findings = _findings(root)
    assert any("the record of wave 5 is not closed" in f and "open: no independent verifier report" in f for f in findings)


def test_the_workflow_run_of_an_integrated_branch_is_held_before_any_run_record_names_it(repo: tuple[Path, str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, _, _ = repo
    _closed_wave(root, tmp_path, 5, 46000000005)
    _record_runs_of(root, "hillclimb/w5-integrated-vernier")
    assert _findings(root) == []
    monkeypatch.setenv("GITHUB_REF_NAME", "hillclimb/w7-integrated-vernier")  # the first push of the seventh integration
    findings = _findings(root)
    assert len(findings) == 1 and "the integration of wave 7" in findings[0] and "$GITHUB_REF_NAME" in findings[0] and "WAVE=6" in findings[0]
    monkeypatch.setenv("GITHUB_REF_NAME", "hillclimb/w7/vernier-a-worker-lane")  # a worker of wave 7 is not held to wave 6
    assert _findings(root) == []


def test_the_workflow_variables_describe_the_workflows_own_checkout_not_any_root(
    repo: tuple[Path, str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Hosted CI exports GITHUB_REF_NAME for the real checkout at GITHUB_WORKSPACE. A small synthetic
    repository evaluated in the same job (run 47645210443 on aabe389) must not inherit that wave."""
    root, _, _ = repo
    _closed_wave(root, tmp_path, 5, 46000000005)
    _record_runs_of(root, "hillclimb/w5-integrated-vernier")
    assert _findings(root) == []
    monkeypatch.setenv("GITHUB_REF_NAME", "hillclimb/w7-integrated-vernier")
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path / "the-workflows-own-checkout"))  # not this root
    assert _findings(root) == []
    assert ea.integration_wave(root)[0] == 5  # only the run record speaks, not the workflow
    monkeypatch.setenv("GITHUB_WORKSPACE", str(root))  # the workflow's checkout *is* this root: the variable counts
    findings = _findings(root)
    assert len(findings) == 1 and "$GITHUB_REF_NAME" in findings[0]


def test_this_repository_holds_the_eighth_wave_closed_with_the_files_its_reports_cite() -> None:
    manifest = _manifest(_REPO)
    by_role = {e["role"]: e for e in manifest["objects"] if e["kind"] == ea.REPORT and e["wave"] == 8}
    assert set(by_role) == set(ea.ROLES)
    integration, verifier = by_role["integration-report"], by_role["independent-verifier-report"]
    commit = integration["describes"]["commit"]
    assert verifier["describes"]["commit"] == commit
    closure = next(c for c in ea.wave_closure(_REPO, manifest) if c["wave"] == 8)
    assert closure["state"] == ea.CLOSED and closure["runs_lacking"] == []
    observations = ea._observations(_REPO, manifest)
    # the integration report says the head's run was not awaited; it is on record, and both are paired from objects only
    on_head = [r["id"] for r in closure["runs_on_commit"]]
    assert on_head and all(observations[r][1]["run"]["head_sha"] == commit and observations[r][1]["run"]["status"] == "completed" for r in on_head)
    text = (_REPO / integration["object"]).read_text()
    assert not set(on_head) & set(ea._run_ids(text))  # it could not name it
    settlements = [s for s in manifest["settlements"] if s["report"] == integration["object"]]
    assert any(s["kind"] == ea.SETTLED_BY_RUN and "was not awaited" in s["quote"] and s["by"] == observations[on_head[0]][0]["object"] for s in settlements)
    assert any(s["kind"] == ea.SETTLED_BY_REPORT and "Not run on" in s["quote"] and s["by"] == verifier["object"] and "make -k validate" in s["by_quote"] for s in settlements)
    assert ea.settlement_errors(_REPO, manifest) == []
    # the logs both reports rest on are held, each under words of the report that cites it
    # (the archive may hold files a later wave's reports cite; this wave's are the ones filed under its two reports,
    # and every cited file of every wave is still held to rule 10 by `cited_errors` below)
    every_cited = [e for e in manifest["objects"] if e["kind"] == ea.CITED]
    cited = [e for e in every_cited if e["cited_by"] in (integration["object"], verifier["object"])]
    assert {e["cited_by"] for e in cited} == {integration["object"], verifier["object"]}
    assert {e["cited_by"] for e in every_cited} <= {e["object"] for e in manifest["objects"] if e["kind"] == ea.REPORT}
    assert ea.cited_errors(_REPO, manifest, head=None) == []
    for entry in cited:
        assert ea.is_object(_REPO, entry["object"])
        assert entry["cited_as"] in (_REPO / entry["cited_by"]).read_text()
    # the verifier's count is in the log it names, not only in its prose
    verifier_log = next(e for e in cited if e["cited_by"] == verifier["object"] and e["source"]["file_name"] == "validate.log")
    count = re.search(r"pytest (\d+ passed, \d+ skipped)", (_REPO / verifier["object"]).read_text())
    assert count is not None and count.group(1) in (_REPO / verifier_log["object"]).read_text()
    # the negative record the integration report says it kept uncommitted is held too
    failed = [e for e in cited if e["cited_as"].endswith("rehearsal-1-does-not-hold/")]
    journal = json.loads((_REPO / next(e for e in failed if e["source"]["file_name"] == "journal.json")["object"]).read_text())
    assert journal[0]["exit"] != 0 and f"({journal[0]['head'][:7]})" in text  # the commit the report says the rehearsal failed on
    assert any("tests/test_fuzz_registered_boundaries.py" in (_REPO / e["object"]).read_text() for e in failed)  # the fifth test file it names


def test_this_repository_could_not_have_closed_a_later_wave_without_the_eighth() -> None:
    """Rule 11 on this tree: as it is, as the next integration's first push, and as the one after with wave 9 unarchived."""
    manifest = _manifest(_REPO)
    recorded, _ = ea.integration_wave(_REPO, env={})
    assert recorded is not None and recorded >= 8
    assert ea.lag_errors(_REPO, manifest, env={})[0] == []
    newest = max(int(c["wave"]) for c in ea.wave_closure(_REPO, manifest) if c["state"] == ea.CLOSED)
    assert newest >= 8
    assert ea.lag_errors(_REPO, manifest, env={"GITHUB_REF_NAME": f"hillclimb/w{newest + 1}-integrated-vernier"})[0] == []
    findings, _ = ea.lag_errors(_REPO, manifest, env={"GITHUB_REF_NAME": f"hillclimb/w{newest + 2}-integrated-vernier"})
    assert len(findings) == 1 and f"the record of wave {newest + 1} is not closed" in findings[0] and f"WAVE={newest + 1} " in findings[0]
    # without wave 8's two reports, the tree the ninth integration starts from would have been refused
    without = {**manifest, "objects": [e for e in manifest["objects"] if not (e["kind"] == ea.REPORT and e["wave"] == 8)]}
    findings, _ = ea.lag_errors(_REPO, without, env={"GITHUB_REF_NAME": "hillclimb/w9-integrated-vernier"})
    assert len(findings) == 1 and "the record of wave 8 is not closed" in findings[0]
    # wave 4 is the stated exception, not an oversight
    assert ea.FIRST_COMPLETE_WAVE == 5
    assert next(c for c in ea.wave_closure(_REPO, manifest) if c["wave"] == 4)["state"] != ea.CLOSED


def test_makefile_wires_the_cited_file_command_and_says_what_rule_eleven_holds() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "\tpython3 scripts/evidence_archive.py add-cited --file $(FILE) --cited-by $(BY) $(if $(AS),--cited-as '$(AS)')\n" in makefile
    phony = next(line for line in makefile.splitlines() if "check-evidence-archive evidence-archive-index" in line)
    assert " evidence-archive-cite " in phony
    gate = next(line for line in makefile.splitlines() if line.startswith("check-evidence-archive:"))
    assert "an integration cannot close on an unarchived predecessor" in gate
