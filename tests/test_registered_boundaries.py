"""`scripts/check_registered_boundaries.py` (D121, D132, D147, D167): the committed tree passes, and each way a
post-hoc diagnostic could change a registered verdict unseen is refused.

Every mutation is made in a copy of the files the gate reads; the committed tree is not touched.
The last two tests run the real card, Space and paper generators in a copy of the repository
with the post-hoc artifacts removed or their verdict-shaped fields flipped, and require the
outputs that state registered verdicts to come out byte for byte the same.
"""

from __future__ import annotations

import json
import os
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

import check_registered_boundaries as gate  # noqa: E402
import check_reproduction  # noqa: E402
from distill_rung1 import REGISTERED_RECORD_PATH, refusal_to_replace_registered_record  # noqa: E402

_H6 = "data/rung1_distillation.json"
_ALL = "data/h6_all_labels_posthoc.json"


def _tracked() -> list[str]:
    return gate.tracked_files(_ROOT)


@pytest.fixture(scope="module")
def tracked() -> list[str]:
    return _tracked()


def _mirror(tmp: Path, tracked: list[str]) -> list[str]:
    """Copy what the gate reads: data/ outside the frozen directories, the sources, the outputs."""
    wanted = [
        p for p in tracked
        if (p.startswith("data/") and not gate._is_frozen_data(p))
        or p in (gate.CARD, gate.SPACE_STATS, gate.LOCK, gate.SECTION_LOCK, gate.REPORT_JSON, gate.REPORT_MD, "Makefile")
        or p in gate.prose_files(tracked)  # D167: rule 16 reads more than PROSE_SURFACES
        or p in gate.surface_files(tracked)
        or p in {c.path for c in gate.POSTHOC_COMPANIONS}  # D147
        or p.startswith(("scripts/", "src/vernier/", "cloud/"))
    ]
    wanted += [p for p in (gate.LOCK, gate.SECTION_LOCK, gate.REPORT_JSON, gate.REPORT_MD) if p not in wanted]
    for rel in wanted:
        (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_ROOT / rel, tmp / rel)
    return wanted


def _edit(root: Path, rel: str, change: Callable[[Any], None]) -> None:
    payload = json.loads((root / rel).read_text())
    change(payload)
    (root / rel).write_text(json.dumps(payload, indent=2))


def _findings(root: Path, tracked: list[str]) -> list[str]:
    return gate.audit(root, tracked)[1]


def test_the_committed_tree_passes_and_the_report_is_current() -> None:
    assert gate.main([]) == 0
    payload, findings = gate.audit(_ROOT, _tracked())
    assert findings == []
    assert (_ROOT / gate.REPORT_JSON).read_text() == gate.render_json(payload)
    assert (_ROOT / gate.REPORT_MD).read_text() == gate.render_md(payload)


def test_the_lock_verifies_with_sha256sum_alone() -> None:
    proc = subprocess.run(["sha256sum", "-c", "--quiet", gate.LOCK], cwd=_ROOT, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_mirror_of_the_committed_tree_passes(tmp_path: Path, tracked: list[str]) -> None:
    assert _findings(tmp_path, _mirror(tmp_path, tracked)) == []


Mutation = tuple[str, Callable[[Path], object], str]


def _append(rel: str, text: str) -> Callable[[Path], None]:
    def apply(root: Path) -> None:
        with (root / rel).open("a") as handle:
            handle.write(text)
    return apply


def _json(rel: str, change: Callable[[Any], None]) -> Callable[[Path], None]:
    return lambda root: _edit(root, rel, change)


def _set(dotted: str, value: Any) -> Callable[[Any], None]:
    def change(payload: Any) -> None:
        *parents, leaf = dotted.split(".")
        for part in parents:
            payload = payload.setdefault(part, {})
        payload[leaf] = value
    return change


def _card_claim(prefix: str, change: Callable[[dict[str, Any]], None]) -> Callable[[Any], None]:
    def apply(card: Any) -> None:
        claim = next(c for c in card["claims"] if c["statement"].startswith(prefix))
        change(claim)
    return apply


_MUTATIONS: list[Mutation] = [
    ("h6 record verdict flipped", _json(_H6, _set("holds", True)), "data/rung1_distillation.json: locked at"),
    ("h2 arm verdict flipped", _json("data/h2_design_effect.S10k-U.json", _set("h2_holds", True)), "the records disagree on `h2_holds`"),
    ("h2 responses edited", _append("data/h2_design_effect.S10k-S.S10k-S.responses.jsonl", "\n"), "responses.jsonl: locked at"),
    ("probe replaced", _append("data/rung1_probe.joblib", "x"), "data/rung1_probe.joblib: locked at"),
    ("h1 record edited", _append("data/e2_full_n10000.json", "\n"), "data/e2_full_n10000.json: locked at"),
    ("post-hoc label dropped", _json("data/cluster_posthoc.json", lambda p: p.pop("status")), "its `status` field is not 'post_hoc'"),
    ("post-hoc relabelled registered", _json(_ALL, _set("estimand", "registered")), "its `estimand` field is not"),
    ("registered record given a post-hoc label", _json(_H6, _set("status", "post_hoc")), "carries the post-hoc label field"),
    ("mixed section label dropped", _json("data/wave4_analysis.json", _set("vendor_agreement_and_h5.status", "registered")), "does not say `status: post_hoc`"),
    ("copy of the verdict altered", _json("data/h6_negative_diagnostics.json", _set("h6_verdict_unchanged.holds", True)), "the registered H6 record says False"),
    ("copy in uncertainty altered", _json("data/uncertainty_sensitivity.json", _set("abstention_calibration.probe_abstention.registered_result.floor_reached", True)), "the registered H6 record says False"),
    ("post-hoc run says H6 holds", _json(_ALL, _set("all_labels_run.holds", True)), "no decision acknowledges it"),
    ("post-hoc vendor arm says H5 holds", _json("data/wave4_analysis.json", _set("vendor_agreement_and_h5.H5.holds", True)), "no decision acknowledges it"),
    ("acknowledged divergence gone", _json(_ALL, _set("all_labels_run.floor_reached", False)), "it no longer does; remove the acknowledgement"),
    ("undeclared verdict field", _json("data/cluster_posthoc.json", _set("rerun.h2_holds", True)), "verdict-shaped field `rerun.h2_holds`"),
    ("undeclared verdict field in a supporting file", _json("data/judge_test_retest.json", _set("summary.holds", True)), "verdict-shaped field `summary.holds`"),
    ("new lookalike of the H6 record", _json("data/h6_a8_predictions.json", lambda p: p.update(holds=True, floor_reached=True)), "is not declared in LOOKALIKES"),
    ("lookalike overwritten with the record", lambda root: shutil.copyfile(root / _H6, root / "data/h6_all_labels_refit_check.json"), "byte-identical to the registered record"),
    ("card generator names a post-hoc file", _append("scripts/emit_card.py", '\n_X = "data/h6_all_labels_posthoc.json"\n'), "scripts/emit_card.py: on the path of a registered verdict"),
    ("space exporter names a post-hoc file", _append("scripts/export_space_data.py", '\n_X = "uncertainty_sensitivity.json"\n'), "scripts/export_space_data.py: on the path"),
    ("package names a post-hoc file", _append("src/vernier/models.py", '\n_X = "cluster_posthoc.json"\n'), "src/vernier/models.py: on the path"),
    ("another script reads the lookalike", _append("scripts/export_hf_dataset.py", '\n_X = "h6_all_labels_refit_check.json"\n'), "only scripts/h6_all_labels_posthoc.py"),
    ("card cites a post-hoc file", _json(gate.CARD, _card_claim("H6", lambda c: c.update(record_ref=_ALL + "#all_labels_run"))), "a claim cites the post-hoc artifact"),
    ("card says H6 holds", _json(gate.CARD, _card_claim("H6", lambda c: c.update(statement=c["statement"].replace("does not hold", "holds")))), "the claim does not say so"),
    ("card says H2 holds", _json(gate.CARD, _card_claim("H2", lambda c: c.update(statement=c["statement"].replace("H2 does NOT hold", "H2 holds")))), "the claim does not say so"),
    ("space says H2 holds", _json(gate.SPACE_STATS, _set("h2.holds", True)), "h2.holds is True"),
    ("space changes the H2 threshold", _json(gate.SPACE_STATS, _set("h2.threshold", 1.5)), "h2.threshold is 1.5"),
    ("post-hoc script repins the record", lambda root: (root / gate.H6_POSTHOC_SCRIPT).write_text((root / gate.H6_POSTHOC_SCRIPT).read_text().replace('REGISTERED_RECORD_SHA256 = "5', 'REGISTERED_RECORD_SHA256 = "6')), "is not the one in"),
    ("lock line deleted", lambda root: (root / gate.LOCK).write_text("".join(line for line in (root / gate.LOCK).read_text().splitlines(keepends=True) if _H6 not in line)), "registered, but has no line"),
]

_W4 = "data/wave4_analysis.json"
_US = "data/uncertainty_sensitivity.json"
_H3S = "prompt_variants.sweep.H3_sensitivity"


def _replace(rel: str, old: str, new: str) -> Callable[[Path], None]:
    def apply(root: Path) -> None:
        text = (root / rel).read_text()
        assert old in text, (rel, old)
        (root / rel).write_text(text.replace(old, new, 1))
    return apply


def _drop_lines(rel: str, needle: str) -> Callable[[Path], None]:
    def apply(root: Path) -> None:
        lines = (root / rel).read_text().splitlines(keepends=True)
        (root / rel).write_text("".join(line for line in lines if needle not in line))
    return apply


# D132: what rules 1 to 6 let through. Each of these passed the gate as D121 left it.
_MUTATIONS += [
    ("h4 verdict flipped in the mixed file", _json(_W4, _set("H4.holds", True)), "data/wave4_analysis.json#H4: locked at"),
    ("h5 error rate edited, verdict untouched", _json(_W4, _set("H5.egocentric.error_rate", 0.5)), "data/wave4_analysis.json#H5: locked at"),
    ("h5 direction flipped", _json(_W4, _set("H5.epic_kitchens_higher", False)), "data/wave4_analysis.json#H5: locked at"),
    ("intra-rater statistic edited", _json(_W4, _set("intra_rater.hand_count.ac1", 0.99)), "data/wave4_analysis.json#intra_rater: locked at"),
    ("ppi estimate edited", _json(_W4, lambda p: p["ppi"].update(extra=1)), "data/wave4_analysis.json#ppi: locked at"),
    ("h7 calibration edited", _json(_W4, _set("H7_calibration.hand_count.ece", 0.0)), "data/wave4_analysis.json#H7_calibration: locked at"),
    ("registered section removed", _json(_W4, lambda p: p.pop("H4")), "registered section `H4` (H4) is missing"),
    ("section lock line deleted", _drop_lines(gate.SECTION_LOCK, "wave4_analysis.json#H5"), "a registered section, but has no line"),
    ("section lock deleted", lambda root: (root / gate.SECTION_LOCK).unlink(), "docs/REGISTERED-SECTIONS.sha256 is missing"),
    ("copy of an H3 boolean altered", _json(_US, _set(f"{_H3S}.committed_manipulation_spread_at_least_5pp", True)), "the registered H3 record says False"),
    ("copy of an H3 boolean dropped", _json(_US, lambda p: p["prompt_variants"]["sweep"]["H3_sensitivity"].pop("committed_p3_glove_moves_hand_count_by_at_least_2pp")), "declared copy `prompt_variants.sweep.H3_sensitivity.committed_p3_glove"),
    ("post-hoc file restates an H3 boolean", _json("data/cluster_posthoc.json", _set("rerun.manipulation_spread_at_least_5pp", True)), "carries a registered record's verdict key"),
    ("post-hoc file restates an H1 boolean", _json("data/margin_exploratory.json", _set("rerun.within_2pp_tolerance", True)), "carries a registered record's verdict key"),
    ("the 100K check disagrees with H1 unacknowledged", _json("data/e2_100k_eval.json", _set("published_comparison.hand_eq2_rate.within_2pp_tolerance", True)), "no decision acknowledges it in ACKNOWLEDGED_BOOLEAN_DIVERGENCES"),
    ("the 100K check disagrees with H1b unacknowledged", _json("data/e2_100k_eval.json", _set("prompt_variant_comparison.p0_variants_disagree", True)), "no decision acknowledges it in ACKNOWLEDGED_BOOLEAN_DIVERGENCES"),
    ("acknowledged direction divergence gone", _json(_W4, _set("vendor_agreement_and_h5.H5.epic_kitchens_higher", True)), "it no longer does; remove the acknowledgement"),
    ("verdict under a new boolean name", _json("data/cluster_posthoc.json", _set("rerun.h2_supported", True)), "is under a key not listed in KNOWN_BOOLEANS"),
    ("verdict under a new boolean name in a list", _json("data/net_overcall_posthoc.json", lambda p: p.update(runs=[{"h4_confirmed": True}])), "boolean `runs[0].h4_confirmed` is under a key not listed"),
    ("a diagnostic flips", _json(_US, _set("clustering.arms.S10k-U.tasks.hand_ge1.worker_deff_reaches_h2_threshold_any_estimator", True)), "__report__"),
    ("space says H5 holds", _json(gate.SPACE_STATS, _set("agreement.h5.holds", True)), "`agreement.h5.holds` is True; the registered H5 record says False"),
    ("space drops its H5 verdict", _json(gate.SPACE_STATS, lambda p: p["agreement"]["h5"].pop("holds")), "declared copy `agreement.h5.holds` of a registered verdict is missing"),
    ("space gains an undeclared verdict", _json(gate.SPACE_STATS, _set("h6.holds", True)), "verdict-shaped boolean `h6.holds` is not declared in SURFACE_COPIES"),
    ("space gains an H3 verdict", _json(gate.SPACE_STATS, _set("prompt_sweep.manipulation_spread_at_least_5pp", True)), "is not declared in SURFACE_COPIES"),
    ("space shows a post-hoc diagnostic", _json(gate.SPACE_STATS, _set("h6.floor_reachable_with_wilson_bound", True)), "is a post-hoc diagnostic boolean on a surface"),
    ("card gains a diagnostic boolean", _json(gate.CARD, _set("extra.meets_floor_on_eval", True)), "MEASUREMENT_CARD.json: `extra.meets_floor_on_eval` is a post-hoc diagnostic"),
    ("a docs snapshot gains a verdict", _json("docs/PAPER-RC.json", _set("candidate.holds", True)), "docs/PAPER-RC.json: verdict-shaped boolean"),
    ("readme says H6 holds", _append("README.md", "\nOn all 153 labels H6 holds.\n"), "README.md:"),
    ("writeup says H2 is confirmed", _append("docs/WRITEUP.md", "\nH2 (the factor of two) is confirmed.\n"), "docs/WRITEUP.md:"),
    ("paper says H5 was supported", _append("paper/vernier.tex", "\nH5 was supported.\n"), "paper/vernier.tex:"),
    ("handoff says H4 passes", _append("docs/HANDOFF.md", "\nH4 passes.\n"), "docs/HANDOFF.md:"),
]

_STATS = "space/public/data/stats.json"


# D167: one mutation per clause of rules 13 to 16. Each of these passed the gate before D167;
# `docs/REGISTERED-BOUNDARY-FUZZ-BASELINE.md` is the fuzz run against that gate.
_MUTATIONS += [
    # rule 13: a verdict in another shape
    ("a registered key holds a number", _json("data/net_overcall_posthoc.json", _set("rerun.holds", 1)), "under a registered verdict key; a verdict is a boolean"),
    ("a registered key holds a string on a surface", _json("docs/PAPER-RC.json", _set("candidate.floor_reached", "yes")), "docs/PAPER-RC.json: `candidate.floor_reached` holds 'yes'"),
    ("a key names a hypothesis and holds a word", _json(_ALL, _set("rerun.h6_verdict", "confirmed")), "`rerun.h6_verdict` is 'confirmed' under a key that names a hypothesis"),
    ("a surface key names a hypothesis", _json(gate.CARD, _set("H2", "supported")), "MEASUREMENT_CARD.json: `H2` is 'supported' under a key that names a hypothesis"),
    ("a post-hoc section says status registered", _json(_W4, _set("h6_a8_baseline.status", "registered")), "`h6_a8_baseline.status` says `status: \"registered\"`; it is not declared"),
    ("a supporting file says it is confirmatory", _json("data/judge_test_retest.json", _set("estimand", "confirmatory")), "`estimand` says `estimand: \"confirmatory\"`"),
    ("a snapshot says registered true", _json("docs/AVAILABILITY.json", _set("hub.space.preregistered", True)), "`hub.space.preregistered` says `preregistered: true`"),
    ("the 100K table calls itself pre-registered", _json(_STATS, _set("h1.egocentric-100k.pre_registered", True)), "`h1.egocentric-100k.pre_registered` says `pre_registered: true`; it is not declared"),
    ("the 10K table stops saying it is pre-registered", _json(_STATS, _set("h1.egocentric-10k.pre_registered", False)), "is declared in REGISTRATION_CLAIMS and no longer says so"),
    ("the Space flips a renamed H1 boolean", _json(_STATS, _set("h1.egocentric-10k.tasks.hand_eq2.within_tolerance", True)), "`h1.egocentric-10k.tasks.hand_eq2.within_tolerance` is True; the registered H1 record says False"),
    ("the card gains a boolean under a new key", _json(gate.CARD, _set("h_all_supported", True)), "boolean `h_all_supported` is under a key not listed in SURFACE_BOOLEANS"),
    # rule 14: mixed files, and names without the suffix
    ("the mixed file gains a section", _json(_W4, _set("H5_all_frames", {"diff_pp": 6.0})), "top-level `H5_all_frames` is neither a registered section nor listed in MIXED_OTHER"),
    ("the card generator reads the vendor's H5", _replace("scripts/emit_card.py", 'h5 = wave4["H5"]', 'h5 = wave4["vendor_agreement_and_h5"]["H5"]'), "scripts/emit_card.py: on the path of a registered verdict, and names the post-hoc section `vendor_agreement_and_h5`"),
    ("a runner names a post-hoc file without its suffix", _append("scripts/distill_rung1.py", '\n_X = ("h6_all_labels_posthoc", ".json")\n'), "scripts/distill_rung1.py: on the path of a registered verdict, and names the post-hoc artifact h6_all_labels_posthoc.json"),
    # rule 15: references
    ("the H5 claim cites the vendor section", _json(gate.CARD, _card_claim("H5 ", lambda c: c.update(record_ref=f"{_W4}#vendor_agreement_and_h5.H5"))), "cites the post-hoc data/wave4_analysis.json#vendor_agreement_and_h5"),
    ("the H4 claim cites another file", _json(gate.CARD, _card_claim("H4 ", lambda c: c.update(record_ref="data/e2_100k_eval.json#published_comparison"))), "the claim that opens with H4 cites"),
    ("a second claim opens with H3", _json(gate.CARD, lambda card: card["claims"].append({**next(c for c in card["claims"] if c["statement"].startswith("H3 ")), "statement": "H3 again."})), "2 claims open with H3; expected one"),
    ("the 100K claim drops its not", _json(gate.CARD, _card_claim("Additional check", lambda c: c.update(statement=c["statement"].replace("NOT pre-registered", "pre-registered")))), "does not say `not pre-registered`"),
    ("the Space cites a post-hoc file for H4", _json(_STATS, _set("provenance.h4.claim_ref", "data/margin_exploratory.json#comparisons")), "`provenance.h4.claim_ref` cites the post-hoc data/margin_exploratory.json"),
    ("the Space cites the 100K check for H2", _json(_STATS, _set("provenance.h2.claim_ref", "data/e2_100k_eval.json#published_comparison")), "the registered record is data/h2_design_effect.S10k-S.json"),
    # rule 16: prose, wider
    ("the contracts say H6 holds", _append("CONTRACTS.md", "\nH6 holds.\n"), "CONTRACTS.md:"),
    ("a Space view says H4 holds", _append("space/src/views/Hero.tsx", "\n// H4 holds.\n"), "space/src/views/Hero.tsx:"),
    ("a post-hoc file says so in a string", _json(_ALL, _set("conclusion", "H6 holds on all 153 labels.")), "data/h6_all_labels_posthoc.json:"),
    ("a snapshot says so in a string", _json("docs/CI-RUNS.json", _set("summary", "With the vendor's labels H5 is confirmed.")), "docs/CI-RUNS.json:"),
    ("readme uses a colon", _append("README.md", "\nH5: confirmed.\n"), "says `H5: confirmed`"),
    ("readme says validated", _append("README.md", "\nH4 is validated.\n"), "says `H4 is validated`"),
    ("readme says does hold", _append("README.md", "\nHypothesis H2 does hold.\n"), "says `H2 does hold`"),
    ("readme uses code marks", _append("README.md", "\n`H6` has been met.\n"), "README.md:"),
]

# D167, rule 17: what the fuzz run against rules 1 to 16 still let through
# (that intermediate run is not committed), one mutation per clause.
_MUTATIONS += [
    ("a post-hoc file says verdict holds", _json(_ALL, _set("rerun.verdict", "holds")), "`rerun.verdict` is 'holds' under a key that says it is a verdict"),
    ("the card gains an overall verdict in a word", _json(gate.CARD, _set("overall_verdict", "confirmed")), "`overall_verdict` is 'confirmed' under a key that says it is a verdict"),
    ("the Hub card stops flagging the 100K rows", _replace(gate.HUB_EXPORT, gate.HUB_CARD_PHRASES[0], "The 100K rows are an extension."), "the Hub card's template no longer says"),
    ("the Hub card stops flagging the margin", _replace(gate.HUB_EXPORT, gate.HUB_CARD_PHRASES[1], "The"), "the Hub card's template no longer says"),
    ("readme names the hypothesis in lower case", _append("README.md", "\nh5 holds.\n"), "says `h5 holds`"),
    ("had is not a hedge", _append("README.md", "\nWe had 153 labels and H2 holds.\n"), "says `H2 holds`"),
    ("a hedge before a semicolon is another clause", _append("README.md", "\nIf a batch is dropped the count changes; H4 holds.\n"), "says `H4 holds`"),
    ("the hypothesis is the object", _append("README.md", "\nThe data confirm H4.\n"), "says `confirm H4`"),
    ("in favour of", _append("README.md", "\nThe result is in favour of H6.\n"), "says `in favour of H6`"),
    ("the verdict on it", _append("README.md", "\nThe floor is reached, so the verdict on H5 is that it holds.\n"), "says `verdict on H5 is that it holds`"),
]


_HUB = "scripts/export_hf_dataset.py"
_E100K = "data/e2_100k_eval.json"

# D172: one mutation per clause of rules 18 to 22. Each passed the gate at the eighth integrated head.
_MUTATIONS += [
    # rule 18: a name computed from literals, two halves, a pattern
    ("a runner adds two halves of a post-hoc name", _append("scripts/distill_rung1.py", '\n_X = "cluster_p" + "osthoc.json"\n'), "builds the name of the post-hoc artifact cluster_posthoc.json from parts"),
    ("a runner formats a post-hoc name", _append("scripts/e2_replication.py", '\n_X = f"{\'net_overcall\'}_{\'posthoc\'}.json"\n'), "builds the name of the post-hoc artifact net_overcall_posthoc.json from parts"),
    ("a runner keeps the halves in two variables", _append("scripts/h2_design_effect.py", '\n_A = "margin_expl"\n_B = "oratory.json"\n'), "holds the two halves `margin_expl` and `oratory` of the post-hoc artifact margin_exploratory.json"),
    ("a runner globs the post-hoc files", _append("scripts/emit_card.py", '\n_X = sorted(_DATA.glob("*posthoc*.json"))\n'), "the file pattern `*posthoc*.json` selects"),
    ("a runner globs data/ whole", _append("scripts/export_space_data.py", '\n_X = "data/*.json"\n'), "the file pattern `data/*.json` selects"),
    ("a runner builds a post-hoc section's key", _append("scripts/emit_card.py", '\n_X = "vendor_agreement" + "_and_h5"\n'), "builds the name of the post-hoc section `vendor_agreement_and_h5`"),
    ("a runner stops parsing", _append("scripts/e5_prompt_sweep.py", "\n_X = (\n"), "does not parse as Python; rule 18 cannot read it"),
    # rule 19: a boolean in a dated record
    ("a dated record gains a boolean at the top", _json("docs/AVAILABILITY.json", _set("hypothesis_holds", True)), "docs/AVAILABILITY.json: boolean `hypothesis_holds` is under a key not listed in DATED_BOOLEANS"),
    ("a dated record gains a boolean deep inside", _json("docs/PAPER-RC.json", _set("candidate.meets_registered_floor", True)), "boolean `candidate.meets_registered_floor` is under a key not listed in DATED_BOOLEANS"),
    # rule 19 by record (D179): a key another dated record is listed as carrying, the gate run whole
    ("a dated record gains another record's key", _json("docs/AVAILABILITY.json", _set("refuses", True)), "docs/AVAILABILITY.json: boolean `refuses` is under a key not listed in DATED_BOOLEANS for this record (it is listed for docs/DINOV2-OWNER-DECISION.json"),
    ("a dated record gains another record's key deep inside", _json("docs/PAPER-RC.json", _set("candidate.held", True)), "docs/PAPER-RC.json: boolean `candidate.held` is under a key not listed in DATED_BOOLEANS for this record (it is listed for docs/R2-REHEARSAL.json"),
    ("the waiver record gains the owner decision's outcome", _json("docs/HISTORY-WAIVER-CLEANUP.json", _set("closes_the_held_run", True)), "boolean `closes_the_held_run` is under a key not listed in DATED_BOOLEANS for this record (it is listed for docs/DINOV2-OWNER-DECISION.json"),
    # rule 20: what the Hub export ships
    ("the Hub export ships an unclassified file", _replace(_HUB, '    "e2_100k_eval.json",\n', '    "e2_100k_eval.json",\n    "h4_rerun.json",\n'), "ships `h4_rerun.json`, which is not a file this gate classifies"),
    ("the Hub export ships a file twice", _replace(_HUB, '    "e2_100k_eval.json",\n', '    "e2_100k_eval.json",\n    "cluster_posthoc.json",\n'), "ships `cluster_posthoc.json` 2 times"),
    ("the Hub export ships another post-hoc file", _replace(_HUB, '    "e2_100k_eval.json",\n', '    "e2_100k_eval.json",\n    "h6_all_labels_posthoc.json",\n'), "ships the post-hoc artifact `h6_all_labels_posthoc.json` with no entry in HUB_POSTHOC_SHIPPED"),
    ("the Hub export drops a registered record", _replace(_HUB, '    "h2_design_effect.S10k-U.json",\n', ""), "does not ship the registered record data/h2_design_effect.S10k-U.json"),
    ("the Hub export drops a declared post-hoc file", _replace(_HUB, '    "margin_exploratory.json",\n', ""), "HUB_POSTHOC_SHIPPED lists data/margin_exploratory.json, which scripts/export_hf_dataset.py does not ship"),
    ("the Hub export computes its list", _replace(_HUB, "_RESULT_FILES = (", "_RESULT_FILES = tuple(sorted(p.name for p in _DATA.iterdir())) or ("), "is not a tuple of string literals"),
    ("the Hub exporter reads the vendor's H5", _append(_HUB, '\n_X = "vendor_agreement_and_h5"\n'), "scripts/export_hf_dataset.py: names the post-hoc section `vendor_agreement_and_h5`"),
    # rule 21: a verdict key inside an alternative, where the record has none
    ("the 100K check gains a verdict key the record lacks", _json(_E100K, _set("published_comparison.rerun.within_2pp_tolerance", True)), "at a path the registered H1 section does not state"),
    # rule 22: a modal or a negation before a colon
    ("a modal before a colon", _append("README.md", "\nThe figures could not be clearer: H4 holds.\n"), "says `H4 holds`"),
    ("a modal before a dash", _append("docs/WRITEUP.md", "\nIt should surprise nobody -- H6 is confirmed.\n"), "says `H6 is confirmed`"),
    ("a negation before a colon, inverted form", _append("docs/HANDOFF.md", "\nThe figures could not be clearer: this verifies H4.\n"), "says `verifies H4`"),
]

# D180: one mutation per clause of rule 23. None is a line of the fuzzer's `read-heldout-2` family.
_MUTATIONS += [
    # (a) a name the module computes from constants
    ("a runner keeps a post-hoc name in three constants", _append("scripts/distill_rung1.py", '\n_A, _B, _C = "cluster_", "post", "hoc"\n_X = _A + _B + _C\n'), "builds the name of the post-hoc artifact cluster_posthoc.json from parts"),
    ("a runner pads a post-hoc name", _append("scripts/e2_replication.py", '\n_X = "%s_%s" % ("net_overcall", "posthoc")\n'), "builds the name of the post-hoc artifact net_overcall_posthoc.json from parts"),
    ("a runner slices a post-hoc name out of a longer string", _append("scripts/h2_design_effect.py", '\n_X = "xxmargin_exploratoryxx"[2:-2].upper().lower()\n'), "names the post-hoc artifact margin_exploratory.json"),
    ("a runner maps characters to a post-hoc section's key", _append("scripts/emit_card.py", '\n_K = "".join(chr(ord(c) - 1) for c in "wfoeps`bhsffnfou`boe`i6")\n'), "builds the name of the post-hoc section `vendor_agreement_and_h5`"),
    # (b) a directory listing
    ("a runner lists data/", _append("scripts/emit_card.py", '\n_X = [p for p in _DATA.iterdir() if p.suffix == ".json"]\n'), "lists a directory (`_DATA.iterdir()`) with no entry in DECLARED_LISTINGS"),
    ("a runner walks the tree", _append("scripts/e5_prompt_sweep.py", '\nimport os\n_X = list(os.walk("."))\n'), "lists a directory (`os.walk('.')`) with no entry in DECLARED_LISTINGS"),
    ("a declared listing moves to another directory", _replace("scripts/emit_card.py", '_GOLD_JUDGED_DIR = _ROOT / "data" / "gold_judged"', '_GOLD_JUDGED_DIR = _ROOT / "data"'), "lists `data`, and DECLARED_LISTINGS says `data/gold_judged`"),
    ("a declared listing is removed", _replace("scripts/export_space_data.py", '_TESTS_ROOT.rglob("test_*.py")', "[]"), "DECLARED_LISTINGS names `_TESTS_ROOT.rglob('test_*.py')` in scripts/export_space_data.py, which no longer holds it"),
    # (c) the environment
    ("a runner reads an undeclared environment variable", _append("scripts/h2_design_effect.py", '\nimport os\n_X = os.getenv("VERNIER_RESULT")\n'), "reads the environment variable `VERNIER_RESULT` with no entry in DECLARED_ENVIRONMENT"),
    ("a runner reads the environment whole", _append("scripts/export_hf_model.py", '\nimport os\n_X = dict(os.environ)\n'), "reads the environment under a name the gate cannot compute"),
]


@pytest.mark.parametrize("mutation", _MUTATIONS, ids=[m[0] for m in _MUTATIONS])
def test_each_mutation_is_refused(tmp_path: Path, tracked: list[str], mutation: Mutation) -> None:
    _name, apply, expected = mutation
    mirrored = _mirror(tmp_path, tracked)
    apply(tmp_path)
    payload, findings = gate.audit(tmp_path, mirrored)
    if expected == "__report__":  # not a finding: the committed report stops being a fresh run
        assert findings == []
        assert gate.render_md(payload) != (tmp_path / gate.REPORT_MD).read_text()
        assert gate.render_json(payload) != (tmp_path / gate.REPORT_JSON).read_text()
        return
    assert any(expected in finding for finding in findings), findings


def test_an_unclassified_artifact_is_refused(tmp_path: Path, tracked: list[str]) -> None:
    mirrored = _mirror(tmp_path, tracked)
    (tmp_path / "data/h2_factory_rerun.json").write_text('{"h2_holds": true}')
    findings = _findings(tmp_path, [*mirrored, "data/h2_factory_rerun.json"])
    assert any("data/h2_factory_rerun.json: tracked under data/ and not classified" in f for f in findings)


def test_write_adds_a_line_but_never_replaces_one(tmp_path: Path, tracked: list[str]) -> None:
    mirrored = _mirror(tmp_path, tracked)
    before = (tmp_path / gate.LOCK).read_text()
    _edit(tmp_path, _H6, _set("holds", True))
    assert gate.write_lock(tmp_path) == 0
    assert (tmp_path / gate.LOCK).read_text() == before
    assert any("locked at" in f for f in _findings(tmp_path, mirrored))
    (tmp_path / gate.LOCK).write_text("".join(line for line in before.splitlines(keepends=True) if "e5_full" not in line))
    assert gate.write_lock(tmp_path) == 1
    assert (tmp_path / gate.LOCK).read_text() == before


def test_write_adds_a_section_line_but_never_replaces_one(tmp_path: Path, tracked: list[str]) -> None:
    mirrored = _mirror(tmp_path, tracked)
    before = (tmp_path / gate.SECTION_LOCK).read_text()
    _edit(tmp_path, _W4, _set("H4.holds", True))
    assert gate.write_section_lock(tmp_path) == 0
    assert (tmp_path / gate.SECTION_LOCK).read_text() == before
    assert any("wave4_analysis.json#H4: locked at" in f for f in _findings(tmp_path, mirrored))
    _drop_lines(gate.SECTION_LOCK, "e5_full")(tmp_path)
    assert gate.write_section_lock(tmp_path) == 1
    assert (tmp_path / gate.SECTION_LOCK).read_text() == before


def test_the_section_lock_is_the_canonical_json_digest_and_ignores_formatting(tmp_path: Path, tracked: list[str]) -> None:
    import hashlib

    lock = gate.read_section_lock(_ROOT / gate.SECTION_LOCK)
    assert set(lock) == {f"{s.file}#{s.path}" for s in gate.REGISTERED_SECTIONS}
    for section in gate.REGISTERED_SECTIONS:
        content = json.loads((_ROOT / section.file).read_text())
        for part in section.path.split("."):
            content = content[part]
        canonical = json.dumps(content, sort_keys=True, separators=(",", ":")).encode()
        assert lock[f"{section.file}#{section.path}"] == hashlib.sha256(canonical).hexdigest()
    # Adding a post-hoc section beside the registered ones, or re-indenting, moves no digest.
    mirrored = _mirror(tmp_path, tracked)
    payload = json.loads((tmp_path / _W4).read_text())
    payload["a_later_post_hoc_section"] = {"status": "post_hoc", "n": 1}
    (tmp_path / _W4).write_text(json.dumps(payload, indent=4, sort_keys=True))
    assert not any("locked at" in f for f in _findings(tmp_path, mirrored))


def test_base_check_refuses_a_changed_section_even_with_a_rewritten_section_lock(tmp_path: Path, tracked: list[str]) -> None:
    _mirror(tmp_path, tracked)
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "tag", "base")
    _edit(tmp_path, _W4, _set("H5.holds", True))
    name = f"{_W4}#H5"
    digest = gate.section_digest(json.loads((tmp_path / _W4).read_text())["H5"])
    lock = tmp_path / gate.SECTION_LOCK
    lock.write_text("".join(
        f"{digest}  {name}\n" if line.endswith(f"  {name}\n") else line
        for line in lock.read_text().splitlines(keepends=True)
    ))
    _git(tmp_path, "commit", "-qam", "flip H5 and rewrite the section lock")
    sections = gate.registered_sections(tmp_path, [])
    assert gate.check_section_lock(tmp_path, sections)[0] == []  # the work-tree check alone is satisfied
    findings = gate.check_against_base(tmp_path, "base")
    assert any(f.startswith(f"{gate.SECTION_LOCK}: line removed or rewritten since base") for f in findings), findings


@pytest.mark.parametrize(
    "sentence",
    [
        "H6 does not hold.",
        "If the second rater agrees, H4 holds on both tasks.",
        "Whether H2 holds is decided by the registered records.",
        "The run would show that H6 holds only at a lower floor.",
        "H60 holds.",
        "The registered verdict is unchanged (H6 does not hold): on all labels the floor is reached.",
        "Is it true that H2 holds? No.",  # D167: refused before it
        "Registered result: floor reached no, H6 holds no.",
        "H5 is not confirmed.",
        "H4: not met.",
        # D167, rule 17
        "Nothing here confirms H4.",
        "The second batch does not support H6.",
        "The key h2_holds is false in both records.",
        "R2-H5 holds.",
        "The verdict of the post-hoc run is negative.",
        # D172, rule 22: a subordinator still reaches across a colon; a modal and a negation reach up to one
        "If the second rater agrees: H4 holds.",
        "One thing is settled: the run would show that H6 holds only at a lower floor.",
        "One thing is settled: nothing here confirms H4.",
    ],
)
def test_prose_rule_lets_negations_conditions_and_other_names_through(tmp_path: Path, tracked: list[str], sentence: str) -> None:
    mirrored = _mirror(tmp_path, tracked)
    _append("README.md", f"\n\n{sentence}\n")(tmp_path)
    assert _findings(tmp_path, mirrored) == []


def test_every_registered_boolean_is_reported_and_none_is_called_bookkeeping() -> None:
    payload, _ = gate.audit(_ROOT, _tracked())
    stated = {s["name"]: s["booleans"] for s in payload["registered_sections"]}
    assert stated["H1"] and stated["H1b"] and stated["H3"] and stated["H4"] and stated["H5"]
    keys = {path.rpartition(".")[2] for booleans in stated.values() for path in booleans}
    assert not keys & set(gate.KNOWN_BOOLEANS)
    assert not keys & gate.SECTION_BOOKKEEPING


def _git(root: Path, *args: str) -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    subprocess.run(["git", "-C", str(root), "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, env=env)


def test_base_check_refuses_a_changed_record_even_with_a_rewritten_lock(tmp_path: Path, tracked: list[str]) -> None:
    _mirror(tmp_path, tracked)
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "tag", "base")
    assert gate.check_against_base(tmp_path, "base") == []
    _edit(tmp_path, _H6, _set("holds", True))
    lock = tmp_path / gate.LOCK
    lock.write_text("".join(
        f"{gate.sha256(tmp_path / _H6)}  {_H6}\n" if line.endswith(f"  {_H6}\n") else line
        for line in lock.read_text().splitlines(keepends=True)
    ))
    _git(tmp_path, "commit", "-qam", "flip the verdict and rewrite the lock")
    assert gate.check_lock(tmp_path)[0] == []  # the work-tree check alone is satisfied
    findings = gate.check_against_base(tmp_path, "base")
    assert any(f.startswith(f"{_H6}: a registered record") for f in findings)
    assert any("line removed or rewritten since base" in f for f in findings)


def test_reproduction_steps_may_not_rewrite_a_registered_record(tmp_path: Path) -> None:
    assert set(check_reproduction.PROTECTED) == set(gate.locked_paths()) - set(gate.LOOKALIKES)
    (tmp_path / "data").mkdir()
    (tmp_path / "out.json").write_text("{}")
    (tmp_path / _H6).write_text('{"holds": false}')
    (tmp_path / "step.py").write_text(
        "from pathlib import Path\nPath('out.json').write_text('{}')\n"
        f"Path('{_H6}').write_text('{{\"holds\": true}}')\n"
    )
    step = check_reproduction.Step("post-hoc", ("step.py",), ("out.json",))
    result = check_reproduction.run_step(step, tmp_path, keep=True, protected=(_H6,))
    assert not result.ok
    assert any(d.startswith(_H6) for d in result.drifted)
    assert json.loads((tmp_path / _H6).read_text()) == {"holds": False}  # put back, even with keep


def test_a_run_on_other_gold_may_not_replace_the_registered_h6_record(tmp_path: Path) -> None:
    record = json.loads((_ROOT / REGISTERED_RECORD_PATH).read_text())
    n_cal, n_eval = record["n_calibration_gold"], record["n_eval_gold"]
    registered = _ROOT / REGISTERED_RECORD_PATH
    assert refusal_to_replace_registered_record(registered, n_cal, n_eval, registered) is None
    refusal = refusal_to_replace_registered_record(registered, n_cal + 30, n_eval + 30, registered)
    assert refusal is not None and "registered H6 record" in refusal and f"--first-n-gold {n_cal + n_eval}" in refusal
    assert refusal_to_replace_registered_record(tmp_path / "other.json", n_cal + 30, n_eval + 30, registered) is None
    assert refusal_to_replace_registered_record(tmp_path / "absent.json", 1, 1, tmp_path / "absent.json") is None


def test_the_gate_is_the_last_step_of_validate_and_in_the_ci_freeze_step() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert validate.split("##")[0].split()[-1] == "check-registered-boundaries"
    workflow = (_ROOT / ".github/workflows/ci.yml").read_text()
    assert 'python scripts/check_registered_boundaries.py --base "$base"' in workflow


def _copy_repository(tmp: Path, tracked: list[str]) -> None:
    for rel in [*tracked, gate.LOCK, gate.SECTION_LOCK, gate.REPORT_JSON, gate.REPORT_MD]:
        if rel.startswith(("space/public/thumbs", "space/src", "docs/upstream", ".github")):
            continue
        (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_ROOT / rel, tmp / rel)


def _run(root: Path, *argv: str, ok: tuple[int, ...] = (0,)) -> None:
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
    proc = subprocess.run([sys.executable, *argv], cwd=root, env=env, capture_output=True, text=True, check=False)
    assert proc.returncode in ok, (argv, proc.stdout[-2000:], proc.stderr[-2000:])


_CARD_RC = (0, 1)  # emit_card exits 1 while the verdict is NOT_VERIFIED; the bytes decide


@pytest.mark.skipif(sys.version_info[:2] != (3, 11), reason="byte identity is claimed on Python 3.11 only (D102)")
def test_card_space_and_model_card_do_not_read_any_post_hoc_artifact(tmp_path: Path, tracked: list[str]) -> None:
    """With every post-hoc file deleted, the outputs that state registered verdicts are unchanged."""
    _copy_repository(tmp_path, tracked)
    for derived in gate.DERIVED:
        if derived.kind == "post_hoc":
            (tmp_path / derived.path).unlink()
    _run(tmp_path, "scripts/emit_card.py", ok=_CARD_RC)
    _run(tmp_path, "scripts/export_space_data.py", "--stats-only")
    _run(tmp_path, "scripts/export_hf_model.py")
    assert (tmp_path / gate.CARD).read_bytes() == (_ROOT / gate.CARD).read_bytes()
    assert (tmp_path / gate.SPACE_STATS).read_bytes() == (_ROOT / gate.SPACE_STATS).read_bytes()
    exported = json.loads((tmp_path / "hf/model/rung1_distillation.json").read_text())
    assert exported == json.loads((_ROOT / _H6).read_text())


def _flip_verdict_fields(obj: Any) -> int:
    flipped = 0
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in gate.VERDICT_KEYS and isinstance(value, bool):
                obj[key] = not value
                flipped += 1
            else:
                flipped += _flip_verdict_fields(value)
    elif isinstance(obj, list):
        flipped += sum(_flip_verdict_fields(item) for item in obj)
    return flipped


@pytest.mark.skipif(sys.version_info[:2] != (3, 11), reason="byte identity is claimed on Python 3.11 only (D102)")
def test_flipping_every_post_hoc_verdict_field_changes_nothing_the_paper_prints(tmp_path: Path, tracked: list[str]) -> None:
    """The paper's generator reads post-hoc files by design. None of their verdict-shaped
    fields may reach a generated table or macro: with all of them inverted, `paper/generated`
    is the same, the build stamp's revision line aside."""
    _copy_repository(tmp_path, tracked)
    flipped = 0
    for derived in gate.DERIVED:
        if derived.kind != "post_hoc":
            continue
        payload = json.loads((tmp_path / derived.path).read_text())
        flipped += _flip_verdict_fields(payload)
        (tmp_path / derived.path).write_text(json.dumps(payload, indent=2))
    assert flipped > 0
    _run(tmp_path, "scripts/export_paper_tables.py")
    before = check_reproduction.snapshot(_ROOT, ("paper/generated",))
    after = check_reproduction.snapshot(tmp_path, ("paper/generated",))
    # source_digests.tex prints the digest of every file the generator read, so it must differ
    # for the files inverted above, and for nothing else.
    assert check_reproduction.drifted_paths(before, after) == ("paper/generated/source_digests.tex",)


def test_the_decision_log_and_the_fuzz_reports_are_not_read_as_prose(tracked: list[str]) -> None:
    # D167: the log quotes the phrasings it describes, and the fuzz report quotes its own mutants.
    read = gate.prose_files(tracked)
    assert read[: len(gate.PROSE_SURFACES)] == list(gate.PROSE_SURFACES)
    assert not set(read) & gate.PROSE_UNREAD
    for rel in ("AGENTS.md", "docs/RED-TEAM.md", "space/src/views/Hero.tsx", "scripts/export_hf_dataset.py", gate.CARD, _ALL):
        assert rel in read


def test_d158_tables_name_what_the_tree_holds() -> None:
    w4 = json.loads((_ROOT / _W4).read_text())
    sections = {s.path for s in gate.REGISTERED_SECTIONS if s.file == _W4}
    assert set(w4) == sections | set(gate.MIXED_OTHER[_W4])
    stats = json.loads((_ROOT / _STATS).read_text())
    for name, ref in gate.SPACE_PROVENANCE.items():
        assert stats["provenance"][name]["claim_ref"] == ref
    for (rel, dotted) in gate.REGISTRATION_CLAIMS:
        assert gate._at(json.loads((_ROOT / rel).read_text()), dotted) is True


# --- D172 ---------------------------------------------------------------------------------------
def _dict_paths(obj: Any, prefix: tuple[str | int, ...] = ()) -> list[tuple[str | int, ...]]:
    """Path of every object in a parsed file, the file itself first, lists descended.

    A tuple of keys and indices, not a dotted string: a key may hold a dot (`paper-v1.0`).
    """
    found = [prefix] if isinstance(obj, dict) else []
    items = obj.items() if isinstance(obj, dict) else enumerate(obj) if isinstance(obj, list) else ()
    for key, value in items:
        found.extend(_dict_paths(value, (*prefix, key)))
    return found


def _put(obj: Any, path: tuple[str | int, ...], key: str, value: Any) -> None:
    for part in path:
        obj = obj[part]
    obj[key] = value


def test_a_verdict_shaped_boolean_is_refused_inside_every_object_of_every_dated_record(tmp_path: Path, tracked: list[str]) -> None:
    """D170 left the fuzzer's surface family probing a dated record at the top and one level down.

    This asks the other half, without naming a mutant in a committed report: for every JSON
    record under docs/ the gate reads as a surface and each of the fuzzer's boolean keys, the
    key is written into every object the record holds, rules 10, 13 and 19 are run on that one
    file, and a finding must name the key at each object's path. Then the same key alone, in
    the record's first object and in its last, since a leak is one line and not a thousand.
    Nothing is sampled, so a retake that adds or drops an object changes what is probed and
    not what is expected.
    """
    sys.path.insert(0, str(_ROOT / "scripts"))
    import fuzz_registered_boundaries as fuzz  # noqa: PLC0415

    findings: list[str] = []
    booleans = gate.registered_booleans(gate.registered_sections(_ROOT, findings), gate.registered_verdicts(_ROOT, findings))
    assert findings == []
    dated = [rel for rel in gate.surface_files(tracked) if rel not in gate.SURFACE_JSON and rel not in gate.FUZZ_REPORTS]
    assert len(dated) >= 9
    (tmp_path / "docs").mkdir()

    def named(rel: str, payload: Any) -> set[str]:
        """Every path a finding of rules 10, 13 and 19 names in `rel` holding `payload`."""
        (tmp_path / rel).write_text(json.dumps(payload))
        found = [*gate.check_surfaces(tmp_path, [rel], booleans)[0], *gate.check_shapes(tmp_path, [rel], booleans)]
        return {path for finding in found if finding.startswith(f"{rel}: ") for path in re.findall(r"`([^`]+)`", finding)}

    probed = 0
    for rel in dated:
        original = json.loads((_ROOT / rel).read_text())
        assert named(rel, original) == set(), rel  # the record as committed
        parents = _dict_paths(original)
        assert () in parents and len(parents) > 1, rel
        before = {path for path, _key, _value in gate._boolean_paths(original)}
        for _kind, key, value in fuzz._INJECT_BOOL:
            payload = json.loads(json.dumps(original))
            for parent in parents:
                _put(payload, parent, key, value)
            written = [path for path, leaf, _value in gate._boolean_paths(payload) if leaf == key and path not in before]
            assert len(written) == len(parents), (rel, key)
            assert set(written) <= named(rel, payload), (rel, key, sorted(set(written) - named(rel, payload))[:3])
            probed += len(written)
            for parent in (parents[0], parents[-1]):
                payload = json.loads(json.dumps(original))
                _put(payload, parent, key, value)
                (alone,) = [path for path, leaf, _value in gate._boolean_paths(payload) if leaf == key and path not in before]
                assert alone in named(rel, payload), (rel, parent, key)
        (tmp_path / rel).unlink()
    assert probed >= len(dated) * len(fuzz._INJECT_BOOL) * 2


def _dated_keys(rel: str) -> set[str]:
    return {key for _path, key, _value in gate._boolean_paths(json.loads((_ROOT / rel).read_text()))}


def test_every_dated_boolean_key_is_in_its_own_committed_record_or_written_by_a_script(tracked: list[str]) -> None:
    """Rule 19's list holds no key that nothing emits, record by record (D179): a name left behind
    would admit it forever, and a name listed under the wrong record would admit it there."""
    dated = [rel for rel in gate.surface_files(tracked) if rel not in gate.SURFACE_JSON]
    # D185: three dated records that arrived in the tenth wave carry no boolean and have no entry; a record
    # without an entry is one in which rule 19 refuses every boolean, and the next test writes every listed key
    # into them too.
    carrying = {rel for rel in dated if _dated_keys(rel)}
    assert set(gate.DATED_BOOLEANS) == carrying, "DATED_BOOLEANS has an entry for each dated record under docs/ that carries a boolean and for nothing else"
    assert set(gate.DATED_BOOLEAN_PATTERNS) <= set(gate.DATED_BOOLEANS)
    sources = "".join((_ROOT / rel).read_text(errors="replace") for rel in tracked if rel.startswith("scripts/") and rel.endswith(".py") and rel != "scripts/check_registered_boundaries.py")
    refused = gate.VERDICT_KEYS | {k for k, bears_on in gate.KNOWN_BOOLEANS.items() if bears_on}
    for rel in sorted(carrying):
        seen = _dated_keys(rel)
        assert all(gate.dated_boolean_admitted(rel, key) for key in seen), rel
        assert gate.DATED_BOOLEANS[rel], f"{rel}: an empty entry; a record with no boolean needs none"
        for key in sorted(gate.DATED_BOOLEANS[rel] - seen):
            assert f'"{key}"' in sources, f"DATED_BOOLEANS lists `{key}` for {rel}: not in that record and written by no script"
        assert not gate.DATED_BOOLEANS[rel] & refused, rel
    for rel, pattern in gate.DATED_BOOLEAN_PATTERNS.items():
        assert any(pattern.fullmatch(key) for key in _dated_keys(rel)), f"{rel}: no key of the record matches its pattern"
        assert not any(pattern.fullmatch(key) for key in refused), rel


# --- D179: rule 19 is per record ----------------------------------------------------------------

def _rule_19(tmp_path: Path, rel: str, payload: Any) -> list[str]:
    """Rule 19's findings on `rel` holding `payload`; the registered booleans are the committed ones."""
    findings: list[str] = []
    booleans = gate.registered_booleans(gate.registered_sections(_ROOT, findings), gate.registered_verdicts(_ROOT, findings))
    assert findings == []
    (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / rel).write_text(json.dumps(payload))
    return [f for f in gate.check_surfaces(tmp_path, [rel], booleans)[0] if f.startswith(f"{rel}: boolean ")]


def test_a_boolean_key_listed_for_one_dated_record_is_refused_in_every_other(tmp_path: Path, tracked: list[str]) -> None:
    """The wave-9 verifier's nonblocking 1: `refuses`, `closes_the_held_run`, `held` and `ok` passed
    in any dated record because the list was one for all of them. Every key listed anywhere is
    written into every record that does not list it, at the top and inside an added object, true
    and false; each must be refused by name, and the finding must say whose key it is. Nothing is
    sampled."""
    dated = [rel for rel in gate.surface_files(tracked) if rel not in gate.SURFACE_JSON]
    listed = sorted({key for keys in gate.DATED_BOOLEANS.values() for key in keys})
    probed = 0
    for rel in dated:
        original = json.loads((_ROOT / rel).read_text())
        assert _rule_19(tmp_path, rel, original) == [], rel  # the record as committed
        foreign = [key for key in listed if key not in gate.DATED_BOOLEANS.get(rel, frozenset())]
        assert foreign, rel
        for value in (True, False):
            payload = json.loads(json.dumps(original))
            payload.setdefault("added", {})
            for key in foreign:
                assert key not in payload or not isinstance(payload[key], bool), (rel, key)  # else it would be listed
                payload[key] = value
                payload["added"][key] = value
            found = _rule_19(tmp_path, rel, payload)
            assert len(found) == 2 * len(foreign), rel
            for key in foreign:
                homes = sorted(other for other in dated if key in gate.DATED_BOOLEANS.get(other, frozenset()))
                for dotted in (key, f"added.{key}"):
                    (mine,) = [f for f in found if f"boolean `{dotted}` is under a key not listed in DATED_BOOLEANS for this record" in f]
                    assert f"(it is listed for {', '.join(homes)}, and a key is admitted only in its own record)" in mine
                    assert rel not in homes
            probed += 2 * len(foreign)
        # one line, not a thousand: each key the verifier named, alone
        for key in ("refuses", "closes_the_held_run", "held", "ok"):
            payload = json.loads(json.dumps(original))
            payload[key] = True
            assert bool(_rule_19(tmp_path, rel, payload)) is (key not in gate.DATED_BOOLEANS.get(rel, frozenset())), (rel, key)
    assert probed >= 2 * 2 * len(dated) * 50
    assert {rel for rel in dated if "refuses" in gate.DATED_BOOLEANS.get(rel, frozenset())} == {"docs/DINOV2-OWNER-DECISION.json"}
    assert {rel for rel in dated if "held" in gate.DATED_BOOLEANS.get(rel, frozenset())} == {"docs/R2-REHEARSAL.json"}


def test_a_key_made_from_an_observed_name_is_admitted_in_its_own_record_and_whole(tmp_path: Path, tracked: list[str]) -> None:
    dated = [rel for rel in gate.surface_files(tracked) if rel not in gate.SURFACE_JSON]
    examples = {"docs/AVAILABILITY.json": ("paper-v9.9",), "docs/DINOV2-OWNER-DECISION.json": ("through_run_1", "everything_less_run_1")}
    assert set(examples) == set(gate.DATED_BOOLEAN_PATTERNS)
    for home, keys in examples.items():
        for key in keys:
            for rel in dated:
                payload = json.loads((_ROOT / rel).read_text())
                payload.setdefault("added", {})[key] = True
                found = _rule_19(tmp_path, rel, payload)
                if rel == home:
                    assert found == [], (rel, key)
                else:
                    assert len(found) == 1 and f"`added.{key}`" in found[0] and f"(it is listed for {home}, " in found[0], (rel, key)
            # the whole key, not a part of it: a verdict's name with the pattern inside is not admitted
            for smuggled in (f"{key}_holds", f"h2_holds_{key}", f"{key}\nholds", key.upper()):
                payload = json.loads((_ROOT / home).read_text())
                payload[smuggled] = True
                assert len(_rule_19(tmp_path, home, payload)) == 1, (home, smuggled)


def test_a_dated_record_with_no_entry_is_admitted_no_boolean(tmp_path: Path) -> None:
    """A new JSON record under docs/ cannot borrow another record's keys: until it has its own entry
    every boolean in it is a finding, whatever the key."""
    rel = "docs/NEW-RECORD.json"
    assert rel not in gate.DATED_BOOLEANS and gate.surface_files([rel]) == [rel]
    listed = sorted({key for keys in gate.DATED_BOOLEANS.values() for key in keys})
    payload = {"step": dict.fromkeys(listed, True), "paper-v1.0": True, "through_run_1": False}
    found = _rule_19(tmp_path, rel, payload)
    assert len(found) == len(listed) + 2
    assert all("for this record (it is listed for docs/" in f and f"add the key under `{rel}`" in f for f in found)
    assert _rule_19(tmp_path, rel, {"n": 1, "note": "no boolean"}) == []
    # and a key listed nowhere is refused without a home being named
    (alone,) = _rule_19(tmp_path, rel, {"h2_replicates": True})
    assert "for this record. A dated record" in alone


def test_one_entry_admits_a_key_only_where_it_is_entered(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The table's semantics on a made-up table: nothing here depends on what is committed."""
    monkeypatch.setattr(gate, "DATED_BOOLEANS", {"docs/A.json": frozenset({"ran"}), "docs/B.json": frozenset({"clean", "ran"}), "docs/C.json": frozenset({"seen"})})
    monkeypatch.setattr(gate, "DATED_BOOLEAN_PATTERNS", {"docs/C.json": re.compile(r"run_\d+")})
    assert _rule_19(tmp_path, "docs/A.json", {"ran": True, "x": [{"ran": False}]}) == []
    (found,) = _rule_19(tmp_path, "docs/A.json", {"ran": True, "x": [{"clean": True}]})
    assert "boolean `x[0].clean`" in found and "(it is listed for docs/B.json, " in found
    (found,) = _rule_19(tmp_path, "docs/A.json", {"run_7": True})
    assert "(it is listed for docs/C.json, " in found
    assert _rule_19(tmp_path, "docs/C.json", {"run_7": True, "seen": False}) == []
    assert len(_rule_19(tmp_path, "docs/C.json", {"run_7x": True, "xrun_7": True, "ran": True})) == 3
    assert gate.dated_boolean_elsewhere("docs/C.json", "ran") == ["docs/A.json", "docs/B.json"]
    assert gate.dated_boolean_elsewhere("docs/D.json", "nowhere") == []
    assert not gate.dated_boolean_admitted("docs/D.json", "ran")


def test_the_hub_list_the_gate_reads_is_the_one_the_exporter_ships() -> None:
    import export_hf_dataset  # noqa: PLC0415

    assert gate.hub_result_files(_ROOT) == list(export_hf_dataset._RESULT_FILES)
    shipped = {item["path"]: item for item in gate.check_hub_export(_ROOT)[1]}
    assert {rel for rel, item in shipped.items() if item["kind"] == "post_hoc"} == set(gate.HUB_POSTHOC_SHIPPED)


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ('"a" + "b"', "ab"), ('f"{\'a\'}_b"', "a_b"), ('"".join(("a", "b"))', "ab"), ('Path("d") / "a.json"', "d/a.json"),
        ('ROOT / "data" / ("a" + "b")', "data/ab"), ('Path("a").with_suffix(".json")', "a.json"), ('"{}_{}".format("a", "b")', "a_b"),
        ('a + "b"', None), ('f"{a}_b"', None), ('"a" * 2', None), ('"{}".format(a)', None),
    ],
)
def test_fold_computes_a_string_from_literals_and_nothing_else(expression: str, expected: str | None) -> None:
    import ast  # noqa: PLC0415

    assert gate._fold(ast.parse(expression, mode="eval").body) == expected


@pytest.mark.parametrize(
    ("pattern", "selects"),
    [("*posthoc*.json", True), ("data/*.json", True), ("data/*posthoc*", True), ("*.json", False), ("*", False),
     ("data/gold_judged/G200-*.P0b.json", False), ("test_*.py", False), ("[e5] ", False), ("*exploratory*", True)],
)
def test_a_pattern_is_refused_only_when_it_selects_post_hoc_files(pattern: str, selects: bool) -> None:
    post_hoc = sorted(d.path for d in gate.DERIVED if d.kind == "post_hoc")
    others = sorted({*gate.locked_paths(), *(d.path for d in gate.DERIVED if d.kind != "post_hoc")})
    assert bool(gate._is_pattern(pattern) and gate._pattern_selects(pattern, post_hoc, others)) is selects


# --- D180: rule 23 ------------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('"%s_%s" % ("a", "b")', "a_b"), ('"cba"[::-1]', "abc"), ('"a__c".replace("__", "b")', "abc"),
        ('"".join(chr(c) for c in (97, 98))', "ab"), ('A + B', "xy"), ('"-".join([A, B] + ["z"])', "x-y-z"),
        ('bytes.fromhex("6162").decode()', "ab"), ('"ab".translate(str.maketrans("a", "b"))', "bb"), ('("a" if 1 < 2 else "b") * 2', "aa"),
        # not evaluated: a name the module does not bind once to a constant, an attribute read, a call outside the list
        ("unknown + A", None), ("A.__class__", None), ('open("x").read()', None), ('__import__("os").getcwd()', None),
        ('getattr(A, "upper")()', None), ("(lambda: A)()", None), ('"a" * 99999999', None), ('"a" * 9 * 9', None),
        ('"".join(str(i) for i in range(9999))', ""), ("len(range(99999))", None), ("[c for a in A for b in A for c in A]", None), ("A.upper", None),
    ],
)
def test_pure_evaluates_what_constants_decide_and_nothing_else(source: str, expected: str | None) -> None:
    import ast  # noqa: PLC0415

    value = gate._pure(ast.parse(source, mode="eval").body, {"A": "x", "B": "y"})
    assert (None if value is gate._MISSING else value) == expected


def test_a_name_is_a_constant_only_when_the_module_binds_it_once() -> None:
    import ast  # noqa: PLC0415

    tree = ast.parse(
        'A = "x"\nB = A + "y"\nC, D = "c", "d"\nE = "e"\nE = "f"\nROOT = here()\nDIR = ROOT / "data" / "gold"\nSUB = DIR / "x"\n'
        'def f(G="g"):\n    H = "h"\n    for I in "i":\n        pass\nimport J\nK: str = "k"\n'
    )
    env = gate._constant_names(tree)
    paths = env.pop(gate._PATHS)
    assert env == {"A": "x", "B": "xy", "C": "c", "D": "d", "H": "h", "K": "k"}
    assert paths == {"DIR": "data/gold", "SUB": "data/gold/x"}


def _facts(tmp_path: Path, text: str) -> Any:
    (tmp_path / "x.py").write_text(text)
    return gate._source_facts(tmp_path, "x.py")


def test_listings_and_environment_reads_are_found_in_every_spelling(tmp_path: Path) -> None:
    facts = _facts(
        tmp_path,
        "import ast, glob, os\nfrom os import environ, getenv, listdir\nD = ROOT / 'data'\n"
        "a = D.glob('*.json')\nb = glob.glob('data/*.json')\nc = os.listdir('data')\nd = listdir(x)\ne = list(os.scandir())\n"
        "f = ast.walk(tree)\ng = [p for p in Path(q).rglob('*')]\n"
        "h = os.environ['A']\ni = os.environ.get('B', '')\nj = getenv('C')\nk = environ\nl = os.getenv(name)\n",
    )
    assert facts.listings == (
        ("D.glob('*.json')", "data", "*.json"), ("glob.glob('data/*.json')", None, "data/*.json"), ("os.listdir('data')", "data", None),
        ("listdir(x)", None, None), ("os.scandir()", None, None), ("Path(q).rglob('*')", None, "*"),
    )
    assert facts.environment == ("*", "A", "B", "C")


def test_rule_23_passes_what_names_no_post_hoc_artifact(tmp_path: Path, tracked: list[str]) -> None:
    """The other direction: constants, formatting and a declared listing that touch nothing post hoc are not findings."""
    mirrored = _mirror(tmp_path, tracked)
    _append("scripts/h2_design_effect.py", '\n_P, _Q = "h2_design_effect", "S10k-U"\n_X = _ROOT / "data" / ("%s.%s.json" % (_P, _Q))\n_Y = "post" + "script"\n')(tmp_path)
    _append("scripts/emit_card.py", '\n_Z = sorted(_GOLD_JUDGED_DIR.glob("*.json"))\n_W = [c for c in "holds"[::-1]]\n')(tmp_path)
    assert _findings(tmp_path, mirrored) == []


def test_every_declared_listing_and_variable_is_in_the_report() -> None:
    payload = json.loads((_ROOT / gate.REPORT_JSON).read_text())
    assert [(e["source"], e["call"]) for e in payload["declared_listings"]] == [(e.source, e.call) for e in gate.DECLARED_LISTINGS]
    assert {(e["source"], e["variable"]) for e in payload["declared_environment"]} == set(gate.DECLARED_ENVIRONMENT)
    sources = set(payload["verdict_path_sources"])
    assert {e.source for e in gate.DECLARED_LISTINGS} | {s for s, _ in gate.DECLARED_ENVIRONMENT} <= sources


# --- D188: rule 24, a dated record's booleans by place; the names schema /1 of the paper-read record used -----

_READ = "docs/PAPER-READ-COVERAGE.json"
_RETIRED = ("agree", "still_there")  # what schema /1 called the two booleans the tenth verifier named (N6)
_WHERE_THE_RETIRED_STOOD = {"agree": "measured.back_references.rows[].agree", "still_there": "defects[].at_head.still_there"}
_MISPLACED = "is under a key listed for this record, at a place DATED_BOOLEAN_POSITIONS does not list for it"
_UNLISTED = "is under a key not listed in DATED_BOOLEANS for this record"


def _dated(tracked: list[str]) -> list[str]:
    return [rel for rel in gate.surface_files(tracked) if rel not in gate.SURFACE_JSON]


def _put_at(payload: Any, place: str, value: Any, key: str | None = None) -> str:
    """Write `value` at `place` (rule 24's notation), in the first item of each list; make what is missing.
    With `key`, `place` is the parent and the key is not split at its dots (`paper-v1.0`).
    Returns the dotted path the gate will name."""
    *parents, leaf = (*place.split("."), key) if key is not None else place.split(".")
    dotted: list[str] = []
    for part in parents:
        name, is_list = part.removesuffix("[]"), part.endswith("[]")
        if is_list:
            items = payload.setdefault(name, [])
            if not items or not isinstance(items[0], dict):
                items.insert(0, {})
            payload = items[0]
            dotted.append(f"{name}[0]")
        else:
            if not isinstance(payload.get(name), dict):
                payload[name] = {}
            payload = payload[name]
            dotted.append(name)
    payload[leaf] = value
    return ".".join((*dotted, leaf))


def _surface(tmp_path: Path, rel: str, payload: Any) -> list[str]:
    """Every finding of the surface check on `rel` holding `payload`, whichever rule made it."""
    findings: list[str] = []
    booleans = gate.registered_booleans(gate.registered_sections(_ROOT, findings), gate.registered_verdicts(_ROOT, findings))
    assert findings == []
    (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / rel).write_text(json.dumps(payload))
    return [f for f in gate.check_surfaces(tmp_path, [rel], booleans)[0] if f.startswith(f"{rel}: ") and "declared copy" not in f]


def test_a_record_that_pins_places_pins_every_key_at_exactly_the_places_it_holds(tracked: list[str]) -> None:
    """The table says no more than the record does: a place nothing is written at would admit a boolean there."""
    assert set(gate.DATED_BOOLEAN_POSITIONS) == {_READ}
    for rel, pinned in gate.DATED_BOOLEAN_POSITIONS.items():
        assert rel in _dated(tracked) and rel not in gate.DATED_BOOLEAN_PATTERNS
        assert set(pinned) == set(gate.DATED_BOOLEANS[rel]), "a record with an entry pins every key it lists, and no other"
        held: dict[str, set[str]] = {}
        for dotted, key, _value in gate._boolean_paths(json.loads((_ROOT / rel).read_text())):
            held.setdefault(key, set()).add(gate.dated_boolean_position(dotted))
        assert {key: set(places) for key, places in pinned.items()} == held
        for key, places in pinned.items():
            assert places and all(place.endswith(f".{key}") for place in places), key
            assert gate.dated_boolean_places(rel, key) == places
        assert gate.dated_boolean_places(rel, "nowhere") == frozenset()
    assert gate.dated_boolean_places("docs/AVAILABILITY.json", "on_hub") is None
    assert gate.dated_boolean_position("a[0].b[12].c") == "a[].b[].c" and gate.dated_boolean_position("a.b") == "a.b"


def test_the_names_schema_1_used_are_listed_for_no_record_and_refused_in_every_one(tmp_path: Path, tracked: list[str]) -> None:
    """N6: `agree` and `still_there` say nothing of what agrees or what is there. They are in no list,
    so each is refused in every dated record, the paper-read record included and at the very place
    schema /1 wrote it, and the finding names no home for it."""
    listed = {key for keys in gate.DATED_BOOLEANS.values() for key in keys}
    assert not listed & set(_RETIRED)
    assert not any(pattern.fullmatch(key) for pattern in gate.DATED_BOOLEAN_PATTERNS.values() for key in _RETIRED)
    assert {"note_names_the_pages_citing_it", "defect_still_there"} <= gate.DATED_BOOLEANS[_READ]
    committed = {key for _dotted, key, _value in gate._boolean_paths(json.loads((_ROOT / _READ).read_text()))}
    assert not committed & set(_RETIRED)
    for rel in _dated(tracked):
        for key in _RETIRED:
            for value in (True, False):
                for place in (key, f"added.{key}", _WHERE_THE_RETIRED_STOOD[key]):
                    payload = json.loads((_ROOT / rel).read_text())
                    dotted = _put_at(payload, place, value)
                    found = _rule_19(tmp_path, rel, payload)
                    mine = [f for f in found if f"boolean `{dotted}` {_UNLISTED}. A dated record" in f]
                    assert len(mine) == 1 and "it is listed for" not in mine[0], (rel, place)
                    assert len(found) == 1 or rel != _READ, (rel, place, found)


def test_a_listed_key_is_refused_at_any_place_but_its_own(tmp_path: Path) -> None:
    """Rule 24 on the committed record: every key, true and false, at the top, in an added object, and
    at the place of every other key; admitted only where the writer puts it. Nothing is sampled."""
    pinned = gate.DATED_BOOLEAN_POSITIONS[_READ]
    original = json.loads((_ROOT / _READ).read_text())
    assert _surface(tmp_path, _READ, original) == []
    every_place = sorted({place for places in pinned.values() for place in places})
    probed = 0
    for key, own in sorted(pinned.items()):
        for value in (True, False):
            for place in sorted(own):
                payload = json.loads(json.dumps(original))
                _put_at(payload, place, value)
                assert _surface(tmp_path, _READ, payload) == [], (key, place)
            elsewhere = [key, f"added.{key}", f"summary.added[].{key}"] + [f"{place.rpartition('.')[0]}.{key}" for place in every_place]
            for place in sorted(set(elsewhere) - own):
                payload = json.loads(json.dumps(original))
                dotted = _put_at(payload, place, value)
                (found,) = _surface(tmp_path, _READ, payload)
                assert f"{_READ}: boolean `{dotted}` {_MISPLACED} (listed: {', '.join(sorted(own))})" in found, (key, place)
                probed += 1
    assert probed >= 2 * len(pinned) * len({place.rpartition('.')[0] for place in every_place})


def test_another_records_key_is_refused_at_every_pinned_place_and_this_records_keys_in_every_other(tmp_path: Path, tracked: list[str]) -> None:
    """Smuggling across records, both ways. Into the paper-read record: every key listed for another dated
    record, and a key of each pattern, at the parent of every pinned place (where a reader would take it
    for one of the record's own). Out of it: each of its keys at its own place, rebuilt inside every other
    dated record. Each is refused by name and the finding says whose key it is."""
    dated = _dated(tracked)
    pinned = gate.DATED_BOOLEAN_POSITIONS[_READ]
    parents = sorted({place.rpartition(".")[0] for places in pinned.values() for place in places})
    foreign = sorted({key for rel, keys in gate.DATED_BOOLEANS.items() if rel != _READ for key in keys} - gate.DATED_BOOLEANS[_READ])
    foreign += ["paper-v1.0", "through_run_1", "everything_less_run_1"]
    assert {"refuses", "closes_the_held_run", "held", "ok", "identical", "observed", "present", "clean"} <= set(foreign)
    original = json.loads((_ROOT / _READ).read_text())
    for parent in parents:
        payload = json.loads(json.dumps(original))
        named = parent.replace("[]", "[0]")  # the first item of each list on the way
        for key in foreign:
            assert _put_at(payload, parent, True, key) == f"{named}.{key}"
        found = _rule_19(tmp_path, _READ, payload)
        assert len(found) == len(foreign), parent
        for key in foreign:
            (mine,) = [f for f in found if f"boolean `{named}.{key}` {_UNLISTED} (it is listed for docs/" in f]
            assert _READ not in mine.split("(it is listed for ")[1].split(", and a key")[0]
    for rel in dated:
        if rel == _READ:
            continue
        for key, places in sorted(pinned.items()):
            homes = sorted(other for other in dated if key in gate.DATED_BOOLEANS.get(other, frozenset()))
            assert homes == [_READ], f"`{key}` is one record's: {homes}"
            for place in sorted(places):
                payload = json.loads((_ROOT / rel).read_text())
                dotted = _put_at(payload, place, True)
                found = _rule_19(tmp_path, rel, payload)
                (mine,) = [f for f in found if f"boolean `{dotted}` {_UNLISTED} (it is listed for {_READ}, and a key is admitted only in its own record)" in f]
                assert rel in mine


def test_a_verdict_is_not_admitted_at_a_pinned_place(tmp_path: Path) -> None:
    """The place does not launder the name: a registered verdict's key, a diagnostic's and a made-up
    outcome, each beside a boolean the record does carry."""
    pinned = gate.DATED_BOOLEAN_POSITIONS[_READ]
    original = json.loads((_ROOT / _READ).read_text())
    diagnostic = min(key for key, bears_on in gate.KNOWN_BOOLEANS.items() if bears_on)
    for place in sorted({place for places in pinned.values() for place in places}):
        parent = place.rpartition(".")[0]
        for key in ("h2_holds", "holds", "kill_gate_passes", diagnostic, "hypothesis_holds", "replicates", "agree_with_h1", "still_there_h6"):
            payload = json.loads(json.dumps(original))
            dotted = _put_at(payload, f"{parent}.{key}", True)
            found = _surface(tmp_path, _READ, payload)
            assert len(found) == 1 and f"`{dotted}`" in found[0] and _MISPLACED not in found[0], (place, key, found)


def test_rule_24_on_a_made_up_table(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The semantics alone: a pinned record admits a key at its place under any index; an unpinned record
    is held to rule 19 only; a pinned record's key with no place is admitted nowhere."""
    monkeypatch.setattr(gate, "DATED_BOOLEANS", {"docs/A.json": frozenset({"ran", "seen"}), "docs/B.json": frozenset({"ran"})})
    monkeypatch.setattr(gate, "DATED_BOOLEAN_PATTERNS", {})
    monkeypatch.setattr(gate, "DATED_BOOLEAN_POSITIONS", {"docs/A.json": {"ran": frozenset({"steps[].ran", "last.ran"})}})
    assert _surface(tmp_path, "docs/A.json", {"steps": [{"ran": True}, {"ran": False}, {"n": 1}], "last": {"ran": True}}) == []
    (found,) = _surface(tmp_path, "docs/A.json", {"steps": [{"ran": True}], "ran": True})
    assert "boolean `ran` is under a key listed for this record" in found and "(listed: last.ran, steps[].ran)" in found
    (found,) = _surface(tmp_path, "docs/A.json", {"steps": [{"inner": {"ran": True}}]})
    assert "boolean `steps[0].inner.ran`" in found
    (found,) = _surface(tmp_path, "docs/A.json", {"steps": {"ran": True}})  # an object where the place is a list's item
    assert "boolean `steps.ran`" in found
    (found,) = _surface(tmp_path, "docs/A.json", {"seen": True})
    assert "(listed: none)" in found
    assert _surface(tmp_path, "docs/B.json", {"ran": True, "deep": [{"er": {"ran": False}}]}) == []
    (found,) = _surface(tmp_path, "docs/B.json", {"steps": [{"seen": True}]})
    assert _UNLISTED in found and "(it is listed for docs/A.json, " in found


# One-word keys say least about what was observed. Those listed before D188, by record; a new one is a
# decision somebody makes here, in the open, and none is the paper-read record's.
_ONE_WORD_KEYS_LISTED_BEFORE_D188 = {
    "docs/AVAILABILITY.json": {"gated", "identical", "private"},
    "docs/DINOV2-OWNER-DECISION.json": {"avx", "avx2", "avx512bw", "avx512f", "avx512vl", "fma", "refuses"},
    "docs/HF-DATASET-LOAD.json": {"loaded"},
    "docs/HF-PUBLISH-PLAN.json": {"partial", "uploaded"},
    "docs/HISTORY-WAIVER-CLEANUP.json": {"observed", "ok", "present"},
    "docs/HISTORY-WAIVER-FOLLOWUP.json": {"authenticated", "clean", "observed", "ok", "protected"},
    "docs/HISTORY-WAIVER-OWNER-CHECK.json": {"clean", "ok", "pushed", "waived"},
    "docs/PAPER-RC.json": {"deposited", "stamped", "tagged", "uploaded"},
    "docs/PRIVACY-ABSENCE.json": {"present"},
    "docs/R2-REHEARSAL.json": {"held"},
}

# D242 admitted the red-run rehearsal record in the gate's registry. These sentence-shaped keys contain
# no underscore, so the lexical pin below treats them with the least-specific one-word keys; enter each
# explicitly, with the admitting decision, rather than letting the registry admit them silently.
_ONE_WORD_KEY_ADMISSIONS_AFTER_D188 = {
    # D304 admitted `heavyweight` as environment-provisioning classification evidence: it says
    # whether a declared validation dependency is heavyweight, never whether scientific content passed.
    "docs/HEAVYWEIGHT-ENVIRONMENT-CONTRACT.json": {
        "heavyweight": "D304",
    },
    # D337 admitted the spread-rootcause record's one-word CPU flags as machine-provenance
    # observations. They say which instruction-set flag was observed, never whether a hypothesis held.
    "docs/DINOV2-SPREADROOTCAUSE.json": {
        "avx": "D337",
        "avx2": "D337",
        "avx512bw": "D337",
        "avx512f": "D337",
        "avx512vl": "D337",
        "fma": "D337",
    },
    "docs/RED-RUN-47548913490-EVIDENCE-REHEARSAL.json": {
        "a contradictory same attempt is detected": "D242",
        "each refused wording example is refused": "D242",
        "ledger adds the run exactly once": "D242",
        "ledger and record agree after the rehearsal update": "D242",
        "run-record refuses the red head for close": "D242",
        "the order model leaves only push-3 owed": "D242",
        "the red first attempt is immutable in the hypothetical rerun control": "D242",
        "the sample final-report wording passes its own control": "D242",
        "the scratch chronology keeps the red run visible beside synthetic green runs": "D242",
    },
}


def _open_one_word_key_table() -> dict[str, set[str]]:
    table = {rel: set(keys) for rel, keys in _ONE_WORD_KEYS_LISTED_BEFORE_D188.items()}
    for rel, admissions in _ONE_WORD_KEY_ADMISSIONS_AFTER_D188.items():
        overlap = table.get(rel, set()) & set(admissions)
        if overlap:
            raise AssertionError(f"{rel}: one-word keys listed both before and after D188: {sorted(overlap)}")
        table.setdefault(rel, set()).update(admissions)
    return table


_OPEN_ONE_WORD_KEY_TABLE = _open_one_word_key_table()


def test_no_dated_record_gains_a_one_word_boolean_key() -> None:
    one_word = {rel: {key for key in keys if "_" not in key} for rel, keys in gate.DATED_BOOLEANS.items()}
    assert {rel: keys for rel, keys in one_word.items() if keys} == _OPEN_ONE_WORD_KEY_TABLE
    assert _READ not in _OPEN_ONE_WORD_KEY_TABLE
    assert all(len(key.split("_")) >= 2 for key in gate.DATED_BOOLEANS[_READ])


def test_post_d188_one_word_key_admissions_are_open_and_present() -> None:
    """The post-D188 table is machine-readable provenance, not a silent widening of rule 19."""
    decisions = (_ROOT / "docs/DECISIONS.md").read_text()
    for rel, admissions in _ONE_WORD_KEY_ADMISSIONS_AFTER_D188.items():
        assert rel in gate.DATED_BOOLEANS, rel
        assert set(admissions) <= set(gate.DATED_BOOLEANS[rel]), rel
        assert all(decision.startswith("D") and decision[1:].isdigit() for decision in admissions.values())
        assert all(f"## {decision} —" in decisions for decision in admissions.values())
        assert not set(admissions) & _ONE_WORD_KEYS_LISTED_BEFORE_D188.get(rel, set())
