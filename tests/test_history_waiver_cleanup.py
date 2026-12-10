"""The history-waiver cleanup: evidence, rehearsal, removal patch (`docs/DECISIONS.md` D123).

Three kinds of test. The committed report and patch are what the script generates and agree
with `scripts/secret_scan.py`. The evidence functions are run against scratch repositories
built to be integrated, not integrated, and already cleaned up, so each verdict has been seen
both ways. And where this clone holds the waived branch, the blob-level and integration facts
in the committed report are recomputed and compared; where it does not, that test skips, as
`test_every_history_waiver_is_pinned_and_the_blob_it_names_holds_no_key` does.

Nothing here deletes a branch of this repository. A key header is assembled at runtime so this
file does not trip the scan.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import history_waiver_cleanup as hwc  # noqa: E402
import owner_decision_dossier as odd  # noqa: E402
import post_delete_cascade as pdc  # noqa: E402
import postdelete_readiness_inputs as readiness_inputs  # noqa: E402
import secret_scan  # noqa: E402

_HEADER = "-----BEGIN " + "OPENSSH PRIVATE KEY-----"
_FIXTURE = f'x = 1\nmember = b"{_HEADER}"\n'
_FIXED = 'x = 1\nmember = b"-----BEGIN " + b"OPENSSH PRIVATE KEY-----"\n'


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    }
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=env).stdout


def _commit(root: Path, message: str) -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD").strip()


def _waiver(body: str = _FIXTURE) -> secret_scan.HistoryWaiver:
    return secret_scan.HistoryWaiver(
        rule="private-key-block",
        line=2,
        digest=hashlib.sha256(_HEADER.encode()).hexdigest()[:12],
        blob_sha256=hashlib.sha256(body.encode()).hexdigest(),
        reason="negative fixture",
    )


def _sibling_imports(source: Path) -> list[str]:
    """The modules the script imports that exist as sibling files of it: its own dependency fan-out."""
    tree = ast.parse(source.read_text())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return sorted(n + ".py" for n in names if (_REPO / "scripts" / (n + ".py")).is_file())


def copy_scripts(root: Path, *names: str) -> None:
    """Copy the named scripts into the scratch tree, with every sibling module they import,
    recursively. A scratch subprocess runs the copied script the way the repository runs the real
    one, so a module the real script can import must be importable there too; a copied list that
    names the entry points but not their imports is how the rehearsal dies with ModuleNotFoundError
    while every direct assertion passes (the wave-18 zip repair added `validation_log_zip` to the
    scanner without this copy following it). A file the fixture already placed is not overwritten:
    `_removal_ready` rewrites the waiver pins of the scratch `secret_scan.py` and a closure copy
    must not revert that edit."""
    queue = list(names)
    seen: set[str] = set()
    while queue:
        name = queue.pop(0)
        if name in seen:
            continue
        seen.add(name)
        source = _REPO / "scripts" / name
        destination = root / "scripts" / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.exists():
            shutil.copy(source, destination)
        queue.extend(sibling for sibling in _sibling_imports(source) if sibling not in seen)
        if name == readiness_inputs.SCRIPT_ENTRYPOINTS[0].name:
            # The readiness input contract has operator entry points that static imports do not
            # reach (`waiver_rule_decision.py` above all). A scratch repository that can run the
            # readiness generator must receive that whole entry-point contract, not merely the
            # modules Python imports; otherwise the dependency closure correctly refuses the
            # incomplete fixture as a missing input.
            queue.extend(entry.name for entry in readiness_inputs.SCRIPT_ENTRYPOINTS if entry.name not in seen)


def test_copy_scripts_closes_the_readiness_contracts_non_imported_entrypoint(tmp_path: Path) -> None:
    """Regression for the wave-21 fixture defect: the readiness dependency contract is wider
    than Python's import graph because one operator entry point is invoked without being imported."""
    copy_scripts(tmp_path, "post_delete_cascade.py")
    assert (tmp_path / "scripts" / "postdelete_execution_readiness.py").is_file()
    assert (tmp_path / "scripts" / "waiver_rule_decision.py").is_file()


def test_with_docs_copies_the_readiness_contracts_non_script_evidence(repo: Path) -> None:
    _with_docs(repo)
    for rel in readiness_inputs.NON_SCRIPT_INPUTS:
        if rel != readiness_inputs.MAKEFILE:
            assert (repo / rel).is_file(), rel


def copy_declared_cascade_inputs(root: Path) -> None:
    """Copy the file, directory and glob inputs the cascade declares beyond Python imports.

    Files already present stay untouched: fixture-specific waiver pins and minimal decision logs
    are deliberate test state. This follows the production cascade declaration rather than a
    second hand-maintained list, so a newly cascaded artifact cannot be executable in the real
    clone but impossible in the scratch rehearsal fixture.
    """
    for artifact in pdc.ARTIFACTS:
        for rel in artifact.direct_inputs:
            sources = sorted(_REPO.glob(rel)) if "*" in rel else [_REPO / rel]
            for source in sources:
                if source.is_dir():
                    for child in source.rglob("*"):
                        if child.is_file():
                            destination = root / child.relative_to(_REPO)
                            if not destination.exists():
                                destination.parent.mkdir(parents=True, exist_ok=True)
                                shutil.copy(child, destination)
                elif source.is_file():
                    destination = root / source.relative_to(_REPO)
                    if not destination.exists():
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy(source, destination)


def copy_readiness_authority_inputs(root: Path) -> None:
    """Copy the readiness package's declared authority-input surface into a scratch tree.

    `copy_scripts` is deliberately only an import closure. The readiness contract is wider:
    `scripts/waiver_rule_decision.py` is an operator entry point the success branch invokes but
    no cascade module imports, and the package also reads the committed full-run/interruption
    evidence files. A cascade fixture that copies only imports therefore cannot execute the
    cascade it purports to test. This helper follows the production dependency declaration rather
    than duplicating a hand-maintained list. Files already in the fixture stay untouched: the
    scratch Makefile encodes the fixture's small gate graph, and `_removal_ready` rewrites the
    scanner's waiver pins before the cascade runs.
    """
    for rel in readiness_inputs.authority_input_paths(_REPO):
        destination = root / rel
        if destination.exists():
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_REPO / rel, destination)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """main, plus a branch `side` of two commits: the first holds the key header in a fixture,
    the second splits it. `main` then takes the branch as a squash, merging the Makefile by hand."""
    root = tmp_path / "repo"
    for sub in ("scripts", "docs", "tests"):
        (root / sub).mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    # The real scanner and the real docs sections, so the removal patch has something to apply to.
    copy_scripts(root, Path(hwc.SCAN_PATH).name)
    (root / "Makefile").write_text("validate: test\n\ntest:\n\tpytest\n")
    _commit(root, "init")
    _git(root, "checkout", "-q", "-b", "side")
    (root / "tests" / "fixture.py").write_text(_FIXTURE)
    (root / "docs" / "RELEASE.md").write_text("How the release is built.\n")
    (root / "Makefile").write_text("validate: test release\n\ntest:\n\tpytest\n\nrelease:\n\tpython3 build.py\n")
    _commit(root, "side: first")
    (root / "tests" / "fixture.py").write_text(_FIXED)
    _commit(root, "side: split the literal")
    _git(root, "checkout", "-q", "main")
    for sub in ("docs", "tests"):
        (root / sub).mkdir(exist_ok=True)  # git removed them with the branch's files
    (root / "tests" / "fixture.py").write_text(_FIXED)
    (root / "docs" / "RELEASE.md").write_text("How the release is built.\n")
    (root / "Makefile").write_text("validate: lint test release\n\ntest:\n\tpytest\n\nrelease:\n\tpython3 build.py\n")
    _commit(root, "integrate: squash side")
    return root


def _blob_id(root: Path) -> str:
    return _git(root, "rev-parse", "side~1:tests/fixture.py").strip()


# --- the evidence, seen both ways ----------------------------------------------------------------


def test_blob_facts_are_recomputed_and_a_wrong_pin_is_seen(repo: Path) -> None:
    blob = _blob_id(repo)
    facts = hwc.blob_facts(repo, blob, _waiver())
    assert facts["pins_hold"] and facts["git_blob_id_recomputed"] == blob
    assert facts["header_closed_by_its_own_quote"] and facts["key_footer_lines"] == 0 and facts["key_body_lines"] == 0
    assert [f["rule"] for f in facts["findings"]] == ["private-key-block"]
    assert not hwc.blob_facts(repo, blob, _waiver("other bytes\n"))["pins_hold"]
    assert hwc.blob_facts(repo, "0" * 40, _waiver()) == {"present": False}


def test_a_blob_with_a_key_under_the_header_is_not_called_keyless(repo: Path) -> None:
    body = f"{_HEADER}\n{'A' * 64}\n-----END " + "OPENSSH PRIVATE KEY-----\n"
    _git(repo, "checkout", "-q", "-b", "leak")
    (repo / "id").write_text(body)
    _commit(repo, "leak")
    blob = _git(repo, "rev-parse", "HEAD:id").strip()
    _git(repo, "checkout", "-q", "main")
    waiver = secret_scan.HistoryWaiver("private-key-block", 1, _waiver().digest, hashlib.sha256(body.encode()).hexdigest(), "x")
    evidence = hwc.clone_evidence(repo, {blob: waiver}, with_rehearsal=False)
    facts = evidence["waivers"][0]["blob_facts"]
    assert facts["pins_hold"] and not facts["header_closed_by_its_own_quote"]
    assert facts["key_footer_lines"] == 1 and facts["key_body_lines"] == 1
    assert evidence["verdict"]["no_key_material"] is False


def test_integrated_branch_is_reported_integrated_with_the_hand_merge_listed(repo: Path) -> None:
    result = hwc.integration(repo, _git(repo, "rev-parse", "side").strip())
    assert [c["subject"] for c in result["commits_not_in_head"]] == ["side: split the literal", "side: first"]
    assert result["every_added_path_is_in_head_history"] and result["added_paths"] == 2
    assert result["carrying_commit"] == _git(repo, "rev-parse", "main").strip()
    assert result["hand_merged_paths"] == ["Makefile"]
    makefile = next(p for p in result["paths"] if p["path"] == "Makefile")
    assert makefile["lines_added_absent_at_head"] == ["validate: test release"]
    assert makefile["lines_added_present_at_head"] == 2


def test_a_file_only_the_branch_has_is_not_reported_integrated(repo: Path) -> None:
    _git(repo, "checkout", "-q", "side")
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs" / "ONLY-HERE.md").write_text("Never merged.\n")
    tip = _commit(repo, "side: a file main never took")
    _git(repo, "checkout", "-q", "main")
    result = hwc.integration(repo, tip)
    assert not result["every_added_path_is_in_head_history"]
    assert result["added_paths_byte_identical_in_head_history"] == 2 and result["added_paths"] == 3
    evidence = hwc.clone_evidence(repo, {_blob_id(repo): _waiver()}, with_rehearsal=False)
    assert evidence["verdict"]["every_added_path_is_in_head_history"] is False
    only = evidence["waivers"][0]["reachability"]["objects_only_these_refs_reach"]
    assert "docs/ONLY-HERE.md" in [i.get("path") for i in only]


def test_reachability_names_the_one_branch_and_exactly_what_only_it_reaches(repo: Path) -> None:
    blob = _blob_id(repo)
    reach = hwc.reachability(repo, blob)
    assert not reach["head_reaches_blob"]
    assert [r["ref"] for r in reach["refs_reaching_blob"]] == ["side"]
    only = reach["objects_only_these_refs_reach"]
    assert reach["only_reached_counts"]["commit"] == 2
    # The waived fixture and the Makefile the hand merge replaced; not the files main took.
    assert sorted(i["path"] for i in only if i["type"] == "blob") == ["Makefile", "tests/fixture.py"]
    assert reach["findings_among_only_reached_blobs"] == 1
    # A second branch on the same commit: two refs reach it, and the verdict says so.
    _git(repo, "branch", "copy", "side~1")
    evidence = hwc.clone_evidence(repo, {blob: _waiver()}, with_rehearsal=False)
    assert evidence["verdict"]["single_ref_reaches_blob"] is False


def test_a_second_finding_only_the_branch_reaches_is_counted(repo: Path) -> None:
    _git(repo, "checkout", "-q", "side")
    (repo / "notes.txt").write_text("token " + "hf_" + "a1" * 17 + "\n")
    _commit(repo, "side: a token-shaped string")
    _git(repo, "checkout", "-q", "main")
    evidence = hwc.clone_evidence(repo, {_blob_id(repo): _waiver()}, with_rehearsal=False)
    assert evidence["waivers"][0]["reachability"]["findings_among_only_reached_blobs"] == 2
    assert evidence["verdict"]["waived_finding_is_the_only_finding_deletion_removes"] is False


def _copy_readiness_evidence(root: Path) -> None:
    """Copy the non-script evidence the readiness dependency contract pins.

    The contract is deliberately wider than imports: it byte-pins the rehearsal evidence the
    readiness package reads as well as its script closure. Scratch repositories that omit those
    files are incomplete fixtures, and the generator correctly refuses them.
    """
    for rel in readiness_inputs.NON_SCRIPT_INPUTS:
        source = _REPO / rel
        if source.is_file() and rel != readiness_inputs.MAKEFILE:
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(source, root / rel)


def _with_docs(repo: Path) -> None:
    """Give the scratch repository the doc files, waiver table and owner-dossier evidence the removal edits."""
    (repo / "docs").mkdir(exist_ok=True)
    # A real clone carries the whole committed docs and script trees. Copying only the handful
    # of files the first cascade rows used made the scratch rehearsal impossible for later
    # cascaded artifacts whose generators read archive objects, verifier reports, rendered
    # evidence companions and operator scripts outside the import-only fixture. Copy tracked
    # files rather than the directories so local __pycache__ does not enter the scratch clone.
    for tree in ("docs", "scripts"):
        tracked = subprocess.check_output(["git", "-C", str(_REPO), "ls-files", tree], text=True).splitlines()
        for rel in tracked:
            destination = repo / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(_REPO / rel, destination)
    for path in (hwc.PRIVACY_DOC, hwc.HANDOFF_DOC):
        shutil.copy(_REPO / path, repo / path)
    for rel in (*odd.EVIDENCE_PATHS, odd.PRIVACY_ABSENCE):
        source = _REPO / rel
        if source.is_file():
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(source, repo / rel)
    for source in (_REPO / "docs" / "observations" / "hf-rollback").glob("*.json"):
        rollback_rel = source.relative_to(_REPO)
        (repo / rollback_rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(source, repo / rollback_rel)
    copy_scripts(repo, "owner_decision_dossier.py", "post_delete_cascade.py")
    copy_readiness_authority_inputs(repo)
    copy_declared_cascade_inputs(repo)
    _commit(repo, "docs")


def test_the_cascade_fixture_copies_the_readiness_dependency_contract_not_only_imports(repo: Path) -> None:
    """B2 regression: the cascade's scratch tree is not merely the AST import fan-out.

    `heavyweight_environment_contract.py` is deliberately an operator entry point of the
    readiness package. It is not imported by `post_delete_cascade.py`, so an import-only copy
    omits it; the authority surface also carries the non-script full-run/interruption evidence.
    """
    _with_docs(repo)
    missing = [str(rel) for rel in readiness_inputs.authority_input_paths(_REPO) if not (repo / rel).is_file()]
    assert missing == []
    assert readiness_inputs.script_dependency_closure(repo)
    entrypoint = Path("scripts/heavyweight_environment_contract.py")
    import_only = readiness_inputs.script_dependency_closure(_REPO, (Path("scripts/post_delete_cascade.py"),))
    assert entrypoint not in import_only
    assert entrypoint in readiness_inputs.SCRIPT_ENTRYPOINTS
    assert (repo / entrypoint).read_bytes() == (_REPO / entrypoint).read_bytes()


def test_rehearsal_deletes_and_restores_in_a_scratch_clone_and_leaves_the_repository_alone(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not secret_scan.HISTORY_WAIVERS:
        pytest.skip("the waiver is removed: there is no removal left to rehearse")
    _with_docs(repo)
    blob = _blob_id(repo)
    refs_before = _git(repo, "for-each-ref")
    status_before = _git(repo, "status", "--porcelain")
    result = hwc.rehearse(repo, blob, _waiver(), hwc.reachability(repo, blob))
    assert [s["step"] for s in result["steps"] if not s["ok"]] == []
    assert len(result["steps"]) == 8 and result["all_ok"]
    assert _git(repo, "for-each-ref") == refs_before and _git(repo, "status", "--porcelain") == status_before
    assert _git(repo, "cat-file", "-t", blob).strip() == "blob"
    assert "tmp" not in json.dumps(result) and str(repo) not in json.dumps(result)


def test_the_scratch_clone_starts_no_detached_maintenance(tmp_path: Path) -> None:
    """Run 46542515439 failed removing the scratch clone: `Directory not empty: 'pack'` (D131).

    A fetch ends by starting detached maintenance, which can outlive the rehearsal. The clone
    is configured so that git starts none; the rehearsal's explicit `gc` does not depend on it.
    """
    clone = tmp_path / "clone"
    subprocess.run(["git", "init", "-q", str(clone)], check=True, capture_output=True)
    hwc.quiet_background_maintenance(clone)
    assert _git(clone, "config", "--get", "maintenance.auto").strip() == "false"
    assert _git(clone, "config", "--get", "gc.auto").strip() == "0"
    assert _git(clone, "config", "--get", "gc.autoDetach").strip() == "false"
    # And `rehearse` applies it to the clone it makes, before the first fetch.
    source = Path(hwc.__file__).read_text()
    body = source.split("def rehearse(", 1)[1]
    assert body.index("quiet_background_maintenance(scratch)") < body.index('_git(scratch, "fetch"')


def test_removal_is_blocked_until_no_ref_here_or_on_the_remote_reaches_the_blob(repo: Path) -> None:
    blob = _blob_id(repo)
    waivers = {blob: _waiver()}
    main, side = _git(repo, "rev-parse", "main").strip(), _git(repo, "rev-parse", "side").strip()
    remote_before = {"refs/heads/main": main, "refs/heads/side": side}
    remote_after = {"refs/heads/main": main}
    blockers = hwc.removal_blockers(repo, waivers, remote_before)
    assert any("refs/heads/side in this clone still reaches" in b for b in blockers)
    assert any("remote ref refs/heads/side still reaches" in b for b in blockers)
    # Deleted here but not on the remote, and the reverse: both still block.
    assert hwc.removal_blockers(repo, waivers, None)[-1].startswith("the remote was not read")
    _git(repo, "branch", "-q", "-D", "side")
    assert hwc.removal_blockers(repo, waivers, remote_before) == ["remote ref refs/heads/side still reaches a waived blob"]
    # A remote ref this clone has not fetched cannot be vouched for.
    unknown = hwc.removal_blockers(repo, waivers, {**remote_after, "refs/heads/new": "1" * 40})
    assert len(unknown) == 1 and "this clone lacks" in unknown[0]
    assert hwc.removal_blockers(repo, waivers, remote_after) == []


def test_apply_removal_refuses_before_the_deletion_and_edits_after_it(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    if not secret_scan.HISTORY_WAIVERS:
        pytest.skip("the waiver is removed: there is nothing left to apply")
    _with_docs(repo)
    (repo / hwc.DECISIONS_DOC).write_text("# Decisions\n\n## D001 — first (2026-01-01 UTC)\n\nText.\n")
    blob = _blob_id(repo)
    waivers = {blob: _waiver()}
    evidence = {"schema": 1, "generated_by": "test", "head_commit": "0" * 40, "remote_observation": None, "post_delete": None}
    evidence["clone"] = hwc.clone_evidence(repo, waivers, with_rehearsal=False)
    (repo / hwc.REPORT_JSON).write_text(json.dumps(evidence))
    (repo / hwc.PATCH_PATH).parent.mkdir(exist_ok=True)
    (repo / hwc.PATCH_PATH).write_text(hwc.build_patch(repo, waivers))
    _commit(repo, "report")
    bare = tmp_path / "remote.git"
    _git(repo, "clone", "-q", "--bare", str(repo), str(bare))
    _git(repo, "remote", "add", "origin", str(bare))
    _git(repo, "fetch", "-q", "origin")
    before = {p: (repo / p).read_text() for p in (hwc.SCAN_PATH, hwc.PRIVACY_DOC, hwc.HANDOFF_DOC, hwc.DECISIONS_DOC)}

    assert hwc.apply_removal(repo, waivers, "origin", dry_run=False) == 1
    assert "REFUSING" in capsys.readouterr().err
    assert {p: (repo / p).read_text() for p in before} == before

    # The owner's step, on the scratch remote and the scratch clone only.
    _git(bare, "update-ref", "-d", "refs/heads/side")
    _git(repo, "fetch", "-q", "--prune", "origin")
    _git(repo, "branch", "-q", "-D", "side")
    assert hwc.apply_removal(repo, waivers, "origin", dry_run=True) == 0
    assert {p: (repo / p).read_text() for p in before} == before
    assert hwc.apply_removal(repo, waivers, "origin", dry_run=False) == 0
    assert hwc.waiver_table_is_empty((repo / hwc.SCAN_PATH).read_text())
    decisions = (repo / hwc.DECISIONS_DOC).read_text()
    assert decisions.startswith(before[hwc.DECISIONS_DOC]) and "## D002 — The history waiver is removed" in decisions
    report = json.loads((repo / hwc.REPORT_JSON).read_text())
    assert report["post_delete"]["decision"] == "D002" and report["post_delete"]["waivers_removed"] == [blob]
    assert report["clone"] == evidence["clone"]  # the evidence taken before the deletion is kept
    assert "## State: branch deleted, waiver removed" in (repo / hwc.REPORT_MD).read_text()
    assert not (repo / hwc.PATCH_PATH).exists()
    # Run again: nothing left to do, and nothing is written twice.
    after = (repo / hwc.DECISIONS_DOC).read_text()
    assert hwc.apply_removal(repo, {}, "origin", dry_run=False) == 0 and (repo / hwc.DECISIONS_DOC).read_text() == after


# --- the committed report and patch --------------------------------------------------------------


def _report() -> dict[str, object]:
    loaded: dict[str, object] = json.loads((_REPO / hwc.REPORT_JSON).read_text())
    return loaded


def test_the_runbook_is_the_rendering_of_the_report_and_nothing_else() -> None:
    assert (_REPO / hwc.REPORT_MD).read_text() == hwc.render(_report())


def test_the_report_covers_every_waiver_the_scan_holds_with_the_same_pins() -> None:
    report = _report()
    recorded = {e["blob"]: e["waiver"] for e in report["clone"]["waivers"]}  # type: ignore[index]
    for sha, waiver in secret_scan.HISTORY_WAIVERS.items():
        assert recorded[sha] == {
            "rule": waiver.rule, "line": waiver.line, "digest": waiver.digest, "blob_sha256": waiver.blob_sha256
        }
    if secret_scan.HISTORY_WAIVERS:
        assert report["post_delete"] is None
        verdict = report["clone"]["verdict"]  # type: ignore[index]
        failing = [k for k, v in verdict.items() if isinstance(v, bool) and not v]
        assert failing == [], f"the committed report does not support deleting the branch: {failing}"
    else:
        assert report["post_delete"], "the table is empty but the report records no post-delete observation"


def test_the_committed_patch_is_the_generated_one_applies_and_empties_only_the_table(tmp_path: Path) -> None:
    generated = hwc.build_patch(_REPO, secret_scan.HISTORY_WAIVERS)
    if not secret_scan.HISTORY_WAIVERS:
        assert generated == ""
        return
    assert (_REPO / hwc.PATCH_PATH).read_text() == generated, "run `python3 scripts/history_waiver_cleanup.py patch --write`"
    touched = [hwc.SCAN_PATH, hwc.PRIVACY_DOC, hwc.HANDOFF_DOC]
    for path in touched:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_REPO / path, tmp_path / path)
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "apply", str(_REPO / hwc.PATCH_PATH))
    patched = (tmp_path / hwc.SCAN_PATH).read_text()
    assert hwc.waiver_table_is_empty(patched) and not hwc.waiver_table_is_empty((_REPO / hwc.SCAN_PATH).read_text())
    # Only the table went: every rule, the allowlist and the scanning code are the same lines.
    kept = [ln for ln in (_REPO / hwc.SCAN_PATH).read_text().splitlines() if ln not in patched.splitlines()]
    start = kept.index("HISTORY_WAIVERS: dict[str, HistoryWaiver] = {")
    assert kept[start - 1].startswith("# Full blob id -> waiver.") and start == 1 and kept[-1].strip() == "),"
    spec = importlib.util.spec_from_file_location("patched_secret_scan", tmp_path / hwc.SCAN_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["patched_secret_scan"] = module
    try:
        spec.loader.exec_module(module)
    finally:
        del sys.modules["patched_secret_scan"]
    assert module.HISTORY_WAIVERS == {} and module.RULES == secret_scan.RULES
    assert module.ALLOWLIST == secret_scan.ALLOWLIST
    # Applying it a second time is a no-op for the generator: the patch is spent, not repeated.
    assert hwc.build_patch(tmp_path, {}) == ""
    for doc in (hwc.PRIVACY_DOC, hwc.HANDOFF_DOC):
        assert "docs/HISTORY-WAIVER-CLEANUP.md" in (tmp_path / doc).read_text()


def test_the_script_holds_no_command_that_deletes_or_pushes() -> None:
    """The runbook prints the owner's commands; the script must never run them."""
    source = (_REPO / "scripts" / "history_waiver_cleanup.py").read_text()
    calls = [ln for ln in source.splitlines() if "_git(" in ln or "_run(" in ln or "subprocess.run(" in ln]
    assert calls
    for line in calls:
        assert '"push"' not in line and '"filter-branch"' not in line and '"rebase"' not in line, line
        if '"update-ref"' in line or '"gc"' in line or '"reflog"' in line:
            assert "_git(scratch," in line, f"a ref-changing command outside the scratch clone: {line}"


def test_the_committed_evidence_is_what_this_clone_shows_when_it_holds_the_branch() -> None:
    waivers = secret_scan.HISTORY_WAIVERS
    if not waivers or any(
        subprocess.run(["git", "-C", str(_REPO), "cat-file", "-e", sha], capture_output=True, check=False).returncode
        for sha in waivers
    ):
        pytest.skip("the waived blob is not in this clone; only the pins can be checked, and are, above")
    fresh = hwc.clone_evidence(_REPO, waivers, with_rehearsal=False)
    committed = _report()["clone"]
    assert hwc.stable_view(fresh) == hwc.stable_view(committed)  # type: ignore[arg-type]
    for key, value in fresh["verdict"].items():
        if isinstance(value, bool) and key != "rehearsal_all_ok":
            assert value, key
