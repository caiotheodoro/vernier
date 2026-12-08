"""Registered-boundary gate: a post-hoc diagnostic cannot change a registered verdict unseen.

`docs/PRE-REGISTRATION.md` fixes the hypotheses; each has one record a registered run wrote
(`data/rung1_distillation.json` for H6, `data/h2_design_effect.S10k-{U,S}.json` for H2). Since
then the repository has gained post-hoc and exploratory artifacts that recompute the same
quantities on other inputs or by other methods, and some of them carry the same field names as
the records. Nothing held the two apart except each script's own care. This gate does
(`docs/DECISIONS.md` D121). It checks, from committed files only:

1. **Lock.** Every registered record, and the evidence it was computed from, matches
   `docs/REGISTERED-RECORDS.sha256`. `--write` only adds a missing line; it never replaces a
   digest. `--base REF` also fails if any commit since REF changed a locked file or removed a
   lock line. A changed verdict is therefore the record, a hand-edited lock line and (AGENTS.md
   rule 1) a decision entry, in one diff.
2. **Classification.** Every tracked file under `data/` outside the frozen directories is
   listed below as a registered record, registered evidence, post hoc, mixed or supporting. A
   new artifact fails the gate until someone says which it is.
3. **Self-labelling.** A post-hoc artifact says so in a field of its own; a file that cannot
   (`LOOKALIKES`) is pinned by digest and may be named by its one reader only.
4. **Verdict fields.** A verdict-shaped key (`holds`, `floor_reached`, `h2_holds`) outside a
   registered record is either a declared copy of the registered verdict, which must equal
   it, or a declared post-hoc alternative. An alternative that disagrees with the registered
   value has to be acknowledged here with the decision that reports it; an acknowledgement
   that no longer applies is also a finding.
5. **Read graph.** The scripts that produce or render a registered verdict name no post-hoc
   artifact. `scripts/export_paper_tables.py` reads both kinds by design and is held by the
   interference test in `tests/test_registered_boundaries.py`, not by this rule.
6. **Downstream.** The card's H2 and H6 claims cite the registered records and no claim cites
   a post-hoc file; the Space's H2 block equals the records; the digest pinned in
   `scripts/h6_all_labels_posthoc.py` equals the lock; the probe digest recorded with the
   committed predictions equals the committed probe.

The findings and everything read are written to `docs/REGISTERED-BOUNDARIES.json`, rendered
as `docs/REGISTERED-BOUNDARIES.md`; without `--write` both must equal a fresh run.

Added by D132, after an audit of what rules 1 to 6 could not see:

7. **Section lock.** `data/wave4_analysis.json` is a mixed file and has no file digest, so
   nothing held its registered sections (H4, H5, the intra-rater gate, PPI prevalence, H7).
   Each registered section is now locked by the digest of its canonical JSON in
   `docs/REGISTERED-SECTIONS.sha256`, on the same terms as rule 1: `--write` only adds a line,
   and `--base REF` fails on a removed or rewritten one.
8. **Every registered boolean.** H1, H1b and H3 state their verdicts in booleans under their
   own names (`within_2pp_tolerance`, `p0_variants_disagree`, ...), and H5 carries
   `epic_kitchens_higher` beside `holds`. Every boolean a registered section carries is now a
   verdict key. Outside its section, such a key is a declared copy, which must equal the
   record, or a declared alternative, whose disagreement must be acknowledged by a decision.
9. **Every other boolean.** A boolean in a derived artifact under a name not listed in
   `KNOWN_BOOLEANS` fails the gate until it is listed, as bookkeeping or as a diagnostic that
   bears on a named hypothesis. The second kind is printed in the report with its value, so
   a flipped diagnostic is a diff in a generated file.
10. **Surfaces.** In the card, the Space's data and the JSON snapshots under `docs/`, a
    registered boolean key is a declared copy that equals the record, and no diagnostic
    boolean appears at all.
11. **Prose.** The reader-facing files do not say that a hypothesis holds when its record
    says it does not, or the reverse, in the fixed phrasings `PROSE_AFFIRM` and `PROSE_DENY`.

Added by D147, after a branch that wrote a post-hoc caveat into the card and the Space's
`stats.json` was refused by rules 5 and 6 (D134):

12. **Post-hoc companions.** A post-hoc statement about a registered surface lives in a file of
    its own (`POSTHOC_COMPANIONS`), written by a script that is not on a registered verdict's
    path. Such a file says `status: post_hoc`; holds no boolean, no verdict key and no
    hypothesis name; and names the content digest of the card it stands beside, so a stale one
    is a finding. The reference runs one way: no registered surface and no source on a
    registered verdict's path names a companion, and a companion's writer names no registered
    surface as an output. Every JSON file under `space/public/data/` is a registered surface
    or a declared companion.

Added by D167, after `scripts/fuzz_registered_boundaries.py` wrote one leak at a time into a
copy of the tree and counted what rules 1 to 12 let through:

13. **Other shapes.** Outside a registered section, and on every surface: a registered verdict
    key holds a boolean, never a string or a number; no scalar sits under a key that names a
    hypothesis (`h6_verdict`, `H2`); nothing says it is registered or confirmatory
    (`registered: true`, `status: registered`) unless `REGISTRATION_CLAIMS` declares it. On the
    card and the Space's data every boolean is a declared copy or under a key in
    `SURFACE_BOOLEANS`.
14. **Mixed files.** Every top-level key of a mixed file is a registered section or is listed
    in `MIXED_OTHER`; a section listed there as post hoc is named by no source on the path of
    a registered verdict. Rule 5 also matches a post-hoc artifact's name without its suffix.
15. **References.** A card claim that opens with a hypothesis cites that hypothesis's record
    and nothing else, and one claim opens with it; a claim that cites anything else does not
    go without the words "not pre-registered" when it cites a file under `data/`; no `claim_ref` or `record_ref` on the card or in the Space's
    data cites a post-hoc artifact or section; the Space's provenance entries for registered
    analyses cite the records in `SPACE_PROVENANCE`.
16. **Prose, wider.** Rule 11 reads every top-level Markdown file, every top-level file under
    `docs/` except the decision log and the gates' own reports, the Space's sources, the Hub
    exporters and every JSON file rules 4 to 13 read; it knows more phrasings
    (`H5: confirmed`, `H4 is validated`, `H2 does hold`); a question is not an assertion.

17. **What the fuzz run still found (D167).** A string that affirms under a key `verdict` or
    `..._verdict` (`"verdict": "holds"`) is refused in a derived artifact and on a surface. The
    Hub dataset card's template keeps the sentences in `HUB_CARD_PHRASES` that say which of its
    figures are not pre-registered. Rule 16 reads a hypothesis name in either case, takes a
    hedge only from the clause the statement is in (a `;` ends a clause), no longer takes
    `had` or `were` for one, and knows the inverted forms (`the data confirm H4`, `in favour
    of H6`, `the verdict on H5 is that it holds`) unless the clause negates them.

Added by D172, from the survivors D167's report left to no gate. None of the five was written
from the `prose-heldout` family, whose sentences this gate is not tuned on:

18. **Read graph, computed names.** Rule 5 matched file names in source text. A Python source
    on a registered verdict's path is now also parsed: a string its expressions build from
    literals alone (`"a" + "b"`, an f-string, `"".join((...))`, `Path(...).with_suffix(...)`)
    is held to rule 5 as if it were written out; two literals that end and begin a post-hoc
    artifact's name are a finding wherever they stand; and a file pattern (`*`, `?`, `[`) is a
    finding when it names a directory and matches a post-hoc artifact, or names none and
    matches post-hoc artifacts only.
19. **Dated snapshots.** Rule 13 held every boolean on the card and in the Space's data to a
    list. The JSON records under `docs/` get the same: every boolean in one, at any depth, is
    under a key `DATED_BOOLEANS` lists for that record (what the record's writer emits) or is
    a finding. The list is per record since D179: a key listed for one record is a finding in
    any other, and a record with no entry is admitted no boolean.
20. **What the Hub export ships.** `scripts/export_hf_dataset.py`'s tuple of result files is
    read: every name is a file this gate classifies; none is listed twice; every registered
    record is shipped; a post-hoc artifact is shipped only with an entry in
    `HUB_POSTHOC_SHIPPED` naming the decision, and an entry that no longer applies is a
    finding. The exporter names no post-hoc section of a mixed file.
21. **An alternative has the record's shape.** Inside a declared alternative
    (`SECTION_ALTERNATIVES`) a boolean under a registered verdict key sits at a path the
    registered section also states, or is a finding: it would be compared with nothing.
22. **A modal does not reach across a colon.** Rule 16 took any hedge word earlier in the
    clause as a condition. `would`, `could`, `should` and `might` now hedge only what follows
    them up to a colon or a dash; `if`, `whether`, `unless`, `until` and `before` still hedge
    the whole clause. A negation before an inverted form (rule 17) reaches as far as a modal.

Added by D180, after the `read-heldout` family of the fuzz report (18 ways of computing a
post-hoc file's name, of which rules 1 to 22 refused 6) had been read. That family was the
measurement of what the read graph misses; this rule was written knowing it, so its count
under this rule is in-sample and a new family, `read-heldout-2`, takes its place. No prose rule
is changed and no sentence of `prose-heldout` was used:

23. **Read graph, evaluated.** In a Python source on a registered verdict's path:
    (a) an expression decided by literals and by names the module binds exactly once to such
    an expression is evaluated, with operators and a fixed list of pure builtins and string
    methods (`%`, slices, `replace`, `chr`, a comprehension), and every string in its value is
    held to rules 5 and 18 as if it were written out;
    (b) every call that lists a directory (`glob`, `rglob`, `iterdir`, `listdir`, `scandir`,
    `walk`) is an entry of `DECLARED_LISTINGS` naming the directory, which holds no post-hoc
    artifact and is the directory the gate computes for the call where it can compute one; the
    gate does not evaluate what a listing is filtered to, so an undeclared listing is a finding
    whatever follows it;
    (c) every environment variable read is an entry of `DECLARED_ENVIRONMENT`, and the
    environment read whole or under a name the gate cannot compute is a finding. A name given
    on a command line is not covered: it is in the Makefile or a workflow, which rule 5 does
    not read as a verdict-path source.
    An entry of either list that no longer applies is a finding.

Added by D188, from the tenth verifier's nonblocking 6 (the least specific names on rule 19's
list, `agree` and `still_there`, were one record's). No held-out family was read for it and no
prose or read-graph rule is changed:

24. **Dated booleans, by place.** Rule 19 admits a boolean by its key, anywhere in the record
    that lists the key. A record with an entry in `DATED_BOOLEAN_POSITIONS` is also held to
    where: each of its keys is admitted only at the places listed for it (the path with list
    indices left out, `defects[].at_head.defect_still_there`), so a listed key at the top of
    the record or inside an added object is a finding. A record with an entry pins every key
    it lists. Only `docs/PAPER-READ-COVERAGE.json` has an entry; in the other dated records a
    listed key is still admitted at any depth.

What this still cannot see is counted in `docs/REGISTERED-BOUNDARY-FUZZ.md`, one line per
surviving mutant with the reason it is left: a number on a surface that is not the record's
(`make check-reproduction` holds those, not this gate); a verdict in words outside the
phrasings of rules 16, 17 and 22; a post-hoc file name that exists only when the program runs
(passed in, returned by a function, read from another file, built in a loop); a mixed file read
whole; whether a diagnostic's hypothesis tag in `KNOWN_BOOLEANS` is the right one, which is a
reader's judgement.
"""

from __future__ import annotations

import argparse
import ast
import fnmatch
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
LOCK = "docs/REGISTERED-RECORDS.sha256"
REPORT_JSON = "docs/REGISTERED-BOUNDARIES.json"
REPORT_MD = "docs/REGISTERED-BOUNDARIES.md"
DECISION = "D121"

# Sealed inputs, held by scripts/check_frozen.py; not classified again here.
FROZEN_DATA_GLOBS: tuple[str, ...] = ("data/membership/*", "data/labels/*", "data/gold_judged/*")
VERDICT_KEYS: frozenset[str] = frozenset({"holds", "floor_reached", "h2_holds"})


@dataclass(frozen=True)
class Registered:
    hypothesis: str
    records: tuple[str, ...]
    runner: str
    evidence: tuple[str, ...] = ()
    verdict_fields: tuple[str, ...] = ()
    """Top-level fields of the record that state the verdict and the rule it was read against."""


@dataclass(frozen=True)
class Derived:
    """A file under `data/` that is not a registered record or its evidence."""

    path: str
    kind: str  # "post_hoc" | "mixed" | "supporting"
    decision: str
    generator: str
    label: tuple[str, Any] | None = None
    """Top-level key and the value it must hold, for a post-hoc artifact."""
    copies: tuple[tuple[str, str], ...] = ()
    """(dotted path, hypothesis): a copy of the registered verdict; must equal it."""
    alternatives: tuple[tuple[str, str], ...] = ()
    """(dotted path, hypothesis): the same rule recomputed post hoc on other inputs."""
    registered_sections: tuple[tuple[str, str], ...] = ()
    """(dotted path, hypothesis), mixed files only: where a registered verdict lives."""
    labelled_sections: tuple[tuple[str, str, Any], ...] = ()
    """(dotted path, key, value), mixed files only: a post-hoc section that must say so."""
    note: str = ""


REGISTERED: tuple[Registered, ...] = (
    Registered("H1, H1b", ("data/e2_full_n10000.json",), "scripts/e2_replication.py"),
    Registered("H3", ("data/e5_full_n2000.json",), "scripts/e5_prompt_sweep.py"),
    Registered(
        "H2",
        ("data/h2_design_effect.S10k-U.json", "data/h2_design_effect.S10k-S.json"),
        "scripts/h2_design_effect.py",
        evidence=(
            "data/h2_design_effect.S10k-U.S10k-U.responses.jsonl",
            "data/h2_design_effect.S10k-S.S10k-S.responses.jsonl",
        ),
        verdict_fields=("h2_holds", "h2_threshold", "cluster_by", "B", "seed", "prompt_variant"),
    ),
    Registered(
        "H6",
        ("data/rung1_distillation.json",),
        "scripts/distill_rung1.py",
        evidence=("data/rung1_probe.joblib",),
        verdict_fields=(
            "holds", "floor_reached", "target_floor", "target_coverage", "n_calibration_gold", "n_eval_gold",
        ),
    ),
)

DERIVED: tuple[Derived, ...] = (
    Derived("data/cluster_posthoc.json", "post_hoc", "D091", "scripts/cluster_posthoc.py", ("status", "post_hoc")),
    Derived("data/net_overcall_posthoc.json", "post_hoc", "D103", "scripts/net_overcall_posthoc.py", ("status", "post_hoc")),
    Derived(
        "data/rater_review_sensitivity_posthoc.json", "post_hoc", "D142",
        "scripts/rater_review_sensitivity_posthoc.py", ("status", "post_hoc"),
    ),
    Derived(
        "data/judge_error_dependence_posthoc.json", "post_hoc", "D158",
        "scripts/judge_error_dependence_posthoc.py", ("status", "post_hoc"),
    ),
    Derived(
        "data/deff_jackknife_coverage_posthoc.json", "post_hoc", "D182",
        "scripts/deff_jackknife_coverage_posthoc.py", ("status", "post_hoc"),
    ),
    Derived(
        "data/deff_interval_calibration_posthoc.json", "post_hoc", "D206",
        "scripts/deff_interval_calibration_posthoc.py", ("status", "post_hoc"),
    ),
    Derived("data/ppi_coverage_posthoc.json", "post_hoc", "D113", "scripts/ppi_coverage_posthoc.py", ("status", "post_hoc")),
    Derived(
        "data/ppi_coverage_profile_posthoc.json", "post_hoc", "D133", "scripts/ppi_coverage_profile_posthoc.py",
        ("status", "post_hoc"),
    ),
    Derived(
        "data/ppi_coverage_surface_posthoc.json", "post_hoc", "D155", "scripts/ppi_coverage_surface_posthoc.py",
        ("status", "post_hoc"),
    ),
    Derived("data/margin_exploratory.json", "post_hoc", "D079", "scripts/margin_analysis.py", ("estimand", "exploratory")),
    Derived(
        "data/uncertainty_sensitivity.json", "post_hoc", "D108", "scripts/uncertainty_sensitivity.py",
        ("status", "post_hoc_exploratory"),
        copies=(("abstention_calibration.probe_abstention.registered_result", "H6"),),
    ),
    Derived(
        "data/h6_negative_diagnostics.json", "post_hoc", "D104", "scripts/h6_negative_diagnostics.py",
        ("estimand", "exploratory"),
        copies=(("h6_verdict_unchanged", "H6"),),
    ),
    Derived(
        "data/h6_all_labels_posthoc.json", "post_hoc", "D114", "scripts/h6_all_labels_posthoc.py",
        ("estimand", "post_hoc_diagnostic"),
        copies=(("registered_record", "H6"),),
        alternatives=(
            ("all_labels_run", "H6"),
            ("first_batch_calibration_added_batch_evaluation", "H6"),
        ),
    ),
    Derived(
        "data/wave4_analysis.json", "mixed", "D059", "scripts/wave4_analysis.py",
        registered_sections=(("H4", "H4"), ("H5", "H5")),
        labelled_sections=(("vendor_agreement_and_h5", "status", "post_hoc"),),
        alternatives=(("vendor_agreement_and_h5.H5", "H5"),),
        note="H4, H5, the intra-rater gate, PPI prevalence and H7 are registered analyses; "
        "`vendor_agreement_and_h5` and `h6_a8_baseline` were added post hoc (D099).",
    ),
    Derived("data/h6_all_labels_refit_check.json", "post_hoc", "D114", "scripts/distill_rung1.py",
            note="see LOOKALIKES"),
    Derived("data/h6_all_labels_predictions.json", "supporting", "D114", "scripts/h6_all_labels_posthoc.py",
            note="per-frame predictions of the committed probe; input to the D114 diagnostic"),
    Derived("data/h6_a8_predictions.json", "supporting", "D099", "scripts/h6_a8_audit.py",
            note="per-frame predictions of the committed probe; input to the D099 and D104 checks"),
    Derived("data/dinov2_features_frozen.json", "supporting", "D127", "scripts/check_dinov2_reextraction.py",
            note="DINOv2 features of the frames the two prediction files above cover, pinned by digest in "
                 "scripts/distill_rung1.py; holds no label and no verdict"),
    Derived("data/e2_100k_eval.json", "supporting", "D066", "scripts/e2_replication.py",
            note="additional check, not pre-registered; the card says so in the claim"),
    Derived("data/judge_test_retest.json", "supporting", "D059", "scripts/judge_test_retest.py"),
    Derived("data/eval_baseline_comparison.json", "supporting", "D016", "scripts/compare_eval_baseline_parquets.py"),
    Derived("data/coverage_accounting.json", "supporting", "D107", "scripts/coverage_accounting.py"),
    Derived("data/coverage_upstream_probe.json", "supporting", "D107", "scripts/probe_upstream_releases.py"),
    Derived("data/rung1_stored_labels.json", "supporting", "D047", "scripts/generate_rung1_labels.py",
            note="the vendor's stored labels: the probe's training target, an input to H6"),
    Derived("data/space_thumbnails.json", "supporting", "D073", "scripts/export_space_thumbnails.py"),
)

# A post-hoc file with the registered record's own schema and no field that says what it is:
# the verbatim output of scripts/distill_rung1.py on all 153 labels (D114). Labelling it would
# stop it being that output, so it is pinned by digest and may be named by these files only.
LOOKALIKES: dict[str, tuple[str, ...]] = {
    "data/h6_all_labels_refit_check.json": (
        "scripts/h6_all_labels_posthoc.py",
        "scripts/check_registered_boundaries.py",
    ),
}

# A post-hoc alternative whose verdict-shaped field disagrees with the registered record.
# (file, dotted path to the field) -> the decision entry that reports the disagreement.
ACKNOWLEDGED_DIVERGENCES: dict[tuple[str, str], str] = {
    ("data/h6_all_labels_posthoc.json", "all_labels_run.floor_reached"): "D114",
    ("data/h6_all_labels_posthoc.json", "first_batch_calibration_added_batch_evaluation.floor_reached"): "D114",
}

# Scripts and packages on the path from a registered run to where its verdict is shown.
VERDICT_PATH_SOURCES: tuple[str, ...] = (
    "scripts/distill_rung1.py",
    "scripts/h2_design_effect.py",
    "scripts/e2_replication.py",
    "scripts/e5_prompt_sweep.py",
    "scripts/emit_card.py",
    "scripts/export_space_data.py",
    "scripts/export_hf_model.py",
    "src/vernier/*.py",  # fnmatch: `*` crosses `/`, so this is the whole package
)
_SOURCE_GLOBS: tuple[str, ...] = ("scripts/*.py", "scripts/*.sh", "src/vernier/*.py", "cloud/*.py", "Makefile")

CARD = "MEASUREMENT_CARD.json"
SPACE_STATS = "space/public/data/stats.json"
H6_POSTHOC_SCRIPT = "scripts/h6_all_labels_posthoc.py"
PROBE = "data/rung1_probe.joblib"
PROBE_DIGEST_HOLDERS: tuple[str, ...] = ("data/h6_a8_predictions.json", "data/h6_all_labels_predictions.json")


# --- D132 -------------------------------------------------------------------------------------
SECTION_LOCK = "docs/REGISTERED-SECTIONS.sha256"


@dataclass(frozen=True)
class Section:
    """One registered analysis as a dotted path inside a committed record."""

    name: str
    file: str
    path: str


REGISTERED_SECTIONS: tuple[Section, ...] = (
    Section("H1", "data/e2_full_n10000.json", "H1"),
    Section("H1b", "data/e2_full_n10000.json", "H1b"),
    Section("H3", "data/e5_full_n2000.json", "H3"),
    Section("H4", "data/wave4_analysis.json", "H4"),
    Section("H5", "data/wave4_analysis.json", "H5"),
    Section("intra-rater gate", "data/wave4_analysis.json", "intra_rater"),
    Section("PPI prevalence", "data/wave4_analysis.json", "ppi"),
    Section("H7", "data/wave4_analysis.json", "H7_calibration"),
)

# Booleans inside a registered section that describe how an interval was computed and state no
# outcome. The section lock holds them; they are not verdict keys.
SECTION_BOOKKEEPING: frozenset[str] = frozenset({"clustered"})

# (file, dotted path of one boolean) -> (registered section, path of the boolean inside it).
BOOLEAN_COPIES: dict[tuple[str, str], tuple[str, str]] = {
    ("data/uncertainty_sensitivity.json", "prompt_variants.sweep.H3_sensitivity.committed_manipulation_spread_at_least_5pp"):
        ("H3", "manipulation_spread_at_least_5pp"),
    ("data/uncertainty_sensitivity.json", "prompt_variants.sweep.H3_sensitivity.committed_p3_glove_moves_hand_count_by_at_least_2pp"):
        ("H3", "p3_glove_moves_hand_count_by_at_least_2pp"),
    ("data/uncertainty_sensitivity.json", "prompt_variants.sweep.H3_sensitivity.spread_ordering.committed_manipulation_spread_exceeds_hand_count_spread"):
        ("H3", "manipulation_spread_exceeds_hand_count_spread"),
}

# (file, dotted path of a section) -> the registered section whose rule it repeats on other
# inputs. Its booleans are compared with the registered ones at the same relative path.
SECTION_ALTERNATIVES: dict[tuple[str, str], str] = {
    ("data/e2_100k_eval.json", "published_comparison"): "H1",  # D066: the 100K release, not pre-registered
    ("data/e2_100k_eval.json", "prompt_variant_comparison"): "H1b",
    ("data/wave4_analysis.json", "vendor_agreement_and_h5.H5"): "H5",  # D099: the vendor's stored labels
}

# (file, dotted path of the boolean) -> the decision that reports the disagreement.
ACKNOWLEDGED_BOOLEAN_DIVERGENCES: dict[tuple[str, str], str] = {
    ("data/wave4_analysis.json", "vendor_agreement_and_h5.H5.epic_kitchens_higher"): "D099",
}

# Every other boolean key in a derived artifact. "" is bookkeeping: it describes an input, a
# method or a reproduction check. A hypothesis name marks a post-hoc diagnostic that bears on
# that hypothesis without being its rule; those are printed in the report with their values.
KNOWN_BOOLEANS: dict[str, str] = {
    # diagnostics
    "worker_deff_reaches_h2_threshold_any_estimator": "H2",
    "manipulation_spread_upper_bound_below_threshold": "H3",
    "glove_abs_shift_upper_bound_below_threshold": "H3",
    "manipulation_observed_spread_exceeds_hand_count_upper_bound": "H3",
    "net_overcall_significant": "error direction",
    "rejects_equal_rates": "corpus difference",
    # data/ppi_coverage_profile_posthoc.json (D133), classified at integration (D134): whether the
    # judge-free exact test's rejections outlast the largest committed gold design effect.
    "all_rejections_survive_max_committed_gold_deff": "corpus difference",
    "exact_all_rejections_survive_max_committed_gold_deff": "corpus difference",
    "floor_reachable_with_wilson_bound": "H6",
    "reaches_target_coverage": "H6",
    "optimistic_search_reaches_target_coverage": "H6",
    "meets_floor_on_eval": "H6",
    "meets_target_coverage_on_eval": "H6",
    "beats_constant_baseline": "H6",
    # data/judge_error_dependence_posthoc.json (D158): whether exact tests of the two judges'
    # independence given the rater's label reject on every / on no test (the registered
    # judge-error-dependence row; the registration pins no statistic, so no hypothesis rule).
    "independence_rejected_on_every_test": "judge independence",
    "independence_rejected_on_no_test": "judge independence",
    # The same file's `audit` block (D162): each exact test's verdict raw, after Holm and under
    # the review labels, whether an odds-ratio interval excludes one, and whether the two tasks'
    # intervals overlap. Same row of the registration, same standing: no hypothesis rule.
    "rejects": "judge independence",
    "below_alpha": "judge independence",
    "excludes_one": "judge independence",
    "quoted_manipulation_test_below_alpha_after_holm": "judge independence",
    "quoted_manipulation_test_below_alpha_under_review_labels": "judge independence",
    "tasks_differ_in_overcall_dependence": "judge independence",
    "pooled_intervals_overlap": "judge independence",
    "corpus_stratified_intervals_overlap": "judge independence",
    # bookkeeping
    "achievable_by_labelling_alone": "", "published_inside_ci": "", "published_inside": "",
    "published_inside_corrected_ci": "", "excludes_zero": "", "interval_excludes_zero": "",
    "conservative_ci_excludes_zero": "", "familywise_conservative_ci_excludes_zero": "",
    "any_contrast_distinguishable_from_zero_familywise": "", "reading_changes_calibrated": "",
    "student_t": "", "calibrated": "", "sign_flipped": "", "clustered": "", "reproduced": "",
    "threshold_selected_in_sample": "", "reproduced_through_abstention_cascade": "",
    "replayed_through_abstention_cascade": "", "retrained": "", "registered": "",
    "sha256_equals_pinned": "", "all_equal_to_replay": "",
    "fidelity_vs_gemini_2_5_flash_equals_registered": "", "hand_count_unanimous": "",
    "manipulation_unanimous": "", "identical_multiset": "", "present": "",
    "supports_inter_rater_agreement": "", "supports_intra_rater_agreement": "",
    "supports_calibration": "", "clip_and_temporal_position": "", "factory_level_structure": "",
    "trace_to_source_video": "", "worker_clustered_interval": "", "authenticated": "",
    "has_frame_id": "", "in_org_listing": "", "pin_is_head": "", "status_equals_control": "",
    "gated": "",
    # data/ppi_coverage_surface_posthoc.json (D143, D155): where on the grid a cell's lowest simulated
    # coverage lies. They describe the grid, not a hypothesis.
    "surface_min_rows_differ": "", "surface_min_on_grid_edge": "",
    # D133's artifact against D119's: one post-hoc simulation compared with another's minimum.
    "covers_less_than_d119_min_somewhere": "", "covers_less_than_d119_min_where_not_rejected": "",
    "manipulation": "",  # data/rung1_stored_labels.json: a label, one per frame
}

# JSON a reader or a page loads. docs/*.json is added from the tracked files at run time.
SURFACE_JSON: tuple[str, ...] = ("MEASUREMENT_CARD.json", "space/public/data/stats.json", "space/public/data/frames.json")
# (surface, dotted path) -> (registered section or hypothesis, path of the boolean in it).
SURFACE_COPIES: dict[tuple[str, str], tuple[str, str]] = {
    ("space/public/data/stats.json", "h2.holds"): ("H2", "h2_holds"),
    ("space/public/data/stats.json", "agreement.h5.holds"): ("H5", "holds"),
    # D167: the Space prints H1's three booleans under its own task names.
    ("space/public/data/stats.json", "h1.egocentric-10k.tasks.hand_count.within_tolerance"): ("H1", "hand_ge1_rate.within_2pp_tolerance"),
    ("space/public/data/stats.json", "h1.egocentric-10k.tasks.hand_eq2.within_tolerance"): ("H1", "hand_eq2_rate.within_2pp_tolerance"),
    ("space/public/data/stats.json", "h1.egocentric-10k.tasks.manipulation.within_tolerance"): ("H1", "active_manipulation_rate.within_2pp_tolerance"),
}

# --- D167 -------------------------------------------------------------------------------------
# Rule 13. Every other boolean key on the card and in the Space's data, and what it is.
SURFACE_BOOLEANS: dict[str, str] = {
    "within_tolerance": "the 100K check of D066, not pre-registered; the 10K ones are declared copies",
    "pre_registered": "says which of the two H1 tables is the registered one (REGISTRATION_CLAIMS)",
    "clustered": "how an interval was computed", "hand_count_unanimous": "prompt sweep, per frame",
    "manipulation_unanimous": "prompt sweep, per frame", "m": "a label, per frame", "changed": "a label, per frame",
}
HYPOTHESIS_KEY = re.compile(r"^[Hh][1-7]b?(?:_(?:holds|held|verdict|result|outcome|supported|confirmed|met|passes|passed))?$")
REGISTRATION_KEY = re.compile(r"^(?:is_)?(?:pre_?)?registered$|^confirmatory$")
REGISTRATION_WORDS: frozenset[str] = frozenset({"registered", "pre_registered", "preregistered", "confirmatory"})
REGISTRATION_LABEL_KEYS: frozenset[str] = frozenset({"status", "estimand", "analysis", "kind"})
# (file, dotted path) -> the registered section a `true` there refers to.
REGISTRATION_CLAIMS: dict[tuple[str, str], str] = {
    ("space/public/data/stats.json", "h1.egocentric-10k.pre_registered"): "H1",
}
# Rule 14. The top-level keys of a mixed file that are not registered sections.
MIXED_OTHER: dict[str, dict[str, str]] = {
    "data/wave4_analysis.json": {
        "n_primary": "count", "n_retest": "count", "retest_separation": "disclosure (D076)",
        "vendor_agreement_and_h5": "post_hoc", "h6_a8_baseline": "post_hoc",
    },
}
# Rule 15. The Space's provenance entries for registered analyses, and the record each cites.
SPACE_PROVENANCE: dict[str, str] = {
    "e2": "data/e2_full_n10000.json#H1", "h1": "data/e2_full_n10000.json#H1",
    "h2": "data/h2_design_effect.S10k-S.json", "prompt_sweep": "data/e5_full_n2000.json#H3",
    "h4": "data/wave4_analysis.json#H4", "h5": "data/wave4_analysis.json#H5",
    "intra_rater": "data/wave4_analysis.json#intra_rater", "ppi": "data/wave4_analysis.json#ppi",
    "calibration": "data/wave4_analysis.json#H7_calibration",
}
# Rule 16. What rule 11 reads beyond PROSE_SURFACES; the fuzz report quotes its own mutants.
FUZZ_REPORTS: tuple[str, ...] = (
    "docs/REGISTERED-BOUNDARY-FUZZ.json", "docs/REGISTERED-BOUNDARY-FUZZ.md",
    "docs/REGISTERED-BOUNDARY-FUZZ-BASELINE.json", "docs/REGISTERED-BOUNDARY-FUZZ-BASELINE.md",
    # D180: the same mutants under the gate as it stood before rule 23.
    "docs/REGISTERED-BOUNDARY-FUZZ-RULES-1-22.json", "docs/REGISTERED-BOUNDARY-FUZZ-RULES-1-22.md",
)
PROSE_UNREAD: frozenset[str] = frozenset({"docs/DECISIONS.md", "docs/REGISTERED-BOUNDARIES.json", "docs/REGISTERED-BOUNDARIES.md", *FUZZ_REPORTS})
PROSE_SOURCE_GLOBS: tuple[str, ...] = ("space/README.md", "space/src/*.ts", "space/src/*.tsx", "scripts/export_hf_dataset.py", "scripts/export_hf_model.py")
# Rule 17. A string under a key `verdict` or `..._verdict` that affirms something.
VERDICT_STRING_KEY = re.compile(r"(?:^|_)verdict$", re.I)
VERDICT_STRING_AFFIRMS = re.compile(
    r"^\s*(?:holds?|held|confirmed|supported|met|pass(?:es|ed)?|true|yes|verified|validated|accepted|satisfied)\b", re.I
)
# Rule 17. The Hub dataset card is a template in the exporter; these sentences of it say what was not pre-registered.
HUB_EXPORT = "scripts/export_hf_dataset.py"
HUB_CARD_PHRASES: tuple[str, ...] = (
    "The 100K rows are a disclosed extension, not pre-registered.",
    "Exploratory, not pre-registered: the",
)


# --- D172 -------------------------------------------------------------------------------------
# Rule 19. Every boolean key each dated record under docs/ carries, by record (D179; one list for
# all of them until then). Each is what a command recorded about a run, a clone, a remote or a file
# (did the step pass, is the tree clean, does the Hub serve the file); none states an outcome of a
# registered analysis. A key is admitted in the record whose writer emits it and nowhere else: a
# record with no entry here is admitted no boolean at all. A record's writer that gains a boolean
# adds its key under that record, which is the point: someone says what it is, and where.
DATED_BOOLEANS: dict[str, frozenset[str]] = {
    # what is published where: GitHub, Zenodo, the Hub, this checkout
    "docs/AVAILABILITY.json": frozenset({
        "checkout_is_version_tag", "checkout_on_a_github_branch", "citation_version_is_deposited",
        "contains_github_main", "contains_version_tag", "gated", "hub_dataset_card_is_repo_card",
        "hub_space_serves_retracted_manipulation_ece", "hub_space_stats_is_repo_stats", "identical",
        "main_contains_version_tag", "on_hub", "paper_source_is_version_tag_source", "prereg_v2_tag_on_github",
        "private", "redirect_limit_exceeded", "serves_retracted_manipulation_ece", "shallow_clone", "version_tag_has_uploaded_assets",
        "version_tag_on_github"
    }),
    # which commit the recorded workflow runs are of
    "docs/CI-RUNS.json": frozenset({
        "ancestor_of_containing_head", "push_filter_matches"
    }),
    # what D141's rule and each option the owner may choose compute on the committed
    # reports, and the CPU flags each report states. `refuses` and `closes_the_held_run` read as outcomes; they are
    # of the tolerance rule on a set of reports, of no hypothesis, and are admitted in this record alone
    "docs/DINOV2-OWNER-DECISION.json": frozenset({
        "admitted_only", "amx_tile", "avx", "avx2", "avx512_vnni", "avx512bw", "avx512f", "avx512vl",
        "closes_the_held_run", "edits_the_rule", "everything_committed", "fits_under_the_present_upper_factor",
        "flags_equal_the_freezing_machines", "fma", "in_the_comparison", "refused_no_hypothetical_machine_d141_accepts",
        "refuses", "refuses_from_lowering_alone", "refuses_from_raising_alone", "sse4_2",
        "weaker_than_d141_on_the_committed_evidence"
    }),
    # the machine flags and comparison membership the vectorization-class root-cause
    # record observes; none is a registered-analysis outcome
    "docs/DINOV2-SPREADROOTCAUSE.json": frozenset({
        "amx_tile", "avx", "avx2", "avx512_vnni", "avx512bw", "avx512f", "avx512vl",
        "flags_equal_the_freezing_machines", "fma", "in_the_comparison", "sse4_2"
    }),
    # whether each Hub configuration loaded
    "docs/HF-DATASET-LOAD.json": frozenset({
        "all_loaded", "loaded"
    }),
    # what the Hub upload would send and whether a credential is present
    "docs/HF-PUBLISH-PLAN.json": frozenset({
        "credential_present", "declares_features", "partial", "serves_manipulation_ece",
        "tracked_files_differ_from_commit", "uploaded"
    }),
    # the waived blob and the branch that reaches it
    "docs/HISTORY-WAIVER-CLEANUP.json": frozenset({
        "all_ok", "blob_in_clone", "byte_identical_at_head", "byte_identical_in_head_history",
        "every_added_path_is_in_head_history", "head_does_not_reach_blob", "head_reaches_blob",
        "header_closed_by_its_own_quote", "no_key_material", "observed", "ok", "pins_hold", "present",
        "rehearsal_all_ok", "single_ref_reaches_blob", "waived_finding_is_the_only_finding_deletion_removes"
    }),
    # the clone, GitHub's compare and the removal rehearsals
    "docs/HISTORY-WAIVER-FOLLOWUP.json": frozenset({
        "all_ok", "api_answered", "authenticated", "blob_in_clone", "branch_is_not_protected",
        "branch_tip_is_the_one_verified", "cascade_ok", "clean", "compare_agrees_with_clone", "evidence_kept",
        "github_compare_agrees_with_clone", "is_fork", "no_fork", "no_pull_request", "observed", "ok", "post_delete",
        "protected", "rules_at_head", "served_by_api", "source_all_ok", "source_validate_ran", "table_empty",
        "tip_is_head_of_no_other_branch", "validate_ran", "validate_requested", "worktree_clean"
    }),
    # the owner's preflight and post-delete checks, rehearsed
    "docs/HISTORY-WAIVER-OWNER-CHECK.json": frozenset({
        "all_ok", "blob_as_pinned", "branch_still_on_the_scratch_remote", "clean", "ok", "pushed", "removal_whole",
        "said_stale", "same_tip", "snapshots_stale", "table_empty", "tip_as_expected", "waived", "worktree_clean"
    }),
    # the heavyweight validation dependency contract and the dated wave-22 log classification:
    # whether the workflow carries the install command, whether a declared module is heavyweight
    # or in the probes extra, and what the preserved negative record/log contained. None is a
    # registered-analysis outcome; each is procedural evidence about validation provisioning.
    "docs/HEAVYWEIGHT-ENVIRONMENT-CONTRACT.json": frozenset({
        "all_ok", "ci_workflow_carries_install_command", "declared_in_probes_extra", "failed_in_log",
        "heavyweight", "mypy_output_present", "validate_ran"
    }),
    # the preserved negative evidence of the completed wave-19 post-delete rehearsal
    "docs/POSTDELETE-NEGATIVE-EVIDENCE.json": frozenset({
        "all_ok", "all_steps_before_validate_ok", "failed_after_removal", "failed_before_removal", "validate_ran",
        "worktree_clean_in_originating_checkout", "wrapper_says_does_not_hold"
    }),
    # D183: which page of the paper candidate a recorded read covers, what a program measured on the
    # candidate PDF (headers, floats, reference notes, whether the printed cells of two tables follow from
    # each other), and whether a listed defect of wording or layout is still in the tree. Each is about the
    # typeset paper or the reads of it; none states an outcome of a registered analysis. D188: schema /1's
    # `agree` and `still_there` are `note_names_the_pages_citing_it` and `defect_still_there`, the old
    # names are listed nowhere, and every key here is pinned to its place (DATED_BOOLEAN_POSITIONS)
    "docs/PAPER-READ-COVERAGE.json": frozenset({
        "a_program_can_decide_it", "by_a_person", "by_a_program", "defect_still_there", "discordant_counts_agree",
        "hand_cells_sum_to_n", "header_is_the_only_section_on_the_page", "in_main_text",
        "manipulation_cells_sum_to_n", "measured_only", "measurements_are_of_the_candidate_record",
        "net_is_the_difference_over_n", "note_names_the_pages_citing_it", "p_is_the_exact_test_of_the_counts",
        "parts_sum_to_pooled", "table_12_row_found"
    }),
    # which commit the release-candidate build is of
    "docs/PAPER-RC.json": frozenset({
        "deposited", "is_ancestor_of_candidate", "stamped", "tagged", "uploaded", "version_renamed"
    }),
    # that nothing was at docs/private and no comparison ran, what was searched, and
    # whether each control of scripts/privacy_receipt.py held in its scratch repository
    "docs/PRIVACY-ABSENCE.json": frozenset({
        "absence_never_current", "absence_offered_as_receipt_refused", "absence_refused_where_private_exists",
        "absence_with_comparison_claim_refused", "attest_refused_where_private_absent", "comparison_ran",
        "foreign_commit_receipt_refused", "history_all_refs", "honest_absence_accepted", "honest_receipt_imported",
        "no_content_printed", "present", "receipt_in_tree", "rollback_refused",
        "tampered_receipt_refused_by_key_holder", "vacuous_receipt_refused",
        # schema /2 (tenth wave): the seven controls on a scratch history with merges. `..._current` and
        # `..._accepted` are of a scratch receipt or record, of no hypothesis
        "absence_behind_after_merge_refused_where_required", "absence_from_unmerged_branch_refused",
        "absence_of_this_tree_accepted_where_required", "merged_head_receipt_imported",
        "receipt_from_before_merge_never_current", "sibling_branch_receipt_refused_after_merge",
        "unmerged_branch_receipt_refused"
    }),
    # scratch-only handling of the red wave-15 push-1 run (D235): booleans are observations of
    # the synthetic rehearsal, admissions here do not make any real run ledgered or closed
    "docs/RED-RUN-47548913490-EVIDENCE-REHEARSAL.json": frozenset({
        "a contradictory same attempt is detected", "each refused wording example is refused",
        "ledger adds the run exactly once", "ledger and record agree after the rehearsal update",
        "push_1_is_the_red_intermediate", "page_carries_run", "real_red_head_is_ancestor_of_synthetic_candidate",
        "red_attempt_kept", "red_head_is_refused_for_close", "run-record refuses the red head for close",
        "control_is_semantic_not_style", "contradictory_same_attempt_is_detected", "scratch_repository_removed",
        "snapshot_is_memory_only", "the order model leaves only push-3 owed",
        "the red first attempt is immutable in the hypothetical rerun control",
        "the sample final-report wording passes its own control",
        "the scratch chronology keeps the red run visible beside synthetic green runs"
    }),
    # scratch-only handling of the red wave-16 pushed heads and wave-15 rescue run (D243):
    # booleans are observations of the synthetic rehearsal, admissions here do not make any
    # real run ledgered or closed; every key is multi-word so D188's one-word table is unchanged
    "docs/W16-RED-RUNS-EVIDENCE-REHEARSAL.json": frozenset({
        "close_judgement_refuses_every_red_head", "contradictory_same_attempt_is_detected",
        "contradictory_same_attempt_success_detected", "control_is_semantic_not_style",
        "every_commit_in_this_history", "input_is_exact_verifier_red_set",
        "integrated_chronology_keeps_three_red_heads_ordered", "ledger_adds_four_runs_exactly_once",
        "ledger_and_record_agree_after_update", "ledger_is_memory_only", "no_synthetic_green_run_invented",
        "order_model_carries_three_red_candidates_forward", "red_attempts_kept",
        "red_first_attempts_immutable_in_rerun_control", "red_head_is_refused_for_close",
        "refused_wording_examples_are_refused", "rescue_branch_is_not_a_close_candidate",
        "rescue_chronology_keeps_real_red_commit", "run_record_rows_carry_exact_evidence",
        "sample_close_report_wording_passes_control", "snapshot_is_memory_only",
        "three_red_candidates_are_modelled"
    }),
    # the second rater's tool, rehearsed on synthetic labels
    "docs/R2-REHEARSAL.json": frozenset({
        "byte_identical_before_and_after", "cli_writes_first_rater_extension_labels_to_that_file", "extension_complete",
        "first_rater_primary_file_is_in_FROZEN_sha256", "held", "left_as_it_was", "orders_differ",
        "scratch_directory_removed", "untracked_or_modified_after_commit"
    }),
    # which other gate holds a surviving mutant's file
    "docs/REGISTERED-BOUNDARY-FUZZ-BASELINE.json": frozenset({
        "held_by_check_reproduction"
    }),
    # which other gate holds a surviving mutant's file
    "docs/REGISTERED-BOUNDARY-FUZZ.json": frozenset({
        "held_by_check_reproduction"
    }),
    # the same mutants under the gate before rule 23 (D180): which other gate holds a surviving mutant's file
    "docs/REGISTERED-BOUNDARY-FUZZ-RULES-1-22.json": frozenset({
        "held_by_check_reproduction"
    }),
    # attacks on the close order in scratch repositories of public sentences (D201): whether the scratch
    # history's stamp named its content commit, and whether the base's script was read out of git unchanged
    "docs/PRIVACY-CLOSE-ATTACKS.json": frozenset({
        "helpers_are_the_bases_bytes", "stamp_is_current"
    }),
}
# Rule 19. Keys a record makes from a name it observed, by record; the whole key must match.
DATED_BOOLEAN_PATTERNS: dict[str, re.Pattern[str]] = {
    # one boolean per release tag (`paper-v1.0`): is the GitHub asset the Zenodo file
    "docs/AVAILABILITY.json": re.compile(r"paper-v\d+\.\d+"),
    # one boolean per set of reports named by a workflow run id
    "docs/DINOV2-OWNER-DECISION.json": re.compile(r"(?:through|everything_less)_run_\d+"),
}


# Rule 24 (D188). Where each key of a dated record is admitted: the dotted path of the boolean with every
# list index left out. A record with an entry here pins every key `DATED_BOOLEANS` lists for it, and a
# listed key at any other place in that record is a finding. A record without an entry is held to rule 19
# alone, which admits a listed key at any depth.
DATED_BOOLEAN_POSITIONS: dict[str, dict[str, frozenset[str]]] = {
    "docs/PAPER-READ-COVERAGE.json": {
        "a_program_can_decide_it": frozenset({"defects[].a_program_can_decide_it"}),
        "by_a_person": frozenset({"coverage[].by_a_person"}),
        "by_a_program": frozenset({"coverage[].by_a_program"}),
        "defect_still_there": frozenset({"defects[].at_head.defect_still_there", "defects[].on_the_measured_pdf.defect_still_there"}),
        "discordant_counts_agree": frozenset({"measured.table_cells.table_14_against_table_12[].discordant_counts_agree"}),
        "hand_cells_sum_to_n": frozenset({"measured.table_cells.table_14[].hand_cells_sum_to_n"}),
        "header_is_the_only_section_on_the_page": frozenset({"measured.running_headers[].header_is_the_only_section_on_the_page"}),
        "in_main_text": frozenset({"defects[].on_the_measured_pdf.items[].in_main_text", "measured.float_placement[].in_main_text"}),
        "manipulation_cells_sum_to_n": frozenset({"measured.table_cells.table_14[].manipulation_cells_sum_to_n"}),
        "measured_only": frozenset({"defects[].on_the_measured_pdf.measured_only"}),
        "measurements_are_of_the_candidate_record": frozenset({"summary.measurements_are_of_the_candidate_record"}),
        "net_is_the_difference_over_n": frozenset({
            "measured.table_cells.table_12[].hand_ge1.net_is_the_difference_over_n",
            "measured.table_cells.table_12[].manipulation.net_is_the_difference_over_n",
        }),
        "note_names_the_pages_citing_it": frozenset({"measured.back_references.rows[].note_names_the_pages_citing_it"}),
        "p_is_the_exact_test_of_the_counts": frozenset({
            "measured.table_cells.table_12[].hand_ge1.p_is_the_exact_test_of_the_counts",
            "measured.table_cells.table_12[].manipulation.p_is_the_exact_test_of_the_counts",
        }),
        "parts_sum_to_pooled": frozenset({"measured.table_cells.table_12_parts_against_pooled[].parts_sum_to_pooled"}),
        "table_12_row_found": frozenset({"measured.table_cells.table_14_against_table_12[].table_12_row_found"}),
    },
}
_LIST_INDEX = re.compile(r"\[\d+\]")


def dated_boolean_position(dotted: str) -> str:
    """Rule 24: the place of a boolean, which is its dotted path with every list index left out."""
    return _LIST_INDEX.sub("[]", dotted)


def dated_boolean_places(rel: str, key: str) -> frozenset[str] | None:
    """Rule 24: the places `key` is admitted at in `rel`; None when the record pins no place."""
    pinned = DATED_BOOLEAN_POSITIONS.get(rel)
    return None if pinned is None else pinned.get(key, frozenset())


def dated_boolean_admitted(rel: str, key: str) -> bool:
    """Rule 19: is a boolean under `key` one the dated record `rel` is listed as carrying."""
    if key in DATED_BOOLEANS.get(rel, frozenset()):
        return True
    pattern = DATED_BOOLEAN_PATTERNS.get(rel)
    return pattern is not None and pattern.fullmatch(key) is not None


def dated_boolean_elsewhere(rel: str, key: str) -> list[str]:
    """The other dated records `key` is listed for: said in the finding, so a smuggled key is named as one."""
    return sorted(
        other for other in {*DATED_BOOLEANS, *DATED_BOOLEAN_PATTERNS} if other != rel and dated_boolean_admitted(other, key)
    )


# Rule 20. Post-hoc artifacts the Hub export ships under their own names, and the decision that says why.
HUB_RESULT_FILES = "_RESULT_FILES"
HUB_POSTHOC_SHIPPED: dict[str, str] = {
    "data/margin_exploratory.json": "D079",
    "data/cluster_posthoc.json": "D115",
    "data/net_overcall_posthoc.json": "D115",
    "data/ppi_coverage_posthoc.json": "D124",
    "data/rater_review_sensitivity_posthoc.json": "D154",
    "data/judge_error_dependence_posthoc.json": "D158",
    "data/deff_jackknife_coverage_posthoc.json": "D185",
}
# Rule 22. A modal hedges its own clause; a colon or a dash ends that clause.
PROSE_MODALS = re.compile(r"\b(?:would|could|should|might)\b", re.I)
PROSE_SUBORDINATORS = re.compile(r"\b(?:if|whether|unless|until|before)\b", re.I)
_MODAL_SCOPE_END = re.compile(r":(?=\s)|\s--\s|\s?[\u2013\u2014]\s?")
# Rule 18. The least a half of a split name is taken for; shorter halves match by accident.
_MIN_HALF = 3


# --- D180 -------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Listing:
    """Rule 23: one place where a source on a registered verdict's path lists a directory."""

    source: str
    call: str  # the call as `ast.unparse` writes it
    directory: str | None  # relative to the repository; None when the program is handed it at run time
    why: str


# Every directory listing in a verdict-path source. The gate does not evaluate what a listing is
# filtered to, so each one is declared with the directory it lists; a declared directory holds no
# post-hoc artifact, and where the gate can compute the receiver it must be that directory.
DECLARED_LISTINGS: tuple[Listing, ...] = (
    Listing("scripts/emit_card.py", "_GOLD_JUDGED_DIR.glob('*.json')", "data/gold_judged",
            "the judge's responses on the gold frames, sealed by scripts/check_frozen.py"),
    Listing("scripts/export_space_data.py", "_TESTS_ROOT.rglob('test_*.py')", "tests",
            "counts test functions for the Space's footer; reads no result"),
    Listing("scripts/export_hf_model.py", "args.out.iterdir()", None,
            "prints the names of the files the export has just written to its own output directory"),
)
# Every environment variable a verdict-path source reads, with what it carries. `*` is the
# environment read whole or under a name the gate cannot compute.
DECLARED_ENVIRONMENT: dict[tuple[str, str], str] = {
    ("src/vernier/judges/qwen3vl.py", "QWEN3VL_BASE_URL"): "the address of the judge's endpoint",
    ("src/vernier/sampling/corpus_frames.py", "HF_TOKEN"): "the Hub credential for fetching frames",
}
_LISTING_ATTRS: frozenset[str] = frozenset({"glob", "rglob", "iterdir", "iglob", "listdir", "scandir", "walk", "fwalk"})
_ENVIRON_NAMES: frozenset[str] = frozenset({"environ", "environb", "getenv", "getenvb"})
# What rule 23 evaluates: operators, and calls of these builtins and methods, on literals and on
# names the module binds once to such an expression. All are pure; none reaches an attribute
# that is not called, so nothing outside the expression is read.
_PURE_BUILTINS: dict[str, Any] = {
    "chr": chr, "ord": ord, "str": str, "int": int, "len": len, "reversed": reversed, "sorted": sorted, "tuple": tuple,
    "list": list, "bytes": bytes, "bytearray": bytearray, "zip": zip, "enumerate": enumerate, "min": min, "max": max,
    "repr": repr, "hex": hex, "format": format, "range": lambda *a: range(*a) if len(range(*a)) <= _PURE_MAX_RANGE else range(0),
}
_PURE_METHODS: frozenset[str] = frozenset({
    "join", "format", "replace", "lower", "upper", "strip", "lstrip", "rstrip", "removeprefix", "removesuffix", "title",
    "capitalize", "swapcase", "casefold", "zfill", "center", "ljust", "rjust", "split", "rsplit", "partition", "rpartition",
    "splitlines", "decode", "encode", "translate", "maketrans", "fromhex", "hex", "expandtabs", "format_map", "index", "find", "count",
})
_PURE_MAX_RANGE = 1024
_PURE_MAX_INT = 65536
_PURE_MAX_NODES = 400
_PURE_MAX_LEN = 1 << 16


# --- D147 -------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Companion:
    """A post-hoc file published beside a registered surface, which that surface never reads."""

    path: str
    beside: str  # the registered surface it qualifies
    writer: str
    decision: str


POSTHOC_COMPANIONS: tuple[Companion, ...] = (
    Companion("MEASUREMENT_CARD.POSTHOC.json", CARD, "scripts/emit_posthoc_companion.py", "D147"),
    Companion("space/public/data/posthoc_caveats.json", SPACE_STATS, "scripts/emit_posthoc_companion.py", "D147"),
)
COMPANION_LABEL: tuple[str, str] = ("status", "post_hoc")
SPACE_DATA_GLOB = "space/public/data/*.json"
# A hypothesis or gate named in a companion's text. A companion qualifies an interval's label;
# it has no business naming what a registration tests.
HYPOTHESIS_NAME = re.compile(r"\b(?:H[1-7]b?|R2-G[12]|M-V2)\b")

PROSE_SURFACES: tuple[str, ...] = (
    "README.md", "docs/WRITEUP.md", "docs/HANDOFF.md", "docs/MODEL_CARD.md", "docs/EVALS_CARD.md",
    "docs/DATASET_CARD.md", "docs/blog-vernier.md", "docs/methodology.md", "paper/vernier.tex",
)
# The hypotheses whose record states one boolean for the whole hypothesis, and that boolean.
PROSE_VERDICTS: dict[str, tuple[str, str]] = {"H2": ("H2", "h2_holds"), "H4": ("H4", "holds"), "H5": ("H5", "holds"), "H6": ("H6", "holds")}
_PROSE_NAME = r"(?<![\w-])(?i:{h})\b"  # rule 17: `h5` is H5; `h2_holds` and `R2-H5` are not a hypothesis named
PROSE_AFFIRM = (
    _PROSE_NAME + r"[`*]{{0,2}}(?:\s*\([^)]{{0,80}}\))?(?:\s+(?:therefore|thus|now|still|also|indeed|clearly))?"
    r"(?:\s+(?i:holds|held|(?:does|did)\s+hold|has\s+held|passes|passed|stands|succeeds|succeeded|survives|checks\s+out"
    r"|(?:is|was|has\s+been)\s+(?:now\s+)?(?:met|confirmed|supported|validated|corroborated|accepted|borne\s+out|satisfied"
    r"|established|upheld|verified|true))"
    r"|(?:\s+verdict)?\s*(?::|--|=)\s*(?:holds|held|confirmed|supported|met|PASS|true))\b(?!\s+(?:no|false)\b)"
)
# Rule 17: the hypothesis as the object. A clause that negates it is left (`PROSE_NEGATIONS`).
PROSE_AFFIRM_INVERTED = (
    r"\b(?i:confirms?|confirmed|supports?|verif(?:y|ies)|establish(?:es)?|corroborates?|validates?|in\s+favou?r\s+of)"
    r"(?:\s*:)?\s+(?:the\s+registered\s+)?[`*]{{0,2}}" + _PROSE_NAME
    + r"|\bverdict\s+on\s+[`*]{{0,2}}" + _PROSE_NAME + r"[`*]{{0,2}}\s+is\s+that\s+it\s+(?:holds|held|is\s+met|is\s+confirmed)\b"
)
PROSE_DENY = r"\b{h}\b(?:\s*\([^)]{{0,80}}\))?\s+(?:does not hold|did not hold|does NOT hold|is not met|was not met|fails|failed)\b"
# A clause with one of these before the match is a condition or a question, not a statement.
# D167: `had` and `were` are gone (`We had 153 labels and H2 holds` is a statement).
# D172: the words are in PROSE_SUBORDINATORS and PROSE_MODALS, which differ in how far they reach (rule 22).
PROSE_NEGATIONS = re.compile(r"\b(?:not|no|nothing|never|neither|nor|cannot|none|without)\b|n't\b", re.I)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def locked_paths() -> list[str]:
    paths = [p for reg in REGISTERED for p in (*reg.records, *reg.evidence)]
    return sorted([*paths, *LOOKALIKES])


def read_lock(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for number, line in enumerate(path.read_text().splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        digest, sep, name = line.partition("  ")
        if not sep or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError(f"{path.name}:{number}: not a `<sha256>  <path>` line")
        if name in entries:
            raise ValueError(f"{path.name}:{number}: {name} is listed twice")
        entries[name] = digest
    return entries


def _git_lines(root: Path, *args: str) -> list[str]:
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return [line for line in proc.stdout.split("\0" if "-z" in args else "\n") if line]


def tracked_files(root: Path) -> list[str]:
    return sorted(_git_lines(root, "ls-files", "-z"))


def _is_frozen_data(path: str) -> bool:
    return any(fnmatch.fnmatchcase(path, glob) for glob in FROZEN_DATA_GLOBS)


def _load(root: Path, rel: str) -> Any:
    return json.loads((root / rel).read_text())


def _at(obj: Any, dotted: str) -> Any:
    for part in dotted.split("."):
        if not isinstance(obj, dict) or part not in obj:
            raise KeyError(dotted)
        obj = obj[part]
    return obj


def _verdict_key_paths(obj: Any, prefix: str = "") -> list[str]:
    """Dotted paths of every verdict-shaped key, at any depth, lists included."""
    found: list[str] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            path = f"{prefix}.{key}" if prefix else key
            if key in VERDICT_KEYS:
                found.append(path)
            found.extend(_verdict_key_paths(value, path))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            found.extend(_verdict_key_paths(value, f"{prefix}[{index}]"))
    return found


def registered_verdicts(root: Path, findings: list[str]) -> dict[str, dict[str, Any]]:
    """Per hypothesis, the verdict fields as the registered records state them.

    H2 has one record per arm. The hypothesis is one claim over both, so a field the arms
    disagree on is a finding and `h2_holds` is true only if it is true on every arm.
    """
    verdicts: dict[str, dict[str, Any]] = {}
    for reg in REGISTERED:
        if not reg.verdict_fields:
            continue
        records = []
        for rel in reg.records:
            if (root / rel).is_file():
                records.append((rel, _load(root, rel)))
        if len(records) != len(reg.records):
            continue  # the lock check reports the missing file
        fields: dict[str, Any] = {}
        for name in reg.verdict_fields:
            values = []
            for rel, record in records:
                if name not in record:
                    findings.append(f"{rel}: registered record has no `{name}` field")
                else:
                    values.append(record[name])
            if len(values) != len(records):
                continue
            if name in VERDICT_KEYS:
                if not all(isinstance(v, bool) for v in values):
                    findings.append(f"{reg.hypothesis}: `{name}` is not a boolean in every record")
                    continue
                if len(set(values)) > 1:
                    findings.append(f"{reg.hypothesis}: the records disagree on `{name}`: {values}")
                fields[name] = all(values)
            elif any(v != values[0] for v in values):
                findings.append(f"{reg.hypothesis}: the records disagree on `{name}`: {values}")
            else:
                fields[name] = values[0]
        verdicts[reg.hypothesis] = fields
    for derived in DERIVED:
        if not (root / derived.path).is_file():
            continue
        for dotted, hypothesis in derived.registered_sections:
            try:
                section = _at(_load(root, derived.path), dotted)
            except KeyError:
                findings.append(f"{derived.path}: registered section `{dotted}` is missing")
                continue
            verdicts[hypothesis] = {k: v for k, v in section.items() if k in VERDICT_KEYS}
    return verdicts


def check_lock(root: Path) -> tuple[list[str], dict[str, str]]:
    lock_path = root / LOCK
    if not lock_path.is_file():
        return [f"{LOCK} is missing: no registered record is locked without it"], {}
    try:
        lock = read_lock(lock_path)
    except ValueError as exc:
        return [str(exc)], {}
    findings = []
    wanted = set(locked_paths())
    for name in sorted(wanted):
        path = root / name
        if name not in lock:
            findings.append(f"{name}: registered, but has no line in {LOCK}")
        elif not path.is_file():
            findings.append(f"{name}: locked, but the file is gone")
        elif (actual := sha256(path)) != lock[name]:
            findings.append(
                f"{name}: locked at {lock[name][:12]}, now {actual[:12]}. A registered record changes "
                "only with a docs/DECISIONS.md entry and a hand-edited lock line"
            )
    for name in sorted(set(lock) - wanted):
        findings.append(f"{name}: has a line in {LOCK} but is not a registered record, evidence or lookalike here")
    return findings, lock


def check_against_base(root: Path, base: str) -> list[str]:
    """No commit in base..HEAD changed a locked file that existed at base, or dropped a lock line."""
    findings = []
    at_base = set(_git_lines(root, "ls-tree", "-r", "-z", "--name-only", base))
    changed = set(_git_lines(root, "diff", "-z", "--name-only", "--no-renames", f"{base}...HEAD"))
    for name in locked_paths():
        if name in at_base and name in changed:
            findings.append(f"{name}: a registered record or its evidence, and changed between {base} and HEAD")
    for lock_file in (LOCK, SECTION_LOCK):
        if lock_file not in at_base or lock_file not in changed:
            continue
        proc = subprocess.run(["git", "-C", str(root), "show", f"{base}:{lock_file}"], capture_output=True, text=True, check=True)
        before = {line for line in proc.stdout.splitlines() if line.strip() and not line.startswith("#")}
        now = {line for line in (root / lock_file).read_text().splitlines() if line.strip()} if (root / lock_file).is_file() else set()
        for line in sorted(before - now):
            findings.append(f"{lock_file}: line removed or rewritten since {base}: {line[:12]}…  {line[66:]}")
    return findings


def check_classification(tracked: list[str]) -> list[str]:
    findings = []
    classified = set(locked_paths()) | {d.path for d in DERIVED}
    in_tree = {p for p in tracked if p.startswith("data/") and not _is_frozen_data(p)}
    for name in sorted(in_tree - classified):
        findings.append(
            f"{name}: tracked under data/ and not classified. Add it to REGISTERED or DERIVED in "
            "scripts/check_registered_boundaries.py: is it a registered record or post hoc?"
        )
    for name in sorted(classified - in_tree):
        findings.append(f"{name}: classified here but not tracked")
    duplicated = [d.path for d in DERIVED if d.path in {p for r in REGISTERED for p in (*r.records, *r.evidence)}]
    for name in duplicated:
        findings.append(f"{name}: listed both as registered and as derived")
    for name in sorted(LOOKALIKES):
        if name not in {d.path for d in DERIVED if d.kind == "post_hoc"}:
            findings.append(f"{name}: a lookalike must also be listed in DERIVED as post_hoc")
    return findings


def check_labels(root: Path) -> list[str]:
    findings = []
    for derived in DERIVED:
        path = root / derived.path
        if not path.is_file() or path.suffix != ".json":
            continue
        payload = _load(root, derived.path)
        if derived.kind == "post_hoc" and derived.path not in LOOKALIKES:
            if derived.label is None:
                findings.append(f"{derived.path}: post hoc, but no self-label is declared for it")
            elif not isinstance(payload, dict) or payload.get(derived.label[0]) != derived.label[1]:
                findings.append(
                    f"{derived.path}: post hoc, but its `{derived.label[0]}` field is not {derived.label[1]!r}"
                )
        for dotted, key, value in derived.labelled_sections:
            try:
                section = _at(payload, dotted)
            except KeyError:
                findings.append(f"{derived.path}: post-hoc section `{dotted}` is missing")
                continue
            if section.get(key) != value:
                findings.append(f"{derived.path}: post-hoc section `{dotted}` does not say `{key}: {value}`")
    for reg in REGISTERED:
        for rel in reg.records:
            if not (root / rel).is_file():
                continue
            record = _load(root, rel)
            for key in ("status", "estimand", "registered"):
                if isinstance(record, dict) and key in record:
                    findings.append(f"{rel}: a registered record carries the post-hoc label field `{key}`")
    return findings


def check_lookalikes(root: Path, tracked: list[str]) -> list[str]:
    """Any file shaped like a registered record is declared, and named by its readers only."""
    findings = []
    shapes: dict[str, frozenset[str]] = {}
    registered_bytes: dict[str, bytes] = {}
    for reg in REGISTERED:
        keys = frozenset(reg.verdict_fields) & VERDICT_KEYS
        if keys:
            shapes[reg.hypothesis] = keys
        for rel in reg.records:
            if (root / rel).is_file():
                registered_bytes[rel] = (root / rel).read_bytes()
    for derived in DERIVED:
        path = root / derived.path
        if not path.is_file() or path.suffix != ".json":
            continue
        payload = _load(root, derived.path)
        if not isinstance(payload, dict):
            continue
        for hypothesis, keys in shapes.items():
            if keys <= payload.keys() and derived.path not in LOOKALIKES:
                findings.append(
                    f"{derived.path}: carries {hypothesis}'s verdict fields {sorted(keys)} at top level, like "
                    "the registered record, and is not declared in LOOKALIKES"
                )
    sources = [p for p in tracked if any(fnmatch.fnmatchcase(p, g) for g in _SOURCE_GLOBS)]
    for name, readers in sorted(LOOKALIKES.items()):
        path = root / name
        if not path.is_file():
            continue
        for rel, content in registered_bytes.items():
            if path.read_bytes() == content:
                findings.append(f"{name}: byte-identical to the registered record {rel}")
        basename = Path(name).name
        for source in sources:
            if source in readers or not (root / source).is_file():
                continue
            if basename in (root / source).read_text(errors="replace"):
                findings.append(
                    f"{source}: names {basename}, a post-hoc file with the registered H6 record's schema; "
                    f"only {', '.join(readers)} may"
                )
    return findings


def check_verdict_fields(
    root: Path, verdicts: dict[str, dict[str, Any]]
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    """Copies equal the registered verdict; alternatives are declared; divergences acknowledged."""
    findings: list[str] = []
    copies_seen: list[dict[str, Any]] = []
    alternatives_seen: list[dict[str, Any]] = []
    divergent: set[tuple[str, str]] = set()
    for derived in DERIVED:
        path = root / derived.path
        if not path.is_file() or path.suffix != ".json":
            continue
        payload = _load(root, derived.path)
        allowed: list[str] = []
        for dotted, hypothesis in derived.copies:
            allowed.append(dotted)
            try:
                copy = _at(payload, dotted)
            except KeyError:
                findings.append(f"{derived.path}: declared copy of {hypothesis}'s verdict `{dotted}` is missing")
                continue
            registered = verdicts.get(hypothesis, {})
            shared = sorted(k for k in copy if k in registered)
            if not any(k in VERDICT_KEYS for k in shared):
                findings.append(f"{derived.path}: `{dotted}` copies no verdict field of {hypothesis}")
            for key in shared:
                if copy[key] != registered[key]:
                    findings.append(
                        f"{derived.path}: `{dotted}.{key}` is {copy[key]!r}; the registered {hypothesis} "
                        f"record says {registered[key]!r}"
                    )
            copies_seen.append({"file": derived.path, "path": dotted, "hypothesis": hypothesis, "fields": shared})
        for dotted, hypothesis in derived.alternatives:
            allowed.append(dotted)
            try:
                alternative = _at(payload, dotted)
            except KeyError:
                findings.append(f"{derived.path}: declared alternative `{dotted}` is missing")
                continue
            registered = verdicts.get(hypothesis, {})
            for key in sorted(k for k in alternative if k in VERDICT_KEYS):
                differs = key in registered and alternative[key] != registered[key]
                field = f"{dotted}.{key}"
                acknowledged = ACKNOWLEDGED_DIVERGENCES.get((derived.path, field))
                if differs:
                    divergent.add((derived.path, field))
                    if acknowledged is None:
                        findings.append(
                            f"{derived.path}: post-hoc `{field}` is {alternative[key]!r} where the registered "
                            f"{hypothesis} record says {registered[key]!r}, and no decision acknowledges it "
                            "in ACKNOWLEDGED_DIVERGENCES"
                        )
                alternatives_seen.append({
                    "file": derived.path, "field": field, "hypothesis": hypothesis, "value": alternative[key],
                    "registered_value": registered.get(key), "differs_from_registered": differs,
                    "acknowledged_by": acknowledged if differs else None,
                })
        for dotted, _hypothesis in derived.registered_sections:
            allowed.append(dotted)
        for found in _verdict_key_paths(payload):
            parent = found.rpartition(".")[0]
            if derived.path in LOOKALIKES and not parent:
                continue
            if parent not in allowed:
                findings.append(
                    f"{derived.path}: verdict-shaped field `{found}` is neither a declared copy of a "
                    "registered verdict nor a declared post-hoc alternative"
                )
    for (name, field), decision in sorted(ACKNOWLEDGED_DIVERGENCES.items()):
        if (name, field) not in divergent:
            findings.append(
                f"{name}: `{field}` is acknowledged ({decision}) as differing from the registered record, "
                "but it no longer does; remove the acknowledgement"
            )
    return findings, copies_seen, alternatives_seen


def _expand(root: Path, tracked: list[str], globs: tuple[str, ...]) -> list[str]:
    return sorted(p for p in tracked if any(fnmatch.fnmatchcase(p, g) for g in globs) and (root / p).is_file())


_PURE_NODES = (
    ast.Constant, ast.Name, ast.Load, ast.BinOp, ast.Add, ast.Sub, ast.Mod, ast.Mult, ast.UnaryOp, ast.USub, ast.JoinedStr,
    ast.FormattedValue, ast.Tuple, ast.List, ast.Dict, ast.Subscript, ast.Slice, ast.Call, ast.Attribute, ast.Starred, ast.keyword,
    ast.GeneratorExp, ast.ListComp, ast.comprehension, ast.Store, ast.IfExp, ast.Compare, ast.Eq, ast.NotEq, ast.In, ast.NotIn,
    ast.Lt, ast.Gt, ast.LtE, ast.GtE, ast.BoolOp, ast.And, ast.Or, ast.Not,
)
_PURE_TYPES = {"str": str, "bytes": bytes}  # `str.maketrans`, `bytes.fromhex`, `str.join`
_MISSING: Any = object()


def _pure(node: ast.AST, env: dict[str, Any]) -> Any:
    """Rule 23: the value of an expression that literals and `env` alone decide; `_MISSING` otherwise.

    The expression is checked node by node first: literals, names in `env` or bound by its own
    comprehensions, the operators and calls listed above. Then Python evaluates it with no
    builtins but those. Sizes are bounded so a source cannot make the gate run long.
    """
    nodes = list(ast.walk(node))
    if len(nodes) > _PURE_MAX_NODES or sum(isinstance(n, ast.Mult) for n in nodes) > 1:
        return _MISSING
    if sum(isinstance(n, ast.comprehension) for n in nodes) > 2:
        return _MISSING
    bound = {n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    callees = {id(n.func) for n in nodes if isinstance(n, ast.Call)}
    for n in nodes:
        if not isinstance(n, _PURE_NODES):
            return _MISSING
        if isinstance(n, ast.Constant) and not (
            n.value is None or isinstance(n.value, (str, bytes, bool)) or (isinstance(n.value, int) and abs(n.value) <= _PURE_MAX_INT)
        ):
            return _MISSING
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            if id(n) in callees:
                if n.id not in _PURE_BUILTINS or n.id in env or n.id in bound:
                    return _MISSING
            elif n.id not in env and n.id not in bound and n.id not in _PURE_TYPES:
                return _MISSING
            elif n.id in _PURE_TYPES and (n.id in env or n.id in bound):
                return _MISSING
        if isinstance(n, ast.Attribute) and (id(n) not in callees or n.attr not in _PURE_METHODS):
            return _MISSING
        if isinstance(n, ast.comprehension) and n.is_async:
            return _MISSING
    try:
        code = compile(ast.fix_missing_locations(ast.Expression(body=node)), "<rule 23>", "eval")  # type: ignore[arg-type]
        value = eval(code, {"__builtins__": {}, **_PURE_BUILTINS, **_PURE_TYPES}, dict(env))  # noqa: S307 -- checked above
    except Exception:  # noqa: BLE001 -- an expression that raises names nothing
        return _MISSING
    return value if _pure_ok(value) else _MISSING


def _pure_ok(value: Any, depth: int = 0) -> bool:
    if isinstance(value, (str, bytes)):
        return len(value) <= _PURE_MAX_LEN
    if isinstance(value, (bool, int)) or value is None:
        return True
    if isinstance(value, (tuple, list)) and depth < 3 and len(value) <= _PURE_MAX_RANGE:
        return all(_pure_ok(item, depth + 1) for item in value)
    if isinstance(value, dict) and depth < 3 and len(value) <= _PURE_MAX_RANGE:
        return all(_pure_ok(k, depth + 1) and _pure_ok(v, depth + 1) for k, v in value.items())
    return False


def _pure_strings(value: Any) -> list[str]:
    """Every string inside an evaluated value."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, bytes):
        return [value.decode("utf-8", errors="replace")]
    if isinstance(value, (tuple, list)):
        return [text for item in value for text in _pure_strings(item)]
    if isinstance(value, dict):
        return [text for pair in value.items() for item in pair for text in _pure_strings(item)]
    return []


_PATHS = "<paths>"  # in an environment: the names bound once to a path whose last parts `_fold` computes


def _constant_names(tree: ast.AST) -> dict[str, Any]:
    """Rule 23: the names a module binds exactly once, anywhere in it, to an expression `_pure` evaluates.

    Under the key `_PATHS`, which is no identifier, the names bound once to a path `_fold`
    computes the last parts of (`_DIR = _ROOT / "data" / "gold_judged"`).

    A name bound twice, or bound by anything but a plain assignment (an argument, a loop, an
    import, a `with`, a `def`), is left out: which value a use sees would be a guess.
    """
    stores: dict[str, int] = {}
    for n in ast.walk(tree):
        names: list[str] = []
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            names = [n.id]
        elif isinstance(n, ast.arg):
            names = [n.arg, n.arg]  # an argument is bound at every call
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [n.name, n.name]
        elif isinstance(n, ast.alias):
            names = [(n.asname or n.name).split(".")[0]] * 2
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            names = [name for name in n.names for _ in (0, 1)]
        elif isinstance(n, ast.ExceptHandler) and n.name:
            names = [n.name, n.name]
        for name in names:
            stores[name] = stores.get(name, 0) + 1
    candidates: list[tuple[str, ast.AST, int | None]] = []
    target: ast.AST
    value: ast.AST
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and len(n.targets) == 1:
            target, value = n.targets[0], n.value
        elif isinstance(n, ast.AnnAssign) and n.value is not None:
            target, value = n.target, n.value
        else:
            continue
        if isinstance(target, ast.Name):
            candidates.append((target.id, value, None))
        elif isinstance(target, (ast.Tuple, ast.List)) and all(isinstance(e, ast.Name) for e in target.elts):
            candidates += [(e.id, value, i) for i, e in enumerate(target.elts) if isinstance(e, ast.Name)]
    env: dict[str, Any] = {}
    pending = [c for c in candidates if stores.get(c[0]) == 1]
    while pending:
        left = []
        for name, bound_to, index in pending:
            got = _pure(bound_to, env)
            if got is not _MISSING and index is not None:
                got = got[index] if isinstance(got, (tuple, list)) and index < len(got) else _MISSING
            if got is _MISSING:
                left.append((name, bound_to, index))
            else:
                env[name] = got
        if len(left) == len(pending):
            break
        pending = left
    paths: dict[str, str] = {}
    for _ in range(4):  # a path built on a path, a few deep
        scope = {**env, _PATHS: paths}
        for name, bound_to, index in pending:
            folded = _fold(bound_to, scope) if index is None and name not in paths else None
            if folded is not None:
                paths[name] = folded
    env[_PATHS] = paths
    return env


def _fold(node: ast.AST, env: dict[str, Any] | None = None) -> str | None:
    """The string an expression evaluates to when literals alone decide it; None otherwise.

    With `env` (rule 23), also when literals and the module's constant names decide it.
    """
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if env is not None:
        if isinstance(node, ast.Name):
            known = env.get(node.id)
            path: str | None = env.get(_PATHS, {}).get(node.id)
            return known if isinstance(known, str) else path
        value = _pure(node, env)
        if isinstance(value, str):
            return value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _fold(node.left, env), _fold(node.right, env)
        return None if left is None or right is None else left + right
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):  # pathlib: the last literal parts of a path
        right = _fold(node.right, env)
        if right is None:
            return None
        left = _fold(node.left, env)
        return right if left is None else f"{left}/{right}"
    if isinstance(node, ast.JoinedStr):
        parts = [_fold(v.value, env) if isinstance(v, ast.FormattedValue) and v.conversion == -1 and v.format_spec is None else _fold(v, env) for v in node.values]
        return None if any(part is None for part in parts) else "".join(part for part in parts if part is not None)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and not node.keywords:
        owner, args = node.func.value, [_fold(arg, env) for arg in node.args]
        if node.func.attr == "join" and len(node.args) == 1 and isinstance(node.args[0], (ast.Tuple, ast.List)):
            sep, items = _fold(owner, env), [_fold(item, env) for item in node.args[0].elts]
            if sep is not None and all(item is not None for item in items):
                return sep.join(item for item in items if item is not None)
        if node.func.attr in ("with_suffix", "with_name") and len(args) == 1 and args[0] is not None:
            base = _fold(owner, env)
            if node.func.attr == "with_name":
                return args[0]
            return None if base is None else base + args[0]
        if node.func.attr == "format" and all(arg is not None for arg in args):
            template = _fold(owner, env)
            try:
                return None if template is None else template.format(*args)
            except (IndexError, KeyError, ValueError):
                return None
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("Path", "PurePath", "str") and not node.keywords:
        parts = [_fold(arg, env) for arg in node.args]
        return None if not parts or any(part is None for part in parts) else "/".join(part for part in parts if part is not None)
    return None


@dataclass(frozen=True)
class SourceFacts:
    """What rules 18 and 23 read from one Python source."""

    literals: tuple[str, ...]
    built: tuple[str, ...]
    listings: tuple[tuple[str, str | None, str | None], ...]  # (the call, its directory where computable, its pattern likewise)
    environment: tuple[str, ...]  # variable names read; `*` where the name is not a literal


def _listing_calls(tree: ast.AST, env: dict[str, Any]) -> list[tuple[str, str | None, str | None]]:
    """Rule 23: every call that lists a directory, with the directory and the pattern where they can be computed."""
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        attr = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else None
        if attr not in _LISTING_ATTRS:
            continue
        module_call = isinstance(func, ast.Name) or (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in ("os", "glob"))
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "ast":
            continue  # `ast.walk` walks a syntax tree
        first = _fold(node.args[0], env) if node.args else None
        if module_call:  # os.listdir(d), glob.glob(pattern)
            directory, pattern = (None, first) if attr in ("glob", "iglob") else (first, None)
        else:  # Path(d).glob(pattern), Path(d).iterdir()
            assert isinstance(func, ast.Attribute)
            directory, pattern = _fold(func.value, env), first if attr in ("glob", "rglob") else None
        found.append((ast.unparse(node), directory, pattern))
    return found


def _environment_reads(tree: ast.AST, env: dict[str, Any]) -> list[str]:
    """Rule 23: the environment variables a source reads, `*` for one it does not name by a computable string."""
    def is_environ(node: ast.AST) -> bool:
        return (isinstance(node, ast.Attribute) and node.attr in _ENVIRON_NAMES) or (isinstance(node, ast.Name) and node.id in _ENVIRON_NAMES)

    named: dict[int, str] = {}
    for node in ast.walk(tree):
        key: ast.AST | None = None
        holder: ast.AST | None = None
        if isinstance(node, ast.Subscript) and is_environ(node.value):
            holder, key = node.value, node.slice
        elif isinstance(node, ast.Call) and node.args:
            if is_environ(node.func):  # os.getenv("X")
                holder, key = node.func, node.args[0]
            elif isinstance(node.func, ast.Attribute) and node.func.attr in ("get", "pop", "setdefault") and is_environ(node.func.value):
                holder, key = node.func.value, node.args[0]
        if holder is not None and key is not None:
            named[id(holder)] = _fold(key, env) or "*"
    return sorted({named.get(id(node), "*") for node in ast.walk(tree) if is_environ(node)})


def _source_facts(root: Path, rel: str) -> SourceFacts | None:
    """Rules 18 and 23 for one Python source. None when the file does not parse.

    A literal is every `str` constant, docstrings included; a built string is one `_fold`
    computes from an expression that is not itself a literal, or (rule 23) one inside the
    value `_pure` gives an expression or a constant name.
    """
    try:
        tree = ast.parse((root / rel).read_text(errors="replace"))
    except SyntaxError:
        return None
    env = _constant_names(tree)
    literals: list[str] = []
    built: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str):
                literals.append(node.value)
        elif isinstance(node, (ast.BinOp, ast.JoinedStr, ast.Call, ast.Subscript, ast.ListComp, ast.Tuple, ast.List, ast.IfExp)):
            folded = _fold(node, env)
            if folded is not None:
                built.append(folded)
            elif not isinstance(node, (ast.Tuple, ast.List)):
                value = _pure(node, env)
                built.extend(_pure_strings(value) if value is not _MISSING else [])
    for name, bound in env.items():
        built.extend(_pure_strings(bound) if name != _PATHS else bound.values())
    return SourceFacts(tuple(literals), tuple(built), tuple(_listing_calls(tree, env)), tuple(_environment_reads(tree, env)))


def _source_strings(root: Path, rel: str) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """Rule 18 for one Python source: (its string literals, what its expressions build from them)."""
    facts = _source_facts(root, rel)
    return None if facts is None else (facts.literals, facts.built)


def _is_pattern(text: str) -> bool:
    return len(text) <= 200 and "\n" not in text and " " not in text and any(c in text for c in "*?[")


def _pattern_selects(pattern: str, post_hoc: list[str], others: list[str]) -> list[str]:
    """The post-hoc artifacts a file pattern selects, by rule 18's reading."""
    try:
        if "/" in pattern:
            anchored = pattern.lstrip("./")
            return [p for p in post_hoc if fnmatch.fnmatchcase(p, anchored) or fnmatch.fnmatchcase(p, f"*/{anchored}")]
        hits = [p for p in post_hoc if fnmatch.fnmatchcase(Path(p).name, pattern)]
        return hits if hits and not any(fnmatch.fnmatchcase(Path(p).name, pattern) for p in others) else []
    except re.error:
        return []


def _computed_reads(root: Path, source: str, post_hoc: list[str], others: list[str], sections: list[tuple[str, str]]) -> list[str]:
    """Rule 18: names a verdict-path source computes rather than spells, and the patterns it globs."""
    if not source.endswith(".py"):
        return []
    strings = _source_strings(root, source)
    if strings is None:
        return [f"{source}: on the path of a registered verdict, and does not parse as Python; rule 18 cannot read it"]
    literals, built = strings
    built = tuple(dict.fromkeys(built))
    text = (root / source).read_text(errors="replace")
    findings = []
    for path in post_hoc:
        name, stem = Path(path).name, Path(path).stem
        if name in text or stem in text:
            continue  # rule 5 reports it
        if any(stem in value for value in built):
            findings.append(f"{source}: on the path of a registered verdict, and builds the name of the post-hoc artifact {name} from parts")
            continue
        for cut in range(_MIN_HALF, len(stem) - _MIN_HALF + 1):
            head, tail = stem[:cut], stem[cut:]
            if any(v.endswith(head) for v in literals) and any(v.startswith(tail) for v in literals):
                findings.append(
                    f"{source}: on the path of a registered verdict, and holds the two halves `{head}` and `{tail}` "
                    f"of the post-hoc artifact {name}"
                )
                break
    for mixed, section in sections:
        if section not in text and any(section in value for value in built):
            findings.append(f"{source}: on the path of a registered verdict, and builds the name of the post-hoc section `{section}` of {mixed} from parts")
    for pattern in sorted({v for v in (*literals, *built) if _is_pattern(v)}):
        selected = _pattern_selects(pattern, post_hoc, others)
        if selected:
            findings.append(
                f"{source}: on the path of a registered verdict, and the file pattern `{pattern}` selects "
                f"{len(selected)} post-hoc artifact(s), {Path(selected[0]).name} among them"
            )
    facts = _source_facts(root, source)
    if facts is not None:
        findings.extend(_listing_findings(source, facts, post_hoc))
        findings.extend(_environment_findings(source, facts))
    return findings


def _listing_findings(source: str, facts: SourceFacts, post_hoc: list[str]) -> list[str]:
    """Rule 23: every directory listing is declared, lists the declared directory, and that directory holds nothing post hoc."""
    findings = []
    declared = {entry.call: entry for entry in DECLARED_LISTINGS if entry.source == source}
    for call, directory, pattern in facts.listings:
        entry = declared.get(call)
        if entry is None:
            findings.append(
                f"{source}: on the path of a registered verdict, and lists a directory (`{call}`) with no entry in "
                "DECLARED_LISTINGS; the gate does not evaluate what a listing is filtered to"
            )
            continue
        # A pattern may carry the directory (`glob.glob("data/*.json")`); rule 18 reads those.
        if pattern is not None and "/" in pattern:
            directory = pattern.rsplit("/", 1)[0] if directory is None else f"{directory}/{pattern.rsplit('/', 1)[0]}"
        computed = None if directory is None else directory.strip("/")
        if computed != entry.directory and not (computed and entry.directory and computed.endswith("/" + entry.directory)):
            findings.append(
                f"{source}: `{call}` lists " + ("a directory the gate cannot compute" if computed is None else f"`{computed}`")
                + ", and DECLARED_LISTINGS says " + ("it is handed over at run time" if entry.directory is None else f"`{entry.directory}`")
            )
    for entry in DECLARED_LISTINGS:
        if entry.source != source:
            continue
        if entry.call not in {call for call, _, _ in facts.listings}:
            findings.append(f"DECLARED_LISTINGS names `{entry.call}` in {source}, which no longer holds it; remove the entry")
        inside = [p for p in post_hoc if entry.directory is not None and (entry.directory in ("", ".") or p.startswith(entry.directory.rstrip("/") + "/"))]
        if inside:
            findings.append(
                f"{source}: `{entry.call}` lists `{entry.directory}`, which holds {len(inside)} post-hoc artifact(s), "
                f"{Path(inside[0]).name} among them"
            )
    return findings


def _environment_findings(source: str, facts: SourceFacts) -> list[str]:
    """Rule 23: every environment variable a verdict-path source reads is declared."""
    findings = []
    for name in facts.environment:
        if (source, name) not in DECLARED_ENVIRONMENT:
            what = "the environment under a name the gate cannot compute" if name == "*" else f"the environment variable `{name}`"
            findings.append(
                f"{source}: on the path of a registered verdict, and reads {what} with no entry in DECLARED_ENVIRONMENT; "
                "what it holds is in no committed file"
            )
    for (declared_source, name) in sorted(DECLARED_ENVIRONMENT):
        if declared_source == source and name not in facts.environment:
            findings.append(f"DECLARED_ENVIRONMENT names `{name}` in {source}, which no longer reads it; remove the entry")
    return findings


def check_read_graph(root: Path, tracked: list[str]) -> list[str]:
    findings = []
    post_hoc = sorted({Path(d.path).name for d in DERIVED if d.kind == "post_hoc"})
    post_hoc_paths = sorted(d.path for d in DERIVED if d.kind == "post_hoc")
    other_paths = sorted({*locked_paths(), *(d.path for d in DERIVED if d.kind != "post_hoc")})
    post_hoc_sections = [(mixed, k) for mixed, others in sorted(MIXED_OTHER.items()) for k, kind in sorted(others.items()) if kind == "post_hoc"]
    for source in _expand(root, tracked, VERDICT_PATH_SOURCES):
        text = (root / source).read_text(errors="replace")
        findings.extend(_computed_reads(root, source, post_hoc_paths, other_paths, post_hoc_sections))  # rule 18
        for basename in post_hoc:
            if basename in text or Path(basename).stem in text:  # D167: with or without the suffix
                findings.append(
                    f"{source}: on the path of a registered verdict, and names the post-hoc artifact {basename}"
                )
        for mixed, others in sorted(MIXED_OTHER.items()):
            for section in sorted(k for k, kind in others.items() if kind == "post_hoc"):
                if section in text:
                    findings.append(f"{source}: on the path of a registered verdict, and names the post-hoc section `{section}` of {mixed}")
    for reg in REGISTERED:
        if not (root / reg.runner).is_file():
            findings.append(f"{reg.hypothesis}: runner {reg.runner} is gone")
    return findings


def _strings(obj: Any, prefix: str = "") -> list[tuple[str, str]]:
    """(dotted path, text) for every key and every string value, at any depth."""
    found: list[tuple[str, str]] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            path = f"{prefix}.{key}" if prefix else key
            found.append((path, key))
            found.extend(_strings(value, path))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            found.extend(_strings(value, f"{prefix}[{index}]"))
    elif isinstance(obj, str):
        found.append((prefix, obj))
    return found


def check_companions(
    root: Path, tracked: list[str], booleans: dict[str, dict[str, bool]]
) -> tuple[list[str], list[dict[str, Any]]]:
    """Rule 12: a post-hoc companion is labelled, verdict-free, current, and referenced by nothing registered."""
    findings: list[str] = []
    seen: list[dict[str, Any]] = []
    declared = {c.path for c in POSTHOC_COMPANIONS}
    verdict_keys = VERDICT_KEYS | {path.rpartition(".")[2] for name in booleans for path in booleans[name]} | {
        key for key, bears_on in KNOWN_BOOLEANS.items() if bears_on
    }
    path_sources = _expand(root, tracked, VERDICT_PATH_SOURCES)
    card_digest = _load(root, CARD).get("content_digest") if (root / CARD).is_file() else None
    for rel in tracked:
        if fnmatch.fnmatchcase(rel, SPACE_DATA_GLOB) and rel not in SURFACE_JSON and rel not in declared:
            findings.append(f"{rel}: a file the Space loads that is neither a registered surface nor a declared post-hoc companion")
    for companion in POSTHOC_COMPANIONS:
        rel = companion.path
        if rel in SURFACE_JSON or any(rel == d.path for d in DERIVED):
            findings.append(f"{rel}: a post-hoc companion cannot also be a registered surface or a data artifact")
        if companion.beside not in SURFACE_JSON:
            findings.append(f"{rel}: stands beside {companion.beside}, which is not a registered surface")
        if companion.writer in path_sources:
            findings.append(f"{rel}: its writer {companion.writer} is on the path of a registered verdict")
        if not (root / companion.writer).is_file():
            findings.append(f"{rel}: its writer {companion.writer} is gone")
        else:
            writer_text = (root / companion.writer).read_text(errors="replace")
            outputs = re.search(r"^OUTPUTS\b[^=]*=\s*\(([^)]*)\)", writer_text, re.M)
            if outputs is None:
                findings.append(f"{companion.writer}: a companion writer declares its outputs in one `OUTPUTS` tuple; none found")
            else:
                constants = dict(re.findall(r'^([A-Z_]+)\s*=\s*"([^"]+)"', writer_text, re.M))
                names = re.findall(r"[A-Z_]+", outputs.group(1))
                if not names or any(constants.get(name) not in declared for name in names):
                    findings.append(f"{companion.writer}: `OUTPUTS` names a file that is not a declared post-hoc companion")
        basename = Path(rel).name
        for source in path_sources:
            if basename in (root / source).read_text(errors="replace"):
                findings.append(f"{source}: on the path of a registered verdict, and names the post-hoc companion {basename}")
        for surface in SURFACE_JSON:
            if (root / surface).is_file() and basename in (root / surface).read_text(errors="replace"):
                findings.append(f"{surface}: a registered surface names the post-hoc companion {basename}")
        if not (root / rel).is_file():
            findings.append(f"{rel}: a declared post-hoc companion is missing")
            continue
        try:
            payload = _load(root, rel)
        except json.JSONDecodeError:
            findings.append(f"{rel}: a post-hoc companion that does not parse")
            continue
        key, value = COMPANION_LABEL
        if not isinstance(payload, dict) or payload.get(key) != value:
            findings.append(f"{rel}: a post-hoc companion must say `{key}: {value}` at its top level")
            continue
        for dotted, _key, _value in _boolean_paths(payload):
            findings.append(f"{rel}: `{dotted}` is a boolean; a post-hoc companion states none")
        for dotted, text in _strings(payload):
            if text in verdict_keys:
                findings.append(f"{rel}: `{dotted}` carries the verdict or diagnostic key `{text}`")
            elif (match := HYPOTHESIS_NAME.search(text)) is not None:
                findings.append(f"{rel}: `{dotted}` names {match.group(0)}; a post-hoc companion names no hypothesis")
        named_digest = None
        for dotted, text in _strings(payload):
            if dotted.rpartition(".")[2] == "content_digest":
                named_digest = text
        if rel == "MEASUREMENT_CARD.POSTHOC.json" and named_digest != card_digest:
            findings.append(f"{rel}: qualifies a card with content digest {named_digest}; {CARD} has {card_digest}")
        seen.append({
            "path": rel, "beside": companion.beside, "writer": companion.writer, "decision": companion.decision,
            "self_label": {key: value}, "sha256": sha256(root / rel),
        })
    return findings, seen


def check_downstream(root: Path, verdicts: dict[str, dict[str, Any]], lock: dict[str, str]) -> list[str]:
    findings = []
    post_hoc_paths = [d.path for d in DERIVED if d.kind == "post_hoc"]
    if (root / CARD).is_file():
        claims = _load(root, CARD)["claims"]
        for claim in claims:
            for rel in post_hoc_paths:
                if rel in claim["record_ref"]:
                    findings.append(f"{CARD}: a claim cites the post-hoc artifact {rel} as its record")
        for reg in REGISTERED:
            if not reg.verdict_fields:
                continue
            citing = [c for c in claims if all(rel in c["record_ref"] for rel in reg.records)]
            if len(citing) != 1:
                findings.append(
                    f"{CARD}: {len(citing)} claim(s) cite every registered {reg.hypothesis} record; expected one"
                )
                continue
            statement = citing[0]["statement"]
            if not statement.startswith(reg.hypothesis):
                findings.append(f"{CARD}: the claim citing the {reg.hypothesis} records does not open with it")
            holds = next((verdicts.get(reg.hypothesis, {}).get(k) for k in ("holds", "h2_holds") if k in verdicts.get(reg.hypothesis, {})), None)
            says_not = re.search(rf"{reg.hypothesis} does not hold", statement, re.I) is not None
            if holds is False and not says_not:
                findings.append(f"{CARD}: the registered {reg.hypothesis} record does not hold; the claim does not say so")
            if holds is True and says_not:
                findings.append(f"{CARD}: the registered {reg.hypothesis} record holds; the claim says it does not")
    else:
        findings.append(f"{CARD} is missing")
    if (root / SPACE_STATS).is_file():
        h2 = _load(root, SPACE_STATS).get("h2", {})
        registered = verdicts.get("H2", {})
        for stats_key, record_key in (("holds", "h2_holds"), ("threshold", "h2_threshold"), ("cluster_by", "cluster_by"), ("B", "B"), ("seed", "seed")):
            if record_key in registered and h2.get(stats_key) != registered[record_key]:
                findings.append(
                    f"{SPACE_STATS}: h2.{stats_key} is {h2.get(stats_key)!r}; the registered records say "
                    f"{registered[record_key]!r}"
                )
    else:
        findings.append(f"{SPACE_STATS} is missing")
    script = root / H6_POSTHOC_SCRIPT
    if script.is_file():
        match = re.search(r'^REGISTERED_RECORD_SHA256 = "([0-9a-f]{64})"$', script.read_text(), re.M)
        if match is None:
            findings.append(f"{H6_POSTHOC_SCRIPT}: no REGISTERED_RECORD_SHA256 pin found")
        elif lock and match.group(1) != lock.get("data/rung1_distillation.json"):
            findings.append(f"{H6_POSTHOC_SCRIPT}: its pinned digest of the registered H6 record is not the one in {LOCK}")
    if (root / PROBE).is_file():
        probe_digest = sha256(root / PROBE)
        for rel in PROBE_DIGEST_HOLDERS:
            if (root / rel).is_file() and _load(root, rel).get("probe_sha256") != probe_digest:
                findings.append(f"{rel}: its probe_sha256 is not the digest of the committed {PROBE}")
    return findings


def _boolean_paths(obj: Any, prefix: str = "") -> list[tuple[str, str, bool]]:
    """(dotted path, key, value) of every boolean leaf, at any depth, lists included."""
    found: list[tuple[str, str, bool]] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            path = f"{prefix}.{key}" if prefix else key
            if isinstance(value, bool):
                found.append((path, key, value))
            else:
                found.extend(_boolean_paths(value, path))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            found.extend(_boolean_paths(value, f"{prefix}[{index}]"))
    return found


def section_digest(section: Any) -> str:
    """SHA-256 of the section as canonical JSON: sorted keys, no whitespace, ASCII."""
    return hashlib.sha256(json.dumps(section, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _section_name(section: Section) -> str:
    return f"{section.file}#{section.path}"


def read_section_lock(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for number, line in enumerate(path.read_text().splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        digest, sep, name = line.partition("  ")
        if not sep or not re.fullmatch(r"[0-9a-f]{64}", digest) or "#" not in name or name in entries:
            raise ValueError(f"{SECTION_LOCK}:{number}: not a unique `<sha256>  <file>#<path>` line")
        entries[name] = digest
    return entries


def registered_sections(root: Path, findings: list[str]) -> dict[str, Any]:
    """The content of each registered section, by section name; a missing one is a finding."""
    sections: dict[str, Any] = {}
    for section in REGISTERED_SECTIONS:
        if not (root / section.file).is_file():
            continue  # the classification and lock checks report the missing file
        try:
            sections[section.name] = _at(_load(root, section.file), section.path)
        except KeyError:
            findings.append(f"{section.file}: registered section `{section.path}` ({section.name}) is missing")
    return sections


def registered_booleans(sections: dict[str, Any], verdicts: dict[str, dict[str, Any]]) -> dict[str, dict[str, bool]]:
    """Per registered section or whole-record hypothesis: every boolean it states, by path."""
    booleans = {
        name: {path: value for path, key, value in _boolean_paths(content) if key not in SECTION_BOOKKEEPING}
        for name, content in sections.items()
    }
    for reg in REGISTERED:
        if reg.verdict_fields:
            booleans[reg.hypothesis] = {k: v for k, v in verdicts.get(reg.hypothesis, {}).items() if isinstance(v, bool)}
    return booleans


def check_section_lock(root: Path, sections: dict[str, Any]) -> tuple[list[str], dict[str, str]]:
    lock_path = root / SECTION_LOCK
    if not lock_path.is_file():
        return [f"{SECTION_LOCK} is missing: no registered section of a mixed file is locked without it"], {}
    try:
        lock = read_section_lock(lock_path)
    except ValueError as exc:
        return [str(exc)], {}
    findings = []
    wanted = {_section_name(section): section for section in REGISTERED_SECTIONS}
    for name, section in sorted(wanted.items()):
        if name not in lock:
            findings.append(f"{name}: a registered section, but has no line in {SECTION_LOCK}")
        elif section.name in sections and (actual := section_digest(sections[section.name])) != lock[name]:
            findings.append(
                f"{name}: locked at {lock[name][:12]}, now {actual[:12]}. A registered section changes "
                "only with a docs/DECISIONS.md entry and a hand-edited lock line"
            )
    for name in sorted(set(lock) - set(wanted)):
        findings.append(f"{name}: has a line in {SECTION_LOCK} but is not a registered section here")
    return findings, lock


def check_booleans(
    root: Path, booleans: dict[str, dict[str, bool]]
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Rules 8 and 9: every boolean outside a registered section is accounted for."""
    findings: list[str] = []
    copies: list[dict[str, Any]] = []
    alternatives: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    registered_keys = {path.rpartition(".")[2] for name in booleans for path in booleans[name]} - VERDICT_KEYS
    inside: dict[str, list[str]] = {}
    for section in REGISTERED_SECTIONS:
        inside.setdefault(section.file, []).append(section.path)
    divergent: set[tuple[str, str]] = set()
    seen_copies: set[tuple[str, str]] = set()
    seen_alternatives: set[tuple[str, str]] = set()
    for derived in DERIVED:
        path = root / derived.path
        if not path.is_file() or path.suffix != ".json":
            continue
        # Per file, not per boolean: one artifact holds a boolean per frame.
        inside_prefixes = tuple(f"{prefix}." for prefix in inside.get(derived.path, []))
        alternative_parents = [p for (f, p) in SECTION_ALTERNATIVES if f == derived.path]
        for dotted, key, value in _boolean_paths(_load(root, derived.path)):
            if key in VERDICT_KEYS:
                continue  # rule 4
            if inside_prefixes and dotted.startswith(inside_prefixes):
                continue  # inside a registered section of a mixed file: rule 7 locks it
            if (derived.path, dotted) in BOOLEAN_COPIES:
                name, rel = BOOLEAN_COPIES[(derived.path, dotted)]
                seen_copies.add((derived.path, dotted))
                if rel not in booleans.get(name, {}):
                    findings.append(f"{derived.path}: `{dotted}` is declared a copy of {name}'s `{rel}`, which the record does not state")
                elif booleans[name][rel] != value:
                    findings.append(f"{derived.path}: `{dotted}` is {value!r}; the registered {name} record says {booleans[name][rel]!r}")
                copies.append({"file": derived.path, "path": dotted, "section": name, "field": rel})
                continue
            parent = next((p for p in alternative_parents if dotted.startswith(f"{p}.")), None)
            if parent is not None:
                name = SECTION_ALTERNATIVES[(derived.path, parent)]
                seen_alternatives.add((derived.path, parent))
                rel = dotted[len(parent) + 1:]
                registered = booleans.get(name, {}).get(rel)
                differs = registered is not None and registered != value
                acknowledged = ACKNOWLEDGED_BOOLEAN_DIVERGENCES.get((derived.path, dotted))
                if registered is None and key in registered_keys:  # rule 21
                    findings.append(
                        f"{derived.path}: `{dotted}` is under a registered verdict key inside the declared alternative "
                        f"`{parent}`, at a path the registered {name} section does not state; it is compared with nothing"
                    )
                if differs:
                    divergent.add((derived.path, dotted))
                    if acknowledged is None:
                        findings.append(
                            f"{derived.path}: post-hoc `{dotted}` is {value!r} where the registered {name} record "
                            f"says {registered!r}, and no decision acknowledges it in ACKNOWLEDGED_BOOLEAN_DIVERGENCES"
                        )
                alternatives.append({
                    "file": derived.path, "field": dotted, "section": name, "value": value, "registered_value": registered,
                    "differs_from_registered": differs, "acknowledged_by": acknowledged if differs else None,
                })
                continue
            if key in registered_keys:
                findings.append(
                    f"{derived.path}: `{dotted}` carries a registered record's verdict key and is neither a "
                    "declared copy (BOOLEAN_COPIES) nor inside a declared alternative (SECTION_ALTERNATIVES)"
                )
            elif key not in KNOWN_BOOLEANS:
                findings.append(
                    f"{derived.path}: boolean `{dotted}` is under a key not listed in KNOWN_BOOLEANS. Say whether "
                    "it is bookkeeping or a diagnostic that bears on a hypothesis"
                )
            elif KNOWN_BOOLEANS[key]:
                diagnostics.append({"file": derived.path, "field": dotted, "bears_on": KNOWN_BOOLEANS[key], "value": value})
    for (name, dotted) in sorted(set(BOOLEAN_COPIES) - seen_copies):
        if (root / name).is_file():
            findings.append(f"{name}: declared copy `{dotted}` is missing")
    for (name, dotted) in sorted(set(SECTION_ALTERNATIVES) - seen_alternatives):
        if (root / name).is_file():
            findings.append(f"{name}: declared alternative section `{dotted}` is missing or states no boolean")
    for (name, dotted), decision in sorted(ACKNOWLEDGED_BOOLEAN_DIVERGENCES.items()):
        if (name, dotted) not in divergent:
            findings.append(
                f"{name}: `{dotted}` is acknowledged ({decision}) as differing from the registered record, "
                "but it no longer does; remove the acknowledgement"
            )
    for key in sorted(registered_keys & set(KNOWN_BOOLEANS)):
        findings.append(f"KNOWN_BOOLEANS lists `{key}`, which is a registered record's verdict key")
    return findings, copies, alternatives, diagnostics


def surface_files(tracked: list[str]) -> list[str]:
    own = {REPORT_JSON}
    docs = [p for p in tracked if fnmatch.fnmatchcase(p, "docs/*.json") and "/" not in p[len("docs/"):] and p not in own]
    return sorted({*(p for p in SURFACE_JSON if p in tracked), *docs})


def check_surfaces(root: Path, tracked: list[str], booleans: dict[str, dict[str, bool]]) -> tuple[list[str], list[dict[str, Any]]]:
    """Rule 10: on a surface, a registered boolean key is a declared, equal copy; no diagnostic appears."""
    findings: list[str] = []
    seen: list[dict[str, Any]] = []
    verdict_keys = VERDICT_KEYS | {path.rpartition(".")[2] for name in booleans for path in booleans[name]}
    diagnostic_keys = {key for key, bears_on in KNOWN_BOOLEANS.items() if bears_on}
    for rel in surface_files(tracked):
        if not (root / rel).is_file():
            continue
        try:
            payload = _load(root, rel)
        except json.JSONDecodeError:
            findings.append(f"{rel}: a JSON surface that does not parse")
            continue
        for dotted, key, value in _boolean_paths(payload):
            if key in diagnostic_keys:
                findings.append(f"{rel}: `{dotted}` is a post-hoc diagnostic boolean on a surface that states registered verdicts")
            elif key in verdict_keys or (rel, dotted) in SURFACE_COPIES:
                declared = SURFACE_COPIES.get((rel, dotted))
                if declared is None:
                    findings.append(f"{rel}: verdict-shaped boolean `{dotted}` is not declared in SURFACE_COPIES")
                    continue
                name, field = declared
                if field not in booleans.get(name, {}):
                    findings.append(f"{rel}: `{dotted}` is declared a copy of {name}'s `{field}`, which the record does not state")
                elif booleans[name][field] != value:
                    findings.append(f"{rel}: `{dotted}` is {value!r}; the registered {name} record says {booleans[name][field]!r}")
                seen.append({"file": rel, "path": dotted, "section": name, "field": field})
            elif rel in SURFACE_JSON and key not in SURFACE_BOOLEANS:  # D167
                findings.append(f"{rel}: boolean `{dotted}` is under a key not listed in SURFACE_BOOLEANS")
            elif rel not in SURFACE_JSON and not dated_boolean_admitted(rel, key):  # rule 19
                elsewhere = dated_boolean_elsewhere(rel, key)
                findings.append(
                    f"{rel}: boolean `{dotted}` is under a key not listed in DATED_BOOLEANS for this record"
                    + (f" (it is listed for {', '.join(elsewhere)}, and a key is admitted only in its own record)" if elsewhere else "")
                    + ". A dated record states what a command observed; if that is what this is, add the key under "
                    f"`{rel}` in scripts/check_registered_boundaries.py"
                )
            elif rel not in SURFACE_JSON:  # rule 24
                places = dated_boolean_places(rel, key)
                if places is not None and dated_boolean_position(dotted) not in places:
                    findings.append(
                        f"{rel}: boolean `{dotted}` is under a key listed for this record, at a place DATED_BOOLEAN_POSITIONS "
                        f"does not list for it (listed: {', '.join(sorted(places)) or 'none'}). The key is admitted where the "
                        "record's writer puts it and nowhere else in the record"
                    )
    declared_seen = {(item["file"], item["path"]) for item in seen}
    for (rel, dotted) in sorted(set(SURFACE_COPIES) - declared_seen):
        if (root / rel).is_file():
            findings.append(f"{rel}: declared copy `{dotted}` of a registered verdict is missing")
    return findings, seen


def check_prose(root: Path, tracked: list[str], booleans: dict[str, dict[str, bool]]) -> tuple[list[str], list[str]]:
    """Rule 11: no reader-facing file states a verdict the record contradicts, in the fixed phrasings."""
    findings: list[str] = []
    wanted = tuple(
        (hypothesis, field, booleans[name][field])
        for hypothesis, (name, field) in sorted(PROSE_VERDICTS.items()) if field in booleans.get(name, {})
    )
    scanned = [rel for rel in prose_files(tracked) if (root / rel).is_file()]
    for rel in scanned:
        findings.extend(_prose_findings(root, rel, wanted))
    return findings, scanned


def prose_files(tracked: list[str]) -> list[str]:
    """Rule 16: the nine files of rule 11, the other reader-facing text, and the JSON the gate reads."""
    json_read = {*(d.path for d in DERIVED if d.path.endswith(".json")), *surface_files(tracked), *(c.path for c in POSTHOC_COMPANIONS)}
    wider = [
        p for p in tracked
        if (p.endswith(".md") and ("/" not in p or (p.startswith("docs/") and "/" not in p[len("docs/"):])))
        or any(fnmatch.fnmatchcase(p, g) for g in PROSE_SOURCE_GLOBS) or p in json_read
    ]
    listed = [p for p in PROSE_SURFACES if p in tracked]
    return listed + sorted(p for p in wider if p not in listed and p not in PROSE_UNREAD)


def _clause_start(text: str, at: int) -> int:
    """Where the clause holding `at` begins: after the last full stop, semicolon or blank line."""
    return max(text.rfind(".", 0, at), text.rfind(";", 0, at), text.rfind("\n\n", 0, at)) + 1


def _modal_scope(before: str) -> str:
    """Rule 22: the part of `before` after its last colon or dash, which is as far back as a modal or a negation reaches."""
    ends = [m.end() for m in _MODAL_SCOPE_END.finditer(before)]
    return before[ends[-1]:] if ends else before


def _hedged(before: str) -> bool:
    """Rule 22: is a statement that follows `before` in its clause conditional on it?"""
    if PROSE_SUBORDINATORS.search(before):
        return True
    return PROSE_MODALS.search(_modal_scope(before)) is not None


def _prose_findings(root: Path, rel: str, wanted: tuple[tuple[str, str, bool], ...]) -> list[str]:
    findings: list[str] = []
    text = (root / rel).read_text(errors="replace")
    lowered = text.lower()
    for hypothesis, field, holds in wanted:
        if hypothesis.lower() not in lowered:
            continue
        name = re.escape(hypothesis)
        patterns = [(PROSE_DENY.format(h=name), False)] if holds else [
            (PROSE_AFFIRM.format(h=name), False), (PROSE_AFFIRM_INVERTED.format(h=name), True),
        ]
        for pattern, inverted in patterns:
            for match in re.finditer(pattern, text):
                before = text[_clause_start(text, match.start()):match.start()]
                if _hedged(before) or (inverted and PROSE_NEGATIONS.search(_modal_scope(before))):
                    continue
                if re.match(r"[^.!?\n]*\?", text[match.end():]):  # D167: a question asserts nothing
                    continue
                line = text.count("\n", 0, match.start()) + 1
                said = " ".join(match.group(0).split())
                findings.append(
                    f"{rel}:{line}: says `{said}`; the registered {hypothesis} record says "
                    f"`{field}` is {str(holds).lower()}"
                )
    return findings


def _scalar_paths(obj: Any, prefix: str = "") -> list[tuple[str, str, Any]]:
    """(dotted path, key, value) of every leaf under a key that is not a container, at any depth."""
    found: list[tuple[str, str, Any]] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            path = f"{prefix}.{key}" if prefix else key
            if isinstance(value, (dict, list)):
                found.extend(_scalar_paths(value, path))
            else:
                found.append((path, key, value))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            if isinstance(value, (dict, list)):
                found.extend(_scalar_paths(value, f"{prefix}[{index}]"))
    return found


def _shapes(obj: Any, verdict_keys: frozenset[str]) -> list[tuple[str, str]]:
    """Rule 13 for one parsed file: (dotted path, what is wrong with it), or ("?path", ...) for a claim to check."""
    found: list[tuple[str, str]] = []
    for dotted, key, value in _scalar_paths(obj):
        if value is None:
            continue
        if key in verdict_keys and not isinstance(value, bool):
            found.append((dotted, f"holds {value!r} under a registered verdict key; a verdict is a boolean"))
        elif HYPOTHESIS_KEY.match(key):
            found.append((dotted, f"is {value!r} under a key that names a hypothesis"))
        elif VERDICT_STRING_KEY.search(key) and isinstance(value, str) and VERDICT_STRING_AFFIRMS.match(value):  # rule 17
            found.append((dotted, f"is {value!r} under a key that says it is a verdict"))
        elif (REGISTRATION_KEY.match(key) and value is True) or (
            key in REGISTRATION_LABEL_KEYS and isinstance(value, str) and value.lower().replace("-", "_") in REGISTRATION_WORDS
        ):
            found.append(("?" + dotted, f"says `{key}: {json.dumps(value)}`"))
    return found


def check_shapes(root: Path, tracked: list[str], booleans: dict[str, dict[str, bool]]) -> list[str]:
    """Rules 13 and 14: a verdict in another shape, a claim to be registered, an undeclared section of a mixed file."""
    findings: list[str] = []
    verdict_keys = frozenset(VERDICT_KEYS | {path.rpartition(".")[2] for name in booleans for path in booleans[name]})
    inside: dict[str, tuple[str, ...]] = {}
    for section in REGISTERED_SECTIONS:
        inside[section.file] = (*inside.get(section.file, ()), f"{section.path}.")
    claimed: set[tuple[str, str]] = set()
    for rel in sorted({*(d.path for d in DERIVED if d.path.endswith(".json")), *surface_files(tracked)}):
        if not (root / rel).is_file():
            continue
        try:
            payload = _load(root, rel)
        except json.JSONDecodeError:
            continue  # rule 10 reports it
        for dotted, what in _shapes(payload, verdict_keys):
            claim = dotted.startswith("?")
            dotted = dotted.lstrip("?")
            if rel in inside and dotted.startswith(inside[rel]):
                continue  # rule 7 locks it
            if claim and (rel, dotted) in REGISTRATION_CLAIMS:
                claimed.add((rel, dotted))
                continue
            findings.append(f"{rel}: `{dotted}` {what}" + ("; it is not declared in REGISTRATION_CLAIMS" if claim else ""))
    for (rel, dotted) in sorted(set(REGISTRATION_CLAIMS) - claimed):
        if (root / rel).is_file():
            findings.append(f"{rel}: `{dotted}` is declared in REGISTRATION_CLAIMS and no longer says so")
    for rel, others in sorted(MIXED_OTHER.items()):
        if not (root / rel).is_file():
            continue
        registered = {section.path.split(".")[0] for section in REGISTERED_SECTIONS if section.file == rel}
        present = set(_load(root, rel))
        for key in sorted(present - registered - set(others)):
            findings.append(f"{rel}: top-level `{key}` is neither a registered section nor listed in MIXED_OTHER")
        for key in sorted(set(others) - present):
            findings.append(f"{rel}: MIXED_OTHER lists `{key}`, which the file no longer has")
    for mixed in sorted(d.path for d in DERIVED if d.kind == "mixed" and d.path not in MIXED_OTHER):
        findings.append(f"{mixed}: a mixed file with no entry in MIXED_OTHER")
    if (root / HUB_EXPORT).is_file():  # rule 17
        template = (root / HUB_EXPORT).read_text(errors="replace")
        for phrase in HUB_CARD_PHRASES:
            if phrase not in template:
                findings.append(f"{HUB_EXPORT}: the Hub card's template no longer says `{phrase}`")
    return findings


def hub_result_files(root: Path) -> list[str] | None:
    """The names in the Hub exporter's tuple of shipped result files; None if it is not a tuple of literals."""
    try:
        tree = ast.parse((root / HUB_EXPORT).read_text(errors="replace"))
    except SyntaxError:
        return None
    for node in tree.body:
        targets: list[ast.expr]
        value: ast.expr | None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign):
            targets, value = [node.target], node.value
        else:
            continue
        if not any(isinstance(t, ast.Name) and t.id == HUB_RESULT_FILES for t in targets):
            continue
        if not isinstance(value, (ast.Tuple, ast.List)):
            return None
        names = [_fold(item) for item in value.elts]
        return None if any(name is None for name in names) else [name for name in names if name is not None]
    return None


def check_hub_export(root: Path) -> tuple[list[str], list[dict[str, Any]]]:
    """Rule 20: what the Hub export ships under results/, held to this gate's classification."""
    findings: list[str] = []
    if not (root / HUB_EXPORT).is_file():
        return findings, []
    names = hub_result_files(root)
    if names is None:
        return [f"{HUB_EXPORT}: `{HUB_RESULT_FILES}` is not a tuple of string literals; rule 20 cannot read what the export ships"], []
    registered = {p for reg in REGISTERED for p in reg.records} | {section.file for section in REGISTERED_SECTIONS}
    kinds = {**{d.path: d.kind for d in DERIVED}, **{p: "registered" for p in registered}}
    shipped: list[dict[str, Any]] = []
    for name in names:
        rel = f"data/{name}"
        if names.count(name) > 1:
            if rel not in {item["path"] for item in shipped}:
                findings.append(f"{HUB_EXPORT}: ships `{name}` {names.count(name)} times")
            else:
                continue
        kind = "registered" if rel in registered else kinds.get(rel)
        if kind is None:
            findings.append(f"{HUB_EXPORT}: ships `{name}`, which is not a file this gate classifies under data/")
        elif kind == "post_hoc" and rel not in HUB_POSTHOC_SHIPPED:
            findings.append(
                f"{HUB_EXPORT}: ships the post-hoc artifact `{name}` with no entry in HUB_POSTHOC_SHIPPED. "
                "Name the decision that ships it"
            )
        shipped.append({"path": rel, "kind": kind, "decision": HUB_POSTHOC_SHIPPED.get(rel) if kind == "post_hoc" else None})
    for rel in sorted(registered - {item["path"] for item in shipped}):
        findings.append(f"{HUB_EXPORT}: does not ship the registered record {rel}")
    for rel in sorted(set(HUB_POSTHOC_SHIPPED) - {item["path"] for item in shipped}):
        findings.append(f"HUB_POSTHOC_SHIPPED lists {rel}, which {HUB_EXPORT} does not ship")
    for rel in sorted(HUB_POSTHOC_SHIPPED):
        if kinds.get(rel) != "post_hoc":
            findings.append(f"HUB_POSTHOC_SHIPPED lists {rel}, which is not classified post hoc")
    text = (root / HUB_EXPORT).read_text(errors="replace")
    for mixed, others in sorted(MIXED_OTHER.items()):
        for section in sorted(k for k, kind in others.items() if kind == "post_hoc"):
            if section in text:
                findings.append(f"{HUB_EXPORT}: names the post-hoc section `{section}` of {mixed}")
    return findings, shipped


def check_references(root: Path) -> list[str]:
    """Rule 15: what the card's claims and the Space's provenance cite."""
    findings: list[str] = []
    post_hoc = [d.path for d in DERIVED if d.kind == "post_hoc"]
    post_hoc += [f"{rel}#{key}" for rel, others in sorted(MIXED_OTHER.items()) for key, kind in others.items() if kind == "post_hoc"]
    records: dict[str, list[str]] = {}
    for reg in REGISTERED:
        for hypothesis in reg.hypothesis.split(", "):
            records[hypothesis] = [f"{rel}#{hypothesis}" for rel in reg.records]
    for section in REGISTERED_SECTIONS:
        records.setdefault(section.name, [f"{section.file}#{section.path}"])
    for rel in (CARD, SPACE_STATS):
        if not (root / rel).is_file():
            continue
        try:
            payload = _load(root, rel)
        except json.JSONDecodeError:
            continue
        for dotted, key, value in _scalar_paths(payload):
            if key in ("claim_ref", "record_ref") and isinstance(value, str):
                for ref in post_hoc:
                    if ref in value:
                        findings.append(f"{rel}: `{dotted}` cites the post-hoc {ref}")
        if rel == SPACE_STATS:
            provenance = payload.get("provenance", {}) if isinstance(payload, dict) else {}
            for name, ref in sorted(SPACE_PROVENANCE.items()):
                cited = provenance.get(name, {}).get("claim_ref") if isinstance(provenance.get(name), dict) else None
                if cited != ref:
                    findings.append(f"{rel}: `provenance.{name}.claim_ref` is {cited!r}; the registered record is {ref}")
            continue
        opened: dict[str, int] = {}
        for claim in payload.get("claims", []) if isinstance(payload, dict) else []:
            statement, cited = str(claim.get("statement", "")), str(claim.get("record_ref", ""))
            match = re.match(r"(H[1-7]b?)\b", statement)
            opener: str | None = match.group(1) if match else None
            if opener is not None and opener in records:
                opened[opener] = opened.get(opener, 0) + 1
                if sorted(part.strip() for part in cited.split(",")) != sorted(records[opener]):
                    findings.append(f"{rel}: the claim that opens with {opener} cites `{cited}`; its record is {', '.join(records[opener])}")
            elif (
                cited.startswith("data/") and not any(ref in cited for refs in records.values() for ref in refs)
                and not re.search(r"\bnot pre-?registered\b", statement, re.I)
            ):
                findings.append(f"{rel}: a claim citing `{cited}`, which is no registered record, does not say `not pre-registered`")
        for hypothesis, count in sorted(opened.items()):
            if count > 1:
                findings.append(f"{rel}: {count} claims open with {hypothesis}; expected one")
    return findings


def audit(root: Path, tracked: list[str]) -> tuple[dict[str, Any], list[str]]:
    findings: list[str] = []
    lock_findings, lock = check_lock(root)
    findings.extend(lock_findings)
    findings.extend(check_classification(tracked))
    verdicts = registered_verdicts(root, findings)
    findings.extend(check_labels(root))
    findings.extend(check_lookalikes(root, tracked))
    field_findings, copies, alternatives = check_verdict_fields(root, verdicts)
    findings.extend(field_findings)
    findings.extend(check_read_graph(root, tracked))
    findings.extend(check_downstream(root, verdicts, lock))
    sections = registered_sections(root, findings)
    section_findings, section_lock = check_section_lock(root, sections)
    findings.extend(section_findings)
    booleans = registered_booleans(sections, verdicts)
    boolean_findings, boolean_copies, boolean_alternatives, diagnostics = check_booleans(root, booleans)
    findings.extend(boolean_findings)
    surface_findings, surface_copies = check_surfaces(root, tracked, booleans)
    findings.extend(surface_findings)
    prose_findings, prose_scanned = check_prose(root, tracked, booleans)
    findings.extend(prose_findings)
    companion_findings, companions = check_companions(root, tracked, booleans)
    findings.extend(companion_findings)
    findings.extend(check_shapes(root, tracked, booleans))  # D167
    findings.extend(check_references(root))
    hub_findings, hub_shipped = check_hub_export(root)  # D172
    findings.extend(hub_findings)
    payload: dict[str, Any] = {
        "decision": DECISION,
        "what": "Which committed files state a registered verdict, which are post hoc, and where the two meet. "
        "Written by scripts/check_registered_boundaries.py --write; every value is read from the files named.",
        "lock": LOCK,
        "registered": [
            {
                "hypothesis": reg.hypothesis,
                "runner": reg.runner,
                "records": [{"path": p, "sha256": lock.get(p)} for p in reg.records],
                "evidence": [{"path": p, "sha256": lock.get(p)} for p in reg.evidence],
                "verdict": verdicts.get(reg.hypothesis, {}),
            }
            for reg in REGISTERED
        ],
        "registered_sections_of_mixed_files": [
            {"file": d.path, "path": dotted, "hypothesis": hyp, "verdict": verdicts.get(hyp, {})}
            for d in DERIVED for dotted, hyp in d.registered_sections
        ],
        "derived": [
            {
                "path": d.path, "kind": d.kind, "decision": d.decision, "generator": d.generator,
                "self_label": None if d.label is None else {d.label[0]: d.label[1]},
                "lookalike_of_registered_record": d.path in LOOKALIKES,
                "sha256_locked": lock.get(d.path) if d.path in LOOKALIKES else None,
                "note": d.note or None,
            }
            for d in DERIVED
        ],
        "copies_of_registered_verdicts": copies,
        "post_hoc_alternatives": alternatives,
        "verdict_path_sources": _expand(root, tracked, VERDICT_PATH_SOURCES),
        "declared_listings": [
            {"source": entry.source, "call": entry.call, "directory": entry.directory, "why": entry.why} for entry in DECLARED_LISTINGS
        ],
        "declared_environment": [
            {"source": source, "variable": name, "why": why} for (source, name), why in sorted(DECLARED_ENVIRONMENT.items())
        ],
        "section_lock": SECTION_LOCK,
        "registered_sections": [
            {
                "name": section.name, "file": section.file, "path": section.path,
                "canonical_json_sha256": section_lock.get(_section_name(section)),
                "booleans": booleans.get(section.name, {}),
            }
            for section in REGISTERED_SECTIONS
        ],
        "boolean_copies_of_registered_verdicts": boolean_copies,
        "boolean_alternatives": boolean_alternatives,
        "post_hoc_diagnostic_booleans": diagnostics,
        "surfaces_scanned": surface_files(tracked),
        "surface_copies_of_registered_verdicts": surface_copies,
        "prose_scanned": prose_scanned,
        "post_hoc_companions": companions,
        "hub_export_ships": hub_shipped,
        "added_by": "D132",
        "n_findings": len(findings),
        "findings": findings,
    }
    return payload, findings


def render_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def render_md(payload: dict[str, Any]) -> str:
    lines = [
        "# Registered and post-hoc: where the boundary is",
        "",
        f"Generated by `scripts/check_registered_boundaries.py --write` from `{REPORT_JSON}`. Do not edit.",
        f"`make check-registered-boundaries` fails if either file differs from a fresh run. Decision: `docs/DECISIONS.md` {payload['decision']}.",
        "",
        "## Registered records",
        "",
        f"Locked by digest in `{payload['lock']}`. A line there is added once and never replaced by the tool.",
        "",
        "| Hypothesis | Record | Verdict fields as the record states them | Runner |",
        "|---|---|---|---|",
    ]
    for reg in payload["registered"]:
        verdict = ", ".join(f"`{k}`: {json.dumps(v)}" for k, v in reg["verdict"].items()) or "no boolean verdict field; digest only"
        records = "<br>".join(f"`{r['path']}`" for r in reg["records"])
        lines.append(f"| {reg['hypothesis']} | {records} | {verdict} | `{reg['runner']}` |")
    for section in payload["registered_sections_of_mixed_files"]:
        verdict = ", ".join(f"`{k}`: {json.dumps(v)}" for k, v in section["verdict"].items())
        lines.append(f"| {section['hypothesis']} | `{section['file']}#{section['path']}` | {verdict} | regenerated offline by `make check-reproduction` |")
    lines += ["", "Evidence locked with them:", ""]
    for reg in payload["registered"]:
        for item in reg["evidence"]:
            lines.append(f"- {reg['hypothesis']}: `{item['path']}`")
    lines += [
        "",
        "## Everything else under `data/`",
        "",
        "| File | Kind | Says so in | Decision | Written by |",
        "|---|---|---|---|---|",
    ]
    for d in payload["derived"]:
        if d["lookalike_of_registered_record"]:
            label = "nothing: same schema as the registered H6 record; pinned by digest, one reader"
        elif d["self_label"]:
            label = ", ".join(f"`{k}: {json.dumps(v)}`" for k, v in d["self_label"].items())
        else:
            label = d["note"] or "not applicable"
        lines.append(f"| `{d['path']}` | {d['kind'].replace('_', ' ')} | {label} | {d['decision']} | `{d['generator']}` |")
    lines += ["", "## Copies of a registered verdict inside post-hoc files", "", "Each must equal the record, field by field.", ""]
    for copy in payload["copies_of_registered_verdicts"]:
        lines.append(f"- `{copy['file']}#{copy['path']}` copies {copy['hypothesis']}: {', '.join(f'`{f}`' for f in copy['fields'])}")
    lines += [
        "",
        "## Post-hoc alternatives to a registered verdict",
        "",
        "The same rule recomputed on other inputs. None of these is the verdict. One that disagrees with the record must be acknowledged by a decision entry.",
        "",
        "| Field | Hypothesis | Post-hoc value | Registered value | Differs | Acknowledged by |",
        "|---|---|---|---|---|---|",
    ]
    for alt in payload["post_hoc_alternatives"]:
        lines.append(
            f"| `{alt['file']}#{alt['field']}` | {alt['hypothesis']} | {json.dumps(alt['value'])} | "
            f"{json.dumps(alt['registered_value'])} | {'yes' if alt['differs_from_registered'] else 'no'} | "
            f"{alt['acknowledged_by'] or ''} |"
        )
    lines += ["", "## Sources on the path of a registered verdict", "", "None of these may name a post-hoc artifact.", ""]
    lines += [f"- `{source}`" for source in payload["verdict_path_sources"]]
    lines += ["", "Directory listings in those sources (rule 23; each is declared, and its directory holds no post-hoc artifact):", ""]
    lines += [
        f"- `{entry['source']}`: `{entry['call']}` lists "
        + (f"`{entry['directory']}`" if entry["directory"] else "a directory it is handed at run time") + f" ({entry['why']})"
        for entry in payload["declared_listings"]
    ]
    lines += ["", "Environment variables those sources read (rule 23):", ""]
    lines += [f"- `{entry['source']}`: `{entry['variable']}` ({entry['why']})" for entry in payload["declared_environment"]]
    lines += [
        "",
        "## Registered sections, locked by content (D132)",
        "",
        f"Each is one dotted path in a committed record. `{payload['section_lock']}` holds the SHA-256 of its canonical JSON",
        "(sorted keys, no whitespace); a line there is added once and never replaced by the tool.",
        "",
        "| Analysis | Section | Booleans the section states |",
        "|---|---|---|",
    ]
    for section in payload["registered_sections"]:
        stated = ", ".join(f"`{k}`: {json.dumps(v)}" for k, v in section["booleans"].items()) or "none"
        lines.append(f"| {section['name']} | `{section['file']}#{section['path']}` | {stated} |")
    lines += ["", "## Copies of a registered boolean under another name (D132)", "", "Each must equal the record.", ""]
    for copy in payload["boolean_copies_of_registered_verdicts"]:
        lines.append(f"- `{copy['file']}#{copy['path']}` copies {copy['section']} `{copy['field']}`")
    lines += [
        "",
        "## A registered section's booleans, recomputed on other inputs (D132)",
        "",
        "| Field | Repeats | Value | Registered value | Differs | Acknowledged by |",
        "|---|---|---|---|---|---|",
    ]
    for alt in payload["boolean_alternatives"]:
        lines.append(
            f"| `{alt['file']}#{alt['field']}` | {alt['section']} | {json.dumps(alt['value'])} | "
            f"{json.dumps(alt['registered_value'])} | {'yes' if alt['differs_from_registered'] else 'no'} | "
            f"{alt['acknowledged_by'] or ''} |"
        )
    lines += [
        "",
        "## Post-hoc diagnostic booleans that bear on a hypothesis (D132)",
        "",
        "None of these is a verdict, and none is the registered rule. They are printed so that a changed one is a diff here.",
        "",
        "| Field | Bears on | Value |",
        "|---|---|---|",
    ]
    for item in payload["post_hoc_diagnostic_booleans"]:
        lines.append(f"| `{item['file']}#{item['field']}` | {item['bears_on']} | {json.dumps(item['value'])} |")
    lines += ["", "## Surfaces (D132)", "", "JSON a reader or a page loads. A registered boolean key in one is a declared copy that equals the record:", ""]
    for copy in payload["surface_copies_of_registered_verdicts"]:
        lines.append(f"- `{copy['file']}#{copy['path']}` copies {copy['section']} `{copy['field']}`")
    lines += ["", "Scanned: " + ", ".join(f"`{rel}`" for rel in payload["surfaces_scanned"]) + "."]
    lines += ["", "Prose scanned for a verdict stated against its record: " + ", ".join(f"`{rel}`" for rel in payload["prose_scanned"]) + "."]
    lines += [
        "",
        "## Post-hoc companions (D147)",
        "",
        "A post-hoc statement about a registered surface, in a file of its own. Each says `status: post_hoc`, holds no",
        "boolean, verdict key or hypothesis name, and is named by no registered surface and no source on a registered",
        "verdict's path.",
        "",
        "| File | Stands beside | Written by | Decision | SHA-256 |",
        "|---|---|---|---|---|",
    ]
    for item in payload["post_hoc_companions"]:
        lines.append(f"| `{item['path']}` | `{item['beside']}` | `{item['writer']}` | {item['decision']} | `{item['sha256']}` |")
    lines += [
        "",
        "## What the Hub export ships under `results/` (D172)",
        "",
        "Read from `scripts/export_hf_dataset.py`. Every registered record is shipped; a post-hoc artifact is shipped",
        "under its own name only with the decision named here.",
        "",
        "| File | Kind | Decision |",
        "|---|---|---|",
    ]
    for item in payload["hub_export_ships"]:
        lines.append(f"| `{item['path']}` | {str(item['kind']).replace('_', ' ')} | {item['decision'] or ''} |")
    lines += ["", "## Findings", ""]
    lines += [f"- {finding}" for finding in payload["findings"]] or ["None."]
    return "\n".join(lines) + "\n"


def write_lock(root: Path) -> int:
    lock_path = root / LOCK
    lock = read_lock(lock_path) if lock_path.is_file() else {}
    added = 0
    for name in locked_paths():
        if name not in lock and (root / name).is_file():
            lock[name] = sha256(root / name)
            added += 1
    header = (
        "# Registered result records, the evidence they were computed from, and post-hoc files with a\n"
        "# registered record's schema, with their SHA-256. Verify: `make check-registered-boundaries` or\n"
        "# `sha256sum -c --quiet` after stripping these comment lines. Written by\n"
        "# scripts/check_registered_boundaries.py --write, which only adds lines. Editing a line means a\n"
        "# registered record changed: docs/DECISIONS.md, AGENTS.md rule 1.\n"
    )
    lock_path.write_text(header + "".join(f"{digest}  {name}\n" for name, digest in sorted(lock.items())))
    return added


def write_section_lock(root: Path) -> int:
    lock_path = root / SECTION_LOCK
    lock = read_section_lock(lock_path) if lock_path.is_file() else {}
    sections = registered_sections(root, [])
    added = 0
    for section in REGISTERED_SECTIONS:
        name = _section_name(section)
        if name not in lock and section.name in sections:
            lock[name] = section_digest(sections[section.name])
            added += 1
    header = (
        "# Registered sections of committed records, each as `<file>#<dotted path>`, with the SHA-256 of the\n"
        "# section as canonical JSON: json.dumps(section, sort_keys=True, separators=(',', ':')). Verify:\n"
        "# `make check-registered-boundaries`. Written by scripts/check_registered_boundaries.py --write,\n"
        "# which only adds lines. Editing a line means a registered analysis changed: docs/DECISIONS.md,\n"
        "# AGENTS.md rule 1 (D132).\n"
    )
    lock_path.write_text(header + "".join(f"{digest}  {name}\n" for name, digest in sorted(lock.items())))
    return added


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--write", action="store_true", help="add missing lock lines (never replaces one) and rewrite the report")
    parser.add_argument("--base", help="also fail if base...HEAD changed a locked file or removed a lock line")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        tracked = tracked_files(root)
        if args.write:
            added = write_lock(root)
            print(f"check-registered-boundaries: {LOCK}: {added} line(s) added, none replaced.")
            added = write_section_lock(root)
            print(f"check-registered-boundaries: {SECTION_LOCK}: {added} line(s) added, none replaced.")
        payload, findings = audit(root, tracked)
        if args.base:
            findings.extend(check_against_base(root, args.base))
    except RuntimeError as exc:
        print(f"check-registered-boundaries: REFUSING, could not run: {exc}", file=sys.stderr)
        return 2
    if args.write:
        (root / REPORT_JSON).write_text(render_json(payload))
        (root / REPORT_MD).write_text(render_md(payload))
        print(f"check-registered-boundaries: wrote {REPORT_JSON} and {REPORT_MD}.")
    else:
        for rel, fresh in ((REPORT_JSON, render_json(payload)), (REPORT_MD, render_md(payload))):
            if not (root / rel).is_file() or (root / rel).read_text() != fresh:
                findings.append(f"{rel}: differs from a fresh run; regenerate with --write and read the diff")
    if findings:
        for finding in findings:
            print(f"check-registered-boundaries: {finding}", file=sys.stderr)
        print(f"check-registered-boundaries: REFUSING, {len(findings)} finding(s).", file=sys.stderr)
        return 1
    n_post_hoc = sum(1 for d in DERIVED if d.kind == "post_hoc")
    suffix = f", and none changed since {args.base}" if args.base else ""
    print(
        f"check-registered-boundaries: {len(locked_paths())} locked files match {LOCK}{suffix}; "
        f"{len(REGISTERED_SECTIONS)} registered sections match {SECTION_LOCK}; "
        f"{n_post_hoc} post-hoc artifacts are labelled, their verdict copies equal the records, every "
        "boolean in a derived artifact is accounted for, no surface or prose file states a verdict "
        f"against its record, {len(POSTHOC_COMPANIONS)} post-hoc companions are labelled, verdict-free and named by no "
        "registered surface, and no source on a registered verdict's path names a post-hoc artifact."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
