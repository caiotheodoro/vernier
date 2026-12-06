"""Hold the committed post-repair snapshot rehearsal evidence to its assertions (offline).

The rehearsal itself (`scripts/postrepair_snapshot_rehearsal.py --run`) is a scratch-clone
operation executed once per composition state and committed as dated evidence; these tests do
not rerun it. They hold the committed pair `rehearsal.{json,md}` to the script's own check,
and pin the two honesty properties a reviewer cares about: the probe writes are labelled
simulated, and the evidence nowhere claims an upload, a publication, or a green validation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import postrepair_snapshot_rehearsal as psr  # noqa: E402
import snapshot_freshness as sf  # noqa: E402

EVIDENCE_JSON = ROOT / psr.EVIDENCE_JSON
EVIDENCE_MD = ROOT / psr.EVIDENCE_MD


def test_committed_evidence_passes_the_scripts_own_check() -> None:
    assert psr.check(ROOT) == []


def test_the_markdown_is_the_rendering_of_the_json() -> None:
    evidence = json.loads(EVIDENCE_JSON.read_text())
    assert EVIDENCE_MD.read_text() == psr.render(evidence)


def test_probe_writes_are_labelled_simulated_and_nothing_was_uploaded() -> None:
    evidence = json.loads(EVIDENCE_JSON.read_text())
    assert evidence["probe_writes"] == "simulated"
    assert "none" in evidence["upload_or_publication"]
    text = EVIDENCE_MD.read_text().lower()
    assert "simulated" in text
    assert "not the close" in text


def test_every_outcome_assertion_holds_and_the_commit_was_exactly_four_files() -> None:
    evidence = json.loads(EVIDENCE_JSON.read_text())
    outcome = evidence["outcome"]
    for key, value in outcome.items():
        if key == "snapshot_commit_message":
            assert value == psr.SNAPSHOT_COMMIT_MESSAGE
        else:
            assert value is True, key
    commit_step = next(s for s in evidence["steps"] if s["name"] == "snapshot-commit")
    assert commit_step["exactly_the_four_files"] is True
    assert sorted(commit_step["files"]) == sorted(sf.SNAPSHOT_FILES)


def test_the_detection_and_negative_control_errors_are_the_invalidation_class() -> None:
    evidence = json.loads(EVIDENCE_JSON.read_text())
    detection = next(s for s in evidence["steps"] if s["name"] == "invalidation-detected")
    control = next(s for s in evidence["steps"] if s["name"] == "negative-control-invalidation")
    for step in (detection, control):
        assert step["ok"] is False
        assert any("outside the four snapshot files" in e for e in step["errors"]), step["name"]


def test_the_scratch_tree_never_enters_the_real_checkout() -> None:
    """The rehearsal's simulated-repair markers are scratch-only files."""
    assert not (ROOT / "docs" / "rehearsal-composition-repair.txt").exists()
    assert not (ROOT / "docs" / "rehearsal-negative-control.txt").exists()


def test_no_step_contacted_a_publication_host_or_used_a_token() -> None:
    evidence = json.loads(EVIDENCE_JSON.read_text())
    blob = json.dumps(evidence)
    for forbidden in ("--upload", "hf-publish-package", "HF_TOKEN", "arxiv"):
        assert forbidden not in blob
