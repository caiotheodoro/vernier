# vernier — orientation for agents and reviewers

**Putting error bars on a dataset vendor's quality claim, and re-running the judge behind it
with an open model anyone can host.** Distillation was attempted and missed its target (H6);
the probe ships as a labelled negative. `README.md` is the argument. This file is the operating
rules.

**Current state: results in, one item blocked.** Real data drawn and
persisted; the live judge has made thousands of real calls across full-N replication, the
prompt sweep, and gold-set judging. Real human labels are collected and committed (153 primary,
93 from the first batch and 60 added under D085, plus a retest; D057/D058). A real rung-1 model (DINOv2 features + linear probe + abstention
cascade) has been trained and evaluated (D061) -- a disclosed negative result, not a missing
one. H2 is measured on both raw-corpus draws and does not hold as stated (design effect
1.25–1.66 against 2, D071/D072). `docs/HANDOFF.md` is the resume point; Result 2 alone remains
open, on two blockers the raw-corpus adapter did not touch.

**As of `paper-v2.1` (2026-11-30, `docs/DECISIONS.md` D097–D102).** The paper source
(`paper/vernier.tex`, `make paper`) is named v2.1 and is not deposited; the Zenodo DOI is still
v2.0's (D096). This checkout is ahead of the `paper-v2.1` tag and its `paper/` differs from the
tagged source, so the paper built here is not the tagged one (D116; `docs/AVAILABILITY.md`). H7's manipulation calibration figure is retracted (D097), the intra-rater
statistics drop the retest-before-primary pair (D098), and cluster sizing counts the gold
sample's own clustering (D099). A second registration, `docs/PREREG-V2.md` (revision 2.0.0,
tag `prereg-v2`, which `docs/AVAILABILITY.md` did not find on GitHub), is frozen: R2-G1 (inter-rater AC1 at or above 0.70 on both tasks), R2-G2
(error direction against the second rater and against consensus), M-V2 (the confirmatory
manipulation margin at 120 gold frames per arm). No second-rater label exists, so none has
a verdict; `scripts/inter_rater_v2.py` reports `not_evaluated`.

## The claim

A measurement is not a result until you know its uncertainty and what a wrong answer costs.
vernier does not claim Build AI's numbers are wrong; it claims nobody knows how wrong they
could be — and builds the thing that would tell you.

## Five rules, in force from the first commit

**1. Pre-registration is binding.** `docs/PRE-REGISTRATION.md` is frozen before any frame is
fetched, and `docs/PREREG-V2.md` before any second-rater label is written
(`docs/PREREG-V2.md.sha256` checks it). Neither file is edited, and neither are
`docs/RUBRIC.md`, the membership manifests under `data/membership/`, or a committed label. Sample sizes, statistics, prompt variants, hypotheses and stopping rules do not
change because a result was disappointing. If one must change, it changes in the open: a
`docs/DECISIONS.md` entry saying what changed, when, why, and what the number was before.
A deviation recorded is a limitation; a deviation unrecorded is misconduct.

**2. No transcribed numbers.** Every figure in prose cites the file that produces it. An
earlier revision of a sibling repository hardcoded its numbers and went stale the moment
twelve claims were corrected. Prose that carries a number the pipeline no longer produces is
a bug, and `make validate` catches it: `scripts/check_prose_figures.py` (`docs/DECISIONS.md`
D081) pins every figure in the writeup to the file that produces it, in both directions. For
`paper/vernier.tex` it also holds headline figures inside the words that say what they are
(anchored phrases) and accounts for every number typed into the paper (D102); rewording an
anchored sentence fails the gate until its anchor moves with it. The same applies to a *design* the project no
longer has, not just a number — `docs/DECISIONS.md` D048 found thirteen files still describing
the pre-D042 panel of three live judges after it was retired; `scripts/check_stale_prose.py`
(`docs/DECISIONS.md` D050, `docs/REVIEW.md` R10) is `make validate`'s check for this.

**3. The judge is never the oracle.** Human labels against `docs/RUBRIC.md` are the only
ground truth in this repository. A judge's output is data being measured, never a target to
match. The labelling tool must never display judge output to the rater, before or during a
pass.

**4. Self-audit before publishing.** Every instrument vernier applies to Build AI's
measurement gets applied to vernier's own. `docs/RED-TEAM.md` opens before results exist and
is expected to break claims. Anything that breaks gets published broken.

**5. `docs/private/` never leaves the machine.** It holds outreach strategy and the country
brief. It is gitignored, it is never quoted in a public document, and its content never
influences a finding. Run `make privacy-gate` before any commit. If the repository is ever
published, verify the ignore rule survived the publish path — a private directory that leaks
into an artifact aimed at the party it discusses is the worst available outcome for this
project.

## What is deliberately published as a weakness

Written down now, before it can be softened by results:

- **One human rater.** There is no inter-rater agreement statistic, because there is one
  person. The substitute is a blind re-label giving *intra*-rater agreement — a weaker
  instrument, and `docs/RED-TEAM.md` says how. Weaker again as it actually ran: the protocol
  asked for seven days between the passes and got a median of 2.4 hours, so the check covers
  consistency within a session rather than agreement free of recall (`docs/DECISIONS.md` D076).
- **The rater has read Build AI's prompt.** `docs/RUBRIC.md` was written knowing the
  definitions being audited. That is anchoring, and it is not removable at n=1.
- **The two judge arms are not two independent opinions.** The live Qwen3-VL judge and Build
  AI's stored `gemini-2.5-flash` labels (the panel since D042) plausibly share pretraining data
  and architecture lineage. Agreement between them is therefore an upper bound on judge
  reliability, not a measure of it.
- **MPJPE is not checkable.** Half of Build AI's advertised SLA needs pose annotations the
  public release does not ship. `docs/COVERAGE.md` states the uncovered half.
- **There is no public `builddotai/Egocentric-1M`.** It is not among the datasets the vendor's
  org lists publicly; `docs/AVAILABILITY.md` records the listing and the anonymous status,
  which does not tell an absent repository from a private one. Everything runs on the 10K/100K releases, and every claim names which
  release it was measured on. `docs/UPSTREAM-FINDINGS.md` F6.

## Order of work

`docs/SURVEY.md` gates everything. If independent validation of a VLM judge on egocentric
data is already published, stop and re-scope rather than proceed — a redundant result is
worth less than the honesty of noticing.

Then: freeze `docs/PRE-REGISTRATION.md` → `make sample` → `make replicate` → `make
human-labels` → `make agreement` → `make prompt-sweep` → `make domain-bias` → `make distil`
(calibration is folded into `distil`, not a separate step) → kill-gate → `make probe` →
`make card`. After the second rater has labelled: `make check-label-rules` → `make
inter-rater-v2`, then a decision entry carrying the verdicts in the wording
`docs/PREREG-V2.md` fixes. `sample`, `human-labels`, `agreement`, `prompt-sweep`, `distil`, and `card` are
real and have run for real; `replicate`, `domain-bias`, and `probe` remain unwired
(`probe`/Result 2 is kill-gated per D048 and does not run regardless).

## Map

| | |
|---|---|
| What is committed before any result is seen | `docs/PRE-REGISTRATION.md` |
| What is committed before any second-rater label is seen | `docs/PREREG-V2.md` |
| The annotation rules their prompt still leaves undefined | `docs/RUBRIC.md` |
| What their published artifacts actually say | `docs/UPSTREAM-FINDINGS.md` |
| The protocol, experiment by experiment, with its cost | `docs/METHOD.md` |
| The literature, and the novelty gate | `docs/SURVEY.md` |
| What vernier does not measure | `docs/COVERAGE.md` |
| Attacks on vernier's own findings | `docs/RED-TEAM.md` |
| Provenance and what it limits | `docs/ETHICS.md` |
| Module boundaries and their seams | `docs/ARCHITECTURE.md` |
| Every record schema | `CONTRACTS.md` |
| Reproducing all of it, including with an open judge only | `docs/REPRODUCTION.md` |
| What is inherited, and from where | `docs/LINEAGE.md` |
| Privacy, secret, freeze, release and reproducibility gates, and their limits | `docs/PRIVACY-CI.md` |
| Which files state a registered verdict, which are post hoc, and where they meet | `docs/REGISTERED-BOUNDARIES.md` (generated; locks: `docs/REGISTERED-RECORDS.sha256`, `docs/REGISTERED-SECTIONS.sha256`) |
| Which pushes CI validates, against what base, and what GitHub was seen to run | `docs/CI-COVERAGE.md` |
| Which hosted runs were not green, and which commits a gate refused; kept after the run record stops listing them | `docs/CI-RED-HISTORY.md` (generated from `docs/CI-RED-HISTORY.json`) |
| Decisions and what would reverse them | `docs/DECISIONS.md` |
| Where the work stands | `docs/HANDOFF.md` |

Apache-2.0.
