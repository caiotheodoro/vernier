<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/mark-dark.svg">
    <img src="docs/assets/mark-light.svg" alt="" width="73" height="72" align="absmiddle">
  </picture>
  &nbsp;vernier
</h1>

<p align="center"><strong>Error bars on a dataset vendor's quality claim.</strong><br>
The cheaper distilled judge missed its target and ships as a labelled negative.</p>

<p align="center">
  <a href="https://github.com/caiotheodoro/vernier/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/caiotheodoro/vernier/ci.yml?branch=main&amp;label=validate&amp;style=flat-square&amp;labelColor=111111" alt="validate workflow status"></a>
  <a href="https://doi.org/10.5281/zenodo.24453956"><img src="https://img.shields.io/badge/paper-10.5281%2Fzenodo.24453956-666660?style=flat-square&amp;labelColor=111111" alt="paper on Zenodo, all versions"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-666660?style=flat-square&amp;labelColor=111111" alt="license: Apache-2.0"></a>
</p>

<p align="center"><a href="#quickstart"><strong>Quickstart</strong></a> · <a href="#what-running-it-found">Findings</a> · <a href="#what-this-is-not">Limits</a> · <a href="#map">Map</a></p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
    <img src="docs/assets/hero-light.svg" alt="Illustration, not data: a ruler with a shaded span and an error bar under it, marked measured interval. A long teal tick at its centre is marked estimate. A tall tick marked claim falls inside the span." width="880">
  </picture>
</p>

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

vernier measures the judge, then replaces it with something re-runnable.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/fig-prevalence-dark.svg">
    <img src="docs/assets/fig-prevalence-light.svg" alt="The published prevalence for three corpora and two tasks, each beside the PPI++ estimate and iid interval measured against human gold. Every number is printed in the figure." width="880">
  </picture>
</p>

Each published figure is one tick with no interval. Each measured value is a PPI++ estimate with its 95% iid interval against human gold, read from `data/wave4_analysis.json` (`make agreement` writes it). The intervals are not clustered, so each is a lower bound on the true width (`docs/DECISIONS.md` D039), and the gold set is smaller than the pre-registered one (D057/D058). Regenerate: `python3 scripts/make_readme_figure.py`.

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
> What *has* happened is a close read of the published artifacts, which corrected several of
> this repository's own earlier claims. Those corrections are in `docs/UPSTREAM-FINDINGS.md`,
> including the one that matters most: **the dataset card and the shipped prompt file contain
> two different versions of the manipulation prompt**, and which one produced 91.66% cannot be
> recovered from what was published.

## The claim, in one line

A measurement is not a result until you know its uncertainty and what a wrong answer costs.
vernier does **not** claim Build AI's numbers are wrong. It claims nobody — including Build
AI — currently knows how wrong they could be.

## Quickstart

```bash
pip install -e ".[dev,data,stats,probes,judges,cloud]" -c constraints.txt
make validate   # the gates CI runs: privacy, tests, types, stale prose, prose figures
make card       # rebuild MEASUREMENT_CARD.json from the committed result files
```

None of these calls a judge. Judge runs need a self-hosted Qwen3-VL endpoint (`QWEN3VL_BASE_URL`); `docs/REPRODUCTION.md` has the rest.

## What this is not

- **Not an audit of the whole SLA.** Build AI advertises guarantees on "3D pose MPJPE,
  diversity, and quality". MPJPE is not checkable from the public release, which ships
  metadata and per-worker fisheye intrinsics but no pose annotations. vernier covers the
  quality axis and part of the diversity axis, and `docs/COVERAGE.md` says so in plain terms
  rather than implying more.
- **Not a claim about data collection practices.** `docs/ETHICS.md` records what is and is
  not knowable about provenance from the public release, and the limits that places on every
  conclusion here. It does not speculate beyond that.
- **Not a better hand detector.** The distilled model reproduces *the judge*, deliberately,
  including where the judge is wrong. An instrument that silently improved on the thing it
  measures would be useless for measuring it.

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

## Who this is for

1. **Someone about to buy or train on the corpus.** They need to know what the quality figure
   means on the batch they are getting, not on one 10k sample from November 2025. They run
   the instrument.
2. **A researcher comparing egocentric datasets.** They need to know whether a cross-dataset
   quality gap measures the data or the judge. That is the domain-bias experiment.
3. **Build AI.** A vendor selling SLAs on quality cannot self-certify them. An independent,
   cheap, repeatable measurement is the thing that turns a marketing number into a
   guarantee — and if the numbers hold, the outcome is their claim, confirmed, with intervals
   they did not have.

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
| Follow-up v2 study design (second rater, registered margin, vendor reply) | `docs/DESIGN-V2.md` |
| Where the work currently stands | `docs/HANDOFF.md` |
| The paper, deposited on Zenodo (CC BY 4.0; v2.0 D093/D094, deposit D096) | [10.5281/zenodo.24481860](https://doi.org/10.5281/zenodo.24481860) (v2.0; all versions [10.5281/zenodo.24453956](https://doi.org/10.5281/zenodo.24453956)); source `paper/vernier.tex`, `make paper` |
| The data, on the Hub (labels, membership, judge output, results; no images) | [`caiotheodoro/vernier`](https://huggingface.co/datasets/caiotheodoro/vernier) |
| The rung-1 probe, a published negative result | [`caiotheodoro/vernier-rung1-probe`](https://huggingface.co/caiotheodoro/vernier-rung1-probe) |
| The writeup, with the argument and the charts | [caio.theodoro.dev](https://caio.theodoro.dev/blog/vernier-judge-errors-run-one-way) |
| Everything above in one place | [collection](https://huggingface.co/collections/caiotheodoro/vernier-same-judge-same-6pp-on-2-hands-both-releases-6a9b1bc9fac182a7a2d9c997) |

## Citation

Cite the paper through `CITATION.cff`. Its DOI is in the Map above.

## License

Apache-2.0.
