# Red team

**Opened before any result exists.** That is deliberate: attacks written after the fact are
selected for being survivable. Everything below is an attack on vernier's own findings,
recorded now, to be answered with evidence later — and published unedited when the answer is
bad.

Sibling precedent sets the expectation. `assay` turned its instruments on itself and twelve
of its published claims broke, with three real behavioural bugs falling out. Expect breakage
here too.

## A1 — The oracle is one person

**Attack.** Every agreement number in this project is measured against a single rater. There
is no inter-rater agreement, so there is no evidence that a second competent person applying
`RUBRIC.md` would produce the same labels. κ(judge, human) may be measuring the rater's
idiosyncrasies as much as the judge's errors.

**Partial answer.** A blind re-label gives intra-rater agreement (AC1, with κ beside it).
**This is
strictly weaker**: consistency is not correctness, and a rater who is reliably wrong scores
well on it. A stopping rule (intra-rater κ < 0.70 defers the audit) bounds the damage but
does not remove it.

**And weaker still than that, as executed.** The design said `R100` re-labelled blind after ≥7
days. The re-label that exists ran a median of 2.4 hours after the primary pass, 0 of 34 pairs
meeting the rule (`docs/DECISIONS.md` D076). Seven days was in the protocol to stop the rater
recalling the frame, so what the gate now shows is within-session consistency. The attack above
lands harder, not softer.

**Status: unmitigated.** It is a real limitation and stays on the front page of any writeup.

**Unmitigated, and now measured for the claims that lean on it most (D142).** The only second
reading this project holds of frames a judge disputes is the same rater's blind review pass
(D075/D077), which D080 declined to fold into any number. Declining to fold it had also meant
never computing what the direction-of-error tests read under it.
`data/rater_review_sensitivity_posthoc.json` (`make rater-review-sensitivity`) does that, as a
sensitivity only, and gives each pooled test the number of over-call frames on which the rater
would have to be wrong for it to stop clearing its level. The attack lands on the paired tests
of net over-calling (D103): the open judge's manipulation reading does not survive the review
labels (`summary.cells_where_net_overcall_reading_changes`), and the least robust paired
reading rests on very few frames
(`summary.min_mcnemar_reversals_to_lose_alpha_among_significant_pooled_cells`). It lands less
on the Fisher tests of error rates, which need most of their over-call frames reversed
(`summary.min_fisher_reversals_to_lose_alpha_pooled`). It also breaks a sentence of this
project's own: D080 said folding the review "can only move human gold toward the judge", and
the review moved some labels away from a judge and created an over-call on ≥1 hand
(`review_pass`, `summary.n_new_overcalls_from_review`). Still open: the review labels are the
same rater's, on a set selected by disagreement with one judge and confined to the first
batch; most of the vendor's ≥1-hand over-call frames were never re-read; nothing here stands
in for a second rater.

## A2 — The rater is anchored on the thing being audited

**Attack.** `RUBRIC.md` was written after reading Build AI's prompt. The rubric's nine
resolutions could have been chosen, unconsciously, to make the judge look better or worse.

**Partial answer.** The rubric was frozen before any frame was labelled and before any judge
output was seen, and it follows the published intent rather than improving on it. That
constrains post-hoc adjustment, not initial framing.

**Status: unmitigated at n = 1.** Declared, not fixed.

## A3 — Three judges are not three opinions

**Written pre-D042, when the panel was three live judges (Gemini, Claude, an open model).**
Post-reframe (`docs/DECISIONS.md` D042) the panel is Qwen3-VL alone, live, plus Build AI's own
stored `gemini-2.5-flash` labels as a frozen second arm (`docs/REVIEW.md` point 2) -- two
judges, one of them never re-called. The attack's shape survives: a live judge and a frozen
label set from a different model family are not automatically independent either, and the
answer below still applies with "panel" read as "the two judge arms."

**Attack.** Panel agreement is reported as though the judges were independent. They share
pretraining data, architectural lineage, and probably training images. Correlated errors
inflate Fleiss' κ and make the panel look more reliable than it is.

**Answer.** Panel agreement is reported explicitly as an **upper bound** on judge
reliability, never as a measure of it, and judge–human agreement is always reported
alongside. `COVERAGE.md` lists judge independence as assumed false.

**Measured, post hoc (D158).** The answer above was a caveat with no number behind it, and the
paper still introduced the open judge as "independent". `data/judge_error_dependence_posthoc.json`
(`make judge-error-dependence`) now holds the agreement between the two arms and the dependence
of their errors against the primary labels: the registered unit's statistic, the count of
over-call frames the two share, and exact tests of independence given the rater's label and the
corpus. Independence is rejected on active manipulation and not on ≥1 hand. The open judge's
direction-of-error counts are therefore the same finding seen through a second model on the same
frames and the same rater, not a second sample; a shared over-call frame is a common judge error
or a rater error, and the file cannot tell which.

## A4 — Multiplicity in the prompt sweep

**Attack.** Seven variants × three figures is 21 comparisons. Something will look
significant.

**Answer.** Holm–Bonferroni over the 21-test family, declared in `PRE-REGISTRATION.md` before
any variant ran, and H3 is stated as an effect size (≥ 5 pp) rather than as a p-value. Any
finding outside the pre-registered family is labelled exploratory in those words.

## A5 — The design-effect result could be an artifact of the sampling

**Attack.** `S10k-S` caps at one frame per clip; `S10k-U` does not. The two arms therefore
differ in clustering *by construction*, so a design-effect gap between them proves nothing
about Build AI's sample.

**Answer.** The design effect is computed **within** each arm separately against its own iid
counterfactual, never by differencing the arms. The `S10k-U` figure is the one that speaks to
the published number, because uniform-over-frames is the literal reading of what they
published. Stated here so the comparison is not made carelessly later.

## A6 — Replication failure could be ours

**Attack.** If H1 fails, the likeliest cause is that vernier drew a different sample or
parsed responses differently — not that Build AI is wrong.

**Answer.** Both sampling designs are run, `judge_rev` is recorded per response, parse
failures are counted by reason rather than dropped, and P0 is used verbatim. If H1 still
fails, the report says "we could not reproduce it, under these two designs, at this
revision", and does not upgrade that to "the published figure is wrong". The failure is
reported without being investigated until it disappears — a rule that exists precisely
because the temptation runs the other way.

## A7 — The judge version moves under us

**Attack.** `gemini-2.5-flash` is an API name, not a fixed artifact. The model answering in
2026 is not necessarily the one that produced the November 2025 figures, so a replication
failure may be a version difference and nothing more.

**Answer.** `judge_rev` is recorded per response and any mid-experiment change is a
`DECISIONS.md` entry. But the underlying problem cannot be fixed from outside, and it is
**itself a finding**: a quality SLA whose measurement instrument is a versionless third-party
API cannot be reproduced by its own vendor either. That belongs in the writeup regardless of
how H1 lands.

**It happened.** `gemini-2.5-flash` did not merely drift — it became unreachable entirely,
deprecated for new API keys before this project's own live replication could run
(`docs/DECISIONS.md` D042, live 404 confirmed). This is the sharpest possible version of the
attack: not "the answer may have shifted" but "the instrument is gone." H1 was redefined from a
replication into a comparison against Build AI's own stored labels for exactly this reason.
The finding stands stronger for it, not weaker.

## A8 — Distillation could look good for the wrong reason

**Attack.** H6's ≥ 0.90 agreement threshold is easy to clear when the base rate is 96%. A
model that always answers "two hands visible" would score well.

**Answer.** Agreement is reported against the trivial constant-answer baseline in every case,
per class rather than pooled, and with a chance-corrected statistic rather than raw agreement
as the headline. Note the tension: κ is near zero for a constant predictor, which is what makes
it useful here — but at 96% prevalence κ is unstable to the point of sign flips, which is why
AC1 is primary (D022). **Both are reported**, because neither alone is trustworthy at this
prevalence, and any writeup quoting one without the other fails this entry. If this is not done in the eventual results, this entry
is the evidence that it was known and skipped.

**Done for the committed probe** (`data/wave4_analysis.json#h6_a8_baseline`, `docs/DECISIONS.md`
D099 C). Why the cascade then failed, and what that failure does not show, is in
`docs/H6-NEGATIVE-DIAGNOSTICS.md` (exploratory, `docs/DECISIONS.md` D104).
The same probe and rule on all 153 primary labels is in `docs/H6-ALL-LABELS-POSTHOC.md`
(post hoc, `docs/DECISIONS.md` D114); the registered 93-label record is unchanged.

## A9 — The domain-bias experiment has small arms

**Attack.** 200 human-labelled frames per comparison domain is thin for detecting a 5 pp
interaction, particularly with cluster-robust standard errors.

**Answer, partial.** The arms were rebalanced to 200 per domain (D023) — H5's estimand is an
interaction and 150/150 against 300 would not have identified it at all. Power is still
limited and is acknowledged in advance rather than discovered afterwards. If H5's interval is wide and includes zero, the reported conclusion is
"underpowered, not null" — the two are different and conflating them would be exactly the
error vernier is auditing.

**Status: a real weakness of the design**, accepted because the alternative is not labelling
the comparison domains at all.

## A10 — The whole project could be redundant

**Attack.** Someone may already have validated a VLM judge on egocentric data.

**Answer.** `SURVEY.md` is a hard gate before any experiment. If the answer is yes, the
project stops. The value of noticing exceeds the value of a duplicated result.

## A11 — Reproducibility, checked against vernier's own standard

**Attack, as written pre-D042.** vernier criticises a measurement that cannot be independently
re-run. Two of the three judges are closed APIs behind paid keys.

**Answer.** Qwen3-VL is in the panel specifically so the full audit is re-runnable with no
API keys, and `REPRODUCTION.md` documents the open-judge-only path as a first-class route
rather than a degraded one. If that path is ever broken or untested, this criticism lands in
full.

**Stronger now, not weaker (`docs/DECISIONS.md` D042).** The panel is Qwen3-VL alone, live --
there are no paid-API keys left in the reproducible path at all. The one closed model that ever
mattered, `gemini-2.5-flash`, is gone from the live path entirely (A7); its stored labels remain
only as Build AI's own published record, not as something this project's own reproduction
depends on re-calling.

## A13 — H2 is now measured somewhere other than where it is claimed

**Attack.** The design effect is measured on vernier's own corpus draws, then asserted to apply
to Build AI's published figures. Their sample is not vernier's sample. If their 10,000 frames
happened to be drawn one-per-worker, the design effect on their number would be near 1 and the
argument collapses.

**Answer, partial.** True, and the reason it cannot be settled is itself the finding: their
release ships no grouping variable, so nobody can check (`UPSTREAM-FINDINGS.md` F9). The
licensed claim is therefore narrow — *the corpus has this design effect, and any interval on a
frame-level statistic drawn from it inherits some of it* — and the writeup must not upgrade
that to a statement about their specific draw. If this distinction is blurred anywhere in the
eventual results, this entry is the evidence it was known in advance.

**Update (D072).** The measurement now exists, and it cuts against vernier, which is the useful
outcome for this entry. The design effect is 1.25–1.66 across two arms and three tasks — real,
but below H2's own pre-registered threshold of 2. So the attack's hypothetical ("if their frames
were drawn one-per-worker the effect would be near 1") is closer to the truth than vernier's
pre-registration was: at one frame per worker the effect *is* near 1, and this corpus at ~5
frames per worker only reaches 1.66. The narrow claim above stands unchanged and is now
quantified rather than argued. The attack is not retired — nothing here measures *their* draw,
and nothing can until a grouping variable ships.

## A14 — Reporting a vendor's commit history

**Attack.** F10 and F11 read a public commit log and report that an identifier column was
deliberately removed and that prompt files lost a version suffix. That is close to inferring
intent from a repository's private-feeling history, and it invites an uncharitable reading the
evidence does not support.

**Answer.** The history is public, the facts are exact commit titles, and both findings are
written with the inference deliberately withheld: vernier records that reproducibility
regressed and that it is trivially fixable, and states in both entries that it makes no claim
about why. Any draft that speculates on motive fails this entry and should be cut. The test
before publishing: would this paragraph read as fair to the person who wrote that commit?

## A12 — The private directory

**Attack.** This repository contains a gitignored directory of outreach strategy concerning
the party whose work it audits. If it leaked, or if it shaped a finding, the research would
be worthless.

**Answer.** `make privacy-gate` fails if anything under `docs/private/` is stageable;
`AGENTS.md` forbids quoting it in any public document; `ETHICS.md` and every finding are
written without reference to it. This entry exists so that the conflict is disclosed by the
project itself rather than discovered in it.

## A15 — The live judge may have seen two of the three compared domains

**Attack.** H5 predicts higher judge error on EPIC-KITCHENS-100 than on Egocentric-10K.
EPIC-KITCHENS-100 and Ego4D are public and widely used in vision-language pretraining and
instruction-tuning mixes; Qwen3-VL has plausibly trained on both. Egocentric-10K was released
November 2025 and is contact-gated -- the model has almost certainly never seen it.
Pretraining exposure would push judge accuracy in the *opposite* direction from H5's
prediction (better on the domains it has seen, i.e. EPIC-KITCHENS and Ego4D, not worse), so a
null H5 result has three possible readings -- no real effect, an underpowered test (D035), or
contamination masking a real effect -- and without naming the confound the writeup can only
tell two of them apart.

**Answer, disclosure only.** Not mitigated in this project's v1. A cheap probe exists (ask the
live judge, per frame, to name the source dataset, and report accuracy per corpus as a
memorisation signal, `docs/REVIEW.md` R5) but has not been run. Also disclosed: the same
question is unanswerable for the frozen `gemini-2.5-flash` labels -- there is no way to probe a
model that can no longer be called. If H5 comes back null, this entry must be cited in the
writeup as a live alternative explanation, not silently left to the reader to guess.

## A16 — The intervals are large-sample intervals on thirty to sixty gold frames

**Attack.** Every gold-corrected interval is an estimate plus or minus a normal critical value
times an asymptotic standard error. The gold arms are small, the judge-by-rater tables have
empty cells, and the tuning weight is fitted on the same frames. An interval that contains the
truth less often than its label says overstates what the audit knows, and the paper's reading
of the vendor's margin is a reading of those intervals.

**Answer, measured and not repaired.** `data/ppi_coverage_posthoc.json` (`make ppi-coverage`,
`docs/DECISIONS.md` D113, extended by D119) simulates the estimator at the sizes held. The
attack lands: the intervals undercover, single-corpus prevalences worst, and a prevalence
interval errs above the truth far more often than below, which for the vendor arm is the
vendor's favour. The printed intervals are unchanged and are described as undercovering.

**The first answer was itself attacked (D119).** D113 simulated three populations, all with the
observed judge error rates or more, and reported the range over them. The unfavourable side
for this kind of interval is fewer errors than observed. A fourth population on that side
lowers the vendor arm's coverage far below D113's range. D113 also said that widening each
margin to restore the level "changes no reading"; with the multiplier tuned over all four
populations one reading changes, so the multiplier is withdrawn as a repair and kept only to
show how much it moves. The leads over Ego4D are now supported by Fisher's exact test on the
gold frames alone, which needs neither the judge nor the interval; the leads over
EPIC-KITCHENS-100 stay unresolved under it too. Overdispersing the unlabelled judge count by
the committed design effects lowers coverage further. Still open: four populations are not
all, and the fourth is not the worst on its side; no corrected interval is offered; gold-frame
clustering and rater error are outside the simulation.

**The second answer was attacked in turn (D133).** D119 reported that worse populations than
its fourth exist, from a run it did not commit, and its exact test assumes independent gold
frames. `data/ppi_coverage_profile_posthoc.json` (`make ppi-coverage-profile`) commits the run:
coverage along the whole path of Clopper–Pearson bounds that D119's fourth population sits on.
It falls below D119's minimum in most vendor-arm cells. The largest falls are in populations
the observed gold rows reject at D119's level; in populations they do not reject the overall
minimum moves little, though single cells fall further. The split between the two is in the
file's `summary`. Simulating gold-frame clustering at the committed design effects
moves coverage little. The exact test behind the Ego4D leads loses both rejections at a common
design effect given in `summary.exact_first_design_effect_losing_any_rejection`; that is above
every gold design effect the project has committed, and none is committed for Ego4D. Still
open: the path is one line through a two-parameter family; rater error; Ego4D's clustering; no
corrected interval.

**The third answer was attacked in turn (D143, rebuilt as D155).** D133 named three things it left open and
`data/ppi_coverage_surface_posthoc.json` (`make ppi-coverage-surface`) commits a figure for each.
Moving the two judge rows separately finds populations in which the printed interval covers far
less than anywhere on D133's path, in most cells; they pair missed positives where the judge
said no with no over-call where it said yes. As in D133, the deepest falls are in populations
the observed rows reject and sit at the edge of the grid, the overall minimum among populations
they do not reject moves little, and single cells there fall further. Rater error is the larger
finding: at flip rates read from the committed blind re-label, and more so at the upper bound
that re-label leaves open, the prevalence intervals cover the true prevalence much less often
than they cover the rater's answer, and the re-label can only put a floor under that error. A
margin is hurt less when both corpora share the error. The exact test behind the Ego4D leads
is untouched by error shared across corpora and would need a one-corpus error several times the
re-label's upper bound to be explained away; without D133's rounding it also tolerates more
dependence than D133 reported, though still not much, and still against an Ego4D design effect
nobody has measured. The figures are in the file's `summary`. Still open: the surface is a grid
with its minima at the edge; rater error is assumed, not measured, until a second rater labels;
Ego4D's clustering; no corrected interval.

**And the attack's own file broke first (D150, D155).** D143's file did not regenerate on a
second GitHub runner and was withdrawn. The cause found on one machine
(`docs/observations/ppi-surface/kernel-experiment.json`): the exact test's worst-case common
rate is tied on paper with its mirror image, and D143 let a numeric library's last digit pick
between them and wrote one as if it were the answer. The rebuilt generator computes that block
without any operation a machine may round its own way, reports ties as ties, and refuses to
write when two values are neither tied nor apart. No figure in `summary` moved. Still open
here: the values that differed on GitHub were never kept, so the cause is shown on another
machine and not on that one; the simulated blocks are identical across machines by observation
only.
