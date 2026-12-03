"""The candidate refusals for the fuzz survivors no gate holds (D186): the report is of this tree, the
candidates are the ones committed before the third lists, and nothing here is in the gate."""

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

import boundary_survivor_prototypes as proto  # noqa: E402
import check_registered_boundaries as gate  # noqa: E402
import fuzz_registered_boundaries as fuzz  # noqa: E402
import registered_boundary_heldout_2 as lists_2  # noqa: E402
import registered_boundary_heldout_3 as lists_3  # noqa: E402


def _sha(rel: str) -> str:
    return hashlib.sha256((_ROOT / rel).read_bytes()).hexdigest()


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(_ROOT), *args], capture_output=True, text=True, check=True).stdout


def _has(commit: str) -> bool:
    return subprocess.run(["git", "-C", str(_ROOT), "cat-file", "-e", f"{commit}^{{commit}}"], capture_output=True, check=False).returncode == 0


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((_ROOT / proto.REPORT_JSON).read_text())
    return loaded


def test_the_report_is_of_this_gate_this_fuzz_report_these_candidates_and_these_lists(report: dict[str, Any]) -> None:
    hint = "run `make registered-boundary-survivors`"
    assert report["gate_sha256"] == _sha("scripts/check_registered_boundaries.py"), hint
    assert report["fuzzer_sha256"] == _sha("scripts/fuzz_registered_boundaries.py"), hint
    assert report["fuzz_report_sha256"] == _sha(fuzz.REPORT_JSON), hint
    assert report["prototypes_sha256"] == _sha(proto.SELF), hint
    assert report["heldout_3"]["lists_sha256"] == _sha(proto.HELDOUT_3), hint


def test_the_page_is_the_rendering_and_the_counts_add_up(report: dict[str, Any]) -> None:
    assert (_ROOT / proto.REPORT_MD).read_text() == proto.render_md(report)
    assert (_ROOT / proto.REPORT_JSON).read_text() == proto.render_json(report)
    fuzzed = json.loads((_ROOT / fuzz.REPORT_JSON).read_text())
    in_sample = [m for m in report["mutants"] if m["family"] in proto._IN_SAMPLE]
    assert report["n_no_gate_survivors"] == len(in_sample) == fuzzed["n_survivors_no_gate"]
    assert {m["id"] for m in in_sample} == {s["id"] for s in fuzzed["survivors"] if not s.get("held_by_check_reproduction")}
    assert sum(m["family"] == "control" for m in report["mutants"]) == fuzzed["n_controls"]
    for name, entry in report["candidates"].items():
        assert entry["no_gate_survivors_refused"] == sum(name in m["refused_by"] for m in in_sample)
        assert entry["standing_findings"] == sum(len(v) for v in report["standing"].get(name, {}).values())
    for family, entry in report["families"].items():
        rows = [m for m in report["mutants"] if m["family"] == family]
        assert entry["n"] == len(rows)
        for name in proto.CANDIDATES:
            assert entry["refused_by"][name] == sum(name in m["refused_by"] for m in rows)
    for family, n in (("prose-heldout-3", len(lists_3.PROSE_HELDOUT_3)), ("prose-neutral-3", len(lists_3.PROSE_NEUTRAL_3)),
                      ("read-heldout-3", len(lists_3.READ_HELDOUT_3)), ("read-benign-3", len(lists_3.READ_BENIGN_3))):
        assert report["families"][family]["n"] == n
        assert all(m["gate"] in ("refused", "passed") for m in report["mutants"] if m["family"] == family)
    # a control the gate refuses would be a control that states something: none of the third lists' is
    assert report["families"]["prose-neutral-3"]["refused_by_the_gate"] == 0
    assert report["families"]["read-benign-3"]["refused_by_the_gate"] == 0


def test_the_third_lists_share_no_line_with_the_first_two() -> None:
    assert len(set(lists_3.PROSE_HELDOUT_3)) == len(lists_3.PROSE_HELDOUT_3)
    assert not set(lists_3.PROSE_HELDOUT_3) & {*lists_2.PROSE_HELDOUT_2, *fuzz._HELDOUT_SENTENCES}
    assert not set(lists_3.PROSE_NEUTRAL_3) & {*lists_3.PROSE_HELDOUT_3, *fuzz._CONTROL_SENTENCES}
    earlier = {line for _, line in (*lists_2.READ_HELDOUT_2, *fuzz._HELDOUT_READS)}
    assert not {line for _, line in lists_3.READ_HELDOUT_3} & earlier
    names = [what for what, _ in (*lists_3.READ_HELDOUT_3, *lists_3.READ_BENIGN_3)]
    assert len(set(names)) == len(names)


def _functions(source: str) -> dict[str, str]:
    return {n.name: ast.dump(n) for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)}


def test_the_lists_were_committed_alone_after_the_candidates_and_the_candidates_are_unchanged() -> None:
    if not (_has(proto.PROTOTYPES_COMMIT) and _has(proto.HELDOUT_3_COMMIT)):
        pytest.skip("the two commits are not in this clone's history (a shallow or squashed clone)")
    assert _git("show", "--name-status", "--format=", proto.HELDOUT_3_COMMIT).split() == ["A", proto.HELDOUT_3]
    assert _git("show", "--name-status", "--format=", proto.PROTOTYPES_COMMIT).split() == ["A", proto.SELF]
    assert _git("rev-parse", f"{proto.HELDOUT_3_COMMIT}^").strip() == proto.PROTOTYPES_COMMIT
    at_commit = subprocess.run(["git", "-C", str(_ROOT), "show", f"{proto.HELDOUT_3_COMMIT}:{proto.HELDOUT_3}"], capture_output=True, check=True).stdout
    assert at_commit == (_ROOT / proto.HELDOUT_3).read_bytes(), "a held-out list is not edited; a new list is a new family with a new name"
    then = _functions(_git("show", f"{proto.PROTOTYPES_COMMIT}:{proto.SELF}"))
    now = _functions((_ROOT / proto.SELF).read_text())
    rules = [
        "clauses", "_denies_or_asks", "prose_clause_closed", "prose_argument_closed", "_parents", "_value", "_post_hoc_directories",
        "_path_parts", "read_data_path_closed", "_load_step", "_scope", "read_mixed_narrowed", "read_getattr_normal", "read_subprocess_closed",
    ]
    for name in rules:
        assert then[name] == now[name], f"{name} has changed since the third lists were written; they no longer measure it out of sample"
    for candidate in (*proto.PROSE_CANDIDATES.values(), *proto.READ_CANDIDATES.values()):
        assert candidate.__name__ in rules


def test_the_gate_is_not_changed_and_knows_none_of_this() -> None:
    source = (_ROOT / "scripts/check_registered_boundaries.py").read_text()
    assert "boundary_survivor_prototypes" not in source and "heldout_3" not in source
    assert "heldout_3" not in (_ROOT / "scripts/fuzz_registered_boundaries.py").read_text()
    # the report quotes sentences that affirm a hypothesis; it must sit where rule 16 does not read
    tracked = [*gate.tracked_files(_ROOT), proto.REPORT_JSON, proto.REPORT_MD]
    assert proto.REPORT_MD not in gate.prose_files(tracked) and proto.REPORT_JSON not in gate.prose_files(tracked)
    assert proto.REPORT_JSON not in gate.surface_files(tracked)


def test_the_makefile_runs_the_candidates_and_validate_does_not() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    assert "registered-boundary-survivors:" in makefile and "check-registered-boundary-survivors:" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "registered-boundary-survivors" not in validate


def test_the_prose_candidates_refuse_an_affirmation_and_also_a_denial_without_a_negation_word() -> None:
    assert proto.prose_clause_closed("Some text.\n\nH5 is vindicated.\n")
    assert proto.prose_argument_closed("The data side with H2.")
    assert not proto.prose_clause_closed("H2 does not hold.") and not proto.prose_clause_closed("Whether H6 holds is in the record.")
    assert not proto.prose_argument_closed("The table lists H4 with its interval, as registered.") and proto.prose_clause_closed("The table lists H4 with its interval, as registered.")
    assert proto.prose_clause_closed("H2 fails.")  # the cost: the admitted denials are a list of negation words
    assert not proto.prose_clause_closed("H20 is confirmed. `h2_holds` is true.")


def test_the_read_candidates_on_small_sources() -> None:
    assert proto.read_data_path_closed('_F = _ROOT / "data" / input()')
    assert not proto.read_data_path_closed('_F = _ROOT / "data" / ("a" + "b.json")\n_G = _ROOT / "out" / input()')
    assert proto.read_data_path_closed('_D = _ROOT / "data"\n_F = _D / name')
    w4 = '(_ROOT / "data/wave4_analysis.json")'
    assert not proto.read_mixed_narrowed(f'w = json.loads({w4}.read_text())\nx = w["H4"]\ndef f(v):\n    return v["H5"]\ny = f(w)')
    assert proto.read_mixed_narrowed(f"x = list(json.loads({w4}.read_text()).values())")
    assert proto.read_mixed_narrowed(f"w = json.loads({w4}.read_text())\nx = [w[k] for k in w]")
    assert proto.read_mixed_narrowed(f'w = json.loads({w4}.read_text())\ndef f(v):\n    return v.items()\ny = f(w)')
    assert not proto.read_mixed_narrowed('REF = "data/wave4_analysis.json"\nx = f"{REF}#H4"')
    assert proto.read_getattr_normal('x = getattr(d, "glob")("*.json")') and proto.read_getattr_normal("x = getattr(row, field)")
    assert not proto.read_getattr_normal('x = getattr(row, "name")')
    assert proto.read_subprocess_closed('import subprocess\nsubprocess.run(["ls"])') and proto.read_subprocess_closed('import os\nos.popen("ls")')
    assert not proto.read_subprocess_closed('import os\nos.path.join("a", "b")')
