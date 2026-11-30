# Pre-registration v2: second rater, error direction, and the comparative margin

Revision `2.0.0`, frozen 2026-11-30 UTC at the commit carrying the annotated git tag
`prereg-v2`. `docs/PREREG-V2.md.sha256` holds this file's SHA-256; `sha256sum -c
docs/PREREG-V2.md.sha256` from the repository root checks it, and so does
`tests/test_v2_r2_cli.py`.

**Committed before any second-rater label, any extension label, or any adjudication label is
written.** At the freeze commit `data/labels/` holds one rater directory, `caio`, and its
primary pass is exactly the frames listed in `data/membership/V2-R2-153.json`. Check the git
history: no file under `data/labels/` other than `data/labels/caio/` predates the tag.

This file does not amend `docs/PRE-REGISTRATION.md`, which stays frozen at revision `1.3.0`
with H1–H7 as written. It registers three new rules for a follow-up study that
`docs/DESIGN-V2.md` drafted (`docs/DECISIONS.md` D095). From the freeze commit onward this file
is not edited. A change is a dated `docs/DECISIONS.md` entry naming what changed, when, why,
and what the affected number was before.

## What is fixed here, and what is not

Fixed: the frames, the order rule, who labels what, every statistic, every threshold, the
sample size, and the wording of each verdict.

Not fixed, and said so: **no directional prediction is registered.** The three rules below are
decision rules. Nobody has written down which way they expect them to fall, so no outcome
confirms or refutes a forecast; each outcome only selects which sentence the write-up is
allowed to use.

## Inputs frozen with this file

| | file | SHA-256 |
|---|---|---|
| frames the second rater labels | `data/membership/V2-R2-153.json` | `616b2a94ef0c1235eedb1cfd6458a44e06e64595192585691e568f787941616e` |
| extension frames, both raters | `data/membership/V2-EXTRA-117.json` | `103b350d2a12f9b224d72b8c6c965c9261182e637b62a8ae2fe608a973bf23f1` |

Both are built by `scripts/build_v2_r2_manifests.py` and reproduced byte-for-byte by
`python3 scripts/build_v2_r2_manifests.py --check`. They are arrays of `FrameRef` records and
carry frame identity only. The builder reads `frame_id` and no other key from
`data/labels/caio/primary.json`, and refuses to write a record carrying any field of a label.

- `V2-R2-153` is every frame the first rater has primary-labelled: 63 from `G200-ego`, 60 from
  `G200-epic`, 30 from `G200-ego4d`.
- `V2-EXTRA-117` is the first 57 frames of `data/membership/G200-ego.json` and the first 60 of
  `data/membership/G200-epic.json`, in those files' frozen seed-777 order, that are not in
  `V2-R2-153`. Together the two manifests hold 120 frames on each of those two arms.
  `G200-ego4d` is not extended.

Every one of the 270 frames already has a live `Qwen3-VL` response in
`data/gold_judged/<sample>.P0b.json` and a stored `gemini-2.5-flash` label and a `Qwen3-VL`
label in `space/public/data/frames.json`; the builder fails if one does not. No judge is
called for this study.

Also fixed: `docs/RUBRIC.md` at `1.2.0`, unchanged. The labelling tool is
`scripts/human_labels_cli.py --frame-manifest`, which imports nothing from `vernier.judges`
and opens `data/labels/<rater>/` for the rater named on its command line and no other rater's
directory.

## Raters

- **`R1`** is the existing rater, store `data/labels/caio/`. `R1` wrote `docs/RUBRIC.md`, has
  read Build AI's prompt, and has seen every judge output and every result in this repository.
- **`R2`** is one second rater who, before and during labelling, has not read `R1`'s labels,
  any judge output, `docs/blog-vernier.md`, `docs/WRITEUP.md`, or the paper. `R2` reads
  `docs/RUBRIC.md` and nothing else, then labels. `R2`'s rater id is whatever is passed to
  `--rater`; it is recorded in the `docs/DECISIONS.md` entry that reports the result.
- `R1`'s existing 153 primary labels are used as they stand. `R1` does not relabel them.

Order of presentation is the CLI's: the manifest sorted by `frame_id`, then shuffled with the
seed string `777:<rater>:<pass>:<manifest stem>`. It is fixed per rater across interrupted
runs and differs between raters.

## R2-G1: inter-rater decidability gate

`R2` labels all 153 frames of `V2-R2-153`:

    python3 scripts/human_labels_cli.py --rater <r2> --pass primary --frame-manifest data/membership/V2-R2-153.json

**Reported**, `R1` against `R2`, matched on `frame_id`: Gwet's AC1, Cohen's κ, and raw
agreement, on three codings:

1. ternary hand count (`hands_visible` as recorded, 0 / 1 / 2);
2. at least one hand (`hands_visible >= 1`);
3. active manipulation.

Each is reported (a) over all 153 frames, (b) per corpus (`G200-ego`, `G200-epic`,
`G200-ego4d`), and (c) separately on Batch 1 and Batch 2. AC1 carries a 95% percentile
bootstrap interval over frames, `B = 10000`, seed `777`, the constants already in
`src/vernier/estimation/agreement_ci.py`.

**Batches.** Batch 1 is the first 93 records of `data/labels/caio/primary.json` in file order;
Batch 2 is the remaining 60, the labels D085 added. Batch 1 holds 33 `G200-ego`, 30
`G200-epic` and 30 `G200-ego4d` frames; Batch 2 holds 30 `G200-ego` and 30 `G200-epic`. D085
records that `R1` labelled Batch 2 about three times faster per frame than Batch 1. The batch
comparison asks whether `R1`'s agreement with `R2` is lower on the fast batch. It is
descriptive: AC1 per batch with its interval, and the difference. No threshold is attached,
and Batch 2 has no `G200-ego4d` frames, so the two batches differ in corpus mix as well as in
pace. That confound is not removable and is stated wherever the comparison is.

**Gate.** The decidability bar is **AC1 ≥ 0.70 on both tasks**, where the two tasks are
coding 1 (ternary hand count) and coding 3 (active manipulation), on the AC1 point estimate
over all 153 frames. Coding 2 is reported and is not part of the gate.

- *Passed*: both point estimates are at or above 0.70.
- *Failed*: either is below 0.70. Then no claim that judge-derived prevalences are an upper
  bound on the truth is made from this study, the task or tasks below the bar are flagged as
  rubric ambiguity, and R2-G2 and M-V2 are still computed and reported, labelled as resting on
  gold that failed its own decidability gate.

The interval is reported beside the point estimate. A point estimate at or above 0.70 whose
interval reaches below 0.70 passes the gate and is described as passing with an interval that
does not exclude failure.

## R2-G2: replication of asymmetric over-calling

The error-direction table of `data/cluster_posthoc.json`
(`error_direction_both_judges`, `scripts/cluster_posthoc.py::_judge_error_block`) is
recomputed for both judges, stored `gemini-2.5-flash` and live `Qwen3-VL`, with the human
reference replaced by:

- **(a) `R2` alone**, all 153 frames;
- **(b) consensus gold**, all 153 frames: the value `R1` and `R2` both gave where they agree,
  and the adjudicated value where they do not (next section).

The exact-agreement subset, frames where `R1` and `R2` agree with disagreements dropped, is
reported as a third, descriptive table. It is not consensus gold: dropping the frames two
people disagree on removes the hard frames, and a judge's error rate on what is left is
biased downward.

Definitions are `_judge_error_block`'s, unchanged. An over-call on active manipulation is the
judge saying yes where the reference says no, out of frames where the reference says no; an
under-call is the judge saying no where the reference says yes, out of frames where the
reference says yes. On at least one hand, an over-call is the judge reporting one or more
hands where the reference reports none, and an under-call the reverse. Each rate carries a
Wilson 95% interval, each over/under pair a Fisher exact test, and the table is given overall
and per corpus.

**Verdict, per judge and per task (manipulation; at least one hand), against reference (a):**

- *Replicated*: the over-call rate exceeds the under-call rate and the Fisher exact p-value is
  below 0.05.
- *Not replicated*: anything else.

The same verdict is reported against reference (b). The per-corpus tables are reported
without a verdict; the EPIC-KITCHENS-100 manipulation cell, where the stored labels
under-call more often than they over-call against `R1`, is reported by name whichever way it
falls against `R2`.

An "upper bound" framing of judge-derived prevalence is permitted only if R2-G1 passed and
the over-calling verdict against reference (a) is *replicated* for both judges on the task
the framing is about. Otherwise the write-up says the framing is not supported.

## Consensus gold and adjudication

For each frame both raters labelled, each task separately:

- where `R1` and `R2` gave the same value, that value is the consensus;
- where they did not, the frame goes to adjudication.

Adjudication is one pass, by `R1` and `R2` together, over every frame that disagrees on
ternary hand count or on active manipulation. It runs through the same blind tool, with a
manifest of the disagreeing frames and the rater id `adjudication`, so the result is a
`HumanLabel` in `data/labels/adjudication/primary.json` and no judge output is displayed.
Neither rater looks at a judge's label for a disagreeing frame before adjudication is
complete. The adjudicators know every frame shown is a disagreement and know their own
earlier answers; that is not blind to the raters' labels and is not claimed to be. The
adjudicated record replaces both raters' values for that frame on both tasks.

Adjudication is per manifest. For the frames of a manifest it happens after both raters have
finished that manifest, and before any judge-against-human number (R2-G2, M-V2) is computed
on those frames against any reference. R2-G1 compares the two raters with each other and
is computed first; it is what identifies the disagreeing frames. If adjudication is not
carried out, every quantity defined on consensus gold is reported as *not evaluated*, and the
`R2`-alone and `R1`-alone results are reported as what they are.

## M-V2: the confirmatory comparative margin (Stage 2)

Stage 2 is optional as a whole. It runs only if **both** `R1` and `R2` label all 117 frames of
`V2-EXTRA-117`:

    python3 scripts/human_labels_cli.py --rater <r2> --pass primary --frame-manifest data/membership/V2-EXTRA-117.json
    python3 scripts/human_labels_cli.py --rater caio --pass primary --frame-manifest data/membership/V2-EXTRA-117.json

**Stopping rule.** The gold sample is exactly the 120 `G200-ego` and 120 `G200-epic` frames
of the two manifests. There is no optional stopping: M-V2 is computed once, when all 117
extension frames are dual-labelled, and is not computed on a partial extension. If either
rater stops short, M-V2 is reported as *not run*, with the count reached, and the margin
stays where `data/margin_exploratory.json` left it: exploratory. No frame beyond the two
manifests is added.

**Primary estimand.**

    Δ_manip = θ̂_ego − θ̂_epic

the difference in gold-corrected active-manipulation prevalence, Egocentric-10K minus
EPIC-KITCHENS-100. Each θ̂ is PPI++ as implemented in `src/vernier/estimation/ppi.py`, with
the vendor's stored `gemini-2.5-flash` labels as the model arm: the stored labels over
`E10k-ego` and `E10k-epic` (9,800 frames each, `data/rung1_stored_labels.json`) as the
unlabelled pool, and the stored labels on the 120 gold frames of that arm
(`space/public/data/frames.json`) paired with gold. This is the construction of
`scripts/margin_analysis.py`'s `vendor_full_arm` (D089), at a larger gold sample.

**Secondary estimand.** `Δ_≥1h`, the same difference for at least one hand. Reported with the
same intervals. It carries no verdict.

**Gold.** The registered verdict is taken on consensus gold as defined above. The same
quantity on `R2`-alone gold and on `R1`-alone gold is reported beside it as sensitivity.

**Published margin.** +6.62 pp on active manipulation, the value
`data/margin_exploratory.json` records as `published_margin_pp`, from the constants in
`scripts/margin_analysis.py`.

**Decision rule**, on the two-sided 95% interval `[L, U]` for `Δ_manip`, in percentage points:

| verdict | condition |
|---|---|
| *published margin excluded* | `U < +6.62` |
| *lead confirmed* | `L > 0` |
| *unresolved* | `L ≤ 0` and `U ≥ +6.62`: the interval contains both 0 and the published margin |

The first two are evaluated independently and can both hold, which reads: Egocentric-10K
leads, by less than published. An interval lying wholly above +6.62 is *lead confirmed* and
is reported as not excluding a margin larger than published.

**Which interval.** The rule is applied to each of the following intervals, and every one is
reported:

1. iid PPI++, the registered interval. Worker and participant identifiers are absent from the
   evaluation release (`docs/UPSTREAM-FINDINGS.md` F9), so this is a lower bound on the width.
2. Cluster sensitivity Model 1 of `scripts/cluster_posthoc.py`: empirical worker-share
   scaling on the Egocentric-10K arm and `K = 37` participants on the EPIC-KITCHENS-100 arm,
   one interval for each of that script's three assumed participant-ICC scenarios, recomputed
   at the new gold sample size rather than read from the committed file.
3. Cluster sensitivity Model 2 of the same script: the larger measured H2 design effect
   applied directly to both arms, likewise recomputed.

The verdict sentence the write-up may use is the one that holds under interval 1. A verdict
of *published margin excluded* or *lead confirmed* is called **robust to clustering** only if
it also holds under every Model 1 and Model 2 interval; if it holds under
interval 1 only, it is reported as holding under independence and not surviving the cluster
sensitivity bound. If Build AI publishes cluster identifiers for the evaluation release
before the analysis runs, closed-form Cluster-Robust PPI++ (Broska & Howes 2026,
arXiv:2610.09601) replaces intervals 2 and 3 as the robustness check, and that replacement is
recorded in `docs/DECISIONS.md`.

## Optional: a retest with an enforced gap

Either rater may run a blind re-label of up to 50 frames with at least seven days between
passes, enforced by the tool rather than by intention (D076):

    python3 scripts/human_labels_cli.py --rater <rater> --pass retest --frame-manifest data/membership/V2-R2-153.json --min-separation-days 7 --stop-after 50

If run, intra-rater AC1 and κ are reported for that rater with the measured median gap. It
gates nothing.

## What this registration does not fix

Written down before results, so none of it can be softened by them.

- **`R2` is one person.** Two raters give one agreement statistic, not a distribution over
  raters. If `R2` is a co-author, `R2` is independent of `R1`'s labels and not of the project.
- **`R1` is not blind to results.** `R1`'s 153 labels predate this file and are used
  unchanged, but `R1`'s 117 extension labels are made by someone who knows every judge
  output's aggregate direction and what margin the study would like to find. `R2`-alone gold
  is reported for that reason.
- **Batch 2 was labelled after results were public** (D085) and three times faster. R2-G1's
  batch comparison measures the consequence; it does not undo it.
- **The decision rule's 95% level is not adjusted** for the several intervals or for the
  secondary estimand. One estimand carries the verdict and one interval carries the sentence.
- **Sizing is from a moving estimate.** The 120-per-arm target comes from
  `docs/DESIGN-V2.md`'s reading of `data/margin_exploratory.json` and
  `data/cluster_posthoc.json`, and D085 already showed that estimate move when labels were
  added. *Unresolved* at 120 per arm is a registered outcome, not a failure of the study.
- **The registration clock is a git tag.** `prereg-v2` is an annotated tag on a local commit.
  Until it is pushed and this file is deposited somewhere outside the author's control, the
  claim that it precedes the labels rests on git history alone, the gap D090 names.
