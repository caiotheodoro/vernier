"""The PPI++ coverage caveat on the generated surfaces D120 did not reach: the measurement
card, the Hub dataset card and the Space (`docs/DECISIONS.md` D130).

Each test recomputes what a surface should say from `data/ppi_coverage_posthoc.json` directly,
without going through `scripts/render_coverage_caveat.py`'s own per-cell fields where it can.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Callable

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import export_hf_dataset  # noqa: E402
import render_coverage_caveat as caveat  # noqa: E402

_COVERAGE = "data/ppi_coverage_posthoc.json"
_WAVE4 = "data/wave4_analysis.json"
_MARGIN = "data/margin_exploratory.json"
_OPEN = "open_judge_gold_pool"
_EPIC = "egocentric-10k_minus_epic-kitchens-100"


def _json(rel: str) -> Any:
    return json.loads((_ROOT / rel).read_text())


def _estimates() -> list[dict[str, Any]]:
    return [est for by_task in _json(_WAVE4)["ppi"].values() for est in by_task.values()]


def _cell(est: dict[str, Any]) -> dict[str, Any]:
    cell: dict[str, Any] = _json(_COVERAGE)["prevalence"][_OPEN][est["corpus"]][est["task"]]
    return cell


def _lowest(cell: dict[str, Any]) -> float:
    return min(float(block["coverage"]) for block in cell["scenarios"].values())


def _pct1(value: float) -> str:
    return f"{value * 100:.1f}"


@pytest.fixture()
def tree(tmp_path: Path) -> Path:
    for rel in (_COVERAGE, _WAVE4, _MARGIN):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_ROOT / rel, tmp_path / rel)
    return tmp_path


def _edit(tree: Path, rel: str, change: Callable[[Any], None]) -> None:
    payload = json.loads((tree / rel).read_text())
    change(payload)
    (tree / rel).write_text(json.dumps(payload))


# --- the measurement card ------------------------------------------------------------------------


def test_every_prevalence_claim_on_the_card_says_how_its_own_interval_covered() -> None:
    claims = {c["record_ref"]: c["statement"] for c in _json("MEASUREMENT_CARD.json")["claims"]}
    estimates = _estimates()
    assert len(estimates) == 6
    for est in estimates:
        statement = claims[f"{est['corpus']}/{est['task']}/{est['prompt_variant']}/{est['judge']}"]
        cell = _cell(est)
        # the interval the statement prints is the one the cell was simulated around
        assert f"[{est['ppi']['ci']['lo']:.4f}, {est['ppi']['ci']['hi']:.4f}]" in statement
        assert abs(cell["observed"]["normal_ci"]["lo"] - est["ppi"]["ci"]["lo"]) < 1e-9
        assert abs(cell["observed"]["normal_ci"]["hi"] - est["ppi"]["ci"]["hi"]) < 1e-9
        assert _lowest(cell) < _json(_COVERAGE)["level"]
        assert f"contained the truth {_pct1(_lowest(cell))}% of the time" in statement
        above = max(float(b["miss_interval_above_truth"]) for b in cell["scenarios"].values())
        below = max(float(b["miss_interval_below_truth"]) for b in cell["scenarios"].values())
        assert f"wholly above the truth in up to {_pct1(above)}% of redraws" in statement
        assert f"wholly below it in up to {_pct1(below)}%" in statement
        assert "large-sample label, not a measured coverage" in statement
        assert "which is not a floor" in statement and "post hoc" in statement
        # what the statement said before D130 is still there, word for word
        assert "this interval is a lower bound on true width, not the full cluster-aware one." in statement


def test_the_card_carries_one_coverage_claim_with_the_summary_figures_and_no_verdict() -> None:
    card = _json("MEASUREMENT_CARD.json")
    (claim,) = [c for c in card["claims"] if c["record_type"] == "IntervalCoverageSimulation"]
    assert claim["record_ref"] == f"{_COVERAGE}#summary"
    summary = _json(_COVERAGE)["summary"]
    statement = claim["statement"]
    assert "post hoc and NOT pre-registered" in statement
    assert f"{_pct1(summary['prevalence_min_coverage'])}–{_pct1(summary['prevalence_max_coverage'])}%" in statement
    assert f"{_pct1(summary['margin_min_coverage'])}–{_pct1(summary['margin_max_coverage'])}%" in statement
    assert f"up to {_pct1(summary['prevalence_max_one_sided_miss_above_truth'])}% of redraws" in statement
    assert f"{_pct1(summary['dependence_min_coverage'])}% at worst" in statement
    assert "no corrected interval is offered" in statement
    # A simulation is not an estimate: the verdict logic matches only `PrevalenceEstimate` claims.
    assert claim["record_type"] != "PrevalenceEstimate"
    assert card["verdict"] == "NOT_VERIFIED"


# --- the Space -------------------------------------------------------------------------------------


def test_the_space_stats_hold_each_interval_with_its_simulated_coverage() -> None:
    stats = _json("space/public/data/stats.json")
    seen = 0
    for est in _estimates():
        entry = stats["ppi"][est["corpus"]][est["task"]]
        cell = _cell(est)
        assert entry["lo"] == est["ppi"]["ci"]["lo"] and entry["hi"] == est["ppi"]["ci"]["hi"]
        block = entry["coverage_posthoc"]
        assert block["status"] == "post_hoc"
        assert block["min_coverage"] == _lowest(cell) < entry["level"]
        assert block["min_coverage_population"] == min(cell["scenarios"], key=lambda k: cell["scenarios"][k]["coverage"])
        assert block["max_miss_above_truth"] == max(b["miss_interval_above_truth"] for b in cell["scenarios"].values())
        assert block["max_miss_below_truth"] == max(b["miss_interval_below_truth"] for b in cell["scenarios"].values())
        assert block["n_populations"] == len(_json(_COVERAGE)["scenarios"])
        assert block["replicates"] == _json(_COVERAGE)["replicates"]
        seen += 1
    assert seen == sum(len(by_task) for by_task in stats["ppi"].values())
    assert stats["provenance"]["ppi_coverage"]["claim_ref"].split("#")[0] == _COVERAGE
    assert (_ROOT / _COVERAGE).is_file()


@pytest.mark.parametrize("view", ["Hero.tsx", "Coverage.tsx"])
def test_each_space_view_that_prints_an_interval_prints_its_coverage_from_the_data(view: str) -> None:
    source = (_ROOT / "space/src/views" / view).read_text()
    assert "ppi.lo" in source and "ppi.hi" in source
    assert "ppi.coverage_posthoc.min_coverage" in source
    assert 'stats.provenance["ppi_coverage"]' in source
    assert "not a floor" in source and "post hoc" in source
    # the coverage itself is never typed into the page
    for sentence in re.findall(r"[^.]*coverage_posthoc[^.]*\.", source):
        assert not re.search(r"\d\d\.\d", sentence), sentence
    types = (_ROOT / "space/src/data/types.ts").read_text()
    assert "coverage_posthoc: {" in types and "min_coverage: number;" in types


def test_the_hero_comment_no_longer_types_the_first_batch_gold_count() -> None:
    assert "33 human labels" not in (_ROOT / "space/src/views/Hero.tsx").read_text()


# --- the Hub dataset card ------------------------------------------------------------------------


def _hub_card() -> str:
    card = _json("MEASUREMENT_CARD.json")
    counts = dict.fromkeys(("human_labels", "gold_judged", "stored_labels", "membership", "results"), 1)
    return export_hf_dataset._readme(card, counts)


def test_the_hub_card_qualifies_both_intervals_it_prints_and_its_limitations() -> None:
    text = _hub_card()
    cov = _json(_COVERAGE)
    ego = cov["prevalence"][_OPEN]["egocentric-10k"]["manipulation"]
    before, after = text.split("PPI++-corrected active-manipulation prevalence, Egocentric-10K:")
    bullet = after.split("\n- ")[0]
    assert f"{_pct1(ego['observed']['normal_ci']['lo'])}," in bullet
    assert f"contained the truth {_pct1(_lowest(ego))}% of the time" in bullet
    assert "large-sample label" in bullet and "results/ppi_coverage_posthoc.json" in bullet

    margin = cov["margins"][_OPEN][_EPIC]["manipulation"]
    lowest_pair = min(float(b["coverage"]) for b in margin["scenario_pairs"].values())
    margin_bullet = text.split("does not survive correction")[1].split("\n- ")[0]
    assert f"{margin['normal']['ci_pp']['lo']:.2f}, {margin['normal']['ci_pp']['hi']:.2f}]" in margin_bullet
    assert f"contained the truth {_pct1(lowest_pair)}% of the time at worst over the {len(margin['scenario_pairs'])} pairings" in margin_bullet

    limitations = text.split("## Limitations")[1].split("\n## ")[0]
    summary = cov["summary"]
    assert "contain the truth less often than they say" in limitations
    assert f"{_pct1(summary['prevalence_min_coverage'])}–{_pct1(summary['prevalence_max_coverage'])}%" in limitations
    assert f"{_pct1(summary['margin_min_coverage'])}–{_pct1(summary['margin_max_coverage'])}%" in limitations
    assert "no corrected interval is offered" in limitations
    # the file the card points at is one the export stages
    assert "ppi_coverage_posthoc.json" in export_hf_dataset.__dict__["_RESULT_FILES"]


# --- refusals ------------------------------------------------------------------------------------


def _ego_manip(root: Path) -> tuple[float, float]:
    ci = json.loads((root / _WAVE4).read_text())["ppi"]["G200-ego"]["manipulation"]["ppi"]["ci"]
    return float(ci["lo"]), float(ci["hi"])


def test_a_per_interval_sentence_is_refused_for_an_interval_the_simulation_was_not_run_on(tree: Path) -> None:
    lo, hi = _ego_manip(tree)
    assert caveat.open_judge_cell("egocentric-10k", "manipulation", lo, hi, tree).n_gold > 0
    with pytest.raises(caveat.CaveatError, match="not the one the simulation was run on"):
        caveat.open_judge_cell("egocentric-10k", "manipulation", lo + 1e-6, hi, tree)
    with pytest.raises(caveat.CaveatError, match="not the one the simulation was run on"):
        caveat.open_judge_cell("ego4d", "manipulation", lo, hi, tree)
    with pytest.raises(caveat.CaveatError, match="no open-judge cell"):
        caveat.open_judge_cell("egocentric-100k", "manipulation", lo, hi, tree)
    margin = json.loads((tree / _MARGIN).read_text())["comparisons"][_EPIC]["manipulation"]["ci_pp"]
    assert caveat.open_judge_epic_margin("manipulation", margin["lo"], margin["hi"], tree).n_pairings > 0
    with pytest.raises(caveat.CaveatError, match="not the one the simulation was run on"):
        caveat.open_judge_epic_margin("manipulation", margin["lo"] + 0.01, margin["hi"], tree)


def _cell_reaches_level(d: Any) -> None:
    cell = d["prevalence"][_OPEN]["egocentric-10k"]["manipulation"]
    for block in cell["scenarios"].values():
        block["coverage"] = 0.951
    cell["min_coverage"] = 0.951


def _cell_minimum_is_not_its_populations(d: Any) -> None:
    d["prevalence"][_OPEN]["egocentric-10k"]["manipulation"]["min_coverage"] = 0.5


def _cell_miss_is_not_its_populations(d: Any) -> None:
    d["prevalence"][_OPEN]["egocentric-10k"]["manipulation"]["max_miss_interval_above_truth"] = 0.0


def _summary_reaches_level(d: Any) -> None:
    d["summary"]["max_coverage_any"] = 0.96


def _not_post_hoc(d: Any) -> None:
    d["status"] = "registered"


@pytest.mark.parametrize(
    "change",
    [_cell_reaches_level, _cell_minimum_is_not_its_populations, _cell_miss_is_not_its_populations, _summary_reaches_level, _not_post_hoc],
)
def test_a_per_interval_sentence_is_refused_when_the_artifact_stops_supporting_it(tree: Path, change: Callable[[Any], None]) -> None:
    _edit(tree, _COVERAGE, change)
    with pytest.raises(caveat.CaveatError, match="no longer supports"):
        caveat.open_judge_cell("egocentric-10k", "manipulation", *_ego_manip(tree), tree)


def test_a_margin_sentence_is_refused_when_its_cell_reaches_the_level(tree: Path) -> None:
    def reach(d: Any) -> None:
        cell = d["margins"][_OPEN][_EPIC]["manipulation"]
        cell["min_coverage_any_pair"] = 0.96
        cell["min_coverage"] = 0.96

    margin = json.loads((tree / _MARGIN).read_text())["comparisons"][_EPIC]["manipulation"]["ci_pp"]
    _edit(tree, _COVERAGE, reach)
    with pytest.raises(caveat.CaveatError, match="no longer supports"):
        caveat.open_judge_epic_margin("manipulation", margin["lo"], margin["hi"], tree)


def test_a_changed_artifact_changes_the_per_interval_sentence(tree: Path) -> None:
    def lower(d: Any) -> None:
        cell = d["prevalence"][_OPEN]["egocentric-10k"]["manipulation"]
        cell["scenarios"]["lower_bound"]["coverage"] = 0.8011
        cell["min_coverage"] = 0.8011

    _edit(tree, _COVERAGE, lower)
    cell = caveat.open_judge_cell("egocentric-10k", "manipulation", *_ego_manip(tree), tree)
    for sentence in (caveat.card_interval_suffix(cell), caveat.hub_interval_sentence(cell)):
        assert "contained the truth 80.1% of the time" in sentence


def test_the_new_sentences_type_no_figure_of_their_own() -> None:
    cell = caveat.CellCoverage(
        corpus="c", task="t", level=0.5, n_gold=7, n_populations=4, replicates=9,
        min_coverage=0.111, min_coverage_population="p", max_miss_above_truth=0.222, max_miss_below_truth=0.333,
    )  # fmt: skip
    margin = caveat.MarginCoverage(level=0.5, min_coverage_any_pair=0.444, n_pairings=77)
    rendered = [caveat.card_interval_suffix(cell), caveat.hub_interval_sentence(cell), caveat.hub_margin_sentence(margin)]
    for text in rendered:
        text = re.sub(r"\bD\d{3}\b|\b(?:11\.1|22\.2|33\.3|44\.4|50|77)\b", "", text)
        assert not re.search(r"\d", text), re.findall(r"\S*\d\S*", text)


# --- the writeup's gold-set size (D120 left it as the first batch's) ------------------------------


def test_the_writeup_states_the_gold_set_the_results_were_computed_on() -> None:
    writeup = (_ROOT / "docs/WRITEUP.md").read_text()
    wave4 = _json(_WAVE4)
    bullet = " ".join(writeup.split("- **Human gold**:")[1].split("\n- **")[0].split())
    assert bullet.startswith(f"{wave4['n_primary']} frames labelled by one rater")
    gold = {sample: by_task["manipulation"]["ppi"]["n_gold"] for sample, by_task in wave4["ppi"].items()}
    assert sum(gold.values()) == wave4["n_primary"]
    assert (
        f"({gold['G200-ego']} Egocentric-10K, {gold['G200-ego4d']} Ego4D, {gold['G200-epic']} EPIC-KITCHENS-100;" in bullet
    )
    assert f"blind re-label of {wave4['intra_rater']['manipulation']['n_pairs']} of them" in bullet
    assert "balanced across" not in bullet
    assert f"One rater. n = {wave4['n_primary']}." in writeup
    assert "n = 93" not in writeup and "93 frames" not in writeup
