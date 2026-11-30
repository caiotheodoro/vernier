# Methodology

The shared thesis behind `assay`, `reconforge`, `lossbench`, `specula`, `suture`, `plumb`,
`habeas` — and where vernier departs from it.

## The line

**A measurement is not a result until you know its uncertainty and what a wrong answer
costs.**

The sibling repositories apply this to model outputs: a verifier-as-oracle decides ground
truth by program, a small model is trained against it, and the score reported is
severity-weighted rather than raw, because a missed critical exception and a false alarm are
not worth the same. `assay` applies it one level up — to the environments and eval suites
that produce scores — on the argument that an auditor is itself an eval, and that a finding
is not a result until it is priced.

vernier applies it one level up again: to a **data product's published quality claim.**

## The transfer, and where the analogy breaks

In `specula`, `suture`, `plumb` and `habeas` the oracle is a program. A synthetic generator
plants a known defect; a deterministic verifier recovers it; ground truth is not a matter of
opinion, and the entire eval is reproducible by anyone with the seed.

That is not available here. Nobody can write a program that decides whether a hand is
"visibly present" in a factory frame. **The oracle has to be human**, and that swap costs
three things the sibling projects got for free:

1. **Ground truth becomes an interpretation.** `RUBRIC.md` resolves nine ambiguities by
   judgement, and a different reasonable reading yields different numbers.
2. **The oracle has a rate.** A program agrees with itself perfectly. A human does not, which
   is why `R100` exists and why intra-rater κ is reported before anything else. With one
   rater that is the only rate there is; `docs/PREREG-V2.md` registers the second rater who
   would supply the other one (below).
3. **The oracle does not scale.** The registration asked for 600 labels, not 600,000, and
   153 were collected (`data/labels/caio/primary.json`; `docs/DECISIONS.md` D057, D085).
   Every interval in this project is wide because of that, and the widths are published
   rather than smoothed.

Naming that cost is not a disclaimer. It is the reason the pre-registration is stricter here
than in the sibling repositories: when the oracle is a person, the protocol is the only thing
standing between a measurement and a preference.

## Distillation: why it was in the method, and what it returned

An audit that ends in a PDF measures one sample, once. The corpus it audits grows by an order
of magnitude every few months — 10K to 100K to 1M in five months — so a one-off number is
stale on arrival, which is the same criticism vernier makes of the published figure.

The registered answer (H6) was to train a small open model to reproduce the judge, errors
included, so the measurement could be repeated on a batch vernier never saw. That was
attempted and it failed. The rung-1 probe (DINOv2 features and a linear probe, trained on
600 of the vendor's stored labels) does not reach its registered fidelity, and its
abstention cascade cannot hold the registered accuracy floor at any coverage above zero
(`data/rung1_distillation.json`; `docs/DECISIONS.md` D061, D063). Against a predictor that
always answers with the training majority it gains little
(`data/wave4_analysis.json#h6_a8_baseline`, D099). The probe is published as a labelled
negative result, and no document in this repository describes it as a usable instrument
(D082).

What can be repeated is the judge itself: an open-weights model (Qwen3-VL, self-hosted,
D042) with the vendor's published prompts, which a third party can run on their own frames
(`docs/REPRODUCTION.md`). That is a re-runnable judge, with the judge's measured errors. It
is not a cheaper substitute for it, and it is not validated beyond the gold set here.

## The second registration

The first registration (`docs/PRE-REGISTRATION.md`, revision 1.3.0, H1–H7) stays frozen and
is reported as it fell. Three things it could not settle are registered separately in
`docs/PREREG-V2.md` (revision 2.0.0, tag `prereg-v2`, hash in `docs/PREREG-V2.md.sha256`),
frozen before any second-rater label existed (`docs/DECISIONS.md` D100):

- **R2-G1**, an inter-rater decidability gate: a second rater, blind to the first rater's
  labels and to every judge output, labels the same 153 frames, and Gwet's AC1 must be at
  least 0.70 on both tasks.
- **R2-G2**, whether the judges' asymmetric over-calling replicates against the second rater
  alone and against adjudicated consensus gold.
- **M-V2**, the gold-corrected active-manipulation margin between Egocentric-10K and
  EPIC-KITCHENS-100 as a confirmatory estimand, at exactly 120 gold frames per arm, with no
  optional stopping.

It registers decision rules and no directional prediction. No second-rater label has been
recorded, so none of the three has a verdict, and `scripts/inter_rater_v2.py` reports
`not_evaluated`. The first registration never named the margin as an estimand, so every
margin figure published so far is exploratory (D079).

## What gets published

Everything, including what breaks. Sibling precedent: `assay` turned its own instruments on
itself and **twelve published claims broke**; the breakage is published unedited and the
GRPO-trained Challenger that lost to a scripted floor is published as a negative result.
vernier inherits that obligation in `RED-TEAM.md`, which opens before any result exists.

An empty finding list must never read as a clean bill of health. Every card carries "what
could not be checked", with a named reason per item — the half that makes the other half
worth anything.
