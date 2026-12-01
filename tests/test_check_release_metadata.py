"""`scripts/check_release_metadata.py` and the offline half of `scripts/check_availability.py` (D106).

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

_SNAPSHOT = json.loads((_ROOT / "docs/AVAILABILITY.json").read_text())
_FILES = (
    *crm.RELEASE_DOCS,
    "Makefile",
    "paper/vernier.tex",
    "docs/AVAILABILITY.json",
    "docs/AVAILABILITY.md",
    # What the snapshot hashed, so the freshness check (D125) has the files to compare.
    "MEASUREMENT_CARD.json",
    "docs/HF-PUBLISH-PLAN.json",
    "docs/HANDOFF.md",
    "docs/RELEASE.md",
    *sorted(
        {e["repo_path"] for repo in ("dataset", "model", "space") for e in _SNAPSHOT["hub"][repo]["files"].values()}
    ),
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
        {
            "tags": {"paper-v2.0": {"commit": "a" * 40}},
            "main": "b" * 40,
            "releases": {"latest_release_tag": "paper-v2.0", "assets": {"paper-v2.0": {"uploaded": []}}},
        },
        {
            "concept_doi": "10.5281/zenodo.1",
            "records": [{"version": "paper-v2.0", "doi": "10.5281/zenodo.2", "record_id": "2", "files": []}],
            "doi_resolution": {"10.5281/zenodo.1": {"http_status": 200, "record_id": "2"}},
        },
        {"dataset": {"card_digest": "x", "files": {"f": {"identical": False, "on_hub": True}}}, "repo_card_digest": "y", "space": {}},
        {
            "commit": "c" * 40,
            "commits_ahead_of_version_tag": None,
            "commits_ahead_of_github_main": None,
            "github_branches_containing_commit": None,
            "paper_files_changed_since_version_tag": None,
        },
    )
    assert release["checkout_is_version_tag"] is None
    assert release["paper_source_is_version_tag_source"] is None
    assert release["version_tag_has_uploaded_assets"] is None
    assert release["concept_doi_resolves_to_version"] == "paper-v2.0"
    assert release["citation_version_is_deposited"] is False
    assert release["version_tag_on_github"] is False
    assert release["latest_deposited_version"] == "paper-v2.0"
    assert release["hub_dataset_card_is_repo_card"] is False
    assert release["hub_dataset_files_differ"] == ["f"]


def test_snapshot_records_where_the_checkout_stands() -> None:
    snapshot = json.loads((_ROOT / "docs/AVAILABILITY.json").read_text())
    assert snapshot["schema"] == 2
    assert snapshot["checkout"]["commit"] == snapshot["compared_against_commit"]
    assert set(snapshot["zenodo"]["doi_resolution"]) == {
        snapshot["zenodo"]["concept_doi"],
        *(r["doi"] for r in snapshot["zenodo"]["records"]),
    }
    assert set(snapshot["github"]["releases"]["assets"]) == set(snapshot["github"]["tags"])


def test_schema_1_snapshot_fails(root: Path) -> None:
    snapshot = json.loads((root / "docs/AVAILABILITY.json").read_text())
    snapshot["schema"] = 1
    (root / "docs/AVAILABILITY.json").write_text(json.dumps(snapshot))
    assert any("predates schema 2" in e for e in _errors(root, crm.check_checkout_against_tag))


def _set_paper_same(root: Path, same: bool | None) -> None:
    snapshot = json.loads((root / "docs/AVAILABILITY.json").read_text())
    snapshot["release"]["paper_source_is_version_tag_source"] = same
    (root / "docs/AVAILABILITY.json").write_text(json.dumps(snapshot))


def test_checkout_ahead_of_tag_must_be_said(root: Path) -> None:
    _set_paper_same(root, False)
    assert _errors(root, crm.check_checkout_against_tag) == []
    text = (root / "llms.txt").read_text()
    assert crm._AHEAD_OF_TAG.search(text)
    (root / "llms.txt").write_text(crm._AHEAD_OF_TAG.sub("level with the tag", text))
    errors = _errors(root, crm.check_checkout_against_tag)
    assert len(errors) == 1 and "llms.txt" in errors[0] and "ahead of" in errors[0]


def test_ahead_of_tag_claim_fails_when_paper_is_the_tagged_one(root: Path) -> None:
    _set_paper_same(root, True)
    errors = _errors(root, crm.check_checkout_against_tag)
    assert {e.split(" ", 1)[0] for e in errors} == {"README.md", "llms.txt", "AGENTS.md", "docs/REPRODUCTION.md"}


def test_undeterminable_checkout_is_not_held(root: Path) -> None:
    _set_paper_same(root, None)
    assert _errors(root, crm.check_checkout_against_tag) == []


def test_release_asset_parser_ignores_generated_archives() -> None:
    html = (
        '<a href="/caiotheodoro/vernier/releases/download/paper-v9.9/vernier.pdf">pdf</a>'
        '<a href="/caiotheodoro/vernier/releases/download/paper-v9.9/SHA256SUMS">sums</a>'
        '<a href="/caiotheodoro/vernier/archive/refs/tags/paper-v9.9.zip">zip</a>'
        '<a href="/caiotheodoro/vernier/releases/download/paper-v1.0/other.pdf">other tag</a>'
    )
    assert check_availability.parse_release_assets(html, "paper-v9.9") == ["SHA256SUMS", "vernier.pdf"]
    assert check_availability.parse_release_assets(html, "paper-v2.1") == []


def test_assets_are_matched_to_the_deposit_of_their_own_version() -> None:
    def asset(md5: str) -> dict[str, object]:
        return {"uploaded": [{"name": "p.pdf", "md5": md5}]}

    github = {"releases": {"assets": {"a": asset("11"), "b": asset("11"), "c": asset("33"), "d": {"uploaded": []}}}}
    zenodo = {
        "records": [
            {"version": "a", "files": [{"checksum": "md5:11"}]},
            {"version": "b", "files": [{"checksum": "md5:22"}]},
        ]
    }
    assert check_availability._assets_matching_zenodo(github, zenodo) == {"a": True, "b": False, "c": None}


def test_render_says_not_determinable_for_a_shallow_clone() -> None:
    snapshot = json.loads((_ROOT / "docs/AVAILABILITY.json").read_text())
    snapshot["checkout"].update(
        shallow_clone=True, commits_ahead_of_version_tag=None, github_branches_containing_commit=None
    )
    snapshot["release"]["checkout_commits_ahead_of_version_tag"] = None
    rendered = check_availability.render(snapshot)
    assert "The clone was shallow" in rendered
    assert "| Commits ahead of that tag | not determinable from this clone |" in rendered


def test_a_hashed_file_changed_since_the_snapshot_fails(root: Path) -> None:
    """D125: the snapshot must describe the files beside it, not another commit's."""
    path = root / "space/public/data/stats.json"
    path.write_text(path.read_text() + "\n")
    errors = _errors(root, crm.check_snapshot_freshness)
    assert any("space/public/data/stats.json" in e and "make availability" in e for e in errors)


def test_a_typed_commit_count_in_a_release_document_fails(root: Path) -> None:
    (root / "README.md").write_text((root / "README.md").read_text() + "\nThis checkout is 37 commits ahead of the tag.\n")
    assert any("commit count" in e for e in _errors(root, crm.check_snapshot_freshness))

