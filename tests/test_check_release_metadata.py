"""`scripts/check_release_metadata.py` and the offline half of `scripts/check_availability.py` (D103).

Each failure case copies the real release files into a scratch root and breaks one thing, so
the test says the gate fails for that reason and passes without it. No network anywhere.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import check_availability  # noqa: E402
import check_release_metadata as crm  # noqa: E402

_FILES = (
    *crm.RELEASE_DOCS,
    "Makefile",
    "paper/vernier.tex",
    "docs/AVAILABILITY.json",
    "docs/AVAILABILITY.md",
)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for rel in _FILES:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_ROOT / rel, tmp_path / rel)
    return tmp_path


def _edit(root: Path, rel: str, old: str, new: str) -> None:
    text = (root / rel).read_text()
    assert old in text, f"{rel} no longer contains {old!r}; the test needs the new wording"
    (root / rel).write_text(text.replace(old, new))


def _errors(root: Path, *checks: object) -> list[str]:
    errors: list[str] = []
    for check in checks or (c for c in crm.CHECKS if c is not crm.check_paths):
        check(errors, root)  # type: ignore[operator]
    return errors


def test_repository_passes() -> None:
    assert crm.run() == []


def test_scratch_copy_passes(root: Path) -> None:
    assert _errors(root) == []


def test_hand_edited_availability_report_fails(root: Path) -> None:
    _edit(root, "docs/AVAILABILITY.md", "| no |", "| yes |")
    assert any("not the rendering" in e for e in _errors(root, crm.check_rendering))


def test_render_is_a_pure_function_of_the_snapshot() -> None:
    snapshot = json.loads((_ROOT / "docs/AVAILABILITY.json").read_text())
    assert check_availability.render(snapshot) == check_availability.render(json.loads(json.dumps(snapshot)))
    assert snapshot["observed_at"] in check_availability.render(snapshot)


def test_version_mismatch_between_cff_and_zenodo_fails(root: Path) -> None:
    data = json.loads((root / ".zenodo.json").read_text())
    data["version"] = "paper-v9.9"
    (root / ".zenodo.json").write_text(json.dumps(data))
    assert any("disagree on version" in e for e in _errors(root, crm.check_citation_matches_zenodo))


def test_author_mismatch_fails(root: Path) -> None:
    data = json.loads((root / ".zenodo.json").read_text())
    data["creators"] = data["creators"][:1]
    (root / ".zenodo.json").write_text(json.dumps(data))
    assert any("disagree on authors" in e for e in _errors(root, crm.check_citation_matches_zenodo))


def test_date_drift_from_paper_fails(root: Path) -> None:
    cff = (root / "CITATION.cff").read_text()
    date = crm._cff_scalar(cff, "date-released")
    assert date is not None
    _edit(root, "CITATION.cff", f"date-released: {date}", "date-released: 2031-01-02")
    errors = _errors(root, crm.check_paper_matches_citation)
    assert any("\\date" in e for e in errors)
    assert any("SOURCE_DATE_EPOCH" in e for e in errors)


def test_unobserved_doi_fails(root: Path) -> None:
    (root / "llms.txt").write_text((root / "llms.txt").read_text() + "\nhttps://doi.org/10.5281/zenodo.1\n")
    assert any("zenodo.1 is not a record" in e for e in _errors(root, crm.check_dois))


def test_undeposited_version_must_say_so(root: Path) -> None:
    snapshot = json.loads((root / "docs/AVAILABILITY.json").read_text())
    version = snapshot["release"]["citation_version"]
    if snapshot["release"]["citation_version_is_deposited"]:
        pytest.skip("the current version is deposited; nothing to disclose")
    (root / "llms.txt").write_text(f"vernier, {version}.\n")
    assert any("llms.txt names" in e and "not deposited" in e for e in _errors(root, crm.check_dois))


def test_snapshot_for_another_version_fails(root: Path) -> None:
    snapshot = json.loads((root / "docs/AVAILABILITY.json").read_text())
    snapshot["release"]["citation_version"] = "paper-v0.0"
    (root / "docs/AVAILABILITY.json").write_text(json.dumps(snapshot))
    assert any("make availability" in e for e in _errors(root, crm.check_dois))


def test_make_targets_tells_stub_from_recipe() -> None:
    targets = crm.make_targets("NOT_YET = x\njudge:  ## doc\n\t$(NOT_YET)\ncard: dep  ## doc\n\tpython3 x.py\n")
    assert targets == {"judge": False, "card": True}


@pytest.mark.parametrize(("target", "why"), [("judge", "stub"), ("no-such-target", "not a target")])
def test_reproduction_block_with_unrunnable_command_fails(root: Path, target: str, why: str) -> None:
    path = root / "docs/REPRODUCTION.md"
    path.write_text(path.read_text() + f"\n```\nmake {target}\n```\n")
    assert any(f"`make {target}`" in e and why in e for e in _errors(root, crm.check_reproduction_commands))


def test_missing_path_fails(root: Path) -> None:
    (root / "README.md").write_text("see `scripts/no_such_script.py`\n")
    errors: list[str] = []
    crm.check_paths(errors, root)
    assert any("scripts/no_such_script.py" in e for e in errors)


def test_derive_release_reports_an_undeposited_untagged_version(monkeypatch: pytest.MonkeyPatch) -> None:
    fields = {"version": "paper-v3.0", "doi": "10.5281/zenodo.2"}
    monkeypatch.setattr(check_availability, "_citation_field", lambda name: fields[name])
    release = check_availability.derive_release(
        {"tags": {"paper-v2.0": "a" * 40}, "main": "b" * 40},
        {"records": [{"version": "paper-v2.0", "doi": "10.5281/zenodo.2"}]},
        {"dataset": {"card_digest": "x", "files": {"f": {"identical": False, "on_hub": True}}}, "repo_card_digest": "y", "space": {}},
    )
    assert release["citation_version_is_deposited"] is False
    assert release["version_tag_on_github"] is False
    assert release["latest_deposited_version"] == "paper-v2.0"
    assert release["hub_dataset_card_is_repo_card"] is False
    assert release["hub_dataset_files_differ"] == ["f"]
