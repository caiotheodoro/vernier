# vernier

**Putting error bars on a dataset vendor's quality claim — and re-running the judge behind
it with an open model anyone can host.** Distilling that judge into something cheaper was
attempted and did not reach its target; the probe ships as a labelled negative (H6, D061).

Build AI sells egocentric factory video with published guarantees on quality. The number
behind the headline claim comes from `builddotai/Egocentric-10K-Evaluation`: **10,000
randomly sampled frames, labelled once, by `gemini-2.5-flash`.**

| Dataset | 0 hands | ≥1 hand | 2 hands | Active manipulation |
|---|---|---|---|---|
| **Egocentric-10K** | 3.58% | **96.42%** | **76.34%** | **91.66%** |
| Ego4D | 32.67% | 67.33% | 36.95% | 50.07% |
| EPIC-KITCHENS-100 | 9.63% | 90.37% | 61.05% | 85.04% |

Those numbers carry the comparative claim that Egocentric-10K is "state-of-the-art in hand
visibility and active manipulation density compared to previous in-the-wild egocentric
datasets".

The prompts behind them are more careful than press coverage suggested — structured, with
explicit rules and a constrained bare-value answer format (`0`/`1`/`2`, `yes`/`no` — not JSON,
corrected in `docs/DECISIONS.md` D043 after the earlier "constrained JSON schema" claim, D014,
was found to not match the shipped prompt files it was supposedly read from). What is missing
is everything downstream of
that: no human gold, no agreement statistic, no confidence interval, no prompt-sensitivity
analysis, and no test that the judge applies the same scale to a factory floor and a home
kitchen. **The margin over EPIC-KITCHENS-100 is 6.05 pp and 6.62 pp** — small enough that a
judge which is merely *less accurate* on kitchen imagery could account for most of it. The
comparison rests on that assumption and nobody checked it.

The measurement is also **closed and single-shot**: a buyer cannot re-run it on the batch they
are actually buying.

vernier measures the judge, then re-runs the measurement with an open-weights judge anyone
can host.

> **Status: results in, one item blocked.** The protocol is specified in
> `docs/PRE-REGISTRATION.md` and froze before `src/` existed -- that ordering is the whole
> point: a project auditing someone's unvalidated measurement does not get to improvise its
> own. Since then: the live judge (Qwen3-VL, self-hosted, `docs/DECISIONS.md` D042) has made
> thousands of real calls across the full-N replication, the prompt sweep, and gold-set
> judging. Human labels are real and collected (153 primary, 93 from the first batch and
> 60 added under D085, plus a retest; reduced from the pre-registered 600/100 per D057/D058) and committed as data. A rung-1 instrument (DINOv2
> features + linear probe + abstention cascade) has been trained and evaluated for real
> (D061) -- it does not clear its pre-registered target, and that negative result is reported,
> not hidden. The comparison has also been run against Build AI's **current** product,
> `Egocentric-100K-Evaluation`, not just the superseded `10K` release above — the same 2-hands
> gap reproduces there too: observed 85.19% vs. their own published 79.05%, a 6.1pp miss, at a
> real cost of $9.06 (`docs/DECISIONS.md` D066/D067). `MEASUREMENT_CARD.json` is real and
> regenerable via `make card`. H2, the design effect, is now measured on both raw-corpus
> draws at the pre-registered N and does not hold as stated: 1.25–1.66 against a threshold
> of 2, real but smaller than predicted (`docs/DECISIONS.md` D071/D072). Result 2 alone
> remains blocked; see `docs/HANDOFF.md` for why.
>
> **As of `paper-v2.1` (2026-11-30, `docs/DECISIONS.md` D097–D102).** Three results were
> corrected: H7's manipulation calibration figure is retracted, because the manipulation
> call's logprob was never stored (D097); the intra-rater κ and AC1 interval now drop the one
> pair whose retest preceded its primary label (D098); and the cluster-sensitivity sizing
> counts the gold sample's own clustering (D099). The paper source is `paper/vernier.tex`;
> v2.1 is built from it and is not deposited, so the DOI below is still v2.0's. This checkout
> is ahead of the `paper-v2.1` tag: commits added after it changed `paper/`, so `make paper`
> here builds a later document under the same version name, which no tag or deposit
> identifies (`docs/AVAILABILITY.md` has the dated commit count and file list; D116). A second
> registration, `docs/PREREG-V2.md`, is frozen at tag `prereg-v2`. It fixes three decision
> rules and no directional prediction: R2-G1, an inter-rater gate (AC1 at or above 0.70 on
> both tasks, a second rater blind to the first and to every judge output, on the same 153
> frames); R2-G2, whether the judges' asymmetric over-calling replicates against that rater;
> and M-V2, the comparative manipulation margin as a confirmatory estimand at 120 gold
> frames per arm. No second-rater label exists yet, so none of the three has a verdict, and
> every margin figure published so far is exploratory (D079).
>
> What *has* happened is a close read of the published artifacts, which corrected several of
> this repository's own earlier claims. Those corrections are in `docs/UPSTREAM-FINDINGS.md`,
> including the one that matters most: **the dataset card and the shipped prompt file contain
> two different versions of the manipulation prompt**, and which one produced 91.66% cannot be
> recovered from what was published.

## The claim, in one line

A measurement is not a result until you know its uncertainty and what a wrong answer costs.
vernier does **not** claim Build AI's numbers are wrong. It claims nobody — including Build
AI — currently knows how wrong they could be.

## What this is not

- **Not an audit of the whole SLA.** Build AI advertises guarantees on "3D pose MPJPE,
  diversity, and quality". MPJPE is not checkable from the public release, which ships
  metadata and per-worker fisheye intrinsics but no pose annotations. vernier covers the
  quality axis and part of the diversity axis, and `docs/COVERAGE.md` says so in plain terms
  rather than implying more.
- **Not a claim about data collection practices.** `docs/ETHICS.md` records what is and is
  not knowable about provenance from the public release, and the limits that places on every
  conclusion here. It does not speculate beyond that.
- **Not a better hand detector.** The rung-1 probe was trained to reproduce *the judge*,
  including where the judge is wrong, because an instrument that silently improved on the
  thing it measures would be useless for measuring it. It missed its registered target (H6,
  `data/rung1_distillation.json`, D061) and is published as a negative result, not as a
  usable instrument.

## The two results

**Result 1 — validate the judge.** Compare Build AI's own published labels against a live,
self-hosted open-weights judge on their own published frames (`docs/DECISIONS.md` D042 —
their original judge is deprecated for new API keys, so this is a comparison, not a live
replication); collect human gold against a written rubric; sweep the prompt; and test whether
the judge scores the three compared domains on the same scale.

**Result 2 — the transfer probe — dropped (`docs/DECISIONS.md` D048).** Their thesis is that
egocentric factory data is a general learning framework. The corpus draws 164,868 downloads in
30 days against 203 for the evaluation set that justifies it, and the publishing org has zero
public models. Matched-size frozen-feature probes across Egocentric-*, Ego4D and
EPIC-KITCHENS-100 on a common downstream task would have tested that thesis publicly for the
first time. It does not run: access to the raw Egocentric-10K corpus is granted now (D065), but
no frame-extraction adapter exists for it yet (the corpus turned out to be video, not stills --
a real, unscoped engineering task), EPIC-KITCHENS-100 registration requires an institutional
email this project does not have (`SURVEY.md`), and the evaluation release ships no
downstream-task labels at all to probe against. Result 1 ships alone.

## Two things found before any experiment ran

**The published number is under-determined by the published artifacts.** The manipulation
prompt on the dataset card and the one in `prompts/active_manipulation.txt` differ in four
places — including "ignore *objects held by* other people" versus "ignore *actions performed
by* other people", which are different exclusions that disagree on exactly the frames an
assembly line produces. Both are run as primary arms. `docs/UPSTREAM-FINDINGS.md` F2.

**Their 10,000 frames are not 10,000 independent observations.** Egocentric-10K is 192,900
clips from 2,153 workers across 85 factories; frames drawn from one worker share scene,
lighting, task, glove, and camera placement. Any interval computed as though frames were iid
understates the true width by the design effect. vernier's pre-registration therefore fixes
a **cluster bootstrap over worker ID**, not over frames, and publishes the design effect as
a result in its own right — because the correct comparison between two datasets depends on
it and the published claim has no interval at all.

## What running it found

A disclosed, non-pre-registered extension, not a re-run of the pre-registered H1 above (which
is reported unchanged, on the original `Egocentric-10K-Evaluation` release):
**the same comparison, run against Build AI's current product,** `Egocentric-100K-Evaluation`.

| Figure | Observed | Published | Diff | Within ±2pp |
|---|---|---|---|---|
| ≥1 hand | 96.09% | 96.95% | 0.86pp | yes |
| 2 hands | 85.19% | 79.05% | 6.14pp | **no** |
| Active manipulation | 92.14% | 92.76% | 0.62pp | yes |

**2 of 3 within tolerance, 2-hands the outlier — the identical pattern found on their
superseded release.** The two prompt variants don't disagree with each other (0.40pp, well
under the 1pp threshold). Real cost: $9.06. `docs/DECISIONS.md` D066/D067.

**The design effect, measured where a worker id exists.** 10,000 frames drawn from the raw
corpus under each of the two pre-registered designs, judged, and bootstrapped by worker
(B = 10,000). Pre-registered threshold: a design effect of 2, which the same frozen document
also phrases as "twice the width", a design effect of 4 under its own definition
(`docs/DECISIONS.md` D074). Measured: 1.25–1.66 across both arms and all three figures
(±0.05 Monte Carlo band), largest on 2-hands both times. Every figure exceeds 1, so the
worker-aware interval is 12–29% wider than an iid interval (equivalently, iid understates
width by 11–22%); none reaches 2, so H2 fails under either reading. Post hoc (D092,
`data/cluster_posthoc.json`), clustering over the 85 factories reaches design effects of
2.18–5.65 (widening intervals 48–138%), and exact unequal-cluster ANOVA gives
$\hat{\rho}_w = 0.039\text{--}0.106$. Reviewed independently, numbers reproduced bit-for-bit
(D074). The corpus also ships 2,144 workers against the published 2,153
(`docs/UPSTREAM-FINDINGS.md` F12). `docs/DECISIONS.md` D072, D092.

<!-- ppi-coverage-caveat:begin. Generated by scripts/render_coverage_caveat.py from data/ppi_coverage_posthoc.json (make coverage-caveat). Edit the script, not these lines. -->
**The gold-corrected intervals contain the truth less often than they say (post hoc, D113,
D119).** Every gold-corrected prevalence and margin interval this project reports is a
large-sample PPI++ interval on 30–63 gold frames per arm. Simulated at those sizes (200,000
redraws of each arm from each of four populations near its observed judge-by-rater table), an
interval labelled 95% contains the truth 52.4–94.1% of the time for a single-corpus prevalence
and 73.7–94.6% for a margin between corpora; 71 of the 80 simulated cells fall more than one
point short of the label. The worst cases come from the population in which the judge errs less
often than it did on the gold frames (the worst of the four in 8 of the 12 prevalence cells).
The first version of this check (D113) left that population out and reported 84.2% and 91.7% as
the lowest figures, which understated the problem (D119). The prevalence misses are one-sided:
the interval lies wholly above the truth in up to 47.5% of redraws (Egocentric-10K ≥1 hand
under the vendor's stored labels) and wholly below it in at most 11.9%. The lower limits are
the less trustworthy ones, and the error runs in the vendor's favour. No widening factor
repairs the margins. The factor that restores 95% in the three populations with at least the
observed errors (at most 1.15) covers only 75.4% in the fourth; tuned over all four it reaches
2.91 and changes 1 of the 8 margin readings (the ≥1-hand lead over Ego4D under the vendor's
stored labels no longer excludes zero). The leads over Ego4D do not depend on it: on the gold
frames alone, with no judge output, Fisher's exact test rejects equal rater-positive rates
between Egocentric-10K and Ego4D (Holm-adjusted over 4 tests, p = 0.008 on ≥1 hand and 0.011 on
active manipulation) and does not separate Egocentric-10K from EPIC-KITCHENS-100 on either
task. No printed interval was replaced and no corrected interval is offered, for a prevalence
or for a margin: a one-sided miss is not repaired by widening both sides, and the tuned factor
shows how fragile the method is, not a repaired interval. The simulation is post hoc and
unregistered, covers four populations rather than every one (a worse one may exist), draws gold
frames independently and takes the single rater's label as the truth; overdispersing the
unlabelled judge count by the committed design effects lowers coverage further, to 44.2% at
worst. `data/ppi_coverage_posthoc.json`, `make ppi-coverage`; `docs/DECISIONS.md` D113, D119,
D120; the paper's Table `tab:coverage` has every cell.
<!-- ppi-coverage-caveat:end -->

`MEASUREMENT_CARD.json` prints these intervals without this caveat, because nothing post hoc
may be written into it (`docs/DECISIONS.md` D121). The figure for each of the card's intervals
is in `MEASUREMENT_CARD.POSTHOC.json`, a post-hoc file beside the card that the card does not
read (D147).

## Who this is for

1. **Someone about to buy or train on the corpus.** They need to know what the quality figure
   means on the batch they are getting, not on one 10k sample from November 2025. They can
   re-run the open judge on that batch (`docs/REPRODUCTION.md`). The cheaper distilled
   probe meant for this did not reach its target (H6).
2. **A researcher comparing egocentric datasets.** They need to know whether a cross-dataset
   quality gap measures the data or the judge. That is the domain-bias experiment.
3. **Build AI.** A vendor selling SLAs on quality cannot self-certify them. An independent,
   cheap, repeatable measurement is the thing that turns a marketing number into a
   guarantee — and if the numbers hold, the outcome is their claim, confirmed, with intervals
   they did not have.

## Reproducing it

```
make setup && . .venv/bin/activate   # Python 3.11 or later, pinned by constraints.txt
make validate                        # tests, types, prose gates, check-reproduction
make check-reproduction              # re-runs every offline analysis; committed results must come back byte for byte
```

No key, GPU or network is needed for any of that. `docs/REPRODUCTION.md` says what the
steps that do need a network or a live judge cost, and which results they stand behind.

## Map

| | |
|---|---|
| What is committed before any result is seen | `docs/PRE-REGISTRATION.md` |
| The annotation rules their prompt still leaves undefined | `docs/RUBRIC.md` |
| What reading their published artifacts established, before any experiment | `docs/UPSTREAM-FINDINGS.md` |
| The protocol, experiment by experiment, with its cost | `docs/METHOD.md` |
| The literature, and the novelty gate | `docs/SURVEY.md` |
| What vernier does not measure | `docs/COVERAGE.md` |
| Attacks on vernier's own findings | `docs/RED-TEAM.md` |
| Provenance and what it limits | `docs/ETHICS.md` |
| Module boundaries | `docs/ARCHITECTURE.md` |
| Data contracts | `CONTRACTS.md` |
| Reproducing all of it | `docs/REPRODUCTION.md` |
| What is inherited, and from where | `docs/LINEAGE.md` |
| Decisions and what would reverse them | `docs/DECISIONS.md` |
| The second registration: R2-G1, R2-G2, M-V2 (frozen, D100; `docs/PREREG-V2.md.sha256` checks it; the tag `prereg-v2` was not on GitHub when `docs/AVAILABILITY.md` was observed) | `docs/PREREG-V2.md` |
| The draft that registration was derived from, and the vendor right of reply | `docs/DESIGN-V2.md` |
| Where the work currently stands | `docs/HANDOFF.md` |
| What is deposited, tagged, released and served, how far this checkout is from the tag and from `main`, and whether the Hub copies match this repository (dated, generated; `make validate` fails once a repository file it hashed has changed, D125) | `docs/AVAILABILITY.md` |
| What publishing this repository to the Hub would add, update and delete, file by file, with the commits it would create (dated, generated, held to the tree the same way; nothing uploaded) | `docs/HF-PUBLISH-PLAN.md` |
| The owner's procedure for that upload and for undoing it: what it makes public, what a failure leaves, the snapshot a rollback needs (nothing uploaded) | `docs/HF-PUBLISH-RUNBOOK.md` |
| Whether every config of the staged dataset loads with `datasets`, and the control that does not (generated, D124) | `docs/HF-DATASET-LOAD.json` |
| The paper, deposited on Zenodo (CC BY 4.0; v2.0 D093/D094, deposit D096) | [10.5281/zenodo.24481860](https://doi.org/10.5281/zenodo.24481860) (v2.0; all versions [10.5281/zenodo.24453956](https://doi.org/10.5281/zenodo.24453956)); source `paper/vernier.tex`, `make paper`, which builds `paper-v2.1` (D100, not deposited) as amended after the tag (D116) |
| The data, on the Hub (labels, membership, judge output, results; no images) | [`caiotheodoro/vernier`](https://huggingface.co/datasets/caiotheodoro/vernier) |
| The rung-1 probe, a published negative result | [`caiotheodoro/vernier-rung1-probe`](https://huggingface.co/caiotheodoro/vernier-rung1-probe) |
| The writeup, with the argument and the charts | [caio.theodoro.dev](https://caio.theodoro.dev/blog/vernier-judge-errors-run-one-way) |
| Everything above in one place | [collection](https://huggingface.co/collections/caiotheodoro/vernier-same-judge-same-6pp-on-2-hands-both-releases-6a9b1bc9fac182a7a2d9c997) |

Apache-2.0.
