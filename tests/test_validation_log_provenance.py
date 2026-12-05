"""Validation logs are self-attributing evidence, not bare output (D236).

The canonical envelope is small on purpose: full head, interpreter, working directory, dirty
bit and command on the first line; return code and end time on the last. These tests pin the
format, the runner's preservation of a nonzero exit status, the workflow wiring, and the
archive's refusal to admit a new local validation log that cannot say what produced it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import evidence_archive as ea  # noqa: E402
import validation_log as vlog  # noqa: E402

ZERO_HEAD = "0" * 40


def canonical_log(body: str = "pytest: 3 passed\n", *, rc: int = 0, command: str = "make validate") -> str:
    return (
        f"validation-log-v2 start=2026-12-05T00:00:00Z head={ZERO_HEAD} python=Python 3.11.18 "
        f"python_executable=/usr/bin/python3 cwd=/tmp/repo worktree=clean command={command}\n"
        f"{body}"
        f"validation-log-v2 rc={rc} end=2026-12-05T00:00:01Z\n"
    )


def test_the_canonical_envelope_carries_head_interpreter_command_and_exit() -> None:
    text = canonical_log(rc=2, command="make -k validate")
    assert vlog.validate_text(text) == []
    fields = vlog.parse_provenance(text)
    assert fields is not None
    assert fields["head"] == ZERO_HEAD
    assert fields["python"] == "Python 3.11.18"
    assert fields["python_executable"] == "/usr/bin/python3"
    assert fields["command"] == "make -k validate"
    assert fields["worktree"] == "clean"
    assert fields["rc"] == "2"


@pytest.mark.parametrize(
    ("remove", "why"),
    [
        (" head=" + ZERO_HEAD, "head"),
        (" python=Python 3.11.18", "interpreter"),
        (" python_executable=/usr/bin/python3", "interpreter executable"),
        (" command=make validate", "command"),
    ],
)
def test_a_log_missing_a_required_provenance_field_is_not_canonical(remove: str, why: str) -> None:
    broken = canonical_log().replace(remove, "", 1)
    assert broken.splitlines()[0] != canonical_log().splitlines()[0], why
    findings = vlog.validate_text(broken)
    assert findings and "first line" in findings[0], why


def test_the_wave_14_shape_is_legacy_not_accepted_as_the_new_rule() -> None:
    legacy = (
        f"start=2026-12-04T13:12:27Z head={ZERO_HEAD} python=Python 3.11.18 venv=/venv\n"
        "python3 scripts/privacy_gate.py\n"
        "rc=0 end=2026-12-04T14:05:23Z\n"
    )
    assert vlog.validate_text(legacy)
    unprovenanced = "python3 scripts/privacy_gate.py\nrc=0\n"
    assert vlog.validate_text(unprovenanced)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("validate.log", True),
        ("validate-final.log", True),
        ("validate-5350b4c.log", True),
        ("orchestrator-validate-95d95b8.log", True),
        ("rehearse-validate-b98baf3.log", True),
        ("validation-run.log", True),
        ("hosted-47309593633-validate.log", False),
        ("pytest-full-1.log", False),
        ("c10-ci-runs.log", False),
    ],
)
def test_which_log_names_the_archive_rule_covers(name: str, expected: bool) -> None:
    assert vlog.is_validation_log_name(name) is expected


def test_wrap_captured_output_preserves_the_body_and_adds_the_envelope(tmp_path: Path) -> None:
    header = (
        f"validation-log-v2 start=2026-12-05T00:00:00Z head={ZERO_HEAD} python=Python 3.11.18 "
        "python_executable=/usr/bin/python3 cwd=/tmp/repo worktree=dirty command=make -k validate"
    )
    wrapped = vlog.wrap_captured_output(
        ["make", "-k", "validate"],
        tmp_path,
        "output without a final newline",
        1,
        started_at="2026-12-05T00:00:00Z",
        ended_at="2026-12-05T00:00:02Z",
        header_line=header,
    )
    assert "output without a final newline\nvalidation-log-v2 rc=1" in wrapped
    assert wrapped.startswith(header + "\n") and vlog.validate_text(wrapped) == []
    fields = vlog.parse_provenance(wrapped)
    assert fields is not None and fields["worktree"] == "dirty"


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
    }
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=env).stdout.strip()


def _commit_all(root: Path, message: str) -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD")


def test_the_runner_streams_the_command_and_preserves_its_nonzero_status(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "a").write_text("a")
    head = _commit_all(root, "a")
    output = tmp_path / "validate-demo.log"
    command = [
        sys.executable,
        "-c",
        "import sys; print('stdout line'); print('stderr line', file=sys.stderr); raise SystemExit(7)",
    ]
    assert vlog.main(["run", "--output", str(output), "--cwd", str(root), "--", *command]) == 7
    text = output.read_text()
    assert "stdout line" in text and "stderr line" in text
    assert vlog.validate_text(text) == []
    fields = vlog.parse_provenance(text)
    assert fields is not None
    assert fields["head"] == head and fields["worktree"] == "clean" and fields["rc"] == "7"
    assert fields["command"].startswith(sys.executable)


def test_the_archive_refuses_a_new_unprovenanced_validation_log_and_accepts_a_canonical_one(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "a").write_text("a")
    sha = _commit_all(root, "a")
    report_file = tmp_path / "report.md"
    report_file.write_text(f"about {sha}\nLocal validation: `validate-final.log`.\n")
    report = ea.add_report(root, report_file, role=ea.ROLES[0], wave=1, branch="integrated", commit=sha, title=None, now="2026-01-01T00:00:00Z")

    log = tmp_path / "validate-final.log"
    log.write_text("python3 scripts/privacy_gate.py\nrc=0\n")
    with pytest.raises(SystemExit, match="validation-log-v2"):
        ea.add_cited(root, log, cited_by=report, cited_as=None, now="2026-01-02T00:00:00Z")
    assert not list((root / ea.OBJECTS).glob("*.log"))

    log.write_text(canonical_log())
    rel = ea.add_cited(root, log, cited_by=report, cited_as=None, now="2026-01-02T00:00:00Z")
    assert (root / rel).read_text() == canonical_log()
    findings, legacy = ea.validation_log_provenance_errors(root, ea.load_manifest(root))
    assert findings == [] and legacy == 0


def test_the_committed_archive_exempts_exactly_the_known_legacy_objects() -> None:
    manifest = json.loads((_REPO / ea.MANIFEST).read_text())
    findings, legacy = ea.validation_log_provenance_errors(_REPO, manifest)
    assert findings == []
    assert legacy == 10
    digests = {
        str(e.get("sha256"))
        for e in manifest["objects"]
        if e.get("kind") == ea.CITED and vlog.is_validation_log_name(str(e.get("source", {}).get("file_name"))) and vlog.validate_text((_REPO / str(e["object"])).read_text(errors="replace"))
    }
    assert digests == set(ea.LEGACY_UNPROVENANCED_VALIDATION_LOGS)


def test_the_hosted_validate_step_writes_the_canonical_artifact_without_changing_the_verdict() -> None:
    workflow = (_REPO / ".github" / "workflows" / "ci.yml").read_text()
    line = "run: python scripts/validation_log.py run --output validation-log/validate.log -- make validate"
    assert line in workflow
    assert "name: validation-log-${{ github.sha }}" in workflow
    assert "path: validation-log/validate.log" in workflow
    assert "validation-log/" in (_REPO / ".gitignore").read_text()
    assert workflow.index(line) < workflow.index("check_deterministic_artifacts.py --slow")


def test_the_makefile_exposes_validate_log_without_making_it_part_of_validate() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "validate-log:" in makefile
    assert "scripts/validation_log.py run --output scratch/validate-$$(git rev-parse --short=12 HEAD).log -- make -k validate" in makefile
    validate_block = makefile.split("\nvalidate:", 1)[1].split("\n\n", 1)[0]
    assert "validation_log.py" not in validate_block


def test_the_waiver_rehearsal_orchestrator_wraps_its_captured_validate_log() -> None:
    source = (_REPO / "scripts" / "history_waiver_followup.py").read_text()
    assert 'validate_header = vlog.provenance_header(["make", "-k", "validate"], work' in source
    assert "header_line=validate_header" in source
    assert '"log_sha256": _sha256(log)' in source
