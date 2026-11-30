"""The paper's tables are generated, not typed (docs/DECISIONS.md D086, D093).

The committed files under `paper/generated/` must equal a fresh build, the same rule
`tests/test_export_space_data.py` applies to the Space payload and for the same reason: a
generated artifact that has drifted from its generator is worse than no artifact.
"""

from __future__ import annotations

import copy
import hashlib
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import export_paper_tables  # noqa: E402
from export_paper_tables import (  # noqa: E402
    _all_sources_read,
    _artifact_sources,
    _float_labels,
    _source_digests,
    _cluster_detail,
    _cluster_sensitivity,
    _confusion_per_corpus,
    _design_effect,
    _disagreement_tags,
    _error_direction,
    _error_direction_v2,
    _fig_design_effect,
    _fig_error_direction,
    _fig_forest,
    _fig_margin_cluster,
    _inter_rater_v2,
    _ledger,
    _load,
    _m1_floor_pp,
    _macros,
    _margin_v2_confirmatory,
    _margins,
    _ppi_variance,
    _prevalence,
    _replication,
    _sensitivity,
    _tex_escape,
    _vendor_prevalence,
    build_all,
    main,
)

_GENERATED = _ROOT / "paper" / "generated"
_PAPER_LOG = _ROOT / "paper" / "vernier.log"
_OVERFULL_LIMIT_PT = 5.0
_FIGURES: dict[str, Callable[[dict[str, Any]], str]] = {
    "fig_forest": _fig_forest,
    "fig_error_direction": _fig_error_direction,
    "fig_design_effect": _fig_design_effect,
    "fig_margin_cluster": _fig_margin_cluster,
}


@pytest.fixture(scope="module")
def data() -> dict[str, Any]:
    return _load()


@pytest.mark.parametrize(
    "name,builder",
    [
        ("fig_forest", _fig_forest),
        ("fig_error_direction", _fig_error_direction),
        ("fig_design_effect", _fig_design_effect),
        ("fig_margin_cluster", _fig_margin_cluster),
        ("macros", _macros),
        ("confusion_per_corpus", _confusion_per_corpus),
        ("ppi_variance", _ppi_variance),
        ("cluster_detail", _cluster_detail),
        ("cluster_sensitivity", _cluster_sensitivity),
        ("disagreement_tags", _disagreement_tags),
        ("replication", _replication),
        ("error_direction", _error_direction),
        ("prevalence", _prevalence),
        ("vendor_prevalence", _vendor_prevalence),
        ("margins", _margins),
        ("design_effect", _design_effect),
        ("sensitivity", _sensitivity),
        ("ledger", _ledger),
        ("artifact_sources", _artifact_sources),
        ("source_digests", _source_digests),
    ],
)
def test_committed_table_equals_a_fresh_build(
    name: str, builder: Callable[[dict[str, Any]], str], data: dict[str, Any]
) -> None:
    assert (_GENERATED / f"{name}.tex").read_text() == builder(data)


def test_error_direction_table_carries_both_vendor_and_open_judge(data: dict[str, Any]) -> None:
    tex = _error_direction(data)
    assert "gemini-2.5-flash" in tex
    assert "Qwen3-VL" in tex
    assert "9/24" in tex
    assert "0/129" in tex


def test_provenance_digest_is_the_committed_card(data: dict[str, Any]) -> None:
    """The paper states the digest it was built against; it must be the real one."""
    committed = (_GENERATED / "provenance.tex").read_text()
    digest = data["card"]["content_digest"].replace("sha256:", "")[:16]
    assert f"{{{digest}}}" in committed
    assert f"{{{data['wave4']['n_primary']}}}" in committed


def test_underscores_are_escaped_for_tex(data: dict[str, Any]) -> None:
    """NOT_VERIFIED carries an underscore, which is a subscript operator in TeX."""
    assert _tex_escape("NOT_VERIFIED") == r"NOT\_VERIFIED"
    assert r"NOT\_VERIFIED" in (_GENERATED / "provenance.tex").read_text()


def test_every_table_is_a_complete_booktabs_tabular(data: dict[str, Any]) -> None:
    for path in sorted(_GENERATED.glob("*.tex")):
        tex = path.read_text()
        if path.name.startswith("fig_"):
            assert tex.startswith("\\begin{tikzpicture}"), path.name
            assert tex.rstrip().endswith("\\end{tikzpicture}"), path.name
            assert "{{" not in tex, f"{path.name}: doubled braces leaked from an f-string"
            continue
        if path.name == "provenance.tex":
            assert tex.count("\\newcommand") >= 5
            continue
        if path.name == "macros.tex":
            _assert_only_unique_macros(tex)
            continue
        assert tex.startswith("\\begin{tabular}"), path.name
        assert tex.rstrip().endswith("\\end{tabular}"), path.name
        assert tex.count("\\toprule") == tex.count("\\bottomrule") == 1, path.name


def _assert_only_unique_macros(tex: str) -> list[str]:
    """Every non-comment line is one `\\newcommand{\\vernier<Letters>}{...}`, and no name repeats."""
    names: list[str] = []
    for line in tex.splitlines():
        if line.startswith("%"):
            continue
        match = re.fullmatch(r"\\newcommand\{\\(vernier[A-Za-z]+)\}\{(.+)\}", line)
        assert match, f"not a macro definition: {line!r}"
        assert "_" not in match.group(2).replace("\\_", ""), f"unescaped underscore: {line!r}"
        names.append(match.group(1))
    assert len(names) == len(set(names)), sorted(n for n in names if names.count(n) > 1)
    return names


def test_the_ledger_carries_every_pre_registered_hypothesis(data: dict[str, Any]) -> None:
    ledger = _ledger(data)
    for h in ("H1", "H1b", "H2", "H3", "H4", "H5", "H6", "H7", "H8"):
        assert f"{h} &" in ledger, f"{h} missing from the hypothesis ledger"
    assert "exploratory" in ledger


def test_the_paper_source_has_no_doubled_backslashes() -> None:
    """A `\\\\` ahead of `%` or a command name is a typesetting bug, not a line break.

    `\\\\%` ends the line and comments out the rest of it, and `\\\\citep` prints as text.
    Both were in the committed paper (the abstract and the first result) and no gate saw them.
    """
    import re

    tex = (_ROOT / "paper" / "vernier.tex").read_text()
    bad = [
        f"line {i}: {line.strip()[:60]}"
        for i, line in enumerate(tex.splitlines(), 1)
        if re.search(r"(?<!\\)\\\\(?=[%a-zA-Z])", line)
    ]
    assert not bad, bad


# ── figures ─────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", sorted(_FIGURES))
def test_a_figure_is_one_tikzpicture_of_numbers_and_no_frame(name: str, data: dict[str, Any]) -> None:
    """`docs/ETHICS.md` section 4: a figure plots result numbers; it never embeds a frame."""
    tex = _FIGURES[name](data)
    assert tex.startswith("\\begin{tikzpicture}") and tex.rstrip().endswith("\\end{tikzpicture}")
    assert tex.count("\\begin{axis}") == tex.count("\\end{axis}") == 1
    assert "{{" not in tex, "doubled braces leaked from an f-string"
    assert tex.count("{") == tex.count("}")
    assert "nan" not in tex.lower() and "inf" not in tex.lower().replace("\\inf", "")
    for banned in ("\\includegraphics", "\\pgfimage", "\\pgfdeclareimage", ".png", ".jpg", ".jpeg", ".mp4"):
        assert banned not in tex, f"{name} embeds an image: {banned}"


def test_the_error_direction_figure_plots_the_counts_the_table_prints(data: dict[str, Any]) -> None:
    """Figure and table read the same block, so every over/under fraction is in both."""
    fig, table = _fig_error_direction(data), _error_direction(data)
    judges = data["posthoc"]["error_direction_both_judges"]["judges"]
    assert set(judges) == {"gemini-2.5-flash", "qwen3-vl"}
    for judge in judges.values():
        for task in ("hand_ge1", "manipulation"):
            b = judge["overall"][task]
            for side in ("over", "under"):
                fraction = f"{b[side]}/{b[f'at_risk_{side}']}"
                assert f"{{{fraction}}}" in fig, fraction
                assert fraction in table, fraction
    assert fig.count("\\addplot") == 2
    assert fig.count(" += (") == fig.count(" -= (") == 8  # 2 judges x 2 tasks x 2 directions
    assert "gemini-2.5-flash" in fig and "Qwen3-VL" in fig


def test_the_design_effect_figure_carries_every_draw_task_and_both_reference_lines(
    data: dict[str, Any],
) -> None:
    fig = _fig_design_effect(data)
    rc = data["posthoc"]["raw_corpus_clustering"]
    for draw in ("S10k-U", "S10k-S"):
        assert fig.count(f"{draw}\\\\") == 3
        for task in rc[draw]["tasks"].values():
            for level in ("worker_deff", "factory_deff"):
                assert f",{task[level]:.4f})" in fig
    assert "(axis cs:0.4,1) -- (axis cs:6.6,1)" in fig, "the iid reference at deff = 1"
    threshold = data["h2u"]["h2_threshold"]
    assert f"(axis cs:0.4,{threshold:.4f}) -- (axis cs:6.6,{threshold:.4f})" in fig
    assert f"deff $={threshold:g}$" in fig


def test_the_margin_figure_has_one_row_per_variance_model_and_both_reference_rules(
    data: dict[str, Any],
) -> None:
    fig = _fig_margin_cluster(data)
    m = data["posthoc"]["evaluation_cluster_sensitivity"]["arms"]["vendor_full_arm"][
        "egocentric_minus_epic_margin"
    ]["manipulation"]
    n_rows = 2 + len(m["model1_epic_k37_grid"])  # iid, each Model 1 grid point, Model 2
    assert fig.count(" += (") == fig.count(" -= (") == n_rows
    assert f"(axis cs:0,0.4) -- (axis cs:0,{n_rows}.6)" in fig, "the no-lead rule at 0"
    assert f"(axis cs:{m['published_margin_pp']:.4f},0.4)" in fig, "the published-lead rule"
    assert f"${m['published_margin_pp']:+.2f}$" in fig and f"${m['corrected_margin_pp']:+.2f}$" in fig
    assert fig.count(f"({m['corrected_margin_pp']:.4f},") == n_rows, "one point estimate, every row"
    # Every interval drawn contains the point it is drawn around.
    for lo, hi in re.findall(r"\+= \(([-\d.]+),0\) -= \(([-\d.]+),0\)", fig):
        assert float(lo) > 0 and float(hi) > 0


def _figure_harness(generated: Path) -> str:
    inputs = "\n".join(
        f"\\begin{{figure}}[p]\\centering\\input{{{generated.as_posix()}/{name}}}\\caption{{{name[4:].replace('_', ' ')}}}\\end{{figure}}"
        for name in sorted(_FIGURES)
    )
    return (
        "\\documentclass[11pt]{article}\n\\usepackage[margin=1in]{geometry}\n"
        "\\usepackage[T1]{fontenc}\n\\usepackage{booktabs}\n\\usepackage{pgfplots}\n"
        "\\pgfplotsset{compat=1.18}\n\\usepackage{amsmath,amssymb}\n"
        f"\\input{{{generated.as_posix()}/macros}}\n"
        "\\begin{document}\n" + inputs + "\n\\clearpage\n"
        "\\vernierMarginManip{} $\\vernierMarginManip$ \\vernierMarginManipPublished{} \\vernierMOneGoldMatched\n"
        "\\end{document}\n"
    )


def test_the_generated_figures_compile_without_error_or_overfull_box(
    data: dict[str, Any], tmp_path: Path
) -> None:
    """Typeset all four figures and the macros in the paper's preamble, where a TeX engine exists."""
    engine = shutil.which("pdflatex")
    kpsewhich = shutil.which("kpsewhich")
    if engine is None or kpsewhich is None:
        pytest.skip("no pdflatex on this machine")
    for sty in ("pgfplots.sty", "booktabs.sty"):
        if not subprocess.run([kpsewhich, sty], capture_output=True, text=True).stdout.strip():
            pytest.skip(f"{sty} is not installed")
    generated = tmp_path / "generated"
    generated.mkdir()
    for name, tex in build_all(data).items():
        (generated / f"{name}.tex").write_text(tex)
    (tmp_path / "harness.tex").write_text(_figure_harness(generated))
    run = subprocess.run(
        [engine, "-interaction=nonstopmode", "-halt-on-error", "harness.tex"],
        capture_output=True, text=True, cwd=tmp_path, timeout=300,
    )
    log = (tmp_path / "harness.log").read_text(errors="replace")
    errors = [line for line in log.splitlines() if line.startswith("!")]
    assert run.returncode == 0 and not errors, errors or log[-2000:]
    assert (tmp_path / "harness.pdf").stat().st_size > 0
    assert not _overfull_hboxes(log), _overfull_hboxes(log)
    assert "Undefined control sequence" not in log


# ── macros and the Model 1 sizing ───────────────────────────────────────────────────────────


def _macro_table(tex: str) -> dict[str, str]:
    return dict(re.findall(r"\\newcommand\{\\(vernier[A-Za-z]+)\}\{(.+)\}", tex))


def test_macros_are_unique_letter_only_and_come_from_the_result_files(data: dict[str, Any]) -> None:
    tex = _macros(data)
    names = _assert_only_unique_macros(tex)
    provenance = _macro_table((_GENERATED / "provenance.tex").read_text())
    assert not set(names) & set(provenance), "a macro defined twice across the two files"
    got = _macro_table(tex)
    m = data["posthoc"]["evaluation_cluster_sensitivity"]["arms"]["vendor_full_arm"][
        "egocentric_minus_epic_margin"
    ]["manipulation"]
    assert got["vernierMarginManip"].replace("\\ensuremath{-}", "-") == f"{m['corrected_margin_pp']:.2f}"
    assert got["vernierMarginManipPublished"] == f"{m['published_margin_pp']:+.2f}"
    assert got["vernierHsixFidelity"] == f"{data['rung1']['fidelity_vs_gemini_2_5_flash']:.4f}"
    assert int(got["vernierHsixNGold"]) == int(got["vernierHsixNCal"]) + int(got["vernierHsixNEval"])
    by_scenario = {e["scenario"]: e for e in m["model1_epic_k37_grid"]}
    for scenario, suffix in (("low_0.02", "Low"), ("matched_ego_anova", "Matched"), ("high_0.10", "High")):
        sizing = by_scenario[scenario]["gold_per_arm_to_exclude_published"]
        want = str(sizing["gold_per_arm"]) if sizing["achievable_by_labelling_alone"] else "unachievable"
        assert got[f"vernierMOneGold{suffix}"] == want
        assert got[f"vernierMOneFloor{suffix}"] == f"{_m1_floor_pp(by_scenario[scenario]):.2f}"


def test_extra_gold_macros_are_the_sizing_minus_the_gold_already_held(data: dict[str, Any]) -> None:
    """The conclusion's 'additional labels' range is arithmetic on two files, not a typed figure."""
    got = _macro_table(_macros(data))
    prev = data["margin"]["vendor_full_arm"]["prevalence"]
    have = [prev[c]["manipulation"]["n_gold"] for c in ("egocentric-10k", "epic-kitchens-100")]
    lo, hi = int(got["vernierGoldPerArmLo"]), int(got["vernierGoldPerArmHi"])
    assert lo <= hi
    assert int(got["vernierExtraGoldTotalLo"]) == sum(max(0, lo - h) for h in have)
    assert int(got["vernierExtraGoldTotalHi"]) == sum(max(0, hi - h) for h in have)
    assert int(got["vernierExtraGoldPerArmLo"]) == max(0, lo - max(have))
    assert int(got["vernierExtraGoldPerArmHi"]) == max(0, hi - min(have))


def test_model1_floor_prefers_the_dynamic_floor_wherever_it_is_reported() -> None:
    key = "unlabelled_plus_gold_cluster_floor_half_width_pp"
    frozen = {"gold_per_arm_to_exclude_published": {"floor_half_width_pp": 2.5}}
    assert _m1_floor_pp(frozen) == 2.5
    in_sizing = {"gold_per_arm_to_exclude_published": {"floor_half_width_pp": 2.5, key: 3.25}}
    assert _m1_floor_pp(in_sizing) == 3.25
    on_entry = {"gold_per_arm_to_exclude_published": {"floor_half_width_pp": 2.5}, key: 3.5}
    assert _m1_floor_pp(on_entry) == 3.5


def _stat(ac1: float, n: int = 153) -> dict[str, Any]:
    return {
        "n": n, "ac1": ac1, "ac1_ci": {"lo": ac1 - 0.0625, "hi": ac1 + 0.0625, "method": "iid"},
        "kappa": ac1 - 0.125, "raw_agreement": ac1 + 0.03125,
    }


def _with_optional_wave4_blocks(data: dict[str, Any], *, probe: bool) -> dict[str, Any]:
    """`data` plus the two optional wave4 blocks, shaped as `scripts/wave4_analysis.py` and
    `scripts/h6_a8_audit.py` write them. The values are fixtures, chosen to be exact in binary."""
    d = dict(data)
    wave4 = copy.deepcopy(data["wave4"])

    def coding(n: int) -> dict[str, Any]:
        block: dict[str, Any] = {
            "n": n,
            "constant_baseline": {"always_answers": "2", "raw_agreement": 0.75, "ac1": 0.5, "kappa": 0.0},
        }
        if probe:
            block.update(raw_agreement=0.6875, ac1=0.5625, kappa=0.25,
                         raw_agreement_minus_constant_baseline=-0.0625)
        return block

    wave4["h6_a8_baseline"] = {
        "teacher_fidelity_holdout": {"hand_count_ternary": coding(160), "hand_ge1": coding(160)},
        "human_gold_eval_split": {"hand_count_ternary": coding(48), "hand_ge1": coding(48)},
    }
    wave4["vendor_agreement_and_h5"] = {
        "judge": "gemini-2.5-flash",
        "agreement": {"hand_count": _stat(0.75), "manipulation": _stat(0.8125), "hand_ge1": _stat(0.875)},
        "H5": {
            "egocentric": {"n": 64, "n_errors": 8, "error_rate": 0.125},
            "epic_kitchens": {"n": 64, "n_errors": 4, "error_rate": 0.0625},
            "diff_pp": -6.25,
            "diff_ci_pp": {"lo": -17.5, "hi": 4.25},
            "holds": False,
        },
    }
    d["wave4"] = wave4
    return d


def test_vendor_and_h6_baseline_macros_appear_with_their_blocks(data: dict[str, Any]) -> None:
    got = _macro_table(_macros(_with_optional_wave4_blocks(data, probe=True)))
    _assert_only_unique_macros(_macros(_with_optional_wave4_blocks(data, probe=True)))
    assert got["vernierVendorEgoErr"] == "12.50"
    assert got["vernierVendorEpicErr"] == "6.25"
    assert got["vernierVendorEgoErrCount"] == "8" and got["vernierVendorEgoN"] == "64"
    assert got["vernierVendorHfiveGap"] == "\\ensuremath{-}6.25"
    assert got["vernierVendorHfiveGapLo"] == "\\ensuremath{-}17.50"
    assert got["vernierVendorHfiveGapHi"] == "+4.25"
    assert got["vernierVendorHfiveHolds"] == "fails"
    assert got["vernierVendorHandAcOne"] == "0.750"
    assert got["vernierVendorManipAcOne"] == "0.812"
    assert got["vernierVendorGeOneKappa"] == "0.750"
    assert got["vernierHsixMajority"] == "0.7500"
    assert got["vernierHsixAcOne"] == "0.562"
    assert got["vernierHsixKappa"] == "0.250"
    assert got["vernierHsixOverMajority"] == "\\ensuremath{-}6.25"
    assert got["vernierHsixGoldMajority"] == "0.7500" and got["vernierHsixGoldN"] == "48"


def test_probe_figures_are_undefined_when_the_probe_predictions_were_not_reproduced(
    data: dict[str, Any],
) -> None:
    """No predictions file, no probe AC1: the macro must not exist, never default to something."""
    got = _macro_table(_macros(_with_optional_wave4_blocks(data, probe=False)))
    assert got["vernierHsixMajority"] == "0.7500"
    assert "vernierHsixAcOne" not in got and "vernierHsixKappa" not in got


def test_optional_macros_track_whether_their_block_is_in_the_committed_file(data: dict[str, Any]) -> None:
    got = _macro_table(_macros(data))
    assert ("vernierVendorEgoErr" in got) == ("vendor_agreement_and_h5" in data["wave4"])
    assert ("vernierHsixMajority" in got) == ("h6_a8_baseline" in data["wave4"])
    assert ("vernierRtwoGate" in got) == (data["r2"] is not None)


def test_a_present_block_with_a_missing_field_fails_by_name(data: dict[str, Any]) -> None:
    d = _with_optional_wave4_blocks(data, probe=True)
    del d["wave4"]["vendor_agreement_and_h5"]["H5"]["diff_pp"]
    with pytest.raises(KeyError, match="H5 gap"):
        _macros(d)


# ── second rater (PREREG-V2) ────────────────────────────────────────────────────────────────


def _direction(over: int, risk_over: int, under: int, risk_under: int) -> dict[str, Any]:
    def wilson(k: int, n: int) -> dict[str, float]:
        rate = 100 * k / n
        return {"rate_pct": rate, "lo_pct": max(0.0, rate - 5), "hi_pct": min(100.0, rate + 5)}

    return {
        "over": over, "at_risk_over": risk_over, "over_wilson": wilson(over, risk_over),
        "under": under, "at_risk_under": risk_under, "under_wilson": wilson(under, risk_under),
    }


def _r2_fixture(*, confirmatory: bool) -> dict[str, Any]:
    """A report shaped as `scripts/inter_rater_v2.py` writes it; values are fixtures."""

    def subset(n: int, ac1: float) -> dict[str, Any]:
        return {"n": n, "hand_count": _stat(ac1, n), "hand_ge1": _stat(ac1 + 0.0625, n),
                "manipulation": _stat(ac1 - 0.0625, n)}

    def against(n: int) -> dict[str, Any]:
        return {"n": n, "judges": {
            "gemini-2.5-flash": {"overall": {"hand_ge1": _direction(8, 32, 0, 128),
                                             "manipulation": _direction(8, 32, 4, 128)}},
            "qwen3-vl": {"overall": {"hand_ge1": _direction(4, 32, 0, 128),
                                     "manipulation": _direction(8, 32, 2, 128)}},
        }}

    r2: dict[str, Any] = {
        "raters": {"r1": "caio", "r2": "second_rater"},
        "R2_G1": {
            "status": "evaluated",
            "overall": subset(153, 0.8125),
            "per_corpus": {"G200-ego": subset(63, 0.75), "G200-epic": subset(60, 0.875),
                           "G200-ego4d": subset(30, 0.8125)},
            "batches": {
                "batch_1": subset(93, 0.8125), "batch_2": subset(60, 0.75),
                "ac1_batch_2_minus_batch_1": {"hand_count": -0.0625, "hand_ge1": -0.0625, "manipulation": -0.0625},
                "note": "batch and pace are confounded",
            },
            "decidability_gate_passed": True,
        },
        "R2_G2": {
            "status": "evaluated",
            "consensus": {"status": "evaluated", "n": 153},
            "against_r2_alone": against(153),
            "against_consensus": against(153),
            "exact_agreement_subset_descriptive": {**against(128), "note": "not consensus gold"},
        },
        "M_V2": {"status": "not_run", "why": "both raters must label every extension frame"},
    }
    if confirmatory:
        def margin(flags: dict[str, bool] | None) -> dict[str, Any]:
            return {
                "delta_pp": -1.25, "published_margin_pp": 6.5,
                "n_gold": {"G200-ego": 120, "G200-epic": 120},
                "intervals_pp": {
                    "iid_ppi": {"lo": -8.5, "hi": 6.0, "se_pp": 3.75},
                    "model1_low_0.02": {"lo": -8.75, "hi": 6.25, "se_pp": 3.75},
                    "model1_matched_ego_anova": {"lo": -9.0, "hi": 6.5, "se_pp": 4.0},
                    "model1_high_0.10": {"lo": -9.25, "hi": 6.75, "se_pp": 4.0},
                    "model2_direct_deff": {"lo": -9.5, "hi": 7.0, "se_pp": 4.25},
                },
                "verdict": None if flags is None else {"registered": flags},
            }

        excluded = {"published_margin_excluded": True, "lead_confirmed": False, "unresolved": False}
        r2["M_V2"] = {
            "status": "evaluated",
            "gold": {
                gold: {"status": "evaluated", "delta_manip": margin(excluded), "delta_ge1h": margin(None)}
                for gold in ("consensus", "r2_alone", "r1_alone")
            },
        }
    return r2


_R2_TABLES = ("inter_rater_v2", "error_direction_v2", "margin_v2_confirmatory")


def test_r2_tables_are_built_only_when_the_inter_rater_file_exists(data: dict[str, Any]) -> None:
    without = build_all({**data, "r2": None})
    assert not set(_R2_TABLES) & set(without)
    assert "vernierRtwo" not in without["macros"]
    partial = build_all({**data, "r2": _r2_fixture(confirmatory=False)})
    assert {"inter_rater_v2", "error_direction_v2"} <= set(partial)
    assert "margin_v2_confirmatory" not in partial, "no extension labels, no confirmatory table"
    full = build_all({**data, "r2": _r2_fixture(confirmatory=True)})
    assert set(_R2_TABLES) <= set(full)
    for name in _R2_TABLES:
        tex = full[name]
        assert tex.startswith("\\begin{tabular}") and tex.rstrip().endswith("\\end{tabular}")
        assert tex.count("\\toprule") == tex.count("\\bottomrule") == 1
        columns = {line.count("&") for line in tex.splitlines() if line.endswith("\\\\")}
        assert len(columns) == 1, f"{name}: ragged rows {columns}"
        assert "_" not in tex.replace("_{", ""), f"{name}: unescaped underscore"


def test_inter_rater_table_reports_every_subset_and_coding(data: dict[str, Any]) -> None:
    d = {**data, "r2": _r2_fixture(confirmatory=False)}
    tex = _inter_rater_v2(d)
    assert tex is not None
    for label in ("all frames", "Egocentric-10K", "EPIC-KITCHENS-100", "Ego4D", "batch 1", "batch 2"):
        assert tex.count(f"{label} & ") == 3, label
    assert "minus" not in tex and "confounded" not in tex, "only agreement tables are rows"
    assert "all frames & 153 & hand count, ternary & 0.812 & [0.750, 0.875] & 0.688 & 0.844 \\\\" in tex
    got = _macro_table(_macros(d))
    assert got["vernierRtwoGate"] == "passed" and got["vernierRtwoN"] == "153"
    assert got["vernierRtwoManipAcOne"] == "0.750"
    failed = copy.deepcopy(d["r2"])
    failed["R2_G1"]["decidability_gate_passed"] = False
    assert _macro_table(_macros({**data, "r2": failed}))["vernierRtwoGate"] == "failed"


def test_an_empty_subset_is_left_out_not_printed_as_zero(data: dict[str, Any]) -> None:
    r2 = _r2_fixture(confirmatory=False)
    r2["R2_G1"]["per_corpus"]["G200-ego4d"] = {"n": 0, "why_absent": "no frame in this subset"}
    tex = _inter_rater_v2({**data, "r2": r2})
    assert tex is not None and "Ego4D" not in tex


def test_r2_error_direction_and_confirmatory_tables_carry_each_gold_source(data: dict[str, Any]) -> None:
    d = {**data, "r2": _r2_fixture(confirmatory=True)}
    direction = _error_direction_v2(d)
    assert direction is not None
    for gold in ("R2 alone ($n=153$)", "consensus ($n=153$)", "R1 = R2 only ($n=128$)"):
        assert direction.count(f"{gold} & ") == 4, gold
    assert (
        "R2 alone ($n=153$) & gemini-2.5-flash & $\\geq$1 hand & 8/32 & 25.0 [20.0, 30.0] & "
        "0/128 & 0.0 [0.0, 5.0] \\\\"
    ) in direction
    margin = _margin_v2_confirmatory(d)
    assert margin is not None
    for gold in ("R2 alone", "R1 alone", "consensus"):
        assert margin.count(f"{gold} & ") == 2
    assert (
        "R2 alone & active manipulation & 120/120 & +6.50 & \\ensuremath{-}1.25 & [\\ensuremath{-}8.50, +6.00] & [\\ensuremath{-}9.00, +6.50] & "
        "[\\ensuremath{-}9.50, +7.00] & published margin excluded \\\\"
    ) in margin
    assert "$\\geq$1 hand & 120/120 & +6.50 & \\ensuremath{-}1.25 & [\\ensuremath{-}8.50, +6.00] & [\\ensuremath{-}9.00, +6.50] & [\\ensuremath{-}9.50, +7.00] & --- \\\\" in margin
    assert _margin_v2_confirmatory({**data, "r2": _r2_fixture(confirmatory=False)}) is None


def test_withheld_r2_blocks_produce_no_table_and_no_macro(data: dict[str, Any]) -> None:
    """A block the pipeline withheld with a reason is never typeset as if it were a result."""
    r2 = _r2_fixture(confirmatory=True)
    r2["R2_G1"] = {"status": "not_evaluated", "why": "a rater has not finished", "n_manifest": 153}
    r2["R2_G2"] = {"status": "withheld_pending_adjudication"}
    r2["M_V2"] = {"status": "withheld_pending_adjudication"}
    built = build_all({**data, "r2": r2})
    assert not set(_R2_TABLES) & set(built)
    assert "vernierRtwo" not in built["macros"]
    partly = _r2_fixture(confirmatory=False)
    partly["R2_G2"]["against_consensus"] = {"status": "not_evaluated", "why": "adjudication skipped"}
    direction = _error_direction_v2({**data, "r2": partly})
    assert direction is not None and "consensus (" not in direction and "R2 alone (" in direction


def test_an_r2_file_missing_the_gate_fails_instead_of_guessing(data: dict[str, Any]) -> None:
    r2 = _r2_fixture(confirmatory=False)
    del r2["R2_G1"]["decidability_gate_passed"]
    with pytest.raises(KeyError, match="decidability_gate_passed"):
        build_all({**data, "r2": r2})


# ── provenance display: the appendix that says which file is behind which table ─────────────


def test_every_generated_input_of_the_paper_sits_in_a_labelled_float(data: dict[str, Any]) -> None:
    """The provenance table points at floats by label, so each generated table or figure the
    paper inputs must be in a float that has one, and each is input once."""
    tex = data["paper_tex"]
    inputs = re.findall(r"\\input\{generated/([A-Za-z0-9_]+)\}", tex)
    assert len(inputs) == len(set(inputs)), "a generated file is input twice"
    labels = _float_labels(tex)
    assert set(inputs) - {"provenance", "macros"} == set(labels)
    assert all(kind == ("Figure" if stem.startswith("fig_") else "Table") for stem, (kind, _) in labels.items())
    with pytest.raises(ValueError, match="no .label"):
        _float_labels("\\begin{table}\\input{generated/ledger}\\end{table}")


def test_the_provenance_table_has_a_row_for_every_generated_float(data: dict[str, Any]) -> None:
    tex = _artifact_sources(data)
    labels = _float_labels(data["paper_tex"])
    for stem, (kind, label) in labels.items():
        if stem in ("artifact_sources", "source_digests"):
            continue
        row = next(line for line in tex.splitlines() if f"\\path{{{stem}.tex}}" in line)
        assert row.startswith(f"{kind}~\\ref{{{label}}} & \\pageref{{{label}}}"), row
        assert row.count("\\path{") >= 2, f"{stem}: no committed file recorded as read"
    assert "\\path{macros.tex}" in tex and "\\path{provenance.tex}" in tex


def test_recorded_sources_are_what_the_builders_read(data: dict[str, Any]) -> None:
    """Spot checks against the builders' code, and a mutation: a builder that stops finding a
    file it reads fails, so a recorded read is a real dependency."""
    read = {
        stem: {p.relative_to(_ROOT).as_posix() for p in paths}
        for stem, paths in _all_sources_read(data).items()
    }
    assert read["replication"] == {"data/e2_full_n10000.json", "data/e2_100k_eval.json"}
    assert read["margins"] == {"data/margin_exploratory.json"}
    assert read["confusion_per_corpus"] == {"space/public/data/frames.json"}
    assert "data/rung1_stored_labels.json" in read["ppi_variance"]
    assert {f"data/membership/E10k-{arm}.json" for arm in ("ego", "epic", "ego4d")} <= read["ppi_variance"]
    assert read["provenance"] == {"data/wave4_analysis.json", "MEASUREMENT_CARD.json"}
    assert all(paths for paths in read.values()), [s for s, p in read.items() if not p]
    assert export_paper_tables._disk_reads is None, "reads are logged only while being observed"
    without = {k: v for k, v in data.items() if k != "margin"}
    with pytest.raises(KeyError):
        _margins(without)


def test_printed_digests_are_the_files_on_disk(data: dict[str, Any]) -> None:
    tex = _source_digests(data)
    rows = re.findall(r"\\path\{([^}]+)\} & ([\d{},]+) & \\texttt\{([0-9a-f]{16})\} & (\d+) \\\\", tex)
    assert len(rows) == tex.count("\\path{") >= 10
    read = _all_sources_read(data)
    for rel, size, digest, n_readers in rows:
        raw = (_ROOT / rel).read_bytes()
        assert int(size.replace("{,}", "")) == len(raw), rel
        assert hashlib.sha256(raw).hexdigest()[:16] == digest, rel
        assert int(n_readers) == sum(_ROOT / rel in paths for paths in read.values()) > 0, rel
    listed = {rel for rel, *_ in rows}
    assert listed == {p.relative_to(_ROOT).as_posix() for paths in read.values() for p in paths}


def test_the_appendix_index_links_every_appendix_and_the_pdf_carries_metadata(data: dict[str, Any]) -> None:
    tex = data["paper_tex"]
    appendix = tex[tex.index("\\appendix") :]
    index = appendix[: appendix.index("\\label{tab:appindex}")]
    sections = re.findall(r"\\section\{[^}]*\}\s*\\label\{(app:[a-z]+)\}", appendix)
    assert sections and len(sections) == len(set(sections))
    for label in sections:
        assert f"\\ref{{{label}}} & \\pageref{{{label}}}" in index, label
    for table in re.findall(r"\\label\{(tab:[a-z]+)\}", appendix):
        if table != "tab:appindex":
            assert f"Table~\\ref{{{table}}}" in index, table
    preamble = tex[: tex.index("\\begin{document}")]
    for key in ("pdftitle=", "pdfauthor=", "pdfsubject=", "pdfkeywords="):
        assert key in preamble, key
    assert "hidelinks" not in preamble
    assert "\\vernierGitRev" in preamble and "\\vernierCardDigest" in preamble, "the footer's build stamp"


# ── the exporter as a program ───────────────────────────────────────────────────────────────


def test_out_writes_a_full_build_elsewhere_and_leaves_the_committed_tree_alone(
    tmp_path: Path, data: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    before = {p.name: p.read_bytes() for p in _GENERATED.glob("*.tex")}
    (tmp_path / "run_ledger.tex").write_text("retired")
    (tmp_path / "margin_v2_confirmatory.tex").write_text("left over from an older run")
    assert main(["--out", str(tmp_path)]) == 0
    capsys.readouterr()
    assert before == {p.name: p.read_bytes() for p in _GENERATED.glob("*.tex")}
    built = build_all(data)
    assert {p.stem for p in tmp_path.glob("*.tex")} == set(built) | {"provenance"}
    for name, tex in built.items():
        assert (tmp_path / f"{name}.tex").read_text() == tex
    assert not (tmp_path / "run_ledger.tex").exists()


def test_every_committed_generated_file_is_one_the_exporter_still_writes(data: dict[str, Any]) -> None:
    """A table the exporter stopped producing must not sit in the paper's input directory."""
    committed = {p.stem for p in _GENERATED.glob("*.tex")}
    assert committed <= set(build_all(data)) | {"provenance"}, committed - set(build_all(data))


def test_the_default_output_directory_is_the_papers(data: dict[str, Any]) -> None:
    assert export_paper_tables._OUT == _GENERATED


# ── provenance: the commit the paper names must be in this history ──────────────────────────


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=_ROOT)


def test_provenance_git_rev_is_ancestor_of_head() -> None:
    """The paper prints `Built from commit <rev>`. That commit has to be reachable from HEAD.

    An amend after `make paper-tables` leaves the stamped hash pointing at a commit that is
    in no branch; a reader who checks it out gets nothing, or a tree the PDF was not built
    from. Build the tables from a real commit, then commit them in a second commit; never
    amend the first.
    """
    if shutil.which("git") is None or _git("rev-parse", "--git-dir").returncode != 0:
        pytest.skip("not a git checkout")
    tex = (_GENERATED / "provenance.tex").read_text()
    match = re.search(r"\\newcommand\{\\vernierGitRev\}\{([0-9a-f]{7,40})\}", tex)
    assert match, "provenance.tex carries no \\vernierGitRev that is a commit hash"
    rev = match.group(1)
    known = _git("cat-file", "-e", f"{rev}^{{commit}}")
    assert known.returncode == 0, (
        f"\\vernierGitRev {rev} is not a commit in this repository (in a shallow clone, fetch "
        "full history first)"
    )
    ancestor = _git("merge-base", "--is-ancestor", rev, "HEAD")
    assert ancestor.returncode == 0, (
        f"\\vernierGitRev {rev} is not an ancestor of HEAD: the commit the paper says it was "
        "built from was amended or rebased away. Rerun `make paper-tables` on a real commit "
        "and commit the result separately."
    )


# ── typesetting: no line may run more than 5pt into the margin ──────────────────────────────


def _overfull_hboxes(log: str) -> list[tuple[float, str]]:
    """(points too wide, where) for every overfull horizontal box a TeX log reports."""
    found: list[tuple[float, str]] = []
    for match in re.finditer(r"Overfull \\hbox \(([0-9]+(?:\.[0-9]+)?)pt too wide\)([^\n]*)", log):
        found.append((float(match.group(1)), match.group(2).strip()))
    return found


def test_overfull_parser_reads_a_tex_log() -> None:
    log = (
        "Underfull \\hbox (badness 1210) in paragraph at lines 10--12\n"
        "Overfull \\hbox (3.25pt too wide) in paragraph at lines 40--44\n"
        "Overfull \\vbox (12.0pt too high) has occurred while \\output is active\n"
        "Overfull \\hbox (27.5pt too wide) in alignment at lines 233--240\n"
        "Overfull \\hbox (6pt too wide) detected at line 90\n"
    )
    assert _overfull_hboxes(log) == [
        (3.25, "in paragraph at lines 40--44"),
        (27.5, "in alignment at lines 233--240"),
        (6.0, "detected at line 90"),
    ]
    assert [w for w, _ in _overfull_hboxes(log) if w > _OVERFULL_LIMIT_PT] == [27.5, 6.0]
    assert _overfull_hboxes("") == []


def test_the_paper_has_no_overfull_box_beyond_five_points() -> None:
    """Runs when `paper/vernier.log` is on disk (`tectonic -X compile --keep-logs vernier.tex`)."""
    if not _PAPER_LOG.exists():
        pytest.skip("paper/vernier.log is not on disk; build the paper with --keep-logs to arm this check")
    too_wide = [
        f"{width}pt {where}"
        for width, where in _overfull_hboxes(_PAPER_LOG.read_text(errors="replace"))
        if width > _OVERFULL_LIMIT_PT
    ]
    assert not too_wide, too_wide


# ── the build stamp is a fixed point, so `make paper` then `make release` compose (D111) ────


def _stamp_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "paper" / "generated").mkdir(parents=True)
    for args in (("init", "-q"), ("config", "user.email", "t@example.invalid"), ("config", "user.name", "t")):
        subprocess.run(["git", *args], cwd=repo, check=True)
    (repo / "body.tex").write_text("one\n")
    (repo / "paper" / "generated" / "provenance.tex").write_text("\\newcommand{\\vernierGitRev}{0000000}\n")
    _commit(repo, "content")
    return repo


def _commit(repo: Path, message: str) -> str:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", message], cwd=repo, check=True)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _restamp(repo: Path) -> str:
    rev = export_paper_tables.content_revision(repo)
    (repo / "paper" / "generated" / "provenance.tex").write_text(f"\\newcommand{{\\vernierGitRev}}{{{rev}}}\n")
    return rev


def _tree_is_clean(repo: Path) -> bool:
    return not subprocess.run(
        ["git", "status", "--porcelain"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout


def test_committing_the_stamp_does_not_move_it(tmp_path: Path) -> None:
    """The defect: stamping HEAD meant the commit holding the stamp was never the one stamped,
    so a rebuild always modified `provenance.tex` and the release builder refused the tree."""
    repo = _stamp_repo(tmp_path)
    content = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    assert export_paper_tables.check_stamp(repo) == 1
    assert _restamp(repo) == content[:12]
    stamp_commit = _commit(repo, "stamp")
    assert stamp_commit != content
    assert _restamp(repo) == content[:12], "a rebuild at the stamp commit must write the same stamp"
    assert _tree_is_clean(repo)
    assert export_paper_tables.check_stamp(repo) == 0
    # A second stamp-only commit (a restamp of nothing) still does not move it.
    (repo / "paper" / "generated" / "provenance.tex").write_text("\\newcommand{\\vernierGitRev}{1111111}\n")
    _commit(repo, "a wrong stamp")
    assert export_paper_tables.check_stamp(repo) == 1
    assert _restamp(repo) == content[:12]


def test_new_content_moves_the_stamp_and_uncommitted_content_is_marked(tmp_path: Path) -> None:
    repo = _stamp_repo(tmp_path)
    _restamp(repo)
    _commit(repo, "stamp")
    (repo / "body.tex").write_text("two\n")
    assert export_paper_tables.content_revision(repo).endswith("+uncommitted")
    assert export_paper_tables.check_stamp(repo) == 1
    newer = _commit(repo, "more content")
    assert export_paper_tables.content_revision(repo) == newer[:12]
    assert export_paper_tables.check_stamp(repo) == 1, "the old stamp is stale until restamped"
    # An edit to the stamp file alone is not content: it is what a rebuild is expected to write.
    _restamp(repo)
    assert export_paper_tables.content_revision(repo) == newer[:12]


def test_a_shallow_clone_of_a_stamp_commit_keeps_the_committed_stamp(tmp_path: Path) -> None:
    """At depth 1 the stamp commit looks like the commit that added every file. The history that
    would say otherwise is absent, so the committed stamp is kept and the tree stays clean."""
    repo = _stamp_repo(tmp_path)
    stamp = _restamp(repo)
    _commit(repo, "stamp")
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", repo.as_uri(), str(shallow)], check=True)
    assert export_paper_tables.content_revision(shallow) == stamp
    assert export_paper_tables.check_stamp(shallow) == 0


def test_the_committed_stamp_names_a_tree_equal_to_head_outside_the_stamp() -> None:
    """Whatever commit the paper says it was built from, when that is the content commit its
    tree is HEAD's tree apart from the stamp file. Skipped while the stamp is stale, which is
    the state between a content commit and its stamp commit; `make check-paper-stamp` (run by
    `make release`) is what refuses that state."""
    if shutil.which("git") is None or _git("rev-parse", "--git-dir").returncode != 0:
        pytest.skip("not a git checkout")
    stamp = export_paper_tables.committed_stamp(_ROOT)
    if stamp != export_paper_tables.content_revision(_ROOT):
        pytest.skip(f"stamp {stamp} is not the content commit (mid-edit, or not yet restamped)")
    if _git("cat-file", "-e", f"{stamp}^{{commit}}").returncode != 0:
        pytest.skip("shallow clone: the stamped commit is not present")
    same = _git("diff", "--quiet", stamp or "", "HEAD", "--", ".", ":(exclude)paper/generated/provenance.tex")
    assert same.returncode == 0
