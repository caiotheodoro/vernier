"""D147: the PPI++ coverage caveat beside the card and the Space, in post-hoc files of their own.

Three things are held. The companions are what the committed card and the committed simulation
render, figure by figure. The registered surfaces do not know the companions exist. And rule 12
of the registered-boundary gate refuses each way a companion could stop being a companion.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path
from types import ModuleType
from typing import Any, Callable

import pytest

_ROOT = Path(__file__).resolve().parent.parent


def _module(name: str) -> ModuleType:
    if name in sys.modules:
        return sys.modules[name]
    sys.path.insert(0, str(_ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, _ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


companion = _module("emit_posthoc_companion")
gate = _module("check_registered_boundaries")
caveat = _module("render_coverage_caveat")

_CARD_COMPANION = "MEASUREMENT_CARD.POSTHOC.json"
_SPACE_COMPANION = "space/public/data/posthoc_caveats.json"
_REGISTERED_SURFACES = ("MEASUREMENT_CARD.json", "space/public/data/stats.json", "space/public/data/frames.json")


def _json(rel: str, root: Path = _ROOT) -> Any:
    return json.loads((root / rel).read_text())


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tracked() -> list[str]:
    return list(gate.tracked_files(_ROOT))


def _mirror(tmp: Path) -> list[str]:
    """What the gate and the companion writer read, copied."""
    tracked = _tracked()
    wanted = [
        p for p in tracked
        if (p.startswith("data/") and not gate._is_frozen_data(p))
        or p in (gate.CARD, gate.SPACE_STATS, gate.LOCK, gate.SECTION_LOCK, gate.REPORT_JSON, gate.REPORT_MD, "Makefile")
        or p in gate.PROSE_SURFACES
        or p in gate.surface_files(tracked)
        or p in {c.path for c in gate.POSTHOC_COMPANIONS}
        or p.startswith(("scripts/", "src/vernier/", "cloud/"))
    ]
    for rel in wanted:
        (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_ROOT / rel, tmp / rel)
    return wanted


def _edit(root: Path, rel: str, change: Callable[[Any], None]) -> None:
    payload = json.loads((root / rel).read_text())
    change(payload)
    (root / rel).write_text(json.dumps(payload, indent=2))


def _companion_findings(root: Path, tracked: list[str]) -> list[str]:
    return [f for f in gate.audit(root, tracked)[1] if "differs from a fresh run" not in f]


# ── the companions are what the artifacts render ──────────────────────────────────────────────


def test_committed_companions_are_what_the_card_and_the_simulation_render() -> None:
    rendered = companion.render_all(_ROOT)
    assert set(rendered) == {_CARD_COMPANION, _SPACE_COMPANION} == set(companion.OUTPUTS)
    for rel, text in rendered.items():
        assert (_ROOT / rel).read_text() == text, rel
    assert companion.main(["--check"]) == 0


def test_every_card_interval_claim_is_qualified_once_and_by_its_own_cell() -> None:
    card = _json("MEASUREMENT_CARD.json")
    cov = _json("data/ppi_coverage_posthoc.json")
    wave4 = _json("data/wave4_analysis.json")
    payload = _json(_CARD_COMPANION)
    refs = [c["record_ref"] for c in card["claims"] if c["record_type"] == "PrevalenceEstimate"]
    assert [i["record_ref"] for i in payload["intervals"]] == refs and len(refs) == len(set(refs)) > 0
    assert payload["qualifies"]["content_digest"] == card["content_digest"]
    assert payload["qualifies"]["n_claims_qualified"] == len(refs)
    assert payload["source"]["sha256"] == _sha(_ROOT / "data/ppi_coverage_posthoc.json")
    estimates = {(e["corpus"], e["task"]): e for by_task in wave4["ppi"].values() for e in by_task.values()}
    statements = {c["record_ref"]: c["statement"] for c in card["claims"]}
    for item in payload["intervals"]:
        corpus, task = item["corpus"], item["task"]
        assert item["record_ref"].startswith(f"{corpus}/{task}/")
        # the interval is the registered one, and the one the card's claim prints
        ci = estimates[(corpus, task)]["ppi"]["ci"]
        assert item["interval_qualified"] == {"lo": ci["lo"], "hi": ci["hi"]}
        assert f"[{ci['lo']:.4f}, {ci['hi']:.4f}]" in statements[item["record_ref"]]
        # the figures are the simulated cell's, recomputed here from its populations
        cell = cov["prevalence"]["open_judge_gold_pool"][corpus][task]
        assert cell["observed"]["normal_ci"]["lo"] == pytest.approx(ci["lo"], abs=1e-9)
        assert cell["observed"]["normal_ci"]["hi"] == pytest.approx(ci["hi"], abs=1e-9)
        populations = cell["scenarios"]
        got = item["coverage_posthoc"]
        assert got["min_coverage"] == min(p["coverage"] for p in populations.values()) < got["stated_level"]
        assert populations[got["min_coverage_population"]]["coverage"] == got["min_coverage"]
        assert got["max_miss_above_truth"] == max(p["miss_interval_above_truth"] for p in populations.values())
        assert got["max_miss_below_truth"] == max(p["miss_interval_below_truth"] for p in populations.values())
        assert got["n_populations"] == len(populations) == len(cov["scenarios"])
        assert got["n_gold"] == estimates[(corpus, task)]["ppi"]["n_gold"] == cell["n_gold"]
        assert got["replicates"] == cov["replicates"] and got["status"] == "post_hoc"
        assert f"{got['min_coverage'] * 100:.1f}%" in item["statement"]
        assert "post hoc" in item["statement"] and "not a floor" in item["statement"]


def test_space_companion_carries_the_same_cells_and_the_summary_ranges() -> None:
    cov = _json("data/ppi_coverage_posthoc.json")
    card_side = {(i["corpus"], i["task"]): i for i in _json(_CARD_COMPANION)["intervals"]}
    space = _json(_SPACE_COMPANION)
    stats = _json("space/public/data/stats.json")
    seen = set()
    for corpus, tasks in space["ppi_coverage"].items():
        for task, cell in tasks.items():
            seen.add((corpus, task))
            assert {k: v for k, v in cell.items() if k not in ("lo", "hi")} == card_side[(corpus, task)]["coverage_posthoc"]
            # the page shows a cell only beside the interval stats.json prints
            assert cell["lo"] == stats["ppi"][corpus][task]["lo"] and cell["hi"] == stats["ppi"][corpus][task]["hi"]
    assert seen == set(card_side) == {(c, t) for c, tasks in stats["ppi"].items() for t in tasks}
    summary = cov["summary"]
    assert space["prevalence_coverage"] == {"min": summary["prevalence_min_coverage"], "max": summary["prevalence_max_coverage"]}
    assert space["margin_coverage"] == {"min": summary["margin_min_coverage"], "max": summary["margin_max_coverage"]}
    assert space["prevalence_coverage"]["max"] < space["level"] == cov["level"]
    golds = [c["n_gold"] for tasks in space["ppi_coverage"].values() for c in tasks.values()]
    assert space["gold_per_arm"] == {"min": min(golds), "max": max(golds)}
    assert space["card_companion"] == _CARD_COMPANION and (_ROOT / space["claim_ref"].split("#")[0]).is_file()


# ── the registered surfaces do not know ───────────────────────────────────────────────────────


def test_no_registered_surface_or_verdict_path_source_names_a_companion_or_the_caveat_module() -> None:
    tracked = _tracked()
    sources = gate._expand(_ROOT, tracked, gate.VERDICT_PATH_SOURCES)
    assert {"scripts/emit_card.py", "scripts/export_space_data.py"} <= set(sources)
    assert "scripts/emit_posthoc_companion.py" not in sources
    for rel in (*sources, *_REGISTERED_SURFACES):
        text = (_ROOT / rel).read_text(errors="replace")
        for needle in ("POSTHOC.json", "posthoc_caveats", "render_coverage_caveat", "emit_posthoc_companion", "coverage_posthoc"):
            assert needle not in text, f"{rel} names {needle}"


def test_writing_the_companions_leaves_every_registered_surface_alone(tmp_path: Path) -> None:
    _mirror(tmp_path)
    before = {rel: _sha(tmp_path / rel) for rel in _REGISTERED_SURFACES}
    for rel in companion.OUTPUTS:
        (tmp_path / rel).unlink()
    assert companion.main(["--root", str(tmp_path), "--check"]) == 1
    assert companion.main(["--root", str(tmp_path)]) == 0
    assert {rel: _sha(tmp_path / rel) for rel in _REGISTERED_SURFACES} == before
    for rel in companion.OUTPUTS:
        assert (tmp_path / rel).read_bytes() == (_ROOT / rel).read_bytes()
    written = {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file() and p.stat().st_mtime_ns > 0}
    assert set(companion.OUTPUTS) <= written


def test_companions_hold_no_boolean_verdict_key_or_hypothesis_name() -> None:
    for rel in companion.OUTPUTS:
        payload = _json(rel)
        assert payload["status"] == "post_hoc" and payload["decision"] == companion.DECISION
        assert gate._boolean_paths(payload) == []
        for dotted, text in gate._strings(payload):
            assert gate.HYPOTHESIS_NAME.search(text) is None, (rel, dotted)
            assert text not in gate.VERDICT_KEYS, (rel, dotted)


# ── refusals of the writer ────────────────────────────────────────────────────────────────────


def test_writer_refuses_an_interval_the_simulation_was_not_run_on(tmp_path: Path) -> None:
    _mirror(tmp_path)

    def move(payload: Any) -> None:
        payload["ppi"]["G200-ego4d"]["hand_count"]["ppi"]["ci"]["lo"] += 0.01

    _edit(tmp_path, "data/wave4_analysis.json", move)
    before = {rel: _sha(tmp_path / rel) for rel in companion.OUTPUTS}
    assert companion.main(["--root", str(tmp_path)]) == 1
    assert {rel: _sha(tmp_path / rel) for rel in companion.OUTPUTS} == before


def test_writer_refuses_when_the_card_and_the_estimates_are_not_the_same_intervals(tmp_path: Path) -> None:
    _mirror(tmp_path)

    def drop(payload: Any) -> None:
        index = next(i for i, c in enumerate(payload["claims"]) if c["record_type"] == "PrevalenceEstimate")
        del payload["claims"][index]

    _edit(tmp_path, "MEASUREMENT_CARD.json", drop)
    with pytest.raises(companion.CompanionError):
        companion.cells(tmp_path)
    assert companion.main(["--root", str(tmp_path)]) == 1


def test_writer_refuses_when_a_cell_reaches_its_stated_level(tmp_path: Path) -> None:
    _mirror(tmp_path)

    def lift(payload: Any) -> None:
        cell = payload["prevalence"]["open_judge_gold_pool"]["ego4d"]["manipulation"]
        for block in cell["scenarios"].values():
            block["coverage"] = 0.96
        cell["min_coverage"] = 0.96

    _edit(tmp_path, "data/ppi_coverage_posthoc.json", lift)
    assert companion.main(["--root", str(tmp_path)]) == 1


def test_a_changed_card_makes_the_companion_stale(tmp_path: Path) -> None:
    tracked = _mirror(tmp_path)
    _edit(tmp_path, "MEASUREMENT_CARD.json", lambda p: p.__setitem__("content_digest", "sha256:" + "0" * 64))
    assert companion.main(["--root", str(tmp_path), "--check"]) == 1
    assert any("qualifies a card with content digest" in f for f in _companion_findings(tmp_path, tracked))


# ── rule 12 of the registered-boundary gate ───────────────────────────────────────────────────


def test_gate_passes_on_the_mirror_and_lists_both_companions(tmp_path: Path) -> None:
    tracked = _mirror(tmp_path)
    payload, findings = gate.audit(tmp_path, tracked)
    assert findings == []
    assert [c["path"] for c in payload["post_hoc_companions"]] == [_CARD_COMPANION, _SPACE_COMPANION]
    assert "## Post-hoc companions (D147)" in (_ROOT / gate.REPORT_MD).read_text()


@pytest.mark.parametrize(
    ("rel", "change", "expected"),
    [
        (_CARD_COMPANION, lambda p: p.__setitem__("status", "registered"), "must say `status: post_hoc`"),
        (_SPACE_COMPANION, lambda p: p.pop("status"), "must say `status: post_hoc`"),
        (_CARD_COMPANION, lambda p: p.__setitem__("undercovers", True), "is a boolean"),
        (_SPACE_COMPANION, lambda p: p["ppi_coverage"]["ego4d"]["hand_count"].__setitem__("holds", "no"), "verdict or diagnostic key `holds`"),
        (_CARD_COMPANION, lambda p: p.__setitem__("h2_holds", 0), "verdict or diagnostic key `h2_holds`"),
        (_CARD_COMPANION, lambda p: p.__setitem__("rejects_equal_rates", "yes"), "verdict or diagnostic key `rejects_equal_rates`"),
        (_CARD_COMPANION, lambda p: p.__setitem__("summary", p["summary"] + " So H5 does not hold."), "names H5"),
        (_SPACE_COMPANION, lambda p: p.__setitem__("standing", "R2-G1 is unaffected."), "names R2-G1"),
    ],
)
def test_gate_refuses_a_companion_that_is_not_one(tmp_path: Path, rel: str, change: Callable[[Any], None], expected: str) -> None:
    tracked = _mirror(tmp_path)
    _edit(tmp_path, rel, change)
    findings = _companion_findings(tmp_path, tracked)
    assert any(f.startswith(rel) and expected in f for f in findings), findings


def test_gate_refuses_a_missing_companion(tmp_path: Path) -> None:
    tracked = _mirror(tmp_path)
    (tmp_path / _SPACE_COMPANION).unlink()
    assert any("declared post-hoc companion is missing" in f for f in _companion_findings(tmp_path, tracked))


@pytest.mark.parametrize("source", ["scripts/emit_card.py", "scripts/export_space_data.py", "scripts/export_hf_model.py"])
@pytest.mark.parametrize("basename", ["MEASUREMENT_CARD.POSTHOC.json", "posthoc_caveats.json"])
def test_gate_refuses_a_verdict_path_source_that_names_a_companion(tmp_path: Path, source: str, basename: str) -> None:
    tracked = _mirror(tmp_path)
    with (tmp_path / source).open("a") as handle:
        handle.write(f'\n_EXTRA = "{basename}"\n')
    findings = _companion_findings(tmp_path, tracked)
    assert any(f.startswith(source) and f"names the post-hoc companion {basename}" in f for f in findings), findings


def test_gate_refuses_the_rejected_design_a_caveat_inside_the_card_or_the_stats(tmp_path: Path) -> None:
    """What the fourth-wave branch did (D134): the caveat written into the registered surfaces."""
    tracked = _mirror(tmp_path)
    _edit(tmp_path, "space/public/data/stats.json", lambda p: p["provenance"].__setitem__("ppi_coverage", {"claim_ref": "posthoc_caveats.json"}))
    with (tmp_path / "scripts/emit_card.py").open("a") as handle:
        handle.write("\nimport render_coverage_caveat  # reads data/ppi_coverage_posthoc.json\n")
    findings = _companion_findings(tmp_path, tracked)
    assert any("a registered surface names the post-hoc companion" in f for f in findings), findings
    assert any(f.startswith("scripts/emit_card.py") and "names the post-hoc artifact" in f for f in findings), findings


def test_gate_refuses_an_undeclared_file_in_the_space_data_directory(tmp_path: Path) -> None:
    tracked = _mirror(tmp_path)
    extra = "space/public/data/more_posthoc.json"
    (tmp_path / extra).write_text('{"status": "post_hoc"}')
    findings = _companion_findings(tmp_path, [*tracked, extra])
    assert any(f.startswith(extra) and "neither a registered surface nor a declared post-hoc companion" in f for f in findings)


def test_gate_refuses_a_writer_whose_outputs_include_a_registered_surface(tmp_path: Path) -> None:
    tracked = _mirror(tmp_path)
    path = tmp_path / "scripts/emit_posthoc_companion.py"
    text = path.read_text()
    assert "OUTPUTS: tuple[str, ...] = (CARD_COMPANION, SPACE_COMPANION)" in text
    path.write_text(text.replace("(CARD_COMPANION, SPACE_COMPANION)", "(CARD_COMPANION, SPACE_COMPANION, CARD)"))
    assert any("`OUTPUTS` names a file that is not a declared post-hoc companion" in f for f in _companion_findings(tmp_path, tracked))


def test_gate_refuses_a_writer_put_on_the_verdict_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tracked = _mirror(tmp_path)
    monkeypatch.setattr(gate, "VERDICT_PATH_SOURCES", (*gate.VERDICT_PATH_SOURCES, "scripts/emit_posthoc_companion.py"))
    findings = _companion_findings(tmp_path, tracked)
    assert any("is on the path of a registered verdict" in f for f in findings)


# ── the Hub dataset card and the page ─────────────────────────────────────────────────────────


def test_hub_dataset_card_carries_the_caveat_beside_each_interval_it_prints_and_ships_the_companion() -> None:
    export = _module("export_hf_dataset")
    card = _json("MEASUREMENT_CARD.json")
    readme = export._readme(card, defaultdict(int))
    wave4 = _json("data/wave4_analysis.json")
    ci = wave4["ppi"]["G200-ego"]["manipulation"]["ppi"]["ci"]
    cell = caveat.open_judge_cell("egocentric-10k", "manipulation", ci["lo"], ci["hi"])
    assert caveat.hub_interval_sentence(cell) in readme
    assert caveat.hub_limitations(caveat.facts()) in readme
    assert "post hoc" in caveat.hub_interval_sentence(cell) and "MEASUREMENT_CARD.POSTHOC.json" in readme
    assert export._DOC_COPIES["MEASUREMENT_CARD.POSTHOC.json"] == "MEASUREMENT_CARD.POSTHOC.json"
    assert "ppi_coverage_posthoc.json" in export._RESULT_FILES
    assert "scripts/export_hf_dataset.py" not in gate._expand(_ROOT, _tracked(), gate.VERDICT_PATH_SOURCES)


def test_the_page_fetches_the_companion_on_its_own_and_survives_without_it() -> None:
    load = (_ROOT / "space/src/data/load.ts").read_text()
    assert 'getJson<PosthocCaveats>("data/posthoc_caveats.json")' in load
    assert ".catch(() => null)" in load and 'p.status === "post_hoc" ? p : null' in load
    types = (_ROOT / "space/src/data/types.ts").read_text()
    stats_type = types[types.index("export type PpiEntry") : types.index("export type JudgeAlone")]
    assert "coverage_posthoc" not in stats_type and "posthoc" not in stats_type.lower()
    for view in ("space/src/views/Coverage.tsx", "space/src/views/Hero.tsx"):
        text = (_ROOT / view).read_text()
        assert "Post hoc, not pre-registered" in text and "cellFor(posthoc" in text, view
        assert "stats.ppi_coverage" not in text and "coverage_posthoc" not in text
        # no figure of the caveat is typed into a component
        block = text[text.index("Post hoc, not pre-registered") :][:1500]
        assert re.findall(r"\b\d+\.\d+\b", block) == [], view
    coverage = (_ROOT / "space/src/views/Coverage.tsx").read_text()
    assert "Math.abs(cell.lo - lo) > 1e-9" in coverage


# ── the writeup's gold count, and the wiring ──────────────────────────────────────────────────


def test_writeup_states_the_gold_set_the_intervals_were_computed_on() -> None:
    wave4 = _json("data/wave4_analysis.json")
    writeup = (_ROOT / "docs/WRITEUP.md").read_text()
    n = {sample: by_task["manipulation"]["ppi"]["n_gold"] for sample, by_task in wave4["ppi"].items()}
    total = wave4["n_primary"]
    assert sum(n.values()) == total
    flat = " ".join(writeup.split())
    assert f"**Human gold**: {total} frames" in flat
    assert f"({n['G200-ego']} Egocentric-10K, {n['G200-ego4d']} Ego4D, {n['G200-epic']} EPIC-KITCHENS-100;" in flat
    assert f"One rater. n = {total}." in flat
    assert "Human gold**: 93 frames" not in flat and "n = 93." not in flat


def test_the_check_is_wired_into_validate_and_both_regeneration_gates() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert " check-posthoc-companion " in validate and " check-registered-boundaries" in validate
    assert "python3 scripts/emit_posthoc_companion.py --check" in makefile
    deterministic = _module("check_deterministic_artifacts")
    reproduction = _module("check_reproduction")
    for steps in (deterministic.GENERATORS, reproduction.STEPS):
        names = [s.name for s in steps]
        step = next(s for s in steps if s.name == "posthoc-companion")
        assert names.index("card") < names.index("posthoc-companion") < names.index("registered-boundaries")
        assert step.argv == ("scripts/emit_posthoc_companion.py",)
        # the registered surfaces are listed so that a run that touched one fails the byte comparison
        assert set(step.outputs) == {*companion.OUTPUTS, "MEASUREMENT_CARD.json", "space/public/data/stats.json"}
