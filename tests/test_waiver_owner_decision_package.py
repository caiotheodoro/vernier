"""The owner decision package for D149 against D211 (`scripts/waiver_owner_decision_package.py`)
changes no rule and decides nothing. These tests hold: the two files are what the evidence
gives, the package's central computed statements stand, the implementation check is the
checkout's own code read on the records, and no rule of the rehearsal is touched."""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import history_waiver_followup as hwf  # noqa: E402
import waiver_owner_decision_package as wodp  # noqa: E402
import waiver_rule_decision as wrd  # noqa: E402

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


def test_the_committed_records_provenance_is_computed_from_the_record_not_a_prior_rehearsal(record: dict[str, Any]) -> None:
    """B2's package-side regression: a retaken rehearsal must not be described with the commit
    or wave of the record it replaced. The provenance sentence is generated from the live record."""
    rehearsal = json.loads((_REPO / wodp.LIVE_RECORD).read_text())["removal_rehearsal"]
    evidence = next(e for e in record["evidence"] if e["file"] == wodp.LIVE_RECORD)
    live = next(r for r in record["runs"] if r["source"] == wodp.LIVE_RECORD)
    short = rehearsal["head_commit"][:7]
    assert live["rehearsed_commit"] == rehearsal["head_commit"]
    assert live["id"] == f"committed-record-{short}"
    assert short in evidence["origin"] and rehearsal["observed_at"] in evidence["origin"]
    assert "fourteenth close" not in evidence["origin"]
    assert live["what"] == "the rehearsal whose record is the committed one today"
    assert evidence["origin"] == wodp.live_origin(rehearsal)


def test_a_retaken_rehearsal_regenerates_the_live_row_and_provenance_in_scratch(tmp_path: Path) -> None:
    """No close-order or checkout state is trusted here: copy the package's evidence to a scratch
    tree, change only the committed rehearsal's commit and observation time, rebuild, and the live
    row and provenance must move. This is the regeneration the fifteenth close omitted."""
    for rel in (*wodp.EVIDENCE, *wrd.EVIDENCE, "scripts/history_waiver_followup.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_REPO / rel, tmp_path / rel)
    before = wodp.build(tmp_path)
    followup = json.loads((tmp_path / wodp.LIVE_RECORD).read_text())
    followup["removal_rehearsal"]["head_commit"] = "f" * 40
    followup["removal_rehearsal"]["observed_at"] = "2026-12-06T00:00:00Z"
    (tmp_path / wodp.LIVE_RECORD).write_text(json.dumps(followup, indent=1) + "\n")
    after = wodp.build(tmp_path)
    live_before = next(r for r in before["runs"] if r["source"] == wodp.LIVE_RECORD)
    live_after = next(r for r in after["runs"] if r["source"] == wodp.LIVE_RECORD)
    assert live_after["id"] == "committed-record-fffffff" != live_before["id"]
    origin = next(e["origin"] for e in after["evidence"] if e["file"] == wodp.LIVE_RECORD)
    assert "fffffff" in origin and "2026-12-06T00:00:00Z" in origin
    assert live_before["rehearsed_commit"][:7] not in origin


def test_every_statement_stands(record: dict[str, Any]) -> None:
    """A statement printed as not standing is a finding, not a failure of this test — but on the
    tree this package was written for, every one stands, and one that stops standing says the
    tree moved under the package."""
    assert record["statements"], "the package holds no statements"
    not_standing = [s["statement"] for s in record["statements"] if s["stands"] != "yes"]
    assert not_standing == []


def test_the_committed_record_reads_as_the_package_says(record: dict[str, Any]) -> None:
    """The exact consequence at the centre of the owner's choice: the close of the fourteenth
    head rests on a record that holds under D211 and does not hold under D149."""
    live = next(r for r in record["runs"] if r["source"] == wodp.LIVE_RECORD)
    assert live["readings"]["d149-equality"] == "does not hold"
    assert live["readings"]["d211-conditional-baseline"] == "holds"
    assert live["baseline"]["source"] == "carried by the run's own baseline step"
    assert live["baseline"]["failed"] == []
    assert wodp.FOURTH not in live["test_files_failed"]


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
    live = next(r for r in record["runs"] if r["source"] == wodp.LIVE_RECORD)
    assert "not-held-run-8169b5e" in divergent
    assert live["id"] in divergent
    w13 = next(r for r in record["runs"] if r["id"] == "not-held-run-8169b5e")
    assert w13["baseline"]["source"].startswith("inferred")
    assert w13["readings"]["d211-conditional-baseline"] == "holds"
    assert w13["readings"]["d149-equality"] == "does not hold"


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
