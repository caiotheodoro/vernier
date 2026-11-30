"""Behavioural tests for `scripts/check_reproduction.py` and the commands
`docs/REPRODUCTION.md` tells a stranger to run.

The step runner is exercised against a synthetic tree (`tmp_path`); the real run over this
repository's committed results is `make check-reproduction`, part of `make validate`.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

from check_reproduction import STEPS, Step, drifted_paths, run_step  # noqa: E402


def _script(root: Path, body: str) -> None:
    (root / "step.py").write_text(body)


def test_step_that_rewrites_identical_bytes_passes(tmp_path: Path) -> None:
    (tmp_path / "out.json").write_text('{"a": 1}')
    _script(tmp_path, "open('out.json', 'w').write('{\"a\": 1}')\n")

    result = run_step(Step("s", ("step.py",), ("out.json",)), tmp_path)

    assert result.ok
    assert result.drifted == ()


def test_drift_is_reported_and_the_committed_bytes_are_put_back(tmp_path: Path) -> None:
    (tmp_path / "out.json").write_text('{"a": 1}')
    _script(tmp_path, "open('out.json', 'w').write('{\"a\": 2}')\n")

    result = run_step(Step("s", ("step.py",), ("out.json",)), tmp_path)

    assert not result.ok
    assert result.drifted == ("out.json",)
    assert (tmp_path / "out.json").read_text() == '{"a": 1}'


def test_keep_leaves_the_regenerated_file_for_diffing(tmp_path: Path) -> None:
    (tmp_path / "out.json").write_text('{"a": 1}')
    _script(tmp_path, "open('out.json', 'w').write('{\"a\": 2}')\n")

    result = run_step(Step("s", ("step.py",), ("out.json",)), tmp_path, keep=True)

    assert result.drifted == ("out.json",)
    assert (tmp_path / "out.json").read_text() == '{"a": 2}'


def test_new_and_deleted_files_in_an_output_directory_are_drift(tmp_path: Path) -> None:
    (tmp_path / "gen").mkdir()
    (tmp_path / "gen" / "old.tex").write_text("old")
    _script(
        tmp_path,
        "import os\nos.remove('gen/old.tex')\nopen('gen/new.tex', 'w').write('new')\n",
    )

    result = run_step(Step("s", ("step.py",), ("gen",)), tmp_path)

    assert result.drifted == ("gen/new.tex", "gen/old.tex")
    assert (tmp_path / "gen" / "old.tex").read_text() == "old"
    assert not (tmp_path / "gen" / "new.tex").exists()


def test_unexpected_exit_code_fails_even_when_bytes_match(tmp_path: Path) -> None:
    (tmp_path / "out.json").write_text("{}")
    _script(tmp_path, "import sys\nsys.exit(3)\n")

    result = run_step(Step("s", ("step.py",), ("out.json",)), tmp_path)

    assert not result.ok
    assert result.returncode == 3


def test_expected_nonzero_exit_passes_only_at_that_code(tmp_path: Path) -> None:
    (tmp_path / "out.json").write_text("{}")
    _script(tmp_path, "import sys\nsys.exit(1)\n")
    step = Step("s", ("step.py",), ("out.json",), lambda root: 1)

    assert run_step(step, tmp_path).ok


def test_missing_committed_output_fails_without_running(tmp_path: Path) -> None:
    _script(tmp_path, "open('out.json', 'w').write('{}')\n")

    result = run_step(Step("s", ("step.py",), ("out.json",)), tmp_path)

    assert not result.ok
    assert result.drifted == ("out.json",)
    assert not (tmp_path / "out.json").exists()


def test_only_the_git_revision_line_of_provenance_is_exempt() -> None:
    rel = "paper/generated/provenance.tex"
    before = {rel: b"\\newcommand{\\vernierGitRev}{aaaaaaa}\n\\newcommand{\\vernierNClaims}{18}\n"}
    rev_only = {rel: b"\\newcommand{\\vernierGitRev}{bbbbbbb}\n\\newcommand{\\vernierNClaims}{18}\n"}
    figure = {rel: b"\\newcommand{\\vernierGitRev}{aaaaaaa}\n\\newcommand{\\vernierNClaims}{19}\n"}

    assert drifted_paths(before, rev_only) == ()
    assert drifted_paths(before, figure) == (rel,)


def test_every_step_names_a_script_and_outputs_that_are_committed() -> None:
    for step in STEPS:
        assert (_ROOT / step.argv[0]).is_file(), step.name
        for rel in step.outputs:
            assert (_ROOT / rel).exists(), f"{step.name}: {rel}"


def _make_targets() -> tuple[set[str], set[str]]:
    """(every target, the ones whose recipe is the NOT_YET stub)."""
    lines = (_ROOT / "Makefile").read_text().splitlines()
    targets: set[str] = set()
    stubs: set[str] = set()
    for i, line in enumerate(lines):
        m = re.match(r"^([a-z0-9-]+):", line)
        if m is None or line.startswith(".PHONY"):
            continue
        targets.add(m.group(1))
        if i + 1 < len(lines) and lines[i + 1].strip() == "$(NOT_YET)":
            stubs.add(m.group(1))
    return targets, stubs


def _fenced_make_lines(doc: str) -> list[str]:
    in_block = False
    found: list[str] = []
    for line in (_ROOT / doc).read_text().splitlines():
        if line.startswith("```"):
            in_block = not in_block
        elif in_block and re.match(r"^\s*make\s", line):
            found.append(line)
    return found


def test_every_make_command_the_docs_show_exists_and_stubs_are_marked() -> None:
    targets, stubs = _make_targets()
    assert stubs, "the stub detector found nothing; the Makefile's NOT_YET convention changed"
    lines = [line for doc in ("docs/REPRODUCTION.md", "README.md") for line in _fenced_make_lines(doc)]
    assert lines
    for line in lines:
        m = re.match(r"^\s*make\s+([a-z0-9-]+)", line)
        assert m is not None, line
        target = m.group(1)
        assert target in targets, f"no such make target: {line.strip()}"
        if target in stubs:
            assert "not wired" in line, f"documented as runnable but is a stub: {line.strip()}"


def test_check_reproduction_is_part_of_validate() -> None:
    validate = next(
        line for line in (_ROOT / "Makefile").read_text().splitlines() if line.startswith("validate:")
    )
    assert "check-reproduction" in validate.split("##")[0]
