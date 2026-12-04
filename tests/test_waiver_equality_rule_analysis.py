"""The analysis of D149's equality rule (`scripts/waiver_equality_rule_analysis.py`) changes no
rule and decides nothing. These tests hold: the two files are what the evidence gives, the rule
in the checkout is still D149's, each rule reads observations as its sentence says, and each
control is read as the page prints it."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import history_waiver_followup as hwf  # noqa: E402
import waiver_equality_rule_analysis as wera  # noqa: E402
import waiver_fourth_file_probe as probe  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent
_SHALLOW = not (_REPO / ".git").exists()


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((_REPO / wera.RECORD).read_text())
    return loaded


def _obs(files: list[str], **extra: Any) -> dict[str, Any]:
    return {"targets": list(wera.GATES), "files": files, "written": [], "counterfactual": None, "base_files": None, "base_tests": None, "after_tests": None, "derived_stale_after": None, **extra}


def test_the_page_is_the_rendering_and_the_record_decides_nothing(record: dict[str, Any]) -> None:
    assert (_REPO / wera.RENDERING).read_text() == wera.render(record)
    assert record["decided"] == "no"
    assert (_REPO / wera.RENDERING).read_text().rstrip().endswith("was changed to write this page.")
    assert "**NOT DECIDED.**" in (_REPO / wera.RENDERING).read_text()


def test_the_record_is_what_the_evidence_gives_without_git(record: dict[str, Any]) -> None:
    """Rebuilt with the one question that needs git answered from the record itself, so the
    comparison runs in an export with no history."""
    told = {p["commit"]: p["fourth_file_is_since_3f5878d"] for p in record["probes"] if not any(o["path"] == wera.FOURTH for o in p["overlays"])}
    built = wera.build(_REPO, lambda commit: {"yes": True, "no": False}.get(told.get(commit, "not probed")))
    assert wera.text(built) == (_REPO / wera.RECORD).read_text()


@pytest.mark.skipif(_SHALLOW, reason="needs git history")
def test_check_passes_where_history_is_held() -> None:
    import subprocess

    if subprocess.run(["git", "cat-file", "-e", f"{wera.TEST_CHANGE}^{{commit}}"], cwd=_REPO, capture_output=True, check=False).returncode != 0:
        pytest.skip("the commit that changed the fourth file is not in this clone")
    assert wera.check(_REPO) == []


def test_the_evidence_files_are_the_bytes_the_record_names(record: dict[str, Any]) -> None:
    assert [e["file"] for e in record["evidence"]] == list(wera.EVIDENCE)
    for e in record["evidence"]:
        assert hashlib.sha256((_REPO / e["file"]).read_bytes()).hexdigest() == e["sha256"]


def test_the_rule_in_the_checkout_is_named_as_the_script_carries_it(record: dict[str, Any]) -> None:
    """The analysis does not touch the rule. On its own branch the script carried D149's equality and this test said so
    by a line of its source. The fourteenth integration merged D211 beside it (D221): the four names are the same, the
    fourth is conditional on a baseline, and the record names the rule the script carries and not the one it carried."""
    assert hwf.SNAPSHOT_TESTS == ("tests/test_check_release_metadata.py", "tests/test_hf_dry_run.py", "tests/test_hf_publish.py", "tests/test_snapshot_freshness.py")
    assert hwf.CONDITIONAL_SNAPSHOT_TESTS == (wera.FOURTH,)
    assert hwf.REQUIRED_SNAPSHOT_TESTS == wera.CORE and len(wera.CORE) == 3
    assert record["rule_in_this_checkout"]["name"] == "equality-with-baseline"
    assert record["decided"] == "no"
    source = (_REPO / "scripts" / "history_waiver_followup.py").read_text()
    assert "tests_failed == list(SNAPSHOT_TESTS)" not in source


def test_every_rule_has_its_consequences_and_no_rule_is_marked_chosen(record: dict[str, Any]) -> None:
    assert list(record["rules"]) == list(wera.RULES) == list(wera.CONSEQUENCES)
    text = json.dumps(record)
    for word in ("recommended", "adopted", "chosen"):
        assert word not in text


@pytest.mark.parametrize(
    ("rule", "obs", "reading"),
    [
        ("equality-four", _obs(list(hwf.SNAPSHOT_TESTS)), wera.HOLDS),
        ("equality-four", _obs(list(wera.CORE)), wera.REFUSES),
        ("equality-three", _obs(list(wera.CORE)), wera.HOLDS),
        ("equality-three", _obs(list(hwf.SNAPSHOT_TESTS)), wera.REFUSES),
        ("three-required-fourth-free", _obs(list(wera.CORE)), wera.HOLDS),
        ("three-required-fourth-free", _obs(list(hwf.SNAPSHOT_TESTS)), wera.HOLDS),
        ("three-required-fourth-free", _obs(list(wera.CORE[:2])), wera.REFUSES),
        ("subset-of-four", _obs(list(wera.CORE[:2])), wera.HOLDS),
        ("subset-of-four", _obs([*wera.CORE, "tests/test_x.py"]), wera.REFUSES),
        ("equality-with-baseline", _obs(list(wera.CORE)), wera.UNDECIDABLE),
        ("equality-with-baseline", _obs(list(wera.CORE), base_files=[]), wera.HOLDS),
        ("equality-with-baseline", _obs(list(hwf.SNAPSHOT_TESTS), base_files=[]), wera.REFUSES),
        ("equality-with-baseline", _obs(list(hwf.SNAPSHOT_TESTS), base_files=[wera.FOURTH, wera.CORE[0]]), wera.HOLDS),
        ("equality-with-baseline", _obs(list(wera.CORE), base_files=[wera.FOURTH]), wera.REFUSES),
        ("clean-baseline-then-three", _obs(list(wera.CORE)), wera.UNDECIDABLE),
        ("clean-baseline-then-three", _obs(list(wera.CORE), base_files=[]), wera.HOLDS),
        ("clean-baseline-then-three", _obs(list(wera.CORE), base_files=list(wera.CORE)), wera.REFUSES),
        ("clean-baseline-then-three", _obs(list(hwf.SNAPSHOT_TESTS), base_files=[]), wera.REFUSES),
        ("equality-with-derived-half", _obs(list(wera.CORE), derived_stale_after=False), wera.HOLDS),
        ("equality-with-derived-half", _obs(list(wera.CORE), derived_stale_after=True), wera.REFUSES),
        ("equality-with-derived-half", _obs(list(hwf.SNAPSHOT_TESTS), derived_stale_after=True), wera.HOLDS),
        ("equality-with-derived-half", _obs(list(hwf.SNAPSHOT_TESTS)), wera.UNDECIDABLE),
        ("floor-four-and-counterfactual", _obs(list(wera.CORE)), wera.REFUSES),
        ("floor-three-and-counterfactual", _obs(list(wera.CORE)), wera.UNDECIDABLE),
        ("floor-three-and-counterfactual", _obs(list(wera.CORE[:2])), wera.REFUSES),
    ],
)
def test_a_rule_reads_observations_as_its_sentence_says(rule: str, obs: dict[str, Any], reading: str) -> None:
    assert wera.RULES[rule]["fn"](obs)["reading"] == reading


def test_every_rule_refuses_a_written_file_and_a_failure_outside_the_names() -> None:
    for name, rule in wera.RULES.items():
        full = _obs(list(hwf.SNAPSHOT_TESTS), base_files=[wera.FOURTH], base_tests=[], after_tests=[], derived_stale_after=True)
        assert rule["fn"](full | {"written": ["docs/HANDOFF.md"]})["reading"] == wera.REFUSES, name
        outside = full | {"targets": sorted([*wera.GATES, "typecheck"]), "files": sorted([*hwf.SNAPSHOT_TESTS, "tests/test_x.py"])}
        if name.endswith("counterfactual"):
            assert rule["fn"](outside)["reading"] != wera.HOLDS, name  # the counterfactual was not observed
        else:
            assert rule["fn"](outside)["reading"] == wera.REFUSES, name


def test_the_by_test_rule_sees_a_new_failure_inside_a_file_that_already_failed() -> None:
    first, other = wera._FIRST_TEST, wera._OTHER_TEST
    core = [f"{f}::test_x" for f in wera.CORE]
    same = _obs(list(hwf.SNAPSHOT_TESTS), base_files=[wera.FOURTH], base_tests=[first], after_tests=[first, *core])
    assert wera.equality_with_baseline_by_test(same)["reading"] == wera.HOLDS
    more = same | {"after_tests": [first, other, *core]}
    assert wera.equality_with_baseline_by_test(more)["reading"] == wera.REFUSES
    assert wera.equality_with_baseline(more)["reading"] == wera.HOLDS  # the file-level rule cannot see it


def test_the_controls_are_read_as_the_page_prints_them(record: dict[str, Any]) -> None:
    controls = record["controls"]
    assert controls["edited_from"] == wera.CONTROL_BASE
    assert [c["id"] for c in controls["cases"]] == [name for name, *_ in wera.CONTROLS]
    labels = {c["id"]: c["label"] for c in controls["cases"]}
    assert labels["as-observed"] is None and sum(v == wera.SHOULD_HOLD for v in labels.values()) == 2
    for rule, score in controls["scores"].items():
        for case in controls["cases"]:
            wrong = case["label"] == wera.MUST_REFUSE and case["readings"][rule] == wera.HOLDS
            assert (case["id"] in score["holds_where_it_must_refuse"]) == wrong
            assert (case["id"] in score["refuses_where_it_should_hold"]) == (case["label"] == wera.SHOULD_HOLD and case["readings"][rule] == wera.REFUSES)


def test_the_two_runs_of_the_thirteenth_integration_are_on_file_and_d149_refuses_both(record: dict[str, Any]) -> None:
    runs = {r["id"]: r for r in record["runs"]}
    for ident in ("not-held-run-34be031", "not-held-run-8169b5e"):
        assert runs[ident]["said_then"] == wera.REFUSES and runs[ident]["fourth_failed"] == "no"
        assert runs[ident]["readings"]["equality-four"] == wera.REFUSES
    # the first of the two failed outside the names: no rule may hold on it
    assert wera.HOLDS not in runs["not-held-run-34be031"]["readings"].values()
    assert runs["committed-record-6124d48"]["readings"]["equality-four"] == wera.HOLDS


def test_a_chain_statement_is_computed_and_can_fail_to_stand(record: dict[str, Any]) -> None:
    assert all(link["stands"] in ("yes", "no", "not probed") for link in record["chain"])
    rows = wera.probe_rows(_REPO)
    for row in rows:
        row["after_the_removal"]["fourth_tests_failed"] = [wera._OTHER_TEST]
        row["as_committed"]["fourth_tests_failed"] = []
    assert wera.chain(rows, lambda commit: True)[0]["stands"] == "no"
    assert wera.chain([], lambda commit: True)[0]["stands"] == "not probed"


def test_the_probe_reads_whole_test_names_and_refuses_to_write_into_the_tree(capsys: pytest.CaptureFixture[str]) -> None:
    out = "FAILED tests/test_hf_dry_run.py::test_x[<lambda>-plan `repo_card_digest` is sha256:0; this checkout gives ] - assert 3 == 2\nFAILED tests/test_hf_publish.py::test_y\n===== 2 failed, 5 passed in 3.10s =====\n"
    parsed = probe.parse_pytest(out)
    assert parsed["failed"] == ["tests/test_hf_dry_run.py::test_x[<lambda>-plan `repo_card_digest` is sha256:0; this checkout gives ]", "tests/test_hf_publish.py::test_y"]
    assert parsed["files_failed"] == ["tests/test_hf_dry_run.py", "tests/test_hf_publish.py"] and parsed["summary"] == ["2 failed, 5 passed"]
    assert probe.main(["probe", "--id", "x", "--commit", "HEAD", "--out-dir", str(_REPO / "docs" / "x")]) == 2
    assert "REFUSING" in capsys.readouterr().err


def test_the_record_holds_no_json_boolean(record: dict[str, Any]) -> None:
    """An observation is written yes or no, so nothing in the record can be read as a verdict."""

    def walk(value: Any) -> bool:
        if isinstance(value, bool):
            return True
        if isinstance(value, dict):
            return any(walk(v) for v in value.values())
        return isinstance(value, list) and any(walk(v) for v in value)

    assert not walk(record)
