"""The owner's package on D186's candidates (the entry of docs/DECISIONS.md that `package.DECISION` names): the record is of this tree, its counts add up, the gates it
builds are the committed candidates appended and nothing else, nothing is adopted, and generated provenance keeps the immutable decision wording beside the current record."""

from __future__ import annotations

import ast
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import boundary_adoption_package as package  # noqa: E402
import boundary_survivor_prototypes as proto  # noqa: E402
import check_registered_boundaries as gate  # noqa: E402
import fuzz_registered_boundaries as fuzz  # noqa: E402
import registered_boundary_adoption_attacks as attacks  # noqa: E402


def _sha(rel: str) -> str:
    return hashlib.sha256((_ROOT / rel).read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    if not (_ROOT / package.REPORT_JSON).is_file():
        pytest.skip(f"{package.REPORT_JSON} is not committed yet; `make registered-boundary-adoption` writes it")
    loaded: dict[str, Any] = json.loads((_ROOT / package.REPORT_JSON).read_text())
    return loaded


@pytest.fixture(scope="module")
def declared() -> dict[str, dict[str, dict[str, int]]]:
    return package.declarations(package.standing(_ROOT, gate.tracked_files(_ROOT)))


def test_the_record_is_of_this_gate_these_candidates_these_reports_and_these_lists(report: dict[str, Any]) -> None:
    hint = "run `make registered-boundary-adoption`"
    assert report["gate_sha256"] == _sha(package.GATE), hint
    assert report["fuzzer_sha256"] == _sha("scripts/fuzz_registered_boundaries.py"), hint
    assert report["fuzz_report_sha256"] == _sha(fuzz.REPORT_JSON), hint
    assert report["prototypes_sha256"] == _sha(proto.SELF), hint
    assert report["survivors_report_sha256"] == _sha(proto.REPORT_JSON), hint
    assert report["attacks"]["lists_sha256"] == _sha(package.ATTACKS), hint
    assert (_ROOT / package.REPORT_JSON).read_text() == package.render_json(report)
    assert (_ROOT / package.REPORT_MD).read_text() == package.render_md(report)


def test_nothing_is_adopted_and_the_gate_and_the_candidates_know_none_of_this(report: dict[str, Any]) -> None:
    assert report["adopted"] == "nothing"
    for rel in (package.GATE, "scripts/fuzz_registered_boundaries.py", proto.SELF):
        source = (_ROOT / rel).read_text()
        assert "boundary_adoption_package" not in source and "adoption_attacks" not in source and "rule 25" not in source
    assert "ADOPTED_25" not in (_ROOT / package.GATE).read_text()
    tracked = [*gate.tracked_files(_ROOT), package.REPORT_JSON, package.REPORT_MD]
    assert package.REPORT_MD not in gate.prose_files(tracked) and package.REPORT_JSON not in gate.prose_files(tracked)
    makefile = (_ROOT / "Makefile").read_text()
    assert "registered-boundary-adoption:" in makefile and "check-registered-boundary-adoption:" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "registered-boundary-adoption" not in validate


def test_the_record_holds_no_boolean(report: dict[str, Any]) -> None:
    def walk(obj: Any) -> list[bool]:
        if isinstance(obj, bool):
            return [obj]
        if isinstance(obj, dict):
            return [b for v in obj.values() for b in walk(v)]
        return [b for v in obj for b in walk(v)] if isinstance(obj, list) else []
    assert walk(report) == []  # rule 19 asks every boolean of a record under docs/ to be listed; this record states no verdict


def test_the_standing_counts_are_the_survivors_reports_and_the_declarations_cover_them(report: dict[str, Any], declared: dict[str, dict[str, dict[str, int]]]) -> None:
    prior = json.loads((_ROOT / proto.REPORT_JSON).read_text())
    for name in proto.CANDIDATES:
        assert report["standing"]["by_candidate"][name]["findings"] == prior["candidates"][name]["standing_findings"]
        assert report["standing"]["by_candidate"][name]["files"] == prior["candidates"][name]["standing_files"]
        assert sum(n for counts in declared.get(name, {}).values() for n in counts.values()) == prior["candidates"][name]["standing_findings"]
    assert not declared.get("read-data-path-closed") and not declared.get("read-mixed-narrowed")
    sites = report["standing"]["declared_sites"]
    assert len(sites) == sum(report["standing"]["by_candidate"][c]["findings"] for c in package.DECLARED_PAIR)
    for site in sites:
        assert site["lines"], site
        lines = (_ROOT / site["source"]).read_text().splitlines()
        assert any(site["call"].split("(")[0] in lines[n - 1] for n in site["lines"])
    for name in proto.PROSE_CANDIDATES:
        assert sum(report["standing"]["pins"][name].values()) == report["standing"]["by_candidate"][name]["findings"]


def test_each_option_is_the_gate_with_the_committed_candidates_appended(declared: dict[str, dict[str, dict[str, int]]]) -> None:
    original = (_ROOT / package.GATE).read_text()
    then = {n.name: ast.dump(n) for n in ast.parse((_ROOT / proto.SELF).read_text()).body if isinstance(n, ast.FunctionDef)}
    for option, adopted in package.OPTIONS.items():
        source = package.patched_source(_ROOT, adopted, declared)
        marker = f"# --- {package.RULE}: generated by"
        head, block = source.split(marker)
        assert original.startswith(head.rstrip("\n")) and source.endswith(original[original.index('if __name__ == "__main__":'):])
        tree = ast.parse(source)
        bound = {t.id: ast.literal_eval(n.value) for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None
                 for t in ((n.target,) if isinstance(n, ast.AnnAssign) else n.targets) if isinstance(t, ast.Name) and t.id in ("ADOPTED_25", "DECLARED_25")}
        assert bound["ADOPTED_25"] == adopted, option
        assert bound["DECLARED_25"] == {name: declared[name] for name in adopted if declared.get(name)}, option
        # every candidate function in the block is the committed one, with `gate.` taken off and nothing else changed
        now = {n.name: n for n in ast.parse(marker + block).body if isinstance(n, ast.FunctionDef)}
        for name, rule in (*proto.PROSE_CANDIDATES.items(), *proto.READ_CANDIDATES.items()):
            committed = ast.parse((_ROOT / proto.SELF).read_text())
            wanted = next(n for n in committed.body if isinstance(n, ast.FunctionDef) and n.name == rule.__name__)
            assert ast.unparse(now[rule.__name__]) == ast.unparse(wanted).replace("gate.", ""), name
            assert rule.__name__ in then


def test_the_appended_rule_on_small_trees(tmp_path: Path, declared: dict[str, dict[str, dict[str, int]]]) -> None:
    """The rule's own bookkeeping, on two files: a declared call stands, a second one does not, a removed one is a stale entry."""
    call = "`getattr(row, field)`: an attribute whose name the gate cannot compute; it may be any method, a listing among them"
    table = {"read-getattr-normal": {"scripts/emit_card.py": {call: 1}}}
    module = package.load_patched(_ROOT, package.patched_source(_ROOT, ("read-getattr-normal", "read-data-path-closed"), table))
    (tmp_path / "scripts").mkdir()
    source = tmp_path / "scripts" / "emit_card.py"
    tracked = ["scripts/emit_card.py"]
    source.write_text("def f(row, field):\n    return getattr(row, field)\n")
    assert module.check_adopted_25(tmp_path, tracked) == []
    source.write_text("def f(row, field):\n    return getattr(row, field)\ndef g(row, field):\n    return getattr(row, field)\n")
    found = module.check_adopted_25(tmp_path, tracked)
    assert len(found) == 1 and "[rule 25: read-getattr-normal] " in found[0]
    source.write_text("def f(row, field):\n    return row.name\n")
    found = module.check_adopted_25(tmp_path, tracked)
    assert len(found) == 1 and "[rule 25: read-getattr-normal, stale] " in found[0]
    source.write_text('def f(row, field):\n    return getattr(row, field)\n_F = _ROOT / "data" / input()\n')
    found = module.check_adopted_25(tmp_path, tracked)
    assert len(found) == 1 and "[rule 25: read-data-path-closed] " in found[0]
    assert package._TAG.search(found[0])


def test_the_options_counts_add_up(report: dict[str, Any]) -> None:
    committed = json.loads((_ROOT / fuzz.REPORT_JSON).read_text())
    prior = json.loads((_ROOT / proto.REPORT_JSON).read_text())
    migration = report["migration"]
    assert migration["mutants_the_gates_own_rules_decide_differently"] == []
    n_attacks = len(attacks.READ_ATTACKS) + len(attacks.READ_REWRITES) + len(attacks.DECLARATION_ATTACKS)
    third = sum(prior["families"][f]["n"] for f in ("prose-heldout-3", "prose-neutral-3", "read-heldout-3", "read-benign-3"))
    assert migration["n_mutants_run"] == len(committed["mutants"]) + third + n_attacks
    assert migration["survivors_held_by_check_reproduction"] == committed["n_survivors"] - committed["n_survivors_no_gate"]
    assert set(report["options"]) == set(package.OPTIONS)
    for option, entry in report["options"].items():
        after = entry["fuzz_report_after"]
        assert entry["candidates"] == list(package.OPTIONS[option])
        assert after["n_survivors_no_gate"] + after["no_gate_survivors_closed"] == committed["n_survivors_no_gate"]
        assert sum(after["no_gate_survivors_closed_by_family"].values()) == after["no_gate_survivors_closed"]
        assert after["n_refused"] == committed["n_refused"] + after["no_gate_survivors_closed"] + after["survivors_held_by_check_reproduction_also_refused"]
        assert after["n_controls_refused"] == len(after["controls_refused"])
        for family, row in entry["third_lists"].items():
            assert row["n"] == prior["families"][family]["n"]
            assert row["refused_by_the_gate_today"] == prior["families"][family]["refused_by_the_gate"]
            assert row["refused_with_the_option"] >= row["refused_by_the_gate_today"]
    # where the candidates decide inside the gate as the survivors report says they do beside it, the two reports agree
    if not migration["mutants_a_candidate_decides_differently_from_the_survivors_report"]:
        both = report["options"]["A+B"]
        assert both["fuzz_report_after"]["no_gate_survivors_closed"] == sum(
            prior["families"][f]["refused_by_any"] for f in ("read-heldout", "read-heldout-2"))
        assert both["third_lists"]["read-benign-3"]["refused_with_the_option"] == sum(
            any(c.startswith("read") for c in m["refused_by"]) for m in prior["mutants"] if m["family"] == "read-benign-3")


def test_the_attack_lists_were_committed_alone_before_the_package_and_every_line_has_its_outcome(report: dict[str, Any]) -> None:
    outcomes = report["attack_outcomes"]
    assert [r["what"].split(": ", 1)[1] for r in outcomes["adoption-read-attack"]] == [w for w, _, _ in attacks.READ_ATTACKS]
    assert [r["expected"] for r in outcomes["adoption-read-attack"]] == [e for _, e, _ in attacks.READ_ATTACKS]
    assert [r["what"].split(": ", 1)[1] for r in outcomes["adoption-read-rewrite"]] == [w for w, _, _ in attacks.READ_REWRITES]
    assert [r["what"].split(": ", 1)[1] for r in outcomes["adoption-declaration-attack"]] == [w for w, *_ in attacks.DECLARATION_ATTACKS]
    for rows in outcomes.values():
        for row in rows:
            assert row["outcome"] in ("refused", "passed")
            assert row["expectation"] == ("not stated" if row["expected"] == "unknown" else "met" if row["expected"] == row["outcome"] else "wrong")
    commit = package.ATTACKS_COMMIT
    if subprocess.run(["git", "-C", str(_ROOT), "cat-file", "-e", f"{commit}^{{commit}}"], capture_output=True, check=False).returncode != 0:
        pytest.skip("the lists' commit is not in this clone's history (a shallow or squashed clone)")

    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(_ROOT), *args], capture_output=True, text=True, check=True).stdout

    assert git("show", "--name-status", "--format=", commit).split() == ["A", package.ATTACKS]
    assert git("ls-tree", "-r", "--name-only", commit, "--", package.SELF, package.REPORT_JSON).split() == []
    at_commit = subprocess.run(["git", "-C", str(_ROOT), "show", f"{commit}:{package.ATTACKS}"], capture_output=True, check=True).stdout
    assert at_commit == (_ROOT / package.ATTACKS).read_bytes(), "an attack list is not edited after a run; a new list is a new file"


def test_every_rollback_returns_the_tree_and_every_migration_trips_the_digest_test(report: dict[str, Any]) -> None:
    roll = report["rollback"]
    assert roll["before"]["gate"]["exit"] == 0 and roll["before"]["digest_test"] == "passes"
    for option, entry in roll["options"].items():
        assert entry["patched_gate_sha256"] != report["gate_sha256"], option
        assert entry["migrated"]["exit"] == 0 and entry["migrated"]["findings"] == 0, option
        assert entry["digest_test_while_migrated"] == "fails", option
        after = entry["after_revert"]
        assert after == {"tree_is_the_tree_before": "yes", "gate_sha256_is_the_original": "yes", "work_tree_clean": "yes",
                         "gate": {"exit": 0, "findings": 0, "by_candidate": {}}, "digest_test": "passes"}, option
        needs = sum(report["standing"]["by_candidate"][c]["findings"] for c in package.OPTIONS[option])
        if needs:
            assert entry["without_its_declarations"]["exit"] == 1 and entry["without_its_declarations"]["findings"] == needs, option
        else:
            assert entry["without_its_declarations"] == "has none", option
        leak = entry.get("a_leak_left_in_across_the_rollback")
        if leak is not None:
            assert leak["gate_with_the_rule"] == 1 and leak["gate_after_the_rollback"] == 0, option


def test_a_migration_stopped_half_way_is_refused_for_exactly_what_is_not_yet_declared(report: dict[str, Any]) -> None:
    for option, entry in report["rollback"]["options"].items():
        needs = sum(report["standing"]["by_candidate"][c]["findings"] for c in package.OPTIONS[option])
        halfway = entry["with_half_its_declarations"]
        if not needs:
            assert halfway == "has none", option
            continue
        assert isinstance(halfway, dict), f"{option} needs declarations and the record has no half-way run of it"
        assert halfway["declarations_written"] + halfway["declarations_withheld"] == needs, option
        assert halfway["declarations_written"] - halfway["declarations_withheld"] in (0, 1), option
        assert halfway["gate"]["findings"] == halfway["declarations_withheld"], option
        assert halfway["gate"]["exit"] == (1 if halfway["declarations_withheld"] else 0), option
        assert set(halfway["gate"]["by_candidate"]) <= set(package.OPTIONS[option]), option  # no stale entry, no rule of the gate's own
        assert halfway["gate"]["findings"] <= entry["without_its_declarations"]["findings"], option


def test_half_the_declarations_leave_the_other_half_as_findings_in_this_tree(declared: dict[str, dict[str, dict[str, int]]]) -> None:
    """Not read from the record: the rule is loaded with half its table and run on this tree, in this process."""
    tracked = gate.tracked_files(_ROOT)
    for option in ("B", "C2"):
        adopted = package.OPTIONS[option]
        kept, n_kept, n_withheld = package.half(declared, adopted)
        needs = sum(n for name in adopted for counts in declared.get(name, {}).values() for n in counts.values())
        assert n_kept + n_withheld == needs and n_kept - n_withheld in (0, 1) and n_withheld > 0, option
        assert sum(n for by_file in kept.values() for counts in by_file.values() for n in counts.values()) == n_kept
        for name, by_file in kept.items():
            for rel, counts in by_file.items():
                assert all(0 < n <= declared[name][rel][key] for key, n in counts.items())
        module = package.load_patched(_ROOT, package.patched_source(_ROOT, adopted, kept))
        found = module.check_adopted_25(_ROOT, tracked)
        assert len(found) == n_withheld and not any(", stale]" in f for f in found), option
        whole = package.load_patched(_ROOT, package.patched_source(_ROOT, adopted, declared))
        assert whole.check_adopted_25(_ROOT, tracked) == [], option
    assert package.half(declared, package.OPTIONS["A"]) == ({}, 0, 0)


def test_the_pin_history_ends_at_a_head_whose_pins_are_counted(report: dict[str, Any]) -> None:
    heads = report["pin_history"]["heads"]
    assert [(h["wave"], h["commit"]) for h in heads] == list(package.INTEGRATED_HEADS)
    for name in proto.PROSE_CANDIDATES:
        for before, after in zip(heads, heads[1:], strict=False):
            assert after[name]["pins"] == before[name]["pins"] + after[name]["added_since_the_head_before"] - after[name]["removed_since_the_head_before"]


def test_the_decision_is_named_by_its_heading_and_one_heading_carries_the_phrase() -> None:
    headings = [line for line in (_ROOT / "docs" / "DECISIONS.md").read_text().splitlines() if line.startswith("## D")]
    assert sum(package.DECISION in line for line in headings) == 1
    assert not any(ch.isdigit() for ch in package.DECISION.replace("D186", ""))  # no number an integration could move


# The decision entry is history. These digests pin the bytes the thirteenth integration left in it; a repair that
# edits the entry to match a later generated record fails here instead of silently rewriting history.
D205_ENTRY_SHA256 = "caa06411a7a67e983ac0b90ea96ccb8ba45d91274a2a9882d92151a2fac1fc34"
D205_FIGURES_SHA256 = "9d0fcd7e51c5d05eb58e605cb1d5f0332efd21ffcf522d0dac067c83aed50987"


def test_the_decision_entry_is_immutable_history_not_a_live_copy_of_the_record(report: dict[str, Any]) -> None:
    entry = package.adoption_decision_entry(_ROOT)
    historical = package.figures_in_entry(entry)
    assert hashlib.sha256(entry.encode()).hexdigest() == D205_ENTRY_SHA256
    assert hashlib.sha256(historical.encode()).hexdigest() == D205_FIGURES_SHA256
    assert package.decision_figures(report) != historical, "the provenance record, not a rewrite of the entry, carries a changed current state"
    assert "**Adopted: nothing.**" in entry and package.REPORT_JSON in entry


def test_the_provenance_record_is_the_committed_entry_beside_the_current_record(report: dict[str, Any]) -> None:
    provenance = package.build_provenance(_ROOT, report)
    assert (_ROOT / package.PROVENANCE_JSON).read_text() == package.render_provenance_json(provenance), "run `make registered-boundary-adoption-provenance`"
    assert (_ROOT / package.PROVENANCE_MD).read_text() == package.render_provenance_md(provenance), "run `make registered-boundary-adoption-provenance`"
    assert provenance["schema"] == package.PROVENANCE_SCHEMA
    assert provenance["generator_sha256"] == _sha(package.SELF)
    assert provenance["decision_entry"]["sha256"] == D205_ENTRY_SHA256
    assert provenance["decision_entry"]["figures"]["sha256"] == D205_FIGURES_SHA256
    assert provenance["current_figures"]["text"] == package.decision_figures(report)
    assert provenance["current_figures"]["mutants_run"] == report["migration"]["n_mutants_run"]
    assert provenance["adoption_surface"]["json_sha256"] == _sha(package.REPORT_JSON)
    assert provenance["adoption_surface"]["markdown_sha256"] == _sha(package.REPORT_MD)
    inputs = provenance["adoption_surface"]["input_digests"]
    assert set(inputs) == {"gate", "fuzzer", "fuzz_report", "candidates", "survivors_report", "attack_lists"}
    assert {name: row["relation"] for name, row in inputs.items()} == {name: "matches" for name in inputs}, "retake the adoption record, not only its provenance"
    assert provenance["relation"] == "differs", "a change in this relation is new history and needs its own dated entry"
    assert provenance["mutant_count_delta"] == report["migration"]["n_mutants_run"] - provenance["decision_entry"]["figures"]["mutants_run"]


def test_the_provenance_record_holds_no_boolean(report: dict[str, Any]) -> None:
    def walk(obj: Any) -> list[bool]:
        if isinstance(obj, bool):
            return [obj]
        if isinstance(obj, dict):
            return [b for v in obj.values() for b in walk(v)]
        return [b for v in obj for b in walk(v)] if isinstance(obj, list) else []
    assert walk(package.build_provenance(_ROOT, report)) == []


def test_a_full_retake_cannot_carry_the_old_surface_digest_forward(report: dict[str, Any]) -> None:
    fresh = {package.REPORT_JSON: package.render_json(report) + "\n", package.REPORT_MD: package.render_md(report) + "\n"}
    provenance = package.build_provenance(_ROOT, report, fresh)
    assert provenance["adoption_surface"]["json_sha256"] == hashlib.sha256(fresh[package.REPORT_JSON].encode()).hexdigest()
    assert provenance["adoption_surface"]["markdown_sha256"] == hashlib.sha256(fresh[package.REPORT_MD].encode()).hexdigest()
    assert provenance["adoption_surface"]["json_sha256"] != _sha(package.REPORT_JSON)


def test_the_provenance_control_surfaces_input_and_wording_drift_in_scratch(tmp_path: Path, report: dict[str, Any]) -> None:
    """A scratch negative control: rewriting history or moving an adoption input changes the generated provenance."""
    inputs = (
        package.SELF, package.GATE, "scripts/fuzz_registered_boundaries.py", fuzz.REPORT_JSON,
        proto.SELF, proto.REPORT_JSON, package.ATTACKS, package.REPORT_JSON, package.REPORT_MD, "docs/DECISIONS.md",
    )
    for rel in inputs:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes((_ROOT / rel).read_bytes())
    base = package.build_provenance(tmp_path, report)
    assert {row["relation"] for row in base["adoption_surface"]["input_digests"].values()} == {"matches"}

    (tmp_path / package.GATE).write_text((tmp_path / package.GATE).read_text() + "\n")
    moved_input = package.build_provenance(tmp_path, report)
    assert moved_input["adoption_surface"]["input_digests"]["gate"]["relation"] == "differs"
    assert moved_input["adoption_surface"]["input_digests"]["fuzzer"]["relation"] == "matches"

    decisions = tmp_path / "docs" / "DECISIONS.md"
    historical = base["decision_entry"]["figures"]["text"]
    rewritten = decisions.read_text().replace(historical, base["current_figures"]["text"], 1)
    assert rewritten != decisions.read_text()
    decisions.write_text(rewritten)
    rewritten_history = package.build_provenance(tmp_path, report)
    assert rewritten_history["relation"] == "matches"
    assert rewritten_history["decision_entry"]["sha256"] != D205_ENTRY_SHA256


def test_the_provenance_decision_entry_discloses_the_control_without_transcribing_the_counts() -> None:
    text = (_ROOT / "docs" / "DECISIONS.md").read_text()
    entry = package.decision_entry(text, package.PROVENANCE_DECISION)
    assert package.PROVENANCE_JSON in entry and package.PROVENANCE_MD in entry
    assert "not edited" in entry and "immutable" in entry
    assert "`differs`" in entry  # a dated disclosure of the state this entry was written under, not a live figure
    assert "One run decided" not in entry
    assert "1773" not in entry and "1822" not in entry  # the generated provenance record carries the counts
