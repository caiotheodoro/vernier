"""The integration composition block is derived from merges and entry provenance, not typed."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import integration_composition_report as icr  # noqa: E402

PYTHON = sys.executable


@pytest.fixture(scope="module")
def composition() -> icr.Composition:
    return icr.wave19_composition(_REPO)


def test_wave19_merge_order_and_decision_mapping_are_machine_derived(composition: icr.Composition) -> None:
    assert [lane.branch for lane in composition.lanes] == [
        "hillclimb/w19/vernier-integration-precision-mirror-hygiene",
        "hillclimb/w19/vernier-hf-space-publish-plan-bytes-repair",
        "hillclimb/w19/vernier-waiver-clone-dependent-judgement-repair",
        "hillclimb/w19/vernier-adversarial-w18-close-verifier-audit",
        "hillclimb/w19/vernier-hosted-red-15fails-6errors-logical-repair",
        "hillclimb/w19/vernier-history-waiver-owner-followup-logical-repair",
        "hillclimb/w19/vernier-red-ledger-close-chain-continuation",
        "hillclimb/w19/vernier-adversarial-audit-artifact-fixedpoint",
        "hillclimb/w19/vernier-close-integration-checklist-fixedpoint",
        "hillclimb/w19/vernier-owner-dossier-availability-order-repair",
    ]
    assert [lane.decision_entry for lane in composition.lanes] == [
        "D262",
        "D263",
        None,
        "D264",
        "D265",
        "D266",
        "D267",
        "D268",
        "D269",
        "D270",
    ]
    assert composition.integration_entry == "D271"
    note = composition.no_entry_lanes[0].no_entry_note
    assert note is not None
    assert "deliberately carried no entry" in note


def test_the_generated_block_states_the_entryless_lane_and_passes(composition: icr.Composition) -> None:
    block = icr.render_composition_block(composition)
    assert "10 accepted lane merges; 9 carry worker decision entries (D262–D270); 1 carries no matching" in block
    assert "`hillclimb/w19/vernier-waiver-clone-dependent-judgement-repair` — the integration composition entry says" in block
    assert block.index("vernier-waiver-clone-dependent-judgement-repair") < block.index("vernier-adversarial-w18-close-verifier-audit")
    assert icr.composition_problems(block, composition) == []


def test_the_committed_wave19_correction_block_is_current() -> None:
    assert icr.check_wave19_artifact(_REPO) == []


def test_the_wave19_off_by_one_report_excerpt_is_refused(composition: icr.Composition) -> None:
    problems = icr.composition_problems(icr.WAVE19_WRONG_MAPPING_EXCERPT, composition)
    assert any("maps it to D265" in problem and "hosted-red" in problem for problem in problems)
    assert any("has no worker decision entry" in problem and "waiver-clone" in problem for problem in problems)
    assert any("not in merge order" in problem for problem in problems)
    assert any("universal claim" in problem for problem in problems)


def test_a_missing_lane_and_a_missing_no_entry_marker_are_refused(composition: icr.Composition) -> None:
    block = icr.render_composition_block(composition)
    without_owner = "\n".join(line for line in block.splitlines() if "owner-dossier-availability" not in line) + "\n"
    assert any("omits merge-order lane 10" in problem for problem in icr.composition_problems(without_owner, composition))
    vague_no_entry = block.replace(
        "the integration composition entry says this lane deliberately carried no entry",
        "checkpoint accepted",
    )
    assert any("does not say so precisely" in problem for problem in icr.composition_problems(vague_no_entry, composition))


def test_an_outside_report_with_no_accepted_section_is_not_rewritten_or_completed(composition: icr.Composition) -> None:
    assert icr.composition_problems("A report that does not discuss lane composition.\n", composition) == []


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def _commit_all(root: Path, message: str) -> str:
    _git(root, "add", ".")
    _git(root, "commit", "-m", message)
    return _git(root, "rev-parse", "HEAD")


def test_the_composition_is_derived_in_a_scratch_git_history(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "user.name", "Test")
    decisions = repo / "docs" / "DECISIONS.md"
    decisions.parent.mkdir()
    decisions.write_text("# Decisions\n", encoding="utf-8")
    base = _commit_all(repo, "base")
    default_branch = _git(repo, "branch", "--show-current")

    _git(repo, "checkout", "-b", "hillclimb/w7/lane-entry", base)
    decisions.write_text(
        "# Decisions\n\n## D100 — Lane entry\n\nWritten on `hillclimb/w7/lane-entry`. Post hoc.\n",
        encoding="utf-8",
    )
    _commit_all(repo, "lane entry")
    _git(repo, "checkout", default_branch)
    _git(
        repo,
        "merge",
        "--no-ff",
        "hillclimb/w7/lane-entry",
        "-m",
        "Merge remote-tracking branch 'origin/hillclimb/w7/lane-entry' into hillclimb/w7-integrated",
    )

    _git(repo, "checkout", "-b", "hillclimb/w7/lane-no-entry", base)
    (repo / "other.txt").write_text("other\n", encoding="utf-8")
    _commit_all(repo, "lane without entry")
    _git(repo, "checkout", default_branch)
    _git(
        repo,
        "merge",
        "--no-ff",
        "hillclimb/w7/lane-no-entry",
        "-m",
        "Merge remote-tracking branch 'origin/hillclimb/w7/lane-no-entry' into hillclimb/w7-integrated",
    )

    decisions.write_text(
        decisions.read_text(encoding="utf-8")
        + "\n## D101 — Integration\n\nThe lane-no-entry lane deliberately carried no entry.\n",
        encoding="utf-8",
    )
    head = _commit_all(repo, "integration entry")
    composition = icr.build_composition(repo, base, head, 7, "D101")
    assert [(lane.branch, lane.decision_entry) for lane in composition.lanes] == [
        ("hillclimb/w7/lane-entry", "D100"),
        ("hillclimb/w7/lane-no-entry", None),
    ]
    note = composition.lanes[1].no_entry_note
    assert note is not None
    assert "deliberately carried no entry" in note
    assert icr.composition_problems(icr.render_composition_block(composition), composition) == []


def test_branch_provenance_parser_reads_multiple_entries(tmp_path: Path) -> None:
    text = """# Decisions

## D200 — One

Written on `hillclimb/w8/lane`.

## D201 — Two

Written on `hillclimb/w8/lane`.
"""
    entries = icr.decision_entries(text)
    assert [entry.number for entry in entries] == ["D200", "D201"]
    assert all(entry.branch == "hillclimb/w8/lane" for entry in entries)


def test_ambiguous_branch_provenance_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    decisions = tmp_path / "docs" / "DECISIONS.md"
    decisions.parent.mkdir()
    decisions.write_text(
        """# Decisions

## D200 — One

Written on `hillclimb/w8/lane`.

## D201 — Two

Written on `hillclimb/w8/lane`.

## D202 — Integration

No lane is named entryless.
""",
        encoding="utf-8",
    )

    def one_merge(root: Path, base: str, head: str, wave: int) -> tuple[icr.MergeLaneCommit, ...]:
        return (icr.MergeLaneCommit(commit="c" * 40, parents=("p" * 40, "q" * 40), branch="hillclimb/w8/lane"),)

    monkeypatch.setattr(icr, "merge_lane_commits", one_merge)
    with pytest.raises(RuntimeError, match="ambiguous decision-entry provenance"):
        icr.build_composition(tmp_path, "a" * 40, "b" * 40, 8, "D202")


def test_the_cli_check_and_lint_exit_codes(tmp_path: Path, composition: icr.Composition) -> None:
    good = tmp_path / "good.md"
    good.write_text(icr.render_composition_block(composition), encoding="utf-8")
    command = [
        PYTHON,
        str(_REPO / "scripts" / "integration_composition_report.py"),
        "--base",
        icr.WAVE19_BASE,
        "--head",
        icr.WAVE19_HEAD,
        "--wave",
        "19",
        "--integration-entry",
        "D271",
        "--lint-report",
        str(good),
    ]
    result = subprocess.run(command, capture_output=True, text=True, cwd=_REPO)
    assert result.returncode == 0, result.stdout + result.stderr
    bad = tmp_path / "bad.md"
    bad.write_text(icr.WAVE19_WRONG_MAPPING_EXCERPT, encoding="utf-8")
    command[command.index(str(good))] = str(bad)
    result = subprocess.run(command, capture_output=True, text=True, cwd=_REPO)
    assert result.returncode == 1
    assert "REFUSING" in result.stdout
    check = subprocess.run(
        [PYTHON, str(_REPO / "scripts" / "integration_composition_report.py"), "--check-wave19-artifact"],
        capture_output=True,
        text=True,
        cwd=_REPO,
    )
    assert check.returncode == 0, check.stdout + check.stderr


def test_the_make_target_is_discoverable_but_not_part_of_validate() -> None:
    makefile = (_REPO / "Makefile").read_text(encoding="utf-8")
    assert "integration-composition-report:" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate: "))
    assert "integration-composition-report" not in validate
