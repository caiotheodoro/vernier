"""`scripts/snapshot_claims.py` (D136): a sentence that says what a snapshot observed is held
to the snapshot. Each case flips one observation or rewords one sentence and says the gate
fails for that reason and passes without it. No network; the committed tree is read, never written.
"""

from __future__ import annotations

import copy
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import evidence_archive  # noqa: E402
import snapshot_claims as sc  # noqa: E402
import snapshot_freshness as sf  # noqa: E402

Flip = Callable[[dict[str, Any]], None]


def _deposit(snaps: dict[str, Any]) -> None:
    release = snaps["availability"]["release"]
    release["citation_version_is_deposited"] = True
    snaps["availability"]["zenodo"]["records"].append({"doi": "10.5281/zenodo.1", "version": release["citation_version"]})
    release["citation_doi"] = "10.5281/zenodo.1"


def _doi_moves_to_another_version(snaps: dict[str, Any]) -> None:
    for record in snaps["availability"]["zenodo"]["records"]:
        if record["doi"] == snaps["availability"]["release"]["citation_doi"]:
            record["version"] = "paper-v0.1"


def _tag_appears(snaps: dict[str, Any]) -> None:
    snaps["availability"]["release"]["prereg_v2_tag_on_github"] = True


def _hub_catches_up(snaps: dict[str, Any]) -> None:
    snaps["availability"]["release"]["hub_dataset_card_is_repo_card"] = True
    snaps["availability"]["release"]["hub_space_stats_is_repo_stats"] = True


def _plan_is_uploaded(snaps: dict[str, Any]) -> None:
    snaps["plan"]["uploaded"] = True


def _vendor_lists_it(snaps: dict[str, Any]) -> None:
    snaps["availability"]["vendor"]["public_datasets"].append(snaps["availability"]["vendor"]["probed"])


# What would have to be observed for each claim to become false.
FLIPS: dict[str, Flip] = {
    "citation_version_not_deposited": _deposit,
    "citation_doi_is_an_earlier_versions": _doi_moves_to_another_version,
    "prereg_v2_tag_not_on_github": _tag_appears,
    "hub_copies_are_stale": _hub_catches_up,
    "plan_not_uploaded": _plan_is_uploaded,
    "vendor_1m_not_publicly_listed": _vendor_lists_it,
}


def test_every_claim_has_a_flip_and_an_anchor() -> None:
    assert {claim.key for claim in sc.CLAIMS} == set(FLIPS)
    for claim in sc.CLAIMS:
        assert claim.anchors and set(claim.anchors) <= set(sc.CLAIM_DOCS), claim.key


def test_the_committed_documents_agree_with_the_committed_snapshots() -> None:
    assert sc.claim_errors() == []
    assert sc.classification_errors() == []


@pytest.mark.parametrize("key", sorted(FLIPS))
def test_the_committed_claims_are_what_the_snapshots_say(key: str) -> None:
    """Every claim is true of the committed snapshots today; none is anchored on a sentence that is already false."""
    claim = next(c for c in sc.CLAIMS if c.key == key)
    assert claim.holds(sc.load_snapshots(), None)


@pytest.mark.parametrize("key", sorted(FLIPS))
def test_a_snapshot_that_observes_the_opposite_fails_every_document_that_still_says_it(key: str) -> None:
    """The D117 case turned round: the snapshot is retaken and moves, the prose stays."""
    claim = next(c for c in sc.CLAIMS if c.key == key)
    snaps = copy.deepcopy(sc.load_snapshots())
    FLIPS[key](snaps)
    errors = sc.claim_errors(_ROOT, snaps)
    assert errors, key
    for rel in claim.anchors:
        assert any(e.startswith(f"{rel}:") and claim.says in e for e in errors), (key, rel)
    # and nothing else is reported for that one flip except what the flip also makes false
    flagged = {e.split(" says `")[1].split("` (")[0] for e in errors}
    assert all(any(c.pattern().fullmatch(text) for c in sc.CLAIMS) for text in flagged)


# --- scratch roots -----------------------------------------------------------------------

_AVAILABILITY: dict[str, Any] = {
    "observed_at": "2031-01-02T03:04:05Z",
    "compared_against_commit": "abcdef0123456789",
    "release": {
        "citation_version": "paper-v9.9",
        "citation_doi": "10.5281/zenodo.98",
        "citation_version_is_deposited": False,
        "prereg_v2_tag_on_github": False,
        "hub_dataset_card_is_repo_card": False,
        "hub_space_stats_is_repo_stats": False,
    },
    "zenodo": {"records": [{"doi": "10.5281/zenodo.98", "version": "paper-v9.8"}]},
    "vendor": {"probed": "org/Big", "public_datasets": ["org/Small"]},
}
_PLAN: dict[str, Any] = {"observed_at": "2031-01-02T03:04:06Z", "built_from_commit": "1234567890abcdef", "uploaded": False}

# One sentence per claim, in the wording each anchor document uses today.
_SENTENCES = {
    "README.md": (
        "v9.9 is not deposited, so the DOI below is still v9.8's.\n\n"
        "The tag `prereg-v2` was not on GitHub when `docs/AVAILABILITY.md` was observed.\n\n"
        "`docs/HF-PUBLISH-PLAN.md` is the plan (nothing uploaded).\n"
    ),
    "llms.txt": "paper-v9.9 is not deposited; the Zenodo DOI 10.5281/zenodo.98 is paper-v9.8.\n",
    "AGENTS.md": (
        "It is not deposited; the Zenodo DOI is still v9.8's. The tag `prereg-v2`, which\n`docs/AVAILABILITY.md` did not find "
        "on GitHub, is frozen.\n\nIt is not among the datasets the vendor's org lists publicly.\n"
    ),
    "CITATION.cff": "# The DOI below is the deposit of paper-v9.8. paper-v9.9\n# is not deposited.\n",
    "docs/REPRODUCTION.md": "`paper-v9.9` is not deposited; the Zenodo DOI in `CITATION.cff` is\n`paper-v9.8`'s.\n",
    "docs/HANDOFF.md": (
        "# Handoff\n\nNothing is deposited under that version, and the DOI in `CITATION.cff` is still v9.8's.\n\n"
        "**The Hub is still stale; the correction is staged, checked and not uploaded.**\n\n"
        "## Earlier\n\nThen the tag `prereg-v2` was not on GitHub.\n"
    ),
    "docs/DATASET_CARD.md": "| `org/Big` | Not in the org's public dataset listing (`docs/AVAILABILITY.md`) |\n",
    "docs/UPSTREAM-FINDINGS.md": "The finding that stands: no such dataset is in the org's public listing.\n",
}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "docs").mkdir()
    (tmp_path / sf.AVAILABILITY).write_text(json.dumps(_AVAILABILITY))
    (tmp_path / sf.PLAN).write_text(json.dumps(_PLAN))
    for rel, text in _SENTENCES.items():
        (tmp_path / rel).write_text(text)
    return tmp_path


def _snaps(root: Path, flip: Flip | None = None) -> dict[str, Any]:
    snaps = sc.load_snapshots(root)
    if flip is not None:
        flip(snaps)
    return snaps


def test_a_scratch_root_that_says_what_its_snapshots_say_passes(root: Path) -> None:
    assert sc.claim_errors(root) == []
    assert sc.classification_errors(root) == []


def test_the_error_names_the_file_and_the_line(root: Path) -> None:
    errors = sc.claim_errors(root, _snaps(root, _tag_appears))
    assert sorted(e.split(" ")[0] for e in errors) == ["AGENTS.md:1", "README.md:3"]
    assert all("rewrite the sentence from the snapshot" in e for e in errors)


def test_a_sentence_wrapped_over_two_lines_is_still_read(root: Path) -> None:
    (root / "README.md").write_text(_SENTENCES["README.md"].replace("was not on GitHub", "was not\non GitHub"))
    assert sc.claim_errors(root) == []
    assert any(e.startswith("README.md:3") for e in sc.claim_errors(root, _snaps(root, _tag_appears)))


def test_the_doi_sentence_is_held_to_the_version_it_names(root: Path) -> None:
    """Not deposited, a borrowed DOI, and the sentence names the wrong owner of it."""
    (root / "llms.txt").write_text(_SENTENCES["llms.txt"].replace("is paper-v9.8", "is paper-v9.7"))
    errors = sc.claim_errors(root)
    assert len(errors) == 1 and errors[0].startswith("llms.txt:1") and "v9.7" in errors[0]


def test_a_deposit_makes_both_the_deposit_sentence_and_the_doi_sentence_fail(root: Path) -> None:
    errors = sc.claim_errors(root, _snaps(root, _deposit))
    for rel in ("README.md", "llms.txt", "AGENTS.md", "CITATION.cff", "docs/REPRODUCTION.md", "docs/HANDOFF.md"):
        assert sum(e.startswith(f"{rel}:") for e in errors) == 2, rel


@pytest.mark.parametrize(
    ("rel", "old", "new", "key"),
    [
        ("README.md", "was not on GitHub", "had not been pushed", "prereg_v2_tag_not_on_github"),
        ("README.md", "nothing uploaded", "no upload happened", "plan_not_uploaded"),
        ("docs/HANDOFF.md", "The Hub is still stale", "The Hub lags", "hub_copies_are_stale"),
        ("AGENTS.md", "is not deposited", "has no Zenodo record", "citation_version_not_deposited"),
        ("docs/DATASET_CARD.md", "Not in the org's public dataset listing", "Unlisted", "vendor_1m_not_publicly_listed"),
        ("llms.txt", "is paper-v9.8", "belongs to the previous version", "citation_doi_is_an_earlier_versions"),
    ],
)
def test_a_reworded_anchor_fails_until_the_wording_is_registered(root: Path, rel: str, old: str, new: str, key: str) -> None:
    text = (root / rel).read_text()
    assert old in text
    (root / rel).write_text(text.replace(old, new))
    errors = sc.claim_errors(root)
    assert len(errors) == 1 and errors[0].startswith(f"{rel} no longer says") and f"`{key}`" in errors[0]


def test_once_the_snapshot_says_the_opposite_the_anchor_asks_for_nothing(root: Path) -> None:
    """The owner pushes the tag, the probe sees it, the two sentences are removed: green."""
    for rel in ("README.md", "AGENTS.md"):
        text = (root / rel).read_text()
        text = text.replace("The tag `prereg-v2` was not on GitHub when `docs/AVAILABILITY.md` was observed.", "")
        (root / rel).write_text(text.replace("The tag `prereg-v2`, which\n`docs/AVAILABILITY.md` did not find on GitHub, is frozen.", ""))
    snaps = _snaps(root, _tag_appears)
    assert sc.claim_errors(root, snaps) == []
    assert len(sc.claim_errors(root)) == 2  # and with the tag still absent, both anchors ask for the sentence back


def test_handoff_is_read_only_above_its_first_dated_section(root: Path) -> None:
    errors = sc.claim_errors(root, _snaps(root, _tag_appears))
    assert not any(e.startswith("docs/HANDOFF.md") for e in errors)


def test_an_anchor_document_that_is_absent_is_not_asked(root: Path) -> None:
    (root / "docs/UPSTREAM-FINDINGS.md").unlink()
    assert sc.claim_errors(root) == []


def test_a_new_document_that_names_a_snapshot_must_be_classified(root: Path) -> None:
    (root / "docs/NEW-NOTE.md").write_text("See `docs/AVAILABILITY.md`: the Hub was fresh.\n")
    (root / "docs/OTHER.md").write_text("Nothing about snapshots.\n")
    (root / "docs/data.json").write_text('{"note": "AVAILABILITY"}\n')  # not prose
    errors = sc.classification_errors(root)
    assert len(errors) == 1 and errors[0].startswith("docs/NEW-NOTE.md names a dated snapshot")


def test_no_document_is_both_held_and_exempt() -> None:
    assert not set(sc.CLAIM_DOCS) & set(sc.NOT_HELD)
    assert all((_ROOT / rel).is_file() for rel in sc.NOT_HELD), "an exemption for a file that no longer exists"
    # D151: an object of the evidence archive is classified by being its own digest, not by a list.
    archived = {rel for rel in sc.named_in() if evidence_archive.is_object(_ROOT, rel)}
    assert set(sc.named_in()) <= set(sc.CLAIM_DOCS) | set(sc.NOT_HELD) | archived
    assert not archived & (set(sc.CLAIM_DOCS) | set(sc.NOT_HELD))
    negative = "docs/observations/waiver-rehearsal/w19-failed-HISTORY-WAIVER-FOLLOWUP.md"
    assert negative in sc.named_in() and negative in sc.NOT_HELD and negative not in sc.CLAIM_DOCS
    assert "negative evidence" in sc.NOT_HELD[negative]
    w21_negative = "docs/observations/waiver-rehearsal/w21-failed-HISTORY-WAIVER-FOLLOWUP.md"
    assert w21_negative in sc.named_in() and w21_negative in sc.NOT_HELD and w21_negative not in sc.CLAIM_DOCS
    assert "negative evidence" in sc.NOT_HELD[w21_negative]
    retake_negative = "docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.md"
    assert retake_negative in sc.named_in() and retake_negative in sc.NOT_HELD and retake_negative not in sc.CLAIM_DOCS
    assert "negative evidence" in sc.NOT_HELD[retake_negative]
    wave23_negative = "docs/observations/waiver-rehearsal/postdelete-failed-172c7976e291-20261207T080746Z.md"
    assert wave23_negative in sc.named_in() and wave23_negative in sc.NOT_HELD and wave23_negative not in sc.CLAIM_DOCS
    assert "negative evidence" in sc.NOT_HELD[wave23_negative]
    wave26_negative = "docs/observations/waiver-rehearsal/postdelete-failed-b4f11d827b61-20261208T144302Z.md"
    assert wave26_negative in sc.named_in() and wave26_negative in sc.NOT_HELD and wave26_negative not in sc.CLAIM_DOCS
    assert "negative evidence" in sc.NOT_HELD[wave26_negative]
    wave27_negative = "docs/observations/waiver-rehearsal/postdelete-failed-408fc4f6f831-20261208T201923Z.md"
    assert wave27_negative in sc.named_in() and wave27_negative in sc.NOT_HELD and wave27_negative not in sc.CLAIM_DOCS
    assert "negative evidence" in sc.NOT_HELD[wave27_negative]


def test_the_archive_index_is_classified_as_an_index_not_as_an_archived_object() -> None:
    """The wave-17 release-metadata defect: the generated index quotes archived log lines that
    name the snapshots. It is classified narrowly; the digest-object exemption is not widened
    into a directory exemption."""
    rel = "docs/archive/README.md"
    assert rel in sc.named_in()
    assert rel in sc.NOT_HELD and "generated by scripts/evidence_archive.py" in sc.NOT_HELD[rel]
    assert rel not in sc.CLAIM_DOCS and not evidence_archive.is_object(_ROOT, rel)
    assert not any(error.startswith(f"{rel} names a dated snapshot") for error in sc.classification_errors())


def test_the_gate_in_make_validate_runs_these_rules(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import check_release_metadata as crm

    monkeypatch.setattr(sf, "availability_errors", lambda _root: [])
    (root / "README.md").write_text(_SENTENCES["README.md"].replace("was not on GitHub", "had not been pushed"))
    (root / "docs/NEW-NOTE.md").write_text("See `docs/HF-PUBLISH-PLAN.md`.\n")
    errors: list[str] = []
    crm.check_snapshot_freshness(errors, root)
    assert len(errors) == 2


# --- D125's rule 5, as D136 widened it -----------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "`docs/AVAILABILITY.md` was taken at 0cfb9b8ed715.\n",  # a commit id without backticks
        "`docs/AVAILABILITY.md`, observed 2030-12-31, says so.\n",  # a date that is not the snapshot's
        "`docs/HF-PUBLISH-PLAN.md` (retaken on 2030-12-31).\n",
    ],
)
def test_a_copied_value_in_a_form_rule_5_first_missed_fails(root: Path, text: str) -> None:
    (root / "docs/RELEASE.md").write_text(text)
    errors = sf.prose_errors(root)
    assert len(errors) == 1 and "does not hold" in errors[0]


@pytest.mark.parametrize(
    "text",
    [
        "`docs/AVAILABILITY.md` was taken at abcdef012345, observed 2031-01-02.\n",  # the snapshot's own
        "`docs/AVAILABILITY.md`: the DOI is 10.5281/zenodo.24481860 and the date 2026-11-30.\n",  # a number, an undated date
        "`docs/AVAILABILITY.md` lists `paper/generated/a1b2c3d4.tex` and sha256:0123456789abcdef0123456789abcdef0123456789abcdef.\n",
        "`docs/AVAILABILITY.md` decided the defaced facade was fine.\n",  # hex letters only: a word
    ],
)
def test_what_is_not_a_copied_commit_or_observation_date_passes(root: Path, text: str) -> None:
    (root / "docs/RELEASE.md").write_text(text)
    assert sf.prose_errors(root) == []


@pytest.mark.parametrize(
    "sentence",
    ["The branch is 12 commits beyond the tag.", "It sits 3 commits on top of `main`.", "It is ahead of the tag by 140."],
)
def test_more_ways_of_typing_a_commit_count_fail(root: Path, sentence: str) -> None:
    (root / "docs/RELEASE.md").write_text(sentence + "\n")
    errors = sf.prose_errors(root)
    assert len(errors) == 1 and "commit count" in errors[0]
