"""Tests for `scripts/deff_interval_freshness.py`: is D206's artifact backed by a run of this tree."""

from __future__ import annotations

import ast
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import deff_interval_freshness as fresh  # noqa: E402

_CELL_IN_MAKE_TEST = "S10k-U/hand_ge1/factory"  # tests/test_deff_interval_calibration_posthoc.py rebuilds it


# --- a small tree with the same shape ---------------------------------------------------------

_FILES: dict[str, str] = {
    fresh.GENERATOR: (
        "import json\nimport sys\nimport helper\nfrom pkg.sub import thing\nfrom pkg import other\n\n"
        "def late():\n    import lazy\n    return lazy\n"
    ),
    "scripts/helper.py": "import numpy\nVALUE = 1\n",
    "scripts/lazy.py": "VALUE = 2\n",
    "scripts/unrelated.py": "VALUE = 3\n",
    "src/pkg/__init__.py": "",
    "src/pkg/sub/__init__.py": "from .inner import deep\nfrom .. import sibling\n",
    "src/pkg/sub/inner.py": "deep = 1\n",
    "src/pkg/sub/thing.py": "x = 1\n",
    "src/pkg/sibling.py": "y = 1\n",
    "src/pkg/other.py": "z = 1\n",
    "src/pkg/never.py": "w = 1\n",
    "data/in_a.json": "{}\n",
    "data/in_b.jsonl": "{}\n",
}
_CLOSURE = sorted(set(_FILES) - {"scripts/unrelated.py", "src/pkg/never.py", "data/in_a.json", "data/in_b.jsonl"})


def _payload() -> dict[str, Any]:
    return {
        "status": "post_hoc",
        "reads": ["data/in_a.json", "data/in_b.jsonl"],
        "replicates": 4, "inner_resamples": 9, "observed_resamples": 19, "seed": 7,
        "arms": {"A": {"t": {"worker": {"n": 1}, "factory": {"n": 2}}}, "B": {"t": {"worker": {"n": 3}}}},
        "benign_control": {"n": 4},
        "summary": {"n": 5},
    }


def _render(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2) + "\n"


def _fake_generator(payload: dict[str, Any]) -> SimpleNamespace:
    """Stands in for the generator's module: `build` calls its parts by name, as the real one does."""
    cal = SimpleNamespace()
    cal.build_cell = lambda arm, task, level: payload["arms"][arm][task][level]
    cal.benign_control = lambda: payload["benign_control"]
    cal.summarise = lambda: payload["summary"]

    def build() -> dict[str, Any]:
        out = {k: v for k, v in payload.items() if k not in ("arms", "benign_control", "summary")}
        out["arms"] = {
            arm: {task: {level: cal.build_cell(arm, task, level) for level in levels} for task, levels in tasks.items()}
            for arm, tasks in payload["arms"].items()
        }
        out["benign_control"] = cal.benign_control()
        out["summary"] = cal.summarise()
        return out

    cal.build = build
    cal.render = _render
    return cal


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A tree whose artifact and receipt were written by `regenerate`, with a stand-in generator."""
    for rel, text in _FILES.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    (tmp_path / fresh.ARTIFACT).write_text(_render(_payload()))
    monkeypatch.setattr(fresh, "_generator", lambda: _fake_generator(_payload()))
    monkeypatch.setattr(fresh, "_loaded_repository_files", lambda root: [fresh.GENERATOR, "scripts/helper.py"])
    assert fresh.regenerate(tmp_path) == 0
    return tmp_path


# --- what the generator imports ---------------------------------------------------------------


def test_import_closure_follows_every_import_statement_and_nothing_else(tree: Path) -> None:
    # A plain import, a submodule, a name that is a module, a relative import in a package, the
    # packages on the way, and an import inside a function; not a file nothing imports, not numpy.
    assert fresh.import_closure(tree) == _CLOSURE


def test_real_closure_holds_what_one_run_loads() -> None:
    closure = fresh.import_closure(_ROOT)
    for rel in (
        fresh.GENERATOR, "scripts/deff_jackknife_coverage_posthoc.py", "scripts/cluster_posthoc.py",
        "scripts/h2_design_effect.py", "src/vernier/__init__.py", "src/vernier/estimation/bootstrap.py",
    ):
        assert rel in closure
    assert all((_ROOT / rel).is_file() for rel in closure)
    assert "scripts/deff_interval_freshness.py" not in closure  # the gate is not part of what it holds
    receipt = json.loads((_ROOT / fresh.RECEIPT).read_text())
    # The run that wrote the receipt loaded no file of the repository outside the list.
    assert receipt["cost"]["n_repository_files_loaded"] <= receipt["cost"]["n_repository_files_named_by_imports"] == len(closure)


# --- the gate on the small tree ---------------------------------------------------------------


def test_fresh_tree_passes_and_says_nothing_was_simulated(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert fresh.check(tree) == 0
    out = capsys.readouterr().out
    assert "nothing was simulated here" in out and f"{len(_CLOSURE)} source files, 2 inputs and 6 parts" in out


def _edit(rel: str, old: str, new: str) -> Callable[[Path], None]:
    def apply(root: Path) -> None:
        text = (root / rel).read_text()
        assert old in text
        (root / rel).write_text(text.replace(old, new, 1))

    return apply


def _artifact(change: Callable[[dict[str, Any]], None], indent: int = 2) -> Callable[[Path], None]:
    def apply(root: Path) -> None:
        payload = json.loads((root / fresh.ARTIFACT).read_text())
        change(payload)
        (root / fresh.ARTIFACT).write_text(json.dumps(payload, indent=indent) + "\n")

    return apply


def _receipt(change: Callable[[dict[str, Any]], None]) -> Callable[[Path], None]:
    def apply(root: Path) -> None:
        receipt = json.loads((root / fresh.RECEIPT).read_text())
        change(receipt)
        (root / fresh.RECEIPT).write_text(json.dumps(receipt, indent=2) + "\n")

    return apply


_STALE: list[tuple[str, Callable[[Path], None], str]] = [
    ("generator edited", _edit(fresh.GENERATOR, "import sys\n", "import sys  # a comment\n"), f"{fresh.GENERATOR}: changed since"),
    ("module it imports edited", _edit("scripts/helper.py", "VALUE = 1", "VALUE = 2"), "scripts/helper.py: changed since"),
    ("module imported two packages down edited", _edit("src/pkg/sub/inner.py", "deep = 1", "deep = 2"), "src/pkg/sub/inner.py: changed since"),
    ("module imported inside a function edited", _edit("scripts/lazy.py", "VALUE = 2", "VALUE = 5"), "scripts/lazy.py: changed since"),
    ("a new import", _edit(fresh.GENERATOR, "import helper\n", "import helper\nimport unrelated\n"), "scripts/unrelated.py: imported by the generator now"),
    ("an import removed", _edit(fresh.GENERATOR, "from pkg import other\n", ""), "src/pkg/other.py: imported by the generator when"),
    ("an input edited", _edit("data/in_a.json", "{}", '{"a": 1}'), "data/in_a.json: changed since"),
    ("an input removed", lambda root: (root / "data/in_b.jsonl").unlink(), "data/in_b.jsonl: changed since"),
    ("one cell edited", _artifact(lambda p: p["arms"]["A"]["t"]["factory"].update(n=9)), "differs in: A/t/factory)"),
    ("the summary edited", _artifact(lambda p: p["summary"].update(n=6)), "differs in: summary)"),
    ("the control edited", _artifact(lambda p: p["benign_control"].update(n=0)), "differs in: benign_control)"),
    ("the label edited", _artifact(lambda p: p.update(status="registered")), "differs in: header)"),
    ("a cell dropped", _artifact(lambda p: p["arms"]["B"]["t"].pop("worker")), "differs in: B/t/worker)"),
    ("another input named", _artifact(lambda p: p["reads"].append("data/other.json")), "data/other.json: read by the generator now"),
    ("the sizes edited", _artifact(lambda p: p.update(replicates=400)), "sizes or seed"),
    ("the artifact reformatted", _artifact(lambda p: None, indent=1), "its bytes only"),
    ("the receipt of another schema", _receipt(lambda r: r.update(schema=0)), "not a receipt this script wrote"),
    ("the receipt without a fingerprint", _receipt(lambda r: r.pop("fingerprint")), "not a receipt this script wrote"),
    ("the receipt's hash of a source edited", _receipt(lambda r: r["fingerprint"]["code"].update({"scripts/helper.py": "0" * 64})), "scripts/helper.py: changed since"),
    ("the receipt for another generator", _receipt(lambda r: r["fingerprint"].update(generator="scripts/other.py")), "the receipt is for 'scripts/other.py'"),
    ("the receipt removed", lambda root: (root / fresh.RECEIPT).unlink(), "is missing; no full run"),
]


@pytest.mark.parametrize(("change", "wanted"), [(c, w) for _, c, w in _STALE], ids=[name for name, _, _ in _STALE])
def test_every_way_the_evidence_goes_stale_fails_the_gate(
    tree: Path, capsys: pytest.CaptureFixture[str], change: Callable[[Path], None], wanted: str
) -> None:
    change(tree)
    capsys.readouterr()
    assert fresh.check(tree) == 1
    out = capsys.readouterr().out
    assert wanted in out
    assert "make deff-interval-calibration" in out  # the way back is the full run, and it is named


def test_a_file_nothing_imports_or_reads_does_not_fail_the_gate(tree: Path) -> None:
    (tree / "scripts/unrelated.py").write_text("VALUE = 4\n")
    (tree / "src/pkg/never.py").write_text("w = 2\n")
    (tree / "data/elsewhere.json").write_text("{}\n")
    assert fresh.check(tree) == 0


def test_a_stale_tree_is_cleared_by_the_full_run_and_by_nothing_cheaper(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _edit("scripts/helper.py", "VALUE = 1", "VALUE = 2")(tree)
    assert fresh.check(tree) == 1
    # No mode but `--regenerate` writes: the three others leave the tree's bytes alone.
    before = {p: p.read_bytes() for p in tree.rglob("*") if p.is_file()}
    assert fresh.full_check(tree) == 1
    assert {p: p.read_bytes() for p in tree.rglob("*") if p.is_file()} == before
    assert fresh.regenerate(tree) == 0
    assert "unchanged" in capsys.readouterr().out
    assert fresh.check(tree) == 0
    receipt = json.loads((tree / fresh.RECEIPT).read_text())
    assert receipt["run"]["artifact_bytes_equal_the_committed_file_before_the_run"] == "yes"


def test_regenerate_writes_what_the_run_built_and_says_when_the_file_moved(
    tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    moved = _payload()
    moved["arms"]["A"]["t"]["worker"]["n"] = 100
    monkeypatch.setattr(fresh, "_generator", lambda: _fake_generator(moved))
    capsys.readouterr()
    assert fresh.full_check(tree) == 1  # the committed file is not what a run writes
    assert "is not what a full run writes here" in capsys.readouterr().out
    assert fresh.regenerate(tree) == 0
    assert "CHANGED" in capsys.readouterr().out
    assert json.loads((tree / fresh.ARTIFACT).read_text()) == moved
    receipt = json.loads((tree / fresh.RECEIPT).read_text())
    assert receipt["run"]["artifact_bytes_equal_the_committed_file_before_the_run"] == "no"
    assert fresh.check(tree) == 0


def test_full_run_times_every_part_and_restores_the_generator(tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cal = _fake_generator(_payload())
    parts = (cal.build_cell, cal.benign_control, cal.summarise)
    monkeypatch.setattr(fresh, "_generator", lambda: cal)
    text, measured = fresh.full_run(tree)
    assert text == _render(_payload())  # timing changes nothing the generator writes
    assert (cal.build_cell, cal.benign_control, cal.summarise) == parts
    cost = measured["cost"]
    assert set(cost["parts"]) == {"A/t/worker", "A/t/factory", "B/t/worker", "benign_control", "summary"}
    assert cost["n_cells"] == 3 and cost["cheapest_cell"] in cost["parts"] and cost["dearest_cell"] in cost["parts"]
    assert set(cost["thread_limit_variables"]) == set(fresh.THREAD_VARIABLES)


def test_no_receipt_for_a_run_that_loaded_a_file_the_imports_do_not_name(tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fresh, "_loaded_repository_files", lambda root: [fresh.GENERATOR, "scripts/unrelated.py"])
    before = (tree / fresh.RECEIPT).read_bytes()
    with pytest.raises(SystemExit, match=r"would not cover them: scripts/unrelated\.py"):
        fresh.regenerate(tree)
    assert (tree / fresh.RECEIPT).read_bytes() == before


def test_the_receipt_is_written_in_one_place_after_a_full_run() -> None:
    tree = ast.parse((_ROOT / "scripts" / "deff_interval_freshness.py").read_text())
    writers = [
        function.name
        for function in ast.walk(tree)
        if isinstance(function, ast.FunctionDef)
        for node in ast.walk(function)
        if isinstance(node, ast.Attribute) and node.attr in ("write_text", "write_bytes", "open")
    ]
    assert sorted(set(writers)) == ["regenerate"]
    regenerate = next(f for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and f.name == "regenerate")
    first = regenerate.body[0]
    assert isinstance(first, ast.Assign) and "full_run(root)" in ast.unparse(first)


def test_environment_difference_is_printed_and_does_not_fail(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _receipt(lambda r: r["environment"].update(numpy="0.0.1"))(tree)
    capsys.readouterr()
    assert fresh.check(tree) == 0
    out = capsys.readouterr().out
    assert "Not compared" in out and "numpy (0.0.1 then" in out and "only a full run says" in out


# --- the committed receipt --------------------------------------------------------------------


def _committed() -> dict[str, Any]:
    receipt: dict[str, Any] = json.loads((_ROOT / fresh.RECEIPT).read_text())
    return receipt


def test_committed_artifact_is_backed_by_a_run_of_this_tree(capsys: pytest.CaptureFixture[str]) -> None:
    """The gate itself, so that `make test` alone also sees stale evidence."""
    status = fresh.check(_ROOT)
    assert status == 0, capsys.readouterr().out


def test_committed_receipt_covers_the_whole_artifact_and_every_input() -> None:
    receipt = _committed()
    payload = json.loads((_ROOT / fresh.ARTIFACT).read_text())
    cells = [f"{arm}/{task}/{level}" for arm, tasks in payload["arms"].items() for task, levels in tasks.items() for level in levels]
    parts = receipt["fingerprint"]["artifact"]["parts"]
    assert set(parts) == {*cells, "benign_control", "summary", "header"}
    assert sorted(receipt["fingerprint"]["inputs"]) == sorted(payload["reads"])
    assert "missing" not in receipt["fingerprint"]["inputs"].values()
    cost = receipt["cost"]
    assert set(cost["parts"]) == {*cells, "benign_control", "summary"} and cost["n_cells"] == len(cells)
    # The parts are timed inside the whole, so they cannot add up to more than it.
    assert sum(p["processor_seconds"] for p in cost["parts"].values()) <= cost["processor_seconds"] + 0.01 * len(cost["parts"])
    assert sum(p["wall_seconds"] for p in cost["parts"].values()) <= cost["wall_seconds"] + 0.01 * len(cost["parts"])
    assert receipt["run"]["artifact_bytes_equal_the_committed_file_before_the_run"] in ("yes", "no")
    assert re.fullmatch(r"[0-9a-f]{40}", receipt["run"]["commit"])


def test_the_cell_make_test_rebuilds_is_a_small_share_of_the_run() -> None:
    """What `make test` replays is one cell, and the receipt says how much of the run that is."""
    cost = _committed()["cost"]
    source = (_ROOT / "tests" / "test_deff_interval_calibration_posthoc.py").read_text()
    arm, task, level = _CELL_IN_MAKE_TEST.split("/")
    assert f'arm, task, level = "{arm}", "{task}", "{level}"' in source
    share = cost["parts"][_CELL_IN_MAKE_TEST]["processor_seconds"] / cost["processor_seconds"]
    assert share < 1 / cost["n_cells"]  # less than an even share: the rest is held by the hashes and the full run
    # It is a factory-level cell, and the worker level is where the run's time goes: no replay
    # small enough for `make test` covers a worker cell.
    by_level = cost["processor_seconds_by_level"]
    assert level == "factory" and by_level["worker"] > by_level["factory"]
    worker = [v["processor_seconds"] for k, v in cost["parts"].items() if k.endswith("/worker")]
    assert min(worker) > cost["parts"][_CELL_IN_MAKE_TEST]["processor_seconds"]


def test_committed_receipt_states_no_verdict() -> None:
    def walk(node: object) -> None:
        assert not isinstance(node, bool), "the receipt holds hashes, names and timings, no boolean"
        if isinstance(node, dict):
            for key, value in node.items():
                assert key not in {"holds", "verdict", "h2_holds", "refutes_h2", "confirmed", "floor_reached"}
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(_committed())


# --- wiring -----------------------------------------------------------------------------------


def test_makefile_runs_the_gate_in_validate_and_the_full_run_outside_it() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:")).split("##")[0]
    assert " check-deff-interval-freshness" in validate
    assert "check-deff-interval-full" not in validate and " deff-interval-calibration" not in validate
    assert "\tpython3 scripts/deff_interval_freshness.py --check\n" in makefile
    # The target that writes the artifact is the one that writes the receipt.
    assert "deff-interval-calibration: ##" in makefile
    recipe = makefile.split("\ndeff-interval-calibration: ##", 1)[1].split("\n", 2)[1]
    assert recipe == "\tpython3 scripts/deff_interval_freshness.py --regenerate"
    phony = makefile.split(".PHONY:", 1)[1].split("\n\n", 1)[0]
    assert all(f" {name}" in phony for name in ("check-deff-interval-freshness", "check-deff-interval-full"))


def test_the_gate_imports_the_standard_library_only_at_module_level() -> None:
    """`--check` must run where numpy is absent or another version: it reads bytes."""
    tree = ast.parse((_ROOT / "scripts" / "deff_interval_freshness.py").read_text())
    top = [n for n in tree.body if isinstance(n, ast.Import | ast.ImportFrom)]
    names = {(n.module if isinstance(n, ast.ImportFrom) else alias.name) for n in top for alias in n.names}
    assert names <= {
        "__future__", "argparse", "ast", "hashlib", "json", "os", "platform", "resource", "subprocess", "sys", "time",
        "datetime", "pathlib", "typing",
    }
