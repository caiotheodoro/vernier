# Evals card — `vernier-evals`

The prediction records behind every published figure: judge responses, distillate
predictions, and the agreement and calibration computations over them. Published so that any
number in the writeup can be recomputed from the record that produced it rather than trusted.

Shape fixed here; the full card is *produced by* the experiments named, not yet published as
one artifact. The records behind it are real and committed, at the scale each experiment ran
(state as of 2026-11-30):

- E2 over all 10,000 frames of `E10k-ego`, both P0 arms (`data/e2_full_n10000.json`), and E5
  over the 2,000 frames of `P2k` (`data/e5_full_n2000.json`). Both are full-N runs
  (`docs/DECISIONS.md` D054 to D056), not the smoke runs this paragraph once named.
- The live judge over all three `G200-*` sets (`data/gold_judged/`, `P0b`).
- 153 primary human labels by one rater (`data/labels/caio/primary.json`): 93 from the first
  batch (D057, D058) and 60 added under D085. That is a reduced target, not the 600 the
  pre-registration names (D057).
- The rung-1 probe's gold split in `data/rung1_distillation.json` (`n_calibration_gold`,
  `n_eval_gold`) is drawn from the first 93 labels only; it has not been re-run on the 153.
- A second rater's pass over the same 153 frames, and 117 extension frames for both raters,
  are registered in `docs/PREREG-V2.md` (frozen, tag `prereg-v2`). No second-rater label
  exists yet, so the `gold` split below is still one rater's.

The table describes the shape per `docs/DECISIONS.md` D042/D047/D048's reframe -- not the
original three-judge design it was first written against.

## Contents

| Split | What | Produced by |
|---|---|---|
| `replication` | The live Qwen3-VL judge, both P0 arms, over `E10k-ego` — compared against Build AI's own stored `gemini-2.5-flash` labels on the identical frames (D042 redefined this from a live replication to a comparison) | E2 |
| `panel` | The live Qwen3-VL judge over `P2k` and both comparison-domain draws, alongside the stored `gemini-2.5-flash` labels as the second, frozen arm (`docs/REVIEW.md` point 2) | E4 |
| `sweep` | P0–P7, the live judge only, `P2k` | E5 |
| `gold` | Human labels, both passes, with tags, difficulty and timing | E3 |
| `instrument` | Distillate predictions, rung 1 only (no rung 2 exists; H6 is a published negative, D061, D082), trained on Build AI's own stored labels across all three corpora minus their `G200-*` holdouts (D047), evaluated on held-out `G200-ego` | E7 |
| `probe` | Dropped, not produced — Result 2's kill-gate is never reached (D048) | E9 |

## Statistics computed over them

Fixed in `PRE-REGISTRATION.md` before any data existed: raw agreement, Cohen's κ, Fleiss' κ,
intra-rater κ, ECE with 10 equal-width bins, cluster-bootstrap intervals over `worker_id`
(B = 10,000), design effects, and Holm–Bonferroni across the 21-test sweep family.

## The rule this card exists to enforce

**Excluded records are counted, with a reason, and removed from the denominator explicitly.**
Refusals, timeouts and unparseable responses are kept verbatim in `raw`. Silently dropping
them inflates agreement, which is precisely the class of error this project was built to
catch.

## License

Apache-2.0.
