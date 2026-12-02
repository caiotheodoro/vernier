"""The prose-number gate must fail when a figure in the paper is changed.

A review of paper v2.1 changed headline literals in `paper/vernier.tex` one at a time and
`scripts/check_prose_figures.py` kept exiting 0: its pins asked only that a string occur
somewhere in the file, and "9", "73" or "89" always does. Each mutation the review listed is
replayed here, against a copy of the tree, and must now fail. So must the abstract's original
"(55 more than exist)" wording, which printed a total over both arms as if it were per arm.

The mutations are regular expressions on the paper's current wording. When the wording
changes, a test here fails with "wording not found" rather than passing on nothing: move the
mutation with the sentence, do not delete it.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import check_prose_figures as gate  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent
_PAPER = "paper/vernier.tex"
_NEEDED = (
    _PAPER,
    "paper/generated/macros.tex",
    "paper/generated/provenance.tex",
    "docs/WRITEUP.md",
    "docs/blog-vernier.md",
    "space/public/data/stats.json",
    "data/e2_full_n10000.json",
    "data/e2_100k_eval.json",
    "data/e5_full_n2000.json",
    "data/wave4_analysis.json",
    "data/h2_design_effect.S10k-U.json",
    "data/h2_design_effect.S10k-S.json",
    "data/rung1_distillation.json",
    "data/margin_exploratory.json",
    "data/cluster_posthoc.json",
    "data/net_overcall_posthoc.json",
    "data/ppi_coverage_posthoc.json",
    "data/rater_review_sensitivity_posthoc.json",
    "data/judge_error_dependence_posthoc.json",
    "data/deff_jackknife_coverage_posthoc.json",
)


@pytest.fixture()
def tree(tmp_path: Path) -> Path:
    for rel in _NEEDED:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_REPO / rel, tmp_path / rel)
    return tmp_path


def _mutate(tree: Path, pattern: str, replacement: str, count: int = 0) -> int:
    path = tree / _PAPER
    text, n = re.subn(pattern, replacement, path.read_text(), count=count)
    assert n, f"wording not found in {_PAPER}: {pattern!r} -- move this mutation with the sentence"
    path.write_text(text)
    return n


def test_the_copied_tree_passes_untouched(tree: Path) -> None:
    """Otherwise every mutation below would 'fail' for a reason that is not the mutation."""
    errors, counts = gate.check_all(tree)
    assert errors == []
    assert counts["anchors"] > 60 and counts["tokens"] > 400


# (what the review changed, pattern on the paper's wording, replacement)
_REVIEW_MUTATIONS = (
    ("55 more -> 56, abstract and introduction", r"55 more in total", "56 more in total"),
    ("89 gold frames -> 88", r"89 gold frames", "88 gold frames"),
    ("89 -> 88 where it is bold", r"\\textbf\{89\} gold frames", r"\\textbf{88} gold frames"),
    ("93 to 115 -> 93 to 116", r"93 to 115", "93 to 116"),
    ("9 of 24 -> 8 of 24", r"9 of 24", "8 of 24"),
    ("p = 1.3e-8 -> 1.4e-8", r"1\.3\\times 10\^\{-8\}", r"1.4\\times 10^{-8}"),
    ("12 to 29% -> 12 to 30%", r"12 to 29\\%", r"12 to 30\\%"),
    ("intra-rater AC1 0.876 -> 0.877", r"0\.876", "0.877"),
    ("H4 AC1 0.860 -> 0.861", r"0\.860", "0.861"),
    ("2.4 hours -> 2.5 hours", r"2\.4 hours", "2.5 hours"),
    ("73 of 90 -> 74 of 90", r"73 of 90", "74 of 90"),
    ("20 of 39 -> 21 of 39", r"20 of 39", "21 of 39"),
    ("11 of 21 -> 12 of 21", r"11 of 21", "12 of 21"),
    # the review's controls, which failed before and must go on failing
    ("37.5 -> 37.6", r"37\.5", "37.6"),
    ("10.78 -> 10.79", r"10\.78", "10.79"),
    ("4.76 -> 4.77", r"4\.76", "4.77"),
)


@pytest.mark.parametrize(("what", "pattern", "replacement"), _REVIEW_MUTATIONS, ids=[m[0] for m in _REVIEW_MUTATIONS])
def test_every_mutation_the_review_listed_now_fails(tree: Path, what: str, pattern: str, replacement: str) -> None:
    _mutate(tree, pattern, replacement)
    errors, _ = gate.check_all(tree)
    assert errors, f"{what}: the paper was changed and the gate still passed"
    assert all(_PAPER in error for error in errors), errors


@pytest.mark.parametrize(("what", "pattern", "replacement"), _REVIEW_MUTATIONS, ids=[m[0] for m in _REVIEW_MUTATIONS])
def test_one_changed_occurrence_is_enough(tree: Path, what: str, pattern: str, replacement: str) -> None:
    """A figure stated three times is not safe because two copies are still right."""
    _mutate(tree, pattern, replacement, count=1)
    errors, _ = gate.check_all(tree)
    assert errors, f"{what}: one occurrence was changed and the gate still passed"


_HEADLINE_MUTATIONS = (
    ("vendor count swapped for the open judge's", r"hand on 9 of 24 at-risk", "hand on 6 of 24 at-risk"),
    ("at-risk denominator", r"0 of 129", "0 of 128"),
    ("manipulation under-calls", r"4 of 120", "5 of 120"),
    ("open-judge fraction", r"6/24 vs", "7/24 vs"),
    ("Wilson bound", r"\[21\.2, 57\.3\]", "[21.2, 57.4]"),
    ("manipulation p-value", r"3\.4\\times 10\^\{-5\}", r"3.4\\times 10^{-6}"),
    ("published rate", r"96\.42", "96.43"),
    ("design-effect range", r"1\.25 to 1\.66", "1.25 to 1.67"),
    ("factory range", r"2\.18 to 5\.65", "2.19 to 5.65"),
    ("factory widening", r"48 to 138", "48 to 139"),
    ("unlabelled arm", r"9\{,\}800-frame stored", "9{,}900-frame stored"),
    ("published margin", r"\+6\.62\$ to", "+6.63$ to"),
    ("corrected margin", r"-1\.32", "-1.33"),
    ("iid interval", r"\+8\.14", "+8.15"),
    ("cluster interval", r"-12\.07, \+9\.43", "-12.07, +9.44"),
    ("gold held", r"63 and 60 currently", "63 and 61 currently"),
    ("open-judge sizing", r"226 per arm", "227 per arm"),
    ("Model 2 sizing", r"\\textbf\{115\} frames per arm", r"\\textbf{116} frames per arm"),
    ("EPIC participants", r"37-participant", "38-participant"),
    ("open-judge cost", r"\\\$9 per", r"\\$8 per"),
    ("retest pairs", r"0 of 34", "1 of 34"),
    ("kappa", r"0\.795", "0.796"),
    ("label pool", r"29\{,\}400", "29{,}500"),
    ("a number no artifact knows, outside the headline sections", r"seed 777\)\.", "seed 777, 4321 frames)."),
)


@pytest.mark.parametrize(("what", "pattern", "replacement"), _HEADLINE_MUTATIONS, ids=[m[0] for m in _HEADLINE_MUTATIONS])
def test_other_headline_figures_are_held_too(tree: Path, what: str, pattern: str, replacement: str) -> None:
    _mutate(tree, pattern, replacement, count=1)
    errors, _ = gate.check_all(tree)
    assert errors, f"{what}: the paper was changed and the gate still passed"


def test_the_per_arm_wording_for_a_total_is_rejected(tree: Path) -> None:
    """F1: "(55 more than exist)" after "per arm" reads as 55 per arm; 55 is the two arms' sum.
    The right number in the wrong sentence must fail too."""
    n = _mutate(tree, r"55 more in total across the two\s+arms than exist", "55 more than exist")
    assert n == 2  # abstract and introduction
    errors, _ = gate.check_all(tree)
    assert any("additional iid gold, total over both arms" in error for error in errors)
    assert sum("'55' in the" in error and "is not pinned" in error for error in errors) == 2


def test_the_total_is_the_sum_over_arms_and_not_a_per_arm_figure() -> None:
    derived = gate._derived_values()
    assert derived["extra_gold_total_iid"] == (
        derived["extra_gold_per_arm_iid_lo"] + derived["extra_gold_per_arm_iid_hi"]
    )
    assert derived["extra_gold_per_arm_iid_hi"] < derived["extra_gold_total_iid"]


def test_a_new_unpinned_number_in_the_abstract_fails(tree: Path) -> None:
    _mutate(tree, r"\\end\{abstract\}", r"We also saw 9 odd frames.\n\\end{abstract}")
    errors, _ = gate.check_all(tree)
    assert any("'9' in the abstract" in error and "is not pinned" in error for error in errors)


def test_emphasis_and_line_breaks_do_not_hide_a_figure(tree: Path) -> None:
    _mutate(tree, r"\\textbf\{9 of 24\}", r"\\textbf{8 of\n24}")
    errors, _ = gate.check_all(tree)
    assert any("('8', '24')" in error for error in errors)


def test_a_figure_in_a_comment_is_not_a_claim(tree: Path) -> None:
    _mutate(tree, r"\\section\{Introduction\}", r"% draft said 8 of 24 and 12345 frames\n\\section{Introduction}")
    assert gate.check_all(tree)[0] == []


def test_an_artifact_that_moves_under_the_prose_fails(tree: Path) -> None:
    """The other direction: the per-class record changes in the result file, the paper does not."""
    path = tree / "data/wave4_analysis.json"
    data = json.loads(path.read_text())
    data["h6_a8_baseline"]["teacher_fidelity_holdout"]["hand_count_ternary"]["per_class"]["2"]["n_correct"] += 1
    path.write_text(json.dumps(data))
    errors, _ = gate.check_all(tree)
    assert any("probe per-class record" in error and "('74', '90'" in error for error in errors)


def test_the_space_copy_of_a_count_must_agree_with_the_result_file(tree: Path) -> None:
    path = tree / "space/public/data/stats.json"
    data = json.loads(path.read_text())
    data["confusion"]["error_direction"]["hand_ge1"]["over"] += 1
    path.write_text(json.dumps(data))
    errors, _ = gate.check_all(tree)
    assert any("two artifacts state one figure and disagree" in error for error in errors)


# ── the mechanics, on fixtures ──────────────────────────────────────────────────────────────


def _fixture(root: Path, prose: str, value: dict[str, object]) -> None:
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "x.json").write_text(json.dumps(value))
    (root / "doc.md").write_text(prose)


def _anchor(min_matches: int = 1) -> gate._Anchor:
    return gate._Anchor(
        "doc.md",
        "errors",
        r"(\d+) of (\d+) frames",
        ((("data/x.json", "k", "raw_int"), ("data/x.json", "n", "raw_int")),),
        min_matches=min_matches,
    )


def test_an_anchor_passes_when_the_words_carry_the_artifact_figures(tmp_path: Path) -> None:
    _fixture(tmp_path, "wrong on 9 of\n24 frames, and 9 other things\n", {"k": 9, "n": 24})
    errors: list[str] = []
    covered: dict[str, list[tuple[int, int]]] = {}
    assert gate._check_anchors(errors, (_anchor(),), tmp_path, covered) == 1
    assert errors == []
    assert len(covered["doc.md"]) == 2


def test_an_anchor_fails_where_a_bare_pin_would_pass(tmp_path: Path) -> None:
    """The F2 case in miniature: "9" still occurs in the file, the claim is wrong."""
    _fixture(tmp_path, "wrong on 8 of 24 frames, and 9 other things\n", {"k": 9, "n": 24})
    bare: list[str] = []
    gate._check_pins(bare, (("doc.md", "9", "data/x.json", "k", "raw_int"),), tmp_path)
    assert bare == []
    errors: list[str] = []
    gate._check_anchors(errors, (_anchor(),), tmp_path)
    assert "('8', '24')" in errors[0] and "the artifact wins" in errors[0]


def test_an_anchor_whose_wording_vanished_fails(tmp_path: Path) -> None:
    _fixture(tmp_path, "nothing is said about it\n", {"k": 9, "n": 24})
    errors: list[str] = []
    gate._check_anchors(errors, (_anchor(),), tmp_path)
    assert len(errors) == 1 and "dropped or reworded" in errors[0]


def test_an_anchor_can_require_every_restatement(tmp_path: Path) -> None:
    _fixture(tmp_path, "wrong on 9 of 24 frames\n", {"k": 9, "n": 24})
    errors: list[str] = []
    gate._check_anchors(errors, (_anchor(min_matches=2),), tmp_path)
    assert len(errors) == 1 and "matched 1 time(s), expected at least 2" in errors[0]


def test_a_family_member_that_is_no_longer_stated_fails(tmp_path: Path) -> None:
    _fixture(tmp_path, "wrong on 9 of 24 frames\n", {"k": 9, "n": 24, "j": 3})
    family = gate._Anchor(
        "doc.md",
        "errors",
        r"(\d+) of (\d+) frames",
        (
            (("data/x.json", "k", "raw_int"), ("data/x.json", "n", "raw_int")),
            (("data/x.json", "j", "raw_int"), ("data/x.json", "n", "raw_int")),
        ),
    )
    errors: list[str] = []
    gate._check_anchors(errors, (family,), tmp_path)
    assert len(errors) == 1 and "('3', '24')" in errors[0] and "no longer appears" in errors[0]


def test_a_pin_must_match_a_whole_number(tmp_path: Path) -> None:
    """ "9" inside "96.42" is not the figure 9; "0.69" inside "0.6933" is not 0.69."""
    assert not gate._appears_as_figure("9", "a rate of 96.42 and 19 and 2,9 and 0.9")
    assert not gate._appears_as_figure("0.69", "fidelity 0.6933")
    assert not gate._appears_as_figure("144", "2,144 workers and 2{,}144")
    assert gate._appears_as_figure("9", "over-call 9 of 24")
    assert gate._appears_as_figure("-1.02", "moves to $-1.02$.")
    assert gate._appears_as_figure("29{,}400", "the 29{,}400-label pool")


def test_bare_small_integers_cannot_be_pinned_on_the_paper() -> None:
    errors: list[str] = []
    gate._check_no_vacuous_pins(errors, ((_PAPER, "73", "data/x.json", "a", "raw_int"),))
    assert len(errors) == 1 and "constrains nothing" in errors[0]
    errors = []
    gate._check_no_vacuous_pins(errors)
    assert errors == []


def test_every_census_exemption_carries_a_reason() -> None:
    assert all(reason.strip() for _, reason in gate._CONTEXT_ALLOW)
    assert all(reason.strip() for reason in gate._PAPER_VALUE_ALLOWLIST.values())
    for pattern, _ in gate._CONTEXT_ALLOW:
        re.compile(pattern)


# --- D103: the paired test of net over-calling -------------------------------------------------

_NET_MACRO_MUTATIONS = (
    ("vendor manipulation p", r"(\\newcommand\{\\vernierNetGemManipP\})\{[^}]*\}", r"\1{0.04}"),
    ("vendor manipulation under-calls", r"(\\newcommand\{\\vernierNetGemManipUnder\})\{[^}]*\}", r"\1{0}"),
    ("smallest single-corpus p", r"(\\newcommand\{\\vernierNetMinCorpusP\})\{[^}]*\}", r"\1{0.049}"),
    ("vendor Egocentric-10K manipulation p", r"(\\newcommand\{\\vernierNetGemEgoManipP\})\{[^}]*\}", r"\1{0.031}"),
)


@pytest.mark.parametrize(("what", "pattern", "replacement"), _NET_MACRO_MUTATIONS, ids=[m[0] for m in _NET_MACRO_MUTATIONS])
def test_a_net_overcall_macro_that_leaves_its_artifact_fails(tree: Path, what: str, pattern: str, replacement: str) -> None:
    """The non-significant cells are the finding; a macro edited towards significance must fail."""
    path = tree / "paper/generated/macros.tex"
    text, n = re.subn(pattern, replacement, path.read_text())
    assert n == 1, f"macro not found: {pattern!r}"
    path.write_text(text)
    errors, _ = gate.check_all(tree)
    assert errors, f"{what}: the macro was changed and the gate still passed"


# --- D154: the paired readings under the rater's review labels (D142's artifact) ----------------

_REV_MACRO_MUTATIONS = (
    ("open judge manipulation p under review labels, made significant", "RevQwenManipP", "0.039"),
    ("open judge manipulation over-calls under review labels", "RevQwenManipOver", "10"),
    ("open judge >=1-hand tipping point", "RevQwenHandTip", "3"),
    ("open judge manipulation tipping point", "RevQwenManipTip", "4"),
    ("vendor >=1-hand tipping point", "RevGemHandTip", "8"),
    ("frames reviewed", "RevNReviewed", "153"),
)


@pytest.mark.parametrize(("what", "macro", "value"), _REV_MACRO_MUTATIONS, ids=[m[0] for m in _REV_MACRO_MUTATIONS])
def test_a_review_sensitivity_macro_that_leaves_its_artifact_fails(tree: Path, what: str, macro: str, value: str) -> None:
    """The reading that is lost, and how few frames the others rest on, are the finding; a
    macro edited towards a sturdier result must fail."""
    path = tree / "paper/generated/macros.tex"
    text, n = re.subn(rf"(\\newcommand\{{\\vernier{macro}\}})\{{[^}}]*\}}", rf"\1{{{value}}}", path.read_text())
    assert n == 1, f"macro not found: {macro}"
    path.write_text(text)
    errors, _ = gate.check_all(tree)
    assert errors, f"{what}: the macro was changed and the gate still passed"


def test_the_review_sensitivity_artifact_moving_under_the_paper_fails(tree: Path) -> None:
    path = tree / "data/rater_review_sensitivity_posthoc.json"
    text = path.read_text()
    assert text.count('"mcnemar_exact_p": 0.109375') >= 1
    path.write_text(text.replace('"mcnemar_exact_p": 0.109375', '"mcnemar_exact_p": 0.0386', 1))
    errors, _ = gate.check_all(tree)
    assert errors


def test_the_paper_dropping_a_review_sensitivity_figure_fails(tree: Path) -> None:
    """A pinned macro the paper no longer uses is a claim that was dropped unannounced."""
    _mutate(tree, r"\\vernierRevGemHandTip\{\}", "several")
    errors, _ = gate.check_all(tree)
    assert any("RevGemHandTip" in e for e in errors)


def test_the_net_overcall_artifact_moving_under_the_paper_fails(tree: Path) -> None:
    path = tree / "data/net_overcall_posthoc.json"
    path.write_text(path.read_text().replace('"under": 4,', '"under": 3,', 1))
    errors, _ = gate.check_all(tree)
    assert errors
