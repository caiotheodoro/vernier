# Reproduction

How a third party re-runs this end to end. The standard vernier applies to Build AI's
measurement applies here first: if this document does not let a stranger obtain commensurable
numbers, the project has failed on its own terms.

**`make sample` and `make human-labels` are real and runnable now** (`docs/HANDOFF.md`); the
judge/agreement/prompt-sweep commands below are the fixed contract the rest of the
pipeline satisfies as each wave lands, not yet all wired into these exact `make` targets — see
`docs/HANDOFF.md` for what actually runs today (`scripts/e2_replication.py`,
`scripts/e5_prompt_sweep.py`, `scripts/generate_rung1_labels.py`) versus what this file fixes as
the target shape. There is no separate `make estimate` step: PPI prevalence estimation runs
folded into `make agreement` (`docs/DECISIONS.md` D064).

## Fresh clone to checked results

Everything in this section was run from a fresh clone on a machine with no credentials
(`docs/DECISIONS.md` D105). It needs Python 3.11 or later (`pyproject.toml`; the pinned
versions in `constraints.txt` are resolved for 3.11, the interpreter CI uses) and `make`.

```
git clone https://github.com/caiotheodoro/vernier && cd vernier
make setup                      # .venv from constraints.txt; PYTHON311=/path/to/python3.11 if it is not on PATH
. .venv/bin/activate
make install-hooks              # the privacy gate as a pre-commit hook
make validate                   # tests, mypy, prose gates, and check-reproduction below
```

With `uv`, `uv venv --python 3.11 .venv && uv pip install -e ".[dev,data,stats,probes,judges,cloud]" -c constraints.txt`
does what `make setup` does. An interpreter older than 3.11 is refused by the install, not by
a test, so a bare `python3 -m pytest` on such a system fails on imports.

What a clone can then re-derive falls into three tiers, by what each needs.

**Tier 1: nothing but the clone.** No key, no network, no GPU.

```
make check-reproduction         # every step below, re-run and compared byte for byte
make agreement                  # data/wave4_analysis.json
make cluster-posthoc            # data/cluster_posthoc.json
make margin                     # data/margin_exploratory.json
make card                       # MEASUREMENT_CARD.json; exits 1 while the verdict is NOT_VERIFIED
make paper-tables               # paper/generated/
make space-stats                # space/public/data/stats.json
make check-prose-figures        # the prose and the paper against those files
```

`make check-reproduction` (`scripts/check_reproduction.py`) is the mechanical form of "the
cited records regenerate": it hashes each committed result file, re-runs the script that
writes it, and fails unless every byte is the same, then puts the committed bytes back. It
is part of `make validate`. Three things a first run meets that are intended:

- `make card` exits nonzero. `scripts/emit_card.py` returns success only for a `VERIFIED`
  card, and the card's verdict is `NOT_VERIFIED` because one item could not be checked. The
  file is still written, and it is the committed one.
- `make paper-tables` changes `paper/generated/provenance.tex`. That file carries the short
  git revision, so it differs at every commit; no other generated file may change.
- Byte identity is checked on Python 3.11. `data/margin_exploratory.json`,
  `data/wave4_analysis.json` and the card digest can differ in a last digit on a later
  interpreter (`docs/DECISIONS.md` D102, F4), which `make check-reproduction` then reports as drift.

**Tier 2: network, no credentials.**

```
make distil                     # downloads the public evaluation parquets and facebook/dinov2-small
make paper                      # needs tectonic on PATH; downloads its TeX bundle on first run
```

`make distil` reproduces `data/rung1_distillation.json` byte for byte. It runs
`scripts/distill_rung1.py --first-n-gold 93`: the committed run was made when the primary
pass held 93 labels (D061), and 60 were added afterwards (D085). `make distil DISTIL_ARGS=`
uses every label held today, which is a different run on different gold, writes a different
file, and is not what the card cites (D105). The probe file `data/rung1_probe.joblib` does
not come back byte for byte: the refit coefficients differ from the committed ones in the
third decimal place, while the fidelity the result file records is reproduced exactly. Restore
it with `git checkout data/rung1_probe.joblib` unless a new probe is what you want.
`scripts/h6_a8_audit.py` checks the committed probe against the committed fidelity without
retraining.

`make paper` writes `paper/vernier.pdf`, and writes the same bytes on a second run from the
same source. The prebuilt glibc tectonic binary needs a recent glibc; the static musl build
runs where that one does not.

**Tier 3: your own endpoint or corpus access.** `make sample` needs your own Hugging Face access
to the corpora; `make prompt-sweep`, `scripts/e2_replication.py`,
`scripts/judge_gold_sets.py` and `scripts/h2_design_effect.py` call a live Qwen3-VL endpoint
named by `QWEN3VL_BASE_URL`. Their committed outputs are what Tier 1 reads. The sections
below say what must be held fixed for such a run to be commensurable.

## The open-judge-only path is the only path

Per `docs/DECISIONS.md` D042, `gemini-2.5-flash` is deprecated for new API keys and Anthropic
was never re-added — there is no closed-API judge left to call live, and no paid keys are
needed anywhere in this reproduction path:

```
make effective-n                # H8: no data, no keys, no compute at all (not wired; fails loudly)
make sample                     # seed 777, no keys needed beyond HF access
make judge JUDGES=qwen3-vl      # open weights, local or Modal (not wired; scripts/judge_gold_sets.py)
make agreement                  # judge-vs-human agreement AND PPI prevalence, together
make prompt-sweep JUDGES=qwen3-vl
make card
```

This yields every structural result this path can actually reach — H8, prompt sensitivity,
judge–human agreement for the open judge, and PPI-rectified prevalence for that judge — without
a single dollar of API spend (real Modal/AWS GPU compute time is not zero-cost, just not a paid
third-party API). **Not included**: H2's design effect needs a cluster bootstrap over
`worker_id` on the raw Egocentric-10K corpus (`S10k-U`/`S10k-S`) — a different axis entirely
from this open-judge-only path. It is no longer blocked: `scripts/build_corpus_manifest.py`
builds the sampling frame and `scripts/h2_design_effect.py` runs it (D071/D072). Reproducing it
costs a ~25-minute corpus scan plus 20,000 judge calls on a GPU instance (~3h45m, ~$7.50 on one
`g6e.2xlarge`), which is why it sits outside this zero-API-spend path rather than inside it. `make effective-n` in particular needs nothing
but public participant counts, so the cheapest finding in the project is also the most
reproducible one. What it cannot yield by calling a live judge is a live replication of Build
AI's own figures — but that
comparison no longer needs one: their own `gemini-2.5-flash` labels ship in the evaluation
parquets (`UPSTREAM-FINDINGS.md` F9) and are read directly, for free, by
`scripts/e2_replication.py` and `scripts/generate_rung1_labels.py`. The asymmetry this section
used to report — replication requires their judge, and their judge cannot be called — is
resolved, not just disclosed: the comparison runs on stored data instead.

## What must be fixed for numbers to match

| | |
|---|---|
| Seed | 777, everywhere, including the bootstrap |
| Sample membership | Written to disk at draw time and committed; reproduction reads the committed membership rather than redrawing |
| Corpus revision | `corpus_rev` recorded per frame; a different HF revision is a different experiment |
| Prompts | P0–P7 verbatim from `PRE-REGISTRATION.md`; P0 is Build AI's own wording |
| Rubric | `RUBRIC.md` revision recorded on every label |
| Judge revision | `judge_rev` recorded per response; closed-API drift is unfixable from outside and is reported, not silently absorbed |
| Bootstrap | Cluster over `worker_id`, B = 10,000, wherever a grouping variable exists; iid and labelled otherwise |
| Estimator | PPI++ for prevalence; Gwet's AC1 primary for agreement, κ reported beside it |

Sample membership (`data/membership/`), the human labels (`data/labels/`), the gold-set judge
responses (`data/gold_judged/`), Build AI's own stored labels used for rung-1 training
(`data/rung1_stored_labels.json`), and every computed result JSON (`data/wave4_analysis.json`,
`data/rung1_distillation.json`, `data/e2_full_n10000.json`, `data/e5_full_n2000.json`,
`data/judge_test_retest.json`) are committed to this repository (`docs/DECISIONS.md` D062) --
a reproducer can open them, re-run the statistics (`make agreement`, `make distil`, `make
card`) against them with zero API spend, and check that every cited number in
`MEASUREMENT_CARD.json` really comes from that data. What is *not* reproducible by a third
party without their own credentials is re-generating that data from scratch: the live judge
calls themselves need a deployed Qwen3-VL endpoint, and the raw frames need the reproducer's
own HF access to the gated corpora.

## What cannot be reproduced, and why

- **The human labels.** 153 primary labels from one rater (93 from the first batch, reduced
  from the pre-registered 600 per `docs/DECISIONS.md` D057 and balanced 33/30/30 across
  `G200-ego`/`G200-ego4d`/`G200-epic`, plus 60 added under D085 taking the arms to 63/30/60)
  plus a 60-label retest set (34 valid overlapping pairs; D058, D085) are published as data
  under `data/labels/`, but a reproducer cannot regenerate them; they can only re-label and
  compare. That comparison is more valuable than a match, because it supplies the inter-rater
  agreement this project cannot produce. **A reproducer who re-labels `G200-ego` should be
  treated as a collaborator, and their κ against `R1` belongs in the record.**
- **Closed-judge responses at a past revision.** Recorded verbatim in `raw` so the parse is
  checkable, but not re-callable once the endpoint moves.
- **The corpus itself.** 16.4 TB for the smallest release, obtained from the vendor under
  their terms. vernier redistributes frame identifiers and labels only.

## Verification of the artifacts, not just the code

Every published figure cites the record that produced it. A reproduction is successful when
the cited records regenerate and the figures in prose match them — which is checkable
mechanically, and is what `make validate` is for.

An earlier revision of a sibling repository hardcoded its numbers into prose and went stale
the moment twelve claims were corrected. That is the failure this convention exists to
prevent.
