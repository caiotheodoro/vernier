"""The owner decision package for D149 against D211 (`scripts/waiver_owner_decision_package.py`)
changes no rule and decides nothing. These tests hold: the two files are what the evidence
gives, the package's central computed statements stand, the implementation check is the
checkout's own code read on the records, and no rule of the rehearsal is touched."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import history_waiver_followup as hwf  # noqa: E402
import waiver_owner_decision_package as wodp  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent
_SHALLOW = not (_REPO / ".git").exists()


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((_REPO / wodp.RECORD).read_text())
    return loaded


def test_the_page_is_the_rendering_and_the_package_decides_nothing(record: dict[str, Any]) -> None:
    assert (_REPO / wodp.RENDERING).read_text() == wodp.render(record)
    assert record["decided"] == "no"
    assert "**NOT DECIDED.**" in (_REPO / wodp.RENDERING).read_text()
    assert (_REPO / wodp.RENDERING).read_text().rstrip().endswith("This sentence is the last sentence of the page.")


def test_the_record_is_what_the_evidence_gives(record: dict[str, Any]) -> None:
    assert wodp.text(wodp.build(_REPO)) == (_REPO / wodp.RECORD).read_text()


@pytest.mark.skipif(_SHALLOW, reason="needs git history")
def test_check_passes(record: dict[str, Any]) -> None:
    assert wodp.check(_REPO) == []


def test_the_evidence_files_are_the_bytes_the_record_names(record: dict[str, Any]) -> None:
    assert [e["file"] for e in record["evidence"]] == list(wodp.EVIDENCE)
    for e in record["evidence"]:
        assert hashlib.sha256((_REPO / e["file"]).read_bytes()).hexdigest() == e["sha256"]


@pytest.mark.skipif(_SHALLOW, reason="needs git history")
def test_the_fourteenth_close_record_is_byte_for_byte_the_commit_it_names() -> None:
    """The retaken live record must not rewrite the close the owner is being asked about."""
    archived = (_REPO / wodp.W14_COMMITTED).read_bytes()
    in_history = subprocess.run(
        ["git", "show", "ae298e0402c44ee7416a7252ac1b7d8e779166a3:docs/HISTORY-WAIVER-FOLLOWUP.json"],
        cwd=_REPO, capture_output=True, check=True,
    ).stdout
    assert archived == in_history
    assert hashlib.sha256(archived).hexdigest() == "01f6de98e2d2411bdfc027c25fbdac7299ada675aec12feba047435a426ec0d0"


def test_every_statement_stands(record: dict[str, Any]) -> None:
    """A statement printed as not standing is a finding, not a failure of this test — but on the
    tree this package was written for, every one stands, and one that stops standing says the
    tree moved under the package."""
    assert record["statements"], "the package holds no statements"
    not_standing = [s["statement"] for s in record["statements"] if s["stands"] != "yes"]
    assert not_standing == []


def test_the_fourteenth_close_and_the_current_committed_record_read_as_the_package_says(record: dict[str, Any]) -> None:
    """The exact consequence at the centre of the owner's choice is read from the fourteenth
    close's preserved bytes, not inferred from the retaken committed record. The current committed
    record is read beside it, as itself."""
    w14_close = next(r for r in record["runs"] if r["source"] == wodp.W14_COMMITTED)
    live = next(r for r in record["runs"] if r["source"] == wodp.LIVE_RECORD)
    for row in (w14_close, live):
        assert row["readings"]["d149-equality"] == "does not hold"
        assert row["baseline"]["source"] == "carried by the run's own baseline step"
        assert row["baseline"]["failed"] == []
        assert wodp.FOURTH not in row["test_files_failed"]
    assert w14_close["readings"]["d211-conditional-baseline"] == "holds"
    assert live["readings"]["d211-conditional-baseline"] == "does not hold"
    assert live["the_two_rules"] == "agree"
    assert w14_close["rehearsed_commit"].startswith("b98baf3")
    assert live["rehearsed_commit"] != w14_close["rehearsed_commit"]
    live_rehearsal = json.loads((_REPO / wodp.LIVE_RECORD).read_text())["removal_rehearsal"]
    if not live_rehearsal["validate_ran"]:
        carried = hwf.carried_validation(live_rehearsal)
        assert carried is not None
        assert live["validation_carried_forward"] == "yes"
        assert live["rehearsed_commit"] == carried["source_head_commit"]
        assert live["rehearsed_commit"] != live_rehearsal["head_commit"]
        assert "not validation of that record's head" in live["what"]


def test_the_implementation_check_is_the_checkouts_own_code(record: dict[str, Any]) -> None:
    """`rule_problems` run here in the test agrees with what the package printed, and the
    committed record draws no problem in either position of the removal."""
    rehearsal = json.loads((_REPO / wodp.LIVE_RECORD).read_text())["removal_rehearsal"]
    printed = record["implementation_check"]["the committed record"]
    assert printed["rule_problems_before_the_removal"] == hwf.rule_problems(rehearsal) == []
    assert printed["rule_problems_on_the_tree_the_removal_leaves"] == hwf.rule_problems_in_checkout(rehearsal, removal_made=True) == []
    w12 = record["implementation_check"]["the twelfth close's record"]
    assert w12["rule_problems_before_the_removal"] == [hwf.NO_BASELINE_PROBLEM]
    assert w12["rule_problems_on_the_tree_the_removal_leaves"] == []


def test_the_two_rules_differ_on_real_runs(record: dict[str, Any]) -> None:
    """The choice is not empty: on file there are full runs the two rules read differently, and
    the package names them. The thirteenth integration's second run — refused in its wave — reads
    holds under D211 with a probe-inferred baseline, and the label says the inference is a probe's."""
    divergent = [r["id"] for r in record["runs"] if r["narrowed"] == "no" and r["the_two_rules"] == "differ"]
    assert "not-held-run-8169b5e" in divergent
    assert "committed-record-b98baf3" in divergent
    live = next(r for r in record["runs"] if r["source"] == wodp.LIVE_RECORD)
    assert f"committed-record-{live['rehearsed_commit'][:7]}" not in divergent
    assert live["the_two_rules"] == "agree"
    w13 = next(r for r in record["runs"] if r["id"] == "not-held-run-8169b5e")
    assert w13["baseline"]["source"].startswith("inferred")
    assert w13["readings"]["d211-conditional-baseline"] == "holds"
    assert w13["readings"]["d149-equality"] == "does not hold"


def test_the_first_wave21_negative_run_is_composed_without_replacing_the_pending_retake(record: dict[str, Any]) -> None:
    row = next(r for r in record["runs"] if r["id"] == "not-held-run-6469fa7")
    assert row["source"] == wodp.W21_FAILED
    assert row["rehearsed_commit"] == "6469fa7840d6bdb78c087f94a07c99e7e6a60634"
    assert row["said_then"] == "does not hold"
    assert row["baseline"] == {"failed": [], "source": "carried by the run's own baseline step"}
    assert row["readings"] == {"d149-equality": "does not hold", "d211-conditional-baseline": "does not hold"}
    assert row["the_two_rules"] == "agree"
    assert "tests/test_owner_publication_cascade.py" in row["not_named_and_failed"]
    assert "tests/test_close_verifier_adversarial_audit.py" in row["not_named_and_failed"]
    assert record["implementation_check"]["the first wave-21 integration's completed not-held run"]["rule_problems_before_the_removal"] == []
    live = next(r for r in record["runs"] if r["source"] == wodp.LIVE_RECORD)
    assert live["rehearsed_commit"] != row["rehearsed_commit"], "the negative observation is beside the live record, never a substitute for the pending retake"


def test_the_wave22_negative_retake_is_composed_with_its_prevalidation_failures_visible(record: dict[str, Any]) -> None:
    row = next(r for r in record["runs"] if r["id"] == "not-held-run-6af3dc8")
    assert row["source"] == wodp.W22_FAILED
    assert row["rehearsed_commit"] == "6af3dc85abfbafb5399564a43f117cf9eebb8489"
    assert row["said_then"] == "does not hold"
    assert row["baseline"] == {"failed": [], "source": "carried by the run's own baseline step"}
    assert row["readings"] == {"d149-equality": "does not hold", "d211-conditional-baseline": "does not hold"}
    assert row["the_two_rules"] == "agree"
    assert row["failed_steps_before_validate"] == ["apply-removal after the deletion", "post-delete cascade"]
    assert "typecheck" in row["not_named_and_failed"]
    assert "tests/test_dinov2_reextraction.py" in row["not_named_and_failed"]
    assert "tests/test_w20_integration_audit.py" in row["not_named_and_failed"]
    assert record["implementation_check"]["the wave-22 completed not-held retake"]["rule_problems_before_the_removal"] == []
    rendered = (_REPO / wodp.RENDERING).read_text()
    assert "Failed before the validation step: apply-removal after the deletion, post-delete cascade." in rendered
    live = next(r for r in record["runs"] if r["source"] == wodp.LIVE_RECORD)
    assert live["rehearsed_commit"] != row["rehearsed_commit"], "the negative retake is beside the live record, never a substitute for a later lawful rehearsal"


def test_the_wave23_negative_retake_is_composed_without_erasing_what_held(record: dict[str, Any]) -> None:
    row = next(r for r in record["runs"] if r["id"] == "not-held-run-172c797")
    assert row["source"] == wodp.W23_FAILED
    assert row["rehearsed_commit"] == "172c7976e291e2c08b2f52165722616441c452ea"
    assert row["said_then"] == "does not hold"
    assert row["baseline"] == {"failed": [], "source": "carried by the run's own baseline step"}
    assert row["readings"] == {"d149-equality": "does not hold", "d211-conditional-baseline": "does not hold"}
    assert row["the_two_rules"] == "agree"
    assert row["failed_steps_before_validate"] == []
    assert row["failed_steps"] == ["make -k validate on the committed tree the removal leaves"]
    assert "typecheck" not in row["not_named_and_failed"]
    assert "tests/test_ci_held_owner_packet.py" in row["not_named_and_failed"]
    assert "tests/test_close_verifier_adversarial_audit.py" in row["not_named_and_failed"]
    assert "tests/test_heldrun_rehearsal_execution_readiness.py" in row["not_named_and_failed"]
    assert "tests/test_w20_integration_audit.py" in row["not_named_and_failed"]
    assert record["implementation_check"]["the wave-23 completed not-held repaired retake"]["rule_problems_before_the_removal"] == []
    live = next(r for r in record["runs"] if r["source"] == wodp.LIVE_RECORD)
    assert live["rehearsed_commit"] != row["rehearsed_commit"], "the newest negative retake is evidence, never a substitute for a later lawful rehearsal"


def test_no_run_without_a_baseline_is_decidable_under_d211(record: dict[str, Any]) -> None:
    for r in record["runs"]:
        if r["baseline"]["failed"] is None:
            assert r["readings"]["d211-conditional-baseline"] == "not decidable", r["id"]


def test_the_package_touches_no_rule(record: dict[str, Any]) -> None:
    """The checkout's rule is unchanged by the package: D211's conditional baseline, four names."""
    assert hwf.SNAPSHOT_TESTS == ("tests/test_check_release_metadata.py", "tests/test_hf_dry_run.py", "tests/test_hf_publish.py", "tests/test_snapshot_freshness.py")
    assert hwf.CONDITIONAL_SNAPSHOT_TESTS == (wodp.FOURTH,)
    assert len(hwf.REQUIRED_SNAPSHOT_TESTS) == 3
    assert record["the_rule_in_this_checkout"]["name"] == "equality-with-baseline"
    assert record["decided"] == "no"


def test_the_options_are_three_and_none_is_chosen(record: dict[str, Any]) -> None:
    assert sorted(record["options"]) == ["affirm-d211", "neither", "restore-d149"]
    for name, opt in record["options"].items():
        assert opt["exact_consequences"], name
        assert opt["reversal_path"], name
    text = (_REPO / wodp.RENDERING).read_text()
    assert "### affirm-d211" in text and "### restore-d149" in text and "### neither" in text


def test_the_record_holds_no_json_boolean() -> None:
    def scan(value: Any) -> list[str]:
        if isinstance(value, bool):
            return ["a boolean"]
        if isinstance(value, dict):
            return [found for v in value.values() for found in scan(v)]
        if isinstance(value, list):
            return [found for v in value for found in scan(v)]
        return []

    assert scan(json.loads((_REPO / wodp.RECORD).read_text())) == []
