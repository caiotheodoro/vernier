"""The C1/C2 taxonomy, the R2-G1 design arithmetic, the adjudication packet's chain and the
owner's dry run (`scripts/r2_adjudication.py`, `docs/R2-ADJUDICATION.md`).

Every label written while these tests run is a fixed placeholder typed by a stub into a
temporary directory under a made-up rater id. The first rater's committed labels are read by
one function only, as category counts. Nothing here reads judge output, and nothing below is a
result.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import re
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import human_labels_cli as cli_mod  # noqa: E402
import r2_adjudication as mod  # noqa: E402
import r2_conflicts as conflicts  # noqa: E402

from vernier.agreement.core import _gwet_ac1_from_pairs  # noqa: E402
from vernier.labels.audit import ANSWER_FIELDS  # noqa: E402

_SOURCE = (_REPO / "scripts" / "r2_adjudication.py").read_text()
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _tree_digest(path: Path) -> str:
    digest = hashlib.sha256()
    for item in sorted(p for p in path.rglob("*") if p.is_file()):
        digest.update(str(item.relative_to(path)).encode() + b"\0" + item.read_bytes())
    return digest.hexdigest()


def _walk(value: Any) -> list[tuple[str, Any]]:
    if isinstance(value, dict):
        return [pair for k, v in value.items() for pair in [(str(k), v), *_walk(v)]]
    if isinstance(value, list):
        return [pair for v in value for pair in _walk(v)]
    return []


@pytest.fixture(scope="module")
def dry() -> dict[str, Any]:
    before = _tree_digest(_REPO / "data" / "labels"), _tree_digest(_REPO / "data" / "membership")
    patched = {name: getattr(cli_mod, name) for name in ("_LABEL_STORE_ROOT", "image_bytes_for", "_show_frame", "_now")}
    record = mod.dry_run()
    assert (_tree_digest(_REPO / "data" / "labels"), _tree_digest(_REPO / "data" / "membership")) == before
    assert {name: getattr(cli_mod, name) for name in patched} == patched
    return record


# --- taxonomy ------------------------------------------------------------------------------------


def test_every_check_the_stage_tooling_can_emit_has_a_kind() -> None:
    emitted = set(re.findall(r'_(?:check|skipped)\(\s*"([a-z_0-9]+)"', (_REPO / "scripts" / "r2_conflicts.py").read_text().split("def consistency", 1)[0]))
    emitted |= set(re.findall(r'_check\(\s*"([a-z_0-9]+)"', _SOURCE))
    assert emitted == set(mod.CHECK_KIND)
    assert set(mod.CHECK_KIND.values()) | {"K-SEALED-APPEND", "K-STRICT-ORDER"} == set(mod.KINDS)
    assert {kind["class"] for kind in mod.KINDS.values()} == {"structural", "void", "integrity", "progress"}


def test_options_are_the_ones_the_owner_document_lists_and_rest_on_real_checks() -> None:
    listed = set(re.findall(r"\*\*(C[12]-[A-C])\.", (_REPO / "docs" / "R2-CONFLICTS.md").read_text()))
    assert listed == set(mod.OPTIONS)
    for name, option in mod.OPTIONS.items():
        assert option["conflict"] == name[:2]
        assert set(option["rests_on"]) <= set(mod.CHECK_KIND)
        assert all(mod.KINDS[k]["class"] == "integrity" and option["conflict"] in mod.KINDS[k]["conflict"] for k in option["reversed_by"])
        # an option reversed by a kind rests on nothing the kind's checks do not cover, and the reverse
        if option["implemented"].startswith("no"):
            assert not option["rests_on"] and not option["reversed_by"]
    assert mod.taxonomy()["conflicts"]["C3"]["status"] == "closed by D144"


def test_stage_state_precedence_and_which_option_a_failure_reverses() -> None:
    assert mod.stage_state([], ["C1-B"])["state"] == "stands"
    assert mod.stage_state(["complete"], ["C2-B"])["state"] == "unfinished"
    both = mod.stage_state(["complete", "seeded_order"], ["C1-B", "C2-B"])
    assert (both["state"], both["options_reversed"]) == ("reversed", ["C2-B"])  # K-ORDER is not a C1 kind
    assert mod.stage_state(["grew_only"], ["C1-B", "C2-B"])["options_reversed"] == ["C1-B"]
    void = mod.stage_state(["inputs_unchanged", "grew_only"], ["C1-B"])
    assert (void["state"], void["options_reversed"], void["consequences"]) == ("void", [], {})
    undeclared = mod.stage_state(["seeded_order"], ["C2-A"])
    assert undeclared["options_reversed"] == [] and undeclared["integrity_failures_no_declared_option_rests_on"] == ["K-ORDER"]
    with pytest.raises(ValueError):
        mod.stage_state(["a_check_nobody_classified"], [])


# --- the gate arithmetic -----------------------------------------------------------------------


def _counts(values: tuple[int, ...], q: int) -> list[int]:
    return [values.count(c) for c in range(q)]


@pytest.mark.parametrize("first", [(0, 0, 1, 1, 1, 1), (0, 1, 1, 2, 2, 2, 2), (0, 0, 0, 1, 1, 1)])
def test_exact_ac1_is_the_repositorys_ac1_on_every_small_answer_vector(first: tuple[int, ...]) -> None:
    q = max(first) + 1
    for second in itertools.product(range(q), repeat=len(first)):
        agree = sum(a == b for a, b in zip(first, second, strict=True))
        pooled = [a + b for a, b in zip(_counts(first, q), _counts(second, q), strict=True)]
        expected = _gwet_ac1_from_pairs(list(zip(first, second, strict=True)), list(range(q)))
        assert float(mod.ac1(agree, len(first), pooled)) == pytest.approx(expected, abs=1e-12)


def _brute(first: tuple[int, ...]) -> tuple[dict[int, bool], dict[int, bool]]:
    """By enumeration with the repository's own AC1: per number of differing frames, whether
    every answer vector meets the bar and whether any does."""
    q = max(first) + 1
    every: dict[int, bool] = {}
    some: dict[int, bool] = {}
    for second in itertools.product(range(q), repeat=len(first)):
        d = sum(a != b for a, b in zip(first, second, strict=True))
        pooled = [a + b for a, b in zip(_counts(first, q), _counts(second, q), strict=True)]
        meets = mod.ac1(len(first) - d, len(first), pooled) >= mod.BAR
        every[d] = every.get(d, True) and meets
        some[d] = some.get(d, False) or meets
    return every, some


def test_binary_tolerance_is_tight_and_ternary_tolerance_is_a_valid_outer_bound() -> None:
    first = (0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1)
    every, some = _brute(first)
    got = mod.binary_tolerance(_counts(first, 2))
    assert got["bar_met_by_every_answer_vector_up_to_disagreeing_frames"] == max(d for d in every if all(every[e] for e in range(d + 1)))
    assert got["bar_met_by_no_answer_vector_from_disagreeing_frames"] == max(d for d in some if some[d]) + 1
    first3 = (0, 0, 1, 1, 1, 2, 2, 2, 2, 2)
    every, some = _brute(first3)
    got = mod.ternary_tolerance(_counts(first3, 3))
    assert got["bar_met_by_every_answer_vector_up_to_disagreeing_frames"] <= max(d for d in every if all(every[e] for e in range(d + 1)))
    assert got["bar_met_by_no_answer_vector_from_disagreeing_frames"] >= max(d for d in some if some[d]) + 1


def test_binary_curve_is_the_enumerated_probability() -> None:
    first = (0, 0, 1, 1, 1, 1, 1)
    row = next(r for r in mod.binary_curve(_counts(first, 2), "symmetric") if r["expected_share_differing_percent"] == 20)
    total = Fraction(0)
    for flips in itertools.product((0, 1), repeat=len(first)):
        second = tuple(a ^ f for a, f in zip(first, flips, strict=True))
        pooled = [a + b for a, b in zip(_counts(first, 2), _counts(second, 2), strict=True)]
        if mod.ac1(len(first) - sum(flips), len(first), pooled) >= mod.BAR:
            total += Fraction(1, 5) ** sum(flips) * Fraction(4, 5) ** (len(first) - sum(flips))
    assert row["p_bar_met"] == float(round(total, 6))


def test_committed_design_record_is_what_the_command_writes_and_states_no_result() -> None:
    record = mod.design(_REPO)
    committed = (_REPO / mod.DESIGN_PATH).read_text()
    assert committed == conflicts.render(record)
    gate = record["r2_g1_design"]
    assert gate["status"] == "design_arithmetic_on_hypothetical_second_raters"
    assert sum(gate["first_rater_category_counts"]["active_no_yes"]) == 153 == sum(gate["first_rater_category_counts"]["hands_0_1_2"])
    for task in mod.GATE_TASKS:
        t = gate["tolerance"][task]
        assert t["bar_met_by_every_answer_vector_up_to_disagreeing_frames"] < t["bar_met_by_no_answer_vector_from_disagreeing_frames"]
        for rows in gate["curves"][task].values():
            probabilities = [r["p_bar_met"] for r in rows if r["p_bar_met"] is not None]
            assert probabilities[0] == 1.0 and all(0.0 <= p <= 1.0 for p in probabilities)
    # no frame, no answer field, no boolean (scripts/check_registered_boundaries.py rule 19), no judge
    assert not _UUID.search(committed)
    assert not conflicts._answer_keys(record) and not (ANSWER_FIELDS & {k for k, _ in _walk(record)})
    assert not [k for k, v in _walk(record) if isinstance(v, bool)]
    assert not re.search(r"gemini|qwen|judge-against", committed, re.I)


# --- the dry run ---------------------------------------------------------------------------------


def test_dry_run_is_committed_and_every_step_ends_as_expected(dry: dict[str, Any]) -> None:
    assert (_REPO / mod.DRYRUN_PATH).read_text() == conflicts.render(dry)
    assert dry["summary"]["differs"] == 0 and dry["summary"]["as_expected"] == len(dry["steps"]) >= 20
    assert dry["repository_label_store_rater_directories"] == ["caio"]
    assert dry["placeholder"]["first_rater_labels_read"] == 0 == dry["placeholder"]["judge_outputs_read"]
    text = conflicts.render(dry)
    assert not _UUID.search(text) and not re.search(r"\b[0-9a-f]{64}\b", text)
    assert not conflicts._answer_keys(dry) and not [k for k, v in _walk(dry) if isinstance(v, bool)]


def test_dry_run_shows_each_state_and_each_runnable_option_reversed(dry: dict[str, Any]) -> None:
    observed = [step["observed"] for step in dry["steps"]]
    for state in mod.STATES:
        assert any(o.startswith(f"{state};") for o in observed), state
    for option in ("C1-B", "C2-B"):
        assert any(o.endswith(f"options reversed: {option}") for o in observed)
    # a failure reverses only an option that is declared and rests on it
    assert any("C2-A declared" in s["step"] and s["observed"].endswith("options reversed: none") for s in dry["steps"])
    failed = {name for o in observed if "; failed: " in o for name in o.split("; failed: ")[1].split(";")[0].split(",")} - {"none"}
    integrity_checks = {c for c, k in mod.CHECK_KIND.items() if mod.KINDS[k]["class"] == "integrity"}
    assert failed & integrity_checks >= {"grew_only", "added_records_attested", "log_extends_packet", "seeded_order", "raters_as_identified", "report_reproduces", "lock_line_is_a_known_digest"}


# --- what it cannot be used for -------------------------------------------------------------------


def test_the_script_names_no_judge_artifact_and_reads_answers_in_one_function() -> None:
    code = _SOURCE.split('"""', 2)[2]
    assert not re.search(r"vernier\.judges|gold_judged|frames\.json|inter_rater_v2\s+import|import inter_rater_v2", code)
    readers = [name for name, body in re.findall(r"\ndef (\w+)\(.*?\n(.*?)(?=\ndef |\Z)", code, re.S) if re.search(r'\["(?:hands_visible|manipulation)"\]', body)]
    assert readers == ["r1_counts"]


def test_packet_is_refused_under_the_label_store_and_for_an_unimplemented_option(tmp_path: Path) -> None:
    assert mod.main(["packet", "--r2", "sim-r2", "--manifest", "V2-ADJUDICATE-153", "--out", str(_REPO / "data" / "labels" / "x")]) == 2
    # no adjudication manifest exists in the repository: nothing is issued and nothing written
    assert mod.main(["packet", "--r2", "sim-r2", "--manifest", "V2-ADJUDICATE-153", "--out", str(tmp_path / "stage")]) == 1
    assert not (tmp_path / "stage").exists()
    with pytest.raises(conflicts.PacketError):
        mod.build_adjudication_packet(_REPO, "caio", "sim-r2", "V2-ADJUDICATE-153", ["C2-C"])
    assert mod.main(["verify-chain", "--dir", str(tmp_path)]) == 1  # no packet: void


# --- pins, the declaration, and the adversarial record ---------------------------------------------


def test_new_kinds_keep_the_taxonomy_closed() -> None:
    assert mod.KINDS["K-PACKET-REPLACED"]["class"] == "void" and mod.KINDS["K-NOT-CHECKED"]["class"] == "progress"
    assert mod.KINDS["K-REPORT-REPLACED"]["class"] == "integrity"
    # an option that rests on the report is reversed when the report is not the one pinned
    assert "K-REPORT-REPLACED" in mod.OPTIONS["C2-B"]["reversed_by"]
    assert mod.stage_state(["declared_option_checks_ran"], ["C2-B"])["state"] == "unfinished"
    assert mod.stage_state(["stage_packet_is_the_one_pinned", "grew_only"], ["C1-B"])["state"] == "void"
    with pytest.raises(ValueError, match="pin"):
        mod._pin_checks(Path("."), None, None, {"store": "0" * 64})


def test_adversarial_record_is_what_the_command_writes_and_hides_no_miss() -> None:
    record = mod.adversarial()
    committed = (_REPO / mod.ADVERSARIAL_PATH).read_text()
    assert committed == conflicts.render(record)
    assert record["summary"]["differs"] == 0 and record["summary"]["cases"] == len(mod._ADVERSARIAL_EXPECTED)
    assert record["honest_stages_with_every_digest_from_the_entry"] == ["stands", "stands"]
    cases = {c["case"]: c for c in record["cases"]}
    # the cases the chain does not catch are recorded as not caught, and each has its pinned twin
    missed = record["by_outcome"]["not_caught_without_a_pin"]
    assert missed and all(cases[c]["digests_given_from_the_entry"] == "none" for c in missed)
    for case in missed:
        twin = cases[f"A{int(case[1:]) + 1}"]
        assert twin["outcome"] == "caught_with_a_pin" and twin["digests_given_from_the_entry"] != "none"
        assert twin["observed"].split(";")[0] in {"void", "reversed"}
    for case in record["cases"]:
        state = case["observed"].split(";")[0]
        if case["outcome"] == "not_caught_without_a_pin":
            assert state == "stands" or "options reversed: none" in case["observed"]
        if case["outcome"] == "masked_by_precedence":
            assert state == "void"
        if case["outcome"] == "caught":
            assert state != "stands"
    # placeholders only: no boolean, no digest, no frame id, no answer, no judge
    assert not [k for k, v in _walk(record) if isinstance(v, bool)]
    assert not re.search(r"[0-9a-f]{64}|[0-9a-f]{8}-[0-9a-f]{4}-", committed)
    assert not re.search(r"gemini|qwen", committed, re.I)
    assert record["placeholder"]["first_rater_labels_read"] == 0 and record["placeholder"]["judge_outputs_read"] == 0
    assert not set(record["placeholder"]["rater_ids"]) & set(record["repository_label_store_rater_directories"])


def test_owner_packet_is_generated_from_the_records_and_fills_in_nothing() -> None:
    text = mod.owner_packet(_REPO)
    assert (_REPO / mod.OWNER_PACKET_PATH).read_text() == text
    assert "C1 option: ____ ; C2 option: ____" in text and text.count("____") >= 8
    assert "decides nothing" in text
    for case in json.loads((_REPO / mod.ADVERSARIAL_PATH).read_text())["cases"]:
        assert f"| {case['case']} | " in text and case["observed"] in text
    # every not-caught case is on the page: the page does not print only the catches
    assert text.count("not caught without a pin |") == 4
    assert not re.search(r"gemini|qwen|[0-9a-f]{64}", text, re.I)
    # no verdict wording of docs/PREREG-V2.md is asserted of anything
    assert not re.search(r"\b(?:is|was|are) (?:not )?replicated\b|R2-G1 (?:passes|fails|passed|failed)", text)
