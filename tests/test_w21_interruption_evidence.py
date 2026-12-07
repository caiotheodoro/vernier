"""The harvested second wave-21 post-delete rehearsal attempt.

The first wave-21 rehearsal completed and is negative evidence. The second did not complete:
these tests hold the harvest-derived artifact to interruption semantics and make sure the
readiness package cannot read it as either a pass or a completed failure.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import postdelete_execution_readiness as readiness  # noqa: E402
import w21_interruption_evidence as evidence  # noqa: E402


def test_the_committed_wave21_interruption_artifact_is_current_and_not_a_completion() -> None:
    assert evidence.check(_REPO) == []
    artifact = json.loads((_REPO / evidence.OUT_PATH).read_text())
    assert artifact["classification"] == "interrupted_before_completion"
    assert artifact["reading"] == {
        "completed_record_written": False,
        "count_as_a_run_under_d149_or_d211": False,
        "evidence_kind": "interruption",
        "negative_completion": False,
        "positive_completion": False,
    }
    observations = artifact["observations"]
    assert observations["stdout_exists_and_is_empty"] is True
    assert observations["keep_log_absent"] is True
    assert observations["scratch_followup_record_not_rewritten"] is True
    assert observations["no_live_process_matching_exact_attempt_paths_when_harvested"] is True
    assert artifact["attempt"]["integration_head"] == "57f460fb3a802855eb807810be62fdbbe6125ee1"


def test_a_changed_harvest_is_not_silently_classified_as_interrupted(tmp_path: Path) -> None:
    source = json.loads((_REPO / evidence.HARVEST_PATH).read_text())
    source["keep_log"] = {"path": "/tmp/w21-waiver-preflight3.log", "exists": True}
    target = tmp_path / evidence.HARVEST_PATH
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(source, indent=2, sort_keys=True) + "\n")
    artifact = evidence.build(tmp_path)
    assert artifact["classification"] == "unclassified_preserved_harvest"
    assert artifact["reading"]["negative_completion"] is False
    assert artifact["reading"]["positive_completion"] is False


def test_the_readiness_package_binds_wave21_interruption_separately_from_negative_evidence() -> None:
    record = readiness.record(_REPO)
    artifact = record["wave21_interrupted_attempt"]
    assert artifact["artifact"] == str(evidence.OUT_PATH)
    assert artifact["classification"] == "interrupted_before_completion"
    assert artifact["evidence_kind"] == "interruption"
    assert "Neither a positive nor a negative completion" in artifact["completion_reading"]
    assert "second wave-21 attempt is interruption evidence only" in artifact["contrast"]
    cheap = record["execution_commands"]["cheap_gates_before_the_long_run"]
    assert 'make check-w21-waiver-interruption-evidence > "$LOGDIR/gates/check-w21-waiver-interruption-evidence.log" 2>&1' in cheap
    assert any("second wave-21 attempt" in item for item in record["refusal_controls"])
