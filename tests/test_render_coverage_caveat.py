"""Tests for `scripts/render_coverage_caveat.py` (D120): the PPI++ coverage caveat (D113) in the
reader-facing documents is written from the artifact, and refuses when its wording stops holding."""

from __future__ import annotations

import dataclasses
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Callable

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import check_deterministic_artifacts as det  # noqa: E402
import check_stale_prose as stale_prose  # noqa: E402
import render_coverage_caveat as caveat  # noqa: E402

_COVERAGE = "data/ppi_coverage_posthoc.json"
_WAVE4 = "data/wave4_analysis.json"
_NEEDED = (_COVERAGE, _WAVE4, "data/margin_exploratory.json", *caveat.DOCUMENTS)
_OPEN_EPIC = ("margins", "open_judge_gold_pool", "egocentric-10k_minus_epic-kitchens-100")


@pytest.fixture()
def tree(tmp_path: Path) -> Path:
    for rel in _NEEDED:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_ROOT / rel, tmp_path / rel)
    return tmp_path


def _edit(tree: Path, rel: str, change: Callable[[Any], None]) -> None:
    payload = json.loads((tree / rel).read_text())
    change(payload)
    (tree / rel).write_text(json.dumps(payload))


def _block(text: str) -> str:
    return text.split(caveat.BEGIN)[1].split(caveat.END)[0]


def _artifact() -> Any:
    return json.loads((_ROOT / _COVERAGE).read_text())


# --- the committed documents ---------------------------------------------------------------------


def test_committed_documents_carry_the_block_the_artifact_renders() -> None:
    assert caveat.stale(_ROOT) == []
    assert caveat.main(["--check"]) == 0


def test_the_documents_named_by_the_lane_are_all_covered() -> None:
    assert {"README.md", "docs/WRITEUP.md", "docs/HANDOFF.md"} <= set(caveat.DOCUMENTS)


@pytest.mark.parametrize("doc", sorted(caveat.DOCUMENTS))
def test_every_block_states_the_summary_figures_as_the_artifact_holds_them(doc: str) -> None:
    """Formatted here from the JSON, not through the script's own helpers."""
    summary = _artifact()["summary"]
    block = _block((_ROOT / doc).read_text())
    flat = " ".join(block.split())
    for key in ("prevalence_min_coverage", "prevalence_max_coverage", "margin_min_coverage", "margin_max_coverage"):
        assert f"{summary[key] * 100:.1f}" in flat, key
    assert f"{summary['prevalence_min_coverage'] * 100:.1f}–{summary['prevalence_max_coverage'] * 100:.1f}%" in flat
    assert f"{summary['margin_min_coverage'] * 100:.1f}–{summary['margin_max_coverage'] * 100:.1f}%" in flat
    assert f"up to {summary['prevalence_max_one_sided_miss_above_truth'] * 100:.1f}% of redraws" in flat
    assert f"at most {summary['prevalence_max_one_sided_miss_below_truth'] * 100:.1f}%" in flat
    short, cells = summary["n_scenario_cells_below_nominal_minus_one_point"], summary["n_scenario_cells"]
    assert f"{short} of the {cells} simulated cells" in flat
    assert f"{_artifact()['replicates']:,} redraws" in flat
    changed = summary["n_margin_readings_changed_calibrated"]
    assert f"changes {changed} of the {summary['n_margin_cells']} margin readings" in flat
    # D119: the fewer-errors population, the three-population figures it supersedes, the factor
    # that does not carry over, the judge-free test and the overdispersed worst case.
    three = summary["d113_three_populations"]
    assert f"reported {three['prevalence_min_coverage'] * 100:.1f}% and {three['margin_min_coverage'] * 100:.1f}%" in flat
    assert f"at most {three['margin_max_widening_factor']:.2f}) covers only {three['calibrated_min_coverage_in_lower_bound'] * 100:.1f}%" in flat
    assert f"it reaches {summary['margin_max_widening_factor']:.2f}" in flat
    worst, cells_p = summary["n_prevalence_cells_worst_in_lower_bound"], summary["n_prevalence_cells"]
    assert f"the worst of the four in {worst} of the {cells_p} prevalence cells" in flat
    exact = _artifact()["gold_only_exact"]["comparisons"]["egocentric-10k_minus_ego4d"]
    assert (
        f"Holm-adjusted over {summary['gold_only_exact_n_tests']} tests, p = "
        f"{exact['hand_count']['holm_adjusted_p']:.3f} on ≥1 hand and "
        f"{exact['manipulation']['holm_adjusted_p']:.3f} on active manipulation"
    ) in flat
    assert f"to {summary['dependence_min_coverage'] * 100:.1f}% at worst" in flat
    assert "No widening factor repairs the margins" in flat and "changes none" not in flat
    # What the simulation does not cover is said wherever its figures are.
    for limit in ("post hoc and unregistered", "draws gold frames independently", "single rater", "No printed interval was replaced", "a worse one may exist"):
        assert limit in flat, limit


@pytest.mark.parametrize(("doc", "digits"), [("docs/WRITEUP.md", 1), ("docs/blog-vernier.md", 2)])
def test_the_intervals_a_block_calls_quoted_above_are_above_it_and_are_the_simulated_ones(doc: str, digits: int) -> None:
    text = (_ROOT / doc).read_text()
    before, block = text.split(caveat.BEGIN)[0], " ".join(_block(text).split())
    cov = _artifact()
    cell = cov["prevalence"]["open_judge_gold_pool"]["egocentric-10k"]["manipulation"]
    ci = cell["observed"]["normal_ci"]
    quoted = f"[{ci['lo'] * 100:.{digits}f}, {ci['hi'] * 100:.{digits}f}]"
    assert quoted in before and quoted in block
    assert f"{quoted}, contains the truth {cell['min_coverage'] * 100:.1f}% of the time" in block
    margins = cov[_OPEN_EPIC[0]][_OPEN_EPIC[1]][_OPEN_EPIC[2]]
    for task in ("manipulation", "hand_count"):
        normal, widened = margins[task]["normal"]["ci_pp"], margins[task]["calibrated"]["ci_pp"]
        assert f"[{normal['lo']:+.2f}, {normal['hi']:+.2f}]" in before, task
        assert f"[{widened['lo']:+.2f}, {widened['hi']:+.2f}] pp" in block, task
        assert margins[task]["calibrated"]["published_inside"] and not margins[task]["calibrated"]["excludes_zero"]
    assert "both still cover zero and the published lead" in block


def test_readme_block_sits_in_the_results_section_and_handoff_block_is_one_list_item() -> None:
    readme = (_ROOT / "README.md").read_text()
    assert readme.index("## What running it found") < readme.index(caveat.BEGIN) < readme.index("## Who this is for")
    lines = _block((_ROOT / "docs/HANDOFF.md").read_text()).strip("\n").split("\n")
    assert lines[0].startswith("- **D113")
    assert all(line.startswith("  ") for line in lines[1:])


def test_hard_wrapped_blocks_keep_the_line_length_and_never_split_a_code_span() -> None:
    for doc in ("README.md", "docs/WRITEUP.md", "docs/HANDOFF.md"):
        for line in _block((_ROOT / doc).read_text()).strip("\n").split("\n"):
            assert len(line) <= 95, (doc, line)
            assert line.count("`") % 2 == 0, (doc, line)


# --- no figure is typed -------------------------------------------------------------------------


def test_the_sentences_type_no_figure_of_their_own() -> None:
    """Rendered from placeholder facts, the only digits left are decision ids, a date, corpus names and the task name "≥1 hand"."""
    fields = {f.name: (0 if f.type == "int" else "«x»") for f in dataclasses.fields(caveat.Facts)}
    placeholder = caveat.Facts(**fields)  # type: ignore[arg-type]
    for doc, render in caveat.DOCUMENTS.items():
        text = render(placeholder)
        text = re.sub(r"\bD\d{3}\b|\(2026-11-30\)|\b0\b|Egocentric-10K|EPIC-KITCHENS-100|Ego4D|≥1[ -]hand", "", text)
        assert not re.search(r"\d", text), (doc, re.findall(r"\S*\d\S*", text))


def test_a_changed_artifact_changes_every_block_and_check_fails(tree: Path) -> None:
    assert caveat.stale(tree) == []
    _edit(tree, _COVERAGE, lambda d: d["summary"].__setitem__("prevalence_min_coverage", 0.8011))
    assert sorted(caveat.stale(tree)) == sorted(caveat.DOCUMENTS)
    for text in caveat.render_all(tree).values():
        assert "80.1–" in text


def test_a_figure_edited_by_hand_inside_a_block_is_caught_and_text_outside_is_left_alone(tree: Path) -> None:
    path = tree / "docs/WRITEUP.md"
    original = path.read_text()
    summary = _artifact()["summary"]
    typed = f"{summary['margin_min_coverage'] * 100:.1f}–"
    assert typed in _block(original)
    head, rest = original.split(caveat.BEGIN)
    path.write_text(head + caveat.BEGIN + rest.replace(typed, "94.9–", 1))
    assert caveat.stale(tree) == ["docs/WRITEUP.md"]
    path.write_text("A line a person wrote.\n" + original + "Another.\n")
    assert caveat.stale(tree) == []
    assert caveat.render_all(tree)["docs/WRITEUP.md"] == "A line a person wrote.\n" + original + "Another.\n"


@pytest.mark.parametrize("damage", ["drop_begin", "drop_end", "duplicate", "swap"])
def test_missing_repeated_or_reversed_markers_are_refused(tree: Path, damage: str) -> None:
    path = tree / "README.md"
    text = path.read_text()
    if damage == "drop_begin":
        text = text.replace(caveat.BEGIN, "")
    elif damage == "drop_end":
        text = text.replace(caveat.END, "")
    elif damage == "duplicate":
        text += f"\n{caveat.BEGIN}\n{caveat.END}\n"
    else:
        text = text.replace(caveat.BEGIN, "@@").replace(caveat.END, caveat.BEGIN).replace("@@", caveat.END)
    path.write_text(text)
    with pytest.raises(caveat.CaveatError):
        caveat.render_all(tree)


# --- the wording is refused when the artifact stops supporting it --------------------------------


def _no_reading_changes(d: Any) -> None:
    d["summary"]["n_margin_readings_changed_calibrated"] = 0
    d["summary"]["margin_readings_changed_calibrated"] = []


def _another_reading_changes(d: Any) -> None:
    d["summary"]["margin_readings_changed_calibrated"] = ["vendor_full_arm:egocentric-10k_minus_ego4d:manipulation"]


def _fewer_errors_no_longer_worst(d: Any) -> None:
    d["summary"]["prevalence_min_coverage"] = d["summary"]["d113_three_populations"]["prevalence_min_coverage"]


def _three_population_factor_holds_in_the_fourth(d: Any) -> None:
    d["summary"]["d113_three_populations"]["calibrated_min_coverage_in_lower_bound"] = 0.96


def _exact_test_stops_rejecting(d: Any) -> None:
    d["gold_only_exact"]["comparisons"]["egocentric-10k_minus_ego4d"]["hand_count"]["rejects_equal_rates"] = False


def _exact_test_separates_epic(d: Any) -> None:
    d["gold_only_exact"]["comparisons"]["egocentric-10k_minus_epic-kitchens-100"]["manipulation"]["rejects_equal_rates"] = True


def _reaches_level(d: Any) -> None:
    d["summary"]["max_coverage_any"] = 0.951


def _two_sided(d: Any) -> None:
    d["summary"]["prevalence_max_one_sided_miss_below_truth"] = d["summary"]["prevalence_max_one_sided_miss_above_truth"]


def _registered(d: Any) -> None:
    d["status"] = "registered"


def _margin_excludes_zero(d: Any) -> None:
    d[_OPEN_EPIC[0]][_OPEN_EPIC[1]][_OPEN_EPIC[2]]["manipulation"]["calibrated"]["excludes_zero"] = True


def _fifth_population(d: Any) -> None:
    d["scenarios"]["another"] = "a fifth population"


def _three_populations(d: Any) -> None:
    del d["scenarios"]["lower_bound"]


@pytest.mark.parametrize(
    "change",
    [
        _no_reading_changes,
        _another_reading_changes,
        _fewer_errors_no_longer_worst,
        _three_population_factor_holds_in_the_fourth,
        _exact_test_stops_rejecting,
        _exact_test_separates_epic,
        _reaches_level,
        _two_sided,
        _registered,
        _margin_excludes_zero,
        _fifth_population,
        _three_populations,
    ],
)
def test_refuses_to_render_wording_the_artifact_no_longer_supports(tree: Path, change: Callable[[Any], None]) -> None:
    _edit(tree, _COVERAGE, change)
    with pytest.raises(caveat.CaveatError, match="no longer supports"):
        caveat.facts(tree)


def test_refuses_when_the_interval_a_document_quotes_is_not_the_simulated_one(tree: Path) -> None:
    def move(d: Any) -> None:
        d["ppi"]["G200-ego"]["manipulation"]["ppi"]["ci"]["lo"] += 0.01

    _edit(tree, _WAVE4, move)
    with pytest.raises(caveat.CaveatError, match="differs from data/wave4_analysis.json"):
        caveat.facts(tree)


def test_a_wrapped_line_that_markdown_would_read_as_a_list_item_is_refused() -> None:
    with pytest.raises(caveat.CaveatError, match="markdown markup"):
        caveat._wrap("aaaa bbbb - cc", width=9)
    assert caveat._wrap("aaaa bbbb `make this` cc", width=14).split("\n") == ["aaaa bbbb", "`make this` cc"]


# --- the unqualified claim is gone, and the writeup's count is the artifact's ---------------------


def test_the_bare_validity_claim_is_gone_and_is_now_a_stale_phrase(tmp_path: Path) -> None:
    assert "valid however biased" in stale_prose._STALE_PATTERNS
    for doc in ("docs/WRITEUP.md", "docs/blog-vernier.md", "README.md"):
        assert "valid however biased" not in (_ROOT / doc).read_text()
    (tmp_path / "NOTE.md").write_text("PPI++, so the interval is valid however biased the judge is.\n")
    assert stale_prose.find_stale_prose(tmp_path) == {"NOTE.md": [(1, "valid however biased")]}


def test_the_writeup_describes_the_gold_arm_its_interval_was_computed_on() -> None:
    """The writeup gave the first batch's gold count beside an interval computed on the full arm.
    Its other statement there, that every judge error in that gold set is a false positive, is
    checked against the same cell's judge-by-rater table."""
    cell = _artifact()["prevalence"]["open_judge_gold_pool"]["egocentric-10k"]["manipulation"]
    judge_no_rater_yes, judge_yes_rater_no = cell["table_judge_by_rater"][0][1], cell["table_judge_by_rater"][1][0]
    assert judge_no_rater_yes == 0 and judge_yes_rater_no > 0
    wave4 = json.loads((_ROOT / _WAVE4).read_text())["ppi"]["G200-ego"]["manipulation"]["ppi"]
    assert wave4["n_gold"] == cell["n_gold"]
    text = " ".join((_ROOT / "docs/WRITEUP.md").read_text().split())
    assert f"The interval is wide because n = {cell['n_gold']} gold frames on this arm" in text
    assert "every judge error in the gold set is a false positive" in text


# --- the gate is wired ---------------------------------------------------------------------------


def test_the_check_is_in_validate_and_the_generator_is_in_the_determinism_gate() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert " check-coverage-caveat" in validate.split("##")[0]
    assert "\tpython3 scripts/render_coverage_caveat.py --check\n" in makefile
    assert "\tpython3 scripts/render_coverage_caveat.py\n" in makefile
    generator = next(g for g in det.GENERATORS if g.name == "coverage-caveat")
    assert set(generator.outputs) == set(caveat.DOCUMENTS)
