"""Mutation tests for the privacy, secret, freeze, release-hygiene and determinism gates.

Each gate is run against a scratch git repository that is first clean (the gate must pass) and
then broken in one specific way (the gate must fail, and say why). A gate that has only ever
been seen passing has not been tested. The last section runs every gate against this
repository, so a commit that trips one fails `make test` as well as `make validate`.

Credential-shaped strings are assembled at runtime so that this file does not itself trip
`scripts/secret_scan.py`.
"""

from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import check_deterministic_artifacts as det  # noqa: E402
import check_frozen  # noqa: E402
import check_release_hygiene as hygiene  # noqa: E402
import ci_provenance  # noqa: E402
import evidence_archive  # noqa: E402
import privacy_gate  # noqa: E402
import secret_scan  # noqa: E402
import validation_log as vlog  # noqa: E402


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    }
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=env)
    return proc.stdout


def _commit(root: Path, message: str = "c") -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", message)
    return _git(root, "rev-parse", "HEAD").strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    (root / ".gitignore").write_text("docs/private/\n.env\n*.parquet\n")
    (root / "README.md").write_text("A public sentence that is comfortably longer than forty characters.\n")
    _commit(root, "init")
    return root


# --- privacy gate --------------------------------------------------------------------------------

_PRIVATE_LINE = "The outreach plan is to contact the vendor's head of data in the second week."


def _with_private(root: Path) -> Path:
    private = root / "docs" / "private"
    private.mkdir(parents=True, exist_ok=True)
    (private / "brief.md").write_text(f"# Brief\n\n{_PRIVATE_LINE}\n")
    return private


def test_privacy_gate_passes_on_a_clean_repo_with_and_without_the_directory(repo: Path) -> None:
    findings, notes = privacy_gate.run(repo, require_history=True)
    assert findings == []
    assert any("absent" in note for note in notes)
    _with_private(repo)
    findings, notes = privacy_gate.run(repo, require_history=True)
    assert findings == [] and notes == []


def test_privacy_gate_fails_when_the_ignore_rule_is_removed_even_if_the_directory_is_absent(repo: Path) -> None:
    # The gate this replaced passed here: with no docs/private/ on disk, `git add -A --dry-run`
    # has nothing to mention. That is CI's situation exactly.
    (repo / ".gitignore").write_text(".env\n")
    findings, _ = privacy_gate.run(repo, require_history=True)
    assert any("ignore rule missing" in f for f in findings)


def test_privacy_gate_fails_when_a_later_negation_re_includes_a_private_file(repo: Path) -> None:
    (repo / ".gitignore").write_text("docs/private/*\n!docs/private/probe.md\n")
    findings, _ = privacy_gate.run(repo, require_history=True)
    assert any("ignore rule missing" in f for f in findings)


def test_privacy_gate_fails_on_a_force_added_private_file(repo: Path) -> None:
    _with_private(repo)
    _git(repo, "add", "-f", "docs/private/brief.md")
    findings, _ = privacy_gate.run(repo, require_history=True)
    assert "tracked or staged: docs/private/brief.md" in findings


def test_privacy_gate_fails_on_a_private_file_committed_and_then_deleted(repo: Path) -> None:
    _with_private(repo)
    _git(repo, "add", "-f", "docs/private/brief.md")
    sha = _commit(repo, "leak")
    _git(repo, "rm", "-q", "--cached", "docs/private/brief.md")
    _commit(repo, "remove")
    findings, _ = privacy_gate.run(repo, require_history=True)
    assert f"in history: commit {sha} touches docs/private/" in findings
    assert all(f.startswith("in history: ") for f in findings)


def test_privacy_gate_fails_on_private_text_quoted_in_a_public_file_without_printing_it(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _with_private(repo)
    (repo / "docs" / "WRITEUP.md").write_text(f"Intro.\n> {_PRIVATE_LINE.upper()}   \n")
    _commit(repo, "quote")
    assert privacy_gate.main(["--root", str(repo)]) == 1
    captured = capsys.readouterr()
    assert "private text in public file: docs/WRITEUP.md:2" in captured.err
    assert "outreach" not in (captured.out + captured.err).lower()


def test_privacy_gate_scans_the_validate_log_inside_a_one_member_zip(repo: Path) -> None:
    _with_private(repo)
    payload = f"prefix\n{_PRIVATE_LINE}\n".encode()
    (repo / "docs" / "artifact.zip").write_bytes(_zip_member_bytes(payload))
    _git(repo, "add", "docs/artifact.zip")
    findings, _ = privacy_gate.run(repo, require_history=True)
    assert any(f.startswith("private text in public file: docs/artifact.zip!validate.log:2") for f in findings)
    assert all(_PRIVATE_LINE not in f for f in findings)


def test_privacy_gate_scans_untracked_release_trees(repo: Path) -> None:
    _with_private(repo)
    staged = repo / "hf" / "dataset"
    staged.mkdir(parents=True)
    (repo / ".gitignore").write_text("docs/private/\nhf/\n")
    (staged / "README.md").write_text(_PRIVATE_LINE + "\n")
    (staged / "private").mkdir()
    (staged / "private" / "x.md").write_text("short\n")
    _commit(repo, "ignore hf")
    findings, _ = privacy_gate.run(repo, require_history=True)
    assert any(f.startswith("private text in public file: hf/dataset/README.md:1") for f in findings)
    assert any("release tree carries a private path: hf/dataset/private" in f for f in findings)


def test_privacy_gate_fails_on_a_tracked_symlink_into_the_private_directory(repo: Path) -> None:
    _with_private(repo)
    (repo / "docs" / "notes").symlink_to("private")
    _commit(repo, "link")
    findings, _ = privacy_gate.run(repo, require_history=True)
    assert "symlink into docs/private/: docs/notes" in findings


def test_privacy_gate_shallow_clone_is_a_note_locally_and_a_failure_when_history_is_required(
    repo: Path, tmp_path: Path
) -> None:
    _commit(repo, "second")
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{repo}", str(shallow)], check=True)
    findings, notes = privacy_gate.run(shallow, require_history=False)
    assert findings == [] and any("shallow" in note for note in notes)
    findings, _ = privacy_gate.run(shallow, require_history=True)
    assert any("shallow" in f for f in findings)


def test_privacy_gate_refuses_outside_a_git_work_tree(tmp_path: Path) -> None:
    assert privacy_gate.main(["--root", str(tmp_path)]) == 2


# --- secret scan ---------------------------------------------------------------------------------

_BODY = "aB3dE5gH7jK9mN1pQ2rS4tU6vW8xY0zAbCdEfGhIj"  # 41 mixed characters, not a credential
_SECRETS = {
    "private-key-block": "-----BEGIN " + "OPENSSH PRIVATE KEY-----",
    "aws-access-key-id": "AKIA" + "IOSFODNN7EXAMPLE",
    "github-token": "ghp_" + _BODY[:36],
    "huggingface-token": "hf_" + _BODY[:34],
    "openai-or-anthropic-key": "sk-" + "ant-" + _BODY,
    "google-api-key": "AIza" + _BODY[:35],
    "slack-token": "xoxb-" + "1234567890-" + _BODY[:20],
    "modal-token": "ak-" + _BODY[:24],
    "url-with-credentials": "https://user:" + "hunter2hunter2" + "@example.invalid/x",
}


@pytest.mark.parametrize("rule", sorted(_SECRETS))
def test_secret_scan_detects_each_provider_shape_and_never_prints_it(rule: str) -> None:
    secret = _SECRETS[rule]
    findings = list(secret_scan.scan_text(f"x = 1\ntoken: {secret}\n", "cloud/launch.py"))
    assert rule in {f.rule for f in findings}
    for finding in findings:
        assert finding.where == "cloud/launch.py:2"
        assert secret not in finding.render()


def test_secret_scan_assignment_rule_separates_literals_from_lookups() -> None:
    name = "MODAL_TOKEN_" + "SECRET"
    literal = _BODY[:24]

    def hits(text: str, path: str) -> list[str]:
        return [f.rule for f in secret_scan.scan_text(text, path)]

    assert hits(f"{name}={literal}\n", ".env.local") == ["credential-assignment"]
    assert hits(f'{name} = "{literal}"\n', "cloud/x.py") == ["credential-assignment"]
    # Not literals: the committed template, an environment lookup, a CI secret reference,
    # a variable that merely names another variable.
    assert hits(f"{name}=\n", ".env.example") == []
    assert hits(f'{name} = os.environ["{name}"]\n', "cloud/x.py") == []
    assert hits(f"  {name}: ${{{{ secrets.{name} }}}}\n", ".github/workflows/ci.yml") == []
    assert hits(f'{name} = "MODAL_TOKEN_SECRET_NAME"\n', "cloud/x.py") == []
    assert hits('HF_TOKEN="your-token-goes-here-1234"\n', "docs/x.md") == []


def test_secret_scan_worktree_and_history(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert secret_scan.main(["--root", str(repo), "--history"]) == 0
    secret = _SECRETS["huggingface-token"]
    (repo / "cloud.sh").write_text(f"export HF_TOKEN={secret}\n")
    _commit(repo, "leak")
    assert secret_scan.main(["--root", str(repo)]) == 1
    (repo / "cloud.sh").write_text("export HF_TOKEN=$HF_TOKEN\n")
    _commit(repo, "scrub")
    capsys.readouterr()
    # Removed from the tree, still published: only the history scan sees it.
    assert secret_scan.main(["--root", str(repo)]) == 0
    assert secret_scan.main(["--root", str(repo), "--history"]) == 1
    captured = capsys.readouterr()
    assert "huggingface-token: blob " in captured.err and "(cloud.sh):1" in captured.err
    assert secret not in captured.out + captured.err


def test_secret_scan_scans_the_validate_log_inside_a_one_member_zip_in_worktree_and_history(repo: Path) -> None:
    secret = _SECRETS["github-token"]
    payload = f"output\ntoken: {secret}\n".encode()
    (repo / "artifact.zip").write_bytes(_zip_member_bytes(payload))
    _commit(repo, "zipped log")
    worktree, _ = secret_scan.scan_worktree(repo)
    assert any(f.rule == "github-token" and f.where == "artifact.zip!validate.log:2" for f in worktree)
    history, _, _ = secret_scan.scan_history(repo, {})
    assert any(f.rule == "github-token" and "(artifact.zip!validate.log):2" in f.where for f in history)
    assert all(secret not in f.render() for f in [*worktree, *history])


def _side_branch_fixture(repo: Path, body: str) -> str:
    """Commit `body` as fixture.py on a side branch, return its blob id; main never holds it."""
    _git(repo, "checkout", "-q", "-b", "side")
    (repo / "fixture.py").write_text(body)
    _commit(repo, "fixture")
    blob = _git(repo, "rev-parse", "HEAD:fixture.py").strip()
    _git(repo, "checkout", "-q", "main")
    return blob


def _waiver_for(body: str, line: int = 2) -> secret_scan.HistoryWaiver:
    header = _SECRETS["private-key-block"]
    return secret_scan.HistoryWaiver(
        rule="private-key-block",
        line=line,
        digest=hashlib.sha256(header.encode()).hexdigest()[:12],
        blob_sha256=hashlib.sha256(body.encode()).hexdigest(),
        reason="negative fixture",
    )


def test_secret_scan_history_waiver_covers_one_blob_and_is_printed(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    header = _SECRETS["private-key-block"]
    body = f'x = 1\nmember = b"{header}"\n'
    blob = _side_branch_fixture(repo, body)
    assert secret_scan.main(["--root", str(repo), "--history"]) == 1
    monkeypatch.setattr(secret_scan, "HISTORY_WAIVERS", {blob: _waiver_for(body)})
    capsys.readouterr()
    assert secret_scan.main(["--root", str(repo), "--history"]) == 0
    out = capsys.readouterr().out
    assert f"WAIVED private-key-block: blob {blob[:12]} (fixture.py):2" in out and "negative fixture" in out
    assert header not in out
    # The strict form ignores the table.
    assert secret_scan.main(["--root", str(repo), "--history", "--no-waivers"]) == 1
    # The same header at the same path and line in a different blob is not covered.
    _git(repo, "checkout", "-q", "side")
    (repo / "fixture.py").write_text(body + "y = 2\n")
    _commit(repo, "edited")
    _git(repo, "checkout", "-q", "main")
    capsys.readouterr()
    assert secret_scan.main(["--root", str(repo), "--history"]) == 1
    err = capsys.readouterr().err
    assert "1 finding(s)" in err and blob[:12] not in err


@pytest.mark.parametrize("wrong", ["line", "rule", "digest", "blob_sha256"])
def test_secret_scan_history_waiver_must_match_every_field(
    repo: Path, monkeypatch: pytest.MonkeyPatch, wrong: str
) -> None:
    body = f'x = 1\nmember = b"{_SECRETS["private-key-block"]}"\n'
    blob = _side_branch_fixture(repo, body)
    good = _waiver_for(body)
    bad = {
        "line": dataclasses.replace(good, line=9),
        "rule": dataclasses.replace(good, rule="github-token"),
        "digest": dataclasses.replace(good, digest="0" * 12),
        "blob_sha256": dataclasses.replace(good, blob_sha256="0" * 64),
    }[wrong]
    monkeypatch.setattr(secret_scan, "HISTORY_WAIVERS", {blob: bad})
    assert secret_scan.main(["--root", str(repo), "--history"]) == 1


def test_secret_scan_history_waiver_does_not_cover_a_second_finding_or_the_work_tree(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    header = _SECRETS["private-key-block"]
    body = f'x = 1\nmember = b"{header}"\nnote = "{_SECRETS["huggingface-token"]}"\n'
    blob = _side_branch_fixture(repo, body)
    monkeypatch.setattr(secret_scan, "HISTORY_WAIVERS", {blob: _waiver_for(body)})
    findings, _, waived = secret_scan.scan_history(repo, secret_scan.HISTORY_WAIVERS)
    assert [f.rule for f in waived] == ["private-key-block"]
    assert [f.rule for f in findings] == ["huggingface-token"]
    # The waived blob checked out into the work tree is refused: waivers are history-only.
    _git(repo, "checkout", "-q", "side")
    assert secret_scan.main(["--root", str(repo), "--history"]) == 1


def test_every_history_waiver_is_pinned_and_the_blob_it_names_holds_no_key() -> None:
    for sha, waiver in secret_scan.HISTORY_WAIVERS.items():
        assert re.fullmatch(r"[0-9a-f]{40}", sha) and re.fullmatch(r"[0-9a-f]{64}", waiver.blob_sha256)
        assert waiver.rule in secret_scan.RULES and waiver.line > 0 and len(waiver.reason) > 40
        proc = subprocess.run(["git", "-C", str(_REPO), "cat-file", "blob", sha], capture_output=True, check=False)
        if proc.returncode != 0:
            continue  # the ref holding it is not in this clone; the pin is all that can be checked
        assert hashlib.sha256(proc.stdout).hexdigest() == waiver.blob_sha256
        lines = proc.stdout.decode().splitlines()
        match = secret_scan.RULES[waiver.rule].search(lines[waiver.line - 1])
        assert match is not None
        # A header closed by the quote of its own literal, and no key footer anywhere.
        assert lines[waiver.line - 1][match.end()] in "\"'"
        assert not any("-----END " in line for line in lines)
        # Not reachable from HEAD: the waiver is for a side ref only.
        tree = subprocess.run(
            ["git", "-C", str(_REPO), "rev-list", "--objects", "HEAD"], capture_output=True, text=True, check=True
        ).stdout
        assert sha not in tree


def test_secret_scan_history_refuses_a_shallow_clone(repo: Path, tmp_path: Path) -> None:
    _commit(repo, "second")
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{repo}", str(shallow)], check=True)
    assert secret_scan.main(["--root", str(shallow), "--history"]) == 2


# --- freeze gate ---------------------------------------------------------------------------------


@pytest.fixture
def frozen_repo(repo: Path) -> Path:
    (repo / "docs" / "RUBRIC.md").write_text("rule 1\n")
    (repo / "docs" / "PRE-REGISTRATION.md").write_text("H1\n")
    (repo / "data" / "membership").mkdir(parents=True)
    (repo / "data" / "membership" / "G200-ego.json").write_text("[]\n")
    _commit(repo, "inputs")
    assert check_frozen.main(["--root", str(repo), "--write"]) == 0
    _commit(repo, "freeze")
    return repo


def test_freeze_gate_passes_then_fails_on_a_one_byte_edit(frozen_repo: Path) -> None:
    assert check_frozen.verify(frozen_repo) == []
    (frozen_repo / "docs" / "RUBRIC.md").write_text("rule 1.\n")
    findings = check_frozen.verify(frozen_repo)
    assert len(findings) == 1 and findings[0].startswith("docs/RUBRIC.md: frozen at ")


def test_freeze_gate_manifest_is_plain_sha256sum_format(frozen_repo: Path) -> None:
    manifest = check_frozen.read_manifest(frozen_repo / check_frozen.MANIFEST)
    assert sorted(manifest) == ["data/membership/G200-ego.json", "docs/PRE-REGISTRATION.md", "docs/RUBRIC.md"]
    for name, digest in manifest.items():
        assert digest == hashlib.sha256((frozen_repo / name).read_bytes()).hexdigest()


def test_freeze_gate_write_never_replaces_a_recorded_digest(frozen_repo: Path) -> None:
    before = (frozen_repo / check_frozen.MANIFEST).read_text()
    (frozen_repo / "docs" / "RUBRIC.md").write_text("rule 1, softened\n")
    assert check_frozen.main(["--root", str(frozen_repo), "--write"]) == 0
    assert (frozen_repo / check_frozen.MANIFEST).read_text() == before
    assert check_frozen.main(["--root", str(frozen_repo)]) == 1


def test_freeze_gate_fails_on_a_deleted_file_and_on_an_unlisted_frozen_file(frozen_repo: Path) -> None:
    (frozen_repo / "docs" / "PRE-REGISTRATION.md").unlink()
    (frozen_repo / "data" / "membership" / "G200-epic.json").write_text("[]\n")
    _git(frozen_repo, "add", "-A")
    findings = check_frozen.verify(frozen_repo)
    assert "docs/PRE-REGISTRATION.md: frozen, but the file is gone" in findings
    assert any(f.startswith("data/membership/G200-epic.json: matches a frozen pattern") for f in findings)


def test_freeze_gate_base_mode_catches_an_edit_that_also_rewrote_the_manifest(frozen_repo: Path) -> None:
    base = _git(frozen_repo, "rev-parse", "HEAD").strip()
    (frozen_repo / "docs" / "RUBRIC.md").write_text("rule 1, softened\n")
    (frozen_repo / check_frozen.MANIFEST).unlink()
    assert check_frozen.main(["--root", str(frozen_repo), "--write"]) == 0
    _commit(frozen_repo, "edit and re-freeze")
    # Self-consistent now, so the plain check passes -- which is why CI also runs --base.
    assert check_frozen.verify(frozen_repo) == []
    findings = check_frozen.verify_against_base(frozen_repo, base)
    assert any(f.startswith("docs/RUBRIC.md: frozen, and changed between") for f in findings)
    assert any("line removed or rewritten" in f and "docs/RUBRIC.md" in f for f in findings)


def test_freeze_gate_base_mode_allows_adding_a_new_frozen_file(frozen_repo: Path) -> None:
    base = _git(frozen_repo, "rev-parse", "HEAD").strip()
    (frozen_repo / "data" / "membership" / "V3.json").write_text("[]\n")
    _git(frozen_repo, "add", "-A")
    assert check_frozen.main(["--root", str(frozen_repo), "--write"]) == 0
    _commit(frozen_repo, "new sample")
    assert check_frozen.main(["--root", str(frozen_repo), "--base", base]) == 0


def test_freeze_gate_fails_without_a_manifest(repo: Path) -> None:
    assert check_frozen.main(["--root", str(repo)]) == 1


# --- release hygiene -----------------------------------------------------------------------------

_JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
_VZIP_HEAD = "a" * 40
_VZIP_RUN_ID = 47569991540
_VZIP_ARTIFACT_ID = 123456789


def _zip_member_bytes(payload: bytes, *, extra_member: bool = False, comment: bytes = b"") -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("validate.log", payload)
        if extra_member:
            archive.writestr("extra.txt", b"extra\n")
        archive.comment = comment
    return out.getvalue()


def _canonical_validation_log(body: str = "ok\n") -> bytes:
    text = (
        f"validation-log-v2 start=2026-01-01T00:00:00Z head={_VZIP_HEAD} python=Python 3.11.9 "
        "python_executable=/usr/bin/python cwd=/tmp/repo worktree=clean command=make validate\n"
        + body
        + "validation-log-v2 rc=0 end=2026-01-01T00:00:01Z\n"
    )
    return text.encode()


def _validation_zip_entry(data: bytes, payload: bytes) -> dict[str, Any]:
    digest = hashlib.sha256(data).hexdigest()
    payload_digest = hashlib.sha256(payload).hexdigest()
    provenance = vlog.parse_provenance(payload.decode())
    assert provenance is not None
    artifact_name = f"validation-log-{_VZIP_HEAD}"
    return {
        "object": f"docs/archive/objects/{digest}.zip",
        "sha256": digest,
        "bytes": len(data),
        "kind": evidence_archive.HOSTED_VALIDATION_LOG,
        "title": f"validation log artifact of run {_VZIP_RUN_ID}",
        "run": {
            "id": _VZIP_RUN_ID,
            "head_branch": "hillclimb/test",
            "head_sha": _VZIP_HEAD,
            "status": "completed",
            "conclusion": "success",
            "validate_job": {
                "name": "validate",
                "conclusion": "success",
                "step": evidence_archive.VALIDATE_STEP_NAME,
                "step_conclusion": "success",
            },
        },
        "artifact": {
            "id": _VZIP_ARTIFACT_ID,
            "name": artifact_name,
            "size_in_bytes": len(data),
            "digest": f"sha256:{digest}",
            "expired": False,
            "created_at": "2026-01-01T00:00:02Z",
            "expires_at": "2026-02-01T00:00:02Z",
        },
        "validation_log": {
            "member": "validate.log",
            "sha256": payload_digest,
            "bytes": len(payload),
            "lines": len(payload.splitlines()),
            "provenance": provenance,
        },
        "source": {
            "api": f"https://api.github.com/repos/caiotheodoro/vernier/actions/artifacts/{_VZIP_ARTIFACT_ID}",
            "zip_api": f"https://api.github.com/repos/caiotheodoro/vernier/actions/artifacts/{_VZIP_ARTIFACT_ID}/zip",
            "retrieved_utc": "2026-01-01T00:00:03Z",
        },
    }


def _stage_validation_zip(repo: Path, data: bytes, entry: dict[str, Any] | None, *, object_path: str | None = None) -> str:
    rel = object_path or (str(entry["object"]) if entry is not None else f"docs/archive/objects/{hashlib.sha256(data).hexdigest()}.zip")
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    objects = [] if entry is None else [entry]
    (repo / "docs" / "archive").mkdir(parents=True, exist_ok=True)
    (repo / "docs" / "archive" / "MANIFEST.json").write_text(json.dumps({"schema": "test", "objects": objects}) + "\n")
    _git(repo, "add", "-A")
    return rel


def test_release_hygiene_passes_on_a_clean_repo(repo: Path) -> None:
    findings, n_tracked, _ = hygiene.check_tracked(repo)
    assert findings == [] and n_tracked == 2


def test_release_hygiene_exempts_a_simple_rule15_validation_log_zip(repo: Path) -> None:
    payload = _canonical_validation_log()
    data = _zip_member_bytes(payload)
    entry = _validation_zip_entry(data, payload)
    rel = _stage_validation_zip(repo, data, entry)
    findings, _, _ = hygiene.check_tracked(repo)
    assert findings == [], findings
    assert hygiene._is_exempted_validation_log_zip(rel, data, hygiene._hosted_validation_log_entries(repo))


@pytest.mark.parametrize(
    "case",
    [
        "unregistered",
        "extra-member",
        "embedded-image",
        "trailing-bytes",
        "archive-comment",
        "central-padding",
        "local-size-mismatch",
    ],
)
def test_release_hygiene_does_not_exempt_a_zip_outside_the_narrow_rule15_shape(repo: Path, case: str) -> None:
    body = "ok\n"
    if case == "embedded-image":
        body = "/9j/4AAQ" + "A" * 80 + "\n"
    payload = _canonical_validation_log(body)
    data = _zip_member_bytes(
        payload,
        extra_member=case == "extra-member",
        comment=b"comment" if case == "archive-comment" else b"",
    )
    if case == "trailing-bytes":
        data += b"trailing"
    if case == "central-padding":
        eocd = data.rfind(b"PK\x05\x06")
        data = data[:eocd] + b"x" + data[eocd:]
    if case == "local-size-mismatch":
        mutable = bytearray(data)
        mutable[18:22] = (int.from_bytes(mutable[18:22], "little") + 1).to_bytes(4, "little")
        data = bytes(mutable)
    entry = None if case == "unregistered" else _validation_zip_entry(data, payload)
    rel = _stage_validation_zip(repo, data, entry)
    findings, _, _ = hygiene.check_tracked(repo)
    assert f"{rel}: forbidden file type" in findings


def test_release_hygiene_does_not_exempt_the_right_zip_under_the_wrong_content_address(repo: Path) -> None:
    payload = _canonical_validation_log()
    data = _zip_member_bytes(payload)
    entry = _validation_zip_entry(data, payload)
    wrong = f"docs/archive/objects/{'0' * 64}.zip"
    entry["object"] = wrong
    rel = _stage_validation_zip(repo, data, entry, object_path=wrong)
    findings, _, _ = hygiene.check_tracked(repo)
    assert f"{rel}: forbidden file type" in findings


def test_the_committed_rule15_validation_log_zips_are_not_release_hygiene_findings() -> None:
    findings, _, _ = hygiene.check_tracked(_REPO)
    zip_findings = [f for f in findings if f.startswith("docs/archive/objects/") and f.endswith(": forbidden file type")]
    assert zip_findings == []


def test_release_hygiene_fails_on_a_force_added_ignored_file(repo: Path) -> None:
    (repo / ".env").write_text("X=1\n")
    _git(repo, "add", "-f", ".env")
    findings, _, _ = hygiene.check_tracked(repo)
    assert ".env: tracked although .gitignore ignores it" in findings
    assert ".env: forbidden file type" in findings


def test_release_hygiene_identifies_an_image_by_content_not_by_name(repo: Path) -> None:
    (repo / "data.json").write_bytes(_JPEG)
    _git(repo, "add", "-A")
    findings, _, _ = hygiene.check_tracked(repo)
    assert findings == ["data.json: content is a JPEG image, whatever its name says"]


def test_release_hygiene_fails_on_a_base64_image_inlined_into_json_but_not_on_code_that_builds_one(repo: Path) -> None:
    payload = "/9j/4AAQ" + "A" * 80
    (repo / "frames.json").write_text(json.dumps({"image": payload}))
    (repo / "judge.py").write_text('url = f"data:image/jpeg;base64,{encoded}"\n')
    _git(repo, "add", "-A")
    findings, _, _ = hygiene.check_tracked(repo)
    assert findings == ["frames.json: embeds base64 image data"]


def test_release_hygiene_enforces_the_size_cap_with_its_allowlist(repo: Path) -> None:
    big = "x" * (hygiene.MAX_TRACKED_BYTES + 1)
    (repo / "data" / "membership").mkdir(parents=True)
    (repo / "data" / "membership" / "S10k-U.json").write_text(big)
    (repo / "data" / "scratch_dump.json").write_text(big)
    _git(repo, "add", "-A")
    findings, _, _ = hygiene.check_tracked(repo)
    assert len(findings) == 1 and findings[0].startswith("data/scratch_dump.json: ")


def test_release_hygiene_admits_only_the_archived_validation_log_zip_shape(repo: Path) -> None:
    """The zip exception is evidentiary, not a zip allowlist: digest-named, manifest-classified,
    exactly one canonical text log, and still scanned for embedded image data."""

    def artifact(payload: str) -> tuple[str, bytes]:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
            zipped.writestr("validate.log", payload)
        data = buffer.getvalue()
        return f"docs/archive/objects/{hashlib.sha256(data).hexdigest()}.zip", data

    def write_case(rel: str, data: bytes, *, manifest: bool = True) -> None:
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        entry = {"object": rel, "kind": evidence_archive.HOSTED_VALIDATION_LOG, "sha256": digest, "bytes": len(data), "artifact": {"digest": "sha256:" + digest, "size_in_bytes": len(data)}} if manifest else {}
        (repo / evidence_archive.MANIFEST).parent.mkdir(parents=True, exist_ok=True)
        (repo / evidence_archive.MANIFEST).write_text(json.dumps({"objects": [entry] if entry else []}))

    log = (
        "validation-log-v2 start=2026-01-01T00:00:00Z head=" + "0" * 40 +
        " python=Python 3.15.2 python_executable=/usr/bin/python cwd=/tmp/repo worktree=clean command=make validate\n"
        "output\nvalidation-log-v2 rc=0 end=2026-01-01T00:00:01Z\n"
    )
    rel, data = artifact(log)
    write_case(rel, data)
    _git(repo, "add", "-A")
    findings, _, _ = hygiene.check_tracked(repo)
    assert not any(rel in finding for finding in findings)

    write_case(rel, data, manifest=False)
    _git(repo, "add", "-A")
    findings, _, _ = hygiene.check_tracked(repo)
    assert any(rel in finding and "files it as a hosted validation-log artifact 0 time(s)" in finding for finding in findings)

    (repo / rel).unlink()
    hidden_rel, hidden = artifact(log.replace("output\n", "output\ndata:image/jpeg;base64,/9j/4AAQ" + "A" * 80 + "\n"))
    write_case(hidden_rel, hidden)
    _git(repo, "add", "-A")
    findings, _, _ = hygiene.check_tracked(repo)
    assert any(hidden_rel in finding and "validate.log embeds base64 image data" in finding for finding in findings)

    (repo / hidden_rel).unlink()
    large_log = log.replace("output\n", "output\n" * ((hygiene.MAX_VALIDATION_LOG_MEMBER_BYTES // len("output\n")) + 1))
    large_rel, large = artifact(large_log)
    write_case(large_rel, large)
    _git(repo, "add", "-A")
    findings, _, _ = hygiene.check_tracked(repo)
    assert any(large_rel in finding and "over the" in finding and "inspection cap" in finding for finding in findings)


def test_release_hygiene_scans_staged_release_trees_for_frames(repo: Path) -> None:
    staged = repo / "hf" / "dataset"
    staged.mkdir(parents=True)
    (staged / "labels.json").write_text("{}\n")
    assert hygiene.check_release_dirs(repo) == ([], ["hf"])
    (staged / "frame_0001.jpg").write_bytes(_JPEG)
    (staged / "link").symlink_to("/etc/hostname")
    findings, _ = hygiene.check_release_dirs(repo)
    assert "hf/dataset/frame_0001.jpg: forbidden file type" in findings
    assert "hf/dataset/frame_0001.jpg: content is a JPEG image, whatever its name says" in findings
    assert any(f.startswith("hf/dataset/link: symlink") for f in findings)


# --- deterministic artifacts ---------------------------------------------------------------------


def _generator(root: Path, body: str) -> det.Generator:
    (root / "gen.py").write_text(body)
    return det.Generator("toy", ("gen.py",), ("out",))


def test_determinism_gate_passes_when_the_generator_reproduces_the_committed_bytes(tmp_path: Path) -> None:
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "a.json").write_text('{"n": 1}\n')
    gen = _generator(tmp_path, "open('out/a.json', 'w').write('{\"n\": 1}\\n')\n")
    assert det.check(tmp_path, gen) == []


def test_determinism_gate_reports_drift_and_restores_the_tree(tmp_path: Path) -> None:
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "a.json").write_text('{"n": 1}\n')
    (tmp_path / "out" / "stale.json").write_text("{}\n")
    gen = _generator(
        tmp_path,
        "import os\nopen('out/a.json', 'w').write('{\"n\": 2}\\n')\n"
        "open('out/new.json', 'w').write('{}\\n')\nos.remove('out/stale.json')\n",
    )
    drift = det.check(tmp_path, gen)
    assert len(drift) == 3
    assert any(line.startswith("out/a.json: committed ") for line in drift)
    assert "out/new.json: written by the generator, but not committed" in drift
    assert "out/stale.json: committed, but the generator no longer writes it" in drift
    assert (tmp_path / "out" / "a.json").read_text() == '{"n": 1}\n'
    assert (tmp_path / "out" / "stale.json").read_text() == "{}\n"
    assert not (tmp_path / "out" / "new.json").exists()


def test_determinism_gate_reports_a_generator_that_fails(tmp_path: Path) -> None:
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "a.json").write_text("{}\n")
    gen = _generator(tmp_path, "raise SystemExit(3)\n")
    assert det.check(tmp_path, gen)[0].startswith("toy: generator exited 3")


def test_determinism_gate_excludes_only_the_commit_stamp_line(tmp_path: Path) -> None:
    path = tmp_path / "paper" / "generated" / "provenance.tex"
    path.parent.mkdir(parents=True)
    old = b"\\newcommand{\\vernierGitRev}{aaaaaaa}\n\\newcommand{\\vernierNPrimary}{153}\n"
    new_rev = old.replace(b"aaaaaaa", b"bbbbbbb")
    new_count = old.replace(b"153", b"154")
    assert det.compare(tmp_path, {path: old}, {path: new_rev}) == []
    assert len(det.compare(tmp_path, {path: old}, {path: new_count})) == 1


def test_determinism_gate_every_generator_names_a_script_and_outputs_that_exist() -> None:
    for generator in det.GENERATORS:
        assert (_REPO / generator.argv[0]).is_file(), generator.name
        assert det.snapshot(_REPO, generator.outputs), generator.name


# --- CI provenance -------------------------------------------------------------------------------


def test_ci_provenance_is_deterministic_and_matches_the_files_it_names(repo: Path) -> None:
    (repo / "data").mkdir()
    (repo / "data" / "result.json").write_text('{"x": 1}\n')
    (repo / "constraints.txt").write_text("numpy==0\n")
    head = _commit(repo, "artifacts")
    first, second = ci_provenance.build(repo), ci_provenance.build(repo)
    assert first == second
    assert first["git"] == {"commit": head, "tree": _git(repo, "rev-parse", "HEAD^{tree}").strip(), "shallow": False, "dirty_paths": []}
    assert sorted(first["artifacts"]) == ["constraints.txt", "data/result.json"]
    assert first["artifacts"]["data/result.json"] == hashlib.sha256(b'{"x": 1}\n').hexdigest()
    assert "timestamp" not in json.dumps(first) and "hostname" not in json.dumps(first)


def test_ci_provenance_require_clean_fails_on_a_modified_tree(repo: Path, tmp_path: Path) -> None:
    out = tmp_path / "p.json"
    assert ci_provenance.main(["--root", str(repo), "--out", str(out), "--require-clean"]) == 0
    (repo / "README.md").write_text("edited\n")
    assert ci_provenance.main(["--root", str(repo), "--out", str(out), "--require-clean"]) == 1
    assert json.loads(out.read_text())["git"]["dirty_paths"] == ["README.md"]


# --- this repository -----------------------------------------------------------------------------


def test_this_repository_passes_the_privacy_gate() -> None:
    findings, _ = privacy_gate.run(_REPO, require_history=False)
    assert findings == []


def test_this_repository_has_no_credential_shaped_string_in_a_tracked_file() -> None:
    findings, scanned = secret_scan.scan_worktree(_REPO)
    assert scanned > 0
    assert [f.render() for f in findings] == []


def test_this_repository_matches_its_frozen_manifest() -> None:
    assert check_frozen.verify(_REPO) == []
    manifest = check_frozen.read_manifest(_REPO / check_frozen.MANIFEST)
    for required in ("docs/PRE-REGISTRATION.md", "docs/RUBRIC.md", "docs/PREREG-V2.md",
                     "data/membership/G200-ego.json", "data/membership/G200-ego4d.json", "data/membership/G200-epic.json"):
        assert required in manifest


def test_frozen_manifest_agrees_with_the_digests_prereg_v2_already_published() -> None:
    manifest = check_frozen.read_manifest(_REPO / check_frozen.MANIFEST)
    digest, name = (_REPO / "docs" / "PREREG-V2.md.sha256").read_text().split()
    assert manifest[name] == digest
    prereg = (_REPO / "docs" / "PREREG-V2.md").read_text()
    for sample in ("V2-R2-153", "V2-EXTRA-117"):
        assert f"`{manifest[f'data/membership/{sample}.json']}`" in prereg


def test_this_repository_passes_release_hygiene() -> None:
    findings, _, _ = hygiene.check_tracked(_REPO)
    assert findings == []
    staged, _ = hygiene.check_release_dirs(_REPO)
    assert staged == []


def test_ci_workflow_pins_every_action_to_a_commit_and_grants_read_only_permissions() -> None:
    import re

    text = (_REPO / ".github" / "workflows" / "ci.yml").read_text()
    uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)", text, flags=re.MULTILINE)
    assert uses
    for ref in uses:
        assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", ref), f"{ref} is not pinned to a commit SHA"
    assert re.search(r"^permissions:\n  contents: read\n", text, flags=re.MULTILINE)
    assert "persist-credentials: false" in text
    assert "pull_request_target" not in text
    for gate in ("make validate", "privacy_gate.py --require-history", "secret_scan.py --history",
                 "check_frozen.py --base", "check_deterministic_artifacts.py --slow", "ci_provenance.py"):
        assert gate in text, gate


def test_validate_runs_every_new_gate_and_the_pre_commit_hook_runs_the_fast_ones() -> None:
    makefile = (_REPO / "Makefile").read_text()
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    for target in ("privacy-gate", "secret-scan", "check-frozen", "release-hygiene", "check-deterministic"):
        assert f" {target}" in validate, target
    hook = (_REPO / "scripts" / "pre-commit").read_text()
    for target in ("privacy-gate", "secret-scan", "check-frozen", "release-hygiene"):
        assert target in hook, target
