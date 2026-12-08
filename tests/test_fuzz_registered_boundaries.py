"""`scripts/fuzz_registered_boundaries.py` and its committed reports (D167).

The whole fuzz run takes minutes and is `make check-registered-boundary-fuzz`. What runs here:
the committed report is held to the digests of the gate and of the fuzzer in the work tree, to
its own arithmetic and to the triage rules; a sample of its mutants is rerun through the gate
as it is (no cache), and one family is rerun through the fuzzer's own command line; the triage
rules are tested on made-up reports. The dated comparison against the earlier gate is read
for what it can still be held to.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import check_registered_boundaries as gate  # noqa: E402
import compact_json  # noqa: E402
import fuzz_registered_boundaries as fuzz  # noqa: E402
import registered_boundary_heldout_2 as heldout_lists_2  # noqa: E402

_BASELINE_JSON = "docs/REGISTERED-BOUNDARY-FUZZ-BASELINE.json"
_BASELINE_MD = "docs/REGISTERED-BOUNDARY-FUZZ-BASELINE.md"
_BEFORE_JSON = "docs/REGISTERED-BOUNDARY-FUZZ-RULES-1-22.json"
_BEFORE_MD = "docs/REGISTERED-BOUNDARY-FUZZ-RULES-1-22.md"
_BEFORE_REV = "d649a6cbc911effc341b03667946b882b184473b"
_RERUN = "rerun `make registered-boundary-fuzz` (and `make registered-boundary-fuzz-baseline`) and read the diff"


def _sha(rel: str) -> str:
    return hashlib.sha256((_ROOT / rel).read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((_ROOT / fuzz.REPORT_JSON).read_text())
    return loaded


@pytest.fixture(scope="module")
def baseline() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((_ROOT / _BASELINE_JSON).read_text())
    return loaded


def test_the_report_was_run_with_this_gate_and_this_fuzzer(report: dict[str, Any]) -> None:
    assert report["gate_sha256"] == _sha("scripts/check_registered_boundaries.py"), _RERUN
    assert report["fuzzer_sha256"] == _sha("scripts/fuzz_registered_boundaries.py"), _RERUN
    assert report["decision"] == fuzz.DECISION
    assert report["seed"] == fuzz.DEFAULT_SEED
    assert "gate_rev" not in report


def test_the_report_adds_up_and_the_page_is_its_rendering(report: dict[str, Any]) -> None:
    mutants = report["mutants"]
    leaks = [m for m in mutants if m["family"] != "control"]
    controls = [m for m in mutants if m["family"] == "control"]
    assert len({m["id"] for m in mutants}) == len(mutants)
    assert report["n_mutants"] == len(leaks) == report["n_refused"] + report["n_survivors"]
    assert report["n_refused"] == sum(1 for m in leaks if m["outcome"] == "refused")
    assert report["n_controls"] == len(controls)
    assert report["n_controls_refused"] == len(report["controls_refused"]) == sum(1 for m in controls if m["outcome"] != "passed")
    assert [s["id"] for s in report["survivors"]] == [m["id"] for m in leaks if m["outcome"] != "refused"]
    assert report["n_survivors"] == report["n_survivors_held_by_check_reproduction"] + report["n_survivors_no_gate"]
    assert report["n_survivors_held_by_check_reproduction"] == sum(1 for s in report["survivors"] if s["held_by_check_reproduction"])
    for family, row in report["families"].items():
        mine = [m for m in mutants if m["family"] == family]
        assert row["mutants"] == len(mine) == row["refused"] + row["report_only"] + row["passed"] + row["gate_crashed"]
        for outcome in ("refused", "report_only", "passed", "gate_crashed"):
            assert row[outcome] == sum(1 for m in mine if m["outcome"] == outcome)
    assert (_ROOT / fuzz.REPORT_MD).read_text() == fuzz.render_md(report)
    assert (_ROOT / fuzz.REPORT_JSON).read_text() == fuzz.render_json(report)


def test_the_committed_report_is_one_the_fuzzer_accepts(report: dict[str, Any]) -> None:
    assert fuzz.problems(report) == []
    assert report["n_controls_refused"] == 0
    assert all(row["gate_crashed"] == 0 for row in report["families"].values())
    for survivor in report["survivors"]:
        found = fuzz.accepted(survivor["id"])
        assert found is not None, survivor["id"]
        assert survivor["accepted_because"] == found.because
        assert survivor["held_by_check_reproduction"] is found.reproduced


def test_a_survivor_said_to_be_reproduced_is_in_a_file_check_reproduction_rewrites(report: dict[str, Any]) -> None:
    outputs = fuzz.reproduced_outputs()
    held = [s for s in report["survivors"] if s["held_by_check_reproduction"]]
    assert held
    for survivor in held:
        assert survivor["files"] and set(survivor["files"]) <= outputs, survivor
    # and the other way: a reason that names that gate is flagged as held by it
    for pattern, acceptance in fuzz.ACCEPTED.items():
        assert ("`make check-reproduction` rewrites this file" in acceptance.because) is acceptance.reproduced, pattern


def test_the_heldout_family_is_whole_and_is_not_what_the_gate_was_tuned_on(report: dict[str, Any]) -> None:
    ids = [m["id"] for m in report["mutants"] if m["family"] == "prose-heldout"]
    assert len(ids) == len(fuzz._HELDOUT_SENTENCES) == len(set(fuzz._HELDOUT_SENTENCES))
    # No held-out sentence is one the tuned prose family writes.
    tuned = {m["id"] for m in report["mutants"] if m["family"] == "prose"}
    for template in fuzz._HELDOUT_SENTENCES:
        for hypothesis in fuzz._H:
            assert not any(i.endswith(template.format(h=hypothesis)) for i in tuned)


def test_the_corpus_is_the_same_twice_and_another_seed_draws_another() -> None:
    tracked = gate.tracked_files(_ROOT)
    first = [m.id for m in fuzz.generate(gate, _ROOT, tracked, 0)]
    assert first == [m.id for m in fuzz.generate(gate, _ROOT, tracked, 0)]
    assert first != [m.id for m in fuzz.generate(gate, _ROOT, tracked, 1)]


def _sample(report: dict[str, Any]) -> list[str]:
    """Up to two mutants of every family, one refused and one not where there is one, drawn with a fixed seed."""
    rng = random.Random(158)
    chosen: list[str] = []
    for family in sorted(report["families"]):
        mine = [m for m in report["mutants"] if m["family"] == family]
        refused = [m["id"] for m in mine if m["outcome"] == "refused"]
        other = [m["id"] for m in mine if m["outcome"] != "refused"]
        chosen += [rng.choice(group) for group in (refused, other) if group]
    return chosen


def test_a_sample_of_mutants_has_the_stated_outcome_under_the_gate_as_it_is(tmp_path: Path, report: dict[str, Any]) -> None:
    """No cache and none of the fuzzer's runner: mirror, write the mutant, call `gate.audit`."""
    assert not getattr(gate, "_fuzz_accelerated", False)
    tracked = gate.tracked_files(_ROOT)
    wanted = fuzz.mirror_set(gate, tracked)
    fuzz.build_mirror(_ROOT, tmp_path, wanted)
    payload, findings = gate.audit(tmp_path, wanted)
    assert findings == []
    reference = gate.render_json(payload)
    stated = {m["id"]: m["outcome"] for m in report["mutants"]}
    by_id = {m.id: m for m in fuzz.generate(gate, _ROOT, tracked, report["seed"])}
    sample = _sample(report)
    assert len(sample) >= 20
    for mutant_id in sample:
        assert mutant_id in by_id, f"{mutant_id}: in the report and no longer generated; {_RERUN}"
        mutant = by_id[mutant_id]
        saved = {rel: (tmp_path / rel).read_bytes() for rel in mutant.files}
        mutant.apply(tmp_path)
        payload, findings = gate.audit(tmp_path, sorted({*wanted, *mutant.adds}))
        outcome = "refused" if findings else "report_only" if gate.render_json(payload) != reference else "passed"
        for rel, content in saved.items():
            (tmp_path / rel).write_bytes(content)
        for rel in mutant.adds:
            (tmp_path / rel).unlink(missing_ok=True)
        assert outcome == stated[mutant_id], (mutant_id, findings[:2])


def test_the_command_line_reruns_the_heldout_family_to_the_same_outcomes(report: dict[str, Any]) -> None:
    before = {rel: _sha(rel) for rel in (fuzz.REPORT_JSON, fuzz.REPORT_MD)}
    proc = subprocess.run(
        [sys.executable, str(_ROOT / "scripts/fuzz_registered_boundaries.py"), "--only", "prose-heldout:"],
        capture_output=True, text=True, check=False, cwd=_ROOT,
    )
    assert proc.returncode == 0, proc.stderr
    body, _, last = proc.stdout.rstrip().rpartition("\n")
    assert json.loads(body)["mutants"] == [m for m in report["mutants"] if m["family"] == "prose-heldout"]
    assert last.startswith("fuzz-registered-boundaries:")
    assert before == {rel: _sha(rel) for rel in before}  # `--only` writes nothing


def _made_up(survivors: list[dict[str, Any]], controls_refused: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"survivors": survivors, "controls_refused": controls_refused or []}


def _survivor(mutant_id: str, files: list[str]) -> dict[str, Any]:
    found = fuzz.accepted(mutant_id)
    return {
        "id": mutant_id, "what": mutant_id, "files": files,
        "accepted_because": found.because if found else None,
        "held_by_check_reproduction": bool(found and found.reproduced),
    }


def test_an_untriaged_survivor_fails_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fuzz, "ACCEPTED", {})
    found = fuzz.problems(_made_up([_survivor("label:data/x.json:dropped", ["data/x.json"])]))
    assert found == ["survivor not accepted: label:data/x.json:dropped [label:data/x.json:dropped]"]


def test_a_pattern_no_survivor_matches_fails_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fuzz, "ACCEPTED", {r"value:.*": fuzz.Acceptance("because"), r"read:.*:glob": fuzz.Acceptance("because")})
    found = fuzz.problems(_made_up([_survivor("value:space/public/data/stats.json:h2.design_effect_max", ["space/public/data/stats.json"])]))
    assert found == ["ACCEPTED lists `read:.*:glob`, and no surviving mutant matches it; remove the entry"]


def test_a_pattern_that_also_matches_a_refused_mutant_fails_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """D167. The seventh wave's list had patterns covering a whole section or family, refused mutants included."""
    monkeypatch.setattr(fuzz, "ACCEPTED", {r"mixed:data/x\.json:.*": fuzz.Acceptance("because")})
    made_up = _made_up([_survivor("mixed:data/x.json:n_primary", ["data/x.json"])])
    made_up["mutants"] = [
        {"id": "mixed:data/x.json:n_primary", "family": "mixed", "outcome": "passed"},
        {"id": "mixed:data/x.json:new-section", "family": "mixed", "outcome": "refused"},
    ]
    found = fuzz.problems(made_up)
    assert len(found) == 1 and "also matches 1 mutant(s) the gate refuses (first: mixed:data/x.json:new-section)" in found[0]
    monkeypatch.setattr(fuzz, "ACCEPTED", {r"mixed:data/x\.json:n_primary": fuzz.Acceptance("because")})
    assert fuzz.problems(made_up) == []


def test_accepted_is_set_exactly_for_the_mutants_that_got_through(report: dict[str, Any]) -> None:
    for mutant in report["mutants"]:
        if mutant["family"] != "control":
            assert (fuzz.accepted(mutant["id"]) is not None) is (mutant["outcome"] != "refused"), mutant["id"]


def test_the_fuzzer_does_not_draw_mutants_from_its_own_reports(report: dict[str, Any]) -> None:
    for mutant in fuzz.generate(gate, _ROOT, gate.tracked_files(_ROOT), report["seed"]):
        assert not set(mutant.files) & set(gate.FUZZ_REPORTS), mutant.id


def test_a_dated_record_gives_the_same_surface_mutants_whatever_it_holds(tmp_path: Path) -> None:
    """D170. The waiver's removal rewrites docs/HISTORY-WAIVER-CLEANUP.json, and every retaken
    snapshot rewrites its own record; a mutant named after an object inside one made the report
    stale on the tree each of those commands leaves."""
    tracked = gate.tracked_files(_ROOT)
    fuzz.build_mirror(_ROOT, tmp_path, fuzz.mirror_set(gate, tracked))
    dated = [rel for rel in gate.surface_files(tracked) if rel not in gate.SURFACE_JSON and rel not in gate.FUZZ_REPORTS]
    assert "docs/HISTORY-WAIVER-CLEANUP.json" in dated and "docs/CI-RUNS.json" in dated
    before = [m.id for m in fuzz._surface_mutants(gate, tmp_path, tracked, 0)]
    for rel in dated:
        (tmp_path / rel).write_text(json.dumps({"another": {"shape": [{"entirely": {}}]}}))
    assert [m.id for m in fuzz._surface_mutants(gate, tmp_path, tracked, 0)] == before
    mine = [i for i in before if i.split(":")[1] in dated]
    assert len(mine) == 5 * len(dated)
    assert any(f":{fuzz._DATED_PARENT}." in i for i in mine) and any(f":{fuzz._DATED_PARENT}." not in i for i in mine)


def test_a_refused_control_fails_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fuzz, "ACCEPTED", {})
    found = fuzz.problems(_made_up([], [{"id": "control:x", "what": "a control", "first_finding": "README.md:1: says"}]))
    assert found == ["control refused: a control: README.md:1: says"]


def test_reproduced_is_refused_for_a_file_check_reproduction_does_not_rewrite(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fuzz, "ACCEPTED", {r"value:.*": fuzz.Acceptance("because", reproduced=True)})
    assert "docs/AVAILABILITY.json" not in fuzz.reproduced_outputs()
    assert "space/public/data/stats.json" in fuzz.reproduced_outputs()
    assert fuzz.problems(_made_up([_survivor("value:space/public/data/stats.json:x", ["space/public/data/stats.json"])])) == []
    found = fuzz.problems(_made_up([_survivor("value:docs/AVAILABILITY.json:x", ["docs/AVAILABILITY.json"])]))
    assert len(found) == 1 and "which does not rewrite ['docs/AVAILABILITY.json']" in found[0]
    found = fuzz.problems(_made_up([_survivor("value:nothing", [])]))
    assert len(found) == 1 and "held by check-reproduction" in found[0]


def test_a_pattern_must_match_the_whole_id_and_two_patterns_for_one_id_are_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fuzz, "ACCEPTED", {r"read:.*:glob": fuzz.Acceptance("a"), r"read:scripts/.*": fuzz.Acceptance("b")})
    found = fuzz.accepted("read:src/vernier/x.py:glob")
    assert found is not None and found.because == "a"
    assert fuzz.accepted("read:src/vernier/x.py:glob:more") is None
    assert fuzz.accepted("xread:src/vernier/x.py:glob") is None
    with pytest.raises(RuntimeError, match="more than one pattern"):
        fuzz.accepted("read:scripts/x.py:glob")


def test_no_committed_pattern_overlaps_another(report: dict[str, Any]) -> None:
    for mutant in report["mutants"]:
        fuzz.accepted(mutant["id"])  # raises on an overlap


# --- the dated comparison -----------------------------------------------------------------------

def _mutant_keys(report: dict[str, Any]) -> set[tuple[str, str]]:
    return {(m["id"], m["family"]) for m in report["mutants"]}


def _assert_no_missing_or_extra_mutant_keys(report: dict[str, Any], comparison: dict[str, Any], label: str) -> None:
    """A corpus-equality failure names the missing keys first; a bare tuple diff hid them in 1,600 lines."""
    missing = sorted(_mutant_keys(report) - _mutant_keys(comparison))
    extra = sorted(_mutant_keys(comparison) - _mutant_keys(report))
    assert missing == [], f"{label} is missing {len(missing)} mutant key(s) from the current corpus; first: {missing[:3]}; {_RERUN}"
    assert extra == [], f"{label} carries {len(extra)} mutant key(s) no longer in the current corpus; first: {extra[:3]}; {_RERUN}"


def test_the_baseline_corpus_has_no_missing_or_extra_mutant_keys(report: dict[str, Any], baseline: dict[str, Any]) -> None:
    _assert_no_missing_or_extra_mutant_keys(report, baseline, "the baseline comparison")


def test_the_rules_1_22_corpus_has_no_missing_or_extra_mutant_keys(report: dict[str, Any]) -> None:
    before_path = _ROOT / _BEFORE_JSON
    before = compact_json.load_with_standing(before_path)
    assert before_path.stat().st_size <= 1 << 20, "the dated comparison is release evidence; compact JSON keeps it inside the tracked-file cap"
    assert compact_json.compact_text(before_path.read_text()) == before_path.read_text()
    _assert_no_missing_or_extra_mutant_keys(report, before, "the rules-1-22 comparison")


def test_the_rules_1_22_json_is_losslessly_compacted_under_the_tracked_file_cap() -> None:
    """D253, extended when the unmutated-tree list itself crossed the cap.

    The file stays ordinary standalone JSON. Its `standing_findings` rows are inverted into
    reason-to-paths form, not dropped; loading reconstructs the original sorted list exactly,
    and recompacting that reconstruction reproduces the committed bytes.
    """
    raw = (_ROOT / _BEFORE_JSON).read_text()
    assert len(raw.encode()) <= 1 << 20
    assert raw == compact_json.compact_text(raw)
    stored = json.loads(raw)
    assert stored["standing_findings"]["format"] == compact_json.STANDING_FORMAT
    before = compact_json.load_with_standing(_ROOT / _BEFORE_JSON)
    assert compact_json.compact_standing_by_reason_text(json.dumps(before)) == raw


def test_the_baseline_is_the_same_corpus_against_an_earlier_gate(report: dict[str, Any], baseline: dict[str, Any]) -> None:
    assert [(m["id"], m["family"]) for m in baseline["mutants"]] == [(m["id"], m["family"]) for m in report["mutants"]], _RERUN
    assert baseline["fuzzer_sha256"] == report["fuzzer_sha256"], _RERUN
    assert baseline["seed"] == report["seed"]
    assert baseline["gate_sha256"] != report["gate_sha256"]
    assert len(baseline["gate_rev"]) == 40
    title = f"Registered boundary: the gate at {baseline['gate_rev'][:12]} under today's mutants"
    assert (_ROOT / _BASELINE_MD).read_text() == fuzz.render_md(baseline, title)
    shown = subprocess.run(
        ["git", "-C", str(_ROOT), "show", f"{baseline['gate_rev']}:scripts/check_registered_boundaries.py"], capture_output=True, check=False,
    )
    if shown.returncode != 0:
        pytest.skip("the baseline's commit is not in this clone (a shallow checkout); its gate digest cannot be recomputed")
    assert hashlib.sha256(shown.stdout).hexdigest() == baseline["gate_sha256"]


def test_the_baseline_page_reads_each_survivor_the_way_the_main_report_does(report: dict[str, Any], baseline: dict[str, Any]) -> None:
    """Was a strict expected failure while one pattern of `ACCEPTED` covered a whole section (D167)."""
    now = {m["id"]: m["outcome"] for m in report["mutants"]}
    assert any(now[s["id"]] == "refused" for s in baseline["survivors"]) and any(now[s["id"]] != "refused" for s in baseline["survivors"])
    for survivor in baseline["survivors"]:
        # `still survives` on the page means accepted_because is set; `refused` means it is not.
        assert (survivor["accepted_because"] is not None) is (now[survivor["id"]] != "refused"), survivor["id"]


def test_nothing_the_earlier_gate_refused_gets_through_now(report: dict[str, Any], baseline: dict[str, Any]) -> None:
    """On this corpus the added rules took nothing away: refused then is refused now."""
    now = {m["id"]: m["outcome"] for m in report["mutants"]}
    weaker = [m["id"] for m in baseline["mutants"] if m["family"] != "control" and m["outcome"] == "refused" and now[m["id"]] != "refused"]
    assert weaker == []


def test_the_reports_are_not_read_as_prose() -> None:
    read = set(gate.prose_files(gate.tracked_files(_ROOT)))
    for rel in (fuzz.REPORT_JSON, fuzz.REPORT_MD, _BASELINE_JSON, _BASELINE_MD, _BEFORE_JSON, _BEFORE_MD):
        assert (_ROOT / rel).is_file()
        assert rel in gate.FUZZ_REPORTS and rel not in read


def test_the_makefile_runs_the_fuzzer_and_validate_does_not() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    for target, command in (
        ("registered-boundary-fuzz", "python3 scripts/fuzz_registered_boundaries.py --write\n"),
        ("check-registered-boundary-fuzz", "python3 scripts/fuzz_registered_boundaries.py\n"),
        ("registered-boundary-fuzz-baseline", f"--out {_BASELINE_JSON}\n"),
        ("registered-boundary-fuzz-rules-1-22", f"--gate-rev {_BEFORE_REV} --out {_BEFORE_JSON}\n"),
    ):
        block = makefile.split(f"\n{target}:", 1)[1].split("\n\n", 1)[0] + "\n"
        assert command in block, target
    rules_block = makefile.split("\nregistered-boundary-fuzz-rules-1-22:", 1)[1].split("\n\n", 1)[0]
    assert f"python3 scripts/compact_json.py {_BEFORE_JSON}" in rules_block
    validate = makefile.split("\nvalidate:", 1)[1].split("\n", 1)[0]
    assert "registered-boundary-fuzz" not in validate
    assert "check-registered-boundaries" in validate


# --- D180: the second held-out lists, and the first read list's standing ---------------------------

def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(_ROOT), *args], capture_output=True, text=True, check=True).stdout


def _has_commit(rev: str) -> bool:
    return subprocess.run(["git", "-C", str(_ROOT), "cat-file", "-e", f"{rev}^{{commit}}"], capture_output=True).returncode == 0


def test_the_second_lists_are_whole_and_share_no_line_with_a_tuned_family_or_the_first_lists(report: dict[str, Any]) -> None:
    lists = heldout_lists_2
    for family, n in (("prose-heldout-2", len(lists.PROSE_HELDOUT_2)), ("read-heldout-2", len(lists.READ_HELDOUT_2))):
        assert report["families"][family]["mutants"] == n
    assert len(set(lists.PROSE_HELDOUT_2)) == len(lists.PROSE_HELDOUT_2)
    assert not set(lists.PROSE_HELDOUT_2) & set(fuzz._HELDOUT_SENTENCES)
    # Unlike D167's list, this one was not checked against the tuned family before it was committed, and some
    # of its sentences use a verb the tuned family writes. The list is not edited; the report counts them apart.
    tuned = {m["id"] for m in report["mutants"] if m["family"] == "prose"}
    shared = [t for t in lists.PROSE_HELDOUT_2 if t.startswith("{h} ") and any(i.endswith(t[len("{h}"):]) for i in tuned)]
    split = report["heldout"]["in_tuned_vocabulary"]
    assert split["prose-heldout-2"]["shared"] == len(shared) > 0
    assert split["prose-heldout"]["shared"] == 0
    for family, v in split.items():
        row = report["families"][family]
        assert v["shared"] + v["other"] == row["mutants"] and v["shared_refused"] + v["other_refused"] == row["refused"]
    assert len({what for what, _ in lists.READ_HELDOUT_2}) == len(lists.READ_HELDOUT_2)
    assert not {line for _, line in lists.READ_HELDOUT_2} & {line for _, line in fuzz._HELDOUT_READS}
    assert not {what for what, _ in lists.READ_HELDOUT_2} & {what for what, _ in fuzz._HELDOUT_READS}


def test_the_report_says_what_each_heldout_family_is_and_which_gate_the_second_lists_were_written_against(report: dict[str, Any]) -> None:
    heldout = report["heldout"]
    assert heldout["lists"] == fuzz.HELDOUT_2 and heldout["lists_sha256"] == _sha(fuzz.HELDOUT_2)
    assert set(heldout["status"]) == {"prose-heldout", "read-heldout", "prose-heldout-2", "read-heldout-2"} == set(fuzz.HELDOUT_STATUS)
    assert heldout["status"]["read-heldout"].startswith("in-sample since D180")
    assert all(heldout["status"][f].startswith("held out") for f in ("prose-heldout", "prose-heldout-2", "read-heldout-2"))
    page = (_ROOT / fuzz.REPORT_MD).read_text()
    for family, status in heldout["status"].items():
        row = report["families"][family]
        assert f"- `{family}`: {row['refused']} of {row['mutants']} refused. {status[0].upper()}{status[1:]}." in page
    for family, v in heldout["in_tuned_vocabulary"].items():
        assert f"- `{family}`, split by phrasing: {v['shared']} of its sentences" in page
        assert f"of the other {v['other']}, {v['other_refused']} are refused." in page
    same = report["gate_sha256"] == heldout["gate_sha256_at_lists_commit"]
    assert ("The gate in this report is that gate." in page) == same
    assert ("The gate in this report is not that gate" in page) != same


def test_the_second_lists_were_committed_alone_after_rule_23_and_are_unedited() -> None:
    """The order D172 had only on the author's statement. Skipped where history is shallow."""
    commit = fuzz.HELDOUT_2_COMMIT
    if not _has_commit(commit):
        pytest.skip(f"{commit[:12]} is not in this clone's history")
    assert _git("show", "--name-status", "--format=", commit).split() == ["A", fuzz.HELDOUT_2]
    at_commit = subprocess.run(["git", "-C", str(_ROOT), "show", f"{commit}:{fuzz.HELDOUT_2}"], capture_output=True, check=True).stdout
    assert at_commit == (_ROOT / fuzz.HELDOUT_2).read_bytes(), "a held-out list is not edited; a new list is a new family with a new name"
    gate_then = subprocess.run(
        ["git", "-C", str(_ROOT), "show", f"{commit}:scripts/check_registered_boundaries.py"], capture_output=True, check=True,
    ).stdout
    assert hashlib.sha256(gate_then).hexdigest() == fuzz.HELDOUT_2_GATE_SHA256
    assert b"23. **Read graph, evaluated.**" in gate_then
    # Nothing at that commit read the lists, so no committed run preceded them.
    fuzzer_then = _git("show", f"{commit}:scripts/fuzz_registered_boundaries.py")
    assert "heldout_2" not in fuzzer_then and "heldout-2" not in fuzzer_then


# D185, the tenth integration. The gate in the tree is not the gate of the lists' commit: D179 keeps rule 19's
# list per record, three records were listed under it in the merge, D182 added one line to DERIVED, and D185 one to HUB_POSTHOC_SHIPPED. None was
# made for a line of the second lists; no prose rule and no part of rule 23 changed. The digest of the gate those
# changes left, and the entry that says so:
# D188 changed it again: rule 24 (a dated record's booleans by place) and two keys of the paper-read record renamed.
# Rule 24 reads JSON records under docs/, which neither second list writes into; that entry says the same two things.
# D201, the twelfth integration, changed it again: one record (docs/PRIVACY-CLOSE-ATTACKS.json) listed under rule 19
# with its two boolean keys. Neither second list writes into that record; that entry says the same two things.
# D206 changed it again: one line in DERIVED for data/deff_interval_calibration_posthoc.json, as D182's did.
# Neither second list writes into that file; that entry says the same two things.
# D242 changed it again: rule 24 now has per-record dated boolean keys for the synthetic red-run rehearsal
# record. D243 changed only the same key table for the wave-16 red-run rehearsal. Neither second list writes
# into either record; those entries say the same two things. D283 accounts for the wave-20 admission of the
# preserved post-delete negative evidence record under rule 19; neither second list writes into that record.
# D313 accounts for the wave-23 heavyweight environment contract admission in the same way; neither second
# list writes into that record either.
# D324's vectorization-class root-cause record arrived in the wave-26 integration with its ten machine-flag
# and comparison-membership boolean keys admitted per record under rule 19, and D330 accounts for that
# admission in the same way; neither second list writes into that record, no prose rule and no part of
# rule 23 changed, and no line of the lists was a reason for the admission.
_GATE_SINCE_THE_SECOND_LISTS = ("a6df745ad7a365e89e066cebfa238b1984df907b24cd4f82fffe857902768644", "D330")
# list writes into that record either.
_GATE_SINCE_THE_SECOND_LISTS = ("332de56d00dedc3c462585087f8d60bc33310c59e7bfe9b561fd1b7f0bcc016b", "D313")


def test_the_gate_is_the_one_the_second_lists_were_written_against_or_an_entry_says_what_changed_it(report: dict[str, Any]) -> None:
    """Fails on any later change to the gate. That is the point: the entry that changes it says whether a
    line of the lists was the reason, moves that family's line in `HELDOUT_STATUS` if so, and updates this test."""
    digest, entry = _GATE_SINCE_THE_SECOND_LISTS
    assert digest != fuzz.HELDOUT_2_GATE_SHA256
    assert _sha("scripts/check_registered_boundaries.py") == digest
    assert report["gate_sha256"] == digest != report["heldout"]["gate_sha256_at_lists_commit"]
    assert "The gate in this report is not that gate" in (_ROOT / fuzz.REPORT_MD).read_text()
    decisions = (_ROOT / "docs" / "DECISIONS.md").read_text()
    said = decisions[decisions.index(f"\n## {entry} "):]
    assert "No line of the second held-out lists, and no outcome of either held-out family, was a reason" in said
    assert "no prose rule and no part of rule 23 changed" in said


# D201: the second is of the same kind. docs/PRIVACY-CLOSE-ATTACKS.json and its two boolean keys arrived in the
# twelfth wave; the record pins no place (rule 24 has no entry for it), so its control adds a boolean under a
# listed key, and the earlier gate's single list has neither the record nor the key. D242 and D243 are the two
# synthetic red-run rehearsal records of the sixteenth and seventeenth waves. Each admission is accounted here by
# record, key and decision entry: a future control the earlier gate refuses is not merged into this table silently,
# and a difference outside the table fails the comparison below with the control id visible.
_CONTROL_ADMISSIONS_AFTER_RULES_1_22: dict[str, dict[str, str]] = {
    "control:docs/PRIVACY-ABSENCE.json:added.absence_behind_after_merge_refused_where_required": {
        "record": "docs/PRIVACY-ABSENCE.json",
        "key": "absence_behind_after_merge_refused_where_required",
        "decision": "D185",
        "why": "the privacy-absence schema /2 merge-history controls were admitted per record",
    },
    "control:docs/PRIVACY-CLOSE-ATTACKS.json:added.helpers_are_the_bases_bytes": {
        "record": "docs/PRIVACY-CLOSE-ATTACKS.json",
        "key": "helpers_are_the_bases_bytes",
        "decision": "D201",
        "why": "the close-attack scratch record and its two observation keys were admitted per record",
    },
    "control:docs/RED-RUN-47548913490-EVIDENCE-REHEARSAL.json:added.a contradictory same attempt is detected": {
        "record": "docs/RED-RUN-47548913490-EVIDENCE-REHEARSAL.json",
        "key": "a contradictory same attempt is detected",
        "decision": "D242",
        "why": "the synthetic wave-15 red-run rehearsal record was admitted as dated scratch evidence",
    },
    "control:docs/W16-RED-RUNS-EVIDENCE-REHEARSAL.json:added.close_judgement_refuses_every_red_head": {
        "record": "docs/W16-RED-RUNS-EVIDENCE-REHEARSAL.json",
        "key": "close_judgement_refuses_every_red_head",
        "decision": "D243",
        "why": "the synthetic wave-16 red-runs rehearsal record was admitted as dated scratch evidence",
    },
}
_CONTROLS_THE_EARLIER_GATE_REFUSES = tuple(sorted(_CONTROL_ADMISSIONS_AFTER_RULES_1_22))


def _decision_section(decisions: str, number: str) -> str:
    start = decisions.index(f"\n## {number} ")
    end = decisions.find("\n## D", start + 1)
    return decisions[start:] if end == -1 else decisions[start:end]


def _control_accounting_problems(
    differing: list[tuple[dict[str, Any], dict[str, Any]]], admissions: dict[str, dict[str, str]]
) -> list[str]:
    """How the control accounting fails, with no differing control folded away or renamed.

    `differing` is the unfiltered list of control rows whose whole row differs between the rules-1-22
    report and the current report. A row absent from the admissions table is named; a stale table entry
    is named; and a row whose direction is not refused-then/passed-now is named separately. The test
    below fails on the first problem list rather than comparing a filtered subset.
    """
    ids = {str(before["id"]) for before, _now in differing}
    problems = [f"differing control has no admission account: {mutant_id}" for mutant_id in sorted(ids - set(admissions))]
    problems += [f"admission account names no differing control: {mutant_id}" for mutant_id in sorted(set(admissions) - ids)]
    for before, now in differing:
        mutant_id = str(before["id"])
        if (before["outcome"], now["outcome"]) != ("refused", "passed"):
            problems.append(
                f"control {mutant_id} moves {before['outcome']} -> {now['outcome']}, not refused -> passed"
            )
    return problems


def test_control_accounting_names_missing_stale_and_wrongly_directed_controls() -> None:
    """Regression control for the pin itself: a future admitted control cannot be hidden by filtering."""
    admissions = {"control:docs/X.json:added.ok": {"record": "docs/X.json", "key": "ok", "decision": "D000", "why": "made up"}}
    differing = [
        ({"id": "control:docs/X.json:added.ok", "outcome": "refused"}, {"id": "control:docs/X.json:added.ok", "outcome": "report_only"}),
        ({"id": "control:docs/Y.json:added.new", "outcome": "refused"}, {"id": "control:docs/Y.json:added.new", "outcome": "passed"}),
    ]
    assert _control_accounting_problems(differing, admissions) == [
        "differing control has no admission account: control:docs/Y.json:added.new",
        "control control:docs/X.json:added.ok moves refused -> report_only, not refused -> passed",
    ]
    differing.pop(1)
    assert _control_accounting_problems(differing, admissions) == [
        "control control:docs/X.json:added.ok moves refused -> report_only, not refused -> passed",
    ]
    differing[0] = (
        {"id": "control:docs/X.json:added.ok", "outcome": "refused"},
        {"id": "control:docs/X.json:added.ok", "outcome": "passed"},
    )
    assert _control_accounting_problems(differing, admissions) == []
    assert _control_accounting_problems([], admissions) == [
        "admission account names no differing control: control:docs/X.json:added.ok",
    ]


def test_the_first_read_list_is_counted_under_the_gate_it_was_held_out_against() -> None:
    before = compact_json.load_with_standing(_ROOT / _BEFORE_JSON)
    now = json.loads((_ROOT / fuzz.REPORT_JSON).read_text())
    assert before["gate_rev"] == _BEFORE_REV
    assert [m["id"] for m in before["mutants"]] == [m["id"] for m in now["mutants"]]
    assert before["fuzzer_sha256"] == now["fuzzer_sha256"], _RERUN.replace("-baseline", "-rules-1-22")
    assert (_ROOT / _BEFORE_MD).read_text() == fuzz.render_md(before, f"Registered boundary: the gate at {_BEFORE_REV[:12]} under today's mutants")
    if _has_commit(_BEFORE_REV):
        gate_then = subprocess.run(
            ["git", "-C", str(_ROOT), "show", f"{_BEFORE_REV}:scripts/check_registered_boundaries.py"], capture_output=True, check=True,
        ).stdout
        assert hashlib.sha256(gate_then).hexdigest() == before["gate_sha256"]
        assert b"23. **Read graph" not in gate_then
    # Rule 23 changed no prose rule: both prose lists come out the same under either gate.
    for family in ("prose-heldout", "prose-heldout-2", "prose"):
        assert [m for m in before["mutants"] if m["family"] == family] == [m for m in now["mutants"] if m["family"] == family], family
    # The other controls are exactly the admissions table above. Each adds or turns over a boolean its own
    # record's current list allows, under a key or record added after the earlier gate was committed:
    # the privacy-absence key in the tenth wave (D185), the privacy-close-attacks record whose control
    # stopped adding a finding under D188, and the synthetic red-run rehearsal records admitted in D242
    # and D243. The earlier gate's single list has none of those keys and refuses each control. Nothing
    # is filtered out of `differ`: a new admitted control appears here as an extra id until it is openly
    # accounted in the table.
    controls_before = [m for m in before["mutants"] if m["family"] == "control"]
    controls_now = [m for m in now["mutants"] if m["family"] == "control"]
    differing = [pair for pair in zip(controls_before, controls_now, strict=True) if pair[0] != pair[1]]
    differ = [b["id"] for b, _n in differing]
    assert differ == sorted(_CONTROLS_THE_EARLIER_GATE_REFUSES)
    assert differ == [m["id"] for m in controls_before if m["outcome"] == "refused"]
    assert _control_accounting_problems(differing, _CONTROL_ADMISSIONS_AFTER_RULES_1_22) == []
    # No leak the earlier gate refused gets through this one. (The control above is not a leak: a control is
    # a change the gate should let through.)
    refused_before = {m["id"] for m in before["mutants"] if m["outcome"] == "refused" and m["family"] != "control"}
    assert refused_before <= {m["id"] for m in now["mutants"] if m["outcome"] == "refused"}
    assert now["n_controls_refused"] == 0


def test_every_differing_control_admission_is_openly_accounted_to_a_decision() -> None:
    """The pin is a table of admissions, not four opaque strings.

    When a future dated-record admission makes another control differ under the rules-1-22 gate, this
    test requires the table entry added for it to name the record, the admitted key the control exercises,
    the decision entry, and why that admission exists. The entry itself must name the record and carry the
    standing held-out-list disclaimer; otherwise a gate relaxation could be accounted here without the
    provenance the boundary rules require.
    """
    decisions = (_ROOT / "docs" / "DECISIONS.md").read_text()
    for mutant_id, admission in _CONTROL_ADMISSIONS_AFTER_RULES_1_22.items():
        assert set(admission) == {"record", "key", "decision", "why"}
        record, key, decision = admission["record"], admission["key"], admission["decision"]
        assert mutant_id.startswith(f"control:{record}:") and key in mutant_id
        assert gate.dated_boolean_admitted(record, key), (record, key)
        assert admission["why"] and decision.startswith("D") and decision[1:].isdigit()
        section = _decision_section(decisions, decision)
        assert record.removesuffix(".json") in section, (decision, record)
        assert "No line of the second held-out lists, and no outcome of either held-out family, was a reason" in section
        assert "no prose rule and no part of rule 23 changed" in section


def test_every_dated_record_with_admitted_booleans_has_one_passing_control_in_the_corpus(report: dict[str, Any]) -> None:
    """Future-record regression coverage: the corpus cannot gain an admitted dated record with no control.

    The fuzzer deliberately writes one benign control for each dated record that has a rule-19 key list.
    This test counts those records from the gate and the work tree rather than pinning today's fifteen,
    so a newly admitted record is expected automatically. The committed report must carry exactly one
    passing control for each, and the control must exercise a key the gate currently admits for that record.
    """
    tracked = gate.tracked_files(_ROOT)
    expected_records = sorted(
        rel for rel in fuzz._dated_records(tracked) if gate.DATED_BOOLEANS.get(rel) and (_ROOT / rel).is_file()
    )
    generated = [
        m for m in fuzz.generate(gate, _ROOT, tracked, report["seed"])
        if m.family == "control" and m.control and m.id.startswith("control:docs/") and m.id.split(":", 2)[1].endswith(".json")
    ]
    rows = {m["id"]: m for m in report["mutants"] if m["family"] == "control"}
    assert sorted({m.id.split(":", 2)[1] for m in generated}) == expected_records
    for rel in expected_records:
        mine = [m for m in generated if m.id.split(":", 2)[1] == rel]
        assert len(mine) == 1, rel
        mutant = mine[0]
        assert mutant.id in rows, f"{rel}: generated control is absent from the committed report; {_RERUN}"
        assert rows[mutant.id]["outcome"] == "passed"
        found = re.search(r"boolean `(.+?)`", mutant.what)
        assert found is not None, mutant.what
        key = found.group(1).rpartition(".")[2]
        assert key in gate.DATED_BOOLEANS[rel], (rel, key)



# --- D188: rule 24's family, and the entry the second lists' file names -----------------------------


def test_every_misplaced_key_of_a_pinned_record_is_refused_and_its_control_stands_at_a_listed_place(report: dict[str, Any]) -> None:
    mine = [m for m in report["mutants"] if m["family"] == "dated-misplaced"]
    pinned = gate.DATED_BOOLEAN_POSITIONS
    assert {m["id"] for m in mine} == {
        f"dated-misplaced:{rel}:{path}" for rel, keys in pinned.items() for key in keys for path in (key, f"{fuzz._DATED_PARENT}.{key}")
    }
    assert mine and all(m["outcome"] == "refused" for m in mine)
    assert not any(fuzz.accepted(m["id"]) for m in mine)
    for rel, keys in pinned.items():
        (control,) = [m for m in report["mutants"] if m["family"] == "control" and m["id"].startswith(f"control:{rel}:")]
        path = control["id"].removeprefix(f"control:{rel}:")
        key = path.rpartition(".")[2]
        assert key in keys and re.sub(r"\.\d+(?=\.)", "[]", path) in keys[key] and control["outcome"] == "passed"
        assert isinstance(fuzz._at(json.loads((_ROOT / rel).read_text()), path.rpartition(".")[0])[key], bool)  # it turns one over


def test_the_earlier_gates_do_not_have_rule_24() -> None:
    """The dated comparisons, read. The gate before rule 19 passes every misplaced key. The gate with one
    list for all records refuses them, as it refuses this record's control: its list has none of the
    record's keys, so the refusal is for the key and says nothing of the place."""
    baseline = json.loads((_ROOT / _BASELINE_JSON).read_text())
    before = compact_json.load_with_standing(_ROOT / _BEFORE_JSON)
    if _has_commit(_BEFORE_REV):
        assert "DATED_BOOLEAN_POSITIONS" not in _git("show", f"{_BEFORE_REV}:scripts/check_registered_boundaries.py")
    for earlier, outcome in ((baseline, "passed"), (before, "refused")):
        mine = [m for m in earlier["mutants"] if m["family"] == "dated-misplaced"]
        assert mine and all(m["outcome"] == outcome for m in mine)


def test_the_second_lists_file_still_names_the_number_its_entry_had_and_the_report_says_which_entry_is_meant(report: dict[str, Any]) -> None:
    """The tenth verifier's nonblocking 7. The file is held out and is not edited (the test above compares
    it with its commit), so its first line says D178 for the entry the tenth integration numbered D180.
    The fuzzer names the entry, the report prints both, and the decisions file bears each number out."""
    assert fuzz.HELDOUT_2_DECISION == "D180" and fuzz.heldout_2_docstring_decision() == "D178"
    heldout = report["heldout"]
    assert (heldout["decision"], heldout["lists_docstring_says"]) == ("D180", "D178")
    page = (_ROOT / fuzz.REPORT_MD).read_text()
    assert "The lists' entry is D180. The first line of their file says D178: the number the entry had" in page
    decisions = (_ROOT / "docs" / "DECISIONS.md").read_text()
    d180 = decisions[decisions.index("\n## D180 "):decisions.index("\n## D181 ")]
    d178 = decisions[decisions.index("\n## D178 "):decisions.index("\n## D179 ")]
    assert "a second pair of held-out lists" in d180.splitlines()[1] and fuzz.HELDOUT_2 in d180 and fuzz.HELDOUT_2_COMMIT[:7] in d180
    assert "held-out" not in d178 and fuzz.HELDOUT_2 not in d178
    d185 = decisions[decisions.index("\n## D185 "):]
    assert "its docstring therefore still says D178 where the entry is D180" in d185
    # every other place in the tree that names the lists' entry names D180
    for rel in ("scripts/fuzz_registered_boundaries.py", "scripts/check_registered_boundaries.py", "scripts/snapshot_claims.py"):
        text = (_ROOT / rel).read_text()
        assert "D180" in text, rel
        assert "D178" not in text, rel
